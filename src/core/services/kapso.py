from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import weakref
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import httpx

from src.settings._helpers import (
    has_control_chars,
    validate_http_endpoint,
    validate_identifier_segment,
    validate_positive_timeout,
)
from src.settings.communications_settings import KapsoSettings, kapso_settings

_logger = logging.getLogger(__name__)
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")

KapsoSendOutcome = Literal["sent", "temp_failure", "perm_failure", "outcome_unknown"]


class _KeepAliveTransport(httpx.AsyncHTTPTransport):
    async def aclose(self) -> None:
        return None


_SHARED_TRANSPORTS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, _KeepAliveTransport
] = weakref.WeakKeyDictionary()


async def close_transports() -> None:
    loop = asyncio.get_running_loop()
    transport = _SHARED_TRANSPORTS.pop(loop, None)
    if transport is not None:
        await httpx.AsyncHTTPTransport.aclose(transport)


def _shared_transport() -> _KeepAliveTransport:
    loop = asyncio.get_running_loop()
    transport = _SHARED_TRANSPORTS.get(loop)
    if transport is None:
        transport = _KeepAliveTransport(
            limits=httpx.Limits(max_keepalive_connections=8, max_connections=20)
        )
        _SHARED_TRANSPORTS[loop] = transport
    return transport


@dataclass(frozen=True, slots=True)
class KapsoSendResult:
    outcome: KapsoSendOutcome
    provider_message_id: str | None = None
    status_code: int | None = None
    error_code: str | None = None
    error_detail: str | None = None


@dataclass(frozen=True, slots=True)
class KapsoMessageRecord:
    provider_message_id: str
    status: str | None


class KapsoNotConfiguredError(Exception):
    """Raised when Kapso credentials or phone_number_id are not configured."""


