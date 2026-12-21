from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.buyers.models import BuyerProfile
from backend.buyers.schemas import (
    BuyerProfileCreate,
    BuyerProfileUpdate,
    DeliveryAddressUpdate,
)
from backend.core.exceptions import ConflictError, NotFoundError


async def get_profile(db: AsyncSession, user_id: uuid.UUID) -> BuyerProfile:
    result = await db.execute(
        select(BuyerProfile).where(BuyerProfile.user_id == user_id)
    )
    profile = result.scalar_one_or_none()
    if profile is None:
        raise NotFoundError("Buyer profile not found")
    return profile


async def create_profile(
    db: AsyncSession, user_id: uuid.UUID, payload: BuyerProfileCreate
) -> BuyerProfile:
    existing = await db.execute(
        select(BuyerProfile).where(BuyerProfile.user_id == user_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("Buyer profile already exists")

    profile = BuyerProfile(
        user_id=user_id,
        business_name=payload.business_name,
        buyer_type=payload.buyer_type,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return profile


async def update_profile(
    db: AsyncSession, user_id: uuid.UUID, payload: BuyerProfileUpdate
) -> BuyerProfile:
    profile = await get_profile(db, user_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(profile, k, v)
    await db.commit()
    await db.refresh(profile)
    return profile


async def update_delivery_address(
    db: AsyncSession, user_id: uuid.UUID, payload: DeliveryAddressUpdate
) -> BuyerProfile:
    profile = await get_profile(db, user_id)
    profile.delivery_address = payload.delivery_address
    profile.lat = payload.lat
    profile.lng = payload.lng
    await db.commit()
    await db.refresh(profile)
    return profile