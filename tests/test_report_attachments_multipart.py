import asyncio
import hashlib
import tempfile
import unittest
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, patch
from uuid import UUID, uuid7

from fastapi import UploadFile
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import asyncpg as pg_asyncpg

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    ClinicalPermissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.accounts.domain.policies import operation_policies
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.diagnostic_results.application.report_cases import (
    AttachmentStorageUnavailableError,
    apply_diagnostic_operation,
    read_attachment,
)
from src.api.diagnostic_results.domain.results import (
    AttachmentContentType,
    ReportAttachmentUploadInput,
    validate_attachment_bytes,
)
from src.api.diagnostic_results.repository.dao import dao_reports
from src.api.subscriptions.application.access_cases import CommerciallySuspended
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.application.operations_cases import upload_report_attachment_multipart
from src.api.sync.domain.operations import DIAGNOSTIC_SCHEMAS, OPERATION_SCHEMAS
from src.api.sync.repository.dao import dao_receipts, dao_snapshots
from src.application import PathAwareBodyLimitMiddleware, app
from src.core import Err, Ok
from src.core.constants import (
    MAX_ATTACHMENT_BODY_BYTES,
    MAX_ATTACHMENT_BYTES,
    MAX_BODY_BYTES,
    MAX_EVIDENCE_BODY_BYTES,
)
from src.core.db import DAOError, DAOIntegrityError, get_db
from src.core.services import report_storage
from src.core.utils.utils import Empty
from src.settings.storage_settings import storage_settings


def _bytes_reader(data: bytes):
    async def _read() -> bytes:
        return data

    return _read

USER_ID = UUID("019c0000-0000-7000-8000-0000000000a1")
ASSISTANT_ID = UUID("019c0000-0000-7000-8000-0000000000a4")
ACCOUNT_ID = UUID("019c0000-0000-7000-8000-0000000000a2")
PATIENT_ID = UUID("019c0000-0000-7000-8000-0000000000c1")
REPORT_ID = UUID("019c0000-0000-7000-8000-0000000000f1")


def _context(
    *,
    owner: bool = True,
    diagnostic_level: str = "read_write",
) -> AccountContext:
    now = datetime(2026, 12, 30, 18, 0, tzinfo=UTC)
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=USER_ID if owner else ASSISTANT_ID,
            device_id=uuid7(),
            token_id=uuid7(),
        ),
        account=AccountResponse(
            id=ACCOUNT_ID,
            kind="independent",
            owner_user_id=USER_ID,
            display_name="Consulta General",
            time_zone="America/Caracas",
            location_name="Consultorio",
            location_address="Av. 1",
            location_country="VE",
            location_state="Miranda",
            location_city="Caracas",
            status="active",
            no_show_grace_minutes=15,
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(diagnostic_reports=diagnostic_level),
    )


