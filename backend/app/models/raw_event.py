import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import IdMixin, utcnow


class RawEvent(IdMixin, Base):
    """Every incoming webhook or API event, saved as received. The unique key stops duplicates (idempotency)."""

    __tablename__ = "events_raw"
    __table_args__ = (UniqueConstraint("source", "event_id", name="uq_event_source_event_id"),)

    merchant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("merchants.id"), index=True)
    source: Mapped[str] = mapped_column(String(32))        # razorpay, api, simulator
    event_id: Mapped[str] = mapped_column(String(255))     # the sender's unique event ID
    event_type: Mapped[str] = mapped_column(String(100))   # e.g. payment.failed
    payload: Mapped[dict] = mapped_column(JSON)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
