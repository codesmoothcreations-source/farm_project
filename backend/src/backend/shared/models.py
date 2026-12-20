# (crop, region, User, User_credential)
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    SmallInteger,
    TIMESTAMP,
    Text,
    func,
    text
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base, pg_enum
from backend.core.enums import CropCategory, UserRole, UserStatus


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class Crop(Base):
    __tablename__ = "crops"
    __table_args__ =(
        Index(
            "crops_category_active_idx",
            "category",
            postgresql_where = text("is_active = True"),
        ),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[CropCategory] = mapped_column(
        pg_enum(CropCategory, "crop_category"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("TRUE")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("users_email_lower_uniq", text("lower(email)"), unique=True),
        Index("users_role_status_idx", "role", "status"),
        Index(
            "users_region_idx",
            "region_id",
            postgresql_where=text("region_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    role: Mapped[UserRole] = mapped_column(
        pg_enum(UserRole, "user_role"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    status: Mapped[UserStatus] = mapped_column(
        pg_enum(UserStatus, "user_status"),
        nullable=False,
        server_default=text("'active'"),
    )
    preferred_lang: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'en'")
    )
    region_id: Mapped[int | None] = mapped_column(
        SmallInteger,
        ForeignKey("regions.id", ondelete="SET NULL"),
        nullable=True,
    )
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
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
    # Relationships
    credential: Mapped["UserCredential"] = relationship(  # type: ignore
        back_populates="user",
        cascade="all, delete-orphan",
        uselist=False,
        lazy="selectin",   # auto-load with the user — every auth request needs it
    )
    phones: Mapped[list["UserPhone"]] = relationship( # type: ignore
        back_populates="user", 
        cascade="all, delete-orphan"
    )