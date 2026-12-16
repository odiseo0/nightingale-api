from functools import lru_cache
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field

from src.api.analytics.domain.references import Sex
from src.core.schema import BaseModel

AAP2017_BP_DATA_DIR = Path(__file__).resolve().parent / "data" / "aap2017_bp"
AAP2017_BP_VERSION = "AAP-2017-CPG"
AAP2017_BP_DATASET_SHA256 = (
    "61a9ad00faba8cb3bed0210fce31cd66e765992a9e7fcf015ecac857d4f997a7"
)

type BpCategory = Literal[
    "normal",
    "elevated",
    "stage_1_range",
    "stage_2_range",
    "unavailable",
]
type VitalStatus = Literal["within_reference", "below_reference", "above_reference"]


class Aap2017BpManifest(BaseModel):
    version: str
    source_url: str
    dataset_sha256: str
    file_hashes: dict[str, str]

    model_config = ConfigDict(extra="forbid")


class _Aap2017BpDataset:
    def __init__(
        self,
        manifest: Aap2017BpManifest,
        height_percentiles: list[int],
        tables: dict[str, dict[str, dict[str, dict[str, list[int]]]]],
    ) -> None:
        self.manifest = manifest
        self.height_percentiles = height_percentiles
        self.tables = tables


def _load_aap2017_bp_uncached(data_dir: Path) -> _Aap2017BpDataset:
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError(f"Falta el manifiesto AAP 2017 en {manifest_path}")
    manifest_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_hashes: dict[str, str] = dict(manifest_raw["fileHashes"])
    raw_by_name: dict[str, bytes] = {}
    for name, expected_sha in expected_hashes.items():
        file_path = data_dir / name
        if not file_path.is_file():
            raise RuntimeError(f"Falta el archivo de referencia AAP 2017: {name}")
        content = file_path.read_bytes().replace(b"\r\n", b"\n")
        actual_sha = hashlib.sha256(content).hexdigest()
        if actual_sha != expected_sha:
            raise RuntimeError(
                f"Integridad SHA-256 inválida para {name}: esperado {expected_sha}, actual {actual_sha}"
            )
        raw_by_name[name] = content

    canonical_lines = "\n".join(
        f"{name}:{expected_hashes[name]}" for name in sorted(expected_hashes)
    ) + "\n"
    computed_dataset_sha = hashlib.sha256(canonical_lines.encode("utf-8")).hexdigest()
    if computed_dataset_sha != manifest_raw["datasetSha256"]:
        raise RuntimeError("Huella global SHA-256 del paquete AAP 2017 no coincide")
    if data_dir == AAP2017_BP_DATA_DIR and computed_dataset_sha != AAP2017_BP_DATASET_SHA256:
        raise RuntimeError("Huella global SHA-256 del paquete AAP 2017 difiere de la versión fijada")

    payload = json.loads(raw_by_name["bp_tables.json"].decode("utf-8"))
    manifest = Aap2017BpManifest(
        version=str(manifest_raw["version"]),
        source_url=str(manifest_raw["sourceUrl"]),
        dataset_sha256=computed_dataset_sha,
        file_hashes=expected_hashes,
    )
    return _Aap2017BpDataset(
        manifest=manifest,
        height_percentiles=[int(x) for x in payload["heightPercentiles"]],
        tables=payload["tables"],
    )


@lru_cache(maxsize=1)
def _load_aap2017_bp_dataset() -> _Aap2017BpDataset:
    return _load_aap2017_bp_uncached(AAP2017_BP_DATA_DIR)


def verify_aap2017_bp_integrity(data_dir: Path | None = None) -> Aap2017BpManifest:
    """Verify SHA-256 integrity of AAP 2017 pediatric blood pressure tables."""
    if data_dir is None:
        return _load_aap2017_bp_dataset().manifest
    return _load_aap2017_bp_uncached(data_dir).manifest


class VitalBoundEvaluation(BaseModel):
    measured_at: str
    value: str
    unit: str
    age_group: str
    reference_min: int
    reference_max: int
    status: VitalStatus
    severity: Literal["info"] = "info"
    message: str

    model_config = ConfigDict(extra="forbid")


class PediatricBpEvaluation(BaseModel):
    measured_at: str
    systolic_mmhg: str | None = None
    diastolic_mmhg: str | None = None
    height_percentile_used: str | None = None
    p90_sbp: str | None = None
    p90_dbp: str | None = None
    p95_sbp: str | None = None
    p95_dbp: str | None = None
    category: BpCategory
    severity: Literal["info"] = "info"
    message: str
    limit_explanation: str | None = None

    model_config = ConfigDict(extra="forbid")


class PediatricVitalsResponse(BaseModel):
    patient_id: str
    evaluated_on: str
    age_days: int | None = None
    heart_rate: VitalBoundEvaluation | None = None
    respiratory_rate: VitalBoundEvaluation | None = None
    blood_pressure: PediatricBpEvaluation | None = None
    reference_version: str
    reference_sha256: str

    model_config = ConfigDict(extra="forbid")


