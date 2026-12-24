from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from backend.core.enums import UserRole, UserStatus


class AuditLogResponse(BaseModel):
    id: int
    actor_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str
    meta: dict[str, Any]
    ip: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditListResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int
    page: int
    page_size: int


class UserSuspendRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class FarmerVerifyRequest(BaseModel):
    action: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)


class ListingModerationRequest(BaseModel):
    action: Literal["remove", "restore"]
    reason: str = Field(min_length=5, max_length=500)


class LivestreamModerationRequest(BaseModel):
    action: Literal["ban", "end"]
    reason: str = Field(min_length=5, max_length=500)


class CommentDeleteRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class DisputeResolveRequest(BaseModel):
    outcome: Literal["refund_buyer", "favor_farmer"]
    note: str = Field(min_length=5, max_length=1000)


class AdminUserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    status: UserStatus
    email_verified_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AdminUserListResponse(BaseModel):
    items: list[AdminUserResponse]
    total: int
    page: int
    page_size: int