from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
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
    batch_projection,
    has_inventory_permission,
    inventory_change,
    inventory_scope,
    item_projection,
    movement_projection,
)
from src.api.inventory.domain.movements import (
    FefoBatchSlice,
    InventoryMovementQuery,
    InventoryMovementResponse,
    MovementKind,
    RecordInventoryRestockInPayload,
    RecordInventoryUsagePayload,
    RecordInventoryWastePayload,
    SetInventoryBatchQuarantinePayload,
    plan_fefo_deduction,
)
from src.api.inventory.repository.dao import (
    dao_inventory_batches,
    dao_inventory_items,
    dao_inventory_movements,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PaginatedResponse
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.inventory.repository.models import InventoryBatch, InventoryItem


async def record_kardex_entry(
    db: AsyncSession,
    *,
    account_id: UUID,
    item_id: UUID,
    movement_kind: MovementKind,
    qty_delta: int,
    qty_before: int,
    qty_after: int,
    actor_user_id: UUID,
    now: datetime,
    batch_id: UUID | None = None,
    restock_order_id: UUID | None = None,
    unit_cost: Decimal | None = None,
    cost_currency: str | None = None,
    reason: str | None = None,
    operation_id: UUID | None = None,
) -> tuple[InventoryMovementResponse, AccountChange]:
    row = await dao_inventory_movements.append_entry(
        db,
        {
            "id": uuid7(),
            "account_id": account_id,
            "item_id": item_id,
            "batch_id": batch_id,
            "restock_order_id": restock_order_id,
            "movement_kind": movement_kind,
            "qty_delta": qty_delta,
            "qty_before": qty_before,
            "qty_after": qty_after,
            "unit_cost": unit_cost,
            "cost_currency": cost_currency,
            "reason": reason,
            "actor_user_id": actor_user_id,
            "operation_id": operation_id,
            "occurred_at": now,
            "date_added": now,
        },
    )
    state = movement_projection(row)
    return state, inventory_change("inventory_movement", row.id, state, 1, account_id)


async def list_item_movements(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    item_id: UUID,
    query: InventoryMovementQuery,
) -> Result[
    PaginatedResponse[InventoryMovementResponse],
    InvalidCredential | AccountNotFound | AccessDenied | AccountObjectNotFound,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope

        item = await dao_inventory_items.by_id(db, account_id, item_id)
        if item is Empty:
            return Err(AccountObjectNotFound())

        rows, total = await dao_inventory_movements.page_for_item(
            db, account_id, item_id, query.page, query.shows, query.movement_kind
        )
        return Ok(
            PaginatedResponse[InventoryMovementResponse](
                items=[movement_projection(row) for row in rows],
                total=total,
            )
        )


async def _deduct_batches(
    db: AsyncSession,
    item: InventoryItem,
    qty: int,
    batch_id: UUID | None,
    today_local: date,
    now: datetime,
    *,
    allow_expired_or_quarantined: bool,
    movement_kind: MovementKind,
) -> Result[list[tuple[InventoryBatch, int]], AccountRuleError | AccountObjectNotFound]:
    batches = await dao_inventory_batches.list_for_item(
        db, item.account_id, item.id, for_update=True
    )
    if batch_id is not None:
        target = next((b for b in batches if b.id == batch_id), None)
        if target is None:
            return Err(AccountObjectNotFound())
        if not allow_expired_or_quarantined:
            if target.status != "active":
                return Err(AccountRuleError("BATCH_UNAVAILABLE"))
            if target.expires_at < today_local:
                return Err(AccountRuleError("BATCH_EXPIRED"))
        if target.qty_remaining < qty:
            return Err(AccountRuleError("INSUFFICIENT_STOCK"))
        allocations = [(target.id, qty)]
    elif allow_expired_or_quarantined:
        if movement_kind == "waste_expired":
            eligible = [
                b for b in batches if b.qty_remaining > 0 and b.expires_at < today_local
            ]
        else:
            eligible = sorted(
                (b for b in batches if b.qty_remaining > 0),
                key=lambda b: (
                    0 if b.status == "quarantined" else 1,
                    b.expires_at,
                    str(b.id),
                ),
            )
        if sum(b.qty_remaining for b in eligible) < qty:
            return Err(AccountRuleError("INSUFFICIENT_STOCK"))
        allocations = []
        rem = qty
        for batch in eligible:
            if rem == 0:
                break
            take = min(batch.qty_remaining, rem)
            allocations.append((batch.id, take))
            rem -= take
    else:
        slices = [
            FefoBatchSlice(b.id, b.expires_at, b.qty_remaining, b.status)
            for b in batches
        ]
        planned = plan_fefo_deduction(slices, qty, today_local)
        if planned is None:
            return Err(AccountRuleError("INSUFFICIENT_STOCK"))
        allocations = planned

    by_id = {b.id: b for b in batches}
    updated: list[tuple[InventoryBatch, int]] = []
    for bid, take in allocations:
        batch = by_id[bid]
        next_qty = batch.qty_remaining - take
        next_status = "depleted" if next_qty == 0 else batch.status
        updated_batch = await dao_inventory_batches.set_state(
            db, batch, next_qty, next_status, now
        )
        updated.append((updated_batch, take))
    return Ok(updated)


async def _apply_deduction(
    db: AsyncSession,
    context: AccountContext,
    item_id: UUID,
    qty: int,
    movement_kind: MovementKind,
    batch_id: UUID | None,
    reason: str | None,
    operation_id: UUID | None,
    *,
    allow_expired_or_quarantined: bool,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    item = await dao_inventory_items.by_id(
        db, context.account.id, item_id, for_update=True
    )
    if item is Empty:
        return Err(AccountObjectNotFound())
    if item.status != "active":
        return Err(AccountRuleError("ITEM_INACTIVE", item.version))
    if item.item_kind == "reusable_instrument":
        return Err(AccountRuleError("ITEM_KIND_MISMATCH", item.version))
    if item.current_qty < qty:
        return Err(AccountRuleError("INSUFFICIENT_STOCK", item.version))

    now = datetime_now()
    today_local = account_local_date(context, now)
    changes: list[AccountChange] = []
    qty_cursor = item.current_qty

    if item.item_kind == "expirable_consumable":
        batch_result = await _deduct_batches(
            db,
            item,
            qty,
            batch_id,
            today_local,
            now,
            allow_expired_or_quarantined=allow_expired_or_quarantined,
            movement_kind=movement_kind,
        )
        if isinstance(batch_result, Err):
            return batch_result
        for batch, take in batch_result.value:
            batch_state = batch_projection(batch, today_local)
            changes.append(
                inventory_change(
                    "inventory_batch",
                    batch.id,
                    batch_state,
                    batch.version,
                    context.account.id,
                )
            )
            _, mov_change = await record_kardex_entry(
                db,
                account_id=context.account.id,
                item_id=item.id,
                movement_kind=movement_kind,
                qty_delta=-take,
                qty_before=qty_cursor,
                qty_after=qty_cursor - take,
                actor_user_id=context.actor.user_id,
                now=now,
                batch_id=batch.id,
                reason=reason,
                operation_id=operation_id,
            )
            changes.append(mov_change)
            qty_cursor -= take
    else:
        if batch_id is not None:
            return Err(AccountRuleError("ITEM_KIND_MISMATCH", item.version))
        _, mov_change = await record_kardex_entry(
            db,
            account_id=context.account.id,
            item_id=item.id,
            movement_kind=movement_kind,
            qty_delta=-qty,
            qty_before=qty_cursor,
            qty_after=qty_cursor - qty,
            actor_user_id=context.actor.user_id,
            now=now,
            reason=reason,
            operation_id=operation_id,
        )
        changes.append(mov_change)
        qty_cursor -= qty

    updated_item = await dao_inventory_items.apply_update(
        db, item, {"current_qty": qty_cursor}, now
    )
    batches_after = (
        await dao_inventory_batches.list_for_item(db, context.account.id, item.id)
        if item.item_kind == "expirable_consumable"
        else None
    )
    item_state = item_projection(updated_item, batches_after, today_local)
    changes.insert(
        0,
        inventory_change(
            "inventory_item",
            updated_item.id,
            item_state,
            updated_item.version,
            context.account.id,
        ),
    )
    return Ok(AccountEffect(item_state, updated_item.version, changes, False))


async def apply_usage_operation(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_use"):
        return Err(AccessDenied())
    if not isinstance(payload, RecordInventoryUsagePayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    return await _apply_deduction(
        db,
        context,
        entity_key,
        payload.qty,
        "usage_out",
        payload.batch_id,
        payload.reason,
        operation_id,
        allow_expired_or_quarantined=False,
    )


async def apply_waste_operation(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())
    if not isinstance(payload, RecordInventoryWastePayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    return await _apply_deduction(
        db,
        context,
        entity_key,
        payload.qty,
        payload.kind,
        payload.batch_id,
        payload.reason,
        operation_id,
        allow_expired_or_quarantined=True,
    )


async def upsert_expirable_batch(
    db: AsyncSession,
    *,
    account_id: UUID,
    item_id: UUID,
    batch_code: str,
    expires_at: date,
    qty_added: int,
    today_local: date,
    now: datetime,
) -> Result[tuple[InventoryBatch, AccountChange], AccountRuleError]:
    batch = await dao_inventory_batches.by_code_and_expiry(
        db, account_id, item_id, batch_code, expires_at, for_update=True
    )
    if batch is Empty:
        batch = await dao_inventory_batches.create(
            db,
            commit=False,
            obj_in={
                "id": uuid7(),
                "account_id": account_id,
                "item_id": item_id,
                "batch_code": batch_code,
                "expires_at": expires_at,
                "qty_remaining": qty_added,
                "status": "active",
                "quarantine_reason": None,
                "date_added": now,
                "date_updated": now,
            },
        )
    else:
        if batch.status == "quarantined":
            return Err(AccountRuleError("BATCH_UNAVAILABLE", batch.version))
        batch = await dao_inventory_batches.set_state(
            db, batch, batch.qty_remaining + qty_added, "active", now
        )
    state = batch_projection(batch, today_local)
    return Ok(
        (
            batch,
            inventory_change(
                "inventory_batch", batch.id, state, batch.version, account_id
            ),
        )
    )


async def apply_restock_in_operation(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())
    if not isinstance(payload, RecordInventoryRestockInPayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    item = await dao_inventory_items.by_id(
        db, context.account.id, entity_key, for_update=True
    )
    if item is Empty:
        return Err(AccountObjectNotFound())
    if item.status != "active":
        return Err(AccountRuleError("ITEM_INACTIVE", item.version))

    now = datetime_now()
    today_local = account_local_date(context, now)
    changes: list[AccountChange] = []
    batch_id: UUID | None = None

    if item.item_kind == "expirable_consumable":
        if payload.batch_code is None or payload.expires_at is None:
            return Err(AccountRuleError("VALIDATION_ERROR"))
        batch_res = await upsert_expirable_batch(
            db,
            account_id=context.account.id,
            item_id=item.id,
            batch_code=payload.batch_code,
            expires_at=payload.expires_at,
            qty_added=payload.qty,
            today_local=today_local,
            now=now,
        )
        if isinstance(batch_res, Err):
            return batch_res
        batch, batch_change = batch_res.value
        batch_id = batch.id
        changes.append(batch_change)
    elif payload.batch_code is not None:
        return Err(AccountRuleError("ITEM_KIND_MISMATCH", item.version))

    qty_before = item.current_qty
    item_updates: dict[str, object] = {"current_qty": qty_before + payload.qty}
    if payload.unit_cost is not None:
        item_updates["last_unit_cost"] = payload.unit_cost
        item_updates["cost_currency"] = payload.cost_currency

    updated_item = await dao_inventory_items.apply_update(db, item, item_updates, now)
    _, mov_change = await record_kardex_entry(
        db,
        account_id=context.account.id,
        item_id=item.id,
        movement_kind="purchase_in",
        qty_delta=payload.qty,
        qty_before=qty_before,
        qty_after=updated_item.current_qty,
        actor_user_id=context.actor.user_id,
        now=now,
        batch_id=batch_id,
        unit_cost=payload.unit_cost,
        cost_currency=payload.cost_currency,
        reason=payload.reason,
        operation_id=operation_id,
    )
    changes.append(mov_change)
    batches_after = (
        await dao_inventory_batches.list_for_item(db, context.account.id, item.id)
        if item.item_kind == "expirable_consumable"
        else None
    )
    item_state = item_projection(updated_item, batches_after, today_local)
    changes.insert(
        0,
        inventory_change(
            "inventory_item",
            updated_item.id,
            item_state,
            updated_item.version,
            context.account.id,
        ),
    )
    return Ok(AccountEffect(item_state, updated_item.version, changes, False))


async def apply_batch_quarantine_operation(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())
    if not isinstance(payload, SetInventoryBatchQuarantinePayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    batch = await dao_inventory_batches.by_id(
        db, context.account.id, entity_key, for_update=True
    )
    if batch is Empty:
        return Err(AccountObjectNotFound())
    if batch.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", batch.version))

    target_status = (
        "quarantined"
        if payload.quarantined
        else ("active" if batch.qty_remaining > 0 else "depleted")
    )
    next_reason = payload.reason if payload.quarantined else None
    if batch.status == target_status and (
        not payload.quarantined
        or getattr(batch, "quarantine_reason", None) == next_reason
    ):
        return Err(AccountRuleError("NO_CHANGES", batch.version))

    now = datetime_now()
    today_local = account_local_date(context, now)
    updated = await dao_inventory_batches.set_state(
        db,
        batch,
        batch.qty_remaining,
        target_status,
        now,
        quarantine_reason=next_reason,
        update_quarantine_reason=True,
    )
    state = batch_projection(updated, today_local)
    return Ok(
        AccountEffect(
            state,
            updated.version,
            [
                inventory_change(
                    "inventory_batch",
                    updated.id,
                    state,
                    updated.version,
                    context.account.id,
                )
            ],
            False,
        )
    )
