import ast
import csv
import io
import os
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
)
os.environ.setdefault(
    "API_SYNC_SIGNING_KEY",
    "fixture-local-dev-sync-signing-key-only-2026",
)

from httpx import ASGITransport, AsyncClient

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    BillingPermissions,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    InventoryPermissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentArtifactResponse,
    ClinicalDocumentResponse,
)
from src.api.clinical_records.application.snapshot_cases import (
    PatientClinicalExportBundle,
)
from src.api.clinical_records.domain.general_exam import GeneralPhysicalExamResponse
from src.api.diagnostic_results.application import (
    snapshot_cases as diagnostic_snapshot_cases,
)
from src.api.diagnostic_results.domain.results import ReportAttachmentResponse
from src.api.encounters.domain.addenda import ClinicalEncounterAddendumResponse
from src.api.encounters.domain.diagnoses import EncounterDiagnosisResponse
from src.api.encounters.domain.encounters import PatientEncounterResponse
from src.api.patients.application import export_cases as patient_export_cases
from src.api.patients.domain.exports import (
    PATIENTS_CSV_HEADERS,
    format_csv_rows,
    sanitize_csv_cell,
)
from src.api.patients.domain.patients import PatientProfileResponse
from src.api.specialties.application.snapshot_cases import (
    PatientSpecialtiesExportBundle,
)
from src.api.sync.application import export_cases as sync_export_cases
from src.api.sync.domain.exports import (
    PatientClinicalExportResponse,
    PatientExportQuery,
)
from src.application import app
from src.core import Err, Ok
from src.core.db import get_db


@asynccontextmanager
async def _fake_tx(_db, **_kwargs):
    yield


def _context(*, owner: bool = True, status: str = "active") -> AccountContext:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    user_id = uuid7()
    account_id = uuid7()
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=user_id,
            device_id=uuid7(),
            token_id=uuid7(),
        ),
        account=AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=user_id if owner else uuid7(),
            display_name="Consulta General",
            time_zone="America/Caracas",
            location_name="Sede",
            location_address="Av. 1",
            location_country="VE",
            location_state="Miranda",
            location_city="Caracas",
            status=status,
            no_show_grace_minutes=15,
            reminders_enabled=True,
            reminder_include_appointment_link=True,
            enabled_specialty_modules=[],
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(
            **{
                k: "read_write"
                for k in (
                    "clinical_profile",
                    "conditions",
                    "allergies",
                    "encounters",
                    "notes",
                    "measurements",
                    "immunizations",
                    "antecedents",
                    "declared_medications",
                    "care_plans",
                    "diagnostic_reports",
                    "specialty_templates",
                )
            }
        ),
        billing_permissions=BillingPermissions(),
        clinical_document_permissions=ClinicalDocumentPermissions(),
        inventory_permissions=InventoryPermissions(),
    )


