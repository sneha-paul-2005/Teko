import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import sign_payload
from app.main import app
from app.models import AuditLog, Case, Merchant, Payment, RawEvent

SECRET = "test-secret"


@pytest.fixture()
def setup(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    monkeypatch.setattr(settings, "razorpay_webhook_secret", SECRET)
    with Session(engine) as db:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        db.add(merchant)
        db.commit()
        app.dependency_overrides[get_db] = lambda: db
        yield TestClient(app), db, f"/webhooks/razorpay/{merchant.id}"
    app.dependency_overrides.clear()


def send(client, url, event_id="evt_1", pay_id="pay_1", order="order_1", kind="payment.failed", secret=SECRET):
    body = json.dumps({"event": kind, "payload": {"payment": {"entity": {
        "id": pay_id, "order_id": order, "amount": 49900, "email": "buyer@x.com"}}}}).encode()
    return client.post(url, content=body, headers={
        "X-Razorpay-Signature": sign_payload(body, secret), "X-Razorpay-Event-Id": event_id})


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_failed_payment_creates_one_case(setup):
    client, db, url = setup
    assert send(client, url).json()["status"] == "case_created"
    assert send(client, url).json()["status"] == "duplicate"
    assert send(client, url, event_id="evt_2").json()["status"] == "duplicate"  # same payment
    assert (count(db, Case), count(db, Payment), count(db, AuditLog)) == (1, 1, 1)


def test_second_attempt_on_same_order_joins_case(setup):
    client, db, url = setup
    send(client, url)
    assert send(client, url, event_id="evt_2", pay_id="pay_2").json()["status"] == "attached"
    assert (count(db, Case), count(db, Payment)) == (1, 2)


def test_bad_signature_saves_nothing(setup):
    client, db, url = setup
    assert send(client, url, secret="wrong").status_code == 400
    assert count(db, RawEvent) == 0


def test_other_events_are_saved_but_ignored(setup):
    client, db, url = setup
    assert send(client, url, kind="payment.authorized").json()["status"] == "ignored"
    assert (count(db, RawEvent), count(db, Case)) == (1, 0)
