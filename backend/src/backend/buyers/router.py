from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.buyers import service
from backend.buyers.schemas import (
    BuyerProfileCreate,
    BuyerProfileResponse,
    BuyerProfileUpdate,
    DeliveryAddressUpdate,
)
from backend.core.deps import CurrentBuyer, get_db


router = APIRouter(prefix="/buyers", tags=["buyers"])


@router.get("/profile", response_model=BuyerProfileResponse)
async def get_profile(
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> BuyerProfileResponse:
    p = await service.get_profile(db, user.id)
    return BuyerProfileResponse.model_validate(p)


@router.post(
    "/profile",
    response_model=BuyerProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_profile(
    payload: BuyerProfileCreate,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> BuyerProfileResponse:
    p = await service.create_profile(db, user.id, payload)
    return BuyerProfileResponse.model_validate(p)


@router.patch("/profile", response_model=BuyerProfileResponse)
async def update_profile(
    payload: BuyerProfileUpdate,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> BuyerProfileResponse:
    p = await service.update_profile(db, user.id, payload)
    return BuyerProfileResponse.model_validate(p)


@router.put("/profile/delivery-address", response_model=BuyerProfileResponse)
async def update_delivery_address(
    payload: DeliveryAddressUpdate,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> BuyerProfileResponse:
    p = await service.update_delivery_address(db, user.id, payload)
    return BuyerProfileResponse.model_validate(p)