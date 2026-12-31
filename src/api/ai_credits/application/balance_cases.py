from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.domain.credits import (
    AiCreditLedgerEntryView,
    AiCreditsBalanceResponse,
    LedgerEntryKind,
    LedgerEntryStatus,
    as_entry_kind,
    as_entry_status,
    as_payment_currency,
    as_provider_preference,
    as_task_kind,
)
from src.api.ai_credits.domain.money import (
    micro_usd_to_usd,
)
from src.api.ai_credits.repository.dao import (
    dao_ai_credit_balances,
    dao_ai_credit_ledger,
    dao_ai_credit_topup_reports,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.quote_cases import (
    CARACAS,
    get_applicable_global_bcv_rate,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import PaginatedResponse
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.ai_credits.repository.models import (
        AiCreditBalance,
        AiCreditLedger,
        AiCreditTopupReport,
    )

BalanceReadError = InvalidCredential | AccountNotFound | AccessDenied


def balance_response(
    account_id: UUID,
    row: AiCreditBalance | None,
    *,
    bcv_rate_ves: Decimal | None = None,
    bcv_rate_eur: Decimal | None = None,
    bcv_rate_date: date | None = None,
) -> AiCreditsBalanceResponse:
    if row is None:
        return AiCreditsBalanceResponse(
            account_id=account_id,
            balance_micro_usd=0,
            reserved_micro_usd=0,
            available_micro_usd=0,
            balance_usd=micro_usd_to_usd(0),
            available_usd=micro_usd_to_usd(0),
            total_credited_micro_usd=0,
            total_billed_micro_usd=0,
            updated_at=None,
            bcv_rate_ves=bcv_rate_ves,
            bcv_rate_eur=bcv_rate_eur,
            bcv_rate_date=bcv_rate_date,
        )
    total_micro = row.balance_micro_usd + row.reserved_micro_usd
    return AiCreditsBalanceResponse(
        account_id=account_id,
        balance_micro_usd=total_micro,
        reserved_micro_usd=row.reserved_micro_usd,
        available_micro_usd=row.balance_micro_usd,
        balance_usd=micro_usd_to_usd(total_micro),
        available_usd=micro_usd_to_usd(row.balance_micro_usd),
        total_credited_micro_usd=row.total_credited_micro_usd,
        total_billed_micro_usd=row.total_billed_micro_usd,
        updated_at=row.updated_at,
        bcv_rate_ves=bcv_rate_ves,
        bcv_rate_eur=bcv_rate_eur,
        bcv_rate_date=bcv_rate_date,
    )


def account_ledger_entry_view(
    row: AiCreditLedger, topup: AiCreditTopupReport | None
) -> AiCreditLedgerEntryView:
    return AiCreditLedgerEntryView(
        entry_id=row.id,
        entry_kind=as_entry_kind(row.entry_kind),
        status=as_entry_status(row.status),
        request_id=row.request_id,
        topup_report_id=row.topup_report_id,
        provider_preference=as_provider_preference(row.provider_preference),
        task_kind=as_task_kind(row.task_kind),
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        reserved_micro_usd=row.reserved_micro_usd,
        billed_micro_usd=row.billed_micro_usd,
        billed_usd=micro_usd_to_usd(row.billed_micro_usd),
        credit_micro_usd=row.credit_micro_usd,
        credit_usd=micro_usd_to_usd(row.credit_micro_usd),
        payment_currency=as_payment_currency(topup.payment_currency) if topup else None,
        paid_amount=topup.verified_amount if topup else None,
        bcv_rate_ves=topup.bcv_rate_ves if topup else None,
        effective_rate_ves=topup.effective_rate_ves if topup else None,
        fx_spread_bps=topup.fx_spread_bps if topup else None,
        balance_after_micro_usd=row.balance_after_micro_usd,
        balance_after_usd=micro_usd_to_usd(row.balance_after_micro_usd),
        created_at=row.created_at,
        settled_at=row.settled_at,
    )


async def reconcile_expired_reservations_locked(
    db: AsyncSession,
    account_id: UUID,
    balance: AiCreditBalance,
    now: datetime,
) -> tuple[AiCreditBalance, int]:
    """Idempotently release expired pending reservations while holding
    SELECT ... FOR UPDATE on ai_credit_balances for account_id."""
    expired_rows = await dao_ai_credit_ledger.expired_pending_for_account(
        db, account_id, now
    )
    if not expired_rows:
        return balance, 0

    total_balance = balance.balance_micro_usd + balance.reserved_micro_usd
    released_micro = 0
    released_count = 0
    for row in expired_rows:
        updated = await dao_ai_credit_ledger.finalize_pending_release(
            db,
            row.id,
            status="expired",
            balance_after_micro_usd=total_balance,
            settled_at=now,
        )
        if updated:
            released_micro += row.reserved_micro_usd
            released_count += 1

    if released_count == 0:
        return balance, 0

    if balance.reserved_micro_usd < released_micro:
        raise RuntimeError(
            f"AI credit reserved balance invariant violated for account {account_id}"
        )
    updated_balance = await dao_ai_credit_balances.update_balances(
        db,
        account_id,
        balance_micro_usd=balance.balance_micro_usd + released_micro,
        reserved_micro_usd=balance.reserved_micro_usd - released_micro,
        total_credited_micro_usd=balance.total_credited_micro_usd,
        total_billed_micro_usd=balance.total_billed_micro_usd,
        version=balance.version + 1,
        updated_at=now,
    )
    return updated_balance, released_count


async def reconcile_expired_reservations(
    db: AsyncSession, account_id: UUID, now: datetime | None = None
) -> int:
    """Release expired pending reservations for a single account atomically."""
    instant = now or datetime_now()
    async with transaction(db):
        balance = await dao_ai_credit_balances.by_account(
            db, account_id, for_update=True
        )
        if balance is Empty:
            return 0
        _, count = await reconcile_expired_reservations_locked(
            db, account_id, balance, instant
        )
        return count


async def reconcile_all_expired_reservations(
    db: AsyncSession, now: datetime | None = None, *, batch_limit: int = 100
) -> int:
    """Idempotent global TTL reconciliation sweep across accounts."""
    instant = now or datetime_now()
    async with transaction(db):
        account_ids = await dao_ai_credit_ledger.accounts_with_expired_pending(
            db, instant, limit=batch_limit
        )
    total_released = 0
    for account_id in account_ids:
        total_released += await reconcile_expired_reservations(
            db, account_id, now=instant
        )
    return total_released


async def get_account_balance(
    db: AsyncSession, credential: str | None, account_id: UUID
) -> Result[AiCreditsBalanceResponse, BalanceReadError]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        now = datetime_now()
        today_caracas = now.astimezone(CARACAS).date()
        rate = await get_applicable_global_bcv_rate(db, today_caracas)
        rate_ves = rate.rate_ves_per_usd if rate is not None else None
        rate_eur = rate.rate_ves_per_eur if rate is not None else None
        rate_date = rate.rate_date if rate is not None else None

        if await dao_ai_credit_ledger.has_expired_pending(db, account_id, now):
            locked = await dao_ai_credit_balances.by_account(
                db, account_id, for_update=True
            )
            if locked is not Empty:
                locked, _ = await reconcile_expired_reservations_locked(
                    db, account_id, locked, now
                )
                return Ok(
                    balance_response(
                        account_id,
                        locked,
                        bcv_rate_ves=rate_ves,
                        bcv_rate_eur=rate_eur,
                        bcv_rate_date=rate_date,
                    )
                )

        row = await dao_ai_credit_balances.by_account(db, account_id)
        return Ok(
            balance_response(
                account_id,
                None if row is Empty else row,
                bcv_rate_ves=rate_ves,
                bcv_rate_eur=rate_eur,
                bcv_rate_date=rate_date,
            )
        )


async def list_account_ledger(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    *,
    entry_kind: LedgerEntryKind | None,
    status: LedgerEntryStatus | None,
    page: int,
    shows: int,
) -> Result[PaginatedResponse[AiCreditLedgerEntryView], BalanceReadError]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        now = datetime_now()
        if await dao_ai_credit_ledger.has_expired_pending(db, account_id, now):
            locked = await dao_ai_credit_balances.by_account(
                db, account_id, for_update=True
            )
            if locked is not Empty:
                await reconcile_expired_reservations_locked(db, account_id, locked, now)

        rows, total = await dao_ai_credit_ledger.page_for_account(
            db, account_id, entry_kind=entry_kind, status=status, page=page, shows=shows
        )
        topup_ids = [r.topup_report_id for r in rows if r.topup_report_id is not None]
        topups = await dao_ai_credit_topup_reports.by_ids(db, topup_ids)
        items = [
            account_ledger_entry_view(
                row, topups.get(row.topup_report_id) if row.topup_report_id else None
            )
            for row in rows
        ]
    return Ok(PaginatedResponse[AiCreditLedgerEntryView](items=items, total=total))
