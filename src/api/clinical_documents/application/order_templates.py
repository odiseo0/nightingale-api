from __future__ import annotations

from src.api.clinical_documents.application.template_common import (
    account_header_lines,
    document_metadata_lines,
    document_number_label,
    issued_date_label,
    professional_signature_lines,
    resolve_snapshots,
    status_watermark,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
)
from src.core.constants import CLINICAL_DOCUMENT_TEMPLATE_VERSION
from src.core.services.clinical_document_renderer import (
    DocumentTextBlock,
    RenderedDocumentLayout,
    render_clinical_document_pdf,
)


def build_diagnostic_order_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "diagnostic_order":
        raise ValueError(
            "La plantilla de orden requiere document_type='diagnostic_order'"
        )
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    blocks: list[DocumentTextBlock] = []
    if document.clinical_reason:
        blocks.append(
            DocumentTextBlock(
                heading="Motivo clínico / Diagnóstico",
                lines=(document.clinical_reason,),
            )
        )
    for item in document.diagnostic_order_items:
        lines = (f"Notas: {item.item_notes}",) if item.item_notes else ()
        blocks.append(
            DocumentTextBlock(
                heading=f"{item.position}. {item.exam_name}",
                lines=lines,
            )
        )
    if document.general_instructions:
        blocks.append(
            DocumentTextBlock(
                heading="Indicaciones generales",
                lines=(document.general_instructions,),
            )
        )
    qr_payload = None if document.status == "draft" else verification_url
    return RenderedDocumentLayout(
        title="ORDEN DE DIAGNÓSTICO",
        subtitle="Orden de diagnóstico",
        account_lines=account_header_lines(header),
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        copy_label="Original para estudio / laboratorio",
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=tuple(blocks),
        signature_lines=professional_signature_lines(professional),
        qr_payload=qr_payload,
        qr_caption="Verificar autenticidad (QR)",
        signature_heading="Firma y sello manuscritos del profesional",
        no_qr_title="Sin código QR",
        no_qr_subtitle="(Borrador no emitido)",
        template_version=document.template_version
        or CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        watermark_text=status_watermark(document),
    )


def render_diagnostic_order_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_diagnostic_order_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)
