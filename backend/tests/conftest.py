import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def no_outside_calls(monkeypatch):
    """Tests must never send real email or call the AI, whatever is in .env."""
    monkeypatch.setattr(settings, "email_mode", "simulate")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "razorpay_key_id", "")
    monkeypatch.setattr(settings, "razorpay_key_secret", "")
