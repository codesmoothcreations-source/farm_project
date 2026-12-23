"""
Paystack webhook receiver.

Mounted at /webhooks/paystack — NO API prefix. Paystack POSTs to the exact
URL you configure in the dashboard.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import get_db
from backend.core.exceptions import AuthError
from backend.payments import service


webhook_router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@webhook_router.post("/paystack")
async def paystack_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    raw_body = await request.body()
    signature = request.headers.get("x-paystack-signature")
    if not signature:
        raise AuthError("Missing webhook signature")

    await service.handle_paystack_webhook(db, raw_body, signature)
    return {"status": "ok"}