from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_token, sign_payload
from app.main import app
from app.models import Merchant

EVENT = {"event_id": "e1", "type": "payment_failed", "payment_id": "p1", "order_id": "o1",
         "amount": 49900, "email": "buyer@example.com"}
RULES = {"max_retries": 2, "cooldown_hours": 12, "escalate_above_amount": 500000,
         "webhook_secret": "merchant-own-secret"}


def test_api_key_settings_and_events():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        merchant = Merchant(name="Shop", email="s@x.com", password_hash="x")
        db.add(merchant)
        db.commit()
        app.dependency_overrides[get_db] = lambda: db
        client = TestClient(app)
        login = {"Authorization": f"Bearer {create_token(merchant.id, settings.secret_key)}"}

        old = client.post("/settings/api-key", headers=login).json()["api_key"]
        key = client.post("/settings/api-key", headers=login).json()["api_key"]
        assert key not in merchant.api_key_hash
        assert client.post("/v1/events", json=EVENT, headers={"X-API-Key": old}).status_code == 401

        send = lambda event: client.post("/v1/events", json=event, headers={"X-API-Key": key}).json()
        assert send(EVENT)["status"] == "case_created"
        assert send(EVENT)["status"] == "duplicate"
        assert send({**EVENT, "event_id": "e2", "type": "payment_succeeded", "payment_id": "p2"})["status"] == "resolved"

        saved = client.put("/settings", json=RULES, headers=login).json()
        assert saved["max_retries"] == 2 and "merchant-own-secret" not in str(saved)
        assert merchant.gateway_webhook_secret_enc != "merchant-own-secret"
        body = b'{"event": "other"}'
        hook = client.post(f"/webhooks/razorpay/{merchant.id}", content=body, headers={
            "X-Razorpay-Signature": sign_payload(body, "merchant-own-secret")})
        assert hook.status_code == 200
    app.dependency_overrides.clear()
