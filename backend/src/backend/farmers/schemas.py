from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.core.enums import VerificationStatus


class FarmerProfileCreate(BaseModel):
    business_name: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=2000)
    years_farming: int | None = Field(default=None, ge=0, le=100)


class FarmerProfileUpdate(BaseModel):
    business_name: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=2000)
    years_farming: int | None = Field(default=None, ge=0, le=100)


class FarmerProfileResponse(BaseModel):
    user_id: uuid.UUID
    business_name: str | None
    bio: str | None
    years_farming: int | None
    verification_status: VerificationStatus
    verified_at: datetime | None
    ghana_card_doc_key: str | None
    rating_avg: float
    rating_count: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class VerificationSubmitRequest(BaseModel):
    ghana_card_doc_key: str = Field(min_length=1, max_length=500)


class FarmCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    region_id: int
    district: str | None = Field(default=None, max_length=100)
    town: str | None = Field(default=None, max_length=100)
    address_text: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    size_acres: float | None = Field(default=None, gt=0)


class FarmUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    region_id: int | None = None
    district: str | None = Field(default=None, max_length=100)
    town: str | None = Field(default=None, max_length=100)
    address_text: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    size_acres: float | None = Field(default=None, gt=0)


class FarmResponse(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    name: str
    region_id: int
    district: str | None
    town: str | None
    address_text: str | None
    lat: float | None
    lng: float | None
    google_place_id: str | None
    size_acres: float | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)