from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import CurrentTransporter, get_db
from backend.transporters import service
from backend.transporters.schemas import (
    AvailabilityUpdate,
    TransporterProfileCreate,
    TransporterProfileResponse,
    TransporterProfileUpdate,
)


router = APIRouter(prefix="/transporters", tags=["transporters"])


@router.get("/profile", response_model=TransporterProfileResponse)
async def get_profile(
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> TransporterProfileResponse:
    p = await service.get_profile(db, user.id)
    return TransporterProfileResponse.model_validate(p)


@router.post(
    "/profile",
    response_model=TransporterProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_profile(
    payload: TransporterProfileCreate,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> TransporterProfileResponse:
    p = await service.create_profile(db, user.id, payload)
    return TransporterProfileResponse.model_validate(p)


@router.patch("/profile", response_model=TransporterProfileResponse)
async def update_profile(
    payload: TransporterProfileUpdate,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> TransporterProfileResponse:
    p = await service.update_profile(db, user.id, payload)
    return TransporterProfileResponse.model_validate(p)


@router.put("/availability", response_model=TransporterProfileResponse)
async def set_availability(
    payload: AvailabilityUpdate,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> TransporterProfileResponse:
    p = await service.set_availability(db, user.id, payload)
    return TransporterProfileResponse.model_validate(p)