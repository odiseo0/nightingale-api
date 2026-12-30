import unittest
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid7

from src.api.clinical_documents.application import artifact_cases, patient_cases
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentRuleError,
    DocumentGrantNotUsable,
    DocumentStorageUnavailable,
)
from src.api.subscriptions.application import evidence_cases, review_cases
from src.api.subscriptions.application.evidence_cases import (
    EvidenceNotFound,
    EvidenceStorageUnavailable,
)
from src.core import Err, Ok
from src.core.services import report_storage


@asynccontextmanager
async def _noop_tx(_db):
    yield


def _make_doc(doc_id, account_id, patient_id):
    return SimpleNamespace(
        id=doc_id,
        account_id=account_id,
        patient_id=patient_id,
        document_type="prescription",
        status="issued",
        version=2,
        template_version=1,
        qr_token_hash=None,
        updated_at=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
    )


def _make_artifact(artifact_id, key="garage://nightingale-private/a/b"):
    return SimpleNamespace(
        id=artifact_id,
        status="ready",
        storage_key=key,
        content_type="application/pdf",
        updated_at=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
    )


class StorageConsumersErrorMappingTests(unittest.IsolatedAsyncioTestCase):
    async def test_subscriptions_distinguish_not_found_from_unavailable(self) -> None:
        db = MagicMock()
        account_id = uuid7()
        report_id = uuid7()
        fake_report = SimpleNamespace(id=report_id, status="pending")
        fake_evidence = SimpleNamespace(
            storage_key="garage://nightingale-private/acc/ev",
            content_type="image/png",
        )

        with (
            patch.object(
                evidence_cases.dao_payment_reports,
                "for_account",
                AsyncMock(return_value=fake_report),
            ),
            patch.object(
                evidence_cases.dao_report_evidence,
                "by_report",
                AsyncMock(return_value=fake_evidence),
            ),
        ):
            with patch.object(
                report_storage,
                "fetch",
                AsyncMock(side_effect=report_storage.StorageNotFoundError("missing")),
            ):
                missing = await evidence_cases.read_evidence(db, account_id, report_id)
                self.assertIsInstance(missing, Err)
                assert isinstance(missing, Err)
                self.assertIsInstance(missing.error, EvidenceNotFound)

            with patch.object(
                report_storage,
                "fetch",
                AsyncMock(side_effect=report_storage.StorageError("http://garage:3900 secret")),
            ):
                unavailable = await evidence_cases.read_evidence(db, account_id, report_id)
                self.assertIsInstance(unavailable, Err)
                assert isinstance(unavailable, Err)
                self.assertIsInstance(unavailable.error, EvidenceStorageUnavailable)

        # Operator path matches the same distinction.
        fake_operator = SimpleNamespace(id=uuid7())
        with (
            patch.object(
                review_cases,
                "authenticate_operator",
                AsyncMock(return_value=Ok(fake_operator)),
            ),
            patch.object(
                review_cases.dao_payment_reports,
                "get",
                AsyncMock(return_value=fake_report),
            ),
            patch.object(
                review_cases.dao_report_evidence,
                "by_report",
                AsyncMock(return_value=fake_evidence),
            ),
        ):
            with patch.object(
                report_storage,
                "fetch",
                AsyncMock(side_effect=report_storage.StorageNotFoundError("missing")),
            ):
                op_missing = await review_cases.read_evidence_for_operator(
                    db, "tok", report_id
                )
                self.assertIsInstance(op_missing, Err)
                assert isinstance(op_missing, Err)
                self.assertIsInstance(op_missing.error, EvidenceNotFound)

            with patch.object(
                report_storage,
                "fetch",
                AsyncMock(side_effect=report_storage.StorageError("down")),
            ):
                op_down = await review_cases.read_evidence_for_operator(
                    db, "tok", report_id
                )
                self.assertIsInstance(op_down, Err)
                assert isinstance(op_down, Err)
                self.assertIsInstance(op_down.error, EvidenceStorageUnavailable)

        # Upload path returns EvidenceStorageUnavailable when save() fails.
        with (
            patch.object(
                evidence_cases,
                "_check_content",
                return_value=Ok(("image/png", "a" * 64)),
            ),
            patch.object(
                report_storage,
                "save",
                AsyncMock(side_effect=report_storage.StorageError("down")),
            ),
        ):
            save_down = await evidence_cases.store_evidence(
                db, account_id, report_id, uuid7(), b"png"
            )
            self.assertIsInstance(save_down, Err)
            assert isinstance(save_down, Err)
            self.assertIsInstance(save_down.error, EvidenceStorageUnavailable)

    async def test_clinical_documents_staff_and_patient_distinguish_errors(self) -> None:
        db = MagicMock()
        account_id = uuid7()
        patient_id = uuid7()
        doc_id = uuid7()
        art_id = uuid7()
        doc = _make_doc(doc_id, account_id, patient_id)
        artifact = _make_artifact(art_id)
        ctx = SimpleNamespace(
            account=SimpleNamespace(id=account_id),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            owner=True,
        )

        # Staff download_document_artifact
        with (
            patch.object(artifact_cases, "_can_read", return_value=True),
            patch.object(
                artifact_cases.dao_documents,
                "get_for_account",
                AsyncMock(return_value=doc),
            ),
            patch.object(
                artifact_cases.dao_artifacts,
                "get_for_document_copy",
                AsyncMock(return_value=artifact),
            ),
        ):
            missing = await artifact_cases.download_document_artifact(
                db,
                ctx,
                doc_id,
                "patient",
                storage_fetch=AsyncMock(
                    side_effect=report_storage.StorageNotFoundError("gone")
                ),
            )
            self.assertIsInstance(missing, Err)
            assert isinstance(missing, Err)
            self.assertIsInstance(missing.error, ClinicalDocumentRuleError)
            self.assertEqual(missing.error.code, "ARTIFACT_STORAGE_MISSING")

            down = await artifact_cases.download_document_artifact(
                db,
                ctx,
                doc_id,
                "patient",
                storage_fetch=AsyncMock(
                    side_effect=report_storage.StorageError("http://garage:3900")
                ),
            )
            self.assertIsInstance(down, Err)
            assert isinstance(down, Err)
            self.assertIsInstance(down.error, DocumentStorageUnavailable)

        # Staff HTTP three-phase download_document_artifact_http
        with (
            patch.object(artifact_cases, "transaction", _noop_tx),
            patch.object(
                artifact_cases,
                "clinical_document_scope",
                AsyncMock(return_value=Ok(ctx)),
            ),
            patch.object(artifact_cases, "_can_read", return_value=True),
            patch.object(
                artifact_cases.dao_documents,
                "get_for_account",
                AsyncMock(return_value=doc),
            ),
            patch.object(
                artifact_cases.dao_artifacts,
                "get_for_document_copy",
                AsyncMock(return_value=artifact),
            ),
        ):
            with patch.object(
                report_storage,
                "fetch",
                AsyncMock(side_effect=report_storage.StorageNotFoundError("gone")),
            ):
                http_missing = await artifact_cases.download_document_artifact_http(
                    db, "tok", account_id, doc_id, "patient"
                )
                self.assertIsInstance(http_missing, Err)
                assert isinstance(http_missing, Err)
                self.assertIsInstance(http_missing.error, ClinicalDocumentRuleError)
                self.assertEqual(http_missing.error.code, "ARTIFACT_STORAGE_MISSING")

            with patch.object(
                report_storage,
                "fetch",
                AsyncMock(side_effect=report_storage.StorageError("down")),
            ):
                http_down = await artifact_cases.download_document_artifact_http(
                    db, "tok", account_id, doc_id, "patient"
                )
                self.assertIsInstance(http_down, Err)
                assert isinstance(http_down, Err)
                self.assertIsInstance(http_down.error, DocumentStorageUnavailable)

        # Staff HTTP lazy-render save() failure maps to DocumentStorageUnavailable (503).
        pending_artifact = SimpleNamespace(
            id=art_id,
            status="pending",
            storage_key=None,
            content_type="application/pdf",
            attempt_count=0,
            last_error_code=None,
            updated_at=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
        )
        fake_state = SimpleNamespace(template_version=1)
        with (
            patch.object(artifact_cases, "transaction", _noop_tx),
            patch.object(
                artifact_cases,
                "clinical_document_scope",
                AsyncMock(return_value=Ok(ctx)),
            ),
            patch.object(artifact_cases, "_can_read", return_value=True),
            patch.object(
                artifact_cases.dao_documents,
                "get_for_account",
                AsyncMock(return_value=doc),
            ),
            patch.object(
                artifact_cases.dao_artifacts,
                "get_for_document_copy",
                AsyncMock(return_value=pending_artifact),
            ),
            patch.object(
                artifact_cases.dao_artifacts,
                "get_for_document_copy_update",
                AsyncMock(return_value=pending_artifact),
            ),
            patch.object(artifact_cases.dao_artifacts, "flush", AsyncMock()),
            patch.object(
                artifact_cases,
                "_load_document_state",
                AsyncMock(return_value=fake_state),
            ),
            patch.object(
                artifact_cases,
                "_render_pdf_bytes_for_doc",
                AsyncMock(return_value=Ok(("application/pdf", "a" * 64, b"%PDF"))),
            ),
            patch.object(
                artifact_cases,
                "clinical_server_time",
                AsyncMock(return_value=datetime(2026, 12, 30, 12, 1, tzinfo=UTC)),
            ),
            patch.object(
                report_storage,
                "save",
                AsyncMock(side_effect=report_storage.StorageError("garage down")),
            ),
        ):
            save_down = await artifact_cases.download_document_artifact_http(
                db, "tok", account_id, doc_id, "patient"
            )
            self.assertIsInstance(save_down, Err)
            assert isinstance(save_down, Err)
            self.assertIsInstance(save_down.error, DocumentStorageUnavailable)
            self.assertEqual(pending_artifact.status, "failed")
            self.assertEqual(pending_artifact.last_error_code, "STORAGE_ERROR")

        # Patient download_patient_document_artifact and HTTP variant
        grant = SimpleNamespace(account_id=account_id, patient_id=patient_id)
        with (
            patch.object(
                patient_cases,
                "usable_document_grant",
                AsyncMock(return_value=Ok(grant)),
            ),
            patch.object(
                patient_cases,
                "_accessible_documents",
                AsyncMock(return_value=[doc]),
            ),
            patch.object(
                patient_cases.dao_artifacts,
                "get_for_document_copy",
                AsyncMock(return_value=artifact),
            ),
            patch.object(patient_cases, "transaction", _noop_tx),
        ):
            pat_missing = await patient_cases.download_patient_document_artifact(
                db,
                "sec",
                doc_id,
                "patient",
                storage_fetch=AsyncMock(
                    side_effect=report_storage.StorageNotFoundError("gone")
                ),
            )
            self.assertIsInstance(pat_missing, Err)
            assert isinstance(pat_missing, Err)
            self.assertIsInstance(pat_missing.error, DocumentGrantNotUsable)

            pat_down = await patient_cases.download_patient_document_artifact(
                db,
                "sec",
                doc_id,
                "patient",
                storage_fetch=AsyncMock(
                    side_effect=report_storage.StorageError("down")
                ),
            )
            self.assertIsInstance(pat_down, Err)
            assert isinstance(pat_down, Err)
            self.assertIsInstance(pat_down.error, DocumentStorageUnavailable)

            pat_http_missing = await patient_cases.download_patient_document_artifact_http(
                db,
                "sec",
                doc_id,
                "patient",
                storage_fetch=AsyncMock(
                    side_effect=report_storage.StorageNotFoundError("gone")
                ),
            )
            self.assertIsInstance(pat_http_missing, Err)
            assert isinstance(pat_http_missing, Err)
            self.assertIsInstance(pat_http_missing.error, DocumentGrantNotUsable)

            pat_http_down = await patient_cases.download_patient_document_artifact_http(
                db,
                "sec",
                doc_id,
                "patient",
                storage_fetch=AsyncMock(
                    side_effect=report_storage.StorageError("down")
                ),
            )
            self.assertIsInstance(pat_http_down, Err)
            assert isinstance(pat_http_down, Err)
            self.assertIsInstance(pat_http_down.error, DocumentStorageUnavailable)


if __name__ == "__main__":
    unittest.main()
