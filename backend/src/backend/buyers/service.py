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
from backend.core.enums import ListingStatus
from backend.listings.models import Listing
from backend.buyers.models import BuyerProfile, SavedListing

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


async def save_listing(
    db: AsyncSession, user_id: uuid.UUID, listing_id: uuid.UUID
) -> SavedListing:
    """Idempotent save. 404 if listing missing or inactive."""
    listing = (
        await db.execute(
            select(Listing).where(
                Listing.id == listing_id,
                Listing.status == ListingStatus.ACTIVE,
            )
        )
    ).scalar_one_or_none()
    if listing is None:
        raise NotFoundError("Listing not found")

    existing = (
        await db.execute(
            select(SavedListing).where(
                SavedListing.user_id == user_id,
                SavedListing.listing_id == listing_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing  # idempotent — no error on re-save

    row = SavedListing(user_id=user_id, listing_id=listing_id)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def unsave_listing(
    db: AsyncSession, user_id: uuid.UUID, listing_id: uuid.UUID
) -> None:
    """Idempotent — silent if not saved."""
    row = (
        await db.execute(
            select(SavedListing).where(
                SavedListing.user_id == user_id,
                SavedListing.listing_id == listing_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return
    await db.delete(row)
    await db.commit()


async def list_saved_listings(
    db: AsyncSession, user_id: uuid.UUID
) -> list[tuple[SavedListing, Listing]]:
    """Return (saved_row, listing) pairs, newest first, active listings only."""
    result = await db.execute(
        select(SavedListing, Listing)
        .join(Listing, SavedListing.listing_id == Listing.id)
        .where(
            SavedListing.user_id == user_id,
            Listing.status == ListingStatus.ACTIVE,
        )
        .order_by(SavedListing.created_at.desc())
    )
    return [(row[0], row[1]) for row in result.all()]