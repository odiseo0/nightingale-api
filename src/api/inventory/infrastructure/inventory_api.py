from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID7
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.inventory.application.catalog_cases import (
    get_item,
    list_items,
    list_locations,
    list_suppliers,
    list_templates,
)
from src.api.inventory.application.movement_cases import list_item_movements
from src.api.inventory.application.restock_cases import get_inventory_summary
from src.api.inventory.domain.items import (
    InventoryItemQuery,
    InventoryItemResponse,
    InventoryLocationQuery,
    InventoryLocationResponse,
    InventorySummaryResponse,
    InventorySupplierQuery,
    InventorySupplierResponse,
)
from src.api.inventory.domain.movements import (
    InventoryMovementQuery,
    InventoryMovementResponse,
)
from src.api.inventory.domain.templates import (
    InventoryTemplateItem,
    InventoryTemplateQuery,
)
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import ApiError, PaginatedResponse

router = APIRouter(
    tags=["inventory"],
    responses={code: {"model": ApiError} for code in (401, 403, 404, 422, 503)},
)
bearer = HTTPBearer(auto_error=False)


@router.get(
    "/v1/accounts/{account_id}/inventory/summary",
    operation_id="getInventorySummary",
    response_model=InventorySummaryResponse,
)
async def get_inventory_summary_endpoint(
    account_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> InventorySummaryResponse:
    result = await get_inventory_summary(
        db,
        authorization.credentials if authorization else None,
        account_id,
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
    "/v1/accounts/{account_id}/inventory/locations",
    operation_id="listInventoryLocations",
    response_model=PaginatedResponse[InventoryLocationResponse],
)
async def list_inventory_locations(
    account_id: UUID7,
    query: Annotated[InventoryLocationQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[InventoryLocationResponse]:
    result = await list_locations(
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
    "/v1/accounts/{account_id}/inventory/suppliers",
    operation_id="listInventorySuppliers",
    response_model=PaginatedResponse[InventorySupplierResponse],
)
async def list_inventory_suppliers(
    account_id: UUID7,
    query: Annotated[InventorySupplierQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[InventorySupplierResponse]:
    result = await list_suppliers(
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
    "/v1/accounts/{account_id}/inventory/items",
    operation_id="listInventoryItems",
    response_model=PaginatedResponse[InventoryItemResponse],
)
async def list_inventory_items(
    account_id: UUID7,
    query: Annotated[InventoryItemQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[InventoryItemResponse]:
    result = await list_items(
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
    "/v1/accounts/{account_id}/inventory/items/{item_id}",
    operation_id="getInventoryItem",
    response_model=InventoryItemResponse,
)
async def get_inventory_item(
    account_id: UUID7,
    item_id: UUID7,
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> InventoryItemResponse:
    result = await get_item(
        db,
        authorization.credentials if authorization else None,
        account_id,
        item_id,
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
    "/v1/accounts/{account_id}/inventory/items/{item_id}/movements",
    operation_id="listInventoryItemMovements",
    response_model=PaginatedResponse[InventoryMovementResponse],
)
async def list_inventory_item_movements(
    account_id: UUID7,
    item_id: UUID7,
    query: Annotated[InventoryMovementQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[InventoryMovementResponse]:
    result = await list_item_movements(
        db,
        authorization.credentials if authorization else None,
        account_id,
        item_id,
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
    "/v1/accounts/{account_id}/inventory/templates",
    operation_id="listInventoryTemplates",
    response_model=PaginatedResponse[InventoryTemplateItem],
)
async def list_inventory_templates(
    account_id: UUID7,
    query: Annotated[InventoryTemplateQuery, Query()],
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> PaginatedResponse[InventoryTemplateItem]:
    result = await list_templates(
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
