"""
Idempotent seed for regions + crops.

Run once after the Alembic baseline migration:

    python -m scripts.seed_reference_data

Safe to run repeatedly — inserts use ON CONFLICT DO NOTHING on the UNIQUE
`slug` column, so re-running just skips rows that already exist.
"""

from __future__ import annotations

import asyncio

from sqlalchemy.dialects.postgresql import insert as pg_insert

from backend.core.database import AsyncSessionLocal
from backend.core.enums import CropCategory
from backend.shared.models import Crop, Region


REGIONS = [
    "Ahafo",
    "Ashanti",
    "Bono",
    "Bono East",
    "Central",
    "Eastern",
    "Greater Accra",
    "North East",
    "Northern",
    "Oti",
    "Savannah",
    "Upper East",
    "Upper West",
    "Volta",
    "Western",
    "Western North",
]

CROPS: list[tuple[str, CropCategory]] = [
    # cereal
    ("Maize", CropCategory.CEREAL),
    ("Rice", CropCategory.CEREAL),
    ("Millet", CropCategory.CEREAL),
    ("Sorghum", CropCategory.CEREAL),
    # legume
    ("Groundnut", CropCategory.LEGUME),
    ("Cowpea", CropCategory.LEGUME),
    ("Soybean", CropCategory.LEGUME),
    # tuber
    ("Cassava", CropCategory.TUBER),
    ("Yam", CropCategory.TUBER),
    ("Cocoyam", CropCategory.TUBER),
    ("Sweet Potato", CropCategory.TUBER),
    # vegetable
    ("Tomato", CropCategory.VEGETABLE),
    ("Onion", CropCategory.VEGETABLE),
    ("Pepper", CropCategory.VEGETABLE),
    ("Okra", CropCategory.VEGETABLE),
    ("Garden Eggs", CropCategory.VEGETABLE),
    # fruit
    ("Mango", CropCategory.FRUIT),
    ("Pineapple", CropCategory.FRUIT),
    ("Orange", CropCategory.FRUIT),
    ("Watermelon", CropCategory.FRUIT),
    ("Avocado", CropCategory.FRUIT),
    ("Banana", CropCategory.FRUIT),
    ("Plantain", CropCategory.FRUIT),
    # cash_crop
    ("Cocoa", CropCategory.CASH_CROP),
    ("Coffee", CropCategory.CASH_CROP),
    ("Oil Palm", CropCategory.CASH_CROP),
    ("Coconut", CropCategory.CASH_CROP),
    ("Cashew", CropCategory.CASH_CROP),
    # spice
    ("Ginger", CropCategory.SPICE),
    ("Turmeric", CropCategory.SPICE),
    ("Black Pepper", CropCategory.SPICE),
    ("Chili", CropCategory.SPICE),
]


def _region_slug(name: str) -> str:
    return name.lower().replace(" ", "-")


def _crop_slug(name: str) -> str:
    return name.lower().replace(" ", "_")


async def seed() -> None:
    async with AsyncSessionLocal() as db:
        # Regions — idempotent on slug
        region_rows = [
            {"name": n, "slug": _region_slug(n)} for n in REGIONS
        ]
        await db.execute(
            pg_insert(Region)
            .values(region_rows)
            .on_conflict_do_nothing(index_elements=["slug"])
        )

        # Crops — idempotent on slug
        crop_rows = [
            {
                "slug": _crop_slug(name),
                "name": name,
                "category": category,
                "is_active": True,
            }
            for name, category in CROPS
        ]
        await db.execute(
            pg_insert(Crop)
            .values(crop_rows)
            .on_conflict_do_nothing(index_elements=["slug"])
        )

        await db.commit()
        print(f"Seeded {len(region_rows)} regions, {len(crop_rows)} crops")


if __name__ == "__main__":
    asyncio.run(seed())