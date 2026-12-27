"""Pretends a customer paid: sends a signed payment_link.paid event for the latest contacted case.
Run (with the API running): python -m app.scripts.send_test_payment
"""
import json
import sys
import uuid

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import sign_payload
from app.models import Case
from app.models.enums import CaseStatus

if not settings.razorpay_webhook_secret:
    sys.exit("RAZORPAY_WEBHOOK_SECRET is empty. Add it to your .env file.")
with SessionLocal() as db:
    case = db.scalar(select(Case).where(Case.status == CaseStatus.acted)
                     .order_by(Case.updated_at.desc()).limit(1))
if not case:
    sys.exit("No contacted case found")

body = json.dumps({"event": "payment_link.paid", "payload": {
    "payment_link": {"entity": {"amount_paid": case.amount_at_risk, "notes": {"case_id": str(case.id)}}},
    "payment": {"entity": {"id": f"pay_{uuid.uuid4().hex[:14]}"}},
}}).encode()
response = httpx.post(f"http://localhost:8000/webhooks/razorpay/{case.merchant_id}", content=body, headers={
    "X-Razorpay-Signature": sign_payload(body, settings.razorpay_webhook_secret),
    "X-Razorpay-Event-Id": f"evt_{uuid.uuid4().hex[:14]}",
})
print(f"{response.status_code} {response.text}")
print(f"See its history: python -m app.pipeline.auditor {case.id}")
