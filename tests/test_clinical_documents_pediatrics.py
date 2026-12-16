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
