import unittest
from types import SimpleNamespace

from src.api.accounts.domain.accounts import (
    BillingPermissions,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    InventoryPermissions,
    normalize_inventory_permissions,
)
from src.api.accounts.domain.policies import (
    inventory_permission_values,
    policy_allows,
    projection_allowed,
    projection_audiences,
    published_actions,
    scope_changes,
)


class InventoryPermissionsTests(unittest.TestCase):
    def _context(
        self,
        *,
        owner: bool = False,
        account_status: str = "active",
        device_status: str | None = "active",
        inventory_permissions: InventoryPermissions | None = None,
        clinical_permissions: ClinicalPermissions | None = None,
        billing_permissions: BillingPermissions | None = None,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            owner=owner,
            account=SimpleNamespace(status=account_status),
            device_status=device_status,
            clinical_permissions=clinical_permissions or ClinicalPermissions(),
            billing_permissions=billing_permissions or BillingPermissions(),
            clinical_document_permissions=ClinicalDocumentPermissions(),
            inventory_permissions=inventory_permissions or InventoryPermissions(),
        )

    def test_defaults_grant_nothing_to_assistants(self) -> None:
        perms = InventoryPermissions()
        self.assertEqual(perms.inventory_read, "none")
        self.assertEqual(perms.inventory_use, "none")
        self.assertEqual(perms.inventory_manage, "none")
        self.assertFalse(perms.granted("inventory_read"))
        self.assertFalse(perms.granted("inventory_use"))
        self.assertFalse(perms.granted("inventory_manage"))

    def test_hierarchical_grants_and_normalization(self) -> None:
        manage_only = InventoryPermissions(inventory_manage="granted")
        self.assertTrue(manage_only.granted("inventory_read"))
        self.assertTrue(manage_only.granted("inventory_use"))
        self.assertTrue(manage_only.granted("inventory_manage"))

        normalized = normalize_inventory_permissions(manage_only)
        self.assertEqual(normalized.inventory_read, "granted")
        self.assertEqual(normalized.inventory_use, "granted")
        self.assertEqual(normalized.inventory_manage, "granted")

        use_only = normalize_inventory_permissions(
            InventoryPermissions(inventory_use="granted")
        )
        self.assertEqual(use_only.inventory_read, "granted")
        self.assertEqual(use_only.inventory_use, "granted")
        self.assertEqual(use_only.inventory_manage, "none")

    def test_set_member_inventory_permissions_is_owner_only_and_changes_scope(
        self,
    ) -> None:
        self.assertTrue(scope_changes("SetMemberInventoryPermissions"))
        self.assertTrue(
            policy_allows(self._context(owner=True), "SetMemberInventoryPermissions")
        )
        self.assertIn(
            "SetMemberInventoryPermissions",
            published_actions(self._context(owner=True)),
        )
        full_assistant = InventoryPermissions(
            inventory_read="granted",
            inventory_use="granted",
            inventory_manage="granted",
        )
        self.assertFalse(
            policy_allows(
                self._context(owner=False, inventory_permissions=full_assistant),
                "SetMemberInventoryPermissions",
            )
        )
        self.assertFalse(
            policy_allows(
                self._context(owner=True, device_status="revoked"),
                "SetMemberInventoryPermissions",
            )
        )
        self.assertFalse(
            policy_allows(
                self._context(owner=True, account_status="inactive"),
                "SetMemberInventoryPermissions",
            )
        )

    def test_closed_inventory_projection_audience_isolates_clinical_and_billing(
        self,
    ) -> None:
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
            self.assertFalse(
                projection_allowed(
                    entity,
                    None,
                    False,
                    ["encounters", "specialty_templates"],
                    billing=True,
                    clinical_documents=True,
                    inventory=False,
                )
            )
            self.assertFalse(
                projection_allowed(entity, "members", True, [], inventory=True)
            )
            self.assertFalse(
                projection_allowed(
                    entity, "billing", True, [], billing=True, inventory=True
                )
            )
            self.assertTrue(
                projection_allowed(entity, "inventory", False, [], inventory=True)
            )
            self.assertTrue(projection_allowed(entity, None, True, [], inventory=False))

    def test_inventory_permission_values_mapping(self) -> None:
        perms = InventoryPermissions(
            inventory_read="granted",
            inventory_use="granted",
            inventory_manage="none",
        )
        self.assertEqual(
            inventory_permission_values(perms),
            {
                "inventory_read_access": "granted",
                "inventory_use_access": "granted",
                "inventory_manage_access": "none",
            },
        )


if __name__ == "__main__":
    unittest.main()
