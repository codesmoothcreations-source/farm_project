"""phase 7 — receipts, payout statements

Revision ID: 9f8e7d6c5b4a
Revises: abc123def456
"""
from __future__ import annotations

from typing import Union, Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID as PGUUID

# revision identifiers, used by Alembic.
revision: str = 'fa1dccbc1143'
down_revision: Union[str, Sequence[str], None] = 'e7c025755302'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'statement_status') THEN
                CREATE TYPE statement_status AS ENUM ('draft','final','paid');
            END IF;
        END
        $$;
    """))

    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS receipt_number_seq START 1"))
    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS statement_number_seq START 1"))

    op.create_table(
        "receipts",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("receipt_number", sa.Text(), nullable=False, unique=True,
                  server_default=sa.text("('RCT-' || lpad(nextval('receipt_number_seq')::text, 7, '0'))")),
        sa.Column("parent_receipt_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("receipts.id"), nullable=True),
        sa.Column("order_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payment_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("issued_to_email", sa.Text(), nullable=False),
        sa.Column("amount_pesewas", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False,
                  server_default=sa.text("'GHS'")),
        sa.Column("line_items", JSONB(), nullable=False,
                  server_default=sa.text("'[]'")),
        sa.Column("tax_breakdown", JSONB(), nullable=False,
                  server_default=sa.text("'{}'")),
        sa.Column("pdf_url", sa.Text(), nullable=True),
        sa.Column("issued_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("amount_pesewas > 0", name="amount_positive"),
    )
    op.create_index("receipts_order_idx", "receipts", ["order_id"])
    op.create_index("receipts_payment_idx", "receipts", ["payment_id"])
    op.create_index(
        "receipts_parent_idx", "receipts", ["parent_receipt_id"],
        postgresql_where=sa.text("parent_receipt_id IS NOT NULL"),
    )

    op.create_table(
        "payout_statements",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("statement_number", sa.Text(), nullable=False, unique=True,
                  server_default=sa.text("('STM-' || lpad(nextval('statement_number_seq')::text, 7, '0'))")),
        sa.Column("payee_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payee_type",
                  ENUM("farmer", "transporter", name="payee_type",
                       create_type=False),
                  nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("gross_pesewas", sa.BigInteger(), nullable=False),
        sa.Column("fee_pesewas", sa.BigInteger(), nullable=False,
                  server_default=sa.text("0")),
        sa.Column("net_pesewas", sa.BigInteger(), nullable=False),
        sa.Column("line_items", JSONB(), nullable=False,
                  server_default=sa.text("'[]'")),
        sa.Column("status",
                  ENUM("draft", "final", "paid", name="statement_status",
                       create_type=False),
                  nullable=False,
                  server_default=sa.text("'draft'")),
        sa.Column("pdf_url", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("gross_pesewas >= 0", name="gross_nonneg"),
        sa.CheckConstraint("fee_pesewas >= 0", name="fee_nonneg"),
        sa.CheckConstraint("net_pesewas >= 0", name="net_nonneg"),
        sa.CheckConstraint(
            "net_pesewas = gross_pesewas - fee_pesewas", name="net_matches"
        ),
        sa.CheckConstraint(
            "period_end >= period_start", name="period_valid"
        ),
    )
    op.create_index(
        "payout_statements_payee_idx", "payout_statements",
        ["payee_id", "payee_type", "period_end"],
    )


def downgrade() -> None:
    op.drop_index("payout_statements_payee_idx", table_name="payout_statements")
    op.drop_table("payout_statements")
    op.drop_index("receipts_parent_idx", table_name="receipts")
    op.drop_index("receipts_payment_idx", table_name="receipts")
    op.drop_index("receipts_order_idx", table_name="receipts")
    op.drop_table("receipts")