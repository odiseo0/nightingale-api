from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.application.accounts_cases import account_display_name
from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.application.topup_cases import (
    EvidenceNotFound,
    IdempotencyConflict,
    ReportNotFound,
    ReportNotPending,
    StorageUnavailable,
    topup_report_view,
)
from src.api.ai_credits.domain.credits import (
    AiCreditTopupApprovalRequest,
    AiCreditTopupApprovalResult,
    AiCreditTopupRejectionRequest,
    AiCreditTopupRejectionResult,
    LedgerEntryKind,
    LedgerEntryStatus,
    OperatorAiCreditLedgerEntryView,
    OperatorAiCreditsModelBreakdown,
    OperatorAiCreditsSummaryResponse,
    OperatorAiCreditTopupReportView,
    TopupReportStatus,
    as_entry_kind,
    as_entry_status,
    as_payment_currency,
    as_provider_preference,
    as_task_kind,
)
from src.api.ai_credits.domain.money import micro_usd_to_usd
from src.api.ai_credits.repository.dao import (
    dao_ai_credit_balances,
    dao_ai_credit_ledger,
    dao_ai_credit_topup_evidences,
    dao_ai_credit_topup_reports,
)
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.operator_cases import authenticate_operator
from src.core import Err, Ok, Result
from src.core.constants import CORRELATION_ID
from src.core.db import DAOIntegrityError, savepoint, transaction
from src.core.schema import PaginatedResponse
from src.core.services import report_storage
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.ai_credits.repository.models import (
        AiCreditLedger,
        AiCreditTopupEvidence,
        AiCreditTopupReport,
    )

_ZERO_MONEY = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class VersionConflict:
    pass


@dataclass(frozen=True, slots=True)
class PaymentMismatch:
    pass


ApproveTopupError = (
    InvalidCredential
    | AccessDenied
    | ReportNotFound
    | ReportNotPending
    | VersionConflict
    | PaymentMismatch
    | IdempotencyConflict
)
RejectTopupError = (
    InvalidCredential
    | AccessDenied
    | ReportNotFound
    | ReportNotPending
    | VersionConflict
    | IdempotencyConflict
)


def _operator_report_view(
    row: AiCreditTopupReport, evidence: AiCreditTopupEvidence | None
) -> OperatorAiCreditTopupReportView:
    base = topup_report_view(row, evidence)
    return OperatorAiCreditTopupReportView(
        **base.model_dump(),
        submitted_by=row.submitted_by,
        reviewed_by_operator_id=row.reviewed_by_operator_id,
    )


def _operator_ledger_view(
    row: AiCreditLedger, topup: AiCreditTopupReport | None
) -> OperatorAiCreditLedgerEntryView:
    return OperatorAiCreditLedgerEntryView(
        entry_id=row.id,
        account_id=row.account_id,
        entry_kind=as_entry_kind(row.entry_kind),
        status=as_entry_status(row.status),
        request_id=row.request_id,
        topup_report_id=row.topup_report_id,
        provider_preference=as_provider_preference(row.provider_preference),
        task_kind=as_task_kind(row.task_kind),
        model_slug=row.model_slug,
        openrouter_generation_id=row.openrouter_generation_id,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        reserved_micro_usd=row.reserved_micro_usd,
        provider_cost_micro_usd=row.provider_cost_micro_usd,
        markup_bps=row.markup_bps,
        billed_micro_usd=row.billed_micro_usd,
        margin_micro_usd=row.margin_micro_usd,
        uncollected_micro_usd=row.uncollected_micro_usd,
        credit_micro_usd=row.credit_micro_usd,
        payment_currency=as_payment_currency(topup.payment_currency) if topup else None,
        verified_amount=topup.verified_amount if topup else None,
        bcv_rate_ves=topup.bcv_rate_ves if topup else None,
        effective_rate_ves=topup.effective_rate_ves if topup else None,
        fx_spread_bps=topup.fx_spread_bps if topup else None,
        balance_after_micro_usd=row.balance_after_micro_usd,
        actor_user_id=row.actor_user_id,
        operator_id=row.operator_id,
        expires_at=row.expires_at,
        settled_at=row.settled_at,
        created_at=row.created_at,
    )


