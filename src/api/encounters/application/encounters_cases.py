from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.application.accounts_cases import encounter_participants
from src.api.accounts.application.management_cases import (
    account_professional,
    own_professional,
)
from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    has_adolescent_medicine_module,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.appointments.application.appointments_cases import encounter_appointment
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.access_cases import (
    clinical_page,
    clinical_read_scope,
    record_clinical_read,
)
from src.api.clinical_records.application.timeline_cases import (
    project_encounter,
    project_stage3_entry,
)
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.encounters.domain.encounters import (
    ClinicalLockStatus,
    ClosePatientEncounterPayload,
    CreatePatientEncounterPayload,
    EncounterQuery,
    InvalidatePatientEncounterPayload,
    LastVisitResponse,
    PatientEncounterHistoryResponse,
    PatientEncounterResponse,
    UpdatePatientEncounterPayload,
)
from src.api.encounters.repository.dao import (
    dao_encounter_addenda,
    dao_encounter_diagnoses,
    dao_encounter_histories,
    dao_encounters,
)
from src.api.encounters.repository.models import (
    ClinicalEncounter,
    ClinicalEncounterHistory,
)
from src.api.patients.application.contacts_cases import encounter_informant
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


def _lock_status(row: object) -> ClinicalLockStatus:
    return (
        "closed"
        if (getattr(row, "clinical_lock_status", None) or "open") == "closed"
        else "open"
    )


def encounter_response(row: ClinicalEncounter) -> PatientEncounterResponse:
    return PatientEncounterResponse(
        encounter_id=row.id,
        patient_id=row.patient_id,
        appointment_id=row.appointment_id,
        attending_professional_id=row.attending_professional_id,
        assistant_user_id=row.assistant_user_id,
        occurred_at=row.occurred_at,
        ended_at=row.ended_at,
        captured_at_local=row.captured_at_local,
        reason=row.reason,
        reason_source_type=row.reason_source_type,
        history_present_illness=row.history_present_illness,
        findings=row.findings,
        assessment=row.assessment,
        indications=row.indications,
        encounter_kind=getattr(row, "encounter_kind", None) or "general",
        informant_contact_id=getattr(row, "informant_contact_id", None),
        ice_ideas=getattr(row, "ice_ideas", None),
        ice_concerns=getattr(row, "ice_concerns", None),
        ice_expectations=getattr(row, "ice_expectations", None),
        why_now_note=getattr(row, "why_now_note", None),
        socrates_summary=getattr(row, "socrates_summary", None),
        is_adolescent_confidential=bool(
            getattr(row, "is_adolescent_confidential", False)
        ),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        clinical_lock_status=_lock_status(row),
        closed_at=getattr(row, "closed_at", None),
        closed_by_user_id=getattr(row, "closed_by_user_id", None),
        created_at=row.date_added,
        updated_at=row.date_updated,
        version=row.version,
    )


def encounter_history_response(
    row: ClinicalEncounterHistory,
) -> PatientEncounterHistoryResponse:
    return PatientEncounterHistoryResponse(
        encounter_id=row.id,
        patient_id=row.patient_id,
        appointment_id=row.appointment_id,
        attending_professional_id=row.attending_professional_id,
        assistant_user_id=row.assistant_user_id,
        occurred_at=row.occurred_at,
        ended_at=row.ended_at,
        captured_at_local=row.captured_at_local,
        reason=row.reason,
        reason_source_type=row.reason_source_type,
        history_present_illness=row.history_present_illness,
        findings=row.findings,
        assessment=row.assessment,
        indications=row.indications,
        encounter_kind=getattr(row, "encounter_kind", None) or "general",
        informant_contact_id=getattr(row, "informant_contact_id", None),
        ice_ideas=getattr(row, "ice_ideas", None),
        ice_concerns=getattr(row, "ice_concerns", None),
        ice_expectations=getattr(row, "ice_expectations", None),
        why_now_note=getattr(row, "why_now_note", None),
        socrates_summary=getattr(row, "socrates_summary", None),
        is_adolescent_confidential=bool(
            getattr(row, "is_adolescent_confidential", False)
        ),
        record_status=row.record_status,
        correction_reason=row.correction_reason,
        clinical_lock_status=_lock_status(row),
        closed_at=getattr(row, "closed_at", None),
        closed_by_user_id=getattr(row, "closed_by_user_id", None),
        action=row.action,
        actor_user_id=row.actor_user_id,
        operation_id=row.operation_id,
        changed_at=row.changed_at,
        version=row.version,
    )


