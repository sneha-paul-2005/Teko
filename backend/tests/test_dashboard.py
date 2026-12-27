import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_token
from app.main import app
from app.models import Merchant
from app.pipeline.run import run_pipeline
from app.simulator.generate_failures import simulate


@pytest.fixture()
def setup():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        mine, other = (Merchant(name=n, email=f"{n}@x.com", password_hash="x") for n in ("mine", "other"))
        db.add_all([mine, other])
        db.commit()
        created = simulate(db, mine, count=40, seed=1)["case_created"]
        run_pipeline(db)
        app.dependency_overrides[get_db] = lambda: db

        def client(merchant):
            token = create_token(merchant.id, settings.secret_key)
            return TestClient(app, headers={"Authorization": f"Bearer {token}"})

        yield client(mine), client(other), created
    app.dependency_overrides.clear()


def test_totals_add_up(setup):
    mine, _, created = setup
    data = mine.get("/dashboard/summary").json()
    assert data["total_cases"] == created == sum(data["by_status"].values())
    assert data["at_risk"] == data["recovered"] + data["pending"] + data["escalated"] + data["closed"]


def test_list_detail_and_close(setup):
    mine, _, created = setup
    page = mine.get("/cases", params={"limit": 5}).json()
    assert page["total"] == created and len(page["items"]) == 5
    case_id = page["items"][0]["id"]
    assert mine.get(f"/cases/{case_id}").json()["timeline"][0]["stage"] == "ingestion"
    closed = mine.post(f"/cases/{case_id}/close").json()
    assert closed["status"] == "closed" and closed["timeline"][-1]["actor"] == "human"
    assert mine.post(f"/cases/{case_id}/close").status_code == 409


def test_another_merchant_sees_nothing(setup):
    mine, other, _ = setup
    case_id = mine.get("/cases").json()["items"][0]["id"]
    assert other.get("/dashboard/summary").json()["total_cases"] == 0
    assert other.get("/cases").json()["total"] == 0
    assert other.get(f"/cases/{case_id}").status_code == 404
    assert other.post(f"/cases/{case_id}/close").status_code == 404
    assert TestClient(app).get("/cases").status_code == 401


def test_website_and_daily_chart(setup):
    mine, _, _ = setup
    assert "Teko" in TestClient(app).get("/").text
    daily = mine.get("/dashboard/summary").json()["daily"]
    assert len(daily) == 7 and daily[-1][1] > 0
