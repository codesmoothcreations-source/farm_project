"""
Reports service — receipts, statements, admin aggregations.

Money math is integer pesewas. PDF generation is async-safe via
`asyncio.to_thread`. Document numbers come from Postgres sequences
(`receipt_number_seq`, `statement_number_seq`).
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.core.enums import (
    OrderStatus,
    PayeeType,
    PaymentStatus,
    PayoutStatus,
    ShipmentStatus,
    StatementStatus,
)
from backend.core.exceptions import NotFoundError
from backend.orders.models import Order
from backend.payments.models import Payment, Payout
from backend.reports.models import PayoutStatement, Receipt
from backend.shared.models import User
from backend.shared.services import pdf_service
from backend.shipments.models import Shipment
from backend.users.models import UserPhone


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Receipts
# ---------------------------------------------------------------------------

async def create_receipt_for_payment(
    db: AsyncSession, payment: Payment, order: Order
) -> Receipt:
    """Create a receipt for a successful payment. Idempotent by payment_id."""
    existing = (
        await db.execute(
            select(Receipt).where(Receipt.payment_id == payment.id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    # Snapshot line items from the order's shipments.
    shipments = (
        await db.execute(
            select(Shipment)
            .options(selectinload(Shipment.items))
            .where(Shipment.order_id == order.id)
        )
    ).scalars().all()

    line_items: list[dict[str, Any]] = []
    for shipment in shipments:
        for item in shipment.items:
            line_items.append(
                {
                    "listing_title": item.listing_title,
                    "crop_name": item.crop_name,
                    "quantity": float(item.quantity),
                    "unit": item.unit.value,
                    "unit_price_pesewas": item.unit_price_pesewas,
                    "line_total_pesewas": item.line_total_pesewas,
                    "shipment_id": str(shipment.id),
                }
            )

    buyer = (
        await db.execute(select(User).where(User.id == order.buyer_id))
    ).scalar_one()

    receipt = Receipt(
        order_id=order.id,
        payment_id=payment.id,
        issued_to_email=buyer.email,
        amount_pesewas=payment.amount_pesewas,
        currency=payment.currency,
        line_items=line_items,
        tax_breakdown={},  # V1: no tax logic yet
        pdf_url=None,
    )
    db.add(receipt)
    await db.flush()  # assigns receipt_number from sequence
    await db.refresh(receipt)
    return receipt


async def generate_receipt_pdf(
    db: AsyncSession, receipt_id: uuid.UUID, *, force: bool = False
) -> Receipt:
    """Generate + store the receipt PDF. Idempotent unless `force=True`."""
    receipt = (
        await db.execute(
            select(Receipt).where(Receipt.id == receipt_id)
        )
    ).scalar_one_or_none()
    if receipt is None:
        raise NotFoundError("Receipt not found")

    if receipt.pdf_url is not None and not force:
        return receipt

    order = (
        await db.execute(select(Order).where(Order.id == receipt.order_id))
    ).scalar_one()
    buyer = (
        await db.execute(select(User).where(User.id == order.buyer_id))
    ).scalar_one()
    payment = (
        await db.execute(
            select(Payment).where(Payment.id == receipt.payment_id)
        )
    ).scalar_one()

    context = {
        "receipt_number": receipt.receipt_number,
        "issued_at": receipt.issued_at.strftime("%Y-%m-%d %H:%M"),
        "buyer_name": buyer.full_name,
        "buyer_email": buyer.email,
        "order_number": order.order_number,
        "delivery_address": order.delivery_address or "",
        "items": receipt.line_items,
        "subtotal_pesewas": order.subtotal_pesewas,
        "delivery_fee_pesewas": order.delivery_fee_pesewas,
        "platform_fee_pesewas": order.platform_fee_pesewas,
        "total_pesewas": order.total_pesewas,
        "payment_reference": payment.reference,
        "payment_channel": payment.channel or "N/A",
        "payment_date": (
            payment.paid_at.strftime("%Y-%m-%d %H:%M")
            if payment.paid_at
            else "N/A"
        ),
    }

    html = pdf_service.render_template("receipt.html", context)
    pdf_bytes = await asyncio.to_thread(pdf_service.html_to_pdf, html)

    filename = f"{receipt.receipt_number}.pdf"
    _ = pdf_service.save_pdf(pdf_bytes, "receipts", filename)  # writes file
    receipt.pdf_url = f"/api/v1/receipts/{receipt.id}/download"
    await db.commit()
    await db.refresh(receipt)
    return receipt


async def regenerate_receipt_pdf(
    db: AsyncSession, receipt_id: uuid.UUID
) -> Receipt:
    """Admin utility — force regenerate even if pdf_url is set."""
    return await generate_receipt_pdf(db, receipt_id, force=True)


async def email_receipt(receipt: Receipt) -> None:
    """Send the receipt PDF to the buyer's snapshot email."""
    filename = f"{receipt.receipt_number}.pdf"
    try:
        path = pdf_service.get_pdf_path("receipts", filename)
        pdf_bytes = path.read_bytes()
    except NotFoundError:
        logger.warning(
            "Receipt PDF missing on disk for %s — skipping email",
            receipt.receipt_number,
        )
        return

    from backend.shared.services.email_service import send_email

    html = (
        f"<h2>Your FarmConnect receipt</h2>"
        f"<p>Receipt: <strong>{receipt.receipt_number}</strong></p>"
        f"<p>Amount: <strong>GHS {receipt.amount_pesewas / 100:.2f}</strong></p>"
        f"<p>Thank you for your order. The full receipt is attached.</p>"
    )
    await send_email(
        to=receipt.issued_to_email,
        subject=f"Your FarmConnect receipt {receipt.receipt_number}",
        html_body=html,
        attachments=[(filename, pdf_bytes, "application/pdf")],
    )


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

