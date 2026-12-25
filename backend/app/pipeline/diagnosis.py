"""Stage 1, diagnosis: work out why a payment failed, using fixed rules on the gateway's error details.

Run from the backend folder:
    python -m app.pipeline.diagnosis
"""
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import AuditLog, Case, Payment
from app.models.enums import AuditActor, AuditStage, CaseStatus, FailureType

# The gateway's error_reason is the clearest signal, so it is checked first.
REASONS = {
    "insufficient_funds": FailureType.insufficient_funds,
    "card_expired": FailureType.expired_card,
    "payment_declined": FailureType.card_declined,
    "bank_technical_error": FailureType.bank_error,
    "gateway_technical_error": FailureType.bank_error,
    "payment_timed_out": FailureType.bank_error,
}

# Backup when the reason is missing or unfamiliar: look for words in the description.
KEYWORDS = [
    (("insufficient funds", "insufficient balance"), FailureType.insufficient_funds),
    (("expired card", "card has expired"), FailureType.expired_card),
    (("declined",), FailureType.card_declined),
    (("timed out", "temporary", "network"), FailureType.bank_error),
]


def diagnose(error_code: str | None, error_reason: str | None,
             description: str | None) -> tuple[FailureType, str]:
    """Returns the failure type and a plain-language explanation."""
    if error_reason in REASONS:
        return REASONS[error_reason], f"Gateway reason was '{error_reason}'"

    text = (description or "").lower()
    for words, failure_type in KEYWORDS:
        for word in words:
            if word in text:
                return failure_type, f"Error description mentions '{word}'"

    if error_code in ("GATEWAY_ERROR", "SERVER_ERROR"):
        return FailureType.bank_error, f"Error code {error_code} points to a problem on the gateway or bank side"

    return FailureType.unknown, "No rule matched the error details"


def diagnose_case(db: Session, case: Case) -> FailureType:
    # Use the latest attempt. Its details were recorded in the audit log at ingestion.
    latest = db.scalar(
        select(AuditLog)
        .where(AuditLog.case_id == case.id, AuditLog.stage == AuditStage.ingestion)
        .order_by(AuditLog.created_at.desc())
        .limit(1)
    )
    details = (latest.details if latest else None) or {}

    query = select(Payment).where(Payment.merchant_id == case.merchant_id)
    if details.get("payment_id"):
        query = query.where(Payment.gateway_payment_id == details["payment_id"])
    else:
        query = query.where(Payment.id == case.payment_id)
    payment = db.scalar(query)

    failure_type, reason = diagnose(
        payment.error_code if payment else None,
        details.get("error_reason"),
        payment.error_description if payment else None,
    )
    case.failure_type = failure_type
    case.status = CaseStatus.diagnosed
    db.add(AuditLog(merchant_id=case.merchant_id, case_id=case.id, stage=AuditStage.diagnosis,
                    actor=AuditActor.rules, decision=failure_type.value, reason=reason))
    return failure_type


def diagnose_pending(db: Session) -> Counter:
    """Diagnoses every new case. Running it again does nothing to cases already diagnosed."""
    results: Counter = Counter()
    for case in db.scalars(select(Case).where(Case.status == CaseStatus.received)).all():
        results[diagnose_case(db, case).value] += 1
    db.commit()
    return results


if __name__ == "__main__":
    with SessionLocal() as session:
        counts = diagnose_pending(session)
    print(f"Diagnosed {sum(counts.values())} cases")
    for name, number in counts.most_common():
        print(f"  {name}: {number}")
