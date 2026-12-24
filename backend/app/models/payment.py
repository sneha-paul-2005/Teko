import uuid

from sqlalchemy import BigInteger, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import PaymentStatus
from app.models.mixins import CreatedAtMixin, IdMixin, enum_column


class Payment(IdMixin, CreatedAtMixin, Base):
    """One payment attempt or subscription charge as reported by the gateway."""

    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("merchant_id", "gateway_payment_id", name="uq_payment_merchant_gateway_id"),)

    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id"), index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("customers.id"), index=True)

    gateway: Mapped[str] = mapped_column(String(32), default="razorpay")
    gateway_payment_id: Mapped[str | None] = mapped_column(String(255))
    gateway_order_id: Mapped[str | None] = mapped_column(String(255))
    gateway_subscription_id: Mapped[str | None] = mapped_column(String(255))

    amount: Mapped[int] = mapped_column(BigInteger)  # smallest unit, e.g. paise, to avoid rounding errors
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[PaymentStatus] = enum_column(PaymentStatus, default=PaymentStatus.failed)
    payment_method: Mapped[str | None] = mapped_column(String(32))  # card, upi, netbanking...
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_description: Mapped[str | None] = mapped_column(Text)
