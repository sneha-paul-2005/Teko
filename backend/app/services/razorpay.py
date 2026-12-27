"""Razorpay payment links.

Check your keys by creating a Rs. 1 test link:
    python -m app.services.razorpay
"""
import sys
import uuid

import httpx

from app.core.config import settings

URL = "https://api.razorpay.com/v1/payment_links"


class RazorpayUnavailable(Exception):
    """Wrong keys, network problem or API error. The link can be created later."""


def configured() -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret)


def _post(url: str, **kwargs) -> httpx.Response:
    # IPv4 only, for networks where IPv6 is broken
    with httpx.Client(transport=httpx.HTTPTransport(local_address="0.0.0.0")) as client:
        return client.post(url, **kwargs)


def create_payment_link(amount: int, currency: str, description: str, reference_id: str,
                        notes: dict) -> str:
    """Returns the link's web address. Razorpay does not message anyone: our email carries the link."""
    if not settings.razorpay_key_id.startswith("rzp_test_") and settings.email_mode != "live":
        raise RazorpayUnavailable("Live keys are only allowed when EMAIL_MODE=live")
    try:
        response = _post(URL, auth=(settings.razorpay_key_id, settings.razorpay_key_secret), timeout=30, json={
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
