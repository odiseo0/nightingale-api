import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.errors import AccountNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.operator_cases import authenticate_operator
from src.api.subscriptions.domain.money import BcvRate, usd_to_eur, usd_to_ves
from src.api.subscriptions.domain.plans import price_for
from src.api.subscriptions.domain.quotes import (
    BcvRateCreateRequest,
    BcvRatePage,
    BcvRateResponse,
    QuoteRequest,
    QuoteResponse,
)
from src.api.subscriptions.repository.dao import (
    dao_bcv_rates,
    dao_plan_versions,
    dao_subscription_plans,
)
from src.core import Err, Ok, Result
from src.core.db import savepoint, transaction
from src.core.db.dao import DAOIntegrityError
from src.core.services.bcv_rates import (
    FetchedBcvRate,
    fetch_official_bcv_history,
    fetch_official_bcv_rate,
)
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

CARACAS = ZoneInfo("America/Caracas")


@dataclass(frozen=True, slots=True)
class RateDateExists:
    pass


@dataclass(frozen=True, slots=True)
class RateUnavailable:
    pass


@dataclass(frozen=True, slots=True)
class PlanNotFound:
    pass


@dataclass(frozen=True, slots=True)
class PlanUnavailable:
    pass


RateError = InvalidCredential | AccessDenied | RateDateExists
QuoteError = (
    InvalidCredential
    | AccountNotFound
    | AccessDenied
    | PlanNotFound
    | PlanUnavailable
    | RateUnavailable
)


def rate_response(row) -> BcvRateResponse:
    return BcvRateResponse(
        rate_id=row.id,
        rate_date=row.rate_date,
        rate_ves_per_usd=row.rate_ves_per_usd,
        rate_ves_per_eur=getattr(row, "rate_ves_per_eur", None),
        source=row.source,
        fetched_at=row.created_at,
        registered_at=row.created_at,
    )


async def register_rate(
    db: AsyncSession, token: str | None, payload: BcvRateCreateRequest
) -> Result[BcvRateResponse, RateError]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "rates")

        match operator:
            case Err(error):
                return Err(error)
            case Ok(actor):
                pass

        existing = await dao_bcv_rates.by_date(db, payload.rate_date)

        if existing is not Empty:
            return Err(RateDateExists())

        rate_id = uuid7()
        await dao_bcv_rates.insert_rate(
            db,
            rate_id,
            payload.rate_date,
            payload.rate_ves_per_usd,
            payload.source,
            actor.id,
            rate_ves_per_eur=payload.rate_ves_per_eur,
        )
        row = await dao_bcv_rates.by_date(db, payload.rate_date)

    return Ok(rate_response(row))


async def list_rates(
    db: AsyncSession, token: str | None, page: int, shows: int
) -> Result[BcvRatePage, InvalidCredential | AccessDenied]:
    operator = await authenticate_operator(db, token, "rates")

    match operator:
        case Err(error):
            return Err(error)
        case Ok(_):
            pass

    rows, total = await dao_bcv_rates.page(db, page, shows)

    return Ok(BcvRatePage(items=[rate_response(row) for row in rows], total=total))


@dataclass(frozen=True, slots=True)
class GlobalBcvRate:
    id: UUID
    rate_date: date
    rate_ves_per_usd: Decimal
    source: str
    created_at: datetime
    rate_ves_per_eur: Decimal | None = None


def _global_rate_from_row(row) -> GlobalBcvRate:
    return GlobalBcvRate(
        id=row.id,
        rate_date=row.rate_date,
        rate_ves_per_usd=row.rate_ves_per_usd,
        source=row.source,
        created_at=row.created_at,
        rate_ves_per_eur=getattr(row, "rate_ves_per_eur", None),
    )


async def get_applicable_global_bcv_rate(
    db: AsyncSession, day: date
) -> GlobalBcvRate | None:
    row = await dao_bcv_rates.latest_on_or_before(db, day)
    if row is Empty:
        return None
    return _global_rate_from_row(row)


async def list_global_bcv_rates(
    db: AsyncSession,
    page: int,
    shows: int,
    *,
    date_from: date | None = None,
    date_until: date | None = None,
) -> tuple[list[GlobalBcvRate], int]:
    rows, total = await dao_bcv_rates.page(
        db,
        page,
        shows,
        date_from=date_from,
        date_until=date_until,
    )
    return [_global_rate_from_row(row) for row in rows], total


async def existing_global_bcv_dates(db: AsyncSession, dates: list[date]) -> set[date]:
    return await dao_bcv_rates.existing_dates(db, dates)


async def persist_automatic_bcv_rate(db: AsyncSession, fetched: FetchedBcvRate) -> bool:
    async with transaction(db):
        existing = await dao_bcv_rates.by_date(db, fetched.rate_date)
        if existing is not Empty:
            if (
                existing.rate_ves_per_eur is None
                and fetched.rate_ves_per_eur is not None
            ):
                updated = await dao_bcv_rates.update_eur_rate(
                    db, existing.id, fetched.rate_ves_per_eur
                )
                if updated:
                    logging.getLogger(__name__).info(
                        "Backfilled BCV EUR rate for %s (%s)",
                        fetched.rate_date,
                        fetched.rate_ves_per_eur,
                    )
            return False
        try:
            async with savepoint(db):
                await dao_bcv_rates.insert_rate(
                    db,
                    uuid7(),
                    fetched.rate_date,
                    fetched.rate_ves_per_usd,
                    fetched.source,
                    None,
                    rate_ves_per_eur=fetched.rate_ves_per_eur,
                )
        except DAOIntegrityError:
            return False
    return True


