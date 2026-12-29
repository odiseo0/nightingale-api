from __future__ import annotations

import json
from datetime import datetime, timedelta
from itertools import groupby
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import AccountContext, ClinicalSection
from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.accounts.domain.policies import (
    clinical_audiences,
    projection_allowed,
    sync_scope_matches,
)
from src.api.appointments.application.appointments_cases import captured_histories
from src.api.appointments.domain.appointments import AppointmentResponse
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.schedule.domain.schedule import (
    ScheduleBlockResponse,
    ScheduleExceptionResponse,
    ScheduleRuleResponse,
)
from src.api.subscriptions.application.access_cases import CommerciallySuspended
from src.api.sync.application.operations_cases import authorized_context
from src.api.sync.domain.downloads import (
    ChangeGroup,
    ChangePage,
    SyncChange,
    SyncPosition,
    SyncWindow,
)
from src.api.sync.domain.errors import SyncReadError
from src.api.sync.repository.dao import dao_changes, dao_heads
from src.core import Err, Ok, Result
from src.core.db import DAOError, transaction
from src.core.services.sync_signatures import sign_position, verify_position
from src.settings.api_settings import api_settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.sync.repository.models import AccountSyncHead, ChangeLog


def position_for_scope(
    context: AccountContext,
    head: AccountSyncHead,
    cursor: str,
    key: bytes,
    now: datetime,
) -> Result[SyncPosition, SyncReadError]:
    body = verify_position(cursor, key)

    if body is None:
        return Err(SyncReadError("CURSOR_EXPIRED"))

    try:
        position = SyncPosition.model_validate_json(body)
    except ValidationError:
        return Err(SyncReadError("CURSOR_EXPIRED"))

    if (
        position.account_id != context.account.id
        or position.user_id != context.actor.user_id
        or position.device_id != context.actor.device_id
        or not sync_scope_matches(
            context,
            position.audience,
            position.clinical_sections,
            position.permission_epoch,
            head.permission_epoch,
        )
        or position.sequence < head.retained_from_sequence - 1
        or position.sequence > head.last_sequence
        or position.expires_at <= now
        or position.issued_at > now
    ):
        return Err(SyncReadError("CURSOR_EXPIRED"))

    return Ok(position)


# Compatibility name for existing callers; the catalogue owns the definitions.
CLINICAL_AUDIENCES = clinical_audiences()


def clinical_change_allowed(audience: str, sections: list[ClinicalSection]) -> bool:
    if audience in ("members", "owner"):
        return True

    section = CLINICAL_AUDIENCES.get(audience)

    return section is not None and section in sections


def _change_key_token(key: object) -> str:
    if isinstance(key, dict):
        return json.dumps({str(k): str(v) for k, v in key.items()}, sort_keys=True)
    return str(key)


def visible_change(row: ChangeLog, window: SyncWindow) -> SyncChange | None:
    entity_key = row.entity_key
    if (
        row.entity_type == "patient_clinical_section_review"
        and isinstance(entity_key, str)
        and isinstance(row.projection_json, dict)
        and "patientId" in row.projection_json
        and "section" in row.projection_json
    ):
        entity_key = {
            "patientId": str(row.projection_json["patientId"]),
            "section": str(row.projection_json["section"]),
        }
    change = SyncChange.model_validate(
        {
            "entity_type": row.entity_type,
            "entity_key": entity_key,
            "entity_version": row.entity_version,
            "change_kind": row.change_kind,
            "state": row.projection_json,
        }
    )
    state = change.state
    if isinstance(state, AppointmentResponse):
        if state.starts_at < window.ends_at and window.starts_at < state.ends_at:
            return change

        if (
            row.previous_starts_at is None
            or row.previous_ends_at is None
            or not (
                row.previous_starts_at < window.ends_at
                and window.starts_at < row.previous_ends_at
            )
        ):
            return None

        return change.model_copy(update={"change_kind": "remove", "state": None})

    in_window = True

    if isinstance(state, ScheduleBlockResponse):
        in_window = (
            state.starts_at < window.ends_at and window.starts_at < state.ends_at
        )
    elif isinstance(state, ScheduleExceptionResponse):
        in_window = (
            window.appointments_from <= state.local_date < window.appointments_until
        )
    elif isinstance(state, ScheduleRuleResponse):
        in_window = state.valid_from < window.appointments_until and (
            state.valid_until is None or window.appointments_from <= state.valid_until
        )

    if not in_window:
        return (
            change.model_copy(update={"change_kind": "remove", "state": None})
            if row.entity_version > 1
            else None
        )

    return change


async def read_changes(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    cursor: str,
) -> Result[
    ChangePage,
    InvalidCredential
    | AccessDenied
    | CommerciallySuspended
    | AccountNotFound
    | AccountObjectNotFound
    | SyncReadError,
]:
    async with transaction(db):
        scope = await authorized_context(
            db, credential, account_id, check_commercial=False, lock_head=False
        )

        if isinstance(scope, Err):
            return scope

        context, head = scope.value
        secret = api_settings.sync_signing_key

        if secret is None:
            return Err(SyncReadError("DEPENDENCY_UNAVAILABLE"))

        key = secret.get_secret_value().encode("utf-8")
        now = await dao_heads.get_server_time(db)
        checked = position_for_scope(context, head, cursor, key, now)

        if isinstance(checked, Err):
            return checked

        position = checked.value

        rows, has_more = await dao_changes.groups_after(
            db, account_id, position.sequence, head.last_sequence
        )

        parsed_groups: list[tuple[list[ChangeLog], list[SyncChange]]] = []
        appointment_states: list[AppointmentResponse] = []
        billing_allowed = context.billing_permissions.granted("billing_read")
        docs_allowed = context.clinical_document_permissions.granted(
            "clinical_documents_read"
        )
        inventory_allowed = context.inventory_permissions.granted("inventory_read")

        for _, entries in groupby(rows, key=lambda row: row.sequence):
            group = list(entries)
            owner_upserts = (
                {
                    (row.entity_type, _change_key_token(row.entity_key))
                    for row in group
                    if row.audience == "owner" and row.change_kind == "upsert"
                }
                if context.owner and len(group) > 1
                else set()
            )
            changes: list[SyncChange] = []

            for row in group:
                if (
                    context.owner
                    and owner_upserts
                    and row.change_kind == "remove"
                    and row.audience != "owner"
                    and (row.entity_type, _change_key_token(row.entity_key))
                    in owner_upserts
                ):
                    continue

                if not projection_allowed(
                    row.entity_type,
                    row.audience,
                    context.owner,
                    position.clinical_sections,
                    billing=billing_allowed,
                    clinical_documents=docs_allowed,
                    inventory=inventory_allowed,
                ):
                    continue

                try:
                    change = visible_change(row, position.window)
                except ValidationError as error:
                    raise DAOError("El cambio no cumple su esquema") from error

                if change is not None:
                    changes.append(change)

                    if isinstance(change.state, AppointmentResponse):
                        appointment_states.append(change.state)
                    elif (
                        change.entity_type == "appointment"
                        and change.change_kind == "remove"
                    ):
                        changes.append(
                            SyncChange(
                                entity_type="appointment_history",
                                entity_key=change.entity_key,
                                entity_version=change.entity_version,
                                change_kind="remove",
                                state=None,
                            )
                        )
                        if "encounters" in position.clinical_sections:
                            changes.append(
                                SyncChange(
                                    entity_type="appointment_booking_reason",
                                    entity_key=change.entity_key,
                                    entity_version=change.entity_version,
                                    change_kind="remove",
                                    state=None,
                                )
                            )

            if changes:
                parsed_groups.append((group, changes))

        histories = (
            await captured_histories(db, appointment_states)
            if appointment_states
            else {}
        )
        groups: list[ChangeGroup] = []

        for group, parsed_changes in parsed_groups:
            expanded: list[SyncChange] = []

            for change in parsed_changes:
                expanded.append(change)

                if isinstance(change.state, AppointmentResponse):
                    expanded.append(
                        SyncChange(
                            entity_type="appointment_history",
                            entity_key=change.entity_key,
                            entity_version=change.entity_version,
                            change_kind="upsert",
                            state=histories[(change.state.id, change.state.version)],
                        )
                    )

            groups.append(
                ChangeGroup(
                    group_id=group[0].group_id,
                    operation_id=group[0].operation_id,
                    accepted_at=group[0].accepted_at,
                    changes=expanded,
                )
            )

        next_position = position.model_copy(
            update={
                "sequence": rows[-1].sequence if rows else head.last_sequence,
                "issued_at": now,
                "expires_at": now + timedelta(days=90),
            }
        )
        response = ChangePage(
            groups=groups,
            has_more=has_more,
            next_cursor=sign_position(
                next_position.model_dump_json(by_alias=True).encode("utf-8"),
                key,
            ),
        )

        if position.clinical_sections:
            await record_control(
                db,
                ControlAudit(
                    account_id=account_id,
                    actor_user_id=context.actor.user_id,
                    actor_device_id=context.actor.device_id,
                    action="ReadClinicalChanges",
                    object_type="sync_changes",
                    outcome="accepted",
                    correlation_id=uuid7(),
                    occurred_at=now,
                ),
            )

    return Ok(response)
