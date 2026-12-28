from datetime import UTC, datetime

from pydantic import UUID7, AwareDatetime, ConfigDict, Field, field_serializer

from src.core.schema import BaseModel, PageQuery
from src.core.schema.http import SerializedInstant


class AddPatientEncounterAddendumPayload(BaseModel):
    patient_id: UUID7
    encounter_id: UUID7
    body: str = Field(min_length=1, max_length=4000)
    captured_at_local: AwareDatetime | None = None

    model_config = ConfigDict(extra="forbid")


class ClinicalEncounterAddendumResponse(BaseModel):
    addendum_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7
    body: str = Field(min_length=1, max_length=4000)
    author_user_id: UUID7
    captured_at_local: AwareDatetime | None = None
    is_adolescent_confidential: bool = Field(default=False, strict=True)
    created_at: AwareDatetime
    version: int = Field(default=1, ge=1)

    @field_serializer("captured_at_local", "created_at", when_used="unless-none")
    def serialize_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class EncounterAddendumQuery(PageQuery):
    encounter_id: UUID7 | None = None
