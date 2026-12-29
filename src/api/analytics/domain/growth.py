import math
from decimal import ROUND_HALF_UP, Decimal
from statistics import NormalDist
from typing import Literal

from pydantic import ConfigDict, Field

from src.api.analytics.domain.references import (
    INDICATOR_RANGES,
    INTERGROWTH21_PRETERM_DATASET_SHA256,
    INTERGROWTH21_PRETERM_INDICATORS,
    INTERGROWTH21_PRETERM_MAX_PMA_DAYS,
    INTERGROWTH21_PRETERM_MIN_PMA_DAYS,
    INTERGROWTH21_PRETERM_VERSION,
    WHO2006_MAX_AGE_DAYS,
    WHO2006_RECUMBENT_MAX_DAYS,
    WHO_DAYS_PER_MONTH,
    WHO_LMS_DATASET_SHA256,
    WHO_LMS_VERSION,
    Indicator,
    LenHeiMode,
    LmsParams,
    LmsRow,
    RawLms,
    ReferenceCode,
    Sex,
    lookup_intergrowth21_preterm_pma_lms,
    lookup_intergrowth21_preterm_pma_lms_raw,
    lookup_who2006_day_lms,
    lookup_who2006_day_lms_raw,
    lookup_who2006_lenhei_lms,
    lookup_who2006_lenhei_lms_raw,
    lookup_who2007_month_lms,
    lookup_who2007_month_lms_raw,
)
from src.core.schema import BaseModel

_Z_QUANT = Decimal("0.0001")
_PCT_QUANT = Decimal("0.01")
_LENHEI_ADJUSTMENT_CM = Decimal("0.7")
_TERM_PREMATURITY_DAYS = 280


class GrowthInput(BaseModel):
    reference_code: ReferenceCode | None = None
    indicator: Indicator
    sex: Sex
    age_days: int = Field(ge=0)
    value: Decimal = Field(gt=0)
    length_cm: Decimal | None = Field(default=None, gt=0)
    measurement_kind: (
        Literal["weight", "length", "height", "head_circumference", "bmi"] | None
    ) = None
    gestational_age_weeks: int | None = Field(default=None, ge=22, le=44)
    gestational_age_days: int | None = Field(default=None, ge=0, le=6)

    model_config = ConfigDict(extra="forbid")


class GrowthResult(BaseModel):
    reference_code: ReferenceCode
    indicator: Indicator
    sex: Sex
    age_days: int
    corrected_age_days: int | None = None
    postmenstrual_weeks: str | None = None
    x_value: str
    x_unit: Literal["days", "cm"]
    z_score: Decimal
    percentile: Decimal
    length_height_adjustment_cm: Decimal | None = None
    reference_version: str
    reference_sha256: str

    model_config = ConfigDict(extra="forbid")


class GrowthLimit(BaseModel):
    indicator: Indicator
    age_days: int
    corrected_age_days: int | None = None
    postmenstrual_weeks: str | None = None
    x_value: str
    x_unit: Literal["days", "cm"]
    length_height_adjustment_cm: Decimal | None = None
    limit_explanation: str

    model_config = ConfigDict(extra="forbid")


class GrowthPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    measured_at: str
    value: str
    age_days: int
    corrected_age_days: int | None = None
    postmenstrual_weeks: str | None = None
    x_value: str
    x_unit: Literal["days", "cm"]
    z_score: str | None = None
    percentile: str | None = None
    length_height_adjustment_cm: str | None = None
    limit_explanation: str | None = None
    reference_code: ReferenceCode | None = None
    source_measurement_id: str
    source_version: int


class GrowthReferenceBandPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x_value: str
    x_unit: Literal["days", "cm"]
    p3: str
    p15: str
    p50: str
    p85: str
    p97: str
    sd_neg_3: str
    sd_neg_2: str
    sd_neg_1: str
    sd_0: str
    sd_pos_1: str
    sd_pos_2: str
    sd_pos_3: str


class GrowthSignal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    severity: Literal["info"] = "info"
    message: str
    measured_at: str


class GrowthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: str
    indicator: Indicator
    reference_code: ReferenceCode | None = None
    reference_version: str | None = None
    reference_sha256: str | None = None
    uses_corrected_age: bool = False
    neonatology_module_active: bool | None = None
    velocity_g_per_day: str | None = None
    signals: list[GrowthSignal] = Field(default_factory=list)
    reference_bands: list[GrowthReferenceBandPoint] = Field(default_factory=list)
    points: list[GrowthPoint]


def compute_pma_days(
    age_days: int,
    gestational_age_weeks: int | None,
    gestational_age_days: int | None = None,
) -> int | None:
    """Return postmenstrual age in days for preterm infants (<37w)."""
    if gestational_age_weeks is None or gestational_age_weeks >= 37:
        return None
    return gestational_age_weeks * 7 + (gestational_age_days or 0) + age_days


def format_pma_weeks(pma_days: int | None) -> str | None:
    return _format_pma_weeks(pma_days)


def _format_pma_weeks(pma_days: int | None) -> str | None:
    if pma_days is None:
        return None
    return str((Decimal(pma_days) / Decimal(7)).quantize(Decimal("0.1")))


def compute_corrected_age_days(
    age_days: int,
    gestational_age_weeks: int | None,
    gestational_age_days: int | None = None,
) -> int | None:
    """Return WHO-corrected age in days for preterms (<37w) up to 24 months (<=730d)."""
    if (
        gestational_age_weeks is None
        or gestational_age_weeks >= 37
        or age_days > WHO2006_RECUMBENT_MAX_DAYS
    ):
        return None
    gestation_total_days = gestational_age_weeks * 7 + (gestational_age_days or 0)
    return age_days - (_TERM_PREMATURITY_DAYS - gestation_total_days)


def adjust_length_height_cm(
    measured_cm: Decimal,
    measurement_kind: Literal["length", "height"],
    effective_age_days: int,
) -> tuple[Decimal, Decimal | None]:
    """Apply WHO 0.7 cm conversion when posture disagrees with the 731-day cutoff."""
    if (
        effective_age_days <= WHO2006_RECUMBENT_MAX_DAYS
        and measurement_kind == "height"
    ):
        return measured_cm + _LENHEI_ADJUSTMENT_CM, _LENHEI_ADJUSTMENT_CM
    if effective_age_days > WHO2006_RECUMBENT_MAX_DAYS and measurement_kind == "length":
        return measured_cm - _LENHEI_ADJUSTMENT_CM, -_LENHEI_ADJUSTMENT_CM
    return measured_cm, None


def z_score_from_lms(value: Decimal, row: LmsParams | LmsRow) -> Decimal:
    """Compute raw Box-Cox LMS Z-score."""
    ratio = value / row.mu
    if row.lambda_ == 0:
        return ratio.ln() / row.sigma
    lam = float(row.lambda_)
    sig = float(row.sigma)
    return Decimal(str(((float(ratio) ** lam) - 1.0) / (lam * sig)))


def _calc_sd_value(row: LmsParams | LmsRow, sd: int) -> float:
    mu = float(row.mu)
    sig = float(row.sigma)
    if row.lambda_ == 0:
        return mu * math.exp(sig * sd)
    lam = float(row.lambda_)
    return mu * ((1.0 + lam * sig * sd) ** (1.0 / lam))


def adjusted_z_score_from_lms(value: Decimal, row: LmsParams | LmsRow) -> Decimal:
    """Compute WHO-adjusted Z-score applying SD23 linear tail extrapolation for |Z| > 3."""
    z = z_score_from_lms(value, row)
    if z > Decimal(3):
        sd3_pos = _calc_sd_value(row, 3)
        sd23_pos = sd3_pos - _calc_sd_value(row, 2)
        return Decimal(str(3.0 + ((float(value) - sd3_pos) / sd23_pos)))
    if z < Decimal(-3):
        sd3_neg = _calc_sd_value(row, -3)
        sd23_neg = _calc_sd_value(row, -2) - sd3_neg
        return Decimal(str(-3.0 + ((float(value) - sd3_neg) / sd23_neg)))
    return z


