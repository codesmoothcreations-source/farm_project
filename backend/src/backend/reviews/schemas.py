from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.core.enums import PayeeType


class ReviewCreate(BaseModel):
    """Buyer submits — reviewer_id and reviewee_id are derived server-side."""

    shipment_id: uuid.UUID
    reviewee_type: PayeeType
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class ReviewResponse(BaseModel):
    id: uuid.UUID
    shipment_id: uuid.UUID
    reviewer_id: uuid.UUID
    reviewee_id: uuid.UUID
    reviewee_type: PayeeType
    rating: int
    comment: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReviewWithNamesResponse(ReviewResponse):
    """ReviewResponse + display names — populated by router via batch query."""

    reviewee_name: str = ""
    reviewer_name: str = ""


class ReviewListResponse(BaseModel):
    items: list[ReviewWithNamesResponse]
    total: int
    page: int
    page_size: int