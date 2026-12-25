from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import EnquiryStatus, ListingStatus, UserRole
from backend.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from backend.enquiries.models import Enquiry, EnquiryMessage
from backend.enquiries.schemas import (
    EnquiryCreate,
    EnquiryMessageCreate,
    EnquiryStatusUpdate,
)
from backend.listings.models import Listing


async def create_enquiry(
    db: AsyncSession, buyer_id: uuid.UUID, payload: EnquiryCreate
) -> Enquiry:
    listing = (
        await db.execute(
            select(Listing).where(
                Listing.id == payload.listing_id,
                Listing.status == ListingStatus.ACTIVE,
            )
        )
    ).scalar_one_or_none()
    if listing is None:
        raise NotFoundError("Listing not found")

    if listing.farmer_id == buyer_id:
        raise ValidationError("Cannot enquire on own listing")

    # One active (OPEN or REPLIED) enquiry per (buyer, listing).
    existing = (
        await db.execute(
            select(Enquiry).where(
                Enquiry.listing_id == payload.listing_id,
                Enquiry.buyer_id == buyer_id,
                Enquiry.status.in_(
                    [EnquiryStatus.OPEN, EnquiryStatus.REPLIED]
                ),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            "You already have an open enquiry for this listing"
        )

    enquiry = Enquiry(
        listing_id=payload.listing_id,
        buyer_id=buyer_id,
        farmer_id=listing.farmer_id,  # denormalized from listing
        quantity_requested=payload.quantity_requested,
        proposed_price_per_unit_pesewas=payload.proposed_price_per_unit_pesewas,
        status=EnquiryStatus.OPEN,
    )
    db.add(enquiry)
    await db.flush()  # get enquiry.id without committing

    db.add(
        EnquiryMessage(
            enquiry_id=enquiry.id,
            sender_id=buyer_id,
            body=payload.initial_message,
        )
    )

    # Phase 9: notify farmer.
    from backend.notifications.service import notify

    await notify(
        db,
        user_id=listing.farmer_id,
        type="enquiry.received",
        title="New enquiry on your listing",
        body=f"Someone is interested in '{listing.title}'.",
        data={
            "enquiry_id": str(enquiry.id),
            "listing_id": str(listing.id),
        },
        also_email=True,
    )

    await db.commit()

    # Re-fetch with messages eager-loaded for the response.
    return await get_enquiry_for_user(db, enquiry.id, buyer_id)


async def get_enquiry_for_user(
    db: AsyncSession, enquiry_id: uuid.UUID, user_id: uuid.UUID
) -> Enquiry:
    result = await db.execute(
        select(Enquiry)
        .options(selectinload(Enquiry.messages))
        .where(
            Enquiry.id == enquiry_id,
            or_(
                Enquiry.buyer_id == user_id,
                Enquiry.farmer_id == user_id,
            ),
        )
    )
    enquiry = result.scalar_one_or_none()
    if enquiry is None:
        raise NotFoundError("Enquiry not found")
    return enquiry


async def send_message(
    db: AsyncSession,
    enquiry_id: uuid.UUID,
    sender_id: uuid.UUID,
    payload: EnquiryMessageCreate,
) -> EnquiryMessage:
    enquiry = await get_enquiry_for_user(db, enquiry_id, sender_id)

    if enquiry.status == EnquiryStatus.CLOSED:
        raise ConflictError("Enquiry is closed")

    msg = EnquiryMessage(
        enquiry_id=enquiry_id,
        sender_id=sender_id,
        body=payload.body,
    )
    db.add(msg)

    enquiry.last_activity_at = datetime.now(timezone.utc)

    # Phase 9: notify the other party.
    other_id = (
        enquiry.farmer_id
        if sender_id == enquiry.buyer_id
        else enquiry.buyer_id
    )
    from backend.notifications.service import notify

    await notify(
        db,
        user_id=other_id,
        type="enquiry.message",
        title="New message",
        body=f"New message in your enquiry: {payload.body[:100]}",
        data={"enquiry_id": str(enquiry.id)},
        also_email=False,
    )

    # My auto auto-status check
    # First farmer reply flips OPEN → REPLIED. Later messages don't touch status.
    if (
        sender_id == enquiry.farmer_id
        and enquiry.status == EnquiryStatus.OPEN
    ):
        enquiry.status = EnquiryStatus.REPLIED

    await db.commit()
    await db.refresh(msg)
    return msg


async def update_status(
    db: AsyncSession,
    enquiry_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: EnquiryStatusUpdate,
) -> Enquiry:
    enquiry = await get_enquiry_for_user(db, enquiry_id, user_id)

    if enquiry.status == EnquiryStatus.CLOSED:
        raise ConflictError("Enquiry is closed")

    # Only the farmer can accept/decline; either party can close.
    if payload.status in (EnquiryStatus.ACCEPTED, EnquiryStatus.DECLINED):
        if user_id != enquiry.farmer_id:
            raise ForbiddenError("Only farmer can accept or decline")

    enquiry.status = payload.status
    enquiry.last_activity_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(enquiry)
    return enquiry


async def get_inbox(
    db: AsyncSession,
    user_id: uuid.UUID,
    user_role: UserRole,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Enquiry], int]:
    if user_role == UserRole.FARMER:
        base_where = Enquiry.farmer_id == user_id
    elif user_role == UserRole.BUYER:
        base_where = Enquiry.buyer_id == user_id
    else:
        raise ForbiddenError(
            "Only farmers and buyers have enquiry inboxes"
        )

    total = (
        await db.execute(
            select(func.count()).select_from(
                select(Enquiry.id).where(base_where).subquery()
            )
        )
    ).scalar_one()

    stmt = (
        select(Enquiry)
        .where(base_where)
        .order_by(Enquiry.last_activity_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), total