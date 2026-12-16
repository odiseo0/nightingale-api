from datetime import date
from typing import Literal

from pydantic import ConfigDict, Field

from src.core.schema import BaseModel

type AntigenSeriesCode = Literal[
    "bcg",
    "hepb",
    "dtap_hib_polio",
    "pcv",
    "rotavirus",
    "mmr",
    "varicella",
    "yellow_fever",
    "hepa",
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


def _normalize_cvx(cvx: str) -> str:
    stripped = cvx.strip().lstrip("0")
    return stripped or "0"

_SERIES_LABELS: dict[AntigenSeriesCode, str] = {
    "bcg": "BCG",
    "hepb": "Hepatitis B",
    "dtap_hib_polio": "Pentavalente / Hexavalente / DTaP",
    "pcv": "Neumococo conjugada (PCV)",
    "rotavirus": "Rotavirus oral",
    "mmr": "Triple Viral (SRP / MMR)",
    "varicella": "Varicela",
    "yellow_fever": "Fiebre Amarilla",
    "hepa": "Hepatitis A",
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
    age_days: int | None = None
    series: list[AntigenSeriesEvaluation] = Field(default_factory=list)
    signals: list[ImmunizationRuleSignal] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


def _match_series(record: ImmunizationRecordInput) -> tuple[AntigenSeriesCode, ...]:
    if record.cvx_code:
        norm = _normalize_cvx(record.cvx_code)
        if norm in _CVX_TO_SERIES:
            return _CVX_TO_SERIES[norm]
    name = record.vaccine_name.strip().lower()
    matched: list[AntigenSeriesCode] = []
    if "hexavalente" in name:
        return ("dtap_hib_polio", "hepb")
    if "pentavalente" in name or "dtap" in name or "dpt" in name:
        matched.append("dtap_hib_polio")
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
    if "tdap" in name:
        matched.append("tdap")
    return tuple(dict.fromkeys(matched))


def _parse_exact_date(value: str) -> date | None:
    if len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def evaluate_immunization_schedule(
    patient_id: str,
    birth_date: date | None,
    evaluated_on: date,
    records: list[ImmunizationRecordInput],
) -> ImmunizationScheduleEvaluationResponse:
    """Pure CDC CDSi-aligned pediatric immunization schedule evaluator (D34)."""
    age_days: int | None = (
        max((evaluated_on - birth_date).days, 0) if birth_date is not None else None
    )
    signals: list[ImmunizationRuleSignal] = []

    valid_records = [r for r in records if r.record_status == "valid"]
    by_series: dict[AntigenSeriesCode, list[tuple[date | None, ImmunizationRecordInput]]] = {
        code: [] for code in _SERIES_RULES
    }
    live_doses: list[tuple[date, AntigenSeriesCode, str]] = []

    for rec in valid_records:
        exact_dt = _parse_exact_date(rec.occurrence_date)
        series_list = _match_series(rec)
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
    for code, (target_doses, min_age, min_interval, rec_ages) in _SERIES_RULES.items():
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

        if valid_dose_count >= effective_target_doses:
            series_evals.append(
                AntigenSeriesEvaluation(
                    antigen=code,
                    label=_SERIES_LABELS[code],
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
        age_days=age_days,
        series=series_evals,
        signals=signals,
    )
