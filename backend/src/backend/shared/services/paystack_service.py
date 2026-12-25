"""
Paystack API wrapper.

All amounts are integer pesewas (GHS 50 = 5000). Paystack Ghana accepts
pesewas directly — do not multiply or divide.

Webhook signature = HMAC-SHA512(raw_body, SECRET_KEY).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from typing import Any

import httpx

from backend.core.config import settings
from backend.core.enums import MomoNetwork
from backend.core.exceptions import AppError


logger = logging.getLogger(__name__)

PAYSTACK_BASE_URL = "https://api.paystack.co"

# ⚠️ VERIFY against Paystack Ghana docs before production.
# Telecel rebranded from Vodafone — bank code may have changed.
MOMO_BANK_CODES: dict[MomoNetwork, str] = {
    MomoNetwork.MTN: "MTN",
    MomoNetwork.TELECEL: "VOD",
    MomoNetwork.AIRTELTIGO: "ATL",
}


def _auth_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}",
        "Content-Type": "application/json",
    }


def _raise_for_paystack(resp: httpx.Response) -> None:
    if resp.status_code >= 400:
        try:
            body = resp.json()
            msg = body.get("message", resp.text)
        except Exception:
            msg = resp.text
        raise AppError(f"Paystack error: {msg}", code="paystack_error")


async def initialize_transaction(
    *,
    email: str,
    amount_pesewas: int,
    reference: str,
    metadata: dict[str, Any],
    callback_url: str | None = None,
) -> dict[str, Any]:
    """Initialize a Paystack transaction. Returns data dict (auth_url + reference)."""
    body = {
        "email": email,
        "amount": amount_pesewas,
        "reference": reference,
        "metadata": metadata,
        "callback_url": callback_url or settings.PAYSTACK_CALLBACK_URL,
        "currency": "GHS",
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{PAYSTACK_BASE_URL}/transaction/initialize",
                headers=_auth_headers(),
                json=body,
            )
    except httpx.TimeoutException:
        raise AppError("Payment provider timeout", code="paystack_timeout")

    _raise_for_paystack(resp)
    return resp.json()["data"]


async def verify_transaction(reference: str) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{PAYSTACK_BASE_URL}/transaction/verify/{reference}",
                headers=_auth_headers(),
            )
    except httpx.TimeoutException:
        raise AppError("Payment provider timeout", code="paystack_timeout")

    _raise_for_paystack(resp)
    return resp.json()["data"]


async def create_transfer_recipient(
    *,
    name: str,
    account_number: str,
    bank_code: str,
    type_: str = "mobile_money",
) -> dict[str, Any]:
    body = {
        "type": type_,
        "name": name,
        "account_number": account_number,
        "bank_code": bank_code,
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{PAYSTACK_BASE_URL}/transferrecipient",
                headers=_auth_headers(),
                json=body,
            )
    except httpx.TimeoutException:
        raise AppError("Payment provider timeout", code="paystack_timeout")

    _raise_for_paystack(resp)
    return resp.json()["data"]


async def initiate_transfer(
    *,
    amount_pesewas: int,
    recipient_code: str,
    reason: str,
    reference: str,
) -> dict[str, Any]:
    body = {
        "source": "balance",
        "amount": amount_pesewas,
        "recipient": recipient_code,
        "reason": reason,
        "reference": reference,
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{PAYSTACK_BASE_URL}/transfer",
                headers=_auth_headers(),
                json=body,
            )
    except httpx.TimeoutException:
        raise AppError("Payment provider timeout", code="paystack_timeout")

    _raise_for_paystack(resp)
    return resp.json()["data"]


def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    """HMAC-SHA512 of raw_body using SECRET_KEY (or WEBHOOK_SECRET if set)."""
    secret = settings.PAYSTACK_WEBHOOK_SECRET or settings.PAYSTACK_SECRET_KEY
    if not secret:
        logger.warning("PAYSTACK_SECRET_KEY empty — signature check returns False")
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha512).hexdigest()
    return secrets.compare_digest(expected, signature)


async def refund_transaction(
    reference: str, amount_pesewas: int | None = None
) -> dict[str, Any]:
    """Refund a Paystack transaction.

    If `amount_pesewas` is None → full refund. Otherwise → partial refund
    in pesewas.
    """
    body: dict[str, Any] = {"transaction": reference}
    if amount_pesewas is not None:
        body["amount"] = amount_pesewas

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{PAYSTACK_BASE_URL}/refund",
                headers=_auth_headers(),
                json=body,
            )
    except httpx.TimeoutException:
        raise AppError("Payment provider timeout", code="paystack_timeout")

    _raise_for_paystack(resp)
    return resp.json().get("data", {})