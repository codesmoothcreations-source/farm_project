from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CHAR,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    TIMESTAMP,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.database import Base, pg_enum
from backend.core.enums import PayeeType, StatementStatus


_payee_type_enum = pg_enum(PayeeType, "payee_type")
_statement_status_enum = pg_enum(StatementStatus, "statement_status")


class Receipt(Base):
    """Immutable financial document per successful payment.

    Refunds create a NEW row with `parent_receipt_id` pointing at the
    original — original receipts are never updated.
    """

    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint("amount_pesewas > 0", name="amount_positive"),
        Index("receipts_order_idx", "order_id"),
        Index("receipts_payment_idx", "payment_id"),
        Index(
            "receipts_parent_idx",
            "parent_receipt_id",
            postgresql_where=text("parent_receipt_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    receipt_number: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
        server_default=text(
            "('RCT-' || lpad(nextval('receipt_number_seq')::text, 7, '0'))"
        ),
    )
    parent_receipt_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("receipts.id"),
        nullable=True,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    issued_to_email: Mapped[str] = mapped_column(Text, nullable=False)
    amount_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        CHAR(3), nullable=False, server_default=text("'GHS'")
    )
    line_items: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )
    tax_breakdown: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'")
    )
    pdf_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class PayoutStatement(Base):
    """Daily per-payee earnings summary — one row per payee per batch day."""

    __tablename__ = "payout_statements"
    __table_args__ = (
        CheckConstraint("gross_pesewas >= 0", name="gross_nonneg"),
        CheckConstraint("fee_pesewas >= 0", name="fee_nonneg"),
        CheckConstraint("net_pesewas >= 0", name="net_nonneg"),
        CheckConstraint(
            "net_pesewas = gross_pesewas - fee_pesewas", name="net_matches"
        ),
        CheckConstraint("period_end >= period_start", name="period_valid"),
        Index(
            "payout_statements_payee_idx",
            "payee_id",
            "payee_type",
            "period_end",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    statement_number: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
        server_default=text(
            "('STM-' || lpad(nextval('statement_number_seq')::text, 7, '0'))"
        ),
    )
    payee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    payee_type: Mapped[PayeeType] = mapped_column(
        _payee_type_enum, nullable=False
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    gross_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # V1: platform fee is charged to the buyer on top — no fee is taken
    # from the payee. fee_pesewas stays 0 and net == gross.
    fee_pesewas: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    net_pesewas: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_items: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'")
    )
    status: Mapped[StatementStatus] = mapped_column(
        _statement_status_enum,
        nullable=False,
        server_default=text("'draft'"),
    )
    pdf_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )