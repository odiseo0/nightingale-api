from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from src.api.clinical_records.domain.immunization_rules import ScheduleProfile
from src.api.specialties.domain.odontogram import ToothFdi
from src.core.schema import AdministrativeResponse, BaseModel, PageQuery

from .diagnostic_orders import (
    DiagnosticOrderItemInput,
    DiagnosticOrderItemResponse,
    validate_diagnostic_order_items,
)
from .prescriptions import (
    PrescriptionItemInput,
    PrescriptionItemResponse,
    validate_prescription_items,
)

type DocumentType = Literal[
    "prescription",
    "diagnostic_order",
    "parent_guidance",
    "informed_consent",
    "vaccination_certificate",
    "medical_leave",
    "medical_certificate",
    "specialist_referral",
]
type DocumentStatus = Literal["draft", "issued", "superseded", "voided"]
type CopyKind = Literal[
    "pharmacy",
    "patient",
    "diagnostic_order",
    "parent_guidance",
    "informed_consent",
    "vaccination_certificate",
    "medical_leave",
    "medical_certificate",
    "specialist_referral",
]
type MedicalLeaveScope = Literal["work", "school", "physical_activity", "other"]
type ReferralPriority = Literal["routine", "priority", "urgent"]
type ArtifactStatus = Literal["pending", "ready", "failed"]
type DocumentEventKind = Literal["created", "updated", "issued", "superseded", "voided"]
type DocumentGrantAction = Literal["read_document", "download_pdf"]


def format_document_number(
    document_type: DocumentType, year: int, sequence: int
) -> str:
    """Format sequential account-scoped document numbers per D29 (CD-O04)."""
    if year < 2000 or year > 9999:
        raise ValueError("Año de secuencia fuera de rango")
    if sequence < 1:
        raise ValueError("La secuencia debe ser positiva")
    prefix = (
        "REC"
        if document_type == "prescription"
        else "ORD"
        if document_type == "diagnostic_order"
        else "CON"
        if document_type == "informed_consent"
        else "VAC"
        if document_type == "vaccination_certificate"
        else "REP"
        if document_type == "medical_leave"
        else "CST"
        if document_type == "medical_certificate"
        else "REF"
        if document_type == "specialist_referral"
        else "GUI"
    )
    return f"{prefix}-{year:04d}-{sequence:06d}"


def can_edit_draft(status: DocumentStatus) -> bool:
    return status == "draft"


def can_emit(status: DocumentStatus) -> bool:
    return status == "draft"


def can_supersede(status: DocumentStatus) -> bool:
    return status == "issued"


def can_void(status: DocumentStatus) -> bool:
    return status == "issued"


class AccountHeaderSnapshot(BaseModel):
    account_id: UUID7
    display_name: str
    location_name: str
    location_address: str
    location_city: str
    location_state: str
    location_country: str


class ProfessionalSnapshot(BaseModel):
    professional_id: UUID7
    user_id: UUID7
    public_name: str
    license_mpps: str | None = None
    medical_board_number: str | None = None
    specialty_title: str | None = None
    professional_subtitle: str | None = None


class PatientSnapshot(BaseModel):
    patient_id: UUID7
    full_name: str
    birth_date: date | None = None
    sex_at_birth: str | None = None
    document_label: str | None = None


class GuardianSnapshot(BaseModel):
    contact_person_id: UUID7
    full_name: str
    relationship_kind: str
    document_label: str | None = None
    phone: str | None = None


class VaccinationDoseSnapshot(BaseModel):
    immunization_id: UUID7
    vaccine_name: str
    occurrence_date: str
    record_kind: str
    source_type: str
    cvx_code: str | None = None
    lot_number: str | None = None
    manufacturer: str | None = None
    expiration_date: date | None = None
    route: str | None = None
    body_site: str | None = None
    funding_source: str = "unknown"
    product_name: str | None = None
    administrator_name: str | None = None


