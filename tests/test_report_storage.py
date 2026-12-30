import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid7

import httpx

from src.core.services import garage_storage, report_storage
from src.core.services.garage_storage import GarageStorageClient
from src.settings.api_settings import api_settings
from src.settings.storage_settings import storage_settings


class ReportStorageTests(unittest.IsolatedAsyncioTestCase):
    def test_exception_identity_is_preserved(self) -> None:
        self.assertIs(report_storage.StorageError, garage_storage.StorageError)
        self.assertIs(
            report_storage.StorageNotFoundError, garage_storage.StorageNotFoundError
        )

    async def test_garage_save_fetch_delete_and_legacy_s3_read(self) -> None:
        store: dict[str, bytes] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "PUT":
                store[request.url.path] = request.content
                return httpx.Response(200)
            if request.method == "GET":
                data = store.get(request.url.path)
                if data is None:
                    return httpx.Response(
                        404, content=b"<Error><Code>NoSuchKey</Code></Error>"
                    )
                return httpx.Response(200, content=data)
            if request.method == "DELETE":
                store.pop(request.url.path, None)
                return httpx.Response(204)
            if request.method == "HEAD":
                return httpx.Response(200)
            return httpx.Response(405)

        client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKTEST",
            secret_key="TESTSECRET",
            default_bucket="nightingale-private",
            transport=httpx.MockTransport(handler),
        )
        account_id = uuid7()
        object_id = uuid7()
        payload = b"%PDF-1.7 test content"

        with (
            patch.object(storage_settings, "STORAGE_BACKEND", "garage"),
            patch.object(storage_settings, "STORAGE_BUCKET", "nightingale-private"),
            patch.object(report_storage, "_get_garage_client", return_value=client),
        ):
            key = await report_storage.save(
                account_id, object_id, payload, content_type="application/pdf"
            )
            self.assertEqual(key, f"garage://nightingale-private/{account_id}/{object_id}")
            self.assertNotIn("http", key)
            self.assertEqual(await report_storage.fetch(key), payload)
            # Legacy s3:// key resolves against the same Garage backend.
            self.assertEqual(
                await report_storage.fetch(
                    f"s3://nightingale-private/{account_id}/{object_id}"
                ),
                payload,
            )
            self.assertTrue(await report_storage.check_ready())
            await report_storage.delete(key)
            with self.assertRaises(report_storage.StorageNotFoundError):
                await report_storage.fetch(key)

            # Malformed remote keys fail cleanly on fetch and are no-op on delete.
            with self.assertRaises(report_storage.StorageNotFoundError):
                await report_storage.fetch("garage://only-bucket")
            await report_storage.delete("garage://only-bucket")
            await report_storage.delete("s3://bucket/")

            # Config ValueError from _get_garage_client must raise StorageError (503), not StorageNotFoundError (404).
            with patch.object(
                report_storage,
                "_get_garage_client",
                side_effect=ValueError("bad endpoint config"),
            ):
                with self.assertRaises(report_storage.StorageError) as cfg_ctx:
                    await report_storage.fetch(key)
                self.assertNotIsInstance(
                    cfg_ctx.exception, report_storage.StorageNotFoundError
                )
                with self.assertRaises(report_storage.StorageError):
                    await report_storage.delete(key)

    async def test_local_mode_blocked_in_production_and_works_in_dev(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch.object(storage_settings, "STORAGE_BACKEND", "local"),
                patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                patch.object(api_settings, "environment", "development"),
            ):
                key = await report_storage.save(uuid7(), uuid7(), b"abc")
                self.assertTrue(Path(key).is_file())
                self.assertEqual(await report_storage.fetch(key), b"abc")
                self.assertTrue(await report_storage.check_ready())
                await report_storage.delete(key)
                self.assertFalse(Path(key).exists())

            with (
                patch.object(storage_settings, "STORAGE_BACKEND", "local"),
                patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                patch.object(api_settings, "environment", "production"),
            ):
                self.assertFalse(await report_storage.check_ready())
                with self.assertRaises(report_storage.StorageError):
                    await report_storage.save(uuid7(), uuid7(), b"abc")

    async def test_garage_check_ready_returns_false_on_error(self) -> None:
        failing_client = GarageStorageClient(
            endpoint="http://garage:3900",
            region="garage",
            access_key="GKTEST",
            secret_key="TESTSECRET",
            default_bucket="nightingale-private",
            transport=httpx.MockTransport(lambda req: httpx.Response(503)),
        )
        with (
            patch.object(storage_settings, "STORAGE_BACKEND", "garage"),
            patch.object(
                report_storage, "_get_garage_client", return_value=failing_client
            ),
        ):
            self.assertFalse(await report_storage.check_ready())


if __name__ == "__main__":
    unittest.main()
