import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid7

from pydantic import ValidationError

from src.api.inventory.domain.items import (
    CreateInventoryItemPayload,
    CreateInventorySupplierPayload,
    UpdateInventoryItemPayload,
    classify_expiry_band,
    compute_stock_status,
    compute_suggested_reorder_qty,
)
from src.api.inventory.domain.movements import (
    FefoBatchSlice,
    SubmitInventoryCycleCountPayload,
    compute_cycle_count_delta,
    plan_fefo_deduction,
)
from src.api.inventory.domain.restock import (
    CreateInventoryRestockOrderPayload,
    ReceiveInventoryRestockOrderPayload,
)
from src.api.inventory.domain.templates import (
    STARTER_TEMPLATES,
    templates_for_profiles,
)


class InventoryDomainTests(unittest.TestCase):
    def test_stock_status_and_suggested_reorder_qty(self) -> None:
        self.assertEqual(compute_stock_status(0, 2), "out_of_stock")
        self.assertEqual(compute_stock_status(2, 2), "low_stock")
        self.assertEqual(compute_stock_status(3, 2), "ok")
        self.assertEqual(compute_suggested_reorder_qty(3, 2, 6), 0)
        self.assertEqual(compute_suggested_reorder_qty(2, 2, 6), 4)
        self.assertEqual(compute_suggested_reorder_qty(0, 2, 6), 6)

    def test_classify_expiry_band_boundaries(self) -> None:
        today = date(2026, 12, 16)
        self.assertEqual(classify_expiry_band(date(2026, 12, 15), today), "expired")
        self.assertEqual(
            classify_expiry_band(date(2026, 12, 16), today), "expiring_30d"
        )
        self.assertEqual(classify_expiry_band(date(2027, 1, 15), today), "expiring_30d")
        self.assertEqual(classify_expiry_band(date(2027, 1, 16), today), "expiring_60d")
        self.assertEqual(classify_expiry_band(date(2027, 2, 14), today), "expiring_60d")
        self.assertEqual(classify_expiry_band(date(2027, 2, 15), today), "expiring_90d")
        self.assertEqual(classify_expiry_band(date(2027, 3, 16), today), "expiring_90d")
        self.assertEqual(classify_expiry_band(date(2027, 3, 17), today), "valid")

    def test_plan_fefo_deduction_orders_earliest_expiry_and_excludes_expired_or_quarantined(
        self,
    ) -> None:
        today = date(2026, 12, 16)
        b_expired = uuid7()
        b_quarantined = uuid7()
        b_soon = uuid7()
        b_later = uuid7()

        batches = [
            FefoBatchSlice(b_later, date(2027, 6, 1), 10, "active"),
            FefoBatchSlice(b_expired, date(2026, 12, 1), 5, "active"),
            FefoBatchSlice(b_quarantined, date(2026, 12, 20), 5, "quarantined"),
            FefoBatchSlice(b_soon, date(2027, 1, 10), 2, "active"),
        ]
        self.assertEqual(
            plan_fefo_deduction(batches, 4, today),
            [(b_soon, 2), (b_later, 2)],
        )
        self.assertIsNone(plan_fefo_deduction(batches, 13, today))

    def test_cycle_count_delta_and_duplicate_guards(self) -> None:
        self.assertEqual(compute_cycle_count_delta(5, 3), -2)
        self.assertEqual(compute_cycle_count_delta(5, 8), 3)
        self.assertEqual(compute_cycle_count_delta(5, 5), 0)
        dup_id = uuid7()
        with self.assertRaises(ValidationError):
            SubmitInventoryCycleCountPayload(
                entries=[
                    {"itemId": dup_id, "countedQty": 2},
                    {"itemId": dup_id, "countedQty": 3},
                ]
            )

    def test_item_and_supplier_validation_rules(self) -> None:
        # Reusable instrument auto-defaults operational status; consumables reject instrument fields
        inst = CreateInventoryItemPayload.model_validate(
            {
                "name": "Mango de bisturí #3",
                "itemKind": "reusable_instrument",
                "category": "reusable_instruments",
                "countingUnit": "unit",
                "initialQty": 2,
                "minStock": 2,
                "parLevel": 2,
            }
        )
        self.assertEqual(inst.instrument_status, "operational")

        with self.assertRaises(ValidationError):
            CreateInventoryItemPayload.model_validate(
                {
                    "name": "Guantes M",
                    "itemKind": "consumable",
                    "category": "ppe_biosafety",
                    "countingUnit": "box",
                    "minStock": 5,
                    "parLevel": 3,
                }
            )

        with self.assertRaises(ValidationError):
            CreateInventoryItemPayload.model_validate(
                {
                    "name": "Guantes M",
                    "itemKind": "consumable",
                    "category": "ppe_biosafety",
                    "countingUnit": "box",
                    "instrumentStatus": "operational",
                }
            )

        with self.assertRaises(ValidationError):
            CreateInventoryItemPayload.model_validate(
                {
                    "name": "Guantes M",
                    "itemKind": "consumable",
                    "category": "ppe_biosafety",
                    "countingUnit": "box",
                    "lastUnitCost": Decimal("12.50"),
                }
            )

        with self.assertRaises(ValidationError):
            CreateInventorySupplierPayload.model_validate(
                {"name": "MedSupply", "phoneCode": "+58"}
            )

        with self.assertRaises(ValidationError):
            UpdateInventoryItemPayload()

    def test_restock_order_payload_guards(self) -> None:
        item_id = uuid7()
        with self.assertRaises(ValidationError):
            CreateInventoryRestockOrderPayload(
                lines=[
                    {"itemId": item_id, "requestedQty": 2},
                    {"itemId": item_id, "requestedQty": 4},
                ]
            )
        with self.assertRaises(ValidationError):
            ReceiveInventoryRestockOrderPayload(
                lines=[
                    {"itemId": item_id, "receivedQty": 2, "batchCode": "L01"},
                ]
            )

    def test_starter_templates_are_unique_and_valid(self) -> None:
        codes = [item.template_item_code for item in STARTER_TEMPLATES]
        self.assertEqual(len(codes), len(set(codes)))
        for profile in ("general", "pediatrics", "dentistry"):
            items = templates_for_profiles([profile])
            self.assertGreaterEqual(len(items), 10)
            for item in items:
                self.assertGreaterEqual(item.default_par_level, item.default_min_stock)


if __name__ == "__main__":
    unittest.main()
