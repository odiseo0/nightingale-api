from datetime import datetime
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
from src.api.clinical_records.application.timeline_cases import (
    project_encounter_addendum,
)
from src.api.encounters.domain.addenda import (
    AddPatientEncounterAddendumPayload,
    ClinicalEncounterAddendumResponse,
    EncounterAddendumQuery,
)
from src.api.encounters.repository.dao import dao_encounter_addenda, dao_encounters
from src.api.encounters.repository.models import ClinicalEncounterAddendum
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


def addendum_response(
    row: ClinicalEncounterAddendum,
) -> ClinicalEncounterAddendumResponse:
    return ClinicalEncounterAddendumResponse(
        addendum_id=row.id,
        patient_id=row.patient_id,
        encounter_id=row.encounter_id,
        body=row.body,
        author_user_id=row.author_user_id,
        captured_at_local=row.captured_at_local,
        is_adolescent_confidential=bool(
            getattr(row, "is_adolescent_confidential", False)
        ),
        created_at=row.date_added,
        version=row.version,
    )


async def apply_encounter_addendum_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
    occurred_at_local: datetime | None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())

    if action != "AddPatientEncounterAddendum":
        return Err(AccountRuleError("UNSUPPORTED_OPERATION"))

    if not isinstance(payload, AddPatientEncounterAddendumPayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    if expected_version != 0:
        return Err(AccountRuleError("VERSION_CONFLICT"))

    existing = await dao_encounter_addenda.get_by(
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

    if await lock_clinical_patient(db, context.account.id, payload.patient_id) is Empty:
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

    # D62: addenda are allowed ONLY on valid closed encounters (rejected on open or entered-in-error).
    if encounter.record_status != "valid":
        return Err(AccountRuleError("INVALID_STATE_TRANSITION"))
    if getattr(encounter, "clinical_lock_status", "open") != "closed":
        return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

    now = await clinical_server_time(db)
    row = ClinicalEncounterAddendum(
        id=entity_key,
        account_id=context.account.id,
        patient_id=payload.patient_id,
        encounter_id=payload.encounter_id,
        body=payload.body,
        captured_at_local=payload.captured_at_local or occurred_at_local,
        is_adolescent_confidential=is_confidential,
        author_user_id=context.actor.user_id,
        operation_id=operation_id,
        date_added=now,
        version=1,
    )
    await dao_encounter_addenda.add(db, row)
    state = addendum_response(row)
    await project_encounter_addendum(db, context.account.id, state)
    change = AccountChange(
        "clinical_encounter_addendum",
        str(row.id),
        state,
        state.version,
        "owner" if state.is_adolescent_confidential else "clinical_encounters",
    )
    return Ok(AccountEffect(state, state.version, [change], False))


async def is_encounter_addendum_confidential(
    db: AsyncSession, account_id: UUID, addendum_id: UUID
) -> bool:
    row = await dao_encounter_addenda.get_by(
        db,
        where={"account_id": account_id, "id": addendum_id},
        execution_options={"populate_existing": True},
    )
    return row is not Empty and bool(getattr(row, "is_adolescent_confidential", False))


async def read_encounter_addenda(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: EncounterAddendumQuery | PageQuery,
    addendum_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")
        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if addendum_id is None:
            if not isinstance(query, EncounterAddendumQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            rows, total = await dao_encounter_addenda.page(
                db,
                account_id,
                patient_id,
                query,
                include_confidential=scope.value.owner,
            )
            response = clinical_page(rows, total, addendum_response)
            action = "ReadPatientEncounterAddenda"
        else:
            row = await dao_encounter_addenda.get_by(
                db,
                where={"account_id": account_id, "id": addendum_id},
                execution_options={"populate_existing": True},
            )
            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())
            if (
                getattr(row, "is_adolescent_confidential", False)
                and not scope.value.owner
            ):
                return Err(AccessDenied())
            encounter = await dao_encounters.get_by(
                db,
                where={"account_id": account_id, "id": row.encounter_id},
                execution_options={"populate_existing": True},
            )
            if encounter is Empty or encounter.record_status != "valid":
                return Err(AccountObjectNotFound())

            response = addendum_response(row)
            action = "ReadPatientEncounterAddendum"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "clinical_encounter_addendum",
            str(addendum_id or patient_id),
        )

    return Ok(response)
