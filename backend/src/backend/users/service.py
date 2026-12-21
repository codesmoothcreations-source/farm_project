"""
Users service — profile + phone management.

All mutating operations are owner-scoped via the `_get_owned_phone` helper,
so a caller can never touch another user's rows.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import PhoneType
from backend.core.exceptions import ConflictError, NotFoundError
from backend.shared.models import User
from backend.users.models import UserPhone
from backend.users.schemas import MeUpdateRequest, PhoneCreate, PhoneUpdate


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

async def get_me(db: AsyncSession, user_id: uuid.UUID) -> User:
    """Fetch the current user with their phones eager-loaded."""
    result = await db.execute(
        select(User)
        .options(selectinload(User.phones))
        .where(User.id == user_id)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")
    return user


async def update_me(
    db: AsyncSession, user_id: uuid.UUID, payload: MeUpdateRequest
) -> User:
    """Partial update — only fields explicitly sent by the client change."""
    user = await get_me(db, user_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(user, k, v)
    await db.commit()
    # Re-fetch to guarantee `phones` is loaded on the returned object
    # (avoids an async lazy-load if expire_on_commit is True).
    return await get_me(db, user_id)


# ---------------------------------------------------------------------------
# Phones
# ---------------------------------------------------------------------------

async def _get_owned_phone(
    db: AsyncSession, user_id: uuid.UUID, phone_id: uuid.UUID
) -> UserPhone:
    result = await db.execute(
        select(UserPhone).where(
            UserPhone.id == phone_id,
            UserPhone.user_id == user_id,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise NotFoundError("Phone not found")
    return row


async def list_phones(db: AsyncSession, user_id: uuid.UUID) -> list[UserPhone]:
    result = await db.execute(
        select(UserPhone)
        .where(UserPhone.user_id == user_id)
        .order_by(UserPhone.created_at.asc())
    )
    return list(result.scalars().all())


async def add_phone(
    db: AsyncSession, user_id: uuid.UUID, payload: PhoneCreate
) -> UserPhone:
    # 1. Global phone uniqueness.
    existing = await db.execute(
        select(UserPhone).where(UserPhone.phone == payload.phone)
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("Phone already registered")

    # 2. Per-user slot uniqueness for primary and momo_payout.
    if payload.phone_type in (PhoneType.PRIMARY, PhoneType.MOMO_PAYOUT):
        slot = await db.execute(
            select(UserPhone).where(
                UserPhone.user_id == user_id,
                UserPhone.phone_type == payload.phone_type,
            )
        )
        if slot.scalar_one_or_none() is not None:
            raise ConflictError(
                f"User already has a {payload.phone_type.value} phone"
            )

    row = UserPhone(
        user_id=user_id,
        phone=payload.phone,
        phone_type=payload.phone_type,
        label=payload.label,
        network=payload.network,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def update_phone(
    db: AsyncSession,
    user_id: uuid.UUID,
    phone_id: uuid.UUID,
    payload: PhoneUpdate,
) -> UserPhone:
    row = await _get_owned_phone(db, user_id, phone_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    await db.commit()
    await db.refresh(row)
    return row


async def delete_phone(
    db: AsyncSession, user_id: uuid.UUID, phone_id: uuid.UUID
) -> None:
    row = await _get_owned_phone(db, user_id, phone_id)
    await db.delete(row)
    await db.commit()


async def promote_to_primary(
    db: AsyncSession, user_id: uuid.UUID, phone_id: uuid.UUID
) -> UserPhone:
    target = await _get_owned_phone(db, user_id, phone_id)

    if target.phone_type == PhoneType.MOMO_PAYOUT:
        raise ConflictError("Cannot promote momo_payout phone to primary")

    # Demote any other primary for this user (there is at most one).
    await db.execute(
        update(UserPhone)
        .where(
            UserPhone.user_id == user_id,
            UserPhone.phone_type == PhoneType.PRIMARY,
            UserPhone.id != phone_id,
        )
        .values(phone_type=PhoneType.SECONDARY)
    )

    target.phone_type = PhoneType.PRIMARY 
    await db.commit()
    await db.refresh(target)
    return target