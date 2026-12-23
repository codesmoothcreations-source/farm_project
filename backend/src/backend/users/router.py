from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth.schemas import MessageResponse
from backend.core.deps import CurrentUser, get_db
from backend.users import service
from backend.users.schemas import (
    MeResponse,
    MeUpdateRequest,
    PhoneCreate,
    PhoneResponse,
    PhoneUpdate,
)


router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=MeResponse)
async def get_me(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> MeResponse:
    u = await service.get_me(db, user.id)
    return MeResponse.model_validate(u)


@router.patch("/me", response_model=MeResponse)
async def update_me(
    payload: MeUpdateRequest,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> MeResponse:
    u = await service.update_me(db, user.id, payload)
    return MeResponse.model_validate(u)


@router.get("/me/phones", response_model=list[PhoneResponse])
async def list_phones(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> list[PhoneResponse]:
    rows = await service.list_phones(db, user.id)
    return [PhoneResponse.model_validate(r) for r in rows]


@router.post(
    "/me/phones",
    response_model=PhoneResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_phone(
    payload: PhoneCreate,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> PhoneResponse:
    row = await service.add_phone(db, user.id, payload)
    return PhoneResponse.model_validate(row)


@router.patch("/me/phones/{phone_id}", response_model=PhoneResponse)
async def update_phone(
    phone_id: uuid.UUID,
    payload: PhoneUpdate,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> PhoneResponse:
    row = await service.update_phone(db, user.id, phone_id, payload)
    return PhoneResponse.model_validate(row)


@router.delete("/me/phones/{phone_id}", response_model=MessageResponse)
async def delete_phone(
    phone_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.delete_phone(db, user.id, phone_id)
    return MessageResponse(message="Phone removed")


@router.post("/me/phones/{phone_id}/primary", response_model=PhoneResponse)
async def promote_to_primary(
    phone_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> PhoneResponse:
    row = await service.promote_to_primary(db, user.id, phone_id)
    return PhoneResponse.model_validate(row)