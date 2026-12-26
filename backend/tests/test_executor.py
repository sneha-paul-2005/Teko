from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import Action, Case, Customer, Merchant
from app.models.enums import ActionStatus, ActionType, CaseStatus
from app.pipeline import executor
from app.pipeline.auditor import timeline
from app.pipeline.diagnosis import diagnose_pending
from app.pipeline.policy import decide_pending
from app.simulator.generate_failures import simulate


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        session.add(merchant)
        session.commit()
        simulate(session, merchant, count=60, seed=1)
        diagnose_pending(session)
        decide_pending(session)
        yield session


def test_each_action_runs_once_and_the_story_is_complete(db):
    later = datetime.now(timezone.utc) + timedelta(days=60)
    total = len(db.scalars(select(Action)).all())
    assert sum(executor.execute_due(db, later).values()) == total
    assert sum(executor.execute_due(db, later).values()) == 0

    case = db.scalars(select(Case).where(Case.status == CaseStatus.acted)).first()
    assert case.retry_count == 1
    stages = dict.fromkeys(line.split()[3] for line in timeline(db, case))  # a case may have two attempts
    assert list(stages) == ["ingestion", "diagnosis", "policy", "action"]


def test_future_actions_wait(db):
    executor.execute_due(db, datetime.now(timezone.utc))
    assert db.scalars(select(Action).where(Action.status == ActionStatus.scheduled)).all()


def test_opted_out_customer_is_not_contacted(db):
    for customer in db.scalars(select(Customer)):
        customer.opted_out = True
    db.commit()
    results = executor.execute_due(db, include_future=True)
    assert set(results) <= {"cancelled", "escalate"} and results["cancelled"] > 0


def test_a_failed_send_goes_to_a_human(db, monkeypatch):
    def broken(action):
        raise RuntimeError("mail server down")

    monkeypatch.setattr(executor, "deliver", broken)
    executor.execute_due(db, include_future=True)
    assert all(c.status == CaseStatus.escalated for c in db.scalars(select(Case)))
