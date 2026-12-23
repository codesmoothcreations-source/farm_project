from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.database import Base, pg_enum
from backend.core.enums import VerificationStatus


class FarmerProfile(Base):
    __tablename__ = "farmer_profiles"
    __table_args__ = (
        CheckConstraint("years_farming >= 0", name="farmer_years_nonneg"),
        CheckConstraint("rating_avg BETWEEN 0 AND 5", name="farmer_rating_range"),
        CheckConstraint("rating_count >= 0", name="farmer_rating_count_nonneg"),
        Index(
            "farmer_profiles_verified_idx",
            "verification_status",
            postgresql_where=text("verification_status = 'verified'"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    business_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    years_farming: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        pg_enum(VerificationStatus, "verification_status"),
        nullable=False,
        server_default=text("'unverified'"),
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    ghana_card_doc_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    rating_avg: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, server_default=text("0")
    )
    rating_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Farm(Base):
    __tablename__ = "farms"
    __table_args__ = (
        CheckConstraint("lat BETWEEN -90 AND 90", name="farm_lat_range"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="farm_lng_range"),
        CheckConstraint("size_acres > 0", name="farm_size_positive"),
        Index(
            "farms_owner_idx",
            "owner_id",
            postgresql_where=text("is_active = TRUE"),
        ),
        Index(
            "farms_region_idx",
            "region_id",
            postgresql_where=text("is_active = TRUE"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    region_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("regions.id"),
        nullable=False,
    )
    district: Mapped[str | None] = mapped_column(Text, nullable=True)
    town: Mapped[str | None] = mapped_column(Text, nullable=True)
    address_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    google_place_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_acres: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("TRUE")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )