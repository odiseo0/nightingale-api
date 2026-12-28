from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import (
    AccountNotFound,
    AccountObjectNotFound,
    AccountRuleError,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.application.general_exam_cases import (
    read_general_physical_exam_history,
    read_general_physical_exams,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.clinical_records.domain.general_exam import (
    GeneralPhysicalExamHistoryResponse,
    GeneralPhysicalExamQuery,
    GeneralPhysicalExamResponse,
)
from src.api.errors import no_query_parameters
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/patients/{patient_id}",
    tags=["clinical-records"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get("/general-physical-exams", operation_id="listGeneralPhysicalExams")
async def list_general_physical_exams(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[GeneralPhysicalExamQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[GeneralPhysicalExamResponse]:
    result = await read_general_physical_exams(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        query,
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
        case Err(AccountRuleError()):
            raise HTTPException(422)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/general-physical-exams/{exam_id}",
    operation_id="getGeneralPhysicalExam",
    dependencies=[Depends(no_query_parameters)],
)
async def get_general_physical_exam(
    account_id: UUID7,
    patient_id: UUID7,
    exam_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> GeneralPhysicalExamResponse:
    result = await read_general_physical_exams(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        exam_id,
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
        case Err(AccountRuleError()):
            raise HTTPException(422)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/general-physical-exams/{exam_id}/history",
    operation_id="listGeneralPhysicalExamHistory",
)
async def list_general_physical_exam_history(
    account_id: UUID7,
    patient_id: UUID7,
    exam_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[GeneralPhysicalExamHistoryResponse]:
    result = await read_general_physical_exam_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        exam_id,
        query,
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
