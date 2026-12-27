"""Marks a case as recovered when the gateway reports that the money arrived."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Action, Case, Merchant, Payment
from app.models.enums import (ActionStatus, AuditActor, AuditStage, CaseStatus, PaymentStatus)
from app.pipeline.auditor import record

SUCCESS_EVENTS = ("payment_link.paid", "payment.captured")


def find_paid_case(db: Session, merchant: Merchant, payload: dict) -> tuple[Case | None, int, str | None]:
    """Returns the case this payment belongs to, the amount paid and the payment ID."""
    body = payload.get("payload") or {}
    payment = (body.get("payment") or {}).get("entity") or {}
    case = None

    if payload.get("event") == "payment_link.paid":
        link = (body.get("payment_link") or {}).get("entity") or {}
        amount = link.get("amount_paid")
        try:
            case = db.get(Case, uuid.UUID((link.get("notes") or {}).get("case_id")))
        except (TypeError, ValueError, AttributeError):
            pass
    else:  # the customer paid the original order on the shop's own site
        amount = payment.get("amount")
        if payment.get("order_id"):
            case = db.scalar(select(Case).join(Payment, Case.payment_id == Payment.id).where(
                Case.merchant_id == merchant.id,
                Payment.gateway_order_id == payment["order_id"]).limit(1))

    if case and case.merchant_id != merchant.id:  # never touch another merchant's case
        case = None
    return case, amount if isinstance(amount, int) else 0, payment.get("id")


def resolve(db: Session, case: Case, amount: int, payment_id: str | None) -> str:
    if case.status == CaseStatus.resolved:
        return "duplicate"
    if amount < case.amount_at_risk:
        record(db, case, AuditStage.system, AuditActor.system, "partial_payment",
               f"Received less than the amount due ({amount} of {case.amount_at_risk} paise)")
        return "partial"

    case.status = CaseStatus.resolved
    case.amount_recovered = amount
    case.resolved_at = datetime.now(timezone.utc)
    case.next_action_at = None
    for action in db.scalars(select(Action).where(Action.case_id == case.id,
                                                  Action.status == ActionStatus.scheduled)):
        action.status = ActionStatus.cancelled

    if payment_id and not db.scalar(select(Payment.id).where(
            Payment.merchant_id == case.merchant_id, Payment.gateway_payment_id == payment_id)):
        db.add(Payment(merchant_id=case.merchant_id, customer_id=case.customer_id,
                       gateway_payment_id=payment_id, amount=amount, currency=case.currency,
                       status=PaymentStatus.succeeded))

    record(db, case, AuditStage.system, AuditActor.system, "resolved",
           f"Customer paid Rs. {amount / 100:,.2f}", {"payment_id": payment_id})
    return "resolved"
