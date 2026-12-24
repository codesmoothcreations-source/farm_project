"""phase 9 — notifications + audit logs

Revision ID: <Alembic-generated>
Revises: <Alembic-generated>
"""
from __future__ import annotations

from typing import Union, Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, INET, JSONB, UUID as PGUUID

# revision identifiers, used by Alembic.
revision: str = 'b5ff8f565927'
down_revision: Union[str, Sequence[str], None] = '25236c8ab80d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None



def upgrade() -> None:
    # Defensive enum — skips if already present
    op.execute(sa.text("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'notification_channel') THEN
                CREATE TYPE notification_channel AS ENUM
                    ('in_app','email','sms','push');
            END IF;
        END
        $$;
    """))

    # notifications
    op.create_table(
        "notifications",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("channel",
                  ENUM("in_app", "email", "sms", "push",
                       name="notification_channel",
                       create_type=False),
                  nullable=False,
                  server_default=sa.text("'in_app'")),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("data", JSONB(), nullable=False,
                  server_default=sa.text("'{}'")),
        sa.Column("read_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
    )
    op.create_index(
        "notifications_user_unread_idx", "notifications",
        ["user_id", "created_at"],
        postgresql_where=sa.text("read_at IS NULL"),
    )
    op.create_index(
        "notifications_user_idx", "notifications",
        ["user_id", "created_at"],
    )

    # audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), primary_key=True,
                  autoincrement=True),
        sa.Column("actor_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("users.id"), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Text(), nullable=False),
        sa.Column("meta", JSONB(), nullable=False,
                  server_default=sa.text("'{}'")),
        sa.Column("ip", INET(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
    )
    op.create_index(
        "audit_logs_entity_idx", "audit_logs",
        ["entity_type", "entity_id", "created_at"],
    )
    op.create_index(
        "audit_logs_actor_idx", "audit_logs",
        ["actor_id", "created_at"],
        postgresql_where=sa.text("actor_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("audit_logs_actor_idx", table_name="audit_logs")
    op.drop_index("audit_logs_entity_idx", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("notifications_user_idx", table_name="notifications")
    op.drop_index("notifications_user_unread_idx", table_name="notifications")
    op.drop_table("notifications")