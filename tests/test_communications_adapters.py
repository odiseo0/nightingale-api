import hashlib
import hmac
import json
import smtplib
import unittest
from typing import Annotated
from unittest.mock import MagicMock, patch

import httpx
from fastapi import Depends, FastAPI

from src.core.schema.http import read_raw_body
from src.core.services.kapso import (
    KapsoClient,
    KapsoError,
    verify_webhook_signature,
)
from src.core.services.mailer import SMTPMailer


class CommunicationsAdaptersTests(unittest.IsolatedAsyncioTestCase):
    def test_verify_webhook_signature(self) -> None:
        secret = "test-webhook-secret"
        raw_body = b'{"event":"whatsapp.message.delivered","id":"evt-1"}'
        digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

        self.assertTrue(verify_webhook_signature(raw_body, digest, secret))
        self.assertTrue(verify_webhook_signature(raw_body, f"sha256={digest}", secret))
        self.assertTrue(verify_webhook_signature(raw_body, digest.upper(), secret))
        self.assertFalse(verify_webhook_signature(raw_body + b" ", digest, secret))
        self.assertFalse(verify_webhook_signature(raw_body, "0" * 64, secret))
        self.assertFalse(verify_webhook_signature(raw_body, None, secret))
        self.assertFalse(verify_webhook_signature(raw_body, digest, ""))

    async def test_kapso_send_template_success_and_error_classification(self) -> None:
        captured: dict[str, object] = {}

        def ok_handler(request: httpx.Request) -> httpx.Response:
            captured["method"] = request.method
            captured["url"] = str(request.url)
            captured["api_key"] = request.headers.get("x-api-key")
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(200, json={"messages": [{"id": "wamid.123"}]})

        client = KapsoClient(
            base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
            api_key="kapso-secret-key",
            phone_number_id="5551234",
            transport=httpx.MockTransport(ok_handler),
        )
        result = await client.send_template_message(
            to_e164="+584121234567",
            template_name="appointment_reminder",
            language_code="es",
            components=[{"type": "body", "parameters": [{"type": "text", "text": "Ana"}]}],
        )

        self.assertEqual(result.outcome, "sent")
        self.assertEqual(result.provider_message_id, "wamid.123")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(
            captured["url"], "https://api.kapso.ai/meta/whatsapp/v24.0/5551234/messages"
        )
        self.assertEqual(captured["api_key"], "kapso-secret-key")
        body = captured["body"]
        assert isinstance(body, dict)
        self.assertEqual(body["type"], "template")
        self.assertEqual(body["messaging_product"], "whatsapp")

        for status_code, expected in (
            (302, "temp_failure"),
            (408, "temp_failure"),
            (429, "temp_failure"),
            (503, "temp_failure"),
            (504, "outcome_unknown"),
            (400, "perm_failure"),
        ):
            def status_handler(
                request: httpx.Request, code: int = status_code
            ) -> httpx.Response:
                return httpx.Response(code, json={"error": {"message": "fail"}})

            err_client = KapsoClient(
                base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
                api_key="kapso-secret-key",
                phone_number_id="5551234",
                transport=httpx.MockTransport(status_handler),
            )
            outcome = await err_client.send_template_message(
                to_e164="+584121234567",
                template_name="appointment_reminder",
            )
            self.assertEqual(outcome.outcome, expected, f"status={status_code}")
            self.assertNotIn("kapso-secret-key", outcome.error_detail or "")

        for bad_timeout in (float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                KapsoClient(
                    base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
                    api_key="kapso-secret-key",
                    phone_number_id="5551234",
                    timeout_seconds=bad_timeout,
                )

        for bad_phone_id in ("", "   ", "../evil", "123/456"):
            with self.assertRaises(ValueError):
                await client.send_template_message(
                    to_e164="+584121234567",
                    template_name="appointment_reminder",
                    phone_number_id=bad_phone_id,
                )

        def missing_id_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"messages": []})

        missing_id_client = KapsoClient(
            base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
            api_key="kapso-secret-key",
            phone_number_id="5551234",
            transport=httpx.MockTransport(missing_id_handler),
        )
        missing_id_result = await missing_id_client.send_template_message(
            to_e164="+584121234567",
            template_name="appointment_reminder",
        )
        self.assertEqual(missing_id_result.outcome, "outcome_unknown")

    async def test_kapso_network_errors_map_safely(self) -> None:
        cases = (
            (httpx.ReadTimeout("timeout"), "outcome_unknown"),
            (httpx.RemoteProtocolError("reset"), "outcome_unknown"),
            (httpx.ConnectError("refused"), "temp_failure"),
            (httpx.PoolTimeout("pool busy"), "temp_failure"),
        )
        for exc, expected in cases:
            def raise_handler(
                request: httpx.Request, error: Exception = exc
            ) -> httpx.Response:
                raise error

            client = KapsoClient(
                base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
                api_key="kapso-secret-key",
                phone_number_id="5551234",
                transport=httpx.MockTransport(raise_handler),
            )
            result = await client.send_template_message(
                to_e164="+584121234567",
                template_name="appointment_reminder",
            )
            self.assertEqual(result.outcome, expected)

    async def test_kapso_fetch_messages_limit_and_safe_error(self) -> None:
        seen_query: dict[str, str] = {}

        def list_handler(request: httpx.Request) -> httpx.Response:
            seen_query.update(dict(request.url.params))
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "wamid.1", "status": "delivered"},
                        {"id": "wamid.2", "kapso": {"status": "read"}},
                    ]
                },
            )

        client = KapsoClient(
            base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
            api_key="kapso-secret-key",
            phone_number_id="5551234",
            transport=httpx.MockTransport(list_handler),
        )
        for bad_limit in (0, -1, 101, True):
            with self.assertRaises(ValueError):
                await client.fetch_messages(limit=bad_limit)

        records = await client.fetch_messages(limit=15)
        self.assertEqual(seen_query["fields"], "kapso(default)")
        self.assertEqual(seen_query["limit"], "15")
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].provider_message_id, "wamid.1")
        self.assertEqual(records[0].status, "delivered")
        self.assertEqual(records[1].status, "read")

        def fail_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, text="internal error")

        fail_client = KapsoClient(
            base_url="https://api.kapso.ai/meta/whatsapp/v24.0",
            api_key="kapso-secret-key",
            phone_number_id="5551234",
            transport=httpx.MockTransport(fail_handler),
        )
        with self.assertRaises(KapsoError) as ctx:
            await fail_client.fetch_messages()
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertNotIn("kapso-secret-key", str(ctx.exception))

    async def test_smtp_mailer_modes_validation_and_errors(self) -> None:
        with self.assertRaises(ValueError):
            SMTPMailer(host="127.0.0.1", username="only-user")

        invalid_smtp_kwargs: dict[str, str] = {"host": "127.0.0.1", "tls_mode": "tls"}
        with self.assertRaises(ValueError):
            SMTPMailer(**invalid_smtp_kwargs)

        for bad_timeout in (float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                SMTPMailer(host="127.0.0.1", timeout_seconds=bad_timeout)

        mock_smtp = MagicMock()
        mock_smtp.__enter__.return_value = mock_smtp
        mock_smtp.send_message.return_value = {}

        with patch("src.core.services.mailer.smtplib.SMTP", return_value=mock_smtp) as cls_smtp:
            mailer = SMTPMailer(
                host="127.0.0.1",
                port=1025,
                tls_mode="plain",
                from_address="no-reply@nightingale.local",
            )
            res = await mailer.send_email(
                to_address="paciente@example.com",
                subject="Recordatorio de cita médico",
                text_body="Hola, su cita está programada mañana.",
                html_body="<p>Hola, su cita está programada mañana.</p>",
            )
            self.assertEqual(res.outcome, "sent")
            cls_smtp.assert_called_once()
            mock_smtp.starttls.assert_not_called()
            sent_msg = mock_smtp.send_message.call_args.args[0]
            self.assertEqual(sent_msg["To"], "paciente@example.com")
            self.assertIn("médico", sent_msg["Subject"])
            self.assertTrue(sent_msg.is_multipart())

        # Partial/silent refused recipient dict must not report sent
        mock_refused = MagicMock()
        mock_refused.__enter__.return_value = mock_refused
        mock_refused.send_message.return_value = {
            "paciente@example.com": (550, b"User unknown")
        }
        with patch("src.core.services.mailer.smtplib.SMTP", return_value=mock_refused):
            mailer = SMTPMailer(host="127.0.0.1")
            res = await mailer.send_email(
                to_address="paciente@example.com",
                subject="Test",
                text_body="Body",
            )
            self.assertEqual(res.outcome, "perm_failure")
            self.assertEqual(res.error_code, "smtp_recipient_refused")

        mock_starttls = MagicMock()
        mock_starttls.__enter__.return_value = mock_starttls
        mock_starttls.send_message.return_value = {}
        with patch("src.core.services.mailer.smtplib.SMTP", return_value=mock_starttls):
            mailer = SMTPMailer(
                host="smtp.example.com",
                port=587,
                tls_mode="starttls",
                username="user",
                password="secret-password",
            )
            res = await mailer.send_email(
                to_address="paciente@example.com",
                subject="Test",
                text_body="Body",
            )
            self.assertEqual(res.outcome, "sent")
            mock_starttls.starttls.assert_called_once()
            mock_starttls.login.assert_called_once_with("user", "secret-password")

        mock_ssl = MagicMock()
        mock_ssl.__enter__.return_value = mock_ssl
        mock_ssl.send_message.return_value = {}
        with patch("src.core.services.mailer.smtplib.SMTP_SSL", return_value=mock_ssl) as cls_ssl:
            mailer = SMTPMailer(host="smtp.example.com", port=465, tls_mode="ssl")
            res = await mailer.send_email(
                to_address="paciente@example.com",
                subject="SSL",
                text_body="Body",
            )
            self.assertEqual(res.outcome, "sent")
            cls_ssl.assert_called_once()

        # Header injection and multi-recipient rejection
        mailer = SMTPMailer(host="127.0.0.1")
        for bad_recipient in (
            "user@example.com\r\nBcc: x@y.com",
            "a@example.com, b@example.com",
            "a@example.com; b@example.com",
            "not-an-email",
        ):
            bad = await mailer.send_email(
                to_address=bad_recipient,
                subject="Hi",
                text_body="Body",
            )
            self.assertEqual(bad.outcome, "perm_failure")
            self.assertEqual(bad.error_code, "invalid_header")

        # SMTP error classification without leaking password
        error_cases = (
            (smtplib.SMTPAuthenticationError(535, b"auth bad"), "perm_failure"),
            (smtplib.SMTPDataError(450, b"try again"), "temp_failure"),
            (smtplib.SMTPDataError(550, b"rejected"), "perm_failure"),
            (OSError("connection down"), "temp_failure"),
        )
        for exc, expected in error_cases:
            failing_smtp = MagicMock()
            failing_smtp.__enter__.return_value = failing_smtp
            failing_smtp.send_message.side_effect = exc
            with patch("src.core.services.mailer.smtplib.SMTP", return_value=failing_smtp):
                mailer = SMTPMailer(
                    host="127.0.0.1",
                    username="user",
                    password="secret-password",
                )
                res = await mailer.send_email(
                    to_address="paciente@example.com",
                    subject="Err",
                    text_body="Body",
                )
                self.assertEqual(res.outcome, expected)
                self.assertNotIn("secret-password", res.error_detail or "")

    async def test_read_raw_body_dependency(self) -> None:
        app = FastAPI()

        @app.post("/echo")
        async def echo(raw_body: Annotated[bytes, Depends(read_raw_body)]) -> dict[str, int]:
            return {"length": len(raw_body)}

        payload = b'{"a": 1, "b":  2}'
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post("/echo", content=payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"length": len(payload)})


if __name__ == "__main__":
    unittest.main()
