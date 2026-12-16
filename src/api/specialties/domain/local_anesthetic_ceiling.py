from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import UUID7, AwareDatetime, ConfigDict, Field

from src.core.schema import BaseModel

AAPD_ANESTHETIC_REFERENCE_CODE: Literal["AAPD-LA-CEILING"] = "AAPD-LA-CEILING"
AAPD_ANESTHETIC_REFERENCE_VERSION = "AAPD-2025-ref"
DEFAULT_CARTRIDGE_VOLUME_ML = Decimal("1.8")
STALE_WEIGHT_DAYS = 180

AnestheticAgentCode = Literal[
    "lidocaine_2",
    "articaine_4",
    "mepivacaine_2",
    "mepivacaine_3",
    "prilocaine_4",
    "bupivacaine_0_5",
]
WeightSource = Literal["measured", "override", "missing"]


@dataclass(frozen=True)
class _AnestheticSpec:
    agent_code: AnestheticAgentCode
    display_name: str
    concentration_percent: Decimal
    mg_per_ml: Decimal
    max_mg_per_kg: Decimal
    absolute_max_mg: Decimal
    min_age_precaution_years: int | None
    age_precaution_message: str | None


_AAPD_CATALOG: tuple[_AnestheticSpec, ...] = (
    _AnestheticSpec(
        agent_code="lidocaine_2",
        display_name="Lidocaína 2%",
        concentration_percent=Decimal("2.0"),
        mg_per_ml=Decimal("20"),
        max_mg_per_kg=Decimal("4.4"),
        absolute_max_mg=Decimal("300"),
        min_age_precaution_years=None,
        age_precaution_message=None,
    ),
    _AnestheticSpec(
        agent_code="articaine_4",
        display_name="Articaína 4%",
        concentration_percent=Decimal("4.0"),
        mg_per_ml=Decimal("40"),
        max_mg_per_kg=Decimal("7.0"),
        absolute_max_mg=Decimal("500"),
        min_age_precaution_years=4,
        age_precaution_message=(
            "Precaución AAPD: uso de articaína no recomendado de rutina en menores de 4 años."
        ),
    ),
    _AnestheticSpec(
        agent_code="mepivacaine_2",
        display_name="Mepivacaína 2%",
        concentration_percent=Decimal("2.0"),
        mg_per_ml=Decimal("20"),
        max_mg_per_kg=Decimal("4.4"),
        absolute_max_mg=Decimal("300"),
        min_age_precaution_years=None,
        age_precaution_message=None,
    ),
    _AnestheticSpec(
        agent_code="mepivacaine_3",
        display_name="Mepivacaína 3%",
        concentration_percent=Decimal("3.0"),
        mg_per_ml=Decimal("30"),
        max_mg_per_kg=Decimal("4.4"),
        absolute_max_mg=Decimal("300"),
        min_age_precaution_years=None,
        age_precaution_message=None,
    ),
    _AnestheticSpec(
        agent_code="prilocaine_4",
        display_name="Prilocaína 4%",
        concentration_percent=Decimal("4.0"),
        mg_per_ml=Decimal("40"),
        max_mg_per_kg=Decimal("6.0"),
        absolute_max_mg=Decimal("400"),
        min_age_precaution_years=None,
        age_precaution_message=None,
    ),
    _AnestheticSpec(
        agent_code="bupivacaine_0_5",
        display_name="Bupivacaína 0.5%",
        concentration_percent=Decimal("0.5"),
        mg_per_ml=Decimal("5"),
        max_mg_per_kg=Decimal("1.3"),
        absolute_max_mg=Decimal("90"),
        min_age_precaution_years=12,
        age_precaution_message=(
            "Precaución AAPD: bupivacaína no recomendada de rutina en menores de 12 años "
            "por riesgo de lesión de tejidos blandos."
        ),
    ),
)


class DentalAnestheticCeilingQuery(BaseModel):
    weight_kg_override: Decimal | None = Field(default=None, gt=0, le=300)
    cartridge_volume_ml: Decimal = Field(
        default=DEFAULT_CARTRIDGE_VOLUME_ML,
        ge=Decimal("0.5"),
        le=Decimal("5.0"),
    )

    model_config = ConfigDict(extra="forbid", validate_default=True)


class DentalAnestheticAgentCeiling(BaseModel):
    agent_code: AnestheticAgentCode
    display_name: str
    concentration_percent: Decimal
    mg_per_ml: Decimal
    mg_per_cartridge: Decimal
    max_mg_per_kg: Decimal
    absolute_max_mg: Decimal
    weight_based_max_mg: Decimal
    effective_max_mg: Decimal
    max_cartridges_exact: Decimal
    max_cartridges_safe_floor: Decimal
    age_precaution: str | None = None

    model_config = ConfigDict(extra="forbid", validate_default=True)


