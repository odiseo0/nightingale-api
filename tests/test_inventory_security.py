import os
import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI", "postgresql+asyncpg://test:test@localhost:5432/test"
)
os.environ.setdefault("API_ENVIRONMENT", "test")

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    AuthenticatedActor,
    BillingPermissions,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    InventoryPermissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.domain.policies import (
    clinical_audiences,
    policy_allows,
    projection_audiences,
)
from src.api.authorization.domain.errors import AccessDenied
from src.api.inventory.application import (
    catalog_cases,
    cycle_count_cases,
    movement_cases,
    restock_cases,
    snapshot_cases,
)
from src.api.inventory.domain.items import (
    CreateInventoryItemPayload,
    CreateInventoryLocationPayload,
    InventoryItemQuery,
    UpdateInventoryLocationPayload,
)
from src.api.inventory.domain.movements import (
    RecordInventoryRestockInPayload,
    RecordInventoryUsagePayload,
    SetInventoryBatchQuarantinePayload,
    SubmitInventoryCycleCountPayload,
    UpdateInventoryInstrumentStatusPayload,
)
from src.api.inventory.domain.restock import MarkInventoryRestockOrderSentPayload
from src.api.inventory.repository import models as inventory_models
from src.application import app
from src.core import Err
from src.core.utils.utils import Empty


def _ctx(
    *, owner: bool = False, read: str = "none", use: str = "none", manage: str = "none"
) -> AccountContext:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    user_id = uuid7()
    return AccountContext(
        actor=AuthenticatedActor(user_id=user_id, device_id=uuid7(), token_id=uuid7()),
        account=AccountResponse(
            id=uuid7(),
            kind="independent",
            owner_user_id=user_id if owner else uuid7(),
            display_name="Clínica Seguridad",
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
        clinical_permissions=ClinicalPermissions(),
        billing_permissions=BillingPermissions(),
        clinical_document_permissions=ClinicalDocumentPermissions(),
        inventory_permissions=InventoryPermissions(
            inventory_read=read, inventory_use=use, inventory_manage=manage
        ),
    )


class _DummyTx:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *_args):
        return False


class InventorySecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_permission_matrix_and_revocation(self) -> None:
        item_id = uuid7()
        none_ctx = _ctx()
        read_ctx = _ctx(read="granted")
        use_ctx = _ctx(read="granted", use="granted")

        with (
            patch.object(catalog_cases, "transaction", return_value=_DummyTx()),
            patch.object(
                catalog_cases,
                "inventory_scope",
                new=AsyncMock(return_value=Err(AccessDenied())),
            ),
        ):
            res = await catalog_cases.list_items(
                None, "tok", none_ctx.account.id, InventoryItemQuery()
            )
            self.assertEqual(res, Err(AccessDenied()))

        # Read-only blocks both use & manage operations
        self.assertEqual(
            await movement_cases.apply_usage_operation(
                None, read_ctx, item_id, RecordInventoryUsagePayload(qty=1)
            ),
            Err(AccessDenied()),
        )
        self.assertEqual(
            await catalog_cases.apply_location_operation(
                None,
                read_ctx,
                "CreateInventoryLocation",
                uuid7(),
                0,
                CreateInventoryLocationPayload(name="Depósito"),
            ),
            Err(AccessDenied()),
        )

        # Use permission blocks manage actions while allowing cycle count/usage policy
        self.assertTrue(policy_allows(use_ctx, "RecordInventoryUsage"))
        self.assertTrue(policy_allows(use_ctx, "SubmitInventoryCycleCount"))
        self.assertFalse(policy_allows(use_ctx, "CreateInventoryItem"))
        self.assertEqual(
            await movement_cases.apply_restock_in_operation(
                None, use_ctx, item_id, RecordInventoryRestockInPayload(qty=2)
            ),
            Err(AccessDenied()),
        )
        self.assertEqual(
            await cycle_count_cases.apply_instrument_status_operation(
                None,
                use_ctx,
                item_id,
                1,
                UpdateInventoryInstrumentStatusPayload.model_validate(
                    {"instrumentStatus": "maintenance"}
                ),
            ),
            Err(AccessDenied()),
        )

        # Revocation removes snapshot visibility immediately
        self.assertEqual(await snapshot_cases.snapshot_inventory(None, none_ctx), [])

    async def test_cross_account_object_access_returns_uniform_not_found(self) -> None:
        ctx = _ctx(owner=True)
        foreign_id = uuid7()
        empty_get = AsyncMock(return_value=Empty)

        with (
            patch.object(catalog_cases.dao_inventory_items, "by_id", empty_get),
            patch.object(catalog_cases.dao_inventory_locations, "by_id", empty_get),
            patch.object(catalog_cases.dao_inventory_suppliers, "by_id", empty_get),
            patch.object(movement_cases.dao_inventory_batches, "by_id", empty_get),
            patch.object(
                restock_cases.dao_inventory_restock_orders, "by_id", empty_get
            ),
        ):
            r_loc = await catalog_cases.apply_location_operation(
                None,
                ctx,
                "UpdateInventoryLocation",
                foreign_id,
                1,
                UpdateInventoryLocationPayload(name="Ajeno"),
            )
            self.assertEqual(r_loc, Err(AccountObjectNotFound()))

            r_item_upd = await catalog_cases.apply_item_operation(
                None,
                ctx,
                "CreateInventoryItem",
                uuid7(),
                0,
                CreateInventoryItemPayload.model_validate(
                    {
                        "name": "Guantes",
                        "itemKind": "consumable",
                        "category": "ppe_biosafety",
                        "countingUnit": "box",
                        "locationId": foreign_id,
                    }
                ),
            )
            self.assertEqual(r_item_upd, Err(AccountObjectNotFound()))

            with patch.object(movement_cases.dao_inventory_items, "by_id", empty_get):
                r_use = await movement_cases.apply_usage_operation(
                    None, ctx, foreign_id, RecordInventoryUsagePayload(qty=1)
                )
                self.assertEqual(r_use, Err(AccountObjectNotFound()))

            r_batch = await movement_cases.apply_batch_quarantine_operation(
                None,
                ctx,
                foreign_id,
                1,
                SetInventoryBatchQuarantinePayload(quarantined=True),
            )
            self.assertEqual(r_batch, Err(AccountObjectNotFound()))

            with patch.object(
                cycle_count_cases.dao_inventory_items,
                "by_ids_for_update",
                new=AsyncMock(return_value=[]),
            ):
                r_cnt = await cycle_count_cases.apply_cycle_count_operation(
                    None,
                    ctx,
                    SubmitInventoryCycleCountPayload(
                        entries=[{"itemId": foreign_id, "countedQty": 1}],
                    ),
                )
                self.assertEqual(r_cnt, Err(AccountObjectNotFound()))

            r_ord = await restock_cases.apply_restock_order_operation(
                None,
                ctx,
                "MarkInventoryRestockOrderSent",
                foreign_id,
                1,
                MarkInventoryRestockOrderSentPayload(),
            )
            self.assertEqual(r_ord, Err(AccountObjectNotFound()))

    def test_no_clinical_or_public_patient_hub_leakage(self) -> None:
        # 1. No public/patient route touches inventory
        paths = list(app.openapi()["paths"].keys())
        for path in paths:
            if "inventory" in path:
                self.assertTrue(
                    path.startswith("/v1/accounts/{account_id}/inventory")
                    or path
                    == "/v1/accounts/{account_id}/members/{user_id}/inventory-permissions",
                    f"Unexpected inventory path: {path}",
                )
                self.assertNotIn("/public/", path)
                self.assertNotIn("/patient/", path)

        # 2. Inventory models contain zero patient_id/encounter_id/charge_id columns
        forbidden = {"patient_id", "encounter_id", "charge_id", "clinical_record_id"}
        for name in (
            "InventoryLocation",
            "InventorySupplier",
            "InventoryItem",
            "InventoryBatch",
            "InventoryMovement",
            "InventoryRestockOrder",
            "InventoryRestockOrderItem",
        ):
            model = getattr(inventory_models, name)
            cols = {col.name for col in model.__table__.columns}
            self.assertEqual(cols & forbidden, set())

        # 3. Closed inventory audience is independent from clinical sections & billing
        audiences = projection_audiences()
        for entity in (
            "inventory_location",
            "inventory_supplier",
            "inventory_item",
            "inventory_batch",
            "inventory_movement",
            "inventory_restock_order",
        ):
            self.assertEqual(audiences[entity], ("inventory",))
        self.assertNotIn("inventory", clinical_audiences())


if __name__ == "__main__":
    unittest.main()
