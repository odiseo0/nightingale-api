from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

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
    ExpiryBand,
    InstrumentStatus,
    validate_cost_pair,
)
from src.core.schema import AdministrativeResponse, BaseModel, PageQuery
from src.core.schema.http import SerializedInstant

type MovementKind = Literal[
    "purchase_in",
    "usage_out",
    "cycle_count_adjustment",
    "waste_expired",
    "waste_damaged",
    "return_in",
    "instrument_status_change",
]
type BatchStatus = Literal["active", "quarantined", "depleted"]


@dataclass(frozen=True, slots=True)
class FefoBatchSlice:
    batch_id: UUID
    expires_at: date
    qty_remaining: int
    status: BatchStatus


def plan_fefo_deduction(
    batches: Sequence[FefoBatchSlice],
    qty_needed: int,
    today_local: date,
) -> list[tuple[UUID, int]] | None:
    """Allocate deduction across active non-expired batches in FEFO order (IN-O04).

    Returns None when eligible unexpired batches hold less than qty_needed.
    """
    if qty_needed <= 0:
        raise ValueError("La cantidad a descontar debe ser positiva")

    eligible = sorted(
        (
            b
            for b in batches
            if b.status == "active"
            and b.qty_remaining > 0
            and b.expires_at >= today_local
        ),
        key=lambda b: (b.expires_at, str(b.batch_id)),
    )

    remaining = qty_needed
    allocations: list[tuple[UUID, int]] = []
    for batch in eligible:
        if remaining == 0:
            break
        take = min(batch.qty_remaining, remaining)
        allocations.append((batch.batch_id, take))
        remaining -= take

    if remaining > 0:
        return None
    return allocations


def compute_cycle_count_delta(current_qty: int, counted_qty: int) -> int:
    """Compute signed adjustment delta from physical count."""
    if current_qty < 0 or counted_qty < 0:
        raise ValueError("Las cantidades de conteo no pueden ser negativas")
    return counted_qty - current_qty


def _clean_optional_reason(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("El motivo no puede ser espacios en blanco")
    return stripped


class RecordInventoryUsagePayload(BaseModel):
    qty: int = Field(default=1, strict=True, ge=1)
    batch_id: UUID7 | None = None
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _clean_optional_reason(value)


class RecordInventoryRestockInPayload(BaseModel):
    qty: int = Field(strict=True, ge=1)
    batch_code: str | None = Field(default=None, max_length=80)
    expires_at: date | None = None
    unit_cost: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False
    )
    cost_currency: CostCurrency | None = None
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("batch_code", "reason")
    @classmethod
    def check_text(cls, value: str | None) -> str | None:
        return _clean_optional_reason(value)

    @model_validator(mode="after")
    def validate_pairs(self) -> Self:
        validate_cost_pair(self.unit_cost, self.cost_currency)
        if (self.batch_code is None) != (self.expires_at is None):
            raise ValueError(
                "El código de lote y la fecha de vencimiento van en pareja"
            )
        return self


class RecordInventoryWastePayload(BaseModel):
    kind: Literal["waste_expired", "waste_damaged"]
    qty: int = Field(strict=True, ge=1)
    batch_id: UUID7 | None = None
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _clean_optional_reason(value)


class SetInventoryBatchQuarantinePayload(BaseModel):
    quarantined: bool = Field(strict=True)
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _clean_optional_reason(value)


class UpdateInventoryInstrumentStatusPayload(BaseModel):
    instrument_status: InstrumentStatus
    maintenance_notes: str | None = Field(default=None, max_length=500)
    next_maintenance_date: date | None = None
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("maintenance_notes", "reason")
    @classmethod
    def check_text(cls, value: str | None) -> str | None:
        return _clean_optional_reason(value)


class CycleCountEntry(BaseModel):
    item_id: UUID7
    counted_qty: int = Field(strict=True, ge=0)

    model_config = ConfigDict(extra="forbid")


class SubmitInventoryCycleCountPayload(BaseModel):
    entries: list[CycleCountEntry] = Field(min_length=1, max_length=500)
    reason: str | None = Field(default=None, max_length=240)

    model_config = ConfigDict(extra="forbid")

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _clean_optional_reason(value)

    @model_validator(mode="after")
    def unique_items(self) -> Self:
        seen = {entry.item_id for entry in self.entries}
        if len(seen) != len(self.entries):
            raise ValueError("El conteo rápido no admite artículos duplicados")
        return self


class SubmitInventoryCycleCountResult(BaseModel):
    adjusted_items: int = Field(ge=0)
    unchanged_items: int = Field(ge=0)


class InventoryMovementQuery(PageQuery):
    movement_kind: MovementKind | None = None


class ExpiringBatchesQuery(PageQuery):
    band: Literal["expired", "expiring_30d", "expiring_60d", "expiring_90d"] | None = (
        None
    )


class InventoryMovementResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    item_id: UUID7
    batch_id: UUID7 | None
    restock_order_id: UUID7 | None
    movement_kind: MovementKind
    qty_delta: int
    qty_before: int
    qty_after: int
    unit_cost: Decimal | None
    cost_currency: CostCurrency | None
    reason: str | None
    actor_user_id: UUID7
    occurred_at: AwareDatetime
    created_at: AwareDatetime

    @field_serializer("occurred_at")
    def serialize_occurred_at(self, value: datetime) -> SerializedInstant:
        return self.serialize_instant(value)


class ExpiringBatchResponse(BaseModel):
    batch_id: UUID7
    item_id: UUID7
    item_name: str
    counting_unit: str
    location_id: UUID7 | None
    batch_code: str
    expires_at: date
    qty_remaining: int
    status: BatchStatus
    expiry_band: ExpiryBand
