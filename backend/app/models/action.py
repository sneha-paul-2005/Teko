import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import ActionStatus, ActionType
from app.models.mixins import CreatedAtMixin, IdMixin, enum_column


class Action(IdMixin, CreatedAtMixin, Base):
    """Something Teko does (or will do) for a case: retry, email, payment link, escalate."""

    __tablename__ = "actions"
    __table_args__ = (Index("ix_actions_status_scheduled", "status", "scheduled_for"),)

    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id"), index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("cases.id"), index=True)

    action_type: Mapped[ActionType] = enum_column(ActionType)
    status: Mapped[ActionStatus] = enum_column(ActionStatus, default=ActionStatus.scheduled)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detail: Mapped[dict | None] = mapped_column(JSON)  # e.g. email subject, payment link URL, error message
