"""Official WHO 2006 and WHO 2007 LMS growth standards loader and SHA-256 verifier.

Sources:
- WHO Child Growth Standards (0-5 years):
  https://www.who.int/tools/child-growth-standards
  Repository: WorldHealthOrganization/anthro (commit b776d8a12b1c97369c748b561159fd2ec4f4db58, GPL-3)
- WHO Reference 2007 (5-19 years):
  https://www.who.int/tools/growth-reference-data-for-5to19-years
  Repository: WorldHealthOrganization/anthroplus (commit 7cfcdb39026e9a55de55732bc3cf14c82261bcf7, GPL-3)
"""

from decimal import Decimal
from functools import lru_cache
import hashlib
import json
from math import floor
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field

from src.core.schema import BaseModel

ReferenceCode = Literal["who2006", "who2007"]
Sex = Literal["male", "female"]
Indicator = Literal[
    "weight_for_age",
    "length_height_for_age",
    "weight_for_length",
    "bmi_for_age",
    "head_circumference_for_age",
]
Metric = Literal["median", "sd", "z_scores", "percentiles"]
LenHeiMode = Literal["length", "height"]

WHO_LMS_VERSION = "who2006-who2007-lms-20261211"
WHO_LMS_DATASET_SHA256 = (
    "babc7244de29a778656d4d13ea026d32fb26ea2d0654ca8a6ee73b192e3d9418"
)
WHO_LMS_DATA_DIR = Path(__file__).resolve().parent / "data" / "who_lms"
WHO_DAYS_PER_MONTH = Decimal("30.4375")
WHO2006_MAX_AGE_DAYS = 1826
WHO2006_RECUMBENT_MAX_DAYS = 730

INDICATOR_RANGES: dict[tuple[ReferenceCode, Indicator], tuple[int, int]] = {
    ("who2006", "weight_for_age"): (0, WHO2006_MAX_AGE_DAYS),
    ("who2006", "length_height_for_age"): (0, WHO2006_MAX_AGE_DAYS),
    ("who2006", "weight_for_length"): (45, 120),
    ("who2006", "bmi_for_age"): (0, WHO2006_MAX_AGE_DAYS),
    ("who2006", "head_circumference_for_age"): (0, WHO2006_MAX_AGE_DAYS),
    ("who2007", "weight_for_age"): (60, 120),
    ("who2007", "length_height_for_age"): (60, 228),
    ("who2007", "bmi_for_age"): (60, 228),
}

_SEX_MAP: dict[str, Sex] = {"1": "male", "2": "female"}


class LmsParams(BaseModel):
    lambda_: Decimal
    mu: Decimal
    sigma: Decimal

    model_config = ConfigDict(extra="forbid")


class LmsRow(BaseModel):
    reference_code: ReferenceCode
    indicator: Indicator
    sex: Sex
    age_days: int = Field(ge=0)
    lambda_: Decimal
    mu: Decimal
    sigma: Decimal

    model_config = ConfigDict(extra="forbid")


class ReferenceValue(BaseModel):
    reference_code: ReferenceCode
    indicator: Indicator
    sex: Sex
    age_days: int = Field(ge=0)
    metric: Metric
    value: Decimal

    model_config = ConfigDict(extra="forbid")


class WhoLmsManifest(BaseModel):
    version: str
    dataset_sha256: str
    file_hashes: dict[str, str]
    total_rows: int = Field(ge=1)

    model_config = ConfigDict(extra="forbid")


class _WhoDataset:
    __slots__ = (
        "manifest",
        "who2006_days",
        "who2006_lenhei",
        "who2007_months",
    )

    def __init__(
        self,
        manifest: WhoLmsManifest,
        who2006_days: dict[tuple[Indicator, Sex, int], LmsParams],
        who2006_lenhei: dict[tuple[LenHeiMode, Sex, int], LmsParams],
        who2007_months: dict[tuple[Indicator, Sex, int], LmsParams],
    ) -> None:
        self.manifest = manifest
        self.who2006_days = who2006_days
        self.who2006_lenhei = who2006_lenhei
        self.who2007_months = who2007_months


