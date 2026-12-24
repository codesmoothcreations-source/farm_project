"""
Shipments service — gig feed, accept, handoff, transitions, dispute, reads.

Phase 6 additions:
    - `picked_up` is flipped by farmer handoff scan (not transporter self-report)
    - `in_transit` / `delivered` remain transporter self-transitions
    - `delivered_at` = transporter self-report; `delivery_confirmed_at` = buyer scan / system
    - `buyer_confirmed` reached via buyer QR scan OR 24h auto-confirm
    - Farmer payout created at pickup confirm; transporter payout at delivery confirm
    - Gig feed + accept both gate on `Order.paid_at IS NOT NULL`
    - Buyer dispute window opens from `delivered` state (24h)
"""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import (
    DeliveryMethod,
    HandoffCodeType,
    ShipmentStatus,
    TransporterAvailability,
)
from backend.core.exceptions import (
    AuthError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from backend.core.security import sha256_hex
from backend.orders.models import Order
from backend.shared.models import User
from backend.shipments.models import (
    Shipment,
    ShipmentHandoffCode,
    ShipmentStatusHistory,
)
from backend.shipments.schemas import (
    ETAUpdate,
    ShipmentStatusUpdate,
)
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

    # Phase 6: only paid orders appear in the gig feed. Unpaid orders
    # stay hidden until charge.success sets orders.paid_at.
    conditions = [
        Order.paid_at.isnot(None),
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
        base_stmt = (
            select(Shipment, pickup_distance, dropoff_distance)
            .join(Order, Shipment.order_id == Order.id)
            .where(*conditions)
        )
    else:
        dropoff_distance = None
        base_stmt = (
            select(Shipment, pickup_distance)
            .join(Order, Shipment.order_id == Order.id)
            .where(*conditions)
        )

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

    # Phase 6: verify order is paid — defense in depth against a stale
    # gig feed or a direct call. Nonexistent shipment keeps the original
    # "Gig no longer available" message to avoid leaking existence.
    shipment_pre = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.order))
            .where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment_pre is None:
        raise ConflictError("Gig no longer available")
    if shipment_pre.order.paid_at is None:
        raise ConflictError("Order has not been paid")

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

    # Phase 9: notify farmer that a transporter accepted.
    # Get order number for the message without lazy-loading (we don't
    # selectinload Order on this path).
    order_number = (
        await db.execute(
            select(Order.order_number).where(Order.id == shipment.order_id)
        )
    ).scalar_one_or_none() or ""

    from backend.notifications.service import notify

    await notify(
        db,
        user_id=shipment.farmer_id,
        type="shipment.assigned",
        title="Transporter assigned",
        body=f"A transporter has accepted your shipment for order {order_number}.",
        data={
            "shipment_id": str(shipment.id),
            "order_id": str(shipment.order_id),
        },
        also_email=True,
    )

    # Lazy import — avoid orders ↔ shipments module-level cycle.
    from backend.orders.service import derive_and_update_order_status

    await derive_and_update_order_status(db, shipment.order_id)

    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# Transitions (transporter self-report)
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

    # Phase 6: picked_up is triggered by farmer handoff confirm, not by
    # transporter self-report. Only in_transit and delivered remain here.
    allowed_prev = {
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
        # Phase 6: delivered_at marks transporter self-report and starts
        # the 24h auto-confirm timer. delivery_confirmed_at is reserved
        # for buyer scan / system auto-confirm.
        values["delivered_at"] = now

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

    if payload.status == ShipmentStatus.DELIVERED:
        order_number = (
            await db.execute(
                select(Order.order_number).where(Order.id == shipment.order_id)
            )
        ).scalar_one_or_none() or ""
        buyer_id_row = (
            await db.execute(
                select(Order.buyer_id).where(Order.id == shipment.order_id)
            )
        ).scalar_one_or_none()

        if buyer_id_row is not None:
            from backend.notifications.service import notify

            await notify(
                db,
                user_id=buyer_id_row,
                type="shipment.delivered",
                title="Your order has been delivered",
                body=(
                    f"Please confirm delivery for order {order_number}. "
                    "Auto-confirms in 24h."
                ),
                data={
                    "shipment_id": str(shipment.id),
                    "order_id": str(shipment.order_id),
                },
                also_email=True,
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


# ---------------------------------------------------------------------------
# Handoff codes — generate (transporter) + consume helper
# ---------------------------------------------------------------------------

async def generate_handoff_code(
    db: AsyncSession,
    transporter_id: uuid.UUID,
    shipment_id: uuid.UUID,
    code_type: HandoffCodeType,
) -> dict:
    """Generate a 6-digit handoff code (5-min TTL). Transporter-only.

    Invalidates any existing unconsumed codes of the same type for this
    shipment so exactly one is active at a time.
    """
    shipment = (
        await db.execute(
            select(Shipment).where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None or shipment.transporter_id != transporter_id:
        raise NotFoundError("Shipment not found")

    if code_type == HandoffCodeType.PICKUP:
        if shipment.status != ShipmentStatus.TRANSPORTER_ASSIGNED:
            raise ConflictError(
                "Pickup code only valid when shipment is transporter_assigned"
            )
    elif code_type == HandoffCodeType.DELIVERY:
        if shipment.status not in (
            ShipmentStatus.IN_TRANSIT,
            ShipmentStatus.DELIVERED,
        ):
            raise ConflictError(
                "Delivery code only valid during in_transit or delivered"
            )

    # Invalidate any existing active code of this type.
    await db.execute(
        update(ShipmentHandoffCode)
        .where(
            ShipmentHandoffCode.shipment_id == shipment_id,
            ShipmentHandoffCode.code_type == code_type,
            ShipmentHandoffCode.consumed_at.is_(None),
        )
        .values(consumed_at=datetime.now(timezone.utc))
    )

    raw_code = f"{secrets.randbelow(1_000_000):06d}"
    code_hash = sha256_hex(raw_code)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    db.add(
        ShipmentHandoffCode(
            shipment_id=shipment_id,
            code_type=code_type,
            code_hash=code_hash,
            expires_at=expires_at,
            generated_by=transporter_id,
        )
    )
    await db.commit()

    qr_payload = json.dumps(
        {
            "t": code_type.value,
            "s": str(shipment_id),
            "c": raw_code,
        }
    )
    return {
        "code": raw_code,
        "expires_at": expires_at.isoformat(),
        "qr_payload": qr_payload,
    }


async def _consume_handoff_code(
    db: AsyncSession,
    shipment_id: uuid.UUID,
    code_type: HandoffCodeType,
    raw_code: str,
    consumer_id: uuid.UUID,
) -> None:
    """Verify + atomically consume an active handoff code.

    Raises AuthError on missing/expired/invalid/over-attempts/used.
    Does NOT commit on the success path — caller commits so the consume
    and shipment transition are atomic. Wrong-code path DOES commit the
    attempts increment so the counter persists independently.
    """
    now = datetime.now(timezone.utc)

    code_row = (
        await db.execute(
            select(ShipmentHandoffCode).where(
                ShipmentHandoffCode.shipment_id == shipment_id,
                ShipmentHandoffCode.code_type == code_type,
                ShipmentHandoffCode.consumed_at.is_(None),
                ShipmentHandoffCode.expires_at > now,
            )
        )
    ).scalar_one_or_none()
    if code_row is None:
        raise AuthError(
            "No active handoff code — ask transporter to generate a new one"
        )
    if code_row.attempts >= 5:
        raise AuthError("Too many failed attempts — ask for a new code")

    if not secrets.compare_digest(sha256_hex(raw_code), code_row.code_hash):
        await db.execute(
            update(ShipmentHandoffCode)
            .where(ShipmentHandoffCode.id == code_row.id)
            .values(attempts=ShipmentHandoffCode.attempts + 1)
        )
        await db.commit()
        raise AuthError("Invalid code")

    consume = await db.execute(
        update(ShipmentHandoffCode)
        .where(
            ShipmentHandoffCode.id == code_row.id,
            ShipmentHandoffCode.consumed_at.is_(None),
        )
        .values(consumed_at=now, consumed_by=consumer_id)
        .returning(ShipmentHandoffCode.id)
    )
    if consume.scalar_one_or_none() is None:
        raise AuthError("Code already used")


# ---------------------------------------------------------------------------
# Pickup confirm (farmer) — picked_up + farmer payout
# ---------------------------------------------------------------------------

async def confirm_pickup(
    db: AsyncSession,
    farmer_id: uuid.UUID,
    shipment_id: uuid.UUID,
    code: str,
) -> Shipment:
    """Farmer scans/enters pickup code → shipment → picked_up + farmer payout."""
    shipment = (
        await db.execute(
            select(Shipment).where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None or shipment.farmer_id != farmer_id:
        raise NotFoundError("Shipment not found")
    if shipment.status != ShipmentStatus.TRANSPORTER_ASSIGNED:
        raise ConflictError("Shipment is not awaiting pickup")

    await _consume_handoff_code(
        db, shipment_id, HandoffCodeType.PICKUP, code, farmer_id
    )

    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(Shipment)
        .where(
            Shipment.id == shipment_id,
            Shipment.status == ShipmentStatus.TRANSPORTER_ASSIGNED,
        )
        .values(
            status=ShipmentStatus.PICKED_UP,
            pickup_confirmed_at=now,
            pickup_confirmed_by=farmer_id,
        )
        .returning(Shipment.id)
    )
    if result.scalar_one_or_none() is None:
        await db.rollback()
        raise ConflictError("Shipment status already changed — retry")

    # Farmer payout created at pickup confirmation.
    from backend.payments.service import create_farmer_payout

    await create_farmer_payout(db, shipment)

    db.add(
        ShipmentStatusHistory(
            shipment_id=shipment_id,
            from_status=ShipmentStatus.TRANSPORTER_ASSIGNED,
            to_status=ShipmentStatus.PICKED_UP,
            actor_id=farmer_id,
            note="Farmer confirmed pickup via handoff code",
        )
    )

    # Phase 9: notify buyer — goods are on the way.
    # `shipment.order` isn't loaded in this path; fetch order_number.
    order_number = (
        await db.execute(
            select(Order.order_number).where(Order.id == shipment.order_id)
        )
    ).scalar_one_or_none() or ""
    buyer_id_row = (
        await db.execute(
            select(Order.buyer_id).where(Order.id == shipment.order_id)
        )
    ).scalar_one_or_none()

    if buyer_id_row is not None:
        from backend.notifications.service import notify

        await notify(
            db,
            user_id=buyer_id_row,
            type="shipment.picked_up",
            title="Your order is on the way",
            body=f"Shipment for order {order_number} has been picked up by the transporter.",
            data={
                "shipment_id": str(shipment.id),
                "order_id": str(shipment.order_id),
            },
            also_email=True,
        )

    from backend.orders.service import derive_and_update_order_status

    await derive_and_update_order_status(db, shipment.order_id)

    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# Delivery confirm (buyer) — buyer_confirmed + transporter payout
# ---------------------------------------------------------------------------

async def confirm_delivery(
    db: AsyncSession,
    buyer_id: uuid.UUID,
    shipment_id: uuid.UUID,
    code: str,
) -> Shipment:
    """Buyer scans/enters delivery code → buyer_confirmed + transporter payout."""
    shipment = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.order))
            .where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None or shipment.order.buyer_id != buyer_id:
        raise NotFoundError("Shipment not found")
    if shipment.status not in (
        ShipmentStatus.IN_TRANSIT,
        ShipmentStatus.DELIVERED,
    ):
        raise ConflictError(
            "Shipment is not ready for delivery confirmation"
        )

    await _consume_handoff_code(
        db, shipment_id, HandoffCodeType.DELIVERY, code, buyer_id
    )

    # Capture pre-update status for the history row before the atomic UPDATE
    # (ORM doesn't auto-refresh after a core UPDATE).
    prior_status = shipment.status
    now = datetime.now(timezone.utc)

    result = await db.execute(
        update(Shipment)
        .where(
            Shipment.id == shipment_id,
            Shipment.status.in_(
                [ShipmentStatus.IN_TRANSIT, ShipmentStatus.DELIVERED]
            ),
        )
        .values(
            status=ShipmentStatus.BUYER_CONFIRMED,
            delivery_confirmed_at=now,
            delivery_confirmed_by=buyer_id,
        )
        .returning(Shipment.id)
    )
    if result.scalar_one_or_none() is None:
        await db.rollback()
        raise ConflictError("Shipment status already changed")

    from backend.payments.service import create_transporter_payout

    await create_transporter_payout(db, shipment)

    db.add(
        ShipmentStatusHistory(
            shipment_id=shipment_id,
            from_status=prior_status,
            to_status=ShipmentStatus.BUYER_CONFIRMED,
            actor_id=buyer_id,
            note="Buyer confirmed delivery via handoff code",
        )
    )

        # Phase 9: notify farmer + transporter that payouts are queued.
    from backend.notifications.service import notify

    await notify(
        db,
        user_id=shipment.farmer_id,
        type="payout.pending",
        title="Payout queued",
        body=(
            f"Buyer confirmed delivery for order "
            f"{shipment.order.order_number}. Your payout is in the next batch."
        ),
        data={"shipment_id": str(shipment.id)},
        also_email=True,
    )
    if shipment.transporter_id:
        await notify(
            db,
            user_id=shipment.transporter_id,
            type="payout.pending",
            title="Payout queued",
            body=(
                f"Delivery confirmed for order "
                f"{shipment.order.order_number}. Your payout is in the next batch."
            ),
            data={"shipment_id": str(shipment.id)},
            also_email=True,
        )

    from backend.orders.service import derive_and_update_order_status

    await derive_and_update_order_status(db, shipment.order_id)

    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# Dispute (buyer, delivered state, 24h window)
# ---------------------------------------------------------------------------

async def open_dispute(
    db: AsyncSession,
    buyer_id: uuid.UUID,
    shipment_id: uuid.UUID,
    reason: str,
) -> Shipment:
    """Buyer disputes a delivered shipment within the 24h auto-confirm window.

    Cancels pending payouts for the shipment so escrow pauses until
    admin resolution (V2).
    """
    shipment = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.order))
            .where(Shipment.id == shipment_id)
        )
    ).scalar_one_or_none()
    if shipment is None or shipment.order.buyer_id != buyer_id:
        raise NotFoundError("Shipment not found")
    if shipment.status != ShipmentStatus.DELIVERED:
        raise ConflictError("Only delivered shipments can be disputed")
    if shipment.delivered_at is None or shipment.delivered_at < (
        datetime.now(timezone.utc) - timedelta(hours=24)
    ):
        raise ConflictError("Dispute window has closed")

    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(Shipment)
        .where(
            Shipment.id == shipment_id,
            Shipment.status == ShipmentStatus.DELIVERED,
        )
        .values(
            status=ShipmentStatus.DISPUTED,
            dispute_opened_at=now,
            dispute_reason=reason,
        )
        .returning(Shipment.id)
    )
    if result.scalar_one_or_none() is None:
        await db.rollback()
        raise ConflictError("Shipment status already changed")

    from backend.payments.service import cancel_shipment_payouts

    await cancel_shipment_payouts(db, shipment_id)

    db.add(
        ShipmentStatusHistory(
            shipment_id=shipment_id,
            from_status=ShipmentStatus.DELIVERED,
            to_status=ShipmentStatus.DISPUTED,
            actor_id=buyer_id,
            note=f"Dispute opened: {reason}",
        )
    )

        # Phase 9: notify farmer that a dispute was opened.
    from backend.notifications.service import notify

    await notify(
        db,
        user_id=shipment.farmer_id,
        type="dispute.opened",
        title="A dispute has been opened",
        body=(
            f"Buyer opened a dispute for order "
            f"{shipment.order.order_number}. Reason: {reason}"
        ),
        data={
            "shipment_id": str(shipment.id),
            "order_id": str(shipment.order_id),
        },
        also_email=True,
    )

    from backend.orders.service import derive_and_update_order_status

    await derive_and_update_order_status(db, shipment.order_id)

    await db.commit()
    await db.refresh(shipment)
    return shipment


# ---------------------------------------------------------------------------
# Auto-confirm 24h cron — delivered → buyer_confirmed + transporter payout
# ---------------------------------------------------------------------------

async def auto_confirm_delivered_shipments(db: AsyncSession) -> int:
    """Auto-confirm delivered shipments older than 24h.

    Called by the `run_auto_confirm.py` cron. Returns count processed.
    `delivery_confirmed_by` stays NULL — signals "system auto-confirm".
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    stuck = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.order))
            .where(
                Shipment.status == ShipmentStatus.DELIVERED,
                Shipment.delivered_at.is_not(None),
                Shipment.delivered_at < cutoff,
            )
        )
    ).scalars().all()

    count = 0
    for shipment in stuck:
        result = await db.execute(
            update(Shipment)
            .where(
                Shipment.id == shipment.id,
                Shipment.status == ShipmentStatus.DELIVERED,
            )
            .values(
                status=ShipmentStatus.BUYER_CONFIRMED,
                delivery_confirmed_at=datetime.now(timezone.utc),
            )
            .returning(Shipment.id)
        )
        if result.scalar_one_or_none() is None:
            continue

        from backend.payments.service import create_transporter_payout

        await create_transporter_payout(db, shipment)

        db.add(
            ShipmentStatusHistory(
                shipment_id=shipment.id,
                from_status=ShipmentStatus.DELIVERED,
                to_status=ShipmentStatus.BUYER_CONFIRMED,
                actor_id=None,
                note="Auto-confirmed after 24h",
            )
        )

        from backend.orders.service import derive_and_update_order_status

        await derive_and_update_order_status(db, shipment.order_id)
        count += 1

    await db.commit()
    return count