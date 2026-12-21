"""
Auth service layer for FarmConnect.

Responsibilities:
    - Registration (+ email OTP issuance)
    - Email OTP verification
    - Login (with lockout + timing-attack defense)
    - Refresh token rotation (with reuse detection)
    - Logout (single-token revocation)
    - Password reset request / consume
    - Authenticated password change
    - OTP resend

Transaction discipline:
    - Service functions own the commit boundary.
    - Helpers only `flush()` so callers can compose atomically.
    - Side effects (email) are always performed AFTER `commit()`.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from backend.auth.models import (
    OTPCode,
    PasswordResetToken,
    RefreshToken,
    UserCredential,
)
from backend.auth.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
)
from backend.core.config import settings
from backend.core.enums import OtpPurpose, UserStatus
from backend.core.exceptions import (
    AuthError,
    ConflictError,
    NotFoundError,
)
from backend.core.security import (
    create_access_token,
    generate_secure_token,
    hash_password,
    sha256_hex,
    verify_password,
)
from backend.core.exceptions import ValidationError   # add to the existing exceptions import
from backend.shared.models import Region, User        # add Region

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# A syntactically-valid, 60-char bcrypt hash. We run verify_password against
# this when the submitted email doesn't exist so that the request spends the
# same CPU time as a real password check (timing-attack defense).
# The password it hashes is irrelevant — verify_password will return False.
_DUMMY_HASH = "$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5GyYqR5V1qW2O"

_OTP_EXPIRE_MINUTES = 10
_PASSWORD_RESET_EXPIRE_MINUTES = 30


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    """Create a new user + credential + initial verify-email OTP."""
    existing = await db.execute(
        select(User).where(func.lower(User.email) == payload.email)
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("Email already registered")

    # 1b. NEW — validate region_id if the client supplied one.
    #     Prevents FK violation from becoming a 500.
    if payload.region_id is not None:
        region = await db.execute(
            select(Region).where(Region.id == payload.region_id)
        )
        if region.scalar_one_or_none() is None:
            raise ValidationError(f"Region {payload.region_id} does not exist")

    # 2. Hash the password.
    pw_hash = await hash_password(payload.password)

    # 3. Create the User. status is HARDCODED — never trust the client.
    user = User(
        role=payload.role,
        full_name=payload.full_name,
        email=payload.email,
        status=UserStatus.ACTIVE,
        preferred_lang=payload.preferred_lang,
        region_id=payload.region_id,
    )
    db.add(user)
    await db.flush()

    # 4. Create the UserCredential.
    credential = UserCredential(
        user_id=user.id,
        password_hash=pw_hash,
        token_version=0,
        failed_login_count=0,
    )
    db.add(credential)

    # 5. Verify-email OTP.
    raw_code = await _generate_and_store_otp(
        db, user.email, OtpPurpose.VERIFY_EMAIL, ip=None
    )

    # 6. Commit — but guard the concurrent-duplicate race.
    #    Two parallel registrations with the same email can both pass step 1
    #    and then collide on the DB unique index (users_email_lower_uniq).
    #    Map that IntegrityError to ConflictError so the client gets 409, not 500.
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("Email already registered") from exc

    await db.refresh(user)

    # 7. Email AFTER commit.
    await _send_otp_email(user.email, raw_code, OtpPurpose.VERIFY_EMAIL.value)

    return user


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------

async def verify_email_otp(db: AsyncSession, email: str, code: str) -> User:
    """Consume a verify-email OTP and mark the user's email as verified."""
    now = datetime.now(timezone.utc)

    # 1. Find the active OTP for (email, purpose).
    result = await db.execute(
        select(OTPCode).where(
            OTPCode.email == email,
            OTPCode.purpose == OtpPurpose.VERIFY_EMAIL,
            OTPCode.consumed_at.is_(None),
            OTPCode.expires_at > now,
        )
    )
    otp = result.scalar_one_or_none()
    if otp is None:
        raise AuthError("OTP expired or invalid")

    # 2. Attempt limit.
    if otp.attempts >= otp.max_attempts:
        raise AuthError("Too many attempts — request a new code")

    # 3. Constant-time comparison of hashes.
    code_hash = sha256_hex(code)
    if not secrets.compare_digest(code_hash, otp.code_hash):
        await db.execute(
            update(OTPCode)
            .where(OTPCode.id == otp.id)
            .values(attempts=OTPCode.attempts + 1)
        )
        await db.commit()
        raise AuthError("Invalid code")

    # 4. Atomic consume — race-safe. Only one concurrent caller wins.
    consume = await db.execute(
        update(OTPCode)
        .where(OTPCode.id == otp.id, OTPCode.consumed_at.is_(None))
        .values(consumed_at=datetime.now(timezone.utc))
        .returning(OTPCode.id)
    )
    if consume.scalar_one_or_none() is None:
        raise AuthError("OTP already used")

    # 5. Fetch the user and mark the email verified.
    user_res = await db.execute(
        select(User).where(func.lower(User.email) == email)
    )
    user = user_res.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found")

    user.email_verified_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)

    return user


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

