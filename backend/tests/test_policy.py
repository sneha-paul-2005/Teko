from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import Action, Case, Merchant
from app.models.enums import ActionType, CaseStatus, FailureType
from app.models.merchant import DEFAULT_POLICY
from app.pipeline.diagnosis import diagnose_pending
from app.pipeline.policy import decide, decide_pending
from app.simulator.generate_failures import simulate


@pytest.mark.parametrize("failure, amount, attempts, email, opted_out, expected", [
    (FailureType.bank_error, 49900, 0, True, False, "retry_link"),
    (FailureType.insufficient_funds, 49900, 0, True, False, "reminder"),
    (FailureType.expired_card, 49900, 0, True, False, "other_method"),
    (FailureType.unknown, 49900, 0, True, False, "payment_link"),
    (FailureType.bank_error, 2500000, 0, True, False, "escalate"),
    (FailureType.bank_error, 49900, 0, False, False, "escalate"),
    (FailureType.bank_error, 49900, 3, True, False, "close"),
    (FailureType.bank_error, 2500000, 0, True, True, "close"),
])
def test_rules(failure, amount, attempts, email, opted_out, expected):
    assert decide(failure, amount, attempts, email, opted_out, DEFAULT_POLICY).name == expected


def test_decides_once_and_spaces_out_messages():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        db.add(merchant)
        db.commit()
        created = simulate(db, merchant, count=200, seed=1)["case_created"]
        diagnose_pending(db)
        now = datetime.now(timezone.utc)

        assert sum(decide_pending(db, now).values()) == created
        assert sum(decide_pending(db, now).values()) == 0
        assert not db.scalars(select(Case).where(Case.status == CaseStatus.diagnosed)).all()

        times: dict = {}
        rows = db.execute(select(Case.customer_id, Action.scheduled_for).join(Case, Action.case_id == Case.id)
                          .where(Action.action_type != ActionType.escalate))
        for customer, when in rows:
            times.setdefault(customer, []).append(when)
        for scheduled in times.values():
            scheduled.sort()
            assert all(b - a >= timedelta(hours=24) for a, b in zip(scheduled, scheduled[1:]))
