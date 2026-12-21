from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth.schemas import MessageResponse
from backend.core.deps import CurrentFarmer, CurrentUser, get_db
from backend.core.enums import LivestreamStatus
from backend.livestreams import service
from backend.livestreams.schemas import (
    CancelRequest,
    CommentCreate,
    CommentResponse,
    LivestreamCreate,
    LivestreamDetailResponse,
    LivestreamListResponse,
    LivestreamStartResponse,
    LivestreamSummaryResponse,
    LivestreamUpdate,
    ViewerSessionCreate,
    ViewerSessionResponse,
)


router = APIRouter(prefix="/livestreams", tags=["livestreams"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _user_agent(request: Request) -> str | None:
    return request.headers.get("user-agent")


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=LivestreamSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_livestream(
    payload: LivestreamCreate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> LivestreamSummaryResponse:
    stream = await service.create_livestream(db, user.id, payload)
    return LivestreamSummaryResponse.model_validate(stream)


@router.get("", response_model=LivestreamListResponse)
async def list_livestreams(
    db: AsyncSession = Depends(get_db),
    status_filter: LivestreamStatus | None = Query(
        default=None, alias="status"
    ),
    farmer_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> LivestreamListResponse:
    items, total = await service.list_livestreams(
        db,
        status=status_filter,
        farmer_id=farmer_id,
        page=page,
        page_size=page_size,
    )
    return LivestreamListResponse(
        items=[LivestreamSummaryResponse.model_validate(s) for s in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{stream_id}", response_model=LivestreamDetailResponse)
async def get_livestream(
    stream_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> LivestreamDetailResponse:
    stream = await service.get_livestream(db, stream_id)
    return LivestreamDetailResponse.model_validate(stream)


@router.patch("/{stream_id}", response_model=LivestreamSummaryResponse)
async def update_livestream(
    stream_id: uuid.UUID,
    payload: LivestreamUpdate,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> LivestreamSummaryResponse:
    stream = await service.update_livestream(
        db, user.id, stream_id, payload
    )
    return LivestreamSummaryResponse.model_validate(stream)


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

@router.post("/{stream_id}/start", response_model=LivestreamStartResponse)
async def start_livestream(
    stream_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> LivestreamStartResponse:
    return await service.start_livestream(db, user.id, stream_id)


@router.post("/{stream_id}/end", response_model=LivestreamSummaryResponse)
async def end_livestream(
    stream_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> LivestreamSummaryResponse:
    stream = await service.end_livestream(db, user.id, stream_id)
    return LivestreamSummaryResponse.model_validate(stream)


@router.post("/{stream_id}/cancel", response_model=LivestreamSummaryResponse)
async def cancel_livestream(
    stream_id: uuid.UUID,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
    payload: CancelRequest | None = None,
) -> LivestreamSummaryResponse:
    stream = await service.cancel_livestream(
        db,
        user.id,
        stream_id,
        reason=payload.reason if payload else None,
    )
    return LivestreamSummaryResponse.model_validate(stream)


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------

@router.post(
    "/{stream_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_comment(
    stream_id: uuid.UUID,
    payload: CommentCreate,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> CommentResponse:
    comment = await service.add_comment(db, stream_id, user.id, payload)
    return CommentResponse.model_validate(comment)


@router.get(
    "/{stream_id}/comments", response_model=list[CommentResponse]
)
async def list_comments(
    stream_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=200),
) -> list[CommentResponse]:
    comments = await service.list_comments(db, stream_id, limit=limit)
    return [CommentResponse.model_validate(c) for c in comments]


@router.delete(
    "/comments/{comment_id}", response_model=MessageResponse
)
async def delete_comment(
    comment_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await service.delete_comment(db, comment_id, user.id, user.role)
    return MessageResponse(message="Comment deleted")


# ---------------------------------------------------------------------------
# Viewer sessions
# ---------------------------------------------------------------------------

@router.post(
    "/{stream_id}/viewers",
    response_model=ViewerSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_viewer_session(
    stream_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    payload: ViewerSessionCreate | None = None,
) -> ViewerSessionResponse:
    session = await service.record_viewer_session(
        db,
        stream_id,
        user.id,
        ip=_client_ip(request),
        user_agent=_user_agent(request),
        session_token=payload.session_token if payload else None,
    )
    return ViewerSessionResponse.model_validate(session)