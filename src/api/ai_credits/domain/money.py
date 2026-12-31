from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Literal

ProviderPreference = Literal["openai", "google", "deepseek"]
TaskKind = Literal["fast", "deep"]
PaymentCurrency = Literal["USD", "VES"]

MICRO_USD_PER_USD = 1_000_000
_MICRO_FACTOR = Decimal(MICRO_USD_PER_USD)
_BPS_DENOMINATOR = Decimal(10_000)
_CENTS = Decimal("0.01")
_RATE_QUANT = Decimal("0.000001")
_USD_QUANT = Decimal("0.000001")
_INT_QUANT = Decimal("1")

# D24/D67: JPG/PNG/PDF up to 5 MiB, one capture per top-up report.
EVIDENCE_MAX_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """Deterministic fallback pricing in exact USD per 1,000,000 tokens
    (= micro-USD per single token). Used for conservative worst-case
    reservation estimation and as fallback if OpenRouter omits usage.cost."""

    input_usd_per_million: Decimal
    output_usd_per_million: Decimal


# Verified fixed ZDR model pricing (AI-O02, 2026-12-30).
MODEL_PRICING_TABLE: dict[str, ModelPricing] = {
    "openai/gpt-6-luna": ModelPricing(Decimal("0.10"), Decimal("0.50")),
    "openai/gpt-6-luna-pro": ModelPricing(Decimal("0.10"), Decimal("0.50")),
    "google/gemma-4-31b-it": ModelPricing(Decimal("0.06"), Decimal("0.10")),
    "google/gemini-helium": ModelPricing(Decimal("1.50"), Decimal("7.50")),
    "deepseek/deepseek-v4.1-flash": ModelPricing(Decimal("0.05"), Decimal("0.24")),
    "deepseek/deepseek-v4.1-flash-1214": ModelPricing(Decimal("0.15"), Decimal("0.60")),
}

# Conservative fallback pricing for custom configured slugs not listed above.
DEFAULT_MODEL_PRICING = ModelPricing(Decimal("5.00"), Decimal("25.00"))


def validate_exact_decimal(value: Decimal, max_places: int) -> Decimal:
    if not value.is_finite():
        raise ValueError("amount must be finite")
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -max_places:
        raise ValueError(f"amount admits at most {max_places} decimal places")
    return value


def usd_to_micro_usd(amount_usd: Decimal) -> int:
    if not amount_usd.is_finite() or amount_usd < 0:
        raise ValueError("amount_usd must be a non-negative finite decimal")
    return int((amount_usd * _MICRO_FACTOR).quantize(_INT_QUANT, rounding=ROUND_HALF_UP))


def micro_usd_to_usd(micro_usd: int) -> Decimal:
    if micro_usd < 0:
        raise ValueError("micro_usd must be non-negative")
    return (Decimal(micro_usd) / _MICRO_FACTOR).quantize(
        _USD_QUANT, rounding=ROUND_HALF_UP
    )


def compute_effective_ves_rate(bcv_rate_ves: Decimal, fx_spread_bps: int) -> Decimal:
    if not bcv_rate_ves.is_finite() or bcv_rate_ves <= 0:
        raise ValueError("bcv_rate_ves must be positive and finite")
    if fx_spread_bps < 0:
        raise ValueError("fx_spread_bps must be non-negative")
    multiplier = Decimal(10_000 + fx_spread_bps) / _BPS_DENOMINATOR
    return (bcv_rate_ves * multiplier).quantize(_RATE_QUANT, rounding=ROUND_HALF_UP)


def compute_ves_amount(credit_usd: Decimal, effective_rate_ves: Decimal) -> Decimal:
    if not credit_usd.is_finite() or credit_usd <= 0:
        raise ValueError("credit_usd must be positive and finite")
    if not effective_rate_ves.is_finite() or effective_rate_ves <= 0:
        raise ValueError("effective_rate_ves must be positive and finite")
    return (credit_usd * effective_rate_ves).quantize(_CENTS, rounding=ROUND_HALF_UP)


def compute_bcv_base_ves(credit_usd: Decimal, bcv_rate_ves: Decimal) -> Decimal:
    if not credit_usd.is_finite() or credit_usd <= 0:
        raise ValueError("credit_usd must be positive and finite")
    if not bcv_rate_ves.is_finite() or bcv_rate_ves <= 0:
        raise ValueError("bcv_rate_ves must be positive and finite")
    return (credit_usd * bcv_rate_ves).quantize(_CENTS, rounding=ROUND_HALF_UP)


