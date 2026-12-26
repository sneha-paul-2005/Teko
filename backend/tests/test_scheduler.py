from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import Case, Merchant
from app.models.enums import CaseStatus
from app.pipeline.executor import execute_due
from app.pipeline.policy import decide_pending
from app.pipeline.run import follow_up_unpaid, run_pipeline
from app.simulator.generate_failures import simulate
from app.workers.scheduler import start_scheduler


def test_unpaid_cases_are_followed_up_then_closed():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        db.add(merchant)
        db.commit()
        simulate(db, merchant, count=20, seed=1)
        run_pipeline(db)

        later = datetime.now(timezone.utc) + timedelta(days=90)
        for _ in range(4):  # nobody ever pays
            execute_due(db, include_future=True)
            follow_up_unpaid(db, later)
            decide_pending(db)

        statuses = {case.status for case in db.scalars(select(Case))}
        assert statuses <= {CaseStatus.closed, CaseStatus.escalated}
        assert CaseStatus.closed in statuses
        assert all(case.retry_count <= 3 for case in db.scalars(select(Case)))


def test_scheduler_has_one_job(monkeypatch):
    monkeypatch.setattr("app.workers.scheduler.run_cycle", lambda: None)
    scheduler = start_scheduler()
    assert len(scheduler.get_jobs()) == 1
    scheduler.shutdown()
