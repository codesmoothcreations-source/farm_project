from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import CurrentBuyer, CurrentUser, get_db
from backend.core.enums import PayeeType
from backend.reviews import service
from backend.reviews.schemas import (
    ReviewCreate,
    ReviewListResponse,
    ReviewResponse,
    ReviewWithNamesResponse,
)


router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.post(
    "",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_review(
    payload: ReviewCreate,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> ReviewResponse:
    review = await service.create_review(db, user.id, payload)
    return ReviewResponse.model_validate(review)


@router.get("/me", response_model=ReviewListResponse)
async def list_my_reviews(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ReviewListResponse:
    """Reviews the current user has written, with reviewee display names."""
    reviews, total = await service.list_reviews_written(
        db, user.id, page, page_size
    )

    # Batch-resolve reviewee names to avoid N+1.
    reviewee_ids = {r.reviewee_id for r in reviews}
    names = await service._load_user_names(db, reviewee_ids)

    items: list[ReviewWithNamesResponse] = []
    for r in reviews:
        item = ReviewWithNamesResponse.model_validate(r)
        item.reviewee_name = names.get(r.reviewee_id, "")
        items.append(item)

    return ReviewListResponse(
        items=items, total=total, page=page, page_size=page_size
    )


@router.get("/user/{user_id}", response_model=ReviewListResponse)
async def list_reviews_for_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    reviewee_type: PayeeType | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ReviewListResponse:
    """Public — reviews about any user (as reviewee).

    Returns an empty list for users with no reviews; does NOT 404 on
    unknown or unreviewed user_ids.
    """
    reviews, total = await service.list_reviews_received(
        db, user_id, reviewee_type, page, page_size
    )

    # Batch-resolve both reviewer + reviewee names.
    user_ids: set[uuid.UUID] = set()
    for r in reviews:
        user_ids.add(r.reviewer_id)
        user_ids.add(r.reviewee_id)
    names = await service._load_user_names(db, user_ids)

    items: list[ReviewWithNamesResponse] = []
    for r in reviews:
        item = ReviewWithNamesResponse.model_validate(r)
        item.reviewer_name = names.get(r.reviewer_id, "")
        item.reviewee_name = names.get(r.reviewee_id, "")
        items.append(item)

    return ReviewListResponse(
        items=items, total=total, page=page, page_size=page_size
    )