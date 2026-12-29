import os
import unittest
from datetime import UTC, datetime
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
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.inventory.application import catalog_cases
from src.api.inventory.domain.items import (
    CreateInventoryItemPayload,
    CreateInventoryLocationPayload,
    CreateInventorySupplierPayload,
    InventoryItemResponse,
    InventoryStatusPayload,
    UpdateInventoryItemPayload,
)
from src.api.inventory.domain.movements import InventoryMovementResponse
from src.api.inventory.domain.templates import (
    ApplyInventoryTemplatePayload,
    ApplyInventoryTemplateResult,
)
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _ctx(
    account_id: UUID,
    user_id: UUID,
    *,
    owner: bool = True,
    manage: str = "none",
    read: str = "none",
) -> AccountContext:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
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
            inventory_read=read, inventory_use="none", inventory_manage=manage
        ),
    )


class _MemRepo:
    def __init__(self) -> None:
        self.rows: dict[UUID, SimpleNamespace] = {}

    async def by_id(
        self, db, account_id: UUID, obj_id: UUID, *, for_update: bool = False
    ):
        row = self.rows.get(obj_id)
        if row is None or row.account_id != account_id:
            return Empty
        return row

    async def name_exists(
        self, db, account_id: UUID, name: str, *, exclude_id: UUID | None = None
    ) -> bool:
        key = name.strip().lower()
        return any(
            r.account_id == account_id
            and r.id != exclude_id
            and r.name.strip().lower() == key
            for r in self.rows.values()
        )

    async def by_name_ci(self, db, account_id: UUID, name: str):
        key = name.strip().lower()
        for r in self.rows.values():
            if r.account_id == account_id and r.name.strip().lower() == key:
                return r
        return Empty

    async def create(self, db, *, commit: bool = False, obj_in: dict):
        data = {"status": "active", **obj_in}
        row = SimpleNamespace(
            **data,
            created_at=data.get("date_added"),
            updated_at=data.get("date_updated"),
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


class _MemItemRepo(_MemRepo):
    async def create(self, db, *, commit: bool = False, obj_in: dict):
        data = {
            "template_item_code": None,
            "maintenance_notes": None,
            "next_maintenance_date": None,
            "last_unit_cost": None,
            "cost_currency": None,
            **obj_in,
        }
        return await super().create(db, commit=commit, obj_in=data)

    async def existing_template_codes(self, db, account_id: UUID) -> set[str]:
        return {
            r.template_item_code
            for r in self.rows.values()
            if r.account_id == account_id and r.template_item_code is not None
        }


class _MemMoveRepo:
    def __init__(self) -> None:
        self.rows: list[SimpleNamespace] = []

    async def append_entry(self, db, obj_in: dict):
        row = SimpleNamespace(**obj_in, created_at=obj_in.get("date_added"))
        self.rows.append(row)
        return row


class InventoryCatalogCasesTests(unittest.IsolatedAsyncioTestCase):
    async def test_locations_suppliers_and_permission_guards(self) -> None:
        account_id = uuid7()
        user_id = uuid7()
        locs = _MemRepo()
        sups = _MemRepo()
        assistant_no_perm = _ctx(account_id, user_id, owner=False)
        owner_ctx = _ctx(account_id, user_id, owner=True)

        with (
            patch.object(catalog_cases, "dao_inventory_locations", locs),
            patch.object(catalog_cases, "dao_inventory_suppliers", sups),
        ):
            denied = await catalog_cases.apply_location_operation(
                None,
                assistant_no_perm,
                "CreateInventoryLocation",
                uuid7(),
                0,
                CreateInventoryLocationPayload(name="Depósito"),
            )
            self.assertIsInstance(denied, Err)
            assert isinstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

            ok_loc = await catalog_cases.apply_location_operation(
                None,
                owner_ctx,
                "CreateInventoryLocation",
                uuid7(),
                0,
                CreateInventoryLocationPayload(name="Depósito"),
            )
            self.assertIsInstance(ok_loc, Ok)

            dup = await catalog_cases.apply_location_operation(
                None,
                owner_ctx,
                "CreateInventoryLocation",
                uuid7(),
                0,
                CreateInventoryLocationPayload(name="  depósito "),
            )
            self.assertIsInstance(dup, Err)
            assert isinstance(dup, Err)
            self.assertEqual(dup.error, AccountRuleError("DUPLICATE_NAME"))

            ok_sup = await catalog_cases.apply_supplier_operation(
                None,
                owner_ctx,
                "CreateInventorySupplier",
                uuid7(),
                0,
                CreateInventorySupplierPayload.model_validate(
                    {"name": "MedSupply", "phoneCode": "+58", "phone": "4121234567"}
                ),
            )
            self.assertIsInstance(ok_sup, Ok)

    async def test_item_lifecycle_initial_kardex_and_cross_account_refs(self) -> None:
        account_id = uuid7()
        other_account = uuid7()
        owner_ctx = _ctx(account_id, uuid7(), owner=True)
        locs = _MemRepo()
        sups = _MemRepo()
        items = _MemItemRepo()
        moves = _MemMoveRepo()

        foreign_loc = uuid7()
        locs.rows[foreign_loc] = SimpleNamespace(
            id=foreign_loc, account_id=other_account, name="Ajeno", version=1
        )

        with (
            patch.object(catalog_cases, "dao_inventory_locations", locs),
            patch.object(catalog_cases, "dao_inventory_suppliers", sups),
            patch.object(catalog_cases, "dao_inventory_items", items),
            patch(
                "src.api.inventory.application.movement_cases.dao_inventory_movements",
                moves,
            ),
        ):
            # Foreign location rejected
            bad_ref = await catalog_cases.apply_item_operation(
                None,
                owner_ctx,
                "CreateInventoryItem",
                uuid7(),
                0,
                CreateInventoryItemPayload.model_validate(
                    {
                        "name": "Guantes M",
                        "itemKind": "consumable",
                        "category": "ppe_biosafety",
                        "countingUnit": "box",
                        "locationId": foreign_loc,
                    }
                ),
            )
            self.assertIsInstance(bad_ref, Err)
            assert isinstance(bad_ref, Err)
            self.assertIsInstance(bad_ref.error, AccountObjectNotFound)

            # Expirable cannot start with initialQty > 0 without batch/expiry
            bad_exp = await catalog_cases.apply_item_operation(
                None,
                owner_ctx,
                "CreateInventoryItem",
                uuid7(),
                0,
                CreateInventoryItemPayload.model_validate(
                    {
                        "name": "Hojas bisturí",
                        "itemKind": "expirable_consumable",
                        "category": "wound_care_injection",
                        "countingUnit": "box",
                        "initialQty": 2,
                    }
                ),
            )
            self.assertIsInstance(bad_exp, Err)
            assert isinstance(bad_exp, Err)
            self.assertEqual(bad_exp.error, AccountRuleError("VALIDATION_ERROR"))

            # Consumable with initialQty=4 logs initial purchase_in Kardex
            item_id = uuid7()
            created = await catalog_cases.apply_item_operation(
                None,
                owner_ctx,
                "CreateInventoryItem",
                item_id,
                0,
                CreateInventoryItemPayload.model_validate(
                    {
                        "name": "Hisopos",
                        "itemKind": "consumable",
                        "category": "wound_care_injection",
                        "countingUnit": "pack",
                        "initialQty": 4,
                        "minStock": 2,
                        "parLevel": 6,
                    }
                ),
            )
            self.assertIsInstance(created, Ok)
            self.assertEqual(len(moves.rows), 1)
            self.assertEqual(moves.rows[0].movement_kind, "purchase_in")
            self.assertEqual(moves.rows[0].qty_after, 4)

            # Updating maintenance_notes on consumable rejected
            bad_kind = await catalog_cases.apply_item_operation(
                None,
                owner_ctx,
                "UpdateInventoryItem",
                item_id,
                1,
                UpdateInventoryItemPayload.model_validate(
                    {"maintenanceNotes": "Afilar"}
                ),
            )
            self.assertIsInstance(bad_kind, Err)
            assert isinstance(bad_kind, Err)
            self.assertEqual(bad_kind.error, AccountRuleError("ITEM_KIND_MISMATCH", 1))

            # Inactive location is rejected on item create (ENTITY_INACTIVE)
            inactive_loc_id = uuid7()
            locs.rows[inactive_loc_id] = SimpleNamespace(
                id=inactive_loc_id,
                account_id=account_id,
                name="Archivo",
                status="inactive",
                version=1,
            )
            bad_inactive = await catalog_cases.apply_item_operation(
                None,
                owner_ctx,
                "CreateInventoryItem",
                uuid7(),
                0,
                CreateInventoryItemPayload.model_validate(
                    {
                        "name": "Jeringa",
                        "itemKind": "consumable",
                        "category": "wound_care_injection",
                        "countingUnit": "box",
                        "locationId": inactive_loc_id,
                    }
                ),
            )
            self.assertIsInstance(bad_inactive, Err)
            assert isinstance(bad_inactive, Err)
            self.assertEqual(bad_inactive.error, AccountRuleError("ENTITY_INACTIVE"))

    async def test_set_item_status_preserves_batches_and_template_reactivates_location(
        self,
    ) -> None:
        from datetime import date

        account_id = uuid7()
        owner_ctx = _ctx(account_id, uuid7(), owner=True)
        locs = _MemRepo()
        items = _MemItemRepo()
        exp_item_id = uuid7()
        now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
        items.rows[exp_item_id] = SimpleNamespace(
            id=exp_item_id,
            account_id=account_id,
            name="Anestesia",
            sku=None,
            item_kind="expirable_consumable",
            category="emergency_kit",
            counting_unit="box",
            pack_size_note=None,
            location_id=None,
            preferred_supplier_id=None,
            template_item_code=None,
            min_stock=2,
            par_level=5,
            current_qty=3,
            status="active",
            instrument_status=None,
            maintenance_notes=None,
            next_maintenance_date=None,
            last_unit_cost=None,
            cost_currency=None,
            notes=None,
            date_added=now,
            created_at=now,
            updated_at=now,
            date_updated=now,
            version=1,
        )
        batch_row = SimpleNamespace(
            id=uuid7(),
            account_id=account_id,
            item_id=exp_item_id,
            batch_code="LOT-1",
            expires_at=date(2027, 6, 1),
            qty_remaining=3,
            status="active",
            quarantine_reason=None,
            date_added=now,
            date_updated=now,
            created_at=now,
            updated_at=now,
            version=1,
        )

        class _Batches:
            async def list_for_item(self, db, acc_id, item_id):
                return (
                    [batch_row]
                    if acc_id == account_id and item_id == exp_item_id
                    else []
                )

        # Pre-seed an inactive template location ("Depósito")
        archived_loc = uuid7()
        locs.rows[archived_loc] = SimpleNamespace(
            id=archived_loc,
            account_id=account_id,
            name="Depósito",
            description="Viejo",
            status="inactive",
            created_at=now,
            updated_at=now,
            date_updated=now,
            version=2,
        )

        moves = _MemMoveRepo()
        with (
            patch.object(catalog_cases, "dao_inventory_batches", _Batches()),
            patch.object(catalog_cases, "dao_inventory_items", items),
            patch.object(catalog_cases, "dao_inventory_locations", locs),
            patch(
                "src.api.inventory.application.movement_cases.dao_inventory_movements",
                moves,
            ),
        ):
            status_res = await catalog_cases.apply_item_operation(
                None,
                owner_ctx,
                "SetInventoryItemStatus",
                exp_item_id,
                1,
                InventoryStatusPayload(status="inactive"),
            )
            self.assertIsInstance(status_res, Ok)
            assert isinstance(status_res, Ok)
            assert isinstance(status_res.value.state, InventoryItemResponse)
            self.assertEqual(status_res.value.state.status, "inactive")
            self.assertEqual(len(status_res.value.state.batches), 1)
            self.assertEqual(status_res.value.state.batches[0].batch_code, "LOT-1")

            tpl_res = await catalog_cases.apply_template_operation(
                None, owner_ctx, ApplyInventoryTemplatePayload(profiles=["general"])
            )
            self.assertIsInstance(tpl_res, Ok)
            assert isinstance(tpl_res, Ok)
            self.assertEqual(locs.rows[archived_loc].status, "active")
            self.assertTrue(
                any(
                    c.entity_type == "inventory_location"
                    and c.entity_key == str(archived_loc)
                    for c in tpl_res.value.changes
                )
            )

    async def test_apply_templates_is_idempotent(self) -> None:
        account_id = uuid7()
        owner_ctx = _ctx(account_id, uuid7(), owner=True)
        locs = _MemRepo()
        items = _MemItemRepo()
        moves = _MemMoveRepo()

        with (
            patch.object(catalog_cases, "dao_inventory_locations", locs),
            patch.object(catalog_cases, "dao_inventory_items", items),
            patch(
                "src.api.inventory.application.movement_cases.dao_inventory_movements",
                moves,
            ),
        ):
            first = await catalog_cases.apply_template_operation(
                None, owner_ctx, ApplyInventoryTemplatePayload(profiles=["general"])
            )
            self.assertIsInstance(first, Ok)
            assert isinstance(first, Ok)
            assert isinstance(first.value.state, ApplyInventoryTemplateResult)
            self.assertGreater(first.value.state.created_items, 15)
            self.assertGreaterEqual(first.value.state.created_locations, 3)

            instrument_items = [
                row
                for row in items.rows.values()
                if row.item_kind == "reusable_instrument"
            ]
            self.assertGreater(len(instrument_items), 0)
            self.assertTrue(all(row.current_qty == 1 for row in instrument_items))
            kardex_changes = [
                c for c in first.value.changes if c.entity_type == "inventory_movement"
            ]
            self.assertEqual(len(kardex_changes), len(instrument_items))
            self.assertTrue(
                all(
                    isinstance(c.state, InventoryMovementResponse)
                    and c.state.movement_kind == "purchase_in"
                    and c.state.qty_delta == 1
                    for c in kardex_changes
                )
            )

            second = await catalog_cases.apply_template_operation(
                None, owner_ctx, ApplyInventoryTemplatePayload(profiles=["general"])
            )
            self.assertIsInstance(second, Ok)
            assert isinstance(second, Ok)
            assert isinstance(second.value.state, ApplyInventoryTemplateResult)
            self.assertEqual(second.value.state.created_items, 0)
            self.assertEqual(
                second.value.state.skipped_existing_items,
                first.value.state.created_items,
            )


if __name__ == "__main__":
    unittest.main()
