import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_documents.application.document_cases import (
    create_diagnostic_order_draft,
    create_parent_guidance_draft,
    emit_clinical_document,
    update_diagnostic_order_draft,
    update_parent_guidance_draft,
)
from src.api.clinical_documents.application.prescription_templates import (
    build_parent_guidance_layout,
    build_patient_copy_layout,
    build_pharmacy_copy_layout,
)
from src.api.clinical_documents.domain.diagnostic_orders import DiagnosticOrderItemInput
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    CreateDiagnosticOrderDraftPayload,
    CreateParentGuidanceDraftPayload,
    EmitClinicalDocumentPayload,
    PatientSnapshot,
    ProfessionalSnapshot,
    UpdateDiagnosticOrderDraftPayload,
    UpdateParentGuidanceDraftPayload,
    format_document_number,
)
from src.api.clinical_documents.domain.errors import ClinicalDocumentRuleError
from src.api.clinical_documents.domain.prescriptions import (
    PharmacyCopyItem,
    PrescriptionItemInput,
    PrescriptionItemResponse,
)
from src.api.clinical_documents.repository.models import ClinicalDocument
from src.core import Err, Ok


class PediatricClinicalDocumentsTests(unittest.TestCase):
    def test_prescription_item_pediatric_dosing_and_conditional_rules(self):
        adult_compat = PrescriptionItemInput(
            medication_name="Ibuprofeno 400 mg",
            dosage_instructions="1 tableta cada 8 horas si dolor",
        )
        self.assertEqual(adult_compat.schedule_kind, "fixed")
        self.assertIsNone(adult_compat.weight_kg_basis)

        with self.assertRaises(ValidationError):
            PrescriptionItemInput(
                medication_name="Acetaminofén jarabe",
                dosage_instructions="5 ml si fiebre >= 38.0 C",
                schedule_kind="conditional",
            )

        ped = PrescriptionItemInput(
            medication_name="Amoxicilina suspensión 250 mg/5 ml",
            dosage_instructions="5.5 ml vía oral cada 8 horas por 7 días",
            weight_kg_basis=Decimal("14.0"),
            mg_per_kg_basis=Decimal("80.0"),
            schedule_kind="fixed",
            bottles_count=2,
        )
        self.assertEqual(ped.bottles_count, 2)

    def test_pharmacy_copy_omits_pediatric_posology_and_patient_copy_separates_fixed_conditional(
        self,
    ):
        now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="prescription",
            status="issued",
            draft_author_user_id=uuid7(),
            document_number="REC-2026-000010",
            issued_at=now,
            issued_date=date(2026, 12, 13),
            template_version="v1",
            safety_netting_notes="Acudir a urgencias si hay tiraje intercostal o rechazo de líquidos.",
            anticipatory_guidance_notes="Mantener hidratación oral frecuente y control en 48 horas.",
            prescription_items=[
                PrescriptionItemResponse(
                    id=uuid7(),
                    position=1,
                    medication_name="Amoxicilina 250mg/5ml",
                    dosage_instructions="5.5 ml cada 8h por 7 días",
                    schedule_kind="fixed",
                    bottles_count=2,
                ),
                PrescriptionItemResponse(
                    id=uuid7(),
                    position=2,
                    medication_name="Acetaminofén 160mg/5ml",
                    dosage_instructions="4.5 ml cada 6h",
                    schedule_kind="conditional",
                    condition_text="Fiebre >= 38.0 °C",
                    bottles_count=1,
                ),
            ],
            created_at=now,
            updated_at=now,
            version=1,
        )
        header = AccountHeaderSnapshot(
            account_id=doc.account_id,
            display_name="Consulta Pediátrica",
            location_name="Consultorio 1",
            location_address="Av. Principal",
            location_city="Caracas",
            location_state="Distrito Capital",
            location_country="VE",
        )
        prof = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=uuid7(),
            public_name="Dra. Ana Pérez",
        )
        pat = PatientSnapshot(patient_id=doc.patient_id, full_name="Mateo Ruiz")

        patient_layout = build_patient_copy_layout(
            doc,
            preview_header=header,
            preview_professional=prof,
            preview_patient=pat,
        )
        headings = [b.heading for b in patient_layout.blocks]
        self.assertIn("Medicamentos fijos", headings)
        self.assertIn("Medicamentos condicionales", headings)
        self.assertIn("Signos de alarma (Safety Netting)", headings)
        self.assertIn("Guías anticipatorias preventivas", headings)

        pharmacy_layout = build_pharmacy_copy_layout(
            doc,
            preview_header=header,
            preview_professional=prof,
            preview_patient=pat,
        )
        self.assertNotIn("Fiebre", str(pharmacy_layout))
        self.assertNotIn("condition_text", PharmacyCopyItem.model_fields)

    def test_parent_guidance_layout_and_vademecum_isolation(self):
        self.assertEqual(
            format_document_number("parent_guidance", 2026, 7), "GUI-2026-000007"
        )
        now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="parent_guidance",
            status="issued",
            draft_author_user_id=uuid7(),
            document_number="GUI-2026-000007",
            issued_at=now,
            issued_date=date(2026, 12, 13),
            template_version="v1",
            safety_netting_notes="Signos de alarma respiratorios",
            anticipatory_guidance_notes="Sueño seguro boca arriba",
            created_at=now,
            updated_at=now,
            version=1,
        )
        layout = build_parent_guidance_layout(
            doc,
            preview_header=AccountHeaderSnapshot(
                account_id=doc.account_id,
                display_name="Consulta Pediátrica",
                location_name="Consultorio",
                location_address="Av. 1",
                location_city="Caracas",
                location_state="DC",
                location_country="VE",
            ),
            preview_professional=ProfessionalSnapshot(
                professional_id=uuid7(),
                user_id=uuid7(),
                public_name="Dra. Ana Pérez",
            ),
            preview_patient=PatientSnapshot(
                patient_id=doc.patient_id, full_name="Lucía Gómez"
            ),
        )
        self.assertEqual(layout.title, "GUÍA PEDIÁTRICA PARA PADRES")

        docs_dir = Path("src/api/clinical_documents")
        for py_file in docs_dir.rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            self.assertNotIn("vademecum", content)


class PediatricDocumentsUseCaseTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _ctx(modules: list[str] | None = None):
        return SimpleNamespace(
            owner=True,
            account=SimpleNamespace(
                id=uuid7(),
                display_name="Clínica Pediátrica",
                time_zone="America/Caracas",
                location_name="Consultorio 1",
                location_address="Av. 1",
                location_city="Caracas",
                location_state="DC",
                location_country="VE",
                enabled_specialty_modules=["pediatrics"]
                if modules is None
                else modules,
            ),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            clinical_document_permissions=SimpleNamespace(granted=lambda _k: True),
        )

    async def test_diagnostic_order_create_and_update_use_cases(self):
        ctx = self._ctx([])
        patient_id = uuid7()
        doc_id = uuid7()
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        stored: dict[str, object] = {}

        async def _add_doc(_db, row):
            stored["doc"] = row

        async def _get_doc(_db, _acc, _id):
            return stored.get("doc")

        async def _replace_items(_db, _acc, _doc_id, items):
            stored["items"] = items

        async def _list_items(_db, _acc, _doc_id):
            return stored.get("items", [])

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
                "src.api.clinical_documents.application.document_cases.dao_order_items.replace_for_document",
                side_effect=_replace_items,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_order_items.list_for_document",
                side_effect=_list_items,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_histories.add",
                AsyncMock(),
            ),
        ):
            created = await create_diagnostic_order_draft(
                SimpleNamespace(),
                ctx,
                CreateDiagnosticOrderDraftPayload(
                    patient_id=patient_id,
                    clinical_reason="Descartar infección urinaria",
                    items=[DiagnosticOrderItemInput(exam_name="Uroanálisis")],
                    general_instructions="Primera orina de la mañana",
                ),
                document_id=doc_id,
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            self.assertEqual(created.value.document_type, "diagnostic_order")

            updated = await update_diagnostic_order_draft(
                SimpleNamespace(),
                ctx,
                doc_id,
                1,
                UpdateDiagnosticOrderDraftPayload(
                    clinical_reason="Control febril persistente",
                    general_instructions="Traer en ayunas",
                ),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            self.assertEqual(updated.value.version, 2)
            self.assertEqual(
                updated.value.clinical_reason, "Control febril persistente"
            )

    async def test_parent_guidance_create_update_emit_and_module_gate(self):
        patient_id = uuid7()
        doc_id = uuid7()
        now = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)

        denied = await create_parent_guidance_draft(
            SimpleNamespace(),
            self._ctx([]),
            CreateParentGuidanceDraftPayload(
                patient_id=patient_id,
                safety_netting_notes="Fiebre > 38.5",
            ),
            document_id=doc_id,
        )
        self.assertIsInstance(denied, Err)
        assert isinstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)

        ctx = self._ctx(["pediatrics"])
        stored: dict[str, object] = {}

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
                            public_name="Dra. Ana",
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
                        PatientSnapshot(patient_id=patient_id, full_name="Mateo Ruiz")
                    )
                ),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                AsyncMock(return_value=4),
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
            created = await create_parent_guidance_draft(
                SimpleNamespace(),
                ctx,
                CreateParentGuidanceDraftPayload(
                    patient_id=patient_id,
                    safety_netting_notes="Dificultad para respirar",
                ),
                document_id=doc_id,
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            self.assertEqual(created.value.document_type, "parent_guidance")

            cleared = await update_parent_guidance_draft(
                SimpleNamespace(),
                ctx,
                doc_id,
                1,
                UpdateParentGuidanceDraftPayload(safety_netting_notes=None),
            )
            self.assertIsInstance(cleared, Err)
            assert isinstance(cleared, Err)
            self.assertIsInstance(cleared.error, ClinicalDocumentRuleError)
            assert isinstance(cleared.error, ClinicalDocumentRuleError)
            self.assertEqual(cleared.error.code, "PARENT_GUIDANCE_FIELDS_REQUIRED")

            updated = await update_parent_guidance_draft(
                SimpleNamespace(),
                ctx,
                doc_id,
                1,
                UpdateParentGuidanceDraftPayload(
                    anticipatory_guidance_notes="Sueño seguro en decúbito supino",
                ),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            self.assertEqual(updated.value.version, 2)

            emitted = await emit_clinical_document(
                SimpleNamespace(),
                ctx,
                doc_id,
                2,
                EmitClinicalDocumentPayload(),
            )
            self.assertIsInstance(emitted, Ok)
            assert isinstance(emitted, Ok)
            self.assertEqual(emitted.value.document_number, "GUI-2026-000004")
            self.assertEqual(
                [a.copy_kind for a in emitted.value.artifacts],
                ["parent_guidance"],
            )

    def test_dose_basis_mode_defaults_validation_and_pharmacy_omission(self):
        default_item = PrescriptionItemInput(
            medication_name="Amoxicilina 250mg/5ml",
            dosage_instructions="5 ml cada 8 horas",
        )
        self.assertEqual(default_item.dose_basis_mode, "per_day")

        per_dose = PrescriptionItemInput(
            medication_name="Acetaminofén 160mg/5ml",
            dosage_instructions="4 ml cada 6 horas",
            dose_basis_mode="per_dose",
        )
        self.assertEqual(per_dose.dose_basis_mode, "per_dose")

        resp = PrescriptionItemResponse(
            id=uuid7(),
            position=1,
            medication_name="Acetaminofén 160mg/5ml",
            dosage_instructions="4 ml cada 6 horas",
            dose_basis_mode="per_dose",
        )
        self.assertEqual(resp.model_dump(by_alias=True)["doseBasisMode"], "per_dose")
        self.assertNotIn("dose_basis_mode", PharmacyCopyItem.model_fields)

        with self.assertRaises(ValidationError):
            PrescriptionItemInput(
                medication_name="Ibuprofeno",
                dosage_instructions="5 ml",
                dose_basis_mode="per_week",
            )

    def test_vaccination_certificate_payloads_pdf_and_migration_invariants(self):
        from src.api.clinical_documents.application.artifact_cases import (
            _copy_matches_document,
        )
        from src.api.clinical_documents.application.vaccination_certificate_templates import (
            build_vaccination_certificate_layout,
            render_vaccination_certificate_pdf,
        )
        from src.api.clinical_documents.domain.documents import (
            CreateVaccinationCertificateDraftPayload,
            GuardianSnapshot,
            UpdateVaccinationCertificateDraftPayload,
            VaccinationDoseSnapshot,
            VaccinationSeriesSummarySnapshot,
            VaccinationSnapshot,
        )

        self.assertEqual(
            format_document_number("vaccination_certificate", 2026, 1),
            "VAC-2026-000001",
        )
        self.assertTrue(
            _copy_matches_document("vaccination_certificate", "vaccination_certificate")
        )
        self.assertFalse(_copy_matches_document("vaccination_certificate", "patient"))

        patient_id = uuid7()
        created = CreateVaccinationCertificateDraftPayload.model_validate(
            {"patientId": str(patient_id), "generalInstructions": "Control escolar"}
        )
        self.assertIsNone(created.schedule_profile)
        for bad in (
            {"patientId": str(patient_id), "documentNumber": "VAC-2026-000001"},
            {"patientId": str(patient_id), "scheduleProfile": "who"},
        ):
            with self.assertRaises(ValidationError):
                CreateVaccinationCertificateDraftPayload.model_validate(bad)
        for bad_upd in ({}, {"scheduleProfile": None}, {"generalInstructions": "   "}):
            with self.assertRaises(ValidationError):
                UpdateVaccinationCertificateDraftPayload.model_validate(bad_upd)

        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=patient_id,
            document_type="vaccination_certificate",
            status="issued",
            draft_author_user_id=uuid7(),
            document_number="VAC-2026-000001",
            issued_at=now,
            issued_date=date(2026, 12, 21),
            schedule_profile="ve_pai_svpp",
            guardian_snapshot=GuardianSnapshot(
                contact_person_id=uuid7(),
                full_name="María Pérez",
                relationship_kind="mother",
                document_label="CI 18234567",
                phone="+58 4121234567",
            ),
            vaccination_snapshot=VaccinationSnapshot(
                schedule_profile="ve_pai_svpp",
                schedule_version="ve-pai-svpp-2026",
                evaluated_on=date(2026, 12, 21),
                doses=[
                    VaccinationDoseSnapshot(
                        immunization_id=uuid7(),
                        vaccine_name="Pentavalente",
                        occurrence_date="2026-03-05",
                        record_kind="administered_here",
                        source_type="professional",
                        cvx_code="198",
                        lot_number="LOT-001",
                        manufacturer="BioLab",
                        expiration_date=date(2027, 6, 30),
                        route="IM",
                        body_site="Muslo izquierdo",
                        funding_source="public",
                    )
                ],
                vaccination_summary=[
                    VaccinationSeriesSummarySnapshot(
                        antigen="dtap_hib",
                        label="Pentavalente / DTaP-Hib / DPT",
                        program_tier="pai_mpps",
                        valid_doses_recorded=1,
                        target_doses=5,
                        status="catch_up_due",
                        note="Continuar dosis 2/5",
                    )
                ],
            ),
            general_instructions="Presentar original en control escolar.",
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=2,
        )
        header = AccountHeaderSnapshot(
            account_id=doc.account_id,
            display_name="Pediatría Central",
            location_name="Consultorio 1",
            location_address="Av. Principal",
            location_city="Caracas",
            location_state="DC",
            location_country="VE",
        )
        prof = ProfessionalSnapshot(
            professional_id=uuid7(), user_id=uuid7(), public_name="Dra. Ana Pérez"
        )
        pat = PatientSnapshot(patient_id=patient_id, full_name="Mateo Ruiz")
        layout = build_vaccination_certificate_layout(
            doc,
            verification_url="/v1/public/clinical-documents/verify/TOKEN123456789012",
            preview_header=header,
            preview_professional=prof,
            preview_patient=pat,
        )
        self.assertEqual(layout.title, "CERTIFICADO DE INMUNIZACIONES")
        self.assertIsNotNone(layout.qr_payload)
        self.assertIn("María Pérez", str(layout))
        self.assertIn("Pentavalente", str(layout))
        self.assertIn("PAI (MPPS)", str(layout))
        pdf_bytes = render_vaccination_certificate_pdf(
            doc,
            verification_url="/v1/public/clinical-documents/verify/TOKEN123456789012",
            preview_header=header,
            preview_professional=prof,
            preview_patient=pat,
        )
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        m5 = (
            Path(__file__).resolve().parents[1]
            / "migrations/versions/20261221_05_clinical_documents_vac_and_dose_mode.py"
        ).read_text(encoding="utf-8")
        for token in (
            "ck_cd_schedule_profile",
            "ck_cd_vac_cols_only",
            "ck_cd_vac_snapshot_req",
            "ck_rx_items_dose_basis_mode",
            "vaccination_certificate",
            "clinical_document_sequences",
        ):
            self.assertIn(token, m5)

    async def test_vac_lifecycle_assistant_denied_emit_hub_blocked_and_minimal_qr(self):
        from src.api.clinical_documents.application.document_cases import (
            create_vaccination_certificate_draft,
            update_vaccination_certificate_draft,
        )
        from src.api.clinical_documents.application.patient_cases import (
            issue_document_grant,
        )
        from src.api.clinical_documents.application.verification_cases import (
            verify_clinical_document_qr,
        )
        from src.api.clinical_documents.domain.documents import (
            CreateVaccinationCertificateDraftPayload,
            DocumentGrantCreateRequest,
            UpdateVaccinationCertificateDraftPayload,
        )
        from src.api.clinical_records.domain.immunizations import (
            PatientImmunizationResponse,
        )

        patient_id = uuid7()
        doc_id = uuid7()
        now = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
        assistant_ctx = SimpleNamespace(
            owner=False,
            account=self._ctx(["pediatrics"]).account,
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            clinical_document_permissions=SimpleNamespace(
                granted=lambda k: k == "clinical_documents_draft"
            ),
        )
        owner_ctx = self._ctx(["pediatrics"])
        stored: dict[str, ClinicalDocument] = {}

        async def _add_doc(_db, row):
            stored["doc"] = row

        async def _get_doc(_db, _acc, _id):
            return stored.get("doc")

        valid_dose = PatientImmunizationResponse(
            immunization_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            vaccine_name="Pentavalente",
            occurrence_date="2026-03-05",
            record_kind="administered_here",
            source_type="professional",
            cvx_code="198",
            lot_number="LOT-A",
            funding_source="public",
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        guardian_summary = {
            "contact_person_id": uuid7(),
            "full_name": "Carlos Ruiz",
            "relationship_kind": "father",
            "document_label": "CI 15000111",
            "phone": "+58 4141112233",
        }
        token = "a" * 32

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
                AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account",
                side_effect=_get_doc,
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
                            public_name="Dra. Ana",
                            user_id=owner_ctx.actor.user_id,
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
                        PatientSnapshot(
                            patient_id=patient_id,
                            full_name="Mateo Ruiz",
                            birth_date=date(2026, 1, 1),
                        )
                    )
                ),
            ),
            patch(
                "src.api.clinical_documents.application.snapshot_cases.active_responsible_guardian_summary",
                AsyncMock(return_value=guardian_summary),
            ),
            patch(
                "src.api.clinical_documents.application.snapshot_cases.valid_immunization_details_for_certificate",
                AsyncMock(return_value=[valid_dose]),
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
            # Disabled pediatrics module rejected
            denied_mod = await create_vaccination_certificate_draft(
                SimpleNamespace(),
                self._ctx([]),
                CreateVaccinationCertificateDraftPayload(patient_id=patient_id),
                document_id=doc_id,
            )
            self.assertIsInstance(denied_mod, Err)
            assert isinstance(denied_mod, Err)
            self.assertIsInstance(denied_mod.error, AccessDenied)

            # Assistant with draft permission can draft & update, but cannot emit
            drafted = await create_vaccination_certificate_draft(
                SimpleNamespace(),
                assistant_ctx,
                CreateVaccinationCertificateDraftPayload(patient_id=patient_id),
                document_id=doc_id,
            )
            self.assertIsInstance(drafted, Ok)
            assert isinstance(drafted, Ok)
            self.assertEqual(drafted.value.document_type, "vaccination_certificate")

            updated = await update_vaccination_certificate_draft(
                SimpleNamespace(),
                assistant_ctx,
                doc_id,
                1,
                UpdateVaccinationCertificateDraftPayload(
                    general_instructions="Para inscripción escolar"
                ),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            self.assertEqual(updated.value.version, 2)

            denied_emit = await emit_clinical_document(
                SimpleNamespace(),
                assistant_ctx,
                doc_id,
                2,
                EmitClinicalDocumentPayload(),
                qr_token=token,
            )
            self.assertIsInstance(denied_emit, Err)
            assert isinstance(denied_emit, Err)
            self.assertIsInstance(denied_emit.error, AccessDenied)

            emitted = await emit_clinical_document(
                SimpleNamespace(),
                owner_ctx,
                doc_id,
                2,
                EmitClinicalDocumentPayload(),
                qr_token=token,
            )
            self.assertIsInstance(emitted, Ok)
            assert isinstance(emitted, Ok)
            self.assertEqual(emitted.value.document_number, "VAC-2026-000001")
            self.assertEqual(
                [a.copy_kind for a in emitted.value.artifacts],
                ["vaccination_certificate"],
            )
            assert emitted.value.guardian_snapshot is not None
            self.assertEqual(emitted.value.guardian_snapshot.full_name, "Carlos Ruiz")
            assert emitted.value.vaccination_snapshot is not None
            self.assertEqual(len(emitted.value.vaccination_snapshot.doses), 1)
            self.assertIsNotNone(stored["doc"].qr_token_hash)

            # Hub grant strictly rejected with 409 code
            with patch(
                "src.api.clinical_documents.application.patient_cases.dao_grants.get",
                AsyncMock(
                    return_value=__import__(
                        "src.core.utils.utils", fromlist=["Empty"]
                    ).Empty
                ),
            ):
                grant_res = await issue_document_grant(
                    SimpleNamespace(),
                    owner_ctx,
                    DocumentGrantCreateRequest(
                        operation_id=uuid7(),
                        document_id=doc_id,
                        actions=["read_document"],
                    ),
                )
            self.assertIsInstance(grant_res, Err)
            assert isinstance(grant_res, Err)
            assert isinstance(grant_res.error, ClinicalDocumentRuleError)
            self.assertEqual(
                grant_res.error.code, "VACCINATION_CERTIFICATE_HUB_FORBIDDEN"
            )

            # Minimal public QR verification returns zero patient/dose data
            with patch(
                "src.api.clinical_documents.application.verification_cases.dao_documents.by_qr_token_hash",
                AsyncMock(return_value=stored["doc"]),
            ):
                qr_res = await verify_clinical_document_qr(SimpleNamespace(), token)
            self.assertIsInstance(qr_res, Ok)
            assert isinstance(qr_res, Ok)
            qr_dump = qr_res.value.model_dump(mode="json", by_alias=True)
            self.assertEqual(qr_dump["documentNumber"], "VAC-2026-000001")
            self.assertEqual(qr_dump["documentType"], "vaccination_certificate")
            self.assertNotIn("patientId", qr_dump)
            self.assertNotIn("vaccinationSnapshot", qr_dump)

    def test_prescription_draft_fingerprint_preserves_legacy_default_dose_basis_mode(
        self,
    ):
        from src.api.sync.application.operations_cases import _operation_fingerprint
        from src.api.sync.domain.operations import OperationEnvelope

        op_id = uuid7()
        doc_id = uuid7()
        pat_id = uuid7()
        common = {
            "operationId": str(op_id),
            "contractVersion": 1,
            "action": "CreatePrescriptionDraft",
            "entityKey": str(doc_id),
            "expectedVersion": 0,
        }
        item_legacy = {
            "medicationName": "Acetaminofén",
            "dosageInstructions": "5 ml cada 8h",
        }
        op_legacy = OperationEnvelope.model_validate(
            {**common, "payload": {"patientId": str(pat_id), "items": [item_legacy]}}
        )
        op_default = OperationEnvelope.model_validate(
            {
                **common,
                "payload": {
                    "patientId": str(pat_id),
                    "items": [{**item_legacy, "doseBasisMode": "per_day"}],
                },
            }
        )
        op_per_dose = OperationEnvelope.model_validate(
            {
                **common,
                "payload": {
                    "patientId": str(pat_id),
                    "items": [{**item_legacy, "doseBasisMode": "per_dose"}],
                },
            }
        )
        from src.api.clinical_documents.domain.documents import (
            CreatePrescriptionDraftPayload,
        )

        p_legacy = CreatePrescriptionDraftPayload.model_validate(op_legacy.payload)
        p_default = CreatePrescriptionDraftPayload.model_validate(op_default.payload)
        p_per_dose = CreatePrescriptionDraftPayload.model_validate(op_per_dose.payload)
        self.assertEqual(
            _operation_fingerprint(op_legacy, p_legacy),
            _operation_fingerprint(op_default, p_default),
        )
        self.assertNotEqual(
            _operation_fingerprint(op_legacy, p_legacy),
            _operation_fingerprint(op_per_dose, p_per_dose),
        )

    def test_vac_layout_spanish_labels_and_chunked_dose_pagination(self):
        from src.api.clinical_documents.application.vaccination_certificate_templates import (
            build_vaccination_certificate_layout,
        )
        from src.api.clinical_documents.domain.documents import (
            GuardianSnapshot,
            VaccinationDoseSnapshot,
            VaccinationSnapshot,
        )

        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        doses = [
            VaccinationDoseSnapshot(
                immunization_id=uuid7(),
                vaccine_name=f"Vacuna {i}",
                occurrence_date="2026-01-10",
                record_kind="administered_here",
                funding_source="public",
                source_type="direct",
            )
            for i in range(18)
        ]
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="vaccination_certificate",
            status="issued",
            draft_author_user_id=uuid7(),
            document_number="VAC-2026-000002",
            issued_at=now,
            issued_date=date(2026, 12, 21),
            template_version="v1",
            schedule_profile="ve_pai_svpp",
            guardian_snapshot=GuardianSnapshot(
                contact_person_id=uuid7(),
                full_name="María Pérez",
                relationship_kind="mother",
            ),
            vaccination_snapshot=VaccinationSnapshot(
                schedule_profile="ve_pai_svpp",
                schedule_version="ve-pai-svpp-2026",
                evaluated_on=date(2026, 12, 21),
                doses=doses,
                vaccination_summary=[],
            ),
            created_at=now,
            updated_at=now,
            version=1,
        )
        layout = build_vaccination_certificate_layout(
            doc,
            preview_header=AccountHeaderSnapshot(
                account_id=doc.account_id,
                display_name="Clínica",
                location_name="Sede",
                location_address="Av.",
                location_city="Caracas",
                location_state="DC",
                location_country="VE",
            ),
            preview_professional=ProfessionalSnapshot(
                professional_id=uuid7(),
                user_id=uuid7(),
                public_name="Dra. Ana",
            ),
            preview_patient=PatientSnapshot(
                patient_id=doc.patient_id,
                full_name="Mateo",
                birth_date=date(2025, 1, 1),
            ),
        )
        rendered_text = "\n".join(line for blk in layout.blocks for line in blk.lines)
        self.assertIn("(Madre)", rendered_text)
        self.assertIn("Administrada en consulta", rendered_text)
        self.assertIn("Pública (PAI)", rendered_text)
        self.assertNotIn("administered_here", rendered_text)
        self.assertNotIn("(mother)", rendered_text)
        dose_blocks = [
            b for b in layout.blocks if (b.heading or "").startswith("Dosis válidas")
        ]
        self.assertEqual(len(dose_blocks), 3)  # 8 + 8 + 2

    async def test_vac_adult_patient_omits_guardian_snapshot(self):
        from src.api.clinical_documents.application.artifact_cases import (
            download_document_artifact,
        )
        from src.api.clinical_documents.application.document_cases import (
            create_vaccination_certificate_draft,
            emit_clinical_document,
        )
        from src.api.clinical_documents.application.patient_cases import (
            issue_document_grant,
        )
        from src.api.clinical_documents.application.prescription_templates import (
            build_patient_copy_layout,
            build_pharmacy_copy_layout,
        )
        from src.api.clinical_documents.application.vaccination_certificate_templates import (
            build_vaccination_certificate_layout,
        )
        from src.api.clinical_documents.domain.documents import (
            CreateVaccinationCertificateDraftPayload,
            DocumentGrantCreateRequest,
            EmitClinicalDocumentPayload,
            PatientClinicalDocumentView,
            VaccinationDoseSnapshot,
            VaccinationSnapshot,
        )
        from src.api.clinical_documents.domain.prescriptions import (
            PrescriptionItemResponse,
        )
        from src.api.patients.application.contacts_cases import (
            active_responsible_guardian_summary,
        )
        from src.core.services.clinical_document_renderer import _pdf_escape

        # 1. AUD-69: Real emit_clinical_document on adult (>=18y) omits guardian_snapshot
        now = datetime(2025, 6, 15, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        doc_id = uuid7()
        owner_ctx = self._ctx(["pediatrics"])
        stored: dict[str, ClinicalDocument] = {}

        async def _add_doc(_db, row):
            stored["doc"] = row

        async def _get_doc(_db, _acc, _id):
            return stored.get("doc")

        guardian_mock = AsyncMock(
            return_value={
                "contact_person_id": uuid7(),
                "full_name": "Should Not Be Used",
                "relationship_kind": "mother",
            }
        )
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
                AsyncMock(return_value=date(2025, 6, 15)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account",
                side_effect=_get_doc,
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
                            public_name="Dra. Ana",
                            user_id=owner_ctx.actor.user_id,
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
                        PatientSnapshot(
                            patient_id=patient_id,
                            full_name="Adulto Demo",
                            birth_date=date(2000, 1, 1),
                        )
                    )
                ),
            ),
            patch(
                "src.api.clinical_documents.application.snapshot_cases.active_responsible_guardian_summary",
                guardian_mock,
            ),
            patch(
                "src.api.clinical_documents.application.snapshot_cases.valid_immunization_details_for_certificate",
                AsyncMock(return_value=[]),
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
            drafted = await create_vaccination_certificate_draft(
                SimpleNamespace(),
                owner_ctx,
                CreateVaccinationCertificateDraftPayload(patient_id=patient_id),
                document_id=doc_id,
            )
            self.assertIsInstance(drafted, Ok)
            emitted = await emit_clinical_document(
                SimpleNamespace(),
                owner_ctx,
                doc_id,
                1,
                EmitClinicalDocumentPayload(),
                qr_token="b" * 32,
            )
            self.assertIsInstance(emitted, Ok)
            assert isinstance(emitted, Ok)
            self.assertIsNone(emitted.value.guardian_snapshot)
            guardian_mock.assert_not_awaited()

        # 2. AUD-12: omitted schedule_profile resolves by account.location_country (CO->cdc_cdsi, VE->ve_pai_svpp)
        for country, expected_profile in (("CO", "cdc_cdsi"), ("VE", "ve_pai_svpp")):
            ctx_c = self._ctx(["pediatrics"])
            ctx_c.account.location_country = country
            with (
                patch(
                    "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                    AsyncMock(return_value=SimpleNamespace(id=patient_id)),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account",
                    AsyncMock(return_value=None),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.add",
                    AsyncMock(),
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
                    "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                    AsyncMock(),
                ),
            ):
                d_res = await create_vaccination_certificate_draft(
                    SimpleNamespace(),
                    ctx_c,
                    CreateVaccinationCertificateDraftPayload(patient_id=patient_id),
                    document_id=uuid7(),
                )
            self.assertIsInstance(d_res, Ok)
            assert isinstance(d_res, Ok)
            self.assertEqual(d_res.value.schedule_profile, expected_profile)

        # 3. AUD-21 / AUD-69: guardian ordering uses real ORM date_added (never created_at)
        t0 = datetime(2024, 1, 1, 10, 0, tzinfo=UTC)
        t1 = datetime(2025, 1, 1, 10, 0, tzinfo=UTC)
        older_rel = SimpleNamespace(
            status="active",
            is_responsible_contact=True,
            representation_status="verified",
            valid_from=t0,
            valid_until=None,
            relationship_kind="father",
            date_added=t0,
        )
        older_contact = SimpleNamespace(
            id=uuid7(),
            status="active",
            full_name="Padre Primero",
            document_type="national_id",
            document_number="V-10000001",
            phone_code=None,
            phone=None,
        )
        newer_rel = SimpleNamespace(
            status="active",
            is_responsible_contact=True,
            representation_status="verified",
            valid_from=t0,
            valid_until=None,
            relationship_kind="mother",
            date_added=t1,
        )
        newer_contact = SimpleNamespace(
            id=uuid7(),
            status="active",
            full_name="Madre Posterior",
            document_type="national_id",
            document_number="V-20000002",
            phone_code=None,
            phone=None,
        )
        with patch(
            "src.api.patients.application.contacts_cases.dao_relationships.candidates",
            AsyncMock(
                return_value=[(newer_rel, newer_contact), (older_rel, older_contact)]
            ),
        ):
            picked = await active_responsible_guardian_summary(
                SimpleNamespace(), uuid7(), uuid7(), now
            )
        self.assertIsNotNone(picked)
        assert picked is not None
        self.assertEqual(picked["full_name"], "Padre Primero")

        # 4. AUD-20: voided doc with stale artifact triggers PDF watermark regeneration
        stale_doc = SimpleNamespace(
            id=doc_id,
            account_id=owner_ctx.account.id,
            document_type="prescription",
            status="voided",
            template_version="v1",
            updated_at=t1,
            version=2,
        )
        stale_artifact = SimpleNamespace(
            status="ready",
            storage_key="k1",
            content_type="application/pdf",
            updated_at=t0,
        )
        fresh_artifact = SimpleNamespace(
            status="ready",
            storage_key="k2",
            content_type="application/pdf",
            updated_at=t1,
        )
        regen_mock = AsyncMock(return_value=Ok(fresh_artifact))
        with (
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_documents.get_for_account",
                AsyncMock(return_value=stale_doc),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy",
                AsyncMock(side_effect=[stale_artifact, fresh_artifact]),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.render_and_store_artifact",
                regen_mock,
            ),
        ):
            dl_res = await download_document_artifact(
                SimpleNamespace(),
                owner_ctx,
                doc_id,
                "patient",
                storage_fetch=AsyncMock(return_value=b"%PDF-ANULADO"),
            )
        self.assertIsInstance(dl_res, Ok)
        assert isinstance(dl_res, Ok)
        regen_mock.assert_awaited_once()
        self.assertEqual(dl_res.value[1], b"%PDF-ANULADO")

        # 5. D56 / O3: parent_guidance blocked in Hub and omitted from PatientClinicalDocumentView
        pg_doc = SimpleNamespace(
            id=doc_id,
            account_id=owner_ctx.account.id,
            document_type="parent_guidance",
            status="issued",
            version=1,
        )
        with (
            patch(
                "src.api.clinical_documents.application.patient_cases.dao_documents.get_for_account",
                AsyncMock(return_value=pg_doc),
            ),
            patch(
                "src.api.clinical_documents.application.patient_cases.dao_grants.get",
                AsyncMock(
                    return_value=__import__(
                        "src.core.utils.utils", fromlist=["Empty"]
                    ).Empty
                ),
            ),
        ):
            pg_grant = await issue_document_grant(
                SimpleNamespace(),
                owner_ctx,
                DocumentGrantCreateRequest(
                    operation_id=uuid7(), document_id=doc_id, actions=["read_document"]
                ),
            )
        self.assertIsInstance(pg_grant, Err)
        assert isinstance(pg_grant, Err)
        assert isinstance(pg_grant.error, ClinicalDocumentRuleError)
        self.assertEqual(pg_grant.error.code, "PARENT_GUIDANCE_HUB_FORBIDDEN")
        self.assertNotIn(
            "safety_netting_notes", PatientClinicalDocumentView.model_fields
        )
        self.assertNotIn(
            "anticipatory_guidance_notes", PatientClinicalDocumentView.model_fields
        )

        # 6. AUD-19 / AUD-53: Rx patient copy shows weight basis; pharmacy omits; VAC shows product/admin; Unicode safe
        hdr = AccountHeaderSnapshot(
            account_id=owner_ctx.account.id,
            display_name="Clínica Pediátrica Demo",
            location_name="Sede",
            location_address="Av. Principal",
            location_city="Caracas",
            location_state="DC",
            location_country="VE",
        )
        prof = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=owner_ctx.actor.user_id,
            public_name="Dra. Ana",
        )
        pat = PatientSnapshot(
            patient_id=patient_id, full_name="Mateo", birth_date=date(2024, 1, 1)
        )
        rx_doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=hdr.account_id,
            patient_id=patient_id,
            document_type="prescription",
            status="issued",
            draft_author_user_id=owner_ctx.actor.user_id,
            document_number="RX-2025-000001",
            issued_at=now,
            issued_date=date(2025, 6, 15),
            template_version="v1",
            prescription_items=[
                PrescriptionItemResponse(
                    id=uuid7(),
                    position=1,
                    medication_name="Amoxicilina",
                    dosage_instructions="5 ml cada 8 h",
                    weight_kg_basis=Decimal("12.50"),
                    mg_per_kg_basis=Decimal("50.000"),
                    dose_basis_mode="per_day",
                )
            ],
            created_at=now,
            updated_at=now,
            version=1,
        )
        pat_txt = "\n".join(
            line
            for b in build_patient_copy_layout(
                rx_doc,
                preview_header=hdr,
                preview_professional=prof,
                preview_patient=pat,
            ).blocks
            for line in b.lines
        )
        pharm_txt = "\n".join(
            line
            for b in build_pharmacy_copy_layout(
                rx_doc,
                preview_header=hdr,
                preview_professional=prof,
                preview_patient=pat,
            ).blocks
            for line in b.lines
        )
        self.assertIn("12.50 kg", pat_txt)
        self.assertIn("50.000 mg/kg/día", pat_txt)
        self.assertNotIn("5 ml cada 8 h", pharm_txt)
        self.assertNotIn("50.000", pharm_txt)

        vac_doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=hdr.account_id,
            patient_id=patient_id,
            document_type="vaccination_certificate",
            status="issued",
            draft_author_user_id=owner_ctx.actor.user_id,
            document_number="VAC-2025-000001",
            issued_at=now,
            issued_date=date(2025, 6, 15),
            template_version="v1",
            schedule_profile="ve_pai_svpp",
            vaccination_snapshot=VaccinationSnapshot(
                schedule_profile="ve_pai_svpp",
                schedule_version="ve-pai-svpp-2026",
                evaluated_on=date(2025, 6, 15),
                doses=[
                    VaccinationDoseSnapshot(
                        immunization_id=uuid7(),
                        vaccine_name="Pentavalente",
                        product_name="Pentaxim",
                        administrator_name="Enf. Luisa Gómez",
                        occurrence_date="2024-03-01",
                        record_kind="administered_here",
                        funding_source="private",
                        source_type="professional",
                    )
                ],
                vaccination_summary=[],
            ),
            created_at=now,
            updated_at=now,
            version=1,
        )
        vac_txt = "\n".join(
            line
            for b in build_vaccination_certificate_layout(
                vac_doc,
                preview_header=hdr,
                preview_professional=prof,
                preview_patient=pat,
            ).blocks
            for line in b.lines
        )
        self.assertIn("Pentaxim", vac_txt)
        self.assertIn("Enf. Luisa Gómez", vac_txt)
        escaped = _pdf_escape("Fiebre ≥ 38.0 °C ≤ 40 → evaluar")
        self.assertNotIn("?", escaped)
        self.assertIn(">=", escaped)
        self.assertIn("<=", escaped)
        self.assertIn("->", escaped)

    async def test_download_artifact_http_persists_phase2_failure_and_blocks_version_race(
        self,
    ):
        from contextlib import asynccontextmanager

        from src.api.clinical_documents.application.artifact_cases import (
            download_document_artifact_http,
        )

        @asynccontextmanager
        async def _fake_txn(_db):
            yield

        account_id = uuid7()
        doc_id = uuid7()
        art_id = uuid7()
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        doc = SimpleNamespace(
            id=doc_id,
            account_id=account_id,
            patient_id=uuid7(),
            appointment_id=None,
            encounter_id=None,
            document_type="diagnostic_order",
            status="issued",
            draft_author_user_id=uuid7(),
            document_number="ORD-2026-000001",
            issued_at=now,
            issued_date=date(2026, 12, 20),
            template_version="v1",
            qr_token_hash=None,
            clinical_reason="Control",
            general_instructions=None,
            account_header_snapshot=None,
            professional_snapshot=None,
            patient_snapshot=None,
            void_reason=None,
            superseded_by_document_id=None,
            supersedes_document_id=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        artifact = SimpleNamespace(
            id=art_id,
            account_id=account_id,
            document_id=doc_id,
            copy_kind="diagnostic_order",
            template_version="v1",
            status="pending",
            storage_key=None,
            content_type=None,
            sha256=None,
            byte_size=None,
            attempt_count=0,
            last_error_code=None,
            created_at=now,
            updated_at=now,
        )
        scope = Ok(
            SimpleNamespace(
                owner=True,
                actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
                clinical_document_permissions=SimpleNamespace(granted=lambda _k: True),
            )
        )
        fake_state = SimpleNamespace(
            document_id=doc_id,
            document_type="diagnostic_order",
            status="issued",
            issued_at=now,
            template_version="v1",
            version=1,
        )

        # Case 1: Phase 2 render failure persists failed status and increments attempt_count.
        with (
            patch(
                "src.api.clinical_documents.application.artifact_cases.transaction",
                _fake_txn,
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.clinical_document_scope",
                AsyncMock(return_value=scope),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_documents.get_for_account",
                AsyncMock(return_value=doc),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy",
                AsyncMock(return_value=artifact),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy_update",
                AsyncMock(return_value=artifact),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_order_items.list_for_document",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases._to_response",
                return_value=fake_state,
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases._render_pdf_bytes_for_doc",
                AsyncMock(
                    return_value=Err(ClinicalDocumentRuleError("RENDER_ERROR", 1))
                ),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
        ):
            res = await download_document_artifact_http(
                SimpleNamespace(), "tok", account_id, doc_id, "diagnostic_order"
            )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        assert isinstance(res.error, ClinicalDocumentRuleError)
        self.assertEqual(res.error.code, "ARTIFACT_RENDER_FAILED")
        self.assertEqual(artifact.status, "failed")
        self.assertEqual(artifact.attempt_count, 1)
        self.assertEqual(artifact.last_error_code, "RENDER_ERROR")

        # Case 2: Concurrent void/version bump between Phase 1 and Phase 3 rejects stale commit.
        artifact.status = "pending"
        artifact.attempt_count = 0
        doc_bumped = SimpleNamespace(
            **{**doc.__dict__, "version": 2, "status": "voided"}
        )
        with (
            patch(
                "src.api.clinical_documents.application.artifact_cases.transaction",
                _fake_txn,
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.clinical_document_scope",
                AsyncMock(return_value=scope),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_documents.get_for_account",
                AsyncMock(side_effect=[doc, doc_bumped]),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy",
                AsyncMock(return_value=artifact),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_order_items.list_for_document",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases._to_response",
                return_value=fake_state,
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases._render_pdf_bytes_for_doc",
                AsyncMock(return_value=Ok(("application/pdf", "abc", b"%PDF-1.4"))),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.report_storage.save",
                AsyncMock(return_value="k/1.pdf"),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.record_control",
                AsyncMock(),
            ),
        ):
            res2 = await download_document_artifact_http(
                SimpleNamespace(), "tok", account_id, doc_id, "diagnostic_order"
            )
        self.assertIsInstance(res2, Err)
        assert isinstance(res2, Err)
        assert isinstance(res2.error, ClinicalDocumentRuleError)
        self.assertEqual(res2.error.code, "VERSION_CONFLICT")
        self.assertEqual(artifact.status, "pending")
