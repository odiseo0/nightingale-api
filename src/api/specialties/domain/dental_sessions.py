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

from src.api.clinical_records.domain.conditions import ClinicalDate
from src.api.specialties.domain.odontogram import Surface, ToothFdi
from src.core.schema import BaseModel, PageQuery

DentalBranch = Literal[
    "operative",
    "endodontics",
    "surgery_extraction",
    "rehabilitation_implants",
    "periodontics",
    "orthodontics",
    "general",
]
IsolationKind = Literal["absolute_rubber_dam", "relative", "none"]
ExtractionComplexity = Literal["simple", "complex"]
CementType = Literal["provisional", "definitive"]
LabClinicalStage = Literal[
    "structure_try_in",
    "esthetic_try_in",
    "final_cementation",
]
LabOrderStatus = Literal[
    "ordered",
    "sent_to_lab",
    "received_from_lab",
    "try_in_completed",
    "cemented",
    "cancelled",
]


def _unique_fdi_list(value: list[ToothFdi]) -> list[ToothFdi]:
    if not value:
        raise ValueError("Debe especificar al menos una pieza FDI")
    if len(value) != len(set(value)):
        raise ValueError("No se permiten piezas FDI duplicadas")
    return value


def _unique_surfaces(value: list[Surface] | None) -> list[Surface] | None:
    if value is not None and len(value) != len(set(value)):
        raise ValueError("No se permiten superficies duplicadas")
    return value


def _clinical_date_bounds(value: str | None) -> tuple[str, str] | None:
    if value is None:
        return None
    if len(value) == 4:
        return f"{value}-01-01", f"{value}-12-31"
    if len(value) == 7:
        return f"{value}-01", f"{value}-31"
    return value, value


def lab_order_dates_valid(
    sent_date: str | None,
    promised_date: str | None,
    received_date: str | None,
) -> bool:
    sent_bounds = _clinical_date_bounds(sent_date)
    if sent_bounds is None:
        return True
    sent_start = sent_bounds[0]
    promised_bounds = _clinical_date_bounds(promised_date)
    if promised_bounds is not None and promised_bounds[1] < sent_start:
        return False
    received_bounds = _clinical_date_bounds(received_date)
    if received_bounds is not None and received_bounds[1] < sent_start:
        return False
    return True


def is_valid_lab_order_transition(current_status: str, next_status: str) -> bool:
    if current_status == next_status:
        return True
    if current_status in ("cemented", "cancelled"):
        return False
    return True


class DentalSessionNoteFields(BaseModel):
    session_at: AwareDatetime
    branch: DentalBranch
    teeth_fdi: list[ToothFdi]
    surfaces: list[Surface] | None = None
    anesthesia_technique: str | None = Field(default=None, min_length=1)
    anesthetic_drug: str | None = Field(default=None, min_length=1)
    vasoconstrictor: str | None = Field(default=None, min_length=1)
    anesthesia_carpules: Decimal | None = Field(default=None, gt=0, le=20)
    isolation_kind: IsolationKind | None = None
    adhesive_system: str | None = Field(default=None, min_length=1)
    resin_brand: str | None = Field(default=None, min_length=1)
    resin_shade: str | None = Field(default=None, min_length=1)
    canal_count: int | None = Field(default=None, ge=1, le=8)
    working_length_mm: Decimal | None = Field(default=None, gt=0, le=50)
    reference_point: str | None = Field(default=None, min_length=1)
    master_apical_file: str | None = Field(default=None, min_length=1)
    irrigant: str | None = Field(default=None, min_length=1)
    obturation_or_medication: str | None = Field(default=None, min_length=1)
    extraction_complexity: ExtractionComplexity | None = None
    suture_material: str | None = Field(default=None, min_length=1)
    suture_removal_due_date: ClinicalDate | None = None
    implant_brand: str | None = Field(default=None, min_length=1)
    implant_diameter_mm: Decimal | None = Field(default=None, gt=0, le=20)
    implant_length_mm: Decimal | None = Field(default=None, gt=0, le=40)
    insertion_torque_ncm: Decimal | None = Field(default=None, ge=0, le=120)
    shade_guide: str | None = Field(default=None, min_length=1)
    cement_type: CementType | None = None
    post_op_bite_precaution: bool = False
    post_op_extraction_care: bool = False
    post_op_white_diet: bool = False
    post_op_notes: str | None = Field(default=None, min_length=1)
    captured_at_local: AwareDatetime | None = None

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("teeth_fdi")
    @classmethod
    def check_teeth(cls, value: list[ToothFdi]) -> list[ToothFdi]:
        return _unique_fdi_list(value)

    @field_validator("surfaces")
    @classmethod
    def check_surfaces(cls, value: list[Surface] | None) -> list[Surface] | None:
        return _unique_surfaces(value)


