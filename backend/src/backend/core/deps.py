# (get_db, get_current_user, require_role)
import uuid as _uuid
from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import AsyncSessionLocal
from  backend.core.enums import UserRole, UserStatus
from backend.core.exceptions import AuthError, ForbiddenError
from backend.core.security import decode_access_token
from backend.shared.models import User

 
# def get_db():
#     db: Session = SessionLocal()
#     try:
#         yield db
#     finally:
#         db.close()

# Would like to catch missing/invalid tokens via our AuthError
bearer_schema = HTTPBearer(auto_error=False)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_schema)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if creds is None:
        raise AuthError("Missing bearer token")

    payload = decode_access_token(creds.credentials)
    if payload.get("type") != "access":
        raise AuthError("Invalid token type")

    sub = payload.get("sub")
    token_version = payload.get("tv")

    # Both claims must be PRESENT. `sub` is always a truthy UUID string
    # for valid tokens, so `if sub or ...` would always fire — that was
    # the bug. Use `is None` for both. Also `token_version` starts at 0,
    # which is falsy — again, `is None` is the correct check.
    if sub is None or token_version is None:
        raise AuthError("Malformed token")

    try:
        user_uuid = _uuid.UUID(sub)
    except (ValueError, TypeError):
        raise AuthError("Malformed token subject")

    # lazy="selectin" on User.credential loads it in the same request —
    # we get 2 small indexed queries (user + credential), no N+1.
    user = (
        await db.execute(select(User).where(User.id == user_uuid))
    ).scalar_one_or_none()

    if user is None:
        raise AuthError("User not found")
    if user.status != UserStatus.ACTIVE:
        raise AuthError("Account is not active")
    if user.credential is None or user.credential.token_version != token_version:
        raise AuthError("Session expired - please log in again")

    return user


DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

# role guid factories
def require_roles(*roles: UserRole):
    async def _checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise ForbiddenError(
                f"Requies role: {','.join(r.value for r in roles)}"
            )
        return user
    return _checker


require_admin = require_roles(UserRole.ADMIN)
require_farmer = require_roles(UserRole.FARMER)
require_buyer = require_roles(UserRole.BUYER)
require_transporter = require_roles(UserRole.TRANSPORTER)

CurrentFarmer = Annotated[User, Depends(require_farmer)]
CurrentBuyer = Annotated[User, Depends(require_buyer)]
CurrentTransporter = Annotated[User, Depends(require_transporter)]
# currentAdmin = Annotated[User, Depends(require_admin)]
CurrentAdmin = Annotated[User, Depends(require_admin)]