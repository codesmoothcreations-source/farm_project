from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    TIMESTAMP,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.database import Base, pg_enum
from backend.core.enums import PayeeType


# Cache enum type — used by reviewee_type column.
_payee_type_enum = pg_enum(PayeeType, "payee_type")


class Review(Base):
    """One review per (shipment, reviewee).

    Reviewer is always the buyer of the shipment's order. Reviewee is
    either the farmer or the transporter of that shipment — derived
    server-side, never sent by client.
    """

    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        CheckConstraint("length(comment) <= 1000", name="comment_length"),
        UniqueConstraint(
            "shipment_id",
            "reviewee_id",
            name="one_review_per_reviewee_per_shipment",
        ),
        Index(
            "reviews_reviewee_idx",
            "reviewee_id",
            "reviewee_type",
            "created_at",
        ),
        Index("reviews_shipment_idx", "shipment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewee_type: Mapped[PayeeType] = mapped_column(
        _payee_type_enum, nullable=False
    )
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )