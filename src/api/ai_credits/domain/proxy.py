from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import UUID7, ConfigDict, Field, StringConstraints, field_validator

from src.api.ai_credits.domain.money import (
    ProviderPreference,
    TaskKind,
    validate_exact_decimal,
)
from src.core.schema import BaseModel

ProxyMessageRole = Literal["system", "user", "assistant"]


class AiProxyModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AiProxyMessage(AiProxyModel):
    """Stateless proxy message; content is never persisted or logged (D67)."""

    role: ProxyMessageRole
    content: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=64_000)
    ] = Field(repr=False)

    @field_validator("content")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value


class AiCompletionRequest(AiProxyModel):
    """Client selects only provider preference and task kind (AI-O02); the
    server resolves the fixed ZDR model slug and enforces ZDR-only routing."""

    request_id: UUID7
    provider_preference: ProviderPreference
    task_kind: TaskKind
    messages: Annotated[list[AiProxyMessage], Field(min_length=1, max_length=64)]
    max_tokens: Annotated[int, Field(default=1024, ge=1, le=8192)]
    temperature: Annotated[
        Decimal | None, Field(default=None, ge=Decimal("0"), le=Decimal("2"))
    ] = None

    @field_validator("temperature")
    @classmethod
    def _validate_temperature(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        return validate_exact_decimal(value, 3)


class AiCompletionResponse(AiProxyModel):
    """Response returned to the doctor. Does not expose internal model slugs,
    OpenRouter provider cost, operator margin, or generation ID."""

    request_id: UUID
    duplicate: bool = False
    provider_preference: ProviderPreference
    task_kind: TaskKind
    content: Annotated[str, StringConstraints(strip_whitespace=False)] | None = Field(
        default=None, repr=False
    )
    finish_reason: str | None = None
    prompt_tokens: Annotated[int, Field(ge=0)]
    completion_tokens: Annotated[int, Field(ge=0)]
    billed_micro_usd: Annotated[int, Field(ge=0)]
    billed_usd: Decimal
    balance_after_micro_usd: Annotated[int, Field(ge=0)]
    balance_after_usd: Decimal
