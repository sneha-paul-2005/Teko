import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import CaseKind, CaseStatus, FailureType
from app.models.mixins import CreatedAtMixin, IdMixin, enum_column, utcnow


class Case(IdMixin, CreatedAtMixin, Base):
    """One recovery effort. It moves through the lifecycle: received -> diagnosed -> decided -> acted -> resolved/escalated/closed."""

    __tablename__ = "cases"
    __table_args__ = (
        Index("ix_cases_merchant_status", "merchant_id", "status"),
        Index("ix_cases_next_action_at", "next_action_at"),
    )

    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id"), index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("customers.id"), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("payments.id"), index=True)

    kind: Mapped[CaseKind] = enum_column(CaseKind)
    status: Mapped[CaseStatus] = enum_column(CaseStatus, default=CaseStatus.received)
    failure_type: Mapped[FailureType | None] = enum_column(FailureType, nullable=True)  # set by diagnosis

    currency: Mapped[str] = mapped_column(String(3), default="INR")
    amount_at_risk: Mapped[int] = mapped_column(BigInteger)
    amount_recovered: Mapped[int] = mapped_column(BigInteger, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)

    next_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # when the scheduler should act next
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
