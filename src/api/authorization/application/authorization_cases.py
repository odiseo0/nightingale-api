from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, assert_never
from uuid import UUID, uuid7

from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.domain.authorization import (
    AuthConfigResponse,
    AuthenticatedActor,
    DeviceRegistrationRequest,
    DeviceResponse,
    DeviceTokenIssued,
    ExternalIdentity,
    NativeLoginAuthenticated,
    NativeLoginMfaRequired,
    NativeLoginRequest,
    NativeMfaRequest,
    NativeRegisterRequest,
    UserIdentity,
)
from src.api.authorization.domain.errors import (
    AccessDenied,
    DeviceNotFound,
    IdentityAlreadyExists,
    IdentityProviderUnavailable,
    InvalidCredential,
    RegistrationInputInvalid,
    RegistrationRateLimited,
)
from src.api.authorization.repository.dao import (
    dao_device_tokens,
    dao_devices,
    dao_users,
)
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import PageQuery, PaginatedResponse
from src.core.services import authentik, oidc
from src.core.services.cache import deps as cache_deps
from src.core.services.device_tokens import issue_token, parse_token
from src.core.utils.utils import Empty
from src.settings.oidc_settings import oidc_settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def get_config() -> Result[AuthConfigResponse, IdentityProviderUnavailable]:
    issuer = oidc_settings.effective_issuer
    if not issuer or (
        not oidc_settings.authentik_base_url and not oidc_settings.jwks_uri
    ):
        return Err(IdentityProviderUnavailable())

    return Ok(
        AuthConfigResponse(
            issuer=issuer,
            public_client_id=oidc_settings.public_client_id,
            audience=oidc_settings.audience,
            registration_supported=bool(
                oidc_settings.authentik_base_url and oidc_settings.authentik_api_token
            ),
        )
    )


async def authenticate(
    db: AsyncSession,
    credential: str | None,
    related_device_id: UUID | None = None,
    *,
    lock_for_update: bool = False,
) -> Result[AuthenticatedActor, InvalidCredential]:
    """The caller owns the transaction so identity locks cover its full operation."""
    parsed = parse_token(credential) if credential else None

    if parsed is None:
        return Err(InvalidCredential())

    token_id, fingerprint = parsed

    if not lock_for_update and related_device_id is None:
        row = await dao_device_tokens.get_authenticated_for_share(db, token_id)

        if row is Empty:
            return Err(InvalidCredential())

        token, device, user = row

        if (
            not hmac.compare_digest(token.secret_hash, fingerprint)
            or user.status != "active"
            or device.status != "active"
            or token.revoked_at is not None
        ):
            return Err(InvalidCredential())

        return Ok(AuthenticatedActor(user.id, device.id, token.id))

    token = await dao_device_tokens.get(db, token_id)

    if token is Empty or not hmac.compare_digest(token.secret_hash, fingerprint):
        return Err(InvalidCredential())

    if related_device_id is not None:
        related = await dao_devices.get(db, related_device_id)
        await dao_users.lock_identified(
            db, [token.user_id] + ([] if related is Empty else [related.user_id])
        )

    # Keep the established user -> device -> token lock order. The user lock
    # serializes this user's requests; change it only after testing revocation races.
    user = await dao_users.get_for_update(
        db,
        token.user_id,
        execution_options={"populate_existing": True},
    )
    device = await dao_devices.get_owned_for_update(db, token.device_id, token.user_id)

    if related_device_id is not None and related is not Empty:
        await dao_devices.get_owned_for_update(db, related.id, related.user_id)

    token = await dao_device_tokens.get_for_update(
        db,
        token_id,
        execution_options={"populate_existing": True},
    )

    if (
        user is Empty
        or user.status != "active"
        or device is Empty
        or device.status != "active"
        or token is Empty
        or token.revoked_at is not None
    ):
        return Err(InvalidCredential())

    return Ok(AuthenticatedActor(user.id, device.id, token.id))


async def _issue_device_for_identity(
    db: AsyncSession,
    identity: ExternalIdentity,
    obj_in: DeviceRegistrationRequest,
    correlation_id: UUID | None = None,
) -> Result[tuple[DeviceTokenIssued, str], AccessDenied]:
    async with transaction(db):
        now = await dao_users.get_server_time(db)
        user = await dao_users.get_or_create(db, identity, now, commit=False)

        if user.status != "active":
            return Err(AccessDenied())

        device = await dao_devices.create(
            db,
            commit=False,
            obj_in={
                "id": uuid7(),
                "user_id": user.id,
                "display_name": obj_in.device_name,
                "client_version": obj_in.client_version,
                "local_schema_version": obj_in.local_schema_version,
                "date_added": now,
                "date_updated": now,
            },
        )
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
        issued = DeviceTokenIssued(
            access_token=secret,
            token_id=token_id,
            device_id=device.id,
            user_id=user.id,
            issued_at=now,
        )
        await record_control(
            db,
            ControlAudit(
                actor_user_id=user.id,
                actor_device_id=device.id,
                action="IssueDeviceToken",
                object_type="device",
                object_key=str(device.id),
                outcome="accepted",
                correlation_id=correlation_id or uuid7(),
                occurred_at=now,
            ),
        )

    return Ok((issued, user.display_name))


