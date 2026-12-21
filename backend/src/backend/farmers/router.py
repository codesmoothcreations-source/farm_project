from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth.schemas import MessageResponse
from backend.core.deps import CurrentFarmer, get_db
from backend.farmers import service
from backend.farmers.schemas import (
    FarmCreate,
    FarmResponse,
    FarmUpdate,
    FarmerProfileCreate,
    FarmerProfileResponse,
    FarmerProfileUpdate,
    VerificationSubmitRequest,
)


router = APIRouter(prefix="/farmers", tags=["farmers"])


# ---- Profile ----

@router.get("/profile", response_model=FarmerProfileResponse)
async def get_profile(
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmerProfileResponse:
    p = await service.get_profile(db, user.id)
    return FarmerProfileResponse.model_validate(p)


@router.post(
    "/profile",
    response_model=FarmerProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_profile(
    payload: FarmerProfileCreate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmerProfileResponse:
    p = await service.create_profile(db, user.id, payload)
    return FarmerProfileResponse.model_validate(p)


@router.patch("/profile", response_model=FarmerProfileResponse)
async def update_profile(
    payload: FarmerProfileUpdate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmerProfileResponse:
    p = await service.update_profile(db, user.id, payload)
    return FarmerProfileResponse.model_validate(p)


@router.post("/verification", response_model=FarmerProfileResponse)
async def submit_verification(
    payload: VerificationSubmitRequest,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmerProfileResponse:
    p = await service.submit_verification(
        db, user.id, payload.ghana_card_doc_key
    )
    return FarmerProfileResponse.model_validate(p)


# ---- Farms ----

@router.get("/farms", response_model=list[FarmResponse])
async def list_farms(
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> list[FarmResponse]:
    farms = await service.list_farms(db, user.id)
    return [FarmResponse.model_validate(f) for f in farms]


@router.post(
    "/farms",
    response_model=FarmResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_farm(
    payload: FarmCreate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmResponse:
    farm = await service.create_farm(db, user.id, payload)
    return FarmResponse.model_validate(farm)


@router.get("/farms/{farm_id}", response_model=FarmResponse)
async def get_farm(
    farm_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmResponse:
    farm = await service.get_farm(db, farm_id, user.id)
    return FarmResponse.model_validate(farm)


@router.patch("/farms/{farm_id}", response_model=FarmResponse)
async def update_farm(
    farm_id: uuid.UUID,
    payload: FarmUpdate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> FarmResponse:
    farm = await service.update_farm(db, farm_id, user.id, payload)
    return FarmResponse.model_validate(farm)


@router.delete("/farms/{farm_id}", response_model=MessageResponse)
async def delete_farm(
    farm_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.delete_farm(db, farm_id, user.id)
    return MessageResponse(message="Farm deactivated")