import os
import unittest
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI", "postgresql+asyncpg://test:test@localhost:5432/test"
)
os.environ.setdefault("API_ENVIRONMENT", "test")

from fastapi.testclient import TestClient

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.inventory.domain.items import (
    InventoryLocationResponse,
    InventorySummaryResponse,
)
from src.api.inventory.infrastructure import inventory_api, restock_api
from src.application import app
from src.core import Err, Ok
from src.core.schema import PaginatedResponse


class InventoryApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_openapi_exposes_all_eleven_inventory_routes(self) -> None:
        schema = app.openapi()
        expected = {
            (
                "/v1/accounts/{account_id}/inventory/summary",
                "get",
            ): "getInventorySummary",
            (
                "/v1/accounts/{account_id}/inventory/locations",
                "get",
            ): "listInventoryLocations",
            (
                "/v1/accounts/{account_id}/inventory/suppliers",
                "get",
            ): "listInventorySuppliers",
            ("/v1/accounts/{account_id}/inventory/items", "get"): "listInventoryItems",
            (
                "/v1/accounts/{account_id}/inventory/items/{item_id}",
                "get",
            ): "getInventoryItem",
            (
                "/v1/accounts/{account_id}/inventory/items/{item_id}/movements",
                "get",
            ): "listInventoryItemMovements",
            (
                "/v1/accounts/{account_id}/inventory/templates",
                "get",
            ): "listInventoryTemplates",
            (
                "/v1/accounts/{account_id}/inventory/batches/expiring",
                "get",
            ): "listExpiringInventoryBatches",
            (
                "/v1/accounts/{account_id}/inventory/restock-suggestions",
                "get",
            ): "listInventoryRestockSuggestions",
            (
                "/v1/accounts/{account_id}/inventory/restock-orders",
                "get",
            ): "listInventoryRestockOrders",
            (
                "/v1/accounts/{account_id}/inventory/restock-orders/{order_id}",
                "get",
            ): "getInventoryRestockOrder",
            (
                "/v1/accounts/{account_id}/members/{user_id}/inventory-permissions",
                "get",
            ): "getMemberInventoryPermissions",
        }
        for (path, method), operation_id in expected.items():
            self.assertIn(path, schema["paths"])
            self.assertIn(method, schema["paths"][path])
            self.assertEqual(schema["paths"][path][method]["operationId"], operation_id)

        batch_props = set(
            schema["components"]["schemas"]["InventoryBatchResponse"]["properties"]
        )
        self.assertIn("quarantineReason", batch_props)

        summary_props = set(
            schema["components"]["schemas"]["InventorySummaryResponse"]["properties"]
        )
        self.assertEqual(
            summary_props,
            {
                "outOfStockCount",
                "lowStockCount",
                "expiring30DCount",
                "expiredCount",
                "activeItemsCount",
            },
        )

    def test_routes_map_ok_and_errors_to_expected_http_statuses(self) -> None:
        account_id = uuid7()
        item_id = uuid7()
        order_id = uuid7()
        now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

        async def _ok_summary(*_args, **_kwargs):
            return Ok(
                InventorySummaryResponse(
                    out_of_stock_count=1,
                    low_stock_count=2,
                    expiring_30d_count=3,
                    expired_count=0,
                    active_items_count=8,
                )
            )

        async def _denied(*_args, **_kwargs):
            return Err(AccessDenied())

        async def _invalid(*_args, **_kwargs):
            return Err(InvalidCredential())

        async def _missing(*_args, **_kwargs):
            return Err(AccountObjectNotFound())

        async def _ok_locations(*_args, **_kwargs):
            return Ok(
                PaginatedResponse[InventoryLocationResponse](
                    items=[
                        InventoryLocationResponse(
                            id=uuid7(),
                            account_id=account_id,
                            name="Depósito",
                            description=None,
                            status="active",
                            created_at=now,
                            updated_at=now,
                            version=1,
                        )
                    ],
                    total=1,
                )
            )

        with (
            patch.object(
                inventory_api, "get_inventory_summary", side_effect=_ok_summary
            ),
            patch.object(inventory_api, "list_locations", side_effect=_ok_locations),
            patch.object(inventory_api, "get_item", side_effect=_missing),
            patch.object(restock_api, "list_restock_suggestions", side_effect=_denied),
            patch.object(restock_api, "get_restock_order", side_effect=_invalid),
        ):
            r_summary = self.client.get(f"/v1/accounts/{account_id}/inventory/summary")
            self.assertEqual(r_summary.status_code, 200)
            self.assertEqual(r_summary.json()["outOfStockCount"], 1)

            r_locs = self.client.get(f"/v1/accounts/{account_id}/inventory/locations")
            self.assertEqual(r_locs.status_code, 200)
            self.assertEqual(r_locs.json()["total"], 1)
            self.assertEqual(r_locs.json()["items"][0]["name"], "Depósito")

            r_item = self.client.get(
                f"/v1/accounts/{account_id}/inventory/items/{item_id}"
            )
            self.assertEqual(r_item.status_code, 404)

            r_sug = self.client.get(
                f"/v1/accounts/{account_id}/inventory/restock-suggestions"
            )
            self.assertEqual(r_sug.status_code, 403)

            r_ord = self.client.get(
                f"/v1/accounts/{account_id}/inventory/restock-orders/{order_id}"
            )
            self.assertEqual(r_ord.status_code, 401)


if __name__ == "__main__":
    unittest.main()
