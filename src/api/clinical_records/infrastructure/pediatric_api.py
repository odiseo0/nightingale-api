from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.application.pediatric_cases import (
    read_pediatric_adolescent,
    read_pediatric_adolescent_history,
    read_pediatric_development,
    read_pediatric_development_history,
    read_pediatric_physical_exam_history,
    read_pediatric_physical_exams,
    read_pediatric_screening_history,
    read_pediatric_screenings,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.clinical_records.domain.pediatric_adolescent import (
    PediatricAdolescentAssessmentHistoryResponse,
    PediatricAdolescentAssessmentResponse,
)
from src.api.clinical_records.domain.pediatric_development import (
    PediatricDevelopmentAssessmentHistoryResponse,
    PediatricDevelopmentAssessmentResponse,
    PediatricQuery,
    PediatricScreeningHistoryResponse,
    PediatricScreeningResponse,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    PediatricPhysicalExamHistoryResponse,
    PediatricPhysicalExamResponse,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/patients/{patient_id}",
    tags=["clinical-pediatrics"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/pediatric-development",
    operation_id="listPatientPediatricDevelopment",
)
async def list_pediatric_development(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[PediatricQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricDevelopmentAssessmentResponse]:
    result = await read_pediatric_development(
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
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/pediatric-development/{assessment_id}/history",
    operation_id="listPatientPediatricDevelopmentHistory",
)
async def list_pediatric_development_history(
    account_id: UUID7,
    patient_id: UUID7,
    assessment_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricDevelopmentAssessmentHistoryResponse]:
    result = await read_pediatric_development_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        assessment_id,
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


@router.get(
    "/pediatric-screenings",
    operation_id="listPatientPediatricScreenings",
)
async def list_pediatric_screenings(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[PediatricQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricScreeningResponse]:
    result = await read_pediatric_screenings(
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
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/pediatric-screenings/{screening_id}/history",
    operation_id="listPatientPediatricScreeningHistory",
)
async def list_pediatric_screening_history(
    account_id: UUID7,
    patient_id: UUID7,
    screening_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricScreeningHistoryResponse]:
    result = await read_pediatric_screening_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        screening_id,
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


@router.get(
    "/pediatric-physical-exams",
    operation_id="listPatientPediatricPhysicalExams",
)
async def list_pediatric_physical_exams(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[PediatricQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricPhysicalExamResponse]:
    result = await read_pediatric_physical_exams(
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
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/pediatric-physical-exams/{exam_id}/history",
    operation_id="listPatientPediatricPhysicalExamHistory",
)
async def list_pediatric_physical_exam_history(
    account_id: UUID7,
    patient_id: UUID7,
    exam_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricPhysicalExamHistoryResponse]:
    result = await read_pediatric_physical_exam_history(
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


@router.get(
    "/pediatric-adolescent",
    operation_id="listPatientPediatricAdolescentAssessments",
)
async def list_pediatric_adolescent_assessments(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[PediatricQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricAdolescentAssessmentResponse]:
    result = await read_pediatric_adolescent(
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
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/pediatric-adolescent/{assessment_id}/history",
    operation_id="listPatientPediatricAdolescentAssessmentHistory",
)
async def list_pediatric_adolescent_assessment_history(
    account_id: UUID7,
    patient_id: UUID7,
    assessment_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricAdolescentAssessmentHistoryResponse]:
    result = await read_pediatric_adolescent_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        assessment_id,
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
