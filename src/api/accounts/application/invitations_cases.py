from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import (
    AccountChange,
    AccountContext,
    AccountEffect,
    AccountResponse,
    BillingPermissions,
    BillingPermissionsPayload,
    ClinicalDocumentPermissions,
    ClinicalDocumentPermissionsPayload,
    ClinicalPermissions,
    ClinicalPermissionsPayload,
    CreateInvitationPayload,
    InventoryPermissions,
    InventoryPermissionsPayload,
    InvitationAcceptanceResult,
    InvitationQuery,
    InvitationResponse,
    MemberBillingPermissionsResponse,
    MemberClinicalDocumentPermissionsResponse,
    MemberClinicalPermissionsResponse,
    MemberInventoryPermissionsResponse,
    MemberResponse,
    MembershipStatusPayload,
    normalize_inventory_permissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.accounts.domain.policies import (
    billing_permission_values,
    clinical_document_permission_values,
    clinical_permission_values,
    inventory_permission_values,
    scope_changes,
)
from src.api.accounts.repository.dao import (
    dao_account_devices,
    dao_accounts,
    dao_invitations,
    dao_memberships,
)
from src.api.authorization.application.authorization_cases import (
    authenticate,
    identified_users,
)
from src.api.authorization.domain.errors import AccessDenied
from src.api.subscriptions.application.seat_cases import ensure_seat_available
from src.core import Err, Ok, Result
from src.core.db import transaction
from src.core.schema import BaseModel, PaginatedResponse
from src.core.utils.utils import Empty

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def invitation_view(
    row, now, *, account_display_name: str | None = None
) -> InvitationResponse:
    response = InvitationResponse.model_validate(row)

    if account_display_name is not None:
        response.account_display_name = account_display_name

    if response.status == "pending" and response.expires_at <= now:
        response.status = "expired"

    return response


async def invitation_target(db: AsyncSession, actor, invitation_id: UUID):
    row = await dao_invitations.get_by(
        db, where={"id": invitation_id, "invitee_user_id": actor.user_id}
    )

    if row is Empty:
        return Err(AccountObjectNotFound())

    return Ok(row.account_id)


async def invitation_context(
    db: AsyncSession, actor, account_id: UUID, invitation_id: UUID
):
    row = await dao_invitations.get_by(
        db,
        where={"id": invitation_id, "account_id": account_id},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    if row is Empty or row.invitee_user_id != actor.user_id:
        return Err(AccountObjectNotFound())

    account = await dao_accounts.get_for_update(
        db, account_id, execution_options={"populate_existing": True}
    )

    if account is Empty or account.kind != "independent" or account.status != "active":
        return Err(AccessDenied())

    membership = await dao_memberships.get_by(
        db,
        where={"account_id": account_id, "user_id": actor.user_id},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    if row.status == "accepted" and (
        membership is Empty or membership.status != "active"
    ):
        return Err(AccessDenied())

    device = await dao_account_devices.get_by(
        db,
        where={"account_id": account_id, "device_id": actor.device_id},
        for_update="read",
        execution_options={"populate_existing": True},
    )

    if device is not Empty and device.status == "revoked":
        return Err(AccessDenied())

    return Ok(
        AccountContext(
            actor=actor,
            account=AccountResponse.model_validate(account),
            owner=account.owner_user_id == actor.user_id,
            device_status=None if device is Empty else device.status,
        )
    )


async def apply_invitation_operation(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel | None,
    operation_id: UUID,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    now = await dao_accounts.get_server_time(db)

    if action != "AcceptInvitation" and not context.owner:
        return Err(AccessDenied())

    if payload is None:
        return Err(AccountRuleError("VALIDATION_ERROR"))

    if (
        action
        not in (
            "CreateInvitation",
            "SetMembershipStatus",
            "SetMemberClinicalPermissions",
            "SetMemberBillingPermissions",
            "SetMemberClinicalDocumentPermissions",
            "SetMemberInventoryPermissions",
        )
        and payload.model_fields_set
    ):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    if action == "SetMemberBillingPermissions":
        if not isinstance(payload, BillingPermissionsPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if entity_key == context.account.owner_user_id:
            return Err(AccessDenied())

        membership = await dao_memberships.get_by(
            db,
            where={"account_id": context.account.id, "user_id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )

        if membership is Empty:
            return Err(AccountObjectNotFound())

        if membership.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", membership.version))

        data = BillingPermissions(**payload.billing_permissions.model_dump())
        changes = billing_permission_values(data)

        if all(getattr(membership, name) == value for name, value in changes.items()):
            return Err(AccountRuleError("NO_CHANGES", membership.version))

        membership = await dao_memberships.set_billing_permissions(
            db, membership, changes, now
        )
        state = MemberBillingPermissionsResponse(
            user_id=membership.user_id,
            billing_permissions=data,
            membership_version=membership.version,
        )
        users = await identified_users(db, [entity_key])
        member = MemberResponse(
            user_id=entity_key,
            display_name=users[entity_key].display_name,
            role="assistant",
            status=membership.status,
            created_at=membership.date_added,
            updated_at=membership.date_updated,
            version=membership.version,
        )

        return Ok(
            AccountEffect(
                state,
                state.membership_version,
                [AccountChange("membership", str(entity_key), member, member.version)],
                scope_changes(action),
            )
        )

    if action == "SetMemberClinicalDocumentPermissions":
        if not isinstance(payload, ClinicalDocumentPermissionsPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if entity_key == context.account.owner_user_id:
            return Err(AccessDenied())

        membership = await dao_memberships.get_by(
            db,
            where={"account_id": context.account.id, "user_id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )

        if membership is Empty:
            return Err(AccountObjectNotFound())

        if membership.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", membership.version))

        data = ClinicalDocumentPermissions(
            **payload.clinical_document_permissions.model_dump()
        )
        changes = clinical_document_permission_values(data)

        if all(getattr(membership, name) == value for name, value in changes.items()):
            return Err(AccountRuleError("NO_CHANGES", membership.version))

        membership = await dao_memberships.set_clinical_document_permissions(
            db, membership, changes, now
        )
        state = MemberClinicalDocumentPermissionsResponse(
            user_id=membership.user_id,
            clinical_document_permissions=data,
            membership_version=membership.version,
        )
        users = await identified_users(db, [entity_key])
        member = MemberResponse(
            user_id=entity_key,
            display_name=users[entity_key].display_name,
            role="assistant",
            status=membership.status,
            created_at=membership.date_added,
            updated_at=membership.date_updated,
            version=membership.version,
        )

        return Ok(
            AccountEffect(
                state,
                state.membership_version,
                [AccountChange("membership", str(entity_key), member, member.version)],
                scope_changes(action),
            )
        )

    if action == "SetMemberInventoryPermissions":
        return await _apply_inventory_permissions(
            db, context, action, entity_key, expected_version, payload, now
        )

    if action == "SetMemberClinicalPermissions":
        if not isinstance(payload, ClinicalPermissionsPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        if entity_key == context.account.owner_user_id:
            return Err(AccessDenied())

        membership = await dao_memberships.get_by(
            db,
            where={"account_id": context.account.id, "user_id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )
        if membership is Empty:
            return Err(AccountObjectNotFound())

        if membership.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", membership.version))

        data = ClinicalPermissions(**payload.clinical_permissions.model_dump())
        changes = clinical_permission_values(data)

        if all(getattr(membership, name) == value for name, value in changes.items()):
            return Err(AccountRuleError("NO_CHANGES", membership.version))

        membership = await dao_memberships.set_clinical_permissions(
            db, membership, changes, now
        )
        state = MemberClinicalPermissionsResponse(
            user_id=membership.user_id,
            clinical_permissions=data,
            membership_version=membership.version,
        )
        users = await identified_users(db, [entity_key])
        member = MemberResponse(
            user_id=entity_key,
            display_name=users[entity_key].display_name,
            role="assistant",
            status=membership.status,
            created_at=membership.date_added,
            updated_at=membership.date_updated,
            version=membership.version,
        )

        return Ok(
            AccountEffect(
                state,
                state.membership_version,
                [AccountChange("membership", str(entity_key), member, member.version)],
                scope_changes(action),
            )
        )

    if action == "SetMembershipStatus":
        if not isinstance(payload, MembershipStatusPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        data = payload

        if entity_key == context.account.owner_user_id:
            return Err(AccessDenied())

        membership = await dao_memberships.get_by(
            db,
            where={"account_id": context.account.id, "user_id": entity_key},
            for_update=True,
            execution_options={"populate_existing": True},
        )

        if membership is Empty:
            return Err(AccountObjectNotFound())

        if membership.version != expected_version:
            return Err(AccountRuleError("VERSION_CONFLICT", membership.version))

        if membership.status == data.status:
            return Err(AccountRuleError("NO_CHANGES", membership.version))

        if data.status == "active":
            # Reactivation occupies a seat again and follows the plan limit (D21).
            seats = await ensure_seat_available(db, context.account.id)

            if isinstance(seats, Err):
                return Err(AccountRuleError("SEAT_LIMIT_REACHED", membership.version))

        users = await identified_users(db, [entity_key])
        membership = await dao_memberships.set_status(
            db, membership, data.status, now, commit=False
        )
        state = MemberResponse(
            user_id=entity_key,
            display_name=users[entity_key].display_name,
            role="assistant",
            status=membership.status,
            created_at=membership.date_added,
            updated_at=membership.date_updated,
            version=membership.version,
        )

        return Ok(
            AccountEffect(
                state,
                state.version,
                [AccountChange("membership", str(entity_key), state, state.version)],
                scope_changes(action),
            )
        )

    if action == "CreateInvitation":
        if not isinstance(payload, CreateInvitationPayload):
            return Err(AccountRuleError("VALIDATION_ERROR"))

        data = payload
        existing = await dao_invitations.get(db, entity_key)

        if existing is not Empty and existing.account_id != context.account.id:
            return Err(AccountObjectNotFound())

        if expected_version != 0 or existing is not Empty:
            return Err(
                AccountRuleError(
                    "VERSION_CONFLICT", None if existing is Empty else existing.version
                )
            )

        users = await identified_users(db, [data.invitee_user_id])

        if data.invitee_user_id not in users:
            return Err(AccountObjectNotFound())

        if data.invitee_user_id == context.account.owner_user_id:
            return Err(AccountRuleError("NO_CHANGES"))

        invitation = await dao_invitations.create(
            db,
            commit=False,
            obj_in={
                "id": entity_key,
                "account_id": context.account.id,
                "invitee_user_id": data.invitee_user_id,
                "created_by_user_id": context.actor.user_id,
                "date_added": now,
                "date_updated": now,
                "expires_at": now + timedelta(hours=72),
                "accepted_at": None,
                "accepted_operation_id": None,
            },
        )
        state = invitation_view(invitation, now)

        return Ok(
            AccountEffect(
                state,
                state.version,
                [AccountChange("invitation", str(entity_key), state, state.version)],
                False,
            )
        )

    invitation = await dao_invitations.get_by(
        db,
        where={"id": entity_key, "account_id": context.account.id},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    if invitation is Empty or (
        action == "AcceptInvitation"
        and invitation.invitee_user_id != context.actor.user_id
    ):
        return Err(AccountObjectNotFound())

    if action == "RevokeInvitation" and invitation.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", invitation.version))

    if invitation.status != "pending" or invitation.expires_at <= now:
        return Err(AccountRuleError("INVALID_STATE_TRANSITION", invitation.version))

    if action == "RevokeInvitation":
        invitation = await dao_invitations.resolve(db, invitation, now, commit=False)
        state = invitation_view(invitation, now)

        return Ok(
            AccountEffect(
                state,
                state.version,
                [AccountChange("invitation", str(entity_key), state, state.version)],
                False,
            )
        )

    membership = await dao_memberships.get_by(
        db,
        where={"account_id": context.account.id, "user_id": context.actor.user_id},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    if membership is not Empty and membership.status == "active":
        return Err(AccountRuleError("NO_CHANGES", membership.version))

    # Accepting occupies a seat; the subscription row lock in the check
    # serializes two acceptances of the last seat (D21, account-subscriptions §8.3).
    seats = await ensure_seat_available(db, context.account.id)

    if isinstance(seats, Err):
        return Err(AccountRuleError("SEAT_LIMIT_REACHED", None))

    if membership is Empty:
        membership = await dao_memberships.create_membership(
            db, context.account.id, context.actor.user_id, now, commit=False
        )
    else:
        membership = await dao_memberships.set_status(
            db, membership, "active", now, commit=False
        )

    users = await identified_users(db, [context.actor.user_id])
    member = MemberResponse(
        user_id=context.actor.user_id,
        display_name=users[context.actor.user_id].display_name,
        role="assistant",
        status="active",
        created_at=membership.date_added,
        updated_at=membership.date_updated,
        version=membership.version,
    )
    invitation = await dao_invitations.resolve(
        db, invitation, now, accepted_operation_id=operation_id, commit=False
    )
    state = InvitationAcceptanceResult(
        operation_id=operation_id,
        status="accepted",
        invitation_id=entity_key,
        account_id=context.account.id,
        membership_version=membership.version,
    )

    return Ok(
        AccountEffect(
            state,
            membership.version,
            [
                AccountChange(
                    "invitation",
                    str(entity_key),
                    invitation_view(invitation, now),
                    invitation.version,
                ),
                AccountChange(
                    "membership", str(context.actor.user_id), member, member.version
                ),
            ],
            scope_changes(action),
        )
    )


async def get_invitations(
    db: AsyncSession,
    credential: str | None,
    query: InvitationQuery,
    account_id: UUID | None = None,
):
    from src.api.accounts.application.accounts_cases import get_account_context

    async with transaction(db):
        account_names: dict[UUID, str] = {}

        if account_id is not None:
            scope = await get_account_context(
                db, credential, account_id, require_device=True
            )

            if isinstance(scope, Err):
                return scope

            if not scope.value.owner or scope.value.account.status != "active":
                return Err(AccessDenied())

            actor = scope.value.actor
            account_names[account_id] = scope.value.account.display_name
        else:
            identity = await authenticate(db, credential)

            if isinstance(identity, Err):
                return identity

            actor = identity.value

        now = await dao_accounts.get_server_time(db)
        rows, total = await dao_invitations.page(
            db,
            now,
            account_id=account_id,
            user_id=actor.user_id if account_id is None else None,
            status=query.status,
            offset=(query.page - 1) * query.shows,
            shows=query.shows,
        )

        if account_id is None and rows:
            accounts, _ = await dao_accounts.get_multi(
                db,
                where={"id": list({row.account_id for row in rows})},
                ordering=[("id", False)],
                shows=None,
                include_total=False,
            )
            account_names = {account.id: account.display_name for account in accounts}

        response = PaginatedResponse[InvitationResponse](
            items=[
                invitation_view(
                    row,
                    now,
                    account_display_name=account_names.get(row.account_id),
                )
                for row in rows
            ],
            total=total,
        )

    return Ok(response)


async def _apply_inventory_permissions(
    db: AsyncSession,
    context: AccountContext,
    action: str,
    entity_key: UUID,
    expected_version: int,
    payload: BaseModel,
    now,
) -> Result[AccountEffect, AccessDenied | AccountObjectNotFound | AccountRuleError]:
    if not isinstance(payload, InventoryPermissionsPayload):
        return Err(AccountRuleError("VALIDATION_ERROR"))

    if entity_key == context.account.owner_user_id:
        return Err(AccessDenied())

    membership = await dao_memberships.get_by(
        db,
        where={"account_id": context.account.id, "user_id": entity_key},
        for_update=True,
        execution_options={"populate_existing": True},
    )

    if membership is Empty:
        return Err(AccountObjectNotFound())

    if membership.version != expected_version:
        return Err(AccountRuleError("VERSION_CONFLICT", membership.version))

    data = normalize_inventory_permissions(
        InventoryPermissions(**payload.inventory_permissions.model_dump())
    )
    changes = inventory_permission_values(data)

    if all(getattr(membership, name) == value for name, value in changes.items()):
        return Err(AccountRuleError("NO_CHANGES", membership.version))

    membership = await dao_memberships.set_inventory_permissions(
        db, membership, changes, now
    )
    state = MemberInventoryPermissionsResponse(
        user_id=membership.user_id,
        inventory_permissions=data,
        membership_version=membership.version,
    )
    users = await identified_users(db, [entity_key])
    member = MemberResponse(
        user_id=entity_key,
        display_name=users[entity_key].display_name,
        role="assistant",
        status=membership.status,
        created_at=membership.date_added,
        updated_at=membership.date_updated,
        version=membership.version,
    )

    return Ok(
        AccountEffect(
            state,
            state.membership_version,
            [AccountChange("membership", str(entity_key), member, member.version)],
            scope_changes(action),
        )
    )
