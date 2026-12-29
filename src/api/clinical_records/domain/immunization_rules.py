import re
from datetime import date, timedelta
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
    "hib",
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
    "43": ("hepb",),
    "45": ("hepb",),
    # Standalone DTP / DTaP (never credit Hib).
    "1": ("dtap_hib_polio",),
    "20": ("dtap_hib_polio",),
    "106": ("dtap_hib_polio",),
    "107": ("dtap_hib_polio",),
    # Standalone Hib (decoupled from DTaP).
    "17": ("hib",),
    "48": ("hib",),
    "49": ("hib",),
    # Standalone Polio (separate series in cdc_cdsi to avoid DTaP+IPV collision, AUD-10).
    "2": ("polio",),
    "10": ("polio",),
    "89": ("polio",),
    "178": ("polio",),
    "179": ("polio",),
    "182": ("polio",),
    # Combination vaccines.
    "102": ("dtap_hib_polio", "hepb", "hib"),
    "110": ("dtap_hib_polio", "hepb", "polio"),
    "120": ("dtap_hib_polio", "hib", "polio"),
    "146": ("dtap_hib_polio", "hepb", "hib", "polio"),
    "198": ("dtap_hib_polio", "hepb", "hib"),
    "133": ("pcv",),
    "152": ("pcv",),
    "177": ("pcv",),
    "215": ("pcv",),
    "216": ("pcv",),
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
    "62": ("hpv",),
    "118": ("hpv",),
    "165": ("hpv",),
    "9": ("tdap",),
    "115": ("tdap",),
    "139": ("tdap",),
}

