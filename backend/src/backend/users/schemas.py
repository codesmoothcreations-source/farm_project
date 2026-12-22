from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from backend.core.enums import MomoNetwork, PhoneType, UserRole, UserStatus


_PHONE_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
_GH_LOCAL_ZERO_RE = re.compile(r"^\+2330")  # +233 followed by 0 — illegal in E.164


class PhoneCreate(BaseModel):
    phone: str = Field(min_length=1, max_length=20)
    phone_type: PhoneType
    label: str | None = Field(default=None, max_length=100)
    network: MomoNetwork | None = None

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not _PHONE_RE.match(v):
            raise ValueError("Phone must be E.164 format (e.g. +233241234567)")
        if _GH_LOCAL_ZERO_RE.match(v):
            raise ValueError(
                "Ghana numbers in E.164 must not have a leading 0 after +233 "
                "(e.g. +233241234567, not +2330241234567)"
            )
        return v

    @model_validator(mode="after")
    def _validate_network_consistency(self) -> "PhoneCreate":
        if self.phone_type == PhoneType.MOMO_PAYOUT:
            if self.network is None:
                raise ValueError("network is required for momo_payout phones")
        else:
            if self.network is not None:
                raise ValueError("network must not be set for non-momo phones")
        return self


class PhoneUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=100)


class PhoneResponse(BaseModel):
    id: uuid.UUID
    phone: str
    phone_type: PhoneType
    label: str | None
    network: MomoNetwork | None
    verified_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MeUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    preferred_lang: str | None = Field(default=None, min_length=2, max_length=10)
    region_id: int | None = None
    avatar_url: str | None = Field(default=None, max_length=500)


class MeResponse(BaseModel):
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
    phones: list[PhoneResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True) 