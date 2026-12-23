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
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ShipmentDetailResponse(ShipmentSummaryResponse):
    # Handoff proof — who + when for dispute evidence.
    pickup_confirmed_at: datetime | None = None
    pickup_confirmed_by: uuid.UUID | None = None
    delivery_confirmed_at: datetime | None = None
    delivery_confirmed_by: uuid.UUID | None = None

    # Dispute fields.
    dispute_opened_at: datetime | None = None
    dispute_reason: str | None = None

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
    """Transporter self-transitions. Phase 6: `picked_up` is no longer
    self-reportable — farmer scans pickup handoff code to flip that state.
    Allowed here: `in_transit`, `delivered`."""

    status: ShipmentStatus

    @field_validator("status")
    @classmethod
    def _validate_transition_target(cls, v: ShipmentStatus) -> ShipmentStatus:
        allowed = {
            ShipmentStatus.IN_TRANSIT,
            ShipmentStatus.DELIVERED,
        }
        if v not in allowed:
            raise ValueError(
                "status must be one of: in_transit, delivered"
            )
        return v


class ETAUpdate(BaseModel):
    eta_minutes: int = Field(ge=0, le=1440)


class ShipmentListResponse(BaseModel):
    items: list[ShipmentSummaryResponse]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------------------
# Phase 6: handoff codes + dispute
# ---------------------------------------------------------------------------

class HandoffCodeResponse(BaseModel):
    """Response from /handoff/{code_type}/generate — 6-digit + QR payload."""

    code: str
    expires_at: datetime
    qr_payload: str


class HandoffConfirmRequest(BaseModel):
    """Farmer (pickup) or buyer (delivery) posts the 6-digit code here."""

    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class DisputeRequest(BaseModel):
    """Buyer opens a dispute on a delivered shipment (within 24h window)."""

    reason: str = Field(min_length=5, max_length=500)