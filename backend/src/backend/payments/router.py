from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import CurrentBuyer, CurrentUser, get_db
from backend.core.exceptions import NotFoundError
from backend.orders.models import Order
from backend.payments import service
from backend.payments.models import Payment, Payout
from backend.payments.schemas import (
    PaymentInitRequest,
    PaymentInitResponse,
    PaymentResponse,
    PayoutListResponse,
    PayoutResponse,
)


router = APIRouter(prefix="/payments", tags=["payments"])
payouts_router = APIRouter(prefix="/payouts", tags=["payouts"])


@router.post(
    "/init",
    response_model=PaymentInitResponse,
    status_code=status.HTTP_201_CREATED,
)
async def initiate_payment(
    payload: PaymentInitRequest,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> PaymentInitResponse:
    return await service.initiate_payment(db, user.id, payload)


@router.get("/me", response_model=PaymentResponse)
async def get_my_payment(
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
    order_id: uuid.UUID | None = Query(default=None),
) -> PaymentResponse:
    if order_id is not None:
        # Must own the order
        owns = (
            await db.execute(
                select(Order.id).where(
                    Order.id == order_id, Order.buyer_id == user.id
                )
            )
        ).scalar_one_or_none()
        if owns is None:
            raise NotFoundError("Payment not found")
        payment = (
            await db.execute(
                select(Payment)
                .where(Payment.order_id == order_id)
                .order_by(Payment.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    else:
        payment = (
            await db.execute(
                select(Payment)
                .join(Order, Payment.order_id == Order.id)
                .where(Order.buyer_id == user.id)
                .order_by(Payment.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    if payment is None:
        raise NotFoundError("Payment not found")
    return PaymentResponse.model_validate(payment)


@payouts_router.get("/me", response_model=PayoutListResponse)
async def list_my_payouts(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> PayoutListResponse:
    total = (
        await db.execute(
            select(func.count()).select_from(
                select(Payout.id)
                .where(Payout.payee_id == user.id)
                .subquery()
            )
        )
    ).scalar_one()

    stmt = (
        select(Payout)
        .where(Payout.payee_id == user.id)
        .order_by(Payout.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return PayoutListResponse(
        items=[PayoutResponse.model_validate(p) for p in rows],
        total=total,
        page=page,
        page_size=page_size,
    )