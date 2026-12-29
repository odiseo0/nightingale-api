import asyncio
import json
import logging
import os
import secrets
import ssl
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Literal
from urllib.parse import urljoin, urlparse

import httpx

from src.core import Err, Ok, Result
from src.core.services.cache import Cache, get_cache
from src.settings.oidc_settings import oidc_settings

_MFA_CACHE_PREFIX = "auth:mfa:"
_SUPPORTED_CODE_METHODS = frozenset({"totp", "static"})
_MAX_EMAIL_CHECK_PAGES = 20
logger = logging.getLogger(__name__)


class AuthentikError(StrEnum):
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    UNAVAILABLE = "UNAVAILABLE"


class AuthentikRegistrationError(StrEnum):
    EMAIL_OR_USERNAME_TAKEN = "EMAIL_OR_USERNAME_TAKEN"
    INVALID_INPUT = "INVALID_INPUT"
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


class _KeepAliveTransport(httpx.AsyncHTTPTransport):
    async def aclose(self) -> None:
        # Shared across ephemeral login clients; keep the TCP+TLS pool open.
        return None


_REAL_ASYNC_CLIENT = httpx.AsyncClient
_SHARED_TRANSPORTS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[str | None, _KeepAliveTransport]
] = weakref.WeakKeyDictionary()


@lru_cache(maxsize=4)
def _tls_context_for_stat(
    cafile: str | None, mtime_ns: int | None, size: int | None
) -> ssl.SSLContext:
    return ssl.create_default_context(cafile=cafile)


def _tls_context_for(cafile: str | None) -> ssl.SSLContext:
    mtime_ns: int | None = None
    size: int | None = None
    if cafile:
        try:
            st = os.stat(cafile)
            mtime_ns, size = st.st_mtime_ns, st.st_size
        except OSError:
            pass
    return _tls_context_for_stat(cafile, mtime_ns, size)


def _tls_context() -> ssl.SSLContext:
    return _tls_context_for(oidc_settings.tls_ca_file)


async def close_transports() -> None:
    loop = asyncio.get_running_loop()
    per_loop = _SHARED_TRANSPORTS.pop(loop, {})
    for transport in per_loop.values():
        await httpx.AsyncHTTPTransport.aclose(transport)


def _shared_transport() -> _KeepAliveTransport:
    cafile = oidc_settings.tls_ca_file
    loop = asyncio.get_running_loop()
    per_loop = _SHARED_TRANSPORTS.setdefault(loop, {})
    transport = per_loop.get(cafile)
    if transport is None:
        transport = _KeepAliveTransport(
            verify=_tls_context_for(cafile),
            limits=httpx.Limits(
                max_keepalive_connections=10,
                max_connections=20,
                keepalive_expiry=120.0,
            ),
        )
        per_loop[cafile] = transport
    return transport


def _make_authentik_client(
    base_url: str,
    *,
    cookies: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    if httpx.AsyncClient is _REAL_ASYNC_CLIENT:
        # Reuse TCP+TLS connections only; cookies remain strictly per-client.
        return httpx.AsyncClient(
            base_url=base_url,
            timeout=oidc_settings.authentik_timeout_seconds,
            trust_env=False,
            follow_redirects=False,
            cookies=cookies,
            transport=_shared_transport(),
        )
    return httpx.AsyncClient(
        base_url=base_url,
        timeout=oidc_settings.authentik_timeout_seconds,
        trust_env=False,
        verify=_tls_context(),
        follow_redirects=False,
        cookies=cookies,
    )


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
    display_name = (
        raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else uid
    )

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


async def _invalidate_ephemeral_session_by_cookies(
    base_url: str,
    cookies: dict[str, str],
) -> None:
    try:
        async with _make_authentik_client(base_url, cookies=cookies) as client:
            await _invalidate_ephemeral_session(client, base_url)
    except httpx.HTTPError, OSError, _AuthentikUnavailableError:
        pass


async def _complete_authenticated_flow(
    client: httpx.AsyncClient,
    base_url: str,
    issuer: str,
    *,
    schedule_cleanup: Callable[[Callable[[], Awaitable[None]]], None] | None = None,
) -> Result[AuthentikAuthenticated, AuthentikError]:
    identity = await _fetch_identity(client, issuer)
    if schedule_cleanup is not None:
        cookies = {name: value for name, value in client.cookies.items()}

        async def _cleanup() -> None:
            await _invalidate_ephemeral_session_by_cookies(base_url, cookies)

        schedule_cleanup(_cleanup)
    else:
        await _invalidate_ephemeral_session(client, base_url)
    return identity


async def authenticate_credentials(
    *,
    identifier: str,
    password: str,
    target_kind: TargetKind,
    metadata: dict[str, str | int],
    cache: Cache | None = None,
    schedule_cleanup: Callable[[Callable[[], Awaitable[None]]], None] | None = None,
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
        async with _make_authentik_client(base_url) as client:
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
                    client, base_url, issuer, schedule_cleanup=schedule_cleanup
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
                except Exception:  # noqa: BLE001 - fail closed when MFA cache is unavailable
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
    schedule_cleanup: Callable[[Callable[[], Awaitable[None]]], None] | None = None,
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
    except Exception:  # noqa: BLE001 - fail closed when MFA cache is unavailable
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
        str(k): str(v)
        for k, v in raw_cookies.items()
        if isinstance(k, str) and isinstance(v, str)
    }
    metadata: dict[str, str | int] = {
        str(k): v
        for k, v in raw_metadata.items()
        if isinstance(k, str) and isinstance(v, (str, int)) and not isinstance(v, bool)
    }
    base_url = oidc_settings.authentik_base_url
    flow_path = f"/api/v3/flows/executor/{flow_slug}/?query="

    try:
        async with _make_authentik_client(base_url, cookies=cookies) as client:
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
                client, base_url, issuer, schedule_cleanup=schedule_cleanup
            )
            match identity_result:
                case Ok(identity):
                    return Ok((identity, metadata))
                case Err(error):
                    return Err(error)
    except httpx.HTTPError, OSError, _AuthentikUnavailableError:
        return Err(AuthentikError.UNAVAILABLE)


