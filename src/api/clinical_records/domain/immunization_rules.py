import re
from datetime import date
from typing import Literal

from pydantic import ConfigDict, Field

from src.core.schema import BaseModel

type ScheduleProfile = Literal["ve_pai_svpp", "cdc_cdsi"]
type ProgramTier = Literal["pai_mpps", "svpp_complementary", "standard"]
type AntigenSeriesCode = Literal[
    "bcg",
    "hepb",
    "dtap_hib_polio",
    "dtap_hib",
    "polio",
    "pcv",
    "rotavirus",
    "mmr",
    "varicella",
    "yellow_fever",
    "hepa",
    "meningococcal",
    "influenza",
    "hpv",
    "tdap",
]
type SeriesStatus = Literal[
    "complete",
    "due_now",
    "catch_up_due",
    "upcoming",
    "aged_out",
    "contraindicated",
]

_LIVE_ANTIGENS: frozenset[AntigenSeriesCode] = frozenset(
    {"mmr", "varicella", "yellow_fever"}
)

_SCHEDULE_VERSIONS: dict[ScheduleProfile, str] = {
    "cdc_cdsi": "cdc-cdsi-2026",
    "ve_pai_svpp": "ve-pai-svpp-2026",
}

_CVX_TO_SERIES: dict[str, tuple[AntigenSeriesCode, ...]] = {
    "19": ("bcg",),
    "8": ("hepb",),
    "45": ("hepb",),
    "20": ("dtap_hib_polio",),
    "106": ("dtap_hib_polio",),
    "107": ("dtap_hib_polio",),
    "110": ("dtap_hib_polio", "hepb"),
    "120": ("dtap_hib_polio",),
    "146": ("dtap_hib_polio", "hepb"),
    "133": ("pcv",),
    "152": ("pcv",),
    "215": ("pcv",),
    "116": ("rotavirus",),
    "119": ("rotavirus",),
    "3": ("mmr",),
    "94": ("mmr", "varicella"),
    "21": ("varicella",),
    "37": ("yellow_fever",),
    "83": ("hepa",),
    "140": ("influenza",),
    "141": ("influenza",),
    "150": ("influenza",),
    "158": ("influenza",),
    "161": ("influenza",),
    "165": ("hpv",),
    "115": ("tdap",),
}

_VE_CVX_TO_SERIES: dict[str, tuple[AntigenSeriesCode, ...]] = {
    "19": ("bcg",),
    "8": ("hepb",),
    "45": ("hepb",),
    # Pentavalente (DTwP-HepB-Hib) never satisfies polio (D50).
    "198": ("dtap_hib", "hepb"),
    # Hexavalente (DTaP-IPV-HepB-Hib) and DTaP-HepB-IPV satisfy all three.
    "146": ("dtap_hib", "hepb", "polio"),
    "110": ("dtap_hib", "hepb", "polio"),
    "120": ("dtap_hib", "polio"),
    # Standalone DTP / DTaP / Hib.
    "1": ("dtap_hib",),
    "17": ("dtap_hib",),
    "20": ("dtap_hib",),
    "48": ("dtap_hib",),
    "49": ("dtap_hib",),
    "102": ("dtap_hib",),
    "106": ("dtap_hib",),
    "107": ("dtap_hib",),
    # Standalone Polio (IPV / OPV / bOPV).
    "2": ("polio",),
    "10": ("polio",),
    "89": ("polio",),
    "178": ("polio",),
    "179": ("polio",),
    "182": ("polio",),
    "133": ("pcv",),
    "152": ("pcv",),
    "215": ("pcv",),
    "116": ("rotavirus",),
    "119": ("rotavirus",),
    "3": ("mmr",),
    "94": ("mmr", "varicella"),
    "21": ("varicella",),
    "37": ("yellow_fever",),
    "83": ("hepa",),
    # Meningococcal (SVPP complementary).
    "114": ("meningococcal",),
    "136": ("meningococcal",),
    "147": ("meningococcal",),
    "148": ("meningococcal",),
    "162": ("meningococcal",),
    "163": ("meningococcal",),
    "203": ("meningococcal",),
    "140": ("influenza",),
    "141": ("influenza",),
    "150": ("influenza",),
    "158": ("influenza",),
    "161": ("influenza",),
    "165": ("hpv",),
    # Td / Tdap.
    "9": ("tdap",),
    "115": ("tdap",),
    "139": ("tdap",),
}