async def list_topup_reports_for_operator(
    db: AsyncSession,
    token: str | None,
    *,
    status: TopupReportStatus | None,
    account_id: UUID | None,
    page: int,
    shows: int,
) -> Result[
    PaginatedResponse[OperatorAiCreditTopupReportView],
    InvalidCredential | AccessDenied,
]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "review")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        rows, total = await dao_ai_credit_topup_reports.page_for_operator(
            db, status, account_id, page, shows
        )
        evidences = await dao_ai_credit_topup_evidences.by_reports(
            db, [r.id for r in rows]
        )
        items = [_operator_report_view(r, evidences.get(r.id)) for r in rows]
    return Ok(
        PaginatedResponse[OperatorAiCreditTopupReportView](items=items, total=total)
    )


async def get_topup_report_for_operator(
    db: AsyncSession, token: str | None, report_id: UUID
) -> Result[
    OperatorAiCreditTopupReportView,
    InvalidCredential | AccessDenied | ReportNotFound,
]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "review")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        row = await dao_ai_credit_topup_reports.get(db, report_id)
        if row is Empty:
            return Err(ReportNotFound())
        ev = await dao_ai_credit_topup_evidences.by_report(db, row.id)
        return Ok(_operator_report_view(row, None if ev is Empty else ev))


async def download_topup_evidence_for_operator(
    db: AsyncSession, token: str | None, report_id: UUID
) -> Result[
    tuple[str, bytes],
    InvalidCredential
    | AccessDenied
    | ReportNotFound
    | EvidenceNotFound
    | StorageUnavailable,
]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "review")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        if (await dao_ai_credit_topup_reports.get(db, report_id)) is Empty:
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


async def approve_topup_report(
    db: AsyncSession,
    token: str | None,
    report_id: UUID,
    payload: AiCreditTopupApprovalRequest,
) -> Result[AiCreditTopupApprovalResult, ApproveTopupError]:
    """Approve a pending top-up report and credit the account balance in one
    atomic transaction. Idempotent on review_operation_id; never credits a
    report twice."""
    async with transaction(db):
        operator = await authenticate_operator(db, token, "review")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(actor):
                pass

        report = await dao_ai_credit_topup_reports.by_id_for_update(db, report_id)
        if report is Empty:
            return Err(ReportNotFound())

        if report.status != "pending":
            if (
                report.status == "approved"
                and report.review_operation_id == payload.operation_id
            ):
                if (
                    report.verified_amount != payload.verified_amount
                    or report.verified_paid_on != payload.verified_paid_on
                ):
                    return Err(IdempotencyConflict())
                bal = await dao_ai_credit_balances.by_account(db, report.account_id)
                avail = 0 if bal is Empty else bal.balance_micro_usd
                total = 0 if bal is Empty else bal.balance_micro_usd + bal.reserved_micro_usd
                return Ok(
                    AiCreditTopupApprovalResult(
                        report_id=report.id,
                        account_id=report.account_id,
                        credited_micro_usd=report.credit_micro_usd,
                        credited_usd=micro_usd_to_usd(report.credit_micro_usd),
                        balance_micro_usd=total,
                        available_micro_usd=avail,
                        duplicate=True,
                    )
                )
            return Err(ReportNotPending())

        if report.version != payload.expected_version:
            return Err(VersionConflict())

        if payload.verified_amount != report.expected_amount:
            return Err(PaymentMismatch())

        now = datetime_now()
        try:
            async with savepoint(db):
                marked = await dao_ai_credit_topup_reports.mark_approved(
                    db,
                    report.id,
                    expected_version=payload.expected_version,
                    review_operation_id=payload.operation_id,
                    operator_id=actor.id,
                    verified_paid_on=payload.verified_paid_on,
                    verified_amount=payload.verified_amount,
                    reviewed_at=now,
                )
        except DAOIntegrityError:
            return Err(IdempotencyConflict())
        if not marked:
            return Err(VersionConflict())

        balance = await dao_ai_credit_balances.ensure_and_lock(
            db, report.account_id, now
        )
        new_available = balance.balance_micro_usd + report.credit_micro_usd
        new_total_credited = balance.total_credited_micro_usd + report.credit_micro_usd
        new_total_balance = new_available + balance.reserved_micro_usd

        updated_balance = await dao_ai_credit_balances.update_balances(
            db,
            report.account_id,
            balance_micro_usd=new_available,
            reserved_micro_usd=balance.reserved_micro_usd,
            total_credited_micro_usd=new_total_credited,
            total_billed_micro_usd=balance.total_billed_micro_usd,
            version=balance.version + 1,
            updated_at=now,
        )

        await dao_ai_credit_ledger.insert_entry(
            db,
            {
                "id": uuid7(),
                "account_id": report.account_id,
                "entry_kind": "topup",
                "status": "settled",
                "request_id": None,
                "topup_report_id": report.id,
                "provider_preference": None,
                "task_kind": None,
                "model_slug": None,
                "openrouter_generation_id": None,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "reserved_micro_usd": 0,
                "provider_cost_micro_usd": 0,
                "markup_bps": 0,
                "billed_micro_usd": 0,
                "margin_micro_usd": 0,
                "uncollected_micro_usd": 0,
                "credit_micro_usd": report.credit_micro_usd,
                "balance_after_micro_usd": new_total_balance,
                "actor_user_id": None,
                "operator_id": actor.id,
                "expires_at": None,
                "settled_at": now,
                "created_at": now,
                "updated_at": now,
            },
        )
        await record_control(
            db,
            ControlAudit(
                account_id=report.account_id,
                operator_ref=str(actor.id),
                action="ApproveAiCreditTopupReport",
                object_type="ai_credit_topup_report",
                object_key=str(report.id),
                outcome="accepted",
                correlation_id=CORRELATION_ID.get() or uuid7(),
                occurred_at=now,
            ),
        )

        return Ok(
            AiCreditTopupApprovalResult(
                report_id=report.id,
                account_id=report.account_id,
                credited_micro_usd=report.credit_micro_usd,
                credited_usd=micro_usd_to_usd(report.credit_micro_usd),
                balance_micro_usd=(
                    updated_balance.balance_micro_usd
                    + updated_balance.reserved_micro_usd
                ),
                available_micro_usd=updated_balance.balance_micro_usd,
                duplicate=False,
            )
        )


