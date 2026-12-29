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

from src.core.schema import BaseModel
from src.core.schema.http import SerializedInstant

type PhysicalExamAgeStage = Literal[
    "newborn_0_2m",
    "infant_2_24m",
    "preschool_2_5y",
    "school_6_11y",
    "adolescent_12_18y",
]
type SystemExamStatus = Literal["not_examined", "normal", "abnormal"]
type AnteriorFontanelleStatus = Literal[
    "not_examined", "normotensive", "bulging", "sunken", "closed"
]
type OrtolaniBarlowStatus = Literal[
    "not_examined",
    "negative",
    "positive_right",
    "positive_left",
    "positive_bilateral",
    "not_applicable",
]
type MeningealSignsStatus = Literal["not_examined", "absent", "present"]
type PrimitiveReflexStatus = Literal[
    "not_examined", "present_symmetric", "asymmetric", "absent", "not_applicable"
]

PHYSICAL_EXAM_SYSTEMS: tuple[str, ...] = (
    "general_appearance",
    "skin",
    "head_ent",
    "cardiopulmonary",
    "abdomen",
    "genitourinary",
    "musculoskeletal",
    "neurological",
)

PHYSICAL_EXAM_TARGETED_FIELDS: tuple[str, ...] = (
    "anterior_fontanelle_status",
    "ortolani_barlow_status",
    "meningeal_signs_status",
    "reflex_rooting_status",
    "reflex_sucking_status",
    "reflex_moro_status",
    "reflex_palmar_grasp_status",
)

PHYSICAL_EXAM_NON_NULL_FIELDS: tuple[str, ...] = (
    "examined_at",
    *(f"{system}_status" for system in PHYSICAL_EXAM_SYSTEMS),
    *PHYSICAL_EXAM_TARGETED_FIELDS,
)


def first_invalid_not_examined_system(
    status_for: Callable[[str], str | None],
    note_for: Callable[[str], str | None],
) -> str | None:
    """Return the first system with a non-null note while marked 'not_examined'."""
    for system in PHYSICAL_EXAM_SYSTEMS:
        if status_for(system) == "not_examined" and note_for(system) is not None:
            return system
    return None


class PediatricPhysicalExamFields(BaseModel):
    examined_at: AwareDatetime
    captured_at_local: AwareDatetime | None = None
    age_stage: PhysicalExamAgeStage | None = None
    general_appearance_status: SystemExamStatus = "not_examined"
    general_appearance_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    skin_status: SystemExamStatus = "not_examined"
    skin_note: str | None = Field(default=None, min_length=1, max_length=1000)
    head_ent_status: SystemExamStatus = "not_examined"
    head_ent_note: str | None = Field(default=None, min_length=1, max_length=1000)
    cardiopulmonary_status: SystemExamStatus = "not_examined"
    cardiopulmonary_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    abdomen_status: SystemExamStatus = "not_examined"
    abdomen_note: str | None = Field(default=None, min_length=1, max_length=1000)
    genitourinary_status: SystemExamStatus = "not_examined"
    genitourinary_note: str | None = Field(default=None, min_length=1, max_length=1000)
    musculoskeletal_status: SystemExamStatus = "not_examined"
    musculoskeletal_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    neurological_status: SystemExamStatus = "not_examined"
    neurological_note: str | None = Field(default=None, min_length=1, max_length=1000)
    anterior_fontanelle_status: AnteriorFontanelleStatus = "not_examined"
    ortolani_barlow_status: OrtolaniBarlowStatus = "not_examined"
    meningeal_signs_status: MeningealSignsStatus = "not_examined"
    reflex_rooting_status: PrimitiveReflexStatus = "not_examined"
    reflex_sucking_status: PrimitiveReflexStatus = "not_examined"
    reflex_moro_status: PrimitiveReflexStatus = "not_examined"
    reflex_palmar_grasp_status: PrimitiveReflexStatus = "not_examined"
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def notes_require_examined_system(self) -> Self:
        bad = first_invalid_not_examined_system(
            lambda system: getattr(self, f"{system}_status"),
            lambda system: getattr(self, f"{system}_note"),
        )
        if bad is not None:
            raise ValueError(
                f"No se permite nota en '{bad}' cuando su estado es 'not_examined'"
            )
        return self


class RecordPediatricPhysicalExamPayload(PediatricPhysicalExamFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None


class UpdatePediatricPhysicalExamPayload(BaseModel):
    examined_at: AwareDatetime | None = None
    captured_at_local: AwareDatetime | None = None
    age_stage: PhysicalExamAgeStage | None = None
    general_appearance_status: SystemExamStatus | None = None
    general_appearance_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    skin_status: SystemExamStatus | None = None
    skin_note: str | None = Field(default=None, min_length=1, max_length=1000)
    head_ent_status: SystemExamStatus | None = None
    head_ent_note: str | None = Field(default=None, min_length=1, max_length=1000)
    cardiopulmonary_status: SystemExamStatus | None = None
    cardiopulmonary_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    abdomen_status: SystemExamStatus | None = None
    abdomen_note: str | None = Field(default=None, min_length=1, max_length=1000)
    genitourinary_status: SystemExamStatus | None = None
    genitourinary_note: str | None = Field(default=None, min_length=1, max_length=1000)
    musculoskeletal_status: SystemExamStatus | None = None
    musculoskeletal_note: str | None = Field(
        default=None, min_length=1, max_length=1000
    )
    neurological_status: SystemExamStatus | None = None
    neurological_note: str | None = Field(default=None, min_length=1, max_length=1000)
    anterior_fontanelle_status: AnteriorFontanelleStatus | None = None
    ortolani_barlow_status: OrtolaniBarlowStatus | None = None
    meningeal_signs_status: MeningealSignsStatus | None = None
    reflex_rooting_status: PrimitiveReflexStatus | None = None
    reflex_sucking_status: PrimitiveReflexStatus | None = None
    reflex_moro_status: PrimitiveReflexStatus | None = None
    reflex_palmar_grasp_status: PrimitiveReflexStatus | None = None
    summary_notes: str | None = Field(default=None, min_length=1, max_length=2000)
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in PHYSICAL_EXAM_NON_NULL_FIELDS:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        bad = first_invalid_not_examined_system(
            lambda system: getattr(self, f"{system}_status"),
            lambda system: getattr(self, f"{system}_note"),
        )
        if bad is not None:
            raise ValueError(
                f"No se permite nota en '{bad}' cuando su estado es 'not_examined'"
            )
        return self


class InvalidatePediatricPhysicalExamPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class PediatricPhysicalExamResponse(PediatricPhysicalExamFields):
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


class PediatricPhysicalExamHistoryResponse(PediatricPhysicalExamFields):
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
