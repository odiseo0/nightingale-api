from __future__ import annotations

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
    location_projection,
    supplier_projection,
)
from src.api.inventory.application.movement_cases import record_kardex_entry
from src.api.inventory.domain.items import (
    CreateInventoryItemPayload,
    CreateInventoryLocationPayload,
    CreateInventorySupplierPayload,
    InventoryItemQuery,
    InventoryItemResponse,
    InventoryLocationQuery,
    InventoryLocationResponse,
    InventoryStatusPayload,
    InventorySupplierQuery,
    InventorySupplierResponse,
    UpdateInventoryItemPayload,
    UpdateInventoryLocationPayload,
    UpdateInventorySupplierPayload,
)
from src.api.inventory.domain.templates import (
    STARTER_TEMPLATES,
    ApplyInventoryTemplatePayload,
    ApplyInventoryTemplateResult,
    InventoryTemplateItem,
    InventoryTemplateQuery,
    templates_for_profiles,
)
from src.api.inventory.repository.dao import (
    dao_inventory_batches,
    dao_inventory_items,
    dao_inventory_locations,
    dao_inventory_suppliers,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PaginatedResponse
from src.core.utils.utils import Empty, datetime_now

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def list_locations(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: InventoryLocationQuery,
) -> Result[
    PaginatedResponse[InventoryLocationResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        rows, total = await dao_inventory_locations.page_list(
            db, account_id, query.page, query.shows, query.q, query.status
        )
        return Ok(
            PaginatedResponse[InventoryLocationResponse](
                items=[location_projection(row) for row in rows],
                total=total,
            )
        )


async def list_suppliers(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: InventorySupplierQuery,
) -> Result[
    PaginatedResponse[InventorySupplierResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        rows, total = await dao_inventory_suppliers.page_list(
            db, account_id, query.page, query.shows, query.q, query.status
        )
        return Ok(
            PaginatedResponse[InventorySupplierResponse](
                items=[supplier_projection(row) for row in rows],
                total=total,
            )
        )


async def list_items(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: InventoryItemQuery,
) -> Result[
    PaginatedResponse[InventoryItemResponse],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        rows, total = await dao_inventory_items.page_list(
            db,
            account_id,
            query.page,
            query.shows,
            q=query.q,
            category=query.category,
            item_kind=query.item_kind,
            location_id=query.location_id,
            supplier_id=query.supplier_id,
            stock_status=query.stock_status,
            status=query.status,
        )
        return Ok(
            PaginatedResponse[InventoryItemResponse](
                items=[item_projection(row) for row in rows],
                total=total,
            )
        )


async def get_item(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    item_id: UUID,
) -> Result[
    InventoryItemResponse,
    InvalidCredential | AccountNotFound | AccessDenied | AccountObjectNotFound,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        row = await dao_inventory_items.by_id(db, account_id, item_id)
        if row is Empty:
            return Err(AccountObjectNotFound())
        batches = (
            await dao_inventory_batches.list_for_item(db, account_id, item_id)
            if row.item_kind == "expirable_consumable"
            else None
        )
        today_local = account_local_date(scope.value, datetime_now())
        return Ok(item_projection(row, batches, today_local))


async def list_templates(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: InventoryTemplateQuery,
) -> Result[
    PaginatedResponse[InventoryTemplateItem],
    InvalidCredential | AccountNotFound | AccessDenied,
]:
    async with transaction(db):
        scope = await inventory_scope(db, credential, account_id, "inventory_read")
        if isinstance(scope, Err):
            return scope
        items = (
            templates_for_profiles([query.profile])
            if query.profile is not None
            else list(STARTER_TEMPLATES)
        )
        return Ok(
            PaginatedResponse[InventoryTemplateItem](items=items, total=len(items))
        )


async def apply_location_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())

    now = datetime_now()
    if action == "CreateInventoryLocation":
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        if not isinstance(payload, CreateInventoryLocationPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        existing = await dao_inventory_locations.by_id(
            db, context.account.id, entity_key, for_update=True
        )
        if existing is not Empty:
            return Err(AccountRuleError("ALREADY_EXISTS", existing.version))
        if await dao_inventory_locations.name_exists(
            db, context.account.id, payload.name
        ):
            return Err(AccountRuleError("DUPLICATE_NAME"))
        row = await dao_inventory_locations.create(
            db,
            commit=False,
            obj_in={
                "id": entity_key,
                "account_id": context.account.id,
                "name": payload.name,
                "description": payload.description,
                "status": "active",
                "date_added": now,
                "date_updated": now,
            },
        )
    else:
        row = await dao_inventory_locations.by_id(
            db, context.account.id, entity_key, for_update=True
        )
        if row is Empty:
            return Err(AccountObjectNotFound())
        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if action == "UpdateInventoryLocation":
            if not isinstance(payload, UpdateInventoryLocationPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            if "name" in changes and await dao_inventory_locations.name_exists(
                db, context.account.id, str(changes["name"]), exclude_id=row.id
            ):
                return Err(AccountRuleError("DUPLICATE_NAME", row.version))
        elif action == "SetInventoryLocationStatus":
            if not isinstance(payload, InventoryStatusPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = {"status": payload.status}
        else:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if all(getattr(row, field) == val for field, val in changes.items()):
            return Err(AccountRuleError("NO_CHANGES", row.version))
        row = await dao_inventory_locations.apply_update(db, row, changes, now)

    state = location_projection(row)
    return Ok(
        AccountEffect(
            state,
            row.version,
            [
                inventory_change(
                    "inventory_location", row.id, state, row.version, context.account.id
                )
            ],
            False,
        )
    )


async def apply_supplier_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())

    now = datetime_now()
    if action == "CreateInventorySupplier":
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        if not isinstance(payload, CreateInventorySupplierPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        existing = await dao_inventory_suppliers.by_id(
            db, context.account.id, entity_key, for_update=True
        )
        if existing is not Empty:
            return Err(AccountRuleError("ALREADY_EXISTS", existing.version))
        if await dao_inventory_suppliers.name_exists(
            db, context.account.id, payload.name
        ):
            return Err(AccountRuleError("DUPLICATE_NAME"))
        row = await dao_inventory_suppliers.create(
            db,
            commit=False,
            obj_in={
                "id": entity_key,
                "account_id": context.account.id,
                **payload.model_dump(),
                "status": "active",
                "date_added": now,
                "date_updated": now,
            },
        )
    else:
        row = await dao_inventory_suppliers.by_id(
            db, context.account.id, entity_key, for_update=True
        )
        if row is Empty:
            return Err(AccountObjectNotFound())
        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if action == "UpdateInventorySupplier":
            if not isinstance(payload, UpdateInventorySupplierPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            if "name" in changes and await dao_inventory_suppliers.name_exists(
                db, context.account.id, str(changes["name"]), exclude_id=row.id
            ):
                return Err(AccountRuleError("DUPLICATE_NAME", row.version))
        elif action == "SetInventorySupplierStatus":
            if not isinstance(payload, InventoryStatusPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = {"status": payload.status}
        else:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if all(getattr(row, field) == val for field, val in changes.items()):
            return Err(AccountRuleError("NO_CHANGES", row.version))
        row = await dao_inventory_suppliers.apply_update(db, row, changes, now)

    state = supplier_projection(row)
    return Ok(
        AccountEffect(
            state,
            row.version,
            [
                inventory_change(
                    "inventory_supplier", row.id, state, row.version, context.account.id
                )
            ],
            False,
        )
    )


async def _validate_item_links(
    db: AsyncSession,
    account_id: UUID,
    location_id: UUID | None,
    supplier_id: UUID | None,
    *,
    require_active_location: bool = True,
    require_active_supplier: bool = True,
) -> Result[None, AccountObjectNotFound | AccountRuleError]:
    if location_id is not None:
        loc = await dao_inventory_locations.by_id(db, account_id, location_id)
        if loc is Empty:
            return Err(AccountObjectNotFound())
        if require_active_location and loc.status != "active":
            return Err(AccountRuleError("ENTITY_INACTIVE"))
    if supplier_id is not None:
        sup = await dao_inventory_suppliers.by_id(db, account_id, supplier_id)
        if sup is Empty:
            return Err(AccountObjectNotFound())
        if require_active_supplier and sup.status != "active":
            return Err(AccountRuleError("ENTITY_INACTIVE"))
    return Ok(None)


async def _create_item(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    expected_version: int,
    payload: CreateInventoryItemPayload,
    operation_id: UUID | None,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    if expected_version != 0:
        return Err(AccountRuleError("VERSION_CONFLICT"))
    if payload.item_kind == "expirable_consumable" and payload.initial_qty > 0:
        return Err(AccountRuleError("VALIDATION_ERROR"))
    existing = await dao_inventory_items.by_id(
        db, context.account.id, entity_key, for_update=True
    )
    if existing is not Empty:
        return Err(AccountRuleError("ALREADY_EXISTS", existing.version))

    links = await _validate_item_links(
        db, context.account.id, payload.location_id, payload.preferred_supplier_id
    )
    if isinstance(links, Err):
        return links

    now = datetime_now()
    data = payload.model_dump(exclude={"initial_qty"})
    row = await dao_inventory_items.create(
        db,
        commit=False,
        obj_in={
            "id": entity_key,
            "account_id": context.account.id,
            **data,
            "current_qty": payload.initial_qty,
            "status": "active",
            "date_added": now,
            "date_updated": now,
        },
    )
    state = item_projection(row)
    changes = [
        inventory_change(
            "inventory_item", row.id, state, row.version, context.account.id
        )
    ]
    if payload.initial_qty > 0:
        _, mov_change = await record_kardex_entry(
            db,
            account_id=context.account.id,
            item_id=row.id,
            movement_kind="purchase_in",
            qty_delta=payload.initial_qty,
            qty_before=0,
            qty_after=payload.initial_qty,
            actor_user_id=context.actor.user_id,
            now=now,
            unit_cost=payload.last_unit_cost,
            cost_currency=payload.cost_currency,
            reason="Inventario inicial",
            operation_id=operation_id,
        )
        changes.append(mov_change)
    return Ok(AccountEffect(state, row.version, changes, False))


async def _update_item(
    db: AsyncSession,
    context: AccountContext,
    entity_key: UUID,
    expected_version: int,
    payload: UpdateInventoryItemPayload,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    row = await dao_inventory_items.by_id(
        db, context.account.id, entity_key, for_update=True
    )
    if row is Empty:
        return Err(AccountObjectNotFound())
    if row.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", row.version))

    changes = payload.model_dump(exclude_unset=True)
    if row.item_kind != "reusable_instrument" and (
        "maintenance_notes" in changes or "next_maintenance_date" in changes
    ):
        return Err(AccountRuleError("ITEM_KIND_MISMATCH", row.version))

    next_min = payload.min_stock if payload.min_stock is not None else row.min_stock
    next_par = payload.par_level if payload.par_level is not None else row.par_level
    if next_par < next_min:
        return Err(AccountRuleError("VALIDATION_ERROR", row.version))

    loc_changed = "location_id" in changes and payload.location_id != row.location_id
    sup_changed = (
        "preferred_supplier_id" in changes
        and payload.preferred_supplier_id != row.preferred_supplier_id
    )
    links = await _validate_item_links(
        db,
        context.account.id,
        payload.location_id if "location_id" in changes else None,
        payload.preferred_supplier_id if "preferred_supplier_id" in changes else None,
        require_active_location=loc_changed,
        require_active_supplier=sup_changed,
    )
    if isinstance(links, Err):
        return links

    if all(getattr(row, field) == val for field, val in changes.items()):
        return Err(AccountRuleError("NO_CHANGES", row.version))

    now = datetime_now()
    updated = await dao_inventory_items.apply_update(db, row, changes, now)
    batches = (
        await dao_inventory_batches.list_for_item(db, context.account.id, updated.id)
        if updated.item_kind == "expirable_consumable"
        else None
    )
    today_local = account_local_date(context, now)
    state = item_projection(updated, batches, today_local)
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
                )
            ],
            False,
        )
    )


async def apply_item_operation(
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

    if action == "CreateInventoryItem":
        if not isinstance(payload, CreateInventoryItemPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _create_item(
            db, context, entity_key, expected_version, payload, operation_id
        )

    if action == "UpdateInventoryItem":
        if not isinstance(payload, UpdateInventoryItemPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        return await _update_item(db, context, entity_key, expected_version, payload)

    if action == "SetInventoryItemStatus":
        if not isinstance(payload, InventoryStatusPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        row = await dao_inventory_items.by_id(
            db, context.account.id, entity_key, for_update=True
        )
        if row is Empty:
            return Err(AccountObjectNotFound())
        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if row.status == payload.status:
            return Err(AccountRuleError("NO_CHANGES", row.version))
        now = datetime_now()
        updated = await dao_inventory_items.apply_update(
            db, row, {"status": payload.status}, now
        )
        batches = (
            await dao_inventory_batches.list_for_item(
                db, context.account.id, updated.id
            )
            if updated.item_kind == "expirable_consumable"
            else None
        )
        today_local = account_local_date(context, now)
        state = item_projection(updated, batches, today_local)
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
                    )
                ],
                False,
            )
        )

    return Err(AccountRuleError("VALIDATION_ERROR"))


async def _ensure_template_location(
    db: AsyncSession,
    account_id: UUID,
    location_name: str,
    locations_by_key: dict[str, UUID],
    now,
    changes: list[AccountChange],
) -> tuple[UUID, int]:
    loc_key = location_name.strip().lower()
    cached = locations_by_key.get(loc_key)
    if cached is not None:
        return cached, 0

    existing = await dao_inventory_locations.by_name_ci(db, account_id, location_name)
    if existing is not Empty:
        if existing.status != "active":
            existing = await dao_inventory_locations.apply_update(
                db, existing, {"status": "active"}, now
            )
            changes.append(
                inventory_change(
                    "inventory_location",
                    existing.id,
                    location_projection(existing),
                    existing.version,
                    account_id,
                )
            )
        locations_by_key[loc_key] = existing.id
        return existing.id, 0

    new_loc = await dao_inventory_locations.create(
        db,
        commit=False,
        obj_in={
            "id": uuid7(),
            "account_id": account_id,
            "name": location_name,
            "description": None,
            "status": "active",
            "date_added": now,
            "date_updated": now,
        },
    )
    locations_by_key[loc_key] = new_loc.id
    changes.append(
        inventory_change(
            "inventory_location",
            new_loc.id,
            location_projection(new_loc),
            new_loc.version,
            account_id,
        )
    )
    return new_loc.id, 1


async def apply_template_operation(
    db: AsyncSession,
    context: AccountContext,
    payload: BaseModel | None,
    operation_id: UUID | None = None,
) -> Result[AccountEffect, AccessDenied | AccountRuleError]:
    if not has_inventory_permission(context, "inventory_manage"):
        return Err(AccessDenied())
    if not isinstance(payload, ApplyInventoryTemplatePayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    templates = templates_for_profiles(payload.profiles)
    existing_codes = await dao_inventory_items.existing_template_codes(
        db, context.account.id
    )
    now = datetime_now()
    changes: list[AccountChange] = []
    locations_by_key: dict[str, UUID] = {}
    created_locations = 0
    created_items = 0
    skipped = 0

    for tpl in templates:
        if tpl.template_item_code in existing_codes:
            skipped += 1
            continue

        location_id, loc_delta = await _ensure_template_location(
            db,
            context.account.id,
            tpl.default_location_name,
            locations_by_key,
            now,
            changes,
        )
        created_locations += loc_delta
        initial_qty = 1 if tpl.item_kind == "reusable_instrument" else 0
        item_row = await dao_inventory_items.create(
            db,
            commit=False,
            obj_in={
                "id": uuid7(),
                "account_id": context.account.id,
                "name": tpl.name,
                "sku": None,
                "template_item_code": tpl.template_item_code,
                "item_kind": tpl.item_kind,
                "category": tpl.category,
                "counting_unit": tpl.counting_unit,
                "pack_size_note": tpl.pack_size_note,
                "location_id": location_id,
                "preferred_supplier_id": None,
                "current_qty": initial_qty,
                "min_stock": tpl.default_min_stock,
                "par_level": tpl.default_par_level,
                "instrument_status": "operational"
                if tpl.item_kind == "reusable_instrument"
                else None,
                "maintenance_notes": None,
                "next_maintenance_date": None,
                "last_unit_cost": None,
                "cost_currency": None,
                "notes": None,
                "status": "active",
                "date_added": now,
                "date_updated": now,
            },
        )
        existing_codes.add(tpl.template_item_code)
        created_items += 1
        changes.append(
            inventory_change(
                "inventory_item",
                item_row.id,
                item_projection(item_row),
                item_row.version,
                context.account.id,
            )
        )
        if initial_qty > 0:
            _, mov_change = await record_kardex_entry(
                db,
                account_id=context.account.id,
                item_id=item_row.id,
                movement_kind="purchase_in",
                qty_delta=initial_qty,
                qty_before=0,
                qty_after=initial_qty,
                actor_user_id=context.actor.user_id,
                now=now,
                unit_cost=None,
                cost_currency=None,
                reason="Inventario inicial (plantilla)",
                operation_id=operation_id,
            )
            changes.append(mov_change)

    result = ApplyInventoryTemplateResult(
        created_items=created_items,
        skipped_existing_items=skipped,
        created_locations=created_locations,
    )
    return Ok(AccountEffect(result, 1, changes, False))
