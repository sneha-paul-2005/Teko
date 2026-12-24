import uuid

from sqlalchemy import JSON, ForeignKey, Index, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import AuditActor, AuditStage
from app.models.mixins import CreatedAtMixin, IdMixin, enum_column


class AuditLog(IdMixin, CreatedAtMixin, Base):
    """Append-only record of every decision and why. Never edited or deleted by the app."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_case_created", "case_id", "created_at"),)

    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id"), index=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("cases.id"))

    stage: Mapped[AuditStage] = enum_column(AuditStage)
    actor: Mapped[AuditActor] = enum_column(AuditActor)
    decision: Mapped[str] = mapped_column(Text)  # what was decided, in short
    reason: Mapped[str] = mapped_column(Text)    # plain-language explanation
    details: Mapped[dict | None] = mapped_column(JSON)
