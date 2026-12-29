from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from src.api.patients.domain.patients import PatientBirthDateChangeResponse
from src.core.schema import BaseModel, PageQuery

type ClinicalSourceType = Literal[
    "patient", "related_person", "professional", "external_document", "unknown"
]
type SexAtBirth = Literal["male", "female", "other", "unknown"]
type DeliveryMode = Literal["vaginal", "cesarean", "assisted", "unknown"]
type BloodTypeRh = Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "unknown"]

PERINATAL_FIELD_NAMES: tuple[str, ...] = (
    "gestational_age_weeks",
    "gestational_age_days",
    "birth_weight_g",
    "delivery_mode",
    "apgar_1min",
    "apgar_5min",
    "birth_length_cm",
    "birth_head_circumference_cm",
    "blood_type_rh",
    "prenatal_visits_count",
    "prenatal_complications_note",
    "perinatal_complications_note",
    "nicu_stay_days",
    "neonatal_jaundice",
)


class SetPatientSexAtBirthPayload(BaseModel):
    sex_at_birth: SexAtBirth | None
    source_type: ClinicalSourceType = "unknown"

    model_config = ConfigDict(extra="forbid", validate_default=True)


class SetPatientPerinatalProfilePayload(BaseModel):
    gestational_age_weeks: int | None = Field(default=None, strict=True, ge=22, le=44)
    gestational_age_days: int | None = Field(default=None, strict=True, ge=0, le=6)
    birth_weight_g: int | None = Field(default=None, strict=True, ge=200, le=7000)
    delivery_mode: DeliveryMode | None = None
    apgar_1min: int | None = Field(
        default=None, alias="apgar1min", strict=True, ge=0, le=10
    )
    apgar_5min: int | None = Field(
        default=None, alias="apgar5min", strict=True, ge=0, le=10
    )
    birth_length_cm: Decimal | None = Field(
        default=None, ge=Decimal(20), le=Decimal(70), max_digits=5, decimal_places=2
    )
    birth_head_circumference_cm: Decimal | None = Field(
        default=None, ge=Decimal(15), le=Decimal(55), max_digits=5, decimal_places=2
    )
    blood_type_rh: BloodTypeRh | None = None
    prenatal_visits_count: int | None = Field(default=None, strict=True, ge=0, le=40)
    prenatal_complications_note: str | None = Field(default=None, min_length=1)
    perinatal_complications_note: str | None = Field(default=None, min_length=1)
    nicu_stay_days: int | None = Field(default=None, strict=True, ge=0, le=365)
    neonatal_jaundice: bool | None = Field(default=None, strict=True)
    source_type: ClinicalSourceType = "unknown"

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("birth_length_cm", "birth_head_circumference_cm", mode="before")
    @classmethod
    def reject_bool_decimal(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Se requiere un valor numérico")  # noqa: TRY004

        return value

    @model_validator(mode="after")
    def validate_perinatal_fields(self) -> Self:
        if not any(name in self.model_fields_set for name in PERINATAL_FIELD_NAMES):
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


class _PerinatalProfileFields(BaseModel):
    gestational_age_weeks: int | None = None
    gestational_age_days: int | None = None
    birth_weight_g: int | None = None
    delivery_mode: DeliveryMode | None = None
    apgar_1min: int | None = Field(default=None, alias="apgar1min")
    apgar_5min: int | None = Field(default=None, alias="apgar5min")
    birth_length_cm: Decimal | None = None
    birth_head_circumference_cm: Decimal | None = None
    blood_type_rh: BloodTypeRh | None = None
    prenatal_visits_count: int | None = None
    prenatal_complications_note: str | None = None
    perinatal_complications_note: str | None = None
    nicu_stay_days: int | None = None
    neonatal_jaundice: bool | None = None


class ClinicalProfileResponse(_PerinatalProfileFields):
    patient_id: UUID7
    sex_at_birth: SexAtBirth | None
    source_type: ClinicalSourceType | None
    version: int = Field(ge=0)
    birth_date: date | None = None
    patient_version: int = Field(ge=1)
    age_years: int | None = Field(default=None, ge=0)
    age_as_of: date
    created_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None


class ClinicalProfileHistoryResponse(_PerinatalProfileFields):
    patient_id: UUID7
    sex_at_birth: SexAtBirth | None
    source_type: ClinicalSourceType
    version: int = Field(ge=1)
    action: Literal["set", "set_perinatal"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class ClinicalHistoryQuery(PageQuery):
    after_version: int | None = Field(default=None, ge=0)


__all__ = [
    "PERINATAL_FIELD_NAMES",
    "BloodTypeRh",
    "ClinicalHistoryQuery",
    "ClinicalProfileHistoryResponse",
    "ClinicalProfileResponse",
    "ClinicalSourceType",
    "DeliveryMode",
    "PatientBirthDateChangeResponse",
    "SetPatientPerinatalProfilePayload",
    "SetPatientSexAtBirthPayload",
    "SexAtBirth",
]
