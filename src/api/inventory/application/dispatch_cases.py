from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext, AccountEffect
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.inventory.application.catalog_cases import (
    apply_item_operation,
    apply_location_operation,
    apply_supplier_operation,
    apply_template_operation,
)
from src.api.inventory.application.cycle_count_cases import (
    apply_cycle_count_operation,
    apply_instrument_status_operation,
)
from src.api.inventory.application.movement_cases import (
    apply_batch_quarantine_operation,
    apply_restock_in_operation,
    apply_usage_operation,
    apply_waste_operation,
)
from src.api.inventory.application.restock_cases import apply_restock_order_operation
from src.core import Err, Result
from src.core.schema import BaseModel

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_LOCATION_ACTIONS = frozenset(
    {
        "CreateInventoryLocation",
        "UpdateInventoryLocation",
        "SetInventoryLocationStatus",
    }
)
_SUPPLIER_ACTIONS = frozenset(
    {
        "CreateInventorySupplier",
        "UpdateInventorySupplier",
        "SetInventorySupplierStatus",
    }
)
_ITEM_ACTIONS = frozenset(
    {
        "CreateInventoryItem",
        "UpdateInventoryItem",
        "SetInventoryItemStatus",
    }
)
_ORDER_ACTIONS = frozenset(
    {
        "CreateInventoryRestockOrder",
        "UpdateInventoryRestockOrder",
        "MarkInventoryRestockOrderSent",
        "ReceiveInventoryRestockOrder",
        "CancelInventoryRestockOrder",
    }
)


async def apply_inventory_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID | dict[str, UUID],
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    """Dispatch a validated typed inventory operation to its domain use case."""
    if not isinstance(entity_key, UUID):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    if action in _LOCATION_ACTIONS:
        return await apply_location_operation(
            db, context, action, entity_key, expected_version, payload
        )
    if action in _SUPPLIER_ACTIONS:
        return await apply_supplier_operation(
            db, context, action, entity_key, expected_version, payload
        )
    if action in _ITEM_ACTIONS:
        return await apply_item_operation(
            db, context, action, entity_key, expected_version, payload, operation_id
        )
    if action == "ApplyInventoryTemplate":
        return await apply_template_operation(db, context, payload, operation_id)
    if action == "RecordInventoryUsage":
        return await apply_usage_operation(
            db, context, entity_key, payload, operation_id
        )
    if action == "RecordInventoryWaste":
        return await apply_waste_operation(
            db, context, entity_key, payload, operation_id
        )
    if action == "RecordInventoryRestockIn":
        return await apply_restock_in_operation(
            db, context, entity_key, payload, operation_id
        )
    if action == "SetInventoryBatchQuarantine":
        return await apply_batch_quarantine_operation(
            db, context, entity_key, expected_version, payload
        )
    if action == "SubmitInventoryCycleCount":
        return await apply_cycle_count_operation(db, context, payload, operation_id)
    if action == "UpdateInventoryInstrumentStatus":
        return await apply_instrument_status_operation(
            db, context, entity_key, expected_version, payload, operation_id
        )
    if action in _ORDER_ACTIONS:
        return await apply_restock_order_operation(
            db, context, action, entity_key, expected_version, payload, operation_id
        )
    return Err(AccountRuleError("UNSUPPORTED_OPERATION"))
