import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AuditLog, Case, Merchant
from app.models.enums import AuditStage, CaseStatus, FailureType
from app.pipeline.diagnosis import diagnose, diagnose_pending
from app.simulator.generate_failures import simulate


@pytest.mark.parametrize("code, reason, text, expected", [
    ("BAD_REQUEST_ERROR", "insufficient_funds", None, FailureType.insufficient_funds),
    ("BAD_REQUEST_ERROR", None, "Payment failed: insufficient funds", FailureType.insufficient_funds),
    ("BAD_REQUEST_ERROR", "card_expired", None, FailureType.expired_card),
    ("GATEWAY_ERROR", None, None, FailureType.bank_error),
    ("BAD_REQUEST_ERROR", "payment_failed", "Payment processing failed", FailureType.unknown),
])
def test_rules(code, reason, text, expected):
    assert diagnose(code, reason, text)[0] == expected


def test_every_new_case_is_diagnosed_once():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        db.add(merchant)
        db.commit()
        created = simulate(db, merchant, count=100, seed=1)["case_created"]

        assert sum(diagnose_pending(db).values()) == created
        assert sum(diagnose_pending(db).values()) == 0
        assert all(c.status == CaseStatus.diagnosed and c.failure_type for c in db.scalars(select(Case)))
        logs = db.scalars(select(AuditLog).where(AuditLog.stage == AuditStage.diagnosis)).all()
        assert len(logs) == created
