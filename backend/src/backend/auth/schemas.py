import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.core.enums import OtpPurpose, UserRole, UserStatus


# Group 1
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72) # This is bcrypt limit
    full_name: str = Field(min_length=2, max_length=100)
    role: UserRole
    preferred_lang: str = "en"
    region_id:  int | None = Field(default=None, ge=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> UserRole :
        if v == UserRole.ADMIN:
            raise ValueError("Admin assigned, not chosen")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return v.strip().lower()


# Group 2
class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int # our tokens life span in seconds


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


# Group 3
class VerifyOTPRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    purpose: OtpPurpose

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str):
        return v.strip().lower()


class ResendOTPRequest(BaseModel):
    email: EmailStr
    purpose: OtpPurpose

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str):
        return v.strip().lower()


# Group 4
class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str):
        return v.strip().lower()


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=72)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=72)


# Group 5
class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    status: UserStatus
    email_verified_at: datetime | None
    preferred_lang: str
    region_id: int | None
    avatar_url: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MessageResponse(BaseModel):
    message: str
    detail: str | None = None
    # Used by: /resend-otp, /forgot-password, /logout, /verify-otp (on success)