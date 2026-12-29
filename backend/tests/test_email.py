import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models import Action, Case, Customer, Merchant
from app.models.enums import CaseStatus, FailureType
from app.pipeline.executor import execute_due
from app.pipeline.run import run_pipeline
from app.services import email
from app.simulator.generate_failures import simulate


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        session.add(merchant)
        session.commit()
        simulate(session, merchant, count=60, seed=1)
        run_pipeline(session)
        yield session


def test_test_mode_only_mails_you_and_respects_the_limit(db, monkeypatch):
    sent = []
    monkeypatch.setattr(email, "send", sent.append)
    monkeypatch.setattr(settings, "email_mode", "test")
    monkeypatch.setattr(settings, "email_test_to", "me@test.local")
    monkeypatch.setattr(settings, "email_daily_limit", 3)
    execute_due(db, include_future=True)
    assert len(sent) == 3
    assert {message["To"] for message in sent} == {"me@test.local"}
    assert "/unsubscribe/" in sent[0].get_content()


def test_live_mode_skips_made_up_addresses(db, monkeypatch):
    sent = []
    monkeypatch.setattr(email, "send", sent.append)
    monkeypatch.setattr(settings, "email_mode", "live")
    execute_due(db, include_future=True)
    assert sent == []


def test_mail_problem_keeps_the_action_for_later(db, monkeypatch):
    def down(message):
        raise email.EmailUnavailable("wrong password")

    def acted() -> int:
        return len(db.scalars(select(Case).where(Case.status == CaseStatus.acted)).all())

    monkeypatch.setattr(email, "send", down)
    monkeypatch.setattr(settings, "email_mode", "test")
    monkeypatch.setattr(settings, "email_test_to", "me@test.local")
    before = acted()
    results = execute_due(db, include_future=True)
    assert results["service_unavailable"] == 1
    assert acted() == before  # nothing is marked as contacted


@pytest.mark.parametrize("answer", ["Click http://bad.example to pay now please", "Get a discount if you pay today"])
def test_risky_ai_text_is_replaced(monkeypatch, answer):
    email._cache.clear()
    monkeypatch.setattr(email, "generate_text", lambda prompt: answer)
    assert email.intro_text(FailureType.bank_error, "Demo") == email.FALLBACKS[FailureType.bank_error]
    email._cache.clear()


def test_unsubscribe_needs_the_button_and_the_right_token(db):
    customer = db.scalars(select(Customer)).first()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    url = f"/unsubscribe/{customer.id}/{email.unsubscribe_token(customer.id)}"

    assert client.get(url).status_code == 200 and not customer.opted_out
    assert client.post(f"/unsubscribe/{customer.id}/wrong").status_code == 404
    assert client.post(url).status_code == 200 and customer.opted_out
    app.dependency_overrides.clear()


def test_api_key_switches_to_https_sending(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs["json"])
        return email.httpx.Response(201, request=email.httpx.Request("POST", url))

    monkeypatch.setattr(settings, "email_api_key", "key")
    monkeypatch.setattr(email.httpx, "post", post)
    message = email.EmailMessage()
    message["To"], message["Subject"] = "me@test.local", "Hi"
    message.set_content("Hello")
    email.send(message)
    assert calls[0]["to"] == [{"email": "me@test.local"}]
