from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.domain.errors import AccountNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.billing.application.charge_cases import billing_scope
from src.api.billing.domain.money import BcvRate
from src.api.billing.domain.payments import (
    BillingRateCreateRequest,
    BillingRateResponse,
    IdempotencyConflictError,
)
from src.api.billing.repository.dao import dao_exchange_rates
from src.api.subscriptions.application.access_cases import (
    CommerciallySuspended,
    ensure_commercially_available,
)
from src.api.subscriptions.application.quote_cases import (
    existing_global_bcv_dates,
    get_applicable_global_bcv_rate,
    list_global_bcv_rates,
)
from src.core import Err, Ok, Result
from src.core.db import savepoint, transaction
from src.core.db.dao import DAOIntegrityError
from src.core.schema import PaginatedResponse
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class RateDateExistsError:
    pass


async def resolve_applicable_rate(
    db: AsyncSession, account_id: UUID, paid_on: date
) -> BcvRate | None:
    """Resolve official global BCV rate and account-scoped rows, preferring the most recent date (global wins ties)."""
    global_rate = await get_applicable_global_bcv_rate(db, paid_on)
    legacy_row = await dao_exchange_rates.applicable(db, account_id, paid_on)

    if global_rate is not None and legacy_row is not Empty:
        if global_rate.rate_date >= legacy_row.rate_date:
            return BcvRate(
                rate_ves_per_usd=global_rate.rate_ves_per_usd,
                rate_date=global_rate.rate_date,
                source=global_rate.source,
            )
        return BcvRate(
            rate_ves_per_usd=legacy_row.rate_ves_per_usd,
            rate_date=legacy_row.rate_date,
            source=legacy_row.source,
        )

    if global_rate is not None:
        return BcvRate(
            rate_ves_per_usd=global_rate.rate_ves_per_usd,
            rate_date=global_rate.rate_date,
            source=global_rate.source,
        )

    if legacy_row is not Empty:
        return BcvRate(
            rate_ves_per_usd=legacy_row.rate_ves_per_usd,
            rate_date=legacy_row.rate_date,
            source=legacy_row.source,
        )

    return None


async def list_exchange_rates(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    page: int,
    shows: int,
    date_from: date | None = None,
    date_until: date | None = None,
) -> Result[
    PaginatedResponse[BillingRateResponse],
    InvalidCredential | AccessDenied | AccountNotFound,
]:
    """List official BCV billing rates (global merged with any account-scoped rows; global wins on date ties)."""
    async with transaction(db):
        scope = await billing_scope(
            db, credential, account_id, ("billing_read", "billing_review")
        )

        if isinstance(scope, Err):
            return scope

        _, account_total = await dao_exchange_rates.page_rates(
            db,
            account_id,
            1,
            1,
            date_from=date_from,
            date_until=date_until,
        )
        if account_total == 0:
            global_rows, global_total = await list_global_bcv_rates(
                db,
                page,
                shows,
                date_from=date_from,
                date_until=date_until,
            )
            response = PaginatedResponse[BillingRateResponse](
                items=[BillingRateResponse.from_row(row) for row in global_rows],
                total=global_total,
            )
        else:
            needed = page * shows
            account_rows, _ = await dao_exchange_rates.page_rates(
                db,
                account_id,
                1,
                needed,
                date_from=date_from,
                date_until=date_until,
            )
            global_rows, global_total = await list_global_bcv_rates(
                db,
                1,
                needed,
                date_from=date_from,
                date_until=date_until,
            )
            account_dates = await dao_exchange_rates.dates_in_range(
                db,
                account_id,
                date_from=date_from,
                date_until=date_until,
            )
            overlap = await existing_global_bcv_dates(db, account_dates)
            by_date: dict[date, BillingRateResponse] = {
                row.rate_date: BillingRateResponse.from_row(row) for row in account_rows
            }
            for row in global_rows:
                by_date[row.rate_date] = BillingRateResponse.from_row(row)
            merged = [by_date[d] for d in sorted(by_date, reverse=True)]
            start = (page - 1) * shows
            response = PaginatedResponse[BillingRateResponse](
                items=merged[start : start + shows],
                total=global_total + len(account_dates) - len(overlap),
            )

    return Ok(response)


async def register_exchange_rate(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    payload: BillingRateCreateRequest,
) -> Result[
    BillingRateResponse,
    InvalidCredential
    | AccessDenied
    | CommerciallySuspended
    | AccountNotFound
    | IdempotencyConflictError
    | RateDateExistsError,
]:
    """Register an account-scoped BCV billing rate with idempotent retry support (billing_review)."""
    async with transaction(db):
        scope = await billing_scope(db, credential, account_id, "billing_review")

        if isinstance(scope, Err):
            return scope

        available = await ensure_commercially_available(db, account_id)
        if isinstance(available, Err):
            return available

        existing_global = await dao_exchange_rates.get(db, payload.operation_id)
        if existing_global is not Empty:
            if existing_global.account_id != account_id:
                return Err(AccountNotFound(account_id))
            if (
                existing_global.rate_date == payload.rate_date
                and existing_global.rate_ves_per_usd == payload.rate_ves_per_usd
                and existing_global.source == payload.source
            ):
                return Ok(BillingRateResponse.from_row(existing_global))
            return Err(IdempotencyConflictError())

        existing_by_date = await dao_exchange_rates.by_date(
            db, account_id, payload.rate_date
        )
        if existing_by_date is not Empty:
            return Err(RateDateExistsError())

        now = datetime_now()
        try:
            async with savepoint(db):
                await dao_exchange_rates.insert_rate(
                    db,
                    payload.operation_id,
                    account_id,
                    payload.rate_date,
                    payload.rate_ves_per_usd,
                    payload.source,
                    scope.value.actor.user_id,
                )
        except DAOIntegrityError:
            raced_op = await dao_exchange_rates.get(db, payload.operation_id)
            if raced_op is not Empty:
                if raced_op.account_id != account_id:
                    return Err(AccountNotFound(account_id))
                if (
                    raced_op.rate_date == payload.rate_date
                    and raced_op.rate_ves_per_usd == payload.rate_ves_per_usd
                    and raced_op.source == payload.source
                ):
                    return Ok(BillingRateResponse.from_row(raced_op))
                return Err(IdempotencyConflictError())
            if (
                await dao_exchange_rates.by_date(db, account_id, payload.rate_date)
                is not Empty
            ):
                return Err(RateDateExistsError())
            raise
        await record_control(
            db,
            ControlAudit(
                account_id=account_id,
                actor_user_id=scope.value.actor.user_id,
                actor_device_id=scope.value.actor.device_id,
                action="RegisterBillingExchangeRate",
                object_type="billing_exchange_rate",
                object_key=str(payload.operation_id),
                outcome="accepted",
                correlation_id=uuid7(),
                occurred_at=now,
            ),
        )
        row = await dao_exchange_rates.by_id_in_account(
            db, payload.operation_id, account_id
        )
        response = BillingRateResponse.from_row(row)

    return Ok(response)
