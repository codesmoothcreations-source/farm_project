from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import CurrentBuyer, CurrentUser, get_db
from backend.enquiries import service
from backend.enquiries.schemas import (
    EnquiryCreate,
    EnquiryDetailResponse,
    EnquiryInboxResponse,
    EnquiryMessageCreate,
    EnquiryMessageResponse,
    EnquiryStatusUpdate,
    EnquirySummaryResponse,
)


router = APIRouter(prefix="/enquiries", tags=["enquiries"])


@router.post(
    "",
    response_model=EnquiryDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_enquiry(
    payload: EnquiryCreate,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> EnquiryDetailResponse:
    enquiry = await service.create_enquiry(db, user.id, payload)
    return EnquiryDetailResponse.model_validate(enquiry)


@router.get("", response_model=EnquiryInboxResponse)
async def list_inbox(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> EnquiryInboxResponse:
    items, total = await service.get_inbox(
        db, user.id, user.role, page, page_size
    )
    return EnquiryInboxResponse(
        as_role=user.role,
        items=[EnquirySummaryResponse.model_validate(e) for e in items],
        total=total,
    )


@router.get("/{enquiry_id}", response_model=EnquiryDetailResponse)
async def get_enquiry(
    enquiry_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> EnquiryDetailResponse:
    enquiry = await service.get_enquiry_for_user(db, enquiry_id, user.id)
    return EnquiryDetailResponse.model_validate(enquiry)


@router.post(
    "/{enquiry_id}/messages",
    response_model=EnquiryMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    enquiry_id: uuid.UUID,
    payload: EnquiryMessageCreate,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> EnquiryMessageResponse:
    msg = await service.send_message(db, enquiry_id, user.id, payload)
    return EnquiryMessageResponse.model_validate(msg)


@router.get(
    "/{enquiry_id}/messages", response_model=list[EnquiryMessageResponse]
)
async def list_messages(
    enquiry_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> list[EnquiryMessageResponse]:
    enquiry = await service.get_enquiry_for_user(db, enquiry_id, user.id)
    return [
        EnquiryMessageResponse.model_validate(m) for m in enquiry.messages
    ]


@router.patch("/{enquiry_id}/status", response_model=EnquiryDetailResponse)
async def update_status(
    enquiry_id: uuid.UUID,
    payload: EnquiryStatusUpdate,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> EnquiryDetailResponse:
    enquiry = await service.update_status(db, enquiry_id, user.id, payload)
    return EnquiryDetailResponse.model_validate(enquiry)