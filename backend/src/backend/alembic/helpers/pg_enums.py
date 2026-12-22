"""Single source of truth for Postgres enum types.

Usage in a migration:

    from alembic.helpers.pg_enums import ensure_all_enums
    def upgrade():
        ensure_all_enums()   # first, before any op.create_table
        op.create_table(...)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# Every enum from SCHEMA v3. Type name -> literal values.
ENUMS: dict[str, tuple[str, ...]] = {
    "user_role": ("farmer", "buyer", "transporter", "admin"),
    "user_status": ("active", "suspended", "deactivated"),
    "verification_status": ("unverified", "pending", "verified", "rejected"),
    "phone_type": ("primary", "secondary", "momo_payout"),
    "momo_network": ("mtn", "telecel", "airteltigo"),
    "buyer_type": (
        "individual", "trader", "restaurant", "processor", "retailer", "other",
    ),
    "vehicle_type": (
        "motorbike", "tricycle", "pickup", "small_truck",
        "medium_truck", "large_truck", "refrigerated_truck",
    ),
    "transporter_availability": ("available", "busy", "offline"),
    "crop_category": (
        "cereal", "legume", "tuber", "vegetable", "fruit",
        "cash_crop", "spice", "livestock", "poultry", "other",
    ),
    "quality_grade": ("ungraded", "grade_a", "grade_b", "grade_c", "mixed"),
    "quantity_unit": (
        "kg", "g", "tonne", "bag_50kg", "bag_100kg",
        "crate", "basket", "piece", "bundle", "bunch",
    ),
    "delivery_method": ("pickup", "farmer_delivery", "transporter"),
    "listing_status": (
        "draft", "active", "paused", "sold_out", "expired", "removed",
    ),
    "enquiry_status": ("open", "replied", "accepted", "declined", "closed"),
    "order_status": (
        "pending", "accepted", "rejected", "in_transit",
        "delivered", "completed", "cancelled", "disputed",
    ),
    "shipment_status": (
        "awaiting_transporter", "transporter_assigned", "picked_up",
        "in_transit", "delivered", "buyer_confirmed", "completed",
        "disputed", "cancelled",
    ),
    "handoff_code_type": ("pickup", "delivery"),
    "payment_status": ("initiated", "pending", "success", "failed", "refunded"),
    "payout_status": ("pending", "processing", "paid", "failed", "cancelled"),
    "payee_type": ("farmer", "transporter"),
    "statement_status": ("draft", "final", "paid"),
    "notification_channel": ("in_app", "email", "sms", "push"),
    "otp_purpose": ("verify_email", "verify_phone", "two_factor"),
    "livestream_status": (
        "scheduled", "live", "ended", "cancelled", "failed",
    ),
}


def ensure_all_enums() -> None:
    """Idempotently CREATE TYPE for every enum that doesn't exist yet.

    Safe on a DB that already has some of these types (e.g. from an earlier
    baseline) because each CREATE is guarded by an IF NOT EXISTS check.
    """
    for name, values in ENUMS.items():
        literals = ", ".join(f"'{v}'" for v in values)
        op.execute(
            sa.text(
                f"""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM pg_type t
                        JOIN pg_namespace n ON n.oid = t.typnamespace
                        WHERE t.typname = '{name}'
                          AND n.nspname = 'public'
                    ) THEN
                        CREATE TYPE {name} AS ENUM ({literals});
                    END IF;
                END
                $$;
                """
            )
        )


def drop_all_enums() -> None:
    """Drop every enum type. ONLY safe after all dependent tables are gone."""
    for name in ENUMS:
        op.execute(sa.text(f"DROP TYPE IF EXISTS {name} CASCADE"))