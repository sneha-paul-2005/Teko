from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import Action, Case, Merchant
from app.models.enums import ActionStatus, ActionType
from app.pipeline.executor import execute_due
from app.pipeline.run import find_problems, run_pipeline
from app.simulator.generate_failures import simulate


def make_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = Session(engine)
    merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
    db.add(merchant)
    db.commit()
    simulate(db, merchant, count=150, seed=1)
    run_pipeline(db)
    return db


def test_full_run_leaves_consistent_data():
    with make_db() as db:
        assert not any(find_problems(db).values())


def test_overdue_messages_do_not_go_out_together():
    with make_db() as db:
        results = execute_due(db, datetime.now(timezone.utc) + timedelta(days=90))
        assert results["postponed"] > 0

        sent = db.execute(select(Case.customer_id, Action.executed_at).join(Case, Action.case_id == Case.id)
                          .where(Action.status == ActionStatus.done,
                                 Action.action_type != ActionType.escalate)).all()
        times: dict = {}
        for customer, when in sent:
            times.setdefault(customer, []).append(when)
        for sends in times.values():
            sends.sort()
            assert all(b - a >= timedelta(hours=24) for a, b in zip(sends, sends[1:]))
