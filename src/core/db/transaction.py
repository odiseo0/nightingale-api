from __future__ import annotations

import asyncio
import re
import weakref
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Literal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from .dao import DAOError, catch_sqlalchemy_exception

_SNAPSHOT_ID_RE = re.compile(r"^[0-9A-Fa-f]+-[0-9A-Fa-f]+-\d+$")
_UNSET = object()
_POOL_SEMAPHORES: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, asyncio.Semaphore
] = weakref.WeakKeyDictionary()


def is_bound_session(db: object) -> bool:
    """True only for real SQLAlchemy AsyncSessions bound to an engine or connection."""
    return isinstance(db, AsyncSession) and isinstance(
        db.bind, AsyncEngine | AsyncConnection
    )


@asynccontextmanager
async def open_independent_session(db: AsyncSession) -> AsyncGenerator[AsyncSession]:
    """Open a separate pooled AsyncSession on the same AsyncEngine as db.

    Prevents sharing a request-scoped session across asyncio.shield() cleanup
    when a request is cancelled and FastAPI closes the original session.
    """
    if isinstance(db, AsyncSession) and isinstance(db.bind, AsyncEngine):
        async with AsyncSession(bind=db.bind, expire_on_commit=False) as fresh:
            yield fresh
    else:
        yield db


def _global_snapshot_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _POOL_SEMAPHORES.get(loop)
    if semaphore is None:
        from src.settings.db_settings import db_settings

        semaphore = asyncio.Semaphore(max(2, db_settings.pool_size - 2))
        _POOL_SEMAPHORES[loop] = semaphore
    return semaphore


@asynccontextmanager
async def transaction(
    db: AsyncSession,
    *,
    isolation_level: Literal["REPEATABLE READ"] | None = None,
) -> AsyncGenerator[None]:
    """Own one transaction on the given session; DAO calls must use commit=False."""
    # begin commits on success and rolls back on error; it rejects nested scopes.
    # https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html#sqlalchemy.ext.asyncio.AsyncSession.begin
    try:
        async with db.begin():
            if isolation_level is not None:
                # Set isolation before the first statement on this connection.
                # https://docs.sqlalchemy.org/en/21/orm/session_transaction.html#setting-isolation-for-individual-transactions
                await db.connection(
                    execution_options={"isolation_level": isolation_level}
                )
            yield
    except DBAPIError as error:
        # Include failures at commit (for example, deferred constraints) in the
        # same technical error boundary as DAO calls, after begin rolls back.
        raise DAOError from error


@asynccontextmanager
async def savepoint(db: AsyncSession) -> AsyncGenerator[None]:
    """Revert a guarded effect without committing or replacing its transaction."""
    # Releasing a savepoint does not commit the outer operation.
    # https://docs.sqlalchemy.org/en/21/orm/session_transaction.html#using-savepoint
    with catch_sqlalchemy_exception():
        async with db.begin_nested():
            yield


async def export_snapshot(db: AsyncSession) -> str | None:
    """Export one repeatable-read snapshot id for reuse across parallel read waves."""
    if (
        not isinstance(db, AsyncSession)
        or not isinstance(db.bind, AsyncEngine)
        or not db.in_transaction()
        or db.in_nested_transaction()
    ):
        return None
    # Non-failing pre-check avoids aborting the outer transaction when
    # running on a standby or outside REPEATABLE READ / SERIALIZABLE.
    isolation, in_recovery = (
        await db.execute(
            text("SELECT current_setting('transaction_isolation'), pg_is_in_recovery()")
        )
    ).one()
    if in_recovery or str(isolation).lower() not in (
        "repeatable read",
        "serializable",
    ):
        return None
    with catch_sqlalchemy_exception():
        # Must execute directly on the outer REPEATABLE READ transaction;
        # PostgreSQL forbids pg_export_snapshot() inside a subtransaction.
        snap_id = str(
            (await db.execute(text("SELECT pg_export_snapshot()"))).scalar_one()
        )
    return snap_id if _SNAPSHOT_ID_RE.fullmatch(snap_id) is not None else None


async def parallel_snapshot_reads[T](
    db: AsyncSession,
    tasks: Sequence[Callable[[AsyncSession], Awaitable[T]]],
    *,
    max_concurrency: int = 4,
    snapshot_id: str | None | object = _UNSET,
) -> list[T]:
    """Run independent read-only tasks concurrently on one exported REPEATABLE READ snapshot."""
    if not tasks:
        return []
    if (
        len(tasks) == 1
        or not isinstance(db, AsyncSession)
        or not isinstance(db.bind, AsyncEngine)
    ):
        return [await fn(db) for fn in tasks]

    raw_snap = await export_snapshot(db) if snapshot_id is _UNSET else snapshot_id
    snap_id = raw_snap if isinstance(raw_snap, str) else None
    if snap_id is None or _SNAPSHOT_ID_RE.fullmatch(snap_id) is None:
        return [await fn(db) for fn in tasks]

    bind = db.bind
    local_semaphore = asyncio.Semaphore(max(1, max_concurrency))
    global_semaphore = _global_snapshot_semaphore()

    async def _run(fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
        async with (
            local_semaphore,
            global_semaphore,
            AsyncSession(bind=bind, expire_on_commit=False) as sub,
            sub.begin(),
        ):
            await sub.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
            await sub.execute(text("SET TRANSACTION READ ONLY"))
            await sub.execute(text(f"SET TRANSACTION SNAPSHOT '{snap_id}'"))
            return await fn(sub)

    return list(await asyncio.gather(*(_run(fn) for fn in tasks)))