async def _issue_native_login(
    db: AsyncSession,
    auth: authentik.AuthentikAuthenticated,
    device_request: DeviceRegistrationRequest,
    correlation_id: UUID | None = None,
) -> Result[NativeLoginAuthenticated, AccessDenied]:
    identity = ExternalIdentity(
        issuer=auth.issuer,
        subject=auth.subject,
        display_name=auth.display_name,
    )
    issued_result = await _issue_device_for_identity(
        db, identity, device_request, correlation_id
    )
    match issued_result:
        case Ok((issued, display_name)):
            return Ok(
                NativeLoginAuthenticated(
                    oidc_issuer=auth.issuer,
                    oidc_subject=auth.subject,
                    display_name=display_name,
                    credential=issued,
                )
            )
        case Err(error):
            return Err(error)


async def register_device(
    db: AsyncSession,
    credential: str | None,
    obj_in: DeviceRegistrationRequest,
    correlation_id: UUID | None = None,
) -> Result[
    DeviceTokenIssued, InvalidCredential | IdentityProviderUnavailable | AccessDenied
]:
    if not credential:
        return Err(InvalidCredential())

    # The provider call happens before opening the database transaction.
    result = await oidc.verify_identity(credential)

    match result:
        case Ok(value):
            identity = ExternalIdentity(**value)
        case Err(oidc.OIDCError.INVALID_TOKEN):
            return Err(InvalidCredential())
        case Err(oidc.OIDCError.UNAVAILABLE):
            return Err(IdentityProviderUnavailable())
        case unexpected:
            assert_never(unexpected)

    issued_result = await _issue_device_for_identity(
        db, identity, obj_in, correlation_id
    )
    match issued_result:
        case Ok((issued, _)):
            return Ok(issued)
        case Err(error):
            return Err(error)


async def login_with_credentials(
    db: AsyncSession,
    obj_in: NativeLoginRequest,
    correlation_id: UUID | None = None,
    *,
    schedule_cleanup: Callable[[Callable[[], Awaitable[None]]], None] | None = None,
) -> Result[
    NativeLoginAuthenticated | NativeLoginMfaRequired,
    InvalidCredential | IdentityProviderUnavailable | AccessDenied,
]:
    # Authentik Flow Executor runs outside any database transaction.
    result = await authentik.authenticate_credentials(
        identifier=obj_in.identifier,
        password=obj_in.password,
        target_kind="device",
        metadata={
            "device_name": obj_in.device_name,
            "client_version": obj_in.client_version,
            "local_schema_version": obj_in.local_schema_version,
        },
        schedule_cleanup=schedule_cleanup,
    )

    match result:
        case Ok(authentik.AuthentikAuthenticated() as auth):
            device_request = DeviceRegistrationRequest(
                device_name=obj_in.device_name,
                client_version=obj_in.client_version,
                local_schema_version=obj_in.local_schema_version,
            )
            return await _issue_native_login(db, auth, device_request, correlation_id)
        case Ok(authentik.AuthentikMfaPending() as pending):
            return Ok(
                NativeLoginMfaRequired(
                    challenge_id=pending.challenge_id,
                    methods=list(pending.methods),
                    expires_at=pending.expires_at,
                )
            )
        case Err(authentik.AuthentikError.INVALID_CREDENTIALS):
            return Err(InvalidCredential())
        case Err(authentik.AuthentikError.UNAVAILABLE):
            return Err(IdentityProviderUnavailable())
        case unexpected:
            assert_never(unexpected)


async def _consume_registration_rate_limit(
    client_key: str,
) -> Result[None, RegistrationRateLimited | IdentityProviderUnavailable]:
    limit = oidc_settings.authentik_register_rate_limit
    window = oidc_settings.authentik_register_rate_window_seconds
    now_ts = int(datetime.now(UTC).timestamp())
    bucket = now_ts // window
    remaining_ttl = max(1, window - (now_ts % window))
    client_hash = hashlib.sha256(client_key.encode("utf-8")).hexdigest()[:16]
    key = f"auth:register:rl:{client_hash}:{bucket}"
    cache = cache_deps.get_cache()

    try:
        count = await cache.increment(key, ttl_seconds=remaining_ttl)
        if count > limit:
            return Err(RegistrationRateLimited(retry_after_seconds=remaining_ttl))
    except Exception:  # noqa: BLE001 - fail closed when rate-limit cache is unavailable
        return Err(IdentityProviderUnavailable())

    return Ok(None)


