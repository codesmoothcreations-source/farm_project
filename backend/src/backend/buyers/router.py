from __future__ import annotations
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.buyers import service
from backend.buyers.schemas import (
    BuyerProfileCreate,
    BuyerProfileResponse,
    BuyerProfileUpdate,
    DeliveryAddressUpdate,
    SavedListingDetailResponse,
    SavedListingResponse,
)
from backend.listings.schemas import ListingSummaryResponse
from backend.auth.schemas import MessageResponse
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


saved_router = APIRouter(prefix="/saved-listings", tags=["saved-listings"])

@saved_router.post(
    "/{listing_id}",
    response_model=SavedListingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def save_listing(
    listing_id: uuid.UUID,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> SavedListingResponse:
    row = await service.save_listing(db, user.id, listing_id)
    return SavedListingResponse.model_validate(row)


@saved_router.delete("/{listing_id}", response_model=MessageResponse)
async def unsave_listing(
    listing_id: uuid.UUID,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.unsave_listing(db, user.id, listing_id)
    return MessageResponse(message="Removed from saved")


@saved_router.get("", response_model=list[SavedListingDetailResponse])
async def list_saved(
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> list[SavedListingDetailResponse]:
    rows = await service.list_saved_listings(db, user.id)
    return [
        SavedListingDetailResponse(
            listing_id=saved.listing_id,
            created_at=saved.created_at,
            listing=ListingSummaryResponse.model_validate(listing),
        )
        for saved, listing in rows
    ]
