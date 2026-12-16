from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.errors import no_query_parameters
from src.api.specialties.application.anesthetic_cases import (
    read_dental_anesthetic_ceiling,
)
from src.api.specialties.application.pediatric_preventive_cases import (
    read_pediatric_dental_preventive,
    read_pediatric_dental_preventive_history,
)
from src.api.specialties.application.synergy_cases import (
    read_clinical_follow_up_suggestions,
)
from src.api.specialties.domain.local_anesthetic_ceiling import (
    DentalAnestheticCeilingQuery,
    DentalAnestheticCeilingResponse,
)
from src.api.specialties.domain.pediatric_preventive import (
    PediatricDentalPreventiveHistoryResponse,
    PediatricDentalPreventiveQuery,
    PediatricDentalPreventiveResponse,
)
from src.api.specialties.domain.synergy import ClinicalFollowUpSuggestionsResponse
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/patients/{patient_id}",
    tags=["clinical-pediatric-dentistry"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/dental/anesthetic-ceiling",
    operation_id="evaluateDentalAnestheticCeiling",
)
async def evaluate_dental_anesthetic_ceiling_route(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DentalAnestheticCeilingQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DentalAnestheticCeilingResponse:
    result = await read_dental_anesthetic_ceiling(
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
    "/pediatric-dental-preventive",
    operation_id="listPatientPediatricDentalPreventive",
)
async def list_pediatric_dental_preventive(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[PediatricDentalPreventiveQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricDentalPreventiveResponse]:
    result = await read_pediatric_dental_preventive(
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
    "/pediatric-dental-preventive/{record_id}",
    operation_id="getPatientPediatricDentalPreventive",
    dependencies=[Depends(no_query_parameters)],
)
async def get_pediatric_dental_preventive(
    account_id: UUID7,
    patient_id: UUID7,
    record_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PediatricDentalPreventiveResponse:
    result = await read_pediatric_dental_preventive(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        record_id,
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
    "/pediatric-dental-preventive/{record_id}/history",
    operation_id="listPatientPediatricDentalPreventiveHistory",
)
async def list_pediatric_dental_preventive_history(
    account_id: UUID7,
    patient_id: UUID7,
    record_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PediatricDentalPreventiveHistoryResponse]:
    result = await read_pediatric_dental_preventive_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        record_id,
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
    "/clinical-follow-up-suggestions",
    operation_id="listPatientClinicalFollowUpSuggestions",
    dependencies=[Depends(no_query_parameters)],
)
async def list_clinical_follow_up_suggestions_route(
    account_id: UUID7,
    patient_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ClinicalFollowUpSuggestionsResponse:
    result = await read_clinical_follow_up_suggestions(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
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
