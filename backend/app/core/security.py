"""Security helpers: webhook signatures, password hashing and login tokens."""
import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.fernet import Fernet, InvalidToken


def sign_payload(body: bytes, secret: str) -> str:
    """HMAC-SHA256 of the exact request bytes, which is how Razorpay signs webhooks."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    # compare_digest takes the same time for right and wrong guesses (stops timing attacks)
    return hmac.compare_digest(sign_payload(body, secret).encode(), signature.encode())


# scrypt is deliberately slow and memory-hungry, which makes guessing passwords expensive
SCRYPT = {"n": 2**14, "r": 8, "p": 1}
TOKEN_HOURS = 12


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)  # a different salt for every password
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, salt, digest = stored.split("$")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **SCRYPT)
    except ValueError:
        return False
    return kind == "scrypt" and hmac.compare_digest(actual.hex(), digest)


def create_token(merchant_id: uuid.UUID, secret: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": str(merchant_id), "exp": expires}, secret, algorithm="HS256")


def read_token(token: str, secret: str) -> uuid.UUID | None:
    """Returns the merchant ID, or None if the token is forged, expired or broken."""
    try:
        data = jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["sub", "exp"]})
        return uuid.UUID(data["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def _box(secret_key: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret_key.encode()).digest()))


def encrypt(value: str, secret_key: str) -> str:
    """For secrets we must read back later. Changing SECRET_KEY makes old values unreadable."""
    return _box(secret_key).encrypt(value.encode()).decode()


def decrypt(value: str, secret_key: str) -> str:
    try:
        return _box(secret_key).decrypt(value.encode()).decode()
    except InvalidToken:
        return ""


def hash_api_key(key: str) -> str:
    # API keys are long and random, so a fast hash is safe (unlike passwords)
    return hashlib.sha256(key.encode()).hexdigest()
