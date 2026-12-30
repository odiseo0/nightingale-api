import unittest
from datetime import UTC, datetime
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import (
    AccessResponse,
    AccountDetails,
    AccountResponse,
    BootstrapPracticeInput,
    MeResponse,
    PracticeCreated,
    ProfessionalResponse,
)
from src.core.constants import MAX_PAGE_SIZE
from src.core.schema import BaseModel, PageQuery
from tests import test_foundation as foundation


class AccountSchemaTests(unittest.TestCase):
    def details(self):
        return {
            "displayName": " Fixture Practice ",
            "timeZone": "America/Caracas",
            "locationName": "Fixture Office",
            "locationAddress": "Fictional address",
            "locationState": "Fixture State",
            "locationCity": "Fixture City",
        }

    def test_bootstrap_uses_base_aliases_without_changing_external_identity(self):
        data = BootstrapPracticeInput.model_validate(
            {
                **self.details(),
                "ownerIssuer": "https://fixture.invalid/realm ",
                "ownerSubject": " fixture-subject ",
                "ownerName": " Fixture Owner ",
                "professionalName": " Fixture Professional ",
            }
        )

        self.assertIsInstance(data, BaseModel)
        self.assertEqual(data.display_name, "Fixture Practice")
        self.assertEqual(data.owner_subject, " fixture-subject ")
        self.assertEqual(data.owner_issuer, "https://fixture.invalid/realm ")
        self.assertEqual(data.owner_name, "Fixture Owner")
        self.assertEqual(data.location_country, "VE")
        self.assertIn("ownerSubject", data.model_dump(by_alias=True))

    def test_details_reject_unknown_country_blank_zone_and_injected_fields(self):
        for change in (
            {"locationCountry": "ZZ"},
            {"timeZone": " "},
            {"ownerUserId": str(uuid7())},
            {"displayName": " "},
        ):
            with self.subTest(fields=list(change)), self.assertRaises(ValidationError):
                AccountDetails.model_validate({**self.details(), **change})

    def test_responses_use_the_base_and_explicit_utc_projection(self):
        for schema in (
            AccountResponse,
            ProfessionalResponse,
            AccessResponse,
            MeResponse,
            PracticeCreated,
        ):
            self.assertTrue(issubclass(schema, BaseModel))

        now = datetime(2026, 10, 26, 13, tzinfo=UTC)
        response = ProfessionalResponse(
            id=uuid7(),
            user_id=uuid7(),
            public_name="Fixture",
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        ).model_dump(mode="json", by_alias=True)

        self.assertEqual(response["createdAt"], "2026-10-26T13:00:00Z")
        self.assertNotIn("oidcSubject", response)
        self.assertNotIn("secretHash", response)

    def test_page_parameters_keep_existing_defaults_and_reject_old_cursor_fields(self):
        self.assertEqual(PageQuery().model_dump(), {"page": 1, "shows": 100})
        self.assertEqual(
            PageQuery(page=2, shows=MAX_PAGE_SIZE - 1).shows, MAX_PAGE_SIZE - 1
        )
        self.assertEqual(PageQuery(page=2, shows=MAX_PAGE_SIZE).page, 2)
        for fields in (
            {"page": 0},
            {"shows": 0},
            {"shows": MAX_PAGE_SIZE + 1},
            {"cursor": "old"},
            {"limit": 100},
        ):
            with self.subTest(fields=list(fields)), self.assertRaises(ValidationError):
                PageQuery(**fields)


