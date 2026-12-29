import re
import unittest
from datetime import UTC, date, datetime
from uuid import uuid7

from src.api.accounts.domain.accounts import ProfessionalResponse
from src.api.clinical_documents.application.prescription_templates import (
    render_prescription_copy_pdf,
)
from src.api.clinical_documents.application.snapshot_cases import (
    build_professional_snapshot,
)
from src.api.clinical_documents.application.template_common import (
    document_metadata_lines,
    professional_credentials_line,
    professional_signature_lines,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    PrescriptionItemResponse,
    ProfessionalSnapshot,
)


def _decode_pdf_text(pdf: bytes) -> str:
    tokens: list[str] = []
    for stream_match in re.finditer(rb"stream\n(.*?)\nendstream", pdf, flags=re.DOTALL):
        stream = stream_match.group(1).decode("ascii")
        for match in re.finditer(r"\(([^()]*(?:\\.[^()]*)*)\)\s*Tj", stream):
            raw = match.group(1)
            out = bytearray()
            i = 0
            while i < len(raw):
                ch = raw[i]
                if ch == "\\" and i + 1 < len(raw):
                    nxt = raw[i + 1]
                    if nxt in ("\\", "(", ")"):
                        out.append(ord(nxt))
                        i += 2
                        continue
                    if i + 3 < len(raw) and all(
                        c in "01234567" for c in raw[i + 1 : i + 4]
                    ):
                        out.append(int(raw[i + 1 : i + 4], 8))
                        i += 4
                        continue
                out.append(ord(ch))
                i += 1
            tokens.append(out.decode("cp1252"))
    return "\n".join(tokens)


def _sample_prescription_doc(
    professional: ProfessionalSnapshot,
) -> ClinicalDocumentResponse:
    now = datetime(2026, 12, 27, 16, 0, tzinfo=UTC)
    return ClinicalDocumentResponse(
        id=uuid7(),
        account_id=uuid7(),
        patient_id=uuid7(),
        encounter_id=None,
        author_professional_id=professional.professional_id,
        draft_author_user_id=professional.user_id,
        document_type="prescription",
        status="issued",
        document_number="REC-2026-000001",
        issued_at=now,
        issued_date=date(2026, 12, 27),
        template_version="v1",
        header_snapshot=AccountHeaderSnapshot(
            account_id=uuid7(),
            display_name="Consultorio Médico Central",
            location_name="Sede Principal",
            location_address="Av. Principal 10",
            location_city="Caracas",
            location_state="Distrito Capital",
            location_country="VE",
        ),
        professional_snapshot=professional,
        patient_snapshot=PatientSnapshot(
            patient_id=uuid7(),
            full_name="María Gómez",
            birth_date=date(1990, 5, 10),
            sex_at_birth="female",
            document_label="V-12345678",
        ),
        prescription_items=[
            PrescriptionItemResponse(
                id=uuid7(),
                position=1,
                medication_name="Ibuprofeno 400 mg",
                presentation="Tabletas",
                dosage_instructions="1 tableta cada 8 horas por 5 días vía oral",
            )
        ],
        created_at=now,
        updated_at=now,
        version=2,
    )


