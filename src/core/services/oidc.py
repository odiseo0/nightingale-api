import asyncio
import math
import os
import ssl
import time
import weakref
from enum import StrEnum
from functools import lru_cache

import httpx
import jwt

from src.core import Err, Ok, Result
from src.settings.oidc_settings import oidc_settings


class OIDCError(StrEnum):
    INVALID_TOKEN = "INVALID_TOKEN"
    UNAVAILABLE = "UNAVAILABLE"


_keys: dict[str, jwt.PyJWK] = {}
_expires_at = 0.0
_key_lock = asyncio.Lock()
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_SHARED_TRANSPORTS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[str | None, _KeepAliveTransport]
] = weakref.WeakKeyDictionary()


class _KeepAliveTransport(httpx.AsyncHTTPTransport):
    async def aclose(self) -> None:
        return None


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


async def close_transports() -> None:
    loop = asyncio.get_running_loop()
    per_loop = _SHARED_TRANSPORTS.pop(loop, {})
    for transport in per_loop.values():
        await httpx.AsyncHTTPTransport.aclose(transport)


def _shared_transport(cafile: str | None) -> _KeepAliveTransport:
    loop = asyncio.get_running_loop()
    per_loop = _SHARED_TRANSPORTS.setdefault(loop, {})
    transport = per_loop.get(cafile)
    if transport is None:
        transport = _KeepAliveTransport(
            verify=_tls_context_for(cafile),
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
        )
        per_loop[cafile] = transport
    return transport


async def load_keys() -> bool:
    global _keys, _expires_at

    try:
        cafile = oidc_settings.tls_ca_file
        if httpx.AsyncClient is _REAL_ASYNC_CLIENT:
            client_cm = httpx.AsyncClient(
                timeout=oidc_settings.authentik_timeout_seconds,
                trust_env=False,
                transport=_shared_transport(cafile),
            )
        else:
            client_cm = httpx.AsyncClient(
                timeout=oidc_settings.authentik_timeout_seconds,
                trust_env=False,
                verify=_tls_context_for(cafile),
            )

        async with client_cm as client:
            response = await client.get(oidc_settings.jwks_uri)
            response.raise_for_status()
            document = response.json()

        if not isinstance(document, dict) or not isinstance(document.get("keys"), list):
            return False

        keys = {}

        for item in document["keys"]:
            if not isinstance(item, dict) or item.get("kty") != "RSA":
                continue

            if item.get("alg", "RS256") != "RS256" or item.get("use", "sig") != "sig":
                continue

            if "key_ops" in item and "verify" not in item["key_ops"]:
                continue

            kid = item.get("kid")

            if not isinstance(kid, str) or not kid or kid in keys:
                return False

            keys[kid] = jwt.PyJWK.from_dict(item, algorithm="RS256")

        if not keys:
            return False
    except httpx.HTTPError, OSError, ValueError, TypeError, jwt.PyJWTError:
        return False

    _keys = keys
    _expires_at = time.monotonic() + 300

    return True


async def verify_identity(token: str) -> Result[dict[str, str], OIDCError]:
    if not oidc_settings.issuer or not oidc_settings.jwks_uri:
        return Err(OIDCError.UNAVAILABLE)

    if len(token) > 8192:
        return Err(OIDCError.INVALID_TOKEN)

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError, OverflowError:
        return Err(OIDCError.INVALID_TOKEN)

    if (
        header.get("alg") != "RS256"
        or not isinstance(header.get("kid"), str)
        or header.get("typ") == "id+jwt"
    ):
        return Err(OIDCError.INVALID_TOKEN)

    # The endpoint comes only from settings; JWT header URLs never select keys.
    # https://pyjwt.readthedocs.io/en/stable/api.html#jwt.decode
    async with _key_lock:
        refreshed = False

        if time.monotonic() >= _expires_at:
            if not await load_keys():
                return Err(OIDCError.UNAVAILABLE)

            refreshed = True

        key = _keys.get(header["kid"])

        if key is None and not refreshed:
            if not await load_keys():
                return Err(OIDCError.UNAVAILABLE)

            key = _keys.get(header["kid"])

        if key is None:
            return Err(OIDCError.INVALID_TOKEN)

    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=oidc_settings.audience,
            issuer=oidc_settings.issuer,
            options={"require": ["exp", "iss", "aud", "sub", "azp", "scope"]},
        )

        if claims["azp"] != oidc_settings.public_client_id:
            return Err(OIDCError.INVALID_TOKEN)

        if not isinstance(claims["scope"], str) or not claims["scope"].strip():
            return Err(OIDCError.INVALID_TOKEN)

        # Authentik copies `nonce` to access tokens too; distinguish ID tokens by
        # missing azp/scope (above) and by id-token-only claims or typ values.
        if "at_hash" in claims or "c_hash" in claims:
            return Err(OIDCError.INVALID_TOKEN)

        if "typ" in claims and claims["typ"] not in ("Bearer", "JWT", "at+jwt"):
            return Err(OIDCError.INVALID_TOKEN)

        if not isinstance(claims["sub"], str) or not claims["sub"].strip():
            return Err(OIDCError.INVALID_TOKEN)

        for name in ("exp", "nbf", "iat"):
            if name in claims and (
                type(claims[name]) not in (int, float)
                or not math.isfinite(claims[name])
            ):
                return Err(OIDCError.INVALID_TOKEN)
    except jwt.PyJWTError, OverflowError:
        return Err(OIDCError.INVALID_TOKEN)

    display_name = claims.get("name") or claims.get("preferred_username")

    if not isinstance(display_name, str) or not display_name.strip():
        display_name = claims["sub"]

    return Ok(
        {
            "issuer": claims["iss"],
            "subject": claims["sub"],
            "display_name": display_name.strip(),
        }
    )