def percentile_from_z_score(z_score: Decimal) -> Decimal:
    """Convert Z-score to standard normal percentile (0.00..100.00)."""
    pct = 0.5 * math.erfc(-float(z_score) / math.sqrt(2.0)) * 100.0
    return Decimal(str(pct)).quantize(_PCT_QUANT)


def _limit(
    input: GrowthInput,
    corrected_age_days: int | None,
    x_value: str,
    x_unit: Literal["days", "cm"],
    explanation: str,
    adjustment_cm: Decimal | None = None,
    postmenstrual_weeks: str | None = None,
) -> GrowthLimit:
    return GrowthLimit(
        indicator=input.indicator,
        age_days=input.age_days,
        corrected_age_days=corrected_age_days,
        postmenstrual_weeks=postmenstrual_weeks,
        x_value=x_value,
        x_unit=x_unit,
        length_height_adjustment_cm=adjustment_cm,
        limit_explanation=explanation,
    )


def _compute_intergrowth21_preterm(
    input: GrowthInput,
    corrected_age_days: int | None,
    pma_days: int | None,
    pma_weeks: str | None,
) -> GrowthResult | GrowthLimit:
    if pma_days is None:
        return _limit(
            input,
            corrected_age_days,
            str(input.age_days),
            "days",
            "INTERGROWTH-21st Preterm aplica únicamente a nacidos prematuros (<37 semanas de gestación).",
            postmenstrual_weeks=pma_weeks,
        )
    if input.indicator not in INTERGROWTH21_PRETERM_INDICATORS:
        return _limit(
            input,
            corrected_age_days,
            str(pma_days),
            "days",
            "INTERGROWTH-21st Preterm solo publica peso, longitud y perímetro cefálico (no IMC ni peso/longitud).",
            postmenstrual_weeks=pma_weeks,
        )
    if not (
        INTERGROWTH21_PRETERM_MIN_PMA_DAYS
        <= pma_days
        <= INTERGROWTH21_PRETERM_MAX_PMA_DAYS
    ):
        return _limit(
            input,
            corrected_age_days,
            str(pma_days),
            "days",
            (
                f"Edad postmenstrual fuera del rango publicado "
                f"(27–64 semanas / {INTERGROWTH21_PRETERM_MIN_PMA_DAYS}–{INTERGROWTH21_PRETERM_MAX_PMA_DAYS} días) "
                f"para {input.indicator} en intergrowth21_preterm; no se extrapola."
            ),
            postmenstrual_weeks=pma_weeks,
        )

    adjustment_cm: Decimal | None = None
    target_value = input.value

    row = lookup_intergrowth21_preterm_pma_lms(input.indicator, input.sex, pma_days)
    if row is None:
        return _limit(
            input,
            corrected_age_days,
            str(pma_days),
            "days",
            "Los parámetros INTERGROWTH-21st Preterm verificados no cubren este punto.",
            adjustment_cm=adjustment_cm,
            postmenstrual_weeks=pma_weeks,
        )

    # Exact normal/log-normal Z-score without WHO SD23 adjustment.
    z = z_score_from_lms(target_value, row)
    return GrowthResult(
        reference_code="intergrowth21_preterm",
        indicator=input.indicator,
        sex=input.sex,
        age_days=input.age_days,
        corrected_age_days=corrected_age_days,
        postmenstrual_weeks=pma_weeks,
        x_value=str(pma_days),
        x_unit="days",
        z_score=z.quantize(_Z_QUANT),
        percentile=percentile_from_z_score(z),
        length_height_adjustment_cm=adjustment_cm,
        reference_version=INTERGROWTH21_PRETERM_VERSION,
        reference_sha256=INTERGROWTH21_PRETERM_DATASET_SHA256,
    )


