import pytest

from app.core import limits
from app.core.config import settings


@pytest.fixture(autouse=True)
def no_outside_calls(monkeypatch):
    """Tests must never send real email or call the AI, whatever is in .env."""
    limits.hits.clear()
    monkeypatch.setattr(settings, "allow_signup", True)
    monkeypatch.setattr(settings, "email_mode", "simulate")
    monkeypatch.setattr(settings, "email_api_key", "")
    monkeypatch.setattr(settings, "secret_key", "test-secret-key-that-is-long-enough-123")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "razorpay_key_id", "")
    monkeypatch.setattr(settings, "razorpay_key_secret", "")
