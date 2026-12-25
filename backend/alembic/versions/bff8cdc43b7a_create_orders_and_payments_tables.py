
"""create orders and payments tables

Revision ID: bff8cdc43b7a
Revises: e7c025755302
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# Revision identifiers
revision: str = "bff8cdc43b7a"
down_revision: Union[str, Sequence[str], None] = "e7c025755302"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --------------------------------------------------
    # 1. Create order number sequence
    # --------------------------------------------------

    op.execute("CREATE SEQUENCE order_number_seq START WITH 1")

    # --------------------------------------------------
    # 2. Create orders table
    # --------------------------------------------------

    op.create_table(
        "orders",

        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),

        sa.Column(
            "order_number",
            sa.Text(),
            nullable=False,
            server_default=sa.text(
                "('ORD-' || lpad(nextval('order_number_seq')::text, 7, '0'))"
            ),
        ),

        sa.Column(
            "buyer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),

        sa.Column("subtotal_pesewas", sa.BigInteger(), nullable=False),

        sa.Column(
            "delivery_fee_pesewas",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),

        sa.Column(
            "platform_fee_pesewas",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),

        sa.Column("total_pesewas", sa.BigInteger(), nullable=False),

        sa.Column("delivery_address", sa.Text(), nullable=True),

        sa.Column("delivery_lat", sa.Numeric(9, 6), nullable=True),

        sa.Column("delivery_lng", sa.Numeric(9, 6), nullable=True),

        sa.Column("requested_delivery_date", sa.Date(), nullable=True),

        sa.Column("buyer_note", sa.Text(), nullable=True),

        sa.Column(
            "status",
            postgresql.ENUM(
                name="order_status",
                create_type=False,
            ),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),

        sa.Column(
            "paid_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "accepted_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "completed_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
        ),

        sa.Column("cancelled_reason", sa.Text(), nullable=True),

        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),

        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),

        sa.UniqueConstraint(
            "order_number",
            name="orders_order_number_key",
        ),

        sa.CheckConstraint(
            "total_pesewas = subtotal_pesewas + delivery_fee_pesewas + platform_fee_pesewas",
            name="total_matches",
        ),

        sa.CheckConstraint(
            "subtotal_pesewas >= 0",
            name="subtotal_nonneg",
        ),

        sa.CheckConstraint(
            "delivery_fee_pesewas >= 0",
            name="delivery_nonneg",
        ),

        sa.CheckConstraint(
            "platform_fee_pesewas >= 0",
            name="platform_nonneg",
        ),

        sa.CheckConstraint(
            "total_pesewas >= 0",
            name="total_nonneg",
        ),

        sa.CheckConstraint(
            "delivery_lat BETWEEN -90 AND 90 OR delivery_lat IS NULL",
            name="delivery_lat_range",
        ),

        sa.CheckConstraint(
            "delivery_lng BETWEEN -180 AND 180 OR delivery_lng IS NULL",
            name="delivery_lng_range",
        ),
    )

    # --------------------------------------------------
    # 3. Create orders indexes
    # --------------------------------------------------

    op.create_index(
        "orders_buyer_idx",
        "orders",
        ["buyer_id", "created_at"],
    )

    op.create_index(
        "orders_status_idx",
        "orders",
        ["status", "created_at"],
    )

    # --------------------------------------------------
    # 4. Create order_status_history table
    # --------------------------------------------------

    op.create_table(
        "order_status_history",

        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),

        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            nullable=False,
        ),

        sa.Column(
            "from_status",
            postgresql.ENUM(
                name="order_status",
                create_type=False,
            ),
            nullable=True,
        ),

        sa.Column(
            "to_status",
            postgresql.ENUM(
                name="order_status",
                create_type=False,
            ),
            nullable=False,
        ),

        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),

        sa.Column("note", sa.Text(), nullable=True),

        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "order_status_history_order_idx",
        "order_status_history",
        ["order_id", "created_at"],
    )

    # --------------------------------------------------
    # 5. Create payments table
    # --------------------------------------------------

    op.create_table(
        "payments",

        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),

        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="RESTRICT"),
            nullable=False,
        ),

        sa.Column(
            "provider",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'paystack'"),
        ),

        sa.Column("reference", sa.Text(), nullable=False),

        sa.Column("amount_pesewas", sa.BigInteger(), nullable=False),

        sa.Column(
            "currency",
            sa.CHAR(3),
            nullable=False,
            server_default=sa.text("'GHS'"),
        ),

        sa.Column("channel", sa.Text(), nullable=True),

        sa.Column(
            "status",
            postgresql.ENUM(
                name="payment_status",
                create_type=False,
            ),
            nullable=False,
            server_default=sa.text("'initiated'"),
        ),

        sa.Column(
            "provider_payload",
            postgresql.JSONB(),
            nullable=True,
        ),

        sa.Column(
            "paid_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
        ),

        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),

        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),

        sa.UniqueConstraint(
            "reference",
            name="payments_reference_key",
        ),

        sa.CheckConstraint(
            "amount_pesewas > 0",
            name="amount_positive",
        ),
    )

    # --------------------------------------------------
    # 6. Create payments indexes
    # --------------------------------------------------

    op.create_index(
        "payments_order_idx",
        "payments",
        ["order_id"],
    )

    op.create_index(
        "payments_status_idx",
        "payments",
        ["status"],
        postgresql_where=sa.text(
            "status IN ('initiated', 'pending')"
        ),
    )


def downgrade() -> None:
    # Drop tables in reverse dependency order

    op.drop_index(
        "payments_status_idx",
        table_name="payments",
    )

    op.drop_index(
        "payments_order_idx",
        table_name="payments",
    )

    op.drop_table("payments")

    op.drop_index(
        "order_status_history_order_idx",
        table_name="order_status_history",
    )

    op.drop_table("order_status_history")

    op.drop_index(
        "orders_status_idx",
        table_name="orders",
    )

    op.drop_index(
        "orders_buyer_idx",
        table_name="orders",
    )

    op.drop_table("orders")

    # The enum types are owned by the initial schema revision.

    op.execute("DROP SEQUENCE order_number_seq")
