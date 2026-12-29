import re
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    UUID7,
    AfterValidator,
    AwareDatetime,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from src.api.clinical_records.domain.clinical import ClinicalSourceType
from src.api.clinical_records.domain.icd10 import (
    lookup_icd10_code,
    normalize_icd10_code,
)
from src.core.schema import BaseModel, PageQuery


class ClinicalDateValue:
    @classmethod
    def validate(cls, value: str) -> str:
        match = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", value)
        if match is None:
            raise ValueError("La fecha clínica debe usar YYYY, YYYY-MM o YYYY-MM-DD")

        year, month, day = match.groups()
        date(int(year), int(month or 1), int(day or 1))
        return value


type ClinicalDate = Annotated[str, AfterValidator(ClinicalDateValue.validate)]
type ConditionClinicalStatus = Literal[
    "active", "recurrence", "relapse", "inactive", "remission", "resolved", "unknown"
]
type ConditionVerificationStatus = Literal[
    "unconfirmed",
    "provisional",
    "differential",
    "confirmed",
    "refuted",
    "entered-in-error",
]


def partial_dates_in_order(start: str, end: str) -> bool:
    s = tuple(int(part) for part in start.split("-"))
    e = tuple(int(part) for part in end.split("-"))
    n = min(len(s), len(e))
    return s[:n] <= e[:n]


class ConditionFields(BaseModel):
    name: str = Field(min_length=1)
    icd10_code: str | None = Field(default=None, min_length=3, max_length=5)
    icd10_display: str | None = Field(default=None, min_length=1, max_length=300)
    clinical_status: ConditionClinicalStatus = "active"
    verification_status: ConditionVerificationStatus = "unconfirmed"
    onset_date: ClinicalDate | None = None
    abatement_date: ClinicalDate | None = None
    source_type: ClinicalSourceType = "unknown"
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)


def _check_condition_date_order(model: ConditionFields) -> ConditionFields:
    if (
        model.onset_date is not None
        and model.abatement_date is not None
        and not partial_dates_in_order(model.onset_date, model.abatement_date)
    ):
        raise ValueError("La fecha de remisión no puede ser anterior al inicio")
    return model


class CreatePatientConditionPayload(ConditionFields):
    patient_id: UUID7

    @model_validator(mode="after")
    def check_date_order(self) -> Self:
        _check_condition_date_order(self)
        if self.icd10_code is not None:
            entry = lookup_icd10_code(self.icd10_code)
            if entry is None:
                raise ValueError(
                    "El código CIE-10 no existe en el catálogo ambulatorio"
                )
            self.icd10_code = entry.code
            if self.icd10_display is None:
                self.icd10_display = entry.display
        elif self.icd10_display is not None:
            raise ValueError("icd10_display requiere un icd10_code")
        return self

    @field_validator("verification_status")
    @classmethod
    def no_initial_invalidation(cls, value: ConditionVerificationStatus):
        if value == "entered-in-error":
            raise ValueError("La anulación requiere su acción específica")

        return value


class UpdatePatientConditionPayload(ConditionFields):
    name: str | None = Field(default=None, min_length=1)
    clinical_status: ConditionClinicalStatus | None = None
    verification_status: ConditionVerificationStatus | None = None
    source_type: ClinicalSourceType | None = None

    @model_validator(mode="after")
    def check_date_order(self) -> Self:
        _check_condition_date_order(self)
        return self

    @field_validator("verification_status")
    @classmethod
    def no_invalidation_through_patch(cls, value: ConditionVerificationStatus | None):
        if value == "entered-in-error":
            raise ValueError("La anulación requiere su acción específica")

        return value

    @model_validator(mode="after")
    def present_fields(self):
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")

        for name in ("name", "clinical_status", "verification_status", "source_type"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")

        if "icd10_code" in self.model_fields_set:
            if self.icd10_code is not None:
                if (
                    "icd10_display" in self.model_fields_set
                    and self.icd10_display is None
                ):
                    raise ValueError(
                        "icd10_display no puede ser nulo cuando icd10_code está presente"
                    )
                entry = lookup_icd10_code(self.icd10_code)
                if entry is None:
                    raise ValueError(
                        "El código CIE-10 no existe en el catálogo ambulatorio"
                    )
                self.icd10_code = normalize_icd10_code(entry.code)
            elif (
                "icd10_display" in self.model_fields_set
                and self.icd10_display is not None
            ):
                raise ValueError("icd10_display requiere un icd10_code")

        return self


class InvalidatePatientConditionPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class SetPatientClinicalSectionReviewPayload(BaseModel):
    section: Literal["conditions", "allergies"]
    information_status: Literal["not_asked", "unknown", "none_known", "has_entries"]
    source_type: ClinicalSourceType = "unknown"

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PatientConditionResponse(ConditionFields):
    condition_id: UUID7
    patient_id: UUID7
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class PatientConditionHistoryResponse(ConditionFields):
    condition_id: UUID7
    patient_id: UUID7
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime
    version: int


class ConditionQuery(PageQuery):
    clinical_status: ConditionClinicalStatus | None = None
    verification_status: ConditionVerificationStatus | None = None
    include_entered_in_error: bool = False


class ClinicalSectionReviewResponse(BaseModel):
    patient_id: UUID7
    section: Literal["conditions", "allergies"]
    information_status: Literal[
        "not_recorded", "not_asked", "unknown", "none_known", "has_entries"
    ]
    source_type: ClinicalSourceType | None
    reviewed_by_user_id: UUID7 | None
    reviewed_at: AwareDatetime | None
    active_count: int = Field(ge=0)
    version: int = Field(ge=0)
    created_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None


class ClinicalSectionReviewHistoryResponse(BaseModel):
    patient_id: UUID7
    section: Literal["conditions", "allergies"]
    information_status: Literal["not_asked", "unknown", "none_known", "has_entries"]
    source_type: ClinicalSourceType
    action: Literal["set", "derived"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime
    version: int
