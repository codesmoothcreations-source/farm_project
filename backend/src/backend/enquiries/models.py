from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    TIMESTAMP,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import EnquiryStatus


class Enquiry(Base):
    __tablename__ = "enquiries"
    __table_args__ = (
        CheckConstraint("quantity_requested > 0", name="qty_requested_positive"),
        CheckConstraint(
            "proposed_price_per_unit_pesewas > 0",
            name="proposed_price_positive",
        ),
        Index("enquiries_buyer_idx", "buyer_id", "last_activity_at"),
        Index("enquiries_farmer_idx", "farmer_id", "last_activity_at"),
        Index("enquiries_listing_idx", "listing_id"),
        Index(
            "enquiries_open_idx",
            "farmer_id",
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    listing_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("listings.id", ondelete="CASCADE"),
        nullable=False,
    )
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    quantity_requested: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    proposed_price_per_unit_pesewas: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    status: Mapped[EnquiryStatus] = mapped_column(
        pg_enum(EnquiryStatus, "enquiry_status"),
        nullable=False,
        server_default=text("'open'"),
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    messages: Mapped[list["EnquiryMessage"]] = relationship(
        back_populates="enquiry",
        cascade="all, delete-orphan",
        order_by="EnquiryMessage.created_at",
    )


class EnquiryMessage(Base):
    __tablename__ = "enquiry_messages"
    __table_args__ = (
        CheckConstraint(
            "length(body) BETWEEN 1 AND 2000", name="body_length"
        ),
        Index("enquiry_messages_thread_idx", "enquiry_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    enquiry_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("enquiries.id", ondelete="CASCADE"),
        nullable=False,
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )

    enquiry: Mapped["Enquiry"] = relationship(back_populates="messages")