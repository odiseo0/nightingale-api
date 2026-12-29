from datetime import date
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

from src.core.schema import AdministrativeResponse, BaseModel, PageQuery

type ItemKind = Literal["consumable", "expirable_consumable", "reusable_instrument"]
type ItemCategory = Literal[
    "ppe_biosafety",
    "wound_care_injection",
    "reusable_instruments",
    "diagnostic_equipment",
    "specialty_supplies",
    "emergency_kit",
    "waste_and_office",
]
type CountingUnit = Literal[
    "unit", "box", "pack", "bottle", "roll", "set", "kit", "tray"
]
type InstrumentStatus = Literal[
    "operational", "in_sterilization", "maintenance", "damaged", "retired"
]
type StockStatus = Literal["ok", "low_stock", "out_of_stock"]
type ExpiryBand = Literal[
    "expired", "expiring_30d", "expiring_60d", "expiring_90d", "valid"
]
type InventoryEntityStatus = Literal["active", "inactive"]
type CostCurrency = Literal["USD", "VES"]


def compute_stock_status(current_qty: int, min_stock: int) -> StockStatus:
    """Return traffic-light stock status without relying on color alone."""
    if current_qty <= 0:
        return "out_of_stock"
    if current_qty <= min_stock:
        return "low_stock"
    return "ok"


def compute_suggested_reorder_qty(
    current_qty: int, min_stock: int, par_level: int
) -> int:
    """Suggest reorder quantity up to par_level once stock reaches or drops below min_stock."""
    if current_qty > min_stock:
        return 0
    return max(par_level - current_qty, 0)


def classify_expiry_band(expires_at: date, today_local: date) -> ExpiryBand:
    """Classify expiration proximity relative to the account's local civil date (IN-O05)."""
    days_left = (expires_at - today_local).days
    if days_left < 0:
        return "expired"
    if days_left <= 30:
        return "expiring_30d"
    if days_left <= 60:
        return "expiring_60d"
    if days_left <= 90:
        return "expiring_90d"
    return "valid"


def validate_cost_pair(amount: Decimal | None, currency: CostCurrency | None) -> None:
    """Ensure optional unit purchase cost and ISO currency are provided together."""
    if (amount is None) != (currency is None):
        raise ValueError("El costo unitario y su moneda deben indicarse juntos")


def validate_phone_pair(phone_code: str | None, phone: str | None) -> None:
    """Ensure supplier phone prefix and number are provided together."""
    if (phone_code is None) != (phone is None):
        raise ValueError("El prefijo y el teléfono del proveedor van en pareja")


def _strip_required(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("El campo no puede estar vacío")
    return stripped


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("El campo opcional no puede ser espacios en blanco")
    return stripped


def _reject_none_if_set(value: object) -> object:
    if value is None:
        raise ValueError("El campo presente no puede ser nulo")
    return value


class CreateInventoryLocationPayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("description")
    @classmethod
    def check_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class UpdateInventoryLocationPayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str | None) -> str | None:
        return _strip_required(value) if value is not None else None

    @field_validator("description")
    @classmethod
    def check_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Se requiere al menos un campo para actualizar")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("El nombre de la ubicación no puede ser nulo")
        return self


class InventoryStatusPayload(BaseModel):
    status: InventoryEntityStatus

    model_config = ConfigDict(extra="forbid")


class InventoryLocationQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=120)
    status: InventoryEntityStatus | None = None


class InventoryLocationResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    name: str
    description: str | None
    status: InventoryEntityStatus
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class CreateInventorySupplierPayload(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone_code: str | None = Field(default=None, pattern=r"^\+[0-9]{1,4}$")
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("phone", "email", "notes")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def check_phone_pair(self) -> Self:
        validate_phone_pair(self.phone_code, self.phone)
        return self


class UpdateInventorySupplierPayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    phone_code: str | None = Field(default=None, pattern=r"^\+[0-9]{1,4}$")
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str | None) -> str | None:
        return _strip_required(value) if value is not None else None

    @field_validator("phone", "email", "notes")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def check_patch(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Se requiere al menos un campo para actualizar")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("El nombre del proveedor no puede ser nulo")
        if "phone_code" in self.model_fields_set or "phone" in self.model_fields_set:
            validate_phone_pair(self.phone_code, self.phone)
        return self


class InventorySupplierQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=160)
    status: InventoryEntityStatus | None = None


class InventorySupplierResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    name: str
    phone_code: str | None
    phone: str | None
    email: str | None
    notes: str | None
    status: InventoryEntityStatus
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class CreateInventoryItemPayload(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    sku: str | None = Field(default=None, max_length=64)
    item_kind: ItemKind
    category: ItemCategory
    counting_unit: CountingUnit
    pack_size_note: str | None = Field(default=None, max_length=120)
    location_id: UUID7 | None = None
    preferred_supplier_id: UUID7 | None = None
    initial_qty: int = Field(default=0, strict=True, ge=0)
    min_stock: int = Field(default=0, strict=True, ge=0)
    par_level: int = Field(default=0, strict=True, ge=0)
    instrument_status: InstrumentStatus | None = None
    maintenance_notes: str | None = Field(default=None, max_length=500)
    next_maintenance_date: date | None = None
    last_unit_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    cost_currency: CostCurrency | None = None
    notes: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("sku", "pack_size_note", "maintenance_notes", "notes")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_rules(self) -> Self:
        if self.par_level < self.min_stock:
            raise ValueError("El stock objetivo (parLevel) debe ser >= minStock")
        validate_cost_pair(self.last_unit_cost, self.cost_currency)
        if self.item_kind == "reusable_instrument":
            if self.instrument_status is None:
                self.instrument_status = "operational"
        else:
            if (
                self.instrument_status is not None
                or self.maintenance_notes is not None
                or self.next_maintenance_date is not None
            ):
                raise ValueError(
                    "Los campos de instrumental aplican solo a reusable_instrument"
                )
        return self


class UpdateInventoryItemPayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    sku: str | None = Field(default=None, max_length=64)
    category: ItemCategory | None = None
    counting_unit: CountingUnit | None = None
    pack_size_note: str | None = Field(default=None, max_length=120)
    location_id: UUID7 | None = None
    preferred_supplier_id: UUID7 | None = None
    min_stock: int | None = Field(default=None, strict=True, ge=0)
    par_level: int | None = Field(default=None, strict=True, ge=0)
    maintenance_notes: str | None = Field(default=None, max_length=500)
    next_maintenance_date: date | None = None
    last_unit_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    cost_currency: CostCurrency | None = None
    notes: str | None = Field(default=None, max_length=500)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name", "category", "counting_unit", "min_stock", "par_level")
    @classmethod
    def reject_null_required_patch(cls, value: object) -> object:
        return _reject_none_if_set(value)

    @field_validator("name")
    @classmethod
    def check_name(cls, value: str | None) -> str | None:
        return _strip_required(value) if value is not None else None

    @field_validator("sku", "pack_size_note", "maintenance_notes", "notes")
    @classmethod
    def check_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Se requiere al menos un campo para actualizar")
        if (
            self.min_stock is not None
            and self.par_level is not None
            and self.par_level < self.min_stock
        ):
            raise ValueError("El stock objetivo (parLevel) debe ser >= minStock")
        if (
            "last_unit_cost" in self.model_fields_set
            or "cost_currency" in self.model_fields_set
        ):
            validate_cost_pair(self.last_unit_cost, self.cost_currency)
        return self


class InventoryItemQuery(PageQuery):
    q: str | None = Field(default=None, min_length=1, max_length=180)
    category: ItemCategory | None = None
    item_kind: ItemKind | None = None
    location_id: UUID7 | None = None
    supplier_id: UUID7 | None = None
    stock_status: StockStatus | None = None
    status: InventoryEntityStatus | None = None


class InventoryBatchResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    item_id: UUID7
    batch_code: str
    expires_at: date
    qty_remaining: int
    status: Literal["active", "quarantined", "depleted"]
    quarantine_reason: str | None = None
    expiry_band: ExpiryBand
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class InventoryItemResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    name: str
    sku: str | None
    template_item_code: str | None
    item_kind: ItemKind
    category: ItemCategory
    counting_unit: CountingUnit
    pack_size_note: str | None
    location_id: UUID7 | None
    preferred_supplier_id: UUID7 | None
    current_qty: int
    min_stock: int
    par_level: int
    stock_status: StockStatus
    suggested_reorder_qty: int
    instrument_status: InstrumentStatus | None
    maintenance_notes: str | None
    next_maintenance_date: date | None
    last_unit_cost: Decimal | None
    cost_currency: CostCurrency | None
    notes: str | None
    status: InventoryEntityStatus
    batches: list[InventoryBatchResponse] = Field(default_factory=list)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class InventorySummaryResponse(BaseModel):
    out_of_stock_count: int = Field(ge=0)
    low_stock_count: int = Field(ge=0)
    expiring_30d_count: int = Field(ge=0)
    expired_count: int = Field(ge=0)
    active_items_count: int = Field(ge=0)
