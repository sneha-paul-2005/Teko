"""A merchant's own settings: recovery rules, webhook secret and API key."""
import secrets

from fastapi import APIRouter, Depends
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


def view(merchant: Merchant) -> dict:
    return {**DEFAULT_POLICY, **(merchant.policy or {}),
            "webhook_url": f"{settings.public_url}/webhooks/razorpay/{merchant.id}",
            "has_webhook_secret": bool(merchant.gateway_webhook_secret_enc),
            "api_key_prefix": merchant.api_key_prefix}


@router.get("")
def read(merchant: Merchant = Depends(current_merchant)):
    return view(merchant)


@router.put("")
def update(data: Update, merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    merchant.policy = data.model_dump(exclude={"webhook_secret"})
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
