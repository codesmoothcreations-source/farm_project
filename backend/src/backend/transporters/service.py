from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.exceptions import ConflictError, NotFoundError
from backend.transporters.models import TransporterProfile
from backend.transporters.schemas import (
    AvailabilityUpdate,
    TransporterProfileCreate,
    TransporterProfileUpdate,
)


async def get_profile(db: AsyncSession, user_id: uuid.UUID) -> TransporterProfile:
    result = await db.execute(
        select(TransporterProfile).where(TransporterProfile.user_id == user_id)
    )
    profile = result.scalar_one_or_none()
    if profile is None:
        raise NotFoundError("Transporter profile not found")
    return profile


async def create_profile(
    db: AsyncSession, user_id: uuid.UUID, payload: TransporterProfileCreate
) -> TransporterProfile:
    existing = await db.execute(
        select(TransporterProfile).where(TransporterProfile.user_id == user_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("Transporter profile already exists")

    profile = TransporterProfile(
        user_id=user_id,
        company_name=payload.company_name,
        vehicle_type=payload.vehicle_type,
        vehicle_plate=payload.vehicle_plate,
        capacity_kg=payload.capacity_kg,
        operating_region_ids=payload.operating_region_ids,
        base_lat=payload.base_lat,
        base_lng=payload.base_lng,
        radius_km=payload.radius_km,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return profile


async def update_profile(
    db: AsyncSession, user_id: uuid.UUID, payload: TransporterProfileUpdate
) -> TransporterProfile:
    profile = await get_profile(db, user_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(profile, k, v)
    await db.commit()
    await db.refresh(profile)
    return profile


async def set_availability(
    db: AsyncSession, user_id: uuid.UUID, payload: AvailabilityUpdate
) -> TransporterProfile:
    """Toggle availability. No state-transition validation in V1."""
    profile = await get_profile(db, user_id)
    profile.status = payload.status
    await db.commit()
    await db.refresh(profile)
    return profile