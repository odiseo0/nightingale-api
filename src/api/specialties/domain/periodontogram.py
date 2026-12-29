from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, Self

from pydantic import UUID7, AwareDatetime, ConfigDict, Field, model_validator

from src.api.specialties.domain.odontogram import ToothFdi
from src.core.schema import BaseModel, PageQuery

PeriodontalSiteCode = Literal["MB", "B", "DB", "ML", "L", "DL"]
PERIODONTAL_SITE_ORDER: tuple[PeriodontalSiteCode, ...] = (
    "MB",
    "B",
    "DB",
    "ML",
    "L",
    "DL",
)


def compute_nic_mm(probing_depth_mm: int, gingival_margin_mm: int) -> int:
    """Compute Clinical Attachment Level (NIC = probing depth + gingival margin)."""
    return probing_depth_mm + gingival_margin_mm


def _round_two(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PeriodontalSiteInput(BaseModel):
    site_code: PeriodontalSiteCode
    probing_depth_mm: int = Field(ge=0, le=15)
    gingival_margin_mm: int = Field(default=0, ge=-10, le=15)
    bleeding_on_probing: bool = False
    suppuration: bool = False
    plaque: bool = False

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PeriodontalSiteResponse(PeriodontalSiteInput):
    nic_mm: int
    is_active_pocket: bool


class PeriodontalToothInput(BaseModel):
    tooth_fdi: ToothFdi
    is_missing: bool = False
    is_implant: bool = False
    mobility_grade: int | None = Field(default=None, ge=0, le=3)
    furcation_grade: int | None = Field(default=None, ge=0, le=3)
    note: str | None = Field(default=None, min_length=1)
    sites: list[PeriodontalSiteInput] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def validate_tooth_sites(self) -> Self:
        if self.is_missing:
            if (
                self.sites
                or self.is_implant
                or self.mobility_grade is not None
                or self.furcation_grade is not None
            ):
                raise ValueError(
                    "Una pieza ausente no puede registrar sitios, implante, movilidad ni furca"
                )
            return self

        codes = [site.site_code for site in self.sites]
        if len(codes) != 6 or set(codes) != set(PERIODONTAL_SITE_ORDER):
            raise ValueError(
                "Cada pieza presente requiere exactamente los 6 sitios (MB, B, DB, ML, L, DL)"
            )
        return self


class PeriodontalToothResponse(BaseModel):
    tooth_fdi: ToothFdi
    is_missing: bool
    is_implant: bool
    mobility_grade: int | None
    furcation_grade: int | None
    note: str | None
    sites: list[PeriodontalSiteResponse]

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PeriodontalChartSummary(BaseModel):
    charted_teeth_count: int
    missing_teeth_count: int
    total_sites: int
    bop_sites_count: int
    bop_percent: Decimal
    suppuration_sites_count: int
    plaque_sites_count: int
    pockets_ge_4mm_count: int
    max_probing_depth_mm: int | None
    mean_probing_depth_mm: Decimal | None
    max_nic_mm: int | None
    mean_nic_mm: Decimal | None

    model_config = ConfigDict(extra="forbid", validate_default=True)


def summarize_periodontal_teeth(
    teeth: list[PeriodontalToothResponse],
) -> PeriodontalChartSummary:
    all_sites = [
        site for tooth in teeth if not tooth.is_missing for site in tooth.sites
    ]
    total_sites = len(all_sites)
    missing_teeth_count = sum(1 for tooth in teeth if tooth.is_missing)
    bop_sites_count = sum(1 for site in all_sites if site.bleeding_on_probing)
    suppuration_sites_count = sum(1 for site in all_sites if site.suppuration)
    plaque_sites_count = sum(1 for site in all_sites if site.plaque)
    pockets_ge_4mm_count = sum(1 for site in all_sites if site.is_active_pocket)

    if total_sites == 0:
        return PeriodontalChartSummary(
            charted_teeth_count=len(teeth),
            missing_teeth_count=missing_teeth_count,
            total_sites=0,
            bop_sites_count=0,
            bop_percent=Decimal("0.00"),
            suppuration_sites_count=0,
            plaque_sites_count=0,
            pockets_ge_4mm_count=0,
            max_probing_depth_mm=None,
            mean_probing_depth_mm=None,
            max_nic_mm=None,
            mean_nic_mm=None,
        )

    bop_percent = _round_two(Decimal(bop_sites_count * 100) / Decimal(total_sites))
    mean_probing = _round_two(
        Decimal(sum(site.probing_depth_mm for site in all_sites)) / Decimal(total_sites)
    )
    mean_nic = _round_two(
        Decimal(sum(site.nic_mm for site in all_sites)) / Decimal(total_sites)
    )

    return PeriodontalChartSummary(
        charted_teeth_count=len(teeth),
        missing_teeth_count=missing_teeth_count,
        total_sites=total_sites,
        bop_sites_count=bop_sites_count,
        bop_percent=bop_percent,
        suppuration_sites_count=suppuration_sites_count,
        plaque_sites_count=plaque_sites_count,
        pockets_ge_4mm_count=pockets_ge_4mm_count,
        max_probing_depth_mm=max(site.probing_depth_mm for site in all_sites),
        mean_probing_depth_mm=mean_probing,
        max_nic_mm=max(site.nic_mm for site in all_sites),
        mean_nic_mm=mean_nic,
    )


def _validate_unique_teeth(teeth: list[PeriodontalToothInput]) -> None:
    if not teeth:
        raise ValueError("El periodontograma requiere al menos una pieza")
    fdis = [tooth.tooth_fdi for tooth in teeth]
    if len(fdis) != len(set(fdis)):
        raise ValueError("No se permiten piezas FDI duplicadas en el periodontograma")


class RecordDentalPeriodontalChartPayload(BaseModel):
    patient_id: UUID7
    encounter_id: UUID7 | None = None
    charted_at: AwareDatetime
    notes: str | None = Field(default=None, min_length=1)
    captured_at_local: AwareDatetime | None = None
    teeth: list[PeriodontalToothInput]

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def check_teeth(self) -> Self:
        _validate_unique_teeth(self.teeth)
        return self


class UpdateDentalPeriodontalChartPayload(BaseModel):
    charted_at: AwareDatetime | None = None
    notes: str | None = Field(default=None, min_length=1)
    captured_at_local: AwareDatetime | None = None
    teeth: list[PeriodontalToothInput] | None = None
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        for name in ("charted_at", "teeth"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError("Un campo presente no puede ser nulo")
        if self.teeth is not None:
            _validate_unique_teeth(self.teeth)
        return self


class InvalidateDentalPeriodontalChartPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class DentalPeriodontalChartResponse(BaseModel):
    chart_id: UUID7
    patient_id: UUID7
    encounter_id: UUID7 | None
    charted_at: AwareDatetime
    notes: str | None
    captured_at_local: AwareDatetime | None
    teeth: list[PeriodontalToothResponse]
    summary: PeriodontalChartSummary
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    model_config = ConfigDict(extra="forbid", validate_default=True)


class DentalPeriodontalChartHistoryResponse(DentalPeriodontalChartResponse):
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class DentalPeriodontalChartQuery(PageQuery):
    record_status: Literal["valid", "entered-in-error"] | None = None


class DentalPeriodontalCompareQuery(BaseModel):
    baseline_chart_id: UUID7
    current_chart_id: UUID7

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def distinct_charts(self) -> Self:
        if self.baseline_chart_id == self.current_chart_id:
            raise ValueError("La comparativa requiere dos sesiones distintas")
        return self


class PeriodontalSiteDelta(BaseModel):
    site_code: PeriodontalSiteCode
    baseline_probing_depth_mm: int
    current_probing_depth_mm: int
    probing_depth_delta_mm: int
    baseline_nic_mm: int
    current_nic_mm: int
    nic_delta_mm: int
    baseline_bop: bool
    current_bop: bool

    model_config = ConfigDict(extra="forbid", validate_default=True)


class PeriodontalToothComparison(BaseModel):
    tooth_fdi: ToothFdi
    site_deltas: list[PeriodontalSiteDelta]

    model_config = ConfigDict(extra="forbid", validate_default=True)


class DentalPeriodontalComparisonResponse(BaseModel):
    patient_id: UUID7
    baseline_chart_id: UUID7
    current_chart_id: UUID7
    baseline_charted_at: AwareDatetime
    current_charted_at: AwareDatetime
    bop_percent_delta: Decimal
    pockets_ge_4mm_delta: int
    teeth: list[PeriodontalToothComparison]

    model_config = ConfigDict(extra="forbid", validate_default=True)


def compare_periodontal_charts(
    baseline: DentalPeriodontalChartResponse,
    current: DentalPeriodontalChartResponse,
) -> DentalPeriodontalComparisonResponse:
    baseline_map = {t.tooth_fdi: t for t in baseline.teeth if not t.is_missing}
    current_map = {t.tooth_fdi: t for t in current.teeth if not t.is_missing}
    common_fdis = sorted(set(baseline_map) & set(current_map))

    teeth_comparisons: list[PeriodontalToothComparison] = []
    for fdi in common_fdis:
        base_sites = {s.site_code: s for s in baseline_map[fdi].sites}
        curr_sites = {s.site_code: s for s in current_map[fdi].sites}
        deltas: list[PeriodontalSiteDelta] = []
        for code in PERIODONTAL_SITE_ORDER:
            b = base_sites.get(code)
            c = curr_sites.get(code)
            if b is None or c is None:
                continue
            deltas.append(
                PeriodontalSiteDelta(
                    site_code=code,
                    baseline_probing_depth_mm=b.probing_depth_mm,
                    current_probing_depth_mm=c.probing_depth_mm,
                    probing_depth_delta_mm=c.probing_depth_mm - b.probing_depth_mm,
                    baseline_nic_mm=b.nic_mm,
                    current_nic_mm=c.nic_mm,
                    nic_delta_mm=c.nic_mm - b.nic_mm,
                    baseline_bop=b.bleeding_on_probing,
                    current_bop=c.bleeding_on_probing,
                )
            )
        teeth_comparisons.append(
            PeriodontalToothComparison(tooth_fdi=fdi, site_deltas=deltas)
        )

    return DentalPeriodontalComparisonResponse(
        patient_id=current.patient_id,
        baseline_chart_id=baseline.chart_id,
        current_chart_id=current.chart_id,
        baseline_charted_at=baseline.charted_at,
        current_charted_at=current.charted_at,
        bop_percent_delta=_round_two(
            current.summary.bop_percent - baseline.summary.bop_percent
        ),
        pockets_ge_4mm_delta=(
            current.summary.pockets_ge_4mm_count - baseline.summary.pockets_ge_4mm_count
        ),
        teeth=teeth_comparisons,
    )