async def create_statement_for_payouts(
    db: AsyncSession,
    payee_id: uuid.UUID,
    payee_type: PayeeType,
    batch_date: date,
    payouts: list[Payout],
) -> PayoutStatement:
    """Create one statement per payee per batch day. Idempotent."""
    existing = (
        await db.execute(
            select(PayoutStatement).where(
                PayoutStatement.payee_id == payee_id,
                PayoutStatement.payee_type == payee_type,
                PayoutStatement.period_end == batch_date,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    line_items: list[dict[str, Any]] = []
    gross = 0
    for p in payouts:
        gross += p.amount_pesewas
        shipment = (
            await db.execute(
                select(Shipment)
                .options(selectinload(Shipment.order))
                .where(Shipment.id == p.shipment_id)
            )
        ).scalar_one()
        line_items.append(
            {
                "shipment_id": str(p.shipment_id),
                "order_number": shipment.order.order_number,
                "date": p.created_at.strftime("%Y-%m-%d"),
                "payout_id": str(p.id),
                "transfer_reference": p.provider_reference,
                "amount_pesewas": p.amount_pesewas,
            }
        )

    fee = 0  # V1: no fee deducted from payee
    net = gross - fee

    statement = PayoutStatement(
        payee_id=payee_id,
        payee_type=payee_type,
        period_start=batch_date,
        period_end=batch_date,
        gross_pesewas=gross,
        fee_pesewas=fee,
        net_pesewas=net,
        line_items=line_items,
        status=StatementStatus.FINAL,
    )
    db.add(statement)
    await db.flush()
    await db.refresh(statement)
    return statement


def _mask_phone(phone: str) -> str:
    if not phone:
        return "N/A"
    if len(phone) <= 6:
        return "****"
    return phone[:4] + "****" + phone[-4:]


async def generate_statement_pdf(
    db: AsyncSession, statement_id: uuid.UUID, *, force: bool = False
) -> PayoutStatement:
    statement = (
        await db.execute(
            select(PayoutStatement).where(PayoutStatement.id == statement_id)
        )
    ).scalar_one_or_none()
    if statement is None:
        raise NotFoundError("Statement not found")

    if statement.pdf_url is not None and not force:
        return statement

    payee = (
        await db.execute(select(User).where(User.id == statement.payee_id))
    ).scalar_one()
    momo_phone = (
        await db.execute(
            select(UserPhone).where(
                UserPhone.user_id == statement.payee_id,
                UserPhone.phone_type == "momo_payout",
            )
        )
    ).scalar_one_or_none()

    transfer_reference = (
        statement.line_items[0].get("transfer_reference")
        if statement.line_items
        else None
    )

    context = {
        "statement_number": statement.statement_number,
        "period_start": statement.period_start.strftime("%Y-%m-%d"),
        "period_end": statement.period_end.strftime("%Y-%m-%d"),
        "payee_name": payee.full_name,
        "payee_role": (
            "Farmer"
            if statement.payee_type == PayeeType.FARMER
            else "Transporter"
        ),
        "payee_momo_masked": _mask_phone(
            momo_phone.phone if momo_phone else ""
        ),
        "items": statement.line_items,
        "gross_pesewas": statement.gross_pesewas,
        "fee_pesewas": statement.fee_pesewas,
        "net_pesewas": statement.net_pesewas,
        "transfer_reference": transfer_reference or "N/A",
        "transfer_date": statement.generated_at.strftime("%Y-%m-%d %H:%M"),
    }

    html = pdf_service.render_template("statement.html", context)
    pdf_bytes = await asyncio.to_thread(pdf_service.html_to_pdf, html)

    filename = f"{statement.statement_number}.pdf"
    _ = pdf_service.save_pdf(pdf_bytes, "statements", filename)
    statement.pdf_url = f"/api/v1/statements/{statement.id}/download"
    await db.commit()
    await db.refresh(statement)
    return statement


async def email_statement(statement: PayoutStatement) -> None:
    """Send the statement PDF to the payee's primary email."""
    filename = f"{statement.statement_number}.pdf"
    try:
        path = pdf_service.get_pdf_path("statements", filename)
        pdf_bytes = path.read_bytes()
    except NotFoundError:
        logger.warning(
            "Statement PDF missing on disk for %s — skipping email",
            statement.statement_number,
        )
        return

    payee = None
    # Caller-loaded payee preferred; reload here as a safety fallback.
    from backend.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as fresh_db:
        payee = (
            await fresh_db.execute(
                select(User).where(User.id == statement.payee_id)
            )
        ).scalar_one_or_none()
        if payee is None:
            logger.warning("Payee missing for statement %s", statement.statement_number)
            return
        to_email = payee.email

    from backend.shared.services.email_service import send_email

    html = (
        f"<h2>Your FarmConnect payout statement</h2>"
        f"<p>Statement: <strong>{statement.statement_number}</strong></p>"
        f"<p>Period: <strong>{statement.period_start} – {statement.period_end}</strong></p>"
        f"<p>Net amount: <strong>GHS {statement.net_pesewas / 100:.2f}</strong></p>"
        f"<p>The full statement is attached.</p>"
    )
    await send_email(
        to=to_email,
        subject=f"FarmConnect payout statement {statement.statement_number}",
        html_body=html,
        attachments=[(filename, pdf_bytes, "application/pdf")],
    )


async def mark_statements_paid_if_ready(
    db: AsyncSession, payout_ids: list[uuid.UUID]
) -> None:
    """After transfer.success, mark any statement whose payouts are all paid.

    Called from the Phase 6 transfer.success webhook. Does not commit —
    the caller (webhook handler) commits.
    """
    if not payout_ids:
        return

    payouts = (
        await db.execute(select(Payout).where(Payout.id.in_(payout_ids)))
    ).scalars().all()
    payee_ids = {p.payee_id for p in payouts}
    if not payee_ids:
        return

    statements = (
        await db.execute(
            select(PayoutStatement).where(
                PayoutStatement.payee_id.in_(payee_ids),
                PayoutStatement.status != StatementStatus.PAID,
            )
        )
    ).scalars().all()

    for stmt in statements:
        try:
            stmt_payout_ids = [
                uuid.UUID(li["payout_id"])
                for li in stmt.line_items
                if li.get("payout_id")
            ]
        except (KeyError, ValueError):
            continue
        if not stmt_payout_ids:
            continue

        unpaid = (
            await db.execute(
                select(func.count(Payout.id)).where(
                    Payout.id.in_(stmt_payout_ids),
                    Payout.status != PayoutStatus.PAID,
                )
            )
        ).scalar_one()

        if unpaid == 0:
            stmt.status = StatementStatus.PAID


# ---------------------------------------------------------------------------
# Ownership checks (shared by router + service)
# ---------------------------------------------------------------------------

async def get_receipt_for_user(
    db: AsyncSession, receipt_id: uuid.UUID, user: User
) -> Receipt:
    """Load a receipt if the user may see it (buyer of the order OR admin)."""
    receipt = (
        await db.execute(select(Receipt).where(Receipt.id == receipt_id))
    ).scalar_one_or_none()
    if receipt is None:
        raise NotFoundError("Receipt not found")

    if user.role.value == "admin":
        return receipt

    order = (
        await db.execute(select(Order).where(Order.id == receipt.order_id))
    ).scalar_one_or_none()
    if order is None or order.buyer_id != user.id:
        raise NotFoundError("Receipt not found")
    return receipt


async def get_statement_for_user(
    db: AsyncSession, statement_id: uuid.UUID, user: User
) -> PayoutStatement:
    """Load a statement if the user may see it (payee OR admin)."""
    stmt = (
        await db.execute(
            select(PayoutStatement).where(PayoutStatement.id == statement_id)
        )
    ).scalar_one_or_none()
    if stmt is None:
        raise NotFoundError("Statement not found")
    if stmt.payee_id != user.id and user.role.value != "admin":
        raise NotFoundError("Statement not found")
    return stmt


# ---------------------------------------------------------------------------
# Admin aggregations
# ---------------------------------------------------------------------------

async def admin_daily_summary(db: AsyncSession, day: date) -> dict[str, Any]:
    """Aggregate financial state for a single day."""

    # Payments received
    pay_count = (
        await db.execute(
            select(func.count(Payment.id)).where(
                Payment.status == PaymentStatus.SUCCESS,
                func.date(Payment.paid_at) == day,
            )
        )
    ).scalar_one() or 0
    pay_total = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount_pesewas), 0)).where(
                Payment.status == PaymentStatus.SUCCESS,
                func.date(Payment.paid_at) == day,
            )
        )
    ).scalar_one() or 0

    # Payouts sent
    payout_count = (
        await db.execute(
            select(func.count(Payout.id)).where(
                Payout.status == PayoutStatus.PAID,
                func.date(Payout.updated_at) == day,
            )
        )
    ).scalar_one() or 0
    payout_total = (
        await db.execute(
            select(func.coalesce(func.sum(Payout.amount_pesewas), 0)).where(
                Payout.status == PayoutStatus.PAID,
                func.date(Payout.updated_at) == day,
            )
        )
    ).scalar_one() or 0
    farmer_total = (
        await db.execute(
            select(func.coalesce(func.sum(Payout.amount_pesewas), 0)).where(
                Payout.status == PayoutStatus.PAID,
                Payout.payee_type == PayeeType.FARMER,
                func.date(Payout.updated_at) == day,
            )
        )
    ).scalar_one() or 0
    transporter_total = (
        await db.execute(
            select(func.coalesce(func.sum(Payout.amount_pesewas), 0)).where(
                Payout.status == PayoutStatus.PAID,
                Payout.payee_type == PayeeType.TRANSPORTER,
                func.date(Payout.updated_at) == day,
            )
        )
    ).scalar_one() or 0

    # Platform revenue — sum of order.platform_fee_pesewas for orders paid today
    revenue = (
        await db.execute(
            select(
                func.coalesce(func.sum(Order.platform_fee_pesewas), 0)
            ).where(
                Order.paid_at.isnot(None),
                func.date(Order.paid_at) == day,
            )
        )
    ).scalar_one() or 0

    # Order lifecycle counts
    orders_created = (
        await db.execute(
            select(func.count(Order.id)).where(
                func.date(Order.created_at) == day
            )
        )
    ).scalar_one() or 0
    orders_delivered = (
        await db.execute(
            select(func.count(Order.id)).where(
                Order.status == OrderStatus.DELIVERED,
                func.date(Order.completed_at) == day,
            )
        )
    ).scalar_one() or 0
    orders_disputed = (
        await db.execute(
            select(func.count(Order.id)).where(
                Order.status == OrderStatus.DISPUTED,
                func.date(Order.updated_at) == day,
            )
        )
    ).scalar_one() or 0
    orders_cancelled = (
        await db.execute(
            select(func.count(Order.id)).where(
                Order.status == OrderStatus.CANCELLED,
                func.date(Order.updated_at) == day,
            )
        )
    ).scalar_one() or 0

    # Shipment counts
    shipments_completed = (
        await db.execute(
            select(func.count(Shipment.id)).where(
                Shipment.status == ShipmentStatus.COMPLETED,
                func.date(Shipment.updated_at) == day,
            )
        )
    ).scalar_one() or 0
    shipments_disputed = (
        await db.execute(
            select(func.count(Shipment.id)).where(
                Shipment.status == ShipmentStatus.DISPUTED,
                func.date(Shipment.updated_at) == day,
            )
        )
    ).scalar_one() or 0

    return {
        "date": str(day),
        "payments_received": {
            "count": int(pay_count),
            "total_pesewas": int(pay_total),
        },
        "payouts_sent": {
            "count": int(payout_count),
            "total_pesewas": int(payout_total),
            "by_type": {
                "farmer": int(farmer_total),
                "transporter": int(transporter_total),
            },
        },
        "platform_revenue": {"total_pesewas": int(revenue)},
        "orders": {
            "created": int(orders_created),
            "delivered": int(orders_delivered),
            "disputed": int(orders_disputed),
            "cancelled": int(orders_cancelled),
        },
        "shipments": {
            "delivered": int(shipments_completed),
            "disputed": int(shipments_disputed),
        },
    }


