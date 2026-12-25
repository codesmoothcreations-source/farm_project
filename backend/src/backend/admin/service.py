"""
Admin backoffice service.

Every privileged action:
    1. Mutates state
    2. Writes an AuditLog row via `_audit()` (non-negotiable)
    3. Optionally notifies the affected user
    4. Commits

All functions accept `ip` so the audit log captures the admin's client IP.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.admin.models import AuditLog
from backend.admin.schemas import (
    DisputeResolveRequest,
    FarmerVerifyRequest,
    ListingModerationRequest,
    LivestreamModerationRequest,
    UserSuspendRequest,
)
from backend.auth.models import RefreshToken, UserCredential
from backend.core.enums import (
    ListingStatus,
    LivestreamStatus,
    PaymentStatus,
    PayoutStatus,
    ShipmentStatus,
    UserRole,
    UserStatus,
    VerificationStatus,
)
from backend.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from backend.farmers.models import FarmerProfile
from backend.listings.models import Listing
from backend.livestreams.models import Livestream, LivestreamComment
from backend.payments.models import Payment, Payout
from backend.shared.models import User
from backend.shared.services import cloudinary_service, paystack_service
from backend.shipments.models import Shipment


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Audit helper (never commits — part of caller's transaction)
# ---------------------------------------------------------------------------

async def _audit(
    db: AsyncSession,
    *,
    actor_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_id: str,
    meta: dict | None = None,
    ip: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            meta=meta or {},
            ip=ip,
        )
    )
    await db.flush()


# ---------------------------------------------------------------------------
# 1. Farmer verification
# ---------------------------------------------------------------------------

async def verify_farmer(
    db: AsyncSession,
    admin_id: uuid.UUID,
    farmer_user_id: uuid.UUID,
    payload: FarmerVerifyRequest,
    ip: str | None,
) -> FarmerProfile:
    profile = (
        await db.execute(
            select(FarmerProfile).where(
                FarmerProfile.user_id == farmer_user_id
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("Farmer profile not found")

    if payload.action == "approve":
        profile.verification_status = VerificationStatus.VERIFIED
        profile.verified_at = datetime.now(timezone.utc)
        action = "farmer.verified"
    else:
        profile.verification_status = VerificationStatus.REJECTED
        profile.verified_at = None
        action = "farmer.rejected"

    await _audit(
        db,
        actor_id=admin_id,
        action=action,
        entity_type="farmer",
        entity_id=str(farmer_user_id),
        meta={"note": payload.note},
        ip=ip,
    )

    from backend.notifications.service import notify

    await notify(
        db,
        user_id=farmer_user_id,
        type="farmer.verification",
        title=f"Verification {payload.action}d",
        body=payload.note
        or f"Your farm verification was {payload.action}d.",
        also_email=True,
    )

    await db.commit()
    await db.refresh(profile)
    return profile


# ---------------------------------------------------------------------------
# 2. User suspend / reactivate
# ---------------------------------------------------------------------------

async def suspend_user(
    db: AsyncSession,
    admin_id: uuid.UUID,
    target_user_id: uuid.UUID,
    payload: UserSuspendRequest,
    ip: str | None,
) -> User:
    user = (
        await db.execute(select(User).where(User.id == target_user_id))
    ).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")
    if user.role == UserRole.ADMIN:
        raise ValidationError("Cannot suspend an admin")

    now = datetime.now(timezone.utc)

    # Bump token_version → invalidates every issued access JWT.
    await db.execute(
        update(UserCredential)
        .where(UserCredential.user_id == target_user_id)
        .values(token_version=UserCredential.token_version + 1)
    )

    # Revoke all refresh tokens → no re-auth.
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == target_user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    user.status = UserStatus.SUSPENDED

    await _audit(
        db,
        actor_id=admin_id,
        action="user.suspended",
        entity_type="user",
        entity_id=str(target_user_id),
        meta={"reason": payload.reason},
        ip=ip,
    )

    await db.commit()
    await db.refresh(user)
    return user


async def reactivate_user(
    db: AsyncSession,
    admin_id: uuid.UUID,
    target_user_id: uuid.UUID,
    ip: str | None,
) -> User:
    user = (
        await db.execute(select(User).where(User.id == target_user_id))
    ).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")

    user.status = UserStatus.ACTIVE

    await _audit(
        db,
        actor_id=admin_id,
        action="user.reactivated",
        entity_type="user",
        entity_id=str(target_user_id),
        ip=ip,
    )

    await db.commit()
    await db.refresh(user)
    return user


# ---------------------------------------------------------------------------
# 3. Listing moderation
# ---------------------------------------------------------------------------

async def moderate_listing(
    db: AsyncSession,
    admin_id: uuid.UUID,
    listing_id: uuid.UUID,
    payload: ListingModerationRequest,
    ip: str | None,
) -> Listing:
    listing = (
        await db.execute(select(Listing).where(Listing.id == listing_id))
    ).scalar_one_or_none()
    if listing is None:
        raise NotFoundError("Listing not found")

    old_status = listing.status
    if payload.action == "remove":
        listing.status = ListingStatus.REMOVED
        action = "listing.removed"
    else:
        # Restore as PAUSED — farmer must republish. Safer than auto-active.
        listing.status = ListingStatus.PAUSED
        action = "listing.restored"

    await _audit(
        db,
        actor_id=admin_id,
        action=action,
        entity_type="listing",
        entity_id=str(listing_id),
        meta={
            "old_status": old_status.value,
            "reason": payload.reason,
        },
        ip=ip,
    )

    from backend.notifications.service import notify

    await notify(
        db,
        user_id=listing.farmer_id,
        type="listing.moderated",
        title=f"Listing {payload.action}d",
        body=f"'{listing.title}' was {payload.action}d by an admin. Reason: {payload.reason}",
        data={"listing_id": str(listing_id)},
        also_email=True,
    )

    await db.commit()
    await db.refresh(listing)
    return listing


# ---------------------------------------------------------------------------
# 4. Livestream moderation + comment deletion
# ---------------------------------------------------------------------------

async def moderate_livestream(
    db: AsyncSession,
    admin_id: uuid.UUID,
    stream_id: uuid.UUID,
    payload: LivestreamModerationRequest,
    ip: str | None,
) -> Livestream:
    livestream = (
        await db.execute(
            select(Livestream).where(Livestream.id == stream_id)
        )
    ).scalar_one_or_none()
    if livestream is None:
        raise NotFoundError("Livestream not found")

    now = datetime.now(timezone.utc)

    if payload.action == "ban":
        if (
            livestream.status == LivestreamStatus.LIVE
            and livestream.provider_stream_id
        ):
            await cloudinary_service.delete_live_input(
                livestream.provider_stream_id
            )
        livestream.status = LivestreamStatus.CANCELLED
        livestream.cancelled_reason = f"Admin ban: {payload.reason}"
        if livestream.ended_at is None:
            livestream.ended_at = now
        action = "livestream.banned"
    else:
        if (
            livestream.status == LivestreamStatus.LIVE
            and livestream.provider_stream_id
        ):
            await cloudinary_service.delete_live_input(
                livestream.provider_stream_id
            )
        livestream.status = LivestreamStatus.ENDED
        if livestream.ended_at is None:
            livestream.ended_at = now
        action = "livestream.ended_by_admin"

    await _audit(
        db,
        actor_id=admin_id,
        action=action,
        entity_type="livestream",
        entity_id=str(stream_id),
        meta={"reason": payload.reason},
        ip=ip,
    )

    await db.commit()
    await db.refresh(livestream)
    return livestream


async def delete_livestream_comment(
    db: AsyncSession,
    admin_id: uuid.UUID,
    comment_id: uuid.UUID,
    reason: str,
    ip: str | None,
) -> None:
    comment = (
        await db.execute(
            select(LivestreamComment).where(
                LivestreamComment.id == comment_id
            )
        )
    ).scalar_one_or_none()
    if comment is None:
        raise NotFoundError("Comment not found")

    stream_id = comment.livestream_id
    sender_id = comment.sender_id

    await db.delete(comment)

    await _audit(
        db,
        actor_id=admin_id,
        action="livestream_comment.deleted",
        entity_type="livestream_comment",
        entity_id=str(comment_id),
        meta={
            "stream_id": str(stream_id),
            "sender_id": str(sender_id) if sender_id else None,
            "reason": reason,
        },
        ip=ip,
    )

    await db.commit()


# ---------------------------------------------------------------------------
# 5. Dispute resolution
# ---------------------------------------------------------------------------

async def resolve_dispute(
    db: AsyncSession,
    admin_id: uuid.UUID,
    shipment_id: uuid.UUID,
    payload: DisputeResolveRequest,
    ip: str | None,
) -> Shipment:
    shipment = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.order))
            .where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None:
        raise NotFoundError("Shipment not found")

    if shipment.status != ShipmentStatus.DISPUTED:
        raise ConflictError("Shipment is not in disputed state")

    payment = (
        await db.execute(
            select(Payment).where(
                Payment.order_id == shipment.order_id,
                Payment.status == PaymentStatus.SUCCESS,
            )
        )
    ).scalar_one_or_none()
    if payment is None:
        raise NotFoundError("No successful payment found for this order")

    if payload.outcome == "refund_buyer":
        refund_amount = (
            shipment.subtotal_pesewas + shipment.delivery_fee_pesewas
        )
        try:
            await paystack_service.refund_transaction(
                payment.reference, refund_amount
            )
        except Exception:
            await db.rollback()
            raise

        payment.status = PaymentStatus.REFUNDED
        shipment.status = ShipmentStatus.CANCELLED
        shipment.cancelled_reason = (
            f"Dispute resolved in buyer's favor: {payload.note}"
        )
        # Payouts stay cancelled (already cancelled when dispute opened)

    else:  # favor_farmer
        await db.execute(
            update(Payout)
            .where(
                Payout.shipment_id == shipment_id,
                Payout.status == PayoutStatus.CANCELLED,
            )
            .values(
                status=PayoutStatus.PENDING,
                provider_reference=None,
            )
        )
        shipment.status = ShipmentStatus.BUYER_CONFIRMED

    await _audit(
        db,
        actor_id=admin_id,
        action=f"dispute.resolved.{payload.outcome}",
        entity_type="shipment",
        entity_id=str(shipment_id),
        meta={
            "outcome": payload.outcome,
            "note": payload.note,
            "order_id": str(shipment.order_id),
        },
        ip=ip,
    )

    from backend.notifications.service import notify

    if shipment.order is not None:
        await notify(
            db,
            user_id=shipment.order.buyer_id,
            type="dispute.resolved",
            title="Dispute resolved",
            body=f"Dispute for order {shipment.order.order_number} resolved ({payload.outcome}). Note: {payload.note}",
            data={"shipment_id": str(shipment_id)},
            also_email=True,
        )
    await notify(
        db,
        user_id=shipment.farmer_id,
        type="dispute.resolved",
        title="Dispute resolved",
        body=f"Dispute for order {shipment.order.order_number if shipment.order else ''} resolved ({payload.outcome}). Note: {payload.note}",
        data={"shipment_id": str(shipment_id)},
        also_email=True,
    )

    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# 6. Payout retry
# ---------------------------------------------------------------------------

async def retry_payout(
    db: AsyncSession,
    admin_id: uuid.UUID,
    payout_id: uuid.UUID,
    ip: str | None,
) -> Payout:
    payout = (
        await db.execute(select(Payout).where(Payout.id == payout_id))
    ).scalar_one_or_none()
    if payout is None:
        raise NotFoundError("Payout not found")
    if payout.status != PayoutStatus.FAILED:
        raise ConflictError("Only failed payouts can be retried")

    payout.status = PayoutStatus.PENDING
    payout.provider_reference = None
    payout.provider_payload = None

    await _audit(
        db,
        actor_id=admin_id,
        action="payout.retried",
        entity_type="payout",
        entity_id=str(payout_id),
        meta={"previous_status": "failed"},
        ip=ip,
    )

    await db.commit()
    await db.refresh(payout)
    return payout


# ---------------------------------------------------------------------------
# 7. Reads
# ---------------------------------------------------------------------------

async def list_users(
    db: AsyncSession,
    role_filter: UserRole | None,
    status_filter: UserStatus | None,
    search: str | None,
    page: int,
    page_size: int,
) -> tuple[list[User], int]:
    conditions = []
    if role_filter is not None:
        conditions.append(User.role == role_filter)
    if status_filter is not None:
        conditions.append(User.status == status_filter)
    if search:
        like = f"%{search}%"
        conditions.append(
            User.email.ilike(like) | User.full_name.ilike(like)
        )

    base = select(User.id)
    if conditions:
        base = base.where(*conditions)
    total = (
        await db.execute(
            select(func.count()).select_from(base.subquery())
        )
    ).scalar_one()

    stmt = select(User)
    if conditions:
        stmt = stmt.where(*conditions)
    stmt = (
        stmt.order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), int(total)


async def list_audit_logs(
    db: AsyncSession,
    actor_id: uuid.UUID | None,
    entity_type: str | None,
    entity_id: str | None,
    page: int,
    page_size: int,
) -> tuple[list[AuditLog], int]:
    conditions = []
    if actor_id is not None:
        conditions.append(AuditLog.actor_id == actor_id)
    if entity_type is not None:
        conditions.append(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        conditions.append(AuditLog.entity_id == entity_id)

    base = select(AuditLog.id)
    if conditions:
        base = base.where(*conditions)
    total = (
        await db.execute(
            select(func.count()).select_from(base.subquery())
        )
    ).scalar_one()

    stmt = select(AuditLog)
    if conditions:
        stmt = stmt.where(*conditions)
    stmt = (
        stmt.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), int(total)