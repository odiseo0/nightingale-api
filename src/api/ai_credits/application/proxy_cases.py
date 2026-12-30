import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.application.balance_cases import (
    reconcile_expired_reservations_locked,
)
from src.api.ai_credits.application.topup_cases import IdempotencyConflict
from src.api.ai_credits.domain.credits import (
    as_provider_preference,
    as_task_kind,
)
from src.api.ai_credits.domain.money import (
    compute_billed_and_margin,
    estimate_provider_cost_micro_usd,
    estimate_worst_case_reservation_micro_usd,
    micro_usd_to_usd,
    resolve_model_slug,
    usd_to_micro_usd,
)
from src.api.ai_credits.domain.proxy import (
    AiCompletionRequest,
    AiCompletionResponse,
)
from src.api.ai_credits.repository.dao import (
    dao_ai_credit_balances,
    dao_ai_credit_ledger,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.access_cases import (
    CommerciallySuspended,
    ensure_commercially_available,
)
from src.core import Err, Ok, Result
from src.core.db import DAOIntegrityError, savepoint, transaction
from src.core.db.transaction import open_independent_session
from src.core.services import openrouter_client
from src.core.services.openrouter_client import (
    OpenRouterError,
    OpenRouterMessage,
    OpenRouterNotConfiguredError,
)
from src.core.utils.utils import Empty, datetime_now
from src.settings.api_settings import api_settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_logger = logging.getLogger(__name__)
# Guard against absurd upstream usage.cost crashing Decimal*1e6 or overflowing
# PostgreSQL bigint even at max ai_credits_markup_bps=100_000 (11x multiplier).
_MAX_SAFE_PROVIDER_COST_USD = Decimal("100000.00")
_CLEANUP_TASKS: set[asyncio.Task[None]] = set()


def _shield_release(
    db: AsyncSession, account_id: UUID, entry_id: UUID, reserved_micro: int
) -> asyncio.Future[None]:
    """Keep a strong reference to the cleanup task so double cancellation + GC
    cannot drop it before completion in Python 3.15."""
    task = asyncio.create_task(
        _release_pending_reservation(db, account_id, entry_id, reserved_micro)
    )
    _CLEANUP_TASKS.add(task)
    task.add_done_callback(_CLEANUP_TASKS.discard)
    return asyncio.shield(task)


@dataclass(frozen=True, slots=True)
class InsufficientCredits:
    available_micro_usd: int
    required_micro_usd: int


@dataclass(frozen=True, slots=True)
class RequestInFlight:
    pass


@dataclass(frozen=True, slots=True)
class AiProviderNotConfigured:
    pass


@dataclass(frozen=True, slots=True)
class AiProviderError:
    code: str
    status_code: int | None = None


CompletionError = (
    InvalidCredential
    | AccountNotFound
    | AccessDenied
    | CommerciallySuspended
    | IdempotencyConflict
    | RequestInFlight
    | InsufficientCredits
    | AiProviderNotConfigured
    | AiProviderError
)


async def _release_in_session(
    db: AsyncSession, account_id: UUID, entry_id: UUID, reserved_micro: int
) -> None:
    now = datetime_now()
    async with transaction(db):
        balance = await dao_ai_credit_balances.by_account(
            db, account_id, for_update=True
        )
        if balance is Empty:
            return
        entry = await dao_ai_credit_ledger.by_id(db, entry_id, for_update=True)
        if entry is Empty or entry.status != "pending":
            return
        if balance.reserved_micro_usd < reserved_micro:
            raise RuntimeError(
                f"AI credit reserved balance invariant violated for account {account_id}"
            )
        total_balance = balance.balance_micro_usd + balance.reserved_micro_usd
        released = await dao_ai_credit_ledger.finalize_pending_release(
            db,
            entry_id,
            status="released",
            balance_after_micro_usd=total_balance,
            settled_at=now,
        )
        if not released:
            return
        await dao_ai_credit_balances.update_balances(
            db,
            account_id,
            balance_micro_usd=balance.balance_micro_usd + reserved_micro,
            reserved_micro_usd=balance.reserved_micro_usd - reserved_micro,
            total_credited_micro_usd=balance.total_credited_micro_usd,
            total_billed_micro_usd=balance.total_billed_micro_usd,
            version=balance.version + 1,
            updated_at=now,
        )


async def _release_pending_reservation(
    db: AsyncSession, account_id: UUID, entry_id: UUID, reserved_micro: int
) -> None:
    """Idempotently release a pending reservation outside the upstream call.

    Uses a dedicated pooled session when bound to PostgreSQL so a double
    cancellation never races with FastAPI's get_db() closing the request session.
    """
    try:
        async with open_independent_session(db) as release_db:
            await _release_in_session(
                release_db, account_id, entry_id, reserved_micro
            )
    except Exception:  # noqa: BLE001 - TTL sweep remains as backstop; never log prompt/PII
        _logger.warning(
            "Failed to release pending AI credit reservation account_id=%s entry_id=%s",
            account_id,
            entry_id,
        )


def _compute_debit(
    available: int, billed_micro: int, released_hold: int
) -> tuple[int, int, int]:
    """Return (new_available, collected_micro, uncollected_micro)."""
    if billed_micro <= released_hold:
        return available + (released_hold - billed_micro), billed_micro, 0
    extra = billed_micro - released_hold
    if available >= extra:
        return available - extra, billed_micro, 0
    collected = released_hold + available
    return 0, collected, billed_micro - collected


async def complete_ai_request(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    payload: AiCompletionRequest,
) -> Result[AiCompletionResponse, CompletionError]:
    """Stateless OpenRouter ZDR proxy with 3-phase D03 lifecycle:

    1. Tx 1: authorize (D06), check active account & subscription, lock balance
       FOR UPDATE (without creating an empty row on early failure), reconcile
       expired reservations, check idempotency, reserve worst-case micro-USD
       (no per-role quotas, AI-O07).
    2. External HTTP call strictly outside any DB transaction.
    3. Tx 2: settle exact provider cost + markup margin atomically (including
       late recovery if TTL expired mid-flight), capping debits at available
       balance and recording uncollected_micro_usd on overrun.
    """
    model_slug = resolve_model_slug(
        api_settings.ai_model_routing_table(),
        payload.provider_preference,
        payload.task_kind,
    )
    markup_bps = api_settings.ai_credits_markup_bps
    total_input_chars = sum(len(m.content) for m in payload.messages)
    reserved_micro = estimate_worst_case_reservation_micro_usd(
        model_slug,
        total_input_chars=total_input_chars,
        message_count=len(payload.messages),
        max_tokens=payload.max_tokens,
        markup_bps=markup_bps,
    )
    ttl_seconds = api_settings.ai_credits_reservation_ttl_seconds
    secret = api_settings.openrouter_api_key
    provider_configured = bool(secret is not None and secret.get_secret_value().strip())

    entry_id = uuid7()
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if account.account.status != "active":
            return Err(AccessDenied())

        commercial = await ensure_commercially_available(db, account_id)
        match commercial:
            case Err(suspended):
                return Err(suspended)
            case Ok(_):
                pass

        now = datetime_now()
        # Fixed lock order: ai_credit_balances -> ai_credit_ledger to prevent deadlocks.
        balance = await dao_ai_credit_balances.by_account(
            db, account_id, for_update=True
        )
        if balance is not Empty:
            balance, _ = await reconcile_expired_reservations_locked(
                db, account_id, balance, now
            )

        existing = await dao_ai_credit_ledger.by_request_id(
            db, payload.request_id, for_update=True
        )
        if existing is not Empty:
            if (
                existing.account_id != account_id
                or existing.provider_preference != payload.provider_preference
                or existing.task_kind != payload.task_kind
            ):
                return Err(IdempotencyConflict())
            if existing.status == "settled":
                provider_pref = (
                    as_provider_preference(existing.provider_preference)
                    or payload.provider_preference
                )
                task_kind = as_task_kind(existing.task_kind) or payload.task_kind
                return Ok(
                    AiCompletionResponse(
                        request_id=payload.request_id,
                        duplicate=True,
                        provider_preference=provider_pref,
                        task_kind=task_kind,
                        content=None,
                        finish_reason=None,
                        prompt_tokens=existing.prompt_tokens,
                        completion_tokens=existing.completion_tokens,
                        billed_micro_usd=existing.billed_micro_usd,
                        billed_usd=micro_usd_to_usd(existing.billed_micro_usd),
                        balance_after_micro_usd=existing.balance_after_micro_usd,
                        balance_after_usd=micro_usd_to_usd(
                            existing.balance_after_micro_usd
                        ),
                    )
                )
            if existing.status == "pending":
                return Err(RequestInFlight())
            return Err(IdempotencyConflict())

        if not provider_configured:
            return Err(AiProviderNotConfigured())

        if balance is Empty or balance.balance_micro_usd < reserved_micro:
            return Err(
                InsufficientCredits(
                    available_micro_usd=0
                    if balance is Empty
                    else balance.balance_micro_usd,
                    required_micro_usd=reserved_micro,
                )
            )

        total_balance = balance.balance_micro_usd + balance.reserved_micro_usd
        new_available = balance.balance_micro_usd - reserved_micro
        new_reserved = balance.reserved_micro_usd + reserved_micro
        expires_at = now + timedelta(seconds=ttl_seconds)

        try:
            async with savepoint(db):
                await dao_ai_credit_ledger.insert_entry(
                    db,
                    {
                        "id": entry_id,
                        "account_id": account_id,
                        "entry_kind": "usage",
                        "status": "pending",
                        "request_id": payload.request_id,
                        "topup_report_id": None,
                        "provider_preference": payload.provider_preference,
                        "task_kind": payload.task_kind,
                        "model_slug": model_slug,
                        "openrouter_generation_id": None,
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "reserved_micro_usd": reserved_micro,
                        "provider_cost_micro_usd": 0,
                        "markup_bps": markup_bps,
                        "billed_micro_usd": 0,
                        "margin_micro_usd": 0,
                        "uncollected_micro_usd": 0,
                        "credit_micro_usd": 0,
                        "balance_after_micro_usd": total_balance,
                        "actor_user_id": account.actor.user_id,
                        "operator_id": None,
                        "expires_at": expires_at,
                        "settled_at": None,
                        "created_at": now,
                        "updated_at": now,
                    },
                )
        except DAOIntegrityError:
            return Err(IdempotencyConflict())

        await dao_ai_credit_balances.update_balances(
            db,
            account_id,
            balance_micro_usd=new_available,
            reserved_micro_usd=new_reserved,
            total_credited_micro_usd=balance.total_credited_micro_usd,
            total_billed_micro_usd=balance.total_billed_micro_usd,
            version=balance.version + 1,
            updated_at=now,
        )

    # Phase 2: strictly outside transaction(db).
    try:
        completion = await openrouter_client.create_chat_completion(
            model_slug=model_slug,
            messages=[
                OpenRouterMessage(role=m.role, content=m.content)
                for m in payload.messages
            ],
            max_tokens=payload.max_tokens,
            temperature=payload.temperature,
        )
    except OpenRouterNotConfiguredError:
        await _shield_release(db, account_id, entry_id, reserved_micro)
        return Err(AiProviderNotConfigured())
    except OpenRouterError as exc:
        await _shield_release(db, account_id, entry_id, reserved_micro)
        return Err(AiProviderError(code=exc.code, status_code=exc.status_code))
    except BaseException:
        await _shield_release(db, account_id, entry_id, reserved_micro)
        raise

    # Phase 3: atomic settlement in a new transaction.
    if completion.provider_cost_usd is not None:
        if completion.provider_cost_usd <= _MAX_SAFE_PROVIDER_COST_USD:
            provider_cost_micro = usd_to_micro_usd(completion.provider_cost_usd)
        else:
            _logger.warning(
                "OpenRouter usage.cost out of safe range account_id=%s "
                "request_id=%s model_slug=%s",
                account_id,
                payload.request_id,
                model_slug,
            )
            provider_cost_micro = estimate_provider_cost_micro_usd(
                model_slug,
                completion.prompt_tokens,
                completion.completion_tokens,
            )
    else:
        provider_cost_micro = estimate_provider_cost_micro_usd(
            model_slug,
            completion.prompt_tokens,
            completion.completion_tokens,
        )
    billed_micro, margin_micro = compute_billed_and_margin(
        provider_cost_micro, markup_bps
    )

    settled_at = datetime_now()
    reported_billed_micro = billed_micro
    balance_after_micro = 0
    async with transaction(db):
        balance = await dao_ai_credit_balances.ensure_and_lock(
            db, account_id, settled_at
        )
        entry = await dao_ai_credit_ledger.by_id(db, entry_id, for_update=True)
        if entry is not Empty and entry.status == "pending":
            if balance.reserved_micro_usd < reserved_micro:
                raise RuntimeError(
                    f"AI credit reserved balance invariant violated for account {account_id}"
                )
            new_reserved = balance.reserved_micro_usd - reserved_micro
            new_available, collected_micro, uncollected_micro = _compute_debit(
                balance.balance_micro_usd, billed_micro, reserved_micro
            )
            if uncollected_micro > 0:
                _logger.warning(
                    "AI credit settlement overrun account_id=%s request_id=%s "
                    "model_slug=%s reserved_micro_usd=%d billed_micro_usd=%d "
                    "uncollected_micro_usd=%d",
                    account_id,
                    payload.request_id,
                    model_slug,
                    reserved_micro,
                    billed_micro,
                    uncollected_micro,
                )
            balance_after_micro = new_available + new_reserved
            updated_row = await dao_ai_credit_ledger.finalize_pending_settlement(
                db,
                entry_id,
                openrouter_generation_id=completion.generation_id,
                prompt_tokens=completion.prompt_tokens,
                completion_tokens=completion.completion_tokens,
                provider_cost_micro_usd=provider_cost_micro,
                billed_micro_usd=billed_micro,
                margin_micro_usd=margin_micro,
                uncollected_micro_usd=uncollected_micro,
                balance_after_micro_usd=balance_after_micro,
                settled_at=settled_at,
            )
            if updated_row:
                await dao_ai_credit_balances.update_balances(
                    db,
                    account_id,
                    balance_micro_usd=new_available,
                    reserved_micro_usd=new_reserved,
                    total_credited_micro_usd=balance.total_credited_micro_usd,
                    total_billed_micro_usd=balance.total_billed_micro_usd
                    + collected_micro,
                    version=balance.version + 1,
                    updated_at=settled_at,
                )
            else:
                reported_billed_micro = 0
                balance_after_micro = (
                    balance.balance_micro_usd + balance.reserved_micro_usd
                )
        elif entry is not Empty and entry.status == "expired":
            # Mid-flight TTL expiry released the hold already; recover durably so
            # ledger, OpenRouter invoices, P&L, and HTTP response stay consistent.
            new_available, collected_micro, uncollected_micro = _compute_debit(
                balance.balance_micro_usd, billed_micro, 0
            )
            balance_after_micro = new_available + balance.reserved_micro_usd
            _logger.warning(
                "AI credit late settlement after TTL expiry account_id=%s "
                "request_id=%s model_slug=%s billed_micro_usd=%d uncollected_micro_usd=%d",
                account_id,
                payload.request_id,
                model_slug,
                billed_micro,
                uncollected_micro,
            )
            recovered = await dao_ai_credit_ledger.finalize_late_settlement(
                db,
                entry_id,
                openrouter_generation_id=completion.generation_id,
                prompt_tokens=completion.prompt_tokens,
                completion_tokens=completion.completion_tokens,
                provider_cost_micro_usd=provider_cost_micro,
                billed_micro_usd=billed_micro,
                margin_micro_usd=margin_micro,
                uncollected_micro_usd=uncollected_micro,
                balance_after_micro_usd=balance_after_micro,
                settled_at=settled_at,
            )
            if recovered:
                await dao_ai_credit_balances.update_balances(
                    db,
                    account_id,
                    balance_micro_usd=new_available,
                    reserved_micro_usd=balance.reserved_micro_usd,
                    total_credited_micro_usd=balance.total_credited_micro_usd,
                    total_billed_micro_usd=balance.total_billed_micro_usd
                    + collected_micro,
                    version=balance.version + 1,
                    updated_at=settled_at,
                )
            else:
                reported_billed_micro = 0
                balance_after_micro = (
                    balance.balance_micro_usd + balance.reserved_micro_usd
                )
        else:
            reported_billed_micro = 0
            balance_after_micro = (
                balance.balance_micro_usd + balance.reserved_micro_usd
            )
            _logger.warning(
                "AI credit reservation unavailable at settlement "
                "account_id=%s request_id=%s status=%s model_slug=%s",
                account_id,
                payload.request_id,
                "missing" if entry is Empty else entry.status,
                model_slug,
            )

    return Ok(
        AiCompletionResponse(
            request_id=payload.request_id,
            duplicate=False,
            provider_preference=payload.provider_preference,
            task_kind=payload.task_kind,
            content=completion.content,
            finish_reason=completion.finish_reason,
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
            billed_micro_usd=reported_billed_micro,
            billed_usd=micro_usd_to_usd(reported_billed_micro),
            balance_after_micro_usd=balance_after_micro,
            balance_after_usd=micro_usd_to_usd(balance_after_micro),
        )
    )