def _admin_headers(api_token: str) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Authorization": f"Bearer {api_token}",
    }


async def _delete_user_with_client(
    client: httpx.AsyncClient,
    pk: int,
    headers: dict[str, str],
) -> bool:
    try:
        response = await client.delete(f"/api/v3/core/users/{pk}/", headers=headers)
    except httpx.HTTPError, OSError:
        logger.warning("Authentik user compensation delete failed (pk=%d)", pk)
        return False
    if response.status_code in (200, 204, 404):
        return True
    logger.warning("Authentik user compensation delete failed (pk=%d)", pk)
    return False


async def _has_conflicting_identity(
    client: httpx.AsyncClient,
    normalized_email: str,
    normalized_username: str,
    headers: dict[str, str],
    *,
    older_than_pk: int | None = None,
) -> bool:
    # Authentik's ?email= filter is case-sensitive in 2026.11.0 while
    # ak-stage-identification uses case-insensitive matching across email and username.
    targets = frozenset({normalized_email, normalized_username})
    search_terms = (
        (normalized_email,)
        if normalized_email == normalized_username
        else (normalized_email, normalized_username)
    )

    async def _term_conflicts(term: str) -> bool:
        for page in range(1, _MAX_EMAIL_CHECK_PAGES + 1):
            response = await client.get(
                "/api/v3/core/users/",
                params={"search": term, "page_size": 100, "page": page},
                headers=headers,
            )
            if response.status_code != 200:
                raise _AuthentikUnavailableError()

            payload = _parse_json_object(response)
            results = payload.get("results")
            if not isinstance(results, list):
                raise _AuthentikUnavailableError()

            for item in results:
                if not isinstance(item, dict):
                    continue
                existing_email = item.get("email")
                existing_username = item.get("username")
                matches_email = (
                    isinstance(existing_email, str)
                    and existing_email.strip().lower() in targets
                )
                matches_username = (
                    isinstance(existing_username, str)
                    and existing_username.strip().lower() in targets
                )
                if not (matches_email or matches_username):
                    continue

                if older_than_pk is None:
                    return True

                item_pk = item.get("pk")
                if (
                    not isinstance(item_pk, int)
                    or isinstance(item_pk, bool)
                    or item_pk <= 0
                ):
                    raise _AuthentikUnavailableError()
                if item_pk < older_than_pk:
                    return True

            pagination = payload.get("pagination")
            if not isinstance(pagination, dict):
                raise _AuthentikUnavailableError()
            next_page = pagination.get("next")
            if not isinstance(next_page, int) or isinstance(next_page, bool):
                raise _AuthentikUnavailableError()
            if next_page <= page:
                return False

        # Fail closed if the search space exceeds _MAX_EMAIL_CHECK_PAGES.
        raise _AuthentikUnavailableError()

    if len(search_terms) == 1:
        return await _term_conflicts(search_terms[0])

    return any(await asyncio.gather(*(_term_conflicts(term) for term in search_terms)))


