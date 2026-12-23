from datetime import UTC, date, datetime
from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.billing.application.charge_cases import billing_scope
from src.api.billing.application.rates_cases import (
    RateDateExistsError,
    list_exchange_rates,
    register_exchange_rate,
)
from src.api.billing.application.review_cases import IdempotencyConflictError
from src.api.billing.domain.payments import (
    BillingRateCreateRequest,
    BillingRateResponse,
    PriceResolutionResponse,
)
from src.api.services.application.services_cases import resolve_service_price
from src.api.subscriptions.application.access_cases import CommerciallySuspended
from src.core import Err, Ok
from src.core.db import get_db, transaction
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    tags=["billing"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 409, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/v1/accounts/{account_id}/billing/price-resolution",
    operation_id="resolveBillingPrice",
    response_model=PriceResolutionResponse,
)
async def resolve_billing_price(
    account_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    service_id: Annotated[UUID7, Query(alias="serviceId")],
    professional_id: Annotated[UUID7, Query(alias="professionalId")],
) -> PriceResolutionResponse:
    async with transaction(db):
        scope = await billing_scope(
            db,
            authorization.credentials if authorization else None,
            account_id,
            ("billing_read", "billing_charges"),
        )

        if isinstance(scope, Err):
            result = scope
        else:
            resolved = await resolve_service_price(
                db, account_id, professional_id, service_id
            )
            result = (
                # PRICE_NOT_DEFINED is a uniform absence, distinct from zero (D25).
                Err(AccountObjectNotFound())
                if resolved is None
                else Ok(
                    PriceResolutionResponse(
                        service_id=service_id,
                        source=resolved.source,
                        amount=resolved.amount,
                        currency=resolved.currency,
                        resolved_at=datetime.now(UTC),
                    )
                )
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
        case Err(AccountObjectNotFound()):
            raise HTTPException(404, detail="PRICE_NOT_DEFINED")
        case unexpected:
            assert_never(unexpected)


@router.get(
    "/v1/accounts/{account_id}/billing/exchange-rates",
    operation_id="listBillingExchangeRates",
    response_model=PaginatedResponse[BillingRateResponse],
)
async def list_billing_exchange_rates(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    from_: Annotated[date | None, Query(alias="from")] = None,
    until: Annotated[date | None, Query()] = None,
) -> PaginatedResponse[BillingRateResponse]:
    result = await list_exchange_rates(
        db,
        authorization.credentials if authorization else None,
        account_id,
        query.page,
        query.shows,
        date_from=from_,
        date_until=until,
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


@router.post(
    "/v1/accounts/{account_id}/billing/exchange-rates",
    operation_id="registerBillingExchangeRate",
    response_model=BillingRateResponse,
    status_code=201,
)
async def register_billing_exchange_rate(
    account_id: UUID7,
    payload: BillingRateCreateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> BillingRateResponse:
    result = await register_exchange_rate(
        db, authorization.credentials if authorization else None, account_id, payload
    )

    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(CommerciallySuspended()):
            raise HTTPException(403, detail="SUBSCRIPTION_SUSPENDED")
        case Err(AccountNotFound()):
            raise HTTPException(404)
        case Err(IdempotencyConflictError()):
            raise HTTPException(409, detail="IDEMPOTENCY_CONFLICT")
        case Err(RateDateExistsError()):
            raise HTTPException(409, detail="RATE_DATE_EXISTS")
        case unexpected:
            assert_never(unexpected)
