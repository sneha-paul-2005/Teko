"""Failure simulator: generates realistic fake failed payments and feeds them through real ingestion.

Run from the backend folder:
    python -m app.simulator.generate_failures <merchant_id> --count 300
"""
import argparse
import random
import uuid
from collections import Counter

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import Merchant
from app.services.ingestion import ingest_razorpay_event

# (weight, method, error_code, error_reason, description), in the style of Razorpay errors
SCENARIOS = [
    (30, "upi", "BAD_REQUEST_ERROR", "insufficient_funds", "Insufficient balance in the account"),
    (20, "card", "BAD_REQUEST_ERROR", "payment_declined", "The card was declined by the issuing bank"),
    (20, "netbanking", "GATEWAY_ERROR", "bank_technical_error", "The bank is facing a temporary problem"),
    (10, "upi", "GATEWAY_ERROR", "payment_timed_out", "The payment timed out on the network"),
    (10, "card", "BAD_REQUEST_ERROR", "card_expired", "The card has expired"),
    (10, "card", "BAD_REQUEST_ERROR", "payment_failed", "Payment processing failed"),  # unclear on purpose
    # Vague reason but a telling description: the fixed rules miss these, so the AI step gets them.
    (3, "upi", "BAD_REQUEST_ERROR", "payment_failed", "Not enough money in the account for this purchase"),
    (3, "card", "BAD_REQUEST_ERROR", "payment_failed", "The validity date on this card is already over"),
    (3, "card", "BAD_REQUEST_ERROR", "payment_failed", "The issuing bank refused to approve this transaction"),
    (3, "netbanking", "BAD_REQUEST_ERROR", "payment_failed", "The bank's server did not respond"),
]
AMOUNTS = [19900, 49900, 99900, 149900, 299900, 499900, 1499900, 2500000]  # paise
AMOUNT_WEIGHTS = [15, 25, 20, 15, 10, 8, 5, 2]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:14]}"


def _event(rng: random.Random, order_id: str, amount: int, customer: int) -> dict:
    _, method, code, reason, description = rng.choices(SCENARIOS, weights=[s[0] for s in SCENARIOS])[0]
    return {"event": "payment.failed", "payload": {"payment": {"entity": {
        "id": _new_id("pay"), "order_id": order_id, "amount": amount, "currency": "INR",
        "method": method, "customer_id": f"cust_sim_{customer}",
        "email": f"customer{customer}@example.com",  # example.com never delivers to a real person
        "error_code": code, "error_reason": reason, "error_description": description,
    }}}}


def simulate(db: Session, merchant: Merchant, count: int, seed: int | None = None) -> Counter:
    """Sends `count` events. Some are repeats or second attempts, as happens in real life."""
    rng = random.Random(seed)
    sent: list[tuple[str, dict]] = []
    results: Counter = Counter()

    for _ in range(count):
        roll = rng.random()
        if sent and roll < 0.05:  # gateway delivers the same event twice
            event_id, payload = rng.choice(sent)
        else:
            event_id = _new_id("evt")
            if sent and roll < 0.15:  # customer tries the same order again
                old = rng.choice(sent)[1]["payload"]["payment"]["entity"]
                number = int(old["customer_id"].rsplit("_", 1)[1])
                payload = _event(rng, old["order_id"], old["amount"], number)
            else:
                amount = rng.choices(AMOUNTS, weights=AMOUNT_WEIGHTS)[0]
                payload = _event(rng, _new_id("order"), amount, rng.randint(1, 80))
            sent.append((event_id, payload))

        outcome = ingest_razorpay_event(db, merchant, event_id, payload, source="simulator")
        results[outcome["status"]] += 1

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate fake failed payments")
    parser.add_argument("merchant_id", type=uuid.UUID)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, help="repeat the same mix of failures")
    args = parser.parse_args()

    with SessionLocal() as db:
        merchant = db.get(Merchant, args.merchant_id)
        if not merchant:
            raise SystemExit("No merchant with that ID")
        results = simulate(db, merchant, args.count, args.seed)

    print(f"Sent {args.count} events")
    for status, number in sorted(results.items()):
        print(f"  {status}: {number}")


if __name__ == "__main__":
    main()
