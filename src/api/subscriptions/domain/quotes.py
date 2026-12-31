from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, ConfigDict, Field, field_serializer, field_validator

from src.api.subscriptions.domain.money import ROUNDING_RULE, _exact_amount
from src.api.subscriptions.domain.periods import Periodicity
from src.api.subscriptions.domain.plans import PlanCode
from src.core.schema import BaseModel
from src.core.schema.http import SerializedInstant


class QuoteModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BcvRateCreateRequest(QuoteModel):
    operation_id: UUID
    rate_date: date
    rate_ves_per_usd: Annotated[
        Decimal, Field(gt=0, le=Decimal("999999999999.999999"))
    ]
    rate_ves_per_eur: (
        Annotated[Decimal, Field(gt=0, le=Decimal("999999999999.999999"))] | None
    ) = None
    source: Annotated[str, Field(min_length=1)]

    @field_validator("rate_ves_per_usd", "rate_ves_per_eur")
    @classmethod
    def _six_places(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        return _exact_amount(value, 6)


class BcvRateResponse(QuoteModel):
    rate_id: UUID
    rate_date: date
    rate_ves_per_usd: Decimal
    rate_ves_per_eur: Decimal | None = None
    source: str
    fetched_at: AwareDatetime
    registered_at: AwareDatetime

    @field_serializer("fetched_at", "registered_at")
    def serialize_rate_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class BcvRatePage(QuoteModel):
    items: list[BcvRateResponse]
    total: Annotated[int, Field(ge=0)]


class QuoteRequest(QuoteModel):
    operation_id: UUID
    plan_code: PlanCode
    periodicity: Periodicity


class QuoteResponse(QuoteModel):
    quote_id: UUID
    plan_code: PlanCode
    plan_version: Annotated[int, Field(ge=1)]
    periodicity: Periodicity
    amount_usd: Decimal
    bcv_rate: Decimal
    bcv_rate_eur: Decimal | None = None
    bcv_rate_date: date
    bcv_rate_source: str
    bcv_rate_fetched_at: AwareDatetime
    amount_ves: Decimal
    amount_eur: Decimal | None = None
    rounding_rule: Literal["ROUND_HALF_UP"] = ROUNDING_RULE
    quoted_at: AwareDatetime

    @field_serializer("bcv_rate_fetched_at", "quoted_at")
    def serialize_quote_instants(self, value: datetime) -> SerializedInstant:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
