from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import delete as sql_delete
from sqlalchemy import func, insert, select, update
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
from src.core.db import DAO, DAOError
from src.core.db.dao import catch_sqlalchemy_exception
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType


class InventoryLocationDAO(DAO[InventoryLocation, BaseModel, BaseModel]):
    async def by_id(
        self,
        db: AsyncSession,
        account_id: UUID,
        location_id: UUID,
        *,
        for_update: bool = False,
    ) -> InventoryLocation | EmptyType:
        stmt = select(InventoryLocation).where(
            InventoryLocation.account_id == account_id,
            InventoryLocation.id == location_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def name_exists(
        self,
        db: AsyncSession,
        account_id: UUID,
        name: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        stmt = select(InventoryLocation.id).where(
            InventoryLocation.account_id == account_id,
            func.lower(func.btrim(InventoryLocation.name)) == name.strip().lower(),
        )
        if exclude_id is not None:
            stmt = stmt.where(InventoryLocation.id != exclude_id)
        return (await db.scalar(stmt)) is not None

    async def by_name_ci(
        self, db: AsyncSession, account_id: UUID, name: str
    ) -> InventoryLocation | EmptyType:
        row = await db.scalar(
            select(InventoryLocation).where(
                InventoryLocation.account_id == account_id,
                func.lower(func.btrim(InventoryLocation.name)) == name.strip().lower(),
            )
        )
        return Empty if row is None else row

    async def apply_update(
        self,
        db: AsyncSession,
        row: InventoryLocation,
        changes: dict[str, object],
        now: datetime,
    ) -> InventoryLocation:
        for field, value in changes.items():
            setattr(row, field, value)
        row.version += 1
        row.date_updated = now
        await self.flush(db)
        return row

    async def page_list(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        q: str | None = None,
        status: str | None = None,
    ) -> tuple[list[InventoryLocation], int]:
        stmt = select(InventoryLocation).where(
            InventoryLocation.account_id == account_id
        )
        if q is not None:
            stmt = stmt.where(InventoryLocation.name.ilike(f"%{q.strip()}%"))
        if status is not None:
            stmt = stmt.where(InventoryLocation.status == status)
        return await self.paginate(
            db,
            stmt,
            ordered=stmt.order_by(
                InventoryLocation.name.asc(), InventoryLocation.id.asc()
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventoryLocation]:
        stmt = (
            select(InventoryLocation)
            .where(InventoryLocation.account_id == account_id)
            .order_by(InventoryLocation.id.asc())
        )
        return list((await db.scalars(stmt)).all())


class InventorySupplierDAO(DAO[InventorySupplier, BaseModel, BaseModel]):
    async def by_id(
        self,
        db: AsyncSession,
        account_id: UUID,
        supplier_id: UUID,
        *,
        for_update: bool = False,
    ) -> InventorySupplier | EmptyType:
        stmt = select(InventorySupplier).where(
            InventorySupplier.account_id == account_id,
            InventorySupplier.id == supplier_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def name_exists(
        self,
        db: AsyncSession,
        account_id: UUID,
        name: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        stmt = select(InventorySupplier.id).where(
            InventorySupplier.account_id == account_id,
            func.lower(func.btrim(InventorySupplier.name)) == name.strip().lower(),
        )
        if exclude_id is not None:
            stmt = stmt.where(InventorySupplier.id != exclude_id)
        return (await db.scalar(stmt)) is not None

    async def apply_update(
        self,
        db: AsyncSession,
        row: InventorySupplier,
        changes: dict[str, object],
        now: datetime,
    ) -> InventorySupplier:
        for field, value in changes.items():
            setattr(row, field, value)
        row.version += 1
        row.date_updated = now
        await self.flush(db)
        return row

    async def page_list(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        q: str | None = None,
        status: str | None = None,
    ) -> tuple[list[InventorySupplier], int]:
        stmt = select(InventorySupplier).where(
            InventorySupplier.account_id == account_id
        )
        if q is not None:
            stmt = stmt.where(InventorySupplier.name.ilike(f"%{q.strip()}%"))
        if status is not None:
            stmt = stmt.where(InventorySupplier.status == status)
        return await self.paginate(
            db,
            stmt,
            ordered=stmt.order_by(
                InventorySupplier.name.asc(), InventorySupplier.id.asc()
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventorySupplier]:
        stmt = (
            select(InventorySupplier)
            .where(InventorySupplier.account_id == account_id)
            .order_by(InventorySupplier.id.asc())
        )
        return list((await db.scalars(stmt)).all())


class InventoryItemDAO(DAO[InventoryItem, BaseModel, BaseModel]):
    async def by_id(
        self,
        db: AsyncSession,
        account_id: UUID,
        item_id: UUID,
        *,
        for_update: bool = False,
    ) -> InventoryItem | EmptyType:
        stmt = select(InventoryItem).where(
            InventoryItem.account_id == account_id,
            InventoryItem.id == item_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def existing_template_codes(
        self, db: AsyncSession, account_id: UUID
    ) -> set[str]:
        rows = (
            await db.scalars(
                select(InventoryItem.template_item_code).where(
                    InventoryItem.account_id == account_id,
                    InventoryItem.template_item_code.is_not(None),
                )
            )
        ).all()
        return {code for code in rows if code is not None}

    async def page_list(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        *,
        q: str | None = None,
        category: str | None = None,
        item_kind: str | None = None,
        location_id: UUID | None = None,
        supplier_id: UUID | None = None,
        stock_status: str | None = None,
        status: str | None = None,
    ) -> tuple[list[InventoryItem], int]:
        stmt = select(InventoryItem).where(InventoryItem.account_id == account_id)
        if q is not None:
            pattern = f"%{q.strip()}%"
            stmt = stmt.where(
                InventoryItem.name.ilike(pattern) | InventoryItem.sku.ilike(pattern)
            )
        if category is not None:
            stmt = stmt.where(InventoryItem.category == category)
        if item_kind is not None:
            stmt = stmt.where(InventoryItem.item_kind == item_kind)
        if location_id is not None:
            stmt = stmt.where(InventoryItem.location_id == location_id)
        if supplier_id is not None:
            stmt = stmt.where(InventoryItem.preferred_supplier_id == supplier_id)
        if status is not None:
            stmt = stmt.where(InventoryItem.status == status)
        if stock_status == "out_of_stock":
            stmt = stmt.where(InventoryItem.current_qty == 0)
        elif stock_status == "low_stock":
            stmt = stmt.where(
                InventoryItem.current_qty > 0,
                InventoryItem.current_qty <= InventoryItem.min_stock,
            )
        elif stock_status == "ok":
            stmt = stmt.where(InventoryItem.current_qty > InventoryItem.min_stock)
        return await self.paginate(
            db,
            stmt,
            ordered=stmt.order_by(InventoryItem.name.asc(), InventoryItem.id.asc()),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def restock_candidates(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        supplier_id: UUID | None = None,
    ) -> tuple[list[InventoryItem], int]:
        stmt = select(InventoryItem).where(
            InventoryItem.account_id == account_id,
            InventoryItem.status == "active",
            InventoryItem.current_qty <= InventoryItem.min_stock,
            InventoryItem.par_level > InventoryItem.current_qty,
        )
        if supplier_id is not None:
            stmt = stmt.where(InventoryItem.preferred_supplier_id == supplier_id)
        return await self.paginate(
            db,
            stmt,
            ordered=stmt.order_by(
                InventoryItem.preferred_supplier_id.asc().nulls_last(),
                InventoryItem.name.asc(),
                InventoryItem.id.asc(),
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def apply_update(
        self,
        db: AsyncSession,
        row: InventoryItem,
        changes: dict[str, object],
        now: datetime,
    ) -> InventoryItem:
        for field, value in changes.items():
            setattr(row, field, value)
        row.version += 1
        row.date_updated = now
        await self.flush(db)
        return row

    async def by_ids_for_update(
        self, db: AsyncSession, account_id: UUID, item_ids: Sequence[UUID]
    ) -> list[InventoryItem]:
        if not item_ids:
            return []
        stmt = (
            select(InventoryItem)
            .where(
                InventoryItem.account_id == account_id,
                InventoryItem.id.in_(item_ids),
            )
            .order_by(InventoryItem.id.asc())
            .with_for_update()
        )
        return list((await db.scalars(stmt)).all())

    async def summary_counts(
        self, db: AsyncSession, account_id: UUID
    ) -> tuple[int, int, int]:
        stmt = select(
            func.count(),
            func.count().filter(
                InventoryItem.item_kind != "reusable_instrument",
                InventoryItem.current_qty == 0,
            ),
            func.count().filter(
                InventoryItem.item_kind != "reusable_instrument",
                InventoryItem.current_qty > 0,
                InventoryItem.current_qty <= InventoryItem.min_stock,
            ),
        ).where(
            InventoryItem.account_id == account_id,
            InventoryItem.status == "active",
        )
        active, out_of_stock, low_stock = (await db.execute(stmt)).one()
        return int(active), int(out_of_stock), int(low_stock)

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventoryItem]:
        stmt = (
            select(InventoryItem)
            .where(InventoryItem.account_id == account_id)
            .order_by(InventoryItem.id.asc())
        )
        return list((await db.scalars(stmt)).all())


class InventoryBatchDAO(DAO[InventoryBatch, BaseModel, BaseModel]):
    async def by_id(
        self,
        db: AsyncSession,
        account_id: UUID,
        batch_id: UUID,
        *,
        for_update: bool = False,
    ) -> InventoryBatch | EmptyType:
        stmt = select(InventoryBatch).where(
            InventoryBatch.account_id == account_id,
            InventoryBatch.id == batch_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def list_for_item(
        self,
        db: AsyncSession,
        account_id: UUID,
        item_id: UUID,
        *,
        for_update: bool = False,
    ) -> list[InventoryBatch]:
        stmt = (
            select(InventoryBatch)
            .where(
                InventoryBatch.account_id == account_id,
                InventoryBatch.item_id == item_id,
            )
            .order_by(InventoryBatch.expires_at.asc(), InventoryBatch.id.asc())
        )
        if for_update:
            stmt = stmt.with_for_update()
        return list((await db.scalars(stmt)).all())

    async def list_for_items(
        self,
        db: AsyncSession,
        account_id: UUID,
        item_ids: Sequence[UUID],
        *,
        for_update: bool = False,
    ) -> dict[UUID, list[InventoryBatch]]:
        if not item_ids:
            return {}
        stmt = (
            select(InventoryBatch)
            .where(
                InventoryBatch.account_id == account_id,
                InventoryBatch.item_id.in_(item_ids),
            )
            .order_by(
                InventoryBatch.item_id.asc(),
                InventoryBatch.expires_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        grouped: dict[UUID, list[InventoryBatch]] = {}
        for row in await db.scalars(stmt):
            grouped.setdefault(row.item_id, []).append(row)
        return grouped

    async def page_expiring(
        self,
        db: AsyncSession,
        account_id: UUID,
        until_date: date,
        page: int,
        shows: int,
        *,
        min_date: date | None = None,
    ) -> tuple[list[tuple[InventoryBatch, InventoryItem]], int]:
        stmt = (
            select(InventoryBatch, InventoryItem)
            .join(
                InventoryItem,
                (InventoryItem.account_id == InventoryBatch.account_id)
                & (InventoryItem.id == InventoryBatch.item_id),
            )
            .where(
                InventoryBatch.account_id == account_id,
                InventoryBatch.qty_remaining > 0,
                InventoryBatch.expires_at <= until_date,
                InventoryItem.status == "active",
            )
        )
        if min_date is not None:
            stmt = stmt.where(InventoryBatch.expires_at >= min_date)
        paged = (
            stmt.add_columns(func.count().over().label("_total_count"))
            .order_by(InventoryBatch.expires_at.asc(), InventoryBatch.id.asc())
            .offset((page - 1) * shows)
            .limit(shows)
        )
        rows = (await db.execute(paged)).all()
        if rows:
            return [(row[0], row[1]) for row in rows], int(rows[0][2])
        if (page - 1) * shows > 0:
            return [], await self.count(db, stmt)
        return [], 0

    async def by_code_and_expiry(
        self,
        db: AsyncSession,
        account_id: UUID,
        item_id: UUID,
        batch_code: str,
        expires_at: date,
        *,
        for_update: bool = False,
    ) -> InventoryBatch | EmptyType:
        stmt = select(InventoryBatch).where(
            InventoryBatch.account_id == account_id,
            InventoryBatch.item_id == item_id,
            InventoryBatch.batch_code == batch_code,
            InventoryBatch.expires_at == expires_at,
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def set_state(
        self,
        db: AsyncSession,
        row: InventoryBatch,
        qty_remaining: int,
        status: str,
        now: datetime,
        *,
        quarantine_reason: str | None = None,
        update_quarantine_reason: bool = False,
    ) -> InventoryBatch:
        row.qty_remaining = qty_remaining
        row.status = status
        if update_quarantine_reason:
            row.quarantine_reason = quarantine_reason
        row.version += 1
        row.date_updated = now
        await self.flush(db)
        return row

    async def expiry_counts(
        self,
        db: AsyncSession,
        account_id: UUID,
        today_local: date,
        until_30d: date,
    ) -> tuple[int, int]:
        stmt = (
            select(
                func.count().filter(InventoryBatch.expires_at < today_local),
                func.count().filter(
                    InventoryBatch.expires_at >= today_local,
                    InventoryBatch.expires_at <= until_30d,
                ),
            )
            .select_from(InventoryBatch)
            .join(
                InventoryItem,
                (InventoryItem.account_id == InventoryBatch.account_id)
                & (InventoryItem.id == InventoryBatch.item_id),
            )
            .where(
                InventoryBatch.account_id == account_id,
                InventoryBatch.qty_remaining > 0,
                InventoryItem.status == "active",
            )
        )
        expired, expiring_30d = (await db.execute(stmt)).one()
        return int(expired), int(expiring_30d)

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventoryBatch]:
        stmt = (
            select(InventoryBatch)
            .where(InventoryBatch.account_id == account_id)
            .order_by(InventoryBatch.expires_at.asc(), InventoryBatch.id.asc())
        )
        return list((await db.scalars(stmt)).all())


class InventoryMovementDAO(DAO[InventoryMovement, BaseModel, BaseModel]):
    """Append-only Kardex DAO; exposes insert and read queries only."""

    async def append(
        self, db: AsyncSession, movement: InventoryMovement
    ) -> InventoryMovement:
        return await self.add(db, movement)

    async def append_entry(
        self, db: AsyncSession, obj_in: dict[str, object]
    ) -> InventoryMovement:
        return await self.create(db, commit=False, obj_in=obj_in)

    async def update(self, *args: object, **kwargs: object) -> InventoryMovement:
        raise DAOError("Inventory Kardex movements are append-only")

    async def delete(self, *args: object, **kwargs: object) -> None:
        raise DAOError("Inventory Kardex movements are append-only")

    async def delete_many(self, *args: object, **kwargs: object) -> list[int | UUID]:
        raise DAOError("Inventory Kardex movements are append-only")

    async def page_for_item(
        self,
        db: AsyncSession,
        account_id: UUID,
        item_id: UUID,
        page: int,
        shows: int,
        movement_kind: str | None = None,
    ) -> tuple[list[InventoryMovement], int]:
        stmt = select(InventoryMovement).where(
            InventoryMovement.account_id == account_id,
            InventoryMovement.item_id == item_id,
        )
        if movement_kind is not None:
            stmt = stmt.where(InventoryMovement.movement_kind == movement_kind)
        return await self.paginate(
            db,
            stmt,
            ordered=stmt.order_by(
                InventoryMovement.occurred_at.desc(),
                InventoryMovement.id.desc(),
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventoryMovement]:
        stmt = (
            select(InventoryMovement)
            .where(InventoryMovement.account_id == account_id)
            .order_by(InventoryMovement.occurred_at.asc(), InventoryMovement.id.asc())
        )
        return list((await db.scalars(stmt)).all())


class InventoryRestockOrderDAO(DAO[InventoryRestockOrder, BaseModel, BaseModel]):
    async def by_id(
        self,
        db: AsyncSession,
        account_id: UUID,
        order_id: UUID,
        *,
        for_update: bool = False,
    ) -> InventoryRestockOrder | EmptyType:
        stmt = select(InventoryRestockOrder).where(
            InventoryRestockOrder.account_id == account_id,
            InventoryRestockOrder.id == order_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = await db.scalar(stmt)
        return Empty if row is None else row

    async def page_list(
        self,
        db: AsyncSession,
        account_id: UUID,
        page: int,
        shows: int,
        *,
        status: str | None = None,
        supplier_id: UUID | None = None,
    ) -> tuple[list[InventoryRestockOrder], int]:
        stmt = select(InventoryRestockOrder).where(
            InventoryRestockOrder.account_id == account_id
        )
        if status is not None:
            stmt = stmt.where(InventoryRestockOrder.status == status)
        if supplier_id is not None:
            stmt = stmt.where(InventoryRestockOrder.supplier_id == supplier_id)
        return await self.paginate(
            db,
            stmt,
            ordered=stmt.order_by(
                InventoryRestockOrder.date_added.desc(),
                InventoryRestockOrder.id.desc(),
            ),
            offset=(page - 1) * shows,
            limit=shows,
        )

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventoryRestockOrder]:
        stmt = (
            select(InventoryRestockOrder)
            .where(InventoryRestockOrder.account_id == account_id)
            .order_by(InventoryRestockOrder.id.asc())
        )
        return list((await db.scalars(stmt)).all())

    async def apply_update(
        self,
        db: AsyncSession,
        row: InventoryRestockOrder,
        changes: dict[str, object],
        now: datetime,
    ) -> InventoryRestockOrder:
        for field, value in changes.items():
            setattr(row, field, value)
        row.version += 1
        row.date_updated = now
        await self.flush(db)
        return row


class InventoryRestockOrderItemDAO(
    DAO[InventoryRestockOrderItem, BaseModel, BaseModel]
):
    async def list_for_order(
        self, db: AsyncSession, account_id: UUID, order_id: UUID
    ) -> list[InventoryRestockOrderItem]:
        stmt = (
            select(InventoryRestockOrderItem)
            .where(
                InventoryRestockOrderItem.account_id == account_id,
                InventoryRestockOrderItem.order_id == order_id,
            )
            .order_by(InventoryRestockOrderItem.id.asc())
        )
        return list((await db.scalars(stmt)).all())

    async def list_for_orders(
        self, db: AsyncSession, account_id: UUID, order_ids: Sequence[UUID]
    ) -> dict[UUID, list[InventoryRestockOrderItem]]:
        if not order_ids:
            return {}

        stmt = (
            select(InventoryRestockOrderItem)
            .where(
                InventoryRestockOrderItem.account_id == account_id,
                InventoryRestockOrderItem.order_id.in_(order_ids),
            )
            .order_by(
                InventoryRestockOrderItem.order_id.asc(),
                InventoryRestockOrderItem.id.asc(),
            )
        )
        grouped: dict[UUID, list[InventoryRestockOrderItem]] = {}
        for row in await db.scalars(stmt):
            grouped.setdefault(row.order_id, []).append(row)

        return grouped

    async def update_received_line(
        self,
        db: AsyncSession,
        account_id: UUID,
        line_id: UUID,
        received_qty: int,
        values: dict[str, object],
    ) -> None:
        await db.execute(
            update(InventoryRestockOrderItem)
            .where(
                InventoryRestockOrderItem.account_id == account_id,
                InventoryRestockOrderItem.id == line_id,
            )
            .values(received_qty=received_qty, **values)
        )

    async def replace_lines(
        self,
        db: AsyncSession,
        account_id: UUID,
        order_id: UUID,
        lines: Sequence[dict[str, object]],
    ) -> list[InventoryRestockOrderItem]:
        await db.execute(
            sql_delete(InventoryRestockOrderItem).where(
                InventoryRestockOrderItem.account_id == account_id,
                InventoryRestockOrderItem.order_id == order_id,
            )
        )
        if not lines:
            return []

        stmt = insert(self.model).values(list(lines)).returning(self.model)
        with catch_sqlalchemy_exception():
            return list((await db.scalars(stmt)).all())

    async def all_for_account(
        self, db: AsyncSession, account_id: UUID
    ) -> list[InventoryRestockOrderItem]:
        stmt = (
            select(InventoryRestockOrderItem)
            .where(InventoryRestockOrderItem.account_id == account_id)
            .order_by(InventoryRestockOrderItem.id.asc())
        )
        return list((await db.scalars(stmt)).all())


dao_inventory_locations = InventoryLocationDAO(InventoryLocation)
dao_inventory_suppliers = InventorySupplierDAO(InventorySupplier)
dao_inventory_items = InventoryItemDAO(InventoryItem)
dao_inventory_batches = InventoryBatchDAO(InventoryBatch)
dao_inventory_movements = InventoryMovementDAO(InventoryMovement)
dao_inventory_restock_orders = InventoryRestockOrderDAO(InventoryRestockOrder)
dao_inventory_restock_order_items = InventoryRestockOrderItemDAO(
    InventoryRestockOrderItem
)
