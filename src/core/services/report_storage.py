import asyncio
from pathlib import Path
from uuid import UUID

from src.core.services.garage_storage import (
    GarageStorageClient,
    StorageError,
    StorageNotFoundError,
    close_transports,
)
from src.settings.api_settings import api_settings
from src.settings.storage_settings import storage_settings

__all__ = [
    "StorageError",
    "StorageNotFoundError",
    "check_ready",
    "close_clients",
    "delete",
    "fetch",
    "save",
]

_REMOTE_SCHEMES = ("garage://", "s3://")


def _garage_enabled() -> bool:
    return storage_settings.STORAGE_BACKEND == "garage"


def _get_garage_client() -> GarageStorageClient:
    return GarageStorageClient.from_settings(storage_settings)


def _parse_remote_key(storage_key: str) -> tuple[str, str] | None:
    """Return (bucket, key) for garage:// or legacy s3:// keys, or None if local."""
    for scheme in _REMOTE_SCHEMES:
        if storage_key.startswith(scheme):
            bucket, separator, key = storage_key.removeprefix(scheme).partition("/")
            if not bucket or not separator or not key or not key.strip():
                raise StorageNotFoundError("invalid storage key")
            return bucket, key
    return None


async def close_clients() -> None:
    await close_transports()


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


async def save(
    account_id: UUID,
    attachment_id: UUID,
    content: bytes,
    content_type: str = "application/octet-stream",
) -> str:
    if _garage_enabled():
        bucket = storage_settings.STORAGE_BUCKET
        if not bucket:
            raise StorageError("storage bucket is not configured")
        key = f"{account_id}/{attachment_id}"
        try:
            client = _get_garage_client()
            await client.put_object(
                bucket, key, content, content_type=content_type
            )
            return f"garage://{bucket}/{key}"
        except StorageError:
            raise
        except ValueError as error:
            raise StorageError("could not store attachment") from error

    if api_settings.environment == "production":
        raise StorageError("local storage is disabled in production")

    target = _local_path(account_id, attachment_id)
    temporary = target.with_name(target.name + ".tmp")

    try:
        return await asyncio.to_thread(_write_local_atomic, target, temporary, content)
    except OSError as error:
        raise StorageError("could not store attachment") from error


async def fetch(storage_key: str) -> bytes:
    remote = _parse_remote_key(storage_key)
    if remote is not None:
        bucket, key = remote
        try:
            client = _get_garage_client()
        except ValueError as error:
            raise StorageError("storage configuration is invalid") from error
        try:
            return await client.get_object(bucket, key)
        except StorageError:
            raise
        except ValueError as error:
            raise StorageNotFoundError("invalid storage key") from error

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
    """Remove a stored object for D03 compensation on DB failure (local + Garage).

    Missing objects or malformed remote keys are treated as already absent so
    compensation remains idempotent.
    """
    try:
        remote = _parse_remote_key(storage_key)
    except StorageNotFoundError:
        return

    if remote is not None:
        bucket, key = remote
        try:
            client = _get_garage_client()
        except ValueError as error:
            raise StorageError("storage configuration is invalid") from error
        try:
            await client.delete_object(bucket, key)
        except StorageError:
            raise
        except ValueError as error:
            raise StorageError("could not delete attachment") from error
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


async def check_ready() -> bool:
    """Separate storage readiness probe (ST-O04)."""
    if _garage_enabled():
        try:
            client = _get_garage_client()
            return await client.check_ready()
        except (StorageError, ValueError):
            return False
    return api_settings.environment != "production"