class DentalAnestheticCeilingResponse(BaseModel):
    patient_id: UUID7
    evaluated_at: AwareDatetime
    reference_code: Literal["AAPD-LA-CEILING"] = AAPD_ANESTHETIC_REFERENCE_CODE
    reference_version: str = AAPD_ANESTHETIC_REFERENCE_VERSION
    cartridge_volume_ml: Decimal
    weight_kg_used: Decimal | None = None
    weight_measured_at: AwareDatetime | None = None
    weight_source: WeightSource
    patient_age_years: int | None = None
    missing_read_sections: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    agents: list[DentalAnestheticAgentCeiling] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", validate_default=True)


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _q2_down(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def _floor_quarter(value: Decimal) -> Decimal:
    quarters = (value * Decimal("4")).to_integral_value(rounding=ROUND_DOWN)
    return (quarters / Decimal("4")).quantize(Decimal("0.01"))


def evaluate_dental_anesthetic_ceiling(
    *,
    patient_id: UUID7,
    evaluated_at: datetime,
    latest_weight_kg: Decimal | None,
    latest_weight_measured_at: datetime | None,
    patient_age_years: int | None,
    missing_read_sections: list[str],
    weight_kg_override: Decimal | None = None,
    cartridge_volume_ml: Decimal = DEFAULT_CARTRIDGE_VOLUME_ML,
) -> DentalAnestheticCeilingResponse:
    """Compute non-blocking AAPD local anesthetic ceilings for all 6 catalog formulations."""
    warnings: list[str] = []
    weight_source: WeightSource
    weight_kg_used: Decimal | None = None
    weight_measured_at: datetime | None = None

    if weight_kg_override is not None:
        weight_source = "override"
        weight_kg_used = weight_kg_override
        warnings.append(
            "Se utiliza peso manual de referencia para el cálculo; no sustituye el registro clínico de mediciones."
        )
    elif latest_weight_kg is not None and latest_weight_kg > 0:
        weight_source = "measured"
        weight_kg_used = latest_weight_kg
        weight_measured_at = latest_weight_measured_at
        if (
            latest_weight_measured_at is not None
            and (evaluated_at - latest_weight_measured_at) > timedelta(days=STALE_WEIGHT_DAYS)
        ):
            warnings.append(
                "El último peso registrado tiene más de 180 días; confirme el peso actual del paciente."
            )
    else:
        weight_source = "missing"
        if "measurements" in missing_read_sections:
            warnings.append(
                "Sin permiso de lectura en mediciones; ingrese un peso manual de referencia para estimar el tope AAPD."
            )
        else:
            warnings.append(
                "No existe un peso válido registrado para el paciente; registre el peso o indique un peso manual de referencia."
            )

    agents: list[DentalAnestheticAgentCeiling] = []
    if weight_kg_used is not None:
        for spec in _AAPD_CATALOG:
            raw_mg_per_cartridge = spec.mg_per_ml * cartridge_volume_ml
            raw_weight_based_max = weight_kg_used * spec.max_mg_per_kg
            raw_effective_max = min(raw_weight_based_max, spec.absolute_max_mg)
            raw_cartridges = raw_effective_max / raw_mg_per_cartridge

            mg_per_cartridge = _q2(raw_mg_per_cartridge)
            weight_based_max_mg = _q2_down(raw_weight_based_max)
            effective_max_mg = _q2_down(raw_effective_max)
            age_precaution = None
            if (
                spec.min_age_precaution_years is not None
                and patient_age_years is not None
                and patient_age_years < spec.min_age_precaution_years
            ):
                age_precaution = spec.age_precaution_message

            agents.append(
                DentalAnestheticAgentCeiling(
                    agent_code=spec.agent_code,
                    display_name=spec.display_name,
                    concentration_percent=spec.concentration_percent,
                    mg_per_ml=spec.mg_per_ml,
                    mg_per_cartridge=mg_per_cartridge,
                    max_mg_per_kg=spec.max_mg_per_kg,
                    absolute_max_mg=spec.absolute_max_mg,
                    weight_based_max_mg=weight_based_max_mg,
                    effective_max_mg=effective_max_mg,
                    max_cartridges_exact=_q2_down(raw_cartridges),
                    max_cartridges_safe_floor=_floor_quarter(raw_cartridges),
                    age_precaution=age_precaution,
                )
            )

    return DentalAnestheticCeilingResponse(
        patient_id=patient_id,
        evaluated_at=evaluated_at,
        cartridge_volume_ml=_q2(cartridge_volume_ml),
        weight_kg_used=weight_kg_used,
        weight_measured_at=weight_measured_at,
        weight_source=weight_source,
        patient_age_years=patient_age_years,
        missing_read_sections=list(missing_read_sections),
        warnings=warnings,
        agents=agents,
    )
