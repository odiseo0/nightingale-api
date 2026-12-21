import json
import secrets
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Literal
from urllib.parse import urljoin, urlparse

import httpx

from src.core import Err, Ok, Result
from src.core.services.cache import Cache, get_cache
from src.settings.oidc_settings import oidc_settings

_MFA_CACHE_PREFIX = "auth:mfa:"
_SUPPORTED_CODE_METHODS = frozenset({"totp", "static"})


class AuthentikError(StrEnum):
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    UNAVAILABLE = "UNAVAILABLE"


type TargetKind = Literal["device", "operator"]


@dataclass(frozen=True, slots=True)
class AuthentikAuthenticated:
    issuer: str
    subject: str
    display_name: str


@dataclass(frozen=True, slots=True)
class AuthentikMfaPending:
    challenge_id: str
    methods: tuple[str, ...]
    expires_at: datetime


type AuthentikLoginOutcome = AuthentikAuthenticated | AuthentikMfaPending


class _AuthentikUnavailableError(Exception):
    pass


def _tls_context() -> ssl.SSLContext:
    return ssl.create_default_context(cafile=oidc_settings.tls_ca_file)


def _same_origin(base_url: str, target_url: str) -> str | None:
    resolved = urljoin(f"{base_url}/", target_url)
    base_parts = urlparse(base_url)
    target_parts = urlparse(resolved)

    if (target_parts.scheme, target_parts.netloc) != (
        base_parts.scheme,
        base_parts.netloc,
    ):
        return None

    return resolved


def _parse_json_object(response: httpx.Response) -> dict[str, object]:
    try:
        payload = response.json()
    except ValueError as error:
        raise _AuthentikUnavailableError() from error

    if not isinstance(payload, dict):
        raise _AuthentikUnavailableError()

    return {str(key): value for key, value in payload.items()}


async def _step_flow(
    client: httpx.AsyncClient,
    base_url: str,
    method: str,
    path: str,
    payload: dict[str, str] | None = None,
) -> dict[str, object]:
    headers = {
        "Accept": "application/json",
        "Referer": f"{base_url}/",
    }

    if method == "POST":
        headers["X-CSRFToken"] = client.cookies.get("authentik_csrf", "")

    response = await client.request(method, path, json=payload, headers=headers)

    for _ in range(5):
        if response.status_code not in (301, 302, 303):
            break

        location = response.headers.get("location")
        if not location:
            raise _AuthentikUnavailableError()

        next_url = _same_origin(base_url, location)
        if next_url is None:
            raise _AuthentikUnavailableError()

        response = await client.get(
            next_url,
            headers={"Accept": "application/json", "Referer": f"{base_url}/"},
        )
    else:
        raise _AuthentikUnavailableError()

    if response.status_code >= 500 or response.status_code not in (200, 400):
        raise _AuthentikUnavailableError()

    return _parse_json_object(response)


async def _fetch_identity(
    client: httpx.AsyncClient,
    issuer: str,
) -> Result[AuthentikAuthenticated, AuthentikError]:
    response = await client.get(
        "/api/v3/core/users/me/",
        headers={"Accept": "application/json"},
    )

    if response.status_code in (401, 403):
        return Err(AuthentikError.INVALID_CREDENTIALS)

    if response.status_code != 200:
        raise _AuthentikUnavailableError()

    payload = _parse_json_object(response)
    user_raw = payload.get("user")

    if not isinstance(user_raw, dict):
        raise _AuthentikUnavailableError()

    user = {str(key): value for key, value in user_raw.items()}

    if user.get("is_active") is not True:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    uid = user.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise _AuthentikUnavailableError()

    raw_name = user.get("name") or user.get("username")
    display_name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else uid

    return Ok(
        AuthentikAuthenticated(
            issuer=issuer,
            subject=uid,
            display_name=display_name,
        )
    )


async def _invalidate_ephemeral_session(
    client: httpx.AsyncClient,
    base_url: str,
) -> None:
    slug = oidc_settings.authentik_invalidation_flow_slug
    try:
        await _step_flow(
            client,
            base_url,
            "GET",
            f"/api/v3/flows/executor/{slug}/?query=",
        )
    except httpx.HTTPError, OSError, _AuthentikUnavailableError:
        pass


