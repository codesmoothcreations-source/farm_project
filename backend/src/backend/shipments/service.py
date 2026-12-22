"""
Shipments service — gig feed, accept, transitions, reads.

Phase 5 note:
    - `delivered` is terminal here. `buyer_confirmed` / `completed` states
      exist in the enum but are reached only in Phase 6 (handoff + escrow).
    - `disputed` exists in the enum but no transition is exposed — Phase 6
      adds the admin-mediated dispute flow.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import (
    DeliveryMethod,
    ShipmentStatus,
    TransporterAvailability,
)
from backend.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from backend.shipments.models import (
    Shipment,
    ShipmentStatusHistory,
)
from backend.shipments.schemas import (
    ETAUpdate,
    ShipmentStatusUpdate,
)
from backend.shared.models import User
from backend.transporters.models import TransporterProfile


# ---------------------------------------------------------------------------
# Gig feed
# ---------------------------------------------------------------------------

async def list_gigs(
    db: AsyncSession,
    transporter_user: User,
    page: int = 1,
    page_size: int = 20,
    return_from_lat: float | None = None,
    return_from_lng: float | None = None,
) -> tuple[list[tuple[Shipment, float, float | None]], int]:
    """List open gigs within the transporter's radius.

    Returns [(Shipment, pickup_distance_km, dropoff_distance_km_or_None)].
    Empty result (not an error) when the transporter profile lacks a base
    location or vehicle capacity.
    """
    profile = (
        await db.execute(
            select(TransporterProfile).where(
                TransporterProfile.user_id == transporter_user.id
            )
        )
    ).scalar_one_or_none()
    if (
        profile is None
        or profile.base_lat is None
        or profile.base_lng is None
    ):
        return [], 0
    if profile.capacity_kg is None:
        return [], 0

    base_lat = float(profile.base_lat)
    base_lng = float(profile.base_lng)
    radius_km = float(profile.radius_km)
    capacity_kg = profile.capacity_kg

    # Haversine: transporter base → shipment pickup
    pickup_distance_expr = (
        func.acos(
            func.cos(func.radians(base_lat))
            * func.cos(func.radians(Shipment.pickup_lat))
            * func.cos(
                func.radians(Shipment.pickup_lng) - func.radians(base_lng)
            )
            + func.sin(func.radians(base_lat))
            * func.sin(func.radians(Shipment.pickup_lat))
        )
        * 6371
    )
    pickup_distance = pickup_distance_expr.label("pickup_distance_km")

    conditions = [
        Shipment.status == ShipmentStatus.AWAITING_TRANSPORTER,
        Shipment.delivery_method == DeliveryMethod.TRANSPORTER,
        Shipment.weight_kg <= capacity_kg,
        Shipment.pickup_lat.isnot(None),
        Shipment.pickup_lng.isnot(None),
        pickup_distance_expr <= radius_km,
    ]

    has_return = (
        return_from_lat is not None and return_from_lng is not None
    )

    if has_return:
        ret_lat = float(return_from_lat)  # type: ignore[arg-type]
        ret_lng = float(return_from_lng)  # type: ignore[arg-type]
        dropoff_distance_expr = (
            func.acos(
                func.cos(func.radians(ret_lat))
                * func.cos(func.radians(Shipment.dropoff_lat))
                * func.cos(
                    func.radians(Shipment.dropoff_lng)
                    - func.radians(ret_lng)
                )
                + func.sin(func.radians(ret_lat))
                * func.sin(func.radians(Shipment.dropoff_lat))
            )
            * 6371
        )
        dropoff_distance = dropoff_distance_expr.label("dropoff_distance_km")
        base_stmt = select(Shipment, pickup_distance, dropoff_distance).where(
            *conditions
        )
    else:
        dropoff_distance = None
        base_stmt = select(Shipment, pickup_distance).where(*conditions)

    total = (
        await db.execute(
            select(func.count()).select_from(base_stmt.subquery())
        )
    ).scalar_one()

    stmt = base_stmt
    if has_return:
        stmt = stmt.order_by(
            dropoff_distance.asc().nullslast(),  # type: ignore[union-attr]
            pickup_distance.asc(),
        )
    else:
        stmt = stmt.order_by(pickup_distance.asc())

    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).all()

    results: list[tuple[Shipment, float, float | None]] = []
    for row in rows:
        shipment = row[0]
        pickup_dist = float(row[1]) if row[1] is not None else 0.0
        dropoff_dist: float | None = None
        if has_return and row[2] is not None:
            dropoff_dist = float(row[2])
        results.append((shipment, pickup_dist, dropoff_dist))

    return results, total


# ---------------------------------------------------------------------------
# Accept gig
# ---------------------------------------------------------------------------

async def accept_gig(
    db: AsyncSession, transporter_user_id: uuid.UUID, shipment_id: uuid.UUID
) -> Shipment:
    profile = (
        await db.execute(
            select(TransporterProfile).where(
                TransporterProfile.user_id == transporter_user_id
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise ForbiddenError("Not a transporter")
    if profile.status != TransporterAvailability.AVAILABLE:
        raise ConflictError("Set your status to available first")
    if profile.capacity_kg is None:
        raise ValidationError("Set your vehicle capacity first")

    now = datetime.now(timezone.utc)

    # Atomic accept — two transporters racing, exactly one wins.
    result = await db.execute(
        update(Shipment)
        .where(
            Shipment.id == shipment_id,
            Shipment.status == ShipmentStatus.AWAITING_TRANSPORTER,
        )
        .values(
            transporter_id=transporter_user_id,
            status=ShipmentStatus.TRANSPORTER_ASSIGNED,
            accepted_at=now,
        )
        .returning(Shipment.id)
    )
    if result.scalar_one_or_none() is None:
        raise ConflictError("Gig no longer available")

    shipment = (
        await db.execute(select(Shipment).where(Shipment.id == shipment_id))
    ).scalar_one()

    # Post-accept capacity guard — rollback if we somehow accepted too much.
    if shipment.weight_kg > profile.capacity_kg:
        await db.rollback()
        raise ValidationError("Shipment exceeds your vehicle capacity")

    await db.execute(
        update(TransporterProfile)
        .where(TransporterProfile.user_id == transporter_user_id)
        .values(status=TransporterAvailability.BUSY)
    )

    db.add(
        ShipmentStatusHistory(
            shipment_id=shipment_id,
            from_status=ShipmentStatus.AWAITING_TRANSPORTER,
            to_status=ShipmentStatus.TRANSPORTER_ASSIGNED,
            actor_id=transporter_user_id,
            note="Transporter accepted the gig",
        )
    )

    # Lazy import — avoid orders ↔ shipments module-level cycle.
    from backend.orders.service import derive_and_update_order_status

    await derive_and_update_order_status(db, shipment.order_id)

    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# Transitions
# ---------------------------------------------------------------------------

async def transition_status(
    db: AsyncSession,
    transporter_user_id: uuid.UUID,
    shipment_id: uuid.UUID,
    payload: ShipmentStatusUpdate,
) -> Shipment:
    shipment = (
        await db.execute(select(Shipment).where(Shipment.id == shipment_id))
    ).scalar_one_or_none()
    if shipment is None or shipment.transporter_id != transporter_user_id:
        raise NotFoundError("Shipment not found")

    allowed_prev = {
        ShipmentStatus.PICKED_UP: {ShipmentStatus.TRANSPORTER_ASSIGNED},
        ShipmentStatus.IN_TRANSIT: {ShipmentStatus.PICKED_UP},
        ShipmentStatus.DELIVERED: {ShipmentStatus.IN_TRANSIT},
    }
    if shipment.status not in allowed_prev.get(payload.status, set()):
        raise ConflictError(
            f"Cannot transition from {shipment.status.value} "
            f"to {payload.status.value}"
        )

    current_status = shipment.status
    now = datetime.now(timezone.utc)
    values: dict = {"status": payload.status}
    if payload.status == ShipmentStatus.DELIVERED:
        values["delivery_confirmed_at"] = now
        # Phase 6 will also require a buyer handoff confirm; Phase 5 marks
        # delivered from the transporter side as the terminal state.
        values["delivery_confirmed_by"] = transporter_user_id

    # Atomic update — protects against client retry / double transition.
    result = await db.execute(
        update(Shipment)
        .where(
            Shipment.id == shipment_id,
            Shipment.status == current_status,
        )
        .values(**values)
        .returning(Shipment.id)
    )
    if result.scalar_one_or_none() is None:
        raise ConflictError("Shipment status already changed — retry")

    db.add(
        ShipmentStatusHistory(
            shipment_id=shipment_id,
            from_status=current_status,
            to_status=payload.status,
            actor_id=transporter_user_id,
        )
    )

    if payload.status == ShipmentStatus.DELIVERED:
        active_count = (
            await db.execute(
                select(func.count(Shipment.id)).where(
                    Shipment.transporter_id == transporter_user_id,
                    Shipment.status.in_(
                        [
                            ShipmentStatus.TRANSPORTER_ASSIGNED,
                            ShipmentStatus.PICKED_UP,
                            ShipmentStatus.IN_TRANSIT,
                        ]
                    ),
                )
            )
        ).scalar_one()
        if active_count == 0:
            await db.execute(
                update(TransporterProfile)
                .where(TransporterProfile.user_id == transporter_user_id)
                .values(status=TransporterAvailability.AVAILABLE)
            )

    from backend.orders.service import derive_and_update_order_status

    await derive_and_update_order_status(db, shipment.order_id)

    await db.commit()
    await db.refresh(shipment)
    return shipment


async def update_eta(
    db: AsyncSession,
    transporter_user_id: uuid.UUID,
    shipment_id: uuid.UUID,
    payload: ETAUpdate,
) -> Shipment:
    shipment = (
        await db.execute(select(Shipment).where(Shipment.id == shipment_id))
    ).scalar_one_or_none()
    if shipment is None or shipment.transporter_id != transporter_user_id:
        raise NotFoundError("Shipment not found")

    shipment.eta_minutes = payload.eta_minutes
    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

async def get_shipment(
    db: AsyncSession, shipment_id: uuid.UUID, requester_id: uuid.UUID
) -> Shipment:
    shipment = (
        await db.execute(
            select(Shipment)
            .options(
                selectinload(Shipment.items),
                selectinload(Shipment.order),
            )
            .where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None:
        raise NotFoundError("Shipment not found")

    is_participant = (
        shipment.farmer_id == requester_id
        or shipment.transporter_id == requester_id
        or (
            shipment.order is not None
            and shipment.order.buyer_id == requester_id
        )
    )
    if not is_participant:
        raise NotFoundError("Shipment not found")
    return shipment


async def list_transporter_shipments(
    db: AsyncSession,
    transporter_user_id: uuid.UUID,
    status_filter: ShipmentStatus | None,
    page: int,
    page_size: int,
) -> tuple[list[Shipment], int]:
    conditions = [Shipment.transporter_id == transporter_user_id]
    if status_filter is not None:
        conditions.append(Shipment.status == status_filter)

    total = (
        await db.execute(
            select(func.count()).select_from(
                select(Shipment.id).where(*conditions).subquery()
            )
        )
    ).scalar_one()

    stmt = (
        select(Shipment)
        .where(*conditions)
        .order_by(Shipment.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), total


async def list_farmer_shipments(
    db: AsyncSession,
    farmer_user_id: uuid.UUID,
    status_filter: ShipmentStatus | None,
    page: int,
    page_size: int,
) -> tuple[list[Shipment], int]:
    conditions = [Shipment.farmer_id == farmer_user_id]
    if status_filter is not None:
        conditions.append(Shipment.status == status_filter)

    total = (
        await db.execute(
            select(func.count()).select_from(
                select(Shipment.id).where(*conditions).subquery()
            )
        )
    ).scalar_one()

    stmt = (
        select(Shipment)
        .where(*conditions)
        .order_by(Shipment.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), total