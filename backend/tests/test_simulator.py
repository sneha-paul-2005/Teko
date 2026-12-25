from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AuditLog, Case, Merchant, Payment, RawEvent
from app.simulator.generate_failures import simulate


def test_simulator_creates_consistent_data():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        db.add(merchant)
        db.commit()

        results = simulate(db, merchant, count=200, seed=1)

        def count(model):
            return db.scalar(select(func.count()).select_from(model))

        new_payments = results["case_created"] + results["attached"]
        assert sum(results.values()) == 200
        assert results["duplicate"] > 0 and results["attached"] > 0
        assert count(Case) == results["case_created"]
        assert count(Payment) == count(AuditLog) == count(RawEvent) == new_payments
        assert set(db.scalars(select(RawEvent.source))) == {"simulator"}
