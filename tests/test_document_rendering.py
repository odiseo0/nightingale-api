import re
import unittest

from src.core.services.clinical_document_renderer import (
    DocumentTextBlock,
    RenderedDocumentLayout,
    encode_qr_matrix,
    render_clinical_document_pdf,
)


def _extract_pdf_streams(pdf: bytes) -> list[str]:
    return [
        match.group(1).decode("ascii")
        for match in re.finditer(rb"stream\n(.*?)\nendstream", pdf, flags=re.DOTALL)
    ]


def _decode_pdf_text(stream: str) -> str:
    tokens: list[str] = []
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


class DocumentRenderingTests(unittest.TestCase):
    def _sample_layout(
        self,
        *,
        blocks: tuple[DocumentTextBlock, ...],
        qr_payload: str | None = "https://verify.example.test/v/abc123",
        watermark_text: str | None = None,
    ) -> RenderedDocumentLayout:
        return RenderedDocumentLayout(
            title="DOCUMENTO CLÍNICO DE PRUEBA",
            subtitle="Documento de prueba",
            account_lines=(
                "Consultorio Dra. María Pérez",
                "Sede Centro - Av. Bolívar 123",
                "Caracas, Distrito Capital, VE",
            ),
            document_number="REC-2026-000001",
            issued_date_label="2026-12-06",
            copy_label="Copia verificable",
            metadata_lines=(
                "Profesional: Dra. María Pérez",
                "Paciente: José Ñoño | Documento: CI 12345678",
                "Nacimiento: 1990-05-10 | Sexo: M",
            ),
            blocks=blocks,
            signature_lines=(
                "Dra. María Pérez",
                "Espacio reservado para firma y sello manuscritos",
            ),
            qr_payload=qr_payload,
            qr_caption="Verificar autenticidad (QR)",
            signature_heading="Firma y sello manuscritos del profesional",
            no_qr_title="Sin código QR",
            no_qr_subtitle="(Borrador no emitido)",
            watermark_text=watermark_text,
        )

    def test_qr_encoder_versions_and_determinism(self) -> None:
        short_matrix = encode_qr_matrix("https://v.test/1")
        self.assertEqual(len(short_matrix), 21)  # Version 1: 21x21
        self.assertTrue(all(len(row) == 21 for row in short_matrix))
        self.assertEqual(short_matrix, encode_qr_matrix("https://v.test/1"))

        long_matrix = encode_qr_matrix(
            "https://verify.nightingale.example/public/" + ("a" * 80)
        )
        self.assertGreaterEqual(len(long_matrix), 33)  # Version 4+
        self.assertEqual(len(long_matrix), len(long_matrix[0]))

        with self.assertRaises(ValueError):
            encode_qr_matrix("")

    def test_pdf_structure_determinism_spanish_text_and_qr_toggle(self) -> None:
        layout = self._sample_layout(
            blocks=(
                DocumentTextBlock(
                    heading="Sección Única", lines=("Árbol ñandú óxido",)
                ),
            ),
        )
        pdf_a = render_clinical_document_pdf(layout)
        pdf_b = render_clinical_document_pdf(layout)

        self.assertEqual(pdf_a, pdf_b)
        self.assertTrue(pdf_a.startswith(b"%PDF-1.4\n"))
        self.assertTrue(pdf_a.endswith(b"%%EOF\n"))
        self.assertIn(b"/MediaBox [0 0 612 792]", pdf_a)
        self.assertIn(b"/Encoding /WinAnsiEncoding", pdf_a)
        self.assertIn(b"/Count 1 >>", pdf_a)

        streams = _extract_pdf_streams(pdf_a)
        self.assertEqual(len(streams), 1)
        decoded = _decode_pdf_text(streams[0])
        self.assertIn("Árbol ñandú óxido", decoded)
        self.assertIn("Firma y sello manuscritos del profesional", decoded)
        self.assertIn("Verificar autenticidad (QR)", decoded)
        self.assertIn(" re f", streams[0])

        # Draft without QR payload omits QR caption and renders draft box
        draft_pdf = render_clinical_document_pdf(
            self._sample_layout(
                blocks=(DocumentTextBlock(heading="Borrador", lines=("Contenido",)),),
                qr_payload=None,
                watermark_text="BORRADOR - VISTA PREVIA SIN VALIDEZ",
            )
        )
        draft_text = _decode_pdf_text(_extract_pdf_streams(draft_pdf)[0])
        self.assertIn("Sin código QR", draft_text)
        self.assertIn("BORRADOR - VISTA PREVIA SIN VALIDEZ", draft_text)

    def test_multipage_pagination_preserves_all_lines_without_truncation(self) -> None:
        blocks = tuple(
            DocumentTextBlock(
                heading=f"Bloque {i}",
                lines=(
                    f"Línea detallada número {i:03d} con información completa y verificable.",
                ),
            )
            for i in range(1, 55)
        )
        pdf = render_clinical_document_pdf(self._sample_layout(blocks=blocks))
        streams = _extract_pdf_streams(pdf)
        self.assertGreaterEqual(len(streams), 2)
        self.assertIn(f"/Count {len(streams)} >>".encode("ascii"), pdf)

        full_text = "\n".join(_decode_pdf_text(s) for s in streams)
        for i in range(1, 55):
            self.assertIn(f"Línea detallada número {i:03d}", full_text)
        for page_num in range(1, len(streams) + 1):
            page_text = _decode_pdf_text(streams[page_num - 1])
            self.assertIn(f"Página {page_num} de {len(streams)}", page_text)
            self.assertIn("Firma y sello manuscritos del profesional", page_text)
            self.assertIn("REC-2026-000001", page_text)

    def test_atomic_block_pagination_never_splits_heading_from_posology(self) -> None:
        blocks = tuple(
            DocumentTextBlock(
                heading=f"Medicamento {i:02d}",
                lines=(f"Posología {i:02d}: Tomar 1 cada 8 horas",),
            )
            for i in range(1, 22)
        )
        pdf = render_clinical_document_pdf(self._sample_layout(blocks=blocks))
        streams = _extract_pdf_streams(pdf)
        self.assertGreaterEqual(len(streams), 2)
        for page_stream in streams:
            page_text = _decode_pdf_text(page_stream)
            for i in range(1, 22):
                if f"Medicamento {i:02d}" in page_text:
                    self.assertIn(f"Posología {i:02d}:", page_text)