async def reject_topup_report(
    db: AsyncSession,
    token: str | None,
    report_id: UUID,
    payload: AiCreditTopupRejectionRequest,
) -> Result[AiCreditTopupRejectionResult, RejectTopupError]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "review")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(actor):
                pass

        report = await dao_ai_credit_topup_reports.by_id_for_update(db, report_id)
        if report is Empty:
            return Err(ReportNotFound())

        if report.status != "pending":
            if (
                report.status == "rejected"
                and report.review_operation_id == payload.operation_id
            ):
                if report.rejection_reason != payload.reason:
                    return Err(IdempotencyConflict())
                return Ok(
                    AiCreditTopupRejectionResult(
                        report_id=report.id,
                        account_id=report.account_id,
                        reason=report.rejection_reason or payload.reason,
                        duplicate=True,
                    )
                )
            return Err(ReportNotPending())

        if report.version != payload.expected_version:
            return Err(VersionConflict())

        now = datetime_now()
        try:
            async with savepoint(db):
                marked = await dao_ai_credit_topup_reports.mark_rejected(
                    db,
                    report.id,
                    expected_version=payload.expected_version,
                    review_operation_id=payload.operation_id,
                    operator_id=actor.id,
                    reason=payload.reason,
                    reviewed_at=now,
                )
        except DAOIntegrityError:
            return Err(IdempotencyConflict())
        if not marked:
            return Err(VersionConflict())

        await record_control(
            db,
            ControlAudit(
                account_id=report.account_id,
                operator_ref=str(actor.id),
                action="RejectAiCreditTopupReport",
                object_type="ai_credit_topup_report",
                object_key=str(report.id),
                outcome="accepted",
                correlation_id=CORRELATION_ID.get() or uuid7(),
                occurred_at=now,
            ),
        )

        return Ok(
            AiCreditTopupRejectionResult(
                report_id=report.id,
                account_id=report.account_id,
                reason=payload.reason,
                duplicate=False,
            )
        )


