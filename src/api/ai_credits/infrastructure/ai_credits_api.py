from functools import partial
from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.application.balance_cases import (
    get_account_balance,
    list_account_ledger,
)
from src.api.ai_credits.application.proxy_cases import (
    AiProviderError,
    AiProviderNotConfigured,
    InsufficientCredits,
    RequestInFlight,
    complete_ai_request,
)
from src.api.ai_credits.application.topup_cases import (
    EvidenceAlreadyPresent,
    EvidenceNotFound,
    EvidenceRejected,
    EvidenceTooLarge,
    IdempotencyConflict,
    MethodCurrencyMismatch,
    RateUnavailable,
    ReportNotFound,
    ReportNotPending,
    StorageUnavailable,
    download_topup_evidence,
    get_topup_quote,
    get_topup_report,
    list_topup_reports,
    submit_topup_report,
    upload_topup_evidence,
)
from src.api.ai_credits.domain.credits import (
    AiCreditLedgerEntryView,
    AiCreditsBalanceResponse,
    AiCreditsQuoteQuery,
    AiCreditsQuoteResponse,
    AiCreditTopupEvidenceView,
    AiCreditTopupReportCreateRequest,
    AiCreditTopupReportResponse,
    LedgerEntryKind,
    LedgerEntryStatus,
    TopupReportStatus,
)
from src.api.ai_credits.domain.money import EVIDENCE_MAX_BYTES
from src.api.ai_credits.domain.proxy import AiCompletionRequest, AiCompletionResponse
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.access_cases import CommerciallySuspended
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/ai-credits",
    tags=["ai-credits"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422)},
)
bearer = HTTPBearer(auto_error=False)


@router.get("/balance", operation_id="getAiCreditsBalance")
async def get_ai_credits_balance(
    account_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditsBalanceResponse:
    result = await get_account_balance(
        db, authorization.credentials if authorization else None, account_id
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


@router.get("/ledger", operation_id="listAiCreditLedger")
async def list_ai_credit_ledger(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    entry_kind: Annotated[LedgerEntryKind | None, Query(alias="entryKind")] = None,
    status: Annotated[LedgerEntryStatus | None, Query()] = None,
) -> PaginatedResponse[AiCreditLedgerEntryView]:
    result = await list_account_ledger(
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


@router.get(
    "/quote",
    operation_id="getAiCreditsTopupQuote",
    responses={503: {"model": ApiError}},
)
async def get_ai_credits_topup_quote(
    account_id: UUID7,
    query: Annotated[AiCreditsQuoteQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditsQuoteResponse:
    result = await get_topup_quote(
        db, authorization.credentials if authorization else None, account_id, query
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
        case Err(RateUnavailable()):
            raise HTTPException(503, detail="RATE_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/topup-reports",
    operation_id="submitAiCreditTopupReport",
    status_code=201,
    responses={409: {"model": ApiError}, 503: {"model": ApiError}},
)
async def submit_ai_credit_topup_report(
    account_id: UUID7,
    payload: AiCreditTopupReportCreateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditTopupReportResponse:
    result = await submit_topup_report(
        db, authorization.credentials if authorization else None, account_id, payload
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
        case Err(IdempotencyConflict()):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case Err(MethodCurrencyMismatch()):
            raise HTTPException(422, detail="METHOD_CURRENCY_MISMATCH")
        case Err(RateUnavailable()):
            raise HTTPException(503, detail="RATE_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.get("/topup-reports", operation_id="listAiCreditTopupReports")
async def list_ai_credit_topup_reports(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    status: Annotated[TopupReportStatus | None, Query()] = None,
) -> PaginatedResponse[AiCreditTopupReportResponse]:
    result = await list_topup_reports(
        db,
        authorization.credentials if authorization else None,
        account_id,
        status,
        query.page,
        query.shows,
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


@router.get("/topup-reports/{report_id}", operation_id="getAiCreditTopupReport")
async def get_ai_credit_topup_report(
    account_id: UUID7,
    report_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditTopupReportResponse:
    result = await get_topup_report(
        db, authorization.credentials if authorization else None, account_id, report_id
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | ReportNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/topup-reports/{report_id}/evidence",
    operation_id="uploadAiCreditTopupEvidence",
    status_code=201,
    responses={
        code: {"model": ApiError} for code in (409, 413, 503)
    },
)
async def upload_ai_credit_topup_evidence(
    account_id: UUID7,
    report_id: UUID7,
    file: UploadFile,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCreditTopupEvidenceView:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    result = await upload_topup_evidence(
        db,
        authorization.credentials if authorization else None,
        account_id,
        report_id,
        partial(file.read, EVIDENCE_MAX_BYTES + 1),
    )
    match result:
        case Ok(view):
            return view
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | ReportNotFound()):
            raise HTTPException(404)
        case Err(ReportNotPending()):
            raise HTTPException(409, detail="INVALID_STATE_TRANSITION")
        case Err(EvidenceAlreadyPresent()):
            raise HTTPException(409, detail="EVIDENCE_ALREADY_PRESENT")
        case Err(EvidenceTooLarge()):
            raise HTTPException(413, detail="EVIDENCE_TOO_LARGE")
        case Err(EvidenceRejected(reason)):
            raise HTTPException(422, detail=reason)
        case Err(StorageUnavailable()):
            raise HTTPException(503, detail="STORAGE_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/topup-reports/{report_id}/evidence",
    operation_id="downloadAiCreditTopupEvidence",
    responses={503: {"model": ApiError}},
)
async def download_ai_credit_topup_evidence(
    account_id: UUID7,
    report_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    result = await download_topup_evidence(
        db, authorization.credentials if authorization else None, account_id, report_id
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
        case Err(AccountNotFound() | ReportNotFound() | EvidenceNotFound()):
            raise HTTPException(404)
        case Err(StorageUnavailable()):
            raise HTTPException(503, detail="STORAGE_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/completions",
    operation_id="createAiCompletion",
    responses={
        code: {"model": ApiError} for code in (402, 409, 429, 502, 503)
    },
)
async def create_ai_completion(
    account_id: UUID7,
    payload: AiCompletionRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> AiCompletionResponse:
    response.headers["Cache-Control"] = "no-store"
    result = await complete_ai_request(
        db, authorization.credentials if authorization else None, account_id, payload
    )
    match result:
        case Ok(completion):
            return completion
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(InsufficientCredits()):
            raise HTTPException(402, detail="INSUFFICIENT_AI_CREDITS")
        case Err(CommerciallySuspended()):
            raise HTTPException(403, detail="SUBSCRIPTION_SUSPENDED")
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()):
            raise HTTPException(404)
        case Err(IdempotencyConflict()):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case Err(RequestInFlight()):
            raise HTTPException(409, detail="REQUEST_IN_FLIGHT")
        case Err(AiProviderNotConfigured()):
            raise HTTPException(503, detail="AI_PROVIDER_NOT_CONFIGURED")
        case Err(AiProviderError(code=code)):
            if code == "upstream_rate_limited":
                raise HTTPException(429, detail="AI_PROVIDER_RATE_LIMITED")
            if code == "upstream_zdr_unavailable":
                raise HTTPException(503, detail="AI_PROVIDER_ZDR_UNAVAILABLE")
            if code == "upstream_timeout":
                raise HTTPException(503, detail="AI_PROVIDER_TIMEOUT")
            raise HTTPException(502, detail="AI_PROVIDER_ERROR")
        case unexpected:
            assert_never(unexpected)
