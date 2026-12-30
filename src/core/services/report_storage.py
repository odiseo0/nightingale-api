import asyncio
import hashlib
import weakref
from pathlib import Path
from uuid import UUID

from src.settings.storage_settings import storage_settings


class StorageError(Exception):
    """Attachment bytes could not be stored or retrieved."""


class StorageNotFoundError(StorageError):
    """Attachment bytes or storage location are missing."""


def _s3_enabled() -> bool:
    return bool(
        storage_settings.STORAGE_BUCKET
        and storage_settings.STORAGE_KEY
        and storage_settings.STORAGE_SECRET
        and storage_settings.STORAGE_REGION
    )


_S3_CLIENT_CACHE: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop,
    dict[tuple[str, str | None, str, str, str], tuple[object, object]],
] = weakref.WeakKeyDictionary()


def _import_s3(bucket: str | None = None):
    import httpx2
    from aioaws.s3 import S3Client, S3Config

    resolved_bucket = bucket or storage_settings.STORAGE_BUCKET or ""
    endpoint = storage_settings.STORAGE_ENDPOINT
    region = storage_settings.STORAGE_REGION or ""
    key = storage_settings.STORAGE_KEY or ""
    config = S3Config(
        aws_access_key=key,
        aws_secret_key=storage_settings.STORAGE_SECRET or "",
        aws_region=region,
        aws_s3_bucket=resolved_bucket,
        aws_host=endpoint,
    )
    http_client = httpx2.AsyncClient()

    return S3Client(http_client, config), http_client


_DEFAULT_IMPORT_S3 = _import_s3


async def close_clients() -> None:
    loop = asyncio.get_running_loop()
    per_loop = _S3_CLIENT_CACHE.pop(loop, {})
    for _, http_client in per_loop.values():
        close = getattr(http_client, "aclose", None)
        if close is not None:
            await close()


def _get_s3_client(bucket: str | None = None) -> tuple[object, object | None]:
    """Return (S3Client, ephemeral_http_client_to_close)."""
    if _import_s3 is not _DEFAULT_IMPORT_S3:
        client, http_client = _import_s3(bucket)
        return client, http_client

    import httpx2
    from aioaws.s3 import S3Client, S3Config

    resolved_bucket = bucket or storage_settings.STORAGE_BUCKET or ""
    endpoint = storage_settings.STORAGE_ENDPOINT
    region = storage_settings.STORAGE_REGION or ""
    key = storage_settings.STORAGE_KEY or ""
    secret = storage_settings.STORAGE_SECRET or ""
    secret_digest = hashlib.sha256(secret.encode()).hexdigest()
    cache_key = (resolved_bucket, endpoint, region, key, secret_digest)
    loop = asyncio.get_running_loop()
    per_loop = _S3_CLIENT_CACHE.setdefault(loop, {})
    cached = per_loop.get(cache_key)
    if cached is not None:
        return cached[0], None

    config = S3Config(
        aws_access_key=key,
        aws_secret_key=secret,
        aws_region=region,
        aws_s3_bucket=resolved_bucket,
        aws_host=endpoint,
    )
    http_client = httpx2.AsyncClient()
    client = S3Client(http_client, config)
    per_loop[cache_key] = (client, http_client)
    return client, None


def _write_local_atomic(target: Path, temporary: Path, content: bytes) -> str:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(content)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target.resolve())


def _local_path(account_id: UUID, attachment_id: UUID) -> Path:
    return (
        Path(storage_settings.STORAGE_ROOT) / str(account_id) / f"{attachment_id}.bin"
    )


async def save(account_id: UUID, attachment_id: UUID, content: bytes) -> str:
    if _s3_enabled():
        key = f"{account_id}/{attachment_id}"
        http_client = None

        try:
            client, http_client = _get_s3_client()
            await client.upload(key, content)
            return f"s3://{storage_settings.STORAGE_BUCKET}/{key}"
        except Exception as error:
            raise StorageError("could not store attachment") from error
        finally:
            if http_client is not None:
                await http_client.aclose()

    target = _local_path(account_id, attachment_id)
    temporary = target.with_name(target.name + ".tmp")

    try:
        return await asyncio.to_thread(_write_local_atomic, target, temporary, content)
    except OSError as error:
        raise StorageError("could not store attachment") from error


async def fetch(storage_key: str) -> bytes:
    if storage_key.startswith("s3://"):
        bucket, separator, key = storage_key.removeprefix("s3://").partition("/")

        if not bucket or not separator or not key:
            raise StorageNotFoundError("invalid storage key")

        http_client = None

        try:
            client, http_client = _get_s3_client(bucket)
            return await client.download(key)
        except Exception as error:
            if (
                getattr(error, "status", None) == 404
                or getattr(getattr(error, "response", None), "status_code", None) == 404
                or "NoSuchKey" in str(error)
            ):
                raise StorageNotFoundError("attachment bytes missing") from error
            raise StorageError("could not fetch attachment") from error
        finally:
            if http_client is not None:
                await http_client.aclose()

    target = Path(storage_key)

    if not target.is_absolute():
        target = Path(storage_settings.STORAGE_ROOT) / f"{storage_key}.bin"

    if not target.is_file():
        raise StorageNotFoundError("attachment bytes missing")

    try:
        return await asyncio.to_thread(target.read_bytes)
    except OSError as error:
        raise StorageError("could not fetch attachment") from error


async def delete(storage_key: str) -> None:
    """Remove a stored object for D03 compensation on DB failure (local + S3).

    Missing objects are treated as already deleted so compensation is idempotent.
    """
    if storage_key.startswith("s3://"):
        bucket, separator, key = storage_key.removeprefix("s3://").partition("/")

        if not bucket or not separator or not key:
            return

        http_client = None

        try:
            client, http_client = _get_s3_client(bucket)
            # Note: legacy aioaws S3Client.delete() parses DeleteObjects XML
            # without separating <Deleted> from <Error>; D47 replaces aioaws
            # with a native Garage SigV4 DeleteObject client. Still verify that
            # any sequence returned by the client actually contains the key.
            deleted = await client.delete(key)
            if isinstance(deleted, (list, tuple, set)) and key not in deleted:
                raise StorageError("attachment key was not confirmed deleted")
        except StorageError:
            raise
        except Exception as error:
            if (
                getattr(error, "status", None) == 404
                or getattr(getattr(error, "response", None), "status_code", None) == 404
                or "NoSuchKey" in str(error)
            ):
                return
            raise StorageError("could not delete attachment") from error
        finally:
            if http_client is not None:
                await http_client.aclose()
        return

    root = Path(storage_settings.STORAGE_ROOT).resolve()
    target = Path(storage_key)

    if not target.is_absolute():
        target = root / f"{storage_key}.bin"

    resolved = target.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise StorageError("storage key escapes configured storage root")

    try:
        await asyncio.to_thread(resolved.unlink, missing_ok=True)
    except OSError as error:
        raise StorageError("could not delete attachment") from error
