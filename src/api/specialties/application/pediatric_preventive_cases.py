from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    has_pediatric_dentistry_module,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.access_cases import (
    clinical_page,
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.encounters.application.encounters_cases import valid_encounter_for_record
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
    lock_clinical_patient,
)
from src.api.specialties.domain.pediatric_preventive import (
    InvalidatePediatricDentalPreventivePayload,
    PediatricDentalPreventiveHistoryResponse,
    PediatricDentalPreventiveQuery,
    PediatricDentalPreventiveResponse,
    RecordPediatricDentalPreventivePayload,
    UpdatePediatricDentalPreventivePayload,
)
from src.api.specialties.repository.models import (
    PediatricDentalPreventiveRecord,
    PediatricDentalPreventiveRecordHistory,
)
from src.api.specialties.repository.pediatric_preventive_dao import (
    dao_pediatric_dental_preventive,
    dao_pediatric_dental_preventive_histories,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import PageQuery
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

PREVENTIVE_ACTIONS = (
    "RecordPediatricDentalPreventive",
    "UpdatePediatricDentalPreventive",
    "InvalidatePediatricDentalPreventive",
)


def pediatric_preventive_response(
    row: PediatricDentalPreventiveRecord,
) -> PediatricDentalPreventiveResponse:
    return PediatricDentalPreventiveResponse(
        record_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        recorded_at=row.recorded_at,
        captured_at_local=row.captured_at_local,
        caries_risk_level=row.caries_risk_level,
        fluoride_varnish_applied=row.fluoride_varnish_applied,
        fluoride_varnish_product=row.fluoride_varnish_product,
        fluoride_next_due_date=row.fluoride_next_due_date,
        sealant_teeth_fdi=row.sealant_teeth_fdi,
        eruption_stage=row.eruption_stage,
        erupting_teeth_fdi=row.erupting_teeth_fdi,
        exfoliating_teeth_fdi=row.exfoliating_teeth_fdi,
        hygiene_guidance_given=row.hygiene_guidance_given,
        diet_counseling_given=row.diet_counseling_given,
        age_guidance_band=row.age_guidance_band,
        notes=row.notes,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def _preventive_history_response(
    row: PediatricDentalPreventiveRecordHistory,
) -> PediatricDentalPreventiveHistoryResponse:
    return PediatricDentalPreventiveHistoryResponse(
        **pediatric_preventive_response(row).model_dump(),
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
    )


async def apply_pediatric_preventive_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.specialty_templates != "read_write":
        return Err(AccessDenied())
    if not has_pediatric_dentistry_module(context):
        return Err(AccessDenied())

    if action == "RecordPediatricDentalPreventive":
        if not isinstance(payload, RecordPediatricDentalPreventivePayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        if (
            await dao_pediatric_dental_preventive.get_by(
                db,
                where={"account_id": context.account.id, "id": entity_key},
                execution_options={"populate_existing": True},
            )
            is not Empty
        ):
            return Err(AccountRuleError("VERSION_CONFLICT", 1))
        if (
            await lock_clinical_patient(db, context.account.id, payload.patient_id)
            is Empty
        ):
            return Err(AccountObjectNotFound())
        if payload.encounter_id is not None and not await valid_encounter_for_record(
            db, context.account.id, payload.patient_id, payload.encounter_id
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        if payload.recorded_at > now:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        row = PediatricDentalPreventiveRecord(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            **payload.model_dump(exclude={"patient_id", "encounter_id"}),
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_pediatric_dental_preventive.add(db, row)
        event = "created"
    else:
        row = await dao_pediatric_dental_preventive.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )
        if row is Empty:
            return Err(AccountObjectNotFound())
        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if row.record_status != "valid":
            return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        now = await clinical_server_time(db)
        if action == "InvalidatePediatricDentalPreventive":
            if not isinstance(payload, InvalidatePediatricDentalPreventivePayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePediatricDentalPreventive":
            if not isinstance(payload, UpdatePediatricDentalPreventivePayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            if payload.recorded_at is not None and payload.recorded_at > now:
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            changes = payload.model_dump(exclude_unset=True)
            merged_applied = changes.get(
                "fluoride_varnish_applied", row.fluoride_varnish_applied
            )
            if (
                merged_applied is False
                and "fluoride_varnish_applied" in changes
                and "fluoride_varnish_product" not in changes
            ):
                changes["fluoride_varnish_product"] = None
            merged_product = changes.get(
                "fluoride_varnish_product", row.fluoride_varnish_product
            )
            if not merged_applied and merged_product is not None:
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if all(getattr(row, name) == value for name, value in changes.items()):
                return Err(AccountRuleError("NO_CHANGES", row.version))
            for name, value in changes.items():
                setattr(row, name, value)
            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = now
        row.version += 1
        await dao_pediatric_dental_preventive.flush(db)

    state = pediatric_preventive_response(row)
    await dao_pediatric_dental_preventive_histories.add(
        db,
        PediatricDentalPreventiveRecordHistory(
            account_id=row.account_id,
            id=row.id,
            **state.model_dump(
                exclude={"record_id", "version", "created_at", "updated_at"}
            ),
            version=row.version,
            created_by_user_id=row.created_by_user_id,
            updated_by_user_id=row.updated_by_user_id,
            date_added=row.date_added,
            date_updated=row.date_updated,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )

    return Ok(
        AccountEffect(
            state,
            state.version,
            [
                AccountChange(
                    "pediatric_dental_preventive_record",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_specialty_templates",
                )
            ],
            False,
        )
    )


async def read_pediatric_dental_preventive(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: PediatricDentalPreventiveQuery | PageQuery,
    record_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if record_id is None:
            if not isinstance(query, PediatricDentalPreventiveQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            rows, total = await dao_pediatric_dental_preventive.page(
                db, account_id, patient_id, query
            )
            response = clinical_page(rows, total, pediatric_preventive_response)
            action = "ReadPediatricDentalPreventiveRecords"
        else:
            row = await dao_pediatric_dental_preventive.get_by(
                db,
                where={"account_id": account_id, "id": record_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            response = pediatric_preventive_response(row)
            action = "ReadPediatricDentalPreventiveRecord"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "pediatric_dental_preventive_record",
            str(record_id or patient_id),
        )

    return Ok(response)


async def read_pediatric_dental_preventive_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    record_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope
        row = await dao_pediatric_dental_preventive.get_by(
            db,
            where={"account_id": account_id, "id": record_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        rows, total = await dao_pediatric_dental_preventive_histories.get_multi(
            db,
            where={"account_id": account_id, "id": record_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, _preventive_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPediatricDentalPreventiveHistory",
            "pediatric_dental_preventive_record",
            str(record_id),
        )

    return Ok(response)
