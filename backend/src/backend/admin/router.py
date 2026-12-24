from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.admin import service
from backend.admin.schemas import (
    AdminUserListResponse,
    AdminUserResponse,
    AuditListResponse,
    AuditLogResponse,
    CommentDeleteRequest,
    DisputeResolveRequest,
    FarmerVerifyRequest,
    ListingModerationRequest,
    LivestreamModerationRequest,
    UserSuspendRequest,
)
from backend.auth.schemas import MessageResponse
from backend.core.deps import get_db, require_admin
from backend.core.enums import PayoutStatus, UserRole, UserStatus
from backend.core.exceptions import ConflictError
from backend.farmers.schemas import FarmerProfileResponse
from backend.listings.schemas import ListingDetailResponse
from backend.livestreams.schemas import LivestreamSummaryResponse
from backend.payments.models import Payout
from backend.payments.schemas import PayoutListResponse, PayoutResponse
from backend.shared.models import User
from backend.shipments.schemas import ShipmentDetailResponse


router = APIRouter(prefix="/admin", tags=["admin"])

AdminUser = Annotated[User, Depends(require_admin)]


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

@router.get("/users", response_model=AdminUserListResponse)
async def list_users(
    _admin: AdminUser,
    db: AsyncSession = Depends(get_db),
    role: UserRole | None = Query(default=None),
    status: UserStatus | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> AdminUserListResponse:
    rows, total = await service.list_users(
        db, role, status, search, page, page_size
    )
    return AdminUserListResponse(
        items=[AdminUserResponse.model_validate(u) for u in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/users/{user_id}/suspend", response_model=AdminUserResponse)
async def suspend_user(
    user_id: uuid.UUID,
    payload: UserSuspendRequest,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> AdminUserResponse:
    user = await service.suspend_user(
        db, admin.id, user_id, payload, _client_ip(request)
    )
    return AdminUserResponse.model_validate(user)


@router.post("/users/{user_id}/reactivate", response_model=AdminUserResponse)
async def reactivate_user(
    user_id: uuid.UUID,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> AdminUserResponse:
    user = await service.reactivate_user(
        db, admin.id, user_id, _client_ip(request)
    )
    return AdminUserResponse.model_validate(user)


# ---------------------------------------------------------------------------
# Farmer verification
# ---------------------------------------------------------------------------

@router.post(
    "/farmers/{user_id}/verify", response_model=FarmerProfileResponse
)
async def verify_farmer(
    user_id: uuid.UUID,
    payload: FarmerVerifyRequest,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> FarmerProfileResponse:
    profile = await service.verify_farmer(
        db, admin.id, user_id, payload, _client_ip(request)
    )
    return FarmerProfileResponse.model_validate(profile)


# ---------------------------------------------------------------------------
# Listings
# ---------------------------------------------------------------------------

@router.post(
    "/listings/{listing_id}/moderate", response_model=ListingDetailResponse
)
async def moderate_listing(
    listing_id: uuid.UUID,
    payload: ListingModerationRequest,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> ListingDetailResponse:
    listing = await service.moderate_listing(
        db, admin.id, listing_id, payload, _client_ip(request)
    )
    return ListingDetailResponse.model_validate(listing)


# ---------------------------------------------------------------------------
# Livestreams
# ---------------------------------------------------------------------------

@router.post(
    "/livestreams/{stream_id}/moderate",
    response_model=LivestreamSummaryResponse,
)
async def moderate_livestream(
    stream_id: uuid.UUID,
    payload: LivestreamModerationRequest,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> LivestreamSummaryResponse:
    livestream = await service.moderate_livestream(
        db, admin.id, stream_id, payload, _client_ip(request)
    )
    return LivestreamSummaryResponse.model_validate(livestream)


@router.delete(
    "/livestreams/comments/{comment_id}", response_model=MessageResponse
)
async def delete_livestream_comment(
    comment_id: uuid.UUID,
    payload: CommentDeleteRequest,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.delete_livestream_comment(
        db, admin.id, comment_id, payload.reason, _client_ip(request)
    )
    return MessageResponse(message="Comment deleted")


# ---------------------------------------------------------------------------
# Disputes
# ---------------------------------------------------------------------------

@router.post(
    "/shipments/{shipment_id}/resolve-dispute",
    response_model=ShipmentDetailResponse,
)
async def resolve_dispute(
    shipment_id: uuid.UUID,
    payload: DisputeResolveRequest,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    shipment = await service.resolve_dispute(
        db, admin.id, shipment_id, payload, _client_ip(request)
    )
    return ShipmentDetailResponse.model_validate(shipment)


# ---------------------------------------------------------------------------
# Payouts
# ---------------------------------------------------------------------------

@router.post("/payouts/{payout_id}/retry", response_model=PayoutResponse)
async def retry_payout(
    payout_id: uuid.UUID,
    request: Request,
    admin: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> PayoutResponse:
    payout = await service.retry_payout(
        db, admin.id, payout_id, _client_ip(request)
    )
    return PayoutResponse.model_validate(payout)


@router.get("/payouts/failed", response_model=PayoutListResponse)
async def list_failed_payouts(
    _admin: AdminUser,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> PayoutListResponse:
    from sqlalchemy import func as sa_func

    total = (
        await db.execute(
            select(sa_func.count(Payout.id)).where(
                Payout.status == PayoutStatus.FAILED
            )
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(Payout)
            .where(Payout.status == PayoutStatus.FAILED)
            .order_by(Payout.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return PayoutListResponse(
        items=[PayoutResponse.model_validate(p) for p in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


# ---------------------------------------------------------------------------
# Audit logs
# ---------------------------------------------------------------------------

@router.get("/audit-logs", response_model=AuditListResponse)
async def list_audit_logs(
    _admin: AdminUser,
    db: AsyncSession = Depends(get_db),
    actor_id: uuid.UUID | None = Query(default=None),
    entity_type: str | None = Query(default=None, max_length=100),
    entity_id: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> AuditListResponse:
    rows, total = await service.list_audit_logs(
        db, actor_id, entity_type, entity_id, page, page_size
    )
    return AuditListResponse(
        items=[AuditLogResponse.model_validate(a) for a in rows],
        total=total,
        page=page,
        page_size=page_size,
    )