import ast
import unittest
from datetime import date
from pathlib import Path
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import (
    ClinicalDocumentPermissions,
    ClinicalDocumentPermissionsPayload,
)
from src.api.clinical_documents.domain import (
    CreateDiagnosticOrderDraftPayload,
    CreatePrescriptionDraftPayload,
    DiagnosticOrderItemInput,
    EmitClinicalDocumentPayload,
    PharmacyCopyItem,
    PrescriptionItemInput,
    QrVerificationResponse,
    SupersedeClinicalDocumentPayload,
    UpdateDiagnosticOrderDraftPayload,
    UpdatePrescriptionDraftPayload,
    VoidClinicalDocumentPayload,
    can_edit_draft,
    can_emit,
    can_supersede,
    can_void,
    format_document_number,
)
from src.core.schema import BaseModel


class ClinicalDocumentsDomainTests(unittest.TestCase):
    def test_all_domain_schemas_inherit_base_model_and_have_no_sqlalchemy(self):
        domain_dir = (
            Path(__file__).resolve().parents[1] / "src/api/clinical_documents/domain"
        )
        for path in domain_dir.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith("sqlalchemy"))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("sqlalchemy"))

        for schema in (
            PrescriptionItemInput,
            PharmacyCopyItem,
            DiagnosticOrderItemInput,
            ClinicalDocumentPermissions,
            ClinicalDocumentPermissionsPayload,
            CreatePrescriptionDraftPayload,
            UpdatePrescriptionDraftPayload,
            CreateDiagnosticOrderDraftPayload,
            UpdateDiagnosticOrderDraftPayload,
            EmitClinicalDocumentPayload,
            SupersedeClinicalDocumentPayload,
            VoidClinicalDocumentPayload,
            QrVerificationResponse,
        ):
            self.assertTrue(issubclass(schema, BaseModel))

    def test_document_numbering_and_transitions(self):
        self.assertEqual(
            format_document_number("prescription", 2026, 1),
            "REC-2026-000001",
        )
        self.assertEqual(
            format_document_number("diagnostic_order", 2026, 42),
            "ORD-2026-000042",
        )
        for year, seq in ((1999, 1), (2026, 0), (2026, -5)):
            with self.assertRaises(ValueError):
                format_document_number("prescription", year, seq)

        self.assertTrue(can_edit_draft("draft"))
        self.assertTrue(can_emit("draft"))
        self.assertFalse(can_edit_draft("issued"))
        self.assertFalse(can_emit("issued"))
        self.assertTrue(can_supersede("issued"))
        self.assertTrue(can_void("issued"))
        self.assertFalse(can_supersede("voided"))
        self.assertFalse(can_void("superseded"))

    def test_prescription_payloads_and_pharmacy_copy_projection(self):
        patient_id = uuid7()
        payload = CreatePrescriptionDraftPayload.model_validate(
            {
                "patientId": str(patient_id),
                "items": [
                    {
                        "medicationName": " Amoxicilina ",
                        "strength": "500 mg",
                        "dosageForm": "Cápsula",
                        "dosageInstructions": "Tomar 1 cápsula cada 8 horas por 7 días",
                        "quantity": "21 cápsulas",
                    }
                ],
                "generalInstructions": "Completar tratamiento.",
            }
        )
        self.assertEqual(payload.items[0].medication_name, "Amoxicilina")
        self.assertEqual(payload.general_instructions, "Completar tratamiento.")

        pharmacy = PharmacyCopyItem.model_validate(
            {
                "position": 1,
                **payload.items[0].model_dump(
                    include={"medication_name", "strength", "dosage_form", "quantity"}
                ),
            }
        ).model_dump(by_alias=True)
        self.assertNotIn("dosageInstructions", pharmacy)
        self.assertEqual(pharmacy["medicationName"], "Amoxicilina")

        for bad in (
            {"patientId": str(patient_id), "items": []},
            {
                "patientId": str(patient_id),
                "items": [{"medicationName": " ", "dosageInstructions": "x"}],
            },
            {
                "patientId": str(patient_id),
                "items": [{"medicationName": "Ibuprofeno", "dosageInstructions": " "}],
            },
            {
                "patientId": str(patient_id),
                "items": [
                    {"medicationName": "Ibuprofeno", "dosageInstructions": "Cada 8h"}
                ],
                "extraField": True,
            },
        ):
            with self.assertRaises(ValidationError):
                CreatePrescriptionDraftPayload.model_validate(bad)

        with self.assertRaises(ValidationError):
            UpdatePrescriptionDraftPayload.model_validate({})
        with self.assertRaises(ValidationError):
            UpdatePrescriptionDraftPayload.model_validate({"items": None})

    def test_diagnostic_order_payloads_and_permissions_defaults(self):
        patient_id = uuid7()
        order = CreateDiagnosticOrderDraftPayload.model_validate(
            {
                "patientId": str(patient_id),
                "clinicalReason": "Control metabólico anual",
                "items": [{"examName": "Perfil lipídico", "itemNotes": "En ayunas"}],
            }
        )
        self.assertEqual(order.clinical_reason, "Control metabólico anual")
        self.assertEqual(order.items[0].exam_name, "Perfil lipídico")

        for bad in (
            {
                "patientId": str(patient_id),
                "clinicalReason": " ",
                "items": [{"examName": "Hematología"}],
            },
            {"patientId": str(patient_id), "clinicalReason": "Control", "items": []},
        ):
            with self.assertRaises(ValidationError):
                CreateDiagnosticOrderDraftPayload.model_validate(bad)

        with self.assertRaises(ValidationError):
            UpdateDiagnosticOrderDraftPayload.model_validate({})

        defaults = ClinicalDocumentPermissions()
        self.assertEqual(defaults.clinical_documents_read, "none")
        self.assertEqual(defaults.clinical_documents_draft, "none")

    def test_qr_verification_projection_excludes_patient_and_clinical_content(self):
        qr = QrVerificationResponse(
            document_number="REC-2026-000001",
            document_type="prescription",
            status="issued",
            issued_date=date(2026, 12, 6),
            account_display_name="Consultorio Central",
            professional_public_name="Dra. Elena Rojas",
        ).model_dump(mode="json", by_alias=True)
        self.assertEqual(
            set(qr.keys()),
            {
                "documentNumber",
                "documentType",
                "status",
                "issuedDate",
                "accountDisplayName",
                "professionalPublicName",
            },
        )
