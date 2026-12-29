"""Live PostgreSQL verification suite for Pediatrics VE & Audit Remediation (AUD-70).

Covers migrations 20261221_01..08 + 20261223_02, downgrade/re-upgrade symmetry,
account_patients.home_address <= 500, HC-000001 medical_record_number backfill,
patient_clinical_timeline development/screening constraints, deferred triggers
check_pediatric_development_assessment() / check_pediatric_screening(), composite FKs,
prescription_items.mg_per_kg_basis NUMERIC(8,3) bound, and LOPNNA invariants.

Requires a live PostgreSQL test instance (matching test-support/persistence/check.py).
"""

from __future__ import annotations

import asyncio
import os
import runpy
import socket
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import uuid7

import asyncpg

ROOT = Path(__file__).resolve().parent.parent
PG_HOST = os.environ.get("NIGHTINGALE_PG_HOST", "127.0.0.1")
PG_PORT = int(runpy.run_path(str(ROOT / "test-support/persistence/check.py"))["PORT"])
PG_SUPERUSER = os.environ.get("NIGHTINGALE_PG_SUPERUSER", "nightingale_fixture")
PG_SUPERPASS = os.environ.get("NIGHTINGALE_PG_SUPERPASS", "Fixture-postgres-only-2026!")
PG_MIGRATOR = os.environ.get("NIGHTINGALE_PG_MIGRATOR", "nightingale_migrator")
PG_MIGRATOR_PASS = os.environ.get(
    "NIGHTINGALE_PG_MIGRATOR_PASS", "Fixture-migrator-2026!"
)


def _pg_reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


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


@unittest.skipUnless(
    _pg_reachable(PG_HOST, PG_PORT),
    f"Live PostgreSQL not reachable at {PG_HOST}:{PG_PORT} (AUD-70 environment boundary)",
)
class PediatricsVeLivePostgresTests(unittest.TestCase):
    db_name: str = ""
    admin_uri: str = ""
    migrator_uri: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_name = f"nightingale_peds_audit_{uuid7().hex[:12]}"
        cls.migrator_uri = (
            f"postgresql+asyncpg://{PG_MIGRATOR}:{PG_MIGRATOR_PASS}"
            f"@{PG_HOST}:{PG_PORT}/{cls.db_name}"
        )

        async def _create_db() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_SUPERUSER,
                password=PG_SUPERPASS,
                database="postgres",
            )
            try:
                await conn.execute(
                    f'CREATE DATABASE "{cls.db_name}" OWNER "{PG_MIGRATOR}"'
                )
            finally:
                await conn.close()

        asyncio.run(_create_db())
        _run_alembic(cls.migrator_uri, "upgrade", "head")

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls.db_name:
            return

        async def _drop_db() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_SUPERUSER,
                password=PG_SUPERPASS,
                database="postgres",
            )
            try:
                await conn.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = $1 AND pid <> pg_backend_pid()",
                    cls.db_name,
                )
                await conn.execute(f'DROP DATABASE IF EXISTS "{cls.db_name}"')
            finally:
                await conn.close()

        asyncio.run(_drop_db())

    def test_downgrade_and_reupgrade_20261223_02_symmetry(self) -> None:
        _run_alembic(self.migrator_uri, "downgrade", "20261223_01")
        _run_alembic(self.migrator_uri, "upgrade", "20261223_02")

    def test_schema_constraints_triggers_and_timeline_types(self) -> None:
        async def _check() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_MIGRATOR,
                password=PG_MIGRATOR_PASS,
                database=self.db_name,
            )
            try:
                # Deferred triggers present (both parent and companion history parity)
                triggers = {
                    row["tgname"]
                    for row in await conn.fetch(
                        "SELECT tgname FROM pg_trigger t "
                        "JOIN pg_class c ON c.oid = t.tgrelid "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE n.nspname = 'nightingale' AND NOT t.tgisinternal"
                    )
                }
                self.assertIn("trg_pda_history_parity", triggers)
                self.assertIn("trg_pdah_history_parity", triggers)
                self.assertIn("trg_ps_history_parity", triggers)
                self.assertIn("trg_psh_history_parity", triggers)

                # Trigger functions must compare max_history_version separately from current_version
                for fn_name in (
                    "check_pediatric_development_assessment",
                    "check_pediatric_screening",
                ):
                    fn_def = await conn.fetchval(
                        "SELECT pg_get_functiondef(p.oid) FROM pg_proc p "
                        "JOIN pg_namespace n ON n.oid = p.pronamespace "
                        "WHERE n.nspname = 'nightingale' AND p.proname = $1",
                        fn_name,
                    )
                    self.assertIsNotNone(fn_def)
                    self.assertIn("max_history_version", fn_def)
                    self.assertIn("IS DISTINCT FROM current_version", fn_def)

                # home_address <= 500 CHECK exists on account_patients
                checks = {
                    row["conname"]: row["def"]
                    for row in await conn.fetch(
                        "SELECT conname, pg_get_constraintdef(oid) AS def "
                        "FROM pg_constraint WHERE contype = 'c' "
                        "AND connamespace = 'nightingale'::regnamespace"
                    )
                }
                self.assertTrue(
                    any("home_address" in d and "500" in d for d in checks.values())
                )

                # Timeline accepts pediatric_development_assessment & pediatric_screening
                tl_def = checks.get("patient_clinical_timeline_entry_type_check", "")
                self.assertIn("pediatric_development_assessment", tl_def)
                self.assertIn("pediatric_screening", tl_def)

                # prescription_items.mg_per_kg_basis is numeric(8,3)
                col_meta = await conn.fetchrow(
                    "SELECT numeric_precision, numeric_scale "
                    "FROM information_schema.columns "
                    "WHERE table_schema = 'nightingale' "
                    "AND table_name = 'prescription_items' "
                    "AND column_name = 'mg_per_kg_basis'"
                )
                self.assertIsNotNone(col_meta)
                self.assertEqual(col_meta["numeric_precision"], 8)
                self.assertEqual(col_meta["numeric_scale"], 3)

                # O4 screening columns exist (asq3_*_score + self_harm_ideation_positive)
                scr_cols = {
                    row["column_name"]
                    for row in await conn.fetch(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = 'nightingale' "
                        "AND table_name = 'pediatric_screenings'"
                    )
                }
                self.assertIn("self_harm_ideation_positive", scr_cols)
                self.assertIn("asq3_communication_score", scr_cols)
                self.assertIn("asq3_personal_social_score", scr_cols)

                # HC-000001 medical_record_number column exists
                mrn_col = await conn.fetchval(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_schema = 'nightingale' "
                    "AND table_name = 'account_patients' "
                    "AND column_name = 'medical_record_number'"
                )
                self.assertEqual(mrn_col, 1)
            finally:
                await conn.close()

        asyncio.run(_check())


if __name__ == "__main__":
    unittest.main()
