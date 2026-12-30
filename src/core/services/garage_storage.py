from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import ssl
import weakref
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from urllib.parse import quote, urlparse

import httpx

from src.settings._helpers import (
    has_control_chars,
    validate_http_endpoint,
    validate_positive_timeout,
)
from src.settings.storage_settings import StorageSettings, storage_settings


class StorageError(Exception):
    """Object bytes could not be stored, inspected, deleted, or retrieved."""


class StorageNotFoundError(StorageError):
    """Object bytes or storage location are missing."""

_EMPTY_PAYLOAD_SHA256 = (
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
)
_MAX_ERROR_XML_BYTES = 65_536
_REAL_ASYNC_CLIENT = httpx.AsyncClient


class _KeepAliveTransport(httpx.AsyncHTTPTransport):
    async def aclose(self) -> None:
        return None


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
            limits=httpx.Limits(max_keepalive_connections=8, max_connections=20),
        )
        per_loop[cafile] = transport
    return transport


def _validate_endpoint(endpoint: str) -> str:
    return validate_http_endpoint(
        endpoint, label="Garage endpoint", forbid_path=True
    )


def _canonical_host(endpoint: str) -> str:
    validated = _validate_endpoint(endpoint)
    parsed = urlparse(validated)
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("Garage endpoint must include a valid hostname")
    formatted_host = f"[{hostname}]" if ":" in hostname else hostname
    port = parsed.port
    default_port = 443 if parsed.scheme == "https" else 80
    if port is not None and port != default_port:
        return f"{formatted_host}:{port}"
    return formatted_host


def _encode_path(bucket: str, key: str | None) -> str:
    if has_control_chars(bucket):
        raise ValueError("Garage bucket name contains invalid characters")
    stripped_bucket = bucket.strip()
    if (
        not stripped_bucket
        or "/" in stripped_bucket
        or any(ch.isspace() for ch in stripped_bucket)
    ):
        raise ValueError("Garage bucket name is invalid")
    encoded_bucket = quote(stripped_bucket, safe="-_.~")
    if key is None:
        return f"/{encoded_bucket}"
    if has_control_chars(key):
        raise ValueError("Garage object key contains invalid characters")
    stripped_key = key.lstrip("/")
    if not stripped_key or not stripped_key.strip():
        raise ValueError("Garage object key must not be empty")
    encoded_segments = [quote(segment, safe="-_.~") for segment in stripped_key.split("/")]
    return f"/{encoded_bucket}/{'/'.join(encoded_segments)}"


