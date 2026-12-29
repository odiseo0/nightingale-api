from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.api.accounts.domain.accounts import has_neonatology_module
from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.domain.policies import clinical_level_allows
from src.api.analytics.domain.growth import (
    GrowthInput,
    GrowthPoint,
    GrowthReferenceBandPoint,
    GrowthResponse,
    GrowthResult,
    adjust_length_height_cm,
    compute_corrected_age_days,
    compute_growth,
    compute_pma_days,
    evaluate_growth_signals,
    format_pma_weeks,
    sample_growth_reference_bands,
    sample_mixed_who_reference_bands,
)
from src.api.analytics.domain.pediatric_vitals import (
    AAP2017_BP_DATASET_SHA256,
    AAP2017_BP_VERSION,
    PediatricBpEvaluation,
    PediatricVitalsResponse,
    evaluate_heart_rate,
    evaluate_pediatric_bp,
    evaluate_respiratory_rate,
)
from src.api.analytics.domain.references import (
    INTERGROWTH21_PRETERM_DATASET_SHA256,
    INTERGROWTH21_PRETERM_INDICATORS,
    INTERGROWTH21_PRETERM_VERSION,
    WHO2006_MAX_AGE_DAYS,
    WHO2006_RECUMBENT_MAX_DAYS,
    WHO_LMS_DATASET_SHA256,
    WHO_LMS_VERSION,
    Indicator,
    LenHeiMode,
    ReferenceCode,
    Sex,
)
from src.api.clinical_records.application.access_cases import (
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.clinical_cases import (
    read_patient_clinical_profile_row,
)
from src.api.clinical_records.application.measurements_cases import (
    read_patient_latest_measurements_by_kind as dao_measurements_latest,
)
from src.api.clinical_records.application.measurements_cases import (
    read_patient_measurement_series as dao_measurements_series,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_today,
)
from src.core import Err, Ok
from src.core.db import transaction
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _account_tz(time_zone: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(time_zone or "America/Caracas")
    except ZoneInfoNotFoundError:
        return ZoneInfo("America/Caracas")


def _select_lenhei_partner(candidates: list, effective_age_days: int):
    expected_kind: Literal["length", "height"] = (
        "length" if effective_age_days <= 730 else "height"
    )
    preferred = [row for row in candidates if row.kind == expected_kind]
    pool = preferred or candidates
    return max(pool, key=lambda row: (row.measured_at, row.id))


async def read_growth(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    indicator: Indicator,
    include_reference_bands: bool = False,
    reference_code: ReferenceCode | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "measurements")

        if isinstance(scope, Err):
            return scope

        patient = await clinical_patient(db, account_id, patient_id)

        if patient is Empty:
            return Err(AccountObjectNotFound())

        profile = (
            await read_patient_clinical_profile_row(db, account_id, patient_id)
            if clinical_level_allows(scope.value, "profile", "read")
            else Empty
        )
        sex: Sex | None = None
        ga_weeks: int | None = None
        ga_days: int | None = None

        birth_weight_g: int | None = None

        if profile is not Empty:
            if profile.sex_at_birth in ("male", "female"):
                sex = profile.sex_at_birth
            ga_weeks = getattr(profile, "gestational_age_weeks", None)
            ga_days = getattr(profile, "gestational_age_days", None)
            birth_weight_g = getattr(profile, "birth_weight_g", None)

        tz = _account_tz(
            getattr(getattr(scope.value, "account", None), "time_zone", None)
        )
        lenhei_by_date: dict[date, list] = {}
        if indicator == "weight_for_age":
            rows = await dao_measurements_series(db, account_id, patient_id, "weight")
        elif indicator == "head_circumference_for_age":
            rows = await dao_measurements_series(
                db, account_id, patient_id, "head_circumference"
            )
        elif indicator == "length_height_for_age":
            lengths = await dao_measurements_series(
                db, account_id, patient_id, "length"
            )
            heights = await dao_measurements_series(
                db, account_id, patient_id, "height"
            )
            rows = sorted(
                [*lengths, *heights], key=lambda item: (item.measured_at, item.id)
            )
        else:
            rows = await dao_measurements_series(db, account_id, patient_id, "weight")
            lengths = await dao_measurements_series(
                db, account_id, patient_id, "length"
            )
            heights = await dao_measurements_series(
                db, account_id, patient_id, "height"
            )
            for item in [*lengths, *heights]:
                if item.record_status != "valid" or item.value is None:
                    continue
                lenhei_by_date.setdefault(
                    item.measured_at.astimezone(tz).date(), []
                ).append(item)

        rows = sorted(rows, key=lambda item: (item.measured_at, item.id))

        points: list[GrowthPoint] = []
        seen_reference_codes: set[ReferenceCode] = set()
        reference_version: str | None = None
        reference_sha256: str | None = None

        for row in rows:
            if row.record_status != "valid" or row.value is None:
                continue

            measured_on = row.measured_at.astimezone(tz).date()
            age_days = (
                (measured_on - patient.birth_date).days
                if patient.birth_date is not None
                else None
            )

            if age_days is None or age_days < 0 or sex is None:
                points.append(
                    GrowthPoint(
                        measured_at=measured_on.isoformat(),
                        value=str(row.value),
                        age_days=max(age_days or 0, 0),
                        x_value=str(max(age_days or 0, 0)),
                        x_unit="days",
                        limit_explanation="Falta nacimiento o sexo al nacer; no se aplica referencia.",
                        source_measurement_id=str(row.id),
                        source_version=row.version,
                    )
                )
                continue

            corrected = compute_corrected_age_days(age_days, ga_weeks, ga_days)
            effective_age_days = corrected if corrected is not None else age_days

            if indicator in ("weight_for_length", "bmi_for_age"):
                # Parity rule #4 (AUD-41): check negative corrected age BEFORE missing lenhei partner.
                if effective_age_days < 0:
                    pma_days = compute_pma_days(age_days, ga_weeks, ga_days)
                    pma_weeks = format_pma_weeks(pma_days)
                    points.append(
                        GrowthPoint(
                            measured_at=measured_on.isoformat(),
                            value=str(row.value),
                            age_days=age_days,
                            corrected_age_days=corrected,
                            postmenstrual_weeks=pma_weeks,
                            x_value=str(effective_age_days),
                            x_unit="days",
                            limit_explanation=(
                                "Edad gestacional corregida menor a 0 días (aún no alcanza edad de término "
                                "para tablas OMS 2006); no se extrapola."
                            ),
                            source_measurement_id=str(row.id),
                            source_version=row.version,
                        )
                    )
                    continue
                candidates = lenhei_by_date.get(measured_on, [])
                if not candidates:
                    points.append(
                        GrowthPoint(
                            measured_at=measured_on.isoformat(),
                            value=str(row.value),
                            age_days=age_days,
                            corrected_age_days=corrected,
                            x_value=str(effective_age_days),
                            x_unit="days",
                            limit_explanation="Falta longitud o talla de la misma fecha para calcular este indicador.",
                            source_measurement_id=str(row.id),
                            source_version=row.version,
                        )
                    )
                    continue
                partner = _select_lenhei_partner(candidates, effective_age_days)
                if indicator == "weight_for_length":
                    growth_input = GrowthInput(
                        reference_code=reference_code,
                        indicator=indicator,
                        sex=sex,
                        age_days=age_days,
                        value=row.value,
                        length_cm=partner.value,
                        measurement_kind=partner.kind,
                        gestational_age_weeks=ga_weeks,
                        gestational_age_days=ga_days,
                    )
                    point_value = str(row.value)
                    bmi_adjustment: Decimal | None = None
                else:
                    adjusted_cm, bmi_adjustment = adjust_length_height_cm(
                        partner.value, partner.kind, effective_age_days
                    )
                    meters = adjusted_cm / Decimal(100)
                    # Parity rule #6 (AUD-41): BMI quantized ROUND_HALF_UP to 4 decimals.
                    bmi_value = (row.value / (meters * meters)).quantize(
                        Decimal("0.0001"), rounding=ROUND_HALF_UP
                    )
                    growth_input = GrowthInput(
                        reference_code=reference_code,
                        indicator=indicator,
                        sex=sex,
                        age_days=age_days,
                        value=bmi_value,
                        measurement_kind="bmi",
                        gestational_age_weeks=ga_weeks,
                        gestational_age_days=ga_days,
                    )
                    point_value = str(bmi_value)
            else:
                growth_input = GrowthInput(
                    reference_code=reference_code,
                    indicator=indicator,
                    sex=sex,
                    age_days=age_days,
                    value=row.value,
                    measurement_kind=row.kind,
                    gestational_age_weeks=ga_weeks,
                    gestational_age_days=ga_days,
                )
                point_value = str(row.value)
                bmi_adjustment = None

            result = compute_growth(growth_input)

            if isinstance(result, GrowthResult):
                seen_reference_codes.add(result.reference_code)
                reference_version = result.reference_version
                reference_sha256 = result.reference_sha256
                adj = (
                    bmi_adjustment
                    if indicator == "bmi_for_age"
                    else result.length_height_adjustment_cm
                )
                points.append(
                    GrowthPoint(
                        measured_at=measured_on.isoformat(),
                        value=point_value,
                        age_days=age_days,
                        corrected_age_days=result.corrected_age_days,
                        postmenstrual_weeks=result.postmenstrual_weeks,
                        x_value=result.x_value,
                        x_unit=result.x_unit,
                        z_score=str(result.z_score),
                        percentile=str(result.percentile),
                        length_height_adjustment_cm=str(adj)
                        if adj is not None
                        else None,
                        reference_code=result.reference_code,
                        source_measurement_id=str(row.id),
                        source_version=row.version,
                    )
                )
            else:
                adj = (
                    bmi_adjustment
                    if indicator == "bmi_for_age"
                    else result.length_height_adjustment_cm
                )
                points.append(
                    GrowthPoint(
                        measured_at=measured_on.isoformat(),
                        value=point_value,
                        age_days=age_days,
                        corrected_age_days=result.corrected_age_days,
                        postmenstrual_weeks=result.postmenstrual_weeks,
                        x_value=result.x_value,
                        x_unit=result.x_unit,
                        length_height_adjustment_cm=str(adj)
                        if adj is not None
                        else None,
                        limit_explanation=result.limit_explanation,
                        source_measurement_id=str(row.id),
                        source_version=row.version,
                    )
                )

        resolved_reference_code: ReferenceCode | None = (
            next(iter(seen_reference_codes)) if len(seen_reference_codes) == 1 else None
        )
        if len(seen_reference_codes) > 1:
            has_preterm = "intergrowth21_preterm" in seen_reference_codes
            if has_preterm:
                reference_version = None
                reference_sha256 = None
            else:
                reference_version = WHO_LMS_VERSION
                reference_sha256 = WHO_LMS_DATASET_SHA256

        reference_bands: list[GrowthReferenceBandPoint] = []
        if include_reference_bands and sex is not None:
            is_preterm = ga_weeks is not None and ga_weeks < 37
            band_ref: ReferenceCode | None = reference_code
            if band_ref == "intergrowth21_preterm" and not is_preterm:
                band_ref = None
            today_eff: int | None = None
            if (
                band_ref is None
                or not any(p.reference_code == band_ref for p in points)
            ) and patient.birth_date is not None:
                today = await clinical_today(
                    db,
                    getattr(getattr(scope.value, "account", None), "time_zone", None)
                    or "America/Caracas",
                )
                today_age = max((today - patient.birth_date).days, 0)
                today_corr = compute_corrected_age_days(today_age, ga_weeks, ga_days)
                today_eff = today_corr if today_corr is not None else today_age

            if band_ref is None and reference_code is None:
                latest_with_ref = next(
                    (p for p in reversed(points) if p.reference_code is not None),
                    None,
                )
                if latest_with_ref is not None:
                    band_ref = latest_with_ref.reference_code
                elif today_eff is not None:
                    if (
                        is_preterm
                        and today_eff < 0
                        and indicator in INTERGROWTH21_PRETERM_INDICATORS
                    ):
                        band_ref = "intergrowth21_preterm"
                    elif today_eff <= WHO2006_MAX_AGE_DAYS:
                        band_ref = "who2006"
                    elif indicator in (
                        "weight_for_age",
                        "length_height_for_age",
                        "bmi_for_age",
                    ):
                        band_ref = "who2007"
                    else:
                        band_ref = "who2006"

            if band_ref is not None:
                is_mixed_who = (
                    reference_code is None
                    and {"who2006", "who2007"}.issubset(seen_reference_codes)
                    and indicator
                    in ("weight_for_age", "length_height_for_age", "bmi_for_age")
                )
                if is_mixed_who:
                    xs_06 = [
                        Decimal(p.x_value)
                        for p in points
                        if p.reference_code == "who2006"
                    ]
                    xs_07 = [
                        Decimal(p.x_value)
                        for p in points
                        if p.reference_code == "who2007"
                    ]
                    reference_bands = sample_mixed_who_reference_bands(
                        indicator=indicator,
                        sex=sex,
                        who2006_min_x=min(xs_06),
                        who2007_max_x=max(xs_07),
                    )
                    if reference_bands:
                        reference_version = WHO_LMS_VERSION
                        reference_sha256 = WHO_LMS_DATASET_SHA256
                else:
                    matching = [p for p in points if p.reference_code == band_ref]
                    if matching:
                        last_eff = (
                            matching[-1].corrected_age_days
                            if matching[-1].corrected_age_days is not None
                            else matching[-1].age_days
                        )
                        lenhei_mode: LenHeiMode = (
                            "length"
                            if last_eff <= WHO2006_RECUMBENT_MAX_DAYS
                            else "height"
                        )
                        # AUD-16: for weight_for_length, restrict band windowing to points in the same posture mode.
                        if indicator == "weight_for_length" and band_ref == "who2006":
                            mode_matching = [
                                p
                                for p in matching
                                if (
                                    (
                                        p.corrected_age_days
                                        if p.corrected_age_days is not None
                                        else p.age_days
                                    )
                                    <= WHO2006_RECUMBENT_MAX_DAYS
                                )
                                == (lenhei_mode == "length")
                            ]
                            if mode_matching:
                                matching = mode_matching
                        xs = [Decimal(p.x_value) for p in matching]
                        win_min_x: Decimal | None = min(xs)
                        win_max_x: Decimal | None = max(xs)
                    else:
                        win_min_x = None
                        win_max_x = None
                        last_eff = today_eff if today_eff is not None else 0
                        lenhei_mode = (
                            "length"
                            if last_eff <= WHO2006_RECUMBENT_MAX_DAYS
                            else "height"
                        )
                    reference_bands = sample_growth_reference_bands(
                        reference_code=band_ref,
                        indicator=indicator,
                        sex=sex,
                        window_min_x=win_min_x,
                        window_max_x=win_max_x,
                        lenhei_mode=lenhei_mode,
                    )
                    if reference_bands and (
                        reference_version is None or len(seen_reference_codes) > 1
                    ):
                        if band_ref == "intergrowth21_preterm":
                            reference_version = INTERGROWTH21_PRETERM_VERSION
                            reference_sha256 = INTERGROWTH21_PRETERM_DATASET_SHA256
                        else:
                            reference_version = WHO_LMS_VERSION
                            reference_sha256 = WHO_LMS_DATASET_SHA256
                        if resolved_reference_code is None and not seen_reference_codes:
                            resolved_reference_code = band_ref

        velocity_g_per_day, signals = evaluate_growth_signals(
            indicator, points, birth_weight_g=birth_weight_g
        )
        response = GrowthResponse(
            patient_id=str(patient_id),
            indicator=indicator,
            reference_code=resolved_reference_code,
            reference_version=reference_version,
            reference_sha256=reference_sha256,
            uses_corrected_age=any(
                point.corrected_age_days is not None for point in points
            ),
            neonatology_module_active=has_neonatology_module(scope.value),
            velocity_g_per_day=velocity_g_per_day,
            signals=signals,
            reference_bands=reference_bands,
            points=points,
        )

        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientGrowth",
            "patient_measurement",
            str(patient_id),
        )

    return Ok(response)


def _latest_valid(rows: list):
    valid = [r for r in rows if r.record_status == "valid"]
    if not valid:
        return None
    return max(valid, key=lambda r: (r.measured_at, r.id))


async def read_pediatric_vitals(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "measurements")
        if isinstance(scope, Err):
            return scope

        patient = await clinical_patient(db, account_id, patient_id)
        if patient is Empty:
            return Err(AccountObjectNotFound())

        profile = (
            await read_patient_clinical_profile_row(db, account_id, patient_id)
            if clinical_level_allows(scope.value, "profile", "read")
            else Empty
        )
        sex: Sex | None = None
        ga_weeks: int | None = None
        ga_days: int | None = None
        if profile is not Empty:
            if profile.sex_at_birth in ("male", "female"):
                sex = profile.sex_at_birth
            ga_weeks = getattr(profile, "gestational_age_weeks", None)
            ga_days = getattr(profile, "gestational_age_days", None)

        tz = _account_tz(
            getattr(getattr(scope.value, "account", None), "time_zone", None)
        )
        today = await clinical_today(
            db,
            getattr(getattr(scope.value, "account", None), "time_zone", None)
            or "America/Caracas",
        )
        birth_date = getattr(patient, "birth_date", None)
        # Parity rule #7 (AUD-41): birth_date > today yields age_days=None, age_years=None.
        age_days: int | None = None
        age_years: int | None = None
        if birth_date is not None and today >= birth_date:
            age_days = (today - birth_date).days
            age_years = (
                today.year
                - birth_date.year
                - ((today.month, today.day) < (birth_date.month, birth_date.day))
            )

        latest_rows = await dao_measurements_latest(db, account_id, patient_id)
        latest_by_kind: dict[str, object] = {}
        for row in latest_rows:
            if getattr(row, "record_status", "valid") != "valid":
                continue
            existing = latest_by_kind.get(row.kind)
            if existing is None or (row.measured_at, row.id) > (
                existing.measured_at,
                existing.id,
            ):
                latest_by_kind[row.kind] = row

        hr_row = latest_by_kind.get("heart_rate")
        rr_row = latest_by_kind.get("respiratory_rate")
        bp_row = latest_by_kind.get("blood_pressure")

        heart_rate_eval = None
        if hr_row is not None and hr_row.value is not None and birth_date is not None:
            hr_date = hr_row.measured_at.astimezone(tz).date()
            hr_age_days = (hr_date - birth_date).days
            if hr_age_days >= 0:
                hr_age_years = (
                    hr_date.year
                    - birth_date.year
                    - (
                        (hr_date.month, hr_date.day)
                        < (birth_date.month, birth_date.day)
                    )
                )
                heart_rate_eval = evaluate_heart_rate(
                    hr_age_days,
                    float(hr_row.value),
                    hr_date.isoformat(),
                    age_years=hr_age_years,
                )

        respiratory_rate_eval = None
        if rr_row is not None and rr_row.value is not None and birth_date is not None:
            rr_date = rr_row.measured_at.astimezone(tz).date()
            rr_age_days = (rr_date - birth_date).days
            if rr_age_days >= 0:
                rr_age_years = (
                    rr_date.year
                    - birth_date.year
                    - (
                        (rr_date.month, rr_date.day)
                        < (birth_date.month, birth_date.day)
                    )
                )
                respiratory_rate_eval = evaluate_respiratory_rate(
                    rr_age_days,
                    float(rr_row.value),
                    rr_date.isoformat(),
                    age_years=rr_age_years,
                )

        bp_eval = None
        if bp_row is not None and (
            bp_row.systolic_value is not None or bp_row.diastolic_value is not None
        ):
            bp_d = bp_row.measured_at.astimezone(tz).date()
            bp_sbp = (
                float(bp_row.systolic_value)
                if bp_row.systolic_value is not None
                else None
            )
            bp_dbp = (
                float(bp_row.diastolic_value)
                if bp_row.diastolic_value is not None
                else None
            )
            if birth_date is not None and bp_d < birth_date:
                map_str = (
                    str(
                        (
                            (Decimal(str(bp_sbp)) + Decimal(2) * Decimal(str(bp_dbp)))
                            / Decimal(3)
                        ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                    )
                    .rstrip("0")
                    .rstrip(".")
                    if bp_sbp is not None and bp_dbp is not None
                    else None
                )
                bp_eval = PediatricBpEvaluation(
                    measured_at=bp_d.isoformat(),
                    systolic_mmhg=f"{bp_sbp:g}" if bp_sbp is not None else None,
                    diastolic_mmhg=f"{bp_dbp:g}" if bp_dbp is not None else None,
                    map_mmhg=map_str,
                    category="unavailable",
                    message="La medición de presión arterial precede a la fecha de nacimiento.",
                    limit_explanation="Fecha de medición anterior al nacimiento.",
                )
            else:
                bp_age_days: int | None = None
                bp_age_years = age_years
                if birth_date is not None:
                    bp_age_days = (bp_d - birth_date).days
                    bp_age_years = (
                        bp_d.year
                        - birth_date.year
                        - ((bp_d.month, bp_d.day) < (birth_date.month, birth_date.day))
                    )

                height_pct: float | None = None
                height_pct_ref: Literal["who2006", "who2007"] | None = None
                if (
                    birth_date is not None
                    and sex is not None
                    and bp_age_years is not None
                    and 3 <= bp_age_years <= 12
                ):
                    window_from = bp_row.measured_at - timedelta(days=366)
                    window_until = bp_row.measured_at + timedelta(days=366)
                    heights = await dao_measurements_series(
                        db,
                        account_id,
                        patient_id,
                        "height",
                        from_at=window_from,
                        until_at=window_until,
                    )
                    lengths = await dao_measurements_series(
                        db,
                        account_id,
                        patient_id,
                        "length",
                        from_at=window_from,
                        until_at=window_until,
                    )
                    # Parity rule #8 (AUD-41): pair height by civil days difference <= 365.
                    lenhei_candidates = [
                        r
                        for r in [*heights, *lengths]
                        if r.record_status == "valid"
                        and r.value is not None
                        and r.measured_at.astimezone(tz).date() >= birth_date
                        and abs((r.measured_at.astimezone(tz).date() - bp_d).days)
                        <= 365
                    ]
                    lenhei_row = (
                        min(
                            lenhei_candidates,
                            key=lambda r: (
                                abs((r.measured_at.astimezone(tz).date() - bp_d).days),
                                0 if r.kind == "height" else 1,
                                -r.measured_at.timestamp(),
                                str(r.id),
                            ),
                        )
                        if lenhei_candidates
                        else None
                    )
                    if lenhei_row is not None and lenhei_row.value is not None:
                        lh_age_days = (
                            lenhei_row.measured_at.astimezone(tz).date() - birth_date
                        ).days
                        lh_res = compute_growth(
                            GrowthInput(
                                indicator="length_height_for_age",
                                sex=sex,
                                age_days=lh_age_days,
                                value=lenhei_row.value,
                                measurement_kind=lenhei_row.kind,
                                gestational_age_weeks=ga_weeks,
                                gestational_age_days=ga_days,
                            )
                        )
                        if isinstance(lh_res, GrowthResult):
                            height_pct = float(lh_res.percentile)
                            if lh_res.reference_code in ("who2006", "who2007"):
                                height_pct_ref = lh_res.reference_code

                bp_eval = evaluate_pediatric_bp(
                    sex=sex,
                    age_years=bp_age_years,
                    height_percentile=height_pct,
                    systolic_mmhg=bp_sbp,
                    diastolic_mmhg=bp_dbp,
                    measured_at=bp_d.isoformat(),
                    age_days=bp_age_days,
                    height_percentile_reference=height_pct_ref,
                )

        response = PediatricVitalsResponse(
            patient_id=str(patient_id),
            evaluated_on=today.isoformat(),
            age_days=age_days,
            heart_rate=heart_rate_eval,
            respiratory_rate=respiratory_rate_eval,
            blood_pressure=bp_eval,
            reference_version=AAP2017_BP_VERSION,
            reference_sha256=AAP2017_BP_DATASET_SHA256,
        )
        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientPediatricVitals",
            "patient_measurement",
            str(patient_id),
        )

    return Ok(response)