_VITAL_RANGES: tuple[tuple[int, int, str, tuple[int, int], tuple[int, int]], ...] = (
    (0, 27, "Recién nacido (0–27 d)", (100, 205), (30, 60)),
    (28, 364, "Lactante menor (1–11 m)", (100, 180), (30, 53)),
    (365, 1094, "Lactante mayor / Preescolar temprano (1–2 a)", (98, 140), (22, 37)),
    (1095, 2189, "Preescolar (3–5 a)", (80, 120), (20, 28)),
    (2190, 4379, "Escolar (6–11 a)", (75, 118), (18, 25)),
    (4380, 6939, "Adolescente (12–18 a)", (60, 100), (12, 20)),
)


def _vital_bracket(age_days: int) -> tuple[str, tuple[int, int], tuple[int, int]] | None:
    for min_d, max_d, label, hr, rr in _VITAL_RANGES:
        if min_d <= age_days <= max_d:
            return label, hr, rr
    return None


def evaluate_heart_rate(
    age_days: int, value: float, measured_at: str
) -> VitalBoundEvaluation | None:
    bracket = _vital_bracket(age_days)
    if bracket is None:
        return None
    label, (low, high), _ = bracket
    if value < low:
        status: VitalStatus = "below_reference"
        msg = f"FC {value:g} /min por debajo del rango orientativo ({low}–{high} /min) para {label}."
    elif value > high:
        status = "above_reference"
        msg = f"FC {value:g} /min por encima del rango orientativo ({low}–{high} /min) para {label}."
    else:
        status = "within_reference"
        msg = f"FC {value:g} /min dentro del rango orientativo ({low}–{high} /min) para {label}."
    return VitalBoundEvaluation(
        measured_at=measured_at,
        value=f"{value:g}",
        unit="/min",
        age_group=label,
        reference_min=low,
        reference_max=high,
        status=status,
        message=msg,
    )


def evaluate_respiratory_rate(
    age_days: int, value: float, measured_at: str
) -> VitalBoundEvaluation | None:
    bracket = _vital_bracket(age_days)
    if bracket is None:
        return None
    label, _, (low, high) = bracket
    if value < low:
        status: VitalStatus = "below_reference"
        msg = f"FR {value:g} /min por debajo del rango orientativo ({low}–{high} /min) para {label}."
    elif value > high:
        status = "above_reference"
        msg = f"FR {value:g} /min por encima del rango orientativo ({low}–{high} /min) para {label}."
    else:
        status = "within_reference"
        msg = f"FR {value:g} /min dentro del rango orientativo ({low}–{high} /min) para {label}."
    return VitalBoundEvaluation(
        measured_at=measured_at,
        value=f"{value:g}",
        unit="/min",
        age_group=label,
        reference_min=low,
        reference_max=high,
        status=status,
        message=msg,
    )


def _interp_bp(percentiles: list[int], values: list[int], target_pct: float) -> float:
    if target_pct <= percentiles[0]:
        return float(values[0])
    if target_pct >= percentiles[-1]:
        return float(values[-1])
    for idx in range(len(percentiles) - 1):
        p0, p1 = percentiles[idx], percentiles[idx + 1]
        if p0 <= target_pct <= p1:
            frac = (target_pct - p0) / (p1 - p0)
            return values[idx] + frac * (values[idx + 1] - values[idx])
    return float(values[-1])