def _normalize_content_type(content_type: str) -> str:
    if has_control_chars(content_type):
        raise ValueError("Content-Type contains invalid characters")
    normalized = " ".join(content_type.strip().split())
    if not normalized:
        raise ValueError("Content-Type must not be empty")
    return normalized


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def sign_sigv4_headers(
    *,
    method: str,
    endpoint: str,
    bucket: str,
    key: str | None,
    region: str,
    access_key: str,
    secret_key: str,
    payload_sha256: str,
    content_type: str | None = None,
    now: datetime | None = None,
) -> dict[str, str]:
    """Build AWS Signature Version 4 path-style headers compatible with Garage v2."""
    if now is not None and now.tzinfo is None:
        raise ValueError("SigV4 timestamp must be timezone-aware")
    current = (now or datetime.now(UTC)).astimezone(UTC)
    amz_date = current.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = current.strftime("%Y%m%d")
    host = _canonical_host(endpoint)
    canonical_uri = _encode_path(bucket, key)

    header_map: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_sha256,
        "x-amz-date": amz_date,
    }
    normalized_content_type: str | None = None
    if content_type is not None:
        normalized_content_type = _normalize_content_type(content_type)
        header_map["content-type"] = normalized_content_type

    sorted_names = sorted(header_map)
    canonical_headers = "".join(f"{name}:{header_map[name]}\n" for name in sorted_names)
    signed_headers = ";".join(sorted_names)

    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            "",
            canonical_headers,
            signed_headers,
            payload_sha256,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    request_hash = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            request_hash,
        ]
    )

    k_date = _hmac_sha256(f"AWS4{secret_key}".encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, "s3")
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(
        k_signing, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    headers = {
        "Host": host,
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_sha256,
        "Authorization": authorization,
    }
    if normalized_content_type is not None:
        headers["Content-Type"] = normalized_content_type
    return headers


def _s3_error_code(body: bytes) -> str | None:
    if not body or len(body) > _MAX_ERROR_XML_BYTES:
        return None
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None
    root_tag = root.tag.split("}", 1)[-1]
    if root_tag != "Error":
        return None
    for child in root:
        tag = child.tag.split("}", 1)[-1]
        if tag == "Code":
            code = (child.text or "").strip()
            return code if code else None
    return None


def _is_no_such_key_response(response: httpx.Response) -> bool:
    error_code = _s3_error_code(response.content)
    if error_code is not None:
        return error_code == "NoSuchKey"
    return response.status_code == 404


def _parse_content_length(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


@dataclass(frozen=True, slots=True)
class GarageObjectMetadata:
    content_length: int | None
    content_type: str | None
    etag: str | None


class GarageStorageClient:
    def __init__(
        self,
        *,
        endpoint: str,
        region: str,
        access_key: str,
        secret_key: str,
        default_bucket: str | None = None,
        tls_ca_file: str | None = None,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        validated_endpoint = _validate_endpoint(endpoint)
        if has_control_chars(region) or not region.strip() or "/" in region:
            raise ValueError("Garage region is invalid")
        if has_control_chars(access_key) or not access_key.strip():
            raise ValueError("Garage access_key must not be empty")
        if has_control_chars(secret_key) or not secret_key.strip():
            raise ValueError("Garage secret_key must not be empty")
        validated_timeout = validate_positive_timeout(
            timeout_seconds, label="Garage timeout_seconds"
        )
        self._endpoint = validated_endpoint
        self._region = region.strip()
        self._access_key = access_key.strip()
        self._secret_key = secret_key.strip()
        self._default_bucket = default_bucket
        self._tls_ca_file = tls_ca_file
        self._timeout_seconds = validated_timeout
        self._transport = transport

    @classmethod
    def from_settings(
        cls, settings: StorageSettings = storage_settings
    ) -> GarageStorageClient:
        endpoint = settings.STORAGE_ENDPOINT
        access_key = settings.get_access_key()
        secret_key = settings.get_secret_key()
        if not endpoint or not access_key or not secret_key:
            raise StorageError("garage storage settings are incomplete")
        return cls(
            endpoint=endpoint,
            region=settings.STORAGE_REGION,
            access_key=access_key,
            secret_key=secret_key,
            default_bucket=settings.STORAGE_BUCKET,
            tls_ca_file=settings.STORAGE_TLS_CA_FILE,
            timeout_seconds=settings.STORAGE_TIMEOUT_SECONDS,
        )

    def _build_client(self) -> httpx.AsyncClient:
        transport = self._transport
        if transport is None and httpx.AsyncClient is _REAL_ASYNC_CLIENT:
            transport = _shared_transport(self._tls_ca_file)
        return httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=transport,
            follow_redirects=False,
        )

    def _url_and_headers(
        self,
        *,
        method: str,
        bucket: str,
        key: str | None,
        payload_sha256: str,
        content_type: str | None = None,
    ) -> tuple[str, dict[str, str]]:
        path = _encode_path(bucket, key)
        headers = sign_sigv4_headers(
            method=method,
            endpoint=self._endpoint,
            bucket=bucket,
            key=key,
            region=self._region,
            access_key=self._access_key,
            secret_key=self._secret_key,
            payload_sha256=payload_sha256,
            content_type=content_type,
        )
        return f"{self._endpoint}{path}", headers

    async def put_object(
        self,
        bucket: str,
        key: str,
        content: bytes,
        content_type: str = "application/octet-stream",
    ) -> None:
        if key is None:
            raise ValueError("Garage object key must not be empty")
        payload_sha256 = hashlib.sha256(content).hexdigest()
        url, headers = self._url_and_headers(
            method="PUT",
            bucket=bucket,
            key=key,
            payload_sha256=payload_sha256,
            content_type=content_type,
        )
        try:
            async with self._build_client() as client:
                response = await client.put(url, content=content, headers=headers)
        except (httpx.HTTPError, OSError) as error:
            raise StorageError("could not store object") from error

        if not 200 <= response.status_code < 300:
            raise StorageError("could not store object")

    async def get_object(self, bucket: str, key: str) -> bytes:
        if key is None:
            raise ValueError("Garage object key must not be empty")
        url, headers = self._url_and_headers(
            method="GET",
            bucket=bucket,
            key=key,
            payload_sha256=_EMPTY_PAYLOAD_SHA256,
        )
        try:
            async with self._build_client() as client:
                response = await client.get(url, headers=headers)
        except (httpx.HTTPError, OSError) as error:
            raise StorageError("could not fetch object") from error

        if 200 <= response.status_code < 300:
            return response.content
        if _is_no_such_key_response(response):
            raise StorageNotFoundError("object bytes missing")
        raise StorageError("could not fetch object")

    async def head_object(self, bucket: str, key: str) -> GarageObjectMetadata:
        if key is None:
            raise ValueError("Garage object key must not be empty")
        url, headers = self._url_and_headers(
            method="HEAD",
            bucket=bucket,
            key=key,
            payload_sha256=_EMPTY_PAYLOAD_SHA256,
        )
        try:
            async with self._build_client() as client:
                response = await client.head(url, headers=headers)
        except (httpx.HTTPError, OSError) as error:
            raise StorageError("could not inspect object") from error

        if response.status_code == 404:
            raise StorageNotFoundError("object bytes missing")
        if not 200 <= response.status_code < 300:
            raise StorageError("could not inspect object")
        return GarageObjectMetadata(
            content_length=_parse_content_length(response.headers.get("content-length")),
            content_type=response.headers.get("content-type"),
            etag=response.headers.get("etag"),
        )

    async def delete_object(self, bucket: str, key: str) -> None:
        if key is None:
            raise ValueError("Garage object key must not be empty")
        url, headers = self._url_and_headers(
            method="DELETE",
            bucket=bucket,
            key=key,
            payload_sha256=_EMPTY_PAYLOAD_SHA256,
        )
        try:
            async with self._build_client() as client:
                response = await client.delete(url, headers=headers)
        except (httpx.HTTPError, OSError) as error:
            raise StorageError("could not delete object") from error

        if 200 <= response.status_code < 300:
            return
        if _is_no_such_key_response(response):
            return
        raise StorageError("could not delete object")

    async def check_ready(self, bucket: str | None = None) -> bool:
        """Separate readiness probe (ST-O04); never raises or degrades /health/ready."""
        target_bucket = self._default_bucket if bucket is None else bucket
        if not target_bucket:
            return False
        try:
            url, headers = self._url_and_headers(
                method="HEAD",
                bucket=target_bucket,
                key=None,
                payload_sha256=_EMPTY_PAYLOAD_SHA256,
            )
            async with self._build_client() as client:
                response = await client.head(url, headers=headers)
        except (httpx.HTTPError, OSError, ValueError):
            return False
        return 200 <= response.status_code < 300
