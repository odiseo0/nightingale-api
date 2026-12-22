import asyncio
from asyncio import current_task
from datetime import datetime
from typing import Any, cast

from sqlalchemy import event, text
from sqlalchemy.engine.url import URL
from sqlalchemy.ext.asyncio import (
    async_scoped_session,
    async_sessionmaker,
    create_async_engine,
)

from src.core.constants import TZ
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
    connect_args={"server_settings": {"TimeZone": "America/Caracas"}},
)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)
AsyncScopedSession = async_scoped_session(async_session_factory, scopefunc=current_task)


@event.listens_for(engine.sync_engine, "connect")
def _sqla_on_connect(dbapi_connection: Any, _: Any) -> Any:  # pragma: no cover
    """Asyncpg always return the binary format of a datetime with timezone that's always in UTC.
    set the type codec to read dates in the desired timezone.
    """

    def timestamptz_encoder(v: float | str | datetime | None) -> datetime:
        if isinstance(v, int | float):
            return datetime.fromtimestamp(v, tz=TZ).isoformat()
        if isinstance(v, datetime):
            return v.astimezone(TZ).isoformat()
        if isinstance(v, str):
            return datetime.fromisoformat(v).astimezone(TZ).isoformat()

        raise ValueError

    # SQLAlchemy 2.1 uses run_async for awaitable driver methods in events.
    # https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html#using-awaitable-only-driver-methods-in-connection-pool-and-other-events
    dbapi_connection.run_async(
        lambda connection: connection.set_type_codec(
            schema="pg_catalog",
            typename="timestamptz",
            encoder=timestamptz_encoder,
            decoder=lambda x: datetime.fromisoformat(x).astimezone(TZ),
        ),
    )


async def warm_pool(count: int = 4) -> None:
    """Pre-open a few DB connections at startup to avoid first-request TLS/auth latency."""

    async def _ping() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    try:
        await asyncio.gather(*(_ping() for _ in range(max(1, count))), return_exceptions=True)
    except Exception:
        pass
