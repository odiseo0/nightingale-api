from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.api.accounts.application.accounts_cases import (
    account_context,
    get_account_context,
)
from src.api.accounts.domain.accounts import ClinicalSection
from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.accounts.domain.policies import clinical_level_allows
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied
from src.api.care_plans.application.plan_cases import (
    valid_provisional_care_plans_for_patient,
)
from src.api.clinical_records.application.access_cases import record_clinical_read
from src.api.clinical_records.application.immunizations_cases import (
    default_schedule_profile_for_account,
    valid_immunizations_for_patient,
)
from src.api.encounters.application.encounters_cases import (
    latest_valid_encounter_for_patient,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
    clinical_today,
)
from src.api.specialties.domain.dental_sessions import DentalLabOrderQuery
from src.api.specialties.domain.pediatric_preventive import (
    PediatricDentalPreventiveQuery,
)
from src.api.specialties.domain.synergy import (
    ClinicalFollowUpSuggestionsResponse,
    LabOrderFollowUpInput,
    PreventiveFollowUpInput,
    ProvisionalPlanFollowUpInput,
    evaluate_clinical_follow_up_suggestions,
)
from src.api.specialties.repository.dental_sessions_dao import dao_dental_lab_orders
from src.api.specialties.repository.pediatric_preventive_dao import (
    dao_pediatric_dental_preventive,
)
from src.core import Err, Ok
from src.core.db import transaction
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

_ALL_CLINICAL_SECTIONS: tuple[ClinicalSection, ...] = (
    "profile",
    "conditions",
    "allergies",
    "encounters",
    "notes",
    "measurements",
    "immunizations",
    "antecedents",
    "declared_medications",
    "care_plans",
    "diagnostic_reports",
    "specialty_templates",
)


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_ACCOUNT_CONTEXT = account_context


async def read_clinical_follow_up_suggestions(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
):
    async with transaction(db):
        if (
            authenticate is not _DEFAULT_AUTHENTICATE
            or account_context is not _DEFAULT_ACCOUNT_CONTEXT
        ):
            identity = await authenticate(db, credential)
            if isinstance(identity, Err):
                return identity
            scope = await account_context(
                db, identity.value, account_id, require_device=True
            )
        else:
            scope = await get_account_context(
                db, credential, account_id, require_device=True
            )
        if isinstance(scope, Err):
            return scope

        context = scope.value
        if context.account.status != "active" or not any(
            clinical_level_allows(context, section, "read")
            for section in _ALL_CLINICAL_SECTIONS
        ):
            return Err(AccessDenied())

        patient = await clinical_patient(db, account_id, patient_id)
        if patient is Empty:
            return Err(AccountObjectNotFound())

        missing_sections: list[str] = []

        last_encounter_date = None
        if clinical_level_allows(context, "encounters", "read"):
            latest_enc = await latest_valid_encounter_for_patient(
                db,
                account_id,
                patient_id,
                include_confidential=context.owner,
            )
            if latest_enc is not Empty:
                try:
                    tz = ZoneInfo(context.account.time_zone or "America/Caracas")
                except ZoneInfoNotFoundError:
                    tz = ZoneInfo("America/Caracas")
                last_encounter_date = latest_enc.occurred_at.astimezone(tz).date()
        else:
            missing_sections.append("encounters")

        immunizations = None
        if clinical_level_allows(context, "immunizations", "read"):
            immunizations = await valid_immunizations_for_patient(
                db, account_id, patient_id
            )
        else:
            missing_sections.append("immunizations")

        provisional_plans = None
        if clinical_level_allows(context, "care_plans", "read"):
            rows = await valid_provisional_care_plans_for_patient(
                db, account_id, patient_id
            )
            provisional_plans = [
                ProvisionalPlanFollowUpInput(
                    plan_id=row.id,
                    provisional_due_date=row.provisional_due_date,
                    title=row.title,
                )
                for row in rows
            ]
        else:
            missing_sections.append("care_plans")

        lab_orders = None
        preventive_records = None
        if clinical_level_allows(context, "specialty_templates", "read"):
            lab_rows, _ = await dao_dental_lab_orders.page(
                db, account_id, patient_id, DentalLabOrderQuery(page=1, shows=500)
            )
            lab_orders = [
                LabOrderFollowUpInput(
                    order_id=row.id,
                    promised_date=row.promised_date,
                    order_status=row.order_status,
                    clinical_stage=row.clinical_stage,
                )
                for row in lab_rows
            ]
            prev_rows, _ = await dao_pediatric_dental_preventive.page(
                db,
                account_id,
                patient_id,
                PediatricDentalPreventiveQuery(page=1, shows=50),
            )
            preventive_records = [
                PreventiveFollowUpInput(
                    record_id=row.id,
                    fluoride_next_due_date=row.fluoride_next_due_date,
                    caries_risk_level=row.caries_risk_level,
                )
                for row in prev_rows
            ]
        else:
            missing_sections.append("specialty_templates")

        now = await clinical_server_time(db)
        today = await clinical_today(db, context.account.time_zone)
        enabled = list(getattr(context.account, "enabled_specialty_modules", []) or [])

        response: ClinicalFollowUpSuggestionsResponse = (
            evaluate_clinical_follow_up_suggestions(
                patient_id=patient_id,
                evaluated_at=now,
                today=today,
                birth_date=patient.birth_date,
                enabled_specialty_modules=enabled,
                missing_read_sections=missing_sections,
                last_encounter_date=last_encounter_date,
                immunization_records=immunizations,
                lab_orders=lab_orders,
                provisional_plans=provisional_plans,
                preventive_records=preventive_records,
                schedule_profile=default_schedule_profile_for_account(context.account),
            )
        )

        await record_clinical_read(
            db,
            context,
            "ReadClinicalFollowUpSuggestions",
            "clinical_follow_up_suggestions",
            str(patient_id),
        )

    return Ok(response)
