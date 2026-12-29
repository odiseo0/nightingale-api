import asyncio
from asyncio import current_task
from typing import cast

from sqlalchemy import text
from sqlalchemy.engine.url import URL
from sqlalchemy.ext.asyncio import (
    async_scoped_session,
    async_sessionmaker,
    create_async_engine,
)

from src.core.utils import deserialize_object, serialize_object
from src.settings.db_settings import db_settings

DATABASE_URL = cast("str | URL", db_settings.SQLALCHEMY_DATABASE_URI)

engine = create_async_engine(
    DATABASE_URL,
    json_serializer=serialize_object,
    json_deserializer=deserialize_object,
    pool_size=db_settings.pool_size,
    pool_timeout=db_settings.pool_timeout,
    pool_recycle=db_settings.pool_recycle,
    max_overflow=db_settings.pool_overflow,
    pool_use_lifo=True,
    pool_pre_ping=db_settings.pool_pre_ping,
    connect_args={
        "statement_cache_size": 512,
        "server_settings": {"TimeZone": "America/Caracas"},
    },
)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)
AsyncScopedSession = async_scoped_session(async_session_factory, scopefunc=current_task)


async def warm_pool(count: int = 4) -> None:
    """Pre-open a few DB connections at startup to avoid first-request TLS/auth latency."""

    async def _ping() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    await asyncio.gather(
        *(_ping() for _ in range(max(1, count))), return_exceptions=True
    )
