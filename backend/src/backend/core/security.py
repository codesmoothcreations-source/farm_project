# hash_password, verify_password, 
# sign_jwt, verify_jwt, random_token,
# sha256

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


def _hash_password_async(password: str) -> str:
    raw = password.encode("utf-8")
    if raw > _BCRYPT_MAX_BYTES:
        # hard fail rather than silently failing - schema will catch this valueError first
        raise ValueError(f"Password exceed {_BCRYPT_MAX_BYTES}-byte bcrypt limit")
    salt = bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)
    return bcrypt.hashpw(raw, salt).decode("utf-8")

async def hash_password(password: str) -> str:
    """Bcrypt is a cpu bound so we will run in a thread so we don't block other requests"""
    return await asyncio.to_thread(_hash_password_async, password)


def _verify_hash_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False

async def verify_password(password: str, hashed_password: str) -> bool:
    return asyncio.to_thread(_verify_hash_password, password, hashed_password)


# JWT (create: Access Tokens, Decode Tokens)
def create_access_tokens(*, user_id: str, role: str, tokens_version: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub" : user_id,
        "role" : role,
        "tv" : tokens_version,
        "type" : "access",
        "iat" : now,
        "exp" : now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    }

    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

def decode_access_token(token: str) -> dict[str, any]:
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError:
        raise AuthError("Token expired")
    except jwt.InvalidTokenError:
        raise AuthError("Invalid Tokens")


# refresh tokens: password_reset / otp_code
def generate_secure_tokens(nbytes: int = 32) -> str:
    """URL-safe random token - gose to the client, never stored raw."""
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    """hash to store in DB (refresh_tokens.token_hash, otp_code.code_hash, etc)"""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)