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


def build_informed_consent_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "informed_consent":
        raise ValueError(
            "La plantilla de consentimiento requiere document_type='informed_consent'"
        )
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    blocks: list[DocumentTextBlock] = []
    if document.procedure_name:
        teeth_line = (
            f"Piezas FDI: {', '.join(str(t) for t in document.teeth_fdi)}"
            if document.teeth_fdi
            else "Ámbito: General / sin piezas FDI específicas"
        )
        blocks.append(
            DocumentTextBlock(
                heading="Procedimiento invasivo propuesto",
                lines=(document.procedure_name, teeth_line),
            )
        )
    if document.specific_risks:
        blocks.append(
            DocumentTextBlock(
                heading="Riesgos específicos y complicaciones informadas",
                lines=(document.specific_risks,),
            )
        )
    if document.alternatives_discussed:
        blocks.append(
            DocumentTextBlock(
                heading="Alternativas terapéuticas explicadas",
                lines=(document.alternatives_discussed,),
            )
        )
    if document.general_instructions:
        blocks.append(
            DocumentTextBlock(
                heading="Indicaciones y aclaraciones",
                lines=(document.general_instructions,),
            )
        )
    blocks.append(
        DocumentTextBlock(
            heading="Declaración y firma manuscrita (uso privado)",
            lines=(
                "Declaro haber recibido explicación clara de beneficios, riesgos y alternativas.",
                "Firma del paciente / representante: _______________________________   Fecha: ____/____/______",
            ),
        )
    )
    # D40: Private informed consents never render a public verification QR.
    qr_payload = None
    no_qr_subtitle = (
        "(Borrador no emitido)"
        if document.status == "draft"
        else "(Documento privado — sin QR público)"
    )
    return RenderedDocumentLayout(
        title="CONSENTIMIENTO INFORMADO ODONTOLÓGICO",
        subtitle="Documento clínico privado — No apto para exposición pública",
        account_lines=account_header_lines(header),
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        copy_label="Original para expediente clínico privado",
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=tuple(blocks),
        signature_lines=professional_signature_lines(professional),
        qr_payload=qr_payload,
        qr_caption="Verificar autenticidad (QR)",
        signature_heading="Firma y sello manuscritos del profesional",
        no_qr_title="Sin código QR",
        no_qr_subtitle=no_qr_subtitle,
        template_version=document.template_version
        or CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        watermark_text=status_watermark(document),
    )


def render_informed_consent_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_informed_consent_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)