def _normalize_cvx(cvx: str) -> str:
    stripped = cvx.strip().lstrip("0")
    return stripped or "0"


def _age_years_on(birth_date: date, on: date) -> int:
    return (
        on.year
        - birth_date.year
        - ((on.month, on.day) < (birth_date.month, birth_date.day))
    )


_SERIES_LABELS: dict[AntigenSeriesCode, str] = {
    "bcg": "BCG",
    "hepb": "Hepatitis B",
    "dtap_hib_polio": "Pentavalente / Hexavalente / DTaP",
    "dtap_hib": "Pentavalente / DTaP-Hib / DPT",
    "polio": "Antipoliomielítica (IPV / OPV)",
    "pcv": "Neumococo conjugada (PCV)",
    "rotavirus": "Rotavirus oral",
    "mmr": "Triple Viral (SRP / MMR)",
    "varicella": "Varicela",
    "yellow_fever": "Fiebre Amarilla",
    "hepa": "Hepatitis A",
    "meningococcal": "Meningococo conjugada (MenACWY)",
    "influenza": "Influenza estacional",
    "hpv": "VPH",
    "tdap": "Tdap adolescente",
}

# (target_doses, min_age_days_dose1, min_interval_days, recommended_ages_days)
_SERIES_RULES: dict[
    AntigenSeriesCode, tuple[int, int, int, tuple[int, ...]]
] = {
    "bcg": (1, 0, 0, (0,)),
    "hepb": (3, 0, 28, (0, 60, 180)),
    "dtap_hib_polio": (4, 42, 28, (60, 120, 180, 540)),
    "pcv": (3, 42, 28, (60, 120, 365)),
    "rotavirus": (2, 42, 28, (60, 120)),
    "mmr": (2, 365, 28, (365, 540)),
    "varicella": (2, 365, 84, (365, 1460)),
    "yellow_fever": (1, 270, 0, (365,)),
    "hepa": (2, 365, 180, (365, 548)),
    "influenza": (1, 180, 28, (180,)),
    "hpv": (2, 3285, 150, (3285, 3465)),
    "tdap": (1, 3650, 0, (4015,)),
}

# Venezuela PAI (MPPS) + SVPP complementary schedule rules (D50).
# (target_doses, min_age_days_dose1, min_interval_days, recommended_ages_days, program_tier)
_VE_PAI_SVPP_RULES: dict[
    AntigenSeriesCode, tuple[int, int, int, tuple[int, ...], ProgramTier]
] = {
    "bcg": (1, 0, 0, (0,), "pai_mpps"),
    "hepb": (4, 0, 28, (0, 60, 120, 180), "pai_mpps"),
    "polio": (5, 42, 28, (60, 120, 180, 540, 1460), "pai_mpps"),
    "dtap_hib": (5, 42, 28, (60, 120, 180, 540, 1460), "pai_mpps"),
    "rotavirus": (2, 42, 28, (60, 120), "pai_mpps"),
    "pcv": (3, 42, 28, (60, 120, 365), "pai_mpps"),
    "mmr": (2, 365, 28, (365, 540), "pai_mpps"),
    "yellow_fever": (1, 270, 0, (365,), "pai_mpps"),
    "influenza": (1, 180, 28, (180,), "pai_mpps"),
    "tdap": (1, 3650, 0, (3650,), "pai_mpps"),
    "hepa": (2, 365, 180, (365, 548), "svpp_complementary"),
    "varicella": (2, 365, 84, (365, 1460), "svpp_complementary"),
    "meningococcal": (2, 270, 84, (270, 365), "svpp_complementary"),
    "hpv": (2, 3285, 150, (3285, 3465), "svpp_complementary"),
}


class ImmunizationScheduleEvaluationQuery(BaseModel):
    schedule_profile: ScheduleProfile | None = None

    model_config = ConfigDict(extra="forbid")


class ImmunizationRecordInput(BaseModel):
    immunization_id: str
    vaccine_name: str
    cvx_code: str | None = None
    occurrence_date: str
    record_status: str = "valid"
    adverse_event_note: str | None = None
    contraindication_note: str | None = None

    model_config = ConfigDict(extra="forbid")


class ImmunizationRuleSignal(BaseModel):
    code: str
    severity: Literal["info"] = "info"
    antigen: AntigenSeriesCode | None = None
    message: str

    model_config = ConfigDict(extra="forbid")


