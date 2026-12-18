from sqlalchemy.ext.asyncio import AsyncSession

from .dao import DAO, DAOError, DAOIntegrityError, StrategyOptions
from .model import Base, Date
from .transaction import savepoint, transaction

__all__ = [
    "AsyncSession",
    "Base",
    "DAO",
    "DAOError",
    "DAOIntegrityError",
    "Date",
    "StrategyOptions",
    "get_db",
    "savepoint",
    "session",
    "transaction",
]


def __getattr__(name: str) -> object:
    if name in ("get_db", "session"):
        from . import deps

        return getattr(deps, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
