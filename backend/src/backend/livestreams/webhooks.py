"""
Cloudinary webhook receiver.

Lives at /webhooks/cloudinary (NO API prefix). Cloudinary POSTs to the
exact URL you register in the dashboard — do NOT nest under /api/v1/.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.deps import get_db
from backend.core.exceptions import AuthError
from backend.livestreams import service
from backend.shared.services import cloudinary_service


webhook_router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@webhook_router.post("/cloudinary")
async def cloudinary_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    body = await request.body()
    signature = request.headers.get("X-Cld-Signature", "")
    timestamp = request.headers.get("X-Cld-Timestamp", "")

    if not cloudinary_service.verify_webhook_signature(
        body, signature, timestamp
    ):
        raise AuthError("Invalid webhook signature")

    try:
        payload = json.loads(body) if body else {}
    except json.JSONDecodeError:
        # Malformed — ack so Cloudinary stops retrying.
        return {"status": "ok"}

    await service.handle_cloudinary_webhook(db, payload)
    return {"status": "ok"}