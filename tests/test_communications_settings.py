import unittest
from unittest.mock import patch

from pydantic import ValidationError

from src.settings.api_settings import api_settings
from src.settings.communications_settings import KapsoSettings, SMTPSettings


class CommunicationsSettingsTests(unittest.TestCase):
    def test_defaults_load_disabled_without_secrets(self) -> None:
        kapso = KapsoSettings(_env_file=None)
        smtp = SMTPSettings(_env_file=None)

        self.assertFalse(kapso.enabled)
        self.assertEqual(kapso.base_url, "https://api.kapso.ai/meta/whatsapp/v24.0")
        self.assertIsNone(kapso.get_api_key())
        self.assertIsNone(kapso.get_webhook_secret())

        self.assertFalse(smtp.enabled)
        self.assertEqual(smtp.port, 1025)
        self.assertEqual(smtp.tls_mode, "plain")
        self.assertIsNone(smtp.get_password())

        with (
            patch.object(kapso, "api_key", "plain-kapso-key"),
            patch.object(kapso, "webhook_secret", "plain-webhook-secret"),
            patch.object(smtp, "password", "plain-smtp-password"),
        ):
            self.assertEqual(kapso.get_api_key(), "plain-kapso-key")
            self.assertEqual(kapso.get_webhook_secret(), "plain-webhook-secret")
            self.assertEqual(smtp.get_password(), "plain-smtp-password")

    def test_secrets_are_hidden_in_repr_and_validation_errors(self) -> None:
        kapso_secret = "kapso-super-secret-value-123"
        webhook_secret = "webhook-super-secret-value-456"
        smtp_password = "smtp-super-secret-value-789"

        kapso = KapsoSettings(
            _env_file=None,
            api_key=kapso_secret,
            webhook_secret=webhook_secret,
        )
        smtp = SMTPSettings(_env_file=None, password=smtp_password, username="user")

        self.assertNotIn(kapso_secret, repr(kapso))
        self.assertNotIn(webhook_secret, repr(kapso))
        self.assertNotIn(smtp_password, repr(smtp))

        with self.assertRaises(ValidationError) as ctx:
            KapsoSettings(_env_file=None, api_key="bad\nkey-value")
        self.assertNotIn("bad\nkey-value", str(ctx.exception))

        with self.assertRaises(ValidationError) as ctx_smtp:
            SMTPSettings(_env_file=None, password="bad\rpassword", username="user")
        self.assertNotIn("bad\rpassword", str(ctx_smtp.exception))

    def test_kapso_base_url_scheme_phone_id_and_enabled_requirements(self) -> None:
        with patch.object(api_settings, "environment", "development"):
            local = KapsoSettings(
                _env_file=None,
                base_url="http://127.0.0.1:9001/meta/whatsapp/v24.0/",
            )
            self.assertEqual(local.base_url, "http://127.0.0.1:9001/meta/whatsapp/v24.0")

            with self.assertRaises(ValidationError):
                KapsoSettings(_env_file=None, base_url="http://api.kapso.ai/v24.0")

            for bad_phone_id in ("../evil", "123/456", "id with space", ".."):
                with self.assertRaises(ValidationError):
                    KapsoSettings(_env_file=None, phone_number_id=bad_phone_id)

            with self.assertRaises(ValidationError):
                KapsoSettings(_env_file=None, enabled=True)

            with self.assertRaises(ValidationError):
                KapsoSettings(_env_file=None, enabled=True, api_key="key-only")

            enabled = KapsoSettings(
                _env_file=None,
                enabled=True,
                api_key="key-123",
                phone_number_id="100200300",
            )
            self.assertTrue(enabled.enabled)

        with patch.object(api_settings, "environment", "production"):
            with self.assertRaises(ValidationError):
                KapsoSettings(_env_file=None, base_url="http://127.0.0.1:9001")

    def test_smtp_tls_rules_credentials_pair_and_header_validation(self) -> None:
        with patch.object(api_settings, "environment", "development"):
            loopback = SMTPSettings(
                _env_file=None,
                enabled=True,
                host="127.0.0.1",
                tls_mode="plain",
            )
            self.assertEqual(loopback.host, "127.0.0.1")

            bracketed_ipv6 = SMTPSettings(
                _env_file=None,
                enabled=True,
                host="[::1]",
                tls_mode="plain",
            )
            self.assertEqual(bracketed_ipv6.host, "::1")

            with self.assertRaises(ValidationError):
                SMTPSettings(_env_file=None, username="only-user")

            with self.assertRaises(ValidationError):
                SMTPSettings(_env_file=None, password="only-password")

            with self.assertRaises(ValidationError):
                SMTPSettings(_env_file=None, host="mail pit.local")

            with self.assertRaises(ValidationError):
                SMTPSettings(
                    _env_file=None,
                    enabled=True,
                    host="mailpit",
                    tls_mode="plain",
                    allow_insecure_plain=False,
                )

            docker_mailpit = SMTPSettings(
                _env_file=None,
                enabled=True,
                host="mailpit",
                tls_mode="plain",
                allow_insecure_plain=True,
            )
            self.assertTrue(docker_mailpit.allow_insecure_plain)

            with self.assertRaises(ValidationError):
                SMTPSettings(_env_file=None, enabled=True)

            with self.assertRaises(ValidationError):
                SMTPSettings(
                    _env_file=None,
                    from_address="noreply@nightingale.local\r\nBcc: evil@example.com",
                )

            with self.assertRaises(ValidationError):
                SMTPSettings(
                    _env_file=None,
                    from_address="a@example.com, b@example.com",
                )

            with self.assertRaises(ValidationError):
                SMTPSettings(_env_file=None, host="smtp.example.com\n")

        with patch.object(api_settings, "environment", "production"):
            with self.assertRaises(ValidationError):
                SMTPSettings(_env_file=None, allow_insecure_plain=True)

            with self.assertRaises(ValidationError):
                SMTPSettings(
                    _env_file=None,
                    enabled=True,
                    host="127.0.0.1",
                    tls_mode="plain",
                )

            secure = SMTPSettings(
                _env_file=None,
                enabled=True,
                host="smtp.example.com",
                port=587,
                tls_mode="starttls",
            )
            self.assertEqual(secure.tls_mode, "starttls")


if __name__ == "__main__":
    unittest.main()