async def login_user(
    db: AsyncSession,
    payload: LoginRequest,
    ip: str | None = None,
    user_agent: str | None = None,
) -> TokenResponse:
    """Authenticate a user and issue an access + refresh token pair."""
    # 1. Look up the user by email.
    result = await db.execute(
        select(User).where(func.lower(User.email) == payload.email)
    )
    user = result.scalar_one_or_none()

    # 2. Timing-attack defense: burn the same CPU when the email doesn't exist.
    if user is None:
        await verify_password(payload.password, _DUMMY_HASH)
        raise AuthError("Invalid credentials")

    # 3. Status gate.
    if user.status != UserStatus.ACTIVE:
        raise AuthError("Account is not active")

    # 4. Credential sanity. `credential` is eager-loaded (lazy="selectin").
    if user.credential is None:
        raise AuthError("Account is misconfigured")

    # 5. Lockout check.
    now = datetime.now(timezone.utc)
    if user.credential.locked_until and user.credential.locked_until > now:
        raise AuthError("Account is temporarily locked — try again later")

    # 6. Verify password.
    is_valid = await verify_password(
        payload.password, user.credential.password_hash
    )

    # 7. On bad password — bump failure count, maybe lock, commit, raise SAME msg.
    if not is_valid:
        user.credential.failed_login_count += 1
        user.credential.last_failed_login_at = datetime.now(timezone.utc)
        if user.credential.failed_login_count >= settings.MAX_LOGIN_ATTEMPTS:
            user.credential.locked_until = datetime.now(timezone.utc) + timedelta(
                minutes=settings.LOCKOUT_MINUTES
            )
            # Reset the counter so after the lock expires the user gets
            # a fresh set of MAX_LOGIN_ATTEMPTS tries.
            user.credential.failed_login_count = 0
        await db.commit()
        raise AuthError("Invalid credentials")  # identical message to step 2

    # 8. On valid password — reset failure state, record login.
    user.credential.failed_login_count = 0
    user.credential.locked_until = None
    user.last_login_at = datetime.now(timezone.utc)

    # 9. Issue the token pair. Helper flushes the new RefreshToken row;
    #    we commit ONCE here to persist login-state + refresh row atomically.
    access, refresh_raw, expires_in = await _issue_token_pair(
        db, user, ip=ip, user_agent=user_agent
    )
    await db.commit()

    return TokenResponse(
        access_token=access,
        refresh_token=refresh_raw,
        expires_in=expires_in,
    )


# ---------------------------------------------------------------------------
# Refresh rotation (+ reuse detection)
# ---------------------------------------------------------------------------

async def rotate_refresh_token(
    db: AsyncSession,
    raw_token: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> TokenResponse:
    """Rotate a refresh token. Detects and punishes reuse of rotated tokens.

    Concurrency note: the rotation itself is an atomic
    `UPDATE ... WHERE revoked_at IS NULL RETURNING`. Two concurrent
    requests holding the same valid token will both pass the checks
    below, then race on the UPDATE. Exactly one wins; the loser sees
    zero rows and fires reuse detection.
    """
    # 1. Look up the presented token by its SHA-256 hash.
    token_hash = sha256_hex(raw_token)
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise AuthError("Invalid refresh token")

    # 2. REUSE DETECTION — sequential case.
    #    Token was already revoked OR rotated (replaced_by set) → the
    #    presenter is replaying a dead token. Nuke all sessions for that
    #    user and force re-login.
    if row.revoked_at is not None or row.replaced_by is not None:
        await _revoke_all_user_tokens(db, row.user_id)
        await db.commit()
        raise AuthError(
            "Refresh token reuse detected — all sessions revoked, "
            "please log in again"
        )

    # 3. Expiry check.
    if row.expires_at <= datetime.now(timezone.utc):
        raise AuthError("Refresh token expired")

    # 4. User must exist and be active.
    user_res = await db.execute(select(User).where(User.id == row.user_id))
    user = user_res.scalar_one_or_none()
    if user is None or user.status != UserStatus.ACTIVE:
        raise AuthError("User not found or not active")

    # 5. ATOMIC CONSUME — the race guard.
    #    Row-level lock on `row.id`. Only one concurrent caller wins.
    #    The loser sees zero rows and treats it as reuse (it effectively
    #    IS reuse — the token was already consumed by the winner).
    consume = await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.id == row.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
        .returning(RefreshToken.id)
    )
    if consume.scalar_one_or_none() is None:
        await _revoke_all_user_tokens(db, row.user_id)
        await db.commit()
        raise AuthError(
            "Refresh token reuse detected — all sessions revoked, "
            "please log in again"
        )

    # 6. Won the race — issue a new token pair (helper flushes the row).
    access, new_raw, expires_in = await _issue_token_pair(
        db, user, ip=ip, user_agent=user_agent
    )

    # 7. Link old → new (family chain). Note: revoked_at was already set
    #    by the atomic UPDATE above, so we only set replaced_by here —
    #    SQLAlchemy will flush just that column.
    new_hash = sha256_hex(new_raw)
    new_row_res = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == new_hash)
    )
    new_row = new_row_res.scalar_one()

    row.replaced_by = new_row.id

    await db.commit()

    return TokenResponse(
        access_token=access,
        refresh_token=new_raw,
        expires_in=expires_in,
    )


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

