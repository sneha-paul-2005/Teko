"""Stage 3, action: carry out scheduled actions. Sending is SIMULATED until email and links are built.

Run from the backend folder:
    python -m app.pipeline.executor          (only actions that are due)
    python -m app.pipeline.executor --all    (testing: also future ones)
"""
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Action, Case, Customer, Merchant
from app.models.enums import (ActionStatus, ActionType, AuditActor, AuditStage, CaseStatus)
from app.models.merchant import DEFAULT_POLICY
from app.pipeline.auditor import record

MESSAGES = {
    ActionType.send_email: "Reminder email sent (simulated)",
    ActionType.create_payment_link: "Payment link sent (simulated)",
    ActionType.escalate: "Added to the human review queue",
}


def deliver(action: Action) -> dict:
    """The only place that talks to the outside world. Real sending replaces this later."""
    if action.action_type not in MESSAGES:
        raise ValueError(f"No handler for {action.action_type.value}")
    return {"simulated": True}


def execute(db: Session, action: Action, now: datetime) -> str:
    case = db.get(Case, action.case_id)
    customer = db.get(Customer, case.customer_id) if case.customer_id else None
    contact = action.action_type != ActionType.escalate

    # Things may have changed since the decision, so check again just before acting.
    stop = None
    if case.status in (CaseStatus.resolved, CaseStatus.closed):
        stop = f"Case is already {case.status.value}"
    elif contact and customer and customer.opted_out:
        stop = "Customer opted out"
        case.status = CaseStatus.closed
    if stop:
        action.status = ActionStatus.cancelled
        record(db, case, AuditStage.action, AuditActor.system, "cancelled", stop)
        return "cancelled"

    try:
        result = deliver(action)
    except Exception as error:
        action.status = ActionStatus.failed
        action.detail = {**(action.detail or {}), "error": str(error)[:300]}
        case.status = CaseStatus.escalated  # never lose a case silently
        record(db, case, AuditStage.action, AuditActor.system, "failed", str(error)[:300])
        return "failed"

    action.status = ActionStatus.done
    action.executed_at = now
    action.detail = {**(action.detail or {}), **result}
    case.next_action_at = None
    if contact:
        merchant = db.get(Merchant, case.merchant_id)
        policy = {**DEFAULT_POLICY, **(merchant.policy or {})}
        case.status = CaseStatus.acted
        case.retry_count += 1
        # When to look at this case again if the customer has not paid
        case.next_action_at = now + timedelta(hours=policy["cooldown_hours"])
    record(db, case, AuditStage.action, AuditActor.system, action.action_type.value,
           MESSAGES[action.action_type], result)
    return action.action_type.value


def execute_due(db: Session, now: datetime | None = None, include_future: bool = False) -> Counter:
    now = now or datetime.now(timezone.utc)
    query = select(Action).where(Action.status == ActionStatus.scheduled)
    if not include_future:
        query = query.where(Action.scheduled_for <= now)
    query = query.order_by(Action.scheduled_for).limit(1).with_for_update(skip_locked=True)

    results: Counter = Counter()
    # One at a time, saved immediately: a crash or a second worker cannot repeat finished work.
    while action := db.scalar(query):
        results[execute(db, action, now)] += 1
        db.commit()
    return results


if __name__ == "__main__":
    run_all = "--all" in sys.argv
    if run_all and settings.environment != "development":
        sys.exit("--all is only allowed in development")
    with SessionLocal() as session:
        counts = execute_due(session, include_future=run_all)
    print(f"Executed {sum(counts.values())} actions")
    for name, number in counts.most_common():
        print(f"  {name}: {number}")
