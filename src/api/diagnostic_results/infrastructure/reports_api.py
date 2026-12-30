from typing import Annotated, assert_never
from urllib.parse import quote
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import (
    AccountNotFound,
    AccountObjectNotFound,
    AccountRuleError,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.diagnostic_results.application.report_cases import (
    AttachmentStorageUnavailableError,
    read_attachment,
    read_report_history,
    read_report_results,
    read_reports,
)
from src.api.diagnostic_results.domain.reports import (
    DiagnosticReportHistoryResponse,
    DiagnosticReportQuery,
    DiagnosticReportResponse,
)
from src.api.diagnostic_results.domain.results import (
    AttachmentContentType,
    DiagnosticReportResultQuery,
    DiagnosticReportResultResponse,
    ReportAttachmentResponse,
    ReportAttachmentUploadInput,
)
from src.api.errors import no_query_parameters, request_correlation_id
from src.api.subscriptions.application.access_cases import CommerciallySuspended
from src.api.sync.application.operations_cases import upload_report_attachment_multipart
from src.core import Err, Ok
from src.core.constants import MAX_ATTACHMENT_BYTES
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/patients/{patient_id}",
    tags=["clinical-diagnostic-reports"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get("/diagnostic-reports", operation_id="listPatientDiagnosticReports")
async def list_reports(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DiagnosticReportQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DiagnosticReportResponse]:
    result = await read_reports(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        query,
    )
    match result:
        case Ok(value):
            return value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/diagnostic-reports/{report_id}",
    operation_id="getPatientDiagnosticReport",
    dependencies=[Depends(no_query_parameters)],
)
async def get_report(
    account_id: UUID7,
    patient_id: UUID7,
    report_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DiagnosticReportResponse:
    result = await read_reports(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        report_id,
    )
    match result:
        case Ok(value):
            return value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/diagnostic-reports/{report_id}/history",
    operation_id="listPatientDiagnosticReportHistory",
)
async def list_report_history(
    account_id: UUID7,
    patient_id: UUID7,
    report_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DiagnosticReportHistoryResponse]:
    result = await read_report_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        report_id,
        query,
    )
    match result:
        case Ok(value):
            return value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/diagnostic-reports/{report_id}/results",
    operation_id="listPatientDiagnosticReportResults",
)
async def list_report_results(
    account_id: UUID7,
    patient_id: UUID7,
    report_id: UUID7,
    query: Annotated[DiagnosticReportResultQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DiagnosticReportResultResponse]:
    result = await read_report_results(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        report_id,
        query,
    )
    match result:
        case Ok(value):
            return value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/report-attachments",
    operation_id="uploadReportAttachment",
    response_model=ReportAttachmentResponse,
    status_code=201,
    responses={code: {"model": ApiError} for code in (409, 413)},
    dependencies=[Depends(no_query_parameters)],
)
async def upload_attachment(
    account_id: UUID7,
    patient_id: UUID7,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    correlation_id: Annotated[UUID, Depends(request_correlation_id)],
    attachment_id: Annotated[UUID7, Form(alias="attachmentId")],
    sha256: Annotated[str, Form(min_length=64, max_length=64)],
    file: Annotated[UploadFile, File()],
    report_id: Annotated[UUID7 | None, Form(alias="reportId")] = None,
    file_name: Annotated[
        str | None, Form(alias="fileName", min_length=1, max_length=255)
    ] = None,
    content_type: Annotated[
        AttachmentContentType | None, Form(alias="contentType")
    ] = None,
) -> ReportAttachmentResponse:
    response.headers["Cache-Control"] = "no-store"
    if authorization is None:
        raise HTTPException(401)
    resolved_file_name = file_name if file_name is not None else (file.filename or "")
    raw_content_type = (
        content_type if content_type is not None else (file.content_type or "")
    )
    normalized_content_type = raw_content_type.split(";", 1)[0].strip().lower()
    try:
        upload = ReportAttachmentUploadInput.model_validate(
            {
                "attachmentId": attachment_id,
                "reportId": report_id,
                "fileName": resolved_file_name,
                "contentType": normalized_content_type,
                "sha256": sha256,
            }
        )
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc

    async def _read_content() -> bytes:
        return await file.read(MAX_ATTACHMENT_BYTES + 1)

    result = await upload_report_attachment_multipart(
        db,
        authorization.credentials,
        account_id,
        patient_id,
        upload,
        _read_content,
        correlation_id,
    )
    match result:
        case Ok(value):
            return value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(CommerciallySuspended()):
            raise HTTPException(403, detail="SUBSCRIPTION_SUSPENDED")
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case Err(AccountRuleError(code="IDEMPOTENCY_CONFLICT")):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case Err(AccountRuleError(code="ATTACHMENT_TOO_LARGE")):
            raise HTTPException(413)
        case Err(AccountRuleError(code=code)):
            raise HTTPException(422, detail=code)
        case Err(AttachmentStorageUnavailableError()):
            raise HTTPException(503, detail="DEPENDENCY_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/report-attachments/{attachment_id}",
    operation_id="getReportAttachment",
    dependencies=[Depends(no_query_parameters)],
)
async def get_attachment(
    account_id: UUID7,
    patient_id: UUID7,
    attachment_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ReportAttachmentResponse:
    result = await read_attachment(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        attachment_id,
    )
    match result:
        case Ok(value):
            state, _ = value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case Err(AttachmentStorageUnavailableError()):
            raise HTTPException(503, detail="DEPENDENCY_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)
    return state


@router.get(
    "/report-attachments/{attachment_id}/content",
    operation_id="downloadReportAttachment",
    dependencies=[Depends(no_query_parameters)],
)
async def download_attachment(
    account_id: UUID7,
    patient_id: UUID7,
    attachment_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    result = await read_attachment(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        attachment_id,
        load_content=True,
    )
    match result:
        case Ok(value):
            state, content = value
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case Err(AttachmentStorageUnavailableError()):
            raise HTTPException(503, detail="DEPENDENCY_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)
    return Response(
        content=content,
        media_type=state.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(state.file_name)}",
            "X-Content-Type-Options": "nosniff",
        },
    )
