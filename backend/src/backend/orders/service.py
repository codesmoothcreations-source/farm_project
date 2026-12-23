"""
Orders service — checkout, reads, cancel, and status derivation.

Checkout is a single transaction: order + N shipments + N shipment items +
N stock decrements + status history. Any failure rolls back everything.

Phase 6:
    - `paid_at` gate (NULL → unpaid, set by charge.success webhook)
    - `cancel_order` rolls back stock for unpaid orders (buyer-only)
    - `_derive_status`: BUYER_CONFIRMED → order DELIVERED, COMPLETED → order COMPLETED
    - `completed_at` set on COMPLETED transition (all payouts paid), not DELIVERED
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.buyers.models import BuyerProfile
from backend.core.enums import (
    DeliveryMethod,
    ListingStatus,
    OrderStatus,
    ShipmentStatus,
)
from backend.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from backend.farmers.models import Farm
from backend.listings.models import Listing
from backend.orders.models import Order, OrderStatusHistory
from backend.orders.schemas import CheckoutRequest
from backend.shared.models import Crop, User
from backend.shipments.models import Shipment, ShipmentItem


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _haversine_km(
    lat1, lng1, lat2, lng2
) -> float | None:
    """Great-circle distance in km. None if any coordinate is missing."""
    if None in (lat1, lng1, lat2, lng2):
        return None
    lat1, lng1, lat2, lng2 = map(
        float, (lat1, lng1, lat2, lng2)
    )
    R = 6371.0
    lat1, lng1, lat2, lng2 = map(math.radians, (lat1, lng1, lat2, lng2))
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    )
    return 2 * R * math.asin(math.sqrt(a))


def _derive_status(shipments: list[Shipment]) -> OrderStatus:
    """Derive order status from its shipments.

    Priority (highest first):
        DISPUTED > all CANCELLED > all COMPLETED > any BUYER_CONFIRMED/COMPLETED
        > any IN_TRANSIT/DELIVERED > any TRANSPORTER_ASSIGNED/PICKED_UP > PENDING

    Phase 6 note: `DELIVERED` at shipment level means transporter self-reported
    arrival, NOT buyer receipt. So order stays IN_TRANSIT until a shipment
    reaches BUYER_CONFIRMED (buyer scan or 24h auto-confirm).
    """
    if not shipments:
        return OrderStatus.PENDING
    statuses = [s.status for s in shipments]

    if ShipmentStatus.DISPUTED in statuses:
        return OrderStatus.DISPUTED
    if all(s == ShipmentStatus.CANCELLED for s in statuses):
        return OrderStatus.CANCELLED
    if all(s == ShipmentStatus.COMPLETED for s in statuses):
        return OrderStatus.COMPLETED
    if any(
        s in (ShipmentStatus.BUYER_CONFIRMED, ShipmentStatus.COMPLETED)
        for s in statuses
    ):
        return OrderStatus.DELIVERED
    if any(
        s in (ShipmentStatus.IN_TRANSIT, ShipmentStatus.DELIVERED)
        for s in statuses
    ):
        return OrderStatus.IN_TRANSIT
    if any(
        s in (ShipmentStatus.TRANSPORTER_ASSIGNED, ShipmentStatus.PICKED_UP)
        for s in statuses
    ):
        return OrderStatus.ACCEPTED
    return OrderStatus.PENDING


# ---------------------------------------------------------------------------
# Checkout
# ---------------------------------------------------------------------------

async def checkout(
    db: AsyncSession, buyer_id: uuid.UUID, payload: CheckoutRequest
) -> Order:
    # 1. Load buyer (region drives same-region delivery fee).
    buyer = (
        await db.execute(select(User).where(User.id == buyer_id))
    ).scalar_one_or_none()
    if buyer is None:
        raise NotFoundError("User not found")

    # 2. Load all active listings referenced by the cart.
    listing_ids = [item.listing_id for item in payload.items]
    unique_listing_ids = set(listing_ids)
    listings_map = {
        l.id: l
        for l in (
            await db.execute(
                select(Listing).where(
                    Listing.id.in_(unique_listing_ids),
                    Listing.status == ListingStatus.ACTIVE,
                )
            )
        ).scalars()
    }
    if len(listings_map) != len(unique_listing_ids):
        missing = [
            str(i) for i in unique_listing_ids if i not in listings_map
        ]
        raise NotFoundError(
            f"Listings not found or inactive: {', '.join(missing)}"
        )

    # 3. Validate each cart line before any write.
    for item in payload.items:
        listing = listings_map[item.listing_id]
        if listing.min_order_quantity > item.quantity:
            raise ValidationError(
                f"'{listing.title}': minimum order is "
                f"{listing.min_order_quantity} {listing.unit.value}"
            )
        if DeliveryMethod.TRANSPORTER not in listing.delivery_options:
            raise ValidationError(
                f"'{listing.title}' does not support delivery by transporter"
            )
        if item.quantity > listing.quantity_available:
            raise ValidationError(
                f"'{listing.title}': only {listing.quantity_available} "
                f"{listing.unit.value} available"
            )

    # 4. Group cart lines by farmer — one shipment per farmer.
    groups: dict[uuid.UUID, list[tuple]] = {}
    for item in payload.items:
        listing = listings_map[item.listing_id]
        groups.setdefault(listing.farmer_id, []).append((item, listing))

    # 5. Load farms referenced by the listings.
    farm_ids = {l.farm_id for l in listings_map.values()}
    farms_map = {
        f.id: f
        for f in (
            await db.execute(select(Farm).where(Farm.id.in_(farm_ids)))
        ).scalars()
    }

    # 6. Load crops for snapshot names.
    crop_ids = {l.crop_id for l in listings_map.values()}
    crops_map = {
        c.id: c
        for c in (
            await db.execute(select(Crop).where(Crop.id.in_(crop_ids)))
        ).scalars()
    }

    # 7. Resolve dropoff: request overrides buyer profile.
    buyer_profile = (
        await db.execute(
            select(BuyerProfile).where(BuyerProfile.user_id == buyer_id)
        )
    ).scalar_one_or_none()

    dropoff_lat = (
        payload.delivery_lat
        if payload.delivery_lat is not None
        else (buyer_profile.lat if buyer_profile else None)
    )
    dropoff_lng = (
        payload.delivery_lng
        if payload.delivery_lng is not None
        else (buyer_profile.lng if buyer_profile else None)
    )
    dropoff_address = payload.delivery_address or (
        buyer_profile.delivery_address if buyer_profile else None
    )

    if dropoff_lat is None or dropoff_lng is None:
        raise ValidationError(
            "Delivery location is required — set your address or provide lat/lng"
        )

    # 8. Create the order (totals filled after shipment roll-up).
    #    paid_at deliberately left NULL — set by charge.success webhook
    #    once the buyer pays.
    order = Order(
        buyer_id=buyer_id,
        subtotal_pesewas=0,
        delivery_fee_pesewas=0,
        platform_fee_pesewas=0,
        total_pesewas=0,
        delivery_address=dropoff_address,
        delivery_lat=dropoff_lat,
        delivery_lng=dropoff_lng,
        requested_delivery_date=payload.requested_delivery_date,
        buyer_note=payload.buyer_note,
        status=OrderStatus.PENDING,
    )
    db.add(order)
    await db.flush()  # get order.id without committing

    # 9. Create one shipment per farmer, with snapshotted items.
    for farmer_id, group in groups.items():
        farm = farms_map[group[0][1].farm_id]

        subtotal = sum(
            int(item.quantity * listing.price_per_unit_pesewas)
            for item, listing in group
        )
        # Fallback: treat 1 unit ≈ 1 kg when the listing doesn't declare a
        # unit weight. Approximation for V1 gig filtering by capacity.
        weight_kg = sum(
            item.quantity
            * (
                float(listing.unit_weight_kg)
                if listing.unit_weight_kg is not None
                else 1.0
            )
            for item, listing in group
        )

        same_region = (
            buyer.region_id is not None
            and farm.region_id == buyer.region_id
        )
        delivery_fee = 1500 if same_region else 3000  # GHS 15 / GHS 30
        platform_fee = int((subtotal + delivery_fee) * 0.05)

        distance_km = _haversine_km(
            farm.lat, farm.lng, dropoff_lat, dropoff_lng
        )

        pickup_address_text = (
            f"{farm.name}, {farm.town or farm.district or ''}".strip(", ")
            or None
        )

        shipment = Shipment(
            order_id=order.id,
            farmer_id=farmer_id,
            transporter_id=None,
            subtotal_pesewas=subtotal,
            delivery_fee_pesewas=delivery_fee,
            platform_fee_pesewas=platform_fee,
            delivery_method=DeliveryMethod.TRANSPORTER,
            pickup_lat=farm.lat,
            pickup_lng=farm.lng,
            pickup_address_text=pickup_address_text,
            dropoff_lat=dropoff_lat,
            dropoff_lng=dropoff_lng,
            dropoff_address_text=dropoff_address,
            distance_km=distance_km,
            weight_kg=weight_kg,
            status=ShipmentStatus.AWAITING_TRANSPORTER,
        )
        db.add(shipment)
        await db.flush()  # get shipment.id

        for item, listing in group:
            crop = crops_map[listing.crop_id]
            db.add(
                ShipmentItem(
                    shipment_id=shipment.id,
                    listing_id=listing.id,
                    crop_name=crop.name,
                    listing_title=listing.title,
                    unit=listing.unit,
                    quantity=item.quantity,
                    unit_price_pesewas=listing.price_per_unit_pesewas,
                    line_total_pesewas=int(
                        item.quantity * listing.price_per_unit_pesewas
                    ),
                )
            )

        order.subtotal_pesewas += subtotal
        order.delivery_fee_pesewas += delivery_fee
        order.platform_fee_pesewas += platform_fee

    # 10. Atomic stock decrement — after validation, before commit.
    for item in payload.items:
        result = await db.execute(
            update(Listing)
            .where(
                Listing.id == item.listing_id,
                Listing.quantity_available >= item.quantity,
            )
            .values(
                quantity_available=Listing.quantity_available - item.quantity
            )
        )
        if result.rowcount == 0:
            await db.rollback()
            raise ConflictError(
                f"'{listings_map[item.listing_id].title}': insufficient stock"
            )

    # 11. Recompute order total so the CHECK constraint holds.
    order.total_pesewas = (
        order.subtotal_pesewas
        + order.delivery_fee_pesewas
        + order.platform_fee_pesewas
    )

    # 12. Initial status history.
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=None,
            to_status=OrderStatus.PENDING,
            actor_id=buyer_id,
            note="Order created at checkout",
        )
    )

    # 13. Single commit for everything.
    await db.commit()

    # 14. Return with shipments + items loaded for the response.
    return await get_order(db, order.id, buyer_id)


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

async def get_order(
    db: AsyncSession, order_id: uuid.UUID, requester_id: uuid.UUID
) -> Order:
    order = (
        await db.execute(
            select(Order)
            .options(
                selectinload(Order.shipments).selectinload(Shipment.items)
            )
            .where(Order.id == order_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found")

    # Non-participants get 404, not 403 — never leak existence.
    is_participant = (
        order.buyer_id == requester_id
        or any(s.farmer_id == requester_id for s in order.shipments)
        or any(
            s.transporter_id == requester_id
            for s in order.shipments
            if s.transporter_id is not None
        )
    )
    if not is_participant:
        raise NotFoundError("Order not found")
    return order


async def list_buyer_orders(
    db: AsyncSession, buyer_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[Order], int]:
    base = select(Order.id).where(Order.buyer_id == buyer_id)
    total = (
        await db.execute(
            select(func.count()).select_from(base.subquery())
        )
    ).scalar_one()

    stmt = (
        select(Order)
        .where(Order.buyer_id == buyer_id)
        .order_by(Order.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows), total


# ---------------------------------------------------------------------------
# Status derivation (called by shipments service)
# ---------------------------------------------------------------------------

async def derive_and_update_order_status(
    db: AsyncSession, order_id: uuid.UUID
) -> OrderStatus:
    order = (
        await db.execute(
            select(Order)
            .options(selectinload(Order.shipments))
            .where(Order.id == order_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found")

    new_status = _derive_status(list(order.shipments))
    if order.status != new_status:
        prev = order.status
        order.status = new_status
        now = datetime.now(timezone.utc)

        # ACCEPTED: first timestamp we ever set — transporter took a gig.
        if new_status == OrderStatus.ACCEPTED and order.accepted_at is None:
            order.accepted_at = now

        # Phase 6: completed_at is set on COMPLETED (all payouts paid),
        # NOT on DELIVERED (buyer confirmed receipt). DELIVERED means
        # goods are in the buyer's hands; COMPLETED means money has
        # actually left the platform to farmer + transporter.
        if new_status == OrderStatus.COMPLETED and order.completed_at is None:
            order.completed_at = now

        db.add(
            OrderStatusHistory(
                order_id=order.id,
                from_status=prev,
                to_status=new_status,
                actor_id=None,  # system-derived transition
                note="Status derived from shipment transitions",
            )
        )
    await db.flush()  # caller commits
    return new_status


# ---------------------------------------------------------------------------
# Cancel (unpaid orders — buyer-only)
# ---------------------------------------------------------------------------

async def cancel_order(
    db: AsyncSession, buyer_id: uuid.UUID, order_id: uuid.UUID
) -> Order:
    """Cancel an unpaid order — rolls back stock. Buyer-only.

    Payment gate: `paid_at IS NOT NULL` → cannot cancel (buyer must open a
    dispute instead). Race-safe vs. charge.success webhook via atomic
    `UPDATE ... WHERE paid_at IS NULL`.
    """
    order = (
        await db.execute(
            select(Order)
            .options(
                selectinload(Order.shipments).selectinload(Shipment.items)
            )
            .where(Order.id == order_id, Order.buyer_id == buyer_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found")
    if order.paid_at is not None:
        raise ConflictError(
            "Cannot cancel a paid order — open a dispute instead"
        )
    if order.status == OrderStatus.CANCELLED:
        raise ConflictError("Order already cancelled")

    # Atomic flip — protects against race with charge.success webhook.
    # If the webhook set paid_at in the meantime, this UPDATE updates 0
    # rows and we raise a clean ConflictError.
    flip = await db.execute(
        update(Order)
        .where(
            Order.id == order_id,
            Order.paid_at.is_(None),
            Order.status != OrderStatus.CANCELLED,
        )
        .values(
            status=OrderStatus.CANCELLED,
            cancelled_reason="Cancelled by buyer before payment",
        )
        .returning(Order.id)
    )
    if flip.scalar_one_or_none() is None:
        raise ConflictError("Order state changed — cannot cancel")

    # Roll back stock atomically — add back what this order took.
    for shipment in order.shipments:
        for item in shipment.items:
            await db.execute(
                update(Listing)
                .where(Listing.id == item.listing_id)
                .values(
                    quantity_available=Listing.quantity_available + item.quantity
                )
            )

    # Cancel shipments (ORM-tracked; flushed on commit).
    for shipment in order.shipments:
        shipment.status = ShipmentStatus.CANCELLED
        shipment.cancelled_reason = "Order cancelled before payment"

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=OrderStatus.PENDING,
            to_status=OrderStatus.CANCELLED,
            actor_id=buyer_id,
            note="Buyer cancelled unpaid order — stock rolled back",
        )
    )

    await db.commit()
    return await get_order(db, order_id, buyer_id)