def _parse_tsv_rows(raw_bytes: bytes) -> list[list[str]]:
    lines = [
        line
        for line in raw_bytes.decode("utf-8").splitlines()
        if line.strip()
    ]
    if len(lines) < 2:
        raise RuntimeError("Archivo LMS OMS vacío o sin encabezado")
    return [line.split("\t") for line in lines[1:]]


def _load_who_dataset_uncached(data_dir: Path) -> _WhoDataset:
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError(f"Falta el manifiesto LMS OMS en {manifest_path}")

    manifest_raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_spec = manifest_raw.get("files")
    if not isinstance(files_spec, dict) or not files_spec:
        raise RuntimeError("Manifiesto LMS OMS inválido: falta el catálogo de archivos")

    file_hashes: dict[str, str] = {}
    combined = hashlib.sha256()
    raw_by_name: dict[str, bytes] = {}
    total_rows = 0

    for name in sorted(files_spec):
        entry = files_spec[name]
        file_path = data_dir / name
        if not file_path.is_file():
            raise RuntimeError(f"Falta el archivo LMS OMS requerido: {name}")
        raw_bytes = file_path.read_bytes().replace(b"\r\n", b"\n")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        expected_digest = entry.get("sha256")
        if digest != expected_digest:
            raise RuntimeError(
                f"Integridad SHA-256 inválida para {name}: esperado {expected_digest}, obtenido {digest}"
            )
        file_hashes[name] = digest
        raw_by_name[name] = raw_bytes
        combined.update(f"{name}\0{digest}\n".encode("utf-8"))

    computed_dataset_sha = combined.hexdigest()
    manifest_sha = manifest_raw.get("datasetSha256")
    if computed_dataset_sha != manifest_sha:
        raise RuntimeError(
            f"SHA-256 global del manifiesto LMS no coincide: esperado {manifest_sha}, obtenido {computed_dataset_sha}"
        )
    if data_dir == WHO_LMS_DATA_DIR and computed_dataset_sha != WHO_LMS_DATASET_SHA256:
        raise RuntimeError(
            f"SHA-256 global del dataset OMS difiere del esperado por el código: {computed_dataset_sha}"
        )

    who2006_days: dict[tuple[Indicator, Sex, int], LmsParams] = {}
    who2006_lenhei: dict[tuple[LenHeiMode, Sex, int], LmsParams] = {}
    who2007_months: dict[tuple[Indicator, Sex, int], LmsParams] = {}

    day_files: tuple[tuple[str, Indicator], ...] = (
        ("weianthro.txt", "weight_for_age"),
        ("lenanthro.txt", "length_height_for_age"),
        ("bmianthro.txt", "bmi_for_age"),
        ("hcanthro.txt", "head_circumference_for_age"),
    )
    for name, indicator in day_files:
        rows = _parse_tsv_rows(raw_by_name[name])
        total_rows += len(rows)
        for cols in rows:
            sex = _SEX_MAP[cols[0]]
            age_days = int(cols[1])
            who2006_days[(indicator, sex, age_days)] = LmsParams(
                lambda_=Decimal(cols[2]),
                mu=Decimal(cols[3]),
                sigma=Decimal(cols[4]),
            )

    lenhei_files: tuple[tuple[str, LenHeiMode], ...] = (
        ("wflanthro.txt", "length"),
        ("wfhanthro.txt", "height"),
    )
    for name, mode in lenhei_files:
        rows = _parse_tsv_rows(raw_by_name[name])
        total_rows += len(rows)
        for cols in rows:
            sex = _SEX_MAP[cols[0]]
            tenths_cm = round(Decimal(cols[1]) * 10)
            who2006_lenhei[(mode, sex, tenths_cm)] = LmsParams(
                lambda_=Decimal(cols[2]),
                mu=Decimal(cols[3]),
                sigma=Decimal(cols[4]),
            )

    month_files: tuple[tuple[str, Indicator], ...] = (
        ("wfawho2007.txt", "weight_for_age"),
        ("hfawho2007.txt", "length_height_for_age"),
        ("bfawho2007.txt", "bmi_for_age"),
    )
    for name, indicator in month_files:
        rows = _parse_tsv_rows(raw_by_name[name])
        total_rows += len(rows)
        for cols in rows:
            sex = _SEX_MAP[cols[0]]
            age_months = int(cols[1])
            who2007_months[(indicator, sex, age_months)] = LmsParams(
                lambda_=Decimal(cols[2]),
                mu=Decimal(cols[3]),
                sigma=Decimal(cols[4]),
            )

    manifest = WhoLmsManifest(
        version=str(manifest_raw["version"]),
        dataset_sha256=computed_dataset_sha,
        file_hashes=file_hashes,
        total_rows=total_rows,
    )
    return _WhoDataset(manifest, who2006_days, who2006_lenhei, who2007_months)


