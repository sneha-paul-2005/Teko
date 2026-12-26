"""Stage 2, policy: fixed rules choose what to do for each diagnosed case. No AI here.

Run from the backend folder:
    python -m app.pipeline.policy
"""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import Action, AuditLog, Case, Customer, Merchant
from app.models.enums import (ActionStatus, ActionType, AuditActor, AuditStage, CaseStatus,
                              FailureType)
from app.models.merchant import DEFAULT_POLICY

CONTACT_ACTIONS = (ActionType.send_email, ActionType.create_payment_link)


@dataclass
class Decision:
    name: str                          # short label for reports and the audit log
    reason: str
    status: CaseStatus
    action: ActionType | None = None
    delay: timedelta = timedelta(0)


def decide(failure_type: FailureType, amount: int, attempts: int, has_email: bool,
           opted_out: bool, policy: dict) -> Decision:
    """The order matters: safety rules come before recovery rules."""
    if opted_out:
        return Decision("close", "Customer opted out of messages", CaseStatus.closed)
    if attempts >= policy["max_retries"]:
        return Decision("close", f"Reached the limit of {policy['max_retries']} attempts", CaseStatus.closed)
    if amount > policy["escalate_above_amount"]:
        return Decision("escalate", "Amount is above the limit for automatic recovery",
                        CaseStatus.escalated, ActionType.escalate)
    if not has_email:
        return Decision("escalate", "No email address to contact the customer",
                        CaseStatus.escalated, ActionType.escalate)

    cooldown = timedelta(hours=policy["cooldown_hours"])
    if failure_type == FailureType.bank_error:
        return Decision("retry_link", "Bank problems are usually short: invite another try in 1 hour",
                        CaseStatus.decided, ActionType.create_payment_link, timedelta(hours=1))
    if failure_type == FailureType.insufficient_funds:
        return Decision("reminder", "Give the customer time to add money, then remind them",
                        CaseStatus.decided, ActionType.send_email, cooldown)
    if failure_type in (FailureType.card_declined, FailureType.expired_card):
        return Decision("other_method", "This card will likely fail again: offer another payment method",
                        CaseStatus.decided, ActionType.create_payment_link)
    return Decision("payment_link", "Cause unclear: send a link so the customer can choose how to pay",
                    CaseStatus.decided, ActionType.create_payment_link, cooldown)


def _next_allowed_time(db: Session, case: Case, wanted: datetime, cooldown: timedelta) -> datetime:
    """One customer may have several cases. Keep at least one cooldown between messages to them."""
    if not case.customer_id:
        return wanted
    last = db.scalar(
        select(Action.scheduled_for).join(Case, Action.case_id == Case.id).where(
            Case.customer_id == case.customer_id,
            Action.merchant_id == case.merchant_id,
            Action.action_type.in_(CONTACT_ACTIONS),
            Action.status.in_((ActionStatus.scheduled, ActionStatus.done)),
        ).order_by(Action.scheduled_for.desc()).limit(1)
    )
    if not last:
        return wanted
    if last.tzinfo is None:  # SQLite (used in tests) drops the time zone
        last = last.replace(tzinfo=timezone.utc)
    return max(wanted, last + cooldown)


def decide_case(db: Session, case: Case, now: datetime) -> Decision:
    merchant = db.get(Merchant, case.merchant_id)
    policy = {**DEFAULT_POLICY, **(merchant.policy or {})}
    customer = db.get(Customer, case.customer_id) if case.customer_id else None

    decision = decide(case.failure_type or FailureType.unknown, case.amount_at_risk, case.retry_count,
                      has_email=bool(customer and customer.email),
                      opted_out=bool(customer and customer.opted_out), policy=policy)

    when = None
    if decision.action:
        when = now + decision.delay
        if decision.action in CONTACT_ACTIONS:
            when = _next_allowed_time(db, case, when, timedelta(hours=policy["cooldown_hours"]))
        db.add(Action(merchant_id=case.merchant_id, case_id=case.id, action_type=decision.action,
                      scheduled_for=when, detail={"decision": decision.name}))

    case.status = decision.status
    case.next_action_at = when
    db.add(AuditLog(merchant_id=case.merchant_id, case_id=case.id, stage=AuditStage.policy,
                    actor=AuditActor.rules, decision=decision.name, reason=decision.reason,
                    details={"scheduled_for": when.isoformat() if when else None}))
    db.flush()  # so the next case of the same customer sees this message
    return decision


def decide_pending(db: Session, now: datetime | None = None) -> Counter:
    """Decides every diagnosed case once."""
    now = now or datetime.now(timezone.utc)
    cases = db.scalars(select(Case).where(Case.status == CaseStatus.diagnosed)
                       .order_by(Case.created_at)).all()
    results: Counter = Counter()
    for case in cases:
        results[decide_case(db, case, now).name] += 1
    db.commit()
    return results


if __name__ == "__main__":
    with SessionLocal() as session:
        counts = decide_pending(session)
    print(f"Decided {sum(counts.values())} cases")
    for name, number in counts.most_common():
        print(f"  {name}: {number}")
