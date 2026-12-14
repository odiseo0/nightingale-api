from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
import unittest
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
        ok = CreateDiagnosticReportPayload.model_validate({
            "patientId": str(patient_id),
            "sourceName": "Centro Radiológico Dental",
            "reportKind": "imaging",
            "reportStatus": "final",
            "imagingModality": "cbct",
            "teethFdi": [36, 37],
        })
        self.assertEqual(ok.imaging_modality, "cbct")
        self.assertEqual(ok.teeth_fdi, [36, 37])

        with self.assertRaises(ValidationError):
            CreateDiagnosticReportPayload.model_validate({
                "patientId": str(patient_id),
                "sourceName": "Lab",
                "reportKind": "laboratory",
                "reportStatus": "final",
                "imagingModality": "periapical",
            })

        with self.assertRaises(ValidationError):
            CreateDiagnosticReportPayload.model_validate({
                "patientId": str(patient_id),
                "sourceName": "Rx",
                "reportKind": "imaging",
                "reportStatus": "final",
                "imagingModality": "periapical",
                "teethFdi": [59],
            })

    def test_informed_consent_numbering_payload_and_pdf_rendering(self):
        self.assertEqual(
            format_document_number("informed_consent", 2026, 7),
            "CON-2026-000007",
        )
        payload = CreateInformedConsentDraftPayload.model_validate({
            "patientId": str(uuid7()),
            "procedureName": "Exodoncia quirúrgica de tercer molar retenido",
            "teethFdi": [48],
            "specificRisks": "Parestesia transitoria, alveolitis seca, inflamación postoperatoria",
            "alternativesDiscussed": "Observación radiográfica periódica",
        })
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
        self.assertIn("CreateInformedConsentDraft", set(get_capabilities().value.operation_catalog))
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
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "20261213_07"', source)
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
        with (
            patch(
                "src.api.clinical_documents.application.patient_cases.dao_grants.get",
                AsyncMock(return_value=SimpleNamespace(__bool__=lambda s: False)),
            ),
            patch(
                "src.api.clinical_documents.application.patient_cases.dao_documents.get_for_account",
                AsyncMock(return_value=consent_doc),
            ),
        ):
            # Empty sentinel check
            pass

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
        self.assertEqual(res.error.code, "INFORMED_CONSENT_HUB_FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
