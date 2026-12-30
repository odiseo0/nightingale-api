import unittest
from unittest.mock import patch

from pydantic import SecretStr, ValidationError

from src.core.services import report_storage
from src.settings.api_settings import api_settings
from src.settings.storage_settings import StorageSettings, storage_settings


class StorageSettingsTests(unittest.TestCase):
    def test_defaults_preserve_local_backend_and_mutability(self) -> None:
        settings = StorageSettings(_env_file=None)
        self.assertEqual(settings.STORAGE_BACKEND, "local")
        self.assertEqual(settings.STORAGE_REGION, "garage")
        self.assertEqual(settings.STORAGE_ROOT, ".tmp/attachments")
        self.assertIsNone(settings.get_access_key())
        self.assertIsNone(settings.get_secret_key())

        settings.STORAGE_ROOT = ".tmp/custom-attachments"
        self.assertEqual(settings.STORAGE_ROOT, ".tmp/custom-attachments")

        with patch.object(settings, "STORAGE_KEY", "plain-test-key"):
            self.assertEqual(settings.get_access_key(), "plain-test-key")

    def test_local_backend_does_not_enable_garage_even_with_credentials(self) -> None:
        with (
            patch.object(storage_settings, "STORAGE_BACKEND", "local"),
            patch.object(storage_settings, "STORAGE_BUCKET", "nightingale-private"),
            patch.object(storage_settings, "STORAGE_REGION", "garage"),
            patch.object(storage_settings, "STORAGE_KEY", SecretStr("GKtest")),
            patch.object(storage_settings, "STORAGE_SECRET", SecretStr("secret")),
        ):
            self.assertFalse(report_storage._garage_enabled())

    def test_secrets_are_hidden_in_repr_and_errors(self) -> None:
        key = "GK0123456789abcdef012345"
        secret = "super-secret-garage-key-987654"
        settings = StorageSettings(
            _env_file=None,
            STORAGE_KEY=key,
            STORAGE_SECRET=secret,
        )
        self.assertNotIn(key, repr(settings))
        self.assertNotIn(secret, repr(settings))

        with self.assertRaises(ValidationError) as ctx:
            StorageSettings(_env_file=None, STORAGE_SECRET="bad\nsecret")
        self.assertNotIn("bad\nsecret", str(ctx.exception))

    def test_endpoint_bucket_and_region_validation(self) -> None:
        with self.assertRaises(ValidationError):
            StorageSettings(_env_file=None, STORAGE_ENDPOINT="https://storage.example.com/s3")

        with self.assertRaises(ValidationError):
            StorageSettings(_env_file=None, STORAGE_BUCKET="bad/bucket")

        with self.assertRaises(ValidationError):
            StorageSettings(_env_file=None, STORAGE_BUCKET="bad bucket")

        with self.assertRaises(ValidationError):
            StorageSettings(_env_file=None, STORAGE_REGION="us/east")

        with self.assertRaises(ValidationError):
            StorageSettings(_env_file=None, STORAGE_REGION="us east")

    def test_production_rejects_local_http_and_incomplete_garage(self) -> None:
        with patch.object(api_settings, "environment", "production"):
            with self.assertRaises(ValidationError):
                StorageSettings(_env_file=None, STORAGE_BACKEND="local")

            with self.assertRaises(ValidationError):
                StorageSettings(
                    _env_file=None,
                    STORAGE_BACKEND="garage",
                    STORAGE_ENDPOINT="http://storage.internal:3900",
                    STORAGE_BUCKET="nightingale-private",
                    STORAGE_KEY="GKtest",
                    STORAGE_SECRET="secret",
                )

            with self.assertRaises(ValidationError):
                StorageSettings(
                    _env_file=None,
                    STORAGE_BACKEND="garage",
                    STORAGE_ENDPOINT="https://storage.internal:3900",
                    STORAGE_BUCKET="nightingale-private",
                    STORAGE_ALLOW_INSECURE_HTTP=True,
                    STORAGE_KEY="GKtest",
                    STORAGE_SECRET="secret",
                )

            valid = StorageSettings(
                _env_file=None,
                STORAGE_BACKEND="garage",
                STORAGE_ENDPOINT="https://storage.internal:3900/",
                STORAGE_BUCKET="nightingale-private",
                STORAGE_KEY="GKtest",
                STORAGE_SECRET="secret",
            )
            self.assertEqual(valid.STORAGE_ENDPOINT, "https://storage.internal:3900")

    def test_development_garage_http_rules(self) -> None:
        with patch.object(api_settings, "environment", "development"):
            loopback = StorageSettings(
                _env_file=None,
                STORAGE_BACKEND="garage",
                STORAGE_ENDPOINT="http://127.0.0.1:3900",
                STORAGE_BUCKET="nightingale-private",
                STORAGE_KEY="GKtest",
                STORAGE_SECRET="secret",
            )
            self.assertEqual(loopback.STORAGE_BUCKET, "nightingale-private")

            with self.assertRaises(ValidationError):
                StorageSettings(
                    _env_file=None,
                    STORAGE_BACKEND="garage",
                    STORAGE_ENDPOINT="http://garage:3900",
                    STORAGE_BUCKET="nightingale-private",
                    STORAGE_KEY="GKtest",
                    STORAGE_SECRET="secret",
                )

            allowed = StorageSettings(
                _env_file=None,
                STORAGE_BACKEND="garage",
                STORAGE_ENDPOINT="http://garage:3900",
                STORAGE_BUCKET="nightingale-private",
                STORAGE_KEY="GKtest",
                STORAGE_SECRET="secret",
                STORAGE_ALLOW_INSECURE_HTTP=True,
            )
            self.assertTrue(allowed.STORAGE_ALLOW_INSECURE_HTTP)


if __name__ == "__main__":
    unittest.main()
