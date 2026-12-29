"""Writes and sends recovery emails.

EMAIL_MODE (in .env) decides what really happens:
    simulate  nothing is sent (the default)
    test      every email goes to EMAIL_TEST_TO instead of the customer, up to EMAIL_DAILY_LIMIT
    live      emails go to customers

Send yourself one sample email (mode must be test):
    python -m app.services.email
"""
import re
import smtplib
import sys
import uuid
from email.message import EmailMessage

import httpx

from app.core.config import settings
from app.core.security import sign_payload
from app.models.enums import FailureType
from app.services.llm import LLMUnavailable, generate_text

# Used when the AI is off, unavailable or writes something we do not accept.
FALLBACKS = {
    FailureType.insufficient_funds: "Your recent payment did not go through. You can try again whenever it suits you.",
    FailureType.card_declined: "Your card was declined. You may want to try a different payment method.",
    FailureType.expired_card: "It looks like your card has expired. Another card or UPI should work.",
    FailureType.bank_error: "There was a temporary bank problem with your payment. Trying again usually works.",
}
DEFAULT_TEXT = "Your recent payment did not go through. You can try again when you are ready."
BANNED = re.compile(r"http|www\.|@|<|>|\d|discount|refund|cashback|offer|free|urgent|legal", re.IGNORECASE)
_cache: dict = {}


class EmailUnavailable(Exception):
    """Wrong settings, login or network problem. The email can be sent later."""


def intro_text(failure_type: FailureType, merchant_name: str) -> str:
    """One friendly paragraph. No customer data is sent to the AI."""
    key = (failure_type, merchant_name)
    if key in _cache:
        return _cache[key]
    fallback = FALLBACKS.get(failure_type, DEFAULT_TEXT)
    try:
        text = generate_text(
            "Write at most two short, polite sentences for an email telling a customer that their "
            f"payment to a shop did not go through. Cause: {failure_type.value}. "
            "No greeting, sign-off, links, numbers, offers or promises. Plain text only.")
    except LLMUnavailable:
        return fallback  # not cached, so the AI is tried again next time
    text = " ".join(text.split())
    _cache[key] = text if 20 <= len(text) <= 300 and not BANNED.search(text) else fallback
    return _cache[key]


def unsubscribe_token(customer_id: uuid.UUID) -> str:
    return sign_payload(f"unsubscribe:{customer_id}".encode(), settings.secret_key)


def build_email(to: str, merchant_name: str, amount: int, failure_type: FailureType,
                customer_id: uuid.UUID, payment_url: str | None = None) -> EmailMessage:
    merchant_name = " ".join(merchant_name.split())
    action = (f"Pay securely here: {payment_url}" if payment_url
              else f"Please visit {merchant_name} to complete your payment.")
    opt_out = f"{settings.public_url}/unsubscribe/{customer_id}/{unsubscribe_token(customer_id)}"

    message = EmailMessage()
    message["Subject"] = f"Your payment to {merchant_name} did not go through"
    message["From"] = settings.email_from
    message["To"] = to
    message.set_content(
        f"Hello,\n\n{intro_text(failure_type, merchant_name)}\n\n"
        f"Amount: Rs. {amount / 100:,.2f}\n{action}\n\n{merchant_name}\n\n"
        f"Stop these reminders: {opt_out}\n")
    return message


def _send_by_api(message: EmailMessage) -> None:
    """Brevo over HTTPS, for hosts that block the normal email ports (such as Render's free plan)."""
    try:
        response = httpx.post("https://api.brevo.com/v3/smtp/email", timeout=30,
                              headers={"api-key": settings.email_api_key},
                              json={"sender": {"email": settings.email_from},
                                    "to": [{"email": message["To"]}], "subject": message["Subject"],
                                    "textContent": message.get_content()})
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise EmailUnavailable(f"Brevo returned {error.response.status_code}: "
                               f"{error.response.text[:200]}") from error
    except httpx.HTTPError as error:
        raise EmailUnavailable(f"Could not reach Brevo: {type(error).__name__}") from error


def send(message: EmailMessage) -> None:
    if settings.email_api_key:
        return _send_by_api(message)
    password = settings.email_app_password.replace(" ", "")
    if not password:
        raise EmailUnavailable("EMAIL_APP_PASSWORD is empty")
    try:
        # source_address forces IPv4, for networks where IPv6 is broken
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30,
                              source_address=("0.0.0.0", 0)) as server:
            server.login(settings.email_from, password)
            server.send_message(message)
    except smtplib.SMTPRecipientsRefused:
        raise  # this address is bad: a person should look at the case
    except (smtplib.SMTPException, OSError) as error:
        raise EmailUnavailable(f"{type(error).__name__}: {str(error)[:200]}") from error


if __name__ == "__main__":
    if settings.email_mode != "test" or not settings.email_test_to:
        sys.exit("Set EMAIL_MODE=test and EMAIL_TEST_TO in .env first")
    sample = build_email(settings.email_test_to, "Demo Store", 49900,
                         FailureType.insufficient_funds, uuid.uuid4())
    try:
        send(sample)
    except EmailUnavailable as problem:
        sys.exit(f"Not sent. {problem}")
    print(f"Sent a sample email to {settings.email_test_to}")