class VaccinationSeriesSummarySnapshot(BaseModel):
    antigen: str
    label: str
    program_tier: str
    valid_doses_recorded: int
    target_doses: int
    status: str
    note: str


class VaccinationSnapshot(BaseModel):
    schedule_profile: ScheduleProfile
    schedule_version: str
    evaluated_on: date
    doses: list[VaccinationDoseSnapshot] = Field(default_factory=list)
    vaccination_summary: list[VaccinationSeriesSummarySnapshot] = Field(
        default_factory=list
    )


def _nonblank_required(value: str, label: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} no puede estar vacío")
    return stripped


def _nonblank_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("El campo opcional presente no puede estar vacío")
    return stripped


class CreatePrescriptionDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    items: list[PrescriptionItemInput]
    general_instructions: str | None = Field(default=None, max_length=1000)
    safety_netting_notes: str | None = Field(default=None, max_length=2000)
    anticipatory_guidance_notes: str | None = Field(default=None, max_length=2000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[PrescriptionItemInput]
    ) -> list[PrescriptionItemInput]:
        return validate_prescription_items(value)

    @field_validator(
        "general_instructions",
        "safety_netting_notes",
        "anticipatory_guidance_notes",
    )
    @classmethod
    def check_instructions(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)


class UpdatePrescriptionDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    items: list[PrescriptionItemInput] | None = None
    general_instructions: str | None = Field(default=None, max_length=1000)
    safety_netting_notes: str | None = Field(default=None, max_length=2000)
    anticipatory_guidance_notes: str | None = Field(default=None, max_length=2000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[PrescriptionItemInput] | None
    ) -> list[PrescriptionItemInput] | None:
        if value is None:
            raise ValueError("La lista de medicamentos no puede ser nula")
        return validate_prescription_items(value)

    @field_validator(
        "general_instructions",
        "safety_netting_notes",
        "anticipatory_guidance_notes",
    )
    @classmethod
    def check_instructions(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdatePrescriptionDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        return self


class CreateDiagnosticOrderDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    clinical_reason: str = Field(min_length=1, max_length=500)
    items: list[DiagnosticOrderItemInput]
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("clinical_reason")
    @classmethod
    def check_reason(cls, value: str) -> str:
        return _nonblank_required(value, "El motivo clínico")

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[DiagnosticOrderItemInput]
    ) -> list[DiagnosticOrderItemInput]:
        return validate_diagnostic_order_items(value)

    @field_validator("general_instructions")
    @classmethod
    def check_instructions(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)


class UpdateDiagnosticOrderDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    clinical_reason: str | None = Field(default=None, min_length=1, max_length=500)
    items: list[DiagnosticOrderItemInput] | None = None
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("clinical_reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("El motivo clínico no puede ser nulo")
        return _nonblank_required(value, "El motivo clínico")

    @field_validator("items")
    @classmethod
    def check_items(
        cls, value: list[DiagnosticOrderItemInput] | None
    ) -> list[DiagnosticOrderItemInput] | None:
        if value is None:
            raise ValueError("La lista de exámenes no puede ser nula")
        return validate_diagnostic_order_items(value)

    @field_validator("general_instructions")
    @classmethod
    def check_instructions(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateDiagnosticOrderDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        return self


class CreateInformedConsentDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    procedure_name: str = Field(min_length=1, max_length=300)
    teeth_fdi: list[ToothFdi] | None = None
    specific_risks: str = Field(min_length=1, max_length=2000)
    alternatives_discussed: str | None = Field(default=None, max_length=1500)
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("procedure_name")
    @classmethod
    def check_procedure(cls, value: str) -> str:
        return _nonblank_required(value, "El procedimiento")

    @field_validator("specific_risks")
    @classmethod
    def check_risks(cls, value: str) -> str:
        return _nonblank_required(value, "Los riesgos específicos")

    @field_validator("teeth_fdi")
    @classmethod
    def check_teeth(cls, value: list[ToothFdi] | None) -> list[ToothFdi] | None:
        if value is not None:
            if not value:
                raise ValueError("La lista de piezas FDI no puede estar vacía")
            if len(value) != len(set(value)):
                raise ValueError("No se permiten piezas FDI duplicadas")
        return value

    @field_validator("alternatives_discussed", "general_instructions")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)


class UpdateInformedConsentDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    procedure_name: str | None = Field(default=None, min_length=1, max_length=300)
    teeth_fdi: list[ToothFdi] | None = None
    specific_risks: str | None = Field(default=None, min_length=1, max_length=2000)
    alternatives_discussed: str | None = Field(default=None, max_length=1500)
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("procedure_name")
    @classmethod
    def check_procedure(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("El procedimiento no puede ser nulo")
        return _nonblank_required(value, "El procedimiento")

    @field_validator("specific_risks")
    @classmethod
    def check_risks(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Los riesgos específicos no pueden ser nulos")
        return _nonblank_required(value, "Los riesgos específicos")

    @field_validator("teeth_fdi")
    @classmethod
    def check_teeth(cls, value: list[ToothFdi] | None) -> list[ToothFdi] | None:
        if value is not None:
            if not value:
                raise ValueError("La lista de piezas FDI no puede estar vacía")
            if len(value) != len(set(value)):
                raise ValueError("No se permiten piezas FDI duplicadas")
        return value

    @field_validator("alternatives_discussed", "general_instructions")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateInformedConsentDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        return self


class CreateParentGuidanceDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    safety_netting_notes: str | None = Field(default=None, max_length=2000)
    anticipatory_guidance_notes: str | None = Field(default=None, max_length=2000)
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator(
        "safety_netting_notes",
        "anticipatory_guidance_notes",
        "general_instructions",
    )
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_guidance_content(self) -> CreateParentGuidanceDraftPayload:
        if not (
            self.safety_netting_notes is not None
            or self.anticipatory_guidance_notes is not None
        ):
            raise ValueError(
                "La guía para padres requiere signos de alarma o guías anticipatorias"
            )
        return self


class UpdateParentGuidanceDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    safety_netting_notes: str | None = Field(default=None, max_length=2000)
    anticipatory_guidance_notes: str | None = Field(default=None, max_length=2000)
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator(
        "safety_netting_notes",
        "anticipatory_guidance_notes",
        "general_instructions",
    )
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateParentGuidanceDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        return self


class CreateVaccinationCertificateDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    schedule_profile: ScheduleProfile | None = None
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("general_instructions")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)


class UpdateVaccinationCertificateDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    schedule_profile: ScheduleProfile | None = None
    general_instructions: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("general_instructions")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateVaccinationCertificateDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        if (
            "schedule_profile" in self.model_fields_set
            and self.schedule_profile is None
        ):
            raise ValueError("El perfil de esquema vacunal no puede ser nulo")
        return self


class MedicalLeaveDetailResponse(BaseModel):
    scope: MedicalLeaveScope
    start_date: date
    end_date: date
    rest_days: int = Field(ge=1, le=365)
    include_diagnosis: bool = False
    diagnosis_text: str | None = None
    recommendations: str | None = None


class MedicalCertificateDetailResponse(BaseModel):
    purpose: str
    certificate_body: str
    recipient: str | None = None


class SpecialistReferralDetailResponse(BaseModel):
    target_specialty: str
    priority: ReferralPriority
    referral_reason: str
    clinical_summary: str | None = None
    studies_summary: str | None = None
    target_professional_name: str | None = None


class CreateMedicalLeaveDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    scope: MedicalLeaveScope = "work"
    start_date: date
    end_date: date
    include_diagnosis: bool = Field(default=False, strict=True)
    diagnosis_text: str | None = Field(default=None, min_length=1, max_length=300)
    recommendations: str | None = Field(default=None, min_length=1, max_length=2000)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("diagnosis_text", "recommendations")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def validate_leave(self) -> CreateMedicalLeaveDraftPayload:
        if self.end_date < self.start_date:
            raise ValueError("La fecha de fin no puede ser anterior al inicio")
        if (self.end_date - self.start_date).days + 1 > 365:
            raise ValueError("El reposo no puede exceder 365 días")
        if self.include_diagnosis and not (self.diagnosis_text or "").strip():
            raise ValueError(
                "Debe indicar el diagnóstico si se incluye en el documento"
            )
        if not self.include_diagnosis and self.diagnosis_text is not None:
            raise ValueError(
                "No se puede indicar diagnóstico cuando include_diagnosis es falso"
            )
        return self


class UpdateMedicalLeaveDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    scope: MedicalLeaveScope | None = None
    start_date: date | None = None
    end_date: date | None = None
    include_diagnosis: bool | None = Field(default=None, strict=True)
    diagnosis_text: str | None = Field(default=None, min_length=1, max_length=300)
    recommendations: str | None = Field(default=None, min_length=1, max_length=2000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("diagnosis_text", "recommendations")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateMedicalLeaveDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        for name in ("scope", "start_date", "end_date", "include_diagnosis"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo requerido presente no puede ser nulo")
        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError("La fecha de fin no puede ser anterior al inicio")
            if (self.end_date - self.start_date).days + 1 > 365:
                raise ValueError("El reposo no puede exceder 365 días")
        if (
            self.include_diagnosis is False
            and "diagnosis_text" in self.model_fields_set
            and self.diagnosis_text is not None
        ):
            raise ValueError(
                "No se puede indicar diagnóstico cuando include_diagnosis es falso"
            )
        return self


class CreateMedicalCertificateDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    purpose: str = Field(min_length=1, max_length=300)
    certificate_body: str = Field(min_length=1, max_length=4000)
    recipient: str | None = Field(default=None, min_length=1, max_length=200)

    model_config = ConfigDict(extra="forbid")

    @field_validator("purpose")
    @classmethod
    def check_purpose(cls, value: str) -> str:
        return _nonblank_required(value, "El motivo de la constancia")

    @field_validator("certificate_body")
    @classmethod
    def check_body(cls, value: str) -> str:
        return _nonblank_required(value, "El cuerpo de la constancia")

    @field_validator("recipient")
    @classmethod
    def check_recipient(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)


class UpdateMedicalCertificateDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    purpose: str | None = Field(default=None, min_length=1, max_length=300)
    certificate_body: str | None = Field(default=None, min_length=1, max_length=4000)
    recipient: str | None = Field(default=None, min_length=1, max_length=200)

    model_config = ConfigDict(extra="forbid")

    @field_validator("purpose", "certificate_body", "recipient")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateMedicalCertificateDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        for name in ("purpose", "certificate_body"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo requerido presente no puede ser nulo")
        return self


class CreateSpecialistReferralDraftPayload(BaseModel):
    patient_id: UUID7
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    target_specialty: str = Field(min_length=1, max_length=160)
    priority: ReferralPriority = "routine"
    referral_reason: str = Field(min_length=1, max_length=1000)
    clinical_summary: str | None = Field(default=None, min_length=1, max_length=4000)
    studies_summary: str | None = Field(default=None, min_length=1, max_length=2000)
    target_professional_name: str | None = Field(
        default=None, min_length=1, max_length=200
    )

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("target_specialty")
    @classmethod
    def check_target_specialty(cls, value: str) -> str:
        return _nonblank_required(value, "La especialidad destino")

    @field_validator("referral_reason")
    @classmethod
    def check_referral_reason(cls, value: str) -> str:
        return _nonblank_required(value, "El motivo de referencia")

    @field_validator("clinical_summary", "studies_summary", "target_professional_name")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)


class UpdateSpecialistReferralDraftPayload(BaseModel):
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    target_specialty: str | None = Field(default=None, min_length=1, max_length=160)
    priority: ReferralPriority | None = None
    referral_reason: str | None = Field(default=None, min_length=1, max_length=1000)
    clinical_summary: str | None = Field(default=None, min_length=1, max_length=4000)
    studies_summary: str | None = Field(default=None, min_length=1, max_length=2000)
    target_professional_name: str | None = Field(
        default=None, min_length=1, max_length=200
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator(
        "target_specialty",
        "referral_reason",
        "clinical_summary",
        "studies_summary",
        "target_professional_name",
    )
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def require_changes(self) -> UpdateSpecialistReferralDraftPayload:
        if not self.model_fields_set:
            raise ValueError("La actualización requiere al menos un campo")
        for name in ("target_specialty", "priority", "referral_reason"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo requerido presente no puede ser nulo")
        return self


class EmitClinicalDocumentPayload(BaseModel):
    selected_patient_identifier_id: UUID7 | None = None

    model_config = ConfigDict(extra="forbid")


type CreateClinicalDocumentDraftPayload = (
    CreatePrescriptionDraftPayload
    | CreateDiagnosticOrderDraftPayload
    | CreateInformedConsentDraftPayload
    | CreateParentGuidanceDraftPayload
    | CreateVaccinationCertificateDraftPayload
    | CreateMedicalLeaveDraftPayload
    | CreateMedicalCertificateDraftPayload
    | CreateSpecialistReferralDraftPayload
)

_CREATE_DRAFT_PAYLOAD_BY_TYPE: dict[str, type[BaseModel]] = {
    "prescription": CreatePrescriptionDraftPayload,
    "diagnostic_order": CreateDiagnosticOrderDraftPayload,
    "informed_consent": CreateInformedConsentDraftPayload,
    "parent_guidance": CreateParentGuidanceDraftPayload,
    "vaccination_certificate": CreateVaccinationCertificateDraftPayload,
    "medical_leave": CreateMedicalLeaveDraftPayload,
    "medical_certificate": CreateMedicalCertificateDraftPayload,
    "specialist_referral": CreateSpecialistReferralDraftPayload,
}


class CreateAndEmitClinicalDocumentPayload(BaseModel):
    """Discriminated online-only create-and-emit payload covering all 8 document types (D65)."""

    document_type: DocumentType
    draft: CreateClinicalDocumentDraftPayload
    selected_patient_identifier_id: UUID7 | None = None

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def parse_typed_draft(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        raw_type = value.get("documentType")
        if raw_type is None:
            raw_type = value.get("document_type")
        expected_cls = (
            _CREATE_DRAFT_PAYLOAD_BY_TYPE.get(raw_type)
            if isinstance(raw_type, str)
            else None
        )
        if expected_cls is not None and "draft" in value:
            raw_draft = value["draft"]
            if not isinstance(raw_draft, expected_cls):
                if isinstance(raw_draft, BaseModel):
                    raise ValueError(
                        "El borrador no corresponde al documentType indicado"
                    )
                validated_draft = expected_cls.model_validate(raw_draft)
                return {**value, "draft": validated_draft}
        return value

    @model_validator(mode="after")
    def verify_draft_matches_type(self) -> CreateAndEmitClinicalDocumentPayload:
        expected_cls = _CREATE_DRAFT_PAYLOAD_BY_TYPE[self.document_type]
        if not isinstance(self.draft, expected_cls):
            raise ValueError("El borrador no corresponde al documentType indicado")
        return self


class SupersedeClinicalDocumentPayload(BaseModel):
    replacement_document_id: UUID7
    reason: str = Field(min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str) -> str:
        return _nonblank_required(value, "El motivo de sustitución")


class VoidClinicalDocumentPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str) -> str:
        return _nonblank_required(value, "El motivo de anulación")


class ClinicalDocumentArtifactResponse(BaseModel):
    id: UUID7
    copy_kind: CopyKind
    template_version: str
    status: ArtifactStatus
    content_type: str | None = None
    byte_size: int | None = None
    last_error_code: str | None = None


class ClinicalDocumentResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    patient_id: UUID7
    document_type: DocumentType
    status: DocumentStatus
    appointment_id: UUID7 | None = None
    encounter_id: UUID7 | None = None
    professional_id: UUID7 | None = None
    draft_author_user_id: UUID7
    issued_by_user_id: UUID7 | None = None
    document_number: str | None = None
    issued_at: AwareDatetime | None = None
    issued_date: date | None = None
    issued_time_zone: str | None = None
    general_instructions: str | None = None
    safety_netting_notes: str | None = None
    anticipatory_guidance_notes: str | None = None
    clinical_reason: str | None = None
    procedure_name: str | None = None
    teeth_fdi: list[int] | None = None
    specific_risks: str | None = None
    alternatives_discussed: str | None = None
    header_snapshot: AccountHeaderSnapshot | None = None
    professional_snapshot: ProfessionalSnapshot | None = None
    patient_snapshot: PatientSnapshot | None = None
    schedule_profile: ScheduleProfile | None = None
    guardian_snapshot: GuardianSnapshot | None = None
    vaccination_snapshot: VaccinationSnapshot | None = None
    medical_leave: MedicalLeaveDetailResponse | None = None
    medical_certificate: MedicalCertificateDetailResponse | None = None
    specialist_referral: SpecialistReferralDetailResponse | None = None
    template_version: str
    supersedes_document_id: UUID7 | None = None
    superseded_by_document_id: UUID7 | None = None
    voided_at: AwareDatetime | None = None
    void_reason: str | None = None
    prescription_items: list[PrescriptionItemResponse] = Field(default_factory=list)
    diagnostic_order_items: list[DiagnosticOrderItemResponse] = Field(
        default_factory=list
    )
    artifacts: list[ClinicalDocumentArtifactResponse] = Field(default_factory=list)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int = Field(ge=1)


class ClinicalDocumentHistoryResponse(BaseModel):
    id: UUID7
    document_id: UUID7
    version: int = Field(ge=1)
    event_kind: DocumentEventKind
    actor_user_id: UUID7
    operation_id: UUID7 | None = None
    reason: str | None = None
    occurred_at: AwareDatetime


class QrVerificationResponse(BaseModel):
    """Minimal public QR verification projection (D30 / CD-O09): no patient/clinical data."""

    document_number: str
    document_type: DocumentType
    status: Literal["issued", "superseded", "voided"]
    issued_date: date
    account_display_name: str
    professional_public_name: str


class DocumentGrantCreateRequest(BaseModel):
    operation_id: UUID7
    document_id: UUID7
    actions: list[DocumentGrantAction] = Field(min_length=1)

    model_config = ConfigDict(extra="forbid")


class DocumentGrantIssuedResponse(BaseModel):
    grant_id: UUID7
    secret: str | None = None
    duplicate: bool = False
    actions: list[DocumentGrantAction]
    expires_at: AwareDatetime


class DocumentGrantResponse(BaseModel):
    grant_id: UUID7
    patient_id: UUID7
    document_id: UUID7
    appointment_id: UUID7 | None = None
    actions: list[DocumentGrantAction]
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None = None
    status: Literal["active", "revoked", "expired"]


class PatientClinicalDocumentView(BaseModel):
    """Safe patient projection for granted documents (D30 / CD-O10): no drafts or internal history."""

    id: UUID7
    document_type: DocumentType
    status: Literal["issued", "superseded", "voided"]
    document_number: str
    issued_date: date
    account_display_name: str
    professional_public_name: str
    clinical_reason: str | None = None
    general_instructions: str | None = None
    prescription_items: list[PrescriptionItemResponse] = Field(default_factory=list)
    diagnostic_order_items: list[DiagnosticOrderItemResponse] = Field(
        default_factory=list
    )
    superseded_by_document_id: UUID7 | None = None
    void_reason: str | None = None
    available_copies: list[CopyKind] = Field(default_factory=list)


class ClinicalDocumentQuery(PageQuery):
    patient_id: UUID | None = None
    document_type: DocumentType | None = None
    status: DocumentStatus | None = None
