from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from backend.core.enums import PayeeType, PaymentStatus, PayoutStatus


class PaymentInitRequest(BaseModel):
    order_id: uuid.UUID


class PaymentInitResponse(BaseModel):
    authorization_url: str
    access_code: str
    reference: str
    amount_pesewas: int
    order_id: uuid.UUID


class PaymentResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    reference: str
    amount_pesewas: int
    currency: str
    channel: str | None
    status: PaymentStatus
    paid_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PayoutResponse(BaseModel):
    id: uuid.UUID
    shipment_id: uuid.UUID
    payee_id: uuid.UUID
    payee_type: PayeeType
    amount_pesewas: int
    status: PayoutStatus
    provider_reference: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PayoutListResponse(BaseModel):
    items: list[PayoutResponse]
    total: int
    page: int
    page_size: int