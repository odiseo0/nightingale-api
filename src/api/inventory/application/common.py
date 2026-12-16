from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo

from src.api.accounts.application.accounts_cases import account_context
from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    InventoryAction,
)
from src.api.accounts.domain.errors import AccountNotFound
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.inventory.domain.items import (
    InventoryBatchResponse,
    InventoryItemResponse,
    InventoryLocationResponse,
    InventorySupplierResponse,
    classify_expiry_band,
    compute_stock_status,
    compute_suggested_reorder_qty,
)
from src.api.inventory.domain.movements import InventoryMovementResponse
from src.api.inventory.domain.restock import (
    RestockOrderLineResponse,
    RestockOrderResponse,
)
from src.core import Err, Ok, Result
from src.core.schema import BaseModel

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.inventory.repository.models import (
        InventoryBatch,
        InventoryItem,
        InventoryLocation,
        InventoryMovement,
        InventoryRestockOrder,
        InventoryRestockOrderItem,
        InventorySupplier,
    )


def has_inventory_permission(
    context: AccountContext, required: InventoryAction
) -> bool:
    """Owners hold full access; assistants require the explicit inventory grant."""
    return context.owner or context.inventory_permissions.granted(required)


async def inventory_scope(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    required: InventoryAction = "inventory_read",
) -> Result[AccountContext, InvalidCredential | AccountNotFound | AccessDenied]:
    identity = await authenticate(db, credential)
    if isinstance(identity, Err):
        return identity

    scope = await account_context(db, identity.value, account_id, require_device=True)
    if isinstance(scope, Err):
        return scope

    context = scope.value
    if context.account.status != "active" or not has_inventory_permission(
        context, required
    ):
        return Err(AccessDenied())

    return Ok(context)


def account_local_date(context: AccountContext, now: datetime) -> date:
    """Resolve current civil date in the account's IANA time zone (IN-O05)."""
    return now.astimezone(ZoneInfo(context.account.time_zone)).date()


def inventory_change(
    entity_type: str,
    entity_id: UUID,
    state: BaseModel,
    version: int,
    account_id: UUID,
) -> AccountChange:
    return AccountChange(
        entity_type=entity_type,
        entity_key=str(entity_id),
        state=state,
        version=version,
        audience="inventory",
        account_id=account_id,
    )


def location_projection(row: InventoryLocation) -> InventoryLocationResponse:
    return InventoryLocationResponse.model_validate(row)


def supplier_projection(row: InventorySupplier) -> InventorySupplierResponse:
    return InventorySupplierResponse.model_validate(row)


def batch_projection(
    row: InventoryBatch, today_local: date
) -> InventoryBatchResponse:
    return InventoryBatchResponse(
        id=row.id,
        account_id=row.account_id,
        item_id=row.item_id,
        batch_code=row.batch_code,
        expires_at=row.expires_at,
        qty_remaining=row.qty_remaining,
        status=row.status,
        quarantine_reason=getattr(row, "quarantine_reason", None),
        expiry_band=classify_expiry_band(row.expires_at, today_local),
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def item_projection(
    row: InventoryItem,
    batches: list[InventoryBatch] | None = None,
    today_local: date | None = None,
) -> InventoryItemResponse:
    batch_views = (
        [batch_projection(b, today_local) for b in batches]
        if batches is not None and today_local is not None
        else []
    )
    return InventoryItemResponse(
        id=row.id,
        account_id=row.account_id,
        name=row.name,
        sku=row.sku,
        template_item_code=row.template_item_code,
        item_kind=row.item_kind,
        category=row.category,
        counting_unit=row.counting_unit,
        pack_size_note=row.pack_size_note,
        location_id=row.location_id,
        preferred_supplier_id=row.preferred_supplier_id,
        current_qty=row.current_qty,
        min_stock=row.min_stock,
        par_level=row.par_level,
        stock_status=compute_stock_status(row.current_qty, row.min_stock),
        suggested_reorder_qty=compute_suggested_reorder_qty(
            row.current_qty, row.min_stock, row.par_level
        ),
        instrument_status=row.instrument_status,
        maintenance_notes=row.maintenance_notes,
        next_maintenance_date=row.next_maintenance_date,
        last_unit_cost=row.last_unit_cost,
        cost_currency=row.cost_currency,
        notes=row.notes,
        status=row.status,
        batches=batch_views,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def movement_projection(row: InventoryMovement) -> InventoryMovementResponse:
    return InventoryMovementResponse.model_validate(row)


def restock_order_projection(
    row: InventoryRestockOrder, lines: list[InventoryRestockOrderItem]
) -> RestockOrderResponse:
    return RestockOrderResponse(
        id=row.id,
        account_id=row.account_id,
        supplier_id=row.supplier_id,
        status=row.status,
        notes=row.notes,
        ordered_at=row.ordered_at,
        received_at=row.received_at,
        created_by_user_id=row.created_by_user_id,
        lines=[RestockOrderLineResponse.model_validate(line) for line in lines],
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )
