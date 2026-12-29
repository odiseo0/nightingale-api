from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.inventory.application.common import (
    account_local_date,
    batch_projection,
    has_inventory_permission,
    inventory_change,
    item_projection,
)
from src.api.inventory.application.movement_cases import record_kardex_entry
from src.api.inventory.domain.movements import (
    SubmitInventoryCycleCountPayload,
    SubmitInventoryCycleCountResult,
    UpdateInventoryInstrumentStatusPayload,
    compute_cycle_count_delta,
)
from src.api.inventory.repository.dao import dao_inventory_batches, dao_inventory_items
from src.core import Err, Ok, Result
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.inventory.repository.models import InventoryBatch


async def apply_cycle_count_operation(
    db: AsyncSession,
    context: AccountContext,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    """Reconcile counted quantities in one atomic transaction, logging only diffs."""
    if not has_inventory_permission(context, "inventory_use"):
        return Err(AccessDenied())
    if not isinstance(payload, SubmitInventoryCycleCountPayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    item_ids = sorted({entry.item_id for entry in payload.entries})
    locked_rows = await dao_inventory_items.by_ids_for_update(
        db, context.account.id, item_ids
    )
    by_id = {row.id: row for row in locked_rows}
    if len(by_id) != len(item_ids):
        return Err(AccountObjectNotFound())

    for row in locked_rows:
        if row.status != "active":
            return Err(AccountRuleError("ITEM_INACTIVE", row.version))

    # Pre-validate expirable batch invariants before applying any mutation.
    expirable_item_ids = sorted(
        {
            entry.item_id
            for entry in payload.entries
            if (row := by_id[entry.item_id]).item_kind == "expirable_consumable"
            and compute_cycle_count_delta(row.current_qty, entry.counted_qty) < 0
        }
    )
    locked_batches_by_item: dict[UUID, list[InventoryBatch]]
    if expirable_item_ids and hasattr(dao_inventory_batches, "list_for_items"):
        locked_batches_by_item = await dao_inventory_batches.list_for_items(
            db, context.account.id, expirable_item_ids, for_update=True
        )
    else:
        locked_batches_by_item = {
            item_id: await dao_inventory_batches.list_for_item(
                db, context.account.id, item_id, for_update=True
            )
            for item_id in expirable_item_ids
        }
    for entry in payload.entries:
        row = by_id[entry.item_id]
        delta = compute_cycle_count_delta(row.current_qty, entry.counted_qty)
        if delta == 0 or row.item_kind != "expirable_consumable":
            continue
        if delta > 0:
            return Err(AccountRuleError("BATCH_REQUIRED_FOR_EXPIRABLE", row.version))
        batches = locked_batches_by_item.get(row.id, [])
        if sum(b.qty_remaining for b in batches if b.qty_remaining > 0) < abs(delta):
            return Err(AccountRuleError("INSUFFICIENT_STOCK", row.version))

    now = datetime_now()
    today_local = account_local_date(context, now)
    changes: list[AccountChange] = []
    adjusted = 0
    unchanged = 0
    reason = payload.reason or "Conteo rápido"

    for entry in payload.entries:
        row = by_id[entry.item_id]
        delta = compute_cycle_count_delta(row.current_qty, entry.counted_qty)
        if delta == 0:
            unchanged += 1
            continue

        before = row.current_qty
        if row.item_kind == "expirable_consumable":
            # delta < 0 is guaranteed here; deduct across batches (active FEFO first, then quarantined)
            batches = locked_batches_by_item[row.id]
            ordered = sorted(
                (b for b in batches if b.qty_remaining > 0),
                key=lambda b: (
                    0 if b.status == "active" else 1,
                    b.expires_at,
                    str(b.id),
                ),
            )
            rem = abs(delta)
            qty_cursor = before
            for batch in ordered:
                if rem == 0:
                    break
                take = min(batch.qty_remaining, rem)
                next_qty = batch.qty_remaining - take
                next_status = "depleted" if next_qty == 0 else batch.status
                updated_batch = await dao_inventory_batches.set_state(
                    db, batch, next_qty, next_status, now
                )
                batch_state = batch_projection(updated_batch, today_local)
                changes.append(
                    inventory_change(
                        "inventory_batch",
                        updated_batch.id,
                        batch_state,
                        updated_batch.version,
                        context.account.id,
                    )
                )
                _, mov_change = await record_kardex_entry(
                    db,
                    account_id=context.account.id,
                    item_id=row.id,
                    movement_kind="cycle_count_adjustment",
                    qty_delta=-take,
                    qty_before=qty_cursor,
                    qty_after=qty_cursor - take,
                    actor_user_id=context.actor.user_id,
                    now=now,
                    batch_id=updated_batch.id,
                    reason=reason,
                    operation_id=operation_id,
                )
                changes.append(mov_change)
                qty_cursor -= take
                rem -= take

            updated = await dao_inventory_items.apply_update(
                db, row, {"current_qty": entry.counted_qty}, now
            )
            item_state = item_projection(updated, batches, today_local)
            changes.append(
                inventory_change(
                    "inventory_item",
                    updated.id,
                    item_state,
                    updated.version,
                    context.account.id,
                )
            )
        else:
            updated = await dao_inventory_items.apply_update(
                db, row, {"current_qty": entry.counted_qty}, now
            )
            item_state = item_projection(updated)
            changes.append(
                inventory_change(
                    "inventory_item",
                    updated.id,
                    item_state,
                    updated.version,
                    context.account.id,
                )
            )
            _, mov_change = await record_kardex_entry(
                db,
                account_id=context.account.id,
                item_id=updated.id,
                movement_kind="cycle_count_adjustment",
                qty_delta=delta,
                qty_before=before,
                qty_after=entry.counted_qty,
                actor_user_id=context.actor.user_id,
                now=now,
                reason=reason,
                operation_id=operation_id,
            )
            changes.append(mov_change)
        adjusted += 1

    if adjusted == 0:
        return Err(AccountRuleError("NO_CHANGES"))

    result = SubmitInventoryCycleCountResult(
        adjusted_items=adjusted, unchanged_items=unchanged
    )
    return Ok(AccountEffect(result, 1, changes, False))


async def apply_instrument_status_operation(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())
    if not isinstance(payload, UpdateInventoryInstrumentStatusPayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    row = await dao_inventory_items.by_id(
        db, context.account.id, entity_key, for_update=True
    )
    if row is Empty:
        return Err(AccountObjectNotFound())
    if row.item_kind != "reusable_instrument":
        return Err(AccountRuleError("ITEM_KIND_MISMATCH", row.version))
    if row.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", row.version))

    changes_map: dict[str, object] = {"instrument_status": payload.instrument_status}
    if "maintenance_notes" in payload.model_fields_set:
        changes_map["maintenance_notes"] = payload.maintenance_notes
    if "next_maintenance_date" in payload.model_fields_set:
        changes_map["next_maintenance_date"] = payload.next_maintenance_date

    if all(getattr(row, k) == v for k, v in changes_map.items()):
        return Err(AccountRuleError("NO_CHANGES", row.version))

    now = datetime_now()
    updated = await dao_inventory_items.apply_update(db, row, changes_map, now)
    state = item_projection(updated)
    _, mov_change = await record_kardex_entry(
        db,
        account_id=context.account.id,
        item_id=updated.id,
        movement_kind="instrument_status_change",
        qty_delta=0,
        qty_before=updated.current_qty,
        qty_after=updated.current_qty,
        actor_user_id=context.actor.user_id,
        now=now,
        reason=payload.reason or f"Estado: {payload.instrument_status}",
        operation_id=operation_id,
    )
    return Ok(
        AccountEffect(
            state,
            updated.version,
            [
                inventory_change(
                    "inventory_item",
                    updated.id,
                    state,
                    updated.version,
                    context.account.id,
                ),
                mov_change,
            ],
            False,
        )
    )