def _resolve_reference_code(
    input: GrowthInput, effective_age_days: int
) -> ReferenceCode:
    if input.reference_code is not None:
        return input.reference_code
    if effective_age_days <= WHO2006_MAX_AGE_DAYS:
        return "who2006"
    if input.indicator in ("weight_for_age", "length_height_for_age", "bmi_for_age"):
        return "who2007"
    return "who2006"


def compute_growth(input: GrowthInput) -> GrowthResult | GrowthLimit:
    corrected_age_days = compute_corrected_age_days(
        input.age_days, input.gestational_age_weeks, input.gestational_age_days
    )
    pma_days = compute_pma_days(
        input.age_days, input.gestational_age_weeks, input.gestational_age_days
    )
    pma_weeks = _format_pma_weeks(pma_days)
    effective_age_days = (
        corrected_age_days if corrected_age_days is not None else input.age_days
    )

    if input.reference_code == "intergrowth21_preterm":
        return _compute_intergrowth21_preterm(
            input, corrected_age_days, pma_days, pma_weeks
        )

    if effective_age_days < 0:
        if (
            input.reference_code is None
            and pma_days is not None
            and input.indicator in INTERGROWTH21_PRETERM_INDICATORS
        ):
            return _compute_intergrowth21_preterm(
                input, corrected_age_days, pma_days, pma_weeks
            )
        return _limit(
            input,
            corrected_age_days,
            str(effective_age_days),
            "days",
            "Edad gestacional corregida menor a 0 días (aún no alcanza edad de término para tablas OMS 2006); no se extrapola.",
            postmenstrual_weeks=pma_weeks,
        )

    reference_code = _resolve_reference_code(input, effective_age_days)
    adjustment_cm: Decimal | None = None
    target_value = input.value

    if input.indicator == "weight_for_length":
        if input.length_cm is None:
            return _limit(
                input,
                corrected_age_days,
                str(effective_age_days),
                "days",
                "Falta longitud o talla de la misma fecha para peso para longitud/talla.",
            )
        measured_lenhei = input.length_cm
        if input.measurement_kind in ("length", "height"):
            measured_lenhei, adjustment_cm = adjust_length_height_cm(
                measured_lenhei, input.measurement_kind, effective_age_days
            )
        if reference_code != "who2006":
            return _limit(
                input,
                corrected_age_days,
                str(measured_lenhei),
                "cm",
                "La referencia no publica este indicador.",
                adjustment_cm,
            )
        if effective_age_days > WHO2006_MAX_AGE_DAYS:
            return _limit(
                input,
                corrected_age_days,
                str(measured_lenhei),
                "cm",
                (
                    f"Edad fuera del rango publicado (0–{WHO2006_MAX_AGE_DAYS} días) "
                    f"para {input.indicator} en {reference_code}; no se extrapola."
                ),
                adjustment_cm,
            )
        mode: LenHeiMode = (
            "length" if effective_age_days <= WHO2006_RECUMBENT_MAX_DAYS else "height"
        )
        row = lookup_who2006_lenhei_lms(input.sex, measured_lenhei, mode)
        if row is None:
            min_cm, max_cm = (45, 110) if mode == "length" else (65, 120)
            return _limit(
                input,
                corrected_age_days,
                str(measured_lenhei),
                "cm",
                (
                    f"Longitud/talla fuera del rango publicado ({min_cm}–{max_cm} cm) "
                    f"para {input.indicator} en {reference_code}; no se extrapola."
                ),
                adjustment_cm,
            )
        x_value = (
            f"{measured_lenhei.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP):.1f}"
        )
        x_unit: Literal["days", "cm"] = "cm"
    else:
        if input.indicator == "length_height_for_age" and input.measurement_kind in (
            "length",
            "height",
        ):
            target_value, adjustment_cm = adjust_length_height_cm(
                input.value, input.measurement_kind, effective_age_days
            )

        bounds = INDICATOR_RANGES.get((reference_code, input.indicator))
        if bounds is None:
            return _limit(
                input,
                corrected_age_days,
                str(effective_age_days),
                "days",
                "La referencia no publica este indicador.",
                adjustment_cm,
            )

        x_value = str(effective_age_days)
        x_unit = "days"

        if reference_code == "who2006":
            low_d, high_d = bounds
            if not low_d <= effective_age_days <= high_d:
                return _limit(
                    input,
                    corrected_age_days,
                    x_value,
                    x_unit,
                    (
                        f"Edad fuera del rango publicado ({low_d}–{high_d} días) "
                        f"para {input.indicator} en {reference_code}; no se extrapola."
                    ),
                    adjustment_cm,
                )
            row = lookup_who2006_day_lms(input.indicator, input.sex, effective_age_days)
        else:
            age_months = Decimal(effective_age_days) / WHO_DAYS_PER_MONTH
            low_m, high_m = bounds
            if age_months < Decimal(low_m) or age_months > Decimal(high_m):
                return _limit(
                    input,
                    corrected_age_days,
                    x_value,
                    x_unit,
                    (
                        f"Edad fuera del rango publicado ({low_m}–{high_m} meses) "
                        f"para {input.indicator} en {reference_code}; no se extrapola."
                    ),
                    adjustment_cm,
                )
            row = lookup_who2007_month_lms(input.indicator, input.sex, age_months)

        if row is None:
            return _limit(
                input,
                corrected_age_days,
                x_value,
                x_unit,
                "Los parámetros LMS verificados no cubren este punto.",
                adjustment_cm,
            )

    if input.indicator in ("weight_for_age", "weight_for_length", "bmi_for_age"):
        z = adjusted_z_score_from_lms(target_value, row)
    else:
        z = z_score_from_lms(target_value, row)

    z_quantized = z.quantize(_Z_QUANT)
    percentile = percentile_from_z_score(z)
    bounded_pma_weeks = (
        pma_weeks
        if pma_days is not None and pma_days <= INTERGROWTH21_PRETERM_MAX_PMA_DAYS
        else None
    )

    return GrowthResult(
        reference_code=reference_code,
        indicator=input.indicator,
        sex=input.sex,
        age_days=input.age_days,
        corrected_age_days=corrected_age_days,
        postmenstrual_weeks=bounded_pma_weeks,
        x_value=x_value,
        x_unit=x_unit,
        z_score=z_quantized,
        percentile=percentile,
        length_height_adjustment_cm=adjustment_cm,
        reference_version=WHO_LMS_VERSION,
        reference_sha256=WHO_LMS_DATASET_SHA256,
    )


