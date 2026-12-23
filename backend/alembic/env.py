"""
Alembic environment — async-capable.

Runs migrations against an asyncpg engine by bridging through
`connection.run_sync(...)`. Reads the DB URL from `settings.DATABASE_URL`
(not alembic.ini) so there's a single source of truth.
"""

import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

# ── Ensure `backend.*` is importable ───────────────────────────────────
# env.py lives at <root>/alembic/env.py; src-layout is <root>/src/backend/.
# Adding <root>/src to sys.path lets `from backend.core...` resolve
# regardless of what directory the user runs `alembic` from.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
# ───────────────────────────────────────────────────────────────────────

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

from backend.core.config import settings
from backend.core.database import Base
# Importing `registry` registers EVERY model with Base.metadata so
# `--autogenerate` sees them all. Without this, autogenerate produces
# an empty migration.
from backend.core import registry  # noqa: F401


# Alembic Config object — access to values in alembic.ini.
config = context.config

# Single source of truth for the DB URL.
url = settings.DATABASE_URL
if hasattr(url, "get_secret_value"):
    url = url.get_secret_value()
config.set_main_option("sqlalchemy.url", str(url))

# Python logging config from alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# What --autogenerate diffs against.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting to a DB."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,             # detect column type changes
        compare_server_default=True,   # detect server_default changes
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Synchronous body — called by `connection.run_sync(...)`.

    `connection` here is a sync wrapper around the async driver;
    `context.configure(connection=...)` is correct (NOT `context.config`).
    """
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Build an async engine from alembic.ini and run migrations."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        # run_sync expects the CALLABLE, not a call. It passes `connection`
        # into do_run_migrations itself.
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Entry point for online mode — runs the async migration."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()