"""Sends a signed fake payment.failed event to the running API.
Run: python -m app.scripts.send_test_webhook <merchant_id>
"""
import json
import sys
import uuid

import httpx

from app.core.config import settings
from app.core.security import sign_payload

if len(sys.argv) != 2:
    sys.exit("Usage: python -m app.scripts.send_test_webhook <merchant_id>")
if not settings.razorpay_webhook_secret:
    sys.exit("RAZORPAY_WEBHOOK_SECRET is empty. Add it to your .env file.")

tag = uuid.uuid4().hex[:10]
body = json.dumps({
    "event": "payment.failed",
    "payload": {"payment": {"entity": {
        "id": f"pay_{tag}", "order_id": f"order_{tag}", "amount": 49900, "currency": "INR",
        "method": "card", "email": "buyer@example.com",
        "error_code": "BAD_REQUEST_ERROR", "error_description": "Payment failed: insufficient funds",
    }}},
}).encode()
headers = {
    "Content-Type": "application/json",
    "X-Razorpay-Signature": sign_payload(body, settings.razorpay_webhook_secret),
    "X-Razorpay-Event-Id": f"evt_{tag}",
}
url = f"http://localhost:8000/webhooks/razorpay/{sys.argv[1]}"

for attempt in ("First send", "Same event again"):
    response = httpx.post(url, content=body, headers=headers)
    print(f"{attempt}: {response.status_code} {response.text}")
