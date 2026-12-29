from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    is_general_medicine_mode,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.access_cases import (
    clinical_page,
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.timeline_cases import (
    project_general_physical_exam,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.clinical_records.domain.general_exam import (
    CaptureGeneralPhysicalExamPayload,
    GeneralPhysicalExamHistoryResponse,
    GeneralPhysicalExamQuery,
    GeneralPhysicalExamResponse,
    InvalidateGeneralPhysicalExamPayload,
    UpdateGeneralPhysicalExamPayload,
    first_invalid_general_not_examined_system,
)
from src.api.clinical_records.repository.dao import (
    dao_general_physical_exam_histories,
    dao_general_physical_exams,
)
from src.api.clinical_records.repository.models import (
    GeneralPhysicalExam,
    GeneralPhysicalExamHistory,
)
from src.api.encounters.application.encounters_cases import (
    is_encounter_closed,
    valid_encounter_for_record,
)
from src.api.patients.application.patients_cases import (
    clinical_patient,
    clinical_server_time,
    lock_clinical_patient,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PageQuery
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def general_physical_exam_response(
    row: GeneralPhysicalExam,
) -> GeneralPhysicalExamResponse:
    return GeneralPhysicalExamResponse(
        exam_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        examined_at=row.examined_at,
        captured_at_local=row.captured_at_local,
        general_appearance_status=row.general_appearance_status,
        general_appearance_note=row.general_appearance_note,
        head_ent_status=row.head_ent_status,
        head_ent_note=row.head_ent_note,
        neck_thyroid_status=row.neck_thyroid_status,
        neck_thyroid_note=row.neck_thyroid_note,
        cardiopulmonary_status=row.cardiopulmonary_status,
        cardiopulmonary_note=row.cardiopulmonary_note,
        abdomen_status=row.abdomen_status,
        abdomen_note=row.abdomen_note,
        genitourinary_status=row.genitourinary_status,
        genitourinary_note=row.genitourinary_note,
        musculoskeletal_extremities_status=row.musculoskeletal_extremities_status,
        musculoskeletal_extremities_note=row.musculoskeletal_extremities_note,
        neurological_skin_status=row.neurological_skin_status,
        neurological_skin_note=row.neurological_skin_note,
        summary_notes=row.summary_notes,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def general_physical_exam_history_response(
    row: GeneralPhysicalExamHistory,
) -> GeneralPhysicalExamHistoryResponse:
    return GeneralPhysicalExamHistoryResponse(
        exam_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        examined_at=row.examined_at,
        captured_at_local=row.captured_at_local,
        general_appearance_status=row.general_appearance_status,
        general_appearance_note=row.general_appearance_note,
        head_ent_status=row.head_ent_status,
        head_ent_note=row.head_ent_note,
        neck_thyroid_status=row.neck_thyroid_status,
        neck_thyroid_note=row.neck_thyroid_note,
        cardiopulmonary_status=row.cardiopulmonary_status,
        cardiopulmonary_note=row.cardiopulmonary_note,
        abdomen_status=row.abdomen_status,
        abdomen_note=row.abdomen_note,
        genitourinary_status=row.genitourinary_status,
        genitourinary_note=row.genitourinary_note,
        musculoskeletal_extremities_status=row.musculoskeletal_extremities_status,
        musculoskeletal_extremities_note=row.musculoskeletal_extremities_note,
        neurological_skin_status=row.neurological_skin_status,
        neurological_skin_note=row.neurological_skin_note,
        summary_notes=row.summary_notes,
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def record_general_exam_history(
    db: AsyncSession,
    context: AccountContext,
    row: GeneralPhysicalExam,
    action: str,
    operation_id: UUID,
) -> None:
    await dao_general_physical_exam_histories.add(
        db,
        GeneralPhysicalExamHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            examined_at=row.examined_at,
            captured_at_local=row.captured_at_local,
            general_appearance_status=row.general_appearance_status,
            general_appearance_note=row.general_appearance_note,
            head_ent_status=row.head_ent_status,
            head_ent_note=row.head_ent_note,
            neck_thyroid_status=row.neck_thyroid_status,
            neck_thyroid_note=row.neck_thyroid_note,
            cardiopulmonary_status=row.cardiopulmonary_status,
            cardiopulmonary_note=row.cardiopulmonary_note,
            abdomen_status=row.abdomen_status,
            abdomen_note=row.abdomen_note,
            genitourinary_status=row.genitourinary_status,
            genitourinary_note=row.genitourinary_note,
            musculoskeletal_extremities_status=row.musculoskeletal_extremities_status,
            musculoskeletal_extremities_note=row.musculoskeletal_extremities_note,
            neurological_skin_status=row.neurological_skin_status,
            neurological_skin_note=row.neurological_skin_note,
            summary_notes=row.summary_notes,
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=action,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )


async def apply_general_physical_exam_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
    *,
    occurred_at_local: datetime | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())
    if action != "InvalidateGeneralPhysicalExam" and not is_general_medicine_mode(
        context
    ):
        return Err(AccountRuleError("SPECIALTY_MODULE_DISABLED"))

    if action == "CaptureGeneralPhysicalExam":
        if not isinstance(payload, CaptureGeneralPhysicalExamPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        existing = await dao_general_physical_exams.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing is not Empty:
            return Err(AccountRuleError("VERSION_CONFLICT", existing.version))

        if (
            await lock_clinical_patient(db, context.account.id, payload.patient_id)
            is Empty
        ):
            return Err(AccountObjectNotFound())

        if payload.encounter_id is not None:
            if not await valid_encounter_for_record(
                db, context.account.id, payload.patient_id, payload.encounter_id
            ):
                return Err(AccountObjectNotFound())
            if await is_encounter_closed(db, context.account.id, payload.encounter_id):
                return Err(AccountRuleError("ENCOUNTER_CLOSED"))
            if (
                await dao_general_physical_exams.active_for_encounter(
                    db, context.account.id, payload.encounter_id
                )
                is not Empty
            ):
                return Err(AccountRuleError("DUPLICATE_ENCOUNTER_EXAM"))

        now = await clinical_server_time(db)
        if payload.examined_at > now:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        row = GeneralPhysicalExam(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            examined_at=payload.examined_at,
            captured_at_local=payload.captured_at_local or occurred_at_local,
            general_appearance_status=payload.general_appearance_status,
            general_appearance_note=payload.general_appearance_note,
            head_ent_status=payload.head_ent_status,
            head_ent_note=payload.head_ent_note,
            neck_thyroid_status=payload.neck_thyroid_status,
            neck_thyroid_note=payload.neck_thyroid_note,
            cardiopulmonary_status=payload.cardiopulmonary_status,
            cardiopulmonary_note=payload.cardiopulmonary_note,
            abdomen_status=payload.abdomen_status,
            abdomen_note=payload.abdomen_note,
            genitourinary_status=payload.genitourinary_status,
            genitourinary_note=payload.genitourinary_note,
            musculoskeletal_extremities_status=payload.musculoskeletal_extremities_status,
            musculoskeletal_extremities_note=payload.musculoskeletal_extremities_note,
            neurological_skin_status=payload.neurological_skin_status,
            neurological_skin_note=payload.neurological_skin_note,
            summary_notes=payload.summary_notes,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_general_physical_exams.add(db, row)
        event = "created"
    else:
        row = await dao_general_physical_exams.get_by(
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
        if row.encounter_id is not None and await is_encounter_closed(
            db, context.account.id, row.encounter_id
        ):
            return Err(AccountRuleError("ENCOUNTER_CLOSED", row.version))

        if (
            action == "UpdateGeneralPhysicalExam"
            and row.encounter_id is not None
            and not await valid_encounter_for_record(
                db,
                context.account.id,
                row.patient_id,
                row.encounter_id,
                include_confidential=True,
            )
        ):
            return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        now = await clinical_server_time(db)
        if action == "InvalidateGeneralPhysicalExam":
            if not isinstance(payload, InvalidateGeneralPhysicalExamPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdateGeneralPhysicalExam":
            if not isinstance(payload, UpdateGeneralPhysicalExamPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            changes = payload.model_dump(exclude_unset=True)
            if changes.get("examined_at") is not None and changes["examined_at"] > now:
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            bad = first_invalid_general_not_examined_system(
                lambda system: changes.get(
                    f"{system}_status", getattr(row, f"{system}_status")
                ),
                lambda system: changes.get(
                    f"{system}_note", getattr(row, f"{system}_note")
                ),
            )
            if bad is not None:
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
        await dao_general_physical_exams.flush(db)

    await record_general_exam_history(db, context, row, event, operation_id)
    state = general_physical_exam_response(row)
    await project_general_physical_exam(db, context.account.id, state)
    change = AccountChange(
        "general_physical_exam",
        str(row.id),
        state,
        state.version,
        "clinical_encounters",
    )
    return Ok(AccountEffect(state, state.version, [change], False))


async def read_general_physical_exams(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: GeneralPhysicalExamQuery | PageQuery,
    exam_id: UUID | None = None,
):
    # D31: historical General Medicine exams remain readable even if specialty modules are later enabled.
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if exam_id is None:
            if not isinstance(query, GeneralPhysicalExamQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            rows, total = await dao_general_physical_exams.page(
                db, account_id, patient_id, query
            )
            response = clinical_page(rows, total, general_physical_exam_response)
            action = "ReadGeneralPhysicalExams"
        else:
            row = await dao_general_physical_exams.get_by(
                db,
                where={"account_id": account_id, "id": exam_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            response = general_physical_exam_response(row)
            action = "ReadGeneralPhysicalExam"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "general_physical_exam",
            str(exam_id or patient_id),
        )
    return Ok(response)


async def read_general_physical_exam_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    exam_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope
        row = await dao_general_physical_exams.get_by(
            db,
            where={"account_id": account_id, "id": exam_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        rows, total = await dao_general_physical_exam_histories.get_multi(
            db,
            where={"account_id": account_id, "id": exam_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, general_physical_exam_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadGeneralPhysicalExamHistory",
            "general_physical_exam",
            str(exam_id),
        )
    return Ok(response)
