import os
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://test:test@localhost:5432/test",
)

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    InventoryPermissions,
)
from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.inventory.application import movement_cases
from src.api.inventory.domain.items import InventoryItemResponse
from src.api.inventory.domain.movements import (
    RecordInventoryRestockInPayload,
    RecordInventoryUsagePayload,
    RecordInventoryWastePayload,
    SetInventoryBatchQuarantinePayload,
)
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _ctx(
    account_id: UUID, *, owner: bool = True, use: str = "none", manage: str = "none"
) -> AccountContext:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    user_id = uuid7()
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=user_id,
            device_id=uuid7(),
            token_id=uuid7(),
        ),
        account=AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=user_id if owner else uuid7(),
            display_name="Consulta Demo",
            time_zone="America/Caracas",
            location_name="Consultorio",
            location_address="Av. 1",
            location_country="VE",
            location_state="Miranda",
            location_city="Caracas",
            status="active",
            no_show_grace_minutes=15,
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        inventory_permissions=InventoryPermissions(
            inventory_read="granted", inventory_use=use, inventory_manage=manage
        ),
    )


class _MemItemRepo:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = {r.id: r for r in rows}

    async def by_id(
        self, db, account_id: UUID, item_id: UUID, *, for_update: bool = False
    ):
        row = self.rows.get(item_id)
        return Empty if row is None or row.account_id != account_id else row

    async def apply_update(self, db, row, changes: dict, now):
        for k, v in changes.items():
            setattr(row, k, v)
        row.version += 1
        row.date_updated = now
        return row


class _MemBatchRepo:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = {r.id: r for r in rows}

    async def by_id(
        self, db, account_id: UUID, batch_id: UUID, *, for_update: bool = False
    ):
        row = self.rows.get(batch_id)
        return Empty if row is None or row.account_id != account_id else row

    async def list_for_item(
        self, db, account_id: UUID, item_id: UUID, *, for_update: bool = False
    ):
        return sorted(
            [
                r
                for r in self.rows.values()
                if r.account_id == account_id and r.item_id == item_id
            ],
            key=lambda b: (b.expires_at, str(b.id)),
        )

    async def by_code_and_expiry(
        self,
        db,
        account_id: UUID,
        item_id: UUID,
        batch_code: str,
        expires_at: date,
        *,
        for_update: bool = False,
    ):
        for r in self.rows.values():
            if (
                r.account_id == account_id
                and r.item_id == item_id
                and r.batch_code == batch_code
                and r.expires_at == expires_at
            ):
                return r
        return Empty

    async def create(self, db, *, commit: bool = False, obj_in: dict):
        row = SimpleNamespace(
            **obj_in,
            created_at=obj_in.get("date_added"),
            updated_at=obj_in.get("date_updated"),
            version=1,
        )
        self.rows[row.id] = row
        return row

    async def set_state(
        self,
        db,
        row,
        qty_remaining: int,
        status: str,
        now,
        *,
        quarantine_reason: str | None = None,
        update_quarantine_reason: bool = False,
    ):
        row.qty_remaining = qty_remaining
        row.status = status
        if update_quarantine_reason:
            row.quarantine_reason = quarantine_reason
        row.version += 1
        row.date_updated = now
        return row


class _MemMoveRepo:
    def __init__(self) -> None:
        self.rows: list[SimpleNamespace] = []

    async def append_entry(self, db, obj_in: dict):
        row = SimpleNamespace(**obj_in, created_at=obj_in.get("date_added"))
        self.rows.append(row)
        return row


def _make_item(
    account_id: UUID, kind: str, qty: int, min_stock: int = 2
) -> SimpleNamespace:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    return SimpleNamespace(
        id=uuid7(),
        account_id=account_id,
        name="Insumo",
        sku=None,
        template_item_code=None,
        item_kind=kind,
        category="wound_care_injection",
        counting_unit="box",
        pack_size_note=None,
        location_id=None,
        preferred_supplier_id=None,
        current_qty=qty,
        min_stock=min_stock,
        par_level=6,
        instrument_status="operational" if kind == "reusable_instrument" else None,
        maintenance_notes=None,
        next_maintenance_date=None,
        last_unit_cost=None,
        cost_currency=None,
        notes=None,
        status="active",
        date_added=now,
        date_updated=now,
        version=1,
    )


