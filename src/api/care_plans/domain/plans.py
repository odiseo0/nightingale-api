import calendar
from datetime import date
from typing import Literal, Self

from pydantic import UUID7, AwareDatetime, ConfigDict, Field, model_validator

from src.api.clinical_records.domain.conditions import ClinicalDate
from src.core.schema import BaseModel, PageQuery

PlanStatus = Literal["active", "suspended", "closed", "cancelled"]
TreatmentPhase = Literal[
    "1_urgency",
    "2_hygienic_periodontal",
    "3_restorative_endodontic",
    "4_rehabilitation_prosthetic_orthodontic",
    "5_maintenance",
]
ClinicalLifecycleStatus = Literal[
    "proposed",
    "approved",
    "in_progress_provisional",
    "completed",
    "interrupted",
]
AlternativeLabel = Literal["plan_a", "plan_b", "plan_c"]
MeasurementKind = Literal[
    "weight",
    "temperature",
    "oxygen_saturation",
    "heart_rate",
    "blood_pressure",
    "length",
    "height",
    "head_circumference",
    "respiratory_rate",
    "mid_upper_arm_circumference",
    "abdominal_circumference",
    "thoracic_circumference",
    "anterior_fontanelle",
]


def _due_date_end(value: str) -> date:
    parts = [int(part) for part in value.split("-")]
    if len(parts) == 1:
        return date(parts[0], 12, 31)
    if len(parts) == 2:
        last_day = calendar.monthrange(parts[0], parts[1])[1]
        return date(parts[0], parts[1], last_day)
    return date(parts[0], parts[1], parts[2])


def is_provisional_overdue(
    clinical_lifecycle_status: str | None,
    provisional_due_date: str | None,
    today: date | None,
) -> bool:
    if (
        today is None
        or clinical_lifecycle_status != "in_progress_provisional"
        or provisional_due_date is None
    ):
        return False
    return _due_date_end(provisional_due_date) < today


class CarePlanFields(BaseModel):
    title: str = Field(min_length=1)
    purpose: str | None = Field(default=None, min_length=1)
    start_date: ClinicalDate | None = None
    expected_end_date: ClinicalDate | None = None
    captured_at_local: AwareDatetime | None = None
    treatment_phase: TreatmentPhase | None = None
    clinical_lifecycle_status: ClinicalLifecycleStatus | None = None
    alternative_group_id: UUID7 | None = None
    alternative_label: AlternativeLabel | None = None
    is_selected_alternative: bool | None = None
    provisional_due_date: ClinicalDate | None = None

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def period_order(self) -> Self:
        if self.start_date is not None and self.expected_end_date is not None:
            if self.expected_end_date < self.start_date:
                raise ValueError("El fin previsto no puede preceder al inicio")

        if (
            self.provisional_due_date is not None
            and self.clinical_lifecycle_status is not None
            and self.clinical_lifecycle_status != "in_progress_provisional"
        ):
            raise ValueError(
                "La fecha límite provisional exige estado in_progress_provisional"
            )

        return self


class CreatePatientCarePlanPayload(CarePlanFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None
    condition_id: UUID7 | None = None

    @model_validator(mode="after")
    def require_alternative_group(self) -> Self:
        if (
            self.alternative_label is not None
            or self.is_selected_alternative is not None
        ) and self.alternative_group_id is None:
            raise ValueError(
                "Las alternativas Plan A/B/C requieren alternativeGroupId"
            )
        return self


class UpdatePatientCarePlanPayload(CarePlanFields):
    title: str | None = Field(default=None, min_length=1)
    purpose: str | None = Field(default=None, min_length=1)
    start_date: ClinicalDate | None = None
    expected_end_date: ClinicalDate | None = None
    plan_status: PlanStatus | None = None
    status_reason: str | None = Field(default=None, min_length=1)
    correction_reason: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")

        for name in ("title", "plan_status"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")

        if (
            "alternative_group_id" in self.model_fields_set
            and self.alternative_group_id is None
            and (
                self.alternative_label is not None
                or self.is_selected_alternative is not None
            )
        ):
            raise ValueError(
                "Las alternativas Plan A/B/C requieren alternativeGroupId"
            )

        if (
            self.plan_status is not None
            and self.plan_status != "active"
            and "status_reason" not in self.model_fields_set
        ):
            raise ValueError("El cambio de estado requiere motivo")

        return self


class InvalidatePatientCarePlanPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class CarePlanResponse(CarePlanFields):
    plan_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    condition_id: UUID7 | None
    plan_status: PlanStatus
    status_reason: str | None
    is_provisional_overdue: bool = False
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class CarePlanHistoryResponse(CarePlanResponse):
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class CarePlanQuery(PageQuery):
    plan_status: PlanStatus | None = None
    record_status: Literal["valid", "entered-in-error"] | None = None
    treatment_phase: TreatmentPhase | None = None
    clinical_lifecycle_status: ClinicalLifecycleStatus | None = None
    alternative_group_id: UUID7 | None = None
    only_overdue_provisionals: bool = False


__all__ = [
    "AlternativeLabel",
    "CarePlanFields",
    "CarePlanHistoryResponse",
    "CarePlanQuery",
    "CarePlanResponse",
    "ClinicalLifecycleStatus",
    "CreatePatientCarePlanPayload",
    "InvalidatePatientCarePlanPayload",
    "MeasurementKind",
    "PlanStatus",
    "TreatmentPhase",
    "UpdatePatientCarePlanPayload",
    "is_provisional_overdue",
]
