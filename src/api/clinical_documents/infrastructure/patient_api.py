from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.clinical_documents.application.patient_cases import (
    download_patient_document_artifact_http,
    read_patient_document_http,
    read_patient_documents_http,
)
from src.api.clinical_documents.domain.documents import (
    CopyKind,
    PatientClinicalDocumentView,
)
from src.api.clinical_documents.domain.errors import DocumentStorageUnavailable
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    tags=["patient-clinical-documents"],
    responses={code: {"model": ApiError} for code in (404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/v1/patient/clinical-documents",
    operation_id="listPatientClinicalDocuments",
    response_model=PaginatedResponse[PatientClinicalDocumentView],
)
async def list_patient_clinical_documents(
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PatientClinicalDocumentView]:
    result = await read_patient_documents_http(
        db, authorization.credentials if authorization else None, query
    )
    match result:
        case Ok(response):
            return response
        case Err(_):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/patient/clinical-documents/{document_id}",
    operation_id="getPatientClinicalDocument",
    response_model=PatientClinicalDocumentView,
)
async def get_patient_clinical_document(
    document_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PatientClinicalDocumentView:
    result = await read_patient_document_http(
        db, authorization.credentials if authorization else None, document_id
    )
    match result:
        case Ok(response):
            return response
        case Err(_):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/patient/clinical-documents/{document_id}/artifacts/{copy_kind}/download",
    operation_id="downloadPatientClinicalDocumentArtifact",
)
async def download_patient_clinical_document_artifact(
    document_id: UUID7,
    copy_kind: CopyKind,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    result = await download_patient_document_artifact_http(
        db,
        authorization.credentials if authorization else None,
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
        case Err(DocumentStorageUnavailable()):
            raise HTTPException(503, detail="STORAGE_UNAVAILABLE")
        case Err(_):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
