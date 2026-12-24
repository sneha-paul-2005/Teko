import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import CreatedAtMixin, IdMixin


class Customer(IdMixin, CreatedAtMixin, Base):
    """A merchant's customer who we may contact to recover a payment."""

    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("merchant_id", "external_id", name="uq_customer_merchant_external"),)

    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id"), index=True)
    external_id: Mapped[str | None] = mapped_column(String(255))  # the merchant's own ID for this customer
    name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)  # never contact if true
