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
from src.api.inventory.application import movement_cases, restock_cases
from src.api.inventory.domain.restock import (
    CancelInventoryRestockOrderPayload,
    CreateInventoryRestockOrderPayload,
    MarkInventoryRestockOrderSentPayload,
    ReceiveInventoryRestockOrderPayload,
    RestockOrderResponse,
)
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _ctx(account_id: UUID) -> AccountContext:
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
            owner_user_id=user_id,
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
        owner=True,
        inventory_permissions=InventoryPermissions(),
    )


class _MemRepo:
    def __init__(self, rows: list[SimpleNamespace] | None = None) -> None:
        self.rows = {r.id: r for r in (rows or [])}

    async def by_id(
        self, db, account_id: UUID, obj_id: UUID, *, for_update: bool = False
    ):
        row = self.rows.get(obj_id)
        return Empty if row is None or row.account_id != account_id else row

    async def by_ids_for_update(self, db, account_id: UUID, ids: list[UUID]):
        return [
            self.rows[i]
            for i in sorted(ids)
            if i in self.rows and self.rows[i].account_id == account_id
        ]

    async def create(self, db, *, commit: bool = False, obj_in: dict):
        row = SimpleNamespace(
            **obj_in,
            created_at=obj_in.get("date_added"),
            updated_at=obj_in.get("date_updated"),
            version=1,
        )
        self.rows[row.id] = row
        return row

    async def apply_update(self, db, row, changes: dict, now):
        for k, v in changes.items():
            setattr(row, k, v)
        row.version += 1
        row.date_updated = now
        row.updated_at = now
        return row


class _MemOrderLinesRepo:
    def __init__(self) -> None:
        self.rows: list[SimpleNamespace] = []

    async def replace_lines(
        self, db, account_id: UUID, order_id: UUID, lines: list[dict]
    ):
        self.rows = [r for r in self.rows if r.order_id != order_id]
        created = [SimpleNamespace(**line) for line in lines]
        self.rows.extend(created)
        return created

    async def list_for_order(self, db, account_id: UUID, order_id: UUID):
        return [
            r
            for r in self.rows
            if r.account_id == account_id and r.order_id == order_id
        ]

    async def list_for_orders(self, db, account_id: UUID, order_ids):
        order_set = set(order_ids)
        grouped = {}
        for r in self.rows:
            if r.account_id == account_id and r.order_id in order_set:
                grouped.setdefault(r.order_id, []).append(r)
        return grouped

    async def update_received_line(
        self, db, account_id: UUID, line_id: UUID, received_qty: int, values: dict
    ):
        for r in self.rows:
            if r.id == line_id:
                r.received_qty = received_qty
                for k, v in values.items():
                    setattr(r, k, v)


class _MemBatchRepo(_MemRepo):
    async def list_for_item(
        self, db, account_id: UUID, item_id: UUID, *, for_update: bool = False
    ):
        return [
            r
            for r in self.rows.values()
            if r.account_id == account_id and r.item_id == item_id
        ]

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

    async def set_state(self, db, row, qty_remaining: int, status: str, now):
        row.qty_remaining = qty_remaining
        row.status = status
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
        min_stock=2,
        par_level=6,
        instrument_status=None,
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


