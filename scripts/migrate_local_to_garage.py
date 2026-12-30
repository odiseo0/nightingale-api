"""Idempotent administrative migration from local STORAGE_ROOT to Garage v2.

Migrates only the 6 live object-storage tables and NEVER mutates the immutable
report_attachment_histories table. Requires explicit MAINTENANCE_DATABASE_URI.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

RecordOutcome = Literal["migrated", "dry_run", "skipped_remote", "error"]


@dataclass(frozen=True, slots=True)
class LiveStorageTable:
    name: str
    select_sql: str
    update_sql: str


LIVE_STORAGE_TABLES: tuple[LiveStorageTable, ...] = (
    LiveStorageTable(
        name="nightingale.report_attachments",
        select_sql=(
            "SELECT id, account_id, storage_key, sha256, content_type "
            "FROM nightingale.report_attachments "
            "WHERE id > :after_id "
            "ORDER BY id LIMIT :batch_size"
        ),
        update_sql=(
            "UPDATE nightingale.report_attachments "
            "SET storage_key = :new_key "
            "WHERE id = :record_id AND storage_key = :old_key"
        ),
    ),
    LiveStorageTable(
        name="nightingale.payment_report_evidence",
        select_sql=(
            "SELECT e.id, r.account_id, e.storage_key, e.sha256, e.content_type "
            "FROM nightingale.payment_report_evidence e "
            "JOIN nightingale.payment_reports r ON r.id = e.report_id "
            "WHERE e.id > :after_id "
            "ORDER BY e.id LIMIT :batch_size"
        ),
        update_sql=(
            "UPDATE nightingale.payment_report_evidence "
            "SET storage_key = :new_key "
            "WHERE id = :record_id AND storage_key = :old_key"
        ),
    ),
    LiveStorageTable(
        name="nightingale.patient_payment_evidence",
        select_sql=(
            "SELECT e.id, r.account_id, e.storage_key, e.sha256, e.content_type "
            "FROM nightingale.patient_payment_evidence e "
            "JOIN nightingale.patient_payment_reports r ON r.id = e.report_id "
            "WHERE e.id > :after_id "
            "ORDER BY e.id LIMIT :batch_size"
        ),
        update_sql=(
            "UPDATE nightingale.patient_payment_evidence "
            "SET storage_key = :new_key "
            "WHERE id = :record_id AND storage_key = :old_key"
        ),
    ),
    LiveStorageTable(
        name="nightingale.payment_receipts",
        select_sql=(
            "SELECT id, account_id, storage_key, sha256, content_type "
            "FROM nightingale.payment_receipts "
            "WHERE id > :after_id "
            "ORDER BY id LIMIT :batch_size"
        ),
        update_sql=(
            "UPDATE nightingale.payment_receipts "
            "SET storage_key = :new_key "
            "WHERE id = :record_id AND storage_key = :old_key"
        ),
    ),
    LiveStorageTable(
        name="nightingale.clinical_document_artifacts",
        select_sql=(
            "SELECT id, account_id, storage_key, sha256, content_type "
            "FROM nightingale.clinical_document_artifacts "
            "WHERE storage_key IS NOT NULL AND id > :after_id "
            "ORDER BY id LIMIT :batch_size"
        ),
        update_sql=(
            "UPDATE nightingale.clinical_document_artifacts "
            "SET storage_key = :new_key "
            "WHERE id = :record_id AND storage_key = :old_key"
        ),
    ),
    LiveStorageTable(
        name="nightingale.ai_credit_topup_evidences",
        select_sql=(
            "SELECT e.id, r.account_id, e.storage_key, e.sha256, e.content_type "
            "FROM nightingale.ai_credit_topup_evidences e "
            "JOIN nightingale.ai_credit_topup_reports r ON r.id = e.report_id "
            "WHERE e.id > :after_id "
            "ORDER BY e.id LIMIT :batch_size"
        ),
        update_sql=(
            "UPDATE nightingale.ai_credit_topup_evidences "
            "SET storage_key = :new_key "
            "WHERE id = :record_id AND storage_key = :old_key"
        ),
    ),
)

_ZERO_UUID = UUID(int=0)


@dataclass(frozen=True, slots=True)
class StorageRecord:
    record_id: UUID
    account_id: UUID
    storage_key: str
    sha256: str | None
    content_type: str | None


@dataclass(frozen=True, slots=True)
class RecordMigrationResult:
    outcome: RecordOutcome
    new_key: str | None = None
    error: str | None = None


def is_remote_key(storage_key: str) -> bool:
    return storage_key.startswith(("garage://", "s3://"))


def resolve_local_path(storage_key: str, storage_root: Path) -> Path:
    root = storage_root.resolve()
    candidate = Path(storage_key)
    if not candidate.is_absolute():
        candidate = root / f"{storage_key}.bin"
    resolved = candidate.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise ValueError("storage key escapes configured storage root")
    return resolved


async def migrate_record(
    record: StorageRecord,
    *,
    storage_root: Path,
    bucket: str,
    client,
    update_key: Callable[[UUID, str, str], Awaitable[bool]],
    dry_run: bool,
) -> RecordMigrationResult:
    if is_remote_key(record.storage_key):
        return RecordMigrationResult(outcome="skipped_remote")

    if not record.sha256 or not record.sha256.strip():
        return RecordMigrationResult(outcome="error", error="missing_sha256")

    try:
        local_path = resolve_local_path(record.storage_key, storage_root)
    except ValueError:
        return RecordMigrationResult(outcome="error", error="path_traversal_rejected")

    if not local_path.is_file():
        return RecordMigrationResult(outcome="error", error="local_file_missing")

    try:
        content = await asyncio.to_thread(local_path.read_bytes)
    except OSError:
        return RecordMigrationResult(outcome="error", error="local_read_error")

    digest = hashlib.sha256(content).hexdigest()
    if digest != record.sha256.strip().lower():
        return RecordMigrationResult(outcome="error", error="sha256_mismatch")

    object_key = f"{record.account_id}/{record.record_id}"
    new_key = f"garage://{bucket}/{object_key}"
    if dry_run:
        return RecordMigrationResult(outcome="dry_run", new_key=new_key)

    from src.core.services.garage_storage import StorageError

    if client is None:
        return RecordMigrationResult(outcome="error", error="remote_client_missing")

    try:
        await client.put_object(
            bucket,
            object_key,
            content,
            content_type=record.content_type or "application/octet-stream",
        )
        meta = await client.head_object(bucket, object_key)
        if meta.content_length is not None and meta.content_length != len(content):
            return RecordMigrationResult(outcome="error", error="remote_size_mismatch")
    except (StorageError, ValueError):
        return RecordMigrationResult(outcome="error", error="remote_upload_failed")

    try:
        updated = await update_key(record.record_id, record.storage_key, new_key)
    except SQLAlchemyError:
        return RecordMigrationResult(outcome="error", error="db_update_failed")
    if not updated:
        return RecordMigrationResult(
            outcome="error", error="concurrent_storage_key_change"
        )
    return RecordMigrationResult(outcome="migrated", new_key=new_key)


def _validate_maintenance_uri(uri: str) -> bool:
    try:
        url = make_url(uri)
        return (
            url.drivername == "postgresql+asyncpg"
            and all((url.host, url.database, url.username, url.password))
            and (url.port is None or 1 <= url.port <= 65535)
        )
    except (ValueError, SQLAlchemyError):
        return False


async def _run_migration(*, storage_root: Path, batch_size: int, dry_run: bool) -> dict[str, object]:
    from src.core.db.session import async_session_factory, engine
    from src.core.services.garage_storage import GarageStorageClient, close_transports
    from src.settings.storage_settings import storage_settings

    bucket = storage_settings.STORAGE_BUCKET
    if not bucket:
        raise ValueError("STORAGE_BUCKET must be configured")
    client = None if dry_run else GarageStorageClient.from_settings(storage_settings)

    summary: dict[str, dict[str, int]] = {}
    errors: list[dict[str, str]] = []

    try:
        for table in LIVE_STORAGE_TABLES:
            counts = {"migrated": 0, "dry_run": 0, "skipped_remote": 0, "error": 0}
            after_id = _ZERO_UUID
            while True:
                async with async_session_factory() as db:
                    rows = (
                        await db.execute(
                            text(table.select_sql),
                            {"after_id": after_id, "batch_size": batch_size},
                        )
                    ).mappings().all()
                if not rows:
                    break
                for row in rows:
                    record = StorageRecord(
                        record_id=row["id"],
                        account_id=row["account_id"],
                        storage_key=row["storage_key"],
                        sha256=row["sha256"],
                        content_type=row["content_type"],
                    )
                    after_id = record.record_id

                    async def _update_key(
                        rec_id: UUID,
                        old_key: str,
                        new_key: str,
                        sql: str = table.update_sql,
                    ) -> bool:
                        async with async_session_factory() as write_db:
                            res = await write_db.execute(
                                text(sql),
                                {
                                    "record_id": rec_id,
                                    "old_key": old_key,
                                    "new_key": new_key,
                                },
                            )
                            await write_db.commit()
                            return res.rowcount == 1

                    res = await migrate_record(
                        record,
                        storage_root=storage_root,
                        bucket=bucket,
                        client=client,
                        update_key=_update_key,
                        dry_run=dry_run,
                    )
                    counts[res.outcome] += 1
                    if res.outcome == "error":
                        errors.append(
                            {
                                "table": table.name,
                                "id": str(record.record_id),
                                "error": res.error or "unknown",
                            }
                        )
            summary[table.name] = counts
    finally:
        await close_transports()
        await engine.dispose()

    return {
        "dryRun": dry_run,
        "bucket": bucket,
        "tables": summary,
        "errorCount": len(errors),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Migrar archivos locales de STORAGE_ROOT hacia Garage v2 en las "
            "6 tablas vivas (sin mutar report_attachment_histories)."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validar existencia y SHA-256 sin subir objetos ni actualizar filas.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Tamaño de lote por tabla (1..1000, por defecto 100).",
    )
    parser.add_argument(
        "--storage-root",
        type=str,
        default=None,
        help="Sobrescribe STORAGE_ROOT para leer archivos locales previos.",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= 1000:
        print("batch-size debe estar entre 1 y 1000", file=sys.stderr)
        return 2

    uri = os.environ.get("MAINTENANCE_DATABASE_URI", "")
    if not _validate_maintenance_uri(uri):
        print("La conexión de mantenimiento no es válida", file=sys.stderr)
        return 2

    os.environ["SQLALCHEMY_DATABASE_URI"] = uri
    try:
        from src.settings.storage_settings import storage_settings

        root = Path(args.storage_root or storage_settings.STORAGE_ROOT)
        if not args.dry_run and not (
            storage_settings.STORAGE_ENDPOINT
            and storage_settings.STORAGE_BUCKET
            and storage_settings.get_access_key()
            and storage_settings.get_secret_key()
        ):
            print("Configuración de Garage incompleta", file=sys.stderr)
            return 2
        if args.dry_run and not storage_settings.STORAGE_BUCKET:
            print("STORAGE_BUCKET es obligatorio incluso en --dry-run", file=sys.stderr)
            return 2
        bucket_name = storage_settings.STORAGE_BUCKET
        if bucket_name and (
            "/" in bucket_name or any(ch.isspace() for ch in bucket_name)
        ):
            print("STORAGE_BUCKET no es válido", file=sys.stderr)
            return 2
    except (ValidationError, ValueError, SQLAlchemyError):
        print("La configuración de almacenamiento no es válida", file=sys.stderr)
        return 2

    from src.core.services.garage_storage import StorageError

    try:
        report = asyncio.run(
            _run_migration(
                storage_root=root,
                batch_size=args.batch_size,
                dry_run=args.dry_run,
            )
        )
    except (
        ValidationError,
        ValueError,
        StorageError,
        SQLAlchemyError,
        OSError,
        TimeoutError,
    ):
        print(
            "No se pudo completar la migración; verifica el estado antes de repetir",
            file=sys.stderr,
        )
        return 2

    print(json.dumps(report, ensure_ascii=False))
    error_count = report.get("errorCount", 0)
    return 1 if isinstance(error_count, int) and error_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
