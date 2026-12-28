from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.errors import request_correlation_id
from src.api.sync.application.export_cases import export_patient_clinical_record
from src.api.sync.domain.exports import (
    PatientClinicalExportResponse,
    PatientExportQuery,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError

router = APIRouter(
    prefix="/v1/accounts/{account_id}/exports",
    tags=["exports"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/patients/{patient_id}",
    operation_id="exportPatientClinicalRecord",
)
async def export_patient_record(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[PatientExportQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    correlation_id: Annotated[UUID7, Depends(request_correlation_id)],
) -> PatientClinicalExportResponse:
    result = await export_patient_clinical_record(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        query,
        correlation_id,
    )

    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
