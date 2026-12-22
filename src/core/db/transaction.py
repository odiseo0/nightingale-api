from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Literal, TypeVar

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from .dao import DAOError

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")
_SNAPSHOT_ID_RE = re.compile(r"^[0-9A-Fa-f]+-[0-9A-Fa-f]+-\d+$")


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
    async with db.begin_nested():
        yield


async def parallel_snapshot_reads(
    db: AsyncSession,
    tasks: Sequence[Callable[[AsyncSession], Awaitable[T]]],
    *,
    max_concurrency: int = 5,
) -> list[T]:
    """Run independent read-only tasks concurrently on one exported REPEATABLE READ snapshot."""
    if not tasks:
        return []
    if len(tasks) == 1 or not hasattr(db, "execute") or getattr(db, "bind", None) is None:
        return [await fn(db) for fn in tasks]

    try:
        async with savepoint(db):
            snap_id = str(
                (await db.execute(text("SELECT pg_export_snapshot()"))).scalar_one()
            )
    except DBAPIError:
        return [await fn(db) for fn in tasks]

    if _SNAPSHOT_ID_RE.fullmatch(snap_id) is None:
        return [await fn(db) for fn in tasks]

    from .session import async_session_factory

    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def _run(fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
        async with semaphore, async_session_factory() as sub:
            async with sub.begin():
                await sub.connection(
                    execution_options={"isolation_level": "REPEATABLE READ"}
                )
                await sub.execute(text("SET TRANSACTION READ ONLY"))
                await sub.execute(text(f"SET TRANSACTION SNAPSHOT '{snap_id}'"))
                return await fn(sub)

    return list(await asyncio.gather(*(_run(fn) for fn in tasks)))