class AntigenSeriesEvaluation(BaseModel):
    antigen: AntigenSeriesCode
    label: str
    program_tier: ProgramTier = "standard"
    valid_doses_recorded: int
    target_doses: int
    status: SeriesStatus
    catch_up_no_restart: bool = False
    next_due_dose_number: int | None = None
    note: str

    model_config = ConfigDict(extra="forbid")


class ImmunizationScheduleEvaluationResponse(BaseModel):
    patient_id: str
    evaluated_on: str
    schedule_profile: ScheduleProfile = "cdc_cdsi"
    schedule_version: str = "cdc-cdsi-2026"
    age_days: int | None = None
    series: list[AntigenSeriesEvaluation] = Field(default_factory=list)
    signals: list[ImmunizationRuleSignal] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


def _match_series(
    record: ImmunizationRecordInput,
    schedule_profile: ScheduleProfile = "cdc_cdsi",
) -> tuple[AntigenSeriesCode, ...]:
    if record.cvx_code:
        norm = _normalize_cvx(record.cvx_code)
        table = _VE_CVX_TO_SERIES if schedule_profile == "ve_pai_svpp" else _CVX_TO_SERIES
        if norm in table:
            return table[norm]
    name = record.vaccine_name.strip().lower()
    matched: list[AntigenSeriesCode] = []

    if schedule_profile == "ve_pai_svpp":
        if any(
            tok in name
            for tok in ("hexavalente", "hexaxim", "infanrix hexa", "vaxelis")
        ):
            return ("dtap_hib", "hepb", "polio")
        if any(tok in name for tok in ("pentavalente", "quinvaxem", "eupenta")):
            return ("dtap_hib", "hepb")
        if re.search(r"\b(dtap|dpt|dtp|hib)\b", name) is not None:
            matched.append("dtap_hib")
        if any(
            tok in name
            for tok in ("polio", "ipv", "opv", "bopv", "salk", "sabin", "antipoliom")
        ):
            matched.append("polio")
        if any(
            tok in name
            for tok in (
                "meningococ",
                "menactra",
                "menveo",
                "nimenrix",
                "menacwy",
                "bexsero",
            )
        ):
            matched.append("meningococcal")
        if (
            any(tok in name for tok in ("tdap", "dtpa", "toxoide"))
            or re.search(r"\btd\b", name) is not None
        ):
            matched.append("tdap")
    else:
        if "hexavalente" in name:
            return ("dtap_hib_polio", "hepb")
        if "pentavalente" in name or "dtap" in name or "dpt" in name:
            matched.append("dtap_hib_polio")
        if "tdap" in name:
            matched.append("tdap")

    if "bcg" in name:
        matched.append("bcg")
    if "hepatitis b" in name or "hepb" in name:
        matched.append("hepb")
    if "neumococo" in name or "pcv" in name:
        matched.append("pcv")
    if "rotavirus" in name or "rotateq" in name or "rotarix" in name:
        matched.append("rotavirus")
    if "srp" in name or "mmr" in name or "triple viral" in name:
        matched.append("mmr")
    if "varicela" in name or "varicella" in name:
        matched.append("varicella")
    if "fiebre amarilla" in name or "yellow fever" in name:
        matched.append("yellow_fever")
    if "hepatitis a" in name or "hepa" in name:
        matched.append("hepa")
    if "influenza" in name or "gripe" in name:
        matched.append("influenza")
    if "vph" in name or "hpv" in name:
        matched.append("hpv")
    return tuple(dict.fromkeys(matched))