async def record_history(
    db: AsyncSession,
    context: AccountContext,
    row: ClinicalEncounter,
    action: str,
    operation_id: UUID,
) -> None:
    await dao_encounter_histories.add(
        db,
        ClinicalEncounterHistory(
            account_id=row.account_id,
            id=row.id,
            patient_id=row.patient_id,
            appointment_id=row.appointment_id,
            attending_professional_id=row.attending_professional_id,
            assistant_user_id=row.assistant_user_id,
            occurred_at=row.occurred_at,
            ended_at=row.ended_at,
            captured_at_local=row.captured_at_local,
            reason=row.reason,
            reason_source_type=row.reason_source_type,
            history_present_illness=row.history_present_illness,
            findings=row.findings,
            assessment=row.assessment,
            indications=row.indications,
            encounter_kind=row.encounter_kind,
            informant_contact_id=row.informant_contact_id,
            ice_ideas=row.ice_ideas,
            ice_concerns=row.ice_concerns,
            ice_expectations=row.ice_expectations,
            why_now_note=row.why_now_note,
            socrates_summary=row.socrates_summary,
            is_adolescent_confidential=bool(
                getattr(row, "is_adolescent_confidential", False)
            ),
            record_status=row.record_status,
            correction_reason=row.correction_reason,
            clinical_lock_status=_lock_status(row),
            closed_at=getattr(row, "closed_at", None),
            closed_by_user_id=getattr(row, "closed_by_user_id", None),
            version=row.version,
            action=action,
            actor_user_id=context.actor.user_id,
            operation_id=operation_id,
            changed_at=row.date_updated,
        ),
    )