_STD_NORMAL = NormalDist()
_BAND_Z_P3 = _STD_NORMAL.inv_cdf(0.03)
_BAND_Z_P15 = _STD_NORMAL.inv_cdf(0.15)
_BAND_Z_P85 = _STD_NORMAL.inv_cdf(0.85)
_BAND_Z_P97 = _STD_NORMAL.inv_cdf(0.97)
_WHO2007_MIN_DAY = 1827
_WHO2007_WFA_MAX_DAY = 3652
_WHO2007_MAX_DAY = 6939


def value_from_lms_z(row: LmsParams | LmsRow, z: float) -> Decimal:
    """Compute value corresponding to Z-score from LMS parameters."""
    mu = float(row.mu)
    sig = float(row.sigma)
    if row.lambda_ == 0:
        raw = mu * math.exp(sig * z)
    else:
        lam = float(row.lambda_)
        raw = mu * ((1.0 + lam * sig * z) ** (1.0 / lam))
    return Decimal(str(raw)).quantize(_Z_QUANT)


def _round_half_away_int(value: float) -> int:
    # Parity rule #2 (AUD-41): half-away-from-zero integer rounding (matches Rust f64::round).
    if value >= 0.0:
        return math.floor(value + 0.5)
    return math.ceil(value - 0.5)


