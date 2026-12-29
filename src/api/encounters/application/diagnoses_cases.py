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
from src.api.clinical_records.application.conditions_cases import (
    condition_belongs_to_patient,
)
from src.api.clinical_records.application.timeline_cases import (
    project_encounter_diagnosis,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.clinical_records.domain.icd10 import normalize_icd10_update_changes
from src.api.encounters.domain.diagnoses import (
    AddEncounterDiagnosisPayload,
    EncounterDiagnosisHistoryResponse,
    EncounterDiagnosisQuery,
    EncounterDiagnosisResponse,
    InvalidateEncounterDiagnosisPayload,
    UpdateEncounterDiagnosisPayload,
)
from src.api.encounters.repository.dao import (
    dao_encounter_diagnoses,
    dao_encounter_diagnosis_histories,
    dao_encounters,
)
from src.api.encounters.repository.models import (
    EncounterDiagnosis,
    EncounterDiagnosisHistory,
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


def diagnosis_response(row: EncounterDiagnosis) -> EncounterDiagnosisResponse:
    return EncounterDiagnosisResponse(
        diagnosis_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        condition_id=row.condition_id,
        icd10_code=row.icd10_code,
        icd10_display=row.icd10_display,
        label=row.label,
        diagnosis_role=row.diagnosis_role,
        is_adolescent_confidential=bool(
            getattr(row, "is_adolescent_confidential", False)
        ),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def diagnosis_history_response(
    row: EncounterDiagnosisHistory,
) -> EncounterDiagnosisHistoryResponse:
    return EncounterDiagnosisHistoryResponse(
        diagnosis_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        condition_id=row.condition_id,
        icd10_code=row.icd10_code,
        icd10_display=row.icd10_display,
        label=row.label,
        diagnosis_role=row.diagnosis_role,
        is_adolescent_confidential=bool(
            getattr(row, "is_adolescent_confidential", False)
        ),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def record_diagnosis_history(
    db: AsyncSession,
    context: AccountContext,
    row: EncounterDiagnosis,
    action: str,
    operation_id: UUID,
) -> None:
    await dao_encounter_diagnosis_histories.add(
        db,
        EncounterDiagnosisHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            encounter_id=row.encounter_id,
            condition_id=row.condition_id,
            icd10_code=row.icd10_code,
            icd10_display=row.icd10_display,
            label=row.label,
            diagnosis_role=row.diagnosis_role,
            is_adolescent_confidential=bool(
                getattr(row, "is_adolescent_confidential", False)
            ),
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            version=row.version,
            action=action,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )


async def apply_encounter_diagnosis_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())

    if action == "AddEncounterDiagnosis":
        if not isinstance(payload, AddEncounterDiagnosisPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        existing = await dao_encounter_diagnoses.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing is not Empty:
            if (
                bool(getattr(existing, "is_adolescent_confidential", False))
                and not context.owner
            ):
                return Err(AccessDenied())
            return Err(
                AccountRuleError("VERSION_CONFLICT", getattr(existing, "version", 1))
            )

        if (
            await lock_clinical_patient(db, context.account.id, payload.patient_id)
            is Empty
        ):
            return Err(AccountObjectNotFound())

        encounter = await dao_encounters.get_by(
            db,
            where={"account_id": context.account.id, "id": payload.encounter_id},
            for_update="read",
            execution_options={"populate_existing": True},
        )
        if encounter is Empty or encounter.patient_id != payload.patient_id:
            return Err(AccountObjectNotFound())

        is_confidential = bool(getattr(encounter, "is_adolescent_confidential", False))
        if is_confidential and not context.owner:
            return Err(AccessDenied())
        if encounter.record_status != "valid":
            return Err(AccountRuleError("INVALID_STATE_TRANSITION"))
        if getattr(encounter, "clinical_lock_status", "open") == "closed":
            return Err(AccountRuleError("ENCOUNTER_CLOSED"))

        if payload.condition_id is not None and not await condition_belongs_to_patient(
            db, context.account.id, payload.patient_id, payload.condition_id
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        row = EncounterDiagnosis(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            condition_id=payload.condition_id,
            icd10_code=payload.icd10_code,
            icd10_display=payload.icd10_display,
            label=payload.label,
            diagnosis_role=payload.diagnosis_role,
            is_adolescent_confidential=is_confidential,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_encounter_diagnoses.add(db, row)
        occurred_at = encounter.occurred_at
        event = "created"
    else:
        row = await dao_encounter_diagnoses.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )
        if row is Empty:
            return Err(AccountObjectNotFound())

        if (
            bool(getattr(row, "is_adolescent_confidential", False))
            and not context.owner
        ):
            return Err(AccessDenied())

        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))
        if row.record_status != "valid":
            return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        encounter = await dao_encounters.get_by(
            db,
            where={"account_id": context.account.id, "id": row.encounter_id},
            for_update="read",
            execution_options={"populate_existing": True},
        )
        if encounter is not Empty:
            if (
                getattr(encounter, "record_status", "valid") == "valid"
                and getattr(encounter, "clinical_lock_status", "open") == "closed"
            ):
                return Err(AccountRuleError("ENCOUNTER_CLOSED", row.version))
            if (
                action == "UpdateEncounterDiagnosis"
                and getattr(encounter, "record_status", "valid") != "valid"
            ):
                return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        now = await clinical_server_time(db)

        if action == "InvalidateEncounterDiagnosis":
            if not isinstance(payload, InvalidateEncounterDiagnosisPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))
            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdateEncounterDiagnosis":
            if not isinstance(payload, UpdateEncounterDiagnosisPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            normalized = normalize_icd10_update_changes(
                payload.model_dump(exclude_unset=True),
                row.icd10_code,
                row.icd10_display,
            )
            if normalized is None:
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))
            changes = normalized

            if (
                "condition_id" in changes
                and changes["condition_id"] is not None
                and not await condition_belongs_to_patient(
                    db, context.account.id, row.patient_id, changes["condition_id"]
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
        await dao_encounter_diagnoses.flush(db)

        occurred_at = row.date_updated if encounter is Empty else encounter.occurred_at

    await record_diagnosis_history(db, context, row, event, operation_id)
    state = diagnosis_response(row)
    await project_encounter_diagnosis(
        db, context.account.id, state, occurred_at=occurred_at
    )
    change = AccountChange(
        "encounter_diagnosis",
        str(row.id),
        state,
        state.version,
        "owner" if state.is_adolescent_confidential else "clinical_encounters",
    )
    return Ok(AccountEffect(state, state.version, [change], False))


async def is_encounter_diagnosis_confidential(
    db: AsyncSession, account_id: UUID, diagnosis_id: UUID
) -> bool:
    row = await dao_encounter_diagnoses.get_by(
        db,
        where={"account_id": account_id, "id": diagnosis_id},
        execution_options={"populate_existing": True},
    )
    return row is not Empty and bool(getattr(row, "is_adolescent_confidential", False))


async def read_encounter_diagnoses(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: EncounterDiagnosisQuery | PageQuery,
    diagnosis_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if diagnosis_id is None:
            if not isinstance(query, EncounterDiagnosisQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            rows, total = await dao_encounter_diagnoses.page(
                db,
                account_id,
                patient_id,
                query,
                include_confidential=scope.value.owner,
            )
            response = clinical_page(rows, total, diagnosis_response)
            action = "ReadPatientEncounterDiagnoses"
        else:
            row = await dao_encounter_diagnoses.get_by(
                db,
                where={"account_id": account_id, "id": diagnosis_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            if (
                getattr(row, "is_adolescent_confidential", False)
                and not scope.value.owner
            ):
                return Err(AccessDenied())

            response = diagnosis_response(row)
            action = "ReadPatientEncounterDiagnosis"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "encounter_diagnosis",
            str(diagnosis_id or patient_id),
        )

    return Ok(response)


async def read_encounter_diagnosis_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    diagnosis_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope

        row = await dao_encounter_diagnoses.get_by(
            db,
            where={"account_id": account_id, "id": diagnosis_id},
            execution_options={"populate_existing": True},
        )
        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())
        if getattr(row, "is_adolescent_confidential", False) and not scope.value.owner:
            return Err(AccessDenied())

        history_where: dict[str, object] = {
            "account_id": account_id,
            "id": diagnosis_id,
        }
        if not scope.value.owner:
            history_where["is_adolescent_confidential"] = False

        rows, total = await dao_encounter_diagnosis_histories.get_multi(
            db,
            where=history_where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, diagnosis_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientEncounterDiagnosisHistory",
            "encounter_diagnosis",
            str(diagnosis_id),
        )

    return Ok(response)
