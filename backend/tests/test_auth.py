import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_token
from app.main import app
from app.models import Merchant

PASSWORD = "correct horse"


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        app.dependency_overrides[get_db] = lambda: db
        yield TestClient(app), db
    app.dependency_overrides.clear()


def signup(client, email="shop@example.com", name="My Shop"):
    return client.post("/auth/signup", json={"name": name, "email": email, "password": PASSWORD})


def me(client, token):
    return client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})


def test_signup_login_and_me(client):
    client, db = client
    assert signup(client, "Shop@Example.com").status_code == 201
    assert PASSWORD not in db.scalar(select(Merchant)).password_hash
    token = client.post("/auth/login", json={"email": "shop@example.com", "password": PASSWORD}).json()
    account = me(client, token["access_token"]).json()
    assert account["email"] == "shop@example.com" and "password_hash" not in account


def test_each_token_opens_only_its_own_account(client):
    client, _ = client
    first = signup(client).json()["access_token"]
    second = signup(client, "other@example.com", "Other").json()["access_token"]
    assert me(client, first).json()["name"] == "My Shop"
    assert me(client, second).json()["name"] == "Other"


def test_bad_logins_and_tokens_are_refused(client):
    client, db = client
    signup(client)
    assert signup(client).status_code == 409
    for email in ("shop@example.com", "nobody@example.com"):
        assert client.post("/auth/login", json={"email": email, "password": "wrong-password"}).status_code == 401
    merchant = db.scalar(select(Merchant))
    assert client.get("/auth/me").status_code == 401
    assert me(client, create_token(merchant.id, "someone-elses-secret-that-is-long-enough")).status_code == 401


def test_weak_secret_key_is_refused(client, monkeypatch):
    client, _ = client
    monkeypatch.setattr(settings, "secret_key", "change-me")
    assert signup(client).status_code == 503
