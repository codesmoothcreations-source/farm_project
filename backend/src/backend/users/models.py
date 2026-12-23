import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Text,
    TIMESTAMP,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import MomoNetwork, PhoneType


class UserPhone(Base):
    __tablename__ = "user_phones"
    __table_args__ = (
        CheckConstraint(
            name="phone_e164",
            sqltext=text(r"phone ~ '^\+[1-9][0-9]{7,14}$'"),
        ),
        CheckConstraint(
            name="momo_network_required",
            sqltext=text(
                "(phone_type = 'momo_payout' AND network IS NOT NULL) OR "
                "(phone_type <> 'momo_payout' AND network IS NULL)"
            ),
        ),
        Index("user_phones_phone_uniq", "phone", unique=True),
        Index(
            "user_phones_one_primary",
            "user_id",
            unique=True,
            postgresql_where=text("phone_type = 'primary'"),
        ),
        Index(
            "user_phones_one_momo_payout",
            "user_id",
            unique=True,
            postgresql_where=text("phone_type = 'momo_payout'"),
        ),
        Index("user_phones_user_idx", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    phone_type: Mapped[PhoneType] = mapped_column(
        pg_enum(PhoneType, "phone_type"), nullable=False
    )
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    network: Mapped[MomoNetwork | None] = mapped_column(
        pg_enum(MomoNetwork, "momo_network"), nullable=True
    )

    # Phase 6: cached Paystack transfer recipient code for momo_payout phones.
    # Populated on first payout batch attempt; cleared if the number changes.
    recipient_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    verified_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped["User"] = relationship(back_populates="phones")  # type: ignore