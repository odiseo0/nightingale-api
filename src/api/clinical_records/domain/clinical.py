from datetime import date
from typing import Literal, Self

from pydantic import UUID7, AwareDatetime, ConfigDict, Field, model_validator

from src.api.patients.domain.patients import PatientBirthDateChangeResponse
from src.core.schema import BaseModel, PageQuery

type ClinicalSourceType = Literal[
    "patient", "related_person", "professional", "external_document", "unknown"
]
type SexAtBirth = Literal["male", "female", "other", "unknown"]


class SetPatientSexAtBirthPayload(BaseModel):
    sex_at_birth: SexAtBirth | None
    source_type: ClinicalSourceType = "unknown"

    model_config = ConfigDict(extra="forbid", validate_default=True)


class SetPatientPerinatalProfilePayload(BaseModel):
    gestational_age_weeks: int | None = Field(default=None, strict=True, ge=22, le=44)
    gestational_age_days: int | None = Field(default=None, strict=True, ge=0, le=6)
    birth_weight_g: int | None = Field(default=None, strict=True, ge=200, le=7000)
    source_type: ClinicalSourceType = "unknown"

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def validate_perinatal_fields(self) -> Self:
        perinatal_fields = (
            "gestational_age_weeks",
            "gestational_age_days",
            "birth_weight_g",
        )

        if not any(name in self.model_fields_set for name in perinatal_fields):
            raise ValueError("El perfil perinatal requiere al menos un campo")

        if (
            self.gestational_age_days is not None
            and "gestational_age_weeks" in self.model_fields_set
            and self.gestational_age_weeks is None
        ):
            raise ValueError(
                "Los días de edad gestacional requieren semanas de gestación"
            )

        return self


class ClinicalProfileResponse(BaseModel):
    patient_id: UUID7
    sex_at_birth: SexAtBirth | None
    source_type: ClinicalSourceType | None
    gestational_age_weeks: int | None = None
    gestational_age_days: int | None = None
    birth_weight_g: int | None = None
    version: int = Field(ge=0)
    birth_date: date | None = None
    patient_version: int = Field(ge=1)
    age_years: int | None = Field(default=None, ge=0)
    age_as_of: date
    created_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None


class ClinicalProfileHistoryResponse(BaseModel):
    patient_id: UUID7
    sex_at_birth: SexAtBirth | None
    source_type: ClinicalSourceType
    gestational_age_weeks: int | None = None
    gestational_age_days: int | None = None
    birth_weight_g: int | None = None
    version: int = Field(ge=1)
    action: Literal["set", "set_perinatal"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class ClinicalHistoryQuery(PageQuery):
    after_version: int | None = Field(default=None, ge=0)


__all__ = [
    "ClinicalHistoryQuery",
    "ClinicalProfileHistoryResponse",
    "ClinicalProfileResponse",
    "ClinicalSourceType",
    "PatientBirthDateChangeResponse",
    "SetPatientPerinatalProfilePayload",
    "SetPatientSexAtBirthPayload",
    "SexAtBirth",
]
