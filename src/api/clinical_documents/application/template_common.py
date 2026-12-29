from __future__ import annotations

from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
)
from src.core.constants import CLINICAL_DOCUMENT_NOT_REGISTERED


def resolve_snapshots(
    document: ClinicalDocumentResponse,
    *,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> tuple[AccountHeaderSnapshot, ProfessionalSnapshot, PatientSnapshot]:
    header = document.header_snapshot or preview_header
    professional = document.professional_snapshot or preview_professional
    patient = document.patient_snapshot or preview_patient
    if header is None or professional is None or patient is None:
        raise ValueError(
            "El documento requiere instantáneas emitidas o contexto de vista previa"
        )
    return header, professional, patient


def document_number_label(document: ClinicalDocumentResponse) -> str:
    return document.document_number or "BORRADOR"


def issued_date_label(document: ClinicalDocumentResponse) -> str:
    if document.status == "draft" or document.issued_date is None:
        return "Pendiente de emisión"
    return document.issued_date.isoformat()


def status_watermark(document: ClinicalDocumentResponse) -> str | None:
    if document.status == "draft":
        return "BORRADOR - VISTA PREVIA SIN VALIDEZ"
    if document.status == "voided":
        reason = f" ({document.void_reason})" if document.void_reason else ""
        return f"ANULADO{reason}"
    if document.status == "superseded":
        return "SUSTITUIDO - VER DOCUMENTO VIGENTE"
    return None


def account_header_lines(header: AccountHeaderSnapshot) -> tuple[str, ...]:
    locality = ", ".join(
        part
        for part in (
            header.location_city,
            header.location_state,
            header.location_country,
        )
        if part
    )
    return (
        header.display_name,
        f"{header.location_name} - {header.location_address}",
        locality,
    )


def professional_credentials_line(professional: ProfessionalSnapshot) -> str | None:
    parts: list[str] = []
    if professional.specialty_title and professional.specialty_title.strip():
        parts.append(professional.specialty_title.strip())
    if professional.license_mpps and professional.license_mpps.strip():
        parts.append(f"MPPS: {professional.license_mpps.strip()}")
    if professional.medical_board_number and professional.medical_board_number.strip():
        parts.append(f"Colegio Médico: {professional.medical_board_number.strip()}")
    if (
        professional.professional_subtitle
        and professional.professional_subtitle.strip()
    ):
        parts.append(professional.professional_subtitle.strip())
    return " | ".join(parts) if parts else None


def document_metadata_lines(
    professional: ProfessionalSnapshot,
    patient: PatientSnapshot,
) -> tuple[str, ...]:
    birth = (
        patient.birth_date.isoformat()
        if patient.birth_date
        else CLINICAL_DOCUMENT_NOT_REGISTERED
    )
    sex = patient.sex_at_birth or CLINICAL_DOCUMENT_NOT_REGISTERED
    doc_id = patient.document_label or CLINICAL_DOCUMENT_NOT_REGISTERED
    lines: list[str] = [f"Profesional: {professional.public_name}"]
    creds = professional_credentials_line(professional)
    if creds is not None:
        lines.append(creds)
    lines.extend(
        (
            f"Paciente: {patient.full_name} | Documento: {doc_id}",
            f"Nacimiento: {birth} | Sexo: {sex}",
        )
    )
    return tuple(lines)


def professional_signature_lines(professional: ProfessionalSnapshot) -> tuple[str, ...]:
    creds = professional_credentials_line(professional)
    if creds is not None:
        return (
            professional.public_name,
            creds,
            "Espacio reservado para firma y sello manuscritos",
        )
    return (
        professional.public_name,
        "Espacio reservado para firma y sello manuscritos",
    )