def _classify_create_400(response: httpx.Response) -> AuthentikRegistrationError:
    try:
        payload = response.json()
    except ValueError:
        return AuthentikRegistrationError.INVALID_INPUT

    if not isinstance(payload, dict):
        return AuthentikRegistrationError.INVALID_INPUT

    for field in ("username", "email", "non_field_errors"):
        messages = payload.get(field)
        if not isinstance(messages, list):
            continue
        for entry in messages:
            if isinstance(entry, str):
                text = entry.lower()
                code = ""
            elif isinstance(entry, dict):
                raw_text = entry.get("string") or entry.get("message") or ""
                text = raw_text.lower() if isinstance(raw_text, str) else ""
                raw_code = entry.get("code") or ""
                code = raw_code.lower() if isinstance(raw_code, str) else ""
            else:
                continue
            if (
                code == "unique"
                or "already exists" in text
                or "unique" in text
                or "taken" in text
            ):
                return AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN

    return AuthentikRegistrationError.INVALID_INPUT


async def delete_user(pk: int) -> bool:
    """Best-effort compensation helper; never raises or logs secrets."""
    base_url = oidc_settings.authentik_base_url
    api_token = oidc_settings.authentik_api_token
    if not base_url or not api_token:
        return False

    headers = _admin_headers(api_token)
    try:
        async with _make_authentik_client(base_url) as client:
            return await _delete_user_with_client(client, pk, headers)
    except httpx.HTTPError, OSError:
        return False


async def register_user(
    *,
    full_name: str,
    email: str,
    username: str,
    password: str,
) -> Result[tuple[int, AuthentikAuthenticated], AuthentikRegistrationError]:
    """Create an active Authentik internal user and set its password via Admin REST API."""
    base_url = oidc_settings.authentik_base_url
    issuer = oidc_settings.effective_issuer
    api_token = oidc_settings.authentik_api_token
    if not base_url or not issuer or not api_token:
        return Err(AuthentikRegistrationError.UNAVAILABLE)

    clean_name = full_name.strip()
    normalized_email = email.strip().lower()
    clean_username = username.strip().lower()
    if (
        not clean_name
        or not normalized_email
        or not clean_username
        or not password.strip()
        or "\x00" in password
    ):
        return Err(AuthentikRegistrationError.INVALID_INPUT)

    headers = _admin_headers(api_token)
    try:
        async with _make_authentik_client(base_url) as client:
            if await _has_conflicting_identity(
                client, normalized_email, clean_username, headers
            ):
                return Err(AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN)

            create_response = await client.post(
                "/api/v3/core/users/",
                json={
                    "username": clean_username,
                    "name": clean_name,
                    "email": normalized_email,
                    "is_active": True,
                    "type": "internal",
                },
                headers=headers,
            )

            if create_response.status_code == 400:
                return Err(_classify_create_400(create_response))
            if create_response.status_code == 409:
                return Err(AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN)
            if create_response.status_code not in (200, 201):
                raise _AuthentikUnavailableError()

            created = _parse_json_object(create_response)
            pk = created.get("pk")
            uid = created.get("uid")
            if not isinstance(pk, int) or isinstance(pk, bool) or pk <= 0:
                raise _AuthentikUnavailableError()
            if not isinstance(uid, str) or not uid.strip():
                await _delete_user_with_client(client, pk, headers)
                raise _AuthentikUnavailableError()

            # Deterministic post-create TOCTOU tie-breaker: if a concurrent signup
            # inserted a conflicting email/username with a smaller pk, compensate and reject.
            try:
                has_older_conflict = await _has_conflicting_identity(
                    client,
                    normalized_email,
                    clean_username,
                    headers,
                    older_than_pk=pk,
                )
            except httpx.HTTPError, OSError, _AuthentikUnavailableError:
                await _delete_user_with_client(client, pk, headers)
                return Err(AuthentikRegistrationError.UNAVAILABLE)

            if has_older_conflict:
                await _delete_user_with_client(client, pk, headers)
                return Err(AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN)

            try:
                password_response = await client.post(
                    f"/api/v3/core/users/{pk}/set_password/",
                    json={"password": password},
                    headers=headers,
                )
            except httpx.HTTPError, OSError:
                await _delete_user_with_client(client, pk, headers)
                return Err(AuthentikRegistrationError.UNAVAILABLE)

            if password_response.status_code not in (200, 204):
                await _delete_user_with_client(client, pk, headers)
                if password_response.status_code == 400:
                    return Err(AuthentikRegistrationError.INVALID_INPUT)
                return Err(AuthentikRegistrationError.UNAVAILABLE)

            raw_name = created.get("name")
            display_name = (
                raw_name.strip()
                if isinstance(raw_name, str) and raw_name.strip()
                else clean_name
            )
            return Ok(
                (
                    pk,
                    AuthentikAuthenticated(
                        issuer=issuer,
                        subject=uid,
                        display_name=display_name,
                    ),
                )
            )
    except httpx.HTTPError, OSError, _AuthentikUnavailableError:
        return Err(AuthentikRegistrationError.UNAVAILABLE)
