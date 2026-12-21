from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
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
from sqlalchemy.dialects.postgresql import ARRAY, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.database import Base, pg_enum
from backend.core.enums import (
    TransporterAvailability,
    VehicleType,
    VerificationStatus,
)


class TransporterProfile(Base):
    __tablename__ = "transporter_profiles"
    __table_args__ = (
        CheckConstraint("capacity_kg > 0", name="transporter_capacity_positive"),
        CheckConstraint("base_lat BETWEEN -90 AND 90", name="transporter_lat_range"),
        CheckConstraint("base_lng BETWEEN -180 AND 180", name="transporter_lng_range"),
        CheckConstraint("radius_km > 0", name="transporter_radius_positive"),
        CheckConstraint("rating_avg BETWEEN 0 AND 5", name="transporter_rating_range"),
        CheckConstraint("rating_count >= 0", name="transporter_rating_count_nonneg"),
        Index(
            "transporter_profiles_regions_gin",
            "operating_region_ids",
            postgresql_using="gin",
        ),
        Index(
            "transporter_profiles_available_idx",
            "status",
            postgresql_where=text(
                "status = 'available' AND verification_status = 'verified'"
            ),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    company_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    vehicle_type: Mapped[VehicleType] = mapped_column(
        pg_enum(VehicleType, "vehicle_type"), nullable=False
    )
    vehicle_plate: Mapped[str | None] = mapped_column(Text, nullable=True)
    capacity_kg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operating_region_ids: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger),
        nullable=False,
        server_default=text("'{}'::smallint[]"),
    )
    status: Mapped[TransporterAvailability] = mapped_column(
        pg_enum(TransporterAvailability, "transporter_availability"),
        nullable=False,
        server_default=text("'offline'"),
    )
    base_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    base_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    radius_km: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, server_default=text("50")
    )
    rating_avg: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, server_default=text("0")
    )
    rating_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        pg_enum(VerificationStatus, "verification_status"),
        nullable=False,
        server_default=text("'unverified'"),
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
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