def _parse_exact_date(value: str) -> date | None:
    if len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _evaluate_ve_influenza(
    *,
    birth_date: date | None,
    evaluated_on: date,
    age_days: int | None,
    valid_exact_dates: list[date],
    partial_count: int,
    entries: list[tuple[date | None, ImmunizationRecordInput]],
    has_contraindication: bool,
) -> AntigenSeriesEvaluation:
    valid_dose_count = len(valid_exact_dates) + partial_count
    label = _SERIES_LABELS["influenza"]
    if has_contraindication:
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier="pai_mpps",
            valid_doses_recorded=valid_dose_count,
            target_doses=1,
            status="contraindicated",
            catch_up_no_restart=False,
            next_due_dose_number=None,
            note="Contraindicación documentada para este antígeno; valorar conducta médica.",
        )

    is_under_9 = birth_date is not None and _age_years_on(birth_date, evaluated_on) < 9
    if age_days is None:
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier="pai_mpps",
            valid_doses_recorded=valid_dose_count,
            target_doses=1,
            status="upcoming",
            next_due_dose_number=1,
            note="Falta fecha de nacimiento para evaluar ventana exacta.",
        )

    if age_days < 180:
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier="pai_mpps",
            valid_doses_recorded=valid_dose_count,
            target_doses=2,
            status="upcoming",
            next_due_dose_number=1,
            note="Próxima dosis 1/2 prevista desde 180 días (esquema inicial <9 años).",
        )

    if is_under_9 and valid_dose_count < 2:
        last_dt = valid_exact_dates[-1] if valid_exact_dates else None
        if valid_dose_count == 0:
            return AntigenSeriesEvaluation(
                antigen="influenza",
                label=label,
                program_tier="pai_mpps",
                valid_doses_recorded=0,
                target_doses=2,
                status="due_now",
                next_due_dose_number=1,
                note="Menor de 9 años sin esquema previo: corresponden 2 dosis iniciales separadas >=28 días.",
            )
        if last_dt is not None and (evaluated_on - last_dt).days < 28:
            return AntigenSeriesEvaluation(
                antigen="influenza",
                label=label,
                program_tier="pai_mpps",
                valid_doses_recorded=valid_dose_count,
                target_doses=2,
                status="upcoming",
                next_due_dose_number=2,
                note="2da dosis inicial de influenza prevista >=28 días tras la 1ra dosis.",
            )
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier="pai_mpps",
            valid_doses_recorded=valid_dose_count,
            target_doses=2,
            status="due_now",
            next_due_dose_number=2,
            note="Menor de 9 años con 1 dosis previa: corresponde 2da dosis inicial (>=28 días).",
        )

    last_dt = valid_exact_dates[-1] if valid_exact_dates else None
    exact_current = last_dt is not None and (evaluated_on - last_dt).days <= 365
    partial_current = any(
        _partial_date_within_12_months(rec.occurrence_date, evaluated_on)
        for dt, rec in entries
        if dt is None
    )
    is_current = exact_current or partial_current
    if is_current:
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier="pai_mpps",
            valid_doses_recorded=valid_dose_count,
            target_doses=max(valid_dose_count, 1),
            status="complete",
            next_due_dose_number=None,
            note="Dosis anual de influenza vigente (ventana móvil de 12 meses).",
        )
    return AntigenSeriesEvaluation(
        antigen="influenza",
        label=label,
        program_tier="pai_mpps",
        valid_doses_recorded=valid_dose_count,
        target_doses=valid_dose_count + 1,
        status="due_now",
        next_due_dose_number=valid_dose_count + 1,
        note="Refuerzo anual de influenza requerido (>365 días desde la última dosis o sin dosis anual vigente).",
    )


def _partial_date_within_12_months(raw: str, evaluated_on: date) -> bool:
    text = raw.strip()
    if len(text) >= 7 and text[4] == "-":
        try:
            year = int(text[:4])
            month = int(text[5:7])
        except ValueError:
            return False
        if not 1 <= month <= 12:
            return False
        months_diff = (evaluated_on.year - year) * 12 + (evaluated_on.month - month)
        return 0 <= months_diff <= 12
    if len(text) == 4:
        try:
            year = int(text)
        except ValueError:
            return False
        return year == evaluated_on.year
    return False