class AccountExportsTests(unittest.IsolatedAsyncioTestCase):
    def test_csv_formula_injection_neutralized(self) -> None:
        self.assertEqual(sanitize_csv_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("-2+3"), "'-2+3")
        self.assertEqual(sanitize_csv_cell("@SUM(A1:A2)"), "'@SUM(A1:A2)")
        self.assertEqual(sanitize_csv_cell("\t=1"), "'\t=1")
        self.assertEqual(sanitize_csv_cell("\r=1"), "'\r=1")
        self.assertEqual(sanitize_csv_cell("\n=1"), "'\n=1")
        self.assertEqual(sanitize_csv_cell("  =CMD|x"), "'  =CMD|x")
        self.assertEqual(sanitize_csv_cell("   @SUM(A1)"), "'   @SUM(A1)")
        self.assertEqual(sanitize_csv_cell("María Pérez"), "María Pérez")
        self.assertEqual(sanitize_csv_cell(None), "")

        payload = format_csv_rows([["=CMD|x", "Av. Principal", "+584121234567"]])
        parsed = list(csv.reader(io.StringIO(payload)))
        self.assertEqual(parsed, [["'=CMD|x", "Av. Principal", "'+584121234567"]])

    def test_patients_export_files_have_no_clinical_imports(self) -> None:
        base = Path(__file__).resolve().parents[1] / "src/api/patients"
        export_files = (
            base / "domain/exports.py",
            base / "application/export_cases.py",
            base / "infrastructure/exports_api.py",
        )
        forbidden = (
            "src.api.clinical_records",
            "src.api.encounters",
            "src.api.clinical_documents",
            "src.api.medications",
            "src.api.care_plans",
            "src.api.diagnostic_results",
            "src.api.specialties",
        )
        for path in export_files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(forbidden),
                        f"Clinical import in patients export: {path}:{node.lineno} -> {node.module}",
                    )

    async def test_patients_csv_export_owner_only_and_audited(self) -> None:
        now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        owner = _context(owner=True)
        assistant = _context(owner=False)
        patient_id = uuid7()

        # Non-owner rejected with AccessDenied.
        with (
            patch.object(patient_export_cases, "transaction", _fake_tx),
            patch.object(
                patient_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(assistant.actor)),
            ),
            patch.object(
                patient_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(assistant)),
            ),
        ):
            res_asst = await patient_export_cases.prepare_patients_csv_export(
                SimpleNamespace(), "ngt_tok", assistant.account.id, uuid7()
            )
        self.assertIsInstance(res_asst, Err)
        assert isinstance(res_asst, Err)
        self.assertIsInstance(res_asst.error, AccessDenied)

        # Owner gets streaming CSV with sanitized cells + AuditEvent recorded.
        profile = SimpleNamespace(
            patient_id=patient_id,
            medical_record_number="HC-000001",
            full_name="=CMD|' /C calc'!A0",
            birth_date=date(1990, 5, 1),
            phone_code="+58",
            phone="4121234567",
            home_address="@Av. Siempre Viva",
            status="active",
            completion_status="complete",
            identification_basis="own_document",
            date_added=now,
            date_updated=now,
        )
        identifier = SimpleNamespace(
            document_type="national_id",
            issuing_country="VE",
            document_number="-12345678",
        )
        audit_mock = AsyncMock()
        with (
            patch.object(patient_export_cases, "transaction", _fake_tx),
            patch.object(
                patient_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(owner.actor)),
            ),
            patch.object(
                patient_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(owner)),
            ),
            patch.object(
                patient_export_cases.dao_patients,
                "server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(
                patient_export_cases.dao_profiles,
                "export_batch",
                new=AsyncMock(return_value=[profile]),
            ),
            patch.object(
                patient_export_cases.dao_identifiers,
                "for_patients",
                new=AsyncMock(return_value={patient_id: [identifier]}),
            ),
            patch.object(patient_export_cases, "record_control", new=audit_mock),
        ):
            res_ok = await patient_export_cases.prepare_patients_csv_export(
                SimpleNamespace(), "ngt_tok", owner.account.id, uuid7()
            )
            self.assertIsInstance(res_ok, Ok)
            assert isinstance(res_ok, Ok)
            chunks = [chunk async for chunk in res_ok.value]

        audit_mock.assert_awaited_once()
        assert audit_mock.await_args is not None
        self.assertEqual(audit_mock.await_args.args[1].action, "ExportPatientsCsv")
        rows = list(csv.reader(io.StringIO("".join(chunks))))
        self.assertEqual(rows[0], list(PATIENTS_CSV_HEADERS))
        self.assertEqual(rows[1][2], "'=CMD|' /C calc'!A0")
        self.assertEqual(rows[1][4], "'+58")
        self.assertEqual(rows[1][6], "'@Av. Siempre Viva")

    async def test_patient_json_export_owner_only_audited_and_typed(self) -> None:
        now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        owner = _context(owner=True)
        assistant = _context(owner=False)
        patient_id = uuid7()
        encounter_id = uuid7()
        attachment_id = uuid7()
        doc_id = uuid7()

        # Non-owner rejected.
        with (
            patch.object(sync_export_cases, "transaction", _fake_tx),
            patch.object(
                sync_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(assistant.actor)),
            ),
            patch.object(
                sync_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(assistant)),
            ),
        ):
            res_asst = await sync_export_cases.export_patient_clinical_record(
                SimpleNamespace(),
                "ngt_tok",
                assistant.account.id,
                patient_id,
                PatientExportQuery(),
                uuid7(),
            )
        self.assertIsInstance(res_asst, Err)
        assert isinstance(res_asst, Err)
        self.assertIsInstance(res_asst.error, AccessDenied)

        # Unknown patient returns AccountObjectNotFound.
        with (
            patch.object(sync_export_cases, "transaction", _fake_tx),
            patch.object(
                sync_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(owner.actor)),
            ),
            patch.object(
                sync_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(owner)),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_admin",
                new=AsyncMock(return_value=None),
            ),
        ):
            res_404 = await sync_export_cases.export_patient_clinical_record(
                SimpleNamespace(),
                "ngt_tok",
                owner.account.id,
                patient_id,
                PatientExportQuery(),
                uuid7(),
            )
        self.assertIsInstance(res_404, Err)
        assert isinstance(res_404, Err)
        self.assertIsInstance(res_404.error, AccountObjectNotFound)

        patient = PatientProfileResponse(
            account_id=owner.account.id,
            patient_id=patient_id,
            full_name="Juan Pérez",
            birth_date=date(1990, 5, 1),
            phone_code="+58",
            phone="4121234567",
            identification_basis="own_document",
            medical_record_number="HC-000010",
            completion_status="complete",
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )
        encounter = PatientEncounterResponse(
            encounter_id=encounter_id,
            patient_id=patient_id,
            appointment_id=None,
            attending_professional_id=uuid7(),
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Chequeo",
            reason_source_type="patient",
            record_status="valid",
            correction_reason=None,
            clinical_lock_status="closed",
            closed_at=now,
            closed_by_user_id=owner.actor.user_id,
            created_at=now,
            updated_at=now,
            version=2,
        )
        diagnosis = EncounterDiagnosisResponse(
            diagnosis_id=uuid7(),
            patient_id=patient_id,
            encounter_id=encounter_id,
            condition_id=None,
            icd10_code="I10",
            icd10_display="Hipertensión esencial",
            label="Hipertensión arterial",
            diagnosis_role="primary",
            is_adolescent_confidential=False,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        addendum = ClinicalEncounterAddendumResponse(
            addendum_id=uuid7(),
            patient_id=patient_id,
            encounter_id=encounter_id,
            body="Control de laboratorio revisado.",
            author_user_id=owner.actor.user_id,
            is_adolescent_confidential=False,
            created_at=now,
            version=1,
        )
        attachment = ReportAttachmentResponse(
            attachment_id=attachment_id,
            patient_id=patient_id,
            report_id=None,
            file_name="lab.pdf",
            content_type="application/pdf",
            byte_size=1234,
            sha256="a" * 64,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        document = ClinicalDocumentResponse(
            id=doc_id,
            account_id=owner.account.id,
            patient_id=patient_id,
            document_type="medical_leave",
            status="issued",
            draft_author_user_id=owner.actor.user_id,
            issued_by_user_id=owner.actor.user_id,
            document_number="REP-2026-000001",
            template_version="v1",
            artifacts=[
                ClinicalDocumentArtifactResponse(
                    id=uuid7(),
                    copy_kind="medical_leave",
                    template_version="v1",
                    status="ready",
                    content_type="application/pdf",
                    byte_size=2048,
                ),
                ClinicalDocumentArtifactResponse(
                    id=uuid7(),
                    copy_kind="patient",
                    template_version="v1",
                    status="pending",
                    content_type="application/pdf",
                ),
            ],
            created_at=now,
            updated_at=now,
            version=2,
        )
        draft_doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=owner.account.id,
            patient_id=patient_id,
            document_type="medical_certificate",
            status="draft",
            draft_author_user_id=owner.actor.user_id,
            template_version="v1",
            artifacts=[
                ClinicalDocumentArtifactResponse(
                    id=uuid7(),
                    copy_kind="medical_certificate",
                    template_version="v1",
                    status="pending",
                    content_type="application/pdf",
                )
            ],
            created_at=now,
            updated_at=now,
            version=1,
        )
        orphan_exam = GeneralPhysicalExamResponse(
            exam_id=uuid7(),
            patient_id=patient_id,
            encounter_id=uuid7(),
            examined_at=now,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        empty_bundle = PatientClinicalExportBundle(
            clinical_profile=None,
            section_reviews=[],
            conditions=[],
            allergies=[],
            antecedents=[],
            notes=[],
            measurements=[],
            immunizations=[],
            general_physical_exams=[orphan_exam],
            pediatric_physical_exams=[],
            pediatric_development_assessments=[],
            pediatric_screenings=[],
            pediatric_adolescent_assessments=[],
        )
        empty_specialties = PatientSpecialtiesExportBundle(
            specialty_templates=[],
            specialty_records=[],
            dental_findings=[],
            dental_treatments=[],
            dental_periodontal_charts=[],
            dental_session_notes=[],
            dental_lab_orders=[],
            pediatric_dental_preventive_records=[],
        )
        audit_mock = AsyncMock()
        with (
            patch.object(sync_export_cases, "transaction", _fake_tx),
            patch.object(
                sync_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(owner.actor)),
            ),
            patch.object(
                sync_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(owner)),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_admin",
                new=AsyncMock(return_value=(patient, [], [], [])),
            ),
            patch.object(
                sync_export_cases.dao_heads,
                "get_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch.object(
                sync_export_cases.dao_heads,
                "local_date",
                new=AsyncMock(return_value=date(2026, 12, 28)),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_clinical",
                new=AsyncMock(return_value=empty_bundle),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_encounters",
                new=AsyncMock(return_value=([encounter], [diagnosis], [addendum])),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_medications",
                new=AsyncMock(return_value=[]),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_care_plans",
                new=AsyncMock(return_value=([], [], [], [])),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_diagnostic_reports",
                new=AsyncMock(return_value=([], [], [attachment])),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_clinical_documents",
                new=AsyncMock(return_value=[document, draft_doc]),
            ),
            patch.object(
                sync_export_cases,
                "export_patient_specialties",
                new=AsyncMock(return_value=empty_specialties),
            ),
            patch.object(sync_export_cases, "record_control", new=audit_mock),
        ):
            res = await sync_export_cases.export_patient_clinical_record(
                SimpleNamespace(),
                "ngt_tok",
                owner.account.id,
                patient_id,
                PatientExportQuery(),
                uuid7(),
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        data = res.value
        audit_mock.assert_awaited_once()
        assert audit_mock.await_args is not None
        self.assertEqual(
            audit_mock.await_args.args[1].action, "ExportPatientClinicalRecord"
        )
        self.assertEqual(len(data.encounters), 1)
        self.assertEqual(data.encounters[0].clinical_lock_status, "closed")
        self.assertEqual(len(data.encounter_diagnoses), 1)
        self.assertEqual(len(data.encounter_addenda), 1)
        self.assertEqual(
            data.report_attachments[0].download_path,
            f"/v1/accounts/{owner.account.id}/patients/{patient_id}/report-attachments/{attachment_id}/content",
        )
        self.assertEqual(
            data.clinical_documents[0].artifact_download_paths,
            {
                "medical_leave": (
                    f"/v1/accounts/{owner.account.id}/clinical-documents/{doc_id}"
                    "/artifacts/medical_leave/download"
                ),
                "patient": (
                    f"/v1/accounts/{owner.account.id}/clinical-documents/{doc_id}"
                    "/artifacts/patient/download"
                ),
            },
        )
        self.assertEqual(data.clinical_documents[1].artifact_download_paths, {})
        self.assertEqual(data.general_physical_exams, [])

    async def test_inactive_account_rejected_in_both_exports(self) -> None:
        inactive_owner = _context(owner=True, status="inactive")
        with (
            patch.object(patient_export_cases, "transaction", _fake_tx),
            patch.object(
                patient_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(inactive_owner.actor)),
            ),
            patch.object(
                patient_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(inactive_owner)),
            ),
        ):
            r_csv = await patient_export_cases.prepare_patients_csv_export(
                SimpleNamespace(), "tok", inactive_owner.account.id, uuid7()
            )
        self.assertIsInstance(r_csv, Err)
        assert isinstance(r_csv, Err)
        self.assertIsInstance(r_csv.error, AccessDenied)

        with (
            patch.object(sync_export_cases, "transaction", _fake_tx),
            patch.object(
                sync_export_cases,
                "authenticate",
                new=AsyncMock(return_value=Ok(inactive_owner.actor)),
            ),
            patch.object(
                sync_export_cases,
                "account_context",
                new=AsyncMock(return_value=Ok(inactive_owner)),
            ),
        ):
            r_json = await sync_export_cases.export_patient_clinical_record(
                SimpleNamespace(),
                "tok",
                inactive_owner.account.id,
                uuid7(),
                PatientExportQuery(),
                uuid7(),
            )
        self.assertIsInstance(r_json, Err)
        assert isinstance(r_json, Err)
        self.assertIsInstance(r_json.error, AccessDenied)

    async def test_stream_patients_csv_multibatch(self) -> None:
        now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        account_id = uuid7()
        profiles = [
            SimpleNamespace(
                patient_id=uuid7(),
                medical_record_number=f"HC-{i:06d}",
                full_name=f"Paciente {i}",
                birth_date=date(1990, 1, i),
                phone_code="+58",
                phone="4121234567",
                home_address="Caracas",
                status="active",
                completion_status="complete",
                identification_basis="own_document",
                date_added=now,
                date_updated=now,
            )
            for i in range(1, 6)
        ]
        batch_mock = AsyncMock(side_effect=[profiles[2:4], profiles[4:5]])
        with (
            patch.object(patient_export_cases, "transaction", _fake_tx),
            patch.object(
                patient_export_cases.dao_profiles, "export_batch", new=batch_mock
            ),
            patch.object(
                patient_export_cases.dao_identifiers,
                "for_patients",
                new=AsyncMock(return_value={}),
            ),
        ):
            chunks = [
                chunk
                async for chunk in patient_export_cases.stream_patients_csv(
                    SimpleNamespace(),
                    account_id,
                    first_profiles=profiles[:2],
                    first_identifiers={},
                    batch_size=2,
                )
            ]
        parsed = list(csv.reader(io.StringIO("".join(chunks))))
        self.assertEqual(len(parsed), 6)
        self.assertEqual(parsed[0], list(PATIENTS_CSV_HEADERS))
        self.assertEqual(
            [r[1] for r in parsed[1:]], [f"HC-{i:06d}" for i in range(1, 6)]
        )
        self.assertEqual(batch_mock.await_count, 2)

    async def test_export_diagnostic_reports_hides_invalidated_report_id(self) -> None:
        now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()
        valid_report_id = uuid7()
        invalid_report_id = uuid7()
        att_shared = SimpleNamespace(
            id=uuid7(),
            patient_id=patient_id,
            file_name="shared.pdf",
            content_type="application/pdf",
            byte_size=100,
            sha256="a" * 64,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        att_orphan = SimpleNamespace(
            id=uuid7(),
            patient_id=patient_id,
            file_name="orphan.pdf",
            content_type="application/pdf",
            byte_size=200,
            sha256="b" * 64,
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        valid_report = SimpleNamespace(
            id=valid_report_id,
            patient_id=patient_id,
            encounter_id=None,
            report_kind="laboratory",
            imaging_modality=None,
            teeth_fdi=None,
            source_name="Lab",
            source_type="external_document",
            sample_date="2026-12-27",
            issued_date="2026-12-28",
            report_status="final",
            clinical_summary="OK",
            attachment_id=att_shared.id,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        invalid_shared_report = SimpleNamespace(
            **{
                **valid_report.__dict__,
                "id": uuid7(),
                "record_status": "entered-in-error",
                "correction_reason": "Duplicado",
            }
        )
        invalid_orphan_report = SimpleNamespace(
            **{
                **valid_report.__dict__,
                "id": invalid_report_id,
                "attachment_id": att_orphan.id,
                "record_status": "entered-in-error",
                "correction_reason": "Error",
            }
        )
        with (
            patch.object(
                diagnostic_snapshot_cases.dao_reports,
                "get_multi",
                new=AsyncMock(return_value=([valid_report], 1)),
            ),
            patch.object(
                diagnostic_snapshot_cases.dao_report_results,
                "get_multi",
                new=AsyncMock(return_value=([], 0)),
            ),
            patch.object(
                diagnostic_snapshot_cases.dao_report_attachments,
                "get_multi",
                new=AsyncMock(return_value=([att_shared, att_orphan], 2)),
            ),
        ):
            (
                _,
                _,
                attachments_default,
            ) = await diagnostic_snapshot_cases.export_patient_diagnostic_reports(
                SimpleNamespace(),
                account_id,
                patient_id,
                include_entered_in_error=False,
            )
        with (
            patch.object(
                diagnostic_snapshot_cases.dao_reports,
                "get_multi",
                new=AsyncMock(
                    return_value=(
                        [valid_report, invalid_shared_report, invalid_orphan_report],
                        3,
                    )
                ),
            ),
            patch.object(
                diagnostic_snapshot_cases.dao_report_results,
                "get_multi",
                new=AsyncMock(return_value=([], 0)),
            ),
            patch.object(
                diagnostic_snapshot_cases.dao_report_attachments,
                "get_multi",
                new=AsyncMock(return_value=([att_shared, att_orphan], 2)),
            ),
        ):
            (
                _,
                _,
                attachments_all,
            ) = await diagnostic_snapshot_cases.export_patient_diagnostic_reports(
                SimpleNamespace(),
                account_id,
                patient_id,
                include_entered_in_error=True,
            )
        by_name_default = {a.file_name: a.report_id for a in attachments_default}
        by_name_all = {a.file_name: a.report_id for a in attachments_all}
        self.assertEqual(by_name_default["shared.pdf"], valid_report_id)
        self.assertIsNone(by_name_default["orphan.pdf"])
        self.assertEqual(by_name_all["shared.pdf"], valid_report_id)
        self.assertEqual(by_name_all["orphan.pdf"], invalid_report_id)

    async def test_exports_http_routes(self) -> None:
        now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()
        patient = PatientProfileResponse(
            account_id=account_id,
            patient_id=patient_id,
            full_name="Juan Pérez",
            birth_date=date(1990, 5, 1),
            phone_code="+58",
            phone="4121234567",
            identification_basis="own_document",
            medical_record_number="HC-000010",
            completion_status="complete",
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )
        export_payload = PatientClinicalExportResponse(
            exported_at=now,
            account_id=account_id,
            patient_id=patient_id,
            include_entered_in_error=True,
            patient=patient,
        )

        async def _override_db():
            yield object()

        async def _fake_stream():
            yield format_csv_rows([PATIENTS_CSV_HEADERS])

        app.dependency_overrides[get_db] = _override_db
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                csv_url = f"/v1/accounts/{account_id}/exports/patients.csv"
                json_url = f"/v1/accounts/{account_id}/exports/patients/{patient_id}"

                with patch(
                    "src.api.patients.infrastructure.exports_api.prepare_patients_csv_export",
                    new=AsyncMock(return_value=Ok(_fake_stream())),
                ):
                    r_ok = await client.get(
                        csv_url, headers={"Authorization": "Bearer tok"}
                    )
                    self.assertEqual(r_ok.status_code, 200)
                    self.assertTrue(r_ok.headers["content-type"].startswith("text/csv"))
                    self.assertIn(
                        f"patients-{account_id}.csv",
                        r_ok.headers["content-disposition"],
                    )
                    r_422 = await client.get(
                        f"{csv_url}?foo=bar", headers={"Authorization": "Bearer tok"}
                    )
                    self.assertEqual(r_422.status_code, 422)

                with patch(
                    "src.api.patients.infrastructure.exports_api.prepare_patients_csv_export",
                    new=AsyncMock(return_value=Err(AccessDenied())),
                ):
                    self.assertEqual(
                        (
                            await client.get(
                                csv_url, headers={"Authorization": "Bearer tok"}
                            )
                        ).status_code,
                        403,
                    )

                json_mock = AsyncMock(return_value=Ok(export_payload))
                with patch(
                    "src.api.sync.infrastructure.exports_api.export_patient_clinical_record",
                    new=json_mock,
                ):
                    r_json = await client.get(
                        f"{json_url}?includeEnteredInError=true",
                        headers={"Authorization": "Bearer tok"},
                    )
                    self.assertEqual(r_json.status_code, 200)
                    self.assertTrue(r_json.json()["includeEnteredInError"])
                    assert json_mock.await_args is not None
                    self.assertTrue(
                        json_mock.await_args.args[4].include_entered_in_error
                    )
                    self.assertEqual(
                        (
                            await client.get(
                                f"{json_url}?unknown=1",
                                headers={"Authorization": "Bearer tok"},
                            )
                        ).status_code,
                        422,
                    )

                with patch(
                    "src.api.sync.infrastructure.exports_api.export_patient_clinical_record",
                    new=AsyncMock(return_value=Err(AccountObjectNotFound())),
                ):
                    self.assertEqual(
                        (
                            await client.get(
                                json_url, headers={"Authorization": "Bearer tok"}
                            )
                        ).status_code,
                        404,
                    )
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
