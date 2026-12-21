"""
Listings service — CRUD + search.

Search is ILIKE-on-title in V1; `search_vector` stays NULL until the FTS
trigger migration lands. Distance is computed in SQL via Haversine over
the joined Farm, and only when BOTH lat + lng are supplied.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import DeliveryMethod, ListingStatus
from backend.core.exceptions import NotFoundError, ValidationError
from backend.farmers.models import Farm
from backend.listings.models import Listing, ListingImage
from backend.listings.schemas import (
    ListingCreate,
    ListingImageCreate,
    ListingUpdate,
)
from backend.shared.models import Crop


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

async def create_listing(
    db: AsyncSession, farmer_id: uuid.UUID, payload: ListingCreate
) -> Listing:
    """Create a draft listing. Re-fetches with images eager-loaded."""
    # 1. Farm ownership + active
    farm = (
        await db.execute(
            select(Farm).where(
                Farm.id == payload.farm_id,
                Farm.owner_id == farmer_id,
                Farm.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if farm is None:
        raise NotFoundError("Farm not found")

    # 2. Crop exists + active
    crop = (
        await db.execute(
            select(Crop).where(
                Crop.id == payload.crop_id,
                Crop.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if crop is None:
        raise ValidationError("Invalid crop")

    # 3. Proactive min ≤ available check (status=draft so DB CHECK would
    #    pass anyway, but a clear error up front is friendlier).
    if payload.quantity_available < payload.min_order_quantity:
        raise ValidationError(
            "quantity_available must be >= min_order_quantity"
        )

    listing = Listing(
        farmer_id=farmer_id,
        farm_id=payload.farm_id,
        crop_id=payload.crop_id,
        region_id=farm.region_id,  # derived — never from client
        title=payload.title,
        description=payload.description,
        variety=payload.variety,
        quality_grade=payload.quality_grade,
        is_organic=payload.is_organic,
        unit=payload.unit,
        unit_weight_kg=payload.unit_weight_kg,
        price_per_unit_pesewas=payload.price_per_unit_pesewas,
        price_negotiable=payload.price_negotiable,
        quantity_available=payload.quantity_available,
        min_order_quantity=payload.min_order_quantity,
        harvest_date=payload.harvest_date,
        available_from=payload.available_from,
        available_until=payload.available_until,
        delivery_options=payload.delivery_options,
        max_delivery_distance_km=payload.max_delivery_distance_km,
    )
    db.add(listing)
    await db.commit()

    # Re-fetch with images eager-loaded so ListingDetailResponse can serialize.
    fresh = await get_listing(db, listing.id)
    assert fresh is not None  # just created; impossible to be gone
    return fresh


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------

async def get_listing(
    db: AsyncSession, listing_id: uuid.UUID
) -> Listing | None:
    """Fetch one listing with images eager-loaded. None if missing."""
    result = await db.execute(
        select(Listing)
        .options(selectinload(Listing.images))
        .where(Listing.id == listing_id)
    )
    return result.scalar_one_or_none()


async def get_listing_detail(
    db: AsyncSession, listing_id: uuid.UUID
) -> tuple[Listing, Farm | None] | None:
    """Return (listing_with_images, farm_or_None). None if listing missing."""
    listing = await get_listing(db, listing_id)
    if listing is None:
        return None

    farm = (
        await db.execute(select(Farm).where(Farm.id == listing.farm_id))
    ).scalar_one_or_none()
    return listing, farm


async def _get_owned_listing(
    db: AsyncSession, listing_id: uuid.UUID, farmer_id: uuid.UUID
) -> Listing:
    """Fetch a listing scoped to its owner, with images loaded."""
    result = await db.execute(
        select(Listing)
        .options(selectinload(Listing.images))
        .where(
            Listing.id == listing_id,
            Listing.farmer_id == farmer_id,
        )
    )
    listing = result.scalar_one_or_none()
    if listing is None:
        raise NotFoundError("Listing not found")
    return listing


# ---------------------------------------------------------------------------
# Update / Delete
# ---------------------------------------------------------------------------

async def update_listing(
    db: AsyncSession,
    farmer_id: uuid.UUID,
    listing_id: uuid.UUID,
    payload: ListingUpdate,
) -> Listing:
    listing = await _get_owned_listing(db, listing_id, farmer_id)
    data = payload.model_dump(exclude_unset=True)

    for k, v in data.items():
        setattr(listing, k, v)

    # Proactive check for the DB CHECK constraint. If we're now active and
    # min > available, reject before hitting the DB — clearer error.
    if listing.status == ListingStatus.ACTIVE:
        if listing.quantity_available < listing.min_order_quantity:
            await db.rollback()
            raise ValidationError(
                "quantity_available < min_order_quantity — cannot activate"
            )

    await db.commit()
    await db.refresh(listing)
    return listing


async def delete_listing(
    db: AsyncSession, farmer_id: uuid.UUID, listing_id: uuid.UUID
) -> None:
    """Soft delete — shipments FK listings with RESTRICT."""
    listing = await _get_owned_listing(db, listing_id, farmer_id)
    listing.status = ListingStatus.REMOVED
    await db.commit()


async def increment_view_count(
    db: AsyncSession, listing_id: uuid.UUID
) -> int | None:
    """Atomic bump. Returns the new view_count (or None if row is gone)."""
    result = await db.execute(
        update(Listing)
        .where(Listing.id == listing_id)
        .values(view_count=Listing.view_count + 1)
        .returning(Listing.view_count)
    )
    new_count = result.scalar_one_or_none()
    await db.commit()
    return new_count


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

async def add_image(
    db: AsyncSession,
    farmer_id: uuid.UUID,
    listing_id: uuid.UUID,
    payload: ListingImageCreate,
) -> ListingImage:
    await _get_owned_listing(db, listing_id, farmer_id)  # ownership gate

    next_pos = (
        await db.execute(
            select(func.coalesce(func.max(ListingImage.position) + 1, 0)).where(
                ListingImage.listing_id == listing_id
            )
        )
    ).scalar_one()

    img = ListingImage(
        listing_id=listing_id,
        storage_key=payload.storage_key,
        position=next_pos,
    )
    db.add(img)
    await db.commit()
    await db.refresh(img)
    return img


async def delete_image(
    db: AsyncSession,
    farmer_id: uuid.UUID,
    listing_id: uuid.UUID,
    image_id: uuid.UUID,
) -> None:
    await _get_owned_listing(db, listing_id, farmer_id)  # ownership gate

    img = (
        await db.execute(
            select(ListingImage).where(
                ListingImage.id == image_id,
                ListingImage.listing_id == listing_id,
            )
        )
    ).scalar_one_or_none()
    if img is None:
        raise NotFoundError("Image not found")

    await db.delete(img)
    await db.commit()


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

async def search_listings(
    db: AsyncSession,
    *,
    q: str | None = None,
    crop_id: int | None = None,
    region_id: int | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    delivery_method: DeliveryMethod | None = None,
    is_organic: bool | None = None,
    lat: float | None = None,
    lng: float | None = None,
    max_distance_km: float | None = None,
    sort: str = "newest",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[tuple[Listing, float | None]], int]:
    """Browse active listings with optional filters + Haversine distance.

    Returns ([(Listing, distance_km_or_None), ...], total_count).
    """
    conditions = [Listing.status == ListingStatus.ACTIVE]

    if crop_id is not None:
        conditions.append(Listing.crop_id == crop_id)
    if region_id is not None:
        conditions.append(Listing.region_id == region_id)
    if min_price is not None:
        conditions.append(Listing.price_per_unit_pesewas >= min_price)
    if max_price is not None:
        conditions.append(Listing.price_per_unit_pesewas <= max_price)
    if is_organic is not None:
        conditions.append(Listing.is_organic.is_(is_organic))
    if delivery_method is not None:
        # ARRAY containment: method = ANY(delivery_options)
        conditions.append(Listing.delivery_options.any(delivery_method))
    if q:
        # V1: ILIKE on title. `%` / `_` in q act as wildcards — accepted
        # limitation. Escape in V2 alongside the FTS migration.
        conditions.append(Listing.title.ilike(f"%{q}%"))

    today = date.today()
    conditions.append(
        or_(Listing.available_from.is_(None), Listing.available_from <= today)
    )
    conditions.append(
        or_(Listing.available_until.is_(None), Listing.available_until >= today)
    )

    has_coords = lat is not None and lng is not None
    distance_expr = None

    if has_coords:
        distance_expr = (
            func.acos(
                func.cos(func.radians(lat))
                * func.cos(func.radians(Farm.lat))
                * func.cos(
                    func.radians(Farm.lng) - func.radians(lng)
                )
                + func.sin(func.radians(lat))
                * func.sin(func.radians(Farm.lat))
            )
            * 6371
        )

        # Farms without coords can't produce a distance — exclude them.
        conditions.append(Farm.lat.is_not(None))
        conditions.append(Farm.lng.is_not(None))

        if max_distance_km is not None:
            conditions.append(distance_expr <= max_distance_km)

        # Respect the listing's own delivery radius when set.
        conditions.append(
            or_(
                Listing.max_delivery_distance_km.is_(None),
                distance_expr <= Listing.max_delivery_distance_km,
            )
        )

        stmt = (
            select(Listing, distance_expr.label("distance_km"))
            .join(Farm, Listing.farm_id == Farm.id)
            .where(and_(*conditions))
        )
    else:
        stmt = select(Listing).where(and_(*conditions))

    # Total count BEFORE pagination
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    # Sorting
    if sort == "price_asc":
        stmt = stmt.order_by(Listing.price_per_unit_pesewas.asc())
    elif sort == "price_desc":
        stmt = stmt.order_by(Listing.price_per_unit_pesewas.desc())
    elif sort == "distance" and has_coords and distance_expr is not None:
        stmt = stmt.order_by(distance_expr.asc())
    else:
        stmt = stmt.order_by(Listing.created_at.desc())

    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    rows = (await db.execute(stmt)).all()

    if has_coords:
        results = [
            (row[0], float(row[1]) if row[1] is not None else None)
            for row in rows
        ]
    else:
        results = [(row[0], None) for row in rows]

    return results, total