class KapsoError(Exception):
    """Safe Kapso error without leaking API keys or internal URLs."""

    def __init__(self, code: str, status_code: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def verify_webhook_signature(
    raw_body: bytes, signature_header: str | None, secret: str
) -> bool:
    """Verify X-Webhook-Signature HMAC-SHA256 in constant time over raw bytes."""
    if not secret or not signature_header:
        return False

    candidate = signature_header.strip()
    if candidate.lower().startswith("sha256="):
        candidate = candidate[7:].strip()

    if len(candidate) != 64 or not all(ch in _HEX_CHARS for ch in candidate):
        return False

    expected = hmac.new(
        secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, candidate.lower())


def _extract_provider_message_id(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        return None
    first = messages[0]
    if not isinstance(first, dict):
        return None
    msg_id = first.get("id")
    if isinstance(msg_id, str) and msg_id.strip():
        return msg_id.strip()
    return None


def _parse_message_records(payload: object) -> list[KapsoMessageRecord]:
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    records: list[KapsoMessageRecord] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        msg_id = item.get("id")
        if not isinstance(msg_id, str) or not msg_id.strip():
            continue
        raw_status = item.get("status")
        if not isinstance(raw_status, str):
            kapso_meta = item.get("kapso")
            if isinstance(kapso_meta, dict):
                raw_status = kapso_meta.get("status")
        status = (
            raw_status.strip()
            if isinstance(raw_status, str) and raw_status.strip()
            else None
        )
        records.append(KapsoMessageRecord(provider_message_id=msg_id.strip(), status=status))
    return records


def _validate_non_empty_field(value: str, *, label: str) -> str:
    if has_control_chars(value):
        raise ValueError(f"{label} contains invalid characters")
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} must not be empty")
    return stripped


class KapsoClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        phone_number_id: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        validated_url = validate_http_endpoint(base_url, label="Kapso base_url")
        validated_api_key = _validate_non_empty_field(api_key, label="Kapso api_key")
        validated_phone_id = validate_identifier_segment(
            phone_number_id, label="Kapso phone_number_id"
        )
        validated_timeout = validate_positive_timeout(
            timeout_seconds, label="Kapso timeout_seconds"
        )
        self._base_url = validated_url
        self._api_key = validated_api_key
        self._phone_number_id = validated_phone_id
        self._timeout_seconds = validated_timeout
        self._transport = transport

    @classmethod
    def from_settings(
        cls, settings: KapsoSettings = kapso_settings
    ) -> KapsoClient:
        api_key = settings.get_api_key()
        phone_number_id = settings.phone_number_id
        if not api_key or not phone_number_id:
            raise KapsoNotConfiguredError(
                "KAPSO_API_KEY and KAPSO_PHONE_NUMBER_ID must be configured"
            )
        return cls(
            base_url=settings.base_url,
            api_key=api_key,
            phone_number_id=phone_number_id,
            timeout_seconds=settings.timeout_seconds,
        )

    def _build_client(self) -> httpx.AsyncClient:
        transport = self._transport
        if transport is None and httpx.AsyncClient is _REAL_ASYNC_CLIENT:
            transport = _shared_transport()
        return httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=transport,
            follow_redirects=False,
        )

    def _messages_url(self, phone_number_id: str | None) -> str:
        if phone_number_id is None:
            effective_phone_id = self._phone_number_id
        else:
            effective_phone_id = validate_identifier_segment(
                phone_number_id, label="Kapso phone_number_id"
            )
        return f"{self._base_url}/{effective_phone_id}/messages"

    async def send_template_message(
        self,
        *,
        to_e164: str,
        template_name: str,
        language_code: str = "es",
        components: Sequence[dict[str, object]] | None = None,
        phone_number_id: str | None = None,
    ) -> KapsoSendResult:
        validated_to = _validate_non_empty_field(to_e164, label="to_e164")
        validated_template = _validate_non_empty_field(
            template_name, label="template_name"
        )
        validated_lang = _validate_non_empty_field(
            language_code, label="language_code"
        )
        url = self._messages_url(phone_number_id)
        template_body: dict[str, object] = {
            "name": validated_template,
            "language": {"code": validated_lang},
        }
        if components:
            template_body["components"] = list(components)

        payload: dict[str, object] = {
            "messaging_product": "whatsapp",
            "to": validated_to,
            "type": "template",
            "template": template_body,
        }
        headers = {
            "X-API-Key": self._api_key,
            "Content-Type": "application/json",
        }

        try:
            async with self._build_client() as client:
                response = await client.post(url, json=payload, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            return KapsoSendResult(
                outcome="temp_failure",
                error_code="connect_failed",
                error_detail="Could not connect to Kapso",
            )
        except (
            httpx.TimeoutException,
            httpx.ReadError,
            httpx.WriteError,
            httpx.RemoteProtocolError,
        ):
            # Per CM-D06, post-send timeouts/resets must be reconciled before retrying.
            return KapsoSendResult(
                outcome="outcome_unknown",
                error_code="network_ambiguous",
                error_detail="Ambiguous network error after sending request to Kapso",
            )
        except httpx.HTTPError:
            return KapsoSendResult(
                outcome="outcome_unknown",
                error_code="network_ambiguous",
                error_detail="HTTP client error while contacting Kapso",
            )

        status_code = response.status_code
        if 200 <= status_code < 300:
            try:
                body: object = response.json()
            except ValueError:
                return KapsoSendResult(
                    outcome="outcome_unknown",
                    status_code=status_code,
                    error_code="invalid_response",
                    error_detail="Kapso returned non-JSON success response",
                )
            msg_id = _extract_provider_message_id(body)
            if msg_id is None:
                return KapsoSendResult(
                    outcome="outcome_unknown",
                    status_code=status_code,
                    error_code="missing_message_id",
                    error_detail="Kapso response did not include messages[0].id",
                )
            return KapsoSendResult(
                outcome="sent",
                provider_message_id=msg_id,
                status_code=status_code,
            )

        if status_code == 504:
            # Gateway timeout between Kapso and Meta leaves delivery ambiguous (CM-D06).
            return KapsoSendResult(
                outcome="outcome_unknown",
                status_code=status_code,
                error_code="http_504",
                error_detail="Gateway timeout returned by Kapso",
            )

        if 300 <= status_code < 400 or status_code in (408, 429) or status_code >= 500:
            return KapsoSendResult(
                outcome="temp_failure",
                status_code=status_code,
                error_code=f"http_{status_code}",
                error_detail="Temporary error returned by Kapso",
            )

        return KapsoSendResult(
            outcome="perm_failure",
            status_code=status_code,
            error_code=f"http_{status_code}",
            error_detail="Permanent error returned by Kapso",
        )

    async def fetch_messages(
        self, *, phone_number_id: str | None = None, limit: int = 20
    ) -> list[KapsoMessageRecord]:
        if isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("Kapso fetch limit must be between 1 and 100")
        url = self._messages_url(phone_number_id)
        headers = {"X-API-Key": self._api_key}
        params = {"fields": "kapso(default)", "limit": str(limit)}

        try:
            async with self._build_client() as client:
                response = await client.get(url, headers=headers, params=params)
        except httpx.HTTPError as error:
            _logger.warning("Kapso message lookup failed (%s)", type(error).__name__)
            raise KapsoError("network_error") from error

        if not 200 <= response.status_code < 300:
            raise KapsoError("http_error", status_code=response.status_code)

        try:
            body: object = response.json()
        except ValueError as error:
            raise KapsoError("invalid_response", status_code=response.status_code) from error

        return _parse_message_records(body)
