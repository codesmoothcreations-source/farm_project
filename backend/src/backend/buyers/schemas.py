from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.core.enums import BuyerType
from backend.listings.schemas import ListingSummaryResponse


class BuyerProfileCreate(BaseModel):
    business_name: str | None = Field(default=None, max_length=200)
    buyer_type: BuyerType | None = None


class BuyerProfileUpdate(BaseModel):
    business_name: str | None = Field(default=None, max_length=200)
    buyer_type: BuyerType | None = None


class BuyerProfileResponse(BaseModel):
    user_id: uuid.UUID
    business_name: str | None
    buyer_type: BuyerType | None
    delivery_address: str | None
    lat: float | None
    lng: float | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DeliveryAddressUpdate(BaseModel):
    delivery_address: str = Field(min_length=1, max_length=500)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class SavedListingResponse(BaseModel):
    listing_id: uuid.UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SavedListingDetailResponse(BaseModel):
    listing_id: uuid.UUID
    created_at: datetime
    listing: ListingSummaryResponse

    model_config = ConfigDict(from_attributes=True)