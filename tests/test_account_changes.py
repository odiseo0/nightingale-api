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