def evaluate_pediatric_bp(
    sex: Sex | None,
    age_years: int | None,
    height_percentile: float | None,
    systolic_mmhg: float | None,
    diastolic_mmhg: float | None,
    measured_at: str,
) -> PediatricBpEvaluation:
    sys_str = f"{systolic_mmhg:g}" if systolic_mmhg is not None else None
    dia_str = f"{diastolic_mmhg:g}" if diastolic_mmhg is not None else None

    if age_years is None:
        return PediatricBpEvaluation(
            measured_at=measured_at,
            systolic_mmhg=sys_str,
            diastolic_mmhg=dia_str,
            category="unavailable",
            message="Sin fecha de nacimiento para evaluar presión arterial pediátrica AAP 2017.",
            limit_explanation="Falta fecha de nacimiento del paciente.",
        )
    if age_years < 3 or age_years > 17:
        return PediatricBpEvaluation(
            measured_at=measured_at,
            systolic_mmhg=sys_str,
            diastolic_mmhg=dia_str,
            category="unavailable",
            message="La guía AAP 2017 aplica de 3 a 17 años.",
            limit_explanation=f"Edad {age_years} años fuera del rango AAP 2017 (3–17 años).",
        )
    if sex is None:
        return PediatricBpEvaluation(
            measured_at=measured_at,
            systolic_mmhg=sys_str,
            diastolic_mmhg=dia_str,
            category="unavailable",
            message="Falta sexo biológico al nacer para consultar tablas AAP 2017.",
            limit_explanation="Falta sexo al nacer en el perfil clínico.",
        )
    if systolic_mmhg is None and diastolic_mmhg is None:
        return PediatricBpEvaluation(
            measured_at=measured_at,
            systolic_mmhg=None,
            diastolic_mmhg=None,
            category="unavailable",
            message="Sin valores de presión arterial registrados.",
            limit_explanation="Faltan valores sistólico y diastólico.",
        )

    if age_years >= 13:
        sbp_val = systolic_mmhg
        dbp_val = diastolic_mmhg
        if (sbp_val is not None and sbp_val >= 140) or (dbp_val is not None and dbp_val >= 90):
            category: BpCategory = "stage_2_range"
            msg = "PA en rango orientativo de estadio 2 AAP 2017 (>=140/90 mmHg en >=13 años)."
        elif (sbp_val is not None and sbp_val >= 130) or (dbp_val is not None and dbp_val >= 80):
            category = "stage_1_range"
            msg = "PA en rango orientativo de estadio 1 AAP 2017 (130–139/80–89 mmHg en >=13 años)."
        elif sbp_val is not None and sbp_val >= 120 and (dbp_val is None or dbp_val < 80):
            category = "elevated"
            msg = "PA en rango orientativo elevado AAP 2017 (120–129/<80 mmHg en >=13 años)."
        else:
            category = "normal"
            msg = "PA dentro de rango orientativo normal AAP 2017 (<120/<80 mmHg en >=13 años)."
        return PediatricBpEvaluation(
            measured_at=measured_at,
            systolic_mmhg=sys_str,
            diastolic_mmhg=dia_str,
            category=category,
            message=msg,
        )

    if height_percentile is None:
        return PediatricBpEvaluation(
            measured_at=measured_at,
            systolic_mmhg=sys_str,
            diastolic_mmhg=dia_str,
            category="unavailable",
            message="Falta talla/longitud reciente para determinar el percentil de talla AAP 2017.",
            limit_explanation="Se requiere percentil de talla para edades de 3 a 12 años.",
        )

    ds = _load_aap2017_bp_dataset()
    age_table = ds.tables[sex][str(age_years)]
    pcts = ds.height_percentiles
    p90_sbp = round(_interp_bp(pcts, age_table["p90"]["sbp"], height_percentile), 1)
    p90_dbp = round(_interp_bp(pcts, age_table["p90"]["dbp"], height_percentile), 1)
    p95_sbp = round(_interp_bp(pcts, age_table["p95"]["sbp"], height_percentile), 1)
    p95_dbp = round(_interp_bp(pcts, age_table["p95"]["dbp"], height_percentile), 1)

    s2_sbp = min(p95_sbp + 12.0, 140.0)
    s2_dbp = min(p95_dbp + 12.0, 90.0)
    s1_sbp = min(p95_sbp, 130.0)
    s1_dbp = min(p95_dbp, 80.0)
    el_sbp = min(p90_sbp, 120.0)
    el_dbp = min(p90_dbp, 80.0)

    if (systolic_mmhg is not None and systolic_mmhg >= s2_sbp) or (
        diastolic_mmhg is not None and diastolic_mmhg >= s2_dbp
    ):
        category = "stage_2_range"
        msg = f"PA en rango orientativo de estadio 2 AAP 2017 (>= P95+12 o >=140/90; P95={p95_sbp:g}/{p95_dbp:g} mmHg)."
    elif (systolic_mmhg is not None and systolic_mmhg >= s1_sbp) or (
        diastolic_mmhg is not None and diastolic_mmhg >= s1_dbp
    ):
        category = "stage_1_range"
        msg = f"PA en rango orientativo de estadio 1 AAP 2017 (>= P95 o 130/80; P95={p95_sbp:g}/{p95_dbp:g} mmHg)."
    elif (systolic_mmhg is not None and systolic_mmhg >= el_sbp) or (
        diastolic_mmhg is not None and diastolic_mmhg >= el_dbp
    ):
        category = "elevated"
        msg = f"PA en rango orientativo elevado AAP 2017 (>= P90 o 120/80; P90={p90_sbp:g}/{p90_dbp:g} mmHg)."
    else:
        category = "normal"
        msg = f"PA dentro de rango orientativo normal AAP 2017 (< P90 {p90_sbp:g}/{p90_dbp:g} mmHg)."

    return PediatricBpEvaluation(
        measured_at=measured_at,
        systolic_mmhg=sys_str,
        diastolic_mmhg=dia_str,
        height_percentile_used=f"{height_percentile:.1f}",
        p90_sbp=f"{p90_sbp:g}",
        p90_dbp=f"{p90_dbp:g}",
        p95_sbp=f"{p95_sbp:g}",
        p95_dbp=f"{p95_dbp:g}",
        category=category,
        message=msg,
    )
