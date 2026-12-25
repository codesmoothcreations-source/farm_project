"""
Notifications service — in-app notification CRUD + fire-and-forget email.

Email is best-effort: `asyncio.create_task` sends a background message,
never blocking the caller. If email fails, it's logged, never raised.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.core.enums import NotificationChannel
from backend.core.exceptions import NotFoundError
from backend.notifications.models import Notification
from backend.shared.models import User


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Core fan-out
# ---------------------------------------------------------------------------

async def notify(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    type: str,
    title: str,
    body: str | None = None,
    data: dict | None = None,
    also_email: bool = False,
) -> Notification:
    """Insert an in-app notification. Optionally fire an email in background.

    Caller commits. If the triggering transaction rolls back, the
    notification row rolls back with it (correct behaviour).

    NOTE: when `also_email=True`, an email is scheduled via
    `asyncio.create_task` immediately. Rare race: email may send even if
    the caller's transaction later rolls back. Acceptable for V1 —
    triggering transactions don't roll back in normal flow.
    """
    notification = Notification(
        user_id=user_id,
        channel=NotificationChannel.IN_APP,
        type=type,
        title=title,
        body=body,
        data=data or {},
    )
    db.add(notification)
    await db.flush()

    if also_email:
        # Load user email lazily — only when we actually need to send.
        user_email = (
            await db.execute(select(User.email).where(User.id == user_id))
        ).scalar_one_or_none()
        if user_email:
            asyncio.create_task(_send_email_bg(user_email, title, body))

    return notification


async def notify_many(
    db: AsyncSession,
    *,
    user_ids: list[uuid.UUID],
    type: str,
    title: str,
    body: str | None = None,
    data: dict | None = None,
    also_email: bool = False,
) -> None:
    """Fan out the same notification to multiple users.

    V1: loops notify(). Fine for small recipient lists (2-5). Large
    broadcasts in V2 should use bulk insert.
    """
    for uid in user_ids:
        await notify(
            db,
            user_id=uid,
            type=type,
            title=title,
            body=body,
            data=data,
            also_email=also_email,
        )


# ---------------------------------------------------------------------------
# Reads / writes
# ---------------------------------------------------------------------------

async def list_notifications(
    db: AsyncSession,
    user_id: uuid.UUID,
    unread_only: bool,
    page: int,
    page_size: int,
) -> tuple[list[Notification], int, int]:
    """Return (items, total, unread_count)."""
    conditions = [Notification.user_id == user_id]
    if unread_only:
        conditions.append(Notification.read_at.is_(None))

    total = (
        await db.execute(
            select(func.count())
            .select_from(select(Notification.id).where(*conditions).subquery())
        )
    ).scalar_one()

    unread_count = (
        await db.execute(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return list(rows), int(total), int(unread_count)


async def mark_read(
    db: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID
) -> Notification:
    notification = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if notification is None:
        raise NotFoundError("Notification not found")

    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(notification)
    return notification


async def mark_all_read(db: AsyncSession, user_id: uuid.UUID) -> int:
    result = await db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=datetime.now(timezone.utc))
        .returning(Notification.id)
    )
    count = len(result.all())
    await db.commit()
    return count


# ---------------------------------------------------------------------------
# Background email (never raises)
# ---------------------------------------------------------------------------

async def _send_email_bg(
    email: str, title: str, body: str | None
) -> None:
    try:
        from backend.shared.services.email_service import send_email

        html = (
            f"<h2>{title}</h2>"
            f"<p>{body or ''}</p>"
            f"<p><a href='{settings.APP_URL}'>Open FarmConnect</a></p>"
        )
        await send_email(
            to=email,
            subject=f"FarmConnect — {title}",
            html_body=html,
        )
    except Exception:
        logger.exception("Notification email failed for %s", email)