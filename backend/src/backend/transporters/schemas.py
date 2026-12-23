from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.core.enums import (
    TransporterAvailability,
    VehicleType,
    VerificationStatus,
)


class TransporterProfileCreate(BaseModel):
    company_name: str | None = Field(default=None, max_length=200)
    vehicle_type: VehicleType
    vehicle_plate: str | None = Field(default=None, max_length=50)
    capacity_kg: int | None = Field(default=None, gt=0, le=100_000)
    operating_region_ids: list[int] = Field(default_factory=list)
    base_lat: float | None = Field(default=None, ge=-90, le=90)
    base_lng: float | None = Field(default=None, ge=-180, le=180)
    radius_km: float = Field(default=50, gt=0, le=500)


class TransporterProfileUpdate(BaseModel):
    company_name: str | None = Field(default=None, max_length=200)
    vehicle_type: VehicleType | None = None
    vehicle_plate: str | None = Field(default=None, max_length=50)
    capacity_kg: int | None = Field(default=None, gt=0, le=100_000)
    operating_region_ids: list[int] | None = None
    status: TransporterAvailability | None = None
    base_lat: float | None = Field(default=None, ge=-90, le=90)
    base_lng: float | None = Field(default=None, ge=-180, le=180)
    radius_km: float | None = Field(default=None, gt=0, le=500)


class TransporterProfileResponse(BaseModel):
    user_id: uuid.UUID
    company_name: str | None
    vehicle_type: VehicleType
    vehicle_plate: str | None
    capacity_kg: int | None
    operating_region_ids: list[int]
    status: TransporterAvailability
    base_lat: float | None
    base_lng: float | None
    radius_km: float
    rating_avg: float
    rating_count: int
    verification_status: VerificationStatus
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AvailabilityUpdate(BaseModel):
    status: TransporterAvailability