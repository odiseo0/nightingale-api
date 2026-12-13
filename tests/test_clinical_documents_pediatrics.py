from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
import unittest
from uuid import uuid7

from pydantic import ValidationError

from src.api.clinical_documents.application.prescription_templates import (
    build_parent_guidance_layout,
    build_patient_copy_layout,
    build_pharmacy_copy_layout,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
    format_document_number,
)
from src.api.clinical_documents.domain.prescriptions import (
    PharmacyCopyItem,
    PrescriptionItemInput,
    PrescriptionItemResponse,
)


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
        self.assertFalse(hasattr(PharmacyCopyItem.model_fields, "condition_text"))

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
