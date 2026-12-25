
"""
PDF rendering + local file storage.

Uses xhtml2pdf (HTML → PDF) and Jinja2 for template rendering.

Path math (project root = farmconnect/backend/):
    pdf_service.py      → farmconnect/backend/src/backend/shared/services/
    parents[2]          → src/backend/                      (for templates)
    parents[4]          → farmconnect/backend/              (project root)
    _TEMPLATE_DIR       → src/backend/reports/templates/
    _MEDIA_ROOT         → farmconnect/backend/media/
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from xhtml2pdf import pisa

from backend.core.exceptions import NotFoundError


_TEMPLATE_DIR = (
    Path(__file__).resolve().parents[2] / "reports" / "templates"
)
_MEDIA_ROOT = Path(__file__).resolve().parents[4] / "media"
_RECEIPTS_DIR = _MEDIA_ROOT / "receipts"
_STATEMENTS_DIR = _MEDIA_ROOT / "statements"

_jinja_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def render_template(template_name: str, context: dict) -> str:
    """Render a Jinja2 template from reports/templates/."""
    template = _jinja_env.get_template(template_name)
    return template.render(**context)


def html_to_pdf(html: str) -> bytes:
    """
    Convert rendered HTML into PDF bytes.

    CPU-bound — call via asyncio.to_thread.
    Uses xhtml2pdf instead of WeasyPrint.
    """
    output = BytesIO()

    result = pisa.CreatePDF(
        src=html,
        dest=output,
        path=str(_TEMPLATE_DIR),
        encoding="utf-8",
    )

    if result.err:
        raise RuntimeError(
            f"PDF generation failed: {result.err} conversion error(s)."
        )

    pdf_bytes = output.getvalue()
    output.close()

    if not pdf_bytes:
        raise RuntimeError("PDF generation produced an empty file.")

    return pdf_bytes


def save_pdf(pdf_bytes: bytes, subdir: str, filename: str) -> str:
    """
    Persist PDF bytes under media/<subdir>/<filename>.

    `subdir` must be "receipts" or "statements".
    `filename` must be a safe, controlled name.

    Returns the download endpoint path the client can fetch.
    """
    if subdir == "receipts":
        target_dir = _RECEIPTS_DIR
        url_prefix = "/api/v1/receipts"
    elif subdir == "statements":
        target_dir = _STATEMENTS_DIR
        url_prefix = "/api/v1/statements"
    else:
        raise ValueError(f"Unknown subdir: {subdir}")

    target_dir.mkdir(parents=True, exist_ok=True)

    target_path = target_dir / filename
    target_path.write_bytes(pdf_bytes)

    # Caller stores this as pdf_url.
    # Client fetches through the download endpoint, which checks ownership.
    return f"{url_prefix}/{{id}}/download"


def get_pdf_path(subdir: str, filename: str) -> Path:
    """Return absolute path to a stored PDF. Raises NotFoundError if missing."""
    if subdir == "receipts":
        target_dir = _RECEIPTS_DIR
    elif subdir == "statements":
        target_dir = _STATEMENTS_DIR
    else:
        raise ValueError(f"Unknown subdir: {subdir}")

    path = target_dir / filename

    if not path.is_file():
        raise NotFoundError("PDF not found")

    return path
