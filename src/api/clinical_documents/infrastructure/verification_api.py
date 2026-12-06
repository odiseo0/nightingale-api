from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.clinical_documents.application.verification_cases import (
    verify_clinical_document_qr_http,
)
from src.api.clinical_documents.domain.documents import QrVerificationResponse
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError

router = APIRouter(
    tags=["public-clinical-documents"],
    responses={code: {"model": ApiError} for code in (404, 422, 503)},
)


@router.get(
    "/v1/public/clinical-documents/verify/{token}",
    operation_id="verifyClinicalDocumentQr",
    response_model=QrVerificationResponse,
)
async def verify_clinical_document_qr_endpoint(
    token: str,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QrVerificationResponse:
    result = await verify_clinical_document_qr_http(db, token)
    match result:
        case Ok(response):
            return response
        case Err(_):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