_VE_CVX_TO_SERIES: dict[str, tuple[AntigenSeriesCode, ...]] = {
    "19": ("bcg",),
    "8": ("hepb",),
    "43": ("hepb",),
    "45": ("hepb",),
    # Pentavalente (DTwP-HepB-Hib) never satisfies polio (D50).
    "198": ("dtap_hib", "hepb", "hib"),
    # Hexavalente (DTaP-IPV-HepB-Hib) satisfies all four.
    "146": ("dtap_hib", "hepb", "polio", "hib"),
    # Pediarix (DTaP-HepB-IPV) has NO Hib (AUD-10).
    "110": ("dtap_hib", "hepb", "polio"),
    # Pentacel (DTaP-IPV-Hib) has NO HepB.
    "120": ("dtap_hib", "polio", "hib"),
    # DTP-Hib-HepB (AUD-10).
    "102": ("dtap_hib", "hepb", "hib"),
    # Standalone DTP / DTaP.
    "1": ("dtap_hib",),
    "20": ("dtap_hib",),
    "106": ("dtap_hib",),
    "107": ("dtap_hib",),
    # Standalone Hib (decoupled from dtap_hib, AUD-10).
    "17": ("hib",),
    "48": ("hib",),
    "49": ("hib",),
    # Standalone Polio (IPV / OPV / bOPV).
    "2": ("polio",),
    "10": ("polio",),
    "89": ("polio",),
    "178": ("polio",),
    "179": ("polio",),
    "182": ("polio",),
    "133": ("pcv",),
    "152": ("pcv",),
    "177": ("pcv",),
    "215": ("pcv",),
    "216": ("pcv",),
    "116": ("rotavirus",),
    "119": ("rotavirus",),
    "3": ("mmr",),
    "94": ("mmr", "varicella"),
    "21": ("varicella",),
    "37": ("yellow_fever",),
    "83": ("hepa",),
    # Meningococcal MenACWY only (SVPP complementary; MenB 162/163 & Hib-MenCY 148 excluded, AUD-09).
    "114": ("meningococcal",),
    "136": ("meningococcal",),
    "147": ("meningococcal",),
    "203": ("meningococcal",),
    "140": ("influenza",),
    "141": ("influenza",),
    "150": ("influenza",),
    "158": ("influenza",),
    "161": ("influenza",),
    "62": ("hpv",),
    "118": ("hpv",),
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
    "dtap_hib": "DTaP / DTP / Triple bacteriana",
    "hib": "Haemophilus influenzae tipo b (Hib)",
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
_SERIES_RULES: dict[AntigenSeriesCode, tuple[int, int, int, tuple[int, ...]]] = {
    "bcg": (1, 0, 0, (0,)),
    "hepb": (3, 0, 28, (0, 60, 180)),
    "dtap_hib_polio": (4, 42, 28, (60, 120, 180, 540)),
    "polio": (4, 42, 28, (60, 120, 180, 1460)),
    "hib": (4, 42, 28, (60, 120, 180, 365)),
    "pcv": (4, 42, 28, (60, 120, 180, 365)),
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
    "hib": (4, 42, 28, (60, 120, 180, 540), "pai_mpps"),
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
        table = (
            _VE_CVX_TO_SERIES if schedule_profile == "ve_pai_svpp" else _CVX_TO_SERIES
        )
        if norm in table:
            return table[norm]
    name = record.vaccine_name.strip().lower()
    matched: list[AntigenSeriesCode] = []

    if schedule_profile == "ve_pai_svpp":
        if any(
            tok in name
            for tok in ("hexavalente", "hexaxim", "infanrix hexa", "vaxelis")
        ):
            return ("dtap_hib", "hepb", "polio", "hib")
        if any(tok in name for tok in ("pentavalente", "quinvaxem", "eupenta")):
            return ("dtap_hib", "hepb", "hib")
        if "pentaxim" in name:
            return ("dtap_hib", "polio", "hib")
        if (
            "triple bacteriana" in name
            or re.search(r"\b(dtap|dpt|dtp)\b", name) is not None
        ):
            matched.append("dtap_hib")
        if (
            re.search(r"\bhib\b", name) is not None
            or "haemophilus" in name
            or any(tok in name for tok in ("acthib", "hiberix", "pedvaxhib"))
        ):
            matched.append("hib")
        if any(
            tok in name
            for tok in ("polio", "ipv", "opv", "bopv", "salk", "sabin", "antipoliom")
        ):
            matched.append("polio")
        # AUD-09: exclude MenB (Bexsero / Trumenba / meningococo b) from MenACWY.
        is_menb = (
            any(tok in name for tok in ("bexsero", "trumenba", "menb"))
            or re.search(r"\bmeningococ\w*\s+b\b", name) is not None
        )
        if not is_menb and any(
            tok in name
            for tok in ("meningococ", "menactra", "menveo", "nimenrix", "menacwy")
        ):
            matched.append("meningococcal")
        if (
            any(tok in name for tok in ("tdap", "dtpa", "toxoide"))
            or re.search(r"\btd\b", name) is not None
        ):
            matched.append("tdap")
    else:
        if any(
            tok in name
            for tok in ("hexavalente", "hexaxim", "infanrix hexa", "vaxelis")
        ):
            return ("dtap_hib_polio", "hepb", "hib", "polio")
        if any(tok in name for tok in ("pentavalente", "quinvaxem", "eupenta")):
            return ("dtap_hib_polio", "hepb", "hib")
        if "pentaxim" in name:
            return ("dtap_hib_polio", "hib", "polio")
        if (
            "triple bacteriana" in name
            or re.search(r"\b(dtap|dpt|dtp)\b", name) is not None
        ):
            matched.append("dtap_hib_polio")
        if any(
            tok in name
            for tok in ("polio", "ipv", "opv", "bopv", "salk", "sabin", "antipoliom")
        ):
            matched.append("polio")
        if (
            re.search(r"\bhib\b", name) is not None
            or "haemophilus" in name
            or any(tok in name for tok in ("acthib", "hiberix", "pedvaxhib"))
        ):
            matched.append("hib")
        if any(tok in name for tok in ("tdap", "dtpa")):
            matched.append("tdap")

    if "bcg" in name:
        matched.append("bcg")
    if "hepatitis b" in name or re.search(r"\bhep[\s-]?b\b", name) is not None:
        matched.append("hepb")
    if any(
        tok in name
        for tok in (
            "neumococo",
            "pcv",
            "prevenar",
            "prevnar",
            "synflorix",
            "vaxneuvance",
        )
    ):
        matched.append("pcv")
    if "rotavirus" in name or "rotateq" in name or "rotarix" in name:
        matched.append("rotavirus")
    if any(tok in name for tok in ("srp", "mmr", "triple viral", "priorix")):
        matched.append("mmr")
    if "varicela" in name or "varicella" in name:
        matched.append("varicella")
    if "fiebre amarilla" in name or "yellow fever" in name:
        matched.append("yellow_fever")
    # AUD-03: avoid substring "hepa" matching "hepatitis".
    if (
        "hepatitis a" in name
        or re.search(r"\bhep[\s-]?a\b", name) is not None
        or any(tok in name for tok in ("havrix", "vaqta", "avaxim"))
    ):
        matched.append("hepa")
    # AUD-10: avoid substring "influenza" matching "Haemophilus influenzae".
    if ("influenza" in name and "haemophilus" not in name) or "gripe" in name:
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


def _evaluate_influenza(
    *,
    program_tier: ProgramTier,
    birth_date: date | None,
    evaluated_on: date,
    age_days: int | None,
    valid_exact_dates: list[date],
    partial_count: int,
    entries: list[tuple[date | None, ImmunizationRecordInput]],
    has_contraindication: bool,
) -> AntigenSeriesEvaluation:
    # AUD-11: ignore future-dated exact records when evaluating current rolling 12m validity.
    past_exact_dates = [dt for dt in valid_exact_dates if dt <= evaluated_on]
    valid_dose_count = len(past_exact_dates) + partial_count
    label = _SERIES_LABELS["influenza"]
    if has_contraindication:
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier=program_tier,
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
            program_tier=program_tier,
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
            program_tier=program_tier,
            valid_doses_recorded=valid_dose_count,
            target_doses=2,
            status="upcoming",
            next_due_dose_number=1,
            note="Próxima dosis 1/2 prevista desde 180 días (esquema inicial <9 años).",
        )

    if is_under_9 and valid_dose_count < 2:
        last_dt = past_exact_dates[-1] if past_exact_dates else None
        if valid_dose_count == 0:
            return AntigenSeriesEvaluation(
                antigen="influenza",
                label=label,
                program_tier=program_tier,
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
                program_tier=program_tier,
                valid_doses_recorded=valid_dose_count,
                target_doses=2,
                status="upcoming",
                next_due_dose_number=2,
                note=(
                    f"2da dosis inicial de influenza prevista tras intervalo mínimo de 28 días "
                    f"(desde {(last_dt + timedelta(days=28)).isoformat()})."
                ),
            )
        return AntigenSeriesEvaluation(
            antigen="influenza",
            label=label,
            program_tier=program_tier,
            valid_doses_recorded=valid_dose_count,
            target_doses=2,
            status="due_now",
            next_due_dose_number=2,
            note="Menor de 9 años con 1 dosis previa: corresponde 2da dosis inicial (>=28 días).",
        )

    last_dt = past_exact_dates[-1] if past_exact_dates else None
    exact_current = last_dt is not None and 0 <= (evaluated_on - last_dt).days <= 365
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
            program_tier=program_tier,
            valid_doses_recorded=valid_dose_count,
            target_doses=max(valid_dose_count, 1),
            status="complete",
            next_due_dose_number=None,
            note="Dosis anual de influenza vigente (ventana móvil de 12 meses).",
        )
    return AntigenSeriesEvaluation(
        antigen="influenza",
        label=label,
        program_tier=program_tier,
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


def _is_future_partial_date(value: str | None, evaluated_on: date) -> bool:
    if not value:
        return False
    text = value.strip()
    if len(text) == 7 and text[4] == "-":
        try:
            year = int(text[:4])
            month = int(text[5:7])
        except ValueError:
            return False
        if not 1 <= month <= 12:
            return False
        return (year, month) > (evaluated_on.year, evaluated_on.month)
    if len(text) == 4:
        try:
            year = int(text)
        except ValueError:
            return False
        return year > evaluated_on.year
    return False


def _required_min_age_for_dose(
    code: AntigenSeriesCode,
    dose_number: int,
    base_min_age: int,
    target_doses: int,
) -> int:
    if code == "hepb" and dose_number == target_doses:
        return 168
    if code == "polio" and dose_number == 4:
        return 1460 if target_doses == 4 else 365
    if code in ("dtap_hib", "dtap_hib_polio", "polio"):
        if dose_number == 4:
            return 365
        if dose_number >= 5:
            return 1460
    if code in ("pcv", "hib") and dose_number == target_doses and target_doses >= 3:
        return 365
    return base_min_age


def _required_interval_from_prev(
    code: AntigenSeriesCode,
    dose_number: int,
    base_interval: int,
    target_doses: int,
    *,
    birth_date: date | None,
    dose_date: date | None,
    valid_exact_dates: list[date],
    evaluated_on: date,
) -> tuple[int, int | None]:
    """Return (min_interval_from_prev_dose, min_interval_from_dose1_or_None)."""
    if code == "hepb":
        if dose_number == target_doses:
            return 56, 112
        return 28, None
    if code in ("dtap_hib", "dtap_hib_polio", "polio"):
        if dose_number >= 4:
            return 180, None
        return 28, None
    if code in ("pcv", "hib"):
        if dose_number == target_doses and target_doses >= 3:
            return 56, None
        return 28, None
    if code == "varicella":
        ref_dt = (
            valid_exact_dates[0] if valid_exact_dates else (dose_date or evaluated_on)
        )
        if birth_date is not None and _age_years_on(birth_date, ref_dt) >= 13:
            return 28, None
        return 84, None
    if code == "hpv":
        if target_doses == 3:
            if dose_number == 2:
                return 28, None
            if dose_number == 3:
                return 84, 150
        return 150, None
    return base_interval, None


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
        rule_table = {code: (*spec, "standard") for code, spec in _SERIES_RULES.items()}

    valid_records = [r for r in records if r.record_status == "valid"]
    by_series: dict[
        AntigenSeriesCode, list[tuple[date | None, ImmunizationRecordInput]]
    ] = {code: [] for code in rule_table}
    live_doses: list[tuple[date, AntigenSeriesCode, str]] = []

    for rec in valid_records:
        exact_dt = _parse_exact_date(rec.occurrence_date)
        series_list = _match_series(rec, schedule_profile)
        if rec.adverse_event_note and rec.adverse_event_note.strip():
            signals.append(
                ImmunizationRuleSignal(
                    code="adverse_event_recorded",
                    antigen=series_list[0] if series_list else None,
                    message=f"ESAVI registrado en {rec.vaccine_name}: {rec.adverse_event_note.strip()}",
                )
            )
        if rec.contraindication_note and rec.contraindication_note.strip():
            signals.append(
                ImmunizationRuleSignal(
                    code="contraindication_recorded",
                    antigen=series_list[0] if series_list else None,
                    message=f"Contraindicación documentada en {rec.vaccine_name}: {rec.contraindication_note.strip()}",
                )
            )
        for code in series_list:
            if code in by_series:
                by_series[code].append((exact_dt, rec))
            if (
                exact_dt is not None
                and exact_dt <= evaluated_on
                and code in _LIVE_ANTIGENS
            ):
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
        partial_count = sum(
            1
            for dt, rec in entries
            if dt is None
            and not _is_future_partial_date(rec.occurrence_date, evaluated_on)
        )

        # AUD-11: HPV 3-dose series when initiating >= 15 years of age (ignore invalid <9y doses).
        if code == "hpv" and birth_date is not None:
            eligible_hpv_dates = [
                dt
                for dt, _ in exact_entries
                if dt <= evaluated_on and (dt - birth_date).days >= min_age
            ]
            ref_hpv_dt = eligible_hpv_dates[0] if eligible_hpv_dates else evaluated_on
            if _age_years_on(birth_date, ref_hpv_dt) >= 15:
                effective_target_doses = 3
                effective_rec_ages = (5475, 5535, 5655)

        valid_exact_dates: list[date] = []
        for dt, rec in exact_entries:
            if dt > evaluated_on:
                continue
            dose_valid = True
            next_dose_idx = len(valid_exact_dates) + 1
            if birth_date is not None:
                dose_age_days = (dt - birth_date).days
                req_min_age = _required_min_age_for_dose(
                    code, next_dose_idx, min_age, effective_target_doses
                )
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
                elif len(valid_exact_dates) > 0 and dose_age_days < req_min_age:
                    dose_valid = False
                    signals.append(
                        ImmunizationRuleSignal(
                            code="min_age_not_met",
                            antigen=code,
                            message=(
                                f"{_SERIES_LABELS[code]}: dosis {next_dose_idx} a los {dose_age_days} d "
                                f"(< edad mínima biológica de {req_min_age} d)."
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

            if valid_exact_dates and dose_valid:
                req_prev_interval, req_d1_interval = _required_interval_from_prev(
                    code,
                    next_dose_idx,
                    min_interval,
                    effective_target_doses,
                    birth_date=birth_date,
                    dose_date=dt,
                    valid_exact_dates=valid_exact_dates,
                    evaluated_on=evaluated_on,
                )
                interval = (dt - valid_exact_dates[-1]).days
                if req_prev_interval > 0 and interval < req_prev_interval:
                    dose_valid = False
                    signals.append(
                        ImmunizationRuleSignal(
                            code="min_interval_not_met",
                            antigen=code,
                            message=(
                                f"{_SERIES_LABELS[code]}: intervalo de {interval} d "
                                f"(< mínimo de {req_prev_interval} d)."
                            ),
                        )
                    )
                elif (
                    req_d1_interval is not None
                    and (dt - valid_exact_dates[0]).days < req_d1_interval
                ):
                    dose_valid = False
                    d1_interval = (dt - valid_exact_dates[0]).days
                    signals.append(
                        ImmunizationRuleSignal(
                            code="min_interval_not_met",
                            antigen=code,
                            message=(
                                f"{_SERIES_LABELS[code]}: intervalo desde 1ra dosis de {d1_interval} d "
                                f"(< mínimo de {req_d1_interval} d)."
                            ),
                        )
                    )

            if (code, rec.immunization_id) in invalid_live_keys:
                dose_valid = False

            if dose_valid:
                valid_exact_dates.append(dt)

        valid_dose_count = len(valid_exact_dates) + partial_count
        has_contraindication = any(
            bool(rec.contraindication_note and rec.contraindication_note.strip())
            for _, rec in entries
        )

        if code == "influenza":
            series_evals.append(
                _evaluate_influenza(
                    program_tier=program_tier,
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

        if (
            code == "rotavirus"
            and age_days is not None
            and ((valid_dose_count == 0 and age_days >= 105) or age_days > 244)
        ):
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
            req_min_age = _required_min_age_for_dose(
                code, next_dose_num, min_age, effective_target_doses
            )
            last_dt = valid_exact_dates[-1] if valid_exact_dates else None
            req_prev_interval, req_d1_interval = _required_interval_from_prev(
                code,
                next_dose_num,
                min_interval,
                effective_target_doses,
                birth_date=birth_date,
                dose_date=evaluated_on,
                valid_exact_dates=valid_exact_dates,
                evaluated_on=evaluated_on,
            )
            prev_ok = (
                last_dt is None or (evaluated_on - last_dt).days >= req_prev_interval
            )
            d1_ok = (
                req_d1_interval is None
                or not valid_exact_dates
                or (evaluated_on - valid_exact_dates[0]).days >= req_d1_interval
            )
            interval_ok = prev_ok and d1_ok
            min_age_ok = age_days >= req_min_age
            if age_days > rec_age + 30 and interval_ok and min_age_ok:
                status = "catch_up_due"
                catch_up = True
                note = f"Continuar con dosis {next_dose_num}/{effective_target_doses} en catch-up (sin reiniciar esquema)."
            elif age_days >= rec_age and interval_ok and min_age_ok:
                status = "due_now"
                catch_up = False
                note = f"Corresponde dosis {next_dose_num}/{effective_target_doses} en esta edad."
            else:
                status = "upcoming"
                catch_up = False
                # AUD-57: in catch-up awaiting minimum interval, report real pending interval/date.
                if last_dt is not None and not prev_ok and age_days >= rec_age:
                    eligible_on = last_dt + timedelta(days=req_prev_interval)
                    note = (
                        f"Próxima dosis {next_dose_num}/{effective_target_doses} prevista tras "
                        f"intervalo mínimo de {req_prev_interval} días (desde {eligible_on.isoformat()})."
                    )
                elif (
                    valid_exact_dates
                    and req_d1_interval is not None
                    and not d1_ok
                    and age_days >= rec_age
                ):
                    eligible_on = valid_exact_dates[0] + timedelta(days=req_d1_interval)
                    note = (
                        f"Próxima dosis {next_dose_num}/{effective_target_doses} prevista tras "
                        f"intervalo mínimo de {req_d1_interval} días desde la 1ra dosis "
                        f"(desde {eligible_on.isoformat()})."
                    )
                else:
                    target_age_note = max(rec_age, req_min_age)
                    note = f"Próxima dosis {next_dose_num}/{effective_target_doses} prevista desde {target_age_note} días."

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

    # AUD-12: deterministic signal deduplication matching Rust.
    dedup_signals: list[ImmunizationRuleSignal] = []
    seen_signal_keys: set[tuple[str, AntigenSeriesCode | None, str]] = set()
    for sig in signals:
        key = (sig.code, sig.antigen, sig.message)
        if key not in seen_signal_keys:
            seen_signal_keys.add(key)
            dedup_signals.append(sig)

    return ImmunizationScheduleEvaluationResponse(
        patient_id=patient_id,
        evaluated_on=evaluated_on.isoformat(),
        schedule_profile=schedule_profile,
        schedule_version=_SCHEDULE_VERSIONS[schedule_profile],
        age_days=age_days,
        series=series_evals,
        signals=dedup_signals,
    )
