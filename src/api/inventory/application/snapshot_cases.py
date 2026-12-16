from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext
from src.api.inventory.application.common import (
    account_local_date,
    batch_projection,
    has_inventory_permission,
    item_projection,
    location_projection,
    movement_projection,
    restock_order_projection,
    supplier_projection,
)
from src.api.inventory.repository.dao import (
    dao_inventory_batches,
    dao_inventory_items,
    dao_inventory_locations,
    dao_inventory_movements,
    dao_inventory_restock_order_items,
    dao_inventory_restock_orders,
    dao_inventory_suppliers,
)
from src.api.sync.domain.downloads import SyncItem
from src.core.utils.utils import datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.inventory.repository.models import (
        InventoryBatch,
        InventoryRestockOrderItem,
    )


async def _snapshot_catalog(
    db: AsyncSession, account_id: UUID, today_local: date
) -> list[SyncItem]:
    locations = await dao_inventory_locations.all_for_account(db, account_id)
    suppliers = await dao_inventory_suppliers.all_for_account(db, account_id)
    items = await dao_inventory_items.all_for_account(db, account_id)
    batches = await dao_inventory_batches.all_for_account(db, account_id)

    batches_by_item: dict[UUID, list[InventoryBatch]] = {}
    for batch in batches:
        batches_by_item.setdefault(batch.item_id, []).append(batch)

    sync_items: list[SyncItem] = []
    for loc in locations:
        sync_items.append(
            SyncItem(
                entity_type="inventory_location",
                entity_key=loc.id,
                entity_version=loc.version,
                state=location_projection(loc),
            )
        )
    for sup in suppliers:
        sync_items.append(
            SyncItem(
                entity_type="inventory_supplier",
                entity_key=sup.id,
                entity_version=sup.version,
                state=supplier_projection(sup),
            )
        )
    for item in items:
        item_batches = (
            batches_by_item.get(item.id, [])
            if item.item_kind == "expirable_consumable"
            else None
        )
        sync_items.append(
            SyncItem(
                entity_type="inventory_item",
                entity_key=item.id,
                entity_version=item.version,
                state=item_projection(item, item_batches, today_local),
            )
        )
    for batch in batches:
        sync_items.append(
            SyncItem(
                entity_type="inventory_batch",
                entity_key=batch.id,
                entity_version=batch.version,
                state=batch_projection(batch, today_local),
            )
        )
    return sync_items


async def _snapshot_operations(
    db: AsyncSession, account_id: UUID
) -> list[SyncItem]:
    movements = await dao_inventory_movements.all_for_account(db, account_id)
    orders = await dao_inventory_restock_orders.all_for_account(db, account_id)
    lines = await dao_inventory_restock_order_items.all_for_account(db, account_id)

    lines_by_order: dict[UUID, list[InventoryRestockOrderItem]] = {}
    for line in lines:
        lines_by_order.setdefault(line.order_id, []).append(line)

    sync_items: list[SyncItem] = []
    for move in movements:
        sync_items.append(
            SyncItem(
                entity_type="inventory_movement",
                entity_key=move.id,
                entity_version=1,
                state=movement_projection(move),
            )
        )
    for order in orders:
        sync_items.append(
            SyncItem(
                entity_type="inventory_restock_order",
                entity_key=order.id,
                entity_version=order.version,
                state=restock_order_projection(order, lines_by_order.get(order.id, [])),
            )
        )
    return sync_items


async def snapshot_inventory(
    db: AsyncSession,
    context: AccountContext,
    today_local: date | None = None,
) -> list[SyncItem]:
    """Build closed-audience inventory projections only when inventory_read holds."""
    if not has_inventory_permission(context, "inventory_read"):
        return []

    effective_today = today_local or account_local_date(context, datetime_now())
    catalog = await _snapshot_catalog(db, context.account.id, effective_today)
    operations = await _snapshot_operations(db, context.account.id)
    return [*catalog, *operations]
