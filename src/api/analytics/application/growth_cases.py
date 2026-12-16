from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.domain.policies import clinical_level_allows
from src.api.analytics.domain.growth import (
    GrowthInput,
    GrowthPoint,
    GrowthResponse,
    GrowthResult,
    adjust_length_height_cm,
    compute_corrected_age_days,
    compute_growth,
    evaluate_growth_signals,
)
from src.api.analytics.domain.pediatric_vitals import (
    AAP2017_BP_DATASET_SHA256,
    AAP2017_BP_VERSION,
    PediatricVitalsResponse,
    evaluate_heart_rate,
    evaluate_pediatric_bp,
    evaluate_respiratory_rate,
)
from src.api.analytics.domain.references import (
    Indicator,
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

        tz = _account_tz(getattr(getattr(scope.value, "account", None), "time_zone", None))
        lenhei_by_date: dict[date, list] = {}
        if indicator == "weight_for_age":
            rows = await dao_measurements_series(
                db, account_id, patient_id, "weight"
            )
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
            rows = await dao_measurements_series(
                db, account_id, patient_id, "weight"
            )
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
                    meters = adjusted_cm / Decimal("100")
                    bmi_value = (row.value / (meters * meters)).quantize(Decimal("0.0001"))
                    growth_input = GrowthInput(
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
                        x_value=result.x_value,
                        x_unit=result.x_unit,
                        z_score=str(result.z_score),
                        percentile=str(result.percentile),
                        length_height_adjustment_cm=str(adj) if adj is not None else None,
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
                        x_value=result.x_value,
                        x_unit=result.x_unit,
                        length_height_adjustment_cm=str(adj) if adj is not None else None,
                        limit_explanation=result.limit_explanation,
                        source_measurement_id=str(row.id),
                        source_version=row.version,
                    )
                )

        reference_code: ReferenceCode | None = (
            next(iter(seen_reference_codes))
            if len(seen_reference_codes) == 1
            else None
        )
        velocity_g_per_day, signals = evaluate_growth_signals(
            indicator, points, birth_weight_g=birth_weight_g
        )
        response = GrowthResponse(
            patient_id=str(patient_id),
            indicator=indicator,
            reference_code=reference_code,
            reference_version=reference_version,
            reference_sha256=reference_sha256,
            uses_corrected_age=any(
                point.corrected_age_days is not None for point in points
            ),
            velocity_g_per_day=velocity_g_per_day,
            signals=signals,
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
        if profile is not Empty and profile.sex_at_birth in ("male", "female"):
            sex = profile.sex_at_birth

        tz = _account_tz(getattr(getattr(scope.value, "account", None), "time_zone", None))
        today = await clinical_today(
            db, getattr(getattr(scope.value, "account", None), "time_zone", None) or "America/Caracas"
        )
        birth_date = getattr(patient, "birth_date", None)
        age_days: int | None = (today - birth_date).days if birth_date is not None else None
        age_years: int | None = None
        if birth_date is not None:
            age_years = today.year - birth_date.year - (
                (today.month, today.day) < (birth_date.month, birth_date.day)
            )

        hr_row = _latest_valid(
            await dao_measurements_series(db, account_id, patient_id, "heart_rate")
        )
        rr_row = _latest_valid(
            await dao_measurements_series(
                db, account_id, patient_id, "respiratory_rate"
            )
        )
        bp_row = _latest_valid(
            await dao_measurements_series(
                db, account_id, patient_id, "blood_pressure"
            )
        )

        heart_rate_eval = None
        if hr_row is not None and hr_row.value is not None and birth_date is not None:
            hr_date = hr_row.measured_at.astimezone(tz).date()
            hr_age_days = (hr_date - birth_date).days
            if hr_age_days >= 0:
                heart_rate_eval = evaluate_heart_rate(
                    hr_age_days, float(hr_row.value), hr_date.isoformat()
                )

        respiratory_rate_eval = None
        if rr_row is not None and rr_row.value is not None and birth_date is not None:
            rr_date = rr_row.measured_at.astimezone(tz).date()
            rr_age_days = (rr_date - birth_date).days
            if rr_age_days >= 0:
                respiratory_rate_eval = evaluate_respiratory_rate(
                    rr_age_days, float(rr_row.value), rr_date.isoformat()
                )

        bp_eval = None
        if bp_row is not None and (
            bp_row.systolic_value is not None or bp_row.diastolic_value is not None
        ):
            bp_d = bp_row.measured_at.astimezone(tz).date()
            height_pct: float | None = None
            if birth_date is not None and sex is not None:
                lengths = await dao_measurements_series(
                    db, account_id, patient_id, "length"
                )
                heights = await dao_measurements_series(
                    db, account_id, patient_id, "height"
                )
                lenhei_candidates = [
                    r
                    for r in [*lengths, *heights]
                    if r.record_status == "valid"
                    and r.value is not None
                    and r.measured_at.astimezone(tz).date() >= birth_date
                    and abs((r.measured_at - bp_row.measured_at).total_seconds()) <= 365 * 86400
                ]
                lenhei_row = (
                    min(
                        lenhei_candidates,
                        key=lambda r: (
                            abs((r.measured_at - bp_row.measured_at).total_seconds()),
                            -r.measured_at.timestamp(),
                        ),
                    )
                    if lenhei_candidates
                    else None
                )
                if lenhei_row is not None and lenhei_row.value is not None:
                    lh_age_days = (lenhei_row.measured_at.astimezone(tz).date() - birth_date).days
                    lh_res = compute_growth(
                        GrowthInput(
                            indicator="length_height_for_age",
                            sex=sex,
                            age_days=lh_age_days,
                            value=lenhei_row.value,
                            measurement_kind=lenhei_row.kind,
                        )
                    )
                    if isinstance(lh_res, GrowthResult):
                        height_pct = float(lh_res.percentile)

            bp_age_years = age_years
            if birth_date is not None:
                bp_age_years = bp_d.year - birth_date.year - (
                    (bp_d.month, bp_d.day) < (birth_date.month, birth_date.day)
                )
                if bp_age_years < 0:
                    bp_age_years = None

            bp_eval = evaluate_pediatric_bp(
                sex=sex,
                age_years=bp_age_years,
                height_percentile=height_pct,
                systolic_mmhg=(
                    float(bp_row.systolic_value)
                    if bp_row.systolic_value is not None
                    else None
                ),
                diastolic_mmhg=(
                    float(bp_row.diastolic_value)
                    if bp_row.diastolic_value is not None
                    else None
                ),
                measured_at=bp_d.isoformat(),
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
