from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_serializer,
    field_validator,
    model_validator,
)

from src.core.schema import BaseModel, PageQuery
from src.core.schema.http import SerializedInstant

type SphereStatus = Literal["expected", "monitor", "concern", "not_evaluated"]
type ScreeningInstrumentCode = Literal[
    "mchat_rf",
    "asq3",
    "phq9a",
    "epds",
    "newborn_metabolic",
    "newborn_hearing",
    "newborn_pulse_ox",
    "red_reflex",
    "visual_acuity",
    "audiometry",
    "hemoglobin_12m",
    "rop_screening",
    "headsss",
    "denver_ii",
    "peds",
]


def _validate_milestone_code_list(values: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        code = raw.strip()
        if not code or len(code) > 64:
            raise ValueError("Cada código de hito debe tener entre 1 y 64 caracteres")
        if code in seen:
            raise ValueError("Los códigos de hitos no admiten duplicados")
        seen.add(code)
        normalized.append(code)
    return normalized


type ScreeningRiskBand = Literal[
    "low", "medium", "high", "pass", "refer", "not_applicable"
]

_INSTRUMENT_MAX_SCORES: dict[str, Decimal] = {
    "mchat_rf": Decimal(20),
    "asq3": Decimal(300),
    "phq9a": Decimal(27),
    "epds": Decimal(30),
    "newborn_pulse_ox": Decimal(100),
    "hemoglobin_12m": Decimal(30),
}

_INTEGER_SCORE_INSTRUMENTS: frozenset[str] = frozenset(
    {"mchat_rf", "asq3", "phq9a", "epds"}
)

ASQ3_DOMAIN_SCORE_FIELDS: tuple[str, ...] = (
    "asq3_communication_score",
    "asq3_gross_motor_score",
    "asq3_fine_motor_score",
    "asq3_problem_solving_score",
    "asq3_personal_social_score",
)


def screening_score_valid(
    instrument_code: ScreeningInstrumentCode, raw_score: Decimal | None
) -> bool:
    if raw_score is None:
        return True
    if instrument_code in _INTEGER_SCORE_INSTRUMENTS and raw_score % 1 != 0:
        return False
    max_score = _INSTRUMENT_MAX_SCORES.get(instrument_code)
    return max_score is None or raw_score <= max_score


def screening_risk_band_valid(
    instrument_code: ScreeningInstrumentCode,
    raw_score: Decimal | None,
    risk_band: ScreeningRiskBand,
) -> bool:
    if instrument_code == "mchat_rf":
        if risk_band not in ("low", "medium", "high"):
            return False
        if raw_score is None:
            return True
        if raw_score <= Decimal(2):
            return risk_band == "low"
        if raw_score <= Decimal(7):
            return risk_band == "medium"
        return risk_band == "high"
    if instrument_code == "phq9a":
        if risk_band not in ("low", "medium", "high", "pass", "refer"):
            return False
        if raw_score is None:
            return True
        # D57 (O4): positive item 9 (self-harm/suicidal ideation) allows escalation
        # to "high" or "refer" regardless of total raw_score.
        if risk_band in ("high", "refer"):
            return True
        if risk_band in ("low", "medium"):
            if raw_score <= Decimal(4):
                return risk_band == "low"
            if raw_score <= Decimal(14):
                return risk_band == "medium"
            return False
        return raw_score < Decimal(10)
    if instrument_code == "epds":
        if risk_band not in ("low", "medium", "high", "pass", "refer"):
            return False
        if raw_score is None:
            return True
        # D57 (O4): positive item 10 (self-harm ideation) allows escalation
        # to "high" or "refer" regardless of total raw_score.
        if risk_band in ("high", "refer"):
            return True
        if risk_band in ("low", "medium"):
            if raw_score <= Decimal(9):
                return risk_band == "low"
            if raw_score <= Decimal(12):
                return risk_band == "medium"
            return False
        return raw_score < Decimal(10)
    return True


class PediatricQuery(PageQuery):
    include_invalidated: bool = False


class PediatricDevelopmentFields(BaseModel):
    assessed_at: AwareDatetime
    age_months_at_assessment: StrictInt = Field(ge=0, le=240)
    gross_motor_status: SphereStatus
    fine_motor_status: SphereStatus
    language_hearing_status: SphereStatus
    social_adaptive_status: SphereStatus
    regression_detected: StrictBool = False
    regression_notes: str | None = Field(default=None, min_length=1, max_length=1000)
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)
    milestones_achieved_codes: list[str] = Field(default_factory=list, max_length=200)
    milestones_pending_codes: list[str] = Field(default_factory=list, max_length=200)
    executive_function_notes: str | None = Field(
        default=None, min_length=1, max_length=2000
    )

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("milestones_achieved_codes", "milestones_pending_codes")
    @classmethod
    def check_milestone_codes(cls, value: list[str]) -> list[str]:
        return _validate_milestone_code_list(value)

    @model_validator(mode="after")
    def disjoint_milestones(self) -> Self:
        if set(self.milestones_achieved_codes) & set(self.milestones_pending_codes):
            raise ValueError(
                "Un mismo hito no puede figurar como logrado y pendiente a la vez"
            )
        return self