def evaluate_immunization_schedule(
    patient_id: str,
    birth_date: date | None,
    evaluated_on: date,
    records: list[ImmunizationRecordInput],
    *,
    schedule_profile: ScheduleProfile = "cdc_cdsi",
) -> ImmunizationScheduleEvaluationResponse:
    """Pure pediatric immunization schedule evaluator (CDC CDSi D34 / Venezuela PAI-SVPP D50)."""
    age_days: int | None = (
        max((evaluated_on - birth_date).days, 0) if birth_date is not None else None
    )
    signals: list[ImmunizationRuleSignal] = []

    if schedule_profile == "ve_pai_svpp":
        rule_table: dict[
            AntigenSeriesCode, tuple[int, int, int, tuple[int, ...], ProgramTier]
        ] = _VE_PAI_SVPP_RULES
    else:
        rule_table = {
            code: (*spec, "standard") for code, spec in _SERIES_RULES.items()
        }

    valid_records = [r for r in records if r.record_status == "valid"]
    by_series: dict[
        AntigenSeriesCode, list[tuple[date | None, ImmunizationRecordInput]]
    ] = {code: [] for code in rule_table}
    live_doses: list[tuple[date, AntigenSeriesCode, str]] = []

    for rec in valid_records:
        exact_dt = _parse_exact_date(rec.occurrence_date)
        series_list = _match_series(rec, schedule_profile)
        if rec.adverse_event_note:
            signals.append(
                ImmunizationRuleSignal(
                    code="adverse_event_recorded",
                    antigen=series_list[0] if series_list else None,
                    message=f"ESAVI registrado en {rec.vaccine_name}: {rec.adverse_event_note}",
                )
            )
        if rec.contraindication_note:
            signals.append(
                ImmunizationRuleSignal(
                    code="contraindication_recorded",
                    antigen=series_list[0] if series_list else None,
                    message=f"Contraindicación documentada en {rec.vaccine_name}: {rec.contraindication_note}",
                )
            )
        for code in series_list:
            if code in by_series:
                by_series[code].append((exact_dt, rec))
            if exact_dt is not None and code in _LIVE_ANTIGENS:
                live_doses.append((exact_dt, code, rec.immunization_id))

    # Check 28-day spacing rule between different live attenuated vaccines.
    live_doses.sort(key=lambda item: (item[0], item[1], item[2]))
    accepted_live: list[tuple[date, AntigenSeriesCode]] = []
    invalid_live_keys: set[tuple[AntigenSeriesCode, str]] = set()
    for dt2, ag2, rec_id2 in live_doses:
        violated_prior: tuple[date, AntigenSeriesCode] | None = None
        for dt1, ag1 in accepted_live:
            if ag1 == ag2:
                continue
            delta = (dt2 - dt1).days
            if 0 < delta < 28:
                violated_prior = (dt1, ag1)
                break
        if violated_prior is not None:
            dt1, ag1 = violated_prior
            delta = (dt2 - dt1).days
            invalid_live_keys.add((ag2, rec_id2))
            signals.append(
                ImmunizationRuleSignal(
                    code="live_vaccine_28d_spacing",
                    antigen=ag2,
                    message=(
                        f"Vacunas vivas atenuadas ({_SERIES_LABELS[ag1]} y {_SERIES_LABELS[ag2]}) "
                        f"separadas por {delta} días (< 28 días requeridos si no son simultáneas)."
                    ),
                )
            )
        else:
            accepted_live.append((dt2, ag2))

    series_evals: list[AntigenSeriesEvaluation] = []
    for code, (
        target_doses,
        min_age,
        min_interval,
        rec_ages,
        program_tier,
    ) in rule_table.items():
        entries = by_series[code]
        effective_target_doses = target_doses
        effective_rec_ages = rec_ages
        if code == "rotavirus" and any(
            (rec.cvx_code and _normalize_cvx(rec.cvx_code) == "116")
            or "rotateq" in rec.vaccine_name.lower()
            for _, rec in entries
        ):
            effective_target_doses = 3
            effective_rec_ages = (60, 120, 180)

        exact_entries = sorted(
            [(dt, rec) for dt, rec in entries if dt is not None],
            key=lambda item: (item[0], item[1].immunization_id),
        )
        partial_count = sum(1 for dt, _ in entries if dt is None)

        valid_exact_dates: list[date] = []
        for dt, rec in exact_entries:
            dose_valid = True
            if birth_date is not None:
                dose_age_days = (dt - birth_date).days
                if len(valid_exact_dates) == 0 and dose_age_days < min_age:
                    dose_valid = False
                    signals.append(
                        ImmunizationRuleSignal(
                            code="min_age_not_met",
                            antigen=code,
                            message=(
                                f"{_SERIES_LABELS[code]}: 1ra dosis a los {dose_age_days} d "
                                f"(< edad mínima biológica de {min_age} d)."
                            ),
                        )
                    )
                if code == "rotavirus":
                    if (
                        len(valid_exact_dates) == 0
                        and partial_count == 0
                        and dose_age_days >= 105
                    ):
                        dose_valid = False
                        signals.append(
                            ImmunizationRuleSignal(
                                code="rotavirus_window_exceeded",
                                antigen="rotavirus",
                                message="Rotavirus: 1ra dosis aplicada >= 15 semanas (105 días).",
                            )
                        )
                    elif dose_age_days > 244:
                        dose_valid = False
                        signals.append(
                            ImmunizationRuleSignal(
                                code="rotavirus_window_exceeded",
                                antigen="rotavirus",
                                message="Rotavirus: dosis aplicada después de los 8 meses (244 días).",
                            )
                        )

            if valid_exact_dates and min_interval > 0:
                interval = (dt - valid_exact_dates[-1]).days
                if interval < min_interval:
                    dose_valid = False
                    signals.append(
                        ImmunizationRuleSignal(
                            code="min_interval_not_met",
                            antigen=code,
                            message=(
                                f"{_SERIES_LABELS[code]}: intervalo de {interval} d "
                                f"(< mínimo de {min_interval} d)."
                            ),
                        )
                    )

            if (code, rec.immunization_id) in invalid_live_keys:
                dose_valid = False

            if dose_valid:
                valid_exact_dates.append(dt)

        valid_dose_count = len(valid_exact_dates) + partial_count
        has_contraindication = any(bool(rec.contraindication_note) for _, rec in entries)

        if schedule_profile == "ve_pai_svpp" and code == "influenza":
            series_evals.append(
                _evaluate_ve_influenza(
                    birth_date=birth_date,
                    evaluated_on=evaluated_on,
                    age_days=age_days,
                    valid_exact_dates=valid_exact_dates,
                    partial_count=partial_count,
                    entries=entries,
                    has_contraindication=has_contraindication,
                )
            )
            continue

        if valid_dose_count >= effective_target_doses:
            series_evals.append(
                AntigenSeriesEvaluation(
                    antigen=code,
                    label=_SERIES_LABELS[code],
                    program_tier=program_tier,
                    valid_doses_recorded=valid_dose_count,
                    target_doses=effective_target_doses,
                    status="complete",
                    note="Esquema completo según dosis registradas.",
                )
            )
            continue

        if has_contraindication:
            series_evals.append(
                AntigenSeriesEvaluation(
                    antigen=code,
                    label=_SERIES_LABELS[code],
                    program_tier=program_tier,
                    valid_doses_recorded=valid_dose_count,
                    target_doses=effective_target_doses,
                    status="contraindicated",
                    catch_up_no_restart=False,
                    next_due_dose_number=None,
                    note="Contraindicación documentada para este antígeno; valorar conducta médica.",
                )
            )
            continue

        if code == "rotavirus" and age_days is not None:
            if (valid_dose_count == 0 and age_days >= 105) or age_days > 244:
                series_evals.append(
                    AntigenSeriesEvaluation(
                        antigen=code,
                        label=_SERIES_LABELS[code],
                        program_tier=program_tier,
                        valid_doses_recorded=valid_dose_count,
                        target_doses=effective_target_doses,
                        status="aged_out",
                        next_due_dose_number=None,
                        note="Ventana máxima de rotavirus superada (>=15 sem sin iniciar o >8 meses); no iniciar ni continuar.",
                    )
                )
                continue

        next_dose_num = valid_dose_count + 1
        if age_days is None:
            status: SeriesStatus = "upcoming"
            note = "Falta fecha de nacimiento para evaluar ventana exacta."
            catch_up = False
        else:
            rec_age = effective_rec_ages[
                min(next_dose_num - 1, len(effective_rec_ages) - 1)
            ]
            last_dt = valid_exact_dates[-1] if valid_exact_dates else None
            interval_ok = (
                last_dt is None or (evaluated_on - last_dt).days >= min_interval
            )
            if age_days > rec_age + 30 and interval_ok:
                status = "catch_up_due"
                catch_up = True
                note = f"Continuar con dosis {next_dose_num}/{effective_target_doses} en catch-up (sin reiniciar esquema)."
            elif age_days >= rec_age and interval_ok:
                status = "due_now"
                catch_up = False
                note = f"Corresponde dosis {next_dose_num}/{effective_target_doses} en esta edad."
            else:
                status = "upcoming"
                catch_up = False
                note = f"Próxima dosis {next_dose_num}/{effective_target_doses} prevista desde {rec_age} días."

        series_evals.append(
            AntigenSeriesEvaluation(
                antigen=code,
                label=_SERIES_LABELS[code],
                program_tier=program_tier,
                valid_doses_recorded=valid_dose_count,
                target_doses=effective_target_doses,
                status=status,
                catch_up_no_restart=catch_up,
                next_due_dose_number=next_dose_num,
                note=note,
            )
        )

    return ImmunizationScheduleEvaluationResponse(
        patient_id=patient_id,
        evaluated_on=evaluated_on.isoformat(),
        schedule_profile=schedule_profile,
        schedule_version=_SCHEDULE_VERSIONS[schedule_profile],
        age_days=age_days,
        series=series_evals,
        signals=signals,
    )