def _extract_code_methods(challenge: dict[str, object]) -> tuple[str, ...]:
    methods: list[str] = []
    challenges = challenge.get("device_challenges")

    if isinstance(challenges, list):
        for item in challenges:
            if isinstance(item, dict):
                device_class = item.get("device_class")
                if (
                    isinstance(device_class, str)
                    and device_class in _SUPPORTED_CODE_METHODS
                    and device_class not in methods
                ):
                    methods.append(device_class)

    if not methods:
        classes = challenge.get("device_classes")
        if isinstance(classes, list):
            for device_class in classes:
                if (
                    isinstance(device_class, str)
                    and device_class in _SUPPORTED_CODE_METHODS
                    and device_class not in methods
                ):
                    methods.append(device_class)

    return tuple(methods)


def _mfa_cache_key(target_kind: TargetKind, challenge_id: str) -> str:
    return f"{_MFA_CACHE_PREFIX}{target_kind}:{challenge_id}"


def _has_errors(challenge: dict[str, object]) -> bool:
    errors = challenge.get("response_errors")
    return isinstance(errors, dict) and len(errors) > 0


async def _complete_authenticated_flow(
    client: httpx.AsyncClient,
    base_url: str,
    issuer: str,
) -> Result[AuthentikAuthenticated, AuthentikError]:
    identity = await _fetch_identity(client, issuer)
    await _invalidate_ephemeral_session(client, base_url)
    return identity


async def authenticate_credentials(
    *,
    identifier: str,
    password: str,
    target_kind: TargetKind,
    metadata: dict[str, str | int],
    cache: Cache | None = None,
) -> Result[AuthentikLoginOutcome, AuthentikError]:
    issuer = oidc_settings.effective_issuer
    if not oidc_settings.authentik_base_url or not issuer:
        return Err(AuthentikError.UNAVAILABLE)

    clean_identifier = identifier.strip()
    if not clean_identifier or not password:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    base_url = oidc_settings.authentik_base_url
    flow_slug = oidc_settings.authentik_flow_slug
    flow_path = f"/api/v3/flows/executor/{flow_slug}/?query="

    try:
        async with httpx.AsyncClient(
            base_url=base_url,
            timeout=oidc_settings.authentik_timeout_seconds,
            trust_env=False,
            verify=_tls_context(),
            follow_redirects=False,
        ) as client:
            stage = await _step_flow(client, base_url, "GET", flow_path)

            if stage.get("component") != "ak-stage-identification":
                raise _AuthentikUnavailableError()

            ident_payload: dict[str, str] = {
                "component": "ak-stage-identification",
                "uid_field": clean_identifier,
            }
            if stage.get("password_fields") is True:
                ident_payload["password"] = password

            stage = await _step_flow(
                client,
                base_url,
                "POST",
                flow_path,
                ident_payload,
            )

            if _has_errors(stage):
                return Err(AuthentikError.INVALID_CREDENTIALS)

            if stage.get("component") == "ak-stage-password":
                stage = await _step_flow(
                    client,
                    base_url,
                    "POST",
                    flow_path,
                    {"component": "ak-stage-password", "password": password},
                )

                if _has_errors(stage) or stage.get("component") == "ak-stage-password":
                    return Err(AuthentikError.INVALID_CREDENTIALS)

            component = stage.get("component")

            if component == "xak-flow-redirect" and stage.get("final_redirect") is True:
                return await _complete_authenticated_flow(
                    client, base_url, issuer
                )

            if component == "ak-stage-authenticator-validate":
                methods = _extract_code_methods(stage)
                if not methods:
                    return Err(AuthentikError.INVALID_CREDENTIALS)

                ttl = oidc_settings.authentik_mfa_ttl_seconds
                challenge_id = secrets.token_urlsafe(32)
                expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
                cookies = {name: value for name, value in client.cookies.items()}
                stored = json.dumps(
                    {
                        "target_kind": target_kind,
                        "flow_slug": flow_slug,
                        "cookies": cookies,
                        "metadata": metadata,
                        "expires_at": expires_at.isoformat(),
                    }
                )
                active_cache = cache or get_cache()
                try:
                    await active_cache.set(
                        _mfa_cache_key(target_kind, challenge_id),
                        stored,
                        ttl_seconds=ttl,
                    )
                except Exception:
                    return Err(AuthentikError.UNAVAILABLE)
                return Ok(
                    AuthentikMfaPending(
                        challenge_id=challenge_id,
                        methods=methods,
                        expires_at=expires_at,
                    )
                )

            return Err(AuthentikError.INVALID_CREDENTIALS)
    except httpx.HTTPError, OSError, _AuthentikUnavailableError:
        return Err(AuthentikError.UNAVAILABLE)


