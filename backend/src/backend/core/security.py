"""
Security primitives for FarmConnect.

- bcrypt password hashing (CPU-bound → offloaded via asyncio.to_thread)
- JWT access tokens (HS256 by default)
- URL-safe random token generation (refresh / password-reset / OTP)
- SHA-256 hex for at-rest token hashing
- Constant-time compare for hash equality checks
"""

import asyncio
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from .config import settings
from .exceptions import AuthError


_BCRYPT_MAX_BYTES = 72


# ---------------------------------------------------------------------------
# Password hashing (bcrypt, off-loop)
# ---------------------------------------------------------------------------

def _hash_password_async(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > _BCRYPT_MAX_BYTES:
        # Hard-fail rather than silently truncating. Schema validation
        # (max_length=72) should catch this first with a nice 422.
        raise ValueError(f"Password exceeds {_BCRYPT_MAX_BYTES}-byte bcrypt limit")
    salt = bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)
    return bcrypt.hashpw(raw, salt).decode("utf-8")


async def hash_password(password: str) -> str:
    """Bcrypt is CPU-bound — run in a thread so we don't block the loop."""
    return await asyncio.to_thread(_hash_password_async, password)


def _verify_hash_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


async def verify_password(password: str, hashed_password: str) -> bool:
    """Off-loop bcrypt verification. Returns the bool, not a coroutine."""
    return await asyncio.to_thread(_verify_hash_password, password, hashed_password)


# ---------------------------------------------------------------------------
# JWT (access tokens)
# ---------------------------------------------------------------------------

def create_access_token(*, user_id: str, role: str, token_version: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "tv": token_version,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError:
        raise AuthError("Token expired")
    except jwt.InvalidTokenError:
        raise AuthError("Invalid token")


# ---------------------------------------------------------------------------
# Random tokens + hashing
# ---------------------------------------------------------------------------

def generate_secure_token(nbytes: int = 32) -> str:
    """URL-safe random token — goes to the client, never stored raw."""
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    """Hash to store in DB (refresh_tokens.token_hash, otp_codes.code_hash, …)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)