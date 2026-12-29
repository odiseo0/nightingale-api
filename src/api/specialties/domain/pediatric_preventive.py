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

from src.api.clinical_records.domain.conditions import ClinicalDate
from src.api.specialties.domain.odontogram import ToothFdi
from src.core.schema import BaseModel, PageQuery

CariesRiskLevel = Literal["low", "moderate", "high"]
EruptionStage = Literal["pre_eruption", "primary", "mixed", "permanent"]
AgeGuidanceBand = Literal["0_12m", "1_3y", "3_6y", "6_12y", "12_18y"]


def _valid_primary_fdi(value: int) -> bool:
    quadrant = value // 10
    tooth = value % 10
    return 5 <= quadrant <= 8 and 1 <= tooth <= 5


def _validate_primary_fdi(value: int) -> int:
    if not _valid_primary_fdi(value):
        raise ValueError("La pieza temporal debe usar numeración FDI válida (51–85)")
    return value


PrimaryToothFdi = Annotated[int, AfterValidator(_validate_primary_fdi)]


def _unique_fdi_optional_list(values: list[int]) -> list[int]:
    if len(values) != len(set(values)):
        raise ValueError("No se permiten piezas FDI duplicadas")
    return values


class PediatricDentalPreventiveFields(BaseModel):
    recorded_at: AwareDatetime
    captured_at_local: AwareDatetime | None = None
    caries_risk_level: CariesRiskLevel
    fluoride_varnish_applied: bool = False
    fluoride_varnish_product: str | None = Field(default=None, min_length=1)
    fluoride_next_due_date: ClinicalDate | None = None
    sealant_teeth_fdi: list[ToothFdi] = Field(default_factory=list)
    eruption_stage: EruptionStage
    erupting_teeth_fdi: list[ToothFdi] = Field(default_factory=list)
    exfoliating_teeth_fdi: list[PrimaryToothFdi] = Field(default_factory=list)
    hygiene_guidance_given: bool = False
    diet_counseling_given: bool = False
    age_guidance_band: AgeGuidanceBand | None = None
    notes: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("sealant_teeth_fdi", "erupting_teeth_fdi", "exfoliating_teeth_fdi")
    @classmethod
    def check_unique_fdi(cls, value: list[int]) -> list[int]:
        return _unique_fdi_optional_list(value)

    @model_validator(mode="after")
    def check_fluoride_coherence(self) -> Self:
        if (
            self.fluoride_varnish_product is not None
            and not self.fluoride_varnish_applied
        ):
            raise ValueError(
                "fluorideVarnishProduct requiere fluorideVarnishApplied en true"
            )
        return self


class RecordPediatricDentalPreventivePayload(PediatricDentalPreventiveFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None


class UpdatePediatricDentalPreventivePayload(BaseModel):
    recorded_at: AwareDatetime | None = None
    captured_at_local: AwareDatetime | None = None
    caries_risk_level: CariesRiskLevel | None = None
    fluoride_varnish_applied: bool | None = None
    fluoride_varnish_product: str | None = Field(default=None, min_length=1)
    fluoride_next_due_date: ClinicalDate | None = None
    sealant_teeth_fdi: list[ToothFdi] | None = None
    eruption_stage: EruptionStage | None = None
    erupting_teeth_fdi: list[ToothFdi] | None = None
    exfoliating_teeth_fdi: list[PrimaryToothFdi] | None = None
    hygiene_guidance_given: bool | None = None
    diet_counseling_given: bool | None = None
    age_guidance_band: AgeGuidanceBand | None = None
    notes: str | None = Field(default=None, min_length=1)
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("sealant_teeth_fdi", "erupting_teeth_fdi", "exfoliating_teeth_fdi")
    @classmethod
    def check_unique_fdi(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        return _unique_fdi_optional_list(value)

    @model_validator(mode="after")
    def check_update(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("La actualización debe indicar al menos un campo")
        for non_null_field in (
            "recorded_at",
            "caries_risk_level",
            "fluoride_varnish_applied",
            "sealant_teeth_fdi",
            "eruption_stage",
            "erupting_teeth_fdi",
            "exfoliating_teeth_fdi",
            "hygiene_guidance_given",
            "diet_counseling_given",
        ):
            if (
                non_null_field in self.model_fields_set
                and getattr(self, non_null_field) is None
            ):
                raise ValueError("Un campo obligatorio presente no puede ser nulo")
        if (
            self.fluoride_varnish_applied is False
            and self.fluoride_varnish_product is not None
        ):
            raise ValueError(
                "fluorideVarnishProduct requiere fluorideVarnishApplied en true"
            )
        return self


class InvalidatePediatricDentalPreventivePayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PediatricDentalPreventiveQuery(PageQuery):
    caries_risk_level: CariesRiskLevel | None = None
    eruption_stage: EruptionStage | None = None
    record_status: Literal["valid", "entered-in-error"] | None = None

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PediatricDentalPreventiveResponse(PediatricDentalPreventiveFields):
    record_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None = None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PediatricDentalPreventiveHistoryResponse(PediatricDentalPreventiveResponse):
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime

    model_config = ConfigDict(extra="forbid", validate_default=True)
