from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.core.enums import EnquiryStatus, UserRole


class EnquiryCreate(BaseModel):
    listing_id: uuid.UUID
    quantity_requested: float | None = Field(default=None, gt=0)
    proposed_price_per_unit_pesewas: int | None = Field(default=None, gt=0)
    initial_message: str = Field(min_length=1, max_length=2000)


class EnquiryMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class EnquiryMessageResponse(BaseModel):
    id: uuid.UUID
    enquiry_id: uuid.UUID
    sender_id: uuid.UUID
    body: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EnquirySummaryResponse(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    buyer_id: uuid.UUID
    farmer_id: uuid.UUID
    quantity_requested: float | None
    proposed_price_per_unit_pesewas: int | None
    status: EnquiryStatus
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EnquiryDetailResponse(EnquirySummaryResponse):
    messages: list[EnquiryMessageResponse] = Field(default_factory=list)


class EnquiryStatusUpdate(BaseModel):
    status: EnquiryStatus

    @field_validator("status")
    @classmethod
    def _validate_status(cls, v: EnquiryStatus) -> EnquiryStatus:
        allowed = {
            EnquiryStatus.ACCEPTED,
            EnquiryStatus.DECLINED,
            EnquiryStatus.CLOSED,
        }
        if v not in allowed:
            raise ValueError(
                "status must be one of: accepted, declined, closed"
            )
        return v


class EnquiryInboxResponse(BaseModel):
    as_role: UserRole
    items: list[EnquirySummaryResponse]
    total: int