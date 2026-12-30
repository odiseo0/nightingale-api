from __future__ import annotations

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Literal

from src.settings._helpers import (
    has_control_chars,
    normalize_optional_text,
    normalize_smtp_host,
    validate_positive_timeout,
    validate_single_email_address,
)
from src.settings.communications_settings import SMTPSettings, smtp_settings

MailSendOutcome = Literal["sent", "temp_failure", "perm_failure"]
SMTPTransportMode = Literal["plain", "starttls", "ssl"]


@dataclass(frozen=True, slots=True)
class MailSendResult:
    outcome: MailSendOutcome
    error_code: str | None = None
    error_detail: str | None = None


class MailerNotConfiguredError(Exception):
    """Raised when SMTP host settings are missing."""


def _classify_smtp_code(code: int, *, fallback_code: str) -> MailSendResult:
    if 400 <= code < 500:
        return MailSendResult(
            outcome="temp_failure",
            error_code=f"smtp_{code}",
            error_detail="Temporary SMTP error",
        )
    if code >= 500:
        return MailSendResult(
            outcome="perm_failure",
            error_code=f"smtp_{code}",
            error_detail="Permanent SMTP rejection",
        )
    return MailSendResult(
        outcome="temp_failure",
        error_code=fallback_code,
        error_detail="Unexpected SMTP response",
    )


class SMTPMailer:
    def __init__(
        self,
        *,
        host: str,
        port: int = 1025,
        tls_mode: SMTPTransportMode = "plain",
        from_address: str = "no-reply@nightingale.local",
        username: str | None = None,
        password: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        normalized_host = normalize_smtp_host(host, label="SMTP host")
        if normalized_host is None:
            raise ValueError("SMTP host must not be empty")
        if isinstance(port, bool) or not 1 <= port <= 65535:
            raise ValueError("SMTP port must be between 1 and 65535")
        if tls_mode not in ("plain", "starttls", "ssl"):
            raise ValueError("SMTP tls_mode must be 'plain', 'starttls', or 'ssl'")
        validated_timeout = validate_positive_timeout(
            timeout_seconds, label="SMTP timeout_seconds"
        )
        validated_from = validate_single_email_address(
            from_address, label="SMTP from_address"
        )
        normalized_user = normalize_optional_text(username, label="SMTP username")
        normalized_password: str | None = None
        if password is not None:
            if has_control_chars(password):
                raise ValueError("SMTP password contains invalid characters")
            stripped_password = password.strip()
            normalized_password = stripped_password if stripped_password else None
        if (normalized_user is not None) != (normalized_password is not None):
            raise ValueError("SMTP username and password must be provided together")

        self._host = normalized_host
        self._port = port
        self._tls_mode = tls_mode
        self._from_address = validated_from
        self._username = normalized_user
        self._password = normalized_password
        self._timeout_seconds = validated_timeout

    @classmethod
    def from_settings(cls, settings: SMTPSettings = smtp_settings) -> SMTPMailer:
        if not settings.host:
            raise MailerNotConfiguredError("SMTP_HOST must be configured")
        return cls(
            host=settings.host,
            port=settings.port,
            tls_mode=settings.tls_mode,
            from_address=settings.from_address,
            username=settings.username,
            password=settings.get_password(),
            timeout_seconds=settings.timeout_seconds,
        )

    def _send_sync(self, message: EmailMessage) -> None:
        if self._tls_mode == "ssl":
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                self._host,
                self._port,
                timeout=self._timeout_seconds,
                context=context,
            ) as client:
                if self._username and self._password is not None:
                    client.login(self._username, self._password)
                refused = client.send_message(message)
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)
            return

        with smtplib.SMTP(
            self._host, self._port, timeout=self._timeout_seconds
        ) as client:
            if self._tls_mode == "starttls":
                context = ssl.create_default_context()
                client.ehlo()
                client.starttls(context=context)
                client.ehlo()
            if self._username and self._password is not None:
                client.login(self._username, self._password)
            refused = client.send_message(message)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)

    async def send_email(
        self,
        *,
        to_address: str,
        subject: str,
        text_body: str,
        html_body: str | None = None,
        from_address: str | None = None,
    ) -> MailSendResult:
        raw_sender = from_address if from_address is not None else self._from_address
        try:
            validated_to = validate_single_email_address(
                to_address, label="to_address"
            )
            validated_sender = validate_single_email_address(
                raw_sender, label="from_address"
            )
            if has_control_chars(subject):
                raise ValueError("subject contains invalid characters")
        except ValueError:
            return MailSendResult(
                outcome="perm_failure",
                error_code="invalid_header",
                error_detail="Email headers are invalid",
            )

        message = EmailMessage()
        message["From"] = validated_sender
        message["To"] = validated_to
        message["Subject"] = subject
        message.set_content(text_body, subtype="plain", charset="utf-8")
        if html_body is not None:
            message.add_alternative(html_body, subtype="html", charset="utf-8")

        try:
            await asyncio.to_thread(self._send_sync, message)
        except smtplib.SMTPAuthenticationError:
            return MailSendResult(
                outcome="perm_failure",
                error_code="smtp_auth_failed",
                error_detail="SMTP authentication failed",
            )
        except smtplib.SMTPRecipientsRefused as error:
            codes = [code for code, _ in error.recipients.values()]
            if any(code >= 500 for code in codes):
                return MailSendResult(
                    outcome="perm_failure",
                    error_code="smtp_recipient_refused",
                    error_detail="Recipient permanently rejected by SMTP server",
                )
            return MailSendResult(
                outcome="temp_failure",
                error_code="smtp_recipient_temp_refused",
                error_detail="Recipient temporarily rejected by SMTP server",
            )
        except smtplib.SMTPSenderRefused as error:
            return _classify_smtp_code(
                error.smtp_code, fallback_code="smtp_sender_refused"
            )
        except smtplib.SMTPDataError as error:
            return _classify_smtp_code(
                error.smtp_code, fallback_code="smtp_data_error"
            )
        except smtplib.SMTPResponseException as error:
            return _classify_smtp_code(
                error.smtp_code, fallback_code="smtp_response_error"
            )
        except (smtplib.SMTPException, OSError, TimeoutError):
            return MailSendResult(
                outcome="temp_failure",
                error_code="smtp_transport_error",
                error_detail="Could not deliver email over SMTP",
            )

        return MailSendResult(outcome="sent")
