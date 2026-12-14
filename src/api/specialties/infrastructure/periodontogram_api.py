from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.errors import no_query_parameters
from src.api.specialties.application.periodontogram_cases import (
    read_periodontal_chart_comparison,
    read_periodontal_chart_history,
    read_periodontal_charts,
)
from src.api.specialties.domain.periodontogram import (
    DentalPeriodontalChartHistoryResponse,
    DentalPeriodontalChartQuery,
    DentalPeriodontalChartResponse,
    DentalPeriodontalCompareQuery,
    DentalPeriodontalComparisonResponse,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/patients/{patient_id}",
    tags=["clinical-dental"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get("/periodontal-charts", operation_id="listPatientPeriodontalCharts")
async def list_periodontal_charts(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DentalPeriodontalChartQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DentalPeriodontalChartResponse]:
    result = await read_periodontal_charts(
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
    "/periodontal-charts/compare",
    operation_id="comparePatientPeriodontalCharts",
)
async def compare_periodontal_charts(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DentalPeriodontalCompareQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DentalPeriodontalComparisonResponse:
    result = await read_periodontal_chart_comparison(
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
    "/periodontal-charts/{chart_id}",
    operation_id="getPatientPeriodontalChart",
    dependencies=[Depends(no_query_parameters)],
)
async def get_periodontal_chart(
    account_id: UUID7,
    patient_id: UUID7,
    chart_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DentalPeriodontalChartResponse:
    result = await read_periodontal_charts(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        chart_id,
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
    "/periodontal-charts/{chart_id}/history",
    operation_id="listPatientPeriodontalChartHistory",
)
async def list_periodontal_chart_history(
    account_id: UUID7,
    patient_id: UUID7,
    chart_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DentalPeriodontalChartHistoryResponse]:
    result = await read_periodontal_chart_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        chart_id,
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
