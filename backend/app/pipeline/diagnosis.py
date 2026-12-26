"""Stage 1, diagnosis: work out why a payment failed, fixed rules first, then AI for unclear cases.

Run from the backend folder:
    python -m app.pipeline.diagnosis
"""
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import AuditLog, Case, Payment
from app.models.enums import AuditActor, AuditStage, CaseStatus, FailureType
from app.services.llm import LLMUnavailable, classify_failure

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


def _error_details(db: Session, case: Case) -> tuple[str | None, str | None, str | None]:
    """Error code, reason and description of the latest attempt."""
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
    return (payment.error_code if payment else None,
            details.get("error_reason"),
            payment.error_description if payment else None)


def diagnose_case(db: Session, case: Case) -> FailureType:
    failure_type, reason = diagnose(*_error_details(db, case))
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


def diagnose_unknown_with_ai(db: Session) -> Counter:
    """Asks the AI about cases the rules could not explain. Each case is asked about only once."""
    asked = select(AuditLog.case_id).where(
        AuditLog.stage == AuditStage.diagnosis, AuditLog.actor == AuditActor.llm,
        AuditLog.case_id.is_not(None))
    cases = db.scalars(select(Case).where(
        Case.status == CaseStatus.diagnosed, Case.failure_type == FailureType.unknown,
        Case.id.not_in(asked))).all()

    answers: dict = {}  # identical errors need only one request (saves the free quota)
    results: Counter = Counter()
    for case in cases:
        error = _error_details(db, case)
        if error not in answers:
            print(f"Asking Gemini (request {len(answers) + 1})...", flush=True)
            try:
                answers[error] = classify_failure(*error)
            except LLMUnavailable as problem:
                print(f"AI step stopped, run again later. {problem}")
                break
        failure_type, explanation = answers[error]
        case.failure_type = failure_type
        db.add(AuditLog(merchant_id=case.merchant_id, case_id=case.id, stage=AuditStage.diagnosis,
                        actor=AuditActor.llm, decision=failure_type.value, reason=explanation,
                        details={"model": settings.gemini_model}))
        db.commit()
        results[failure_type.value] += 1
    return results


if __name__ == "__main__":
    with SessionLocal() as session:
        by_rules = diagnose_pending(session)
        by_ai = diagnose_unknown_with_ai(session)
    for title, counts in (("Rules diagnosed", by_rules), ("AI looked at", by_ai)):
        print(f"{title} {sum(counts.values())} cases")
        for name, number in counts.most_common():
            print(f"  {name}: {number}")
