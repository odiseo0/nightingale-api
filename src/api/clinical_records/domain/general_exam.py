from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_serializer,
    model_validator,
)

from src.core.schema import BaseModel, PageQuery
from src.core.schema.http import SerializedInstant

type GeneralSystemExamStatus = Literal["not_examined", "normal", "abnormal"]

GENERAL_EXAM_SYSTEMS: tuple[str, ...] = (
    "general_appearance",
    "head_ent",
    "neck_thyroid",
    "cardiopulmonary",
    "abdomen",
    "genitourinary",
    "musculoskeletal_extremities",
    "neurological_skin",
)

GENERAL_EXAM_NON_NULL_FIELDS: tuple[str, ...] = (
    "examined_at",
    *(f"{system}_status" for system in GENERAL_EXAM_SYSTEMS),
)


def first_invalid_general_not_examined_system(
    status_for: Callable[[str], str | None],
    note_for: Callable[[str], str | None],
) -> str | None:
    """Return the first system with a non-null note while marked 'not_examined'."""
    for system in GENERAL_EXAM_SYSTEMS:
        if status_for(system) == "not_examined" and note_for(system) is not None:
            return system
    return None


class GeneralPhysicalExamFields(BaseModel):
    examined_at: AwareDatetime
    captured_at_local: AwareDatetime | None = None
    general_appearance_status: GeneralSystemExamStatus = "not_examined"
    general_appearance_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    head_ent_status: GeneralSystemExamStatus = "not_examined"
    head_ent_note: str | None = Field(default=None, min_length=1, max_length=1000)
    neck_thyroid_status: GeneralSystemExamStatus = "not_examined"
    neck_thyroid_note: str | None = Field(default=None, min_length=1, max_length=1000)
    cardiopulmonary_status: GeneralSystemExamStatus = "not_examined"
    cardiopulmonary_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    abdomen_status: GeneralSystemExamStatus = "not_examined"
    abdomen_note: str | None = Field(default=None, min_length=1, max_length=1000)
    genitourinary_status: GeneralSystemExamStatus = "not_examined"
    genitourinary_note: str | None = Field(default=None, min_length=1, max_length=1000)
    musculoskeletal_extremities_status: GeneralSystemExamStatus = "not_examined"
    musculoskeletal_extremities_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    neurological_skin_status: GeneralSystemExamStatus = "not_examined"
    neurological_skin_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def notes_require_examined_system(self) -> Self:
        bad = first_invalid_general_not_examined_system(
            lambda system: getattr(self, f"{system}_status"),
            lambda system: getattr(self, f"{system}_note"),
        )
        if bad is not None:
            raise ValueError(
                f"No se permite nota en '{bad}' cuando su estado es 'not_examined'"
            )
        return self


class CaptureGeneralPhysicalExamPayload(GeneralPhysicalExamFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None


class UpdateGeneralPhysicalExamPayload(BaseModel):
    examined_at: AwareDatetime | None = None
    captured_at_local: AwareDatetime | None = None
    general_appearance_status: GeneralSystemExamStatus | None = None
    general_appearance_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    head_ent_status: GeneralSystemExamStatus | None = None
    head_ent_note: str | None = Field(default=None, min_length=1, max_length=1000)
    neck_thyroid_status: GeneralSystemExamStatus | None = None
    neck_thyroid_note: str | None = Field(default=None, min_length=1, max_length=1000)
    cardiopulmonary_status: GeneralSystemExamStatus | None = None
    cardiopulmonary_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    abdomen_status: GeneralSystemExamStatus | None = None
    abdomen_note: str | None = Field(default=None, min_length=1, max_length=1000)
    genitourinary_status: GeneralSystemExamStatus | None = None
    genitourinary_note: str | None = Field(default=None, min_length=1, max_length=1000)
    musculoskeletal_extremities_status: GeneralSystemExamStatus | None = None
    musculoskeletal_extremities_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    neurological_skin_status: GeneralSystemExamStatus | None = None
    neurological_skin_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in GENERAL_EXAM_NON_NULL_FIELDS:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        bad = first_invalid_general_not_examined_system(
            lambda system: getattr(self, f"{system}_status"),
            lambda system: getattr(self, f"{system}_note"),
        )
        if bad is not None:
            raise ValueError(
                f"No se permite nota en '{bad}' cuando su estado es 'not_examined'"
            )
        return self


class InvalidateGeneralPhysicalExamPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class GeneralPhysicalExamResponse(GeneralPhysicalExamFields):
    exam_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    @field_serializer("examined_at", "created_at", "updated_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    @field_serializer("captured_at_local", when_used="unless-none")
    def serialize_optional_instant(self, value: datetime) -> SerializedInstant | None:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class GeneralPhysicalExamHistoryResponse(GeneralPhysicalExamFields):
    exam_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime
    version: int

    @field_serializer("examined_at", "changed_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    @field_serializer("captured_at_local", when_used="unless-none")
    def serialize_optional_instant(self, value: datetime) -> SerializedInstant | None:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class GeneralPhysicalExamQuery(PageQuery):
    encounter_id: UUID7 | None = None
    include_invalidated: bool = False
