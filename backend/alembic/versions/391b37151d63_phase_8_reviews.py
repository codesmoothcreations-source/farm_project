"""phase 8 — reviews

Revision ID: <Alembic-generated>
Revises: <Alembic-generated>
"""
from __future__ import annotations

from typing import Union, Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, UUID as PGUUID

# revision identifiers, used by Alembic.
revision: str = '391b37151d63'
down_revision: Union[str, Sequence[str], None] = 'fa1dccbc1143'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reviews",
        sa.Column(
            "id",
            PGUUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "shipment_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("shipments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewee_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewee_type",
            ENUM(
                "farmer", "transporter",
                name="payee_type",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        sa.CheckConstraint(
            "length(comment) <= 1000", name="comment_length"
        ),
        sa.UniqueConstraint(
            "shipment_id",
            "reviewee_id",
            name="one_review_per_reviewee_per_shipment",
        ),
    )
    op.create_index(
        "reviews_reviewee_idx",
        "reviews",
        ["reviewee_id", "reviewee_type", "created_at"],
    )
    op.create_index("reviews_shipment_idx", "reviews", ["shipment_id"])


def downgrade() -> None:
    op.drop_index("reviews_shipment_idx", table_name="reviews")
    op.drop_index("reviews_reviewee_idx", table_name="reviews")
    op.drop_table("reviews")