async def register_with_credentials(
    db: AsyncSession,
    obj_in: NativeRegisterRequest,
    correlation_id: UUID | None = None,
    *,
    client_key: str = "global",
) -> Result[
    NativeLoginAuthenticated,
    IdentityAlreadyExists
    | RegistrationInputInvalid
    | RegistrationRateLimited
    | IdentityProviderUnavailable
    | AccessDenied,
]:
    if not oidc_settings.authentik_base_url or not oidc_settings.authentik_api_token:
        return Err(IdentityProviderUnavailable())

    rate_result = await _consume_registration_rate_limit(client_key)
    match rate_result:
        case Ok(None):
            pass
        case Err(error):
            return Err(error)

    # Authentik Admin REST API calls run strictly outside any database transaction.
    result = await authentik.register_user(
        full_name=obj_in.full_name,
        email=obj_in.email,
        username=obj_in.username,
        password=obj_in.password,
    )

    match result:
        case Ok((authentik_pk, auth)):
            device_request = DeviceRegistrationRequest(
                device_name=obj_in.device_name,
                client_version=obj_in.client_version,
                local_schema_version=obj_in.local_schema_version,
            )
            try:
                issued = await _issue_native_login(
                    db, auth, device_request, correlation_id
                )
            except Exception:
                deleted = await authentik.delete_user(authentik_pk)
                if not deleted:
                    logger.warning(
                        "Failed to compensate Authentik user after persistence failure (pk=%d)",
                        authentik_pk,
                    )
                raise

            if isinstance(issued, Err):
                deleted = await authentik.delete_user(authentik_pk)
                if not deleted:
                    logger.warning(
                        "Failed to compensate Authentik user after persistence failure (pk=%d)",
                        authentik_pk,
                    )

            return issued
        case Err(authentik.AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN):
            return Err(IdentityAlreadyExists())
        case Err(authentik.AuthentikRegistrationError.INVALID_INPUT):
            return Err(RegistrationInputInvalid())
        case Err(authentik.AuthentikRegistrationError.UNAVAILABLE):
            return Err(IdentityProviderUnavailable())
        case unexpected:
            assert_never(unexpected)


async def complete_login_mfa(
    db: AsyncSession,
    obj_in: NativeMfaRequest,
    correlation_id: UUID | None = None,
    *,
    schedule_cleanup: Callable[[Callable[[], Awaitable[None]]], None] | None = None,
) -> Result[
    NativeLoginAuthenticated,
    InvalidCredential | IdentityProviderUnavailable | AccessDenied,
]:
    # Complete Authentik MFA challenge before opening any database transaction.
    result = await authentik.complete_mfa(
        challenge_id=obj_in.challenge_id,
        code=obj_in.code,
        expected_target_kind="device",
        schedule_cleanup=schedule_cleanup,
    )

    match result:
        case Ok((auth, metadata)):
            device_name = metadata.get("device_name")
            client_version = metadata.get("client_version")
            local_schema_version = metadata.get("local_schema_version")
            if (
                not isinstance(device_name, str)
                or not isinstance(client_version, str)
                or not isinstance(local_schema_version, int)
                or isinstance(local_schema_version, bool)
            ):
                return Err(InvalidCredential())

            device_request = DeviceRegistrationRequest(
                device_name=device_name,
                client_version=client_version,
                local_schema_version=local_schema_version,
            )
            return await _issue_native_login(db, auth, device_request, correlation_id)
        case Err(authentik.AuthentikError.INVALID_CREDENTIALS):
            return Err(InvalidCredential())
        case Err(authentik.AuthentikError.UNAVAILABLE):
            return Err(IdentityProviderUnavailable())
        case unexpected:
            assert_never(unexpected)


