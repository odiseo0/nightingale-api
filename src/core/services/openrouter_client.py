from __future__ import annotations

import asyncio
import json
import logging
import weakref
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import httpx

from src.settings.api_settings import api_settings

_logger = logging.getLogger(__name__)
_REAL_ASYNC_CLIENT = httpx.AsyncClient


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
class OpenRouterMessage:
    role: str
    content: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class OpenRouterCompletionResult:
    generation_id: str | None
    content: str = field(repr=False)
    finish_reason: str | None
    prompt_tokens: int
    completion_tokens: int
    provider_cost_usd: Decimal | None


class OpenRouterNotConfiguredError(Exception):
    """Raised when API_OPENROUTER_API_KEY is not configured."""


class OpenRouterError(Exception):
    """Safe upstream failure without prompts, responses, or raw upstream body."""

    def __init__(self, code: str, status_code: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


_PG_INT_MAX = 2_147_483_647


def _parse_nonneg_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 0 <= value <= _PG_INT_MAX:
        return value
    return None


def _parse_nonneg_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() and value >= 0 else None
    if isinstance(value, int):
        return Decimal(value) if value >= 0 else None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            parsed = Decimal(stripped)
        except InvalidOperation:
            return None
        return parsed if parsed.is_finite() and parsed >= 0 else None
    return None


def _classify_http_error(status_code: int) -> str:
    if status_code == 429:
        return "upstream_rate_limited"
    if status_code == 404:
        return "upstream_zdr_unavailable"
    return "upstream_error"


async def create_chat_completion(
    *,
    model_slug: str,
    messages: Sequence[OpenRouterMessage],
    max_tokens: int,
    temperature: Decimal | None = None,
) -> OpenRouterCompletionResult:
    """Call OpenRouter Chat Completions strictly with ZDR-only routing.

    Never logs or attaches prompts, completions, or raw upstream bodies to errors.
    Uses json.loads(..., parse_float=Decimal) so usage.cost never touches float.
    """
    secret = api_settings.openrouter_api_key
    api_key = secret.get_secret_value().strip() if secret is not None else ""
    if not api_key:
        raise OpenRouterNotConfiguredError("OpenRouter API key is not configured")

    base_url = api_settings.openrouter_base_url.rstrip("/")
    url = f"{base_url}/chat/completions"

    body: dict[str, object] = {
        "model": model_slug,
        "messages": [{"role": m.role, "content": m.content} for m in messages],
        "max_tokens": max_tokens,
        "provider": {
            "data_collection": "deny",
            "zdr": True,
            "allow_fallbacks": False,
        },
        "usage": {"include": True},
    }
    if temperature is not None:
        # Non-monetary sampling knob encoded as standard JSON number.
        body["temperature"] = float(temperature)

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": api_settings.openrouter_app_url,
        "X-Title": api_settings.openrouter_app_title,
    }
    timeout = httpx.Timeout(api_settings.openrouter_timeout_seconds)

    try:
        async with asyncio.timeout(api_settings.openrouter_timeout_seconds):
            if httpx.AsyncClient is _REAL_ASYNC_CLIENT:
                async with httpx.AsyncClient(
                    timeout=timeout, transport=_shared_transport()
                ) as client:
                    response = await client.post(url, headers=headers, json=body)
            else:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(url, headers=headers, json=body)
    except (TimeoutError, httpx.TimeoutException) as exc:
        _logger.warning("OpenRouter request timed out model_slug=%s", model_slug)
        raise OpenRouterError("upstream_timeout") from exc
    except httpx.HTTPError as exc:
        _logger.warning("OpenRouter transport error model_slug=%s", model_slug)
        raise OpenRouterError("upstream_error") from exc

    if response.status_code >= 400:
        code = _classify_http_error(response.status_code)
        _logger.warning(
            "OpenRouter HTTP error status=%d code=%s model_slug=%s",
            response.status_code,
            code,
            model_slug,
        )
        raise OpenRouterError(code, status_code=response.status_code)

    try:
        payload = json.loads(response.content, parse_float=Decimal)
    except (ValueError, UnicodeDecodeError) as exc:
        _logger.warning(
            "OpenRouter returned invalid JSON model_slug=%s", model_slug
        )
        raise OpenRouterError(
            "invalid_upstream_response", status_code=response.status_code
        ) from exc

    if not isinstance(payload, dict):
        raise OpenRouterError(
            "invalid_upstream_response", status_code=response.status_code
        )

    raw_id = payload.get("id")
    generation_id = (
        raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else None
    )

    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise OpenRouterError(
            "invalid_upstream_response", status_code=response.status_code
        )
    first_choice = choices[0]
    message = first_choice.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise OpenRouterError(
            "invalid_upstream_response", status_code=response.status_code
        )
    content = message["content"]
    raw_finish = first_choice.get("finish_reason")
    finish_reason = (
        raw_finish if isinstance(raw_finish, str) and raw_finish else None
    )

    usage = payload.get("usage")
    if not isinstance(usage, dict):
        raise OpenRouterError(
            "invalid_upstream_response", status_code=response.status_code
        )
    prompt_tokens = _parse_nonneg_int(usage.get("prompt_tokens"))
    completion_tokens = _parse_nonneg_int(usage.get("completion_tokens"))
    if prompt_tokens is None or completion_tokens is None:
        raise OpenRouterError(
            "invalid_upstream_response", status_code=response.status_code
        )

    provider_cost_usd = _parse_nonneg_decimal(usage.get("cost"))
    return OpenRouterCompletionResult(
        generation_id=generation_id,
        content=content,
        finish_reason=finish_reason,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        provider_cost_usd=provider_cost_usd,
    )
