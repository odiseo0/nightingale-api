from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_documents.application.artifact_cases import (
    download_document_artifact_http,
    retry_document_artifact_http,
)
from src.api.clinical_documents.application.document_cases import (
    read_document_history_http,
    read_document_http,
    read_documents_http,
)
from src.api.clinical_documents.application.patient_cases import (
    issue_document_grant_http,
    list_document_grants_http,
    revoke_document_grant_http,
)
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentArtifactResponse,
    ClinicalDocumentHistoryResponse,
    ClinicalDocumentQuery,
    ClinicalDocumentResponse,
    CopyKind,
    DocumentGrantCreateRequest,
    DocumentGrantIssuedResponse,
    DocumentGrantResponse,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
    DocumentStorageUnavailable,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    tags=["clinical-documents"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 409, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/v1/accounts/{account_id}/clinical-documents",
    operation_id="listClinicalDocuments",
    response_model=PaginatedResponse[ClinicalDocumentResponse],
)
async def list_clinical_documents(
    account_id: UUID7,
    query: Annotated[ClinicalDocumentQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[ClinicalDocumentResponse]:
    result = await read_documents_http(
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
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/accounts/{account_id}/clinical-documents/{document_id}",
    operation_id="getClinicalDocument",
    response_model=ClinicalDocumentResponse,
)
async def get_clinical_document(
    account_id: UUID7,
    document_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ClinicalDocumentResponse:
    result = await read_document_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        document_id,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/accounts/{account_id}/clinical-documents/{document_id}/history",
    operation_id="getClinicalDocumentHistory",
    response_model=PaginatedResponse[ClinicalDocumentHistoryResponse],
)
async def get_clinical_document_history(
    account_id: UUID7,
    document_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[ClinicalDocumentHistoryResponse]:
    result = await read_document_history_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        document_id,
        query,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/accounts/{account_id}/clinical-documents/{document_id}/artifacts/{copy_kind}/download",
    operation_id="downloadClinicalDocumentArtifact",
)
async def download_clinical_document_artifact(
    account_id: UUID7,
    document_id: UUID7,
    copy_kind: CopyKind,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    result = await download_document_artifact_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        document_id,
        copy_kind,
    )
    match result:
        case Ok((content_type, content)):
            return Response(
                content,
                media_type=content_type,
                headers={
                    "Content-Disposition": f'attachment; filename="document-{document_id}-{copy_kind}.pdf"'
                },
            )
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case Err(ClinicalDocumentRuleError(code)):
            raise HTTPException(409, detail=code)
        case Err(DocumentStorageUnavailable()):
            raise HTTPException(503, detail="STORAGE_UNAVAILABLE")
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/v1/accounts/{account_id}/clinical-documents/{document_id}/artifacts/{copy_kind}/retry",
    operation_id="retryClinicalDocumentArtifact",
    response_model=ClinicalDocumentArtifactResponse,
)
async def retry_clinical_document_artifact(
    account_id: UUID7,
    document_id: UUID7,
    copy_kind: CopyKind,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ClinicalDocumentArtifactResponse:
    result = await retry_document_artifact_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        document_id,
        copy_kind,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case Err(ClinicalDocumentRuleError(code)):
            raise HTTPException(409, detail=code)
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/v1/accounts/{account_id}/clinical-documents/{document_id}/grants",
    operation_id="createClinicalDocumentGrant",
    response_model=DocumentGrantIssuedResponse,
)
async def create_clinical_document_grant(
    account_id: UUID7,
    document_id: UUID7,
    payload: DocumentGrantCreateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DocumentGrantIssuedResponse:
    result = await issue_document_grant_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        document_id,
        payload,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case Err(ClinicalDocumentRuleError(code)):
            raise HTTPException(409, detail=code)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/accounts/{account_id}/clinical-documents/{document_id}/grants",
    operation_id="listClinicalDocumentGrants",
    response_model=PaginatedResponse[DocumentGrantResponse],
)
async def list_clinical_document_grants(
    account_id: UUID7,
    document_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DocumentGrantResponse]:
    result = await list_document_grants_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        document_id,
        query,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/v1/accounts/{account_id}/clinical-documents/grants/{grant_id}/revoke",
    operation_id="revokeClinicalDocumentGrant",
    response_model=DocumentGrantResponse,
)
async def revoke_clinical_document_grant(
    account_id: UUID7,
    grant_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DocumentGrantResponse:
    result = await revoke_document_grant_http(
        db,
        authorization.credentials if authorization else None,
        account_id,
        grant_id,
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()) | Err(ClinicalDocumentNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
