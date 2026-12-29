"""Stage 3, action: carry out scheduled actions. Emails follow EMAIL_MODE.

Run from the backend folder:
    python -m app.pipeline.executor          (only actions that are due)
    python -m app.pipeline.executor --all    (testing: also future ones)
"""
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Action, Case, Customer, Merchant
from app.models.enums import (ActionStatus, ActionType, AuditActor, AuditStage, CaseStatus,
                              FailureType)
from app.models.merchant import DEFAULT_POLICY
from app.pipeline.auditor import record
from app.services import email, razorpay

def _sent_today(db: Session, now: datetime) -> int:
    details = db.scalars(select(Action.detail).where(Action.status == ActionStatus.done,
                                                     Action.executed_at > now - timedelta(days=1)))
    return sum(1 for detail in details if detail and detail.get("sent"))


def _payment_url(db: Session, action: Action, case: Case, merchant: Merchant) -> str | None:
    """One link per case: a reminder reuses the link made earlier."""
    keys = razorpay.keys_for(merchant)
    if not keys:
        return None
    for detail in db.scalars(select(Action.detail).where(Action.case_id == case.id)):
        if detail and detail.get("payment_url"):
            return detail["payment_url"]
    url = razorpay.create_payment_link(
        case.amount_at_risk, case.currency, f"Payment to {merchant.name}",
        reference_id=action.id.hex, notes={"case_id": str(case.id)}, keys=keys)
    action.detail = {**(action.detail or {}), "payment_url": url}  # kept even if the email fails
    return url


def deliver(db: Session, action: Action, case: Case, customer: Customer | None, now: datetime) -> dict:
    """The only place that talks to the outside world."""
    if action.action_type == ActionType.escalate:
        return {"sent": False}
    if action.action_type not in (ActionType.send_email, ActionType.create_payment_link):
        raise ValueError(f"No handler for {action.action_type.value}")

    mode = settings.email_mode
    if mode == "test":
        to = settings.email_test_to
        if _sent_today(db, now) >= settings.email_daily_limit:
            mode = "simulate"
    elif mode == "live":
        to = customer.email
        if to.lower().endswith("@example.com"):  # made-up simulator addresses
            mode = "simulate"
    if mode not in ("test", "live") or not to:
        return {"sent": False, "simulated": True}

    merchant = db.get(Merchant, case.merchant_id)
    url = _payment_url(db, action, case, merchant)
    email.send(email.build_email(to, merchant.name, case.amount_at_risk,
                                 case.failure_type or FailureType.unknown, customer.id, url))
    return {"sent": True, "mode": mode}


def _message(action: Action, result: dict) -> str:
    if action.action_type == ActionType.escalate:
        return "Added to the human review queue"
    if not result.get("sent"):
        return "Email simulated, nothing was sent"
    return "Email sent to the test address" if result.get("mode") == "test" else "Email sent to the customer"


def _too_soon(db: Session, case: Case, now: datetime) -> datetime | None:
    """If this customer got a message within the cooldown, returns when the next one is allowed."""
    if not case.customer_id:
        return None
    last = db.scalar(
        select(func.max(Action.executed_at)).join(Case, Action.case_id == Case.id).where(
            Case.customer_id == case.customer_id,
            Action.merchant_id == case.merchant_id,
            Action.status == ActionStatus.done,
            Action.action_type != ActionType.escalate))
    if not last:
        return None
    if last.tzinfo is None:  # SQLite (used in tests) drops the time zone
        last = last.replace(tzinfo=timezone.utc)
    merchant = db.get(Merchant, case.merchant_id)
    policy = {**DEFAULT_POLICY, **(merchant.policy or {})}
    allowed = last + timedelta(hours=policy["cooldown_hours"])
    return allowed if allowed > now else None


def execute(db: Session, action: Action, now: datetime, ignore_cooldown: bool = False) -> str:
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

    # Overdue actions must not all go out together, for example after the app was switched off.
    if contact and not ignore_cooldown and (allowed := _too_soon(db, case, now)):
        action.scheduled_for = case.next_action_at = allowed
        record(db, case, AuditStage.action, AuditActor.system, "postponed",
               "Customer was contacted recently", {"scheduled_for": allowed.isoformat()})
        return "postponed"

    try:
        result = deliver(db, action, case, customer, now)
    except (email.EmailUnavailable, razorpay.RazorpayUnavailable) as error:
        # Our problem, not the customer's: keep the action and try again soon.
        action.scheduled_for = case.next_action_at = now + timedelta(minutes=15)
        record(db, case, AuditStage.action, AuditActor.system, "delayed", str(error)[:300])
        return "service_unavailable"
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
           _message(action, result), result)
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
        outcome = execute(db, action, now, ignore_cooldown=include_future)
        results[outcome] += 1
        db.commit()
        if outcome == "service_unavailable":
            break  # do not hammer a service with a wrong password or key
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
