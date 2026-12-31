from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
)

from src.api.subscriptions.domain.money import Currency
from src.core.schema import BaseModel
from src.core.schema.http import SerializedInstant

PlatformPaymentMethodCode = Literal["binance_usdt", "pago_movil", "bank_transfer"]

EXPECTED_CURRENCY_BY_CODE: dict[PlatformPaymentMethodCode, Currency] = {
    "binance_usdt": "USD",
    "pago_movil": "VES",
    "bank_transfer": "VES",
}


class PaymentMethodModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlatformPaymentField(PaymentMethodModel):
    key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    copyable: bool = False


class PlatformPaymentMethodView(PaymentMethodModel):
    code: PlatformPaymentMethodCode
    label: str
    currency: Currency
    display_order: Annotated[int, Field(ge=1)]
    is_active: bool
    is_test_data: bool
    fields: list[PlatformPaymentField]
    instructions: str | None = None
    version: Annotated[int, Field(ge=1)]
    updated_at: AwareDatetime

    @field_serializer("updated_at")
    def serialize_updated_at(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class PlatformExchangeRateView(PaymentMethodModel):
    rate_date: date
    rate_ves_per_usd: Decimal
    rate_ves_per_eur: Decimal | None = None
    source: str
    fetched_at: AwareDatetime

    @field_serializer("fetched_at")
    def serialize_fetched_at(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class PlatformPaymentConfigResponse(PaymentMethodModel):
    methods: list[PlatformPaymentMethodView]
    exchange_rate: PlatformExchangeRateView | None = None


class OperatorPlatformPaymentMethodUpdateRequest(PaymentMethodModel):
    expected_version: Annotated[int, Field(ge=1)]
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    currency: Currency
    display_order: Annotated[int, Field(ge=1, le=100)]
    is_active: bool
    is_test_data: bool
    fields: Annotated[list[PlatformPaymentField], Field(min_length=1, max_length=12)]
    instructions: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        | None
    ) = None

    @field_validator("fields")
    @classmethod
    def _unique_field_keys(
        cls, value: list[PlatformPaymentField]
    ) -> list[PlatformPaymentField]:
        seen: set[str] = set()
        for item in value:
            if item.key in seen:
                raise ValueError(f"Duplicate payment field key: {item.key}")
            seen.add(item.key)
        return value


class OperatorPlatformPaymentMethodsResponse(PaymentMethodModel):
    items: list[PlatformPaymentMethodView]
