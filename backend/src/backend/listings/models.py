from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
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
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import (
    DeliveryMethod,
    ListingStatus,
    QualityGrade,
    QuantityUnit,
)


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint(
            "min_order_quantity <= quantity_available "
            "OR status IN ('draft','sold_out','expired','removed')",
            name="min_le_available",
        ),
        CheckConstraint("unit_weight_kg > 0", name="unit_weight_positive"),
        CheckConstraint("price_per_unit_pesewas > 0", name="price_positive"),
        CheckConstraint("quantity_available >= 0", name="qty_nonnegative"),
        CheckConstraint("min_order_quantity > 0", name="min_order_positive"),
        CheckConstraint(
            "max_delivery_distance_km > 0", name="max_delivery_positive"
        ),
        Index("listings_farmer_idx", "farmer_id", "status"),
        Index(
            "listings_browse_idx",
            "status",
            "region_id",
            "crop_id",
            "created_at",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "listings_crop_idx",
            "crop_id",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "listings_region_idx",
            "region_id",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "listings_search_gin",
            "search_vector",
            postgresql_using="gin",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "listings_delivery_gin",
            "delivery_options",
            postgresql_using="gin",
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="RESTRICT"),
        nullable=False,
    )
    crop_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("crops.id"), nullable=False
    )
    region_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("regions.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    variety: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_grade: Mapped[QualityGrade] = mapped_column(
        pg_enum(QualityGrade, "quality_grade"),
        nullable=False,
        server_default=text("'ungraded'"),
    )
    is_organic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("FALSE")
    )
    unit: Mapped[QuantityUnit] = mapped_column(
        pg_enum(QuantityUnit, "quantity_unit"), nullable=False
    )
    unit_weight_kg: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2), nullable=True
    )
    price_per_unit_pesewas: Mapped[int] = mapped_column(
        BigInteger, nullable=False
    )
    price_negotiable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("TRUE")
    )
    quantity_available: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    min_order_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("1")
    )
    harvest_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    available_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    available_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    delivery_options: Mapped[list[DeliveryMethod]] = mapped_column(
        ARRAY(pg_enum(DeliveryMethod, "delivery_method")),
        nullable=False,
        server_default=text("'{pickup}'::delivery_method[]"),
    )
    max_delivery_distance_km: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True
    )
    status: Mapped[ListingStatus] = mapped_column(
        pg_enum(ListingStatus, "listing_status"),
        nullable=False,
        server_default=text("'draft'"),
    )
    view_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    # Kept NULL in V1 — FTS trigger lands in a later migration.
    search_vector: Mapped[Any | None] = mapped_column(TSVECTOR, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    images: Mapped[list["ListingImage"]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
        order_by="ListingImage.position",
    )


class ListingImage(Base):
    __tablename__ = "listing_images"
    __table_args__ = (
        Index("listing_images_listing_idx", "listing_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    listing_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("listings.id", ondelete="CASCADE"),
        nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    listing: Mapped["Listing"] = relationship(back_populates="images")