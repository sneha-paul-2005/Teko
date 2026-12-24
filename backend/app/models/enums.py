"""Fixed sets of values used across the database. Stored as plain text so they are easy to read and extend."""
import enum


class CaseKind(str, enum.Enum):
    failed_payment = "failed_payment"
    abandoned_checkout = "abandoned_checkout"
    subscription_failure = "subscription_failure"


class CaseStatus(str, enum.Enum):
    received = "received"
    diagnosed = "diagnosed"
    decided = "decided"
    acted = "acted"
    resolved = "resolved"      # customer paid
    escalated = "escalated"    # needs a human
    closed = "closed"          # retry cap reached, gave up


class FailureType(str, enum.Enum):
    insufficient_funds = "insufficient_funds"
    card_declined = "card_declined"
    bank_error = "bank_error"            # temporary bank or network problem
    expired_card = "expired_card"
    abandoned = "abandoned"
    subscription_renewal = "subscription_renewal"
    unknown = "unknown"


class PaymentStatus(str, enum.Enum):
    pending = "pending"
    failed = "failed"
    succeeded = "succeeded"


class ActionType(str, enum.Enum):
    retry_payment = "retry_payment"
    send_email = "send_email"
    create_payment_link = "create_payment_link"
    escalate = "escalate"


class ActionStatus(str, enum.Enum):
    scheduled = "scheduled"
    done = "done"
    failed = "failed"
    cancelled = "cancelled"


class AuditStage(str, enum.Enum):
    ingestion = "ingestion"
    diagnosis = "diagnosis"
    policy = "policy"
    action = "action"
    human = "human"
    system = "system"


class AuditActor(str, enum.Enum):
    rules = "rules"
    llm = "llm"
    system = "system"
    human = "human"
