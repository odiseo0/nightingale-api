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
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.encounters.application.addenda_cases import read_encounter_addenda
from src.api.encounters.application.diagnoses_cases import (
    read_encounter_diagnoses,
    read_encounter_diagnosis_history,
)
from src.api.encounters.application.encounters_cases import (
    read_encounter_history,
    read_encounters,
    read_last_visit,
)
from src.api.encounters.domain.addenda import (
    ClinicalEncounterAddendumResponse,
    EncounterAddendumQuery,
)
from src.api.encounters.domain.diagnoses import (
    EncounterDiagnosisHistoryResponse,
    EncounterDiagnosisQuery,
    EncounterDiagnosisResponse,
)
from src.api.encounters.domain.encounters import (
    EncounterQuery,
    LastVisitResponse,
    PatientEncounterHistoryResponse,
    PatientEncounterResponse,
)
from src.api.errors import no_query_parameters
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    prefix="/v1/accounts/{account_id}/patients/{patient_id}",
    tags=["clinical-encounters"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get("/encounters", operation_id="listPatientEncounters")
async def list_encounters(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[EncounterQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PatientEncounterResponse]:
    result = await read_encounters(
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
    "/encounters/{encounter_id}",
    operation_id="getPatientEncounter",
    dependencies=[Depends(no_query_parameters)],
)
async def get_encounter(
    account_id: UUID7,
    patient_id: UUID7,
    encounter_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PatientEncounterResponse:
    result = await read_encounters(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        encounter_id,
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
    "/encounters/{encounter_id}/history", operation_id="listPatientEncounterHistory"
)
async def list_encounter_history(
    account_id: UUID7,
    patient_id: UUID7,
    encounter_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[PatientEncounterHistoryResponse]:
    result = await read_encounter_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        encounter_id,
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
    "/last-visit",
    operation_id="getPatientLastVisit",
    dependencies=[Depends(no_query_parameters)],
)
async def get_last_visit(
    account_id: UUID7,
    patient_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> LastVisitResponse:
    result = await read_last_visit(
        db, authorization.credentials if authorization else None, account_id, patient_id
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


@router.get("/encounter-diagnoses", operation_id="listPatientEncounterDiagnoses")
async def list_encounter_diagnoses(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[EncounterDiagnosisQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[EncounterDiagnosisResponse]:
    result = await read_encounter_diagnoses(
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
    "/encounter-diagnoses/{diagnosis_id}",
    operation_id="getPatientEncounterDiagnosis",
    dependencies=[Depends(no_query_parameters)],
)
async def get_encounter_diagnosis(
    account_id: UUID7,
    patient_id: UUID7,
    diagnosis_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> EncounterDiagnosisResponse:
    result = await read_encounter_diagnoses(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        diagnosis_id,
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
    "/encounter-diagnoses/{diagnosis_id}/history",
    operation_id="listPatientEncounterDiagnosisHistory",
)
async def list_encounter_diagnosis_history(
    account_id: UUID7,
    patient_id: UUID7,
    diagnosis_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[EncounterDiagnosisHistoryResponse]:
    result = await read_encounter_diagnosis_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        diagnosis_id,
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


@router.get("/encounter-addenda", operation_id="listPatientEncounterAddenda")
async def list_encounter_addenda(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[EncounterAddendumQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[ClinicalEncounterAddendumResponse]:
    result = await read_encounter_addenda(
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
    "/encounter-addenda/{addendum_id}",
    operation_id="getPatientEncounterAddendum",
    dependencies=[Depends(no_query_parameters)],
)
async def get_encounter_addendum(
    account_id: UUID7,
    patient_id: UUID7,
    addendum_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ClinicalEncounterAddendumResponse:
    result = await read_encounter_addenda(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        addendum_id,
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
