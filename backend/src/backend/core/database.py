# (engine, session factory, Base) updating it to use async for better flow
from enum import Enum as PyEnum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from .config import settings


engine = create_async_engine(
    # str(settings.DATABASE_URL if settings.DEBUG else 'test_url_lite'), 
    str(settings.DATABASE_URL), 
    echo = settings.DEBUG,
    pool_per_ping = True,
    pool_size = 10,
    max_overflow = 20,
)


AsyncSessionLocal = async_sessionmaker(
    bind = engine,
    expire_on_commit = False,       # # required for async: don't expire attrs after commit
    autoflush = False,
    class_= AsyncSession,
)


class Base(DeclarativeBase):
    """ All models will inherite from this. """
    pass


# We pass our enum as a postgres enum type like the column
def pg_enum(py_enum: type[PyEnum], name: str) -> ENUM:
    """
    pass python enum as postgreSQL Enum column type.
    create_type=False -> sqlalchemy will emit create type on table creation.
                         Note: the type is created once in alembic baseline
    values_callable -> store the *value* ("farmer") not the *name* ("FARMER")
    """

    return ENUM(
        py_enum,
        name = name,
        create_type = False,
        values_callable = lambda e: [m.value for m in e],
    )