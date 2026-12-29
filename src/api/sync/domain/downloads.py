from datetime import UTC, date, datetime, timedelta
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    field_serializer,
    field_validator,
    model_validator,
)

from src.api.accounts.domain.accounts import ClinicalSection
from src.api.appointments.domain.appointments import (
    AppointmentBookingReasonResponse,
    AppointmentHistoryProjection,
)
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
from src.api.inventory.domain.items import (
    InventoryBatchResponse,
    InventoryItemResponse,
    InventoryLocationResponse,
    InventorySupplierResponse,
)
from src.api.inventory.domain.movements import InventoryMovementResponse
from src.api.inventory.domain.restock import RestockOrderResponse
from src.api.medications.domain.medications import DeclaredMedicationResponse
from src.api.schedule.domain.schedule import AbsoluteInterval, ScheduleRuleFields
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
from src.api.specialties.domain.periodontogram import (
    DentalPeriodontalChartResponse,
)
from src.api.specialties.domain.records import SpecialtyRecordResponse
from src.api.specialties.domain.templates import SpecialtyTemplateResponse
from src.api.subscriptions.domain.subscriptions import (
    SubscriptionAdminProjection,
    SubscriptionProjection,
)
from src.api.sync.domain import operations as projections
from src.api.sync.domain.operations import OperationState
from src.core.schema import BaseModel
from src.core.schema.http import SerializedInstant

PROJECTION_SCHEMAS: dict[str, type[BaseModel]] = {
    "account": projections.AccountResponse,
    "account_device": projections.AccountDeviceResponse,
    "membership": projections.MemberResponse,
    "invitation": projections.InvitationResponse,
    "professional": projections.ProfessionalResponse,
    "patient_profile": projections.PatientProfileResponse,
    "patient_identifier": projections.PatientIdentifierResponse,
    "contact_person": projections.ContactResponse,
    "patient_contact": projections.RelationshipResponse,
    "service": projections.ServiceResponse,
    "service_price": projections.ServicePriceResponse,
    "service_offer": projections.ServiceOfferResponse,
    "service_offer_price": projections.ServiceOfferPriceResponse,
    "billing_charge": projections.ChargeResponse,
    "billing_payment": projections.BillingPaymentProjection,
    "schedule_rule": projections.ScheduleRuleResponse,
    "schedule_exception": projections.ScheduleExceptionResponse,
    "schedule_block": projections.ScheduleBlockResponse,
    "appointment": projections.AppointmentResponse,
    "appointment_booking_reason": AppointmentBookingReasonResponse,
    "appointment_history": AppointmentHistoryProjection,
    "subscription": SubscriptionProjection,
    "subscription_admin": SubscriptionAdminProjection,
    "patient_clinical_profile": ClinicalProfileResponse,
    "patient_condition": PatientConditionResponse,
    "patient_clinical_section_review": ClinicalSectionReviewResponse,
    "patient_allergy_intolerance": PatientAllergyIntoleranceResponse,
    "clinical_encounter": PatientEncounterResponse,
    "clinical_encounter_addendum": ClinicalEncounterAddendumResponse,
    "encounter_diagnosis": EncounterDiagnosisResponse,
    "patient_note": PatientNoteResponse,
    "patient_measurement": PatientMeasurementResponse,
    "patient_immunization": PatientImmunizationResponse,
    "pediatric_development_assessment": PediatricDevelopmentAssessmentResponse,
    "pediatric_screening": PediatricScreeningResponse,
    "general_physical_exam": GeneralPhysicalExamResponse,
    "pediatric_physical_exam": PediatricPhysicalExamResponse,
    "pediatric_adolescent_assessment": PediatricAdolescentAssessmentResponse,
    "patient_antecedent": PatientAntecedentResponse,
    "declared_medication": DeclaredMedicationResponse,
    "care_plan": CarePlanResponse,
    "care_plan_goal": CarePlanGoalResponse,
    "care_plan_action": CarePlanActionResponse,
    "care_plan_review": CarePlanReviewResponse,
    "diagnostic_report": DiagnosticReportResponse,
    "diagnostic_report_result": DiagnosticReportResultResponse,
    "report_attachment": ReportAttachmentResponse,
    "specialty_template": SpecialtyTemplateResponse,
    "specialty_record": SpecialtyRecordResponse,
    "dental_finding": DentalFindingResponse,
    "dental_treatment": DentalTreatmentResponse,
    "dental_periodontal_chart": DentalPeriodontalChartResponse,
    "dental_session_note": DentalSessionNoteResponse,
    "dental_lab_order": DentalLabOrderResponse,
    "pediatric_dental_preventive_record": PediatricDentalPreventiveResponse,
    "clinical_document": ClinicalDocumentResponse,
    "inventory_location": InventoryLocationResponse,
    "inventory_supplier": InventorySupplierResponse,
    "inventory_item": InventoryItemResponse,
    "inventory_batch": InventoryBatchResponse,
    "inventory_movement": InventoryMovementResponse,
    "inventory_restock_order": RestockOrderResponse,
}

type InventoryProjectionState = (
    InventoryLocationResponse
    | InventorySupplierResponse
    | InventoryItemResponse
    | InventoryBatchResponse
    | InventoryMovementResponse
    | RestockOrderResponse
)


