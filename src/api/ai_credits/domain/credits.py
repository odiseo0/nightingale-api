from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import UUID7, ConfigDict, Field, field_validator

from src.api.ai_credits.domain.money import (
    PaymentCurrency,
    ProviderPreference,
    TaskKind,
    validate_exact_decimal,
)
from src.core.schema import BaseModel

TopupReportStatus = Literal["pending", "approved", "rejected"]
LedgerEntryKind = Literal["topup", "usage"]
LedgerEntryStatus = Literal["pending", "settled", "released", "expired"]
EvidenceContentType = Literal["image/jpeg", "image/png", "application/pdf"]


def as_entry_kind(value: str) -> LedgerEntryKind:
    if value == "topup":
        return "topup"
    if value == "usage":
        return "usage"
    raise ValueError(f"Unexpected ai_credit_ledger entry_kind: {value!r}")


def as_entry_status(value: str) -> LedgerEntryStatus:
    if value == "pending":
        return "pending"
    if value == "settled":
        return "settled"
    if value == "released":
        return "released"
    if value == "expired":
        return "expired"
    raise ValueError(f"Unexpected ai_credit_ledger status: {value!r}")


def as_provider_preference(value: str | None) -> ProviderPreference | None:
    if value is None:
        return None
    if value in ("openai", "google", "deepseek"):
        return value
    raise ValueError(f"Unexpected ai_credit_ledger provider_preference: {value!r}")


def as_task_kind(value: str | None) -> TaskKind | None:
    if value is None:
        return None
    if value in ("fast", "deep"):
        return value
    raise ValueError(f"Unexpected ai_credit_ledger task_kind: {value!r}")


def as_payment_currency(value: str) -> PaymentCurrency:
    if value == "USD":
        return "USD"
    if value == "VES":
        return "VES"
    raise ValueError(f"Unexpected ai_credits payment_currency: {value!r}")


def as_topup_status(value: str) -> TopupReportStatus:
    if value == "pending":
        return "pending"
    if value == "approved":
        return "approved"
    if value == "rejected":
        return "rejected"
    raise ValueError(f"Unexpected ai_credit_topup_reports status: {value!r}")


def as_evidence_content_type(value: str) -> EvidenceContentType:
    if value == "image/jpeg":
        return "image/jpeg"
    if value == "image/png":
        return "image/png"
    if value == "application/pdf":
        return "application/pdf"
    raise ValueError(f"Unexpected ai_credit_topup_evidences content_type: {value!r}")


class AiCreditsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AiCreditsQuoteQuery(AiCreditsModel):
    credit_usd: Annotated[
        Decimal, Field(gt=Decimal("0"), le=Decimal("10000.00"))
    ]
    currency: PaymentCurrency = "VES"

    @field_validator("credit_usd")
    @classmethod
    def _two_places(cls, value: Decimal) -> Decimal:
        return validate_exact_decimal(value, 2)


class AiCreditsQuoteResponse(AiCreditsModel):
    credit_usd: Decimal
    credit_micro_usd: Annotated[int, Field(gt=0)]
    currency: PaymentCurrency
    amount_due: Decimal
    amount_usd: Decimal | None = None
    amount_ves: Decimal | None = None
    amount_eur: Decimal | None = None
    bcv_rate_id: UUID | None = None
    bcv_rate_ves: Decimal | None = None
    bcv_rate_eur: Decimal | None = None
    bcv_rate_date: date | None = None
    bcv_rate_source: str | None = None
    bcv_rate_fetched_at: datetime | None = None
    fx_spread_bps: Annotated[int, Field(ge=0)]
    effective_rate_ves: Decimal | None = None
    quoted_at: datetime


class AiCreditTopupReportCreateRequest(AiCreditsModel):
    operation_id: UUID7
    credit_usd: Annotated[
        Decimal, Field(gt=Decimal("0"), le=Decimal("10000.00"))
    ]
    payment_currency: PaymentCurrency
    declared_paid_on: date
    declared_amount: Annotated[
        Decimal, Field(gt=Decimal("0"), le=Decimal("999999999999.99"))
    ]
    declared_method: Annotated[str, Field(min_length=1, max_length=120)]
    declared_reference_last4: Annotated[str, Field(pattern=r"^[0-9]{4}$")] | None = None
    declared_note: Annotated[str, Field(min_length=1, max_length=500)] | None = None

    @field_validator("credit_usd", "declared_amount")
    @classmethod
    def _two_places(cls, value: Decimal) -> Decimal:
        return validate_exact_decimal(value, 2)


