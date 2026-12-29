from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
)
from src.api.accounts.domain.errors import (
    AccountNotFound,
    AccountObjectNotFound,
    AccountRuleError,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.inventory.application.common import (
    account_local_date,
    has_inventory_permission,
    inventory_change,
    inventory_scope,
    item_projection,
    restock_order_projection,
)
from src.api.inventory.application.movement_cases import (
    record_kardex_entry,
    upsert_expirable_batch,
)
from src.api.inventory.domain.items import (
    InventorySummaryResponse,
    classify_expiry_band,
    compute_suggested_reorder_qty,
)
from src.api.inventory.domain.movements import (
    ExpiringBatchesQuery,
    ExpiringBatchResponse,
)
from src.api.inventory.domain.restock import (
    CancelInventoryRestockOrderPayload,
    CreateInventoryRestockOrderPayload,
    MarkInventoryRestockOrderSentPayload,
    ReceiveInventoryRestockOrderPayload,
    RestockOrderLineInput,
    RestockOrderQuery,
    RestockOrderResponse,
    RestockSuggestionResponse,
    UpdateInventoryRestockOrderPayload,
)
from src.api.inventory.repository.dao import (
    dao_inventory_batches,
    dao_inventory_items,
    dao_inventory_restock_order_items,
    dao_inventory_restock_orders,
    dao_inventory_suppliers,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PageQuery, PaginatedResponse
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.inventory.domain.restock import ReceiveOrderLineInput
    from src.api.inventory.repository.models import (
        InventoryItem,
        InventoryRestockOrderItem,
    )


async def get_inventory_summary(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
) -> Result[
    InventorySummaryResponse,
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        today_local = account_local_date(scope.value, datetime_now())
        active, out_of_stock, low_stock = await dao_inventory_items.summary_counts(
            db, account_id
        )
        expired, expiring_30d = await dao_inventory_batches.expiry_counts(
            db, account_id, today_local, today_local + timedelta(days=30)
        )
        return Ok(
            InventorySummaryResponse(
                out_of_stock_count=out_of_stock,
                low_stock_count=low_stock,
                expiring_30d_count=expiring_30d,
                expired_count=expired,
                active_items_count=active,
            )
        )


def _band_bounds(band: str | None, today_local: date) -> tuple[date | None, date]:
    if band == "expired":
        return None, today_local - timedelta(days=1)
    if band == "expiring_30d":
        return today_local, today_local + timedelta(days=30)
    if band == "expiring_60d":
        return today_local + timedelta(days=31), today_local + timedelta(days=60)
    if band == "expiring_90d":
        return today_local + timedelta(days=61), today_local + timedelta(days=90)
    return None, today_local + timedelta(days=90)


async def list_expiring_batches(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: ExpiringBatchesQuery,
) -> Result[
    PaginatedResponse[ExpiringBatchResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        today_local = account_local_date(scope.value, datetime_now())
        min_date, until_date = _band_bounds(query.band, today_local)
        rows, total = await dao_inventory_batches.page_expiring(
            db, account_id, until_date, query.page, query.shows, min_date=min_date
        )
        items = [
            ExpiringBatchResponse(
                batch_id=batch.id,
                item_id=item.id,
                item_name=item.name,
                counting_unit=item.counting_unit,
                location_id=item.location_id,
                batch_code=batch.batch_code,
                expires_at=batch.expires_at,
                qty_remaining=batch.qty_remaining,
                status=batch.status,
                expiry_band=classify_expiry_band(batch.expires_at, today_local),
            )
            for batch, item in rows
        ]
        return Ok(PaginatedResponse[ExpiringBatchResponse](items=items, total=total))


async def list_restock_suggestions(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: PageQuery,
    supplier_id: UUID | None = None,
) -> Result[
    PaginatedResponse[RestockSuggestionResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        rows, total = await dao_inventory_items.restock_candidates(
            db, account_id, query.page, query.shows, supplier_id=supplier_id
        )
        items = [
            RestockSuggestionResponse(
                item_id=row.id,
                name=row.name,
                item_kind=row.item_kind,
                counting_unit=row.counting_unit,
                pack_size_note=row.pack_size_note,
                preferred_supplier_id=row.preferred_supplier_id,
                current_qty=row.current_qty,
                min_stock=row.min_stock,
                par_level=row.par_level,
                suggested_qty=compute_suggested_reorder_qty(
                    row.current_qty, row.min_stock, row.par_level
                ),
                last_unit_cost=row.last_unit_cost,
                cost_currency=row.cost_currency,
            )
            for row in rows
        ]
        return Ok(
            PaginatedResponse[RestockSuggestionResponse](items=items, total=total)
        )


async def list_restock_orders(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: RestockOrderQuery,
) -> Result[
    PaginatedResponse[RestockOrderResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        rows, total = await dao_inventory_restock_orders.page_list(
            db,
            account_id,
            query.page,
            query.shows,
            status=query.status,
            supplier_id=query.supplier_id,
        )
        lines_by_order = await dao_inventory_restock_order_items.list_for_orders(
            db, account_id, [order.id for order in rows]
        )
        items: list[RestockOrderResponse] = [
            restock_order_projection(order, lines_by_order.get(order.id, []))
            for order in rows
        ]
        return Ok(PaginatedResponse[RestockOrderResponse](items=items, total=total))


async def get_restock_order(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    order_id: UUID,
) -> Result[
    RestockOrderResponse,
    InvalidCredential | AccountNotFound | AccessDenied | AccountObjectNotFound,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        order = await dao_inventory_restock_orders.by_id(db, account_id, order_id)
        if order is Empty:
            return Err(AccountObjectNotFound())
        lines = await dao_inventory_restock_order_items.list_for_order(
            db, account_id, order.id
        )
        return Ok(restock_order_projection(order, lines))


async def _validate_order_refs(
    db: AsyncSession,
    account_id: UUID,
    supplier_id: UUID | None,
    lines: list[RestockOrderLineInput],
) -> Result[None, AccountObjectNotFound | AccountRuleError]:
    if supplier_id is not None:
        supplier = await dao_inventory_suppliers.by_id(db, account_id, supplier_id)
        if supplier is Empty:
            return Err(AccountObjectNotFound())
        if supplier.status != "active":
            return Err(AccountRuleError("ENTITY_INACTIVE"))
    item_ids = sorted({line.item_id for line in lines})
    items = await dao_inventory_items.by_ids_for_update(db, account_id, item_ids)
    if len(items) != len(item_ids):
        return Err(AccountObjectNotFound())
    for item in items:
        if item.status != "active":
            return Err(AccountRuleError("ITEM_INACTIVE", item.version))
    return Ok(None)


async def _create_restock_order(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    expected_version: int,
    payload: CreateInventoryRestockOrderPayload,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    if expected_version != 0:
        return Err(AccountRuleError("VERSION_CONFLICT"))
    existing = await dao_inventory_restock_orders.by_id(
        db, context.account.id, entity_key, for_update=True
    )
    if existing is not Empty:
        return Err(AccountRuleError("ALREADY_EXISTS", existing.version))
    valid = await _validate_order_refs(
        db, context.account.id, payload.supplier_id, payload.lines
    )
    if isinstance(valid, Err):
        return valid

    now = datetime_now()
    order = await dao_inventory_restock_orders.create(
        db,
        commit=False,
        obj_in={
            "id": entity_key,
            "account_id": context.account.id,
            "supplier_id": payload.supplier_id,
            "status": "draft",
            "notes": payload.notes,
            "ordered_at": None,
            "received_at": None,
            "created_by_user_id": context.actor.user_id,
            "date_added": now,
            "date_updated": now,
        },
    )
    line_dicts: list[dict[str, object]] = [
        {
            "id": uuid7(),
            "account_id": context.account.id,
            "order_id": order.id,
            "item_id": line.item_id,
            "requested_qty": line.requested_qty,
            "received_qty": 0,
            "unit_cost": None,
            "cost_currency": None,
            "batch_code": None,
            "expires_at": None,
        }
        for line in payload.lines
    ]
    created_lines = await dao_inventory_restock_order_items.replace_lines(
        db, context.account.id, order.id, line_dicts
    )
    state = restock_order_projection(order, created_lines)
    return Ok(
        AccountEffect(
            state,
            order.version,
            [
                inventory_change(
                    "inventory_restock_order",
                    order.id,
                    state,
                    order.version,
                    context.account.id,
                )
            ],
            False,
        )
    )


async def _update_restock_order(
    db: AsyncSession,
    context: AccountContext,
    order_id: UUID,
    expected_version: int,
    payload: UpdateInventoryRestockOrderPayload,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    order = await dao_inventory_restock_orders.by_id(
        db, context.account.id, order_id, for_update=True
    )
    if order is Empty:
        return Err(AccountObjectNotFound())
    if order.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", order.version))
    if order.status != "draft":
        return Err(AccountRuleError("INVALID_STATE_TRANSITION", order.version))

    if payload.supplier_id is not None and payload.supplier_id != order.supplier_id:
        sup = await dao_inventory_suppliers.by_id(
            db, context.account.id, payload.supplier_id
        )
        if sup is Empty:
            return Err(AccountObjectNotFound())
        if sup.status != "active":
            return Err(AccountRuleError("ENTITY_INACTIVE", order.version))
    if payload.lines is not None:
        valid = await _validate_order_refs(db, context.account.id, None, payload.lines)
        if isinstance(valid, Err):
            return valid

    changes: dict[str, object] = {}
    if "supplier_id" in payload.model_fields_set:
        changes["supplier_id"] = payload.supplier_id
    if "notes" in payload.model_fields_set:
        changes["notes"] = payload.notes

    now = datetime_now()
    if payload.lines is not None:
        line_dicts: list[dict[str, object]] = [
            {
                "id": uuid7(),
                "account_id": context.account.id,
                "order_id": order.id,
                "item_id": line.item_id,
                "requested_qty": line.requested_qty,
                "received_qty": 0,
                "unit_cost": None,
                "cost_currency": None,
                "batch_code": None,
                "expires_at": None,
            }
            for line in payload.lines
        ]
        lines = await dao_inventory_restock_order_items.replace_lines(
            db, context.account.id, order.id, line_dicts
        )
    else:
        lines = await dao_inventory_restock_order_items.list_for_order(
            db, context.account.id, order.id
        )

    order = await dao_inventory_restock_orders.apply_update(db, order, changes, now)
    state = restock_order_projection(order, lines)
    return Ok(
        AccountEffect(
            state,
            order.version,
            [
                inventory_change(
                    "inventory_restock_order",
                    order.id,
                    state,
                    order.version,
                    context.account.id,
                )
            ],
            False,
        )
    )


async def _transition_order_status(
    db: AsyncSession,
    context: AccountContext,
    order_id: UUID,
    expected_version: int,
    target_status: str,
    notes: str | None = None,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    order = await dao_inventory_restock_orders.by_id(
        db, context.account.id, order_id, for_update=True
    )
    if order is Empty:
        return Err(AccountObjectNotFound())
    if order.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", order.version))

    allowed_from = ("draft",) if target_status == "sent" else ("draft", "sent")
    if order.status not in allowed_from:
        return Err(AccountRuleError("INVALID_STATE_TRANSITION", order.version))

    now = datetime_now()
    changes: dict[str, object] = {"status": target_status}
    if target_status == "sent":
        changes["ordered_at"] = now
    if notes is not None:
        changes["notes"] = notes

    order = await dao_inventory_restock_orders.apply_update(db, order, changes, now)
    lines = await dao_inventory_restock_order_items.list_for_order(
        db, context.account.id, order.id
    )
    state = restock_order_projection(order, lines)
    return Ok(
        AccountEffect(
            state,
            order.version,
            [
                inventory_change(
                    "inventory_restock_order",
                    order.id,
                    state,
                    order.version,
                    context.account.id,
                )
            ],
            False,
        )
    )


def _validate_receive_entries(
    entries: list[ReceiveOrderLineInput],
    items_by_id: dict[UUID, InventoryItem],
    order_version: int,
) -> AccountRuleError | None:
    for entry in entries:
        item = items_by_id[entry.item_id]
        if (
            entry.received_qty > 0
            and item.item_kind == "expirable_consumable"
            and (entry.batch_code is None or entry.expires_at is None)
        ):
            return AccountRuleError("VALIDATION_ERROR", order_version)
        if item.item_kind != "expirable_consumable" and entry.batch_code is not None:
            return AccountRuleError("ITEM_KIND_MISMATCH", order_version)
    return None


async def _apply_received_line(
    db: AsyncSession,
    context: AccountContext,
    order_id: UUID,
    line: InventoryRestockOrderItem,
    entry: ReceiveOrderLineInput,
    item: InventoryItem,
    today_local: date,
    now,
    operation_id: UUID | None,
    changes: list[AccountChange],
) -> Result[None, AccountRuleError]:
    await dao_inventory_restock_order_items.update_received_line(
        db,
        context.account.id,
        line.id,
        entry.received_qty,
        {
            "unit_cost": entry.unit_cost,
            "cost_currency": entry.cost_currency,
            "batch_code": entry.batch_code,
            "expires_at": entry.expires_at,
        },
    )
    if entry.received_qty == 0:
        return Ok(None)

    batch_id: UUID | None = None
    if (
        item.item_kind == "expirable_consumable"
        and entry.batch_code is not None
        and entry.expires_at is not None
    ):
        batch_res = await upsert_expirable_batch(
            db,
            account_id=context.account.id,
            item_id=item.id,
            batch_code=entry.batch_code,
            expires_at=entry.expires_at,
            qty_added=entry.received_qty,
            today_local=today_local,
            now=now,
        )
        if isinstance(batch_res, Err):
            return batch_res
        batch, batch_change = batch_res.value
        batch_id = batch.id
        changes.append(batch_change)

    item_updates: dict[str, object] = {
        "current_qty": item.current_qty + entry.received_qty
    }
    if entry.unit_cost is not None:
        item_updates["last_unit_cost"] = entry.unit_cost
        item_updates["cost_currency"] = entry.cost_currency

    before = item.current_qty
    updated_item = await dao_inventory_items.apply_update(db, item, item_updates, now)
    batches_after = (
        await dao_inventory_batches.list_for_item(db, context.account.id, item.id)
        if item.item_kind == "expirable_consumable"
        else None
    )
    item_state = item_projection(updated_item, batches_after, today_local)
    changes.append(
        inventory_change(
            "inventory_item",
            updated_item.id,
            item_state,
            updated_item.version,
            context.account.id,
        )
    )
    _, mov_change = await record_kardex_entry(
        db,
        account_id=context.account.id,
        item_id=item.id,
        movement_kind="purchase_in",
        qty_delta=entry.received_qty,
        qty_before=before,
        qty_after=updated_item.current_qty,
        actor_user_id=context.actor.user_id,
        now=now,
        batch_id=batch_id,
        restock_order_id=order_id,
        unit_cost=entry.unit_cost,
        cost_currency=entry.cost_currency,
        reason="Recepción de pedido",
        operation_id=operation_id,
    )
    changes.append(mov_change)
    return Ok(None)


async def _receive_order(
    db: AsyncSession,
    context: AccountContext,
    order_id: UUID,
    expected_version: int,
    payload: ReceiveInventoryRestockOrderPayload,
    operation_id: UUID | None,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    order = await dao_inventory_restock_orders.by_id(
        db, context.account.id, order_id, for_update=True
    )
    if order is Empty:
        return Err(AccountObjectNotFound())
    if order.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", order.version))
    if order.status not in ("draft", "sent"):
        return Err(AccountRuleError("INVALID_STATE_TRANSITION", order.version))

    order_lines = await dao_inventory_restock_order_items.list_for_order(
        db, context.account.id, order.id
    )
    lines_by_item = {line.item_id: line for line in order_lines}
    if any(entry.item_id not in lines_by_item for entry in payload.lines):
        return Err(AccountRuleError("VALIDATION_ERROR", order.version))

    item_ids = sorted(lines_by_item)
    locked_items = await dao_inventory_items.by_ids_for_update(
        db, context.account.id, item_ids
    )
    items_by_id = {item.id: item for item in locked_items}
    if len(items_by_id) != len(item_ids):
        return Err(AccountObjectNotFound())

    validation_error = _validate_receive_entries(
        payload.lines, items_by_id, order.version
    )
    if validation_error is not None:
        return Err(validation_error)

    now = datetime_now()
    today_local = account_local_date(context, now)
    changes: list[AccountChange] = []
    for entry in payload.lines:
        line_res = await _apply_received_line(
            db,
            context,
            order.id,
            lines_by_item[entry.item_id],
            entry,
            items_by_id[entry.item_id],
            today_local,
            now,
            operation_id,
            changes,
        )
        if isinstance(line_res, Err):
            return line_res

    order_updates: dict[str, object] = {"status": "received", "received_at": now}
    if payload.notes is not None:
        order_updates["notes"] = payload.notes
    updated_order = await dao_inventory_restock_orders.apply_update(
        db, order, order_updates, now
    )
    refreshed_lines = await dao_inventory_restock_order_items.list_for_order(
        db, context.account.id, order.id
    )
    order_state = restock_order_projection(updated_order, refreshed_lines)
    changes.insert(
        0,
        inventory_change(
            "inventory_restock_order",
            updated_order.id,
            order_state,
            updated_order.version,
            context.account.id,
        ),
    )
    return Ok(AccountEffect(order_state, updated_order.version, changes, False))


async def apply_restock_order_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())

    if action == "CreateInventoryRestockOrder":
        if not isinstance(payload, CreateInventoryRestockOrderPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _create_restock_order(
            db, context, entity_key, expected_version, payload
        )

    if action == "UpdateInventoryRestockOrder":
        if not isinstance(payload, UpdateInventoryRestockOrderPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _update_restock_order(
            db, context, entity_key, expected_version, payload
        )

    if action == "MarkInventoryRestockOrderSent":
        if not isinstance(payload, MarkInventoryRestockOrderSentPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _transition_order_status(
            db, context, entity_key, expected_version, "sent"
        )

    if action == "CancelInventoryRestockOrder":
        if not isinstance(payload, CancelInventoryRestockOrderPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _transition_order_status(
            db, context, entity_key, expected_version, "cancelled", payload.reason
        )

    if action == "ReceiveInventoryRestockOrder":
        if not isinstance(payload, ReceiveInventoryRestockOrderPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _receive_order(
            db, context, entity_key, expected_version, payload, operation_id
        )

    return Err(AccountRuleError("VALIDATION_ERROR"))
