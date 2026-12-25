"""
Reviews service — create, recalculate aggregate ratings, list.

All writes own their transaction. Recalculation is full-aggregate (never
incremental) to avoid float drift; the profile row is locked with
SELECT ... FOR UPDATE so concurrent reviews on the same reviewee serialize
correctly.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import PayeeType, ShipmentStatus
from backend.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from backend.farmers.models import FarmerProfile
from backend.reviews.models import Review
from backend.reviews.schemas import ReviewCreate
from backend.shared.models import User
from backend.shipments.models import Shipment
from backend.transporters.models import TransporterProfile


# ---------------------------------------------------------------------------
# Create + recalculate
# ---------------------------------------------------------------------------

async def create_review(
    db: AsyncSession, reviewer_id: uuid.UUID, payload: ReviewCreate
) -> Review:
    """Buyer submits a review for the farmer or transporter of a shipment.

    Locking discipline:
        - The profile row (FarmerProfile or TransporterProfile) is locked
          FOR UPDATE before the aggregate query. Two concurrent reviews on
          the same reviewee serialize — the second waits, sees both rows,
          and computes the correct average.
    """
    # 1. Load shipment + order (eager).
    shipment = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.order))
            .where(Shipment.id == payload.shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None:
        raise NotFoundError("Shipment not found")

    # 2. Reviewer must be the buyer of the order.
    if shipment.order.buyer_id != reviewer_id:
        raise ForbiddenError(
            "Only the buyer of this order can submit a review"
        )

    # 3. Shipment state gate — only after buyer confirmation / completion.
    allowed = (
        ShipmentStatus.BUYER_CONFIRMED,
        ShipmentStatus.COMPLETED,
    )
    if shipment.status not in allowed:
        raise ConflictError(
            f"Cannot review shipment in status '{shipment.status.value}' — "
            "reviews are accepted after buyer confirmation"
        )

    # 4. Derive reviewee_id from the shipment.
    if payload.reviewee_type == PayeeType.FARMER:
        reviewee_id = shipment.farmer_id
    elif payload.reviewee_type == PayeeType.TRANSPORTER:
        if shipment.transporter_id is None:
            raise ValidationError("This shipment had no transporter to review")
        reviewee_id = shipment.transporter_id
    else:
        raise ValidationError("Invalid reviewee_type")

    # 5. Pre-check duplicate — clean 409 before insert.
    existing = (
        await db.execute(
            select(Review).where(
                Review.shipment_id == shipment.id,
                Review.reviewee_id == reviewee_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            "You have already reviewed this participant for this shipment"
        )

    # 6. Insert review.
    review = Review(
        shipment_id=shipment.id,
        reviewer_id=reviewer_id,
        reviewee_id=reviewee_id,
        reviewee_type=payload.reviewee_type,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(review)
    try:
        await db.flush()  # assigns review.id + makes row visible to next SELECT
    except IntegrityError:
        # Race: two identical submissions slipped past the pre-check.
        await db.rollback()
        raise ConflictError(
            "You have already reviewed this participant for this shipment"
        )

    # 7. Lock the profile row FOR UPDATE, then full-aggregate.
    if payload.reviewee_type == PayeeType.FARMER:
        profile = (
            await db.execute(
                select(FarmerProfile)
                .where(FarmerProfile.user_id == reviewee_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if profile is None:
            await db.rollback()
            raise NotFoundError("Farmer profile not found")
    else:
        profile = (
            await db.execute(
                select(TransporterProfile)
                .where(TransporterProfile.user_id == reviewee_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if profile is None:
            await db.rollback()
            raise NotFoundError("Transporter profile not found")

    stats = (
        await db.execute(
            select(
                func.avg(Review.rating),
                func.count(Review.id),
            ).where(
                Review.reviewee_id == reviewee_id,
                Review.reviewee_type == payload.reviewee_type,
            )
        )
    ).one()
    avg_rating, count = stats

    # Decimal-safe rounding — Numeric(3,2) column on the profile.
    if avg_rating is not None:
        profile.rating_avg = Decimal(str(round(float(avg_rating), 2)))
    else:
        profile.rating_avg = Decimal("0.00")
    profile.rating_count = int(count)

    # 8. Commit.
    await db.commit()
    await db.refresh(review)
    return review


# ---------------------------------------------------------------------------
# List endpoints
# ---------------------------------------------------------------------------

async def list_reviews_written(
    db: AsyncSession,
    reviewer_id: uuid.UUID,
    page: int,
    page_size: int,
) -> tuple[list[Review], int]:
    """Reviews this user has written (as reviewer), newest first."""
    base = select(Review.id).where(Review.reviewer_id == reviewer_id)
    total = (
        await db.execute(
            select(func.count()).select_from(base.subquery())
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(Review)
            .where(Review.reviewer_id == reviewer_id)
            .order_by(Review.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


async def list_reviews_received(
    db: AsyncSession,
    reviewee_id: uuid.UUID,
    reviewee_type: PayeeType | None,
    page: int,
    page_size: int,
) -> tuple[list[Review], int]:
    """Reviews about this user (as reviewee), newest first.

    Public — no auth required. Empty list is valid (do not 404 on unknown
    or unreviewed users).
    """
    conditions = [Review.reviewee_id == reviewee_id]
    if reviewee_type is not None:
        conditions.append(Review.reviewee_type == reviewee_type)

    base = select(Review.id).where(*conditions)
    total = (
        await db.execute(
            select(func.count()).select_from(base.subquery())
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(Review)
            .where(*conditions)
            .order_by(Review.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


# ---------------------------------------------------------------------------
# Bulk user-name resolver (used by router to populate display names)
# ---------------------------------------------------------------------------

async def _load_user_names(
    db: AsyncSession, user_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Resolve user_id -> full_name in one query. Empty set -> {}."""
    if not user_ids:
        return {}
    rows = await db.execute(
        select(User.id, User.full_name).where(User.id.in_(user_ids))
    )
    return {row[0]: row[1] for row in rows}