class InventoryRestockCasesTests(unittest.IsolatedAsyncioTestCase):
    async def test_order_lifecycle_draft_sent_received_creates_batch_and_blocks_rereceive(
        self,
    ) -> None:
        account_id = uuid7()
        ctx = _ctx(account_id)
        sup_id = uuid7()
        sup = SimpleNamespace(
            id=sup_id,
            account_id=account_id,
            name="Dist Med",
            status="active",
            version=1,
        )
        cons = _item(account_id, "consumable", qty=1)
        exp = _item(account_id, "expirable_consumable", qty=0)

        items = _MemRepo([cons, exp])
        sups = _MemRepo([sup])
        orders = _MemRepo()
        order_lines = _MemOrderLinesRepo()
        batches = _MemBatchRepo()
        moves = _MemMoveRepo()
        order_id = uuid7()

        with (
            patch.object(restock_cases, "dao_inventory_items", items),
            patch.object(restock_cases, "dao_inventory_suppliers", sups),
            patch.object(restock_cases, "dao_inventory_restock_orders", orders),
            patch.object(
                restock_cases, "dao_inventory_restock_order_items", order_lines
            ),
            patch.object(restock_cases, "dao_inventory_batches", batches),
            patch.object(movement_cases, "dao_inventory_batches", batches),
            patch.object(movement_cases, "dao_inventory_movements", moves),
        ):
            created = await restock_cases.apply_restock_order_operation(
                None,
                ctx,
                "CreateInventoryRestockOrder",
                order_id,
                0,
                CreateInventoryRestockOrderPayload.model_validate(
                    {
                        "supplierId": sup_id,
                        "lines": [
                            {"itemId": cons.id, "requestedQty": 5},
                            {"itemId": exp.id, "requestedQty": 4},
                        ],
                    }
                ),
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            assert isinstance(created.value.state, RestockOrderResponse)
            self.assertEqual(created.value.state.status, "draft")

            sent = await restock_cases.apply_restock_order_operation(
                None,
                ctx,
                "MarkInventoryRestockOrderSent",
                order_id,
                1,
                MarkInventoryRestockOrderSentPayload(),
            )
            self.assertIsInstance(sent, Ok)
            assert isinstance(sent, Ok)
            assert isinstance(sent.value.state, RestockOrderResponse)
            self.assertEqual(sent.value.state.status, "sent")

            # Missing batch/expiry on expirable item rejected
            bad_recv = await restock_cases.apply_restock_order_operation(
                None,
                ctx,
                "ReceiveInventoryRestockOrder",
                order_id,
                2,
                ReceiveInventoryRestockOrderPayload(
                    lines=[
                        {"itemId": cons.id, "receivedQty": 5},
                        {"itemId": exp.id, "receivedQty": 4},
                    ]
                ),
            )
            self.assertIsInstance(bad_recv, Err)
            assert isinstance(bad_recv, Err)
            self.assertEqual(bad_recv.error, AccountRuleError("VALIDATION_ERROR", 2))

            received = await restock_cases.apply_restock_order_operation(
                None,
                ctx,
                "ReceiveInventoryRestockOrder",
                order_id,
                2,
                ReceiveInventoryRestockOrderPayload(
                    lines=[
                        {
                            "itemId": cons.id,
                            "receivedQty": 5,
                            "unitCost": Decimal("8.00"),
                            "costCurrency": "USD",
                        },
                        {
                            "itemId": exp.id,
                            "receivedQty": 4,
                            "batchCode": "B-01",
                            "expiresAt": date(2027, 8, 1),
                        },
                    ]
                ),
            )
            self.assertIsInstance(received, Ok)
            assert isinstance(received, Ok)
            assert isinstance(received.value.state, RestockOrderResponse)
            self.assertEqual(received.value.state.status, "received")
            self.assertEqual(cons.current_qty, 6)
            self.assertEqual(cons.last_unit_cost, Decimal("8.00"))
            self.assertEqual(exp.current_qty, 4)
            self.assertEqual(len(batches.rows), 1)
            self.assertEqual(len(moves.rows), 2)

            # Re-receiving or cancelling a received order rejected
            rerecv = await restock_cases.apply_restock_order_operation(
                None,
                ctx,
                "CancelInventoryRestockOrder",
                order_id,
                3,
                CancelInventoryRestockOrderPayload(reason="Duplicado"),
            )
            self.assertIsInstance(rerecv, Err)
            assert isinstance(rerecv, Err)
            self.assertEqual(
                rerecv.error, AccountRuleError("INVALID_STATE_TRANSITION", 3)
            )


if __name__ == "__main__":
    unittest.main()
