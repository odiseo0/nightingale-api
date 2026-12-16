from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.domain.policies import clinical_level_allows
from src.api.clinical_records.application.access_cases import (
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.measurements_cases import (
    read_patient_measurement_series,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
)
from src.api.specialties.domain.local_anesthetic_ceiling import (
    DentalAnestheticCeilingQuery,
    DentalAnestheticCeilingResponse,
    evaluate_dental_anesthetic_ceiling,
)
from src.core import Err, Ok
from src.core.db import transaction
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _account_tz(tz_name: str | None) -> ZoneInfo:
    if tz_name:
        try:
            return ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            pass
    return ZoneInfo("America/Caracas")


def _completed_years(birth_date: date | None, reference_date: date) -> int | None:
    if birth_date is None or birth_date > reference_date:
        return None
    years = reference_date.year - birth_date.year
    if (reference_date.month, reference_date.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


async def read_dental_anesthetic_ceiling(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: DentalAnestheticCeilingQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope

        patient = await clinical_patient(db, account_id, patient_id)
        if patient is Empty:
            return Err(AccountObjectNotFound())

        context = scope.value
        missing_sections: list[str] = []
        latest_weight_kg: Decimal | None = None
        latest_weight_measured_at = None

        if clinical_level_allows(context, "measurements", "read"):
            rows = await read_patient_measurement_series(
                db, account_id, patient_id, "weight"
            )
            latest = max(
                (
                    row
                    for row in rows
                    if row.record_status == "valid"
                    and row.value is not None
                    and row.value > 0
                ),
                key=lambda row: (row.measured_at, row.id),
                default=None,
            )
            if latest is not None:
                latest_weight_kg = latest.value
                latest_weight_measured_at = latest.measured_at
        else:
            missing_sections.append("measurements")

        now = await clinical_server_time(db)
        tz = _account_tz(getattr(getattr(context, "account", None), "time_zone", None))
        today = now.astimezone(tz).date() if now.tzinfo is not None else now.date()
        patient_age_years = _completed_years(patient.birth_date, today)

        response: DentalAnestheticCeilingResponse = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=latest_weight_kg,
            latest_weight_measured_at=latest_weight_measured_at,
            patient_age_years=patient_age_years,
            missing_read_sections=missing_sections,
            weight_kg_override=query.weight_kg_override,
            cartridge_volume_ml=query.cartridge_volume_ml,
        )

        await record_clinical_read(
            db,
            context,
            "EvaluateDentalAnestheticCeiling",
            "dental_anesthetic_ceiling",
            str(patient_id),
        )

    return Ok(response)