class AccessMatrixTests(unittest.TestCase):
    run_python = foundation.FoundationTests.run_python
    database_settings = foundation.FoundationTests.database_settings

    def test_roles_account_and_device_states_keep_exact_actions_and_order(self):
        result = self.run_python(
            '''
            import asyncio
            from datetime import UTC, datetime
            from types import SimpleNamespace
            from unittest.mock import AsyncMock, patch
            from uuid import uuid7
            from sqlalchemy.ext.asyncio import AsyncSession
            from src.api.accounts.application import accounts_cases as cases
            from src.api.sync.application.capabilities_cases import get_capabilities
            from src.core import Err, Ok
            from src.core.utils.utils import Empty

            common = """RegisterPatient UpdatePatientProfile SetPatientProfileStatus
                SetPatientCompletion AddPatientIdentifier CreateContactPerson UpdateContactPerson
                SetContactPersonStatus CreatePatientContactRelationship UpdatePatientContactRelationship
                SetPatientContactRelationshipStatus CreateScheduleRule UpdateScheduleRule SetScheduleRuleStatus
                CreateScheduleException UpdateScheduleException SetScheduleExceptionStatus CreateScheduleBlock
                UpdateScheduleBlock SetScheduleBlockStatus CreateAppointment ConfirmAppointment
                RescheduleAppointment CancelAppointment CompleteAppointment MarkAppointmentNoShow
                CheckInAppointment StartAppointmentConsultation CheckOutAppointment""".split()
            clinical = """SetPatientSexAtBirth SetPatientPerinatalProfile CreatePatientCondition UpdatePatientCondition
                InvalidatePatientCondition SetPatientClinicalSectionReview CreatePatientAllergyIntolerance
                UpdatePatientAllergyIntolerance InvalidatePatientAllergyIntolerance SetPatientClinicalSectionReview
                CreatePatientEncounter UpdatePatientEncounter InvalidatePatientEncounter
                AddEncounterDiagnosis UpdateEncounterDiagnosis InvalidateEncounterDiagnosis
                AddPatientEncounterAddendum CreatePatientNote
                UpdatePatientNote InvalidatePatientNote RecordPatientMeasurement CorrectPatientMeasurement
                InvalidatePatientMeasurement RecordPatientImmunization UpdatePatientImmunization
                InvalidatePatientImmunization RecordPediatricDevelopmentAssessment UpdatePediatricDevelopmentAssessment
                InvalidatePediatricDevelopmentAssessment RecordPediatricScreening UpdatePediatricScreening
                InvalidatePediatricScreening RecordPediatricPhysicalExam UpdatePediatricPhysicalExam
                InvalidatePediatricPhysicalExam RecordPediatricAdolescentAssessment
                UpdatePediatricAdolescentAssessment InvalidatePediatricAdolescentAssessment
                CaptureGeneralPhysicalExam UpdateGeneralPhysicalExam InvalidateGeneralPhysicalExam
                CreatePatientAntecedent UpdatePatientAntecedent
                InvalidatePatientAntecedent DeclarePatientMedication UpdatePatientDeclaredMedication
                ReviewPatientDeclaredMedication InvalidatePatientDeclaredMedication CreatePatientCarePlan
                UpdatePatientCarePlan InvalidatePatientCarePlan AddCarePlanGoal UpdateCarePlanGoal
                EvaluateCarePlanGoal InvalidateCarePlanGoal AddCarePlanAction UpdateCarePlanAction
                CompleteCarePlanAction InvalidateCarePlanAction AddCarePlanReview
                InvalidateCarePlanReview CreateDiagnosticReport UpdateDiagnosticReport
                CorrectDiagnosticReport AddDiagnosticReportResult UpdateDiagnosticReportResult
                InvalidateDiagnosticReportResult
                InvalidateReportAttachment CreateSpecialtyTemplate UpdateSpecialtyTemplate
                RetireSpecialtyTemplate CaptureSpecialtyRecord UpdateSpecialtyRecord
                InvalidateSpecialtyRecord RecordDentalFinding UpdateDentalFinding
                ResolveDentalFinding InvalidateDentalFinding AddDentalTreatment UpdateDentalTreatment
                InvalidateDentalTreatment RecordDentalPeriodontalChart UpdateDentalPeriodontalChart
                InvalidateDentalPeriodontalChart RecordDentalSessionNote UpdateDentalSessionNote
                InvalidateDentalSessionNote CreateDentalLabOrder UpdateDentalLabOrder
                InvalidateDentalLabOrder RecordPediatricDentalPreventive UpdatePediatricDentalPreventive
                InvalidatePediatricDentalPreventive""".split()
            owner_actions = """CreateInvitation RevokeInvitation SetMembershipStatus SetMemberClinicalPermissions
                UpdateAccountDetails UpdateAccountPolicy UpdateAccountSpecialtyModules SetAccountStatus RevokeAccountDevice RestoreAccountDevice
                UpdateProfessionalProfile CreateService UpdateService SetServiceStatus SetServicePrice OfferService
                UpdateServiceOffer SetServiceOfferStatus SetServiceOfferPrice RemoveServiceOfferPrice
                CreatePatientCharge CreateAndIssuePatientCharge UpdatePatientCharge IssuePatientCharge CancelPatientCharge
                SetMemberBillingPermissions CreatePrescriptionDraft UpdatePrescriptionDraft
                CreateDiagnosticOrderDraft UpdateDiagnosticOrderDraft CreateInformedConsentDraft
                UpdateInformedConsentDraft CreateParentGuidanceDraft UpdateParentGuidanceDraft
                CreateVaccinationCertificateDraft UpdateVaccinationCertificateDraft
                CreateMedicalLeaveDraft UpdateMedicalLeaveDraft
                CreateMedicalCertificateDraft UpdateMedicalCertificateDraft
                CreateSpecialistReferralDraft UpdateSpecialistReferralDraft
                CreateAndEmitClinicalDocument EmitClinicalDocument SupersedeClinicalDocument VoidClinicalDocument
                ClosePatientEncounter
                SetMemberClinicalDocumentPermissions SetMemberInventoryPermissions SetMemberPermissions
                RecordInventoryUsage SubmitInventoryCycleCount CreateInventoryLocation
                UpdateInventoryLocation SetInventoryLocationStatus CreateInventorySupplier
                UpdateInventorySupplier SetInventorySupplierStatus CreateInventoryItem
                UpdateInventoryItem SetInventoryItemStatus ApplyInventoryTemplate
                RecordInventoryRestockIn RecordInventoryWaste SetInventoryBatchQuarantine
                UpdateInventoryInstrumentStatus CreateInventoryRestockOrder UpdateInventoryRestockOrder
                MarkInventoryRestockOrderSent ReceiveInventoryRestockOrder CancelInventoryRestockOrder""".split()

            async def check():
                account_id, user_id, device_id = [uuid7() for _ in range(3)]
                now = datetime.now(UTC)
                actor = SimpleNamespace(user_id=user_id, device_id=device_id)
                membership = SimpleNamespace(**{name + '_access': 'read_write' for name in
                    ('clinical_profile', 'conditions', 'allergies', 'encounters', 'notes',
                     'measurements', 'immunizations', 'antecedents', 'declared_medications', 'care_plans', 'diagnostic_reports', 'specialty_templates')},
                    **{name + '_access': 'none' for name in
                    ('billing_read', 'billing_charges', 'billing_review',
                     'clinical_documents_read', 'clinical_documents_draft',
                     'inventory_read', 'inventory_use', 'inventory_manage')})
                count = 0
                for owner in (False, True):
                    for account_state in ('active', 'inactive'):
                        for device_state in (None, 'active', 'revoked'):
                            account = SimpleNamespace(id=account_id, kind='independent',
                                owner_user_id=user_id if owner else uuid7(), display_name='Fixture',
                                time_zone='America/Caracas', location_name='Fixture', location_address='Fixture',
                                location_country='VE', location_state='Fixture', location_city='Fixture',
                                status=account_state, no_show_grace_minutes=15,
                                reminders_enabled=True, reminder_include_appointment_link=True,
                                enabled_specialty_modules=[],
                                created_at=now, updated_at=now, version=1)
                            device = Empty if device_state is None else SimpleNamespace(status=device_state)
                            with patch.object(cases, 'authenticate', new=AsyncMock(return_value=Ok(actor))), \
                                patch.object(cases.dao_accounts, 'get_for_member', new=AsyncMock(return_value=(account, membership))), \
                                patch.object(cases.dao_account_devices, 'get_by', new=AsyncMock(return_value=device)), \
                                patch.object(cases, 'get_permission_epoch', new=AsyncMock(return_value=Ok(7))):
                                async with AsyncSession() as db:
                                    response = await cases.get_access(db, None, account_id)
                            count += 1
                            if not owner and account_state == 'inactive':
                                assert isinstance(response, Err), (owner, account_state, device_state)
                                continue
                            assert isinstance(response, Ok)
                            value = response.value
                            state = 'inactive' if account_state == 'inactive' else device_state or 'registration_required'
                            expected = []
                            if state in ('active', 'registration_required'):
                                expected = ['RegisterAccountDevice']
                            if state == 'active':
                                expected += common + clinical + (owner_actions if owner else [])
                            if state == 'inactive' and owner and device_state == 'active':
                                expected = ['SetAccountStatus']
                            assert value.allowed_actions == expected, (owner, account_state, device_state)
                            assert value.status == state and value.permission_epoch == 7
                            assert value.role == ('owner' if owner else 'assistant')
                # One action has two published positions; invitation acceptance uses its own route.
                published = {'RegisterAccountDevice', *common, *clinical, *owner_actions}
                assert published == set(get_capabilities().value.operation_catalog) - {'AcceptInvitation'}
                assert clinical.count('SetPatientClinicalSectionReview') == 2
                return {'states': count}
            print(json.dumps(asyncio.run(check())))
        ''',
            self.database_settings(),
        )
        self.assertEqual(result, {"states": 12})


