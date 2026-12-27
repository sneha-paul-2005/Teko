"""Public events API: any website's server can report failed and successful payments with an API key."""
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_api_key
from app.models import Merchant
from app.services.ingestion import ingest_razorpay_event

router = APIRouter(prefix="/v1", tags=["events"])


class Event(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)   # yours; sending it twice is safe
    type: Literal["payment_failed", "payment_succeeded"]
    payment_id: str = Field(min_length=1, max_length=100)
    order_id: str | None = Field(None, max_length=100)
    amount: int = Field(gt=0, le=10**11)                  # paise
    currency: str = Field("INR", min_length=3, max_length=3)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=20)
    method: str | None = Field(None, max_length=32)
    error_code: str | None = Field(None, max_length=100)
    error_reason: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=500)


def api_merchant(x_api_key: str = Header(default=""), db: Session = Depends(get_db)) -> Merchant:
    parts = x_api_key.split("_")
    merchant = None
    if len(parts) == 3:
        merchant = db.scalar(select(Merchant).where(Merchant.api_key_prefix == parts[1]))
    if not (merchant and merchant.is_active and merchant.api_key_hash
            and secrets.compare_digest(merchant.api_key_hash, hash_api_key(x_api_key))):
        raise HTTPException(401, "Invalid API key")
    return merchant


@router.post("/events")
def receive_event(event: Event, merchant: Merchant = Depends(api_merchant), db: Session = Depends(get_db)):
    entity = {"id": event.payment_id, "order_id": event.order_id, "amount": event.amount,
              "currency": event.currency.upper(), "email": event.email, "contact": event.phone,
              "method": event.method, "error_code": event.error_code,
              "error_reason": event.error_reason, "error_description": event.description}
    name = "payment.failed" if event.type == "payment_failed" else "payment.captured"
    payload = {"event": name, "payload": {"payment": {"entity": entity}}}
    return ingest_razorpay_event(db, merchant, event.event_id, payload, source="api")
