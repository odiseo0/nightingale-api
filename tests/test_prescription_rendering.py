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


def _sample_prescription(
    *,
    status: str = "issued",
    item_count: int = 1,
    missing_optional_patient: bool = False,
    void_reason: str | None = None,
) -> tuple[
    ClinicalDocumentResponse,
    AccountHeaderSnapshot,
    ProfessionalSnapshot,
    PatientSnapshot,
]:
    now = datetime(2026, 12, 6, 14, 0, tzinfo=UTC)
    account_id = uuid7()
    patient_id = uuid7()
    professional_id = uuid7()
    user_id = uuid7()

    header = AccountHeaderSnapshot(
        account_id=account_id,
        display_name="Consultorio Dra. Prueba",
        location_name="Sede Principal",
        location_address="Av. Principal 100",
        location_city="Caracas",
        location_state="Distrito Capital",
        location_country="VE",
    )
    professional = ProfessionalSnapshot(
        professional_id=professional_id,
        user_id=user_id,
        public_name="Dra. María Prueba",
    )
    patient = PatientSnapshot(
        patient_id=patient_id,
        full_name="Paciente Prueba",
        birth_date=None if missing_optional_patient else date(1990, 5, 10),
        sex_at_birth=None if missing_optional_patient else "F",
        document_label=None if missing_optional_patient else "CI 12345678",
    )
    items = [
        PrescriptionItemResponse(
            id=uuid7(),
            position=i,
            medication_name=f"Medicamento Prueba {i}",
            strength="500 mg",
            dosage_form="Tableta",
            dosage_instructions=f"Tomar 1 tableta cada 8 horas por 7 días (ítem {i})",
            route="Oral",
            frequency="Cada 8 horas",
            duration="7 días",
            quantity="21 tabletas",
            item_notes=f"Nota clínica privada del ítem {i}",
        )
        for i in range(1, item_count + 1)
    ]

    is_draft = status == "draft"
    doc = ClinicalDocumentResponse(
        id=uuid7(),
        account_id=account_id,
        patient_id=patient_id,
        document_type="prescription",
        status=status,
        professional_id=None if is_draft else professional_id,
        draft_author_user_id=user_id,
        issued_by_user_id=None if is_draft else user_id,
        document_number=None if is_draft else "REC-2026-000042",
        issued_at=None if is_draft else now,
        issued_date=None if is_draft else date(2026, 12, 6),
        issued_time_zone=None if is_draft else "America/Caracas",
        general_instructions="Hidratación abundante durante el tratamiento",
        header_snapshot=None if is_draft else header,
        professional_snapshot=None if is_draft else professional,
        patient_snapshot=None if is_draft else patient,
        template_version="v1",
        voided_at=now if status == "voided" else None,
        void_reason=void_reason,
        prescription_items=items,
        created_at=now,
        updated_at=now,
        version=1 if is_draft else 2,
    )
    return doc, header, professional, patient


class PrescriptionRenderingTests(unittest.TestCase):
    def test_pharmacy_copy_excludes_patient_posology_and_patient_copy_includes_it(
        self,
    ) -> None:
        doc, _, _, _ = _sample_prescription()
        qr_url = "https://verify.nightingale.test/v/tok123"

        pharmacy_pdf = render_prescription_copy_pdf(
            doc, "pharmacy", verification_url=qr_url
        )
        pharmacy_text = "\n".join(_decode_pdf(pharmacy_pdf))
        self.assertIn("Copia farmacia", pharmacy_text)
        self.assertIn("REC-2026-000042", pharmacy_text)
        self.assertIn("1. Medicamento Prueba 1 (500 mg, Tableta)", pharmacy_text)
        self.assertIn("Cantidad: 21 tabletas", pharmacy_text)
        self.assertNotIn("Tomar 1 tableta cada 8 horas", pharmacy_text)
        self.assertNotIn("Nota clínica privada", pharmacy_text)
        self.assertNotIn("Hidratación abundante", pharmacy_text)

        patient_pdf = render_prescription_copy_pdf(
            doc, "patient", verification_url=qr_url
        )
        patient_text = "\n".join(_decode_pdf(patient_pdf))
        self.assertIn("Copia paciente (indicaciones)", patient_text)
        self.assertIn("Tomar 1 tableta cada 8 horas por 7 días (ítem 1)", patient_text)
        self.assertIn(
            "Vía: Oral | Frecuencia: Cada 8 horas | Duración: 7 días | Cantidad: 21 tabletas",
            patient_text,
        )
        self.assertIn("Nota clínica privada del ítem 1", patient_text)
        self.assertIn("Hidratación abundante durante el tratamiento", patient_text)

    def test_multipage_prescription_and_missing_optional_patient_fields(self) -> None:
        doc, _, _, _ = _sample_prescription(
            item_count=20, missing_optional_patient=True
        )
        pdf = render_prescription_copy_pdf(
            doc, "patient", verification_url="https://verify.nightingale.test/v/multi"
        )
        pages = _decode_pdf(pdf)
        self.assertGreaterEqual(len(pages), 2)
        joined = "\n".join(pages)
        self.assertIn("Documento: No registrado", joined)
        self.assertIn("Nacimiento: No registrado | Sexo: No registrado", joined)
        for i in range(1, 21):
            self.assertIn(f"Medicamento Prueba {i}", joined)
            self.assertIn(f"(ítem {i})", joined)

    def test_draft_preview_and_status_banners(self) -> None:
        draft_doc, header, prof, patient = _sample_prescription(status="draft")
        draft_pdf = render_prescription_copy_pdf(
            draft_doc,
            "patient",
            verification_url="https://should-not-appear.test/x",
            preview_header=header,
            preview_professional=prof,
            preview_patient=patient,
        )
        draft_text = "\n".join(_decode_pdf(draft_pdf))
        self.assertIn("BORRADOR", draft_text)
        self.assertIn("Sin código QR", draft_text)

        voided_doc, _, _, _ = _sample_prescription(
            status="voided", void_reason="Error de dosificación"
        )
        voided_text = "\n".join(
            _decode_pdf(
                render_prescription_copy_pdf(
                    voided_doc, "pharmacy", verification_url="https://v.test/void"
                )
            )
        )
        self.assertIn("ANULADO (Error de dosificación)", voided_text)

        sup_doc, _, _, _ = _sample_prescription(status="superseded")
        sup_text = "\n".join(
            _decode_pdf(
                render_prescription_copy_pdf(
                    sup_doc, "pharmacy", verification_url="https://v.test/sup"
                )
            )
        )
        self.assertIn("SUSTITUIDO", sup_text)
