import json

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base
from app.models import Case, Merchant
from app.models.enums import FailureType
from app.pipeline.diagnosis import diagnose_pending, diagnose_unknown_with_ai
from app.services import llm
from app.simulator.generate_failures import simulate


def fake_gemini(monkeypatch, answer: str, status: int = 200) -> list:
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs)
        return httpx.Response(status, request=httpx.Request("POST", url),
                              json={"candidates": [{"content": {"parts": [{"text": answer}]}}]})

    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(llm, "_post", post)
    return calls


@pytest.mark.parametrize("answer", ["not json", "[]", '{"failure_type": "refund_the_customer"}',
                                    '{"failure_type": "abandoned"}'])
def test_bad_answers_become_unknown(monkeypatch, answer):
    fake_gemini(monkeypatch, answer)
    assert llm.classify_failure("X", None, "text")[0] == FailureType.unknown


def test_rate_limit_is_reported(monkeypatch):
    fake_gemini(monkeypatch, "", status=429)
    with pytest.raises(llm.LLMUnavailable):
        llm.classify_failure("X", None, "text")


def test_personal_data_is_removed():
    assert llm.redact("mail a@b.com or +91 98765 43210") == "mail [email] or [number]"


def test_each_unknown_case_is_asked_once(monkeypatch):
    calls = fake_gemini(monkeypatch, json.dumps({"failure_type": "bank_error", "explanation": "ok"}))
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        merchant = Merchant(name="Demo", email="a@b.com", password_hash="x")
        db.add(merchant)
        db.commit()
        simulate(db, merchant, count=150, seed=1)
        unknown = diagnose_pending(db)["unknown"]

        assert sum(diagnose_unknown_with_ai(db).values()) == unknown > 0
        assert len(calls) < unknown  # identical errors share a request
        assert sum(diagnose_unknown_with_ai(db).values()) == 0
        assert not db.scalars(select(Case).where(Case.failure_type == FailureType.unknown)).all()