async def rotate_token(
    db: AsyncSession,
    credential: str | None,
    device_id: UUID,
    correlation_id: UUID | None = None,
) -> Result[DeviceTokenIssued, InvalidCredential | AccessDenied]:
    async with transaction(db):
        result = await authenticate(db, credential, lock_for_update=True)

        match result:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

        if actor.device_id != device_id:
            return Err(AccessDenied())

        now = await dao_users.get_server_time(db)
        await dao_device_tokens.update(
            db, actor.token_id, {"revoked_at": now}, commit=False
        )
        token_id, secret, fingerprint = issue_token()
        await dao_device_tokens.create(
            db,
            commit=False,
            obj_in={
                "id": token_id,
                "device_id": actor.device_id,
                "user_id": actor.user_id,
                "secret_hash": fingerprint,
                "date_added": now,
            },
        )
        await dao_device_tokens.update(
            db,
            actor.token_id,
            {"replaced_by_token_id": token_id},
            commit=False,
        )
        issued = DeviceTokenIssued(
            access_token=secret,
            token_id=token_id,
            device_id=actor.device_id,
            user_id=actor.user_id,
            issued_at=now,
        )
        await record_control(
            db,
            ControlAudit(
                actor_user_id=actor.user_id,
                actor_device_id=actor.device_id,
                action="RotateDeviceToken",
                object_type="device",
                object_key=str(device_id),
                outcome="accepted",
                correlation_id=correlation_id or uuid7(),
                occurred_at=now,
            ),
        )

    return Ok(issued)


async def revoke_device(
    db: AsyncSession,
    credential: str | None,
    device_id: UUID,
    correlation_id: UUID | None = None,
) -> Result[None, InvalidCredential | DeviceNotFound]:
    async with transaction(db):
        result = await authenticate(db, credential, lock_for_update=True)

        match result:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

        device = await dao_devices.get_owned_for_update(db, device_id, actor.user_id)

        if device is Empty:
            return Err(DeviceNotFound(device_id))

        if device.status == "revoked":
            return Ok(None)

        now = await dao_users.get_server_time(db)
        await dao_devices.update(
            db,
            device.id,
            {
                "status": "revoked",
                "version": device.version + 1,
                "date_updated": now,
            },
            commit=False,
        )
        await dao_device_tokens.revoke_for_device(db, device.id, now, commit=False)
        await record_control(
            db,
            ControlAudit(
                actor_user_id=actor.user_id,
                actor_device_id=actor.device_id,
                action="RevokeDevice",
                object_type="device",
                object_key=str(device_id),
                outcome="accepted",
                correlation_id=correlation_id or uuid7(),
                occurred_at=now,
            ),
        )

    return Ok(None)


async def ensure_identity(
    db: AsyncSession,
    identity: ExternalIdentity,
    now: datetime,
) -> Result[UserIdentity, AccessDenied]:
    """Join the caller's transaction; identifying a person grants no account access."""
    user = await dao_users.get_or_create(db, identity, now, commit=False)

    if user.status != "active":
        return Err(AccessDenied())

    return Ok(UserIdentity.model_validate(user))


async def get_identity(
    db: AsyncSession,
    actor: AuthenticatedActor,
) -> Result[UserIdentity, InvalidCredential]:
    user = await dao_users.get(
        db,
        actor.user_id,
        for_update="read",
        execution_options={"populate_existing": True},
    )

    if user is Empty or user.status != "active":
        return Err(InvalidCredential())

    return Ok(UserIdentity.model_validate(user))


async def get_devices(
    db: AsyncSession,
    credential: str | None,
    page: int = 1,
    shows: int = 100,
) -> Result[PaginatedResponse[DeviceResponse], InvalidCredential]:
    query = PageQuery(page=page, shows=shows)

    async with transaction(db):
        result = await authenticate(db, credential)

        match result:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

        devices, total = await dao_devices.get_multi(
            db,
            where={"user_id": actor.user_id},
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("id", False)],
        )
        response = PaginatedResponse[DeviceResponse](items=devices, total=total)

    return Ok(response)


async def get_own_device(
    db: AsyncSession,
    actor: AuthenticatedActor,
) -> Result[DeviceResponse, InvalidCredential]:
    device = await dao_devices.get_by(
        db,
        where={"id": actor.device_id, "user_id": actor.user_id},
        for_update="read",
        execution_options={"populate_existing": True},
    )

    if device is Empty or device.status != "active":
        return Err(InvalidCredential())

    return Ok(DeviceResponse.model_validate(device))


async def identified_users(
    db: AsyncSession, user_ids: list[UUID]
) -> dict[UUID, UserIdentity]:
    """Internal lookup for known IDs; callers must first check their scope."""
    users = await dao_users.get_identified(db, user_ids)

    return {user.id: UserIdentity.model_validate(user) for user in users}


async def device_details(db: AsyncSession, device_id: UUID) -> DeviceResponse | None:
    device = await dao_devices.get(db, device_id)

    return None if device is Empty else DeviceResponse.model_validate(device)


async def device_summaries(
    db: AsyncSession, device_ids: list[UUID]
) -> dict[UUID, DeviceResponse]:
    devices = await dao_devices.get_identified(db, device_ids)

    return {device.id: DeviceResponse.model_validate(device) for device in devices}
