"""Data for the merchant dashboard. Every query is filtered by the logged-in merchant."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_merchant
from app.core.database import get_db
from app.models import Action, AuditLog, Case, Customer, Merchant
from app.models.enums import ActionStatus, AuditActor, AuditStage, CaseStatus
from app.pipeline.auditor import record
from app.schemas.dashboard import CaseDetail, CasePage, CaseRow, Summary, TimelineEntry

router = APIRouter(tags=["dashboard"])


def _utc(value: datetime | None) -> datetime | None:
    # Times are stored in UTC. Saying so lets the browser show the viewer's local time.
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def _row(case: Case, email: str | None) -> CaseRow:
    return CaseRow(id=case.id, status=case.status.value,
                   failure_type=case.failure_type.value if case.failure_type else None,
                   amount_at_risk=case.amount_at_risk, amount_recovered=case.amount_recovered,
                   attempts=case.retry_count, customer_email=email,
                   created_at=_utc(case.created_at), next_action_at=_utc(case.next_action_at))


def _own_case(db: Session, merchant: Merchant, case_id: uuid.UUID) -> Case:
    case = db.get(Case, case_id)
    if not case or case.merchant_id != merchant.id:  # same answer, so IDs cannot be probed
        raise HTTPException(404, "Case not found")
    return case


def _daily(db: Session, merchant: Merchant) -> list[tuple[str, int]]:
    india = timedelta(hours=5, minutes=30)
    today = (datetime.now(timezone.utc) + india).date()
    days = {today - timedelta(days=n): 0 for n in range(6, -1, -1)}
    since = datetime.now(timezone.utc) - timedelta(days=8)
    for created, amount in db.execute(select(Case.created_at, Case.amount_at_risk).where(
            Case.merchant_id == merchant.id, Case.created_at >= since)):
        day = (_utc(created) + india).date()
        if day in days:
            days[day] += amount
    return [(day.strftime("%d %b"), amount) for day, amount in days.items()]


@router.get("/dashboard/summary", response_model=Summary)
def summary(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    mine = Case.merchant_id == merchant.id
    rows = db.execute(select(Case.status, func.count(), func.sum(Case.amount_at_risk),
                             func.sum(Case.amount_recovered)).where(mine).group_by(Case.status)).all()
    types = db.execute(select(Case.failure_type, func.count()).where(mine).group_by(Case.failure_type)).all()

    amounts = {status: int(amount or 0) for status, _, amount, _ in rows}
    at_risk = sum(amounts.values())
    recovered = sum(int(row[3] or 0) for row in rows)
    return Summary(
        total_cases=sum(row[1] for row in rows),
        by_status={row[0].value: row[1] for row in rows},
        by_failure_type={(kind.value if kind else "not_diagnosed"): number for kind, number in types},
        at_risk=at_risk, recovered=recovered,
        pending=sum(amounts.get(s, 0) for s in (CaseStatus.received, CaseStatus.diagnosed,
                                                CaseStatus.decided, CaseStatus.acted)),
        escalated=amounts.get(CaseStatus.escalated, 0),
        closed=amounts.get(CaseStatus.closed, 0),
        daily=_daily(db, merchant),
        recovery_rate=round(100 * recovered / at_risk, 1) if at_risk else 0.0,
    )


@router.get("/cases", response_model=CasePage)
def list_cases(status: CaseStatus | None = None,
               limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
               merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    """Newest first. status=escalated gives the queue for people."""
    filters = [Case.merchant_id == merchant.id]
    if status:
        filters.append(Case.status == status)
    total = db.scalar(select(func.count()).select_from(Case).where(*filters))
    rows = db.execute(select(Case, Customer.email).outerjoin(Customer, Case.customer_id == Customer.id)
                      .where(*filters).order_by(Case.created_at.desc(), Case.id)
                      .limit(limit).offset(offset)).all()
    return CasePage(total=total, items=[_row(case, email) for case, email in rows])


@router.get("/cases/{case_id}", response_model=CaseDetail)
def case_detail(case_id: uuid.UUID, merchant: Merchant = Depends(current_merchant),
                db: Session = Depends(get_db)):
    case = _own_case(db, merchant, case_id)
    customer = db.get(Customer, case.customer_id) if case.customer_id else None
    entries = db.scalars(select(AuditLog).where(AuditLog.case_id == case.id,
                                                AuditLog.merchant_id == merchant.id)
                         .order_by(AuditLog.created_at)).all()
    return CaseDetail(**_row(case, customer.email if customer else None).model_dump(), timeline=[
        TimelineEntry(at=_utc(e.created_at), stage=e.stage.value, actor=e.actor.value,
                      decision=e.decision, reason=e.reason) for e in entries])


@router.post("/cases/{case_id}/close", response_model=CaseDetail)
def close_case(case_id: uuid.UUID, merchant: Merchant = Depends(current_merchant),
               db: Session = Depends(get_db)):
    """A person stops the recovery, for example after handling an escalated case."""
    case = _own_case(db, merchant, case_id)
    if case.status in (CaseStatus.resolved, CaseStatus.closed):
        raise HTTPException(409, f"Case is already {case.status.value}")
    case.status = CaseStatus.closed
    case.next_action_at = None
    for action in db.scalars(select(Action).where(Action.case_id == case.id,
                                                  Action.status == ActionStatus.scheduled)):
        action.status = ActionStatus.cancelled
    record(db, case, AuditStage.human, AuditActor.human, "closed", "Closed from the dashboard")
    db.commit()
    return case_detail(case_id, merchant, db)
