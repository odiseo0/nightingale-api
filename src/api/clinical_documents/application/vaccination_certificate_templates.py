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

_TIER_LABELS: dict[str, str] = {
    "pai_mpps": "PAI (MPPS)",
    "svpp_complementary": "SVPP",
    "standard": "Estándar",
}

_STATUS_LABELS: dict[str, str] = {
    "complete": "Completo",
    "due_now": "Pendiente",
    "catch_up_due": "Catch-up",
    "upcoming": "Próxima",
    "aged_out": "Fuera de ventana",
    "contraindicated": "Contraindicado",
}

_RELATIONSHIP_LABELS: dict[str, str] = {
    "mother": "Madre",
    "father": "Padre",
    "guardian": "Representante legal",
    "legal_guardian": "Representante legal",
    "other": "Otro representante",
}

_RECORD_KIND_LABELS: dict[str, str] = {
    "administered_here": "Administrada en consulta",
    "reported": "Reportada",
    "unknown": "No especificado",
}

_FUNDING_SOURCE_LABELS: dict[str, str] = {
    "public": "Pública (PAI)",
    "private": "Privada",
    "unknown": "No especificado",
}

_DOSE_BLOCK_SIZE = 8


def build_vaccination_certificate_layout(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> RenderedDocumentLayout:
    if document.document_type != "vaccination_certificate":
        raise ValueError(
            "La plantilla de certificado vacunal requiere document_type='vaccination_certificate'"
        )
    header, professional, patient = resolve_snapshots(
        document,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    blocks: list[DocumentTextBlock] = []

    if document.guardian_snapshot is not None:
        g = document.guardian_snapshot
        rel_label = _RELATIONSHIP_LABELS.get(
            g.relationship_kind, g.relationship_kind
        )
        guardian_lines = [f"Nombre: {g.full_name} ({rel_label})"]
        if g.document_label:
            guardian_lines.append(f"Documento: {g.document_label}")
        if g.phone:
            guardian_lines.append(f"Teléfono: {g.phone}")
        blocks.append(
            DocumentTextBlock(
                heading="Representante legal / responsable",
                lines=tuple(guardian_lines),
            )
        )

    snapshot = document.vaccination_snapshot
    if snapshot is not None and snapshot.doses:
        dose_lines: list[str] = []
        for idx, dose in enumerate(snapshot.doses, start=1):
            parts = [f"{idx}. {dose.occurrence_date} — {dose.vaccine_name}"]
            if dose.product_name:
                parts.append(f"Producto: {dose.product_name}")
            if dose.cvx_code:
                parts.append(f"CVX: {dose.cvx_code}")
            if dose.lot_number:
                parts.append(f"Lote: {dose.lot_number}")
            if dose.manufacturer:
                parts.append(f"Lab: {dose.manufacturer}")
            if dose.expiration_date is not None:
                parts.append(f"Vence: {dose.expiration_date.isoformat()}")
            if dose.route or dose.body_site:
                loc = " / ".join(p for p in (dose.route, dose.body_site) if p)
                parts.append(f"Vía/Sitio: {loc}")
            if dose.administrator_name:
                parts.append(f"Aplicado por: {dose.administrator_name}")
            rec_label = _RECORD_KIND_LABELS.get(dose.record_kind, dose.record_kind)
            fund_label = _FUNDING_SOURCE_LABELS.get(
                dose.funding_source, dose.funding_source
            )
            parts.append(f"Origen: {rec_label} ({fund_label})")
            dose_lines.append(" | ".join(parts))
        for start in range(0, len(dose_lines), _DOSE_BLOCK_SIZE):
            blocks.append(
                DocumentTextBlock(
                    heading=(
                        "Dosis válidas registradas"
                        if start == 0
                        else "Dosis válidas registradas (cont.)"
                    ),
                    lines=tuple(dose_lines[start : start + _DOSE_BLOCK_SIZE]),
                )
            )
    else:
        blocks.append(
            DocumentTextBlock(
                heading="Dosis válidas registradas",
                lines=("Sin dosis válidas registradas",),
            )
        )

    if snapshot is not None and snapshot.vaccination_summary:
        profile_label = (
            "PAI (MPPS) + SVPP Venezuela"
            if snapshot.schedule_profile == "ve_pai_svpp"
            else "CDC CDSi"
        )
        summary_lines = [
            f"Esquema evaluado: {profile_label} ({snapshot.schedule_version}) al {snapshot.evaluated_on.isoformat()}"
        ]
        for series in snapshot.vaccination_summary:
            tier_label = _TIER_LABELS.get(series.program_tier, series.program_tier)
            st_label = _STATUS_LABELS.get(series.status, series.status)
            summary_lines.append(
                f"{series.label} [{tier_label}]: "
                f"{series.valid_doses_recorded}/{series.target_doses} — {st_label}"
            )
        blocks.append(
            DocumentTextBlock(
                heading="Resumen del esquema vacunal",
                lines=tuple(summary_lines),
            )
        )

    if document.general_instructions:
        blocks.append(
            DocumentTextBlock(
                heading="Observaciones e indicaciones",
                lines=(document.general_instructions,),
            )
        )

    # D50 / C01: VAC includes minimal non-PHI verification QR (excluded from Hub/WhatsApp grants).
    qr_payload = None if document.status == "draft" else verification_url
    return RenderedDocumentLayout(
        title="CERTIFICADO DE INMUNIZACIONES",
        subtitle="Constancia vacunal pediátrica — Uso privado para firma y sello manuscritos",
        account_lines=account_header_lines(header),
        document_number=document_number_label(document),
        issued_date_label=issued_date_label(document),
        copy_label="Original para familia / control escolar",
        metadata_lines=document_metadata_lines(professional, patient),
        blocks=tuple(blocks),
        signature_lines=professional_signature_lines(professional),
        qr_payload=qr_payload,
        qr_caption="Verificar autenticidad (QR)",
        signature_heading="Firma y sello manuscritos del profesional",
        no_qr_title="Sin código QR",
        no_qr_subtitle="(Borrador no emitido)",
        template_version=document.template_version or CLINICAL_DOCUMENT_TEMPLATE_VERSION,
        watermark_text=status_watermark(document),
    )


def render_vaccination_certificate_pdf(
    document: ClinicalDocumentResponse,
    *,
    verification_url: str | None = None,
    preview_header: AccountHeaderSnapshot | None = None,
    preview_professional: ProfessionalSnapshot | None = None,
    preview_patient: PatientSnapshot | None = None,
) -> bytes:
    layout = build_vaccination_certificate_layout(
        document,
        verification_url=verification_url,
        preview_header=preview_header,
        preview_professional=preview_professional,
        preview_patient=preview_patient,
    )
    return render_clinical_document_pdf(layout)
