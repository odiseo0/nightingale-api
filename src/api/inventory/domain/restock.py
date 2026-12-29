from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from src.api.inventory.domain.items import (
    CostCurrency,
    CountingUnit,
    ItemKind,
    validate_cost_pair,
)
from src.core.schema import AdministrativeResponse, BaseModel, PageQuery
from src.core.schema.http import SerializedInstant

type RestockOrderStatus = Literal["draft", "sent", "received", "cancelled"]


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("El campo opcional no puede ser espacios en blanco")
    return stripped


class RestockSuggestionResponse(BaseModel):
    item_id: UUID7
    name: str
    item_kind: ItemKind
    counting_unit: CountingUnit
    pack_size_note: str | None
    preferred_supplier_id: UUID7 | None
    current_qty: int
    min_stock: int
    par_level: int
    suggested_qty: int
    last_unit_cost: Decimal | None
    cost_currency: CostCurrency | None


class RestockOrderLineInput(BaseModel):
    item_id: UUID7
    requested_qty: int = Field(strict=True, ge=1)

    model_config = ConfigDict(extra="forbid")


class CreateInventoryRestockOrderPayload(BaseModel):
    supplier_id: UUID7 | None = None
    notes: str | None = Field(default=None, max_length=500)
    lines: list[RestockOrderLineInput] = Field(min_length=1, max_length=200)

    model_config = ConfigDict(extra="forbid")

    @field_validator("notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def unique_lines(self) -> Self:
        if len({line.item_id for line in self.lines}) != len(self.lines):
            raise ValueError("La orden no admite artículos duplicados")
        return self


class UpdateInventoryRestockOrderPayload(BaseModel):
    supplier_id: UUID7 | None = None
    notes: str | None = Field(default=None, max_length=500)
    lines: list[RestockOrderLineInput] | None = Field(
        default=None, min_length=1, max_length=200
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator("notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Se requiere al menos un campo para actualizar la orden")
        if self.lines is not None and len({line.item_id for line in self.lines}) != len(
            self.lines
        ):
            raise ValueError("La orden no admite artículos duplicados")
        return self


class MarkInventoryRestockOrderSentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CancelInventoryRestockOrderPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class ReceiveOrderLineInput(BaseModel):
    item_id: UUID7
    received_qty: int = Field(strict=True, ge=0)
    unit_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    cost_currency: CostCurrency | None = None
    batch_code: str | None = Field(default=None, max_length=80)
    expires_at: date | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("batch_code")
    @classmethod
    def check_batch_code(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def validate_line(self) -> Self:
        validate_cost_pair(self.unit_cost, self.cost_currency)
        if (self.batch_code is None) != (self.expires_at is None):
            raise ValueError(
                "El código de lote y la fecha de vencimiento van en pareja"
            )
        return self


class ReceiveInventoryRestockOrderPayload(BaseModel):
    lines: list[ReceiveOrderLineInput] = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def unique_lines(self) -> Self:
        if len({line.item_id for line in self.lines}) != len(self.lines):
            raise ValueError("La recepción no admite artículos duplicados")
        return self


class RestockOrderQuery(PageQuery):
    status: RestockOrderStatus | None = None
    supplier_id: UUID7 | None = None


class RestockOrderLineResponse(BaseModel):
    id: UUID7
    item_id: UUID7
    requested_qty: int
    received_qty: int
    unit_cost: Decimal | None
    cost_currency: CostCurrency | None
    batch_code: str | None
    expires_at: date | None


class RestockOrderResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    supplier_id: UUID7 | None
    status: RestockOrderStatus
    notes: str | None
    ordered_at: AwareDatetime | None
    received_at: AwareDatetime | None
    created_by_user_id: UUID7
    lines: list[RestockOrderLineResponse] = Field(default_factory=list)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    @field_serializer("ordered_at", "received_at", when_used="unless-none")
    def serialize_order_instants(self, value: datetime) -> SerializedInstant:
        return self.serialize_instant(value)