async def logout_user(db: AsyncSession, raw_token: str) -> None:
    """Revoke a single refresh token. Silently succeeds if not found.

    NOTE: We deliberately do NOT revoke the whole family here — that's
    reserved for reuse detection. Logout is a normal, benign operation.
    """
    token_hash = sha256_hex(raw_token)
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return  # never leak whether a token existed

    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        await db.commit()


# ---------------------------------------------------------------------------
# Password reset — request
# ---------------------------------------------------------------------------

async def request_password_reset(
    db: AsyncSession,
    email: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Issue a password reset token and email it.

    Silently succeeds if the email doesn't exist (email-enumeration defense).
    The router must return the same generic response in both cases.
    """
    # 1. Look up user; silent return if missing.
    result = await db.execute(
        select(User).where(func.lower(User.email) == email)
    )
    user = result.scalar_one_or_none()
    if user is None:
        return

    # 2. Generate raw token + store only its SHA-256.
    raw_token = generate_secure_token(32)
    token_hash = sha256_hex(raw_token)

    # 3. Persist reset row.
    reset_row = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc)
        + timedelta(minutes=_PASSWORD_RESET_EXPIRE_MINUTES),
        requested_ip=ip,
        user_agent=user_agent,
    )
    db.add(reset_row)
    await db.commit()

    # 4. Email AFTER commit.
    await _send_password_reset_email(user.email, raw_token)


# ---------------------------------------------------------------------------
# Password reset — consume
# ---------------------------------------------------------------------------

async def reset_password(
    db: AsyncSession, payload: ResetPasswordRequest
) -> None:
    """Consume a password reset token and set the new password."""
    token_hash = sha256_hex(payload.token)
    now = datetime.now(timezone.utc)

    # 1. Find the active reset token.
    result = await db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.consumed_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise AuthError("Invalid or expired token")

    # 2. Atomic consume — race-safe.
    consume = await db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.id == row.id,
            PasswordResetToken.consumed_at.is_(None),
        )
        .values(consumed_at=datetime.now(timezone.utc))
        .returning(PasswordResetToken.id)
    )
    if consume.scalar_one_or_none() is None:
        raise AuthError("Token already used")

    # 3. Fetch credential.
    cred_res = await db.execute(
        select(UserCredential).where(UserCredential.user_id == row.user_id)
    )
    cred = cred_res.scalar_one_or_none()
    if cred is None:
        raise AuthError("Account is misconfigured")

    # 4. Update password + bump token_version + revoke all refresh tokens.
    #    Bumping token_version invalidates every previously-issued access JWT
    #    (deps.get_current_user compares the JWT's `tv` claim to this column).
    cred.password_hash = await hash_password(payload.new_password)
    cred.password_changed_at = datetime.now(timezone.utc)
    cred.token_version += 1
    cred.failed_login_count = 0
    cred.locked_until = None

    await _revoke_all_user_tokens(db, row.user_id)
    await db.commit()


# ---------------------------------------------------------------------------
# Password change (authenticated)
# ---------------------------------------------------------------------------

async def change_password(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: ChangePasswordRequest,
) -> None:
    """Change the password for an already-authenticated user."""
    # 1. Fetch credential.
    result = await db.execute(
        select(UserCredential).where(UserCredential.user_id == user_id)
    )
    cred = result.scalar_one_or_none()
    if cred is None:
        raise AuthError("Account is misconfigured")

    # 2. Verify current password.
    if not await verify_password(
        payload.current_password, cred.password_hash
    ):
        raise AuthError("Current password is incorrect")

    # 3. Update password + bump token_version + revoke all refresh tokens.
    cred.password_hash = await hash_password(payload.new_password)
    cred.password_changed_at = datetime.now(timezone.utc)
    cred.token_version += 1

    await _revoke_all_user_tokens(db, user_id)
    await db.commit()


# ---------------------------------------------------------------------------
# OTP resend
# ---------------------------------------------------------------------------

async def resend_otp(
    db: AsyncSession,
    email: str,
    purpose: OtpPurpose,
    ip: str | None = None,
) -> None:
    """Invalidate any active OTP for (email, purpose) and issue a fresh one."""
    # 1. Invalidate existing active codes so only one is ever valid.
    await db.execute(
        update(OTPCode)
        .where(
            OTPCode.email == email,
            OTPCode.purpose == purpose,
            OTPCode.consumed_at.is_(None),
        )
        .values(consumed_at=datetime.now(timezone.utc))
    )

    # 2. Generate + store a fresh OTP (helper flushes).
    raw_code = await _generate_and_store_otp(db, email, purpose, ip=ip)

    # 3. Commit, then email.
    await db.commit()
    await _send_otp_email(email, raw_code, purpose.value)


# ---------------------------------------------------------------------------
# Helpers (no commit inside — caller commits)
# ---------------------------------------------------------------------------

async def _issue_token_pair(
    db: AsyncSession,
    user: User,
    ip: str | None,
    user_agent: str | None,
) -> tuple[str, str, int]:
    """Create a new RefreshToken row and mint a matching access JWT.

    Does NOT commit — flushes only so `new_row.id` is available to the caller.
    Returns (access_token, raw_refresh_token, expires_in_seconds).
    """
    # 1. Raw refresh token + its stored hash.
    raw_refresh = generate_secure_token(32)
    token_hash = sha256_hex(raw_refresh)

    # 2. Persist the RefreshToken row. flush() assigns .id without committing.
    new_row = RefreshToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        user_agent=user_agent,
        ip=ip,
    )
    db.add(new_row)
    await db.flush()

    # 3. Mint the access JWT — embeds the user's current token_version.
    #    `credential` is eager-loaded; guard just in case.
    if user.credential is None:
        cred_res = await db.execute(
            select(UserCredential).where(UserCredential.user_id == user.id)
        )
        token_version = cred_res.scalar_one().token_version
    else:
        token_version = user.credential.token_version

    access = create_access_token(
        user_id=str(user.id),
        role=user.role.value,
        token_version=token_version,
    )

    expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    return access, raw_refresh, expires_in


async def _revoke_all_user_tokens(
    db: AsyncSession, user_id: uuid.UUID
) -> None:
    """Revoke every active RefreshToken for a user.

    Does NOT commit — the caller commits.

    WHY ALL tokens (not just a family): the V1 schema has no `family_id`
    column, so we can't isolate a single rotation chain. Revoking every
    refresh token for the user is the safest choice — it forces re-login
    everywhere, which is exactly what we want on password reset / change
    and on refresh-token reuse detection.
    """
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )


async def _generate_and_store_otp(
    db: AsyncSession,
    email: str,
    purpose: OtpPurpose,
    ip: str | None = None,
) -> str:
    """Create a fresh 6-digit OTP row and return the raw (unhashed) code.

    Does NOT commit — the caller commits. Only the SHA-256 of the code is
    persisted; the raw code is returned so the caller can email it.
    """
    # 1. 6-digit numeric code (leading zeros preserved).
    raw_code = f"{secrets.randbelow(1_000_000):06d}"

    # 2. Store only the hash.
    code_hash = sha256_hex(raw_code)

    # 3. Persist the row.
    otp = OTPCode(
        email=email,
        code_hash=code_hash,
        purpose=purpose,
        expires_at=datetime.now(timezone.utc)
        + timedelta(minutes=_OTP_EXPIRE_MINUTES),
        requested_ip=ip,
    )
    db.add(otp)
    await db.flush()

    return raw_code


# ---------------------------------------------------------------------------
# Email stubs (intentional print — replaced by real email service later)
# ---------------------------------------------------------------------------

async def _send_otp_email(email: str, code: str, purpose: str) -> None:
    """STUB — replace with real email service later."""
    print(f"[OTP] email={email} purpose={purpose} code={code}")


async def _send_password_reset_email(email: str, raw_token: str) -> None:
    """STUB — replace with real email service later."""
    print(f"[PWD_RESET] email={email} token={raw_token}")