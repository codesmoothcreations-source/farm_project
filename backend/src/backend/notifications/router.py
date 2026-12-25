from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import CurrentUser, get_db
from backend.notifications import service
from backend.notifications.schemas import (
    NotificationListResponse,
    NotificationResponse,
)


router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    unread_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> NotificationListResponse:
    items, total, unread_count = await service.list_notifications(
        db, user.id, unread_only, page, page_size
    )
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(n) for n in items],
        total=total,
        unread_count=unread_count,
        page=page,
        page_size=page_size,
    )


@router.patch(
    "/{notification_id}/read", response_model=NotificationResponse
)
async def mark_read(
    notification_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    n = await service.mark_read(db, user.id, notification_id)
    return NotificationResponse.model_validate(n)


@router.post("/read-all")
async def mark_all_read(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    count = await service.mark_all_read(db, user.id)
    return {"marked": count}