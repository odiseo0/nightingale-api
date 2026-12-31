import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.domain.credits import (
    AiCreditsQuoteQuery,
    AiCreditsQuoteResponse,
    AiCreditTopupEvidenceView,
    AiCreditTopupReportCreateRequest,
    AiCreditTopupReportResponse,
    TopupReportStatus,
    as_evidence_content_type,
    as_payment_currency,
    as_topup_status,
)
from src.api.ai_credits.domain.money import (
    EVIDENCE_MAX_BYTES,
    compute_bcv_base_ves,
    compute_effective_ves_rate,
    compute_eur_from_effective_ves,
    compute_eur_from_usd,
    compute_ves_amount,
    usd_to_micro_usd,
)
from src.api.ai_credits.repository.dao import (
    dao_ai_credit_topup_evidences,
    dao_ai_credit_topup_reports,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.quote_cases import (
    CARACAS,
    get_applicable_global_bcv_rate,
)
from src.core import Err, Ok, Result
from src.core.db import DAOError, DAOIntegrityError, savepoint, transaction
from src.core.schema import PaginatedResponse
from src.core.services import report_storage
from src.core.services.private_evidence import validate_capture
from src.core.utils.utils import Empty, datetime_now
from src.settings.api_settings import api_settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.ai_credits.repository.models import (
        AiCreditTopupEvidence,
        AiCreditTopupReport,
    )

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RateUnavailable:
    pass


@dataclass(frozen=True, slots=True)
class IdempotencyConflict:
    pass


@dataclass(frozen=True, slots=True)
class MethodCurrencyMismatch:
    pass


@dataclass(frozen=True, slots=True)
class ReportNotFound:
    pass


@dataclass(frozen=True, slots=True)
class ReportNotPending:
    pass


@dataclass(frozen=True, slots=True)
class EvidenceAlreadyPresent:
    pass


@dataclass(frozen=True, slots=True)
class EvidenceTooLarge:
    pass


@dataclass(frozen=True, slots=True)
class EvidenceRejected:
    reason: str


@dataclass(frozen=True, slots=True)
class EvidenceNotFound:
    pass


@dataclass(frozen=True, slots=True)
class StorageUnavailable:
    pass


QuoteError = InvalidCredential | AccountNotFound | AccessDenied | RateUnavailable
SubmitTopupError = (
    InvalidCredential
    | AccountNotFound
    | AccessDenied
    | RateUnavailable
    | IdempotencyConflict
    | MethodCurrencyMismatch
)
UploadEvidenceError = (
    InvalidCredential
    | AccountNotFound
    | AccessDenied
    | ReportNotFound
    | ReportNotPending
    | EvidenceAlreadyPresent
    | EvidenceTooLarge
    | EvidenceRejected
    | StorageUnavailable
)
DownloadEvidenceError = (
    InvalidCredential
    | AccountNotFound
    | AccessDenied
    | ReportNotFound
    | EvidenceNotFound
    | StorageUnavailable
)


def evidence_view(row: AiCreditTopupEvidence) -> AiCreditTopupEvidenceView:
    return AiCreditTopupEvidenceView(
        evidence_id=row.id,
        content_type=as_evidence_content_type(row.content_type),
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        uploaded_at=row.created_at,
    )


def topup_report_view(
    row: AiCreditTopupReport, evidence: AiCreditTopupEvidence | None
) -> AiCreditTopupReportResponse:
    return AiCreditTopupReportResponse(
        report_id=row.id,
        account_id=row.account_id,
        status=as_topup_status(row.status),
        credit_usd=row.credit_usd,
        credit_micro_usd=row.credit_micro_usd,
        payment_currency=as_payment_currency(row.payment_currency),
        expected_amount=row.expected_amount,
        bcv_rate_id=row.bcv_rate_id,
        bcv_rate_ves=row.bcv_rate_ves,
        bcv_rate_date=row.bcv_rate_date,
        bcv_rate_fetched_at=row.bcv_rate_fetched_at,
        fx_spread_bps=row.fx_spread_bps,
        effective_rate_ves=row.effective_rate_ves,
        declared_paid_on=row.declared_paid_on,
        declared_amount=row.declared_amount,
        declared_method=row.declared_method,
        declared_reference_last4=row.declared_reference_last4,
        declared_note=row.declared_note,
        evidence=evidence_view(evidence) if evidence is not None else None,
        reviewed_at=row.reviewed_at,
        verified_paid_on=row.verified_paid_on,
        verified_amount=row.verified_amount,
        rejection_reason=row.rejection_reason,
        created_at=row.created_at,
        version=row.version,
    )


async def get_topup_quote(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: AiCreditsQuoteQuery,
) -> Result[AiCreditsQuoteResponse, QuoteError]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner:
            return Err(AccessDenied())

        now = datetime_now()
        credit_micro = usd_to_micro_usd(query.credit_usd)
        today_caracas = now.astimezone(CARACAS).date()
        rate = await get_applicable_global_bcv_rate(db, today_caracas)
        fresh_rate = (
            rate
            if rate is not None
            and (today_caracas - rate.rate_date).days
            <= api_settings.ai_credits_bcv_rate_max_age_days
            else None
        )

        if query.currency == "USD":
            rate_eur = fresh_rate.rate_ves_per_eur if fresh_rate is not None else None
            raw_ves = (
                compute_bcv_base_ves(query.credit_usd, fresh_rate.rate_ves_per_usd)
                if fresh_rate is not None
                else None
            )
            amount_ves = raw_ves if raw_ves is not None and raw_ves > 0 else None
            raw_eur = (
                compute_eur_from_usd(
                    query.credit_usd, fresh_rate.rate_ves_per_usd, rate_eur
                )
                if fresh_rate is not None and rate_eur is not None
                else None
            )
            amount_eur = raw_eur if raw_eur is not None and raw_eur > 0 else None
            return Ok(
                AiCreditsQuoteResponse(
                    credit_usd=query.credit_usd,
                    credit_micro_usd=credit_micro,
                    currency="USD",
                    amount_due=query.credit_usd,
                    amount_usd=query.credit_usd,
                    amount_ves=amount_ves,
                    amount_eur=amount_eur,
                    bcv_rate_id=fresh_rate.id if fresh_rate is not None else None,
                    bcv_rate_ves=(
                        fresh_rate.rate_ves_per_usd if fresh_rate is not None else None
                    ),
                    bcv_rate_eur=rate_eur,
                    bcv_rate_date=(
                        fresh_rate.rate_date if fresh_rate is not None else None
                    ),
                    bcv_rate_source=(
                        fresh_rate.source if fresh_rate is not None else None
                    ),
                    bcv_rate_fetched_at=(
                        fresh_rate.created_at if fresh_rate is not None else None
                    ),
                    fx_spread_bps=0,
                    effective_rate_ves=None,
                    quoted_at=now,
                )
            )

        if fresh_rate is None:
            return Err(RateUnavailable())

        spread_bps = api_settings.ai_credits_ves_spread_bps
        effective_rate = compute_effective_ves_rate(
            fresh_rate.rate_ves_per_usd, spread_bps
        )
        amount_ves = compute_ves_amount(query.credit_usd, effective_rate)
        if amount_ves <= 0:
            return Err(RateUnavailable())

        rate_eur = fresh_rate.rate_ves_per_eur
        raw_eur = (
            compute_eur_from_effective_ves(query.credit_usd, effective_rate, rate_eur)
            if rate_eur is not None
            else None
        )
        amount_eur = raw_eur if raw_eur is not None and raw_eur > 0 else None

        return Ok(
            AiCreditsQuoteResponse(
                credit_usd=query.credit_usd,
                credit_micro_usd=credit_micro,
                currency="VES",
                amount_due=amount_ves,
                amount_usd=query.credit_usd,
                amount_ves=amount_ves,
                amount_eur=amount_eur,
                bcv_rate_id=fresh_rate.id,
                bcv_rate_ves=fresh_rate.rate_ves_per_usd,
                bcv_rate_eur=rate_eur,
                bcv_rate_date=fresh_rate.rate_date,
                bcv_rate_source=fresh_rate.source,
                bcv_rate_fetched_at=fresh_rate.created_at,
                fx_spread_bps=spread_bps,
                effective_rate_ves=effective_rate,
                quoted_at=now,
            )
        )


_KNOWN_PLATFORM_METHOD_CURRENCIES: dict[str, str] = {
    "binance_usdt": "USD",
    "binance (usdt)": "USD",
    "pago_movil": "VES",
    "pago móvil": "VES",
    "pago movil": "VES",
    "bank_transfer": "VES",
    "transferencia": "VES",
}


def _same_report_intent(
    row: AiCreditTopupReport,
    account_id: UUID,
    payload: AiCreditTopupReportCreateRequest,
) -> bool:
    return (
        row.account_id == account_id
        and row.credit_usd == payload.credit_usd
        and row.payment_currency == payload.payment_currency
        and row.declared_paid_on == payload.declared_paid_on
        and row.declared_amount == payload.declared_amount
        and row.declared_method == payload.declared_method
        and row.declared_reference_last4 == payload.declared_reference_last4
        and row.declared_note == payload.declared_note
    )


async def submit_topup_report(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    payload: AiCreditTopupReportCreateRequest,
) -> Result[AiCreditTopupReportResponse, SubmitTopupError]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner or account.account.status != "active":
            return Err(AccessDenied())

        expected_method_currency = _KNOWN_PLATFORM_METHOD_CURRENCIES.get(
            payload.declared_method.strip().lower()
        )
        if (
            expected_method_currency is not None
            and expected_method_currency != payload.payment_currency
        ):
            return Err(MethodCurrencyMismatch())

        existing = await dao_ai_credit_topup_reports.get(db, payload.operation_id)
        if existing is not Empty:
            if not _same_report_intent(existing, account_id, payload):
                return Err(IdempotencyConflict())
            ev = await dao_ai_credit_topup_evidences.by_report(db, existing.id)
            return Ok(topup_report_view(existing, None if ev is Empty else ev))

        now = datetime_now()
        credit_micro = usd_to_micro_usd(payload.credit_usd)

        if payload.payment_currency == "USD":
            expected_amount = payload.credit_usd
            bcv_rate_id = None
            bcv_rate_ves = None
            bcv_rate_date = None
            bcv_rate_fetched_at = None
            fx_spread_bps = 0
            effective_rate_ves = None
        else:
            today_caracas = now.astimezone(CARACAS).date()
            rate = await get_applicable_global_bcv_rate(db, today_caracas)
            if (
                rate is None
                or (today_caracas - rate.rate_date).days
                > api_settings.ai_credits_bcv_rate_max_age_days
            ):
                return Err(RateUnavailable())
            fx_spread_bps = api_settings.ai_credits_ves_spread_bps
            effective_rate_ves = compute_effective_ves_rate(
                rate.rate_ves_per_usd, fx_spread_bps
            )
            expected_amount = compute_ves_amount(payload.credit_usd, effective_rate_ves)
            if expected_amount <= 0:
                return Err(RateUnavailable())
            bcv_rate_id = rate.id
            bcv_rate_ves = rate.rate_ves_per_usd
            bcv_rate_date = rate.rate_date
            bcv_rate_fetched_at = rate.created_at

        try:
            async with savepoint(db):
                row = await dao_ai_credit_topup_reports.insert_report(
                    db,
                    {
                        "id": payload.operation_id,
                        "account_id": account_id,
                        "status": "pending",
                        "credit_usd": payload.credit_usd,
                        "credit_micro_usd": credit_micro,
                        "payment_currency": payload.payment_currency,
                        "expected_amount": expected_amount,
                        "bcv_rate_id": bcv_rate_id,
                        "bcv_rate_ves": bcv_rate_ves,
                        "bcv_rate_date": bcv_rate_date,
                        "bcv_rate_fetched_at": bcv_rate_fetched_at,
                        "fx_spread_bps": fx_spread_bps,
                        "effective_rate_ves": effective_rate_ves,
                        "declared_paid_on": payload.declared_paid_on,
                        "declared_amount": payload.declared_amount,
                        "declared_method": payload.declared_method,
                        "declared_reference_last4": payload.declared_reference_last4,
                        "declared_note": payload.declared_note,
                        "submitted_by": account.actor.user_id,
                        "created_at": now,
                        "updated_at": now,
                    },
                )
        except DAOIntegrityError:
            raced = await dao_ai_credit_topup_reports.get(db, payload.operation_id)
            if raced is Empty:
                raise
            if not _same_report_intent(raced, account_id, payload):
                return Err(IdempotencyConflict())
            ev = await dao_ai_credit_topup_evidences.by_report(db, raced.id)
            return Ok(topup_report_view(raced, None if ev is Empty else ev))
        return Ok(topup_report_view(row, None))


async def list_topup_reports(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    status: TopupReportStatus | None,
    page: int,
    shows: int,
) -> Result[
    PaginatedResponse[AiCreditTopupReportResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner:
            return Err(AccessDenied())

        rows, total = await dao_ai_credit_topup_reports.page_for_account(
            db, account_id, status, page, shows
        )
        evidences = await dao_ai_credit_topup_evidences.by_reports(
            db, [r.id for r in rows]
        )
        items = [topup_report_view(r, evidences.get(r.id)) for r in rows]
    return Ok(PaginatedResponse[AiCreditTopupReportResponse](items=items, total=total))


async def get_topup_report(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    report_id: UUID,
) -> Result[
    AiCreditTopupReportResponse,
    InvalidCredential | AccountNotFound | AccessDenied | ReportNotFound,
]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner:
            return Err(AccessDenied())

        row = await dao_ai_credit_topup_reports.for_account(db, report_id, account_id)
        if row is Empty:
            return Err(ReportNotFound())
        ev = await dao_ai_credit_topup_evidences.by_report(db, row.id)
        return Ok(topup_report_view(row, None if ev is Empty else ev))


async def _check_report_evidence_state(
    db: AsyncSession, account_id: UUID, report_id: UUID, *, lock: bool
) -> Result[None, ReportNotFound | ReportNotPending | EvidenceAlreadyPresent]:
    report = await dao_ai_credit_topup_reports.for_account(
        db, report_id, account_id, lock=lock
    )
    if report is Empty:
        return Err(ReportNotFound())
    if report.status != "pending":
        return Err(ReportNotPending())
    if (await dao_ai_credit_topup_evidences.by_report(db, report_id)) is not Empty:
        return Err(EvidenceAlreadyPresent())
    return Ok(None)


_CLEANUP_TASKS: set[asyncio.Task[None]] = set()


async def _compensate_storage_delete(storage_key: str, evidence_id: UUID) -> None:
    """D03 compensation: remove stored object strictly outside transaction(db).

    Holds a strong task reference and catches Exception inside the inner task
    so double cancellation + GC cannot drop it or emit an unretrieved task error.
    """

    async def _delete_quietly() -> None:
        try:
            await report_storage.delete(storage_key)
        except Exception:  # noqa: BLE001 - best-effort compensation must not mask original outcome
            _logger.warning(
                "Failed to delete orphan AI credit evidence object evidence_id=%s",
                evidence_id,
            )

    task = asyncio.create_task(_delete_quietly())
    _CLEANUP_TASKS.add(task)
    task.add_done_callback(_CLEANUP_TASKS.discard)
    await asyncio.shield(task)


async def upload_topup_evidence(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    report_id: UUID,
    read_content: Callable[[], Awaitable[bytes]],
) -> Result[AiCreditTopupEvidenceView, UploadEvidenceError]:
    """Validate and store one private payment capture per top-up report (D03/D67).
    Bytes are saved to and compensated from report_storage strictly outside
    transaction(db)."""
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner or account.account.status != "active":
            return Err(AccessDenied())

        preflight = await _check_report_evidence_state(
            db, account_id, report_id, lock=False
        )
        if isinstance(preflight, Err):
            return preflight

    # Strictly outside transaction(db): read bytes, verify size and signature.
    content = await read_content()
    if len(content) > EVIDENCE_MAX_BYTES:
        return Err(EvidenceTooLarge())

    checked = validate_capture(content, EVIDENCE_MAX_BYTES)
    match checked:
        case Err(err):
            return Err(EvidenceRejected(err.reason))
        case Ok((content_type, digest)):
            pass

    evidence_id = uuid7()
    try:
        storage_key = await report_storage.save(account_id, evidence_id, content)
    except report_storage.StorageError:
        return Err(StorageUnavailable())

    phase3_error: (
        InvalidCredential
        | AccountNotFound
        | AccessDenied
        | ReportNotFound
        | ReportNotPending
        | EvidenceAlreadyPresent
        | None
    ) = None
    try:
        async with transaction(db):
            # Re-authorize after external upload (D06) to eliminate TOCTOU window.
            reauth = await get_account_context(
                db, credential, account_id, require_device=True
            )
            match reauth:
                case Err(error):
                    phase3_error = error
                case Ok(refreshed_account):
                    if (
                        not refreshed_account.owner
                        or refreshed_account.account.status != "active"
                    ):
                        phase3_error = AccessDenied()
                    else:
                        state = await _check_report_evidence_state(
                            db, account_id, report_id, lock=True
                        )
                        if isinstance(state, Err):
                            phase3_error = state.error
                        else:
                            row = await dao_ai_credit_topup_evidences.create(
                                db,
                                commit=False,
                                obj_in={
                                    "id": evidence_id,
                                    "report_id": report_id,
                                    "storage_key": storage_key,
                                    "content_type": content_type,
                                    "size_bytes": len(content),
                                    "sha256": digest,
                                    "uploaded_by": refreshed_account.actor.user_id,
                                    "created_at": datetime_now(),
                                },
                            )
                            return Ok(evidence_view(row))
    except DAOIntegrityError:
        await _compensate_storage_delete(storage_key, evidence_id)
        return Err(EvidenceAlreadyPresent())
    except DAOError:
        await _compensate_storage_delete(storage_key, evidence_id)
        raise
    except BaseException:
        await _compensate_storage_delete(storage_key, evidence_id)
        raise

    assert phase3_error is not None
    await _compensate_storage_delete(storage_key, evidence_id)
    return Err(phase3_error)


async def download_topup_evidence(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    report_id: UUID,
) -> Result[tuple[str, bytes], DownloadEvidenceError]:
    async with transaction(db):
        context = await get_account_context(
            db, credential, account_id, require_device=True
        )
        match context:
            case Err(error):
                return Err(error)
            case Ok(account):
                pass

        if not account.owner:
            return Err(AccessDenied())

        report = await dao_ai_credit_topup_reports.for_account(
            db, report_id, account_id
        )
        if report is Empty:
            return Err(ReportNotFound())

        evidence = await dao_ai_credit_topup_evidences.by_report(db, report_id)
        if evidence is Empty:
            return Err(EvidenceNotFound())

        content_type = evidence.content_type
        storage_key = evidence.storage_key

    # Strictly outside transaction(db) per D03.
    try:
        content = await report_storage.fetch(storage_key)
    except report_storage.StorageNotFoundError:
        return Err(EvidenceNotFound())
    except report_storage.StorageError:
        return Err(StorageUnavailable())

    return Ok((content_type, content))
