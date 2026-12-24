"""add shipments, items, status history, and handoff codes

Revision ID: a4e2c9d7f610
Revises: fa1dccbc1143
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, UUID as PGUUID


revision: str = "a4e2c9d7f610"
down_revision: Union[str, Sequence[str], None] = "fa1dccbc1143"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "shipments",
        sa.Column(
            "id", PGUUID(as_uuid=True), nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("order_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("farmer_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("transporter_id", PGUUID(as_uuid=True), nullable=True),
        sa.Column("subtotal_pesewas", sa.BigInteger(), nullable=False),
        sa.Column(
            "delivery_fee_pesewas", sa.BigInteger(), nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "platform_fee_pesewas", sa.BigInteger(), nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "delivery_method",
            ENUM("pickup", "farmer_delivery", "transporter",
                 name="delivery_method", create_type=False),
            nullable=False,
        ),
        sa.Column("pickup_lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("pickup_lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("pickup_address_text", sa.Text(), nullable=True),
        sa.Column("dropoff_lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("dropoff_lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("dropoff_address_text", sa.Text(), nullable=True),
        sa.Column("distance_km", sa.Numeric(6, 2), nullable=True),
        sa.Column("weight_kg", sa.Numeric(10, 2), nullable=False),
        sa.Column("eta_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            ENUM(
                "awaiting_transporter", "transporter_assigned", "picked_up",
                "in_transit", "delivered", "buyer_confirmed", "completed",
                "disputed", "cancelled",
                name="shipment_status", create_type=False,
            ),
            nullable=False,
            server_default=sa.text("'awaiting_transporter'"),
        ),
        sa.Column("accepted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "pickup_confirmed_at", sa.TIMESTAMP(timezone=True), nullable=True
        ),
        sa.Column("pickup_confirmed_by", PGUUID(as_uuid=True), nullable=True),
        sa.Column("delivered_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "delivery_confirmed_at", sa.TIMESTAMP(timezone=True), nullable=True
        ),
        sa.Column("delivery_confirmed_by", PGUUID(as_uuid=True), nullable=True),
        sa.Column("dispute_opened_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("dispute_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.TIMESTAMP(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.TIMESTAMP(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("subtotal_pesewas >= 0", name="subtotal_nonneg"),
        sa.CheckConstraint(
            "delivery_fee_pesewas >= 0", name="delivery_nonneg"
        ),
        sa.CheckConstraint(
            "platform_fee_pesewas >= 0", name="platform_nonneg"
        ),
        sa.CheckConstraint(
            "pickup_lat BETWEEN -90 AND 90 OR pickup_lat IS NULL",
            name="pickup_lat_range",
        ),
        sa.CheckConstraint(
            "pickup_lng BETWEEN -180 AND 180 OR pickup_lng IS NULL",
            name="pickup_lng_range",
        ),
        sa.CheckConstraint(
            "dropoff_lat BETWEEN -90 AND 90 OR dropoff_lat IS NULL",
            name="dropoff_lat_range",
        ),
        sa.CheckConstraint(
            "dropoff_lng BETWEEN -180 AND 180 OR dropoff_lng IS NULL",
            name="dropoff_lng_range",
        ),
        sa.CheckConstraint(
            "distance_km >= 0 OR distance_km IS NULL",
            name="distance_nonneg",
        ),
        sa.CheckConstraint("weight_kg >= 0", name="weight_nonneg"),
        sa.CheckConstraint(
            "eta_minutes >= 0 OR eta_minutes IS NULL", name="eta_nonneg"
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["farmer_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["transporter_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["pickup_confirmed_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["delivery_confirmed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("shipments_order_idx", "shipments", ["order_id"])
    op.create_index(
        "shipments_farmer_idx",
        "shipments",
        ["farmer_id", "status", "created_at"],
    )
    op.create_index(
        "shipments_transporter_idx",
        "shipments",
        ["transporter_id", "status", "created_at"],
        postgresql_where=sa.text("transporter_id IS NOT NULL"),
    )
    op.create_index(
        "shipments_gig_feed_idx",
        "shipments",
        ["created_at"],
        postgresql_where=sa.text(
            "status = 'awaiting_transporter' "
            "AND delivery_method = 'transporter'"
        ),
    )

    op.create_table(
        "shipment_items",
        sa.Column(
            "id", PGUUID(as_uuid=True), nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("shipment_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("listing_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("crop_name", sa.Text(), nullable=False),
        sa.Column("listing_title", sa.Text(), nullable=False),
        sa.Column(
            "unit",
            ENUM(
                "kg", "g", "tonne", "bag_50kg", "bag_100kg", "crate",
                "basket", "piece", "bundle", "bunch",
                name="quantity_unit", create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_price_pesewas", sa.BigInteger(), nullable=False),
        sa.Column("line_total_pesewas", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at", sa.TIMESTAMP(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("quantity > 0", name="qty_positive"),
        sa.CheckConstraint(
            "unit_price_pesewas > 0", name="unit_price_positive"
        ),
        sa.CheckConstraint(
            "line_total_pesewas >= 0", name="line_total_nonneg"
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id"], ["shipments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"], ["listings.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "shipment_items_shipment_idx", "shipment_items", ["shipment_id"]
    )
    op.create_index(
        "shipment_items_listing_idx", "shipment_items", ["listing_id"]
    )

    op.create_table(
        "shipment_status_history",
        sa.Column(
            "id", PGUUID(as_uuid=True), nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("shipment_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column(
            "from_status",
            ENUM(
                "awaiting_transporter", "transporter_assigned", "picked_up",
                "in_transit", "delivered", "buyer_confirmed", "completed",
                "disputed", "cancelled",
                name="shipment_status", create_type=False,
            ),
            nullable=True,
        ),
        sa.Column(
            "to_status",
            ENUM(
                "awaiting_transporter", "transporter_assigned", "picked_up",
                "in_transit", "delivered", "buyer_confirmed", "completed",
                "disputed", "cancelled",
                name="shipment_status", create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("actor_id", PGUUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.TIMESTAMP(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id"], ["shipments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "shipment_status_history_shipment_idx",
        "shipment_status_history",
        ["shipment_id", "created_at"],
    )

    op.create_table(
        "shipment_handoff_codes",
        sa.Column(
            "id", PGUUID(as_uuid=True), nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("shipment_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column(
            "code_type",
            ENUM(
                "pickup", "delivery",
                name="handoff_code_type", create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("consumed_by", PGUUID(as_uuid=True), nullable=True),
        sa.Column("generated_by", PGUUID(as_uuid=True), nullable=False),
        sa.Column(
            "generated_at", sa.TIMESTAMP(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "attempts", sa.SmallInteger(), nullable=False,
            server_default=sa.text("0"),
        ),
        sa.ForeignKeyConstraint(
            ["shipment_id"], ["shipments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["consumed_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["generated_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "handoff_codes_active_idx",
        "shipment_handoff_codes",
        ["shipment_id", "code_type"],
        postgresql_where=sa.text("consumed_at IS NULL"),
    )
    op.create_index(
        "handoff_codes_expiry_idx",
        "shipment_handoff_codes",
        ["expires_at"],
        postgresql_where=sa.text("consumed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "handoff_codes_expiry_idx", table_name="shipment_handoff_codes"
    )
    op.drop_index(
        "handoff_codes_active_idx", table_name="shipment_handoff_codes"
    )
    op.drop_table("shipment_handoff_codes")

    op.drop_index(
        "shipment_status_history_shipment_idx",
        table_name="shipment_status_history",
    )
    op.drop_table("shipment_status_history")

    op.drop_index(
        "shipment_items_listing_idx", table_name="shipment_items"
    )
    op.drop_index(
        "shipment_items_shipment_idx", table_name="shipment_items"
    )
    op.drop_table("shipment_items")

    op.drop_index("shipments_gig_feed_idx", table_name="shipments")
    op.drop_index("shipments_transporter_idx", table_name="shipments")
    op.drop_index("shipments_farmer_idx", table_name="shipments")
    op.drop_index("shipments_order_idx", table_name="shipments")
    op.drop_table("shipments")
