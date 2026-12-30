import hashlib
import os
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid7

import httpx
from sqlalchemy.exc import OperationalError

from scripts import migrate_local_to_garage as migration
from src.core.services.garage_storage import GarageStorageClient


class MigrateLocalToGarageTests(unittest.IsolatedAsyncioTestCase):
    def test_live_tables_cover_six_tables_and_exclude_histories(self) -> None:
        names = [table.name for table in migration.LIVE_STORAGE_TABLES]
        self.assertEqual(
            names,
            [
                "nightingale.report_attachments",
                "nightingale.payment_report_evidence",
                "nightingale.patient_payment_evidence",
                "nightingale.payment_receipts",
                "nightingale.clinical_document_artifacts",
                "nightingale.ai_credit_topup_evidences",
            ],
        )
        self.assertFalse(any("histories" in name for name in names))

    def test_main_rejects_invalid_maintenance_uri_batch_size_and_bucket(self) -> None:
        with patch.dict(os.environ, {"MAINTENANCE_DATABASE_URI": ""}, clear=False):
            self.assertEqual(migration.main(["--dry-run"]), 2)
        with patch.dict(
            os.environ,
            {"MAINTENANCE_DATABASE_URI": "sqlite:///tmp/local.db"},
            clear=False,
        ):
            self.assertEqual(migration.main(["--dry-run"]), 2)
        with patch.dict(
            os.environ,
            {
                "MAINTENANCE_DATABASE_URI": (
                    "postgresql+asyncpg://admin:pass@127.0.0.1:5432/nightingale"
                )
            },
            clear=False,
        ):
            self.assertEqual(migration.main(["--batch-size", "0"]), 2)
            from src.settings.storage_settings import storage_settings

            with patch.object(storage_settings, "STORAGE_BUCKET", "bad/bucket"):
                self.assertEqual(migration.main(["--dry-run"]), 2)

    async def test_run_migration_dry_run_skips_garage_client_creation(self) -> None:
        from src.core.db import session as db_session
        from src.core.services import garage_storage
        from src.settings.storage_settings import storage_settings

        fake_result = MagicMock()
        fake_result.mappings.return_value.all.return_value = []
        fake_db = MagicMock()
        fake_db.execute = AsyncMock(return_value=fake_result)

        @asynccontextmanager
        async def _fake_session():
            yield fake_db

        fake_engine = MagicMock()
        fake_engine.dispose = AsyncMock()
        with (
            patch.object(storage_settings, "STORAGE_BUCKET", "nightingale-private"),
            patch.object(storage_settings, "STORAGE_ENDPOINT", None),
            patch.object(storage_settings, "STORAGE_KEY", None),
            patch.object(storage_settings, "STORAGE_SECRET", None),
            patch.object(db_session, "async_session_factory", _fake_session),
            patch.object(db_session, "engine", fake_engine),
            patch.object(
                garage_storage.GarageStorageClient,
                "from_settings",
                side_effect=AssertionError("must not instantiate Garage client in dry-run"),
            ),
        ):
            report = await migration._run_migration(
                storage_root=Path(".tmp/attachments"),
                batch_size=10,
                dry_run=True,
            )
        self.assertTrue(report["dryRun"])
        self.assertEqual(report["errorCount"], 0)

    async def test_migrate_record_dry_run_upload_idempotent_and_errors(self) -> None:
        payload = b"%PDF-1.7 migrate payload"
        digest = hashlib.sha256(payload).hexdigest()
        account_id = uuid7()
        record_id = uuid7()
        uploaded: dict[str, bytes] = {}
        db_updates: list[tuple[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "PUT":
                uploaded[request.url.path] = request.content
                return httpx.Response(200)
            if request.method == "HEAD":
                data = uploaded.get(request.url.path)
                if data is None:
                    return httpx.Response(404)
                return httpx.Response(200, headers={"content-length": str(len(data))})
            return httpx.Response(405)

        client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKTEST",
            secret_key="TESTSECRET",
            default_bucket="nightingale-private",
            transport=httpx.MockTransport(handler),
        )

        async def _update_key(_rec_id, old_key: str, new_key: str) -> bool:
            db_updates.append((old_key, new_key))
            return True

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            local_file = root / str(account_id) / f"{record_id}.bin"
            local_file.parent.mkdir(parents=True, exist_ok=True)
            local_file.write_bytes(payload)

            record = migration.StorageRecord(
                record_id=record_id,
                account_id=account_id,
                storage_key=str(local_file),
                sha256=digest,
                content_type="application/pdf",
            )

            # Dry-run checks SHA-256 without uploading or updating DB (works with client=None).
            dry = await migration.migrate_record(
                record,
                storage_root=root,
                bucket="nightingale-private",
                client=None,
                update_key=_update_key,
                dry_run=True,
            )
            self.assertEqual(dry.outcome, "dry_run")
            self.assertEqual(uploaded, {})
            self.assertEqual(db_updates, [])

            # Live run uploads, verifies HEAD content-length, and updates storage_key.
            migrated = await migration.migrate_record(
                record,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_update_key,
                dry_run=False,
            )
            expected_key = f"garage://nightingale-private/{account_id}/{record_id}"
            self.assertEqual(migrated.outcome, "migrated")
            self.assertEqual(migrated.new_key, expected_key)
            self.assertEqual(
                uploaded[f"/nightingale-private/{account_id}/{record_id}"], payload
            )
            self.assertEqual(db_updates, [(str(local_file), expected_key)])

            # Nullable sha256 fails cleanly without reading/uploading.
            no_hash = migration.StorageRecord(
                record_id=uuid7(),
                account_id=account_id,
                storage_key=str(local_file),
                sha256=None,
                content_type="application/pdf",
            )
            no_hash_res = await migration.migrate_record(
                no_hash,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_update_key,
                dry_run=False,
            )
            self.assertEqual(no_hash_res.outcome, "error")
            self.assertEqual(no_hash_res.error, "missing_sha256")

            # Concurrent change (rowcount == 0 -> False) reports error instead of migrated.
            async def _no_row_updated(_rec_id, _old_key: str, _new_key: str) -> bool:
                return False

            race_res = await migration.migrate_record(
                record,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_no_row_updated,
                dry_run=False,
            )
            self.assertEqual(race_res.outcome, "error")
            self.assertEqual(race_res.error, "concurrent_storage_key_change")

            # SQL error on update_key reports db_update_failed cleanly.
            async def _db_fail(_rec_id, _old_key: str, _new_key: str) -> bool:
                raise OperationalError("UPDATE", {}, Exception("conn lost"))

            db_fail_res = await migration.migrate_record(
                record,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_db_fail,
                dry_run=False,
            )
            self.assertEqual(db_fail_res.outcome, "error")
            self.assertEqual(db_fail_res.error, "db_update_failed")

            # Re-running against the migrated key is idempotent.
            already_remote = migration.StorageRecord(
                record_id=record_id,
                account_id=account_id,
                storage_key=expected_key,
                sha256=digest,
                content_type="application/pdf",
            )
            skipped = await migration.migrate_record(
                already_remote,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_update_key,
                dry_run=False,
            )
            self.assertEqual(skipped.outcome, "skipped_remote")

            # Corrupted SHA-256 fails without uploading.
            bad_hash = migration.StorageRecord(
                record_id=uuid7(),
                account_id=account_id,
                storage_key=str(local_file),
                sha256="0" * 64,
                content_type="application/pdf",
            )
            mismatch = await migration.migrate_record(
                bad_hash,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_update_key,
                dry_run=False,
            )
            self.assertEqual(mismatch.outcome, "error")
            self.assertEqual(mismatch.error, "sha256_mismatch")

            # Missing file fails cleanly.
            missing = migration.StorageRecord(
                record_id=uuid7(),
                account_id=account_id,
                storage_key=str(root / "missing.bin"),
                sha256=digest,
                content_type="application/pdf",
            )
            missing_res = await migration.migrate_record(
                missing,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_update_key,
                dry_run=False,
            )
            self.assertEqual(missing_res.outcome, "error")
            self.assertEqual(missing_res.error, "local_file_missing")

            # Path traversal outside STORAGE_ROOT is rejected.
            traversal = migration.StorageRecord(
                record_id=uuid7(),
                account_id=account_id,
                storage_key="../outside",
                sha256=digest,
                content_type="application/pdf",
            )
            traversal_res = await migration.migrate_record(
                traversal,
                storage_root=root,
                bucket="nightingale-private",
                client=client,
                update_key=_update_key,
                dry_run=False,
            )
            self.assertEqual(traversal_res.outcome, "error")
            self.assertEqual(traversal_res.error, "path_traversal_rejected")


if __name__ == "__main__":
    unittest.main()
