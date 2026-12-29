import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models import Case
from app.models.enums import CaseStatus
from app.pipeline.executor import execute_due
from app.pipeline.run import run_pipeline
from app.services import email

ACCOUNT = {"name": "Shop", "email": "s@example.com", "password": "correct horse"}


@pytest.fixture()
def setup():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        app.dependency_overrides[get_db] = lambda: db
        yield TestClient(app), db
    app.dependency_overrides.clear()


def test_failure_email_payment_recovered(setup, monkeypatch):
    """The whole journey through the public doors, as a real website would use them."""
    client, db = setup
    token = client.post("/auth/signup", json=ACCOUNT).json()["access_token"]
    login = {"Authorization": f"Bearer {token}"}
    key = {"X-API-Key": client.post("/settings/api-key", headers=login).json()["api_key"]}
    sent = []
    monkeypatch.setattr(email, "send", sent.append)
    monkeypatch.setattr(settings, "email_mode", "test")
    monkeypatch.setattr(settings, "email_test_to", "me@example.com")

    event = {"event_id": "e1", "type": "payment_failed", "payment_id": "p1", "order_id": "o1",
             "amount": 49900, "email": "buyer@example.com", "error_reason": "card_expired"}
    client.post("/v1/events", json=event, headers=key)
    run_pipeline(db)
    execute_due(db)
    assert len(sent) == 1

    client.post("/v1/events", headers=key,
                json={**event, "event_id": "e2", "type": "payment_succeeded", "payment_id": "p2"})
    assert db.scalar(select(Case)).status == CaseStatus.resolved
    assert client.get("/dashboard/summary", headers=login).json()["recovered"] == 49900


def test_guessing_passwords_is_slowed_down(setup):
    client, _ = setup
    body = {"email": "s@example.com", "password": "wrong-password"}
    codes = [client.post("/auth/login", json=body).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_large_requests_signup_switch_and_headers(setup, monkeypatch):
    client, _ = setup
    assert client.post("/v1/events", content=b"x" * 300_000).status_code == 413
    assert client.get("/health").headers["x-frame-options"] == "DENY"
    monkeypatch.setattr(settings, "allow_signup", False)
    assert client.post("/auth/signup", json=ACCOUNT).status_code == 403
