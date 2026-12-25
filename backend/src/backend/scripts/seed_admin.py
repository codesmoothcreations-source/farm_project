"""Seed the first admin account.

Usage:
    python -m scripts.seed_admin --email admin@farmconnect.gh --password 'SecurePass123!' --name 'FarmConnect Admin'

Idempotent — if the email already exists, prints a message and exits.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from backend.auth.models import UserCredential
from backend.core.database import AsyncSessionLocal
from backend.core.enums import UserRole, UserStatus
from backend.core.security import hash_password
from backend.shared.models import User


async def seed_admin(email: str, password: str, name: str) -> None:
    email = email.strip().lower()

    async with AsyncSessionLocal() as db:
        existing = (
            await db.execute(select(User).where(User.email == email))
        ).scalar_one_or_none()
        if existing is not None:
            print(f"User {email} already exists — skipping.")
            return

        pw_hash = await hash_password(password)

        user = User(
            role=UserRole.ADMIN,
            full_name=name,
            email=email,
            status=UserStatus.ACTIVE,
            email_verified_at=datetime.now(timezone.utc),
        )
        db.add(user)
        await db.flush()

        db.add(
            UserCredential(
                user_id=user.id,
                password_hash=pw_hash,
                token_version=0,
                failed_login_count=0,
            )
        )
        await db.commit()

        print(f"Admin created: {email} (role=admin, email_verified_at set)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed first admin account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="FarmConnect Admin")
    args = parser.parse_args()

    asyncio.run(seed_admin(args.email, args.password, args.name))