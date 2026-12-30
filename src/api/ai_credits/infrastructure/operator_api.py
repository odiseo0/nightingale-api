from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.application.operator_cases import (
    PaymentMismatch,
    VersionConflict,
    approve_topup_report,
    download_topup_evidence_for_operator,
    get_operator_ai_credits_summary,
    get_topup_report_for_operator,
    list_operator_account_ledger,
    list_topup_reports_for_operator,
    reject_topup_report,
)
from src.api.ai_credits.application.topup_cases import (
    EvidenceNotFound,
    IdempotencyConflict,
    ReportNotFound,
    ReportNotPending,
    StorageUnavailable,
)
from src.api.ai_credits.domain.credits import (
    AiCreditTopupApprovalRequest,
    AiCreditTopupApprovalResult,
    AiCreditTopupRejectionRequest,
    AiCreditTopupRejectionResult,
    LedgerEntryKind,
    LedgerEntryStatus,
    OperatorAiCreditLedgerEntryView,
    OperatorAiCreditsSummaryResponse,
    OperatorAiCreditTopupReportView,
    TopupReportStatus,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/operator/ai-credits",
    tags=["operator-ai-credits"],
    responses={code: {"model": ApiError} for code in (401, 403, 422)},
)
bearer = HTTPBearer(auto_error=False)


@router.get("/topup-reports", operation_id="listOperatorAiCreditTopupReports")
async def list_operator_ai_credit_topup_reports(
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    status: Annotated[TopupReportStatus | None, Query()] = None,
    account_id: Annotated[UUID7 | None, Query(alias="accountId")] = None,
) -> PaginatedResponse[OperatorAiCreditTopupReportView]:
    result = await list_topup_reports_for_operator(
        db,
        authorization.credentials if authorization else None,
        status=status,
        account_id=account_id,
        page=query.page,
        shows=query.shows,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/topup-reports/{report_id}",
    operation_id="getOperatorAiCreditTopupReport",
    responses={404: {"model": ApiError}},
)
async def get_operator_ai_credit_topup_report(
    report_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> OperatorAiCreditTopupReportView:
    result = await get_topup_report_for_operator(
        db, authorization.credentials if authorization else None, report_id
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(ReportNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/topup-reports/{report_id}/evidence",
    operation_id="downloadOperatorAiCreditTopupEvidence",
    responses={404: {"model": ApiError}, 503: {"model": ApiError}},
)
async def download_operator_ai_credit_topup_evidence(
    report_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    result = await download_topup_evidence_for_operator(
        db, authorization.credentials if authorization else None, report_id
    )
    match result:
        case Ok((content_type, content)):
            return Response(
                content=content,
                media_type=content_type,
                headers={
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(ReportNotFound() | EvidenceNotFound()):
            raise HTTPException(404)
        case Err(StorageUnavailable()):
            raise HTTPException(503, detail="STORAGE_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/topup-reports/{report_id}/approval",
    operation_id="approveOperatorAiCreditTopupReport",
    responses={code: {"model": ApiError} for code in (404, 409)},
)
async def approve_operator_ai_credit_topup_report(
    report_id: UUID7,
    payload: AiCreditTopupApprovalRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditTopupApprovalResult:
    result = await approve_topup_report(
        db, authorization.credentials if authorization else None, report_id, payload
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(ReportNotFound()):
            raise HTTPException(404)
        case Err(ReportNotPending()):
            raise HTTPException(409, detail="REPORT_NOT_PENDING")
        case Err(VersionConflict()):
            raise HTTPException(409, detail="VERSION_CONFLICT")
        case Err(IdempotencyConflict()):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case Err(PaymentMismatch()):
            raise HTTPException(422, detail="PAYMENT_MISMATCH")
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/topup-reports/{report_id}/rejection",
    operation_id="rejectOperatorAiCreditTopupReport",
    responses={code: {"model": ApiError} for code in (404, 409)},
)
async def reject_operator_ai_credit_topup_report(
    report_id: UUID7,
    payload: AiCreditTopupRejectionRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditTopupRejectionResult:
    result = await reject_topup_report(
        db, authorization.credentials if authorization else None, report_id, payload
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(ReportNotFound()):
            raise HTTPException(404)
        case Err(ReportNotPending()):
            raise HTTPException(409, detail="REPORT_NOT_PENDING")
        case Err(VersionConflict()):
            raise HTTPException(409, detail="VERSION_CONFLICT")
        case Err(IdempotencyConflict()):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case unexpected:
            assert_never(unexpected)


@router.get("/summary", operation_id="getOperatorAiCreditsSummary")
async def get_operator_ai_credits_summary_route(
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> OperatorAiCreditsSummaryResponse:
    result = await get_operator_ai_credits_summary(
        db, authorization.credentials if authorization else None
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/accounts/{account_id}/ledger",
    operation_id="listOperatorAiCreditAccountLedger",
    responses={404: {"model": ApiError}},
)
async def list_operator_ai_credit_account_ledger(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    entry_kind: Annotated[LedgerEntryKind | None, Query(alias="entryKind")] = None,
    status: Annotated[LedgerEntryStatus | None, Query()] = None,
) -> PaginatedResponse[OperatorAiCreditLedgerEntryView]:
    result = await list_operator_account_ledger(
        db,
        authorization.credentials if authorization else None,
        account_id,
        entry_kind=entry_kind,
        status=status,
        page=query.page,
        shows=query.shows,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
