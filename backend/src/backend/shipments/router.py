from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import (
    CurrentBuyer,
    CurrentFarmer,
    CurrentTransporter,
    CurrentUser,
    get_db,
)
from backend.core.enums import HandoffCodeType, ShipmentStatus, UserRole
from backend.core.exceptions import ForbiddenError
from backend.shipments import service
from backend.shipments.schemas import (
    DisputeRequest,
    ETAUpdate,
    GigFeedItem,
    GigFeedResponse,
    HandoffCodeResponse,
    HandoffConfirmRequest,
    ShipmentDetailResponse,
    ShipmentListResponse,
    ShipmentStatusUpdate,
    ShipmentSummaryResponse,
)


router = APIRouter(prefix="/shipments", tags=["shipments"])


# ---------------------------------------------------------------------------
# Gig feed — MUST be declared before /{shipment_id} so "gigs" is not
# parsed as a UUID path parameter.
# ---------------------------------------------------------------------------

@router.get("/gigs", response_model=GigFeedResponse)
async def list_gigs(
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    return_from_lat: float | None = Query(default=None, ge=-90, le=90),
    return_from_lng: float | None = Query(default=None, ge=-180, le=180),
) -> GigFeedResponse:
    rows, total = await service.list_gigs(
        db,
        user,
        page=page,
        page_size=page_size,
        return_from_lat=return_from_lat,
        return_from_lng=return_from_lng,
    )

    items: list[GigFeedItem] = []
    for shipment, pickup_dist, dropoff_dist in rows:
        items.append(
            GigFeedItem(
                id=shipment.id,
                farmer_id=shipment.farmer_id,
                pickup_lat=(
                    float(shipment.pickup_lat)
                    if shipment.pickup_lat is not None
                    else None
                ),
                pickup_lng=(
                    float(shipment.pickup_lng)
                    if shipment.pickup_lng is not None
                    else None
                ),
                pickup_address_text=shipment.pickup_address_text,
                dropoff_lat=(
                    float(shipment.dropoff_lat)
                    if shipment.dropoff_lat is not None
                    else None
                ),
                dropoff_lng=(
                    float(shipment.dropoff_lng)
                    if shipment.dropoff_lng is not None
                    else None
                ),
                dropoff_address_text=shipment.dropoff_address_text,
                weight_kg=float(shipment.weight_kg),
                delivery_fee_pesewas=shipment.delivery_fee_pesewas,
                delivery_method=shipment.delivery_method,
                distance_km=pickup_dist,
                dropoff_distance_km=dropoff_dist,
                created_at=shipment.created_at,
            )
        )
    return GigFeedResponse(items=items, total=total)


# ---------------------------------------------------------------------------
# List shipments (farmer or transporter)
# ---------------------------------------------------------------------------

@router.get("", response_model=ShipmentListResponse)
async def list_shipments(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    status_filter: ShipmentStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ShipmentListResponse:
    if user.role == UserRole.FARMER:
        items, total = await service.list_farmer_shipments(
            db, user.id, status_filter, page, page_size
        )
    elif user.role == UserRole.TRANSPORTER:
        items, total = await service.list_transporter_shipments(
            db, user.id, status_filter, page, page_size
        )
    else:
        raise ForbiddenError(
            "Only farmers and transporters have shipment lists"
        )

    return ShipmentListResponse(
        items=[ShipmentSummaryResponse.model_validate(s) for s in items],
        total=total,
        page=page,
        page_size=page_size,
    )


# ---------------------------------------------------------------------------
# Accept / transition / eta (transporter)
# ---------------------------------------------------------------------------

@router.post(
    "/{shipment_id}/accept",
    response_model=ShipmentDetailResponse,
)
async def accept_gig(
    shipment_id: uuid.UUID,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    shipment = await service.accept_gig(db, user.id, shipment_id)
    full = await service.get_shipment(db, shipment.id, user.id)
    return ShipmentDetailResponse.model_validate(full)


@router.patch(
    "/{shipment_id}/status",
    response_model=ShipmentDetailResponse,
)
async def transition_status(
    shipment_id: uuid.UUID,
    payload: ShipmentStatusUpdate,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    await service.transition_status(db, user.id, shipment_id, payload)
    full = await service.get_shipment(db, shipment_id, user.id)
    return ShipmentDetailResponse.model_validate(full)


@router.patch(
    "/{shipment_id}/eta",
    response_model=ShipmentSummaryResponse,
)
async def update_eta(
    shipment_id: uuid.UUID,
    payload: ETAUpdate,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> ShipmentSummaryResponse:
    shipment = await service.update_eta(db, user.id, shipment_id, payload)
    return ShipmentSummaryResponse.model_validate(shipment)


# ---------------------------------------------------------------------------
# Handoff codes — generate (transporter) + confirm (farmer / buyer)
#
# Order matters: specific routes (/pickup/confirm, /delivery/confirm) are
# declared before the parameterized /{code_type}/generate so they never
# collide with the enum capture.
# ---------------------------------------------------------------------------

@router.post(
    "/{shipment_id}/handoff/pickup/confirm",
    response_model=ShipmentDetailResponse,
)
async def confirm_pickup(
    shipment_id: uuid.UUID,
    payload: HandoffConfirmRequest,
    user: CurrentFarmer,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    await service.confirm_pickup(db, user.id, shipment_id, payload.code)
    full = await service.get_shipment(db, shipment_id, user.id)
    return ShipmentDetailResponse.model_validate(full)


@router.post(
    "/{shipment_id}/handoff/delivery/confirm",
    response_model=ShipmentDetailResponse,
)
async def confirm_delivery(
    shipment_id: uuid.UUID,
    payload: HandoffConfirmRequest,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    await service.confirm_delivery(db, user.id, shipment_id, payload.code)
    full = await service.get_shipment(db, shipment_id, user.id)
    return ShipmentDetailResponse.model_validate(full)


@router.post(
    "/{shipment_id}/handoff/{code_type}/generate",
    response_model=HandoffCodeResponse,
)
async def generate_handoff_code(
    shipment_id: uuid.UUID,
    code_type: HandoffCodeType,
    user: CurrentTransporter,
    db: AsyncSession = Depends(get_db),
) -> HandoffCodeResponse:
    result = await service.generate_handoff_code(
        db, user.id, shipment_id, code_type
    )
    return HandoffCodeResponse(**result)


# ---------------------------------------------------------------------------
# Dispute (buyer, delivered state, 24h window)
# ---------------------------------------------------------------------------

@router.post(
    "/{shipment_id}/dispute",
    response_model=ShipmentDetailResponse,
)
async def open_dispute(
    shipment_id: uuid.UUID,
    payload: DisputeRequest,
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    await service.open_dispute(db, user.id, shipment_id, payload.reason)
    full = await service.get_shipment(db, shipment_id, user.id)
    return ShipmentDetailResponse.model_validate(full)


# ---------------------------------------------------------------------------
# Detail (any participant) — declared last so /gigs matches first
# ---------------------------------------------------------------------------

@router.get("/{shipment_id}", response_model=ShipmentDetailResponse)
async def get_shipment(
    shipment_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> ShipmentDetailResponse:
    shipment = await service.get_shipment(db, shipment_id, user.id)
    return ShipmentDetailResponse.model_validate(shipment)