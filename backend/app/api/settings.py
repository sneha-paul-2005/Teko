"""A merchant's own settings: recovery rules, webhook secret and API key."""
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import current_merchant, signing_secret
from app.core.config import settings
from app.core.database import get_db
from app.core.security import encrypt, hash_api_key
from app.models import Merchant
from app.models.merchant import DEFAULT_POLICY

router = APIRouter(prefix="/settings", tags=["settings"])


class Update(BaseModel):
    max_retries: int = Field(ge=0, le=10)
    cooldown_hours: int = Field(ge=1, le=168)
    escalate_above_amount: int = Field(ge=100, le=10**11)  # paise
    webhook_secret: str | None = Field(None, min_length=8, max_length=200)  # write only
    razorpay_key_id: str | None = Field(None, pattern=r"^rzp_(test|live)_\w+$", max_length=100)
    razorpay_key_secret: str | None = Field(None, min_length=8, max_length=200)  # write only


def view(merchant: Merchant) -> dict:
    return {**DEFAULT_POLICY, **(merchant.policy or {}),
            "webhook_url": f"{settings.public_url}/webhooks/razorpay/{merchant.id}",
            "has_webhook_secret": bool(merchant.gateway_webhook_secret_enc),
            "razorpay_key_id": merchant.gateway_key_id,
            "has_razorpay_secret": bool(merchant.gateway_key_secret_enc),
            "api_key_prefix": merchant.api_key_prefix}


@router.get("")
def read(merchant: Merchant = Depends(current_merchant)):
    return view(merchant)


@router.put("")
def update(data: Update, merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    merchant.policy = data.model_dump(
        include={"max_retries", "cooldown_hours", "escalate_above_amount"})
    # A new key ID without its secret would not work with the old secret
    if data.razorpay_key_id and data.razorpay_key_id != merchant.gateway_key_id and not data.razorpay_key_secret:
        raise HTTPException(422, "Enter the key secret together with a new key ID")
    if data.razorpay_key_id:
        merchant.gateway_key_id = data.razorpay_key_id
    if data.razorpay_key_secret:
        merchant.gateway_key_secret_enc = encrypt(data.razorpay_key_secret, signing_secret())
    if data.webhook_secret:
        merchant.gateway_webhook_secret_enc = encrypt(data.webhook_secret, signing_secret())
    db.commit()
    return view(merchant)


@router.post("/api-key")
def new_api_key(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    """Replaces any old key. The full key is shown only this once; we keep a hash."""
    prefix = secrets.token_hex(6)
    key = f"tk_{prefix}_{secrets.token_hex(24)}"
    merchant.api_key_prefix, merchant.api_key_hash = prefix, hash_api_key(key)
    db.commit()
    return {"api_key": key}
