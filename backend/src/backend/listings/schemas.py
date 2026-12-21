from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.core.enums import (
    DeliveryMethod,
    ListingStatus,
    QualityGrade,
    QuantityUnit,
)


class ListingCreate(BaseModel):
    farm_id: uuid.UUID
    crop_id: int
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    variety: str | None = Field(default=None, max_length=100)
    quality_grade: QualityGrade = QualityGrade.UNGRADED
    is_organic: bool = False
    unit: QuantityUnit
    unit_weight_kg: float | None = Field(default=None, gt=0)
    price_per_unit_pesewas: int = Field(gt=0)
    price_negotiable: bool = True
    quantity_available: float = Field(ge=0)
    min_order_quantity: float = Field(default=1, gt=0)
    harvest_date: date | None = None
    available_from: date | None = None
    available_until: date | None = None
    delivery_options: list[DeliveryMethod] = Field(
        default_factory=lambda: [DeliveryMethod.PICKUP]
    )
    max_delivery_distance_km: float | None = Field(default=None, gt=0)

    @field_validator("delivery_options")
    @classmethod
    def _validate_delivery_options(
        cls, v: list[DeliveryMethod]
    ) -> list[DeliveryMethod]:
        if not v:
            raise ValueError("delivery_options must contain at least one method")
        # Dedupe preserving order
        seen: list[DeliveryMethod] = []
        for m in v:
            if m not in seen:
                seen.append(m)
        return seen


class ListingUpdate(BaseModel):
    # NOTE: farm_id and crop_id deliberately absent — immutable after create.
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    variety: str | None = Field(default=None, max_length=100)
    quality_grade: QualityGrade | None = None
    is_organic: bool | None = None
    unit: QuantityUnit | None = None
    unit_weight_kg: float | None = Field(default=None, gt=0)
    price_per_unit_pesewas: int | None = Field(default=None, gt=0)
    price_negotiable: bool | None = None
    quantity_available: float | None = Field(default=None, ge=0)
    min_order_quantity: float | None = Field(default=None, gt=0)
    harvest_date: date | None = None
    available_from: date | None = None
    available_until: date | None = None
    delivery_options: list[DeliveryMethod] | None = None
    max_delivery_distance_km: float | None = Field(default=None, gt=0)
    status: ListingStatus | None = None

    @field_validator("delivery_options")
    @classmethod
    def _validate_delivery_options(
        cls, v: list[DeliveryMethod] | None
    ) -> list[DeliveryMethod] | None:
        if v is None:
            return None
        if not v:
            raise ValueError("delivery_options must contain at least one method")
        return v


class ListingImageCreate(BaseModel):
    storage_key: str = Field(min_length=1, max_length=500)


class ListingImageResponse(BaseModel):
    id: uuid.UUID
    storage_key: str
    position: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FarmBriefResponse(BaseModel):
    name: str
    district: str | None
    town: str | None
    lat: float | None
    lng: float | None
    region_id: int

    model_config = ConfigDict(from_attributes=True)


class ListingSummaryResponse(BaseModel):
    id: uuid.UUID
    farmer_id: uuid.UUID
    farm_id: uuid.UUID
    crop_id: int
    region_id: int
    title: str
    variety: str | None
    quality_grade: QualityGrade
    is_organic: bool
    unit: QuantityUnit
    unit_weight_kg: float | None
    price_per_unit_pesewas: int
    price_negotiable: bool
    quantity_available: float
    min_order_quantity: float
    harvest_date: date | None
    available_from: date | None
    available_until: date | None
    delivery_options: list[DeliveryMethod]
    max_delivery_distance_km: float | None
    status: ListingStatus
    view_count: int
    created_at: datetime
    updated_at: datetime
    distance_km: float | None = None

    model_config = ConfigDict(from_attributes=True)


class ListingDetailResponse(ListingSummaryResponse):
    description: str | None = None
    images: list[ListingImageResponse] = Field(default_factory=list)
    farm: FarmBriefResponse | None = None


class ListingSearchResponse(BaseModel):
    items: list[ListingSummaryResponse]
    total: int
    page: int
    page_size: int