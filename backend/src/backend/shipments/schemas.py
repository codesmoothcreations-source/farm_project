from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.core.enums import (
    DeliveryMethod,
    QuantityUnit,
    ShipmentStatus,
)


class ShipmentItemResponse(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    crop_name: str
    listing_title: str
    unit: QuantityUnit
    quantity: float
    unit_price_pesewas: int
    line_total_pesewas: int

    model_config = ConfigDict(from_attributes=True)


class ShipmentSummaryResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    farmer_id: uuid.UUID
    transporter_id: uuid.UUID | None
    subtotal_pesewas: int
    delivery_fee_pesewas: int
    platform_fee_pesewas: int
    delivery_method: DeliveryMethod
    pickup_lat: float | None
    pickup_lng: float | None
    pickup_address_text: str | None
    dropoff_lat: float | None
    dropoff_lng: float | None
    dropoff_address_text: str | None
    distance_km: float | None
    weight_kg: float
    eta_minutes: int | None
    status: ShipmentStatus
    accepted_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ShipmentDetailResponse(ShipmentSummaryResponse):
    items: list[ShipmentItemResponse] = Field(default_factory=list)
    cancelled_reason: str | None = None


class GigFeedItem(BaseModel):
    id: uuid.UUID
    farmer_id: uuid.UUID
    pickup_lat: float | None
    pickup_lng: float | None
    pickup_address_text: str | None
    dropoff_lat: float | None
    dropoff_lng: float | None
    dropoff_address_text: str | None
    weight_kg: float
    delivery_fee_pesewas: int
    delivery_method: DeliveryMethod
    # Transporter base → pickup
    distance_km: float
    # Dropoff → return point (only when return_from_lat/lng passed)
    dropoff_distance_km: float | None = None
    created_at: datetime


class GigFeedResponse(BaseModel):
    items: list[GigFeedItem]
    total: int


class ShipmentStatusUpdate(BaseModel):
    status: ShipmentStatus

    @field_validator("status")
    @classmethod
    def _validate_transition_target(cls, v: ShipmentStatus) -> ShipmentStatus:
        allowed = {
            ShipmentStatus.PICKED_UP,
            ShipmentStatus.IN_TRANSIT,
            ShipmentStatus.DELIVERED,
        }
        if v not in allowed:
            raise ValueError(
                "status must be one of: picked_up, in_transit, delivered"
            )
        return v


class ETAUpdate(BaseModel):
    eta_minutes: int = Field(ge=0, le=1440)


class ShipmentListResponse(BaseModel):
    items: list[ShipmentSummaryResponse]
    total: int
    page: int
    page_size: int