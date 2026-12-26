"""Stage 4, audit: one place to write audit entries, and a readable history of a case.

Run from the backend folder (shows the latest case that was acted on, or the case you name):
    python -m app.pipeline.auditor [case_id]
"""
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import AuditLog, Case
from app.models.enums import AuditActor, AuditStage, CaseStatus


def record(db: Session, case: Case, stage: AuditStage, actor: AuditActor, decision: str,
           reason: str, details: dict | None = None) -> None:
    """Adds an entry. Entries are never changed or deleted."""
    db.add(AuditLog(merchant_id=case.merchant_id, case_id=case.id, stage=stage, actor=actor,
                    decision=decision, reason=reason, details=details))


def timeline(db: Session, case: Case) -> list[str]:
    entries = db.scalars(select(AuditLog).where(AuditLog.case_id == case.id,
                                                AuditLog.merchant_id == case.merchant_id)
                         .order_by(AuditLog.created_at)).all()
    return [f"{e.created_at:%d %b %H:%M:%S}  {e.stage.value:<10} {e.actor.value:<7} "
            f"{e.decision}: {e.reason}" for e in entries]


if __name__ == "__main__":
    with SessionLocal() as session:
        if len(sys.argv) > 1:
            found = session.get(Case, uuid.UUID(sys.argv[1]))
        else:
            found = session.scalar(select(Case).where(Case.status == CaseStatus.acted)
                                   .order_by(Case.updated_at.desc()).limit(1))
        if not found:
            sys.exit("No matching case")
        print(f"Case {found.id}  Rs. {found.amount_at_risk / 100:,.2f}  status: {found.status.value}")
        print("\n".join(timeline(session, found)))
