from __future__ import annotations

import hmac
from typing import TYPE_CHECKING
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import (
    AccessResponse,
    AccountContext,
    AccountDetails,
    AccountDeviceResponse,
    AccountResponse,
    AccountSummary,
    BillingPermissions,
    BootstrapPracticeInput,
    ClinicalDocumentPermissions,
    ClinicalPermissions,
    ClinicalSection,
    CreatePracticeRequest,
    InventoryPermissions,
    MeResponse,
    PracticeCreated,
    ProfessionalResponse,
)
from src.api.accounts.domain.errors import (
    AccountNotFound,
    DeviceAlreadyRegistered,
    DeviceVersionConflict,
    PracticeAlreadyExists,
    ProfessionalNotFound,
    UnknownTimeZone,
)
from src.api.accounts.domain.policies import (
    catalog_clinical_sections,
    clinical_level_allows,
    published_actions,
)
from src.api.accounts.repository.dao import (
    dao_account_devices,
    dao_account_professionals,
    dao_accounts,
    dao_memberships,
    dao_professionals,
)
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.application.authorization_cases import (
    authenticate,
    ensure_identity,
    get_identity,
    get_own_device,
)
from src.api.authorization.domain.authorization import (
    AuthenticatedActor,
    ExternalIdentity,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.sync.application.sync_cases import create_head, get_permission_epoch
from src.core import Err, Ok, Result
from src.core.db import is_bound_session, transaction
from src.core.schema import PageQuery, PaginatedResponse
from src.core.services.device_tokens import parse_token
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def _create_independent_practice(
    db: AsyncSession,
    *,
    owner_user_id: UUID,
    details: dict[str, object],
    professional_name: str,
    enabled_specialty_modules: list[str] | None = None,
    now,
) -> Result[tuple, AccessDenied | PracticeAlreadyExists | UnknownTimeZone]:
    if not await dao_accounts.is_known_time_zone(db, str(details["time_zone"])):
        return Err(UnknownTimeZone(str(details["time_zone"])))

    existing = await dao_accounts.get_by(
        db,
        where={"owner_user_id": owner_user_id, "kind": "independent"},
    )

    if existing is not Empty:
        return Err(PracticeAlreadyExists(owner_user_id))

    professional = await dao_professionals.get_by(db, where={"user_id": owner_user_id})

    if professional is not Empty and professional.status != "active":
        return Err(AccessDenied())

    account_payload: dict[str, object] = {
        **details,
        "id": uuid7(),
        "kind": "independent",
        "owner_user_id": owner_user_id,
        "date_added": now,
        "date_updated": now,
    }
    if enabled_specialty_modules is not None:
        account_payload["enabled_specialty_modules"] = enabled_specialty_modules

    account = await dao_accounts.create(db, commit=False, obj_in=account_payload)
    await dao_memberships.create_membership(
        db, account.id, owner_user_id, now, commit=False
    )

    if professional is Empty:
        professional = await dao_professionals.create(
            db,
            commit=False,
            obj_in={
                "id": uuid7(),
                "user_id": owner_user_id,
                "public_name": professional_name,
                "date_added": now,
                "date_updated": now,
            },
        )
    await dao_account_professionals.link(
        db,
        account.id,
        professional.id,
        owner_user_id,
        now,
        commit=False,
    )
    await create_head(db, account.id, now)

    return Ok((account, professional))


class _AbortBootstrap(Exception):
    def __init__(
        self, error: AccessDenied | PracticeAlreadyExists | UnknownTimeZone
    ) -> None:
        super().__init__(type(error).__name__)
        self.error = error


async def bootstrap_practice(
    db: AsyncSession,
    obj_in: BootstrapPracticeInput,
) -> Result[PracticeCreated, AccessDenied | PracticeAlreadyExists | UnknownTimeZone]:
    try:
        async with transaction(db):
            if not await dao_accounts.can_bootstrap(db):
                return Err(AccessDenied())

            if not await dao_accounts.is_known_time_zone(db, obj_in.time_zone):
                return Err(UnknownTimeZone(obj_in.time_zone))

            now = await dao_accounts.get_server_time(db)
            identity = ExternalIdentity(
                obj_in.owner_issuer, obj_in.owner_subject, obj_in.owner_name
            )
            result = await ensure_identity(db, identity, now)

            match result:
                case Ok(user):
                    pass
                case Err(error):
                    raise _AbortBootstrap(error)

            details = obj_in.model_dump(include=set(AccountDetails.model_fields))
            practice_result = await _create_independent_practice(
                db,
                owner_user_id=user.id,
                details=details,
                professional_name=obj_in.professional_name,
                now=now,
            )

            match practice_result:
                case Ok((account, professional)):
                    pass
                case Err(error):
                    raise _AbortBootstrap(error)

            await record_control(
                db,
                ControlAudit(
                    account_id=account.id,
                    operator_ref="administrative-create-practice",
                    action="CreatePractice",
                    object_type="account",
                    object_key=str(account.id),
                    outcome="accepted",
                    correlation_id=uuid7(),
                    occurred_at=now,
                ),
            )
            created = PracticeCreated(
                user_id=user.id,
                account_id=account.id,
                professional_id=professional.id,
            )
    except _AbortBootstrap as aborted:
        return Err(aborted.error)

    return Ok(created)


async def create_own_practice(
    db: AsyncSession,
    credential: str | None,
    obj_in: CreatePracticeRequest,
    correlation_id: UUID | None = None,
) -> Result[
    AccountResponse,
    InvalidCredential | AccessDenied | PracticeAlreadyExists | UnknownTimeZone,
]:
    """Self-service creation of the authenticated user's single independent practice."""
    async with transaction(db):
        auth = await authenticate(db, credential, lock_for_update=True)

        match auth:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

        now = await dao_accounts.get_server_time(db)
        details = obj_in.model_dump(include=set(AccountDetails.model_fields))
        practice_result = await _create_independent_practice(
            db,
            owner_user_id=actor.user_id,
            details=details,
            professional_name=obj_in.professional_name,
            enabled_specialty_modules=list(obj_in.enabled_specialty_modules),
            now=now,
        )

        match practice_result:
            case Ok((account, _)):
                pass
            case Err(error):
                return Err(error)

        await record_control(
            db,
            ControlAudit(
                account_id=account.id,
                actor_user_id=actor.user_id,
                actor_device_id=actor.device_id,
                action="CreatePractice",
                object_type="account",
                object_key=str(account.id),
                outcome="accepted",
                correlation_id=correlation_id or uuid7(),
                occurred_at=now,
            ),
        )
        response = AccountResponse.model_validate(account)

    return Ok(response)


async def account_page(
    db: AsyncSession,
    actor: AuthenticatedActor,
    query: PageQuery,
) -> PaginatedResponse[AccountSummary]:
    accounts, total = await dao_accounts.get_visible(
        db,
        actor.user_id,
        offset=(query.page - 1) * query.shows,
        shows=query.shows,
    )

    return PaginatedResponse[AccountSummary](
        items=[
            AccountSummary(
                id=account.id,
                display_name=account.display_name,
                status=account.status,
                role="owner" if account.owner_user_id == actor.user_id else "assistant",
            )
            for account in accounts
        ],
        total=total,
    )


async def get_accounts(
    db: AsyncSession,
    credential: str | None,
    page: int = 1,
    shows: int = 100,
) -> Result[PaginatedResponse[AccountSummary], InvalidCredential]:
    query = PageQuery(page=page, shows=shows)

    async with transaction(db):
        result = await authenticate(db, credential)

        match result:
            case Ok(actor):
                response = await account_page(db, actor, query)
            case Err(error):
                return Err(error)

    return Ok(response)


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_DAO_ACCOUNTS = dao_accounts
_DEFAULT_GET_IDENTITY = get_identity
_DEFAULT_ACCOUNT_PAGE = account_page


def build_account_context_from_row(
    row,
    *,
    require_device: bool,
    fingerprint: bytes,
) -> Result[AccountContext, InvalidCredential | AccessDenied]:
    if (
        not hmac.compare_digest(row["secret_hash"], fingerprint)
        or row["user_status"] != "active"
        or row["global_device_status"] != "active"
        or row["revoked_at"] is not None
    ):
        return Err(InvalidCredential())

    actor = AuthenticatedActor(row["user_id"], row["device_id"], row["token_id"])
    owner = row["owner_user_id"] == actor.user_id

    if row["account_status"] != "active" and not owner:
        return Err(AccessDenied())

    device_status = row["device_access_status"]
    if require_device and (device_status is None or device_status != "active"):
        return Err(AccessDenied())

    return Ok(
        AccountContext(
            actor=actor,
            account=AccountResponse(
                id=row["account_id"],
                kind=row["kind"],
                owner_user_id=row["owner_user_id"],
                display_name=row["display_name"],
                time_zone=row["time_zone"],
                location_name=row["location_name"],
                location_address=row["location_address"],
                location_country=row["location_country"],
                location_state=row["location_state"],
                location_city=row["location_city"],
                status=row["account_status"],
                no_show_grace_minutes=row["no_show_grace_minutes"],
                reminders_enabled=row["reminders_enabled"],
                reminder_include_appointment_link=row[
                    "reminder_include_appointment_link"
                ],
                enabled_specialty_modules=list(row["enabled_specialty_modules"] or []),
                created_at=row["account_created_at"],
                updated_at=row["account_updated_at"],
                version=row["account_version"],
            ),
            device_status=device_status,
            owner=owner,
            clinical_permissions=ClinicalPermissions(
                clinical_profile=row["clinical_profile_access"],
                conditions=row["conditions_access"],
                allergies=row["allergies_access"],
                encounters=row["encounters_access"],
                notes=row["notes_access"],
                measurements=row["measurements_access"],
                immunizations=row["immunizations_access"],
                antecedents=row["antecedents_access"],
                declared_medications=row["declared_medications_access"],
                care_plans=row["care_plans_access"],
                diagnostic_reports=row["diagnostic_reports_access"],
                specialty_templates=row["specialty_templates_access"],
            ),
            billing_permissions=BillingPermissions(
                billing_read=row["billing_read_access"],
                billing_charges=row["billing_charges_access"],
                billing_review=row["billing_review_access"],
            ),
            clinical_document_permissions=ClinicalDocumentPermissions(
                clinical_documents_read=row["clinical_documents_read_access"],
                clinical_documents_draft=row["clinical_documents_draft_access"],
            ),
            inventory_permissions=InventoryPermissions(
                inventory_read=row["inventory_read_access"],
                inventory_use=row["inventory_use_access"],
                inventory_manage=row["inventory_manage_access"],
            ),
        )
    )


async def get_me(
    db: AsyncSession, credential: str | None
) -> Result[MeResponse, InvalidCredential]:
    async with transaction(db):
        if (
            credential
            and is_bound_session(db)
            and authenticate is _DEFAULT_AUTHENTICATE
            and get_identity is _DEFAULT_GET_IDENTITY
            and account_page is _DEFAULT_ACCOUNT_PAGE
            and dao_accounts is _DEFAULT_DAO_ACCOUNTS
        ):
            parsed = parse_token(credential)
            if parsed is None:
                return Err(InvalidCredential())
            token_id, fingerprint = parsed
            fused = await dao_accounts.get_me_user_and_accounts(
                db, token_id, offset=0, shows=100
            )
            if fused is not Empty:
                first, accounts, total = fused
                if (
                    not hmac.compare_digest(first["secret_hash"], fingerprint)
                    or first["user_status"] != "active"
                    or first["global_device_status"] != "active"
                    or first["revoked_at"] is not None
                ):
                    return Err(InvalidCredential())
                user_id = first["user_id"]
                return Ok(
                    MeResponse(
                        user_id=user_id,
                        display_name=first["user_display_name"],
                        status=first["user_status"],
                        oidc_issuer=first["oidc_issuer"],
                        oidc_subject=first["oidc_subject"],
                        accounts=PaginatedResponse[AccountSummary](
                            items=[
                                AccountSummary(
                                    id=row["account_id"],
                                    display_name=row["account_display_name"],
                                    status=row["account_status"],
                                    role="owner"
                                    if row["owner_user_id"] == user_id
                                    else "assistant",
                                )
                                for row in accounts
                            ],
                            total=total,
                        ),
                    )
                )

        result = await authenticate(db, credential)

        match result:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

        identity = await get_identity(db, actor)

        match identity:
            case Ok(user):
                pass
            case Err(error):
                return Err(error)

        accounts = await account_page(db, actor, PageQuery())
        response = MeResponse(
            user_id=user.id,
            display_name=user.display_name,
            status=user.status,
            oidc_issuer=user.oidc_issuer,
            oidc_subject=user.oidc_subject,
            accounts=accounts,
        )

    return Ok(response)


async def count_active_members(db: AsyncSession, account_id: UUID) -> int:
    """Active memberships are the seat unit (account-subscriptions.md §8.1, D21)."""
    return await dao_memberships.count_active(db, account_id)


async def active_member_counts_by_account(db: AsyncSession) -> dict[UUID, int]:
    return await dao_memberships.active_counts_by_account(db)


async def get_account_context(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    require_device: bool,
) -> Result[AccountContext, InvalidCredential | AccountNotFound | AccessDenied]:
    """Join the caller's transaction so membership and device locks cover its read."""
    if (
        credential
        and is_bound_session(db)
        and authenticate is _DEFAULT_AUTHENTICATE
        and account_context is _DEFAULT_ACCOUNT_CONTEXT
        and dao_accounts is _DEFAULT_DAO_ACCOUNTS
    ):
        parsed = parse_token(credential)
        if parsed is None:
            return Err(InvalidCredential())
        token_id, fingerprint = parsed
        row = await dao_accounts.get_authenticated_context(
            db, token_id, account_id, require_device=require_device
        )
        if row is not Empty:
            return build_account_context_from_row(
                row, require_device=require_device, fingerprint=fingerprint
            )

    result = await authenticate(db, credential)

    match result:
        case Ok(actor):
            pass
        case Err(error):
            return Err(error)

    return await account_context(db, actor, account_id, require_device)


async def account_context(
    db: AsyncSession,
    actor: AuthenticatedActor,
    account_id: UUID,
    require_device: bool,
) -> Result[AccountContext, AccountNotFound | AccessDenied]:
    """Read current account permissions inside the caller's transaction."""
    if require_device:
        joined = await dao_accounts.get_for_member_with_device(
            db, actor.user_id, account_id, actor.device_id
        )
        if joined is not Empty:
            account, membership, registered = joined
        else:
            row = await dao_accounts.get_for_member(db, actor.user_id, account_id)
            if row is Empty:
                return Err(AccountNotFound(account_id))
            account, _ = row
            return Err(AccessDenied())
    else:
        row = await dao_accounts.get_for_member(db, actor.user_id, account_id)

        if row is Empty:
            return Err(AccountNotFound(account_id))

        account, membership = row
        registered = await dao_account_devices.get_by(
            db,
            where={"account_id": account.id, "device_id": actor.device_id},
            for_update="read",
            execution_options={"populate_existing": True},
        )

    owner = account.owner_user_id == actor.user_id

    if account.status != "active" and not owner:
        return Err(AccessDenied())

    if require_device and (registered is Empty or registered.status != "active"):
        return Err(AccessDenied())

    return Ok(
        AccountContext(
            actor=actor,
            account=AccountResponse.model_validate(account),
            device_status=None if registered is Empty else registered.status,
            owner=owner,
            clinical_permissions=ClinicalPermissions(
                clinical_profile=membership.clinical_profile_access,
                conditions=membership.conditions_access,
                allergies=membership.allergies_access,
                encounters=membership.encounters_access,
                notes=membership.notes_access,
                measurements=membership.measurements_access,
                immunizations=membership.immunizations_access,
                antecedents=membership.antecedents_access,
                declared_medications=membership.declared_medications_access,
                care_plans=membership.care_plans_access,
                diagnostic_reports=membership.diagnostic_reports_access,
                specialty_templates=membership.specialty_templates_access,
            ),
            billing_permissions=BillingPermissions(
                billing_read=membership.billing_read_access,
                billing_charges=membership.billing_charges_access,
                billing_review=membership.billing_review_access,
            ),
            clinical_document_permissions=ClinicalDocumentPermissions(
                clinical_documents_read=membership.clinical_documents_read_access,
                clinical_documents_draft=membership.clinical_documents_draft_access,
            ),
            inventory_permissions=InventoryPermissions(
                inventory_read=membership.inventory_read_access,
                inventory_use=membership.inventory_use_access,
                inventory_manage=membership.inventory_manage_access,
            ),
        )
    )


_DEFAULT_ACCOUNT_CONTEXT = account_context


async def register_own_device(
    db: AsyncSession,
    context: AccountContext,
    device_id: UUID,
    expected_version: int,
) -> Result[
    AccountDeviceResponse,
    AccessDenied | InvalidCredential | DeviceVersionConflict | DeviceAlreadyRegistered,
]:
    """The operation owns the transaction, identity locks and account control."""
    actor = context.actor

    if device_id != actor.device_id or context.account.status != "active":
        return Err(AccessDenied())

    existing = await dao_account_devices.get_by(
        db,
        where={"account_id": context.account.id, "device_id": device_id},
        for_update="read",
        execution_options={"populate_existing": True},
    )

    if existing is not Empty and existing.status == "revoked":
        return Err(AccessDenied())

    if expected_version != 0:
        return Err(
            DeviceVersionConflict(None if existing is Empty else existing.version)
        )

    if existing is not Empty:
        return Err(DeviceAlreadyRegistered(existing.version))

    device = await get_own_device(db, actor)

    match device:
        case Ok(details):
            pass
        case Err(error):
            return Err(error)

    now = await dao_accounts.get_server_time(db)
    access = await dao_account_devices.register(
        db,
        context.account.id,
        actor.device_id,
        actor.user_id,
        now,
        commit=False,
    )

    return Ok(
        AccountDeviceResponse(
            device_id=access.device_id,
            display_name=details.display_name,
            status=access.status,
            client_version=details.client_version,
            local_schema_version=details.local_schema_version,
            last_seen_at=details.last_seen_at,
            version=access.version,
        )
    )


async def get_account(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
) -> Result[AccountResponse, InvalidCredential | AccountNotFound | AccessDenied]:
    async with transaction(db):
        result = await get_account_context(
            db, credential, account_id, require_device=True
        )

        match result:
            case Ok(context):
                response = context.account
            case Err(error):
                return Err(error)

    return Ok(response)


async def get_access(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
) -> Result[AccessResponse, InvalidCredential | AccountNotFound | AccessDenied]:
    async with transaction(db):
        result = await get_account_context(
            db, credential, account_id, require_device=False
        )

        match result:
            case Ok(context):
                pass
            case Err(error):
                return Err(error)

        state = context.device_status or "registration_required"

        if context.account.status != "active":
            state = "inactive"

        epoch = await get_permission_epoch(db, account_id)
        response = AccessResponse(
            account_id=account_id,
            user_id=context.actor.user_id,
            device_id=context.actor.device_id,
            role="owner" if context.owner else "assistant",
            status=state,
            permission_epoch=epoch.value,
            clinical_permissions=context.clinical_permissions,
            billing_permissions=context.billing_permissions,
            clinical_document_permissions=context.clinical_document_permissions,
            inventory_permissions=context.inventory_permissions,
            allowed_actions=published_actions(context),
        )

    return Ok(response)


async def encounter_participants(
    db: AsyncSession,
    account_id: UUID,
    professional_id: UUID,
    assistant_id: UUID | None,
) -> bool:
    professional = await dao_account_professionals.get_by(
        db, where={"account_id": account_id, "professional_id": professional_id}
    )

    if professional is Empty or professional.status != "active":
        return False

    if assistant_id is None:
        return True

    assistant = await dao_memberships.get_by(
        db,
        where={"account_id": account_id, "user_id": assistant_id},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    return assistant is not Empty and assistant.status == "active"


def readable_clinical_sections(context: AccountContext) -> list[ClinicalSection]:
    return [
        section
        for section in catalog_clinical_sections()
        if clinical_level_allows(context, section, "read")
    ]


async def get_professional(
    db: AsyncSession,
    credential: str | None,
) -> Result[ProfessionalResponse, InvalidCredential | ProfessionalNotFound]:
    async with transaction(db):
        result = await authenticate(db, credential)

        match result:
            case Ok(actor):
                pass
            case Err(error):
                return Err(error)

        professional = await dao_professionals.get_by(
            db, where={"user_id": actor.user_id}
        )

        if professional is Empty:
            return Err(ProfessionalNotFound(actor.user_id))

        response = ProfessionalResponse.model_validate(professional)

    return Ok(response)


async def audit_scope(db: AsyncSession, user_id: UUID, account_id: UUID) -> bool:
    membership = await dao_memberships.get_by(
        db, where={"account_id": account_id, "user_id": user_id}
    )

    return membership is not Empty


async def account_display_name(db: AsyncSession, account_id: UUID) -> str | None:
    """Administrative practice display name for billing receipts (§11.3)."""
    account = await dao_accounts.get(db, account_id)

    return None if account is Empty else account.display_name


async def account_is_active(db: AsyncSession, account_id: UUID) -> bool:
    """True only when the account exists and is active."""
    account = await dao_accounts.get(db, account_id)

    return account is not Empty and account.status == "active"
