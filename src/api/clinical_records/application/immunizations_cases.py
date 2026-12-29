from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.access_cases import (
    clinical_page,
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.timeline_cases import project_immunization
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.clinical_records.domain.immunization_rules import (
    ImmunizationRecordInput,
    ImmunizationScheduleEvaluationResponse,
    ScheduleProfile,
    evaluate_immunization_schedule,
)
from src.api.clinical_records.domain.immunizations import (
    ImmunizationQuery,
    InvalidatePatientImmunizationPayload,
    PatientImmunizationHistoryResponse,
    PatientImmunizationResponse,
    RecordPatientImmunizationPayload,
    UpdatePatientImmunizationPayload,
)
from src.api.clinical_records.repository.dao import (
    dao_immunization_histories,
    dao_immunizations,
)
from src.api.clinical_records.repository.models import (
    PatientImmunization,
    PatientImmunizationHistory,
)
from src.api.encounters.application.encounters_cases import (
    encounter_for_record,
    encounters_for_records,
    valid_encounter_for_record,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
    clinical_today,
    lock_clinical_patient,
)
from src.core import Err, Ok, Result
from src.core.db import is_bound_session, transaction
from src.core.schema import BaseModel, PageQuery
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def immunization_response(row: PatientImmunization) -> PatientImmunizationResponse:
    return PatientImmunizationResponse(
        immunization_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        vaccine_name=row.vaccine_name,
        occurrence_date=row.occurrence_date,
        record_kind=row.record_kind,
        source_type=row.source_type,
        captured_at_local=row.captured_at_local,
        product_name=row.product_name,
        dose_description=row.dose_description,
        lot_number=row.lot_number,
        route=row.route,
        body_site=row.body_site,
        location_text=row.location_text,
        administrator_name=row.administrator_name,
        cvx_code=getattr(row, "cvx_code", None),
        manufacturer=getattr(row, "manufacturer", None),
        expiration_date=getattr(row, "expiration_date", None),
        funding_source=getattr(row, "funding_source", "unknown"),
        adverse_event_note=getattr(row, "adverse_event_note", None),
        contraindication_note=getattr(row, "contraindication_note", None),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def history_response(
    row: PatientImmunizationHistory,
) -> PatientImmunizationHistoryResponse:
    return PatientImmunizationHistoryResponse(
        immunization_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        vaccine_name=row.vaccine_name,
        occurrence_date=row.occurrence_date,
        record_kind=row.record_kind,
        source_type=row.source_type,
        captured_at_local=row.captured_at_local,
        product_name=row.product_name,
        dose_description=row.dose_description,
        lot_number=row.lot_number,
        route=row.route,
        body_site=row.body_site,
        location_text=row.location_text,
        administrator_name=row.administrator_name,
        cvx_code=getattr(row, "cvx_code", None),
        manufacturer=getattr(row, "manufacturer", None),
        expiration_date=getattr(row, "expiration_date", None),
        funding_source=getattr(row, "funding_source", "unknown"),
        adverse_event_note=getattr(row, "adverse_event_note", None),
        contraindication_note=getattr(row, "contraindication_note", None),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def apply_immunization_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.immunizations != "read_write":
        return Err(AccessDenied())

    if action == "RecordPatientImmunization":
        if not isinstance(payload, RecordPatientImmunizationPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        if (
            await dao_immunizations.get_by(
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
        row = PatientImmunization(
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
        await dao_immunizations.add(db, row)
        event = "created"
    else:
        row = await dao_immunizations.get_by(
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

        if action == "InvalidatePatientImmunization":
            if not isinstance(payload, InvalidatePatientImmunizationPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePatientImmunization":
            if not isinstance(payload, UpdatePatientImmunizationPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            changes = payload.model_dump(exclude_unset=True)

            if changes.get(
                "record_kind", row.record_kind
            ) == "administered_here" and not await valid_encounter_for_record(
                db, context.account.id, row.patient_id, row.encounter_id
            ):
                return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

            if all(getattr(row, name) == value for name, value in changes.items()):
                return Err(AccountRuleError("NO_CHANGES", row.version))

            for name, value in changes.items():
                setattr(row, name, value)

            event = "updated"
        else:
            return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

        row.updated_by_user_id = context.actor.user_id
        row.date_updated = await clinical_server_time(db)
        row.version += 1
        await dao_immunizations.flush(db)

    await dao_immunization_histories.add(
        db,
        PatientImmunizationHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            vaccine_name=row.vaccine_name,
            occurrence_date=row.occurrence_date,
            record_kind=row.record_kind,
            source_type=row.source_type,
            captured_at_local=row.captured_at_local,
            product_name=row.product_name,
            dose_description=row.dose_description,
            lot_number=row.lot_number,
            route=row.route,
            body_site=row.body_site,
            location_text=row.location_text,
            administrator_name=row.administrator_name,
            cvx_code=getattr(row, "cvx_code", None),
            manufacturer=getattr(row, "manufacturer", None),
            expiration_date=getattr(row, "expiration_date", None),
            funding_source=getattr(row, "funding_source", "unknown"),
            adverse_event_note=getattr(row, "adverse_event_note", None),
            contraindication_note=getattr(row, "contraindication_note", None),
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=event,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )
    state = immunization_response(row)
    await project_immunization(db, context.account.id, state)

    return Ok(
        AccountEffect(
            state,
            state.version,
            [
                AccountChange(
                    "patient_immunization",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_immunizations",
                )
            ],
            False,
        )
    )


async def read_immunizations(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: ImmunizationQuery | PageQuery,
    immunization_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "immunizations")

        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if immunization_id is None:
            if not isinstance(query, ImmunizationQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            rows, total = await dao_immunizations.page(
                db, account_id, patient_id, query
            )
            response = clinical_page(rows, total, immunization_response)
            action = "ReadPatientImmunizations"
        else:
            row = await dao_immunizations.get_by(
                db,
                where={"account_id": account_id, "id": immunization_id},
                execution_options={"populate_existing": True},
            )

            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())

            response = immunization_response(row)
            action = "ReadPatientImmunization"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "patient_immunization",
            str(immunization_id or patient_id),
        )

    return Ok(response)


async def read_immunization_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    immunization_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "immunizations")

        if isinstance(scope, Err):
            return scope

        row = await dao_immunizations.get_by(
            db,
            where={"account_id": account_id, "id": immunization_id},
            execution_options={"populate_existing": True},
        )

        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        rows, total = await dao_immunization_histories.get_multi(
            db,
            where={"account_id": account_id, "id": immunization_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientImmunizationHistory",
            "patient_immunization",
            str(immunization_id),
        )

    return Ok(response)


def default_schedule_profile_for_account(account: object | None) -> ScheduleProfile:
    country = str(getattr(account, "location_country", None) or "").strip().upper()
    return "ve_pai_svpp" if country == "VE" else "cdc_cdsi"


async def read_immunization_schedule_evaluation(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    schedule_profile: ScheduleProfile | None = None,
) -> Result[
    ImmunizationScheduleEvaluationResponse,
    AccessDenied | AccountObjectNotFound | object,
]:
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "immunizations")
        if isinstance(scope, Err):
            return scope

        patient = await clinical_patient(db, account_id, patient_id)
        if patient is Empty:
            return Err(AccountObjectNotFound())

        rows, _ = await dao_immunizations.page(
            db, account_id, patient_id, ImmunizationQuery(page=1, shows=500)
        )
        # Batch encounter checks (no N+1) and exclude confidential-linked doses for non-owners.
        allowed_enc_ids: set[UUID] = set()
        if not scope.value.owner:
            unique_eids = {r.encounter_id for r in rows if r.encounter_id is not None}
            allowed_enc_ids = await _allowed_encounter_ids(
                db, account_id, patient_id, unique_eids
            )
        records = [
            ImmunizationRecordInput(
                immunization_id=str(row.id),
                vaccine_name=row.vaccine_name,
                cvx_code=getattr(row, "cvx_code", None),
                occurrence_date=row.occurrence_date,
                record_status=row.record_status,
                adverse_event_note=getattr(row, "adverse_event_note", None),
                contraindication_note=getattr(row, "contraindication_note", None),
            )
            for row in rows
            if scope.value.owner
            or row.encounter_id is None
            or row.encounter_id in allowed_enc_ids
        ]
        account = getattr(scope.value, "account", None)
        tz_name = getattr(account, "time_zone", None) or "America/Caracas"
        resolved_profile = schedule_profile or default_schedule_profile_for_account(
            account
        )
        evaluated_on = await clinical_today(db, tz_name)
        response = evaluate_immunization_schedule(
            patient_id=str(patient_id),
            birth_date=getattr(patient, "birth_date", None),
            evaluated_on=evaluated_on,
            records=records,
            schedule_profile=resolved_profile,
        )
        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientImmunizationScheduleEvaluation",
            "patient_immunization",
            str(patient_id),
        )

    return Ok(response)


_DEFAULT_ENCOUNTER_FOR_RECORD = encounter_for_record


async def _allowed_encounter_ids(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    encounter_ids: set[UUID],
) -> set[UUID]:
    if not encounter_ids:
        return set()
    if (
        encounter_for_record is _DEFAULT_ENCOUNTER_FOR_RECORD
        and is_bound_session(db)
    ):
        return await encounters_for_records(
            db, account_id, patient_id, encounter_ids, include_confidential=False
        )
    allowed: set[UUID] = set()
    for eid in encounter_ids:
        if await encounter_for_record(
            db, account_id, patient_id, eid, include_confidential=False
        ):
            allowed.add(eid)
    return allowed


async def valid_immunizations_for_patient(
    db: AsyncSession, account_id: UUID, patient_id: UUID
) -> list[ImmunizationRecordInput]:
    rows, _ = await dao_immunizations.page(
        db, account_id, patient_id, ImmunizationQuery(page=1, shows=500)
    )
    return [
        ImmunizationRecordInput(
            immunization_id=str(row.id),
            vaccine_name=row.vaccine_name,
            cvx_code=getattr(row, "cvx_code", None),
            occurrence_date=row.occurrence_date,
            record_status=row.record_status,
            adverse_event_note=getattr(row, "adverse_event_note", None),
            contraindication_note=getattr(row, "contraindication_note", None),
        )
        for row in rows
    ]


async def valid_immunization_details_for_certificate(
    db: AsyncSession, account_id: UUID, patient_id: UUID
) -> list[PatientImmunizationResponse]:
    """Return only valid immunization records for freezing into a VAC certificate (D50)."""
    rows, _ = await dao_immunizations.page(
        db,
        account_id,
        patient_id,
        ImmunizationQuery(page=1, shows=500, record_status="valid"),
    )
    # AUD-05 / D58: batch encounter check (no N+1) and preserve valid doses on invalidated
    # encounters while excluding doses linked to confidential adolescent encounters from VAC.
    unique_eids = {
        r.encounter_id
        for r in rows
        if r.record_status == "valid" and r.encounter_id is not None
    }
    allowed_enc_ids = await _allowed_encounter_ids(
        db, account_id, patient_id, unique_eids
    )
    results: list[PatientImmunizationResponse] = []
    for row in rows:
        if row.record_status != "valid":
            continue
        if row.encounter_id is not None and row.encounter_id not in allowed_enc_ids:
            continue
        results.append(immunization_response(row))
    return results
