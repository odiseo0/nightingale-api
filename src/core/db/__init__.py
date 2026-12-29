from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from .dao import DAO, DAOError, DAOIntegrityError, StrategyOptions
from .model import Base, Date
from .transaction import parallel_snapshot_reads, savepoint, transaction

__all__ = [
    "DAO",
    "AsyncSession",
    "Base",
    "DAOError",
    "DAOIntegrityError",
    "Date",
    "StrategyOptions",
    "get_db",
    "parallel_snapshot_reads",
    "savepoint",
    "session",
    "transaction",
]

if TYPE_CHECKING:
    from .deps import get_db, session


def __getattr__(name: str) -> object:
    if name in ("get_db", "session"):
        from . import deps

        return getattr(deps, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
