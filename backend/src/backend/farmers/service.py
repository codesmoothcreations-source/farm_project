"""
Farmers service — profile + farms.

Notes:
    - Farm deletion is a soft delete (is_active = False). Listings will FK
      farms with ON DELETE RESTRICT, so we never hard-delete.
    - Every farm access filters by owner_id via `_get_owned_farm`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.enums import VerificationStatus
from backend.core.exceptions import ConflictError, NotFoundError
from backend.farmers.models import Farm, FarmerProfile
from backend.farmers.schemas import (
    FarmCreate,
    FarmUpdate,
    FarmerProfileCreate,
    FarmerProfileUpdate,
)


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

async def get_profile(db: AsyncSession, user_id: uuid.UUID) -> FarmerProfile:
    result = await db.execute(
        select(FarmerProfile).where(FarmerProfile.user_id == user_id)
    )
    profile = result.scalar_one_or_none()
    if profile is None:
        raise NotFoundError("Farmer profile not found")
    return profile


async def create_profile(
    db: AsyncSession, user_id: uuid.UUID, payload: FarmerProfileCreate
) -> FarmerProfile:
    existing = await db.execute(
        select(FarmerProfile).where(FarmerProfile.user_id == user_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("Farmer profile already exists")

    profile = FarmerProfile(
        user_id=user_id,
        business_name=payload.business_name,
        bio=payload.bio,
        years_farming=payload.years_farming,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return profile


async def update_profile(
    db: AsyncSession, user_id: uuid.UUID, payload: FarmerProfileUpdate
) -> FarmerProfile:
    profile = await get_profile(db, user_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(profile, k, v)
    await db.commit()
    await db.refresh(profile)
    return profile


async def submit_verification(
    db: AsyncSession, user_id: uuid.UUID, doc_key: str
) -> FarmerProfile:
    profile = await get_profile(db, user_id)
    if profile.verification_status == VerificationStatus.VERIFIED:
        raise ConflictError("Already verified")
    profile.verification_status = VerificationStatus.PENDING
    profile.ghana_card_doc_key = doc_key
    await db.commit()
    await db.refresh(profile)
    return profile


# ---------------------------------------------------------------------------
# Farms
# ---------------------------------------------------------------------------

async def _get_owned_farm(
    db: AsyncSession, farm_id: uuid.UUID, owner_id: uuid.UUID
) -> Farm:
    result = await db.execute(
        select(Farm).where(
            Farm.id == farm_id,
            Farm.owner_id == owner_id,
            Farm.is_active.is_(True),
        )
    )
    farm = result.scalar_one_or_none()
    if farm is None:
        raise NotFoundError("Farm not found")
    return farm


async def create_farm(
    db: AsyncSession, owner_id: uuid.UUID, payload: FarmCreate
) -> Farm:
    farm = Farm(
        owner_id=owner_id,
        name=payload.name,
        region_id=payload.region_id,
        district=payload.district,
        town=payload.town,
        address_text=payload.address_text,
        lat=payload.lat,
        lng=payload.lng,
        size_acres=payload.size_acres,
    )
    db.add(farm)
    await db.commit()
    await db.refresh(farm)
    return farm


async def list_farms(db: AsyncSession, owner_id: uuid.UUID) -> list[Farm]:
    result = await db.execute(
        select(Farm)
        .where(Farm.owner_id == owner_id, Farm.is_active.is_(True))
        .order_by(Farm.created_at.desc())
    )
    return list(result.scalars().all())


async def get_farm(
    db: AsyncSession, farm_id: uuid.UUID, owner_id: uuid.UUID
) -> Farm:
    return await _get_owned_farm(db, farm_id, owner_id)


async def update_farm(
    db: AsyncSession,
    farm_id: uuid.UUID,
    owner_id: uuid.UUID,
    payload: FarmUpdate,
) -> Farm:
    farm = await _get_owned_farm(db, farm_id, owner_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(farm, k, v)
    await db.commit()
    await db.refresh(farm)
    return farm


async def delete_farm(
    db: AsyncSession, farm_id: uuid.UUID, owner_id: uuid.UUID
) -> None:
    """Soft-delete — listings FK farms with ON DELETE RESTRICT."""
    farm = await _get_owned_farm(db, farm_id, owner_id)
    farm.is_active = False
    await db.commit()