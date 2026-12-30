from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountResponse, ProfessionalResponse
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    GuardianSnapshot,
    PatientSnapshot,
    ProfessionalSnapshot,
    VaccinationDoseSnapshot,
    VaccinationSeriesSummarySnapshot,
    VaccinationSnapshot,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
)
from src.api.clinical_records.application.clinical_cases import patient_sex_at_birth
from src.api.clinical_records.application.immunizations_cases import (
    valid_immunization_details_for_certificate,
)
from src.api.clinical_records.domain.immunization_rules import (
    ImmunizationRecordInput,
    ScheduleProfile,
    evaluate_immunization_schedule,
)
from src.api.patients.application.contacts_cases import (
    active_responsible_guardian_summary,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    patient_identifier_label,
)
from src.core import Err, Ok, Result
from src.core.utils.utils import Empty
from src.settings.api_settings import api_settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def derive_document_qr_token(
    account_id: UUID,
    document_id: UUID,
    issued_at: datetime,
) -> str | None:
    """Derive a deterministic, non-enumerable opaque QR token using the server signing key."""

    secret = api_settings.sync_signing_key
    if secret is None:
        return None
    key = secret.get_secret_value().encode("utf-8")
    message = (
        f"cdqr:v1:{account_id}:{document_id}:{issued_at.astimezone(UTC).isoformat()}"
    ).encode("ascii")
    digest = hmac.new(key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_account_header_snapshot(account: AccountResponse) -> AccountHeaderSnapshot:
    return AccountHeaderSnapshot(
        account_id=account.id,
        display_name=account.display_name,
        location_name=account.location_name,
        location_address=account.location_address,
        location_city=account.location_city,
        location_state=account.location_state,
        location_country=account.location_country,
    )


def build_professional_snapshot(
    professional: ProfessionalResponse,
) -> ProfessionalSnapshot:
    return ProfessionalSnapshot(
        professional_id=professional.id,
        user_id=professional.user_id,
        public_name=professional.public_name,
        license_mpps=getattr(professional, "license_mpps", None),
        medical_board_number=getattr(professional, "medical_board_number", None),
        specialty_title=getattr(professional, "specialty_title", None),
        professional_subtitle=getattr(professional, "professional_subtitle", None),
    )


async def build_patient_snapshot(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    selected_patient_identifier_id: UUID | None = None,
    document_version: int | None = 1,
) -> Result[PatientSnapshot, ClinicalDocumentNotFound | ClinicalDocumentRuleError]:
    patient = await clinical_patient(db, account_id, patient_id)
    if patient is Empty:
        return Err(ClinicalDocumentNotFound())
    full_name = (patient.full_name or "").strip()
    if not full_name:
        return Err(
            ClinicalDocumentRuleError("PATIENT_FULL_NAME_REQUIRED", document_version)
        )
    sex_at_birth = await patient_sex_at_birth(db, account_id, patient_id)
    document_label, identifier_valid = await patient_identifier_label(
        db, patient_id, identifier_id=selected_patient_identifier_id
    )
    if not identifier_valid:
        return Err(
            ClinicalDocumentRuleError("INVALID_PATIENT_IDENTIFIER", document_version)
        )
    return Ok(
        PatientSnapshot(
            patient_id=patient.patient_id,
            full_name=full_name,
            birth_date=patient.birth_date,
            sex_at_birth=sex_at_birth,
            document_label=document_label,
        )
    )


async def build_guardian_snapshot(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    instant: datetime,
) -> GuardianSnapshot | None:
    """Capture the active responsible legal guardian snapshot when available (D50)."""
    summary = await active_responsible_guardian_summary(
        db, account_id, patient_id, instant
    )
    if summary is None:
        return None
    return GuardianSnapshot.model_validate(summary)


async def build_vaccination_snapshot(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    birth_date: date | None,
    evaluated_on: date,
    schedule_profile: ScheduleProfile,
) -> VaccinationSnapshot:
    """Freeze valid immunization doses and schedule evaluation into a VAC snapshot (D50)."""
    valid_doses = await valid_immunization_details_for_certificate(
        db, account_id, patient_id
    )
    rule_inputs = [
        ImmunizationRecordInput(
            immunization_id=str(dose.immunization_id),
            vaccine_name=dose.vaccine_name,
            cvx_code=dose.cvx_code,
            occurrence_date=dose.occurrence_date,
            record_status="valid",
            adverse_event_note=dose.adverse_event_note,
            contraindication_note=dose.contraindication_note,
        )
        for dose in valid_doses
    ]
    evaluation = evaluate_immunization_schedule(
        patient_id=str(patient_id),
        birth_date=birth_date,
        evaluated_on=evaluated_on,
        records=rule_inputs,
        schedule_profile=schedule_profile,
    )
    return VaccinationSnapshot(
        schedule_profile=evaluation.schedule_profile,
        schedule_version=evaluation.schedule_version,
        evaluated_on=evaluated_on,
        doses=[
            VaccinationDoseSnapshot(
                immunization_id=dose.immunization_id,
                vaccine_name=dose.vaccine_name,
                occurrence_date=dose.occurrence_date,
                record_kind=dose.record_kind,
                source_type=dose.source_type,
                cvx_code=dose.cvx_code,
                lot_number=dose.lot_number,
                manufacturer=dose.manufacturer,
                expiration_date=dose.expiration_date,
                route=dose.route,
                body_site=dose.body_site,
                funding_source=dose.funding_source,
                product_name=dose.product_name,
                administrator_name=dose.administrator_name,
            )
            for dose in valid_doses
        ],
        vaccination_summary=[
            VaccinationSeriesSummarySnapshot(
                antigen=series.antigen,
                label=series.label,
                program_tier=series.program_tier,
                valid_doses_recorded=series.valid_doses_recorded,
                target_doses=series.target_doses,
                status=series.status,
                note=series.note,
            )
            for series in evaluation.series
        ],
    )
