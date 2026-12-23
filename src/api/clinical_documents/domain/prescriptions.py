from decimal import Decimal
from typing import Literal, Self

from pydantic import UUID7, ConfigDict, Field, field_validator, model_validator

from src.core.constants import MAX_CLINICAL_DOCUMENT_ITEMS
from src.core.schema import BaseModel

type DoseBasisMode = Literal["per_day", "per_dose"]


def _nonblank_required(value: str, label: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} no puede estar vacío")
    return stripped


def _nonblank_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("El campo opcional presente no puede estar vacío")
    return stripped


class PrescriptionItemInput(BaseModel):
    """Typed medication item for prescription drafts and emissions (D29 / CD-O05)."""

    medication_name: str = Field(min_length=1, max_length=240)
    dosage_instructions: str = Field(min_length=1, max_length=500)
    strength: str | None = Field(default=None, max_length=120)
    dosage_form: str | None = Field(default=None, max_length=120)
    route: str | None = Field(default=None, max_length=120)
    frequency: str | None = Field(default=None, max_length=120)
    duration: str | None = Field(default=None, max_length=120)
    quantity: str | None = Field(default=None, max_length=120)
    item_notes: str | None = Field(default=None, max_length=500)
    weight_kg_basis: Decimal | None = Field(default=None, gt=0, le=300)
    mg_per_kg_basis: Decimal | None = Field(default=None, gt=0, le=Decimal("99999.999"))
    dose_basis_mode: DoseBasisMode = "per_day"
    schedule_kind: Literal["fixed", "conditional"] = "fixed"
    condition_text: str | None = Field(default=None, max_length=240)
    bottles_count: int | None = Field(default=None, ge=1, le=99)

    model_config = ConfigDict(extra="forbid")

    @field_validator("medication_name")
    @classmethod
    def check_medication_name(cls, value: str) -> str:
        return _nonblank_required(value, "El medicamento")

    @field_validator("dosage_instructions")
    @classmethod
    def check_dosage_instructions(cls, value: str) -> str:
        return _nonblank_required(value, "La posología")

    @field_validator(
        "strength",
        "dosage_form",
        "route",
        "frequency",
        "duration",
        "quantity",
        "item_notes",
        "condition_text",
    )
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _nonblank_optional(value)

    @model_validator(mode="after")
    def check_conditional_schedule(self) -> Self:
        if self.schedule_kind == "conditional" and not self.condition_text:
            raise ValueError(
                "Un medicamento condicional requiere especificar la condición de administración"
            )
        return self


class PrescriptionItemResponse(BaseModel):
    id: UUID7
    position: int = Field(ge=1)
    medication_name: str
    strength: str | None = None
    dosage_form: str | None = None
    dosage_instructions: str
    route: str | None = None
    frequency: str | None = None
    duration: str | None = None
    quantity: str | None = None
    item_notes: str | None = None
    weight_kg_basis: Decimal | None = None
    mg_per_kg_basis: Decimal | None = None
    dose_basis_mode: DoseBasisMode = "per_day"
    schedule_kind: Literal["fixed", "conditional"] = "fixed"
    condition_text: str | None = None
    bottles_count: int | None = None


class PharmacyCopyItem(BaseModel):
    """Pharmacy copy projection (CD-D07 / D29): omits patient-only posology."""

    position: int = Field(ge=1)
    medication_name: str
    strength: str | None = None
    dosage_form: str | None = None
    quantity: str | None = None


def validate_prescription_items(
    items: list[PrescriptionItemInput],
) -> list[PrescriptionItemInput]:
    if not items:
        raise ValueError("El récipe requiere al menos un medicamento")
    if len(items) > MAX_CLINICAL_DOCUMENT_ITEMS:
        raise ValueError(
            f"El récipe admite como máximo {MAX_CLINICAL_DOCUMENT_ITEMS} medicamentos"
        )
    return items