def compute_eur_from_effective_ves(
    credit_usd: Decimal, effective_rate_ves: Decimal, bcv_rate_eur: Decimal
) -> Decimal:
    if not credit_usd.is_finite() or credit_usd <= 0:
        raise ValueError("credit_usd must be positive and finite")
    if not effective_rate_ves.is_finite() or effective_rate_ves <= 0:
        raise ValueError("effective_rate_ves must be positive and finite")
    if not bcv_rate_eur.is_finite() or bcv_rate_eur <= 0:
        raise ValueError("bcv_rate_eur must be positive and finite")
    return (credit_usd * effective_rate_ves / bcv_rate_eur).quantize(
        _CENTS, rounding=ROUND_HALF_UP
    )


def compute_eur_from_usd(
    amount_usd: Decimal, bcv_rate_ves: Decimal, bcv_rate_eur: Decimal
) -> Decimal:
    if not amount_usd.is_finite() or amount_usd <= 0:
        raise ValueError("amount_usd must be positive and finite")
    if not bcv_rate_ves.is_finite() or bcv_rate_ves <= 0:
        raise ValueError("bcv_rate_ves must be positive and finite")
    if not bcv_rate_eur.is_finite() or bcv_rate_eur <= 0:
        raise ValueError("bcv_rate_eur must be positive and finite")
    return (amount_usd * bcv_rate_ves / bcv_rate_eur).quantize(
        _CENTS, rounding=ROUND_HALF_UP
    )


def compute_billed_and_margin(
    provider_cost_micro_usd: int, markup_bps: int
) -> tuple[int, int]:
    """Return (billed_micro_usd, margin_micro_usd) preserving the exact
    accounting identity billed == provider_cost + margin and margin >= 0."""
    if provider_cost_micro_usd < 0:
        raise ValueError("provider_cost_micro_usd must be non-negative")
    if markup_bps < 0:
        raise ValueError("markup_bps must be non-negative")
    billed = int(
        (
            Decimal(provider_cost_micro_usd)
            * Decimal(10_000 + markup_bps)
            / _BPS_DENOMINATOR
        ).quantize(_INT_QUANT, rounding=ROUND_HALF_UP)
    )
    if billed < provider_cost_micro_usd:
        billed = provider_cost_micro_usd
    margin = billed - provider_cost_micro_usd
    return billed, margin


def pricing_for_model(model_slug: str) -> ModelPricing:
    return MODEL_PRICING_TABLE.get(model_slug, DEFAULT_MODEL_PRICING)


def estimate_provider_cost_micro_usd(
    model_slug: str, prompt_tokens: int, completion_tokens: int
) -> int:
    """Deterministic Decimal fallback when OpenRouter omits usage.cost.
    Since USD per 1M tokens equals micro-USD per token, the token count
    multiplies the USD/M rate directly."""
    if prompt_tokens < 0 or completion_tokens < 0:
        raise ValueError("token counts must be non-negative")
    pricing = pricing_for_model(model_slug)
    cost = (
        Decimal(prompt_tokens) * pricing.input_usd_per_million
        + Decimal(completion_tokens) * pricing.output_usd_per_million
    )
    return int(cost.quantize(_INT_QUANT, rounding=ROUND_HALF_UP))


def estimate_worst_case_reservation_micro_usd(
    model_slug: str,
    total_input_chars: int,
    message_count: int,
    max_tokens: int,
    markup_bps: int,
) -> int:
    """Conservative worst-case micro-USD hold before calling OpenRouter.
    Uses ~2 chars/token + per-message framing overhead and ROUND_CEILING so
    concurrent requests cannot overdraft available credit."""
    if total_input_chars < 0 or message_count < 1 or max_tokens < 1:
        raise ValueError("invalid reservation estimation inputs")
    if markup_bps < 0:
        raise ValueError("markup_bps must be non-negative")
    estimated_input_tokens = max(1, (total_input_chars + 1) // 2 + message_count * 16 + 64)
    pricing = pricing_for_model(model_slug)
    worst_provider_cost = (
        Decimal(estimated_input_tokens) * pricing.input_usd_per_million
        + Decimal(max_tokens) * pricing.output_usd_per_million
    )
    worst_billed = (
        worst_provider_cost * Decimal(10_000 + markup_bps) / _BPS_DENOMINATOR
    )
    reserved = int(worst_billed.quantize(_INT_QUANT, rounding=ROUND_CEILING))
    return max(1, reserved)


def resolve_model_slug(
    routing_table: dict[tuple[str, str], str],
    provider_preference: ProviderPreference,
    task_kind: TaskKind,
) -> str:
    slug = routing_table.get((provider_preference, task_kind))
    if not slug:
        raise ValueError(
            f"No configured ZDR model slug for ({provider_preference}, {task_kind})"
        )
    return slug