class InvitationCodeTests(unittest.IsolatedAsyncioTestCase):
    def _make_context(self, *, owner: bool, account_id, owner_id, actor_id, now):
        from src.api.accounts.domain.accounts import AccountContext, AccountResponse
        from src.api.authorization.domain.authorization import AuthenticatedActor

        account = AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=owner_id,
            display_name="Fixture Practice",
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
            user_id=actor_id, device_id=uuid7(), token_id=uuid7()
        )
        return AccountContext(
            actor=actor, account=account, device_status="active", owner=owner
        )

    async def test_code_generation_and_hashing(self):
        from src.api.accounts.application.invitations_cases import (
            hash_invitation_code,
            issue_invitation_code,
        )

        code, digest = issue_invitation_code()
        self.assertTrue(code.startswith("ngi_"))
        self.assertEqual(len(digest), 32)
        self.assertEqual(hash_invitation_code(f"  {code}  "), digest)
        self.assertIsNone(hash_invitation_code("invalid"))
        self.assertIsNone(hash_invitation_code("ngi_short"))

    async def test_create_invitation_code_lifecycle_and_idempotency(self):
        from datetime import timedelta
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.accounts.application.invitations_cases import (
            hash_invitation_code,
            issue_invitation_code_row,
        )
        from src.api.accounts.domain.errors import (
            AccountObjectNotFound,
            AccountRuleError,
        )
        from src.api.authorization.domain.errors import AccessDenied
        from src.core import Err, Ok
        from src.core.utils.utils import Empty

        account_id, owner_id, assistant_id, inv_id = [uuid7() for _ in range(4)]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        owner_ctx = self._make_context(
            owner=True,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=owner_id,
            now=now,
        )
        assistant_ctx = self._make_context(
            owner=False,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=assistant_id,
            now=now,
        )
        stored = {}

        async def fake_create(_db, *, commit, obj_in):
            self.assertFalse(commit)
            row = SimpleNamespace(
                id=obj_in["id"],
                account_id=obj_in["account_id"],
                invitee_user_id=obj_in["invitee_user_id"],
                redeem_token_hash=obj_in["redeem_token_hash"],
                created_by_user_id=obj_in["created_by_user_id"],
                status="pending",
                created_at=obj_in["date_added"],
                updated_at=obj_in["date_updated"],
                expires_at=obj_in["expires_at"],
                accepted_at=None,
                accepted_operation_id=None,
                version=1,
            )
            stored[row.id] = row
            return row

        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def fake_sp(_db):
            yield _db

        with (
            patch(
                "src.api.accounts.application.invitations_cases.savepoint", fake_sp
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get",
                AsyncMock(side_effect=lambda _db, pk, **_kw: stored.get(pk, Empty)),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.create",
                AsyncMock(side_effect=fake_create),
            ),
        ):
            denied = await issue_invitation_code_row(AsyncMock(), assistant_ctx, inv_id)
            self.assertEqual(denied, Err(AccessDenied()))

            created = await issue_invitation_code_row(AsyncMock(), owner_ctx, inv_id)
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            issued, change = created.value
            self.assertFalse(issued.duplicate)
            self.assertIsNotNone(issued.redeem_code)
            assert issued.redeem_code is not None
            self.assertEqual(
                stored[inv_id].redeem_token_hash,
                hash_invitation_code(issued.redeem_code),
            )
            self.assertIsNone(issued.invitation.invitee_user_id)
            self.assertTrue(issued.invitation.has_redeem_code)
            self.assertEqual(issued.invitation.expires_at, now + timedelta(hours=72))
            self.assertNotIn(
                "redeemTokenHash",
                issued.invitation.model_dump(mode="json", by_alias=True),
            )
            self.assertNotIn(
                issued.redeem_code,
                issued.invitation.model_dump_json(by_alias=True),
            )
            self.assertIsNotNone(change)
            assert change is not None
            self.assertEqual(change.audience, "owner")

            # Retry returns duplicate=True and never re-exposes the plaintext code.
            retry = await issue_invitation_code_row(AsyncMock(), owner_ctx, inv_id)
            self.assertIsInstance(retry, Ok)
            assert isinstance(retry, Ok)
            retry_issued, retry_change = retry.value
            self.assertTrue(retry_issued.duplicate)
            self.assertIsNone(retry_issued.redeem_code)
            self.assertIsNone(retry_change)

            # Directed invitation with the same ID conflicts instead of overwriting.
            directed_id = uuid7()
            stored[directed_id] = SimpleNamespace(
                id=directed_id,
                account_id=account_id,
                invitee_user_id=assistant_id,
                redeem_token_hash=None,
                version=1,
            )
            conflict = await issue_invitation_code_row(
                AsyncMock(), owner_ctx, directed_id
            )
            self.assertEqual(conflict, Err(AccountRuleError("IDEMPOTENCY_CONFLICT", 1)))

            other_id = uuid7()
            stored[other_id] = SimpleNamespace(
                id=other_id,
                account_id=uuid7(),
                invitee_user_id=None,
                redeem_token_hash=b"x" * 32,
                version=1,
            )
            foreign = await issue_invitation_code_row(AsyncMock(), owner_ctx, other_id)
            self.assertEqual(foreign, Err(AccountObjectNotFound()))

    async def test_redeem_invitation_rules_and_auth_ordering(self):
        from contextlib import asynccontextmanager
        from datetime import timedelta
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.accounts.application.invitations_cases import (
            apply_invitation_operation,
            invitation_context,
            issue_invitation_code,
        )
        from src.api.accounts.domain.accounts import InvitationAcceptanceResult
        from src.api.accounts.domain.errors import (
            AccountObjectNotFound,
            AccountRuleError,
        )
        from src.api.authorization.domain.errors import InvalidCredential
        from src.api.sync.application.operations_cases import redeem_invitation
        from src.api.sync.domain.operations import OperationResult
        from src.core import Err, Ok
        from src.core.utils.utils import Empty

        account_id, owner_id, first_user, second_user, inv_id, op_id = [
            uuid7() for _ in range(6)
        ]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        code, token_hash = issue_invitation_code()

        @asynccontextmanager
        async def fake_tx(_db):
            yield _db

        # Unauthenticated request with malformed code must return 401 before 404.
        with (
            patch("src.api.sync.application.operations_cases.transaction", fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authenticate",
                AsyncMock(return_value=Err(InvalidCredential())),
            ),
        ):
            unauth = await redeem_invitation(
                AsyncMock(), None, "not-a-valid-code", op_id, uuid7()
            )
        self.assertEqual(unauth, Err(InvalidCredential()))

        # Authenticated request with malformed code returns 404.
        with (
            patch("src.api.sync.application.operations_cases.transaction", fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authenticate",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(user_id=first_user, device_id=uuid7())
                    )
                ),
            ),
        ):
            bad_code = await redeem_invitation(
                AsyncMock(), "tok", "not-a-valid-code", op_id, uuid7()
            )
        self.assertEqual(bad_code, Err(AccountObjectNotFound()))

        invitation = SimpleNamespace(
            id=inv_id,
            account_id=account_id,
            invitee_user_id=None,
            redeem_token_hash=token_hash,
            created_by_user_id=owner_id,
            status="pending",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(hours=72),
            accepted_at=None,
            accepted_operation_id=None,
            version=1,
        )
        owner_ctx = self._make_context(
            owner=True,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=owner_id,
            now=now,
        )
        first_ctx = self._make_context(
            owner=False,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=first_user,
            now=now,
        )
        second_ctx = self._make_context(
            owner=False,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=second_user,
            now=now,
        )

        # Owner self-redeem returns NO_CHANGES.
        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=invitation),
            ),
        ):
            self_redeem = await apply_invitation_operation(
                AsyncMock(),
                owner_ctx,
                "AcceptInvitation",
                inv_id,
                0,
                SimpleNamespace(model_fields_set=set()),
                op_id,
            )
        self.assertEqual(self_redeem, Err(AccountRuleError("NO_CHANGES", 1)))

        # Seat limit blocks redemption.
        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=invitation),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.ensure_seat_available",
                AsyncMock(return_value=Err(SimpleNamespace())),
            ),
        ):
            no_seat = await apply_invitation_operation(
                AsyncMock(),
                first_ctx,
                "AcceptInvitation",
                inv_id,
                0,
                SimpleNamespace(model_fields_set=set()),
                op_id,
            )
        self.assertEqual(no_seat, Err(AccountRuleError("SEAT_LIMIT_REACHED", None)))

        # Expired and revoked code invitations return INVALID_STATE_TRANSITION.
        for status, exp in (
            ("revoked", now + timedelta(hours=1)),
            ("pending", now - timedelta(seconds=1)),
        ):
            bad_row = SimpleNamespace(**{**invitation.__dict__, "status": status, "expires_at": exp})
            with (
                patch(
                    "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                    AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                    AsyncMock(return_value=bad_row),
                ),
            ):
                rejected = await apply_invitation_operation(
                    AsyncMock(),
                    first_ctx,
                    "AcceptInvitation",
                    inv_id,
                    0,
                    SimpleNamespace(model_fields_set=set()),
                    op_id,
                )
            self.assertEqual(
                rejected, Err(AccountRuleError("INVALID_STATE_TRANSITION", 1))
            )

        # Valid redemption binds invitee_user_id and resolves once.
        async def fake_resolve(_db, row, ts, *, accepted_operation_id, invitee_user_id, commit):
            self.assertFalse(commit)
            self.assertEqual(invitee_user_id, first_user)
            row.invitee_user_id = invitee_user_id
            row.status = "accepted"
            row.accepted_at = ts
            row.accepted_operation_id = accepted_operation_id
            row.version += 1
            return row

        async def fake_create_membership(_db, acct_id, uid, ts, *, commit):
            self.assertFalse(commit)
            return SimpleNamespace(
                account_id=acct_id,
                user_id=uid,
                status="active",
                date_added=ts,
                date_updated=ts,
                version=1,
            )

        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=invitation),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.ensure_seat_available",
                AsyncMock(return_value=Ok(None)),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.create_membership",
                AsyncMock(side_effect=fake_create_membership),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.resolve",
                AsyncMock(side_effect=fake_resolve),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.identified_users",
                AsyncMock(return_value={first_user: SimpleNamespace(display_name="Bob")}),
            ),
        ):
            accepted = await apply_invitation_operation(
                AsyncMock(),
                first_ctx,
                "AcceptInvitation",
                inv_id,
                0,
                SimpleNamespace(model_fields_set=set()),
                op_id,
            )
        self.assertIsInstance(accepted, Ok)
        assert isinstance(accepted, Ok)
        self.assertEqual(invitation.invitee_user_id, first_user)
        self.assertEqual(invitation.status, "accepted")
        self.assertIsInstance(accepted.value.state, InvitationAcceptanceResult)

        # Second user presenting the already-redeemed code gets 409 INVALID_STATE_TRANSITION,
        # while a revoked device or inactive account still gets 403 AccessDenied first.
        from src.api.authorization.domain.errors import AccessDenied

        active_account = SimpleNamespace(
            id=account_id,
            kind="independent",
            owner_user_id=owner_id,
            display_name="Fixture Practice",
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
        inactive_account = SimpleNamespace(**{**active_account.__dict__, "status": "inactive"})
        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=invitation),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_for_update",
                AsyncMock(return_value=active_account),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_account_devices.get_by",
                AsyncMock(return_value=Empty),
            ),
        ):
            reused = await invitation_context(
                AsyncMock(),
                second_ctx.actor,
                account_id,
                inv_id,
                redeem_token_hash=token_hash,
            )
        self.assertEqual(reused, Err(AccountRuleError("INVALID_STATE_TRANSITION", 2)))

        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=invitation),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_for_update",
                AsyncMock(return_value=active_account),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_account_devices.get_by",
                AsyncMock(return_value=SimpleNamespace(status="revoked")),
            ),
        ):
            revoked_dev = await invitation_context(
                AsyncMock(),
                second_ctx.actor,
                account_id,
                inv_id,
                redeem_token_hash=token_hash,
            )
        self.assertEqual(revoked_dev, Err(AccessDenied()))

        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=invitation),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_for_update",
                AsyncMock(return_value=inactive_account),
            ),
        ):
            inactive_acct = await invitation_context(
                AsyncMock(),
                second_ctx.actor,
                account_id,
                inv_id,
                redeem_token_hash=token_hash,
            )
        self.assertEqual(inactive_acct, Err(AccessDenied()))

        # Directed invitation presented to wrong user still returns 404 (unchanged behavior).
        directed = SimpleNamespace(
            **{**invitation.__dict__, "invitee_user_id": first_user, "redeem_token_hash": None}
        )
        with patch(
            "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
            AsyncMock(return_value=directed),
        ):
            wrong_user = await invitation_context(
                AsyncMock(), second_ctx.actor, account_id, inv_id
            )
        self.assertEqual(wrong_user, Err(AccountObjectNotFound()))

        # Retry by first user with same code and operation_id returns duplicate.
        orig = OperationResult(
            operation_id=op_id,
            status="accepted",
            entity_version=1,
            state=accepted.value.state,
            error=None,
        )
        dup_result = OperationResult(
            operation_id=op_id,
            status="duplicate",
            entity_version=1,
            state=accepted.value.state,
            error=None,
            original_result=orig,
        )
        with patch(
            "src.api.sync.application.operations_cases.accept_operation",
            AsyncMock(return_value=Ok(dup_result)),
        ):
            dup = await redeem_invitation(AsyncMock(), "tok", code, op_id, uuid7())
        self.assertIsInstance(dup, Ok)
        assert isinstance(dup, Ok)
        self.assertEqual(dup.value.status, "duplicate")

    async def test_redeem_and_create_code_end_to_end_orchestration(self):
        from contextlib import asynccontextmanager
        from datetime import timedelta
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.accounts.application.invitations_cases import (
            apply_invitation_operation,
            issue_invitation_code,
            issue_invitation_code_row,
        )
        from src.api.accounts.domain.errors import (
            AccountObjectNotFound,
            AccountRuleError,
        )
        from src.api.sync.application.operations_cases import (
            create_invitation_code,
            redeem_invitation,
        )
        from src.core import Err, Ok
        from src.core.db.dao import DAOIntegrityError
        from src.core.utils.utils import Empty

        account_id, owner_id, redeemer_id, inv_id, op_id, corr_id = [
            uuid7() for _ in range(6)
        ]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        code, token_hash = issue_invitation_code()
        owner_ctx = self._make_context(
            owner=True,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=owner_id,
            now=now,
        )
        redeemer_ctx = self._make_context(
            owner=False,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=redeemer_id,
            now=now,
        )
        fake_head = SimpleNamespace(account_id=account_id, last_sequence=0)

        @asynccontextmanager
        async def fake_tx(_db):
            yield _db

        @asynccontextmanager
        async def fake_sp(_db):
            yield _db

        # Owner self-redeem on an expired code returns INVALID_STATE_TRANSITION (not NO_CHANGES).
        expired_row = SimpleNamespace(
            id=inv_id,
            account_id=account_id,
            invitee_user_id=None,
            redeem_token_hash=token_hash,
            created_by_user_id=owner_id,
            status="pending",
            created_at=now - timedelta(hours=73),
            updated_at=now - timedelta(hours=73),
            expires_at=now - timedelta(hours=1),
            accepted_at=None,
            accepted_operation_id=None,
            version=1,
        )
        with (
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=expired_row),
            ),
        ):
            owner_expired = await apply_invitation_operation(
                AsyncMock(),
                owner_ctx,
                "AcceptInvitation",
                inv_id,
                0,
                SimpleNamespace(model_fields_set=set()),
                op_id,
            )
        self.assertEqual(
            owner_expired, Err(AccountRuleError("INVALID_STATE_TRANSITION", 1))
        )

        # Cross-account PK race on create returns AccountObjectNotFound (404), not 503.
        foreign_row = SimpleNamespace(
            id=inv_id,
            account_id=uuid7(),
            invitee_user_id=None,
            redeem_token_hash=token_hash,
            version=1,
        )
        with (
            patch(
                "src.api.accounts.application.invitations_cases.savepoint", fake_sp
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get",
                AsyncMock(side_effect=[Empty, foreign_row]),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.create",
                AsyncMock(side_effect=DAOIntegrityError("duplicate pkey")),
            ),
        ):
            race_res = await issue_invitation_code_row(
                AsyncMock(), owner_ctx, inv_id, now=now
            )
        self.assertEqual(race_res, Err(AccountObjectNotFound()))

        # create_invitation_code records receipt, advances head, appends change_log & audits;
        # duplicate retry records control audit only and hides plaintext code.
        stored_inv = {}

        async def fake_inv_create(_db, *, commit, obj_in):
            self.assertFalse(commit)
            row = SimpleNamespace(
                id=obj_in["id"],
                account_id=obj_in["account_id"],
                invitee_user_id=None,
                redeem_token_hash=obj_in["redeem_token_hash"],
                created_by_user_id=obj_in["created_by_user_id"],
                status="pending",
                created_at=obj_in["date_added"],
                updated_at=obj_in["date_updated"],
                expires_at=obj_in["expires_at"],
                accepted_at=None,
                accepted_operation_id=None,
                version=1,
            )
            stored_inv[row.id] = row
            return row

        receipt_mock = AsyncMock()
        advance_mock = AsyncMock(return_value=11)
        changes_mock = AsyncMock()
        op_audit_mock = AsyncMock()
        ctrl_audit_mock = AsyncMock()

        with (
            patch("src.api.sync.application.operations_cases.transaction", fake_tx),
            patch(
                "src.api.accounts.application.invitations_cases.savepoint", fake_sp
            ),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((owner_ctx, fake_head))),
            ),
            patch(
                "src.api.sync.application.operations_cases.ensure_commercially_available",
                AsyncMock(return_value=Ok(None)),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get",
                AsyncMock(side_effect=lambda _db, pk, **_kw: stored_inv.get(pk, Empty)),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.create",
                AsyncMock(side_effect=fake_inv_create),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.record",
                receipt_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.advance",
                advance_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_changes.append_many",
                changes_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.record_operation",
                op_audit_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.record_control",
                ctrl_audit_mock,
            ),
        ):
            created = await create_invitation_code(
                AsyncMock(), "tok", account_id, inv_id, corr_id
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            self.assertFalse(created.value.duplicate)
            issued_code = created.value.redeem_code
            self.assertIsNotNone(issued_code)
            assert issued_code is not None
            receipt_mock.assert_awaited_once()
            receipt_row = receipt_mock.await_args.args[1]
            self.assertEqual(receipt_row["completed_at"], now)
            self.assertNotIn(issued_code, str(receipt_row["result_json"]))
            advance_mock.assert_awaited_once()
            changes_mock.assert_awaited_once()
            change_row = changes_mock.await_args.args[1][0]
            self.assertEqual(change_row["operation_id"], receipt_row["operation_id"])
            self.assertEqual(change_row["accepted_at"], now)
            self.assertNotIn(issued_code, str(change_row["projection_json"]))
            op_audit_mock.assert_awaited_once()
            ctrl_audit_mock.assert_not_awaited()

            retried = await create_invitation_code(
                AsyncMock(), "tok", account_id, inv_id, corr_id
            )
            self.assertIsInstance(retried, Ok)
            assert isinstance(retried, Ok)
            self.assertTrue(retried.value.duplicate)
            self.assertIsNone(retried.value.redeem_code)
            self.assertEqual(receipt_mock.await_count, 1)
            ctrl_audit_mock.assert_awaited_once()

        # redeem_invitation runs through REAL accept_operation (redeem_lookup=True)
        # authenticating only ONCE and rewriting entity_key before receipt/change_log.
        redeem_auth_mock = AsyncMock(return_value=Ok(redeemer_ctx.actor))
        redeem_receipt_mock = AsyncMock()
        redeem_changes_mock = AsyncMock()
        redeem_row = stored_inv[inv_id]
        redeem_code = issued_code

        async def fake_inv_resolve(
            _db, row, ts, *, accepted_operation_id, invitee_user_id, commit
        ):
            self.assertFalse(commit)
            row.invitee_user_id = invitee_user_id
            row.status = "accepted"
            row.accepted_at = ts
            row.accepted_operation_id = accepted_operation_id
            row.version += 1
            return row

        async def fake_mem_create(_db, acct_id, uid, ts, *, commit):
            self.assertFalse(commit)
            return SimpleNamespace(
                account_id=acct_id,
                user_id=uid,
                status="active",
                date_added=ts,
                date_updated=ts,
                version=1,
            )

        with (
            patch("src.api.sync.application.operations_cases.transaction", fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authenticate",
                redeem_auth_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.invitation_target_by_code",
                AsyncMock(return_value=Ok((account_id, inv_id))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.lock_account",
                AsyncMock(return_value=fake_head),
            ),
            patch(
                "src.api.sync.application.operations_cases.invitation_context",
                AsyncMock(return_value=Ok(redeemer_ctx)),
            ),
            patch(
                "src.api.sync.application.operations_cases.ensure_commercially_available",
                AsyncMock(return_value=Ok(None)),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_accounts.get_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.get_by",
                AsyncMock(return_value=redeem_row),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.ensure_seat_available",
                AsyncMock(return_value=Ok(None)),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_memberships.create_membership",
                AsyncMock(side_effect=fake_mem_create),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.dao_invitations.resolve",
                AsyncMock(side_effect=fake_inv_resolve),
            ),
            patch(
                "src.api.accounts.application.invitations_cases.identified_users",
                AsyncMock(
                    return_value={redeemer_id: SimpleNamespace(display_name="Carla")}
                ),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.record",
                redeem_receipt_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.advance",
                AsyncMock(return_value=12),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_changes.append_many",
                redeem_changes_mock,
            ),
            patch(
                "src.api.sync.application.operations_cases.record_operation",
                AsyncMock(),
            ),
        ):
            redeemed = await redeem_invitation(
                AsyncMock(), "tok", redeem_code, op_id, corr_id
            )
        self.assertIsInstance(redeemed, Ok)
        assert isinstance(redeemed, Ok)
        self.assertEqual(redeemed.value.status, "accepted")
        self.assertEqual(redeemed.value.invitation_id, inv_id)
        self.assertEqual(redeem_auth_mock.await_count, 1)
        self.assertEqual(redeem_receipt_mock.await_args.args[1]["entity_key"], str(inv_id))
        self.assertEqual(len(redeem_changes_mock.await_args.args[1]), 2)

    async def test_create_invitation_code_checks_owner_before_commercial_gate(self):
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.authorization.domain.errors import AccessDenied
        from src.api.subscriptions.application.access_cases import CommerciallySuspended
        from src.api.sync.application.operations_cases import create_invitation_code
        from src.core import Err, Ok

        account_id, owner_id, assistant_id, inv_id, corr_id = [
            uuid7() for _ in range(5)
        ]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        owner_ctx = self._make_context(
            owner=True,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=owner_id,
            now=now,
        )
        assistant_ctx = self._make_context(
            owner=False,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=assistant_id,
            now=now,
        )
        fake_head = SimpleNamespace(account_id=account_id, last_sequence=0)

        @asynccontextmanager
        async def fake_tx(_db):
            yield _db

        with (
            patch("src.api.sync.application.operations_cases.transaction", fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((assistant_ctx, fake_head))),
            ),
            patch(
                "src.api.sync.application.operations_cases.ensure_commercially_available",
                AsyncMock(return_value=Err(CommerciallySuspended())),
            ) as mock_commercial,
        ):
            assistant_res = await create_invitation_code(
                AsyncMock(), "tok", account_id, inv_id, corr_id
            )
        self.assertEqual(assistant_res, Err(AccessDenied()))
        mock_commercial.assert_not_awaited()

        with (
            patch("src.api.sync.application.operations_cases.transaction", fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((owner_ctx, fake_head))),
            ),
            patch(
                "src.api.sync.application.operations_cases.ensure_commercially_available",
                AsyncMock(return_value=Err(CommerciallySuspended())),
            ) as mock_commercial,
        ):
            owner_res = await create_invitation_code(
                AsyncMock(), "tok", account_id, inv_id, corr_id
            )
        self.assertEqual(owner_res, Err(CommerciallySuspended()))
        mock_commercial.assert_awaited_once()

    async def test_snapshot_accounts_projects_has_redeem_code_without_secrets(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.accounts.application.snapshot_cases import snapshot_accounts

        account_id, owner_id, invitee_id = [uuid7() for _ in range(3)]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        owner_ctx = self._make_context(
            owner=True,
            account_id=account_id,
            owner_id=owner_id,
            actor_id=owner_id,
            now=now,
        )
        code_row = SimpleNamespace(
            id=uuid7(),
            account_id=account_id,
            invitee_user_id=None,
            redeem_token_hash=b"h" * 32,
            created_by_user_id=owner_id,
            status="pending",
            created_at=now,
            updated_at=now,
            expires_at=now,
            accepted_at=None,
            version=1,
        )
        directed_row = SimpleNamespace(
            id=uuid7(),
            account_id=account_id,
            invitee_user_id=invitee_id,
            redeem_token_hash=None,
            created_by_user_id=owner_id,
            status="pending",
            created_at=now,
            updated_at=now,
            expires_at=now,
            accepted_at=None,
            version=1,
        )
        with (
            patch(
                "src.api.accounts.application.snapshot_cases.dao_account_professionals.get_multi",
                AsyncMock(return_value=([], 0)),
            ),
            patch(
                "src.api.accounts.application.snapshot_cases.dao_professionals.get_multi",
                AsyncMock(return_value=([], 0)),
            ),
            patch(
                "src.api.accounts.application.snapshot_cases.dao_memberships.get_multi",
                AsyncMock(return_value=([], 0)),
            ),
            patch(
                "src.api.accounts.application.snapshot_cases.identified_users",
                AsyncMock(return_value={}),
            ),
            patch(
                "src.api.accounts.application.snapshot_cases.dao_account_devices.get_multi",
                AsyncMock(return_value=([], 0)),
            ),
            patch(
                "src.api.accounts.application.snapshot_cases.device_summaries",
                AsyncMock(return_value={}),
            ),
            patch(
                "src.api.accounts.application.snapshot_cases.dao_invitations.get_multi",
                AsyncMock(return_value=([code_row, directed_row], 2)),
            ),
        ):
            items = await snapshot_accounts(AsyncMock(), owner_ctx)

        inv_items = [item for item in items if item.entity_type == "invitation"]
        self.assertEqual(len(inv_items), 2)
        dumped_code = inv_items[0].state.model_dump(mode="json", by_alias=True)
        dumped_directed = inv_items[1].state.model_dump(mode="json", by_alias=True)
        self.assertIsNone(dumped_code["inviteeUserId"])
        self.assertTrue(dumped_code["hasRedeemCode"])
        self.assertNotIn("redeemTokenHash", dumped_code)
        self.assertEqual(dumped_directed["inviteeUserId"], str(invitee_id))
        self.assertFalse(dumped_directed["hasRedeemCode"])

    async def test_phase1_http_routes_status_codes_and_no_store_headers(self):
        from unittest.mock import AsyncMock, patch

        import httpx

        from src.api.accounts.domain.accounts import (
            BillingPermissions,
            ClinicalDocumentPermissions,
            ClinicalPermissions,
            InventoryPermissions,
            InvitationAcceptanceResult,
            InvitationCodeIssuedResponse,
            InvitationResponse,
            MemberPermissionsResponse,
        )
        from src.api.accounts.domain.errors import (
            AccountNotFound,
            AccountObjectNotFound,
            AccountRuleError,
        )
        from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
        from src.api.subscriptions.application.access_cases import CommerciallySuspended
        from src.api.sync.domain.errors import ResultExpired
        from src.application import app
        from src.core import Err, Ok
        from src.core.db import get_db

        account_id, owner_id, member_id, inv_id, op_id = [uuid7() for _ in range(5)]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        headers = {"Authorization": "Bearer fixture-token"}

        async def _fake_get_db():
            yield AsyncMock()

        perms_resp = MemberPermissionsResponse(
            user_id=member_id,
            clinical_permissions=ClinicalPermissions(),
            clinical_document_permissions=ClinicalDocumentPermissions(),
            inventory_permissions=InventoryPermissions(),
            billing_permissions=BillingPermissions(),
            membership_version=2,
        )
        inv_resp = InvitationResponse(
            id=inv_id,
            account_id=account_id,
            invitee_user_id=None,
            has_redeem_code=True,
            created_by_user_id=owner_id,
            status="pending",
            created_at=now,
            updated_at=now,
            expires_at=now,
            accepted_at=None,
            version=1,
        )
        issued_new = InvitationCodeIssuedResponse(
            invitation=inv_resp, redeem_code="ngi_" + "a" * 32, duplicate=False
        )
        issued_dup = InvitationCodeIssuedResponse(
            invitation=inv_resp, redeem_code=None, duplicate=True
        )
        accept_ok = InvitationAcceptanceResult(
            operation_id=op_id,
            status="accepted",
            invitation_id=inv_id,
            account_id=account_id,
            membership_version=1,
        )

        from contextlib import ExitStack, asynccontextmanager

        @asynccontextmanager
        async def _fake_session():
            yield AsyncMock()

        missing = object()
        previous_override = app.dependency_overrides.get(get_db, missing)
        try:
            with ExitStack() as stack:
                app.dependency_overrides[get_db] = _fake_get_db
                stack.enter_context(
                    patch(
                        "src.api.audit.application.controls_cases.record_http_denial",
                        AsyncMock(),
                    )
                )
                stack.enter_context(
                    patch(
                        "src.core.db.session.async_session_factory",
                        _fake_session,
                    )
                )
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://test"
                ) as client:
                    with patch(
                        "src.api.accounts.infrastructure.accounts_api.get_member_permissions",
                        AsyncMock(
                            side_effect=[
                                Ok(perms_resp),
                                Err(InvalidCredential()),
                                Err(AccessDenied()),
                                Err(AccountObjectNotFound()),
                            ]
                        ),
                    ):
                        path = f"/v1/accounts/{account_id}/members/{member_id}/permissions"
                        r = await client.get(path, headers=headers)
                        self.assertEqual(r.status_code, 200)
                        self.assertEqual(r.headers.get("cache-control"), "no-store")
                        self.assertEqual(r.json()["membershipVersion"], 2)
                        for expected in (401, 403, 404):
                            resp = await client.get(path, headers=headers)
                            self.assertEqual(resp.status_code, expected)
                            self.assertEqual(resp.headers.get("cache-control"), "no-store")
                        r_q = await client.get(f"{path}?extra=1", headers=headers)
                        self.assertEqual(r_q.status_code, 422)
                        self.assertEqual(r_q.headers.get("cache-control"), "no-store")

                    with patch(
                        "src.api.accounts.infrastructure.invitations_api.create_invitation_code",
                        AsyncMock(
                            side_effect=[
                                Ok(issued_new),
                                Ok(issued_dup),
                                Err(InvalidCredential()),
                                Err(AccessDenied()),
                                Err(CommerciallySuspended()),
                                Err(AccountNotFound(account_id)),
                                Err(AccountRuleError("IDEMPOTENCY_CONFLICT", 1)),
                            ]
                        ),
                    ):
                        path = f"/v1/accounts/{account_id}/invitations/code"
                        body = {"invitationId": str(inv_id)}
                        r_new = await client.post(path, json=body, headers=headers)
                        self.assertEqual(r_new.status_code, 201)
                        self.assertEqual(r_new.headers.get("cache-control"), "no-store")
                        self.assertFalse(r_new.json()["duplicate"])
                        r_dup = await client.post(path, json=body, headers=headers)
                        self.assertEqual(r_dup.status_code, 200)
                        self.assertEqual(r_dup.headers.get("cache-control"), "no-store")
                        self.assertIsNone(r_dup.json()["redeemCode"])
                        self.assertTrue(r_dup.json()["duplicate"])
                        for expected in (401, 403):
                            resp = await client.post(path, json=body, headers=headers)
                            self.assertEqual(resp.status_code, expected)
                            self.assertEqual(resp.headers.get("cache-control"), "no-store")
                        r_susp = await client.post(path, json=body, headers=headers)
                        self.assertEqual(r_susp.status_code, 403)
                        self.assertEqual(r_susp.headers.get("cache-control"), "no-store")
                        self.assertEqual(r_susp.json()["code"], "SUBSCRIPTION_SUSPENDED")
                        for expected in (404, 409):
                            resp = await client.post(path, json=body, headers=headers)
                            self.assertEqual(resp.status_code, expected)
                            self.assertEqual(resp.headers.get("cache-control"), "no-store")

                    with patch(
                        "src.api.accounts.infrastructure.invitations_api.redeem_invitation",
                        AsyncMock(
                            side_effect=[
                                Ok(accept_ok),
                                Err(InvalidCredential()),
                                Err(AccessDenied()),
                                Err(CommerciallySuspended()),
                                Err(AccountObjectNotFound()),
                                Err(AccountRuleError("INVALID_STATE_TRANSITION", 2)),
                                Err(ResultExpired()),
                                Err(InvalidCredential()),
                            ]
                        ),
                    ) as mock_redeem:
                        path = "/v1/me/invitations/redeem"
                        body = {"operationId": str(op_id), "code": "ngi_" + "a" * 32}
                        r_ok = await client.post(path, json=body, headers=headers)
                        self.assertEqual(r_ok.status_code, 200)
                        self.assertEqual(r_ok.headers.get("cache-control"), "no-store")
                        for expected in (401, 403):
                            resp = await client.post(path, json=body, headers=headers)
                            self.assertEqual(resp.status_code, expected)
                            self.assertEqual(resp.headers.get("cache-control"), "no-store")
                        r_susp = await client.post(path, json=body, headers=headers)
                        self.assertEqual(r_susp.status_code, 403)
                        self.assertEqual(r_susp.headers.get("cache-control"), "no-store")
                        self.assertEqual(r_susp.json()["code"], "SUBSCRIPTION_SUSPENDED")
                        for expected in (404, 409, 410):
                            resp = await client.post(path, json=body, headers=headers)
                            self.assertEqual(resp.status_code, expected)
                            self.assertEqual(resp.headers.get("cache-control"), "no-store")
                        r_bad = await client.post(
                            path,
                            json={"operationId": str(op_id), "code": "   "},
                            headers=headers,
                        )
                        self.assertEqual(r_bad.status_code, 422)
                        self.assertEqual(r_bad.headers.get("cache-control"), "no-store")
                        r_no_auth = await client.post(path, json=body)
                        self.assertEqual(r_no_auth.status_code, 401)
                        self.assertEqual(r_no_auth.headers.get("cache-control"), "no-store")
                        self.assertIsNone(mock_redeem.call_args.args[1])
        finally:
            if previous_override is missing:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = previous_override


if __name__ == "__main__":
    unittest.main()
