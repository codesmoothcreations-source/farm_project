"""Daily payout batch — 6 PM Ghana time (18:00 UTC).

Phase 7 addition: after all payouts are marked PROCESSING + committed,
create one PayoutStatement per payee per day, then generate PDF + email
in background tasks.
"""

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

        # Track which groups actually created a transfer (some may skip
        # due to missing momo phone, unknown network, etc.).
        successful_groups: list[tuple] = []

        for (payee_id, payee_type), payout_list in groups.items():
            try:
                ok = await _process_payee_group(
                    db, payee_id, payee_type, payout_list
                )
                if ok:
                    successful_groups.append((payee_id, payee_type, payout_list))
            except Exception as exc:
                logger.exception(
                    "Payout failed for %s (%s): %s",
                    payee_id, payee_type, exc,
                )
                await db.rollback()
                continue

        await db.commit()

        # Phase 7: create statements after payouts are committed.
        if successful_groups:
            await _create_statements(db, successful_groups)


async def _create_statements(db, successful_groups: list[tuple]) -> None:
    """One statement per payee per day. Then schedule PDF + email."""
    from backend.reports.service import create_statement_for_payouts

    today = datetime.now(timezone.utc).date()
    statement_ids = []

    for payee_id, payee_type, payout_list in successful_groups:
        try:
            stmt = await create_statement_for_payouts(
                db, payee_id, payee_type, today, payout_list
            )
            statement_ids.append(stmt.id)
        except Exception:
            logger.exception(
                "Statement creation failed for %s/%s", payee_id, payee_type
            )

    await db.commit()

    # Background: PDF + email per statement.
    for sid in statement_ids:
        asyncio.create_task(_generate_and_email_statement(sid))


async def _generate_and_email_statement(statement_id) -> None:
    """Background task — never raises."""
    from backend.core.database import AsyncSessionLocal
    from backend.reports import service as reports_service

    try:
        async with AsyncSessionLocal() as db:
            stmt = await reports_service.generate_statement_pdf(db, statement_id)
        if stmt.pdf_url:
            await reports_service.email_statement(stmt)
    except Exception:
        logger.exception("Statement generation failed for %s", statement_id)


async def _process_payee_group(db, payee_id, payee_type, payouts) -> bool:
    """Process one payee group. Returns True if a transfer was created."""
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
        return False
    if phone.network is None:
        logger.warning("Momo phone missing network for payee %s", payee_id)
        return False

    if phone.recipient_code is None:
        user = (
            await db.execute(select(User).where(User.id == payee_id))
        ).scalar_one()
        bank_code = paystack_service.MOMO_BANK_CODES.get(phone.network)
        if bank_code is None:
            logger.warning("Unknown momo network %s — skipping", phone.network)
            return False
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
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(process_batch())