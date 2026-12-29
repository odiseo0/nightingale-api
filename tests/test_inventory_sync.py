import os
import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI", "postgresql+asyncpg://test:test@localhost:5432/test"
)

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    AuthenticatedActor,
    BillingPermissions,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    InventoryPermissions,
)
from src.api.accounts.domain.policies import (
    operation_policies,
    policy_allows,
    projection_allowed,
)
from src.api.inventory.application import dispatch_cases, snapshot_cases
from src.api.inventory.domain.items import CreateInventoryLocationPayload
from src.api.sync.domain.operations import INVENTORY_SCHEMAS, OperationEnvelope
from src.core import Ok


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
            display_name="Clínica Demo",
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


class InventorySyncTests(unittest.IsolatedAsyncioTestCase):
    def test_inventory_schemas_and_policies_stay_aligned(self) -> None:
        policies = operation_policies()
        self.assertEqual(len(INVENTORY_SCHEMAS), 21)
        for action in INVENTORY_SCHEMAS:
            self.assertIn(action, policies)
            self.assertEqual(policies[action].object_rule, "inventory")
            expected_perm = (
                "inventory_use"
                if action in ("RecordInventoryUsage", "SubmitInventoryCycleCount")
                else "inventory_manage"
            )
            self.assertEqual(policies[action].inventory, expected_perm)
            self.assertFalse(policy_allows(_ctx(read="granted"), action))
            self.assertTrue(
                policy_allows(_ctx(use="granted", manage="granted"), action)
            )
            self.assertTrue(policy_allows(_ctx(owner=True), action))

    def test_operation_envelope_validates_inventory_payloads_and_rejects_extra_fields(
        self,
    ) -> None:
        env = OperationEnvelope.model_validate(
            {
                "operationId": uuid7(),
                "contractVersion": 1,
                "action": "CreateInventoryLocation",
                "entityKey": uuid7(),
                "expectedVersion": 0,
                "payload": {"name": "Depósito"},
            }
        )
        self.assertIsInstance(env.validated_payload(), CreateInventoryLocationPayload)

        bad_env = OperationEnvelope.model_validate(
            {
                "operationId": uuid7(),
                "contractVersion": 1,
                "action": "RecordInventoryUsage",
                "entityKey": uuid7(),
                "expectedVersion": 1,
                "payload": {"qty": 1, "unexpected": True},
            }
        )
        self.assertIsNone(bad_env.validated_payload())

    async def test_dispatch_routes_every_action_group(self) -> None:
        ctx = _ctx(owner=True)
        op_id = uuid7()
        with (
            patch.object(
                dispatch_cases,
                "apply_location_operation",
                new=AsyncMock(return_value=Ok("loc")),
            ) as loc,
            patch.object(
                dispatch_cases,
                "apply_usage_operation",
                new=AsyncMock(return_value=Ok("use")),
            ) as use,
            patch.object(
                dispatch_cases,
                "apply_cycle_count_operation",
                new=AsyncMock(return_value=Ok("cnt")),
            ) as cnt,
            patch.object(
                dispatch_cases,
                "apply_restock_order_operation",
                new=AsyncMock(return_value=Ok("ord")),
            ) as ord_fn,
        ):
            self.assertEqual(
                await dispatch_cases.apply_inventory_operation(
                    None, ctx, "CreateInventoryLocation", uuid7(), 0, None, op_id
                ),
                Ok("loc"),
            )
            loc.assert_awaited_once()
            self.assertEqual(
                await dispatch_cases.apply_inventory_operation(
                    None, ctx, "RecordInventoryUsage", uuid7(), 1, None, op_id
                ),
                Ok("use"),
            )
            use.assert_awaited_once()
            self.assertEqual(
                await dispatch_cases.apply_inventory_operation(
                    None, ctx, "SubmitInventoryCycleCount", uuid7(), 0, None, op_id
                ),
                Ok("cnt"),
            )
            cnt.assert_awaited_once()
            self.assertEqual(
                await dispatch_cases.apply_inventory_operation(
                    None, ctx, "ReceiveInventoryRestockOrder", uuid7(), 2, None, op_id
                ),
                Ok("ord"),
            )
            ord_fn.assert_awaited_once()

    async def test_snapshot_inventory_gates_by_permission_and_projects_six_types(
        self,
    ) -> None:
        no_perm = _ctx()
        self.assertEqual(await snapshot_cases.snapshot_inventory(None, no_perm), [])

        ctx = _ctx(read="granted")
        acc = ctx.account.id
        now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
        loc_id = uuid7()
        sup_id = uuid7()
        item_id = uuid7()
        batch_id = uuid7()
        move_id = uuid7()
        order_id = uuid7()

        loc = SimpleNamespace(
            id=loc_id,
            account_id=acc,
            name="Depósito",
            description=None,
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )
        sup = SimpleNamespace(
            id=sup_id,
            account_id=acc,
            name="MedSupply",
            phone_code=None,
            phone=None,
            email=None,
            notes=None,
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )
        item = SimpleNamespace(
            id=item_id,
            account_id=acc,
            name="Alcohol",
            sku=None,
            template_item_code=None,
            item_kind="expirable_consumable",
            category="ppe_biosafety",
            counting_unit="bottle",
            pack_size_note=None,
            location_id=loc_id,
            preferred_supplier_id=sup_id,
            current_qty=3,
            min_stock=1,
            par_level=5,
            instrument_status=None,
            maintenance_notes=None,
            next_maintenance_date=None,
            last_unit_cost=None,
            cost_currency=None,
            notes=None,
            status="active",
            created_at=now,
            updated_at=now,
            date_added=now,
            date_updated=now,
            version=1,
        )
        batch = SimpleNamespace(
            id=batch_id,
            account_id=acc,
            item_id=item_id,
            batch_code="L1",
            expires_at=date(2027, 6, 1),
            qty_remaining=3,
            status="active",
            date_added=now,
            date_updated=now,
            version=1,
        )
        move = SimpleNamespace(
            id=move_id,
            account_id=acc,
            item_id=item_id,
            batch_id=batch_id,
            restock_order_id=None,
            movement_kind="purchase_in",
            qty_delta=3,
            qty_before=0,
            qty_after=3,
            unit_cost=None,
            cost_currency=None,
            reason="Inicial",
            actor_user_id=ctx.actor.user_id,
            operation_id=uuid7(),
            occurred_at=now,
            created_at=now,
            date_added=now,
        )
        order = SimpleNamespace(
            id=order_id,
            account_id=acc,
            supplier_id=sup_id,
            status="draft",
            notes=None,
            ordered_at=None,
            received_at=None,
            created_by_user_id=ctx.actor.user_id,
            created_at=now,
            updated_at=now,
            date_added=now,
            date_updated=now,
            version=1,
        )
        line = SimpleNamespace(
            id=uuid7(),
            account_id=acc,
            order_id=order_id,
            item_id=item_id,
            requested_qty=2,
            received_qty=0,
            unit_cost=None,
            cost_currency=None,
            batch_code=None,
            expires_at=None,
        )

        with (
            patch.object(
                snapshot_cases.dao_inventory_locations,
                "all_for_account",
                new=AsyncMock(return_value=[loc]),
            ),
            patch.object(
                snapshot_cases.dao_inventory_suppliers,
                "all_for_account",
                new=AsyncMock(return_value=[sup]),
            ),
            patch.object(
                snapshot_cases.dao_inventory_items,
                "all_for_account",
                new=AsyncMock(return_value=[item]),
            ),
            patch.object(
                snapshot_cases.dao_inventory_batches,
                "all_for_account",
                new=AsyncMock(return_value=[batch]),
            ),
            patch.object(
                snapshot_cases.dao_inventory_movements,
                "all_for_account",
                new=AsyncMock(return_value=[move]),
            ),
            patch.object(
                snapshot_cases.dao_inventory_restock_orders,
                "all_for_account",
                new=AsyncMock(return_value=[order]),
            ),
            patch.object(
                snapshot_cases.dao_inventory_restock_order_items,
                "all_for_account",
                new=AsyncMock(return_value=[line]),
            ),
        ):
            result = await snapshot_cases.snapshot_inventory(
                None, ctx, date(2026, 12, 16)
            )
            self.assertEqual(
                [item.entity_type for item in result],
                [
                    "inventory_location",
                    "inventory_supplier",
                    "inventory_item",
                    "inventory_batch",
                    "inventory_movement",
                    "inventory_restock_order",
                ],
            )
            self.assertFalse(
                projection_allowed(
                    "inventory_item", "inventory", False, [], inventory=False
                )
            )
            self.assertTrue(
                projection_allowed(
                    "inventory_item", "inventory", False, [], inventory=True
                )
            )


if __name__ == "__main__":
    unittest.main()
