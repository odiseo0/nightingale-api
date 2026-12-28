from typing import TYPE_CHECKING
from uuid import UUID

from src.api.clinical_records.domain.allergies import PatientAllergyIntoleranceResponse
from src.api.clinical_records.domain.antecedents import PatientAntecedentResponse
from src.api.clinical_records.domain.conditions import PatientConditionResponse
from src.api.clinical_records.domain.general_exam import GeneralPhysicalExamResponse
from src.api.clinical_records.domain.immunizations import PatientImmunizationResponse
from src.api.clinical_records.domain.measurements import PatientMeasurementResponse
from src.api.clinical_records.domain.notes import PatientNoteResponse
from src.api.clinical_records.domain.pediatric_adolescent import (
    PediatricAdolescentAssessmentResponse,
)
from src.api.clinical_records.domain.pediatric_development import (
    PediatricDevelopmentAssessmentResponse,
    PediatricScreeningResponse,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    PediatricPhysicalExamResponse,
)
from src.api.clinical_records.repository.dao import dao_clinical_timeline
from src.api.encounters.domain.addenda import ClinicalEncounterAddendumResponse
from src.api.encounters.domain.diagnoses import EncounterDiagnosisResponse
from src.api.encounters.domain.encounters import PatientEncounterResponse

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def project_encounter(
    db: AsyncSession, account_id: UUID, encounter: PatientEncounterResponse
) -> None:
    await dao_clinical_timeline.project_encounter(db, account_id, encounter)


async def project_encounter_diagnosis(
    db: AsyncSession,
    account_id: UUID,
    diagnosis: EncounterDiagnosisResponse,
    *,
    occurred_at,
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=diagnosis.patient_id,
        entry_type="encounter_diagnosis",
        entry_id=diagnosis.diagnosis_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=occurred_at,
        date_precision="instant",
        accepted_at=diagnosis.updated_at,
        entity_version=diagnosis.version,
        record_status=diagnosis.record_status,
        is_confidential=diagnosis.is_adolescent_confidential,
    )


async def project_encounter_addendum(
    db: AsyncSession,
    account_id: UUID,
    addendum: ClinicalEncounterAddendumResponse,
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=addendum.patient_id,
        entry_type="clinical_encounter_addendum",
        entry_id=addendum.addendum_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=addendum.created_at,
        date_precision="instant",
        accepted_at=addendum.created_at,
        entity_version=addendum.version,
        record_status="valid",
        is_confidential=addendum.is_adolescent_confidential,
    )


async def project_note(
    db: AsyncSession, account_id: UUID, note: PatientNoteResponse
) -> None:
    await dao_clinical_timeline.project_note(db, account_id, note)


async def project_measurement(
    db: AsyncSession, account_id: UUID, measurement: PatientMeasurementResponse
) -> None:
    await dao_clinical_timeline.project_measurement(db, account_id, measurement)


async def project_immunization(
    db: AsyncSession, account_id: UUID, immunization: PatientImmunizationResponse
) -> None:
    await dao_clinical_timeline.project_immunization(db, account_id, immunization)


async def project_antecedent(
    db: AsyncSession, account_id: UUID, antecedent: PatientAntecedentResponse
) -> None:
    await dao_clinical_timeline.project_antecedent(db, account_id, antecedent)


async def project_entry(
    db: AsyncSession,
    account_id: UUID,
    entry: PatientConditionResponse | PatientAllergyIntoleranceResponse,
) -> None:
    await dao_clinical_timeline.project_entry(db, account_id, entry)


async def project_stage3_entry(
    db,
    account_id,
    *,
    patient_id,
    entry_type: str,
    entry_id,
    source_section: str,
    occurrence_date: str | None,
    occurred_at,
    date_precision: str,
    accepted_at,
    entity_version: int,
    record_status: str,
    is_confidential: bool = False,
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=patient_id,
        entry_type=entry_type,
        entry_id=entry_id,
        source_section=source_section,
        occurrence_date=occurrence_date,
        occurred_at=occurred_at,
        date_precision=date_precision,
        accepted_at=accepted_at,
        entity_version=entity_version,
        record_status=record_status,
        is_confidential=is_confidential,
    )


async def project_pediatric_physical_exam(
    db: AsyncSession, account_id: UUID, exam: PediatricPhysicalExamResponse
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=exam.patient_id,
        entry_type="pediatric_physical_exam",
        entry_id=exam.exam_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=exam.examined_at,
        date_precision="instant",
        accepted_at=exam.updated_at,
        entity_version=exam.version,
        record_status=exam.record_status,
        is_confidential=False,
    )


async def project_general_physical_exam(
    db: AsyncSession, account_id: UUID, exam: GeneralPhysicalExamResponse
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=exam.patient_id,
        entry_type="general_physical_exam",
        entry_id=exam.exam_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=exam.examined_at,
        date_precision="instant",
        accepted_at=exam.updated_at,
        entity_version=exam.version,
        record_status=exam.record_status,
        is_confidential=False,
    )


async def project_pediatric_adolescent_assessment(
    db: AsyncSession,
    account_id: UUID,
    assessment: PediatricAdolescentAssessmentResponse,
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=assessment.patient_id,
        entry_type="pediatric_adolescent_assessment",
        entry_id=assessment.assessment_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=assessment.assessed_at,
        date_precision="instant",
        accepted_at=assessment.updated_at,
        entity_version=assessment.version,
        record_status=assessment.record_status,
        is_confidential=assessment.is_confidential,
    )


async def project_pediatric_development_assessment(
    db: AsyncSession,
    account_id: UUID,
    assessment: PediatricDevelopmentAssessmentResponse,
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=assessment.patient_id,
        entry_type="pediatric_development_assessment",
        entry_id=assessment.assessment_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=assessment.assessed_at,
        date_precision="instant",
        accepted_at=assessment.updated_at,
        entity_version=assessment.version,
        record_status=assessment.record_status,
        is_confidential=False,
    )


async def project_pediatric_screening(
    db: AsyncSession,
    account_id: UUID,
    screening: PediatricScreeningResponse,
) -> None:
    await dao_clinical_timeline.project_generic(
        db,
        account_id,
        patient_id=screening.patient_id,
        entry_type="pediatric_screening",
        entry_id=screening.screening_id,
        source_section="encounters",
        occurrence_date=None,
        occurred_at=screening.screened_at,
        date_precision="instant",
        accepted_at=screening.updated_at,
        entity_version=screening.version,
        record_status=screening.record_status,
        is_confidential=False,
    )


def _date_precision(value: str | None) -> tuple[str | None, str]:
    if value is None:
        return None, "reference"
    return value, {4: "year", 7: "month", 10: "day"}[len(value)]