async def complete_mfa(
    *,
    challenge_id: str,
    code: str,
    expected_target_kind: TargetKind,
    cache: Cache | None = None,
) -> Result[tuple[AuthentikAuthenticated, dict[str, str | int]], AuthentikError]:
    issuer = oidc_settings.effective_issuer
    if not oidc_settings.authentik_base_url or not issuer:
        return Err(AuthentikError.UNAVAILABLE)

    clean_challenge = challenge_id.strip()
    clean_code = code.strip()
    if not clean_challenge or not clean_code:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    active_cache = cache or get_cache()
    cache_key = _mfa_cache_key(expected_target_kind, clean_challenge)

    try:
        raw = await active_cache.pop(cache_key)
    except Exception:
        return Err(AuthentikError.UNAVAILABLE)

    if raw is None:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    try:
        record = json.loads(raw)
    except ValueError:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    if not isinstance(record, dict):
        return Err(AuthentikError.INVALID_CREDENTIALS)

    if record.get("target_kind") != expected_target_kind:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    raw_expires = record.get("expires_at")
    flow_slug = record.get("flow_slug")
    raw_cookies = record.get("cookies")
    raw_metadata = record.get("metadata")

    if (
        not isinstance(raw_expires, str)
        or not isinstance(flow_slug, str)
        or not isinstance(raw_cookies, dict)
        or not isinstance(raw_metadata, dict)
    ):
        return Err(AuthentikError.INVALID_CREDENTIALS)

    try:
        expires_at = datetime.fromisoformat(raw_expires)
    except ValueError:
        return Err(AuthentikError.INVALID_CREDENTIALS)

    if expires_at <= datetime.now(UTC):
        return Err(AuthentikError.INVALID_CREDENTIALS)

    cookies = {
        str(k): str(v) for k, v in raw_cookies.items() if isinstance(k, str) and isinstance(v, str)
    }
    metadata: dict[str, str | int] = {
        str(k): v
        for k, v in raw_metadata.items()
        if isinstance(k, str) and isinstance(v, (str, int)) and not isinstance(v, bool)
    }
    base_url = oidc_settings.authentik_base_url
    flow_path = f"/api/v3/flows/executor/{flow_slug}/?query="

    try:
        async with httpx.AsyncClient(
            base_url=base_url,
            timeout=oidc_settings.authentik_timeout_seconds,
            trust_env=False,
            verify=_tls_context(),
            follow_redirects=False,
            cookies=cookies,
        ) as client:
            stage = await _step_flow(
                client,
                base_url,
                "POST",
                flow_path,
                {"component": "ak-stage-authenticator-validate", "code": clean_code},
            )

            if (
                _has_errors(stage)
                or stage.get("component") != "xak-flow-redirect"
                or stage.get("final_redirect") is not True
            ):
                return Err(AuthentikError.INVALID_CREDENTIALS)

            identity_result = await _complete_authenticated_flow(
                client, base_url, issuer
            )
            match identity_result:
                case Ok(identity):
                    return Ok((identity, metadata))
                case Err(error):
                    return Err(error)
    except httpx.HTTPError, OSError, _AuthentikUnavailableError:
        return Err(AuthentikError.UNAVAILABLE)