def _make_batch(
    account_id: UUID,
    item_id: UUID,
    code: str,
    expires: date,
    qty: int,
    status: str = "active",
) -> SimpleNamespace:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    return SimpleNamespace(
        id=uuid7(),
        account_id=account_id,
        item_id=item_id,
        batch_code=code,
        expires_at=expires,
        qty_remaining=qty,
        status=status,
        quarantine_reason=None,
        date_added=now,
        date_updated=now,
        version=1,
    )


class InventoryMovementsCasesTests(unittest.IsolatedAsyncioTestCase):
    async def test_consumable_usage_and_insufficient_stock_conflict(self) -> None:
        account_id = uuid7()
        item = _make_item(account_id, "consumable", qty=2)
        items = _MemItemRepo([item])
        batches = _MemBatchRepo([])
        moves = _MemMoveRepo()

        use_ctx = _ctx(account_id, owner=False, use="granted")
        no_use_ctx = _ctx(account_id, owner=False, use="none")

        with (
            patch.object(movement_cases, "dao_inventory_items", items),
            patch.object(movement_cases, "dao_inventory_batches", batches),
            patch.object(movement_cases, "dao_inventory_movements", moves),
        ):
            denied = await movement_cases.apply_usage_operation(
                None, no_use_ctx, item.id, RecordInventoryUsagePayload(qty=1)
            )
            self.assertIsInstance(denied, Err)
            assert isinstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

            ok = await movement_cases.apply_usage_operation(
                None, use_ctx, item.id, RecordInventoryUsagePayload(qty=2)
            )
            self.assertIsInstance(ok, Ok)
            assert isinstance(ok, Ok)
            assert isinstance(ok.value.state, InventoryItemResponse)
            self.assertEqual(item.current_qty, 0)
            self.assertEqual(ok.value.state.stock_status, "out_of_stock")

            conflict = await movement_cases.apply_usage_operation(
                None, use_ctx, item.id, RecordInventoryUsagePayload(qty=1)
            )
            self.assertIsInstance(conflict, Err)
            assert isinstance(conflict, Err)
            self.assertEqual(conflict.error, AccountRuleError("INSUFFICIENT_STOCK", 2))

    async def test_fefo_usage_skips_expired_and_quarantined_batches(self) -> None:
        account_id = uuid7()
        item = _make_item(account_id, "expirable_consumable", qty=12)
        b_exp = _make_batch(account_id, item.id, "EXP", date(2026, 12, 1), 3)
        b_quar = _make_batch(
            account_id, item.id, "QUAR", date(2026, 12, 20), 4, status="quarantined"
        )
        b_soon = _make_batch(account_id, item.id, "SOON", date(2027, 1, 10), 2)
        b_later = _make_batch(account_id, item.id, "LATER", date(2027, 6, 1), 3)

        items = _MemItemRepo([item])
        batches = _MemBatchRepo([b_exp, b_quar, b_soon, b_later])
        moves = _MemMoveRepo()
        use_ctx = _ctx(account_id, owner=False, use="granted")

        with (
            patch.object(movement_cases, "dao_inventory_items", items),
            patch.object(movement_cases, "dao_inventory_batches", batches),
            patch.object(movement_cases, "dao_inventory_movements", moves),
            patch.object(
                movement_cases,
                "datetime_now",
                return_value=datetime(2026, 12, 16, 14, 0, tzinfo=UTC),
            ),
        ):
            # Explicit expired batch rejected
            bad_exp = await movement_cases.apply_usage_operation(
                None,
                use_ctx,
                item.id,
                RecordInventoryUsagePayload.model_validate(
                    {"qty": 1, "batchId": b_exp.id}
                ),
            )
            self.assertIsInstance(bad_exp, Err)
            assert isinstance(bad_exp, Err)
            self.assertEqual(bad_exp.error, AccountRuleError("BATCH_EXPIRED"))

            # FEFO deducts 2 from b_soon (becomes depleted) and 1 from b_later
            ok = await movement_cases.apply_usage_operation(
                None, use_ctx, item.id, RecordInventoryUsagePayload(qty=3)
            )
            self.assertIsInstance(ok, Ok)
            self.assertEqual(b_soon.qty_remaining, 0)
            self.assertEqual(b_soon.status, "depleted")
            self.assertEqual(b_later.qty_remaining, 2)
            self.assertEqual(item.current_qty, 9)
            self.assertEqual(len(moves.rows), 2)

    async def test_restock_in_waste_and_quarantine_toggle(self) -> None:
        account_id = uuid7()
        item = _make_item(account_id, "expirable_consumable", qty=0)
        items = _MemItemRepo([item])
        batches = _MemBatchRepo([])
        moves = _MemMoveRepo()
        mgr_ctx = _ctx(account_id, owner=False, manage="granted")

        with (
            patch.object(movement_cases, "dao_inventory_items", items),
            patch.object(movement_cases, "dao_inventory_batches", batches),
            patch.object(movement_cases, "dao_inventory_movements", moves),
        ):
            res = await movement_cases.apply_restock_in_operation(
                None,
                mgr_ctx,
                item.id,
                RecordInventoryRestockInPayload.model_validate(
                    {
                        "qty": 5,
                        "batchCode": "L-2026",
                        "expiresAt": date(2027, 5, 1),
                        "unitCost": Decimal("14.50"),
                        "costCurrency": "USD",
                    }
                ),
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(item.current_qty, 5)
            self.assertEqual(moves.rows[-1].qty_before, 0)
            self.assertEqual(moves.rows[-1].qty_after, 5)
            self.assertEqual(item.last_unit_cost, Decimal("14.50"))
            batch = next(iter(batches.rows.values()))

            quar = await movement_cases.apply_batch_quarantine_operation(
                None,
                mgr_ctx,
                batch.id,
                1,
                SetInventoryBatchQuarantinePayload(
                    quarantined=True, reason="Sello dañado"
                ),
            )
            self.assertIsInstance(quar, Ok)
            self.assertEqual(batch.status, "quarantined")
            self.assertEqual(batch.quarantine_reason, "Sello dañado")

            # Cannot silently restock new stock into a quarantined batch
            blocked_restock = await movement_cases.apply_restock_in_operation(
                None,
                mgr_ctx,
                item.id,
                RecordInventoryRestockInPayload.model_validate(
                    {"qty": 2, "batchCode": "L-2026", "expiresAt": date(2027, 5, 1)}
                ),
            )
            self.assertIsInstance(blocked_restock, Err)
            assert isinstance(blocked_restock, Err)
            self.assertEqual(
                blocked_restock.error, AccountRuleError("BATCH_UNAVAILABLE", 2)
            )

            waste = await movement_cases.apply_waste_operation(
                None,
                mgr_ctx,
                item.id,
                RecordInventoryWastePayload.model_validate(
                    {"kind": "waste_damaged", "qty": 2, "batchId": batch.id}
                ),
            )
            self.assertIsInstance(waste, Ok)
            self.assertEqual(item.current_qty, 3)
            self.assertEqual(batch.qty_remaining, 3)

    async def test_waste_expired_without_batch_id_only_consumes_expired_batches(
        self,
    ) -> None:
        account_id = uuid7()
        item = _make_item(account_id, "expirable_consumable", qty=5)
        b_valid = _make_batch(account_id, item.id, "VALID", date(2027, 6, 1), 5)
        items = _MemItemRepo([item])
        batches = _MemBatchRepo([b_valid])
        moves = _MemMoveRepo()
        mgr_ctx = _ctx(account_id, owner=False, manage="granted")

        with (
            patch.object(movement_cases, "dao_inventory_items", items),
            patch.object(movement_cases, "dao_inventory_batches", batches),
            patch.object(movement_cases, "dao_inventory_movements", moves),
            patch.object(
                movement_cases,
                "datetime_now",
                return_value=datetime(2026, 12, 16, 14, 0, tzinfo=UTC),
            ),
        ):
            res = await movement_cases.apply_waste_operation(
                None,
                mgr_ctx,
                item.id,
                RecordInventoryWastePayload(kind="waste_expired", qty=1),
            )
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertEqual(res.error, AccountRuleError("INSUFFICIENT_STOCK"))
            self.assertEqual(b_valid.qty_remaining, 5)


if __name__ == "__main__":
    unittest.main()
