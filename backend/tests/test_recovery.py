from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base
from app.models import Action, Case, Merchant, Payment
from app.models.enums import ActionStatus, CaseStatus
from app.pipeline.executor import execute_due
from app.pipeline.run import run_pipeline
from app.services import email, razorpay
from app.services.ingestion import ingest_razorpay_event
from app.simulator.generate_failures import simulate


def make_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = Session(engine)
    merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
    db.add(merchant)
    db.commit()
    return db, merchant


def paid(case, amount):
    return {"event": "payment_link.paid", "payload": {
        "payment_link": {"entity": {"amount_paid": amount, "notes": {"case_id": str(case.id)}}},
        "payment": {"entity": {"id": "pay_ok"}}}}


def test_payment_resolves_the_case_and_stops_reminders():
    db, merchant = make_db()
    simulate(db, merchant, count=30, seed=1)
    run_pipeline(db)
    case = db.scalars(select(Case).where(Case.status == CaseStatus.decided)).first()

    assert ingest_razorpay_event(db, merchant, "e0", paid(case, 1))["status"] == "partial"
    assert ingest_razorpay_event(db, merchant, "e1", paid(case, case.amount_at_risk))["status"] == "resolved"
    assert ingest_razorpay_event(db, merchant, "e2", paid(case, case.amount_at_risk))["status"] == "duplicate"
    assert case.amount_recovered == case.amount_at_risk
    actions = db.scalars(select(Action).where(Action.case_id == case.id)).all()
    assert all(a.status != ActionStatus.scheduled for a in actions)

    order = db.get(Payment, case.payment_id).gateway_order_id
    late = {"event": "payment.failed", "payload": {"payment": {"entity": {
        "id": "pay_late", "order_id": order, "amount": case.amount_at_risk}}}}
    assert ingest_razorpay_event(db, merchant, "e3", late)["status"] == "ignored"


def test_another_merchant_cannot_resolve_the_case():
    db, merchant = make_db()
    other = Merchant(name="Other", email="o@b.com", password_hash="x")
    db.add(other)
    db.commit()
    simulate(db, merchant, count=5, seed=1)
    case = db.scalars(select(Case)).first()
    assert ingest_razorpay_event(db, other, "e1", paid(case, case.amount_at_risk))["status"] == "ignored"
    assert case.status != CaseStatus.resolved


def test_emails_carry_a_payment_link(monkeypatch):
    db, merchant = make_db()
    simulate(db, merchant, count=10, seed=1)
    run_pipeline(db)
    sent = []
    monkeypatch.setattr(email, "send", sent.append)
    monkeypatch.setattr(razorpay, "create_payment_link", lambda *args, **kwargs: "https://rzp.io/i/test")
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_x")
    monkeypatch.setattr(settings, "razorpay_key_secret", "secret")
    monkeypatch.setattr(settings, "email_mode", "test")
    monkeypatch.setattr(settings, "email_test_to", "me@test.local")
    execute_due(db, include_future=True)
    assert sent and all("https://rzp.io/i/test" in m.get_content() for m in sent)