async def get_operator_ai_credits_summary(
    db: AsyncSession, token: str | None
) -> Result[OperatorAiCreditsSummaryResponse, InvalidCredential | AccessDenied]:
    async with transaction(db, isolation_level="REPEATABLE READ"):
        operator = await authenticate_operator(db, token, "metrics")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        financials = await dao_ai_credit_topup_reports.aggregate_approved_financials(
            db
        )
        total_usd = _ZERO_MONEY
        total_ves = _ZERO_MONEY
        total_ves_bcv_base = _ZERO_MONEY
        usd_count = 0
        ves_count = 0
        for currency, count, verified_sum, bcv_base_sum in financials:
            if currency == "USD":
                usd_count = count
                total_usd = verified_sum.quantize(_ZERO_MONEY)
            elif currency == "VES":
                ves_count = count
                total_ves = verified_sum.quantize(_ZERO_MONEY)
                total_ves_bcv_base = bcv_base_sum.quantize(_ZERO_MONEY)

        total_ves_spread = (total_ves - total_ves_bcv_base).quantize(_ZERO_MONEY)
        pending_count = await dao_ai_credit_topup_reports.count_pending(db)
        (
            outstanding_balance,
            pending_reserved,
            total_credited,
            _,
        ) = await dao_ai_credit_balances.aggregate_totals(db)
        (
            total_provider_cost,
            total_billed,
            total_margin,
            total_uncollected,
        ) = await dao_ai_credit_ledger.aggregate_settled_usage(db)
        raw_breakdown = await dao_ai_credit_ledger.usage_breakdown_by_model(db)

    usage_by_model: list[OperatorAiCreditsModelBreakdown] = []
    for (
        prov,
        task,
        slug,
        req_count,
        prompt_tok,
        compl_tok,
        prov_cost,
        billed,
        margin,
        uncollected,
    ) in raw_breakdown:
        provider_pref = as_provider_preference(prov)
        task_kind = as_task_kind(task)
        if provider_pref is None or task_kind is None:
            continue
        usage_by_model.append(
            OperatorAiCreditsModelBreakdown(
                provider_preference=provider_pref,
                task_kind=task_kind,
                model_slug=slug,
                request_count=req_count,
                prompt_tokens=prompt_tok,
                completion_tokens=compl_tok,
                provider_cost_micro_usd=prov_cost,
                billed_micro_usd=billed,
                margin_micro_usd=margin,
                uncollected_micro_usd=uncollected,
            )
        )

    return Ok(
        OperatorAiCreditsSummaryResponse(
            total_collected_usd=total_usd,
            total_collected_ves=total_ves,
            total_ves_bcv_equivalent_ves=total_ves_bcv_base,
            total_ves_fx_spread_ves=total_ves_spread,
            approved_usd_topup_count=usd_count,
            approved_ves_topup_count=ves_count,
            pending_topup_report_count=pending_count,
            total_credited_micro_usd=total_credited,
            total_billed_micro_usd=total_billed,
            total_provider_cost_micro_usd=total_provider_cost,
            total_margin_micro_usd=total_margin,
            total_uncollected_micro_usd=total_uncollected,
            total_outstanding_balance_micro_usd=outstanding_balance,
            total_pending_reserved_micro_usd=pending_reserved,
            total_liability_micro_usd=outstanding_balance + pending_reserved,
            usage_by_model=usage_by_model,
            generated_at=datetime_now(),
        )
    )


async def list_operator_account_ledger(
    db: AsyncSession,
    token: str | None,
    account_id: UUID,
    *,
    entry_kind: LedgerEntryKind | None,
    status: LedgerEntryStatus | None,
    page: int,
    shows: int,
) -> Result[
    PaginatedResponse[OperatorAiCreditLedgerEntryView],
    InvalidCredential | AccessDenied | AccountNotFound,
]:
    async with transaction(db):
        operator = await authenticate_operator(db, token, "metrics")
        match operator:
            case Err(error):
                return Err(error)
            case Ok(_):
                pass

        if await account_display_name(db, account_id) is None:
            return Err(AccountNotFound(account_id))

        rows, total = await dao_ai_credit_ledger.page_for_account(
            db, account_id, entry_kind=entry_kind, status=status, page=page, shows=shows
        )
        topup_ids = [r.topup_report_id for r in rows if r.topup_report_id is not None]
        topups = await dao_ai_credit_topup_reports.by_ids(db, topup_ids)
        items = [
            _operator_ledger_view(
                row, topups.get(row.topup_report_id) if row.topup_report_id else None
            )
            for row in rows
        ]
    return Ok(
        PaginatedResponse[OperatorAiCreditLedgerEntryView](items=items, total=total)
    )
