"""Security helpers. API keys and secret encryption are added in later steps."""
import hashlib
import hmac


def sign_payload(body: bytes, secret: str) -> str:
    """HMAC-SHA256 of the exact request bytes, which is how Razorpay signs webhooks."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    # compare_digest takes the same time for right and wrong guesses (stops timing attacks)
    return hmac.compare_digest(sign_payload(body, secret).encode(), signature.encode())
