import asyncio
from sqlalchemy import select
from backend.core.database import AsyncSessionLocal
from backend.shared.models import Region

GHANA_REGIONS = [
    ("Greater Accra", "greater-accra"),
    ("Ashanti", "ashanti"),
    ("Eastern", "eastern"),
    ("Western", "western"),
    ("Western North", "western-north"),
    ("Central", "central"),
    ("Volta", "volta"),
    ("Oti", "oti"),
    ("Bono", "bono"),
    ("Bono East", "bono-east"),
    ("Ahafo", "ahafo"),
    ("Northern", "northern"),
    ("Savannah", "savannah"),
    ("North East", "north-east"),
    ("Upper East", "upper-east"),
    ("Upper West", "upper-west"),
]


async def seed() -> None:
    async with AsyncSessionLocal() as db:
        inserted = 0
        for name, slug in GHANA_REGIONS:
            existing = await db.execute(select(Region).where(Region.slug == slug))
            if existing.scalar_one_or_none() is None:
                db.add(Region(name=name, slug=slug))
                inserted += 1
        await db.commit()
        print(f"Seeded {inserted} regions (skipped {len(GHANA_REGIONS) - inserted} existing)")


if __name__ == "__main__":
    asyncio.run(seed())