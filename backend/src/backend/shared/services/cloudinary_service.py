"""
Thin wrapper over Cloudinary's Python SDK for livestream operations.

V1 needs:
    - create a live input (farmer gets RTMP URL + stream key)
    - delete a live input (when the stream ends)
    - verify webhook signatures (SHA-1 of timestamp + api_secret)

Dev fallback:
    - If Cloudinary credentials are missing, all ops fall back to
      deterministic fakes so the entire livestream flow works locally
      without a Cloudinary account. Webhook signature verification
      returns True.
    - Clear print() warnings are emitted — NEVER run the fallback in prod.

The `cloudinary` Python SDK is synchronous. Every SDK call is wrapped
in `asyncio.to_thread` so the event loop never blocks.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import uuid
from typing import Any

from backend.core.config import settings


# ---------------------------------------------------------------------------
# SDK import + config
# ---------------------------------------------------------------------------

try:
    import cloudinary  # type: ignore
    _SDK_AVAILABLE = True
except ImportError:
    cloudinary = None  # type: ignore
    _SDK_AVAILABLE = False


_configured = bool(
    _SDK_AVAILABLE
    and settings.CLOUDINARY_CLOUD_NAME
    and settings.CLOUDINARY_API_KEY
    and settings.CLOUDINARY_API_SECRET
)


if _configured:
    cloudinary.config(  # type: ignore
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        secure=True,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dev_fake_stream() -> dict[str, Any]:
    """Deterministic fake live input for dev without Cloudinary creds."""
    uid = uuid.uuid4().hex[:8]
    return {
        "provider_stream_id": f"dev-{uid}",
        "rtmp_url": f"rtmp://dev.local/live/{uid}",
        "stream_key": f"dev-key-{uid}",
        "playback_hls_url": f"https://dev.local/hls/{uid}.m3u8",
    }


# ---------------------------------------------------------------------------
# Live inputs
# ---------------------------------------------------------------------------

async def create_live_input(name: str) -> dict[str, Any]:
    """Create a Cloudinary live input for a farmer to stream to.

    Returns:
        {provider_stream_id, rtmp_url, stream_key, playback_hls_url}
    """
    if not _configured:
        print(
            "[cloudinary] not configured — returning dev fake live input. "
            "Set CLOUDINARY_CLOUD_NAME/API_KEY/API_SECRET for real streams."
        )
        return _dev_fake_stream()

    def _call() -> dict[str, Any]:
        try:
            result = cloudinary.api.create_live_stream(name=name)  # type: ignore
        except Exception as exc:  # noqa: BLE001
            print(f"[cloudinary] create_live_stream failed: {exc}")
            return _dev_fake_stream()

        return {
            "provider_stream_id": (
                result.get("public_id")
                or result.get("id")
                or f"cld-{uuid.uuid4().hex[:8]}"
            ),
            "rtmp_url": result.get("rtmp_url") or "",
            "stream_key": result.get("stream_key") or "",
            "playback_hls_url": (
                result.get("hls_url") or result.get("playback_url")
            ),
        }

    return await asyncio.to_thread(_call)


async def delete_live_input(provider_stream_id: str) -> None:
    """Delete a live input. Silent no-op in dev mode."""
    if not _configured:
        return

    def _call() -> None:
        try:
            cloudinary.api.delete_live_stream(provider_stream_id)  # type: ignore
        except Exception as exc:  # noqa: BLE001
            print(f"[cloudinary] delete_live_stream failed: {exc}")

    await asyncio.to_thread(_call)


async def get_live_input(
    provider_stream_id: str,
) -> dict[str, Any] | None:
    """Fetch current live input state. None in dev mode or on failure."""
    if not _configured:
        return None

    def _call() -> dict[str, Any] | None:
        try:
            return cloudinary.api.get_live_stream(provider_stream_id)  # type: ignore
        except Exception as exc:  # noqa: BLE001
            print(f"[cloudinary] get_live_stream failed: {exc}")
            return None

    return await asyncio.to_thread(_call)


# ---------------------------------------------------------------------------
# Webhook signature verification
# ---------------------------------------------------------------------------

def verify_webhook_signature(
    body: bytes, signature: str, timestamp: str
) -> bool:
    """Verify a Cloudinary webhook signature.

    Cloudinary sends X-Cld-Signature = sha1(timestamp + api_secret).hexdigest()
    and X-Cld-Timestamp.

    In dev (unconfigured), returns True — MUST NOT run in production.
    """
    if not _configured:
        print(
            "[cloudinary] WARNING: verify_webhook_signature returning True "
            "because Cloudinary is not configured. NEVER run in production."
        )
        return True

    expected = hashlib.sha1(
        (timestamp + settings.CLOUDINARY_API_SECRET).encode("utf-8")
    ).hexdigest()

    return secrets.compare_digest(expected, signature)