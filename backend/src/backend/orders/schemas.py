from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core.enums import OrderStatus
from backend.shipments.schemas import ShipmentSummaryResponse


class CartItem(BaseModel):
    listing_id: uuid.UUID
    quantity: float = Field(gt=0)


class CheckoutRequest(BaseModel):
    items: list[CartItem] = Field(min_length=1)
    delivery_address: str | None = Field(default=None, max_length=500)
    delivery_lat: float | None = Field(default=None, ge=-90, le=90)
    delivery_lng: float | None = Field(default=None, ge=-180, le=180)
    requested_delivery_date: date | None = None
    buyer_note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _validate_lat_lng_pair(self) -> "CheckoutRequest":
        if (self.delivery_lat is None) != (self.delivery_lng is None):
            raise ValueError(
                "delivery_lat and delivery_lng must be provided together"
            )
        return self


class OrderSummaryResponse(BaseModel):
    id: uuid.UUID
    order_number: str
    buyer_id: uuid.UUID
    subtotal_pesewas: int
    delivery_fee_pesewas: int
    platform_fee_pesewas: int
    total_pesewas: int
    status: OrderStatus
    # Phase 6: paid_at exposed so the client can render "Pay Now" vs
    # "Paid" state without an extra call to /payments/me.
    paid_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    accepted_at: datetime | None
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class OrderDetailResponse(OrderSummaryResponse):
    delivery_address: str | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    requested_delivery_date: date | None = None
    buyer_note: str | None = None
    cancelled_reason: str | None = None
    shipments: list[ShipmentSummaryResponse] = Field(default_factory=list)


class OrderListResponse(BaseModel):
    items: list[OrderSummaryResponse]
    total: int
    page: int
    page_size: int