class RecordDentalSessionNotePayload(DentalSessionNoteFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None
    care_plan_id: UUID7 | None = None


class UpdateDentalSessionNotePayload(BaseModel):
    session_at: AwareDatetime | None = None
    branch: DentalBranch | None = None
    teeth_fdi: list[ToothFdi] | None = None
    surfaces: list[Surface] | None = None
    anesthesia_technique: str | None = Field(default=None, min_length=1)
    anesthetic_drug: str | None = Field(default=None, min_length=1)
    vasoconstrictor: str | None = Field(default=None, min_length=1)
    anesthesia_carpules: Decimal | None = Field(default=None, gt=0, le=20)
    isolation_kind: IsolationKind | None = None
    adhesive_system: str | None = Field(default=None, min_length=1)
    resin_brand: str | None = Field(default=None, min_length=1)
    resin_shade: str | None = Field(default=None, min_length=1)
    canal_count: int | None = Field(default=None, ge=1, le=8)
    working_length_mm: Decimal | None = Field(default=None, gt=0, le=50)
    reference_point: str | None = Field(default=None, min_length=1)
    master_apical_file: str | None = Field(default=None, min_length=1)
    irrigant: str | None = Field(default=None, min_length=1)
    obturation_or_medication: str | None = Field(default=None, min_length=1)
    extraction_complexity: ExtractionComplexity | None = None
    suture_material: str | None = Field(default=None, min_length=1)
    suture_removal_due_date: ClinicalDate | None = None
    implant_brand: str | None = Field(default=None, min_length=1)
    implant_diameter_mm: Decimal | None = Field(default=None, gt=0, le=20)
    implant_length_mm: Decimal | None = Field(default=None, gt=0, le=40)
    insertion_torque_ncm: Decimal | None = Field(default=None, ge=0, le=120)
    shade_guide: str | None = Field(default=None, min_length=1)
    cement_type: CementType | None = None
    post_op_bite_precaution: bool | None = None
    post_op_extraction_care: bool | None = None
    post_op_white_diet: bool | None = None
    post_op_notes: str | None = Field(default=None, min_length=1)
    captured_at_local: AwareDatetime | None = None
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("teeth_fdi")
    @classmethod
    def check_teeth(cls, value: list[ToothFdi] | None) -> list[ToothFdi] | None:
        if value is not None:
            return _unique_fdi_list(value)
        return None

    @field_validator("surfaces")
    @classmethod
    def check_surfaces(cls, value: list[Surface] | None) -> list[Surface] | None:
        return _unique_surfaces(value)

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in (
            "session_at",
            "branch",
            "teeth_fdi",
            "post_op_bite_precaution",
            "post_op_extraction_care",
            "post_op_white_diet",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        return self


class InvalidateDentalSessionNotePayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class DentalSessionNoteResponse(DentalSessionNoteFields):
    session_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    care_plan_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class DentalSessionNoteHistoryResponse(DentalSessionNoteResponse):
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class DentalSessionNoteQuery(PageQuery):
    branch: DentalBranch | None = None
    record_status: Literal["valid", "entered-in-error"] | None = None


class DentalLabOrderFields(BaseModel):
    laboratory_name: str = Field(min_length=1)
    work_type: str = Field(min_length=1)
    teeth_fdi: list[ToothFdi]
    material: str | None = Field(default=None, min_length=1)
    shade_spec: str | None = Field(default=None, min_length=1)
    bite_registration_note: str | None = Field(default=None, min_length=1)
    clinical_stage: LabClinicalStage = "structure_try_in"
    order_status: LabOrderStatus = "ordered"
    sent_date: ClinicalDate | None = None
    promised_date: ClinicalDate | None = None
    received_date: ClinicalDate | None = None
    notes: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("teeth_fdi")
    @classmethod
    def check_teeth(cls, value: list[ToothFdi]) -> list[ToothFdi]:
        return _unique_fdi_list(value)

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if not lab_order_dates_valid(
            self.sent_date, self.promised_date, self.received_date
        ):
            raise ValueError(
                "Las fechas prometida o de recepción no pueden preceder a la fecha de envío"
            )
        return self


class CreateDentalLabOrderPayload(DentalLabOrderFields):
    patient_id: UUID7
    encounter_id: UUID7 | None = None
    care_plan_id: UUID7 | None = None
    appointment_id: UUID7 | None = None


class UpdateDentalLabOrderPayload(BaseModel):
    appointment_id: UUID7 | None = None
    laboratory_name: str | None = Field(default=None, min_length=1)
    work_type: str | None = Field(default=None, min_length=1)
    teeth_fdi: list[ToothFdi] | None = None
    material: str | None = Field(default=None, min_length=1)
    shade_spec: str | None = Field(default=None, min_length=1)
    bite_registration_note: str | None = Field(default=None, min_length=1)
    clinical_stage: LabClinicalStage | None = None
    order_status: LabOrderStatus | None = None
    sent_date: ClinicalDate | None = None
    promised_date: ClinicalDate | None = None
    received_date: ClinicalDate | None = None
    notes: str | None = Field(default=None, min_length=1)
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("teeth_fdi")
    @classmethod
    def check_teeth(cls, value: list[ToothFdi] | None) -> list[ToothFdi] | None:
        if value is not None:
            return _unique_fdi_list(value)
        return None

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in (
            "laboratory_name",
            "work_type",
            "teeth_fdi",
            "clinical_stage",
            "order_status",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        if not lab_order_dates_valid(
            self.sent_date, self.promised_date, self.received_date
        ):
            raise ValueError(
                "Las fechas prometida o de recepción no pueden preceder a la fecha de envío"
            )
        return self


class InvalidateDentalLabOrderPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class DentalLabOrderResponse(DentalLabOrderFields):
    order_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    care_plan_id: UUID7 | None
    appointment_id: UUID7 | None
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class DentalLabOrderHistoryResponse(DentalLabOrderResponse):
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class DentalLabOrderQuery(PageQuery):
    order_status: LabOrderStatus | None = None
    clinical_stage: LabClinicalStage | None = None
    record_status: Literal["valid", "entered-in-error"] | None = None
