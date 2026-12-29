import importlib.util
import os
import unittest
from pathlib import Path

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://test:test@localhost:5432/test",
)

from src.api.inventory.repository.dao import dao_inventory_movements
from src.api.inventory.repository.models import (
    InventoryBatch,
    InventoryItem,
    InventoryLocation,
    InventoryMovement,
    InventoryRestockOrder,
    InventoryRestockOrderItem,
    InventorySupplier,
)
from src.core.db import DAOError
from src.core.db.model import Base

ROOT = Path(__file__).resolve().parents[1]


class InventoryRepositoryTests(unittest.TestCase):
    def test_models_registered_with_short_check_names_and_account_isolation(
        self,
    ) -> None:
        models = (
            InventoryLocation,
            InventorySupplier,
            InventoryItem,
            InventoryBatch,
            InventoryMovement,
            InventoryRestockOrder,
            InventoryRestockOrderItem,
        )
        for model in models:
            table = Base.metadata.tables[f"nightingale.{model.__tablename__}"]
            self.assertIn("account_id", table.c)
            for constraint in table.constraints:
                if constraint.name:
                    self.assertLessEqual(
                        len(constraint.name),
                        63,
                        f"Constraint name too long: {constraint.name}",
                    )

    def test_kardex_dao_rejects_update_and_delete(self) -> None:
        import asyncio

        self.assertTrue(hasattr(dao_inventory_movements, "append"))
        self.assertTrue(hasattr(dao_inventory_movements, "page_for_item"))
        with self.assertRaises(DAOError):
            asyncio.run(dao_inventory_movements.update(None, None, {}))
        with self.assertRaises(DAOError):
            asyncio.run(dao_inventory_movements.delete(None, None))
        with self.assertRaises(DAOError):
            asyncio.run(dao_inventory_movements.delete_many(None, []))

    def test_migration_chains_from_20261216_01_and_is_reversible(self) -> None:
        path = ROOT / "migrations/versions/20261216_02_practice_inventory.py"
        spec = importlib.util.spec_from_file_location("mig_inv", path)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.revision, "20261216_02")
        self.assertEqual(module.down_revision, "20261216_01")
        self.assertTrue(callable(module.upgrade))
        self.assertTrue(callable(module.downgrade))


if __name__ == "__main__":
    unittest.main()
