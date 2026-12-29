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

from src.api.clinical_records.domain.icd10 import (
    lookup_icd10_code,
    normalize_icd10_code,
)
from src.core.schema import BaseModel, PageQuery
from src.core.schema.http import SerializedInstant

type DiagnosisRole = Literal["primary", "secondary"]
type EncounterDiagnosisStatus = Literal["valid", "entered-in-error"]


class EncounterDiagnosisFields(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    icd10_code: str | None = Field(default=None, min_length=3, max_length=5)
    icd10_display: str | None = Field(default=None, min_length=1, max_length=300)
    diagnosis_role: DiagnosisRole = "primary"
    condition_id: UUID7 | None = None

    model_config = ConfigDict(extra="forbid", validate_default=True)


class AddEncounterDiagnosisPayload(EncounterDiagnosisFields):
    patient_id: UUID7
    encounter_id: UUID7

    @model_validator(mode="after")
    def validate_icd10(self) -> Self:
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


class UpdateEncounterDiagnosisPayload(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=300)
    icd10_code: str | None = Field(default=None, min_length=3, max_length=5)
    icd10_display: str | None = Field(default=None, min_length=1, max_length=300)
    diagnosis_role: DiagnosisRole | None = None
    condition_id: UUID7 | None = None
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")

        for name in ("label", "diagnosis_role"):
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


class InvalidateEncounterDiagnosisPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class EncounterDiagnosisResponse(EncounterDiagnosisFields):
    diagnosis_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7
    is_adolescent_confidential: bool = False
    record_status: EncounterDiagnosisStatus
    correction_reason: str | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    @field_serializer("created_at", "updated_at")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class EncounterDiagnosisHistoryResponse(EncounterDiagnosisFields):
    diagnosis_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7
    is_adolescent_confidential: bool = False
    record_status: EncounterDiagnosisStatus
    correction_reason: str | None = None
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime
    version: int

    @field_serializer("changed_at")
    def serialize_changed_at(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class EncounterDiagnosisQuery(PageQuery):
    encounter_id: UUID7 | None = None
    record_status: EncounterDiagnosisStatus | None = None
