from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from pydantic import ValidationError

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
from src.api.patients.domain.patients import (
    AddPatientIdentifierPayload,
    PatientBirthDateChangeResponse,
    PatientCompletionPayload,
    PatientFields,
    PatientIdentifierResponse,
    PatientPatch,
    PatientProfileResponse,
    PatientQuery,
    PatientStatusPayload,
    RegisterPatientPayload,
)
from src.api.patients.repository.dao import (
    dao_birth_changes,
    dao_identifiers,
    dao_mrn_sequences,
    dao_patients,
    dao_profiles,
    dao_relationships,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PageQuery, PaginatedResponse
from src.core.utils.utils import Empty, EmptyType

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def _has_valid_responsible(
    db: AsyncSession,
    context: AccountContext,
    profile: PatientProfileResponse,
    instant: datetime,
    *,
    contact_change=None,
    relationship_change=None,
    candidates: Sequence[object] | None = None,
) -> bool:
    loaded = (
        candidates
        if candidates is not None
        else await dao_relationships.candidates(
            db, context.account.id, profile.patient_id
        )
    )
    for relationship, contact in loaded:
        contact_values = (
            contact_change[1]
            if contact_change is not None and contact.id == contact_change[0]
            else {}
        )
        relation_values = (
            relationship_change[1]
            if relationship_change is not None
            and relationship.contact_person_id == relationship_change[0]
            else {}
        )
        start = relation_values.get("valid_from", relationship.valid_from)
        end = relation_values.get("valid_until", relationship.valid_until)

        if (
            relation_values.get("status", relationship.status) == "active"
            and relation_values.get(
                "is_responsible_contact", relationship.is_responsible_contact
            )
            and start <= instant
            and (end is None or instant < end)
            and contact_values.get("status", contact.status) == "active"
            and contact_values.get("phone_code", contact.phone_code) is not None
            and contact_values.get("phone", contact.phone) is not None
        ):
            return True

    return False


async def profile_satisfies(
    db: AsyncSession,
    context: AccountContext,
    profile: PatientProfileResponse,
    instant: datetime,
    *,
    contact_change=None,
    relationship_change=None,
) -> bool:
    if not profile.full_name or profile.identification_basis is None:
        return False

    responsible = await _has_valid_responsible(
        db,
        context,
        profile,
        instant,
        contact_change=contact_change,
        relationship_change=relationship_change,
    )

    minor = profile.birth_date is not None and profile.is_minor_on(
        await dao_patients.local_date(db, context.account.time_zone, instant)
    )

    if minor and not responsible:
        return False

    if profile.identification_basis == "own_document":
        return await dao_identifiers.has_document(db, profile.patient_id) and (
            responsible
            or (profile.phone_code is not None and profile.phone is not None)
        )

    return responsible and minor


async def profile_bookable(
    db: AsyncSession,
    context: AccountContext,
    profile: PatientProfileResponse,
    instant: datetime,
    *,
    candidates: Sequence[object] | None = None,
) -> bool:
    """Booking eligibility allows active draft patients with name + reachable phone."""
    if not profile.full_name or not profile.full_name.strip():
        return False

    responsible = await _has_valid_responsible(
        db, context, profile, instant, candidates=candidates
    )

    # AUD-31: LOPNNA requires an active responsible legal guardian for ALL minors (<18),
    # regardless of identification_basis (including own_document).
    minor = profile.birth_date is not None and profile.is_minor_on(
        await dao_patients.local_date(db, context.account.time_zone, instant)
    )
    if minor and not responsible:
        return False

    if profile.identification_basis == "minor_without_document":
        return responsible and (profile.birth_date is None or minor)

    return responsible or (profile.phone_code is not None and profile.phone is not None)


async def booking_patient_with_candidates(
    db: AsyncSession, context: AccountContext, patient_id: UUID, starts_at: datetime
):
    """Same checks as booking_patient while returning loaded relationship candidates."""
    if starts_at.tzinfo is None or starts_at.utcoffset() is None:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    row = await dao_profiles.get_by(
        db,
        where={"account_id": context.account.id, "patient_id": patient_id},
        execution_options={"populate_existing": True},
    )

    if row is Empty:
        return Err(AccountObjectNotFound())

    profile = PatientProfileResponse.model_validate(row)
    if context.account.status != "active" or row.status != "active":
        return Err(AccountRuleError("COMPLETENESS_CONFLICT", row.version))

    candidates = await dao_relationships.candidates(
        db, context.account.id, profile.patient_id
    )

    if not await profile_bookable(
        db, context, profile, starts_at, candidates=candidates
    ):
        return Err(AccountRuleError("COMPLETENESS_CONFLICT", row.version))

    return Ok((profile, candidates))


async def booking_patient(
    db: AsyncSession, context: AccountContext, patient_id: UUID, starts_at: datetime
):
    """Called inside the authorized appointment transaction; recheck at its date."""
    if starts_at.tzinfo is None or starts_at.utcoffset() is None:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    row = await dao_profiles.get_by(
        db,
        where={"account_id": context.account.id, "patient_id": patient_id},
        execution_options={"populate_existing": True},
    )

    if row is Empty:
        return Err(AccountObjectNotFound())

    profile = PatientProfileResponse.model_validate(row)

    if (
        context.account.status != "active"
        or row.status != "active"
        or not await profile_bookable(db, context, profile, starts_at)
    ):
        return Err(AccountRuleError("COMPLETENESS_CONFLICT", row.version))

    return Ok(profile)


async def apply_patient_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID | dict[str, UUID],
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    if not isinstance(entity_key, UUID):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    if action == "AddPatientIdentifier":
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        if not isinstance(payload, AddPatientIdentifierPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        data = payload

        if (
            await dao_profiles.get_by(
                db,
                where={"account_id": context.account.id, "patient_id": data.patient_id},
                execution_options={"populate_existing": True},
            )
            is Empty
        ):
            return Err(AccountObjectNotFound())

        if not await dao_identifiers.available_ids(db, [entity_key]):
            return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

        now = await dao_patients.server_time(db)
        row = await dao_identifiers.create(
            db,
            obj_in={
                **data.model_dump(),
                "id": entity_key,
                "verification_status": "declared",
                "verified_at": None,
                "verified_by_user_id": None,
                "date_added": now,
                "date_updated": now,
                "version": 1,
            },
            commit=False,
        )
        state = PatientIdentifierResponse.model_validate(row)

        return Ok(
            AccountEffect(
                state,
                state.version,
                [
                    AccountChange(
                        "patient_identifier",
                        str(entity_key),
                        state,
                        state.version,
                        "members",
                    )
                ],
                False,
            )
        )

    row = await dao_profiles.get_by(
        db,
        where={"account_id": context.account.id, "patient_id": entity_key},
        execution_options={"populate_existing": True},
    )

    if action == "RegisterPatient":
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        if row is not Empty:
            return Err(AccountRuleError("NO_CHANGES", row.version))

        if not isinstance(payload, RegisterPatientPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        data = payload

        today = await dao_patients.local_today(db, context.account.time_zone)

        if data.birth_date is not None and data.birth_date > today:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if not await dao_identifiers.available_ids(
            db, [item.id for item in data.identifiers]
        ):
            return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

        if not await dao_patients.reserve_id(db, entity_key):
            return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

        now = await dao_patients.server_time(db)
        medical_record_number = await dao_mrn_sequences.next_medical_record_number(
            db, context.account.id, now
        )
        row = await dao_profiles.create_profile(
            db,
            {
                **data.model_dump(exclude={"identifiers"}),
                "account_id": context.account.id,
                "patient_id": entity_key,
                "medical_record_number": medical_record_number,
                "completion_status": "draft",
                "status": "active",
                "version": 1,
                "date_added": now,
                "date_updated": now,
            },
            commit=False,
        )
        changes = []

        if data.identifiers:
            documents = await dao_identifiers.add_many(
                db,
                [
                    dao_identifiers.model(
                        **item.model_dump(),
                        patient_id=entity_key,
                        verification_status="declared",
                        verified_at=None,
                        verified_by_user_id=None,
                        version=1,
                        date_added=now,
                        date_updated=now,
                    )
                    for item in data.identifiers
                ],
                flush=True,
            )
            for document in documents:
                state = PatientIdentifierResponse.model_validate(document)
                changes.append(
                    AccountChange(
                        "patient_identifier",
                        str(state.id),
                        state,
                        state.version,
                        "members",
                    )
                )
    else:
        if row is Empty:
            return Err(AccountObjectNotFound())

        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))

        try:
            schema = {
                "UpdatePatientProfile": PatientPatch,
                "SetPatientCompletion": PatientCompletionPayload,
                "SetPatientProfileStatus": PatientStatusPayload,
            }[action]

            if payload is None or not isinstance(payload, schema):
                return Err(AccountRuleError("VALIDATION_ERROR"))

            data = payload
            values = data.model_dump(exclude_unset=True)

            if action == "UpdatePatientProfile":
                if not isinstance(data, PatientPatch):
                    return Err(AccountRuleError("VALIDATION_ERROR"))

                PatientFields.model_validate(
                    {
                        **{
                            name: getattr(row, name)
                            for name in PatientFields.model_fields
                        },
                        **values,
                    }
                )

                if (
                    data.birth_date is not None
                    and data.birth_date
                    > await dao_patients.local_today(db, context.account.time_zone)
                ):
                    return Err(AccountRuleError("VALIDATION_ERROR"))
        except ValidationError:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if all(getattr(row, name) == value for name, value in values.items()):
            return Err(AccountRuleError("NO_CHANGES", row.version))

        now = await dao_patients.server_time(db)
        proposed = PatientProfileResponse.model_validate(row).model_copy(update=values)

        if proposed.completion_status == "complete" and not await profile_satisfies(
            db, context, proposed, now
        ):
            return Err(AccountRuleError("COMPLETENESS_CONFLICT", row.version))

        previous_birth_date = row.birth_date
        row = await dao_profiles.revise(db, row, values, now)

        if action == "UpdatePatientProfile" and previous_birth_date != row.birth_date:
            await dao_birth_changes.create(
                db,
                obj_in={
                    "id": uuid7(),
                    "account_id": context.account.id,
                    "patient_id": row.patient_id,
                    "previous_birth_date": previous_birth_date,
                    "new_birth_date": row.birth_date,
                    "patient_version": row.version,
                    "actor_user_id": context.actor.user_id,
                    "operation_id": operation_id,
                    "changed_at": now,
                },
                commit=False,
            )
        changes = []

    state = PatientProfileResponse.model_validate(row)
    changes.insert(
        0,
        AccountChange(
            "patient_profile", str(entity_key), state, state.version, "members"
        ),
    )

    return Ok(AccountEffect(state, state.version, changes, False))


async def read_patients(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: PatientQuery | PageQuery,
    patient_id: UUID | None = None,
    *,
    identifiers: bool = False,
):
    async with transaction(db):
        scope = await get_account_context(
            db, credential, account_id, require_device=True
        )

        if isinstance(scope, Err):
            return scope

        if scope.value.account.status != "active":
            return Err(AccessDenied())

        if patient_id is None:
            rows, total = await dao_profiles.page(db, account_id, query)
            response = PaginatedResponse[PatientProfileResponse](
                items=[PatientProfileResponse.model_validate(row) for row in rows],
                total=total,
            )
        else:
            row = await dao_profiles.get_by(
                db,
                where={"account_id": account_id, "patient_id": patient_id},
                execution_options={"populate_existing": True},
            )

            if row is Empty:
                return Err(AccountObjectNotFound())

            if identifiers:
                rows, total = await dao_identifiers.page(
                    db, patient_id, (query.page - 1) * query.shows, query.shows
                )
                response = PaginatedResponse[PatientIdentifierResponse](
                    items=[
                        PatientIdentifierResponse.model_validate(item) for item in rows
                    ],
                    total=total,
                )
            else:
                response = PatientProfileResponse.model_validate(row)

    return Ok(response)


async def clinical_patient(
    db: AsyncSession, account_id: UUID, patient_id: UUID
) -> PatientProfileResponse | EmptyType:
    row = await dao_profiles.get_by(
        db,
        where={"account_id": account_id, "patient_id": patient_id},
        execution_options={"populate_existing": True},
    )

    if row is Empty:
        return Empty

    return PatientProfileResponse.model_validate(row)


async def clinical_patients(
    db: AsyncSession, account_id: UUID, patient_ids: Sequence[UUID]
) -> dict[UUID, PatientProfileResponse]:
    rows = await dao_profiles.get_for_patients(db, account_id, patient_ids)

    return {
        patient_id: PatientProfileResponse.model_validate(row)
        for patient_id, row in rows.items()
    }


async def lock_clinical_patient(
    db: AsyncSession, account_id: UUID, patient_id: UUID
) -> PatientProfileResponse | EmptyType:
    row = await dao_profiles.get_by(
        db,
        where={"account_id": account_id, "patient_id": patient_id},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    if row is Empty:
        return Empty

    return PatientProfileResponse.model_validate(row)


async def clinical_server_time(db: AsyncSession) -> datetime:
    return await dao_patients.server_time(db)


async def clinical_date(db: AsyncSession, time_zone: str, instant: datetime) -> date:
    return await dao_patients.local_date(db, time_zone, instant)


async def clinical_today(db: AsyncSession, time_zone: str) -> date:
    return await dao_patients.local_today(db, time_zone)


async def patient_identifier_label(
    db: AsyncSession,
    patient_id: UUID,
    *,
    identifier_id: UUID | None = None,
) -> tuple[str | None, bool]:
    rows, _ = await dao_identifiers.page(db, patient_id, 0, 50)
    active = [item for item in rows if item.verification_status != "invalidated"]
    if identifier_id is not None:
        chosen = next((item for item in active if item.id == identifier_id), None)
        if chosen is None:
            return None, False
    else:
        if not active:
            return None, True
        chosen = next(
            (item for item in active if item.verification_status == "verified"),
            active[0],
        )
    prefix = {
        "national_id": "CI",
        "passport": "Pasaporte",
        "school_id": "Cédula Escolar",
        "birth_certificate": "Partida de Nacimiento",
    }.get(chosen.document_type, chosen.document_type)
    return f"{prefix} {chosen.document_number}", True


async def read_birth_date_changes(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: ClinicalHistoryQuery,
):
    async with transaction(db):
        scope = await get_account_context(
            db, credential, account_id, require_device=True
        )

        if isinstance(scope, Err):
            return scope

        if scope.value.account.status != "active":
            return Err(AccessDenied())

        if (
            await dao_profiles.get_by(
                db,
                where={"account_id": account_id, "patient_id": patient_id},
                execution_options={"populate_existing": True},
            )
            is Empty
        ):
            return Err(AccountObjectNotFound())

        rows, total = await dao_birth_changes.get_multi(
            db,
            where={"account_id": account_id, "patient_id": patient_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("patient_version", False), ("id", False)],
            after_version=query.after_version,
            after_version_field="patient_version",
        )
        response = PaginatedResponse[PatientBirthDateChangeResponse](
            items=[
                PatientBirthDateChangeResponse(
                    change_id=row.id,
                    patient_id=row.patient_id,
                    previous_birth_date=row.previous_birth_date,
                    new_birth_date=row.new_birth_date,
                    patient_version=row.patient_version,
                    actor_user_id=row.actor_user_id,
                    operation_id=row.operation_id,
                    changed_at=row.changed_at,
                )
                for row in rows
            ],
            total=total,
        )
        await record_control(
            db,
            ControlAudit(
                account_id=account_id,
                actor_user_id=scope.value.actor.user_id,
                actor_device_id=scope.value.actor.device_id,
                action="ReadBirthDateChanges",
                object_type="patient_profile",
                object_key=str(patient_id),
                outcome="accepted",
                correlation_id=uuid7(),
                occurred_at=await dao_patients.server_time(db),
            ),
        )

    return Ok(response)
