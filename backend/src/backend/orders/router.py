from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import CurrentBuyer, CurrentUser, get_db
from backend.orders import service
from backend.orders.schemas import (
    CheckoutRequest,
    OrderDetailResponse,
    OrderListResponse,
    OrderSummaryResponse,
)


router = APIRouter(prefix="/orders", tags=["orders"])


@router.post(
    "/checkout",
    response_model=OrderDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def checkout(
    payload: CheckoutRequest,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> OrderDetailResponse:
    order = await service.checkout(db, user.id, payload)
    return OrderDetailResponse.model_validate(order)


@router.get("", response_model=OrderListResponse)
async def list_orders(
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> OrderListResponse:
    items, total = await service.list_buyer_orders(
        db, user.id, page, page_size
    )
    return OrderListResponse(
        items=[OrderSummaryResponse.model_validate(o) for o in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{order_id}", response_model=OrderDetailResponse)
async def get_order(
    order_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> OrderDetailResponse:
    order = await service.get_order(db, order_id, user.id)
    return OrderDetailResponse.model_validate(order)


@router.post("/{order_id}/cancel", response_model=OrderDetailResponse)
async def cancel_order(
    order_id: uuid.UUID,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> OrderDetailResponse:
    order = await service.cancel_order(db, user.id, order_id)
    return OrderDetailResponse.model_validate(order)