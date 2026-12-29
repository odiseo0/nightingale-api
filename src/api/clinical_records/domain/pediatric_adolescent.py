from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_serializer,
    model_validator,
)

from src.api.clinical_records.domain.conditions import ClinicalDate
from src.core.schema import BaseModel
from src.core.schema.http import SerializedInstant

ADOLESCENT_HEADSSS_FIELDS: tuple[str, ...] = (
    "headsss_home",
    "headsss_education",
    "headsss_activities",
    "headsss_drugs",
    "headsss_sexuality",
    "headsss_suicide_mood",
    "headsss_safety",
)

ADOLESCENT_ASSESSMENT_DATA_FIELDS: tuple[str, ...] = (
    "assessed_at",
    "captured_at_local",
    "is_confidential",
    "tanner_breast_genital",
    "tanner_pubic_hair",
    "tanner_testicular_volume_ml",
    "thelarche_age_years",
    "pubarche_age_years",
    "menarche_age_years",
    "last_menstrual_period_date",
    "menstrual_cycle_notes",
    *ADOLESCENT_HEADSSS_FIELDS,
    "summary_notes",
)


def _serialize_age_years(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


class PediatricAdolescentAssessmentFields(BaseModel):
    assessed_at: AwareDatetime
    captured_at_local: AwareDatetime | None = None
    is_confidential: bool = Field(default=True, strict=True)
    tanner_breast_genital: int | None = Field(default=None, ge=1, le=5, strict=True)
    tanner_pubic_hair: int | None = Field(default=None, ge=1, le=5, strict=True)
    tanner_testicular_volume_ml: int | None = Field(
        default=None, ge=1, le=30, strict=True
    )
    thelarche_age_years: Decimal | None = Field(
        default=None,
        ge=Decimal("1.0"),
        le=Decimal("20.0"),
        max_digits=4,
        decimal_places=2,
    )
    pubarche_age_years: Decimal | None = Field(
        default=None,
        ge=Decimal("1.0"),
        le=Decimal("20.0"),
        max_digits=4,
        decimal_places=2,
    )
    menarche_age_years: Decimal | None = Field(
        default=None,
        ge=Decimal("7.0"),
        le=Decimal("20.0"),
        max_digits=4,
        decimal_places=2,
    )
    last_menstrual_period_date: ClinicalDate | None = None
    menstrual_cycle_notes: str | None = Field(
        default=None, min_length=1, max_length=2000
    )
    headsss_home: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_education: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_activities: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_drugs: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_sexuality: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_suicide_mood: str | None = Field(
        default=None, min_length=1, max_length=2000
    )
    headsss_safety: str | None = Field(default=None, min_length=1, max_length=2000)
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)

    model_config = ConfigDict(
        extra="forbid", validate_default=True, allow_inf_nan=False
    )

    @field_serializer(
        "thelarche_age_years",
        "pubarche_age_years",
        "menarche_age_years",
        when_used="unless-none",
    )
    def serialize_decimal_ages(self, value: Decimal) -> int | float | None:
        return _serialize_age_years(value)

    @model_validator(mode="after")
    def check_chronology(self) -> Self:
        if (
            self.thelarche_age_years is not None
            and self.menarche_age_years is not None
            and self.menarche_age_years < self.thelarche_age_years
        ):
            raise ValueError(
                "La edad de menarquia no puede ser anterior a la edad de telarquia"
            )
        return self


class RecordPediatricAdolescentAssessmentPayload(PediatricAdolescentAssessmentFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None


class UpdatePediatricAdolescentAssessmentPayload(BaseModel):
    assessed_at: AwareDatetime | None = None
    captured_at_local: AwareDatetime | None = None
    is_confidential: bool | None = Field(default=None, strict=True)
    tanner_breast_genital: int | None = Field(default=None, ge=1, le=5, strict=True)
    tanner_pubic_hair: int | None = Field(default=None, ge=1, le=5, strict=True)
    tanner_testicular_volume_ml: int | None = Field(
        default=None, ge=1, le=30, strict=True
    )
    thelarche_age_years: Decimal | None = Field(
        default=None,
        ge=Decimal("1.0"),
        le=Decimal("20.0"),
        max_digits=4,
        decimal_places=2,
    )
    pubarche_age_years: Decimal | None = Field(
        default=None,
        ge=Decimal("1.0"),
        le=Decimal("20.0"),
        max_digits=4,
        decimal_places=2,
    )
    menarche_age_years: Decimal | None = Field(
        default=None,
        ge=Decimal("7.0"),
        le=Decimal("20.0"),
        max_digits=4,
        decimal_places=2,
    )
    last_menstrual_period_date: ClinicalDate | None = None
    menstrual_cycle_notes: str | None = Field(
        default=None, min_length=1, max_length=2000
    )
    headsss_home: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_education: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_activities: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_drugs: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_sexuality: str | None = Field(default=None, min_length=1, max_length=2000)
    headsss_suicide_mood: str | None = Field(
        default=None, min_length=1, max_length=2000
    )
    headsss_safety: str | None = Field(default=None, min_length=1, max_length=2000)
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in ("assessed_at", "is_confidential"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        if (
            self.thelarche_age_years is not None
            and self.menarche_age_years is not None
            and self.menarche_age_years < self.thelarche_age_years
        ):
            raise ValueError(
                "La edad de menarquia no puede ser anterior a la edad de telarquia"
            )
        return self


class InvalidatePediatricAdolescentAssessmentPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class PediatricAdolescentAssessmentResponse(PediatricAdolescentAssessmentFields):
    assessment_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    @field_serializer("assessed_at", "created_at", "updated_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    @field_serializer("captured_at_local", when_used="unless-none")
    def serialize_optional_instant(self, value: datetime) -> SerializedInstant | None:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class PediatricAdolescentAssessmentHistoryResponse(PediatricAdolescentAssessmentFields):
    assessment_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime
    version: int

    @field_serializer("assessed_at", "changed_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    @field_serializer("captured_at_local", when_used="unless-none")
    def serialize_optional_instant(self, value: datetime) -> SerializedInstant | None:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
