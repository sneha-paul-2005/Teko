import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AuditLog, Case, Customer, Merchant, Payment, RawEvent
from app.models.enums import AuditActor, AuditStage, CaseKind, CaseStatus, PaymentStatus


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def make_merchant(db):
    m = Merchant(name="Demo Store", email="owner@demo.com", password_hash="x")
    db.add(m)
    db.commit()
    return m


def test_full_chain_and_defaults(db):
    m = make_merchant(db)
    assert m.policy["max_retries"] == 3

    c = Customer(merchant_id=m.id, email="buyer@demo.com", name="Buyer")
    db.add(c)
    db.commit()

    p = Payment(merchant_id=m.id, customer_id=c.id, gateway_payment_id="pay_1", amount=49900,
                error_code="BAD_REQUEST_ERROR", status=PaymentStatus.failed)
    db.add(p)
    db.commit()

    case = Case(merchant_id=m.id, customer_id=c.id, payment_id=p.id,
                kind=CaseKind.failed_payment, amount_at_risk=p.amount)
    db.add(case)
    db.commit()
    assert case.status == CaseStatus.received
    assert case.retry_count == 0 and case.amount_recovered == 0

    log = AuditLog(merchant_id=m.id, case_id=case.id, stage=AuditStage.ingestion,
                   actor=AuditActor.system, decision="case created", reason="payment.failed received")
    db.add(log)
    db.commit()
    assert log.created_at is not None


def test_duplicate_event_is_rejected(db):
    db.add(RawEvent(source="razorpay", event_id="evt_1", event_type="payment.failed", payload={}))
    db.commit()
    db.add(RawEvent(source="razorpay", event_id="evt_1", event_type="payment.failed", payload={}))
    with pytest.raises(IntegrityError):
        db.commit()


def test_duplicate_payment_for_same_merchant_is_rejected(db):
    m = make_merchant(db)
    db.add(Payment(merchant_id=m.id, gateway_payment_id="pay_1", amount=100))
    db.commit()
    db.add(Payment(merchant_id=m.id, gateway_payment_id="pay_1", amount=100))
    with pytest.raises(IntegrityError):
        db.commit()
