"""Razorpay payment links.

Check your keys by creating a Rs. 1 test link:
    python -m app.services.razorpay
"""
import sys
import uuid

import httpx

from app.core.config import settings
from app.core.security import decrypt

URL = "https://api.razorpay.com/v1/payment_links"


class RazorpayUnavailable(Exception):
    """Wrong keys, network problem or API error. The link can be created later."""


def configured() -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret)


def keys_for(merchant) -> tuple[str, str] | None:
    """A merchant's own keys, so money reaches their account. The .env keys are for local testing only."""
    if merchant.gateway_key_id and merchant.gateway_key_secret_enc:
        secret = decrypt(merchant.gateway_key_secret_enc, settings.secret_key)
        if not secret:
            raise RazorpayUnavailable("Saved Razorpay secret is unreadable. Enter it again in Settings.")
        return merchant.gateway_key_id, secret
    if settings.environment == "development" and configured():
        return settings.razorpay_key_id, settings.razorpay_key_secret
    return None


def _post(url: str, **kwargs) -> httpx.Response:
    # IPv4 only, for networks where IPv6 is broken
    with httpx.Client(transport=httpx.HTTPTransport(local_address="0.0.0.0")) as client:
        return client.post(url, **kwargs)


def create_payment_link(amount: int, currency: str, description: str, reference_id: str,
                        notes: dict, keys: tuple[str, str] | None = None) -> str:
    """Returns the link's web address. Razorpay does not message anyone: our email carries the link."""
    key_id, key_secret = keys or (settings.razorpay_key_id, settings.razorpay_key_secret)
    if not key_id.startswith("rzp_test_") and settings.email_mode != "live":
        raise RazorpayUnavailable("Live keys are only allowed when EMAIL_MODE=live")
    try:
        response = _post(URL, auth=(key_id, key_secret), timeout=30, json={
            "amount": amount, "currency": currency, "description": description[:200],
            "reference_id": reference_id, "notes": notes,
            "notify": {"sms": False, "email": False}, "reminder_enable": False,
        })
        response.raise_for_status()
        return response.json()["short_url"]
    except httpx.HTTPStatusError as error:
        raise RazorpayUnavailable(f"Razorpay returned {error.response.status_code}: "
                                  f"{error.response.text[:200]}") from error
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise RazorpayUnavailable(f"Razorpay request failed: {type(error).__name__}") from error


if __name__ == "__main__":
    if not configured():
        sys.exit("Add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET to .env first")
    try:
        print(create_payment_link(100, "INR", "Teko test link", uuid.uuid4().hex, {}))
    except RazorpayUnavailable as problem:
        sys.exit(f"Failed. {problem}")
