from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import unittest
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
        self.assertEqual(format_document_number("parent_guidance", 2026, 7), "GUI-2026-000007")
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
                enabled_specialty_modules=["pediatrics"] if modules is None else modules,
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
            self.assertEqual(updated.value.version, 2)
            self.assertEqual(updated.value.clinical_reason, "Control febril persistente")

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
            self.assertEqual(created.value.document_type, "parent_guidance")

            cleared = await update_parent_guidance_draft(
                SimpleNamespace(),
                ctx,
                doc_id,
                1,
                UpdateParentGuidanceDraftPayload(safety_netting_notes=None),
            )
            self.assertIsInstance(cleared, Err)
            self.assertIsInstance(cleared.error, ClinicalDocumentRuleError)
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
            self.assertEqual(updated.value.version, 2)

            emitted = await emit_clinical_document(
                SimpleNamespace(),
                ctx,
                doc_id,
                2,
                EmitClinicalDocumentPayload(),
            )
            self.assertIsInstance(emitted, Ok)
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
        self.assertEqual(created.schedule_profile, "ve_pai_svpp")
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
        stored: dict[str, object] = {}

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
            patch("src.api.clinical_documents.application.document_cases.lock_clinical_patient", AsyncMock(return_value=SimpleNamespace(id=patient_id))),
            patch("src.api.clinical_documents.application.document_cases.clinical_patient", AsyncMock(return_value=SimpleNamespace(id=patient_id))),
            patch("src.api.clinical_documents.application.document_cases.clinical_server_time", AsyncMock(return_value=now)),
            patch("src.api.clinical_documents.application.document_cases.clinical_date", AsyncMock(return_value=date(2026, 12, 21))),
            patch("src.api.clinical_documents.application.document_cases.dao_documents.get_for_account", side_effect=_get_doc),
            patch("src.api.clinical_documents.application.document_cases.dao_documents.get_for_account_update", side_effect=_get_doc),
            patch("src.api.clinical_documents.application.document_cases.dao_documents.add", side_effect=_add_doc),
            patch("src.api.clinical_documents.application.document_cases.dao_documents.flush", AsyncMock()),
            patch("src.api.clinical_documents.application.document_cases.dao_histories.add", AsyncMock()),
            patch("src.api.clinical_documents.application.document_cases.own_professional", AsyncMock(return_value=Ok(SimpleNamespace(id=uuid7())))),
            patch("src.api.clinical_documents.application.document_cases.account_professional", AsyncMock(return_value=Ok(SimpleNamespace(id=uuid7(), public_name="Dra. Ana", user_id=owner_ctx.actor.user_id, registration_number=None, specialty=None)))),
            patch("src.api.clinical_documents.application.document_cases.build_patient_snapshot", AsyncMock(return_value=Ok(PatientSnapshot(patient_id=patient_id, full_name="Mateo Ruiz", birth_date=date(2026, 1, 1))))),
            patch("src.api.clinical_documents.application.snapshot_cases.active_responsible_guardian_summary", AsyncMock(return_value=guardian_summary)),
            patch("src.api.clinical_documents.application.snapshot_cases.valid_immunization_details_for_certificate", AsyncMock(return_value=[valid_dose])),
            patch("src.api.clinical_documents.application.document_cases.dao_sequences.next_value", AsyncMock(return_value=1)),
            patch("src.api.clinical_documents.application.document_cases.dao_artifacts.add_many", AsyncMock()),
            patch("src.api.clinical_documents.application.document_cases.project_stage3_entry", AsyncMock()),
        ):
            # Disabled pediatrics module rejected
            denied_mod = await create_vaccination_certificate_draft(
                SimpleNamespace(),
                self._ctx([]),
                CreateVaccinationCertificateDraftPayload(patient_id=patient_id),
                document_id=doc_id,
            )
            self.assertIsInstance(denied_mod, Err)
            self.assertIsInstance(denied_mod.error, AccessDenied)

            # Assistant with draft permission can draft & update, but cannot emit
            drafted = await create_vaccination_certificate_draft(
                SimpleNamespace(),
                assistant_ctx,
                CreateVaccinationCertificateDraftPayload(patient_id=patient_id),
                document_id=doc_id,
            )
            self.assertIsInstance(drafted, Ok)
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
                AsyncMock(return_value=__import__("src.core.utils.utils", fromlist=["Empty"]).Empty),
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
            self.assertEqual(grant_res.error.code, "VACCINATION_CERTIFICATE_HUB_FORBIDDEN")

            # Minimal public QR verification returns zero patient/dose data
            with patch(
                "src.api.clinical_documents.application.verification_cases.dao_documents.by_qr_token_hash",
                AsyncMock(return_value=stored["doc"]),
            ):
                qr_res = await verify_clinical_document_qr(SimpleNamespace(), token)
            self.assertIsInstance(qr_res, Ok)
            qr_dump = qr_res.value.model_dump(mode="json", by_alias=True)
            self.assertEqual(qr_dump["documentNumber"], "VAC-2026-000001")
            self.assertEqual(qr_dump["documentType"], "vaccination_certificate")
            self.assertNotIn("patientId", qr_dump)
            self.assertNotIn("vaccinationSnapshot", qr_dump)

    def test_prescription_draft_fingerprint_preserves_legacy_default_dose_basis_mode(self):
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
        dose_blocks = [b for b in layout.blocks if b.heading.startswith("Dosis válidas")]
        self.assertEqual(len(dose_blocks), 3)  # 8 + 8 + 2

    async def test_vac_adult_patient_omits_guardian_snapshot(self):
        from src.api.patients.application.contacts_cases import (
            active_responsible_guardian_summary,
        )

        # Deterministic selection prefers verified over unverified
        t0 = datetime(2025, 1, 1, 10, 0, tzinfo=UTC)
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        unverified_rel = SimpleNamespace(
            status="active",
            is_responsible_contact=True,
            representation_status="unverified",
            valid_from=t0,
            valid_until=None,
            relationship_kind="father",
            created_at=t0,
        )
        unverified_contact = SimpleNamespace(
            id=uuid7(),
            status="active",
            full_name="Padre No Verificado",
            document_type=None,
            document_number=None,
            phone_code=None,
            phone=None,
        )
        verified_rel = SimpleNamespace(
            status="active",
            is_responsible_contact=True,
            representation_status="verified",
            valid_from=t0,
            valid_until=None,
            relationship_kind="mother",
            created_at=now,
        )
        verified_contact = SimpleNamespace(
            id=uuid7(),
            status="active",
            full_name="Madre Verificada",
            document_type="national_id",
            document_number="V-12345678",
            phone_code=None,
            phone=None,
        )
        with patch(
            "src.api.patients.application.contacts_cases.dao_relationships.candidates",
            AsyncMock(
                return_value=[
                    (unverified_rel, unverified_contact),
                    (verified_rel, verified_contact),
                ]
            ),
        ):
            picked = await active_responsible_guardian_summary(
                SimpleNamespace(), uuid7(), uuid7(), now
            )
        self.assertIsNotNone(picked)
        self.assertEqual(picked["full_name"], "Madre Verificada")
