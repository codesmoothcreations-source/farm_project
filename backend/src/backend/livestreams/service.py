from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import LivestreamStatus, UserRole
from backend.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from backend.farmers.models import Farm
from backend.listings.models import Listing
from backend.livestreams.models import (
    Livestream,
    LivestreamComment,
    LivestreamViewerSession,
)
from backend.livestreams.schemas import (
    CommentCreate,
    LivestreamCreate,
    LivestreamStartResponse,
    LivestreamUpdate,
)
from backend.shared.services import cloudinary_service


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

async def create_livestream(
    db: AsyncSession, farmer_id: uuid.UUID, payload: LivestreamCreate
) -> Livestream:
    if payload.farm_id is not None:
        farm = (
            await db.execute(
                select(Farm).where(
                    Farm.id == payload.farm_id,
                    Farm.owner_id == farmer_id,
                )
            )
        ).scalar_one_or_none()
        if farm is None:
            raise NotFoundError("Farm not found")

    if payload.listing_id is not None:
        listing = (
            await db.execute(
                select(Listing).where(
                    Listing.id == payload.listing_id,
                    Listing.farmer_id == farmer_id,
                )
            )
        ).scalar_one_or_none()
        if listing is None:
            raise NotFoundError("Listing not found")

    stream = Livestream(
        farmer_id=farmer_id,
        farm_id=payload.farm_id,
        listing_id=payload.listing_id,
        title=payload.title,
        description=payload.description,
        scheduled_for=payload.scheduled_for,
        status=LivestreamStatus.SCHEDULED,
    )
    db.add(stream)
    await db.commit()
    await db.refresh(stream)
    return stream


async def get_livestream(
    db: AsyncSession, stream_id: uuid.UUID
) -> Livestream:
    result = await db.execute(
        select(Livestream)
        .options(selectinload(Livestream.recordings))
        .where(Livestream.id == stream_id)
    )
    stream = result.scalar_one_or_none()
    if stream is None:
        raise NotFoundError("Livestream not found")
    return stream


