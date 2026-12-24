import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import CreatedAtMixin, IdMixin

DEFAULT_POLICY = {"max_retries": 3, "cooldown_hours": 24, "escalate_above_amount": 1000000}


class Merchant(IdMixin, CreatedAtMixin, Base):
    """A business using Teko. Every other table points back to a merchant, which keeps data separated."""

    __tablename__ = "merchants"

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))

    # API key for the public events API. Only a hash is stored; the prefix helps look it up.
    api_key_prefix: Mapped[str | None] = mapped_column(String(16), unique=True, index=True)
    api_key_hash: Mapped[str | None] = mapped_column(String(255))

    # Gateway credentials, stored encrypted (never plain text).
    gateway: Mapped[str] = mapped_column(String(32), default="razorpay")
    gateway_key_id: Mapped[str | None] = mapped_column(String(255))
    gateway_key_secret_enc: Mapped[str | None] = mapped_column(Text)
    gateway_webhook_secret_enc: Mapped[str | None] = mapped_column(Text)

    # Per-merchant recovery rules: max retries, cooldown, when to escalate.
    policy: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_POLICY))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
