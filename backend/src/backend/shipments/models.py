from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    TIMESTAMP,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import (
    DeliveryMethod,
    HandoffCodeType,
    QuantityUnit,
    ShipmentStatus,
)


# Cache enum types — each is used by multiple columns.
_shipment_status_type = pg_enum(ShipmentStatus, "shipment_status")
_delivery_method_type = pg_enum(DeliveryMethod, "delivery_method")
_quantity_unit_type = pg_enum(QuantityUnit, "quantity_unit")
_handoff_code_type = pg_enum(HandoffCodeType, "handoff_code_type")


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint("subtotal_pesewas >= 0", name="subtotal_nonneg"),
        CheckConstraint("delivery_fee_pesewas >= 0", name="delivery_nonneg"),
        CheckConstraint("platform_fee_pesewas >= 0", name="platform_nonneg"),
        CheckConstraint(
            "pickup_lat BETWEEN -90 AND 90 OR pickup_lat IS NULL",
            name="pickup_lat_range",
        ),
        CheckConstraint(
            "pickup_lng BETWEEN -180 AND 180 OR pickup_lng IS NULL",
            name="pickup_lng_range",
        ),
        CheckConstraint(
            "dropoff_lat BETWEEN -90 AND 90 OR dropoff_lat IS NULL",
            name="dropoff_lat_range",
        ),
        CheckConstraint(
            "dropoff_lng BETWEEN -180 AND 180 OR dropoff_lng IS NULL",
            name="dropoff_lng_range",
        ),
        CheckConstraint(
            "distance_km >= 0 OR distance_km IS NULL",
            name="distance_nonneg",
        ),
        CheckConstraint("weight_kg >= 0", name="weight_nonneg"),
        CheckConstraint(
            "eta_minutes >= 0 OR eta_minutes IS NULL", name="eta_nonneg"
        ),
        Index("shipments_order_idx", "order_id"),
        Index("shipments_farmer_idx", "farmer_id", "status", "created_at"),
        Index(
            "shipments_transporter_idx",
            "transporter_id",
            "status",
            "created_at",
            postgresql_where=text("transporter_id IS NOT NULL"),
        ),
        Index(
            "shipments_gig_feed_idx",
            "created_at",
            postgresql_where=text(
                "status = 'awaiting_transporter' "
                "AND delivery_method = 'transporter'"
            ),
        ),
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
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transporter_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    subtotal_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delivery_fee_pesewas: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    platform_fee_pesewas: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    delivery_method: Mapped[DeliveryMethod] = mapped_column(
        _delivery_method_type, nullable=False
    )
    pickup_lat: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    pickup_lng: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    pickup_address_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    dropoff_lat: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    dropoff_lng: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    dropoff_address_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    distance_km: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True
    )
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    eta_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    status: Mapped[ShipmentStatus] = mapped_column(
        _shipment_status_type,
        nullable=False,
        server_default=text("'awaiting_transporter'"),
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # Phase 6 handoff semantics:
    #   pickup_confirmed_*   ← farmer scanned pickup QR ("I took the goods")
    #   delivered_at         ← transporter self-reported delivery (24h timer)
    #   delivery_confirmed_* ← buyer scanned delivery QR (or system auto-confirm)
    # Escrow releases on buyer_confirmed, never on delivered_at alone.
    pickup_confirmed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    pickup_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    delivery_confirmed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    delivery_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Dispute fields — buyer opens within 24h of delivered_at.
    dispute_opened_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    dispute_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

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

    order: Mapped["Order"] = relationship(  # type: ignore[name-defined]
        back_populates="shipments"
    )
    items: Mapped[list["ShipmentItem"]] = relationship(
        back_populates="shipment",
        cascade="all, delete-orphan",
    )


class ShipmentItem(Base):
    __tablename__ = "shipment_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="qty_positive"),
        CheckConstraint("unit_price_pesewas > 0", name="unit_price_positive"),
        CheckConstraint("line_total_pesewas >= 0", name="line_total_nonneg"),
        Index("shipment_items_shipment_idx", "shipment_id"),
        Index("shipment_items_listing_idx", "listing_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
    )
    listing_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("listings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    crop_name: Mapped[str] = mapped_column(Text, nullable=False)
    listing_title: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[QuantityUnit] = mapped_column(
        _quantity_unit_type, nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit_price_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    shipment: Mapped["Shipment"] = relationship(back_populates="items")


class ShipmentStatusHistory(Base):
    __tablename__ = "shipment_status_history"
    __table_args__ = (
        Index(
            "shipment_status_history_shipment_idx",
            "shipment_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status: Mapped[ShipmentStatus | None] = mapped_column(
        _shipment_status_type, nullable=True
    )
    to_status: Mapped[ShipmentStatus] = mapped_column(
        _shipment_status_type, nullable=False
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


class ShipmentHandoffCode(Base):
    """QR / 6-digit proof for pickup + delivery.

    Single-use, 5-min expiry, SHA-256 hash stored, `attempts` caps brute
    force. Consumed atomically inside the transition that flips the
    shipment state.
    """

    __tablename__ = "shipment_handoff_codes"
    __table_args__ = (
        Index(
            "handoff_codes_active_idx",
            "shipment_id",
            "code_type",
            postgresql_where=text("consumed_at IS NULL"),
        ),
        Index(
            "handoff_codes_expiry_idx",
            "expires_at",
            postgresql_where=text("consumed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
    )
    code_type: Mapped[HandoffCodeType] = mapped_column(
        _handoff_code_type, nullable=False
    )
    code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    consumed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    generated_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    generated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    # Phase 6: brute-force limiter — max 5 attempts per active code.
    attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )