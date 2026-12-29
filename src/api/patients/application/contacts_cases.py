from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import ValidationError

from src.api.accounts.application.accounts_cases import get_account_context
from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.patients.application.patients_cases import profile_satisfies
from src.api.patients.domain.contacts import (
    CONTACT_SCHEMAS,
    ContactData,
    ContactQuery,
    ContactResponse,
    PatientContactResponse,
    RelationshipData,
    RelationshipQuery,
    RelationshipResponse,
)
from src.api.patients.domain.patients import (
    PatientProfileResponse,
    PatientStatusPayload,
)
from src.api.patients.repository.dao import (
    dao_contacts,
    dao_patients,
    dao_profiles,
    dao_relationships,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PaginatedResponse
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def booking_responsible(
    db: AsyncSession,
    context: AccountContext,
    patient_id: UUID,
    contact_id: UUID | None,
    instant: datetime,
    *,
    required: bool,
    candidates: Sequence[tuple[object, object]] | None = None,
) -> Result[None, AccountObjectNotFound | AccountRuleError]:
    if contact_id is None:
        return Err(AccountRuleError("COMPLETENESS_CONFLICT")) if required else Ok(None)

    if candidates is not None:
        matched = next(
            (
                (rel, person)
                for rel, person in candidates
                if getattr(rel, "contact_person_id", None) == contact_id
            ),
            None,
        )
        if matched is None:
            return Err(AccountObjectNotFound())
        link, contact = matched
    else:
        link = await dao_relationships.get_by(
            db,
            where={
                "account_id": context.account.id,
                "patient_id": patient_id,
                "contact_person_id": contact_id,
            },
            execution_options={"populate_existing": True},
        )
        contact = await dao_contacts.get_by(
            db,
            where={"account_id": context.account.id, "id": contact_id},
            execution_options={"populate_existing": True},
        )

        if link is Empty or contact is Empty:
            return Err(AccountObjectNotFound())

    if (
        link.status != "active"
        or contact.status != "active"
        or not link.is_responsible_contact
        or link.valid_from > instant
        or link.valid_until is not None
        and instant >= link.valid_until
        or contact.phone_code is None
        or contact.phone is None
    ):
        return Err(AccountRuleError("COMPLETENESS_CONFLICT"))

    return Ok(None)


async def encounter_informant(
    db: AsyncSession, account_id: UUID, contact_id: UUID | None
) -> bool:
    if contact_id is None:
        return True

    row = await dao_contacts.get_by(
        db,
        where={"account_id": account_id, "id": contact_id},
        execution_options={"populate_existing": True},
    )
    return row is not Empty


_VE_DOCUMENT_PREFIXES: dict[str, str] = {
    "national_id": "CI",
    "passport": "Pasaporte",
    "school_id": "Cédula Escolar",
    "birth_certificate": "Partida de Nacimiento",
}


async def active_responsible_guardian_summary(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    instant: datetime,
) -> dict[str, object] | None:
    """Return the deterministically preferred active responsible legal guardian summary."""
    eligible = [
        (relationship, contact)
        for relationship, contact in await dao_relationships.candidates(
            db, account_id, patient_id
        )
        if (
            relationship.status == "active"
            and relationship.is_responsible_contact
            and relationship.valid_from <= instant
            and (relationship.valid_until is None or instant < relationship.valid_until)
            and contact.status == "active"
        )
    ]
    if not eligible:
        return None
    eligible.sort(
        key=lambda pair: (
            0 if getattr(pair[0], "representation_status", None) == "verified" else 1,
            str(getattr(pair[0], "date_added", "")),
            str(pair[1].id),
        )
    )
    relationship, contact = eligible[0]
    doc_label: str | None = None
    if contact.document_type and contact.document_number:
        prefix = _VE_DOCUMENT_PREFIXES.get(contact.document_type, contact.document_type)
        doc_label = f"{prefix} {contact.document_number}"
    phone: str | None = None
    if contact.phone_code and contact.phone:
        phone = f"{contact.phone_code} {contact.phone}"
    return {
        "contact_person_id": contact.id,
        "full_name": contact.full_name,
        "relationship_kind": relationship.relationship_kind,
        "document_label": doc_label,
        "phone": phone,
    }


async def apply_contact_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID | dict[str, UUID],
    expected_version: int,
    payload: BaseModel | None,
) -> Result[AccountEffect, AccountObjectNotFound | AccountRuleError]:
    relationship = "Relationship" in action
    link = None

    if relationship:
        if not isinstance(entity_key, dict) or set(entity_key) != {
            "patientId",
            "contactPersonId",
        }:
            return Err(AccountRuleError("VALIDATION_ERROR"))

        patient_id, contact_id = entity_key["patientId"], entity_key["contactPersonId"]
        profile = await dao_profiles.get_by(
            db,
            where={"account_id": context.account.id, "patient_id": patient_id},
            execution_options={"populate_existing": True},
        )
        contact = await dao_contacts.get_by(
            db,
            where={"account_id": context.account.id, "id": contact_id},
            execution_options={"populate_existing": True},
        )

        if profile is Empty or contact is Empty:
            return Err(AccountObjectNotFound())

        link = await dao_relationships.get_by(
            db,
            where={
                "account_id": context.account.id,
                "patient_id": patient_id,
                "contact_person_id": contact_id,
            },
            execution_options={"populate_existing": True},
        )
        row = link
    else:
        if not isinstance(entity_key, UUID):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if action == "CreateContactPerson":
            existing = await dao_contacts.lock_new_id(db, entity_key)

            if existing is not Empty and existing.account_id != context.account.id:
                return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

        row = await dao_contacts.get_by(
            db,
            where={"account_id": context.account.id, "id": entity_key},
            execution_options={"populate_existing": True},
        )

    creating = action.startswith("Create")

    if creating:
        if expected_version != 0:
            return Err(AccountRuleError("VERSION_CONFLICT"))

        if row is not Empty:
            return Err(AccountRuleError("NO_CHANGES", row.version))
    else:
        if row is Empty:
            return Err(AccountObjectNotFound())

        if row.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", row.version))

    try:
        if payload is None or not isinstance(payload, CONTACT_SCHEMAS[action]):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        data = payload
        values = data.model_dump(exclude_unset=not creating)

        if action == "UpdateContactPerson":
            merged = ContactData.model_validate(
                {
                    **{name: getattr(row, name) for name in ContactData.model_fields},
                    **values,
                }
            )
            values = {name: getattr(merged, name) for name in values}

        if action == "UpdatePatientContactRelationship":
            RelationshipData.model_validate(
                {
                    **{
                        name: getattr(row, name)
                        for name in RelationshipData.model_fields
                    },
                    **values,
                }
            )
    except ValidationError:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    now = await dao_patients.server_time(db)

    if not creating and all(
        getattr(row, name) == value for name, value in values.items()
    ):
        assert row is not Empty
        return Err(AccountRuleError("NO_CHANGES", row.version))

    if (
        relationship
        and (
            creating
            or (
                action == "SetPatientContactRelationshipStatus"
                and isinstance(data, PatientStatusPayload)
                and data.status == "active"
            )
        )
        and (contact.status != "active" or profile.status != "active")
    ):
        return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

    if (
        action == "SetPatientContactRelationshipStatus"
        and isinstance(data, PatientStatusPayload)
        and data.status == "active"
        and link is not None
        and link is not Empty
        and (
            link.valid_from > now
            or (link.valid_until is not None and link.valid_until <= now)
        )
    ):
        return Err(AccountRuleError("INVALID_STATE_TRANSITION"))

    if not creating:
        assert row is not Empty
        profiles = (
            [profile]
            if relationship
            else await dao_profiles.complete_for_contact(db, context.account.id, row.id)
        )

        for dependent in profiles:
            if dependent.completion_status != "complete":
                continue

            valid = await profile_satisfies(
                db,
                context,
                PatientProfileResponse.model_validate(dependent),
                now,
                contact_change=None if relationship else (row.id, values),
                relationship_change=(contact_id, values) if relationship else None,
            )

            if not valid:
                return Err(AccountRuleError("COMPLETENESS_CONFLICT", row.version))

    if creating:
        common = {
            **values,
            "account_id": context.account.id,
            "status": "active",
            "version": 1,
            "date_added": now,
            "date_updated": now,
        }

        if relationship:
            row = await dao_relationships.create_relationship(
                db,
                {
                    **common,
                    "patient_id": patient_id,
                    "contact_person_id": contact_id,
                    "representation_status": "unverified",
                    "verified_at": None,
                    "verified_by_user_id": None,
                },
                commit=False,
            )
        else:
            row = await dao_contacts.create(
                db, obj_in={**common, "id": entity_key}, commit=False
            )
    else:
        row = await (dao_relationships if relationship else dao_contacts).revise(
            db, row, values, now
        )

    if relationship:
        state = RelationshipResponse.model_validate(row)
        key = {"patientId": str(patient_id), "contactPersonId": str(contact_id)}
    else:
        state = ContactResponse.model_validate(row)
        key = str(entity_key)

    entity_type = "patient_contact" if relationship else "contact_person"

    return Ok(
        AccountEffect(
            state,
            state.version,
            [AccountChange(entity_type, key, state, state.version, "members")],
            False,
        )
    )


async def read_contacts(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    query: ContactQuery | RelationshipQuery,
    *,
    contact_id: UUID | None = None,
    patient_id: UUID | None = None,
    relationships: bool = False,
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
            patient_id is not None
            and await dao_profiles.get_by(
                db,
                where={"account_id": account_id, "patient_id": patient_id},
                execution_options={"populate_existing": True},
            )
            is Empty
        ):
            return Err(AccountObjectNotFound())

        if contact_id is not None:
            contact = await dao_contacts.get_by(
                db,
                where={"account_id": account_id, "id": contact_id},
                execution_options={"populate_existing": True},
            )

            if contact is Empty:
                return Err(AccountObjectNotFound())

        if relationships:
            rows, total = await dao_relationships.page(
                db, account_id, query, patient_id=patient_id, contact_id=contact_id
            )
            response = PaginatedResponse[PatientContactResponse](
                items=[PatientContactResponse.model_validate(row) for row in rows],
                total=total,
            )
        elif contact_id is not None:
            response = ContactResponse.model_validate(contact)
        else:
            rows, total = await dao_contacts.page(db, account_id, query)
            response = PaginatedResponse[ContactResponse](
                items=[ContactResponse.model_validate(row) for row in rows], total=total
            )

    return Ok(response)
