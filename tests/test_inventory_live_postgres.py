from __future__ import annotations

import asyncio
import os
import runpy
import subprocess
import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid7

import asyncpg
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

ROOT = Path(__file__).resolve().parent.parent
PG_HOST = os.environ.get("NIGHTINGALE_PG_HOST", "127.0.0.1")
PG_PORT = int(runpy.run_path(str(ROOT / "test-support/persistence/check.py"))["PORT"])
PG_SUPERUSER = os.environ.get("NIGHTINGALE_PG_SUPERUSER", "nightingale_fixture")
PG_SUPERPASS = os.environ.get("NIGHTINGALE_PG_SUPERPASS", "Fixture-postgres-only-2026!")
PG_MIGRATOR = os.environ.get("NIGHTINGALE_PG_MIGRATOR", "nightingale_migrator")
PG_MIGRATOR_PASS = os.environ.get(
    "NIGHTINGALE_PG_MIGRATOR_PASS", "Fixture-migrator-2026!"
)
PG_APP = os.environ.get("NIGHTINGALE_PG_APP", "nightingale_app")
PG_APP_PASS = os.environ.get("NIGHTINGALE_PG_APP_PASS", "Fixture-app-2026!")

os.environ.setdefault(
    "API_SYNC_SIGNING_KEY",
    "fixture-local-dev-sync-signing-key-only-2026",
)
os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    f"postgresql+asyncpg://{PG_APP}:{PG_APP_PASS}@{PG_HOST}:{PG_PORT}/postgres",
)

