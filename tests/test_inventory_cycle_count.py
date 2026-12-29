import os
import unittest
from datetime import UTC, date, datetime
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
from src.api.inventory.application import cycle_count_cases
from src.api.inventory.domain.movements import (
    SubmitInventoryCycleCountPayload,
    SubmitInventoryCycleCountResult,
    UpdateInventoryInstrumentStatusPayload,
)
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _ctx(account_id: UUID, *, owner: bool = True) -> AccountContext:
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
        inventory_permissions=InventoryPermissions(),
    )


class _MemItemRepo:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = {r.id: r for r in rows}

    async def by_id(
        self, db, account_id: UUID, item_id: UUID, *, for_update: bool = False
    ):
        row = self.rows.get(item_id)
        return Empty if row is None or row.account_id != account_id else row

    async def by_ids_for_update(self, db, account_id: UUID, item_ids: list[UUID]):
        return [
            self.rows[i]
            for i in sorted(item_ids)
            if i in self.rows and self.rows[i].account_id == account_id
        ]

    async def apply_update(self, db, row, changes: dict, now):
        for k, v in changes.items():
            setattr(row, k, v)
        row.version += 1
        row.date_updated = now
        return row


class _MemBatchRepo:
    def __init__(self, rows: list[SimpleNamespace] | None = None) -> None:
        self.rows = {r.id: r for r in (rows or [])}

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


