from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.inventory.application.restock_cases import (
    get_restock_order,
    list_expiring_batches,
    list_restock_orders,
    list_restock_suggestions,
)
from src.api.inventory.domain.movements import (
    ExpiringBatchResponse,
    ExpiringBatchesQuery,
)
from src.api.inventory.domain.restock import (
    RestockOrderQuery,
    RestockOrderResponse,
    RestockSuggestionResponse,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PageQuery, PaginatedResponse

router = APIRouter(
    tags=["inventory"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/v1/accounts/{account_id}/inventory/batches/expiring",
    operation_id="listExpiringInventoryBatches",
    response_model=PaginatedResponse[ExpiringBatchResponse],
)
async def list_expiring_inventory_batches(
    account_id: UUID7,
    query: Annotated[ExpiringBatchesQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[ExpiringBatchResponse]:
    result = await list_expiring_batches(
        db,
        authorization.credentials if authorization else None,
        account_id,
        query,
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
    "/v1/accounts/{account_id}/inventory/restock-suggestions",
    operation_id="listInventoryRestockSuggestions",
    response_model=PaginatedResponse[RestockSuggestionResponse],
)
async def list_inventory_restock_suggestions(
    account_id: UUID7,
    query: Annotated[PageQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    supplier_id: Annotated[UUID7 | None, Query(alias="supplierId")] = None,
) -> PaginatedResponse[RestockSuggestionResponse]:
    result = await list_restock_suggestions(
        db,
        authorization.credentials if authorization else None,
        account_id,
        query,
        supplier_id=supplier_id,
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
    "/v1/accounts/{account_id}/inventory/restock-orders",
    operation_id="listInventoryRestockOrders",
    response_model=PaginatedResponse[RestockOrderResponse],
)
async def list_inventory_restock_orders(
    account_id: UUID7,
    query: Annotated[RestockOrderQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[RestockOrderResponse]:
    result = await list_restock_orders(
        db,
        authorization.credentials if authorization else None,
        account_id,
        query,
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
    "/v1/accounts/{account_id}/inventory/restock-orders/{order_id}",
    operation_id="getInventoryRestockOrder",
    response_model=RestockOrderResponse,
)
async def get_inventory_restock_order(
    account_id: UUID7,
    order_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> RestockOrderResponse:
    result = await get_restock_order(
        db,
        authorization.credentials if authorization else None,
        account_id,
        order_id,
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
