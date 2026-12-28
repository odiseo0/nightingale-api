from datetime import UTC, datetime
from typing import Literal

from pydantic import UUID7, AwareDatetime, ConfigDict, Field, field_serializer

from src.api.care_plans.domain.goals import (
    CarePlanActionResponse,
    CarePlanGoalResponse,
    CarePlanReviewResponse,
)
from src.api.care_plans.domain.plans import CarePlanResponse
from src.api.clinical_documents.domain.documents import ClinicalDocumentResponse
from src.api.clinical_records.domain.allergies import PatientAllergyIntoleranceResponse
from src.api.clinical_records.domain.antecedents import PatientAntecedentResponse
from src.api.clinical_records.domain.clinical import ClinicalProfileResponse
from src.api.clinical_records.domain.conditions import (
    ClinicalSectionReviewResponse,
    PatientConditionResponse,
)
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
from src.api.diagnostic_results.domain.reports import DiagnosticReportResponse
from src.api.diagnostic_results.domain.results import (
    DiagnosticReportResultResponse,
    ReportAttachmentResponse,
)
from src.api.encounters.domain.addenda import ClinicalEncounterAddendumResponse
from src.api.encounters.domain.diagnoses import EncounterDiagnosisResponse
from src.api.encounters.domain.encounters import PatientEncounterResponse
from src.api.medications.domain.medications import DeclaredMedicationResponse
from src.api.patients.domain.contacts import ContactResponse, RelationshipResponse
from src.api.patients.domain.patients import (
    PatientIdentifierResponse,
    PatientProfileResponse,
)
from src.api.specialties.domain.dental_sessions import (
    DentalLabOrderResponse,
    DentalSessionNoteResponse,
)
from src.api.specialties.domain.odontogram import (
    DentalFindingResponse,
    DentalTreatmentResponse,
)
from src.api.specialties.domain.pediatric_preventive import (
    PediatricDentalPreventiveResponse,
)
from src.api.specialties.domain.periodontogram import DentalPeriodontalChartResponse
from src.api.specialties.domain.records import SpecialtyRecordResponse
from src.api.specialties.domain.templates import SpecialtyTemplateResponse
from src.core.schema import BaseModel
from src.core.schema.http import SerializedInstant


class PatientExportQuery(BaseModel):
    include_entered_in_error: bool = False

    model_config = ConfigDict(extra="forbid")


class ExportReportAttachmentReference(BaseModel):
    attachment: ReportAttachmentResponse
    download_path: str


class ExportClinicalDocumentEntry(BaseModel):
    document: ClinicalDocumentResponse
    artifact_download_paths: dict[str, str] = Field(default_factory=dict)


class PatientClinicalExportResponse(BaseModel):
    export_version: Literal[1] = 1
    exported_at: AwareDatetime
    account_id: UUID7
    patient_id: UUID7
    include_entered_in_error: bool = False
    patient: PatientProfileResponse
    identifiers: list[PatientIdentifierResponse] = Field(default_factory=list)
    contacts: list[ContactResponse] = Field(default_factory=list)
    contact_relationships: list[RelationshipResponse] = Field(default_factory=list)
    clinical_profile: ClinicalProfileResponse | None = None
    section_reviews: list[ClinicalSectionReviewResponse] = Field(default_factory=list)
    conditions: list[PatientConditionResponse] = Field(default_factory=list)
    allergies: list[PatientAllergyIntoleranceResponse] = Field(default_factory=list)
    antecedents: list[PatientAntecedentResponse] = Field(default_factory=list)
    encounters: list[PatientEncounterResponse] = Field(default_factory=list)
    encounter_diagnoses: list[EncounterDiagnosisResponse] = Field(default_factory=list)
    encounter_addenda: list[ClinicalEncounterAddendumResponse] = Field(
        default_factory=list
    )
    notes: list[PatientNoteResponse] = Field(default_factory=list)
    measurements: list[PatientMeasurementResponse] = Field(default_factory=list)
    immunizations: list[PatientImmunizationResponse] = Field(default_factory=list)
    general_physical_exams: list[GeneralPhysicalExamResponse] = Field(
        default_factory=list
    )
    pediatric_physical_exams: list[PediatricPhysicalExamResponse] = Field(
        default_factory=list
    )
    pediatric_development_assessments: list[PediatricDevelopmentAssessmentResponse] = (
        Field(default_factory=list)
    )
    pediatric_screenings: list[PediatricScreeningResponse] = Field(default_factory=list)
    pediatric_adolescent_assessments: list[PediatricAdolescentAssessmentResponse] = (
        Field(default_factory=list)
    )
    declared_medications: list[DeclaredMedicationResponse] = Field(default_factory=list)
    care_plans: list[CarePlanResponse] = Field(default_factory=list)
    care_plan_goals: list[CarePlanGoalResponse] = Field(default_factory=list)
    care_plan_actions: list[CarePlanActionResponse] = Field(default_factory=list)
    care_plan_reviews: list[CarePlanReviewResponse] = Field(default_factory=list)
    diagnostic_reports: list[DiagnosticReportResponse] = Field(default_factory=list)
    diagnostic_report_results: list[DiagnosticReportResultResponse] = Field(
        default_factory=list
    )
    report_attachments: list[ExportReportAttachmentReference] = Field(
        default_factory=list
    )
    clinical_documents: list[ExportClinicalDocumentEntry] = Field(default_factory=list)
    specialty_templates: list[SpecialtyTemplateResponse] = Field(default_factory=list)
    specialty_records: list[SpecialtyRecordResponse] = Field(default_factory=list)
    dental_findings: list[DentalFindingResponse] = Field(default_factory=list)
    dental_treatments: list[DentalTreatmentResponse] = Field(default_factory=list)
    dental_periodontal_charts: list[DentalPeriodontalChartResponse] = Field(
        default_factory=list
    )
    dental_session_notes: list[DentalSessionNoteResponse] = Field(default_factory=list)
    dental_lab_orders: list[DentalLabOrderResponse] = Field(default_factory=list)
    pediatric_dental_preventive_records: list[PediatricDentalPreventiveResponse] = (
        Field(default_factory=list)
    )

    @field_serializer("exported_at")
    def serialize_exported_at(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
