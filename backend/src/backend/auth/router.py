"""
Auth router — thin HTTP layer over auth.service.

Responsibilities:
    - Request parsing / schema binding
    - Extracting client IP + User-Agent for audit columns
    - Translating service return values into response models
    - Minimal request-level validation (e.g. unsupported OTP purposes)

Everything else lives in auth.service. No business logic here.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth import service
from backend.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserResponse,
    VerifyOTPRequest,
)
from backend.core.deps import get_current_user, get_db
from backend.core.enums import OtpPurpose
from backend.shared.models import User


router = APIRouter(prefix="/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# Request-context helpers
# ---------------------------------------------------------------------------

def _client_ip(request: Request) -> str | None:
    """Best-effort client IP. None if the transport can't provide one."""
    return request.client.host if request.client else None


def _user_agent(request: Request) -> str | None:
    """Raw User-Agent header, or None if absent."""
    return request.headers.get("user-agent")


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new account",
)
async def register(
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Register a user, issue a verify-email OTP, email it.

    Service commits before sending the email — if email delivery fails the
    account still exists and the user can request a resend.
    """
    user = await service.register_user(db, payload)
    return UserResponse.model_validate(user)


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and receive a token pair",
)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Exchange credentials for an access + refresh token pair."""
    return await service.login_user(
        db,
        payload,
        ip=_client_ip(request),
        user_agent=_user_agent(request),
    )


# ---------------------------------------------------------------------------
# Refresh rotation
# ---------------------------------------------------------------------------

@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate a refresh token for a new pair",
)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Rotate the presented refresh token.

    Reuse of an already-rotated token revokes ALL sessions for that user
    and returns 401 — the caller must re-authenticate from scratch.
    """
    return await service.rotate_refresh_token(
        db,
        payload.refresh_token,
        ip=_client_ip(request),
        user_agent=_user_agent(request),
    )


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke a single refresh token",
)
async def logout(
    payload: LogoutRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Revoke the presented refresh token. Idempotent and silent.

    Does NOT revoke the entire token family — that's reserved for reuse
    detection in /refresh. Logout is a normal, benign operation.
    """
    await service.logout_user(db, payload.refresh_token)
    return MessageResponse(message="Logged out successfully")


# ---------------------------------------------------------------------------
# Email OTP verification
# ---------------------------------------------------------------------------

@router.post(
    "/verify-otp",
    response_model=MessageResponse,
    summary="Verify an email OTP code",
)
async def verify_otp(
    payload: VerifyOTPRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Consume a verify-email OTP and mark the account's email as verified.

    NOTE: only VERIFY_EMAIL is implemented on the service side today.
    VERIFY_PHONE / TWO_FACTOR return 400 until those flows exist.
    """
    if payload.purpose != OtpPurpose.VERIFY_EMAIL:
        # TODO: route to verify_phone_otp / two-factor flows when implemented.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OTP purpose '{payload.purpose.value}' is not supported yet",
        )

    await service.verify_email_otp(db, payload.email, payload.code)
    return MessageResponse(message="Email verified successfully")


# ---------------------------------------------------------------------------
# OTP resend
# ---------------------------------------------------------------------------

@router.post(
    "/resend-otp",
    response_model=MessageResponse,
    summary="Request a fresh OTP code",
)
async def resend_otp(
    payload: ResendOTPRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Invalidate the previous active OTP and issue a new one.

    Only VERIFY_EMAIL is supported until phone / 2FA flows land.
    """
    if payload.purpose != OtpPurpose.VERIFY_EMAIL:
        # TODO: allow VERIFY_PHONE / TWO_FACTOR once verification flows exist.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OTP purpose '{payload.purpose.value}' is not supported yet",
        )

    await service.resend_otp(
        db,
        payload.email,
        payload.purpose,
        ip=_client_ip(request),
    )
    # Response is deliberately generic to avoid email-enumeration.
    return MessageResponse(
        message="If the email is registered, a new code has been sent"
    )


# ---------------------------------------------------------------------------
# Password reset — request
# ---------------------------------------------------------------------------

@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    summary="Request a password reset link",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Issue a password reset token and email it if the user exists.

    Always returns the same generic message regardless of whether the
    email is registered (email-enumeration defense).
    """
    await service.request_password_reset(
        db,
        payload.email,
        ip=_client_ip(request),
        user_agent=_user_agent(request),
    )
    return MessageResponse(
        message="If the email is registered, a reset link has been sent"
    )


# ---------------------------------------------------------------------------
# Password reset — consume
# ---------------------------------------------------------------------------

@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Consume a reset token and set a new password",
)
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Set a new password from a valid reset token.

    Bumps `token_version` (invalidates all access JWTs) and revokes every
    refresh token for the user — i.e. logout everywhere.
    """
    await service.reset_password(db, payload)
    return MessageResponse(message="Password reset successfully")


# Password change — authenticated
@router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Change password for the current user",
)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Change the authenticated user's password.

    Requires the current password. Bumps `token_version` and revokes all
    refresh tokens — logout everywhere on success.
    """
    await service.change_password(db, current_user.id, payload)
    return MessageResponse(message="Password changed successfully")