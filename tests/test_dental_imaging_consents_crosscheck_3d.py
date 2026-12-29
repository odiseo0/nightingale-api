import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.policies import operation_policies
from src.api.clinical_documents.application.consent_templates import (
    render_informed_consent_pdf,
)
from src.api.clinical_documents.application.patient_cases import issue_document_grant
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    CreateInformedConsentDraftPayload,
    DocumentGrantCreateRequest,
    PatientSnapshot,
    ProfessionalSnapshot,
    format_document_number,
)
from src.api.clinical_documents.domain.errors import ClinicalDocumentRuleError
from src.api.clinical_documents.repository.models import ClinicalDocument
from src.api.diagnostic_results.domain.reports import CreateDiagnosticReportPayload
from src.api.specialties.domain.systemic_crosscheck import (
    evaluate_dental_systemic_crosscheck,
)
from src.api.sync.application.capabilities_cases import get_capabilities
from src.core import Err

ROOT = Path(__file__).resolve().parents[1]


class DentalImagingConsentsCrosscheck3DTests(unittest.TestCase):
    def test_typed_dental_imaging_validation(self):
        patient_id = uuid7()
        ok = CreateDiagnosticReportPayload.model_validate(
            {
                "patientId": str(patient_id),
                "sourceName": "Centro Radiológico Dental",
                "reportKind": "imaging",
                "reportStatus": "final",
                "imagingModality": "cbct",
                "teethFdi": [36, 37],
            }
        )
        self.assertEqual(ok.imaging_modality, "cbct")
        self.assertEqual(ok.teeth_fdi, [36, 37])

        with self.assertRaises(ValidationError):
            CreateDiagnosticReportPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "sourceName": "Lab",
                    "reportKind": "laboratory",
                    "reportStatus": "final",
                    "imagingModality": "periapical",
                }
            )

        with self.assertRaises(ValidationError):
            CreateDiagnosticReportPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "sourceName": "Rx",
                    "reportKind": "imaging",
                    "reportStatus": "final",
                    "imagingModality": "periapical",
                    "teethFdi": [59],
                }
            )

    def test_informed_consent_numbering_payload_and_pdf_rendering(self):
        self.assertEqual(
            format_document_number("informed_consent", 2026, 7),
            "CON-2026-000007",
        )
        payload = CreateInformedConsentDraftPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "procedureName": "Exodoncia quirúrgica de tercer molar retenido",
                "teethFdi": [48],
                "specificRisks": "Parestesia transitoria, alveolitis seca, inflamación postoperatoria",
                "alternativesDiscussed": "Observación radiográfica periódica",
            }
        )
        self.assertEqual(payload.teeth_fdi, [48])

        now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="informed_consent",
            status="issued",
            draft_author_user_id=uuid7(),
            issued_by_user_id=uuid7(),
            document_number="CON-2026-000007",
            issued_at=now,
            issued_date=date(2026, 12, 14),
            issued_time_zone="America/Caracas",
            procedure_name=payload.procedure_name,
            teeth_fdi=[48],
            specific_risks=payload.specific_risks,
            alternatives_discussed=payload.alternatives_discussed,
            header_snapshot=AccountHeaderSnapshot(
                account_id=uuid7(),
                display_name="Clínica Dental Demo",
                location_name="Sede Principal",
                location_address="Av. Principal",
                location_city="Caracas",
                location_state="DC",
                location_country="VE",
            ),
            professional_snapshot=ProfessionalSnapshot(
                professional_id=uuid7(),
                user_id=uuid7(),
                public_name="Dra. Elena Odontóloga",
            ),
            patient_snapshot=PatientSnapshot(
                patient_id=uuid7(),
                full_name="Carlos Paciente",
            ),
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=1,
        )
        pdf = render_informed_consent_pdf(doc)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(
            "CreateInformedConsentDraft",
            set(get_capabilities().value.operation_catalog),
        )
        self.assertIn("UpdateInformedConsentDraft", operation_policies())

    def test_systemic_crosscheck_all_nine_signals_non_blocking(self):
        res = evaluate_dental_systemic_crosscheck(
            patient_id=uuid7(),
            evaluated_at=datetime(2026, 12, 14, 10, 0, tzinfo=UTC),
            allergy_texts=["Penicilina G", "Látex natural", "Lidocaína"],
            medication_texts=["Warfarina 5 mg", "Alendronato 70 mg"],
            condition_texts=["Hipertensión arterial", "Diabetes tipo 2"],
            antecedent_texts=["Embarazo 18 semanas"],
            missing_read_sections=[],
            planned_procedure="exodoncia",
            planned_analgesic="Ketorolaco 10 mg",
            planned_duration_days=7,
        )
        codes = {alert.code for alert in res.alerts}
        self.assertEqual(
            codes,
            {
                "anticoagulant_bleeding_risk",
                "bisphosphonate_onj_risk",
                "penicillin_allergy",
                "latex_allergy",
                "anesthetic_allergy",
                "pregnancy_precaution",
                "hypertension_vasoconstrictor_precaution",
                "diabetes_healing_infection_precaution",
                "ketorolac_duration_ceiling",
            },
        )

    def test_migration_08_present(self):
        source = (
            ROOT / "migrations/versions/20261213_08_dental_imaging_and_consents.py"
        ).read_text(encoding="utf-8")
        self.assertIn('revision: str = "20261213_08"', source)
        self.assertIn(
            'down_revision: str | Sequence[str] | None = "20261213_07"', source
        )
        self.assertIn("informed_consent", source)


class DentalConsentsHubIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_informed_consent_cannot_be_granted_to_public_hub(self):
        ctx = SimpleNamespace(
            owner=True,
            account=SimpleNamespace(id=uuid7()),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
        )
        doc_id = uuid7()
        consent_doc = SimpleNamespace(
            id=doc_id,
            account_id=ctx.account.id,
            patient_id=uuid7(),
            document_type="informed_consent",
            status="issued",
            version=2,
        )
        from src.core.utils.utils import Empty

        with (
            patch(
                "src.api.clinical_documents.application.patient_cases.dao_grants.get",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_documents.application.patient_cases.dao_documents.get_for_account",
                AsyncMock(return_value=consent_doc),
            ),
        ):
            res = await issue_document_grant(
                SimpleNamespace(),
                ctx,
                DocumentGrantCreateRequest(
                    operation_id=uuid7(),
                    document_id=doc_id,
                    actions=["read_document"],
                ),
            )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        assert isinstance(res.error, ClinicalDocumentRuleError)
        self.assertEqual(res.error.code, "INFORMED_CONSENT_HUB_FORBIDDEN")

    def test_systemic_crosscheck_english_negation_and_ended_anticoagulants(self):
        from datetime import UTC, datetime

        from src.api.specialties.domain.systemic_crosscheck import (
            evaluate_dental_systemic_crosscheck,
        )

        res = evaluate_dental_systemic_crosscheck(
            patient_id=uuid7(),
            evaluated_at=datetime(2026, 12, 15, 14, 0, tzinfo=UTC),
            allergy_texts=[
                "Niega alergia al látex",
                "Severe allergy to Penicillin",
            ],
            medication_texts=["Warfarin 5mg"],
            historical_medication_texts=["Alendronato 70mg semanal (suspendido 2024)"],
            condition_texts=["Diabetes Mellitus"],
            antecedent_texts=[],
            missing_read_sections=[],
        )
        codes = {a.code for a in res.alerts}
        self.assertNotIn("latex_allergy", codes)
        self.assertIn("penicillin_allergy", codes)
        self.assertIn("anticoagulant_bleeding_risk", codes)
        self.assertIn("bisphosphonate_onj_risk", codes)
        self.assertIn("diabetes_healing_infection_precaution", codes)

    async def test_informed_consent_qr_verification_rejected(self):
        from contextlib import asynccontextmanager

        from src.api.clinical_documents.application.verification_cases import (
            verify_clinical_document_qr,
        )
        from src.api.clinical_documents.domain.errors import ClinicalDocumentNotFound

        consent_doc = SimpleNamespace(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="informed_consent",
            status="issued",
            version=2,
            issued_date=None,
            issued_at=None,
            document_number="CI-0001",
            snapshot_payload={},
            items=[],
            artifacts=[],
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch(
                "src.api.clinical_documents.application.verification_cases.transaction",
                fake_tx,
            ),
            patch(
                "src.api.clinical_documents.application.verification_cases.dao_documents.by_qr_token_hash",
                AsyncMock(return_value=consent_doc),
            ),
        ):
            res = await verify_clinical_document_qr(SimpleNamespace(), "tok")
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, ClinicalDocumentNotFound)

    async def test_read_dental_systemic_crosscheck_uses_real_allergy_and_condition_models(
        self,
    ):
        from contextlib import asynccontextmanager
        from datetime import UTC, date, datetime

        from src.api.clinical_records.repository.allergies import (
            PatientAllergyIntolerance,
        )
        from src.api.clinical_records.repository.conditions import PatientCondition
        from src.api.specialties.application.systemic_cases import (
            read_dental_systemic_crosscheck,
        )
        from src.api.specialties.domain.systemic_crosscheck import (
            DentalSystemicCrosscheckQuery,
        )

        account_id = uuid7()
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
        allergy_row = PatientAllergyIntolerance(
            id=uuid7(),
            account_id=account_id,
            patient_id=patient_id,
            substance="Amoxicilina",
            reaction_description="Urticaria",
            clinical_status="active",
            verification_status="confirmed",
            created_by_user_id=uuid7(),
            updated_by_user_id=uuid7(),
            date_added=now,
            date_updated=now,
            version=1,
        )
        condition_row = PatientCondition(
            id=uuid7(),
            account_id=account_id,
            patient_id=patient_id,
            name="Hipertensión arterial",
            clinical_status="active",
            verification_status="confirmed",
            created_by_user_id=uuid7(),
            updated_by_user_id=uuid7(),
            date_added=now,
            date_updated=now,
            version=1,
        )
        self.assertFalse(hasattr(allergy_row, "record_status"))
        self.assertFalse(hasattr(condition_row, "record_status"))

        from src.api.accounts.domain.accounts import ClinicalPermissions

        ctx = SimpleNamespace(
            owner=True,
            account=SimpleNamespace(id=account_id, time_zone="America/Caracas"),
            actor=SimpleNamespace(user_id=uuid7()),
            clinical_permissions=ClinicalPermissions(
                specialty_templates="read",
                allergies="read",
                declared_medications="read",
                conditions="read",
                antecedents="read",
            ),
        )

        from src.core import Ok

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch(
                "src.api.specialties.application.systemic_cases.transaction", fake_tx
            ),
            patch(
                "src.api.specialties.application.systemic_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(ctx)),
            ),
            patch(
                "src.api.specialties.application.systemic_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.systemic_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.systemic_cases.clinical_date",
                AsyncMock(return_value=date(2026, 12, 15)),
            ),
            patch(
                "src.api.clinical_records.application.allergies_cases.dao_allergies.page",
                AsyncMock(return_value=([allergy_row], 1)),
            ),
            patch(
                "src.api.clinical_records.application.conditions_cases.dao_conditions.page",
                AsyncMock(return_value=([condition_row], 1)),
            ),
            patch(
                "src.api.specialties.application.systemic_cases.valid_declared_medications_for_patient",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.specialties.application.systemic_cases.valid_antecedents_for_patient",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.specialties.application.systemic_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_dental_systemic_crosscheck(
                SimpleNamespace(),
                "tok",
                account_id,
                patient_id,
                DentalSystemicCrosscheckQuery(),
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        codes = {a.code for a in res.value.alerts}
        self.assertIn("penicillin_allergy", codes)
        self.assertIn("hypertension_vasoconstrictor_precaution", codes)

    async def test_emit_informed_consent_has_no_qr_and_private_footer(self):
        from datetime import UTC, date, datetime

        from src.api.authorization.domain.errors import AccessDenied
        from src.api.clinical_documents.application.consent_templates import (
            build_informed_consent_layout,
        )
        from src.api.clinical_documents.application.document_cases import (
            create_informed_consent_draft,
            emit_clinical_document,
        )
        from src.api.clinical_documents.domain.documents import (
            AccountHeaderSnapshot,
            CreateInformedConsentDraftPayload,
            EmitClinicalDocumentPayload,
            PatientSnapshot,
            ProfessionalSnapshot,
        )
        from src.core import Ok

        patient_id = uuid7()
        doc_id = uuid7()
        now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)

        denied_ctx = SimpleNamespace(
            owner=True,
            account=SimpleNamespace(id=uuid7(), enabled_specialty_modules=[]),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            clinical_document_permissions=SimpleNamespace(granted=lambda _k: True),
        )
        denied = await create_informed_consent_draft(
            SimpleNamespace(),
            denied_ctx,
            CreateInformedConsentDraftPayload(
                patient_id=patient_id,
                procedure_name="Exodoncia",
                specific_risks="Edema y sangrado",
            ),
            document_id=doc_id,
        )
        self.assertIsInstance(denied, Err)
        assert isinstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)

        ctx = SimpleNamespace(
            owner=True,
            account=SimpleNamespace(
                id=uuid7(),
                display_name="Clínica Dental",
                time_zone="America/Caracas",
                location_name="Consultorio",
                location_address="Av. 1",
                location_city="Caracas",
                location_state="DC",
                location_country="VE",
                enabled_specialty_modules=["dentistry"],
            ),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            clinical_document_permissions=SimpleNamespace(granted=lambda _k: True),
        )
        stored: dict[str, ClinicalDocument] = {}

        async def _add_doc(_db, row):
            stored["doc"] = row

        async def _get_doc(_db, _acc, _id):
            return stored.get("doc")

        with (
            patch(
                "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_date",
                AsyncMock(return_value=date(2026, 12, 15)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account",
                AsyncMock(return_value=None),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account_update",
                side_effect=_get_doc,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.add",
                side_effect=_add_doc,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.own_professional",
                AsyncMock(return_value=Ok(SimpleNamespace(id=uuid7()))),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.account_professional",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            id=uuid7(),
                            public_name="Dr. Pérez",
                            user_id=ctx.actor.user_id,
                            registration_number=None,
                            specialty=None,
                        )
                    )
                ),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                AsyncMock(
                    return_value=Ok(
                        PatientSnapshot(patient_id=patient_id, full_name="Paciente Uno")
                    )
                ),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                AsyncMock(return_value=1),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_artifacts.add_many",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                AsyncMock(),
            ),
        ):
            created = await create_informed_consent_draft(
                SimpleNamespace(),
                ctx,
                CreateInformedConsentDraftPayload(
                    patient_id=patient_id,
                    procedure_name="Exodoncia simple",
                    specific_risks="Sangrado leve",
                ),
                document_id=doc_id,
            )
            self.assertIsInstance(created, Ok)

            emitted = await emit_clinical_document(
                SimpleNamespace(),
                ctx,
                doc_id,
                1,
                EmitClinicalDocumentPayload(),
            )
            self.assertIsInstance(emitted, Ok)
            assert isinstance(emitted, Ok)
            self.assertIsNone(stored["doc"].qr_token_hash)
            layout = build_informed_consent_layout(
                emitted.value,
                verification_url="https://example.test/should-never-embed",
                preview_header=AccountHeaderSnapshot(
                    account_id=ctx.account.id,
                    display_name="Clínica Dental",
                    location_name="Consultorio",
                    location_address="Av. 1",
                    location_city="Caracas",
                    location_state="DC",
                    location_country="VE",
                ),
                preview_professional=ProfessionalSnapshot(
                    professional_id=uuid7(),
                    user_id=ctx.actor.user_id,
                    public_name="Dr. Pérez",
                ),
                preview_patient=PatientSnapshot(
                    patient_id=patient_id, full_name="Paciente Uno"
                ),
            )
            self.assertIsNone(layout.qr_payload)
            self.assertEqual(
                layout.no_qr_subtitle, "(Documento privado — sin QR público)"
            )


if __name__ == "__main__":
    unittest.main()