class AiCreditTopupEvidenceView(AiCreditsModel):
    evidence_id: UUID
    content_type: Literal["image/jpeg", "image/png", "application/pdf"]
    size_bytes: Annotated[int, Field(gt=0)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    uploaded_at: datetime


class AiCreditTopupReportResponse(AiCreditsModel):
    report_id: UUID
    account_id: UUID
    status: TopupReportStatus
    credit_usd: Decimal
    credit_micro_usd: Annotated[int, Field(gt=0)]
    payment_currency: PaymentCurrency
    expected_amount: Decimal
    bcv_rate_id: UUID | None = None
    bcv_rate_ves: Decimal | None = None
    bcv_rate_date: date | None = None
    bcv_rate_fetched_at: datetime | None = None
    fx_spread_bps: Annotated[int, Field(ge=0)]
    effective_rate_ves: Decimal | None = None
    declared_paid_on: date
    declared_amount: Decimal
    declared_method: str
    declared_reference_last4: str | None = None
    declared_note: str | None = None
    evidence: AiCreditTopupEvidenceView | None = None
    reviewed_at: datetime | None = None
    verified_paid_on: date | None = None
    verified_amount: Decimal | None = None
    rejection_reason: str | None = None
    created_at: datetime
    version: Annotated[int, Field(ge=1)]


class OperatorAiCreditTopupReportView(AiCreditTopupReportResponse):
    submitted_by: UUID
    reviewed_by_operator_id: UUID | None = None


class AiCreditTopupApprovalRequest(AiCreditsModel):
    operation_id: UUID7
    expected_version: Annotated[int, Field(ge=1)]
    verified_paid_on: date
    verified_amount: Annotated[
        Decimal, Field(gt=Decimal("0"), le=Decimal("999999999999.99"))
    ]

    @field_validator("verified_amount")
    @classmethod
    def _two_places(cls, value: Decimal) -> Decimal:
        return validate_exact_decimal(value, 2)


class AiCreditTopupApprovalResult(AiCreditsModel):
    report_id: UUID
    account_id: UUID
    credited_micro_usd: Annotated[int, Field(gt=0)]
    credited_usd: Decimal
    balance_micro_usd: Annotated[int, Field(ge=0)]
    available_micro_usd: Annotated[int, Field(ge=0)]
    duplicate: bool = False


class AiCreditTopupRejectionRequest(AiCreditsModel):
    operation_id: UUID7
    expected_version: Annotated[int, Field(ge=1)]
    reason: Annotated[str, Field(min_length=1, max_length=500)]


class AiCreditTopupRejectionResult(AiCreditsModel):
    report_id: UUID
    account_id: UUID
    reason: str
    duplicate: bool = False


class AiCreditsBalanceResponse(AiCreditsModel):
    account_id: UUID
    balance_micro_usd: Annotated[int, Field(ge=0)]
    reserved_micro_usd: Annotated[int, Field(ge=0)]
    available_micro_usd: Annotated[int, Field(ge=0)]
    balance_usd: Decimal
    available_usd: Decimal
    total_credited_micro_usd: Annotated[int, Field(ge=0)]
    total_billed_micro_usd: Annotated[int, Field(ge=0)]
    updated_at: datetime | None = None
    bcv_rate_ves: Decimal | None = None
    bcv_rate_eur: Decimal | None = None
    bcv_rate_date: date | None = None


class AiCreditLedgerEntryView(AiCreditsModel):
    """Doctor-facing transparent ledger entry: shows top-up FX breakdown and
    usage provider/task/tokens/billed amount without exposing internal model
    slugs, OpenRouter provider cost, operator margin, or any prompt/PII."""

    entry_id: UUID
    entry_kind: LedgerEntryKind
    status: LedgerEntryStatus
    request_id: UUID | None = None
    topup_report_id: UUID | None = None
    provider_preference: ProviderPreference | None = None
    task_kind: TaskKind | None = None
    prompt_tokens: Annotated[int, Field(ge=0)]
    completion_tokens: Annotated[int, Field(ge=0)]
    reserved_micro_usd: Annotated[int, Field(ge=0)]
    billed_micro_usd: Annotated[int, Field(ge=0)]
    billed_usd: Decimal
    credit_micro_usd: Annotated[int, Field(ge=0)]
    credit_usd: Decimal
    payment_currency: PaymentCurrency | None = None
    paid_amount: Decimal | None = None
    bcv_rate_ves: Decimal | None = None
    effective_rate_ves: Decimal | None = None
    fx_spread_bps: Annotated[int, Field(ge=0)] | None = None
    balance_after_micro_usd: Annotated[int, Field(ge=0)]
    balance_after_usd: Decimal
    created_at: datetime
    settled_at: datetime | None = None


class OperatorAiCreditLedgerEntryView(AiCreditsModel):
    """Operator financial audit view: includes model slug, OpenRouter
    generation ID, exact provider cost, markup bps, billed amount, net margin,
    and any uncollected overrun. Never stores or exposes prompts or PII."""

    entry_id: UUID
    account_id: UUID
    entry_kind: LedgerEntryKind
    status: LedgerEntryStatus
    request_id: UUID | None = None
    topup_report_id: UUID | None = None
    provider_preference: ProviderPreference | None = None
    task_kind: TaskKind | None = None
    model_slug: str | None = None
    openrouter_generation_id: str | None = None
    prompt_tokens: Annotated[int, Field(ge=0)]
    completion_tokens: Annotated[int, Field(ge=0)]
    reserved_micro_usd: Annotated[int, Field(ge=0)]
    provider_cost_micro_usd: Annotated[int, Field(ge=0)]
    markup_bps: Annotated[int, Field(ge=0)]
    billed_micro_usd: Annotated[int, Field(ge=0)]
    margin_micro_usd: Annotated[int, Field(ge=0)]
    uncollected_micro_usd: Annotated[int, Field(ge=0)]
    credit_micro_usd: Annotated[int, Field(ge=0)]
    payment_currency: PaymentCurrency | None = None
    verified_amount: Decimal | None = None
    bcv_rate_ves: Decimal | None = None
    effective_rate_ves: Decimal | None = None
    fx_spread_bps: Annotated[int, Field(ge=0)] | None = None
    balance_after_micro_usd: Annotated[int, Field(ge=0)]
    actor_user_id: UUID | None = None
    operator_id: UUID | None = None
    expires_at: datetime | None = None
    settled_at: datetime | None = None
    created_at: datetime


class OperatorAiCreditsModelBreakdown(AiCreditsModel):
    provider_preference: ProviderPreference
    task_kind: TaskKind
    model_slug: str
    request_count: Annotated[int, Field(ge=0)]
    prompt_tokens: Annotated[int, Field(ge=0)]
    completion_tokens: Annotated[int, Field(ge=0)]
    provider_cost_micro_usd: Annotated[int, Field(ge=0)]
    billed_micro_usd: Annotated[int, Field(ge=0)]
    margin_micro_usd: Annotated[int, Field(ge=0)]
    uncollected_micro_usd: Annotated[int, Field(ge=0)]


class OperatorAiCreditsSummaryResponse(AiCreditsModel):
    total_collected_usd: Decimal
    total_collected_ves: Decimal
    total_ves_bcv_equivalent_ves: Decimal
    total_ves_fx_spread_ves: Decimal
    approved_usd_topup_count: Annotated[int, Field(ge=0)]
    approved_ves_topup_count: Annotated[int, Field(ge=0)]
    pending_topup_report_count: Annotated[int, Field(ge=0)]
    total_credited_micro_usd: Annotated[int, Field(ge=0)]
    total_billed_micro_usd: Annotated[int, Field(ge=0)]
    total_provider_cost_micro_usd: Annotated[int, Field(ge=0)]
    total_margin_micro_usd: Annotated[int, Field(ge=0)]
    total_uncollected_micro_usd: Annotated[int, Field(ge=0)]
    total_outstanding_balance_micro_usd: Annotated[int, Field(ge=0)]
    total_pending_reserved_micro_usd: Annotated[int, Field(ge=0)]
    total_liability_micro_usd: Annotated[int, Field(ge=0)]
    usage_by_model: list[OperatorAiCreditsModelBreakdown]
    generated_at: datetime
