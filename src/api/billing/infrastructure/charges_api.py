from typing import Annotated, Literal, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7, AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import (
    AccountNotFound,
    AccountObjectNotFound,
    AccountRuleError,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.billing.application.charge_cases import (
    billing_scope,
    read_charge_detail,
    read_charges,
)
from src.api.billing.application.grant_cases import (
    issue_grant,
    list_grants,
    revoke_grant,
)
from src.api.billing.application.review_cases import IdempotencyConflictError
from src.api.billing.domain.charges import ChargeDetailResponse, ChargeResponse
from src.api.billing.domain.payments import (
    GrantCreateRequest,
    GrantIssuedResponse,
    GrantResponse,
)
from src.api.subscriptions.application.access_cases import (
    CommerciallySuspended,
    ensure_commercially_available,
)
from src.core import Err, Ok
from src.core.db import get_db, transaction
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    tags=["billing"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 409, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/v1/accounts/{account_id}/billing/charges",
    operation_id="listBillingCharges",
    response_model=PaginatedResponse[ChargeResponse],
)
async def list_billing_charges(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    patient_id: Annotated[UUID7 | None, Query(alias="patientId")] = None,
    appointment_id: Annotated[UUID7 | None, Query(alias="appointmentId")] = None,
    status: Annotated[Literal["draft", "issued", "cancelled"] | None, Query()] = None,
    currency: Annotated[Literal["USD", "VES"] | None, Query()] = None,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    until: Annotated[AwareDatetime | None, Query()] = None,
) -> PaginatedResponse[ChargeResponse]:
    result = await read_charges(
        db,
        authorization.credentials if authorization else None,
        account_id,
        query.page,
        query.shows,
        patient_id=patient_id,
        status=status,
        currency=currency,
        issued_from=from_,
        issued_until=until,
        appointment_id=appointment_id,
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
    "/v1/accounts/{account_id}/billing/charges/{charge_id}",
    operation_id="getBillingCharge",
    response_model=ChargeDetailResponse,
)
async def get_billing_charge(
    account_id: UUID7,
    charge_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ChargeDetailResponse:
    result = await read_charge_detail(
        db, authorization.credentials if authorization else None, account_id, charge_id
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


@router.post(
    "/v1/accounts/{account_id}/billing/grants",
    operation_id="issueBillingGrant",
    response_model=GrantIssuedResponse,
    status_code=201,
)
async def issue_billing_grant(
    account_id: UUID7,
    payload: GrantCreateRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> GrantIssuedResponse:
    response.headers["Cache-Control"] = "no-store"
    async with transaction(db):
        scope = await billing_scope(
            db,
            authorization.credentials if authorization else None,
            account_id,
            "billing_review",
        )

        if isinstance(scope, Err):
            result = scope
        else:
            available = await ensure_commercially_available(db, account_id)
            if isinstance(available, Err):
                result = available
            else:
                result = await issue_grant(db, scope.value, payload)

    match result:
        case Ok(issued):
            return issued
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(CommerciallySuspended()):
            raise HTTPException(403, detail="SUBSCRIPTION_SUSPENDED")
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case Err(IdempotencyConflictError()):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case Err(AccountRuleError(code=code)):
            if code == "CHARGE_NOT_ISSUED":
                raise HTTPException(409, detail=code)
            raise HTTPException(422, detail=code)
        case unexpected:
            assert_never(unexpected)


@router.post(
    "/v1/accounts/{account_id}/billing/grants/{grant_id}/revocation",
    operation_id="revokeBillingGrant",
    response_model=GrantResponse,
)
async def revoke_billing_grant(
    account_id: UUID7,
    grant_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> GrantResponse:
    async with transaction(db):
        scope = await billing_scope(
            db,
            authorization.credentials if authorization else None,
            account_id,
            "billing_review",
        )

        if isinstance(scope, Err):
            result = scope
        else:
            available = await ensure_commercially_available(db, account_id)
            if isinstance(available, Err):
                result = available
            else:
                result = await revoke_grant(db, scope.value, grant_id)

    match result:
        case Ok(revoked):
            return revoked
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(CommerciallySuspended()):
            raise HTTPException(403, detail="SUBSCRIPTION_SUSPENDED")
        case Err(AccountNotFound() | AccountObjectNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/accounts/{account_id}/billing/grants",
    operation_id="listBillingGrants",
    response_model=PaginatedResponse[GrantResponse],
)
async def list_billing_grants(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    patient_id: Annotated[UUID7 | None, Query(alias="patientId")] = None,
    charge_id: Annotated[UUID7 | None, Query(alias="chargeId")] = None,
    status: Annotated[Literal["active", "expired", "revoked"] | None, Query()] = None,
) -> PaginatedResponse[GrantResponse]:
    async with transaction(db):
        scope = await billing_scope(
            db,
            authorization.credentials if authorization else None,
            account_id,
            ("billing_read", "billing_review"),
        )

        if isinstance(scope, Err):
            result = scope
        else:
            result = Ok(
                await list_grants(
                    db,
                    account_id,
                    query.page,
                    query.shows,
                    patient_id=patient_id,
                    charge_id=charge_id,
                    status=status,
                )
            )

    match result:
        case Ok(page):
            return page
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(AccountNotFound()):
            raise HTTPException(404)
        case unexpected:
            assert_never(unexpected)
