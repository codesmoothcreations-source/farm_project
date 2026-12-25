"""
Payments service — initiate, webhook handling, payout lifecycle.

Money math is integer pesewas. Every state change is atomic. Webhook
processing is idempotent via `webhook_events UNIQUE(provider, event_id)`
plus atomic UPDATEs on Payment/Payout/Order.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.enums import (
    OrderStatus,
    PayeeType,
    PaymentStatus,
    PayoutStatus,
    ShipmentStatus,
)
from backend.core.exceptions import (
    AuthError,
    ConflictError,
    NotFoundError,
)
from backend.orders.models import Order, OrderStatusHistory
from backend.payments.models import Payment, Payout, WebhookEvent
from backend.payments.schemas import PaymentInitRequest, PaymentInitResponse
from backend.shared.models import User
from backend.shared.services import paystack_service
from backend.shipments.models import Shipment, ShipmentStatusHistory


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Initiate payment
# ---------------------------------------------------------------------------

async def initiate_payment(
    db: AsyncSession, buyer_id: uuid.UUID, payload: PaymentInitRequest
) -> PaymentInitResponse:
    order = (
        await db.execute(
            select(Order).where(
                Order.id == payload.order_id,
                Order.buyer_id == buyer_id,
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found")
    if order.paid_at is not None:
        raise ConflictError("Order already paid")
    if order.status == OrderStatus.CANCELLED:
        raise ConflictError("Order is cancelled")

    buyer = (
        await db.execute(select(User).where(User.id == buyer_id))
    ).scalar_one()

    # Idempotent: if a payment is already initiated/pending, reuse its
    # reference (Paystack is idempotent by reference — same reference
    # returns the same authorization URL for an active checkout).
    existing = (
        await db.execute(
            select(Payment).where(
                Payment.order_id == order.id,
                Payment.status.in_(
                    [PaymentStatus.INITIATED, PaymentStatus.PENDING]
                ),
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        reference = existing.reference
    else:
        reference = f"FC-{order.order_number}-{secrets.token_hex(4)}"
        db.add(
            Payment(
                order_id=order.id,
                reference=reference,
                amount_pesewas=order.total_pesewas,
                status=PaymentStatus.INITIATED,
            )
        )
        await db.flush()

    # External call BEFORE commit — if it fails, roll back so no orphan row.
    try:
        result = await paystack_service.initialize_transaction(
            email=buyer.email,
            amount_pesewas=order.total_pesewas,
            reference=reference,
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
            },
        )
    except Exception:
        await db.rollback()
        raise

    await db.commit()
    return PaymentInitResponse(
        authorization_url=result["authorization_url"],
        access_code=result["access_code"],
        reference=result["reference"],
        amount_pesewas=order.total_pesewas,
        order_id=order.id,
    )



async def _generate_and_email_receipt(receipt_id: uuid.UUID) -> None:
    """Background task — generate receipt PDF, then email it.

    Never raises. If it fails, the receipt row stays with pdf_url=NULL
    and the client's next GET /receipts/{id} will regenerate on-demand.
    """
    from backend.core.database import AsyncSessionLocal
    from backend.reports import service as reports_service

    try:
        async with AsyncSessionLocal() as db:
            receipt = await reports_service.generate_receipt_pdf(db, receipt_id)
        if receipt.pdf_url:
            await reports_service.email_receipt(receipt)
    except Exception:
        logger.exception("Receipt generation failed for %s", receipt_id)



# ---------------------------------------------------------------------------
# Webhook entry
# ---------------------------------------------------------------------------

async def handle_paystack_webhook(
    db: AsyncSession, raw_body: bytes, signature: str
) -> None:
    """Verify + dispatch a Paystack webhook event. Idempotent."""
    if not paystack_service.verify_webhook_signature(raw_body, signature):
        raise AuthError("Invalid webhook signature")

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        logger.warning("Malformed webhook JSON")
        return

    event = payload.get("event")
    data = payload.get("data", {})
    reference = data.get("reference")
    if not event or not reference:
        return

    event_id = f"{event}:{reference}"
    try:
        db.add(
            WebhookEvent(
                provider="paystack",
                event_id=event_id,
                payload=payload,
            )
        )
        await db.flush()
    except IntegrityError:
        await db.rollback()
        logger.info("Duplicate webhook: %s", event_id)
        return

    receipt_id: uuid.UUID | None = None
    try:
        if event == "charge.success":
            receipt = await _handle_charge_success(db, data)
            if receipt is not None:
                receipt_id = receipt.id
        elif event == "transfer.success":
            await _handle_transfer_success(db, data)
        elif event == "transfer.failed":
            await _handle_transfer_failed(db, data)
        elif event == "refund.processed":
            await _handle_refund_processed(db, data)
        else:
            logger.info("Unhandled webhook event: %s", event)
    except Exception:
        logger.exception("Webhook handler failed for %s", event_id)
        await db.rollback()
        raise

    await db.execute(
        update(WebhookEvent)
        .where(
            WebhookEvent.provider == "paystack",
            WebhookEvent.event_id == event_id,
        )
        .values(processed_at=datetime.now(timezone.utc))
    )
    await db.commit()

    # Phase 7: receipt PDF generation + email AFTER the webhook commits.
    # Fire-and-forget so we don't block the 200 response to Paystack.
    if receipt_id is not None:
        asyncio.create_task(_generate_and_email_receipt(receipt_id))


# ---------------------------------------------------------------------------
# charge.success
# ---------------------------------------------------------------------------

async def _handle_charge_success(db: AsyncSession, data: dict):
    """Handle charge.success. Returns the created Receipt (or None)."""
    reference = data.get("reference")
    payment = (
        await db.execute(
            select(Payment).where(Payment.reference == reference)
        )
    ).scalar_one_or_none()
    if payment is None:
        logger.warning("Payment not found for reference: %s", reference)
        return None

    if data.get("amount") is not None and payment.amount_pesewas != data["amount"]:
        logger.error(
            "Amount mismatch ref=%s expected=%d got=%s",
            reference, payment.amount_pesewas, data["amount"],
        )
        await db.execute(
            update(Payment)
            .where(Payment.id == payment.id)
            .values(status=PaymentStatus.FAILED, provider_payload=data)
        )
        return None

    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(Payment)
        .where(
            Payment.id == payment.id,
            Payment.status.in_(
                [PaymentStatus.INITIATED, PaymentStatus.PENDING]
            ),
        )
        .values(
            status=PaymentStatus.SUCCESS,
            paid_at=now,
            channel=data.get("channel"),
            provider_payload=data,
        )
        .returning(Payment.id)
    )
    if result.scalar_one_or_none() is None:
        logger.info("Payment already marked success: %s", reference)
        return None

    order_result = await db.execute(
        update(Order)
        .where(Order.id == payment.order_id, Order.paid_at.is_(None))
        .values(paid_at=now)
        .returning(Order.id)
    )
    if order_result.scalar_one_or_none() is None:
        logger.warning(
            "Order already paid or missing: %s", payment.order_id
        )
        return None

    order = (
        await db.execute(select(Order).where(Order.id == payment.order_id))
    ).scalar_one()

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=order.status,
            to_status=order.status,
            actor_id=None,
            note=f"Payment succeeded — ref {reference}",
        )
    )

    # Phase 7: create the receipt row (idempotent). PDF generation +
    # email happen in the caller AFTER the webhook transaction commits.
    from backend.reports.service import create_receipt_for_payment

    receipt = await create_receipt_for_payment(db, payment, order)
    await db.flush()
    return receipt


# ---------------------------------------------------------------------------
# transfer.success
# ---------------------------------------------------------------------------

async def _handle_transfer_success(db: AsyncSession, data: dict) -> None:
    reference = data.get("reference")
    payouts = (
        await db.execute(
            select(Payout).where(Payout.provider_reference == reference)
        )
    ).scalars().all()

    if not payouts:
        logger.info("No payouts for transfer reference: %s", reference)
        return

    for p in payouts:
        await db.execute(
            update(Payout)
            .where(
                Payout.id == p.id,
                Payout.status.in_(
                    [PayoutStatus.PENDING, PayoutStatus.PROCESSING]
                ),
            )
            .values(status=PayoutStatus.PAID, provider_payload=data)
        )

    # Check each shipment — all payouts paid → shipment COMPLETED
    shipment_ids = {p.shipment_id for p in payouts}
    for shipment_id in shipment_ids:
        unpaid = (
            await db.execute(
                select(func.count(Payout.id)).where(
                    Payout.shipment_id == shipment_id,
                    Payout.status.in_(
                        [PayoutStatus.PENDING, PayoutStatus.PROCESSING]
                    ),
                )
            )
        ).scalar_one()
        if unpaid == 0:
            completed = await db.execute(
                update(Shipment)
                .where(
                    Shipment.id == shipment_id,
                    Shipment.status == ShipmentStatus.BUYER_CONFIRMED,
                )
                .values(status=ShipmentStatus.COMPLETED)
                .returning(Shipment.id)
            )
            if completed.scalar_one_or_none() is not None:
                db.add(
                    ShipmentStatusHistory(
                        shipment_id=shipment_id,
                        from_status=ShipmentStatus.BUYER_CONFIRMED,
                        to_status=ShipmentStatus.COMPLETED,
                        actor_id=None,
                        note="All payouts paid — shipment completed",
                    )
                )

    # Phase 7: mark any statement as PAID when all its payouts are paid.
    from backend.reports.service import mark_statements_paid_if_ready

    await mark_statements_paid_if_ready(db, [p.id for p in payouts])

    # Roll up order status
    from backend.orders.service import derive_and_update_order_status

    order_ids = set()
    for shipment_id in shipment_ids:
        shipment = (
            await db.execute(
                select(Shipment).where(Shipment.id == shipment_id)
            )
        ).scalar_one_or_none()
        if shipment is not None:
            order_ids.add(shipment.order_id)
    for order_id in order_ids:
        await derive_and_update_order_status(db, order_id)


# ---------------------------------------------------------------------------
# transfer.failed / refund
# ---------------------------------------------------------------------------

async def _handle_transfer_failed(db: AsyncSession, data: dict) -> None:
    reference = data.get("reference")
    await db.execute(
        update(Payout)
        .where(
            Payout.provider_reference == reference,
            Payout.status == PayoutStatus.PROCESSING,
        )
        .values(status=PayoutStatus.FAILED, provider_payload=data)
    )
    logger.error("Transfer failed — reference=%s", reference)


async def _handle_refund_processed(db: AsyncSession, data: dict) -> None:
    logger.info("Refund processed: %s", data.get("reference"))


# ---------------------------------------------------------------------------
# Payout creation (called from shipments service)
# ---------------------------------------------------------------------------

async def create_farmer_payout(
    db: AsyncSession, shipment: Shipment
) -> Payout | None:
    existing = (
        await db.execute(
            select(Payout).where(
                Payout.shipment_id == shipment.id,
                Payout.payee_type == PayeeType.FARMER,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    payout = Payout(
        shipment_id=shipment.id,
        payee_id=shipment.farmer_id,
        payee_type=PayeeType.FARMER,
        amount_pesewas=shipment.subtotal_pesewas,
        status=PayoutStatus.PENDING,
    )
    db.add(payout)
    await db.flush()
    return payout


async def create_transporter_payout(
    db: AsyncSession, shipment: Shipment
) -> Payout | None:
    if shipment.transporter_id is None:
        return None  # no transporter to pay (self-delivery/pickup)

    existing = (
        await db.execute(
            select(Payout).where(
                Payout.shipment_id == shipment.id,
                Payout.payee_type == PayeeType.TRANSPORTER,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    payout = Payout(
        shipment_id=shipment.id,
        payee_id=shipment.transporter_id,
        payee_type=PayeeType.TRANSPORTER,
        amount_pesewas=shipment.delivery_fee_pesewas,
        status=PayoutStatus.PENDING,
    )
    db.add(payout)
    await db.flush()
    return payout


async def cancel_shipment_payouts(
    db: AsyncSession, shipment_id: uuid.UUID
) -> None:
    await db.execute(
        update(Payout)
        .where(
            Payout.shipment_id == shipment_id,
            Payout.status == PayoutStatus.PENDING,
        )
        .values(status=PayoutStatus.CANCELLED)
    )