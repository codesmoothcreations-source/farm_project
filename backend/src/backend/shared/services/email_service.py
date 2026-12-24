"""
Email service.

STUB — replace with the real implementation when your colleague's version
lands. Signature is locked so callers don't need to change:

    await send_email(
        to="buyer@example.com",
        subject="Your receipt",
        html_body="<h2>...</h2>",
        attachments=[("RCT-0000001.pdf", pdf_bytes, "application/pdf")],
    )
"""

from __future__ import annotations


async def send_email(
    *,
    to: str,
    subject: str,
    html_body: str,
    attachments: list[tuple[str, bytes, str]] | None = None,
) -> None:
    """Send an email (STUB — logs to console)."""
    print(
        f"[EMAIL] to={to} subject={subject!r} "
        f"attachments={len(attachments or [])}"
    )