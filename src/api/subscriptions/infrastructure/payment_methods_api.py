from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.payment_methods_cases import (
    InvalidMethodCurrency,
    LastActiveMethod,
    PaymentMethodNotFound,
    VersionConflict,
    get_account_payment_config,
    list_operator_payment_methods,
    update_operator_payment_method,
)
from src.api.subscriptions.domain.payment_methods import (
    OperatorPlatformPaymentMethodsResponse,
    OperatorPlatformPaymentMethodUpdateRequest,
    PlatformPaymentConfigResponse,
    PlatformPaymentMethodView,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError

account_payment_methods_router = APIRouter(
    prefix="/v1/accounts/{account_id}/subscription",
    tags=["subscriptions"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422)},
)
operator_payment_methods_router = APIRouter(
    prefix="/v1/operator/payment-methods",
    tags=["operator-subscriptions"],
    responses={code: {"model": ApiError} for code in (401, 403, 422)},
)
bearer = HTTPBearer(auto_error=False)


@account_payment_methods_router.get(
    "/payment-methods", operation_id="getPlatformPaymentMethods"
)
async def get_platform_payment_methods(
    account_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PlatformPaymentConfigResponse:
    result = await get_account_payment_config(
        db, authorization.credentials if authorization else None, account_id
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


@operator_payment_methods_router.get("", operation_id="listOperatorPaymentMethods")
async def list_platform_payment_methods_operator(
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> OperatorPlatformPaymentMethodsResponse:
    result = await list_operator_payment_methods(
        db, authorization.credentials if authorization else None
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case unexpected:
            assert_never(unexpected)


@operator_payment_methods_router.post(
    "/{code}",
    operation_id="updateOperatorPaymentMethod",
    responses={code: {"model": ApiError} for code in (404, 409)},
)
async def update_platform_payment_method_operator(
    code: str,
    payload: OperatorPlatformPaymentMethodUpdateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PlatformPaymentMethodView:
    result = await update_operator_payment_method(
        db, authorization.credentials if authorization else None, code, payload
    )
    match result:
        case Ok(response):
            return response
        case Err(InvalidCredential()):
            raise HTTPException(401)
        case Err(AccessDenied()):
            raise HTTPException(403)
        case Err(PaymentMethodNotFound()):
            raise HTTPException(404)
        case Err(InvalidMethodCurrency()):
            raise HTTPException(422, detail="INVALID_METHOD_CURRENCY")
        case Err(LastActiveMethod()):
            raise HTTPException(409, detail="LAST_ACTIVE_PAYMENT_METHOD")
        case Err(VersionConflict()):
            raise HTTPException(409, detail="VERSION_CONFLICT")
        case unexpected:
            assert_never(unexpected)
