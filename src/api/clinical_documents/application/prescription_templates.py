from __future__ import annotations

from typing import Literal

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
from src.api.clinical_documents.domain.prescriptions import (
    PharmacyCopyItem,
    PrescriptionItemResponse,
)
from src.core.constants import CLINICAL_DOCUMENT_TEMPLATE_VERSION
from src.core.services.clinical_document_renderer import (
    DocumentTextBlock,
    RenderedDocumentLayout,
    render_clinical_document_pdf,
)


def _pharmacy_item_block(item: PrescriptionItemResponse) -> DocumentTextBlock:
    projected = PharmacyCopyItem(
        position=item.position,
        medication_name=item.medication_name,
        strength=item.strength,
        dosage_form=item.dosage_form,
        quantity=item.quantity,
    )
    details = [part for part in (projected.strength, projected.dosage_form) if part]
    title = f"{projected.position}. {projected.medication_name}"
    if details:
        title = f"{title} ({', '.join(details)})"
    lines: list[str] = []
    if projected.quantity:
        lines.append(f"Cantidad: {projected.quantity}")
    return DocumentTextBlock(heading=title, lines=tuple(lines))


def _patient_item_block(item: PrescriptionItemResponse) -> DocumentTextBlock:
    details = [part for part in (item.strength, item.dosage_form) if part]
    title = f"{item.position}. {item.medication_name}"
    if details:
        title = f"{title} ({', '.join(details)})"
    lines = [f"Posología: {item.dosage_instructions}"]
    optional_parts = [
        ("Vía", item.route),
        ("Frecuencia", item.frequency),
        ("Duración", item.duration),
        ("Cantidad", item.quantity),
    ]
    summary = " | ".join(f"{label}: {val}" for label, val in optional_parts if val)
    if summary:
        lines.append(summary)
    if item.weight_kg_basis is not None or item.mg_per_kg_basis is not None:
        mode_label = (
            "mg/kg/dosis" if item.dose_basis_mode == "per_dose" else "mg/kg/día"
        )
        basis_parts: list[str] = []
        if item.weight_kg_basis is not None:
            basis_parts.append(f"{item.weight_kg_basis:g} kg")
        if item.mg_per_kg_basis is not None:
            basis_parts.append(f"{item.mg_per_kg_basis:g} {mode_label}")
        lines.append(f"Base ponderal: {' · '.join(basis_parts)}")
    if item.schedule_kind == "conditional" and item.condition_text:
        lines.append(f"Condicional (solo si): {item.condition_text}")
    if item.bottles_count is not None:
        lines.append(f"Frascos estimados: {item.bottles_count}")
    if item.item_notes:
        lines.append(f"Notas: {item.item_notes}")
    return DocumentTextBlock(heading=title, lines=tuple(lines))


def build_pharmacy_copy_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "prescription":
        raise ValueError("La plantilla de récipe requiere document_type='prescription'")
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    blocks = tuple(_pharmacy_item_block(item) for item in document.prescription_items)
    qr_payload = None if document.status == "draft" else verification_url
    return RenderedDocumentLayout(
        title="RÉCIPE MÉDICO",
        subtitle="Récipe médico - Copia farmacia",
        account_lines=account_header_lines(header),
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        copy_label="Copia farmacia",
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=blocks,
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


def build_patient_copy_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "prescription":
        raise ValueError("La plantilla de récipe requiere document_type='prescription'")
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    fixed_items = [
        item
        for item in document.prescription_items
        if item.schedule_kind != "conditional"
    ]
    conditional_items = [
        item
        for item in document.prescription_items
        if item.schedule_kind == "conditional"
    ]
    blocks: list[DocumentTextBlock] = []
    if fixed_items and conditional_items:
        blocks.append(
            DocumentTextBlock(
                heading="Medicamentos fijos",
                lines=("Administrar en horario regular:",),
            )
        )
        blocks.extend(_patient_item_block(item) for item in fixed_items)
        blocks.append(
            DocumentTextBlock(
                heading="Medicamentos condicionales",
                lines=("Administrar únicamente bajo la condición indicada:",),
            )
        )
        blocks.extend(_patient_item_block(item) for item in conditional_items)
    else:
        blocks.extend(_patient_item_block(item) for item in document.prescription_items)

    if document.general_instructions:
        blocks.append(
            DocumentTextBlock(
                heading="Indicaciones generales",
                lines=(document.general_instructions,),
            )
        )
    if document.safety_netting_notes:
        blocks.append(
            DocumentTextBlock(
                heading="Signos de alarma (Safety Netting)",
                lines=(document.safety_netting_notes,),
            )
        )
    if document.anticipatory_guidance_notes:
        blocks.append(
            DocumentTextBlock(
                heading="Guías anticipatorias preventivas",
                lines=(document.anticipatory_guidance_notes,),
            )
        )
    qr_payload = None if document.status == "draft" else verification_url
    return RenderedDocumentLayout(
        title="RÉCIPE MÉDICO",
        subtitle="Récipe médico - Copia paciente",
        account_lines=account_header_lines(header),
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        copy_label="Copia paciente (indicaciones)",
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


def render_prescription_copy_pdf(
    document: ClinicalDocumentResponse,
    copy_kind: Literal["pharmacy", "patient"],
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    builder = (
        build_pharmacy_copy_layout
        if copy_kind == "pharmacy"
        else build_patient_copy_layout
    )
    layout = builder(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)


def build_parent_guidance_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "parent_guidance":
        raise ValueError("La plantilla requiere document_type='parent_guidance'")
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    blocks: list[DocumentTextBlock] = []
    if document.safety_netting_notes:
        blocks.append(
            DocumentTextBlock(
                heading="Signos de alarma (Safety Netting)",
                lines=(document.safety_netting_notes,),
            )
        )
    if document.anticipatory_guidance_notes:
        blocks.append(
            DocumentTextBlock(
                heading="Guías anticipatorias preventivas",
                lines=(document.anticipatory_guidance_notes,),
            )
        )
    if document.general_instructions:
        blocks.append(
            DocumentTextBlock(
                heading="Indicaciones adicionales",
                lines=(document.general_instructions,),
            )
        )
    qr_payload = None if document.status == "draft" else verification_url
    return RenderedDocumentLayout(
        title="GUÍA PEDIÁTRICA PARA PADRES",
        subtitle="Signos de alarma y guías anticipatorias",
        account_lines=account_header_lines(header),
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        copy_label="Copia familia / representante",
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


def render_parent_guidance_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_parent_guidance_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)
