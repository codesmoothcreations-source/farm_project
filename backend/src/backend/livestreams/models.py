from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    TIMESTAMP,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import LivestreamStatus


class Livestream(Base):
    __tablename__ = "livestreams"
    __table_args__ = (
        Index("livestreams_farmer_idx", "farmer_id", "status"),
        Index("livestreams_status_idx", "status", "scheduled_for"),
        Index(
            "livestreams_listing_idx",
            "listing_id",
            postgresql_where=text("listing_id IS NOT NULL"),
        ),
        Index(
            "livestreams_live_idx",
            "started_at",
            postgresql_where=text("status = 'live'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="SET NULL"),
        nullable=True,
    )
    listing_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("listings.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    status: Mapped[LivestreamStatus] = mapped_column(
        pg_enum(LivestreamStatus, "livestream_status"),
        nullable=False,
        server_default=text("'scheduled'"),
    )
    provider: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'cloudinary'")
    )
    provider_stream_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    playback_url_hls: Mapped[str | None] = mapped_column(Text, nullable=True)
    playback_url_mp4: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    peak_viewers: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_viewers: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_watch_seconds: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancelled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    recordings: Mapped[list["LivestreamRecording"]] = relationship(
        back_populates="livestream",
        cascade="all, delete-orphan",
    )


class LivestreamRecording(Base):
    __tablename__ = "livestream_recordings"
    __table_args__ = (
        Index("livestream_recordings_stream_idx", "livestream_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    livestream_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("livestreams.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_public_id: Mapped[str] = mapped_column(Text, nullable=False)
    format: Mapped[str] = mapped_column(Text, nullable=False)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_bytes: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage_url: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    livestream: Mapped["Livestream"] = relationship(
        back_populates="recordings"
    )


class LivestreamViewerSession(Base):
    __tablename__ = "livestream_viewer_sessions"
    __table_args__ = (
        Index("livestream_viewer_stream_idx", "livestream_id"),
        Index(
            "livestream_viewer_user_idx",
            "user_id",
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    livestream_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("livestreams.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    session_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    joined_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    left_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    watch_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class LivestreamComment(Base):
    __tablename__ = "livestream_comments"
    __table_args__ = (
        CheckConstraint(
            "length(body) BETWEEN 1 AND 500", name="comment_length"
        ),
        Index("livestream_comments_stream_idx", "livestream_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    livestream_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("livestreams.id", ondelete="CASCADE"),
        nullable=False,
    )
    sender_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )