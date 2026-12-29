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

_LEAVE_SCOPE_LABELS: dict[str, str] = {
    "work": "Laboral",
    "school": "Escolar / Académico",
    "physical_activity": "Actividad física",
    "other": "Otro",
}

_REFERRAL_PRIORITY_LABELS: dict[str, str] = {
    "routine": "Rutina",
    "priority": "Prioritaria",
    "urgent": "Urgente",
}


def _paragraph_lines(text: str) -> tuple[str, ...]:
    lines: list[str] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped:
            lines.append(stripped)
        elif lines and lines[-1] != "":
            lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return tuple(lines)


def build_medical_leave_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "medical_leave":
        raise ValueError("El documento no es un reposo médico")
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    detail = document.medical_leave
    if detail is None:
        raise ValueError("El documento de reposo requiere detalle de reposo médico")

    scope_label = _LEAVE_SCOPE_LABELS.get(detail.scope, detail.scope)
    lines: list[str] = [
        f"Ámbito: {scope_label}",
        (
            f"Período de reposo: del {detail.start_date.isoformat()} al "
            f"{detail.end_date.isoformat()} ({detail.rest_days} "
            f"{'día' if detail.rest_days == 1 else 'días'})"
        ),
    ]
    # Privacy invariant: include diagnosis ONLY when explicitly requested.
    if detail.include_diagnosis and detail.diagnosis_text:
        lines.append(f"Diagnóstico: {detail.diagnosis_text}")
    if detail.recommendations:
        lines.append(f"Recomendaciones: {detail.recommendations}")

    blocks = [
        DocumentTextBlock(
            heading="Indicaciones de reposo médico",
            lines=tuple(lines),
        )
    ]

    return RenderedDocumentLayout(
        title="REPOSO MÉDICO",
        subtitle="Reposo médico",
        copy_label="Original del paciente",
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        template_version=document.template_version
        or CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        watermark_text=status_watermark(document),
        account_lines=account_header_lines(header),
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=tuple(blocks),
        signature_heading="Firma y sello del médico",
        signature_lines=professional_signature_lines(professional),
        qr_payload=None if document.status == "draft" else verification_url,
        qr_caption="Verificar autenticidad",
        no_qr_title="Sin código QR",
        no_qr_subtitle="(Borrador no emitido)",
    )


def render_medical_leave_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_medical_leave_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)


def build_medical_certificate_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "medical_certificate":
        raise ValueError("El documento no es una constancia médica")
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    detail = document.medical_certificate
    if detail is None:
        raise ValueError(
            "El documento de constancia requiere detalle de constancia médica"
        )

    recipient_label = detail.recipient or "A quien corresponda"
    body_lines = _paragraph_lines(detail.certificate_body)
    lines: tuple[str, ...] = (
        f"Dirigido a: {recipient_label}",
        f"Motivo: {detail.purpose}",
        *body_lines,
    )
    blocks = [
        DocumentTextBlock(
            heading="Constancia clínica",
            lines=lines,
        )
    ]

    return RenderedDocumentLayout(
        title="CONSTANCIA MÉDICA",
        subtitle="Constancia médica",
        copy_label="Original del paciente",
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        template_version=document.template_version
        or CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        watermark_text=status_watermark(document),
        account_lines=account_header_lines(header),
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=tuple(blocks),
        signature_heading="Firma y sello del médico",
        signature_lines=professional_signature_lines(professional),
        qr_payload=None if document.status == "draft" else verification_url,
        qr_caption="Verificar autenticidad",
        no_qr_title="Sin código QR",
        no_qr_subtitle="(Borrador no emitido)",
    )


def render_medical_certificate_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_medical_certificate_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)


def build_specialist_referral_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "specialist_referral":
        raise ValueError("El documento no es una referencia a especialista")
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    detail = document.specialist_referral
    if detail is None:
        raise ValueError("El documento de referencia requiere detalle de interconsulta")

    priority_label = _REFERRAL_PRIORITY_LABELS.get(detail.priority, detail.priority)
    header_lines: list[str] = [
        f"Especialidad destino: {detail.target_specialty}",
    ]
    if detail.target_professional_name:
        header_lines.append(f"Profesional destino: {detail.target_professional_name}")
    header_lines.extend(
        (
            f"Prioridad: {priority_label}",
            f"Motivo de referencia: {detail.referral_reason}",
        )
    )
    blocks: list[DocumentTextBlock] = [
        DocumentTextBlock(
            heading="Datos de referencia",
            lines=tuple(header_lines),
        )
    ]
    if detail.clinical_summary:
        summary_lines = _paragraph_lines(detail.clinical_summary)
        blocks.append(
            DocumentTextBlock(
                heading="Resumen clínico relevante",
                lines=summary_lines,
            )
        )
    if detail.studies_summary:
        studies_lines = _paragraph_lines(detail.studies_summary)
        blocks.append(
            DocumentTextBlock(
                heading="Estudios realizados o sugeridos",
                lines=studies_lines,
            )
        )

    return RenderedDocumentLayout(
        title="REFERENCIA / INTERCONSULTA",
        subtitle="Referencia a especialista",
        copy_label="Original del paciente",
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        template_version=document.template_version
        or CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        watermark_text=status_watermark(document),
        account_lines=account_header_lines(header),
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=tuple(blocks),
        signature_heading="Firma y sello del médico",
        signature_lines=professional_signature_lines(professional),
        qr_payload=None if document.status == "draft" else verification_url,
        qr_caption="Verificar autenticidad",
        no_qr_title="Sin código QR",
        no_qr_subtitle="(Borrador no emitido)",
    )


def render_specialist_referral_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_specialist_referral_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)