async def list_livestreams(
    db: AsyncSession,
    *,
    status: LivestreamStatus | None = None,
    farmer_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Livestream], int]:
    conditions = []
    if status is not None:
        conditions.append(Livestream.status == status)
    if farmer_id is not None:
        conditions.append(Livestream.farmer_id == farmer_id)

    count_base = select(Livestream.id)
    if conditions:
        count_base = count_base.where(*conditions)
    total = (
        await db.execute(
            select(func.count()).select_from(count_base.subquery())
        )
    ).scalar_one()

    stmt = select(Livestream)
    if conditions:
        stmt = stmt.where(*conditions)
    stmt = (
        stmt.order_by(
            Livestream.started_at.desc().nullslast(),
            Livestream.created_at.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), total


# ---------------------------------------------------------------------------
# Ownership helper
# ---------------------------------------------------------------------------

async def _get_stream_owned_by(
    db: AsyncSession, stream_id: uuid.UUID, farmer_id: uuid.UUID
) -> Livestream:
    result = await db.execute(
        select(Livestream).where(
            Livestream.id == stream_id,
            Livestream.farmer_id == farmer_id,
        )
    )
    stream = result.scalar_one_or_none()
    if stream is None:
        raise NotFoundError("Livestream not found")
    return stream


# ---------------------------------------------------------------------------
# Update (scheduled-only)
# ---------------------------------------------------------------------------

async def update_livestream(
    db: AsyncSession,
    farmer_id: uuid.UUID,
    stream_id: uuid.UUID,
    payload: LivestreamUpdate,
) -> Livestream:
    stream = await _get_stream_owned_by(db, stream_id, farmer_id)

    if stream.status != LivestreamStatus.SCHEDULED:
        raise ConflictError(
            "Livestream can only be edited while scheduled"
        )

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(stream, k, v)

    await db.commit()
    await db.refresh(stream)
    return stream


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

async def start_livestream(
    db: AsyncSession, farmer_id: uuid.UUID, stream_id: uuid.UUID
) -> LivestreamStartResponse:
    stream = await _get_stream_owned_by(db, stream_id, farmer_id)

    if stream.status != LivestreamStatus.SCHEDULED:
        raise ConflictError("Livestream already started or ended")

    ingest = await cloudinary_service.create_live_input(
        name=f"fc-{stream.id}"
    )

    stream.provider_stream_id = ingest["provider_stream_id"]
    stream.playback_url_hls = ingest.get("playback_hls_url")
    stream.status = LivestreamStatus.LIVE
    stream.started_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(stream)

    return LivestreamStartResponse(
        id=stream.id,
        provider_stream_id=stream.provider_stream_id or "",
        rtmp_url=ingest["rtmp_url"],
        stream_key=ingest["stream_key"],
        playback_hls_url=stream.playback_url_hls,
    )


async def end_livestream(
    db: AsyncSession, farmer_id: uuid.UUID, stream_id: uuid.UUID
) -> Livestream:
    stream = await _get_stream_owned_by(db, stream_id, farmer_id)

    if stream.status != LivestreamStatus.LIVE:
        raise ConflictError("Stream is not live")

    stream.status = LivestreamStatus.ENDED
    stream.ended_at = datetime.now(timezone.utc)

    if stream.started_at is not None:
        stream.duration_seconds = int(
            (stream.ended_at - stream.started_at).total_seconds()
        )

    if stream.provider_stream_id:
        await cloudinary_service.delete_live_input(
            stream.provider_stream_id
        )

    await db.commit()
    await db.refresh(stream)
    return stream


async def cancel_livestream(
    db: AsyncSession,
    farmer_id: uuid.UUID,
    stream_id: uuid.UUID,
    reason: str | None = None,
) -> Livestream:
    stream = await _get_stream_owned_by(db, stream_id, farmer_id)

    if stream.status not in (
        LivestreamStatus.SCHEDULED,
        LivestreamStatus.LIVE,
    ):
        raise ConflictError("Cannot cancel ended stream")

    if (
        stream.status == LivestreamStatus.LIVE
        and stream.provider_stream_id
    ):
        await cloudinary_service.delete_live_input(
            stream.provider_stream_id
        )

    stream.status = LivestreamStatus.CANCELLED
    stream.cancelled_reason = reason

    await db.commit()
    await db.refresh(stream)
    return stream


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------

async def add_comment(
    db: AsyncSession,
    stream_id: uuid.UUID,
    sender_id: uuid.UUID,
    payload: CommentCreate,
) -> LivestreamComment:
    stream = (
        await db.execute(
            select(Livestream).where(Livestream.id == stream_id)
        )
    ).scalar_one_or_none()
    if stream is None:
        raise NotFoundError("Livestream not found")

    if stream.status != LivestreamStatus.LIVE:
        raise ConflictError("Comments only during live streams")

    comment = LivestreamComment(
        livestream_id=stream_id,
        sender_id=sender_id,
        body=payload.body,
    )
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return comment


async def list_comments(
    db: AsyncSession, stream_id: uuid.UUID, limit: int = 100
) -> list[LivestreamComment]:
    result = await db.execute(
        select(LivestreamComment)
        .where(LivestreamComment.livestream_id == stream_id)
        .order_by(LivestreamComment.created_at.asc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def delete_comment(
    db: AsyncSession,
    comment_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: UserRole,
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

    if actor_id != comment.sender_id and actor_role != UserRole.ADMIN:
        raise ForbiddenError("Cannot delete this comment")

    await db.delete(comment)
    await db.commit()


# ---------------------------------------------------------------------------
# Viewer sessions
# ---------------------------------------------------------------------------

async def record_viewer_session(
    db: AsyncSession,
    stream_id: uuid.UUID,
    user_id: uuid.UUID,
    ip: str | None,
    user_agent: str | None,
    session_token: str | None = None,
) -> LivestreamViewerSession:
    stream = (
        await db.execute(
            select(Livestream).where(Livestream.id == stream_id)
        )
    ).scalar_one_or_none()
    if stream is None:
        raise NotFoundError("Livestream not found")

    if stream.status not in (
        LivestreamStatus.LIVE,
        LivestreamStatus.ENDED,
    ):
        raise ConflictError("Stream is not available for viewing")

    session = LivestreamViewerSession(
        livestream_id=stream_id,
        user_id=user_id,
        ip=ip,
        user_agent=user_agent,
        session_token=session_token,
    )
    db.add(session)

    # V1: simple increment. V2: distinct-user analytics.
    stream.total_viewers = stream.total_viewers + 1

    await db.commit()
    await db.refresh(session)
    return session


# ---------------------------------------------------------------------------
# Cloudinary webhook handler
# ---------------------------------------------------------------------------

async def handle_cloudinary_webhook(
    db: AsyncSession, payload: dict
) -> None:
    """Idempotent — no-ops if stream unknown or already ended (retry-safe)."""
    provider_id = (
        payload.get("stream_id")
        or payload.get("provider_stream_id")
        or payload.get("public_id")
    )
    if not provider_id:
        return

    stream = (
        await db.execute(
            select(Livestream).where(
                Livestream.provider_stream_id == provider_id
            )
        )
    ).scalar_one_or_none()
    if stream is None:
        return

    if stream.status != LivestreamStatus.LIVE:
        return  # idempotent — already processed

    stream.status = LivestreamStatus.ENDED
    stream.ended_at = datetime.now(timezone.utc)
    if stream.started_at is not None:
        stream.duration_seconds = int(
            (stream.ended_at - stream.started_at).total_seconds()
        )

    # TODO(V2): if the payload contains recording info, insert a
    # LivestreamRecording row. Cloudinary's shape varies by event type;
    # V1 relies on /end or admin action to close the stream.

    await db.commit()