def _item(account_id: UUID, kind: str, qty: int) -> SimpleNamespace:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    return SimpleNamespace(
        id=uuid7(),
        account_id=account_id,
        name="Item",
        sku=None,
        template_item_code=None,
        item_kind=kind,
        category="reusable_instruments"
        if kind == "reusable_instrument"
        else "ppe_biosafety",
        counting_unit="unit" if kind == "reusable_instrument" else "box",
        pack_size_note=None,
        location_id=None,
        preferred_supplier_id=None,
        current_qty=qty,
        min_stock=1,
        par_level=4,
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


class InventoryCycleCountCasesTests(unittest.IsolatedAsyncioTestCase):
    async def test_cycle_count_adjusts_only_differences_and_rejects_no_changes(
        self,
    ) -> None:
        account_id = uuid7()
        ctx = _ctx(account_id)
        item_same = _item(account_id, "consumable", qty=5)
        item_down = _item(account_id, "consumable", qty=4)
        item_up = _item(account_id, "consumable", qty=1)

        items = _MemItemRepo([item_same, item_down, item_up])
        moves = _MemMoveRepo()

        with (
            patch.object(cycle_count_cases, "dao_inventory_items", items),
            patch.object(cycle_count_cases, "dao_inventory_batches", _MemBatchRepo()),
            patch(
                "src.api.inventory.application.movement_cases.dao_inventory_movements",
                moves,
            ),
        ):
            no_diff = await cycle_count_cases.apply_cycle_count_operation(
                None,
                ctx,
                SubmitInventoryCycleCountPayload(
                    entries=[{"itemId": item_same.id, "countedQty": 5}]
                ),
            )
            self.assertIsInstance(no_diff, Err)
            assert isinstance(no_diff, Err)
            self.assertEqual(no_diff.error, AccountRuleError("NO_CHANGES"))

            mixed = await cycle_count_cases.apply_cycle_count_operation(
                None,
                ctx,
                SubmitInventoryCycleCountPayload(
                    entries=[
                        {"itemId": item_same.id, "countedQty": 5},
                        {"itemId": item_down.id, "countedQty": 2},
                        {"itemId": item_up.id, "countedQty": 3},
                    ]
                ),
            )
            self.assertIsInstance(mixed, Ok)
            assert isinstance(mixed, Ok)
            assert isinstance(mixed.value.state, SubmitInventoryCycleCountResult)
            self.assertEqual(mixed.value.state.adjusted_items, 2)
            self.assertEqual(mixed.value.state.unchanged_items, 1)
            self.assertEqual(item_down.current_qty, 2)
            self.assertEqual(item_up.current_qty, 3)
            self.assertEqual([m.qty_delta for m in moves.rows], [-2, 2])

    async def test_reusable_instrument_status_transition_and_kind_guard(self) -> None:
        account_id = uuid7()
        ctx = _ctx(account_id)
        inst = _item(account_id, "reusable_instrument", qty=3)
        cons = _item(account_id, "consumable", qty=3)
        items = _MemItemRepo([inst, cons])
        moves = _MemMoveRepo()

        with (
            patch.object(cycle_count_cases, "dao_inventory_items", items),
            patch(
                "src.api.inventory.application.movement_cases.dao_inventory_movements",
                moves,
            ),
        ):
            bad = await cycle_count_cases.apply_instrument_status_operation(
                None,
                ctx,
                cons.id,
                1,
                UpdateInventoryInstrumentStatusPayload.model_validate(
                    {"instrumentStatus": "maintenance"}
                ),
            )
            self.assertIsInstance(bad, Err)
            assert isinstance(bad, Err)
            self.assertEqual(bad.error, AccountRuleError("ITEM_KIND_MISMATCH", 1))

            ok = await cycle_count_cases.apply_instrument_status_operation(
                None,
                ctx,
                inst.id,
                1,
                UpdateInventoryInstrumentStatusPayload.model_validate(
                    {
                        "instrumentStatus": "maintenance",
                        "maintenanceNotes": "Calibración anual",
                        "nextMaintenanceDate": date(2027, 12, 1),
                    }
                ),
            )
            self.assertIsInstance(ok, Ok)
            self.assertEqual(inst.instrument_status, "maintenance")
            self.assertEqual(len(moves.rows), 1)
            self.assertEqual(moves.rows[0].movement_kind, "instrument_status_change")
            self.assertEqual(moves.rows[0].qty_delta, 0)

    async def test_cycle_count_expirable_shortage_deducts_batches_and_rejects_surplus(
        self,
    ) -> None:
        account_id = uuid7()
        ctx = _ctx(account_id)
        exp = _item(account_id, "expirable_consumable", qty=5)
        now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
        b1 = SimpleNamespace(
            id=uuid7(),
            account_id=account_id,
            item_id=exp.id,
            batch_code="B1",
            expires_at=date(2027, 1, 10),
            qty_remaining=2,
            status="active",
            quarantine_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        b2 = SimpleNamespace(
            id=uuid7(),
            account_id=account_id,
            item_id=exp.id,
            batch_code="B2",
            expires_at=date(2027, 3, 10),
            qty_remaining=3,
            status="active",
            quarantine_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        items = _MemItemRepo([exp])
        batches = _MemBatchRepo([b1, b2])
        moves = _MemMoveRepo()

        with (
            patch.object(cycle_count_cases, "dao_inventory_items", items),
            patch.object(cycle_count_cases, "dao_inventory_batches", batches),
            patch(
                "src.api.inventory.application.movement_cases.dao_inventory_movements",
                moves,
            ),
        ):
            surplus = await cycle_count_cases.apply_cycle_count_operation(
                None,
                ctx,
                SubmitInventoryCycleCountPayload(
                    entries=[{"itemId": exp.id, "countedQty": 6}]
                ),
            )
            self.assertIsInstance(surplus, Err)
            assert isinstance(surplus, Err)
            self.assertEqual(
                surplus.error, AccountRuleError("BATCH_REQUIRED_FOR_EXPIRABLE", 1)
            )
            self.assertEqual(exp.current_qty, 5)

            shortage = await cycle_count_cases.apply_cycle_count_operation(
                None,
                ctx,
                SubmitInventoryCycleCountPayload(
                    entries=[{"itemId": exp.id, "countedQty": 2}]
                ),
            )
            self.assertIsInstance(shortage, Ok)
            self.assertEqual(exp.current_qty, 2)
            self.assertEqual(b1.qty_remaining, 0)
            self.assertEqual(b1.status, "depleted")
            self.assertEqual(b2.qty_remaining, 2)
            self.assertEqual(b1.qty_remaining + b2.qty_remaining, exp.current_qty)
            self.assertEqual([m.qty_delta for m in moves.rows], [-2, -1])


if __name__ == "__main__":
    unittest.main()