class SyncWindow(AbsoluteInterval):
    appointments_from: date
    appointments_until: date
    time_zone: str = Field(min_length=1)

    @model_validator(mode="after")
    def bounded_window(self) -> Self:
        if not 0 < (self.appointments_until - self.appointments_from).days <= 366:
            raise ValueError("La ventana debe incluir entre 1 y 366 días")

        return self


class SyncPosition(BaseModel):
    contract_version: Literal[1] = 1
    account_id: UUID7
    user_id: UUID7
    device_id: UUID7
    audience: Literal["members", "owner"]
    clinical_sections: list[ClinicalSection] = Field(default_factory=list)
    permission_epoch: int = Field(strict=True, ge=1)
    sequence: int = Field(strict=True, ge=0)
    window: SyncWindow
    issued_at: AwareDatetime
    expires_at: AwareDatetime

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def bounded_lifetime(self) -> Self:
        if not timedelta(0) < self.expires_at - self.issued_at <= timedelta(days=90):
            raise ValueError("El cursor requiere un vencimiento de hasta 90 días")

        return self

    @field_validator("clinical_sections")
    @classmethod
    def unique_clinical_sections(
        cls, value: list[ClinicalSection]
    ) -> list[ClinicalSection]:
        if len(set(value)) != len(value):
            raise ValueError("Las secciones clínicas no admiten duplicados")

        return value


class ChangeQuery(BaseModel):
    cursor: str = Field(min_length=1, max_length=8192)

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class SyncChange(BaseModel):
    entity_type: str
    entity_key: UUID7 | dict[str, UUID7 | str]
    entity_version: int = Field(ge=1)
    change_kind: Literal["upsert", "remove"]
    state: (
        OperationState | AppointmentHistoryProjection | InventoryProjectionState | None
    )

    @field_validator("state", mode="wrap")
    @classmethod
    def _validate_state_by_entity_type(
        cls,
        value: object,
        handler: ValidatorFunctionWrapHandler,
        info: ValidationInfo,
    ) -> object:
        if value is None:
            return None

        entity_type = info.data.get("entity_type")
        schema = (
            PROJECTION_SCHEMAS.get(entity_type)
            if isinstance(entity_type, str)
            else None
        )

        if schema is None:
            raise ValueError("El estado no corresponde al tipo de entidad")

        if isinstance(value, schema):
            return value

        return schema.model_validate(value)

    @model_validator(mode="after")
    def state_matches_kind(self) -> Self:
        if (self.change_kind == "remove") != (self.state is None):
            raise ValueError("La retirada no contiene estado")

        schema = PROJECTION_SCHEMAS.get(self.entity_type)

        if (
            schema is None
            or self.state is not None
            and not isinstance(self.state, schema)
        ):
            raise ValueError("El estado no corresponde al tipo de entidad")

        return self


class ChangeGroup(BaseModel):
    group_id: UUID7
    operation_id: UUID7
    changes: list[SyncChange]
    accepted_at: AwareDatetime

    @field_serializer("accepted_at", when_used="json")
    def utc_acceptance(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ChangePage(BaseModel):
    groups: list[ChangeGroup]
    next_cursor: str
    has_more: bool


class SnapshotRequest(BaseModel):
    appointments_from: date | None = None
    appointments_until: date | None = None
    include_clinical: bool = Field(default=False, strict=True)

    model_config = ConfigDict(extra="forbid")

    @field_validator("appointments_from", "appointments_until", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> str | date | None:
        if value is None:
            raise ValueError("Una fecha presente no puede ser nula")

        return ScheduleRuleFields.calendar_date(value)

    @model_validator(mode="after")
    def bounded_dates(self) -> Self:
        if (
            self.appointments_from is not None
            and self.appointments_until is not None
            and not (0 < (self.appointments_until - self.appointments_from).days <= 366)
        ):
            raise ValueError("La ventana debe incluir entre 1 y 366 días")

        return self


class SnapshotResponse(BaseModel):
    snapshot_id: UUID7
    account_id: UUID7
    contract_version: Literal[1] = 1
    model_revision: str
    window: SyncWindow
    base_cursor: str
    expires_at: AwareDatetime
    item_count: int = Field(ge=0)
    clinical_sections: list[ClinicalSection] = Field(default_factory=list)

    @field_serializer("expires_at", when_used="json")
    def utc_expiry(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class SyncItem(BaseModel):
    entity_type: str
    entity_key: UUID7 | dict[str, UUID7 | str]
    entity_version: int = Field(ge=1)
    state: OperationState | AppointmentHistoryProjection | InventoryProjectionState

    @field_validator("state", mode="wrap")
    @classmethod
    def _validate_state_by_entity_type(
        cls,
        value: object,
        handler: ValidatorFunctionWrapHandler,
        info: ValidationInfo,
    ) -> object:
        entity_type = info.data.get("entity_type")
        schema = (
            PROJECTION_SCHEMAS.get(entity_type)
            if isinstance(entity_type, str)
            else None
        )

        if schema is None or value is None:
            raise ValueError("El estado no corresponde al tipo de entidad")

        if isinstance(value, schema):
            return value

        return schema.model_validate(value)

    @model_validator(mode="after")
    def typed_state(self) -> Self:
        schema = PROJECTION_SCHEMAS.get(self.entity_type)

        if schema is None or not isinstance(self.state, schema):
            raise ValueError("El estado no corresponde al tipo de entidad")

        return self
