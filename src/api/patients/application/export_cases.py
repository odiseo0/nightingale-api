from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.application.accounts_cases import (
    account_context,
    get_account_context,
)
from src.api.accounts.domain.errors import AccountNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.patients.domain.exports import PATIENTS_CSV_HEADERS, format_csv_rows
from src.api.patients.repository.dao import dao_identifiers, dao_patients, dao_profiles
from src.core import Err, Ok, Result
from src.core.db import transaction

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.api.patients.repository.models import AccountPatient, PatientIdentifier


def _format_profile_rows(
    profiles: Sequence[AccountPatient],
    identifiers_by_patient: Mapping[UUID, Sequence[PatientIdentifier]],
) -> str:
    rows: list[list[object]] = []
    for profile in profiles:
        identifiers = identifiers_by_patient.get(profile.patient_id, ())
        formatted_identifiers = "; ".join(
            f"{item.document_type}:{item.issuing_country or ''}:{item.document_number}"
            for item in identifiers
        )
        rows.append(
            [
                profile.patient_id,
                profile.medical_record_number,
                profile.full_name,
                profile.birth_date,
                profile.phone_code,
                profile.phone,
                profile.home_address,
                profile.status,
                profile.completion_status,
                profile.identification_basis,
                formatted_identifiers,
                profile.date_added,
                profile.date_updated,
            ]
        )
    return format_csv_rows(rows)


async def _fetch_export_batch(
    db: AsyncSession,
    account_id: UUID,
    after_patient_id: UUID | None,
    limit: int,
) -> tuple[list[AccountPatient], dict[UUID, list[PatientIdentifier]]]:
    profiles = await dao_profiles.export_batch(
        db, account_id, after_patient_id=after_patient_id, limit=limit
    )
    identifiers_by_patient = (
        await dao_identifiers.for_patients(db, [row.patient_id for row in profiles])
        if profiles
        else {}
    )
    return profiles, identifiers_by_patient


async def stream_patients_csv(
    db: AsyncSession,
    account_id: UUID,
    *,
    first_profiles: list[AccountPatient] | None = None,
    first_identifiers: dict[UUID, list[PatientIdentifier]] | None = None,
    batch_size: int = 500,
) -> AsyncIterator[str]:
    yield format_csv_rows([PATIENTS_CSV_HEADERS])
    after_patient_id: UUID | None = None

    if first_profiles is not None:
        if not first_profiles:
            return
        yield _format_profile_rows(first_profiles, first_identifiers or {})
        if len(first_profiles) < batch_size:
            return
        after_patient_id = first_profiles[-1].patient_id

    while True:
        async with transaction(db):
            profiles, identifiers_by_patient = await _fetch_export_batch(
                db, account_id, after_patient_id, batch_size
            )
            if not profiles:
                break

        yield _format_profile_rows(profiles, identifiers_by_patient)
        after_patient_id = profiles[-1].patient_id
        if len(profiles) < batch_size:
            break


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_ACCOUNT_CONTEXT = account_context


async def prepare_patients_csv_export(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    correlation_id: UUID,
    *,
    batch_size: int = 500,
) -> Result[AsyncIterator[str], InvalidCredential | AccountNotFound | AccessDenied]:
    async with transaction(db, isolation_level="REPEATABLE READ"):
        if (
            authenticate is not _DEFAULT_AUTHENTICATE
            or account_context is not _DEFAULT_ACCOUNT_CONTEXT
        ):
            identity = await authenticate(db, credential)
            if isinstance(identity, Err):
                return identity
            scope = await account_context(
                db, identity.value, account_id, require_device=True
            )
        else:
            scope = await get_account_context(
                db, credential, account_id, require_device=True
            )
        if isinstance(scope, Err):
            return scope
        context = scope.value
        if not context.owner or context.account.status != "active":
            return Err(AccessDenied())
        first_profiles, first_identifiers = await _fetch_export_batch(
            db, account_id, None, batch_size
        )
        now = await dao_patients.server_time(db)
        await record_control(
            db,
            ControlAudit(
                account_id=account_id,
                actor_user_id=context.actor.user_id,
                actor_device_id=context.actor.device_id,
                action="ExportPatientsCsv",
                object_type="account",
                object_key=str(account_id),
                outcome="accepted",
                correlation_id=correlation_id,
                occurred_at=now,
            ),
        )

    return Ok(
        stream_patients_csv(
            db,
            account_id,
            first_profiles=first_profiles,
            first_identifiers=first_identifiers,
            batch_size=batch_size,
        )
    )
