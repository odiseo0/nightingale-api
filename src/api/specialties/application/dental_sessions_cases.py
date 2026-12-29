from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    has_dentistry_module,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.appointments.application.appointments_cases import encounter_appointment
from src.api.authorization.domain.errors import AccessDenied
from src.api.care_plans.application.plan_cases import valid_care_plan_for_record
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
from src.api.specialties.domain.dental_sessions import (
    CreateDentalLabOrderPayload,
    DentalLabOrderHistoryResponse,
    DentalLabOrderQuery,
    DentalLabOrderResponse,
    DentalSessionNoteHistoryResponse,
    DentalSessionNoteQuery,
    DentalSessionNoteResponse,
    InvalidateDentalLabOrderPayload,
    InvalidateDentalSessionNotePayload,
    RecordDentalSessionNotePayload,
    UpdateDentalLabOrderPayload,
    UpdateDentalSessionNotePayload,
    is_valid_lab_order_transition,
    lab_order_dates_valid,
)
from src.api.specialties.repository.dental_sessions_dao import (
    dao_dental_lab_order_histories,
    dao_dental_lab_orders,
    dao_dental_session_note_histories,
    dao_dental_session_notes,
)
from src.api.specialties.repository.models import (
    DentalLabOrder,
    DentalLabOrderHistory,
    DentalSessionNote,
    DentalSessionNoteHistory,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import PageQuery
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

SESSION_ACTIONS = (
    "RecordDentalSessionNote",
    "UpdateDentalSessionNote",
    "InvalidateDentalSessionNote",
)
LAB_ORDER_ACTIONS = (
    "CreateDentalLabOrder",
    "UpdateDentalLabOrder",
    "InvalidateDentalLabOrder",
)


def session_note_response(row: DentalSessionNote) -> DentalSessionNoteResponse:
    return DentalSessionNoteResponse(
        session_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        care_plan_id=row.care_plan_id,
        session_at=row.session_at,
        branch=row.branch,
        teeth_fdi=row.teeth_fdi,
        surfaces=row.surfaces,
        anesthesia_technique=row.anesthesia_technique,
        anesthetic_drug=row.anesthetic_drug,
        vasoconstrictor=row.vasoconstrictor,
        anesthesia_carpules=row.anesthesia_carpules,
        isolation_kind=row.isolation_kind,
        adhesive_system=row.adhesive_system,
        resin_brand=row.resin_brand,
        resin_shade=row.resin_shade,
        canal_count=row.canal_count,
        working_length_mm=row.working_length_mm,
        reference_point=row.reference_point,
        master_apical_file=row.master_apical_file,
        irrigant=row.irrigant,
        obturation_or_medication=row.obturation_or_medication,
        extraction_complexity=row.extraction_complexity,
        suture_material=row.suture_material,
        suture_removal_due_date=row.suture_removal_due_date,
        implant_brand=row.implant_brand,
        implant_diameter_mm=row.implant_diameter_mm,
        implant_length_mm=row.implant_length_mm,
        insertion_torque_ncm=row.insertion_torque_ncm,
        shade_guide=row.shade_guide,
        cement_type=row.cement_type,
        post_op_bite_precaution=row.post_op_bite_precaution,
        post_op_extraction_care=row.post_op_extraction_care,
        post_op_white_diet=row.post_op_white_diet,
        post_op_notes=row.post_op_notes,
        captured_at_local=row.captured_at_local,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def _session_history_response(
    row: DentalSessionNoteHistory,
) -> DentalSessionNoteHistoryResponse:
    return DentalSessionNoteHistoryResponse(
        **session_note_response(row).model_dump(),
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
    )


def lab_order_response(row: DentalLabOrder) -> DentalLabOrderResponse:
    return DentalLabOrderResponse(
        order_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        care_plan_id=row.care_plan_id,
        appointment_id=row.appointment_id,
        laboratory_name=row.laboratory_name,
        work_type=row.work_type,
        teeth_fdi=row.teeth_fdi,
        material=row.material,
        shade_spec=row.shade_spec,
        bite_registration_note=row.bite_registration_note,
        clinical_stage=row.clinical_stage,
        order_status=row.order_status,
        sent_date=row.sent_date,
        promised_date=row.promised_date,
        received_date=row.received_date,
        notes=row.notes,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def _lab_order_history_response(
    row: DentalLabOrderHistory,
) -> DentalLabOrderHistoryResponse:
    return DentalLabOrderHistoryResponse(
        **lab_order_response(row).model_dump(),
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
    )


async def apply_dental_session_operation(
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
    if not has_dentistry_module(context):
        return Err(AccessDenied())

    if action == "RecordDentalSessionNote":
        if not isinstance(payload, RecordDentalSessionNotePayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        if (
            await dao_dental_session_notes.get_by(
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
        if payload.care_plan_id is not None and not await valid_care_plan_for_record(
            db, context.account.id, payload.patient_id, payload.care_plan_id
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        if payload.session_at > now:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        row = DentalSessionNote(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            care_plan_id=payload.care_plan_id,
            **payload.model_dump(
                exclude={"patient_id", "encounter_id", "care_plan_id"}
            ),
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_dental_session_notes.add(db, row)
        event = "created"
    else:
        row = await dao_dental_session_notes.get_by(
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
        if action == "InvalidateDentalSessionNote":
            if not isinstance(payload, InvalidateDentalSessionNotePayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdateDentalSessionNote":
            if not isinstance(payload, UpdateDentalSessionNotePayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            if payload.session_at is not None and payload.session_at > now:
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            changes = payload.model_dump(exclude_unset=True)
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
        await dao_dental_session_notes.flush(db)

    state = session_note_response(row)
    await dao_dental_session_note_histories.add(
        db,
        DentalSessionNoteHistory(
            account_id=row.account_id,
            id=row.id,
            **state.model_dump(
                exclude={"session_id", "version", "created_at", "updated_at"}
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
                    "dental_session_note",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_specialty_templates",
                )
            ],
            False,
        )
    )


async def apply_dental_lab_order_operation(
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
    if not has_dentistry_module(context):
        return Err(AccessDenied())

    if action == "CreateDentalLabOrder":
        if not isinstance(payload, CreateDentalLabOrderPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))
        if (
            await dao_dental_lab_orders.get_by(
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
        if payload.care_plan_id is not None and not await valid_care_plan_for_record(
            db, context.account.id, payload.patient_id, payload.care_plan_id
        ):
            return Err(AccountObjectNotFound())
        if payload.appointment_id is not None and not await encounter_appointment(
            db, context.account.id, payload.patient_id, payload.appointment_id
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        row = DentalLabOrder(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            care_plan_id=payload.care_plan_id,
            appointment_id=payload.appointment_id,
            **payload.model_dump(
                exclude={"patient_id", "encounter_id", "care_plan_id", "appointment_id"}
            ),
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_dental_lab_orders.add(db, row)
        event = "created"
    else:
        row = await dao_dental_lab_orders.get_by(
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
        if action == "InvalidateDentalLabOrder":
            if not isinstance(payload, InvalidateDentalLabOrderPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdateDentalLabOrder":
            if not isinstance(payload, UpdateDentalLabOrderPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            next_status = changes.get("order_status", row.order_status)
            if not is_valid_lab_order_transition(row.order_status, next_status):
                return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))
            next_sent = changes.get("sent_date", row.sent_date)
            next_promised = changes.get("promised_date", row.promised_date)
            next_received = changes.get("received_date", row.received_date)
            if not lab_order_dates_valid(next_sent, next_promised, next_received):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            if (
                "appointment_id" in changes
                and changes["appointment_id"] is not None
                and not await encounter_appointment(
                    db, context.account.id, row.patient_id, changes["appointment_id"]
                )
            ):
                return Err(AccountObjectNotFound())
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
        await dao_dental_lab_orders.flush(db)

    state = lab_order_response(row)
    await dao_dental_lab_order_histories.add(
        db,
        DentalLabOrderHistory(
            account_id=row.account_id,
            id=row.id,
            **state.model_dump(
                exclude={"order_id", "version", "created_at", "updated_at"}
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
                    "dental_lab_order",
                    str(row.id),
                    state,
                    state.version,
                    "clinical_specialty_templates",
                )
            ],
            False,
        )
    )


async def read_dental_session_notes(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: DentalSessionNoteQuery | PageQuery,
    session_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if session_id is None:
            if not isinstance(query, DentalSessionNoteQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            rows, total = await dao_dental_session_notes.page(
                db, account_id, patient_id, query
            )
            response = clinical_page(rows, total, session_note_response)
            action = "ReadDentalSessionNotes"
        else:
            row = await dao_dental_session_notes.get_by(
                db,
                where={"account_id": account_id, "id": session_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            response = session_note_response(row)
            action = "ReadDentalSessionNote"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "dental_session_note",
            str(session_id or patient_id),
        )

    return Ok(response)


async def read_dental_session_note_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    session_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope
        row = await dao_dental_session_notes.get_by(
            db,
            where={"account_id": account_id, "id": session_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        rows, total = await dao_dental_session_note_histories.get_multi(
            db,
            where={"account_id": account_id, "id": session_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, _session_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadDentalSessionNoteHistory",
            "dental_session_note",
            str(session_id),
        )

    return Ok(response)


async def read_dental_lab_orders(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: DentalLabOrderQuery | PageQuery,
    order_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if order_id is None:
            if not isinstance(query, DentalLabOrderQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            rows, total = await dao_dental_lab_orders.page(
                db, account_id, patient_id, query
            )
            response = clinical_page(rows, total, lab_order_response)
            action = "ReadDentalLabOrders"
        else:
            row = await dao_dental_lab_orders.get_by(
                db,
                where={"account_id": account_id, "id": order_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            response = lab_order_response(row)
            action = "ReadDentalLabOrder"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "dental_lab_order",
            str(order_id or patient_id),
        )

    return Ok(response)


async def read_dental_lab_order_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    order_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(
            db, credential, account_id, "specialty_templates"
        )
        if isinstance(scope, Err):
            return scope
        row = await dao_dental_lab_orders.get_by(
            db,
            where={"account_id": account_id, "id": order_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        rows, total = await dao_dental_lab_order_histories.get_multi(
            db,
            where={"account_id": account_id, "id": order_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, _lab_order_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadDentalLabOrderHistory",
            "dental_lab_order",
            str(order_id),
        )

    return Ok(response)
