"""Auto-confirm delivered shipments older than 24h. Run every 30 min."""

from __future__ import annotations

import asyncio
import logging

from backend.core.database import AsyncSessionLocal
from backend.shipments import service as shipments_service


async def run() -> None:
    async with AsyncSessionLocal() as db:
        count = await shipments_service.auto_confirm_delivered_shipments(db)
        logging.info("Auto-confirmed %d shipments", count)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())