from src.api.accounts.application.management_cases import (
    get_member_inventory_permissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.repository.models import (
    Account,
    AccountDeviceAccess,
    AccountMembership,
    AccountProfessional,
    Professional,
)
from src.api.authorization.repository.models import AppUser, Device, DeviceToken
from src.api.inventory.repository.models import (
    InventoryBatch,
    InventoryItem,
    InventoryMovement,
    InventoryRestockOrderItem,
)
from src.api.sync.application import download_cases, snapshot_cases
from src.api.sync.application.download_cases import read_changes
from src.api.sync.application.operations_cases import accept_operation
from src.api.sync.application.snapshot_cases import create_snapshot, snapshot_page
from src.api.sync.domain.downloads import SnapshotRequest
from src.api.sync.domain.operations import OperationEnvelope
from src.api.sync.repository.models import AccountSyncHead, ChangeLog
from src.core import Err, Ok
from src.core.schema import PageQuery
from src.core.services.device_tokens import issue_token


async def _admin_connect(database: str = "postgres") -> asyncpg.Connection:
    return await asyncpg.connect(
        host=PG_HOST,
        port=PG_PORT,
        user=PG_SUPERUSER,
        password=PG_SUPERPASS,
        database=database,
    )


def _run_alembic(uri: str, *args: str) -> None:
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URI"] = uri
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"alembic {' '.join(args)} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )


def _envelope(
    action: str,
    entity_key: UUID | str,
    expected_version: int,
    payload: dict[str, object] | None = None,
) -> OperationEnvelope:
    return OperationEnvelope.model_validate(
        {
            "operationId": str(uuid7()),
            "contractVersion": 1,
            "action": action,
            "entityKey": str(entity_key),
            "expectedVersion": expected_version,
            "payload": payload if payload is not None else {},
            "dependsOn": [],
        }
    )


class InventoryLivePostgresTests(unittest.IsolatedAsyncioTestCase):
    temp_db: str = ""
    app_uri: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_db = f"nightingale_inv_test_{uuid7().hex[:12]}"
        migrator_uri = f"postgresql+asyncpg://{PG_MIGRATOR}:{PG_MIGRATOR_PASS}@{PG_HOST}:{PG_PORT}/{cls.temp_db}"
        cls.app_uri = f"postgresql+asyncpg://{PG_APP}:{PG_APP_PASS}@{PG_HOST}:{PG_PORT}/{cls.temp_db}"

        async def _create_db() -> None:
            conn = await _admin_connect("postgres")
            try:
                await conn.execute(
                    f'CREATE DATABASE "{cls.temp_db}" OWNER "{PG_MIGRATOR}"'
                )
                await conn.execute(
                    f'GRANT CONNECT ON DATABASE "{cls.temp_db}" TO nightingale_runtime'
                )
                await conn.execute(
                    f'ALTER DATABASE "{cls.temp_db}" SET search_path = nightingale, public'
                )
            finally:
                await conn.close()

        asyncio.run(_create_db())
        _run_alembic(migrator_uri, "upgrade", "head")
        _run_alembic(migrator_uri, "downgrade", "20261216_01")
        _run_alembic(migrator_uri, "upgrade", "head")

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls.temp_db:
            return

        async def _drop_db() -> None:
            conn = await _admin_connect("postgres")
            try:
                await conn.execute(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = $1 AND pid <> pg_backend_pid()
                    """,
                    cls.temp_db,
                )
                await conn.execute(f'DROP DATABASE IF EXISTS "{cls.temp_db}"')
            finally:
                await conn.close()

        asyncio.run(_drop_db())

    def _engine_and_maker(self) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
        engine = create_async_engine(self.app_uri, pool_pre_ping=True)
        return engine, async_sessionmaker(engine, expire_on_commit=False)

    async def _seed_practice(
        self,
        maker: async_sessionmaker[AsyncSession],
        *,
        with_assistant: bool = False,
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        owner_id = uuid7()
        owner_device_id = uuid7()
        owner_prof_id = uuid7()
        other_prof_id = uuid7()
        token_id, owner_cred, secret_hash = issue_token()

        account_id = uuid7()
        other_account_id = uuid7()
        other_owner_id = uuid7()
        other_device_id = uuid7()
        other_token_id, other_cred, other_hash = issue_token()

        assistant_id = uuid7()
        assistant_device_id = uuid7()
        asst_token_id, assistant_cred, asst_hash = issue_token()

        async with maker() as db, db.begin():
            users = [
                AppUser(
                    id=owner_id,
                    oidc_issuer="https://test.local/realm",
                    oidc_subject=f"sub-{owner_id}",
                    display_name="Dra. Owner",
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
                AppUser(
                    id=other_owner_id,
                    oidc_issuer="https://test.local/realm",
                    oidc_subject=f"sub-{other_owner_id}",
                    display_name="Otro Owner",
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
            ]
            if with_assistant:
                users.append(
                    AppUser(
                        id=assistant_id,
                        oidc_issuer="https://test.local/realm",
                        oidc_subject=f"sub-{assistant_id}",
                        display_name="Asistente",
                        status="active",
                        date_added=now,
                        date_updated=now,
                    )
                )
            db.add_all(users)
            await db.flush()

            parents = [
                Device(
                    id=owner_device_id,
                    user_id=owner_id,
                    display_name="Owner PC",
                    status="active",
                    client_version="1.0.0",
                    local_schema_version=29,
                    date_added=now,
                    date_updated=now,
                ),
                Account(
                    id=account_id,
                    kind="independent",
                    owner_user_id=owner_id,
                    display_name="Consultorio Test",
                    time_zone="America/Caracas",
                    location_name="Consultorio Central",
                    location_address="Av. 1",
                    location_country="VE",
                    location_state="Miranda",
                    location_city="Caracas",
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
                Professional(
                    id=owner_prof_id,
                    user_id=owner_id,
                    public_name="Dra. Owner",
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
                Device(
                    id=other_device_id,
                    user_id=other_owner_id,
                    display_name="Otro PC",
                    status="active",
                    client_version="1.0.0",
                    local_schema_version=29,
                    date_added=now,
                    date_updated=now,
                ),
                Account(
                    id=other_account_id,
                    kind="independent",
                    owner_user_id=other_owner_id,
                    display_name="Otro Consultorio",
                    time_zone="America/Caracas",
                    location_name="Otro",
                    location_address="Av. 2",
                    location_country="VE",
                    location_state="Miranda",
                    location_city="Caracas",
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
                Professional(
                    id=other_prof_id,
                    user_id=other_owner_id,
                    public_name="Dr. Otro",
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
            ]
            if with_assistant:
                parents.append(
                    Device(
                        id=assistant_device_id,
                        user_id=assistant_id,
                        display_name="Assistant PC",
                        status="active",
                        client_version="1.0.0",
                        local_schema_version=29,
                        date_added=now,
                        date_updated=now,
                    )
                )
            db.add_all(parents)
            await db.flush()

            children = [
                DeviceToken(
                    id=token_id,
                    device_id=owner_device_id,
                    user_id=owner_id,
                    secret_hash=secret_hash,
                    date_added=now,
                ),
                AccountSyncHead(
                    account_id=account_id,
                    date_added=now,
                    date_updated=now,
                ),
                AccountMembership(
                    account_id=account_id,
                    user_id=owner_id,
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
                DeviceToken(
                    id=other_token_id,
                    device_id=other_device_id,
                    user_id=other_owner_id,
                    secret_hash=other_hash,
                    date_added=now,
                ),
                AccountSyncHead(
                    account_id=other_account_id,
                    date_added=now,
                    date_updated=now,
                ),
                AccountMembership(
                    account_id=other_account_id,
                    user_id=other_owner_id,
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
            ]
            if with_assistant:
                children.extend(
                    [
                        DeviceToken(
                            id=asst_token_id,
                            device_id=assistant_device_id,
                            user_id=assistant_id,
                            secret_hash=asst_hash,
                            date_added=now,
                        ),
                        AccountMembership(
                            account_id=account_id,
                            user_id=assistant_id,
                            status="active",
                            date_added=now,
                            date_updated=now,
                        ),
                    ]
                )
            db.add_all(children)
            await db.flush()

            accesses = [
                AccountDeviceAccess(
                    account_id=account_id,
                    device_id=owner_device_id,
                    user_id=owner_id,
                    status="active",
                    created_by_user_id=owner_id,
                    changed_by_user_id=owner_id,
                    date_added=now,
                    date_updated=now,
                ),
                AccountProfessional(
                    account_id=account_id,
                    professional_id=owner_prof_id,
                    user_id=owner_id,
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
                AccountDeviceAccess(
                    account_id=other_account_id,
                    device_id=other_device_id,
                    user_id=other_owner_id,
                    status="active",
                    created_by_user_id=other_owner_id,
                    changed_by_user_id=other_owner_id,
                    date_added=now,
                    date_updated=now,
                ),
                AccountProfessional(
                    account_id=other_account_id,
                    professional_id=other_prof_id,
                    user_id=other_owner_id,
                    status="active",
                    date_added=now,
                    date_updated=now,
                ),
            ]
            if with_assistant:
                accesses.append(
                    AccountDeviceAccess(
                        account_id=account_id,
                        device_id=assistant_device_id,
                        user_id=assistant_id,
                        status="active",
                        created_by_user_id=owner_id,
                        changed_by_user_id=owner_id,
                        date_added=now,
                        date_updated=now,
                    )
                )
            db.add_all(accesses)

        return {
            "owner_id": owner_id,
            "owner_device_id": owner_device_id,
            "owner_cred": owner_cred,
            "account_id": account_id,
            "other_owner_id": other_owner_id,
            "other_device_id": other_device_id,
            "other_cred": other_cred,
            "other_account_id": other_account_id,
            "assistant_id": assistant_id,
            "assistant_device_id": assistant_device_id,
            "assistant_cred": assistant_cred,
        }

    async def _op(
        self,
        maker: async_sessionmaker[AsyncSession],
        cred: str,
        account_id: UUID,
        device_id: UUID,
        action: str,
        entity_key: UUID | str,
        expected_version: int,
        payload: dict[str, object] | None = None,
    ):
        async with maker() as db:
            res = await accept_operation(
                db,
                cred,
                account_id,
                _envelope(action, entity_key, expected_version, payload),
                uuid7(),
            )
            return res

    async def test_catalog_changelog_audience_restock_delete_grant_and_kardex_immutability(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker()
        try:
            ctx = await self._seed_practice(maker)
            acc = ctx["account_id"]
            dev = ctx["owner_device_id"]
            cred = ctx["owner_cred"]
            other_acc = ctx["other_account_id"]
            other_dev = ctx["other_device_id"]
            other_cred = ctx["other_cred"]

            loc_id = uuid7()
            sup_id = uuid7()
            tray_item_id = uuid7()
            exp_item_id = uuid7()
            other_item_id = uuid7()
            order_id = uuid7()

            assert (
                isinstance(acc, UUID)
                and isinstance(dev, UUID)
                and isinstance(cred, str)
            )
            assert (
                isinstance(other_acc, UUID)
                and isinstance(other_dev, UUID)
                and isinstance(other_cred, str)
            )

            # 1. Create location, supplier, tray consumable, in_sterilization instrument, expirable item
            res_loc = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryLocation",
                loc_id,
                0,
                {"name": "Estante A", "description": "Principal"},
            )
            self.assertIsInstance(res_loc, Ok)
            assert isinstance(res_loc, Ok)
            self.assertEqual(res_loc.value.status, "accepted")

            res_sup = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventorySupplier",
                sup_id,
                0,
                {"name": "Suplidor Med", "phoneCode": "+58", "phone": "4141234567"},
            )
            self.assertIsInstance(res_sup, Ok)
            assert isinstance(res_sup, Ok)
            self.assertEqual(res_sup.value.status, "accepted")

            res_tray = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryItem",
                tray_item_id,
                0,
                {
                    "name": "Bandeja curación",
                    "itemKind": "reusable_instrument",
                    "category": "reusable_instruments",
                    "countingUnit": "tray",
                    "locationId": str(loc_id),
                    "preferredSupplierId": str(sup_id),
                    "initialQty": 2,
                    "minStock": 1,
                    "parLevel": 2,
                },
            )
            self.assertIsInstance(res_tray, Ok)
            assert isinstance(res_tray, Ok)
            self.assertEqual(res_tray.value.status, "accepted")

            res_inst_status = await self._op(
                maker,
                cred,
                acc,
                dev,
                "UpdateInventoryInstrumentStatus",
                tray_item_id,
                1,
                {
                    "instrumentStatus": "in_sterilization",
                    "maintenanceNotes": "Autoclave",
                },
            )
            self.assertIsInstance(res_inst_status, Ok)
            assert isinstance(res_inst_status, Ok)
            self.assertEqual(res_inst_status.value.status, "accepted")
            self.assertEqual(res_inst_status.value.entity_version, 2)

            res_exp = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryItem",
                exp_item_id,
                0,
                {
                    "name": "Lidocaína 2%",
                    "itemKind": "expirable_consumable",
                    "category": "specialty_supplies",
                    "countingUnit": "box",
                    "locationId": str(loc_id),
                    "preferredSupplierId": str(sup_id),
                    "initialQty": 0,
                    "minStock": 2,
                    "parLevel": 10,
                },
            )
            self.assertIsInstance(res_exp, Ok)
            assert isinstance(res_exp, Ok)
            self.assertEqual(res_exp.value.status, "accepted")

            # Other account creates second item for replace_lines & cross-account checks
            other_loc_id = uuid7()
            await self._op(
                maker,
                other_cred,
                other_acc,
                other_dev,
                "CreateInventoryLocation",
                other_loc_id,
                0,
                {"name": "Otro Depósito"},
            )
            cross_fk = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryItem",
                other_item_id,
                0,
                {
                    "name": "Intento FK cruzado",
                    "itemKind": "consumable",
                    "category": "ppe_biosafety",
                    "countingUnit": "box",
                    "locationId": str(other_loc_id),
                },
            )
            self.assertIsInstance(cross_fk, Err)
            assert isinstance(cross_fk, Err)
            self.assertIsInstance(cross_fk.error, AccountObjectNotFound)

            # Verify change_log rows have audience='inventory'
            async with maker() as db:
                audiences = (
                    (
                        await db.execute(
                            select(ChangeLog.audience).where(
                                ChangeLog.account_id == acc
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                self.assertGreater(len(audiences), 0)
                self.assertTrue(all(a == "inventory" for a in audiences))

            # 2. Restock order create -> update (replace_lines triggers DELETE on lines table) -> send -> receive
            res_ord_create = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryRestockOrder",
                order_id,
                0,
                {
                    "supplierId": str(sup_id),
                    "lines": [
                        {"itemId": str(tray_item_id), "requestedQty": 1},
                        {"itemId": str(exp_item_id), "requestedQty": 4},
                    ],
                },
            )
            self.assertIsInstance(res_ord_create, Ok)
            assert isinstance(res_ord_create, Ok)
            self.assertEqual(
                res_ord_create.value.status,
                "accepted",
                msg=repr(res_ord_create.value.error),
            )

            res_ord_upd = await self._op(
                maker,
                cred,
                acc,
                dev,
                "UpdateInventoryRestockOrder",
                order_id,
                1,
                {
                    "lines": [
                        {"itemId": str(exp_item_id), "requestedQty": 6},
                    ],
                },
            )
            self.assertIsInstance(res_ord_upd, Ok)
            assert isinstance(res_ord_upd, Ok)
            self.assertEqual(
                res_ord_upd.value.status, "accepted", msg=repr(res_ord_upd.value.error)
            )
            self.assertEqual(res_ord_upd.value.entity_version, 2)

            async with maker() as db:
                line_count = len(
                    (
                        await db.execute(
                            select(InventoryRestockOrderItem).where(
                                InventoryRestockOrderItem.account_id == acc,
                                InventoryRestockOrderItem.order_id == order_id,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                self.assertEqual(line_count, 1)

            res_ord_send = await self._op(
                maker, cred, acc, dev, "MarkInventoryRestockOrderSent", order_id, 2, {}
            )
            self.assertIsInstance(res_ord_send, Ok)
            assert isinstance(res_ord_send, Ok)
            self.assertEqual(res_ord_send.value.status, "accepted")

            res_ord_recv = await self._op(
                maker,
                cred,
                acc,
                dev,
                "ReceiveInventoryRestockOrder",
                order_id,
                3,
                {
                    "lines": [
                        {
                            "itemId": str(exp_item_id),
                            "receivedQty": 6,
                            "batchCode": "LOT-100",
                            "expiresAt": (
                                date.today() + timedelta(days=90)
                            ).isoformat(),
                            "unitCost": "7.50",
                            "costCurrency": "USD",
                        }
                    ]
                },
            )
            self.assertIsInstance(res_ord_recv, Ok)
            assert isinstance(res_ord_recv, Ok)
            self.assertEqual(res_ord_recv.value.status, "accepted")

            # 3. Kardex immutability at Postgres privilege level (nightingale_app lacks UPDATE/DELETE)
            async with maker() as db:
                mv = (
                    (
                        await db.execute(
                            select(InventoryMovement).where(
                                InventoryMovement.account_id == acc
                            )
                        )
                    )
                    .scalars()
                    .first()
                )
                self.assertIsNotNone(mv)
                assert mv is not None
                with self.assertRaises(ProgrammingError) as upd_err:
                    await db.execute(
                        text(
                            "UPDATE nightingale.inventory_movements SET reason = 'hack' "
                            "WHERE id = :id"
                        ),
                        {"id": mv.id},
                    )
                self.assertIn("permission denied", str(upd_err.exception).lower())
            async with maker() as db:
                with self.assertRaises(ProgrammingError) as del_err:
                    await db.execute(
                        text(
                            "DELETE FROM nightingale.inventory_movements WHERE id = :id"
                        ),
                        {"id": mv.id},
                    )
                self.assertIn("permission denied", str(del_err.exception).lower())
        finally:
            await engine.dispose()

    async def test_concurrent_usage_select_for_update_prevents_negative_stock(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker()
        try:
            ctx = await self._seed_practice(maker)
            acc = ctx["account_id"]
            dev = ctx["owner_device_id"]
            cred = ctx["owner_cred"]
            item_id = uuid7()
            assert (
                isinstance(acc, UUID)
                and isinstance(dev, UUID)
                and isinstance(cred, str)
            )

            created = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryItem",
                item_id,
                0,
                {
                    "name": "Guante único",
                    "itemKind": "consumable",
                    "category": "ppe_biosafety",
                    "countingUnit": "unit",
                    "initialQty": 1,
                },
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            self.assertEqual(created.value.status, "accepted")

            res1, res2 = await asyncio.gather(
                self._op(
                    maker,
                    cred,
                    acc,
                    dev,
                    "RecordInventoryUsage",
                    item_id,
                    1,
                    {"qty": 1},
                ),
                self._op(
                    maker,
                    cred,
                    acc,
                    dev,
                    "RecordInventoryUsage",
                    item_id,
                    1,
                    {"qty": 1},
                ),
            )
            self.assertIsInstance(res1, Ok)
            assert isinstance(res1, Ok)
            self.assertIsInstance(res2, Ok)
            assert isinstance(res2, Ok)
            statuses = sorted([res1.value.status, res2.value.status])
            self.assertEqual(statuses, ["accepted", "conflict"])
            loser = res1.value if res1.value.status == "conflict" else res2.value
            self.assertIsNotNone(loser.error)
            assert loser.error is not None
            self.assertEqual(loser.error.code, "INSUFFICIENT_STOCK")

            async with maker() as db:
                row = (
                    await db.execute(
                        select(InventoryItem).where(
                            InventoryItem.account_id == acc, InventoryItem.id == item_id
                        )
                    )
                ).scalar_one()
                self.assertEqual(row.current_qty, 0)
        finally:
            await engine.dispose()

    async def test_expirable_cycle_count_quarantine_waste_and_status_batches(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker()
        try:
            ctx = await self._seed_practice(maker)
            acc = ctx["account_id"]
            dev = ctx["owner_device_id"]
            cred = ctx["owner_cred"]
            item_id = uuid7()
            assert (
                isinstance(acc, UUID)
                and isinstance(dev, UUID)
                and isinstance(cred, str)
            )

            exp_item = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryItem",
                item_id,
                0,
                {
                    "name": "Sutura",
                    "itemKind": "expirable_consumable",
                    "category": "wound_care_injection",
                    "countingUnit": "box",
                    "initialQty": 0,
                },
            )
            self.assertIsInstance(exp_item, Ok)
            assert isinstance(exp_item, Ok)
            self.assertEqual(exp_item.value.status, "accepted")
            yesterday = (date.today() - timedelta(days=1)).isoformat()
            soon = (date.today() + timedelta(days=20)).isoformat()
            later = (date.today() + timedelta(days=80)).isoformat()

            # Add an expired batch (2), a valid soon batch (3), and a valid later batch (4)
            await self._op(
                maker,
                cred,
                acc,
                dev,
                "RecordInventoryRestockIn",
                item_id,
                1,
                {"qty": 2, "batchCode": "EXP-1", "expiresAt": yesterday},
            )
            await self._op(
                maker,
                cred,
                acc,
                dev,
                "RecordInventoryRestockIn",
                item_id,
                2,
                {"qty": 3, "batchCode": "SOON-1", "expiresAt": soon},
            )
            await self._op(
                maker,
                cred,
                acc,
                dev,
                "RecordInventoryRestockIn",
                item_id,
                3,
                {"qty": 4, "batchCode": "LATER-1", "expiresAt": later},
            )

            async with maker() as db:
                batches = (
                    (
                        await db.execute(
                            select(InventoryBatch)
                            .where(
                                InventoryBatch.account_id == acc,
                                InventoryBatch.item_id == item_id,
                            )
                            .order_by(InventoryBatch.expires_at.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                self.assertEqual(len(batches), 3)
                b_soon = batches[1]

            # waste_expired strictly consumes expired batch only; requesting 3 fails (only 2 expired)
            bad_waste = await self._op(
                maker,
                cred,
                acc,
                dev,
                "RecordInventoryWaste",
                item_id,
                4,
                {"kind": "waste_expired", "qty": 3},
            )
            self.assertIsInstance(bad_waste, Ok)
            assert isinstance(bad_waste, Ok)
            self.assertEqual(bad_waste.value.status, "conflict")
            assert bad_waste.value.error is not None
            self.assertEqual(bad_waste.value.error.code, "INSUFFICIENT_STOCK")

            ok_waste = await self._op(
                maker,
                cred,
                acc,
                dev,
                "RecordInventoryWaste",
                item_id,
                4,
                {"kind": "waste_expired", "qty": 2},
            )
            self.assertIsInstance(ok_waste, Ok)
            assert isinstance(ok_waste, Ok)
            self.assertEqual(ok_waste.value.status, "accepted")

            # Quarantine SOON-1 with reason -> blocks restock-in on SOON-1 -> unquarantine clears reason
            q_res = await self._op(
                maker,
                cred,
                acc,
                dev,
                "SetInventoryBatchQuarantine",
                b_soon.id,
                1,
                {"quarantined": True, "reason": "Empaque húmedo"},
            )
            self.assertIsInstance(q_res, Ok)
            assert isinstance(q_res, Ok)
            self.assertEqual(q_res.value.status, "accepted")
            from src.api.inventory.domain.items import (
                InventoryBatchResponse,
                InventoryItemResponse,
            )

            assert isinstance(q_res.value.state, InventoryBatchResponse)
            self.assertEqual(q_res.value.state.quarantine_reason, "Empaque húmedo")

            blocked_restock = await self._op(
                maker,
                cred,
                acc,
                dev,
                "RecordInventoryRestockIn",
                item_id,
                5,
                {"qty": 1, "batchCode": "SOON-1", "expiresAt": soon},
            )
            self.assertIsInstance(blocked_restock, Ok)
            assert isinstance(blocked_restock, Ok)
            self.assertEqual(blocked_restock.value.status, "rejected")
            assert blocked_restock.value.error is not None
            self.assertEqual(blocked_restock.value.error.code, "BATCH_UNAVAILABLE")

            uq_res = await self._op(
                maker,
                cred,
                acc,
                dev,
                "SetInventoryBatchQuarantine",
                b_soon.id,
                2,
                {"quarantined": False},
            )
            self.assertIsInstance(uq_res, Ok)
            assert isinstance(uq_res, Ok)
            self.assertEqual(uq_res.value.status, "accepted")
            assert isinstance(uq_res.value.state, InventoryBatchResponse)
            self.assertIsNone(uq_res.value.state.quarantine_reason)

            # Cycle count surplus on expirable rejects; shortage (7 -> 4) deducts active FEFO batches
            surplus = await self._op(
                maker,
                cred,
                acc,
                dev,
                "SubmitInventoryCycleCount",
                uuid7(),
                0,
                {"entries": [{"itemId": str(item_id), "countedQty": 9}]},
            )
            self.assertIsInstance(surplus, Ok)
            assert isinstance(surplus, Ok)
            self.assertEqual(
                surplus.value.status, "rejected", msg=repr(surplus.value.error)
            )
            assert surplus.value.error is not None
            self.assertEqual(surplus.value.error.code, "BATCH_REQUIRED_FOR_EXPIRABLE")

            shortage = await self._op(
                maker,
                cred,
                acc,
                dev,
                "SubmitInventoryCycleCount",
                uuid7(),
                0,
                {"entries": [{"itemId": str(item_id), "countedQty": 4}]},
            )
            self.assertIsInstance(shortage, Ok)
            assert isinstance(shortage, Ok)
            self.assertEqual(
                shortage.value.status, "accepted", msg=repr(shortage.value.error)
            )

            # SetInventoryItemStatus returns preserved batches
            status_res = await self._op(
                maker,
                cred,
                acc,
                dev,
                "SetInventoryItemStatus",
                item_id,
                6,
                {"status": "inactive"},
            )
            self.assertIsInstance(status_res, Ok)
            assert isinstance(status_res, Ok)
            self.assertEqual(
                status_res.value.status, "accepted", msg=repr(status_res.value.error)
            )
            assert isinstance(status_res.value.state, InventoryItemResponse)
            self.assertEqual(len(status_res.value.state.batches), 3)

            async with maker() as db:
                item_row = (
                    await db.execute(
                        select(InventoryItem).where(
                            InventoryItem.account_id == acc, InventoryItem.id == item_id
                        )
                    )
                ).scalar_one()
                total_remaining = sum(
                    (
                        await db.execute(
                            select(InventoryBatch.qty_remaining).where(
                                InventoryBatch.account_id == acc,
                                InventoryBatch.item_id == item_id,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                self.assertEqual(item_row.current_qty, 4)
                self.assertEqual(total_remaining, 4)
        finally:
            await engine.dispose()

    async def test_permissions_hierarchy_get_endpoint_and_closed_snapshot_isolation(
        self,
    ) -> None:
        signing_secret = SecretStr("fixture-local-dev-sync-signing-key-only-2026")
        with (
            patch.object(
                snapshot_cases.api_settings, "sync_signing_key", signing_secret
            ),
            patch.object(
                download_cases.api_settings, "sync_signing_key", signing_secret
            ),
        ):
            await self._run_permissions_hierarchy_and_snapshot_isolation()

    async def _run_permissions_hierarchy_and_snapshot_isolation(self) -> None:
        engine, maker = self._engine_and_maker()
        try:
            ctx = await self._seed_practice(maker, with_assistant=True)
            acc = ctx["account_id"]
            dev = ctx["owner_device_id"]
            cred = ctx["owner_cred"]
            asst_id = ctx["assistant_id"]
            asst_cred = ctx["assistant_cred"]
            assert (
                isinstance(acc, UUID)
                and isinstance(dev, UUID)
                and isinstance(cred, str)
                and isinstance(asst_id, UUID)
                and isinstance(asst_cred, str)
            )

            # Seed an inventory item first
            item_id = uuid7()
            item_res = await self._op(
                maker,
                cred,
                acc,
                dev,
                "CreateInventoryItem",
                item_id,
                0,
                {
                    "name": "Gasa estéril",
                    "itemKind": "consumable",
                    "category": "wound_care_injection",
                    "countingUnit": "box",
                    "initialQty": 5,
                },
            )
            self.assertIsInstance(item_res, Ok)
            assert isinstance(item_res, Ok)
            self.assertEqual(item_res.value.status, "accepted")

            # Assistant with default none/none/none sees zero inventory in snapshot and zero inventory deltas
            async with maker() as db:
                snap_denied = await create_snapshot(
                    db, asst_cred, acc, SnapshotRequest()
                )
                self.assertIsInstance(snap_denied, Ok)
                assert isinstance(snap_denied, Ok)
                page_denied = await snapshot_page(
                    db,
                    asst_cred,
                    acc,
                    snap_denied.value.snapshot_id,
                    PageQuery(page=1, shows=50),
                )
                self.assertIsInstance(page_denied, Ok)
                assert isinstance(page_denied, Ok)
                self.assertFalse(
                    any(
                        i.entity_type.startswith("inventory_")
                        for i in page_denied.value.items
                    )
                )

            # Owner sets manage='granted' with read='none', use='none' -> server normalizes to all granted
            perm_res = await self._op(
                maker,
                cred,
                acc,
                dev,
                "SetMemberInventoryPermissions",
                asst_id,
                1,
                {
                    "inventoryPermissions": {
                        "inventoryRead": "none",
                        "inventoryUse": "none",
                        "inventoryManage": "granted",
                    }
                },
            )
            self.assertIsInstance(perm_res, Ok)
            assert isinstance(perm_res, Ok)
            self.assertEqual(perm_res.value.status, "accepted")

            async with maker() as db:
                fetched = await get_member_inventory_permissions(db, cred, acc, asst_id)
                self.assertIsInstance(fetched, Ok)
                assert isinstance(fetched, Ok)
                self.assertEqual(
                    fetched.value.inventory_permissions.inventory_read, "granted"
                )
                self.assertEqual(
                    fetched.value.inventory_permissions.inventory_use, "granted"
                )
                self.assertEqual(
                    fetched.value.inventory_permissions.inventory_manage, "granted"
                )
                self.assertEqual(fetched.value.membership_version, 2)

                snap_ok = await create_snapshot(db, asst_cred, acc, SnapshotRequest())
                self.assertIsInstance(snap_ok, Ok)
                assert isinstance(snap_ok, Ok)
                page_ok = await snapshot_page(
                    db,
                    asst_cred,
                    acc,
                    snap_ok.value.snapshot_id,
                    PageQuery(page=1, shows=50),
                )
                self.assertIsInstance(page_ok, Ok)
                assert isinstance(page_ok, Ok)
                self.assertTrue(
                    any(
                        i.entity_type == "inventory_item"
                        and str(i.entity_key) == str(item_id)
                        for i in page_ok.value.items
                    )
                )
                cursor_before = snap_ok.value.base_cursor

            # Record usage after snapshot, verify read_changes delivers delta to granted assistant
            await self._op(
                maker, cred, acc, dev, "RecordInventoryUsage", item_id, 1, {"qty": 1}
            )
            async with maker() as db:
                delta = await read_changes(db, asst_cred, acc, cursor_before)
                self.assertIsInstance(delta, Ok)
                assert isinstance(delta, Ok)
                entity_types = {
                    change.entity_type
                    for group in delta.value.groups
                    for change in group.changes
                }
                self.assertIn("inventory_item", entity_types)
                self.assertIn("inventory_movement", entity_types)
        finally:
            await engine.dispose()


if __name__ == "__main__":
    unittest.main()
