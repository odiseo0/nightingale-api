from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.errors import no_query_parameters
from src.api.specialties.application.dental_sessions_cases import (
    read_dental_lab_order_history,
    read_dental_lab_orders,
    read_dental_session_note_history,
    read_dental_session_notes,
)
from src.api.specialties.application.systemic_cases import (
    read_dental_systemic_crosscheck,
)
from src.api.specialties.domain.dental_sessions import (
    DentalLabOrderHistoryResponse,
    DentalLabOrderQuery,
    DentalLabOrderResponse,
    DentalSessionNoteHistoryResponse,
    DentalSessionNoteQuery,
    DentalSessionNoteResponse,
)
from src.api.specialties.domain.systemic_crosscheck import (
    DentalSystemicCrosscheckQuery,
    DentalSystemicCrosscheckResponse,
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


@router.get("/dental-sessions", operation_id="listPatientDentalSessions")
async def list_dental_sessions(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DentalSessionNoteQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DentalSessionNoteResponse]:
    result = await read_dental_session_notes(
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
    "/dental-sessions/{session_id}",
    operation_id="getPatientDentalSession",
    dependencies=[Depends(no_query_parameters)],
)
async def get_dental_session(
    account_id: UUID7,
    patient_id: UUID7,
    session_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DentalSessionNoteResponse:
    result = await read_dental_session_notes(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        session_id,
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
    "/dental-sessions/{session_id}/history",
    operation_id="listPatientDentalSessionHistory",
)
async def list_dental_session_history(
    account_id: UUID7,
    patient_id: UUID7,
    session_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DentalSessionNoteHistoryResponse]:
    result = await read_dental_session_note_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        session_id,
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


@router.get("/dental-lab-orders", operation_id="listPatientDentalLabOrders")
async def list_dental_lab_orders(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DentalLabOrderQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DentalLabOrderResponse]:
    result = await read_dental_lab_orders(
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
    "/dental-lab-orders/{order_id}",
    operation_id="getPatientDentalLabOrder",
    dependencies=[Depends(no_query_parameters)],
)
async def get_dental_lab_order(
    account_id: UUID7,
    patient_id: UUID7,
    order_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DentalLabOrderResponse:
    result = await read_dental_lab_orders(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        PageQuery(),
        order_id,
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
    "/dental-lab-orders/{order_id}/history",
    operation_id="listPatientDentalLabOrderHistory",
)
async def list_dental_lab_order_history(
    account_id: UUID7,
    patient_id: UUID7,
    order_id: UUID7,
    query: Annotated[ClinicalHistoryQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[DentalLabOrderHistoryResponse]:
    result = await read_dental_lab_order_history(
        db,
        authorization.credentials if authorization else None,
        account_id,
        patient_id,
        order_id,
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
    "/dental/systemic-crosscheck",
    operation_id="evaluateDentalSystemicCrosscheck",
)
async def evaluate_dental_systemic_crosscheck_route(
    account_id: UUID7,
    patient_id: UUID7,
    query: Annotated[DentalSystemicCrosscheckQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> DentalSystemicCrosscheckResponse:
    result = await read_dental_systemic_crosscheck(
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
