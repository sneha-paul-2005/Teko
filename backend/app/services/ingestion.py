"""Turns an incoming gateway event into database rows: raw event, customer, payment, case, audit log."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditLog, Case, Customer, Merchant, Payment, RawEvent
from app.models.enums import AuditActor, AuditStage, CaseKind, CaseStatus, PaymentStatus
from app.services.recovery import SUCCESS_EVENTS, find_paid_case, resolve

FINISHED = (CaseStatus.resolved, CaseStatus.closed)


def ingest_razorpay_event(db: Session, merchant: Merchant, event_id: str, payload: dict,
                          source: str = "razorpay") -> dict:
    # Include the merchant ID so one merchant's events can never block another's.
    key = f"{merchant.id}:{event_id}"
    seen = select(RawEvent.id).where(RawEvent.source == source, RawEvent.event_id == key)
    if db.scalar(seen):
        return {"status": "duplicate"}

    try:
        result = _process(db, merchant, key, payload, source)
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(seen):  # the same event arrived twice at the same moment
            return {"status": "duplicate"}
        raise  # anything else: fail, so Razorpay sends it again
    return result


def _process(db: Session, merchant: Merchant, key: str, payload: dict, source: str) -> dict:
    event_type = str(payload.get("event", "unknown"))[:100]
    raw = RawEvent(merchant_id=merchant.id, source=source, event_id=key,
                   event_type=event_type, payload=payload)
    db.add(raw)
    db.flush()

    if event_type in SUCCESS_EVENTS:
        case, amount, paid_id = find_paid_case(db, merchant, payload)
        if not case:
            return {"status": "ignored"}
        raw.processed = True
        status = resolve(db, case, amount, paid_id)
        db.flush()
        return {"status": status, "case_id": str(case.id)}

    if event_type != "payment.failed":
        return {"status": "ignored"}  # saved, but nothing to recover

    try:
        entity = payload["payload"]["payment"]["entity"]
        payment_id, amount = entity["id"], entity["amount"]
    except (KeyError, TypeError):
        return {"status": "ignored"}
    if not payment_id or not isinstance(amount, int) or amount <= 0:
        return {"status": "ignored"}

    raw.processed = True

    if db.scalar(select(Payment.id).where(Payment.merchant_id == merchant.id,
                                          Payment.gateway_payment_id == payment_id)):
        return {"status": "duplicate"}

    customer = _find_or_create_customer(db, merchant, entity)
    order_id = entity.get("order_id")

    # A late "failed" message must not restart chasing someone who has already paid.
    if order_id and db.scalar(
        select(Case.id).join(Payment, Case.payment_id == Payment.id).where(
            Case.merchant_id == merchant.id, Payment.gateway_order_id == order_id,
            Case.status == CaseStatus.resolved).limit(1)
    ):
        return {"status": "ignored"}

    # A customer may fail several times on one order. That is still one case.
    open_case = None
    if order_id:
        open_case = db.scalar(
            select(Case).join(Payment, Case.payment_id == Payment.id).where(
                Case.merchant_id == merchant.id,
                Payment.gateway_order_id == order_id,
                Case.status.not_in(FINISHED),
            ).limit(1)
        )

    payment = Payment(
        merchant_id=merchant.id,
        customer_id=customer.id if customer else None,
        gateway_payment_id=payment_id,
        gateway_order_id=order_id,
        amount=amount,
        currency=entity.get("currency") or "INR",
        status=PaymentStatus.failed,
        payment_method=entity.get("method"),
        error_code=entity.get("error_code"),
        error_description=entity.get("error_description"),
    )
    db.add(payment)
    db.flush()

    if open_case:
        case, decision = open_case, "added to existing case"
        reason = f"Another failed attempt ({payment_id}) on order {order_id}"
        status = "attached"
    else:
        case = Case(merchant_id=merchant.id, customer_id=payment.customer_id, payment_id=payment.id,
                    kind=CaseKind.failed_payment, currency=payment.currency, amount_at_risk=amount)
        db.add(case)
        db.flush()
        decision = "case created"
        reason = f"Razorpay reported payment {payment_id} as failed"
        status = "case_created"

    db.add(AuditLog(merchant_id=merchant.id, case_id=case.id, stage=AuditStage.ingestion,
                    actor=AuditActor.system, decision=decision, reason=reason,
                    details={"payment_id": payment_id, "error_code": payment.error_code,
                             "error_reason": entity.get("error_reason")}))
    db.flush()
    return {"status": status, "case_id": str(case.id)}


def _find_or_create_customer(db: Session, merchant: Merchant, entity: dict) -> Customer | None:
    external_id = entity.get("customer_id")
    email = entity.get("email")
    phone = entity.get("contact")
    if not (external_id or email or phone):
        return None

    if external_id:
        match = Customer.external_id == external_id
    elif email:
        match = Customer.email == email
    else:
        match = Customer.phone == phone
    customer = db.scalar(select(Customer).where(Customer.merchant_id == merchant.id, match).limit(1))

    if not customer:
        customer = Customer(merchant_id=merchant.id, external_id=external_id, email=email, phone=phone)
        db.add(customer)
        db.flush()
    return customer
