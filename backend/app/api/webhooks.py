"""Razorpay webhook endpoint: check the signature, then hand the event to ingestion."""
import hashlib
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decrypt, verify_signature
from app.models import Merchant
from app.services.ingestion import ingest_razorpay_event

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


async def raw_body(request: Request) -> bytes:
    return await request.body()


@router.post("/razorpay/{merchant_id}")
def razorpay_webhook(
    merchant_id: uuid.UUID,
    body: bytes = Depends(raw_body),
    x_razorpay_signature: str = Header(default=""),
    x_razorpay_event_id: str = Header(default=""),
    db: Session = Depends(get_db),
):
    merchant = db.get(Merchant, merchant_id)
    if not merchant or not merchant.is_active:
        raise HTTPException(404, "Unknown merchant")

    if merchant.gateway_webhook_secret_enc:
        secret = decrypt(merchant.gateway_webhook_secret_enc, settings.secret_key)
    else:  # the shared .env secret is only for local testing, never for a live server
        secret = settings.razorpay_webhook_secret if settings.environment == "development" else ""
    if not secret:
        raise HTTPException(503, "Webhook secret is not configured")
    if not verify_signature(body, x_razorpay_signature, secret):
        raise HTTPException(400, "Invalid signature")

    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(400, "Body is not valid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Body must be a JSON object")

    event_id = x_razorpay_event_id[:200] or hashlib.sha256(body).hexdigest()
    return ingest_razorpay_event(db, merchant, event_id, payload)
