from pydantic import UUID7, ConfigDict, Field, field_validator

from src.core.constants import MAX_CLINICAL_DOCUMENT_ITEMS
from src.core.schema import BaseModel


class DiagnosticOrderItemInput(BaseModel):
    """Typed diagnostic study item for diagnostic orders (D29 / CD-O06)."""

    exam_name: str = Field(min_length=1, max_length=240)
    item_notes: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("exam_name")
    @classmethod
    def check_exam_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("El nombre del examen no puede estar vacío")
        return stripped

    @field_validator("item_notes")
    @classmethod
    def check_item_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("La nota del examen no puede estar vacía")
        return stripped


class DiagnosticOrderItemResponse(BaseModel):
    id: UUID7
    position: int = Field(ge=1)
    exam_name: str
    item_notes: str | None = None


def validate_diagnostic_order_items(
    items: list[DiagnosticOrderItemInput],
) -> list[DiagnosticOrderItemInput]:
    if not items:
        raise ValueError("La orden de diagnóstico requiere al menos un examen")
    if len(items) > MAX_CLINICAL_DOCUMENT_ITEMS:
        raise ValueError(
            f"La orden admite como máximo {MAX_CLINICAL_DOCUMENT_ITEMS} exámenes"
        )
    return items
