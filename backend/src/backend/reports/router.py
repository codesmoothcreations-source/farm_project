from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Annotated

from backend.core.deps import (
    CurrentBuyer,
    CurrentUser,
    get_db,
    require_admin,
)
from backend.core.exceptions import NotFoundError
from backend.reports import service
from backend.reports.models import PayoutStatement, Receipt
from backend.reports.schemas import (
    DailySummaryResponse,
    DisputeLogResponse,
    ReceiptListResponse,
    ReceiptResponse,
    ReceiptSummary,
    StatementListResponse,
    StatementResponse,
)
from backend.shared.models import User
from backend.shared.services import pdf_service


AdminUser = Annotated[User, Depends(require_admin)]


# ---------------------------------------------------------------------------
# Receipts
# ---------------------------------------------------------------------------

receipts_router = APIRouter(prefix="/receipts", tags=["receipts"])


@receipts_router.get("/me", response_model=ReceiptListResponse)
async def list_my_receipts(
    user: CurrentBuyer,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ReceiptListResponse:
    total = (
        await db.execute(
            select(func.count(Receipt.id)).where(
                Receipt.issued_to_email == user.email
            )
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(Receipt)
            .where(Receipt.issued_to_email == user.email)
            .order_by(Receipt.issued_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return ReceiptListResponse(
        items=[ReceiptResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@receipts_router.get("/{receipt_id}", response_model=ReceiptResponse)
async def get_receipt(
    receipt_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> ReceiptResponse:
    receipt = await service.get_receipt_for_user(db, receipt_id, user)
    if receipt.pdf_url is None:
        receipt = await service.generate_receipt_pdf(db, receipt.id)
    return ReceiptResponse.model_validate(receipt)


@receipts_router.get("/{receipt_id}/download")
async def download_receipt(
    receipt_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    receipt = await service.get_receipt_for_user(db, receipt_id, user)
    if receipt.pdf_url is None:
        receipt = await service.generate_receipt_pdf(db, receipt.id)

    path = pdf_service.get_pdf_path(
        "receipts", f"{receipt.receipt_number}.pdf"
    )
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"{receipt.receipt_number}.pdf",
    )


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

statements_router = APIRouter(prefix="/statements", tags=["statements"])


@statements_router.get("/me", response_model=StatementListResponse)
async def list_my_statements(
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> StatementListResponse:
    total = (
        await db.execute(
            select(func.count(PayoutStatement.id)).where(
                PayoutStatement.payee_id == user.id
            )
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(PayoutStatement)
            .where(PayoutStatement.payee_id == user.id)
            .order_by(
                PayoutStatement.period_end.desc(),
                PayoutStatement.generated_at.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return StatementListResponse(
        items=[StatementResponse.model_validate(s) for s in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@statements_router.get("/{statement_id}", response_model=StatementResponse)
async def get_statement(
    statement_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> StatementResponse:
    stmt = await service.get_statement_for_user(db, statement_id, user)
    if stmt.pdf_url is None:
        stmt = await service.generate_statement_pdf(db, stmt.id)
    return StatementResponse.model_validate(stmt)


@statements_router.get("/{statement_id}/download")
async def download_statement(
    statement_id: uuid.UUID,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    stmt = await service.get_statement_for_user(db, statement_id, user)
    if stmt.pdf_url is None:
        stmt = await service.generate_statement_pdf(db, stmt.id)

    path = pdf_service.get_pdf_path(
        "statements", f"{stmt.statement_number}.pdf"
    )
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"{stmt.statement_number}.pdf",
    )


# ---------------------------------------------------------------------------
# Admin reports
# ---------------------------------------------------------------------------

admin_reports_router = APIRouter(
    prefix="/reports/admin", tags=["admin-reports"]
)


@admin_reports_router.get("/financial", response_model=DailySummaryResponse)
async def daily_summary(
    _user: AdminUser,
    db: AsyncSession = Depends(get_db),
    date_param: date = Query(
        default_factory=lambda: datetime.now(timezone.utc).date(),
        alias="date",
    ),
) -> DailySummaryResponse:
    data = await service.admin_daily_summary(db, date_param)
    return DailySummaryResponse(**data)


@admin_reports_router.get("/disputes", response_model=DisputeLogResponse)
async def dispute_log(
    _user: AdminUser,
    db: AsyncSession = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> DisputeLogResponse:
    items, total = await service.admin_dispute_log(db, page, page_size)
    return DisputeLogResponse(
        items=items, total=total, page=page, page_size=page_size
    )


@admin_reports_router.get("/export/csv")
async def export_csv(
    _user: AdminUser,
    db: AsyncSession = Depends(get_db),
    date_from: date = Query(...),
    date_to: date = Query(...),
) -> Response:
    if date_from > date_to:
        from backend.core.exceptions import ValidationError

        raise ValidationError("date_from must be <= date_to")
    if (date_to - date_from).days > 90:
        from backend.core.exceptions import ValidationError

        raise ValidationError("Export range cannot exceed 90 days")

    csv_bytes = await service.admin_export_transactions_csv(
        db, date_from, date_to
    )
    filename = f"farmconnect-{date_from.isoformat()}-to-{date_to.isoformat()}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


@admin_reports_router.get(
    "/receipts/missing-pdf", response_model=list[ReceiptSummary]
)
async def list_receipts_missing_pdf(
    _user: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> list[ReceiptSummary]:
    rows = (
        await db.execute(
            select(Receipt)
            .where(Receipt.pdf_url.is_(None))
            .order_by(Receipt.issued_at.desc())
            .limit(200)
        )
    ).scalars().all()
    return [ReceiptSummary.model_validate(r) for r in rows]


@admin_reports_router.post(
    "/receipts/{receipt_id}/regenerate", response_model=ReceiptResponse
)
async def regenerate_receipt(
    receipt_id: uuid.UUID,
    _user: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> ReceiptResponse:
    receipt = await service.regenerate_receipt_pdf(db, receipt_id)
    return ReceiptResponse.model_validate(receipt)