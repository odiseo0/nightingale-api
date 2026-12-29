import re
import unittest
from datetime import UTC, date, datetime
from uuid import uuid7

from src.api.clinical_documents.application.order_templates import (
    render_diagnostic_order_pdf,
)
from src.api.clinical_documents.domain.diagnostic_orders import (
    DiagnosticOrderItemResponse,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
)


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


def _sample_order(
    *,
    status: str = "issued",
    exam_count: int = 2,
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
        sex_at_birth=None if missing_optional_patient else "M",
        document_label=None if missing_optional_patient else "CI 12345678",
    )
    items = [
        DiagnosticOrderItemResponse(
            id=uuid7(),
            position=i,
            exam_name=f"Examen Diagnóstico {i}",
            item_notes=f"Observación clínica {i}" if i % 2 == 1 else None,
        )
        for i in range(1, exam_count + 1)
    ]

    is_draft = status == "draft"
    doc = ClinicalDocumentResponse(
        id=uuid7(),
        account_id=account_id,
        patient_id=patient_id,
        document_type="diagnostic_order",
        status=status,
        professional_id=None if is_draft else professional_id,
        draft_author_user_id=user_id,
        issued_by_user_id=None if is_draft else user_id,
        document_number=None if is_draft else "ORD-2026-000009",
        issued_at=None if is_draft else now,
        issued_date=None if is_draft else date(2026, 12, 6),
        issued_time_zone=None if is_draft else "America/Caracas",
        clinical_reason="Descartar síndrome metabólico y control lipídico",
        general_instructions="Presentar orden original en laboratorio",
        header_snapshot=None if is_draft else header,
        professional_snapshot=None if is_draft else professional,
        patient_snapshot=None if is_draft else patient,
        template_version="v1",
        voided_at=now if status == "voided" else None,
        void_reason=void_reason,
        diagnostic_order_items=items,
        created_at=now,
        updated_at=now,
        version=1 if is_draft else 2,
    )
    return doc, header, professional, patient


class DiagnosticOrderRenderingTests(unittest.TestCase):
    def test_order_renders_reason_exams_notes_and_no_invented_fasting(self) -> None:
        doc, _, _, _ = _sample_order(exam_count=3)
        pdf = render_diagnostic_order_pdf(
            doc, verification_url="https://verify.nightingale.test/v/ord9"
        )
        self.assertTrue(pdf.startswith(b"%PDF-1.4\n"))
        text = "\n".join(_decode_pdf(pdf))
        self.assertIn("ORDEN DE DIAGNÓSTICO", text)
        self.assertIn("ORD-2026-000009", text)
        self.assertIn("Descartar síndrome metabólico y control lipídico", text)
        self.assertIn("1. Examen Diagnóstico 1", text)
        self.assertIn("Notas: Observación clínica 1", text)
        self.assertIn("2. Examen Diagnóstico 2", text)
        self.assertIn("Presentar orden original en laboratorio", text)
        self.assertNotIn("ayuno", text.lower())

    def test_multipage_order_and_missing_optional_fields(self) -> None:
        doc, _, _, _ = _sample_order(exam_count=26, missing_optional_patient=True)
        pdf = render_diagnostic_order_pdf(
            doc, verification_url="https://verify.nightingale.test/v/ord26"
        )
        pages = _decode_pdf(pdf)
        self.assertGreaterEqual(len(pages), 2)
        joined = "\n".join(pages)
        self.assertIn("Documento: No registrado", joined)
        for i in range(1, 27):
            self.assertIn(f"{i}. Examen Diagnóstico {i}", joined)

    def test_draft_preview_and_status_banners(self) -> None:
        draft_doc, header, prof, patient = _sample_order(status="draft")
        draft_text = "\n".join(
            _decode_pdf(
                render_diagnostic_order_pdf(
                    draft_doc,
                    verification_url="https://should-not-appear.test/ord",
                    preview_header=header,
                    preview_professional=prof,
                    preview_patient=patient,
                )
            )
        )
        self.assertIn("BORRADOR", draft_text)
        self.assertIn("Sin código QR", draft_text)

        voided_doc, _, _, _ = _sample_order(
            status="voided", void_reason="Orden duplicada"
        )
        voided_text = "\n".join(
            _decode_pdf(
                render_diagnostic_order_pdf(
                    voided_doc, verification_url="https://v.test/void"
                )
            )
        )
        self.assertIn("ANULADO (Orden duplicada)", voided_text)

        sup_doc, _, _, _ = _sample_order(status="superseded")
        sup_text = "\n".join(
            _decode_pdf(
                render_diagnostic_order_pdf(
                    sup_doc, verification_url="https://v.test/sup"
                )
            )
        )
        self.assertIn("SUSTITUIDO", sup_text)