async def persist_automatic_bcv_rates(
    db: AsyncSession, fetched_rates: list[FetchedBcvRate]
) -> int:
    if not fetched_rates:
        return 0
    async with transaction(db):
        existing = await dao_bcv_rates.existing_dates(
            db, [item.rate_date for item in fetched_rates]
        )
        to_insert = [
            {
                "id": uuid7(),
                "rate_date": item.rate_date,
                "rate_ves_per_usd": item.rate_ves_per_usd,
                "rate_ves_per_eur": item.rate_ves_per_eur,
                "source": item.source,
                "registered_by": None,
            }
            for item in fetched_rates
            if item.rate_date not in existing
        ]
        if not to_insert:
            return 0
        try:
            async with savepoint(db):
                await dao_bcv_rates.insert_rates(db, to_insert)
            return len(to_insert)
        except DAOIntegrityError:
            inserted = 0
            for row in to_insert:
                try:
                    async with savepoint(db):
                        await dao_bcv_rates.insert_rates(db, [row])
                    inserted += 1
                except DAOIntegrityError:
                    continue
            return inserted


async def sync_official_bcv_rate_once(
    session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]],
    *,
    bcv_url: str,
    fallback_url: str,
    eur_fallback_url: str | None = None,
    history_url: str | None = None,
    ca_bundle: str | None = None,
) -> int:
    inserted = 0
    fetched = await fetch_official_bcv_rate(
        bcv_url=bcv_url,
        fallback_url=fallback_url,
        eur_fallback_url=eur_fallback_url,
        ca_bundle=ca_bundle,
    )
    if fetched is not None:
        async with session_factory() as db:
            if await persist_automatic_bcv_rate(db, fetched):
                inserted += 1

    if history_url:
        today_caracas = datetime.now(CARACAS).date()
        async with session_factory() as db:
            total_count = await dao_bcv_rates.count_all(db)
            current_applicable = await dao_bcv_rates.latest_on_or_before(
                db, today_caracas
            )
            needs_backfill = (
                total_count < 2
                or current_applicable is Empty
                or (today_caracas - current_applicable.rate_date).days > 4
            )

        if needs_backfill:
            history = await fetch_official_bcv_history(history_url=history_url)
            if history:
                async with session_factory() as db:
                    inserted += await persist_automatic_bcv_rates(db, history)

    return inserted


async def sync_official_bcv_rate_locked(
    session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]],
    *,
    bcv_url: str,
    fallback_url: str,
    eur_fallback_url: str | None = None,
    history_url: str | None = None,
    ca_bundle: str | None = None,
) -> int | None:
    """Run one BCV sync iteration under a session-level PostgreSQL advisory lock (D03).

    Requires direct PostgreSQL or session-mode pooling and pool_size >= 2.
    """
    async with session_factory() as lock_db:
        conn = await dao_bcv_rates.acquire_sync_lock(lock_db)
        if conn is None:
            return None
        try:
            return await sync_official_bcv_rate_once(
                session_factory,
                bcv_url=bcv_url,
                fallback_url=fallback_url,
                eur_fallback_url=eur_fallback_url,
                history_url=history_url,
                ca_bundle=ca_bundle,
            )
        finally:
            try:
                await dao_bcv_rates.release_sync_lock(conn)
            except Exception as exc:  # noqa: BLE001 - preserve original sync outcome or error
                logging.getLogger(__name__).warning(
                    "Failed to release BCV sync advisory lock: %s", exc
                )


async def build_quote(
    db: AsyncSession, plan_code: str, periodicity: str, now: datetime
) -> Result[QuoteResponse, PlanNotFound | PlanUnavailable | RateUnavailable]:
    """Latest plan version priced with the most recent BCV rate published on or
    before today in America/Caracas (D22); nothing is persisted or activated."""
    plan = await dao_subscription_plans.by_code(db, plan_code)

    if plan is Empty:
        return Err(PlanNotFound())

    if plan.status == "retired":
        return Err(PlanUnavailable())

    version = await dao_plan_versions.latest_version(db, plan.id)
    assert version is not Empty
    today = now.astimezone(CARACAS).date()
    rate_row = await dao_bcv_rates.latest_on_or_before(db, today)

    if rate_row is Empty:
        return Err(RateUnavailable())

    amount_usd = price_for(version, periodicity)
    rate = BcvRate(
        rate_ves_per_usd=rate_row.rate_ves_per_usd,
        rate_date=rate_row.rate_date,
        source=rate_row.source,
    )

    amount_ves = usd_to_ves(amount_usd, rate)
    if amount_ves <= 0:
        return Err(RateUnavailable())

    rate_eur = getattr(rate_row, "rate_ves_per_eur", None)
    raw_eur = (
        usd_to_eur(amount_usd, rate.rate_ves_per_usd, rate_eur)
        if rate_eur is not None
        else None
    )
    amount_eur = raw_eur if raw_eur is not None and raw_eur > 0 else None

    return Ok(
        QuoteResponse(
            quote_id=uuid7(),
            plan_code=plan_code,
            plan_version=version.version,
            periodicity=periodicity,
            amount_usd=amount_usd,
            bcv_rate=rate.rate_ves_per_usd,
            bcv_rate_eur=rate_eur,
            bcv_rate_date=rate.rate_date,
            bcv_rate_source=rate.source,
            bcv_rate_fetched_at=rate_row.created_at,
            amount_ves=amount_ves,
            amount_eur=amount_eur,
            quoted_at=now,
        )
    )


async def create_quote(
    db: AsyncSession, credential: str | None, account_id: UUID, payload: QuoteRequest
) -> Result[QuoteResponse, QuoteError]:
    context = await get_account_context(db, credential, account_id, require_device=True)

    match context:
        case Err(error):
            return Err(error)
        case Ok(account):
            pass

    if not account.owner:
        return Err(AccessDenied())

    return await build_quote(db, payload.plan_code, payload.periodicity, datetime_now())
