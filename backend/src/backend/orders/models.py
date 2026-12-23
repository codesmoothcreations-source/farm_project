from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    TIMESTAMP,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import OrderStatus


# Cache the enum type — multiple columns reference it, and SQLAlchemy errors
# if the same Enum type is constructed twice for one metadata/table set.
_order_status_type = pg_enum(OrderStatus, "order_status")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "total_pesewas = subtotal_pesewas + delivery_fee_pesewas + platform_fee_pesewas",
            name="total_matches",
        ),
        CheckConstraint("subtotal_pesewas >= 0", name="subtotal_nonneg"),
        CheckConstraint("delivery_fee_pesewas >= 0", name="delivery_nonneg"),
        CheckConstraint("platform_fee_pesewas >= 0", name="platform_nonneg"),
        CheckConstraint("total_pesewas >= 0", name="total_nonneg"),
        CheckConstraint(
            "delivery_lat BETWEEN -90 AND 90 OR delivery_lat IS NULL",
            name="delivery_lat_range",
        ),
        CheckConstraint(
            "delivery_lng BETWEEN -180 AND 180 OR delivery_lng IS NULL",
            name="delivery_lng_range",
        ),
        Index("orders_buyer_idx", "buyer_id", "created_at"),
        Index("orders_status_idx", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    order_number: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
        server_default=text(
            "('ORD-' || lpad(nextval('order_number_seq')::text, 7, '0'))"
        ),
    )
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    subtotal_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delivery_fee_pesewas: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    platform_fee_pesewas: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    total_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)

    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_lat: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    delivery_lng: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    requested_delivery_date: Mapped[date | None] = mapped_column(
        Date, nullable=True
    )
    buyer_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[OrderStatus] = mapped_column(
        _order_status_type,
        nullable=False,
        server_default=text("'pending'"),
    )

    # Phase 6: paid_at is the payment gate — set by the charge.success
    # webhook. Order.status remains the delivery lifecycle. Gig feed and
    # accept_gig both filter/gate on paid_at IS NOT NULL.
    paid_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    cancelled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    shipments: Mapped[list["Shipment"]] = relationship(  # type: ignore[name-defined]
        back_populates="order",
        cascade="all, delete-orphan",
    )


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    __table_args__ = (
        Index("order_status_history_order_idx", "order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status: Mapped[OrderStatus | None] = mapped_column(
        _order_status_type, nullable=True
    )
    to_status: Mapped[OrderStatus] = mapped_column(
        _order_status_type, nullable=False
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )