import unittest

from pydantic import ValidationError

from src.api.accounts.domain.accounts import (
    AccountDetailsPatch,
    AccountPolicyPayload,
    AccountSpecialtyModulesPayload,
    InvitationAcceptRequest,
)


class AccountChangeSchemaTests(unittest.TestCase):
    def test_scope_changes_and_clinical_columns_match_the_existing_contract(self):
        from src.api.accounts.domain.accounts import ClinicalPermissions
        from src.api.accounts.domain.policies import (
            clinical_permission_values,
            operation_policies,
            scope_changes,
        )

        expected = {
            "RegisterAccountDevice",
            "AcceptInvitation",
            "SetAccountStatus",
            "SetMembershipStatus",
            "SetMemberClinicalPermissions",
            "SetMemberBillingPermissions",
            "SetMemberClinicalDocumentPermissions",
            "SetMemberInventoryPermissions",
            "SetMemberPermissions",
            "RevokeAccountDevice",
            "RestoreAccountDevice",
        }
        self.assertEqual(
            {name for name in operation_policies() if scope_changes(name)}, expected
        )
        self.assertFalse(scope_changes("UnknownAction"))
        values = clinical_permission_values(
            ClinicalPermissions(clinical_profile="none", notes="read")
        )
        self.assertEqual(
            set(values),
            {
                name + "_access"
                for name in (
                    "clinical_profile",
                    "conditions",
                    "allergies",
                    "encounters",
                    "notes",
                    "measurements",
                    "immunizations",
                    "antecedents",
                    "declared_medications",
                    "care_plans",
                    "diagnostic_reports",
                    "specialty_templates",
                )
            },
        )
        self.assertEqual(values["clinical_profile_access"], "none")
        self.assertEqual(values["notes_access"], "read")
        self.assertEqual(values["encounters_access"], "read_write")

    def test_patch_distinguishes_absent_and_null_and_rejects_identity_fields(self):
        self.assertEqual(AccountDetailsPatch().model_dump(exclude_unset=True), {})
        for data in (
            {"displayName": None},
            {"timeZone": None},
            {"ownerUserId": "fixture"},
            {"displayName": " "},
            {"locationCountry": "ZZ"},
            {"locationCountry": None},
        ):
            with self.assertRaises(ValidationError):
                AccountDetailsPatch.model_validate(data)

    def test_policy_requires_an_integer_in_the_approved_range(self):
        for value in (True, -1, 1441, "15", None):
            with self.assertRaises(ValidationError):
                AccountPolicyPayload.model_validate({"noShowGraceMinutes": value})
        for invalid in (
            {},
            {"remindersEnabled": None},
            {"reminderIncludeAppointmentLink": None},
            {"remindersEnabled": "true"},
            {"remindersEnabled": 1},
            {"remindersEnabled": False, "reminderIncludeAppointmentLink": True},
        ):
            with self.assertRaises(ValidationError):
                AccountPolicyPayload.model_validate(invalid)

        self.assertEqual(
            AccountPolicyPayload(no_show_grace_minutes=0).no_show_grace_minutes, 0
        )
        partial = AccountPolicyPayload.model_validate(
            {"remindersEnabled": False, "reminderIncludeAppointmentLink": False}
        )
        self.assertEqual(
            partial.model_dump(exclude_unset=True),
            {"reminders_enabled": False, "reminder_include_appointment_link": False},
        )
        full = AccountPolicyPayload.model_validate(
            {
                "noShowGraceMinutes": 20,
                "remindersEnabled": True,
                "reminderIncludeAppointmentLink": False,
            }
        )
        self.assertEqual(
            full.model_dump(exclude_unset=True),
            {
                "no_show_grace_minutes": 20,
                "reminders_enabled": True,
                "reminder_include_appointment_link": False,
            },
        )

    def test_update_account_policy_validates_combined_communications_state(self):
        import asyncio
        from datetime import UTC, datetime
        from unittest.mock import AsyncMock, patch
        from uuid import uuid7

        from src.api.accounts.application.management_cases import (
            apply_management_operation,
        )
        from src.api.accounts.domain.accounts import AccountContext, AccountResponse
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.authorization import AuthenticatedActor
        from src.core import Err, Ok

        account_id = uuid7()
        user_id = uuid7()
        now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

        def make_context(
            *, reminders_enabled: bool, include_link: bool
        ) -> AccountContext:
            account = AccountResponse(
                id=account_id,
                kind="independent",
                owner_user_id=user_id,
                display_name="Fixture",
                time_zone="America/Caracas",
                location_name="Office",
                location_address="Street 1",
                location_country="VE",
                location_state="Lara",
                location_city="Barquisimeto",
                status="active",
                no_show_grace_minutes=15,
                reminders_enabled=reminders_enabled,
                reminder_include_appointment_link=include_link,
                created_at=now,
                updated_at=now,
                version=1,
            )
            actor = AuthenticatedActor(
                user_id=user_id,
                device_id=uuid7(),
                token_id=uuid7(),
            )
            return AccountContext(
                actor=actor, account=account, device_status="active", owner=True
            )

        async def run():
            ctx_on = make_context(reminders_enabled=True, include_link=True)
            res_bad_disable = await apply_management_operation(
                AsyncMock(),
                ctx_on,
                "UpdateAccountPolicy",
                account_id,
                1,
                AccountPolicyPayload.model_validate({"remindersEnabled": False}),
            )
            self.assertEqual(res_bad_disable, Err(AccountRuleError("VALIDATION_ERROR")))

            ctx_off = make_context(reminders_enabled=False, include_link=False)
            res_bad_enable = await apply_management_operation(
                AsyncMock(),
                ctx_off,
                "UpdateAccountPolicy",
                account_id,
                1,
                AccountPolicyPayload.model_validate(
                    {"reminderIncludeAppointmentLink": True}
                ),
            )
            self.assertEqual(res_bad_enable, Err(AccountRuleError("VALIDATION_ERROR")))

            updated_row = ctx_on.account.model_copy(
                update={
                    "reminders_enabled": False,
                    "reminder_include_appointment_link": False,
                    "version": 2,
                }
            )
            with patch(
                "src.api.accounts.application.management_cases.dao_accounts.revise",
                AsyncMock(return_value=updated_row),
            ) as mock_revise:
                res_ok = await apply_management_operation(
                    AsyncMock(),
                    ctx_on,
                    "UpdateAccountPolicy",
                    account_id,
                    1,
                    AccountPolicyPayload.model_validate(
                        {
                            "remindersEnabled": False,
                            "reminderIncludeAppointmentLink": False,
                        }
                    ),
                )
            self.assertIsInstance(res_ok, Ok)
            assert isinstance(res_ok, Ok)
            mock_revise.assert_awaited_once()
            self.assertEqual(res_ok.value.version, 2)
            assert isinstance(res_ok.value.state, AccountResponse)
            self.assertFalse(res_ok.value.state.reminders_enabled)
            self.assertFalse(res_ok.value.state.reminder_include_appointment_link)

        asyncio.run(run())

    def test_invitation_acceptance_does_not_take_claimed_identity(self):
        from uuid import uuid7

        with self.assertRaises(ValidationError):
            InvitationAcceptRequest.model_validate(
                {"operationId": str(uuid7()), "userId": str(uuid7())}
            )

    def test_specialty_modules_payload_validates_catalog_duplicates_and_parents(self):
        from src.api.sync.application.capabilities_cases import get_capabilities

        for valid in (
            [],
            ["dentistry"],
            ["pediatrics", "neonatology"],
            ["pediatric_dentistry"],
            ["pediatrics", "dentistry", "pediatric_dentistry"],
        ):
            payload = AccountSpecialtyModulesPayload.model_validate(
                {"enabledSpecialtyModules": valid}
            )
            self.assertEqual(payload.enabled_specialty_modules, valid)

        for invalid in (
            ["cardiology"],
            ["pediatrics", "pediatrics"],
            ["neonatology"],
            ["adolescent_medicine"],
            ["orthodontics"],
            ["endodontics"],
        ):
            with self.assertRaises(ValidationError):
                AccountSpecialtyModulesPayload.model_validate(
                    {"enabledSpecialtyModules": invalid}
                )

        capabilities = get_capabilities().value
        self.assertIn("UpdateAccountSpecialtyModules", capabilities.operation_catalog)
        self.assertIn("UpdateAccountSpecialtyModules", capabilities.online_only_actions)

    def test_update_account_specialty_modules_owner_version_and_no_changes(self):
        import asyncio
        from datetime import UTC, datetime
        from unittest.mock import AsyncMock, patch
        from uuid import uuid7

        from src.api.accounts.application.management_cases import (
            apply_management_operation,
        )
        from src.api.accounts.domain.accounts import AccountContext, AccountResponse
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.authorization import AuthenticatedActor
        from src.api.authorization.domain.errors import AccessDenied
        from src.core import Err, Ok

        account_id = uuid7()
        user_id = uuid7()
        now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
        account = AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=user_id,
            display_name="Fixture",
            time_zone="America/Caracas",
            location_name="Office",
            location_address="Street 1",
            location_country="VE",
            location_state="Lara",
            location_city="Barquisimeto",
            status="active",
            no_show_grace_minutes=15,
            reminders_enabled=True,
            reminder_include_appointment_link=True,
            enabled_specialty_modules=["pediatrics"],
            created_at=now,
            updated_at=now,
            version=1,
        )
        actor = AuthenticatedActor(user_id=user_id, device_id=uuid7(), token_id=uuid7())
        owner_ctx = AccountContext(
            actor=actor, account=account, device_status="active", owner=True
        )
        assistant_ctx = AccountContext(
            actor=actor, account=account, device_status="active", owner=False
        )
        payload = AccountSpecialtyModulesPayload.model_validate(
            {"enabledSpecialtyModules": ["pediatrics", "neonatology"]}
        )

        async def run():
            res_denied = await apply_management_operation(
                AsyncMock(),
                assistant_ctx,
                "UpdateAccountSpecialtyModules",
                account_id,
                1,
                payload,
            )
            self.assertEqual(res_denied, Err(AccessDenied()))

            res_conflict = await apply_management_operation(
                AsyncMock(),
                owner_ctx,
                "UpdateAccountSpecialtyModules",
                account_id,
                2,
                payload,
            )
            self.assertEqual(res_conflict, Err(AccountRuleError("VERSION_CONFLICT", 1)))

            res_same = await apply_management_operation(
                AsyncMock(),
                owner_ctx,
                "UpdateAccountSpecialtyModules",
                account_id,
                1,
                AccountSpecialtyModulesPayload.model_validate(
                    {"enabledSpecialtyModules": ["pediatrics"]}
                ),
            )
            self.assertEqual(res_same, Err(AccountRuleError("NO_CHANGES", 1)))

            updated_row = account.model_copy(
                update={
                    "enabled_specialty_modules": ["pediatrics", "neonatology"],
                    "version": 2,
                }
            )
            with patch(
                "src.api.accounts.application.management_cases.dao_accounts.revise",
                AsyncMock(return_value=updated_row),
            ):
                res_ok = await apply_management_operation(
                    AsyncMock(),
                    owner_ctx,
                    "UpdateAccountSpecialtyModules",
                    account_id,
                    1,
                    payload,
                )
            self.assertIsInstance(res_ok, Ok)
            assert isinstance(res_ok, Ok)
            self.assertEqual(res_ok.value.version, 2)
            assert isinstance(res_ok.value.state, AccountResponse)
            self.assertEqual(
                res_ok.value.state.enabled_specialty_modules,
                ["pediatrics", "neonatology"],
            )
            self.assertEqual(res_ok.value.changes[0].audience, "members")

        asyncio.run(run())

    def test_member_permissions_payload_validation_and_capabilities(self):
        from src.api.accounts.domain.accounts import MemberPermissionsPayload
        from src.api.sync.application.capabilities_cases import get_capabilities

        for invalid in (
            {},
            {"clinicalPermissions": None},
            {"clinicalPermissions": {}},
            {"clinicalPermissions": {"notes": None}},
            {"inventoryPermissions": None},
            {"inventoryPermissions": {}},
            {"billingPermissions": {}},
            {"clinicalDocumentPermissions": {}},
            {"extraField": {}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                MemberPermissionsPayload.model_validate(invalid)

        partial = MemberPermissionsPayload.model_validate(
            {
                "clinicalPermissions": {"notes": "read"},
                "inventoryPermissions": {"inventoryManage": "granted"},
            }
        )
        self.assertIsNotNone(partial.clinical_permissions)
        self.assertIsNotNone(partial.inventory_permissions)
        self.assertIsNone(partial.clinical_document_permissions)
        self.assertIsNone(partial.billing_permissions)

        capabilities = get_capabilities().value
        for action in (
            "SetMemberPermissions",
            "SetMemberClinicalPermissions",
            "SetMemberClinicalDocumentPermissions",
            "SetMemberInventoryPermissions",
            "SetMemberBillingPermissions",
        ):
            self.assertIn(action, capabilities.operation_catalog)
            self.assertIn(action, capabilities.online_only_actions)

    def test_get_member_permissions_and_set_member_permissions_single_version_bump(self):
        import asyncio
        from datetime import UTC, datetime
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from uuid import uuid7

        from src.api.accounts.application.invitations_cases import (
            apply_invitation_operation,
        )
        from src.api.accounts.application.management_cases import get_member_permissions
        from src.api.accounts.domain.accounts import (
            AccountContext,
            AccountResponse,
            MemberPermissionsPayload,
            MemberPermissionsResponse,
        )
        from src.api.accounts.domain.errors import (
            AccountObjectNotFound,
            AccountRuleError,
        )
        from src.api.authorization.domain.authorization import AuthenticatedActor
        from src.api.authorization.domain.errors import AccessDenied
        from src.api.sync.application.operations_cases import _operation_fingerprint
        from src.api.sync.domain.operations import OperationEnvelope
        from src.core import Err, Ok
        from src.core.utils.utils import Empty

        account_id = uuid7()
        owner_id = uuid7()
        assistant_id = uuid7()
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)

        def make_membership(version: int = 3):
            return SimpleNamespace(
                account_id=account_id,
                user_id=assistant_id,
                status="active",
                version=version,
                date_added=now,
                date_updated=now,
                clinical_profile_access="read_write",
                conditions_access="none",
                allergies_access="none",
                encounters_access="read_write",
                notes_access="read_write",
                measurements_access="read",
                immunizations_access="read_write",
                antecedents_access="read_write",
                declared_medications_access="read_write",
                care_plans_access="read_write",
                diagnostic_reports_access="read_write",
                specialty_templates_access="read_write",
                clinical_documents_read_access="none",
                clinical_documents_draft_access="none",
                inventory_read_access="none",
                inventory_use_access="none",
                inventory_manage_access="none",
                billing_read_access="none",
                billing_charges_access="none",
                billing_review_access="none",
            )

        def make_context(*, owner: bool) -> AccountContext:
            account = AccountResponse(
                id=account_id,
                kind="independent",
                owner_user_id=owner_id,
                display_name="Fixture",
                time_zone="America/Caracas",
                location_name="Office",
                location_address="Street 1",
                location_country="VE",
                location_state="Lara",
                location_city="Barquisimeto",
                status="active",
                no_show_grace_minutes=15,
                created_at=now,
                updated_at=now,
                version=1,
            )
            actor = AuthenticatedActor(
                user_id=owner_id if owner else assistant_id,
                device_id=uuid7(),
                token_id=uuid7(),
            )
            return AccountContext(
                actor=actor, account=account, device_status="active", owner=owner
            )

        async def run():
            owner_ctx = make_context(owner=True)
            assistant_ctx = make_context(owner=False)
            row = make_membership(version=3)

            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def fake_tx(_db):
                yield _db

            with (
                patch(
                    "src.api.accounts.application.management_cases.transaction",
                    fake_tx,
                ),
                patch(
                    "src.api.accounts.application.management_cases.get_account_context",
                    AsyncMock(return_value=Ok(owner_ctx)),
                ),
                patch(
                    "src.api.accounts.application.management_cases.dao_memberships.get_by",
                    AsyncMock(return_value=row),
                ),
            ):
                fetched = await get_member_permissions(
                    AsyncMock(), "tok", account_id, assistant_id
                )
            self.assertIsInstance(fetched, Ok)
            assert isinstance(fetched, Ok)
            self.assertIsInstance(fetched.value, MemberPermissionsResponse)
            self.assertEqual(fetched.value.membership_version, 3)
            self.assertEqual(
                fetched.value.clinical_document_permissions.clinical_documents_read,
                "none",
            )

            with (
                patch(
                    "src.api.accounts.application.management_cases.transaction",
                    fake_tx,
                ),
                patch(
                    "src.api.accounts.application.management_cases.get_account_context",
                    AsyncMock(return_value=Ok(assistant_ctx)),
                ),
            ):
                denied_get = await get_member_permissions(
                    AsyncMock(), "tok", account_id, assistant_id
                )
            self.assertEqual(denied_get, Err(AccessDenied()))

            with (
                patch(
                    "src.api.accounts.application.management_cases.transaction",
                    fake_tx,
                ),
                patch(
                    "src.api.accounts.application.management_cases.get_account_context",
                    AsyncMock(return_value=Ok(owner_ctx)),
                ),
                patch(
                    "src.api.accounts.application.management_cases.dao_memberships.get_by",
                    AsyncMock(return_value=Empty),
                ),
            ):
                missing_get = await get_member_permissions(
                    AsyncMock(), "tok", account_id, uuid7()
                )
            self.assertEqual(missing_get, Err(AccountObjectNotFound()))

            # SetMemberPermissions: multi-block partial patch bumps version once and normalizes D44.
            multi_payload = MemberPermissionsPayload.model_validate(
                {
                    "clinicalPermissions": {"notes": "read"},
                    "clinicalDocumentPermissions": {
                        "clinicalDocumentsRead": "granted",
                        "clinicalDocumentsDraft": "granted",
                    },
                    "inventoryPermissions": {"inventoryManage": "granted"},
                    "billingPermissions": {"billingRead": "granted"},
                }
            )
            async def fake_set_permissions(_db, target_row, changes, ts):
                for name, value in changes.items():
                    setattr(target_row, name, value)
                target_row.version += 1
                target_row.date_updated = ts
                return target_row

            with (
                patch(
                    "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                    AsyncMock(return_value=row),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.dao_memberships.set_permissions",
                    AsyncMock(side_effect=fake_set_permissions),
                ) as mock_set,
                patch(
                    "src.api.accounts.application.invitations_cases.identified_users",
                    AsyncMock(
                        return_value={assistant_id: SimpleNamespace(display_name="Ana")}
                    ),
                ),
            ):
                res_ok = await apply_invitation_operation(
                    AsyncMock(),
                    owner_ctx,
                    "SetMemberPermissions",
                    assistant_id,
                    3,
                    multi_payload,
                    uuid7(),
                )
            self.assertIsInstance(res_ok, Ok)
            assert isinstance(res_ok, Ok)
            mock_set.assert_awaited_once()
            self.assertEqual(res_ok.value.version, 4)
            self.assertTrue(res_ok.value.permission_changed)
            self.assertEqual(res_ok.value.changes[0].entity_type, "membership")
            assert isinstance(res_ok.value.state, MemberPermissionsResponse)
            self.assertEqual(res_ok.value.state.clinical_permissions.notes, "read")
            # Omitted clinical fields MUST stay preserved (never reset to read_write!).
            self.assertEqual(res_ok.value.state.clinical_permissions.conditions, "none")
            self.assertEqual(res_ok.value.state.clinical_permissions.allergies, "none")
            self.assertEqual(
                res_ok.value.state.clinical_permissions.measurements, "read"
            )
            self.assertEqual(
                res_ok.value.state.clinical_document_permissions.clinical_documents_draft,
                "granted",
            )
            # D44 normalization: inventoryManage=granted enforces read+use=granted.
            self.assertEqual(
                res_ok.value.state.inventory_permissions.inventory_read, "granted"
            )
            self.assertEqual(
                res_ok.value.state.inventory_permissions.inventory_use, "granted"
            )
            self.assertEqual(
                res_ok.value.state.billing_permissions.billing_read, "granted"
            )

            # Re-sending normalized-equivalent inventory payload yields NO_CHANGES,
            # and trying to clear inventoryRead while inventoryManage=granted stays NO_CHANGES.
            with (
                patch(
                    "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                    AsyncMock(return_value=row),
                ),
            ):
                res_noop = await apply_invitation_operation(
                    AsyncMock(),
                    owner_ctx,
                    "SetMemberPermissions",
                    assistant_id,
                    4,
                    MemberPermissionsPayload.model_validate(
                        {"inventoryPermissions": {"inventoryManage": "granted"}}
                    ),
                    uuid7(),
                )
                self.assertEqual(res_noop, Err(AccountRuleError("NO_CHANGES", 4)))

                res_read_noop = await apply_invitation_operation(
                    AsyncMock(),
                    owner_ctx,
                    "SetMemberPermissions",
                    assistant_id,
                    4,
                    MemberPermissionsPayload.model_validate(
                        {"inventoryPermissions": {"inventoryRead": "none"}}
                    ),
                    uuid7(),
                )
                self.assertEqual(res_read_noop, Err(AccountRuleError("NO_CHANGES", 4)))

                res_conflict = await apply_invitation_operation(
                    AsyncMock(),
                    owner_ctx,
                    "SetMemberPermissions",
                    assistant_id,
                    3,
                    MemberPermissionsPayload.model_validate(
                        {"billingPermissions": {"billingCharges": "granted"}}
                    ),
                    uuid7(),
                )
                self.assertEqual(
                    res_conflict, Err(AccountRuleError("VERSION_CONFLICT", 4))
                )

                res_self = await apply_invitation_operation(
                    AsyncMock(),
                    owner_ctx,
                    "SetMemberPermissions",
                    owner_id,
                    1,
                    MemberPermissionsPayload.model_validate(
                        {"billingPermissions": {"billingRead": "granted"}}
                    ),
                    uuid7(),
                )
                self.assertEqual(res_self, Err(AccessDenied()))

                res_assistant = await apply_invitation_operation(
                    AsyncMock(),
                    assistant_ctx,
                    "SetMemberPermissions",
                    assistant_id,
                    4,
                    MemberPermissionsPayload.model_validate(
                        {"billingPermissions": {"billingRead": "granted"}}
                    ),
                    uuid7(),
                )
                self.assertEqual(res_assistant, Err(AccessDenied()))

            # Partial inventory downgrade preserves omitted read/use fields.
            with (
                patch(
                    "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                    AsyncMock(return_value=row),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.dao_memberships.set_permissions",
                    AsyncMock(side_effect=fake_set_permissions),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.identified_users",
                    AsyncMock(
                        return_value={assistant_id: SimpleNamespace(display_name="Ana")}
                    ),
                ),
            ):
                res_downgrade = await apply_invitation_operation(
                    AsyncMock(),
                    owner_ctx,
                    "SetMemberPermissions",
                    assistant_id,
                    4,
                    MemberPermissionsPayload.model_validate(
                        {"inventoryPermissions": {"inventoryManage": "none"}}
                    ),
                    uuid7(),
                )
            self.assertIsInstance(res_downgrade, Ok)
            assert isinstance(res_downgrade, Ok)
            assert isinstance(res_downgrade.value.state, MemberPermissionsResponse)
            self.assertEqual(
                res_downgrade.value.state.inventory_permissions.inventory_manage, "none"
            )
            self.assertEqual(
                res_downgrade.value.state.inventory_permissions.inventory_use, "granted"
            )
            self.assertEqual(
                res_downgrade.value.state.inventory_permissions.inventory_read,
                "granted",
            )

            # Composite entityKey is rejected with VALIDATION_ERROR in accept_operation.
            from src.api.sync.application.operations_cases import accept_operation

            @asynccontextmanager
            async def _fake_tx(_db):
                yield _db

            with (
                patch("src.api.sync.application.operations_cases.transaction", _fake_tx),
                patch(
                    "src.api.sync.application.operations_cases.authorized_context",
                    AsyncMock(return_value=Ok((owner_ctx, SimpleNamespace()))),
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_receipts.get_by",
                    AsyncMock(return_value=Empty),
                ),
            ):
                bad_key_res = await accept_operation(
                    AsyncMock(),
                    "tok",
                    account_id,
                    OperationEnvelope(
                        operation_id=uuid7(),
                        contract_version=1,
                        action="SetMemberPermissions",
                        entity_key={
                            "patientId": uuid7(),
                            "contactPersonId": uuid7(),
                        },
                        expected_version=5,
                        payload={"billingPermissions": {"billingRead": "granted"}},
                    ),
                    uuid7(),
                )
            self.assertEqual(bad_key_res, Err(AccountRuleError("VALIDATION_ERROR")))

            # Partial fingerprint excludes unset blocks and distinguishes omitted vs explicit defaults.
            op_id = uuid7()
            env_a = OperationEnvelope(
                operation_id=op_id,
                contract_version=1,
                action="SetMemberPermissions",
                entity_key=assistant_id,
                expected_version=5,
                payload={"billingPermissions": {"billingRead": "granted"}},
            )
            env_b = OperationEnvelope(
                operation_id=op_id,
                contract_version=1,
                action="SetMemberPermissions",
                entity_key=assistant_id,
                expected_version=5,
                payload={
                    "billingPermissions": {
                        "billingRead": "granted",
                        "billingCharges": "none",
                    },
                },
            )
            fp_a1 = _operation_fingerprint(env_a, env_a.validated_payload())
            fp_a2 = _operation_fingerprint(env_a, env_a.validated_payload())
            fp_b = _operation_fingerprint(env_b, env_b.validated_payload())
            self.assertEqual(fp_a1, fp_a2)
            self.assertNotEqual(fp_a1, fp_b)

        asyncio.run(run())