class ClinicalDocumentsPdfCredentialsTests(unittest.TestCase):
    def test_build_professional_snapshot_and_omit_empty_labels(self):
        now = datetime(2026, 12, 27, 16, 0, tzinfo=UTC)
        prof = ProfessionalResponse(
            id=uuid7(),
            user_id=uuid7(),
            public_name="Dr. Luis Méndez",
            license_mpps="MPPS-7788",
            medical_board_number=None,
            specialty_title="Médico Cirujano",
            professional_subtitle=None,
            status="active",
            created_at=now,
            updated_at=now,
            version=2,
        )
        snap = build_professional_snapshot(prof)
        self.assertEqual(snap.license_mpps, "MPPS-7788")
        self.assertIsNone(snap.medical_board_number)
        self.assertEqual(snap.specialty_title, "Médico Cirujano")

        creds = professional_credentials_line(snap)
        self.assertEqual(creds, "Médico Cirujano | MPPS: MPPS-7788")
        self.assertNotIn("Colegio Médico", creds or "")

        legacy_snap = ProfessionalSnapshot.model_validate(
            {
                "professionalId": str(uuid7()),
                "userId": str(uuid7()),
                "publicName": "Dra. Sofía Vera",
            }
        )
        self.assertIsNone(professional_credentials_line(legacy_snap))
        patient = PatientSnapshot(
            patient_id=uuid7(),
            full_name="Juan Pérez",
            birth_date=date(1988, 1, 2),
            sex_at_birth="male",
            document_label="V-999999",
        )
        self.assertEqual(len(document_metadata_lines(legacy_snap, patient)), 3)
        self.assertEqual(len(professional_signature_lines(legacy_snap)), 2)

    def test_prescription_pdf_renders_credentials_and_preserves_legacy_snapshots(self):
        prof_with_creds = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=uuid7(),
            public_name="Dr. Luis Méndez",
            license_mpps="MPPS-7788",
            medical_board_number="CM-3344",
            specialty_title="Médico Cirujano",
            professional_subtitle="Medicina General",
        )
        pdf_with = render_prescription_copy_pdf(
            _sample_prescription_doc(prof_with_creds),
            copy_kind="patient",
            verification_url="https://verify.example.test/v/123",
        )
        text_with = _decode_pdf_text(pdf_with)
        self.assertIn("MPPS: MPPS-7788", text_with)
        self.assertIn("Colegio Médico: CM-3344", text_with)
        self.assertIn("Médico Cirujano", text_with)

        legacy_prof = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=uuid7(),
            public_name="Dra. Sofía Vera",
        )
        pdf_legacy = render_prescription_copy_pdf(
            _sample_prescription_doc(legacy_prof),
            copy_kind="patient",
            verification_url="https://verify.example.test/v/123",
        )
        text_legacy = _decode_pdf_text(pdf_legacy)
        self.assertIn("Dra. Sofía Vera", text_legacy)
        self.assertNotIn("MPPS:", text_legacy)
        self.assertNotIn("Colegio Médico:", text_legacy)

    def test_long_credentials_wrap_cleanly_in_signature_box(self):
        now = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
        prof = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=uuid7(),
            public_name="Dr. Alejandro Montesinos",
            license_mpps="MPPS-123456",
            medical_board_number="CM-987654",
            specialty_title="Médico Cirujano",
            professional_subtitle="Medicina General e Interna Integral",
        )
        header = AccountHeaderSnapshot(
            account_id=uuid7(),
            display_name="Centro Médico",
            location_name="Sede",
            location_address="Av. 1",
            location_city="Caracas",
            location_state="Distrito Capital",
            location_country="VE",
        )
        patient = PatientSnapshot(
            patient_id=uuid7(),
            full_name="María Pérez",
            birth_date=date(1992, 5, 10),
            sex_at_birth="female",
            document_label="V-20111222",
        )
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=header.account_id,
            patient_id=patient.patient_id,
            document_type="prescription",
            status="issued",
            draft_author_user_id=prof.user_id,
            document_number="REC-2026-000002",
            issued_at=now,
            issued_date=date(2026, 12, 27),
            header_snapshot=header,
            professional_snapshot=prof,
            patient_snapshot=patient,
            prescription_items=[
                PrescriptionItemResponse(
                    id=uuid7(),
                    position=1,
                    medication_name="Acetaminofén",
                    dosage_instructions="500 mg cada 8h",
                )
            ],
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=2,
        )
        pdf = render_prescription_copy_pdf(
            doc,
            copy_kind="patient",
            verification_url="https://verify.example.test/v/rec2",
        )
        text = _decode_pdf_text(pdf)
        self.assertIn("General e Interna Integral", text)
        self.assertIn("CM-987654", text)


if __name__ == "__main__":
    unittest.main()
