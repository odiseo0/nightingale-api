import re
import unittest
from datetime import UTC, date, datetime
from uuid import uuid7

from src.api.clinical_documents.application.prescription_templates import (
    render_prescription_copy_pdf,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
)
from src.api.clinical_documents.domain.prescriptions import PrescriptionItemResponse
from src.core import Ok
from src.core.constants import MAX_DOCUMENT_PDF_BYTES
from src.core.services import private_evidence
from src.core.services.clinical_document_renderer import encode_qr_matrix


def _decode_pdf(pdf: bytes) -> list[str]:
    pages: list[str] = []
    for match in re.finditer(rb"stream\n(.*?)\nendstream", pdf, flags=re.DOTALL):
        stream = match.group(1).decode("ascii")
        lines: list[str] = []
        for tj in re.finditer(r"\(([^()]*(?:\\.[^()]*)*)\)\s*Tj", stream):
            raw = tj.group(1)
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
            lines.append(out.decode("cp1252"))
        pages.append("\n".join(lines))
    return pages


class DocumentArtifactsVisualTests(unittest.TestCase):
    def test_max_50_items_overlong_token_and_deterministic_capture(self) -> None:
        now = datetime(2026, 12, 6, 16, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()
        professional_id = uuid7()
        user_id = uuid7()
        unbroken_token = "X" * 120

        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=account_id,
            patient_id=patient_id,
            document_type="prescription",
            status="issued",
            professional_id=professional_id,
            draft_author_user_id=user_id,
            issued_by_user_id=user_id,
            document_number="REC-2026-000999",
            issued_at=now,
            issued_date=date(2026, 12, 6),
            issued_time_zone="America/Caracas",
            general_instructions=f"Código de referencia continuo: {unbroken_token}",
            header_snapshot=AccountHeaderSnapshot(
                account_id=account_id,
                display_name="Clínica de Prueba",
                location_name="Sede Norte",
                location_address="Calle 10",
                location_city="Caracas",
                location_state="Distrito Capital",
                location_country="VE",
            ),
            professional_snapshot=ProfessionalSnapshot(
                professional_id=professional_id,
                user_id=user_id,
                public_name="Dr. Prueba Máxima",
            ),
            patient_snapshot=PatientSnapshot(
                patient_id=patient_id,
                full_name="Paciente Máximo",
            ),
            template_version="v1",
            prescription_items=[
                PrescriptionItemResponse(
                    id=uuid7(),
                    position=i,
                    medication_name=f"Fármaco {i:02d}",
                    dosage_instructions=f"Tomar 1 dosis cada 12 horas (elemento {i:02d})",
                )
                for i in range(1, 51)
            ],
            created_at=now,
            updated_at=now,
            version=2,
        )

        url = f"https://verify.nightingale.test/v1/public/clinical-documents/verify/{unbroken_token}"
        matrix = encode_qr_matrix(url)
        self.assertGreaterEqual(len(matrix), 41)

        pdf_1 = render_prescription_copy_pdf(doc, "patient", verification_url=url)
        pdf_2 = render_prescription_copy_pdf(doc, "patient", verification_url=url)
        self.assertEqual(pdf_1, pdf_2)

        validated = private_evidence.validate_capture(pdf_1, MAX_DOCUMENT_PDF_BYTES)
        assert isinstance(validated, Ok)
        self.assertEqual(validated.value[0], "application/pdf")

        pages = _decode_pdf(pdf_1)
        self.assertGreaterEqual(len(pages), 4)
        full_text = "\n".join(pages)
        self.assertIn("Fármaco 01", full_text)
        self.assertIn("Fármaco 50", full_text)
        self.assertIn("X" * 60, full_text)
