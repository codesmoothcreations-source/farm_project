from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth.schemas import MessageResponse
from backend.core.deps import CurrentFarmer, get_db
from backend.core.enums import DeliveryMethod
from backend.core.exceptions import NotFoundError
from backend.listings import service
from backend.listings.schemas import (
    FarmBriefResponse,
    ListingCreate,
    ListingDetailResponse,
    ListingImageCreate,
    ListingImageResponse,
    ListingSearchResponse,
    ListingSummaryResponse,
    ListingUpdate,
)


router = APIRouter(prefix="/listings", tags=["listings"])


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=ListingDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_listing(
    payload: ListingCreate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> ListingDetailResponse:
    listing = await service.create_listing(db, user.id, payload)
    return ListingDetailResponse.model_validate(listing)


# ---------------------------------------------------------------------------
# Browse (public)
# ---------------------------------------------------------------------------

@router.get("", response_model=ListingSearchResponse)
async def search_listings(
    db: AsyncSession = Depends(get_db),
    q: str | None = Query(default=None, max_length=200),
    crop_id: int | None = None,
    region_id: int | None = None,
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    delivery_method: DeliveryMethod | None = None,
    is_organic: bool | None = None,
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    max_distance_km: float | None = Query(default=None, gt=0),
    sort: str = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ListingSearchResponse:
    results, total = await service.search_listings(
        db,
        q=q,
        crop_id=crop_id,
        region_id=region_id,
        min_price=min_price,
        max_price=max_price,
        delivery_method=delivery_method,
        is_organic=is_organic,
        lat=lat,
        lng=lng,
        max_distance_km=max_distance_km,
        sort=sort,
        page=page,
        page_size=page_size,
    )

    items: list[ListingSummaryResponse] = []
    for listing, distance in results:
        item = ListingSummaryResponse.model_validate(listing)
        item.distance_km = distance
        items.append(item)

    return ListingSearchResponse(
        items=items, total=total, page=page, page_size=page_size
    )


# ---------------------------------------------------------------------------
# Detail (public)
# ---------------------------------------------------------------------------

@router.get("/{listing_id}", response_model=ListingDetailResponse)
async def get_listing(
    listing_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> ListingDetailResponse:
    detail = await service.get_listing_detail(db, listing_id)
    if detail is None:
        raise NotFoundError("Listing not found")
    listing, farm = detail

    resp = ListingDetailResponse.model_validate(listing)
    if farm is not None:
        resp.farm = FarmBriefResponse.model_validate(farm)

    new_count = await service.increment_view_count(db, listing_id)
    if new_count is not None:
        resp.view_count = new_count

    return resp


# ---------------------------------------------------------------------------
# Update / Delete (farmer)
# ---------------------------------------------------------------------------

@router.patch("/{listing_id}", response_model=ListingDetailResponse)
async def update_listing(
    listing_id: uuid.UUID,
    payload: ListingUpdate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> ListingDetailResponse:
    listing = await service.update_listing(db, user.id, listing_id, payload)
    return ListingDetailResponse.model_validate(listing)


@router.delete("/{listing_id}", response_model=MessageResponse)
async def delete_listing(
    listing_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.delete_listing(db, user.id, listing_id)
    return MessageResponse(message="Listing removed")


# ---------------------------------------------------------------------------
# Images (farmer)
# ---------------------------------------------------------------------------

@router.post(
    "/{listing_id}/images",
    response_model=ListingImageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_image(
    listing_id: uuid.UUID,
    payload: ListingImageCreate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> ListingImageResponse:
    img = await service.add_image(db, user.id, listing_id, payload)
    return ListingImageResponse.model_validate(img)


@router.delete(
    "/{listing_id}/images/{image_id}",
    response_model=MessageResponse,
)
async def delete_image(
    listing_id: uuid.UUID,
    image_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.delete_image(db, user.id, listing_id, image_id)
    return MessageResponse(message="Image removed")