class RecordPediatricDevelopmentAssessmentPayload(PediatricDevelopmentFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None


class UpdatePediatricDevelopmentAssessmentPayload(BaseModel):
    assessed_at: AwareDatetime | None = None
    age_months_at_assessment: StrictInt | None = Field(default=None, ge=0, le=240)
    gross_motor_status: SphereStatus | None = None
    fine_motor_status: SphereStatus | None = None
    language_hearing_status: SphereStatus | None = None
    social_adaptive_status: SphereStatus | None = None
    regression_detected: StrictBool | None = None
    regression_notes: str | None = Field(default=None, min_length=1, max_length=1000)
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)
    milestones_achieved_codes: list[str] | None = Field(default=None, max_length=200)
    milestones_pending_codes: list[str] | None = Field(default=None, max_length=200)
    executive_function_notes: str | None = Field(
        default=None, min_length=1, max_length=2000
    )
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("milestones_achieved_codes", "milestones_pending_codes")
    @classmethod
    def check_milestone_codes(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _validate_milestone_code_list(value)

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in (
            "assessed_at",
            "age_months_at_assessment",
            "gross_motor_status",
            "fine_motor_status",
            "language_hearing_status",
            "social_adaptive_status",
            "regression_detected",
            "milestones_achieved_codes",
            "milestones_pending_codes",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        if (
            self.milestones_achieved_codes is not None
            and self.milestones_pending_codes is not None
            and set(self.milestones_achieved_codes) & set(self.milestones_pending_codes)
        ):
            raise ValueError(
                "Un mismo hito no puede figurar como logrado y pendiente a la vez"
            )
        return self


class InvalidatePediatricDevelopmentAssessmentPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class PediatricDevelopmentAssessmentResponse(PediatricDevelopmentFields):
    assessment_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    red_flag_signal: str | None = None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    @field_serializer("assessed_at", "created_at", "updated_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class PediatricDevelopmentAssessmentHistoryResponse(PediatricDevelopmentFields):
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


class PediatricScreeningFields(BaseModel):
    instrument_code: ScreeningInstrumentCode
    screened_at: AwareDatetime
    raw_score: Decimal | None = Field(
        default=None, ge=0, le=Decimal("9999.99"), decimal_places=2, allow_inf_nan=False
    )
    risk_band: ScreeningRiskBand
    self_harm_ideation_positive: StrictBool | None = None
    asq3_communication_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_gross_motor_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_fine_motor_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_problem_solving_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_personal_social_score: StrictInt | None = Field(default=None, ge=0, le=60)
    domain_summary: str | None = Field(default=None, min_length=1, max_length=1000)
    follow_up_note: str | None = Field(default=None, min_length=1, max_length=1000)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def check_score_bounds(self) -> Self:
        if not screening_score_valid(self.instrument_code, self.raw_score):
            if (
                self.raw_score is not None
                and self.instrument_code in _INTEGER_SCORE_INSTRUMENTS
                and self.raw_score % 1 != 0
            ):
                raise ValueError(
                    f"El puntaje de {self.instrument_code} debe ser un número entero"
                )
            max_score = _INSTRUMENT_MAX_SCORES.get(self.instrument_code)
            raise ValueError(
                f"El puntaje de {self.instrument_code} no puede exceder {max_score}"
            )
        if (
            self.self_harm_ideation_positive is not None
            and self.instrument_code
            not in (
                "phq9a",
                "epds",
            )
        ):
            raise ValueError(
                "selfHarmIdeationPositive solo aplica a los instrumentos phq9a y epds"
            )
        if self.instrument_code != "asq3" and any(
            getattr(self, name) is not None for name in ASQ3_DOMAIN_SCORE_FIELDS
        ):
            raise ValueError(
                "Los sub-puntajes ASQ-3 solo aplican cuando instrumentCode es 'asq3'"
            )
        if not screening_risk_band_valid(
            self.instrument_code, self.raw_score, self.risk_band
        ):
            raise ValueError(
                f"La banda de riesgo '{self.risk_band}' no coincide con el puntaje para {self.instrument_code}"
            )
        return self


class RecordPediatricScreeningPayload(PediatricScreeningFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None


class UpdatePediatricScreeningPayload(BaseModel):
    instrument_code: ScreeningInstrumentCode | None = None
    screened_at: AwareDatetime | None = None
    raw_score: Decimal | None = Field(
        default=None, ge=0, le=Decimal("9999.99"), decimal_places=2, allow_inf_nan=False
    )
    risk_band: ScreeningRiskBand | None = None
    self_harm_ideation_positive: StrictBool | None = None
    asq3_communication_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_gross_motor_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_fine_motor_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_problem_solving_score: StrictInt | None = Field(default=None, ge=0, le=60)
    asq3_personal_social_score: StrictInt | None = Field(default=None, ge=0, le=60)
    domain_summary: str | None = Field(default=None, min_length=1, max_length=1000)
    follow_up_note: str | None = Field(default=None, min_length=1, max_length=1000)
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in ("instrument_code", "screened_at", "risk_band"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        if (
            self.instrument_code is not None
            and self.raw_score is not None
            and not screening_score_valid(self.instrument_code, self.raw_score)
        ):
            if (
                self.instrument_code in _INTEGER_SCORE_INSTRUMENTS
                and self.raw_score % 1 != 0
            ):
                raise ValueError(
                    f"El puntaje de {self.instrument_code} debe ser un número entero"
                )
            max_score = _INSTRUMENT_MAX_SCORES.get(self.instrument_code)
            raise ValueError(
                f"El puntaje de {self.instrument_code} no puede exceder {max_score}"
            )
        if (
            self.instrument_code is not None
            and self.self_harm_ideation_positive is not None
            and self.instrument_code not in ("phq9a", "epds")
        ):
            raise ValueError(
                "selfHarmIdeationPositive solo aplica a los instrumentos phq9a y epds"
            )
        if (
            self.instrument_code is not None
            and self.instrument_code != "asq3"
            and any(
                getattr(self, name) is not None for name in ASQ3_DOMAIN_SCORE_FIELDS
            )
        ):
            raise ValueError(
                "Los sub-puntajes ASQ-3 solo aplican cuando instrumentCode es 'asq3'"
            )
        if (
            self.instrument_code is not None
            and self.risk_band is not None
            and not screening_risk_band_valid(
                self.instrument_code, self.raw_score, self.risk_band
            )
        ):
            raise ValueError(
                f"La banda de riesgo '{self.risk_band}' no coincide con el puntaje para {self.instrument_code}"
            )
        return self


class InvalidatePediatricScreeningPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class PediatricScreeningResponse(PediatricScreeningFields):
    screening_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    @field_serializer("screened_at", "created_at", "updated_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class PediatricScreeningHistoryResponse(PediatricScreeningFields):
    screening_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime
    version: int

    @field_serializer("screened_at", "changed_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
