from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.core.enums import LivestreamStatus


class LivestreamCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    farm_id: uuid.UUID | None = None
    listing_id: uuid.UUID | None = None
    scheduled_for: datetime | None = None


class LivestreamUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    farm_id: uuid.UUID | None = None
    listing_id: uuid.UUID | None = None
    scheduled_for: datetime | None = None


class LivestreamStartResponse(BaseModel):
    """Response from /start — includes RTMP + stream key. Farmer-only secrets."""

    id: uuid.UUID
    provider_stream_id: str
    rtmp_url: str
    stream_key: str
    playback_hls_url: str | None


class LivestreamRecordingResponse(BaseModel):
    id: uuid.UUID
    format: str
    resolution: str | None
    size_bytes: int
    duration_seconds: int | None
    storage_url: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LivestreamSummaryResponse(BaseModel):
    id: uuid.UUID
    farmer_id: uuid.UUID
    farm_id: uuid.UUID | None
    listing_id: uuid.UUID | None
    title: str
    description: str | None
    scheduled_for: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    status: LivestreamStatus
    playback_url_hls: str | None
    playback_url_mp4: str | None
    thumbnail_url: str | None
    peak_viewers: int
    total_viewers: int
    duration_seconds: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LivestreamDetailResponse(LivestreamSummaryResponse):
    cancelled_reason: str | None = None
    recordings: list[LivestreamRecordingResponse] = Field(default_factory=list)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=500)


class CommentResponse(BaseModel):
    id: uuid.UUID
    livestream_id: uuid.UUID
    sender_id: uuid.UUID | None
    body: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ViewerSessionCreate(BaseModel):
    session_token: str | None = None


class ViewerSessionResponse(BaseModel):
    id: uuid.UUID
    livestream_id: uuid.UUID
    user_id: uuid.UUID | None
    joined_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LivestreamListResponse(BaseModel):
    items: list[LivestreamSummaryResponse]
    total: int
    page: int
    page_size: int


class CancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)