class ReportAttachmentRetirementAndStorageTests(unittest.IsolatedAsyncioTestCase):
    def test_upload_report_attachment_is_retired_from_sync_operations(self):
        self.assertNotIn("UploadReportAttachment", DIAGNOSTIC_SCHEMAS)
        self.assertNotIn("UploadReportAttachment", OPERATION_SCHEMAS)
        self.assertNotIn("UploadReportAttachment", operation_policies())
        self.assertNotIn(
            "UploadReportAttachment", get_capabilities().value.operation_catalog
        )
        # InvalidateReportAttachment remains in sync/operations.
        self.assertIn("InvalidateReportAttachment", DIAGNOSTIC_SCHEMAS)
        self.assertIn("InvalidateReportAttachment", operation_policies())

    async def test_apply_diagnostic_operation_rejects_retired_upload_action(self):
        res = await apply_diagnostic_operation(
            AsyncMock(),
            _context(owner=True),
            "UploadReportAttachment",
            uuid7(),
            0,
            None,
            uuid7(),
        )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, AccountRuleError)
        self.assertEqual(res.error.code, "UNSUPPORTED_OPERATION")

    def test_body_limit_constants_keep_three_distinct_tiers(self):
        self.assertEqual(MAX_BODY_BYTES, 1024 * 1024)
        self.assertEqual(MAX_EVIDENCE_BODY_BYTES, 6 * 1024 * 1024)
        self.assertEqual(MAX_ATTACHMENT_BYTES, 15 * 1024 * 1024)
        self.assertEqual(MAX_ATTACHMENT_BODY_BYTES, 16 * 1024 * 1024)

    async def test_local_report_storage_save_fetch_delete_and_traversal_guard(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(storage_settings, "STORAGE_ROOT", tmpdir):
                with patch.object(storage_settings, "STORAGE_BUCKET", None):
                    obj_id = uuid7()
                    payload = b"%PDF-1.4\nfixture pdf bytes"
                    key = await report_storage.save(ACCOUNT_ID, obj_id, payload)
                    self.assertTrue(Path(key).is_file())
                    self.assertEqual(await report_storage.fetch(key), payload)

                    await report_storage.delete(key)
                    self.assertFalse(Path(key).exists())
                    with self.assertRaises(report_storage.StorageNotFoundError):
                        await report_storage.fetch(key)

                    # Second delete is idempotent.
                    await report_storage.delete(key)

                    # Escaping STORAGE_ROOT or targeting STORAGE_ROOT itself is refused.
                    outside = str(Path(tmpdir).parent / "outside.bin")
                    with self.assertRaises(report_storage.StorageError):
                        await report_storage.delete(outside)
                    with self.assertRaises(report_storage.StorageError):
                        await report_storage.delete(tmpdir)

    async def test_s3_report_storage_delete_handles_success_and_404_idempotently(self):
        fake_client = SimpleNamespace(delete=AsyncMock(return_value=["acc/obj"]))
        fake_http = SimpleNamespace(aclose=AsyncMock())
        with patch.object(
            report_storage, "_import_s3", return_value=(fake_client, fake_http)
        ):
            await report_storage.delete("s3://my-bucket/acc/obj")
            fake_client.delete.assert_awaited_once_with("acc/obj")
            fake_http.aclose.assert_awaited_once()

        not_found = RuntimeError("NoSuchKey")
        fake_client_404 = SimpleNamespace(delete=AsyncMock(side_effect=not_found))
        fake_http_404 = SimpleNamespace(aclose=AsyncMock())
        with patch.object(
            report_storage, "_import_s3", return_value=(fake_client_404, fake_http_404)
        ):
            await report_storage.delete("s3://my-bucket/acc/missing")
            fake_http_404.aclose.assert_awaited_once()

        # When S3 returns a list omitting the target key, surface StorageError.
        fake_client_unconfirmed = SimpleNamespace(delete=AsyncMock(return_value=[]))
        fake_http_unconfirmed = SimpleNamespace(aclose=AsyncMock())
        with patch.object(
            report_storage,
            "_import_s3",
            return_value=(fake_client_unconfirmed, fake_http_unconfirmed),
        ):
            with self.assertRaises(report_storage.StorageError):
                await report_storage.delete("s3://my-bucket/acc/unconfirmed")
            fake_http_unconfirmed.aclose.assert_awaited_once()

    def test_upload_input_validation_and_magic_byte_checks(self):
        for bad_name in ("../escape.pdf", ".", "..", "  .  ", "  ..  ", "a/b.pdf"):
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(ValidationError):
                    ReportAttachmentUploadInput.model_validate(
                        {
                            "attachmentId": str(uuid7()),
                            "fileName": bad_name,
                            "contentType": "application/pdf",
                            "sha256": "a" * 64,
                        }
                    )
        with self.assertRaises(ValidationError):
            ReportAttachmentUploadInput.model_validate(
                {
                    "attachmentId": str(uuid7()),
                    "fileName": "bad.pdf",
                    "contentType": "application/pdf",
                    "sha256": "not-a-hex-digest",
                }
            )

        # 0-byte upload rejected with VALIDATION_ERROR.
        self.assertEqual(
            validate_attachment_bytes(
                b"",
                "application/pdf",
                hashlib.sha256(b"").hexdigest(),
                MAX_ATTACHMENT_BYTES,
            ),
            "VALIDATION_ERROR",
        )

        # All 7 MIME types: valid vs invalid signatures.
        valid_samples: list[tuple[AttachmentContentType, bytes]] = [
            ("application/pdf", b"%PDF-1.7\nreal pdf"),
            ("image/png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),
            ("image/jpeg", b"\xff\xd8\xff\xe0\x00\x10JFIF"),
            ("image/webp", b"RIFF\x24\x00\x00\x00WEBPVP8 "),
            ("image/tiff", b"II*\x00\x08\x00\x00\x00"),
            ("image/tiff", b"MM\x00*\x00\x00\x00\x08"),
            ("application/dicom", (b"\x00" * 128) + b"DICM\x02\x00"),
            ("text/plain", "Resultados de laboratorio: 92 mg/dL\n".encode("utf-8")),
        ]
        for mime, payload in valid_samples:
            with self.subTest(valid_mime=mime):
                self.assertIsNone(
                    validate_attachment_bytes(
                        payload,
                        mime,
                        hashlib.sha256(payload).hexdigest(),
                        MAX_ATTACHMENT_BYTES,
                    )
                )

        invalid_samples: list[tuple[AttachmentContentType, bytes]] = [
            ("application/pdf", b"<html><script>alert(1)</script></html>"),
            ("image/png", b"NOT_A_PNG_FILE"),
            ("image/jpeg", b"NOT_A_JPEG_FILE"),
            ("image/webp", b"RIFF\x00\x00\x00\x00AVI "),
            ("image/tiff", b"TIFF_FAKE_HEADER"),
            ("application/dicom", b"<html><script>alert(1)</script></html>"),
            ("application/dicom", b"MZ" + (b"\x00" * 200)),
            ("application/dicom", (b"\x00" * 127) + b"DICM"),
            ("text/plain", b"has\x00nullbyte"),
            ("text/plain", b"\xff\xfeinvalid-utf8"),
        ]
        for mime, payload in invalid_samples:
            with self.subTest(invalid_mime=mime):
                self.assertEqual(
                    validate_attachment_bytes(
                        payload,
                        mime,
                        hashlib.sha256(payload).hexdigest(),
                        MAX_ATTACHMENT_BYTES,
                    ),
                    "INVALID_ATTACHMENT_CONTENT",
                )

        pdf_bytes = b"%PDF-1.7\nreal pdf"
        self.assertEqual(
            validate_attachment_bytes(
                pdf_bytes, "application/pdf", "0" * 64, MAX_ATTACHMENT_BYTES
            ),
            "SHA256_MISMATCH",
        )


class ReportAttachmentMultipartOrchestrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_2mb_pdf_upload_is_outside_tx_idempotent_downloadable_and_in_change_log(
        self,
    ):
        now = datetime(2026, 12, 30, 18, 30, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=10,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\n" + (b"A" * (2 * 1024 * 1024))
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        attachment_id = uuid7()
        upload = ReportAttachmentUploadInput(
            attachment_id=attachment_id,
            report_id=REPORT_ID,
            file_name="hemograma.pdf",
            content_type="application/pdf",
            sha256=pdf_sha,
        )

        tx_active = False
        save_tx_states: list[bool] = []
        attachments_store: dict[UUID, object] = {}
        report_row = SimpleNamespace(
            id=REPORT_ID,
            account_id=ACCOUNT_ID,
            patient_id=PATIENT_ID,
            encounter_id=None,
            source_name="Laboratorio Central",
            source_type="external_document",
            sample_date="2026-12-30",
            issued_date="2026-12-30",
            report_kind="laboratory",
            report_status="final",
            imaging_modality=None,
            teeth_fdi=None,
            attachment_id=None,
            clinical_summary=None,
            captured_at_local=now,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=USER_ID,
            updated_by_user_id=USER_ID,
            date_added=now,
            date_updated=now,
            version=1,
        )

        @asynccontextmanager
        async def tracked_tx(_db):
            nonlocal tx_active
            tx_active = True
            try:
                yield
            finally:
                tx_active = False

        with tempfile.TemporaryDirectory() as tmpdir:
            real_save = report_storage.save

            async def spy_save(acc_id: UUID, obj_id: UUID, content: bytes) -> str:
                save_tx_states.append(tx_active)
                return await real_save(acc_id, obj_id, content)

            async def fake_attach_get(_db, att_id: UUID):
                return attachments_store.get(att_id, Empty)

            async def fake_attach_get_by(_db, *, where, **_kwargs):
                row = attachments_store.get(where["id"])
                if row is not None and (
                    "account_id" not in where or row.account_id == where["account_id"]
                ):
                    return row
                return Empty

            async def fake_attach_add(_db, row):
                attachments_store[row.id] = row

            async def fake_report_get_by(_db, *, where, **_kwargs):
                if (
                    where.get("id") == REPORT_ID
                    and where.get("account_id") == ACCOUNT_ID
                ):
                    return report_row
                return Empty

            async def fake_for_attachment(_db, acc_id: UUID, att_id: UUID):
                if report_row.attachment_id == att_id and acc_id == ACCOUNT_ID:
                    return REPORT_ID
                return None

            changes_mock = AsyncMock()
            receipts_store: dict[tuple[UUID, str], SimpleNamespace] = {}
            control_audit_mock = AsyncMock()
            project_stage3_mock = AsyncMock()

            async def fake_receipt_record(_db, values, **_kwargs):
                receipts_store[(values["account_id"], values["entity_key"])] = (
                    SimpleNamespace(**values)
                )

            async def fake_get_upload_receipt(_db, acc_id: UUID, att_id: UUID):
                return receipts_store.get((acc_id, str(att_id)), Empty)

            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=tracked_tx,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.transaction",
                        new=tracked_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.advance",
                        new=AsyncMock(return_value=11),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.record",
                        new=AsyncMock(side_effect=fake_receipt_record),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=fake_get_upload_receipt,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_changes.append_many",
                        new=changes_mock,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.record_operation",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.record_control",
                        new=control_audit_mock,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.save",
                        new=spy_save,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                        new=fake_attach_get_by,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.add",
                        new=fake_attach_add,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachment_histories.add",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.get_by",
                        new=fake_report_get_by,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.for_attachment",
                        new=fake_for_attachment,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.flush",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_histories.add",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.project_stage3_entry",
                        new=project_stage3_mock,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.clinical_patient",
                        new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.lock_clinical_patient",
                        new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.clinical_read_scope",
                        new=AsyncMock(return_value=Ok(ctx)),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.record_clinical_read",
                        new=AsyncMock(),
                    ),
                ):
                    stack.enter_context(cm)

                first = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
                # Idempotent replay with same attachmentId + sha256.
                replay = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
                # Replay remains idempotent even after report is later unlinked (via operation_receipts.request_hash).
                report_row.attachment_id = None
                replay_after_unlink = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
                report_row.attachment_id = attachment_id
                # Conflicting sha256 for same attachmentId -> IDEMPOTENCY_CONFLICT.
                other_pdf = b"%PDF-1.4\nother file"
                conflict = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    ReportAttachmentUploadInput(
                        attachment_id=attachment_id,
                        report_id=REPORT_ID,
                        file_name="other.pdf",
                        content_type="application/pdf",
                        sha256=hashlib.sha256(other_pdf).hexdigest(),
                    ),
                    _bytes_reader(other_pdf),
                    uuid7(),
                )
                # Conflicting fileName or contentType with identical attachmentId+sha256 -> IDEMPOTENCY_CONFLICT.
                conflict_filename = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    ReportAttachmentUploadInput(
                        attachment_id=attachment_id,
                        report_id=REPORT_ID,
                        file_name="renamed.pdf",
                        content_type="application/pdf",
                        sha256=pdf_sha,
                    ),
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
                conflict_mime = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    ReportAttachmentUploadInput(
                        attachment_id=attachment_id,
                        report_id=REPORT_ID,
                        file_name="hemograma.pdf",
                        content_type="text/plain",
                        sha256=pdf_sha,
                    ),
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
                # Tampered bytes with replayed sha256 -> SHA256_MISMATCH (no replay audit recorded).
                tampered = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(b"%PDF-1.4\ntampered"),
                    uuid7(),
                )
                # Authorized download returns exact 2 MB bytes.
                downloaded = await read_attachment(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    attachment_id,
                    load_content=True,
                )

            self.assertIsInstance(first, Ok)
            assert isinstance(first, Ok)
            self.assertEqual(first.value.attachment_id, attachment_id)
            self.assertEqual(first.value.report_id, REPORT_ID)
            self.assertEqual(first.value.byte_size, len(pdf_bytes))
            self.assertEqual(first.value.sha256, pdf_sha)

            # D03: report_storage.save ran ONCE and strictly OUTSIDE transaction(db).
            self.assertEqual(save_tx_states, [False])

            # change_log received both report_attachment and linked diagnostic_report.
            changes_mock.assert_awaited_once()
            rows = changes_mock.await_args.args[1]
            self.assertEqual(
                [(r["entity_type"], r["audience"]) for r in rows],
                [
                    ("report_attachment", "clinical_diagnostic_reports"),
                    ("diagnostic_report", "clinical_diagnostic_reports"),
                ],
            )
            self.assertEqual(len(receipts_store), 1)
            project_stage3_mock.assert_awaited_once_with(
                ANY,
                ACCOUNT_ID,
                patient_id=PATIENT_ID,
                entry_type="diagnostic_report",
                entry_id=REPORT_ID,
                source_section="diagnostic_reports",
                occurrence_date="2026-12-30",
                occurred_at=now,
                date_precision="day",
                accepted_at=now,
                entity_version=2,
                record_status="valid",
            )

            # Idempotent replays (including after unlink) returned metadata + logged ControlAudit.
            self.assertIsInstance(replay, Ok)
            assert isinstance(replay, Ok)
            self.assertEqual(replay.value.attachment_id, attachment_id)
            self.assertIsInstance(replay_after_unlink, Ok)
            assert isinstance(replay_after_unlink, Ok)
            self.assertIsNone(replay_after_unlink.value.report_id)
            self.assertEqual(changes_mock.await_count, 1)
            self.assertEqual(control_audit_mock.await_count, 2)
            self.assertEqual(
                control_audit_mock.await_args.args[1].action, "ReadOperationResult"
            )

            # Conflict & tampered bytes rejected.
            self.assertIsInstance(conflict, Err)
            assert isinstance(conflict, Err)
            self.assertEqual(conflict.error.code, "IDEMPOTENCY_CONFLICT")
            self.assertIsInstance(conflict_filename, Err)
            assert isinstance(conflict_filename, Err)
            self.assertEqual(conflict_filename.error.code, "IDEMPOTENCY_CONFLICT")
            self.assertIsInstance(conflict_mime, Err)
            assert isinstance(conflict_mime, Err)
            self.assertEqual(conflict_mime.error.code, "IDEMPOTENCY_CONFLICT")
            self.assertIsInstance(tampered, Err)
            assert isinstance(tampered, Err)
            self.assertEqual(tampered.error.code, "SHA256_MISMATCH")

            # Download matches uploaded 2 MB bytes exactly.
            self.assertIsInstance(downloaded, Ok)
            assert isinstance(downloaded, Ok)
            dl_state, dl_bytes = downloaded.value
            self.assertEqual(dl_state.attachment_id, attachment_id)
            self.assertEqual(dl_bytes, pdf_bytes)

    async def test_link_report_attachment_projects_reference_precision_when_report_has_no_dates(
        self,
    ):
        now = datetime(2026, 12, 30, 18, 35, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=12,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\ndateless report link"
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        attachment_id = uuid7()
        upload = ReportAttachmentUploadInput(
            attachment_id=attachment_id,
            report_id=REPORT_ID,
            file_name="imagen-sin-fecha.pdf",
            content_type="application/pdf",
            sha256=pdf_sha,
        )
        report_row = SimpleNamespace(
            id=REPORT_ID,
            account_id=ACCOUNT_ID,
            patient_id=PATIENT_ID,
            encounter_id=None,
            source_name="Radiología",
            source_type="external_document",
            sample_date=None,
            issued_date=None,
            report_kind="imaging",
            report_status="final",
            imaging_modality=None,
            teeth_fdi=None,
            attachment_id=None,
            clinical_summary=None,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=USER_ID,
            updated_by_user_id=USER_ID,
            date_added=now,
            date_updated=now,
            version=1,
        )
        project_stage3_mock = AsyncMock()

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with tempfile.TemporaryDirectory() as tmpdir:
            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=fake_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.advance",
                        new=AsyncMock(return_value=13),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.record",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_changes.append_many",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.record_operation",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.add",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachment_histories.add",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.get_by",
                        new=AsyncMock(return_value=report_row),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.flush",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_histories.add",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.project_stage3_entry",
                        new=project_stage3_mock,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.clinical_patient",
                        new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.lock_clinical_patient",
                        new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                    ),
                ):
                    stack.enter_context(cm)
                res = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )

            self.assertIsInstance(res, Ok)
            project_stage3_mock.assert_awaited_once_with(
                ANY,
                ACCOUNT_ID,
                patient_id=PATIENT_ID,
                entry_type="diagnostic_report",
                entry_id=REPORT_ID,
                source_section="diagnostic_reports",
                occurrence_date=None,
                occurred_at=now,
                date_precision="reference",
                accepted_at=now,
                entity_version=2,
                record_status="valid",
            )

    async def test_db_failure_compensates_with_storage_delete_outside_tx(self):
        now = datetime(2026, 12, 30, 18, 45, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=0,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\ncompensated content"
        upload = ReportAttachmentUploadInput(
            attachment_id=uuid7(),
            report_id=None,
            file_name="fail.pdf",
            content_type="application/pdf",
            sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        )
        tx_active = False
        delete_tx_states: list[bool] = []
        saved_keys: list[str] = []

        @asynccontextmanager
        async def tracked_tx(_db):
            nonlocal tx_active
            tx_active = True
            try:
                yield
            finally:
                tx_active = False

        with tempfile.TemporaryDirectory() as tmpdir:
            real_save = report_storage.save
            real_delete = report_storage.delete

            async def spy_save(acc_id: UUID, obj_id: UUID, content: bytes) -> str:
                key = await real_save(acc_id, obj_id, content)
                saved_keys.append(key)
                return key

            async def spy_delete(key: str) -> None:
                delete_tx_states.append(tx_active)
                await real_delete(key)

            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=tracked_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                        new=AsyncMock(return_value=Ok(None)),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.persist_report_attachment_upload",
                        new=AsyncMock(side_effect=DAOError("simulated postgres commit error")),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.save",
                        new=spy_save,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=spy_delete,
                    ),
                ):
                    stack.enter_context(cm)
                with self.assertRaises(DAOError):
                    await upload_report_attachment_multipart(
                        AsyncMock(),
                        "ngt_tok",
                        ACCOUNT_ID,
                        PATIENT_ID,
                        upload,
                        _bytes_reader(pdf_bytes),
                        uuid7(),
                    )

            self.assertEqual(len(saved_keys), 1)
            self.assertEqual(delete_tx_states, [False])
            self.assertFalse(Path(saved_keys[0]).exists())

    async def test_concurrent_idempotent_race_deletes_unused_blob_outside_tx(self):
        now = datetime(2026, 12, 30, 18, 50, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=1,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\nconcurrent upload"
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        attachment_id = uuid7()
        upload = ReportAttachmentUploadInput(
            attachment_id=attachment_id,
            report_id=None,
            file_name="race.pdf",
            content_type="application/pdf",
            sha256=pdf_sha,
        )
        winning_resp = SimpleNamespace(
            attachment_id=attachment_id,
            patient_id=PATIENT_ID,
            report_id=None,
            file_name="race.pdf",
            content_type="application/pdf",
            byte_size=len(pdf_bytes),
            sha256=pdf_sha,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        tx_active = False
        delete_tx_states: list[bool] = []
        saved_keys: list[str] = []

        @asynccontextmanager
        async def tracked_tx(_db):
            nonlocal tx_active
            tx_active = True
            try:
                yield
            finally:
                tx_active = False

        with tempfile.TemporaryDirectory() as tmpdir:
            real_save = report_storage.save
            real_delete = report_storage.delete

            async def spy_save(acc_id: UUID, obj_id: UUID, content: bytes) -> str:
                key = await real_save(acc_id, obj_id, content)
                saved_keys.append(key)
                return key

            async def spy_delete(key: str) -> None:
                delete_tx_states.append(tx_active)
                await real_delete(key)

            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=tracked_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.record_control",
                        new=AsyncMock(),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                        new=AsyncMock(return_value=Ok(None)),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.persist_report_attachment_upload",
                        new=AsyncMock(return_value=Ok((winning_resp, [], False))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.save",
                        new=spy_save,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=spy_delete,
                    ),
                ):
                    stack.enter_context(cm)
                res = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )

            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(res.value.attachment_id, attachment_id)
            self.assertEqual(len(saved_keys), 1)
            self.assertEqual(delete_tx_states, [False])
            self.assertFalse(Path(saved_keys[0]).exists())

    async def test_phase3_invalidated_report_rolls_back_without_inserting_and_compensates(
        self,
    ):
        now = datetime(2026, 12, 30, 18, 55, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=1,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\nrace invalidated report"
        upload = ReportAttachmentUploadInput(
            attachment_id=uuid7(),
            report_id=REPORT_ID,
            file_name="race-report.pdf",
            content_type="application/pdf",
            sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        )
        tx_active = False
        tx_outcomes: list[str] = []
        delete_tx_states: list[bool] = []
        saved_keys: list[str] = []
        attach_add_spy = AsyncMock()
        report_row = SimpleNamespace(
            id=REPORT_ID,
            account_id=ACCOUNT_ID,
            patient_id=PATIENT_ID,
            record_status="valid",
        )

        @asynccontextmanager
        async def tracked_tx(_db):
            nonlocal tx_active
            tx_active = True
            try:
                yield
                tx_outcomes.append("commit")
            except BaseException:
                tx_outcomes.append("rollback")
                raise
            finally:
                tx_active = False

        with tempfile.TemporaryDirectory() as tmpdir:
            real_save = report_storage.save
            real_delete = report_storage.delete

            async def spy_save(acc_id: UUID, obj_id: UUID, content: bytes) -> str:
                key = await real_save(acc_id, obj_id, content)
                saved_keys.append(key)
                # Simulate report invalidated concurrently while blob was uploading!
                report_row.record_status = "entered-in-error"
                return key

            async def spy_delete(key: str) -> None:
                delete_tx_states.append(tx_active)
                await real_delete(key)

            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=tracked_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.add",
                        new=attach_add_spy,
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.clinical_patient",
                        new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.lock_clinical_patient",
                        new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.get_by",
                        new=AsyncMock(return_value=report_row),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.save",
                        new=spy_save,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=spy_delete,
                    ),
                ):
                    stack.enter_context(cm)

                res = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )

            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, AccountObjectNotFound)
            # Zero rows inserted into report_attachments; Phase 3 tx rolled back (never committed).
            attach_add_spy.assert_not_awaited()
            self.assertEqual(tx_outcomes, ["commit", "rollback"])
            # Blob compensated strictly outside transaction(db).
            self.assertEqual(len(saved_keys), 1)
            self.assertEqual(delete_tx_states, [False])
            self.assertFalse(Path(saved_keys[0]).exists())

    async def test_http_multipart_route_headers_status_codes_and_body_limits(self):
        attachment_id = uuid7()
        now = datetime(2026, 12, 30, 19, 0, tzinfo=UTC)
        pdf_bytes = b"%PDF-1.4\nhello http multipart"
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

        async def fake_db():
            yield AsyncMock()

        app.dependency_overrides[get_db] = fake_db
        try:
            with patch(
                "src.api.audit.application.controls_cases.record_http_denial",
                new=AsyncMock(),
            ):
                transport = ASGITransport(app=app)
                async with AsyncClient(
                    transport=transport, base_url="http://test"
                ) as client:
                    url = f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments"

                    # 1. Success -> 201 + Cache-Control: no-store
                    ok_resp = SimpleNamespace(
                        attachment_id=attachment_id,
                        patient_id=PATIENT_ID,
                        report_id=None,
                        file_name="scan.pdf",
                        content_type="application/pdf",
                        byte_size=len(pdf_bytes),
                        sha256=pdf_sha,
                        uploaded_at=now,
                        record_status="valid",
                        correction_reason=None,
                        created_at=now,
                        updated_at=now,
                        version=1,
                    )
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Ok(ok_resp)),
                    ) as mock_upload:
                        r = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                            files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                        )
                    self.assertEqual(r.status_code, 201)
                    self.assertEqual(r.headers.get("cache-control"), "no-store")
                    self.assertEqual(r.json()["attachmentId"], str(attachment_id))
                    self.assertIsInstance(mock_upload.await_args.args[6], UUID)

                    # 2. Unauthenticated -> 401
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Err(InvalidCredential())),
                    ):
                        r401 = await client.post(
                            url,
                            data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                            files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                        )
                    self.assertEqual(r401.status_code, 401)

                    # 3. Missing permission -> 403; commercially suspended -> 403 SUBSCRIPTION_SUSPENDED
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Err(AccessDenied())),
                    ):
                        r403 = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                            files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                        )
                    self.assertEqual(r403.status_code, 403)
                    self.assertEqual(r403.json()["code"], "PERMISSION_DENIED")

                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Err(CommerciallySuspended())),
                    ):
                        r_susp = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                            files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                        )
                    self.assertEqual(r_susp.status_code, 403)
                    self.assertEqual(r_susp.json()["code"], "SUBSCRIPTION_SUSPENDED")

                    # 4. Idempotency conflict -> 409 IDEMPOTENCY_CONFLICT
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(
                            return_value=Err(AccountRuleError("IDEMPOTENCY_CONFLICT"))
                        ),
                    ):
                        r409 = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                            files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                        )
                    self.assertEqual(r409.status_code, 409)
                    self.assertEqual(r409.json()["code"], "IDEMPOTENCY_CONFLICT")

                    # 4b. SHA-256 mismatch & invalid attachment content preserve exact 422 codes.
                    for expected_code in (
                        "SHA256_MISMATCH",
                        "INVALID_ATTACHMENT_CONTENT",
                    ):
                        with patch(
                            "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                            new=AsyncMock(
                                return_value=Err(AccountRuleError(expected_code))
                            ),
                        ):
                            r422 = await client.post(
                                url,
                                headers={"Authorization": "Bearer ngt_test"},
                                data={
                                    "attachmentId": str(attachment_id),
                                    "sha256": pdf_sha,
                                },
                                files={
                                    "file": ("scan.pdf", pdf_bytes, "application/pdf")
                                },
                            )
                        self.assertEqual(r422.status_code, 422)
                        self.assertEqual(r422.json()["code"], expected_code)

                    # 4c. ATTACHMENT_TOO_LARGE maps to 413 REQUEST_TOO_LARGE.
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(
                            return_value=Err(AccountRuleError("ATTACHMENT_TOO_LARGE"))
                        ),
                    ):
                        r413_domain = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                            files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                        )
                    self.assertEqual(r413_domain.status_code, 413)
                    self.assertEqual(r413_domain.json()["code"], "REQUEST_TOO_LARGE")

                    # 5. PathAwareBodyLimitMiddleware enforces 6 MB on billing/subscriptions and 16 MiB body / 15 MiB file on report-attachments.
                    r_billing_big = await client.post(
                        "/v1/patient/billing/reports",
                        headers={"Content-Length": str(MAX_EVIDENCE_BODY_BYTES + 1)},
                        content=b"x",
                    )
                    self.assertEqual(r_billing_big.status_code, 413)

                    r_att_big = await client.post(
                        url,
                        headers={"Content-Length": str(MAX_ATTACHMENT_BODY_BYTES + 1)},
                        content=b"x",
                    )
                    self.assertEqual(r_att_big.status_code, 413)
        finally:
            app.dependency_overrides.clear()

    async def test_path_aware_middleware_allows_10mb_attachment_but_blocks_10mb_evidence(
        self,
    ):
        async def ok_app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        mw = PathAwareBodyLimitMiddleware(
            ok_app,
            default_max_bytes=MAX_BODY_BYTES,
            upload_max_bytes=MAX_EVIDENCE_BODY_BYTES,
            attachment_max_bytes=MAX_ATTACHMENT_BODY_BYTES,
        )

        async def run_with_len(path: str, content_length: int) -> int:
            status_code = 0

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(msg):
                nonlocal status_code
                if msg["type"] == "http.response.start":
                    status_code = msg["status"]

            scope = {
                "type": "http",
                "method": "POST",
                "path": path,
                "headers": [(b"content-length", str(content_length).encode("ascii"))],
            }
            await mw(scope, receive, send)
            return status_code

        ten_mb = 10 * 1024 * 1024
        self.assertEqual(
            await run_with_len(
                f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments",
                ten_mb,
            ),
            200,
        )
        self.assertEqual(
            await run_with_len(
                f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments",
                MAX_ATTACHMENT_BODY_BYTES + 1,
            ),
            413,
        )
        self.assertEqual(
            await run_with_len("/v1/patient/billing/reports", ten_mb),
            413,
        )
        self.assertEqual(
            await run_with_len(
                f"/v1/accounts/{ACCOUNT_ID}/subscription/reports/{REPORT_ID}/evidence",
                ten_mb,
            ),
            413,
        )
        # Non-UUID path segments fall back to the 1 MiB default limit.
        two_mb = 2 * 1024 * 1024
        self.assertEqual(
            await run_with_len(
                "/v1/accounts/not-a-uuid/patients/also-bad/report-attachments",
                two_mb,
            ),
            413,
        )
        self.assertEqual(
            await run_with_len(
                "/v1/accounts/---/subscription/reports/---/evidence",
                two_mb,
            ),
            413,
        )
        # Trailing newline (%0A) must not bypass the anchor and must fall back to MAX_BODY_BYTES (1 MiB).
        self.assertEqual(
            await run_with_len(
                f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments\n",
                two_mb,
            ),
            413,
        )
        self.assertEqual(
            await run_with_len(
                f"/v1/accounts/{ACCOUNT_ID}/subscription/reports/{REPORT_ID}/evidence\n",
                two_mb,
            ),
            413,
        )

    async def test_phase3_cancelled_error_still_compensates_storage_delete_outside_tx(
        self,
    ):
        now = datetime(2026, 12, 30, 19, 10, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=1,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\ncancelled upload"
        upload = ReportAttachmentUploadInput(
            attachment_id=uuid7(),
            report_id=None,
            file_name="cancelled.pdf",
            content_type="application/pdf",
            sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        )
        tx_active = False
        delete_tx_states: list[bool] = []
        saved_keys: list[str] = []

        @asynccontextmanager
        async def tracked_tx(_db):
            nonlocal tx_active
            tx_active = True
            try:
                yield
            finally:
                tx_active = False

        with tempfile.TemporaryDirectory() as tmpdir:
            real_save = report_storage.save
            real_delete = report_storage.delete

            async def spy_save(acc_id: UUID, obj_id: UUID, content: bytes) -> str:
                key = await real_save(acc_id, obj_id, content)
                saved_keys.append(key)
                return key

            async def spy_delete(key: str) -> None:
                delete_tx_states.append(tx_active)
                await real_delete(key)

            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=tracked_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                        new=AsyncMock(return_value=Ok(None)),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.persist_report_attachment_upload",
                        new=AsyncMock(side_effect=asyncio.CancelledError()),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.save",
                        new=spy_save,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=spy_delete,
                    ),
                ):
                    stack.enter_context(cm)
                with self.assertRaises(asyncio.CancelledError):
                    await upload_report_attachment_multipart(
                        AsyncMock(),
                        "ngt_tok",
                        ACCOUNT_ID,
                        PATIENT_ID,
                        upload,
                        _bytes_reader(pdf_bytes),
                        uuid7(),
                    )

            self.assertEqual(len(saved_keys), 1)
            self.assertEqual(delete_tx_states, [False])
            self.assertFalse(Path(saved_keys[0]).exists())

    async def test_phase3_dao_integrity_error_cross_account_404_replay_and_conflict(
        self,
    ):
        now = datetime(2026, 12, 30, 19, 15, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=1,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        pdf_bytes = b"%PDF-1.4\nintegrity race"
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        attachment_id = uuid7()
        upload = ReportAttachmentUploadInput(
            attachment_id=attachment_id,
            report_id=None,
            file_name="race.pdf",
            content_type="application/pdf",
            sha256=pdf_sha,
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        # 1. Cross-account concurrent collision -> compensated + uniform 404 AccountObjectNotFound.
        other_account_row = SimpleNamespace(
            id=attachment_id,
            account_id=uuid7(),
            patient_id=PATIENT_ID,
            file_name="race.pdf",
            content_type="application/pdf",
            byte_size=len(pdf_bytes),
            sha256=pdf_sha,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            delete_spy = AsyncMock(wraps=report_storage.delete)
            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=fake_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                        new=AsyncMock(return_value=Ok(None)),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.persist_report_attachment_upload",
                        new=AsyncMock(side_effect=DAOIntegrityError("pk collision")),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                        new=AsyncMock(return_value=other_account_row),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=delete_spy,
                    ),
                ):
                    stack.enter_context(cm)
                cross_res = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
            self.assertIsInstance(cross_res, Err)
            self.assertIsInstance(cross_res.error, AccountObjectNotFound)
            delete_spy.assert_awaited_once()

        # 2. Same-account concurrent idempotent race -> compensated + Ok replay + ControlAudit.
        same_account_row = SimpleNamespace(
            id=attachment_id,
            account_id=ACCOUNT_ID,
            patient_id=PATIENT_ID,
            file_name="race.pdf",
            content_type="application/pdf",
            byte_size=len(pdf_bytes),
            sha256=pdf_sha,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            control_mock = AsyncMock()
            delete_spy = AsyncMock(wraps=report_storage.delete)
            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=fake_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.record_control",
                        new=control_mock,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                        new=AsyncMock(return_value=Ok(None)),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.persist_report_attachment_upload",
                        new=AsyncMock(side_effect=DAOIntegrityError("pk collision")),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                        new=AsyncMock(return_value=same_account_row),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.for_attachment",
                        new=AsyncMock(return_value=None),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=delete_spy,
                    ),
                ):
                    stack.enter_context(cm)
                replay_res = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
            self.assertIsInstance(replay_res, Ok)
            assert isinstance(replay_res, Ok)
            self.assertEqual(replay_res.value.attachment_id, attachment_id)
            delete_spy.assert_awaited_once()
            control_mock.assert_awaited_once()

        # 3. Same-account concurrent conflicting payload -> compensated + 409 IDEMPOTENCY_CONFLICT.
        conflicting_same_account_row = SimpleNamespace(
            id=attachment_id,
            account_id=ACCOUNT_ID,
            patient_id=PATIENT_ID,
            file_name="other.pdf",
            content_type="application/pdf",
            byte_size=len(pdf_bytes),
            sha256="b" * 64,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            delete_spy = AsyncMock(wraps=report_storage.delete)
            with ExitStack() as stack:
                for cm in (
                    patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                    patch.object(storage_settings, "STORAGE_BUCKET", None),
                    patch(
                        "src.api.sync.application.operations_cases.transaction",
                        new=fake_tx,
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.authorized_context",
                        new=AsyncMock(return_value=Ok((ctx, head))),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                        new=AsyncMock(return_value=now),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                        new=AsyncMock(return_value=Empty),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                        new=AsyncMock(return_value=Ok(None)),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.persist_report_attachment_upload",
                        new=AsyncMock(side_effect=DAOIntegrityError("pk collision")),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                        new=AsyncMock(return_value=conflicting_same_account_row),
                    ),
                    patch(
                        "src.api.diagnostic_results.application.report_cases.dao_reports.for_attachment",
                        new=AsyncMock(return_value=None),
                    ),
                    patch(
                        "src.api.sync.application.operations_cases.report_storage.delete",
                        new=delete_spy,
                    ),
                ):
                    stack.enter_context(cm)
                conflict_res = await upload_report_attachment_multipart(
                    AsyncMock(),
                    "ngt_tok",
                    ACCOUNT_ID,
                    PATIENT_ID,
                    upload,
                    _bytes_reader(pdf_bytes),
                    uuid7(),
                )
            self.assertIsInstance(conflict_res, Err)
            assert isinstance(conflict_res, Err)
            self.assertIsInstance(conflict_res.error, AccountRuleError)
            self.assertEqual(conflict_res.error.code, "IDEMPOTENCY_CONFLICT")
            delete_spy.assert_awaited_once()

    async def test_unauthenticated_and_unauthorized_requests_never_read_file_bytes(
        self,
    ):
        attachment_id = uuid7()
        pdf_bytes = b"%PDF-1.4\nshould never be read"
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

        # 1. Missing Authorization header -> 401 before UploadFile.read is ever called.
        async def fake_db():
            yield AsyncMock()

        app.dependency_overrides[get_db] = fake_db
        try:
            read_spy = AsyncMock(side_effect=AssertionError("file.read must not run"))
            with (
                patch(
                    "src.api.audit.application.controls_cases.record_http_denial",
                    new=AsyncMock(),
                ),
                patch.object(UploadFile, "read", new=read_spy),
            ):
                transport = ASGITransport(app=app)
                async with AsyncClient(
                    transport=transport, base_url="http://test"
                ) as client:
                    url = f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments"
                    r401 = await client.post(
                        url,
                        data={"attachmentId": str(attachment_id), "sha256": pdf_sha},
                        files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
                    )
            self.assertEqual(r401.status_code, 401)
            read_spy.assert_not_awaited()
        finally:
            app.dependency_overrides.clear()

        # 2. Unauthorized (AccessDenied) or unknown patient (404) never awaits read_content.
        @asynccontextmanager
        async def fake_tx(_db):
            yield

        upload = ReportAttachmentUploadInput(
            attachment_id=attachment_id,
            report_id=None,
            file_name="scan.pdf",
            content_type="application/pdf",
            sha256=pdf_sha,
        )
        reader_spy = AsyncMock(side_effect=AssertionError("read_content must not run"))
        with (
            patch(
                "src.api.sync.application.operations_cases.transaction", new=fake_tx
            ),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                new=AsyncMock(return_value=Err(AccessDenied())),
            ),
        ):
            denied = await upload_report_attachment_multipart(
                AsyncMock(),
                "ngt_tok",
                ACCOUNT_ID,
                PATIENT_ID,
                upload,
                reader_spy,
                uuid7(),
            )
        self.assertIsInstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)
        reader_spy.assert_not_awaited()

    async def test_exact_15mib_multipart_upload_succeeds_and_15mib_plus_1_returns_413(
        self,
    ):
        now = datetime(2026, 12, 30, 19, 20, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=1,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        exact_15mib = b"%PDF-1.4\n" + (b"X" * (MAX_ATTACHMENT_BYTES - 9))
        self.assertEqual(len(exact_15mib), MAX_ATTACHMENT_BYTES)
        exact_sha = hashlib.sha256(exact_15mib).hexdigest()

        over_15mib = exact_15mib + b"Y"
        self.assertEqual(len(over_15mib), MAX_ATTACHMENT_BYTES + 1)
        over_sha = hashlib.sha256(over_15mib).hexdigest()

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        async def fake_db():
            yield AsyncMock()

        app.dependency_overrides[get_db] = fake_db
        try:
            project_stage3_mock = AsyncMock()
            with tempfile.TemporaryDirectory() as tmpdir:
                with ExitStack() as stack:
                    for cm in (
                        patch.object(storage_settings, "STORAGE_ROOT", tmpdir),
                        patch.object(storage_settings, "STORAGE_BUCKET", None),
                        patch(
                            "src.api.diagnostic_results.application.report_cases.project_stage3_entry",
                            new=project_stage3_mock,
                        ),
                        patch(
                            "src.api.audit.application.controls_cases.record_http_denial",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.transaction",
                            new=fake_tx,
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.authorized_context",
                            new=AsyncMock(return_value=Ok((ctx, head))),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                            new=AsyncMock(return_value=now),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.dao_heads.advance",
                            new=AsyncMock(return_value=2),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                            new=AsyncMock(return_value=Empty),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.dao_receipts.record",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.dao_changes.append_many",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.sync.application.operations_cases.record_operation",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                            new=AsyncMock(return_value=Empty),
                        ),
                        patch(
                            "src.api.diagnostic_results.application.report_cases.dao_report_attachments.add",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.diagnostic_results.application.report_cases.dao_report_attachment_histories.add",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.diagnostic_results.application.report_cases.clinical_patient",
                            new=AsyncMock(
                                return_value=SimpleNamespace(patient_id=PATIENT_ID)
                            ),
                        ),
                        patch(
                            "src.api.diagnostic_results.application.report_cases.lock_clinical_patient",
                            new=AsyncMock(
                                return_value=SimpleNamespace(patient_id=PATIENT_ID)
                            ),
                        ),
                    ):
                        stack.enter_context(cm)

                    transport = ASGITransport(app=app)
                    async with AsyncClient(
                        transport=transport, base_url="http://test"
                    ) as client:
                        url = f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments"
                        # Exact 15 MiB multipart body passes 16 MiB middleware & 15 MiB file ceiling -> 201!
                        att_exact = uuid7()
                        r_exact = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(att_exact),
                                "sha256": exact_sha,
                            },
                            files={
                                "file": ("exact-15mib.pdf", exact_15mib, "application/pdf")
                            },
                        )
                        self.assertEqual(r_exact.status_code, 201)
                        self.assertEqual(r_exact.json()["byteSize"], MAX_ATTACHMENT_BYTES)
                        project_stage3_mock.assert_not_awaited()

                        # 15 MiB + 1 B passes 16 MiB middleware, fails 15 MiB file ceiling -> 413 REQUEST_TOO_LARGE!
                        r_over = await client.post(
                            url,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(uuid7()),
                                "sha256": over_sha,
                            },
                            files={
                                "file": ("over-15mib.pdf", over_15mib, "application/pdf")
                            },
                        )
                        self.assertEqual(r_over.status_code, 413)
                        self.assertEqual(r_over.json()["code"], "REQUEST_TOO_LARGE")
        finally:
            app.dependency_overrides.clear()

    async def test_http_download_nosniff_dicom_mime_fallback_zero_bytes_and_404_503(
        self,
    ):
        now = datetime(2026, 12, 30, 19, 25, tzinfo=UTC)
        attachment_id = uuid7()
        dicom_bytes = (b"\x00" * 128) + b"DICM\x02\x00dicom-study"
        dicom_sha = hashlib.sha256(dicom_bytes).hexdigest()

        async def fake_db():
            yield AsyncMock()

        app.dependency_overrides[get_db] = fake_db
        try:
            with patch(
                "src.api.audit.application.controls_cases.record_http_denial",
                new=AsyncMock(),
            ):
                transport = ASGITransport(app=app)
                async with AsyncClient(
                    transport=transport, base_url="http://test"
                ) as client:
                    base = f"/v1/accounts/{ACCOUNT_ID}/patients/{PATIENT_ID}/report-attachments"

                    # 1. Download includes X-Content-Type-Options: nosniff.
                    dl_state = SimpleNamespace(
                        attachment_id=attachment_id,
                        patient_id=PATIENT_ID,
                        report_id=None,
                        file_name="study.dcm",
                        content_type="application/dicom",
                        byte_size=len(dicom_bytes),
                        sha256=dicom_sha,
                        uploaded_at=now,
                        record_status="valid",
                        correction_reason=None,
                        created_at=now,
                        updated_at=now,
                        version=1,
                    )
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.read_attachment",
                        new=AsyncMock(return_value=Ok((dl_state, dicom_bytes))),
                    ):
                        r_dl = await client.get(
                            f"{base}/{attachment_id}/content",
                            headers={"Authorization": "Bearer ngt_test"},
                        )
                    self.assertEqual(r_dl.status_code, 200)
                    self.assertEqual(
                        r_dl.headers.get("x-content-type-options"), "nosniff"
                    )
                    self.assertEqual(r_dl.content, dicom_bytes)

                    # 2. UploadFile MIME fallback with charset parameter (text/plain; charset=utf-8).
                    txt_bytes = b"Resultado normal"
                    txt_sha = hashlib.sha256(txt_bytes).hexdigest()
                    txt_state = SimpleNamespace(
                        attachment_id=attachment_id,
                        patient_id=PATIENT_ID,
                        report_id=None,
                        file_name="nota.txt",
                        content_type="text/plain",
                        byte_size=len(txt_bytes),
                        sha256=txt_sha,
                        uploaded_at=now,
                        record_status="valid",
                        correction_reason=None,
                        created_at=now,
                        updated_at=now,
                        version=1,
                    )
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Ok(txt_state)),
                    ) as mock_txt:
                        r_txt = await client.post(
                            base,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(attachment_id),
                                "sha256": txt_sha,
                            },
                            files={
                                "file": (
                                    "nota.txt",
                                    txt_bytes,
                                    "text/plain; charset=utf-8",
                                )
                            },
                        )
                    self.assertEqual(r_txt.status_code, 201)
                    self.assertEqual(
                        mock_txt.await_args.args[4].content_type, "text/plain"
                    )

                    # 3. Valid DICOM upload -> 201; forged HTML as DICOM -> 422 INVALID_ATTACHMENT_CONTENT; 0-byte -> 422 VALIDATION_ERROR.
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Ok(dl_state)),
                    ):
                        r_dcm = await client.post(
                            base,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(attachment_id),
                                "sha256": dicom_sha,
                                "contentType": "application/dicom",
                            },
                            files={
                                "file": (
                                    "study.dcm",
                                    dicom_bytes,
                                    "application/dicom",
                                )
                            },
                        )
                    self.assertEqual(r_dcm.status_code, 201)

                    @asynccontextmanager
                    async def _fake_tx(_db):
                        yield

                    ctx = _context(owner=True)
                    head = SimpleNamespace(
                        account_id=ACCOUNT_ID,
                        last_sequence=1,
                        retained_from_sequence=0,
                        permission_epoch=1,
                        date_added=now,
                        date_updated=now,
                    )
                    forged_html = b"<html><script>alert(1)</script></html>"
                    forged_sha = hashlib.sha256(forged_html).hexdigest()
                    zero_sha = hashlib.sha256(b"").hexdigest()
                    with ExitStack() as stack:
                        for cm in (
                            patch(
                                "src.api.sync.application.operations_cases.transaction",
                                new=_fake_tx,
                            ),
                            patch(
                                "src.api.sync.application.operations_cases.authorized_context",
                                new=AsyncMock(return_value=Ok((ctx, head))),
                            ),
                            patch(
                                "src.api.sync.application.operations_cases.dao_receipts.get_attachment_upload_receipt",
                                new=AsyncMock(return_value=Empty),
                            ),
                            patch(
                                "src.api.sync.application.operations_cases.preflight_report_attachment_upload",
                                new=AsyncMock(return_value=Ok(None)),
                            ),
                        ):
                            stack.enter_context(cm)
                        r_forged_dcm = await client.post(
                            base,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(uuid7()),
                                "sha256": forged_sha,
                                "contentType": "application/dicom",
                            },
                            files={
                                "file": (
                                    "forged.dcm",
                                    forged_html,
                                    "application/dicom",
                                )
                            },
                        )
                        r_zero = await client.post(
                            base,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(uuid7()),
                                "sha256": zero_sha,
                                "contentType": "application/pdf",
                            },
                            files={
                                "file": (
                                    "empty.pdf",
                                    b"",
                                    "application/pdf",
                                )
                            },
                        )
                    self.assertEqual(r_forged_dcm.status_code, 422)
                    self.assertEqual(
                        r_forged_dcm.json()["code"], "INVALID_ATTACHMENT_CONTENT"
                    )
                    self.assertEqual(r_zero.status_code, 422)
                    self.assertEqual(r_zero.json()["code"], "VALIDATION_ERROR")

                    # 4. HTTP 404 and 503 route mappings.
                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(return_value=Err(AccountObjectNotFound())),
                    ):
                        r404 = await client.post(
                            base,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(attachment_id),
                                "sha256": dicom_sha,
                            },
                            files={
                                "file": ("study.dcm", dicom_bytes, "application/dicom")
                            },
                        )
                    self.assertEqual(r404.status_code, 404)
                    self.assertEqual(r404.json()["code"], "NOT_FOUND")

                    with patch(
                        "src.api.diagnostic_results.infrastructure.reports_api.upload_report_attachment_multipart",
                        new=AsyncMock(
                            return_value=Err(AttachmentStorageUnavailableError())
                        ),
                    ):
                        r503 = await client.post(
                            base,
                            headers={"Authorization": "Bearer ngt_test"},
                            data={
                                "attachmentId": str(attachment_id),
                                "sha256": dicom_sha,
                            },
                            files={
                                "file": ("study.dcm", dicom_bytes, "application/dicom")
                            },
                        )
                    self.assertEqual(r503.status_code, 503)
                    self.assertEqual(r503.json()["code"], "DEPENDENCY_UNAVAILABLE")
        finally:
            app.dependency_overrides.clear()

    async def test_sync_snapshot_domain_presence_and_for_attachment_sql(self):
        captured_sql: list[str] = []

        class _FakeResult:
            def mappings(self):
                return self

            def one(self):
                return {"diagnostic_reports": True}

        async def fake_execute(stmt, _params=None):
            captured_sql.append(str(stmt))
            return _FakeResult()

        fake_db = SimpleNamespace(execute=fake_execute)
        presence = await dao_snapshots.domain_presence(fake_db, ACCOUNT_ID)
        self.assertTrue(presence["diagnostic_reports"])
        self.assertEqual(len(captured_sql), 1)
        self.assertIn("nightingale.diagnostic_reports", captured_sql[0])
        self.assertIn("nightingale.report_attachments", captured_sql[0])

        # Verify DiagnosticReportDAO.for_attachment generates deterministic ORDER BY ... LIMIT 1.
        captured_scalar = MagicMock()

        async def fake_scalar(stmt):
            captured_scalar(str(stmt))
            return REPORT_ID

        res_id = await dao_reports.for_attachment(
            SimpleNamespace(scalar=fake_scalar), ACCOUNT_ID, uuid7()
        )
        self.assertEqual(res_id, REPORT_ID)
        sql_text = captured_scalar.call_args.args[0]
        self.assertIn("ORDER BY", sql_text)
        self.assertIn("LIMIT", sql_text)

        # Verify OperationReceiptDAO.get_attachment_upload_receipt emits partial-index
        # literal predicates and binds entity_key as PostgreSQL JSONB (not VARCHAR).
        captured_receipt_stmts: list[object] = []

        async def fake_receipt_scalar(stmt):
            captured_receipt_stmts.append(stmt)
            return None

        target_att_id = uuid7()
        receipt = await dao_receipts.get_attachment_upload_receipt(
            SimpleNamespace(scalar=fake_receipt_scalar), ACCOUNT_ID, target_att_id
        )
        self.assertIs(receipt, Empty)
        self.assertEqual(len(captured_receipt_stmts), 1)
        dialect = pg_asyncpg.dialect()
        compiled = captured_receipt_stmts[0].compile(dialect=dialect)
        compiled_sql = str(compiled)
        self.assertIn(
            "operation_receipts.action = 'UploadReportAttachment'", compiled_sql
        )
        self.assertIn(
            "operation_receipts.entity_type = 'report_attachment'", compiled_sql
        )
        self.assertIn("operation_receipts.status = 'accepted'", compiled_sql)
        self.assertRegex(compiled_sql, r"operation_receipts\.account_id = \$\d+")
        self.assertRegex(compiled_sql, r"operation_receipts\.entity_key = \$\d+::JSONB")
        self.assertNotRegex(
            compiled_sql, r"operation_receipts\.entity_key = \$\d+::VARCHAR"
        )
        # Only account_id, entity_key, and LIMIT 1 are bound parameters (not the 3 index literals).
        self.assertEqual(
            [
                b.value
                for b in compiled.binds.values()
                if b.value
                in ("UploadReportAttachment", "report_attachment", "accepted")
            ],
            [],
        )
        jsonb_binds = [
            bind
            for bind in compiled.binds.values()
            if type(bind.type).__name__ == "JSONB"
        ]
        self.assertGreaterEqual(len(jsonb_binds), 1)
        proc = jsonb_binds[0].type.bind_processor(dialect)
        self.assertIsNotNone(proc)
        assert proc is not None
        self.assertEqual(proc(jsonb_binds[0].value), f'"{target_att_id}"')


if __name__ == "__main__":
    unittest.main()
