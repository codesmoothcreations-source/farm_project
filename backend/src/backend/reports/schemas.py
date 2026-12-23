from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from backend.core.enums import PayeeType, StatementStatus


class ReceiptResponse(BaseModel):
    id: uuid.UUID
    receipt_number: str
    parent_receipt_id: uuid.UUID | None
    order_id: uuid.UUID
    payment_id: uuid.UUID
    issued_to_email: str
    amount_pesewas: int
    currency: str
    line_items: list[dict[str, Any]]
    tax_breakdown: dict[str, Any]
    pdf_url: str | None
    issued_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReceiptListResponse(BaseModel):
    items: list[ReceiptResponse]
    total: int
    page: int
    page_size: int


class StatementResponse(BaseModel):
    id: uuid.UUID
    statement_number: str
    payee_id: uuid.UUID
    payee_type: PayeeType
    period_start: date
    period_end: date
    gross_pesewas: int
    fee_pesewas: int
    net_pesewas: int
    line_items: list[dict[str, Any]]
    status: StatementStatus
    pdf_url: str | None
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StatementListResponse(BaseModel):
    items: list[StatementResponse]
    total: int
    page: int
    page_size: int


class DailySummaryResponse(BaseModel):
    date: str
    payments_received: dict[str, Any]
    payouts_sent: dict[str, Any]
    platform_revenue: dict[str, Any]
    orders: dict[str, Any]
    shipments: dict[str, Any]


class DisputeLogItem(BaseModel):
    shipment_id: str
    order_id: str
    order_number: str
    buyer_id: str
    buyer_name: str
    farmer_id: str
    farmer_name: str
    transporter_id: str | None
    dispute_reason: str | None
    dispute_opened_at: str | None
    amount_at_stake_pesewas: int
    order_status: str
    shipment_status: str


class DisputeLogResponse(BaseModel):
    items: list[DisputeLogItem]
    total: int
    page: int
    page_size: int


class ReceiptSummary(BaseModel):
    receipt_id: uuid.UUID
    receipt_number: str
    issued_at: datetime
    payment_id: uuid.UUID

    model_config = ConfigDict(from_attributes=True)