async def apply_encounter_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
    occurred_at_local: datetime | None,
    *,
    extra_linked_child_checker: Callable[
        [AsyncSession, UUID, UUID], Awaitable[list[str]]
    ]
    | None = None,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if context.clinical_permissions.encounters != "read_write":
        return Err(AccessDenied())

    if action == "CreatePatientEncounter":
        if not isinstance(payload, CreatePatientEncounterPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if payload.is_adolescent_confidential:
            if not context.owner:
                return Err(AccessDenied())
            if not has_adolescent_medicine_module(context):
                return Err(AccountRuleError("SPECIALTY_MODULE_DISABLED"))

        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        existing_row = await dao_encounters.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )
        if existing_row is not Empty:
            if (
                bool(getattr(existing_row, "is_adolescent_confidential", False))
                and not context.owner
            ):
                return Err(AccessDenied())
            return Err(
                AccountRuleError(
                    "VERSION_CONFLICT", getattr(existing_row, "version", 1)
                )
            )

        if (
            await lock_clinical_patient(db, context.account.id, payload.patient_id)
            is Empty
        ):
            return Err(AccountObjectNotFound())

        if (
            not await encounter_appointment(
                db, context.account.id, payload.patient_id, payload.appointment_id
            )
            or not await encounter_participants(
                db,
                context.account.id,
                payload.attending_professional_id,
                payload.assistant_user_id,
            )
            or not await encounter_informant(
                db, context.account.id, payload.informant_contact_id
            )
        ):
            return Err(AccountObjectNotFound())

        now = await clinical_server_time(db)
        captured = payload.captured_at_local or occurred_at_local
        occurred = payload.occurred_at or captured or now

        if occurred > now or payload.ended_at is not None and payload.ended_at > now:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if payload.ended_at is not None and payload.ended_at < occurred:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        row = ClinicalEncounter(
            id=entity_key,
            account_id=context.account.id,
            patient_id=payload.patient_id,
            appointment_id=payload.appointment_id,
            attending_professional_id=payload.attending_professional_id,
            assistant_user_id=payload.assistant_user_id,
            occurred_at=occurred,
            ended_at=payload.ended_at,
            captured_at_local=captured,
            reason=payload.reason,
            reason_source_type=payload.reason_source_type,
            history_present_illness=payload.history_present_illness,
            findings=payload.findings,
            assessment=payload.assessment,
            indications=payload.indications,
            encounter_kind=payload.encounter_kind,
            informant_contact_id=payload.informant_contact_id,
            ice_ideas=payload.ice_ideas,
            ice_concerns=payload.ice_concerns,
            ice_expectations=payload.ice_expectations,
            why_now_note=payload.why_now_note,
            socrates_summary=payload.socrates_summary,
            is_adolescent_confidential=payload.is_adolescent_confidential,
            record_status="valid",
            correction_reason=None,
            clinical_lock_status="open",
            closed_at=None,
            closed_by_user_id=None,
            created_by_user_id=context.actor.user_id,
            updated_by_user_id=context.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        await dao_encounters.add(db, row)
        was_confidential = False
        event = "created"
    else:
        row = await dao_encounters.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )

        if row is Empty:
            return Err(AccountObjectNotFound())

        was_confidential = bool(getattr(row, "is_adolescent_confidential", False))
        is_closed = _lock_status(row) == "closed"
        previous_occurred_at = getattr(row, "occurred_at", None)
        if was_confidential and not context.owner:
            return Err(AccessDenied())
        if action == "ClosePatientEncounter":
            if not context.owner:
                return Err(AccessDenied())
            professional_result = await own_professional(db, context.actor.user_id)
            if isinstance(professional_result, Err):
                return Err(AccessDenied())
            linked_professional = await account_professional(
                db, context, professional_result.value.id, own=True
            )
            if isinstance(linked_professional, Err):
                return Err(AccessDenied())
        if action == "InvalidatePatientEncounter" and is_closed and not context.owner:
            return Err(AccessDenied())
        if (
            action == "UpdatePatientEncounter"
            and isinstance(payload, UpdatePatientEncounterPayload)
            and payload.is_adolescent_confidential is True
            and not context.owner
        ):
            return Err(AccessDenied())

        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))

        if row.record_status != "valid":
            return Err(AccountRuleError("INVALID_STATE_TRANSITION", row.version))

        now = await clinical_server_time(db)

        if action == "ClosePatientEncounter":
            if not isinstance(payload, ClosePatientEncounterPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            if is_closed:
                return Err(AccountRuleError("ENCOUNTER_CLOSED", row.version))

            row.clinical_lock_status = "closed"
            row.closed_at = now
            row.closed_by_user_id = context.actor.user_id
            event = "closed"
        elif action == "InvalidatePatientEncounter":
            if not isinstance(payload, InvalidatePatientEncounterPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            if is_closed and (
                payload.correction_reason is None
                or not payload.correction_reason.strip()
            ):
                return Err(AccountRuleError("VALIDATION_ERROR", row.version))

            row.record_status = "entered-in-error"
            row.correction_reason = payload.correction_reason
            event = "invalidated"
        elif action == "UpdatePatientEncounter":
            if not isinstance(payload, UpdatePatientEncounterPayload):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            if is_closed:
                return Err(AccountRuleError("ENCOUNTER_CLOSED", row.version))

            changes = payload.model_dump(exclude_unset=True)
            if (
                changes.get("is_adolescent_confidential") is True
                and not was_confidential
            ):
                if not context.owner:
                    return Err(AccessDenied())
                if not has_adolescent_medicine_module(context):
                    return Err(
                        AccountRuleError("SPECIALTY_MODULE_DISABLED", row.version)
                    )
                # D58 (O5): reject escalation while active non-confidential children remain linked.
                linked_children = (
                    await dao_encounters.linked_non_confidential_child_types(
                        db, context.account.id, row.id
                    )
                )
                if extra_linked_child_checker is not None:
                    extra_children = await extra_linked_child_checker(
                        db, context.account.id, row.id
                    )
                    for label in extra_children:
                        if label not in linked_children:
                            linked_children.append(label)
                if linked_children:
                    return Err(
                        AccountRuleError(
                            "INVALID_STATE_TRANSITION",
                            row.version,
                            details=tuple(
                                ("linkedChildren", label) for label in linked_children
                            ),
                        )
                    )
            occurred = changes.get("occurred_at", row.occurred_at)
            ended = changes.get("ended_at", row.ended_at)

            if (
                occurred > now
                or ended is not None
                and (ended > now or ended < occurred)
            ):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            if "informant_contact_id" in changes and not await encounter_informant(
                db, context.account.id, changes["informant_contact_id"]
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
        await dao_encounters.flush(db)

    await record_history(db, context, row, event, operation_id)
    state = encounter_response(row)
    await project_encounter(db, context.account.id, state)
    if event == "updated" and row.occurred_at != previous_occurred_at:
        linked_diagnoses = await dao_encounter_diagnoses.list_for_encounter(
            db, context.account.id, row.id
        )
        for diag in linked_diagnoses:
            await project_stage3_entry(
                db,
                context.account.id,
                patient_id=diag.patient_id,
                entry_type="encounter_diagnosis",
                entry_id=diag.id,
                source_section="encounters",
                occurrence_date=None,
                occurred_at=row.occurred_at,
                date_precision="instant",
                accepted_at=diag.date_updated,
                entity_version=diag.version,
                record_status=diag.record_status,
                is_confidential=bool(
                    getattr(diag, "is_adolescent_confidential", False)
                ),
            )

    effect_changes: list[AccountChange] = []
    if event == "invalidated" and is_closed:
        linked_addenda = await dao_encounter_addenda.list_for_encounter(
            db, context.account.id, row.id
        )
        for addendum in linked_addenda:
            addendum_confidential = bool(
                getattr(addendum, "is_adolescent_confidential", False)
            )
            await project_stage3_entry(
                db,
                context.account.id,
                patient_id=addendum.patient_id,
                entry_type="clinical_encounter_addendum",
                entry_id=addendum.id,
                source_section="encounters",
                occurrence_date=None,
                occurred_at=addendum.date_added,
                date_precision="instant",
                accepted_at=row.date_updated,
                entity_version=addendum.version,
                record_status="entered-in-error",
                is_confidential=addendum_confidential,
            )
            effect_changes.append(
                AccountChange(
                    "clinical_encounter_addendum",
                    str(addendum.id),
                    None,
                    addendum.version,
                    "owner" if addendum_confidential else "clinical_encounters",
                    change_kind="remove",
                )
            )
    if event == "updated" and not was_confidential and state.is_adolescent_confidential:
        effect_changes.append(
            AccountChange(
                "clinical_encounter",
                str(row.id),
                None,
                state.version,
                "clinical_encounters",
                change_kind="remove",
            )
        )
    effect_changes.append(
        AccountChange(
            "clinical_encounter",
            str(row.id),
            state,
            state.version,
            "owner" if state.is_adolescent_confidential else "clinical_encounters",
        )
    )

    return Ok(AccountEffect(state, state.version, effect_changes, False))


async def encounter_for_record(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    encounter_id: UUID | None,
    *,
    include_confidential: bool = False,
) -> bool:
    if encounter_id is None:
        return True

    row = await dao_encounters.get_by(
        db,
        where={"account_id": account_id, "id": encounter_id},
        execution_options={"populate_existing": True},
    )

    return (
        row is not Empty
        and row.patient_id == patient_id
        and (
            include_confidential
            or not bool(getattr(row, "is_adolescent_confidential", False))
        )
    )


async def encounters_for_records(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    encounter_ids: set[UUID],
    *,
    include_confidential: bool = False,
) -> set[UUID]:
    if not encounter_ids:
        return set()

    return await dao_encounters.existing_ids_for_patient(
        db,
        account_id,
        patient_id,
        list(encounter_ids),
        include_confidential=include_confidential,
    )


async def encounter_matches_charge(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    encounter_id: UUID | None,
    appointment_id: UUID | None,
) -> bool:
    """Validate encounter ownership and appointment compatibility for charges (§8.2)."""
    if encounter_id is None:
        return True

    row = await dao_encounters.get_by(
        db,
        where={"account_id": account_id, "id": encounter_id},
        execution_options={"populate_existing": True},
    )

    if (
        row is Empty
        or row.patient_id != patient_id
        or row.record_status != "valid"
        or bool(getattr(row, "is_adolescent_confidential", False))
    ):
        return False

    if appointment_id is not None and row.appointment_id is not None:
        return row.appointment_id == appointment_id

    return True


async def is_encounter_confidential(
    db: AsyncSession, account_id: UUID, encounter_id: UUID
) -> bool:
    row = await dao_encounters.get_by(
        db,
        where={"account_id": account_id, "id": encounter_id},
        execution_options={"populate_existing": True},
    )
    return row is not Empty and bool(getattr(row, "is_adolescent_confidential", False))


async def is_encounter_closed(
    db: AsyncSession, account_id: UUID, encounter_id: UUID
) -> bool:
    row = await dao_encounters.get_by(
        db,
        where={"account_id": account_id, "id": encounter_id},
        for_update="read",
        execution_options={"populate_existing": True},
    )
    return (
        row is not Empty
        and getattr(row, "record_status", "valid") == "valid"
        and _lock_status(row) == "closed"
    )


async def valid_encounter_for_record(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    encounter_id: UUID | None,
    *,
    include_confidential: bool = False,
) -> bool:
    if encounter_id is None:
        return False

    row = await dao_encounters.get_by(
        db,
        where={"account_id": account_id, "id": encounter_id},
        execution_options={"populate_existing": True},
    )

    return (
        row is not Empty
        and row.patient_id == patient_id
        and row.record_status == "valid"
        and (
            include_confidential
            or not bool(getattr(row, "is_adolescent_confidential", False))
        )
    )


async def read_encounters(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: EncounterQuery | PageQuery,
    encounter_id: UUID | None = None,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")

        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        if encounter_id is None:
            if not isinstance(query, EncounterQuery):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            rows, total = await dao_encounters.page(
                db,
                account_id,
                patient_id,
                query,
                include_confidential=scope.value.owner,
            )
            response = clinical_page(rows, total, encounter_response)
            action = "ReadPatientEncounters"
        else:
            row = await dao_encounters.get_by(
                db,
                where={"account_id": account_id, "id": encounter_id},
                execution_options={"populate_existing": True},
            )

            if row is Empty or row.patient_id != patient_id:
                return Err(AccountObjectNotFound())

            if (
                getattr(row, "is_adolescent_confidential", False)
                and not scope.value.owner
            ):
                return Err(AccessDenied())

            response = encounter_response(row)
            action = "ReadPatientEncounter"

        await record_clinical_read(
            db,
            scope.value,
            action,
            "clinical_encounter",
            str(encounter_id or patient_id),
        )

    return Ok(response)


async def read_encounter_history(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    encounter_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")

        if isinstance(scope, Err):
            return scope

        row = await dao_encounters.get_by(
            db,
            where={"account_id": account_id, "id": encounter_id},
            execution_options={"populate_existing": True},
        )

        if row is Empty or row.patient_id != patient_id:
            return Err(AccountObjectNotFound())

        if getattr(row, "is_adolescent_confidential", False) and not scope.value.owner:
            return Err(AccessDenied())

        history_where: dict[str, object] = {
            "account_id": account_id,
            "id": encounter_id,
        }
        if not scope.value.owner:
            history_where["is_adolescent_confidential"] = False

        rows, total = await dao_encounter_histories.get_multi(
            db,
            where=history_where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("version", False)],
            after_version=query.after_version,
        )
        response = clinical_page(rows, total, encounter_history_response)
        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientEncounterHistory",
            "clinical_encounter",
            str(encounter_id),
        )

    return Ok(response)


async def read_last_visit(
    db: AsyncSession, credential: str | None, account_id: UUID, patient_id: UUID
):
    async with transaction(db):
        scope = await clinical_read_scope(db, credential, account_id, "encounters")

        if isinstance(scope, Err):
            return scope

        if await clinical_patient(db, account_id, patient_id) is Empty:
            return Err(AccountObjectNotFound())

        row = await dao_encounters.latest_valid(
            db,
            account_id,
            patient_id,
            include_confidential=scope.value.owner,
        )
        response = LastVisitResponse(
            encounter_id=None if row is Empty else row.id,
            occurred_at=None if row is Empty else row.occurred_at,
        )
        await record_clinical_read(
            db,
            scope.value,
            "ReadPatientLastVisit",
            "clinical_encounter",
            str(patient_id),
        )

    return Ok(response)


async def latest_valid_encounter_for_patient(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    include_confidential: bool = False,
):
    return await dao_encounters.latest_valid(
        db, account_id, patient_id, include_confidential=include_confidential
    )
