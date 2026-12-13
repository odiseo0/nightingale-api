from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core import Err, Ok
from src.core.constants import TZ as CARACAS_TZ

from .config import SeedConfig
from .state import SeedManifest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class PlannedOperation:
    level: int
    actor: Literal["owner", "assistant"]
    action: str
    entity_key: UUID | dict[str, UUID]
    payload: dict[str, Any]
    expected_version: int
    op_key: str
    kind: Literal["operation", "accept_invitation"] = "operation"


class SeedOperationError(RuntimeError):
    def __init__(
        self,
        *,
        level: int,
        op_key: str,
        action: str,
        status: str,
        code: str | None = None,
    ) -> None:
        self.level = level
        self.op_key = op_key
        self.action = action
        self.status = status
        self.code = code
        detail = f"code={code}" if code else "no code"
        super().__init__(
            f"Seed failed at level {level} [{op_key}] ({action}): status={status} ({detail})"
        )


def resolve_timezone(tz_name: str):
    if tz_name == "America/Caracas":
        return CARACAS_TZ
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return CARACAS_TZ


def caracas_utc(
    day: date, hour: int, minute: int, tz_name: str = "America/Caracas"
) -> datetime:
    tz = resolve_timezone(tz_name)
    local_dt = datetime.combine(day, time(hour=hour, minute=minute), tzinfo=tz)
    return local_dt.astimezone(UTC).replace(second=0, microsecond=0)


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(second=0, microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def shift_working_days(
    start: date, delta: int, *, include_saturday: bool = False
) -> date:
    max_weekday = 6 if include_saturday else 5
    current = start
    if delta == 0:
        while current.isoweekday() > max_weekday:
            current += timedelta(days=1)
        return current

    step = 1 if delta > 0 else -1
    remaining = abs(delta)
    while remaining > 0:
        current += timedelta(days=step)
        if current.isoweekday() <= max_weekday:
            remaining -= 1
    return current


@dataclass(frozen=True, slots=True)
class ScheduleDates:
    past_week: date
    past_two: date
    yesterday: date
    busy_day: date
    admin_block_day: date
    future_day_1: date
    exception_day: date
    next_week: date
    vacation_day: date


def compute_schedule_dates(base_date: date) -> ScheduleDates:
    busy_day = shift_working_days(base_date, 0, include_saturday=False)
    return ScheduleDates(
        past_week=shift_working_days(busy_day, -5, include_saturday=False),
        past_two=shift_working_days(busy_day, -2, include_saturday=False),
        yesterday=shift_working_days(busy_day, -1, include_saturday=False),
        busy_day=busy_day,
        admin_block_day=shift_working_days(busy_day, 1, include_saturday=False),
        future_day_1=shift_working_days(busy_day, 3, include_saturday=False),
        exception_day=shift_working_days(busy_day, 5, include_saturday=False),
        next_week=shift_working_days(busy_day, 8, include_saturday=False),
        vacation_day=shift_working_days(busy_day, 10, include_saturday=False),
    )


@dataclass
class SeedContext:
    config: SeedConfig
    manifest: SeedManifest
    base_date: date
    tz_name: str
    account_id: UUID
    professional_id: UUID
    owner_user_id: UUID
    assistant_user_id: UUID
    owner_device_id: UUID
    assistant_device_id: UUID
    dates: ScheduleDates
    planned: list[PlannedOperation] = field(default_factory=list)

    def entity_id(self, key: str) -> UUID:
        return self.manifest.entity_id(key)

    def add_op(
        self,
        *,
        level: int,
        actor: Literal["owner", "assistant"],
        action: str,
        entity_key: UUID | dict[str, UUID],
        payload: dict[str, Any],
        expected_version: int = 0,
        op_key: str,
    ) -> None:
        self.manifest.operation_id(op_key)
        self.planned.append(
            PlannedOperation(
                level=level,
                actor=actor,
                action=action,
                entity_key=entity_key,
                payload=payload,
                expected_version=expected_version,
                op_key=op_key,
                kind="operation",
            )
        )

    def add_accept_invitation(
        self,
        *,
        level: int,
        invitation_id: UUID,
        op_key: str,
    ) -> None:
        self.manifest.operation_id(op_key)
        self.planned.append(
            PlannedOperation(
                level=level,
                actor="assistant",
                action="AcceptInvitation",
                entity_key=invitation_id,
                payload={},
                expected_version=0,
                op_key=op_key,
                kind="accept_invitation",
            )
        )


def validate_planned_operations(
    planned: list[PlannedOperation], manifest: SeedManifest
) -> None:
    from src.api.sync.domain.operations import OperationEnvelope

    for item in planned:
        if item.kind != "operation":
            continue
        envelope = OperationEnvelope.model_validate(
            {
                "operationId": str(manifest.operation_id(item.op_key)),
                "contractVersion": 1,
                "action": item.action,
                "entityKey": (
                    {k: str(v) for k, v in item.entity_key.items()}
                    if isinstance(item.entity_key, dict)
                    else str(item.entity_key)
                ),
                "expectedVersion": item.expected_version,
                "payload": item.payload,
            }
        )
        envelope.validated_payload()


async def execute_live_seed(
    *,
    db_uri: str,
    issuer: str,
    config: SeedConfig,
    manifest: SeedManifest,
    base_date: date,
    target_level: int,
    level_builders: dict[int, Any],
) -> dict[str, Any]:
    os.environ["SQLALCHEMY_DATABASE_URI"] = db_uri

    from src.api.accounts.application.accounts_cases import bootstrap_practice
    from src.api.accounts.domain.accounts import BootstrapPracticeInput
    from src.api.accounts.domain.errors import PracticeAlreadyExists
    from src.api.accounts.repository.dao import dao_accounts, dao_professionals
    from src.api.authorization.domain.authorization import ExternalIdentity
    from src.api.authorization.repository.dao import (
        dao_device_tokens,
        dao_devices,
        dao_users,
    )
    from src.api.sync.application.operations_cases import (
        accept_invitation,
        accept_operation,
    )
    from src.api.sync.domain.operations import OperationEnvelope
    from src.core.db import transaction
    from src.core.db.session import async_session_factory, engine
    from src.core.services.device_tokens import issue_token
    from src.core.utils.utils import Empty

    async def bootstrap_or_load_practice(
        db: AsyncSession, owner_identity: ExternalIdentity
    ) -> tuple[UUID, UUID]:
        payload = BootstrapPracticeInput(
            owner_issuer=owner_identity.issuer,
            owner_subject=owner_identity.subject,
            owner_name=config.owner.name,
            professional_name=config.owner.professional_name,
            display_name=config.practice.display_name,
            time_zone=config.practice.time_zone,
            location_name=config.practice.location_name,
            location_address=config.practice.location_address,
            location_country=config.practice.location_country,
            location_state=config.practice.location_state,
            location_city=config.practice.location_city,
        )
        res = await bootstrap_practice(db, payload)
        match res:
            case Ok(created):
                return created.account_id, created.professional_id
            case Err(PracticeAlreadyExists(user_id=user_id)):
                existing_account = await dao_accounts.get_by(
                    db, where={"owner_user_id": user_id, "kind": "independent"}
                )
                existing_prof = await dao_professionals.get_by(
                    db, where={"user_id": user_id}
                )
                if existing_account is Empty or existing_prof is Empty:
                    raise RuntimeError(
                        "La consulta independiente existe pero no se pudo recuperar"
                    )
                return existing_account.id, existing_prof.id
            case Err(error):
                raise RuntimeError(f"No se pudo crear la consulta: {type(error).__name__}")

    async def provision_seeder_actor(
        db: AsyncSession, role: str, identity: ExternalIdentity
    ) -> tuple[UUID, UUID, str]:
        async with transaction(db):
            now = await dao_users.get_server_time(db)
            user = await dao_users.get_or_create(db, identity, now, commit=False)
            if user.status != "active":
                raise RuntimeError(f"Usuario {role} inactivo en la base de datos")

            device = Empty
            stored_device = manifest.devices.get(role)
            if stored_device is not None:
                candidate = await dao_devices.get_owned_for_update(
                    db, UUID(stored_device), user.id
                )
                if candidate is not Empty and candidate.status == "active":
                    device = candidate

            if device is Empty:
                new_device_id = uuid7()
                device = await dao_devices.create(
                    db,
                    commit=False,
                    obj_in={
                        "id": new_device_id,
                        "user_id": user.id,
                        "display_name": f"Seed CLI ({role})",
                        "client_version": "seed-1.0",
                        "local_schema_version": 1,
                        "date_added": now,
                        "date_updated": now,
                    },
                )
                manifest.devices[role] = str(device.id)

            token_id, secret, fingerprint = issue_token()
            await dao_device_tokens.create(
                db,
                commit=False,
                obj_in={
                    "id": token_id,
                    "device_id": device.id,
                    "user_id": user.id,
                    "secret_hash": fingerprint,
                    "date_added": now,
                },
            )
            return user.id, device.id, secret

    owner_identity = ExternalIdentity(
        issuer=issuer,
        subject=config.owner.subject,
        display_name=config.owner.name,
    )
    assistant_identity = ExternalIdentity(
        issuer=issuer,
        subject=config.assistant.subject,
        display_name=config.assistant.name,
    )

    tokens_by_actor: dict[str, str] = {}
    device_ids_to_revoke: list[UUID] = []
    stats = {"accepted": 0, "duplicate": 0}

    try:
        async with async_session_factory() as db:
            account_id, professional_id = await bootstrap_or_load_practice(
                db, owner_identity
            )
            owner_user_id, owner_device_id, owner_token = await provision_seeder_actor(
                db, "owner", owner_identity
            )
            (
                assistant_user_id,
                assistant_device_id,
                assistant_token,
            ) = await provision_seeder_actor(db, "assistant", assistant_identity)

            tokens_by_actor["owner"] = owner_token
            tokens_by_actor["assistant"] = assistant_token
            device_ids_to_revoke.extend([owner_device_id, assistant_device_id])

            manifest.account_id = str(account_id)
            manifest.professional_id = str(professional_id)
            manifest.owner_user_id = str(owner_user_id)
            manifest.assistant_user_id = str(assistant_user_id)

            ctx = SeedContext(
                config=config,
                manifest=manifest,
                base_date=base_date,
                tz_name=config.practice.time_zone,
                account_id=account_id,
                professional_id=professional_id,
                owner_user_id=owner_user_id,
                assistant_user_id=assistant_user_id,
                owner_device_id=owner_device_id,
                assistant_device_id=assistant_device_id,
                dates=compute_schedule_dates(base_date),
            )
            for lvl in range(0, target_level + 1):
                level_builders[lvl](ctx)

            validate_planned_operations(ctx.planned, manifest)

            for item in ctx.planned:
                token = tokens_by_actor[item.actor]
                op_id = manifest.operation_id(item.op_key)
                corr_id = uuid7()

                if item.kind == "accept_invitation":
                    assert isinstance(item.entity_key, UUID)
                    res = await accept_invitation(
                        db, token, item.entity_key, op_id, corr_id
                    )
                    match res:
                        case Ok(accepted):
                            if accepted.status not in ("accepted", "duplicate"):
                                raise SeedOperationError(
                                    level=item.level,
                                    op_key=item.op_key,
                                    action=item.action,
                                    status=accepted.status,
                                )
                            stats[accepted.status] += 1
                        case Err(error):
                            raise SeedOperationError(
                                level=item.level,
                                op_key=item.op_key,
                                action=item.action,
                                status="error",
                                code=type(error).__name__,
                            )
                    continue

                envelope = OperationEnvelope.model_validate(
                    {
                        "operationId": str(op_id),
                        "contractVersion": 1,
                        "action": item.action,
                        "entityKey": (
                            {k: str(v) for k, v in item.entity_key.items()}
                            if isinstance(item.entity_key, dict)
                            else str(item.entity_key)
                        ),
                        "expectedVersion": item.expected_version,
                        "payload": item.payload,
                    }
                )
                res = await accept_operation(
                    db, token, account_id, envelope, corr_id
                )
                match res:
                    case Ok(op_res):
                        if op_res.status == "accepted":
                            stats["accepted"] += 1
                        elif (
                            op_res.status == "duplicate"
                            and op_res.original_result is not None
                            and op_res.original_result.status == "accepted"
                        ):
                            stats["duplicate"] += 1
                        else:
                            err_code = (
                                op_res.error.code
                                if op_res.error
                                else (
                                    op_res.original_result.error.code
                                    if op_res.original_result
                                    and op_res.original_result.error
                                    else None
                                )
                            )
                            raise SeedOperationError(
                                level=item.level,
                                op_key=item.op_key,
                                action=item.action,
                                status=op_res.status,
                                code=err_code,
                            )
                    case Err(error):
                        raise SeedOperationError(
                            level=item.level,
                            op_key=item.op_key,
                            action=item.action,
                            status="error",
                            code=type(error).__name__,
                        )

            manifest.max_level_applied = max(manifest.max_level_applied, target_level)
    finally:
        if device_ids_to_revoke:
            async with async_session_factory() as db:
                async with transaction(db):
                    now = await dao_users.get_server_time(db)
                    for dev_id in device_ids_to_revoke:
                        await dao_device_tokens.revoke_for_device(
                            db, dev_id, now, commit=False
                        )
        await engine.dispose()

    return {
        "mode": "live",
        "level": target_level,
        "baseDate": base_date.isoformat(),
        "accountId": str(account_id),
        "professionalId": str(professional_id),
        "ownerUserId": str(owner_user_id),
        "assistantUserId": str(assistant_user_id),
        "operations": {
            "total": len(ctx.planned),
            **stats,
        },
    }