@lru_cache(maxsize=1)
def _load_who_dataset() -> _WhoDataset:
    return _load_who_dataset_uncached(WHO_LMS_DATA_DIR)


def verify_who_lms_integrity(data_dir: Path | None = None) -> WhoLmsManifest:
    """Verify SHA-256 integrity of all WHO LMS reference files and return the manifest."""
    if data_dir is None:
        return _load_who_dataset().manifest
    return _load_who_dataset_uncached(data_dir).manifest


def _interpolate_lms(low: LmsParams, upp: LmsParams, fraction: Decimal) -> LmsParams:
    return LmsParams(
        lambda_=low.lambda_ + fraction * (upp.lambda_ - low.lambda_),
        mu=low.mu + fraction * (upp.mu - low.mu),
        sigma=low.sigma + fraction * (upp.sigma - low.sigma),
    )


def lookup_who2006_day_lms(
    indicator: Indicator, sex: Sex, age_days: int
) -> LmsParams | None:
    """Return exact daily WHO 2006 LMS parameters for 0..1826 days."""
    return _load_who_dataset().who2006_days.get((indicator, sex, age_days))


def lookup_who2006_lenhei_lms(
    sex: Sex, length_cm: Decimal, mode: LenHeiMode
) -> LmsParams | None:
    """Return WHO 2006 weight-for-length/height LMS with 0.1 cm linear interpolation."""
    min_cm, max_cm = (Decimal("45"), Decimal("110")) if mode == "length" else (Decimal("65"), Decimal("120"))
    if length_cm < min_cm or length_cm > max_cm:
        return None

    scaled = length_cm * Decimal("10")
    low_tenths = floor(scaled)
    fraction = scaled - Decimal(low_tenths)
    table = _load_who_dataset().who2006_lenhei
    low_params = table.get((mode, sex, low_tenths))
    if low_params is None:
        return None
    if fraction == 0:
        return low_params
    upp_params = table.get((mode, sex, low_tenths + 1))
    if upp_params is None:
        return None
    return _interpolate_lms(low_params, upp_params, fraction)


def lookup_who2007_month_lms(
    indicator: Indicator, sex: Sex, age_months: Decimal
) -> LmsParams | None:
    """Return WHO 2007 (5-19y) LMS parameters with linear interpolation between integer months."""
    bounds = INDICATOR_RANGES.get(("who2007", indicator))
    if bounds is None:
        return None
    low_bound, high_bound = bounds
    if age_months < Decimal(low_bound) or age_months > Decimal(high_bound):
        return None

    low_month = floor(age_months)
    fraction = age_months - Decimal(low_month)
    table = _load_who_dataset().who2007_months
    low_params = table.get((indicator, sex, low_month))
    if low_params is None:
        return None
    if fraction == 0:
        return low_params
    upp_params = table.get((indicator, sex, low_month + 1))
    if upp_params is None:
        return None
    return _interpolate_lms(low_params, upp_params, fraction)
