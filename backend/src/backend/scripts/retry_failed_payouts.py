"""Admin: reset FAILED payouts to PENDING so next batch retries."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import update

from backend.core.database import AsyncSessionLocal
from backend.core.enums import PayoutStatus
from backend.payments.models import Payout


async def retry_all_failed() -> None:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(Payout)
            .where(Payout.status == PayoutStatus.FAILED)
            .values(status=PayoutStatus.PENDING)
            .returning(Payout.id)
        )
        ids = [r[0] for r in result.all()]
        await db.commit()
        logging.info(
            "Reset %d failed payouts to pending — next batch retries", len(ids)
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(retry_all_failed())