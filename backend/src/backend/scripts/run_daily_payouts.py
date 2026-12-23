"""Daily payout batch — 6 PM Ghana time (18:00 UTC)."""

from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import datetime, timezone

from sqlalchemy import select

from backend.core.database import AsyncSessionLocal
from backend.core.enums import PhoneType, PayoutStatus
from backend.payments.models import Payout
from backend.shared.models import User
from backend.shared.services import paystack_service
from backend.users.models import UserPhone


logger = logging.getLogger(__name__)


async def process_batch() -> None:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(Payout).where(Payout.status == PayoutStatus.PENDING)
            )
        ).scalars().all()

        if not rows:
            logger.info("No pending payouts")
            return

        groups: dict[tuple, list[Payout]] = {}
        for p in rows:
            groups.setdefault((p.payee_id, p.payee_type), []).append(p)

        for (payee_id, payee_type), payout_list in groups.items():
            try:
                await _process_payee_group(db, payee_id, payee_type, payout_list)
            except Exception as exc:
                logger.exception(
                    "Payout failed for %s (%s): %s",
                    payee_id, payee_type, exc,
                )
                await db.rollback()
                continue

        await db.commit()


async def _process_payee_group(db, payee_id, payee_type, payouts) -> None:
    total_amount = sum(p.amount_pesewas for p in payouts)

    phone = (
        await db.execute(
            select(UserPhone).where(
                UserPhone.user_id == payee_id,
                UserPhone.phone_type == PhoneType.MOMO_PAYOUT,
            )
        )
    ).scalar_one_or_none()
    if phone is None:
        logger.warning("No momo phone for payee %s — payouts stay pending", payee_id)
        return
    if phone.network is None:
        logger.warning("Momo phone missing network for payee %s", payee_id)
        return

    if phone.recipient_code is None:
        user = (
            await db.execute(select(User).where(User.id == payee_id))
        ).scalar_one()
        bank_code = paystack_service.MOMO_BANK_CODES.get(phone.network)
        if bank_code is None:
            logger.warning("Unknown momo network %s — skipping", phone.network)
            return
        rec = await paystack_service.create_transfer_recipient(
            name=user.full_name,
            account_number=phone.phone,
            bank_code=bank_code,
        )
        phone.recipient_code = rec["recipient_code"]
        await db.flush()

    reference = (
        f"PO-{datetime.now(timezone.utc).strftime('%Y%m%d')}-"
        f"{secrets.token_hex(6)}"
    )

    transfer_result = await paystack_service.initiate_transfer(
        amount_pesewas=total_amount,
        recipient_code=phone.recipient_code,
        reason=f"FarmConnect payout — {len(payouts)} shipments",
        reference=reference,
    )

    for p in payouts:
        p.status = PayoutStatus.PROCESSING
        p.provider_reference = reference
        p.provider_payload = transfer_result

    logger.info(
        "Transfer %s for payee %s — %d payouts, %d pesewas",
        reference, payee_id, len(payouts), total_amount,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(process_batch())