from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.domain.policies import clinical_level_allows
from src.api.clinical_records.application.access_cases import (
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.allergies_cases import (
    valid_allergies_for_patient,
)
from src.api.clinical_records.application.antecedents_cases import (
    valid_antecedents_for_patient,
)
from src.api.clinical_records.application.conditions_cases import (
    valid_conditions_for_patient,
)
from src.api.medications.application.medication_cases import (
    valid_declared_medications_for_patient,
)
from src.api.patients.application.patients_cases import (
    clinical_date,
    clinical_patient,
    clinical_server_time,
)
from src.api.specialties.domain.systemic_crosscheck import (
    DentalSystemicCrosscheckQuery,
    DentalSystemicCrosscheckResponse,
    evaluate_dental_systemic_crosscheck,
    parse_clinical_date_end,
)
from src.core import Err, Ok
from src.core.db import transaction
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def read_dental_systemic_crosscheck(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: DentalSystemicCrosscheckQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        context = scope.value
        missing_sections: list[str] = []

        allergy_texts: list[str] = []
        if clinical_level_allows(context, "allergies", "read"):
            allergies = await valid_allergies_for_patient(db, account_id, patient_id)
            allergy_texts = [
                f"{item.substance} {item.reaction_description or ''}".strip()
                for item in allergies
            ]
        else:
            missing_sections.append("allergies")

        now = await clinical_server_time(db)
        today = await clinical_date(db, context.account.time_zone, now)

        medication_texts: list[str] = []
        historical_medication_texts: list[str] = []
        if clinical_level_allows(context, "declared_medications", "read"):
            meds = await valid_declared_medications_for_patient(
                db, account_id, patient_id
            )
            for item in meds:
                end = parse_clinical_date_end(item.end_date) if item.end_date else None
                if end is not None and end < today:
                    historical_medication_texts.append(item.medication_name)
                else:
                    medication_texts.append(item.medication_name)
        else:
            missing_sections.append("declared_medications")

        condition_texts: list[str] = []
        if clinical_level_allows(context, "conditions", "read"):
            conditions = await valid_conditions_for_patient(
                db, account_id, patient_id
            )
            condition_texts = [item.name for item in conditions]
        else:
            missing_sections.append("conditions")

        antecedent_texts: list[str] = []
        if clinical_level_allows(context, "antecedents", "read"):
            antecedents = await valid_antecedents_for_patient(
                db, account_id, patient_id
            )
            antecedent_texts = [item.content for item in antecedents]
        else:
            missing_sections.append("antecedents")

        response: DentalSystemicCrosscheckResponse = (
            evaluate_dental_systemic_crosscheck(
                patient_id=patient_id,
                evaluated_at=now,
                allergy_texts=allergy_texts,
                medication_texts=medication_texts,
                condition_texts=condition_texts,
                antecedent_texts=antecedent_texts,
                missing_read_sections=missing_sections,
                historical_medication_texts=historical_medication_texts,
                planned_procedure=query.planned_procedure,
                planned_analgesic=query.planned_analgesic,
                planned_duration_days=query.planned_duration_days,
            )
        )

        await record_clinical_read(
            db,
            context,
            "EvaluateDentalSystemicCrosscheck",
            "dental_systemic_crosscheck",
            str(patient_id),
        )

    return Ok(response)