async def admin_dispute_log(
    db: AsyncSession, page: int, page_size: int
) -> tuple[list[dict[str, Any]], int]:
    total = (
        await db.execute(
            select(func.count(Shipment.id)).where(
                Shipment.status == ShipmentStatus.DISPUTED
            )
        )
    ).scalar_one() or 0

    stmt = (
        select(Shipment)
        .options(selectinload(Shipment.order))
        .where(Shipment.status == ShipmentStatus.DISPUTED)
        .order_by(Shipment.dispute_opened_at.desc().nullslast())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    shipments = (await db.execute(stmt)).scalars().all()

    # Batch-load user names
    user_ids: set[uuid.UUID] = set()
    for s in shipments:
        user_ids.add(s.farmer_id)
        if s.order is not None:
            user_ids.add(s.order.buyer_id)
        if s.transporter_id is not None:
            user_ids.add(s.transporter_id)

    names_by_id: dict[uuid.UUID, str] = {}
    if user_ids:
        users = (
            await db.execute(select(User).where(User.id.in_(user_ids)))
        ).scalars().all()
        names_by_id = {u.id: u.full_name for u in users}

    items: list[dict[str, Any]] = []
    for s in shipments:
        order = s.order
        items.append(
            {
                "shipment_id": str(s.id),
                "order_id": str(s.order_id),
                "order_number": order.order_number if order else "",
                "buyer_id": str(order.buyer_id) if order else "",
                "buyer_name": (
                    names_by_id.get(order.buyer_id, "") if order else ""
                ),
                "farmer_id": str(s.farmer_id),
                "farmer_name": names_by_id.get(s.farmer_id, ""),
                "transporter_id": (
                    str(s.transporter_id) if s.transporter_id else None
                ),
                "dispute_reason": s.dispute_reason,
                "dispute_opened_at": (
                    s.dispute_opened_at.isoformat()
                    if s.dispute_opened_at
                    else None
                ),
                "amount_at_stake_pesewas": (
                    s.subtotal_pesewas + s.delivery_fee_pesewas
                ),
                "order_status": (
                    order.status.value if order else ""
                ),
                "shipment_status": s.status.value,
            }
        )
    return items, int(total)


async def admin_export_transactions_csv(
    db: AsyncSession, date_from: date, date_to: date
) -> bytes:
    """Export payments + payouts in [date_from, date_to] as CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
    writer.writerow(
        [
            "type",
            "reference",
            "date",
            "order_number",
            "amount_pesewas",
            "status",
            "payee_type",
        ]
    )

    # Payments
    payment_rows = (
        await db.execute(
            select(Payment, Order)
            .join(Order, Payment.order_id == Order.id)
            .where(
                Payment.status == PaymentStatus.SUCCESS,
                Payment.paid_at.isnot(None),
                func.date(Payment.paid_at) >= date_from,
                func.date(Payment.paid_at) <= date_to,
            )
            .order_by(Payment.paid_at.asc())
        )
    ).all()

    for payment, order in payment_rows:
        writer.writerow(
            [
                "payment",
                payment.reference,
                payment.paid_at.strftime("%Y-%m-%d %H:%M")
                if payment.paid_at
                else "",
                order.order_number,
                payment.amount_pesewas,
                payment.status.value,
                "",
            ]
        )

    # Payouts
    payout_rows = (
        await db.execute(
            select(Payout, Shipment, Order)
            .join(Shipment, Payout.shipment_id == Shipment.id)
            .join(Order, Shipment.order_id == Order.id)
            .where(
                Payout.status == PayoutStatus.PAID,
                func.date(Payout.updated_at) >= date_from,
                func.date(Payout.updated_at) <= date_to,
            )
            .order_by(Payout.updated_at.asc())
        )
    ).all()

    for payout, _shipment, order in payout_rows:
        writer.writerow(
            [
                "payout",
                payout.provider_reference or "",
                payout.updated_at.strftime("%Y-%m-%d %H:%M"),
                order.order_number,
                payout.amount_pesewas,
                payout.status.value,
                payout.payee_type.value,
            ]
        )

    return buf.getvalue().encode("utf-8")