def _sample_int_grid(
    domain_min: int,
    domain_max: int,
    win_min: int | None,
    win_max: int | None,
    pad: int,
    target_points: int,
    *,
    min_target: int = 40,
) -> list[int]:
    n = max(min_target, min(60, target_points))
    if win_min is None or win_max is None:
        lo, hi = domain_min, domain_max
    else:
        span = max(win_max - win_min, 0)
        margin = max(pad, _round_half_away_int(span * 0.1))
        lo = max(domain_min, win_min - margin)
        hi = min(domain_max, win_max + margin)

    min_span = n - 1
    if hi - lo < min_span:
        center = (lo + hi) // 2
        lo = max(domain_min, center - min_span // 2)
        hi = min(domain_max, lo + min_span)
        lo = max(domain_min, hi - min_span)

    if hi - lo <= min_span:
        return list(range(lo, hi + 1))

    grid = sorted(
        {lo + _round_half_away_int((hi - lo) * i / (n - 1)) for i in range(n)}
    )
    return grid


def _raw_lms_value_str(lam: float, mu: float, sig: float, z: float) -> str:
    if lam == 0.0:
        raw = mu * math.exp(sig * z)
    else:
        raw = mu * ((1.0 + lam * sig * z) ** (1.0 / lam))
    return f"{raw:.4f}"


def sample_growth_reference_bands(
    reference_code: ReferenceCode,
    indicator: Indicator,
    sex: Sex,
    window_min_x: Decimal | None = None,
    window_max_x: Decimal | None = None,
    lenhei_mode: LenHeiMode = "length",
    target_points: int = 50,
    min_target: int = 40,
) -> list[GrowthReferenceBandPoint]:
    """Sample deterministic 40-60 point percentile and SD reference bands from verified LMS."""
    rows: list[tuple[str, Literal["days", "cm"], RawLms | None]]
    if reference_code == "intergrowth21_preterm":
        if indicator not in INTERGROWTH21_PRETERM_INDICATORS:
            return []
        domain_min, domain_max = (
            INTERGROWTH21_PRETERM_MIN_PMA_DAYS,
            INTERGROWTH21_PRETERM_MAX_PMA_DAYS,
        )
        grid = _sample_int_grid(
            domain_min,
            domain_max,
            int(window_min_x) if window_min_x is not None else None,
            int(window_max_x) if window_max_x is not None else None,
            pad=28,
            target_points=target_points,
            min_target=min_target,
        )
        rows = [
            (
                str(d),
                "days",
                lookup_intergrowth21_preterm_pma_lms_raw(indicator, sex, d),
            )
            for d in grid
        ]
    elif reference_code == "who2006" and indicator == "weight_for_length":
        min_cm, max_cm = (450, 1100) if lenhei_mode == "length" else (650, 1200)
        grid = _sample_int_grid(
            min_cm,
            max_cm,
            math.floor(float(window_min_x) * 10.0)
            if window_min_x is not None
            else None,
            math.ceil(float(window_max_x) * 10.0) if window_max_x is not None else None,
            pad=100,
            target_points=target_points,
            min_target=min_target,
        )
        rows = [
            (
                f"{t / 10.0:.1f}",
                "cm",
                lookup_who2006_lenhei_lms_raw(sex, t / 10.0, lenhei_mode),
            )
            for t in grid
        ]
    elif reference_code == "who2006":
        if (reference_code, indicator) not in INDICATOR_RANGES:
            return []
        grid = _sample_int_grid(
            0,
            WHO2006_MAX_AGE_DAYS,
            int(window_min_x) if window_min_x is not None else None,
            int(window_max_x) if window_max_x is not None else None,
            pad=90,
            target_points=target_points,
            min_target=min_target,
        )
        rows = [
            (str(d), "days", lookup_who2006_day_lms_raw(indicator, sex, d))
            for d in grid
        ]
    elif reference_code == "who2007":
        if (reference_code, indicator) not in INDICATOR_RANGES:
            return []
        domain_max = (
            _WHO2007_WFA_MAX_DAY if indicator == "weight_for_age" else _WHO2007_MAX_DAY
        )
        grid = _sample_int_grid(
            _WHO2007_MIN_DAY,
            domain_max,
            int(window_min_x) if window_min_x is not None else None,
            int(window_max_x) if window_max_x is not None else None,
            pad=90,
            target_points=target_points,
            min_target=min_target,
        )
        days_per_month = float(WHO_DAYS_PER_MONTH)
        rows = [
            (
                str(d),
                "days",
                lookup_who2007_month_lms_raw(indicator, sex, d / days_per_month),
            )
            for d in grid
        ]
    else:
        return []

    bands: list[GrowthReferenceBandPoint] = []
    for x_val, x_unit, lms in rows:
        if lms is None:
            continue
        lam, mu, sig = lms
        p50_str = f"{mu:.4f}"
        bands.append(
            GrowthReferenceBandPoint.model_construct(
                x_value=x_val,
                x_unit=x_unit,
                p3=_raw_lms_value_str(lam, mu, sig, _BAND_Z_P3),
                p15=_raw_lms_value_str(lam, mu, sig, _BAND_Z_P15),
                p50=p50_str,
                p85=_raw_lms_value_str(lam, mu, sig, _BAND_Z_P85),
                p97=_raw_lms_value_str(lam, mu, sig, _BAND_Z_P97),
                sd_neg_3=_raw_lms_value_str(lam, mu, sig, -3.0),
                sd_neg_2=_raw_lms_value_str(lam, mu, sig, -2.0),
                sd_neg_1=_raw_lms_value_str(lam, mu, sig, -1.0),
                sd_0=p50_str,
                sd_pos_1=_raw_lms_value_str(lam, mu, sig, 1.0),
                sd_pos_2=_raw_lms_value_str(lam, mu, sig, 2.0),
                sd_pos_3=_raw_lms_value_str(lam, mu, sig, 3.0),
            )
        )
    return bands


def sample_mixed_who_reference_bands(
    indicator: Indicator,
    sex: Sex,
    who2006_min_x: Decimal,
    who2007_max_x: Decimal,
) -> list[GrowthReferenceBandPoint]:
    """Sample combined who2006 + who2007 reference bands spanning the 5-year handoff (AUD-16)."""
    if indicator not in ("weight_for_age", "length_height_for_age", "bmi_for_age"):
        return []
    first = sample_growth_reference_bands(
        reference_code="who2006",
        indicator=indicator,
        sex=sex,
        window_min_x=who2006_min_x,
        window_max_x=Decimal(WHO2006_MAX_AGE_DAYS),
        target_points=25,
        min_target=20,
    )
    second = sample_growth_reference_bands(
        reference_code="who2007",
        indicator=indicator,
        sex=sex,
        window_min_x=Decimal(_WHO2007_MIN_DAY),
        window_max_x=who2007_max_x,
        target_points=25,
        min_target=20,
    )
    dedup: dict[int, GrowthReferenceBandPoint] = {}
    for band in [*first, *second]:
        dedup[int(band.x_value)] = band
    return [dedup[k] for k in sorted(dedup)]


_MAJOR_PERCENTILE_LANES: tuple[Decimal, ...] = (
    Decimal(3),
    Decimal(10),
    Decimal(25),
    Decimal(50),
    Decimal(75),
    Decimal(90),
    Decimal(97),
)


def _percentile_lane_index(pct: Decimal) -> int:
    idx = 0
    for lane in _MAJOR_PERCENTILE_LANES:
        if pct >= lane:
            idx += 1
        else:
            break
    return idx


def evaluate_growth_signals(
    indicator: Indicator,
    points: list[GrowthPoint],
    birth_weight_g: int | None = None,
) -> tuple[str | None, list[GrowthSignal]]:
    """Compute non-blocking pediatric growth velocity (g/day) and percentile-lane signals (D34)."""
    signals: list[GrowthSignal] = []
    velocity_g_per_day: str | None = None

    if indicator == "weight_for_age" and len(points) >= 2:
        last = points[-1]
        prev = next(
            (p for p in reversed(points[:-1]) if p.age_days < last.age_days),
            None,
        )
        if prev is not None:
            delta_days = last.age_days - prev.age_days
            delta_g = (Decimal(last.value) - Decimal(prev.value)) * Decimal(1000)
            # Parity rule #1 (AUD-41): ROUND_HALF_UP to 0.1 g/day before comparing < 20.0.
            vel = (delta_g / Decimal(delta_days)).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
            velocity_g_per_day = str(vel)
            if 15 <= last.age_days <= 90 and delta_days >= 3 and vel < Decimal("20.0"):
                signals.append(
                    GrowthSignal(
                        code="growth_velocity_low",
                        message=f"Velocidad ponderal baja en el primer trimestre ({velocity_g_per_day} g/día; esperado ~25–35 g/día).",
                        measured_at=last.measured_at,
                    )
                )

    if (
        indicator == "weight_for_age"
        and birth_weight_g is not None
        and birth_weight_g > 0
    ):
        bw_kg = Decimal(birth_weight_g) / Decimal(1000)
        for pt in points:
            w_kg = Decimal(pt.value)
            if 1 <= pt.age_days <= 13:
                loss_pct = ((bw_kg - w_kg) / bw_kg) * Decimal(100)
                if loss_pct > Decimal(10):
                    signals.append(
                        GrowthSignal(
                            code="neonatal_excessive_weight_loss",
                            message=f"Pérdida ponderal neonatal de {loss_pct.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}% respecto al peso al nacer (>10%).",
                            measured_at=pt.measured_at,
                        )
                    )
            elif 14 <= pt.age_days <= 30 and w_kg < bw_kg:
                signals.append(
                    GrowthSignal(
                        code="neonatal_weight_recovery_delayed",
                        message="Peso aún por debajo del peso al nacer desde el día 14.",
                        measured_at=pt.measured_at,
                    )
                )

    valid_pct_points = [pt for pt in points if pt.percentile is not None]
    if valid_pct_points:
        prev_ref = valid_pct_points[0].reference_code
        peak_pt = valid_pct_points[0]
        peak_lane = _percentile_lane_index(Decimal(peak_pt.percentile))  # type: ignore[arg-type]
        trough_pt = valid_pct_points[0]
        trough_lane = peak_lane
        for curr_pt in valid_pct_points[1:]:
            curr_lane = _percentile_lane_index(Decimal(curr_pt.percentile))  # type: ignore[arg-type]
            # AUD-40: keep percentile-lane tracking across who2006 <-> who2007 handoff;
            # only reset when entering or leaving intergrowth21_preterm.
            if (prev_ref == "intergrowth21_preterm") != (
                curr_pt.reference_code == "intergrowth21_preterm"
            ):
                prev_ref = curr_pt.reference_code
                peak_pt = curr_pt
                peak_lane = curr_lane
                trough_pt = curr_pt
                trough_lane = curr_lane
                continue
            prev_ref = curr_pt.reference_code
            drop = curr_lane - peak_lane
            rise = curr_lane - trough_lane
            if drop <= -2:
                signals.append(
                    GrowthSignal(
                        code="percentile_lane_crossing_down",
                        message=f"Cruce descendente de {abs(drop)} carriles de percentil ({peak_pt.percentile} -> {curr_pt.percentile}).",
                        measured_at=curr_pt.measured_at,
                    )
                )
                peak_pt = curr_pt
                peak_lane = curr_lane
                trough_pt = curr_pt
                trough_lane = curr_lane
            elif rise >= 2:
                signals.append(
                    GrowthSignal(
                        code="percentile_lane_crossing_up",
                        message=f"Cruce ascendente de {rise} carriles de percentil ({trough_pt.percentile} -> {curr_pt.percentile}).",
                        measured_at=curr_pt.measured_at,
                    )
                )
                peak_pt = curr_pt
                peak_lane = curr_lane
                trough_pt = curr_pt
                trough_lane = curr_lane
            else:
                if curr_lane > peak_lane:
                    peak_pt = curr_pt
                    peak_lane = curr_lane
                if curr_lane < trough_lane:
                    trough_pt = curr_pt
                    trough_lane = curr_lane

    return velocity_g_per_day, signals
