import unittest
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid7

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    BillingPermissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.accounts.domain.policies import operation_policies, policy_allows
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.billing.application.charge_cases import apply_charge_operation
from src.api.billing.domain.charges import ChargeResponse, CreatePatientChargePayload
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.application.operations_cases import accept_operation
from src.api.sync.domain.operations import OperationEnvelope
from src.core import Err, Ok
from src.core.utils.utils import Empty

USER_ID = UUID("019c0000-0000-7000-8000-0000000000a1")
ASSISTANT_ID = UUID("019c0000-0000-7000-8000-0000000000a4")
ACCOUNT_ID = UUID("019c0000-0000-7000-8000-0000000000a2")
PROFESSIONAL_ID = UUID("019c0000-0000-7000-8000-0000000000b1")
PATIENT_ID = UUID("019c0000-0000-7000-8000-0000000000c1")
SERVICE_ID = UUID("019c0000-0000-7000-8000-0000000000d1")


def _context(
    *, owner: bool = True, billing: BillingPermissions | None = None
) -> AccountContext:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=USER_ID if owner else ASSISTANT_ID,
            device_id=uuid7(),
            token_id=uuid7(),
        ),
        account=AccountResponse(
            id=ACCOUNT_ID,
            kind="independent",
            owner_user_id=USER_ID,
            display_name="Fixture",
            time_zone="America/Caracas",
            location_name="Fixture",
            location_address="Fixture",
            location_country="VE",
            location_state="Fixture",
            location_city="Fixture",
            status="active",
            no_show_grace_minutes=15,
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        billing_permissions=billing or BillingPermissions(),
    )


class CreateAndIssueChargeUnitTests(unittest.IsolatedAsyncioTestCase):
    def test_policy_and_capabilities_wire_create_and_issue_as_online_only(self):
        caps = get_capabilities().value
        self.assertIn("CreateAndIssuePatientCharge", caps.operation_catalog)
        self.assertIn("CreateAndIssuePatientCharge", caps.online_only_actions)
        policy = operation_policies()["CreateAndIssuePatientCharge"]
        self.assertFalse(policy.owner_only)
        self.assertEqual(policy.object_rule, "billing_charge")
        self.assertEqual(policy.billing, "billing_charges")
        self.assertTrue(policy_allows(_context(owner=True), "CreateAndIssuePatientCharge"))
        self.assertFalse(
            policy_allows(_context(owner=False), "CreateAndIssuePatientCharge")
        )
        self.assertTrue(
            policy_allows(
                _context(
                    owner=False,
                    billing=BillingPermissions(billing_charges="granted"),
                ),
                "CreateAndIssuePatientCharge",
            )
        )

    async def test_atomic_create_and_issue_sets_issued_emits_change_and_records_history(
        self,
    ):
        charge_id = uuid7()
        now = datetime(2026, 12, 30, 14, 0, tzinfo=UTC)
        created_rows: list[dict] = []
        history_entries: list[tuple] = []

        async def fake_create(_db, *, commit=True, obj_in):
            self.assertFalse(commit)
            created_rows.append(dict(obj_in))
            return SimpleNamespace(
                id=obj_in["id"],
                account_id=obj_in["account_id"],
                patient_id=obj_in["patient_id"],
                appointment_id=obj_in["appointment_id"],
                encounter_id=obj_in["encounter_id"],
                service_id=obj_in["service_id"],
                description=obj_in["description"],
                amount=obj_in["amount"],
                currency=obj_in["currency"],
                price_source=obj_in["price_source"],
                status=obj_in.get("status", "draft"),
                issued_at=obj_in.get("issued_at"),
                cancelled_at=None,
                cancellation_reason=None,
                created_by=obj_in["created_by"],
                created_at=now,
                updated_at=now,
                version=1,
            )

        async def fake_insert_history(
            _db,
            entry_id,
            c_id,
            acc_id,
            action,
            version,
            actor_id,
            reason,
            created_at,
        ):
            history_entries.append(
                (entry_id, c_id, acc_id, action, version, actor_id, reason, created_at)
            )

        with (
            patch(
                "src.api.billing.application.charge_cases.datetime_now",
                return_value=now,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.charge_service_reference",
                new=AsyncMock(
                    return_value={
                        "name": "Consulta General",
                        "professional_id": PROFESSIONAL_ID,
                    }
                ),
            ),
            patch(
                "src.api.billing.application.charge_cases.resolve_service_price",
                new=AsyncMock(
                    return_value=SimpleNamespace(
                        amount=Decimal("25.00"),
                        currency="USD",
                        source="offer",
                    )
                ),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=fake_create,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charge_histories.insert_entry",
                new=fake_insert_history,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_payments.active_amounts_of",
                new=AsyncMock(return_value=[]),
            ),
        ):
            result = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                charge_id,
                0,
                CreatePatientChargePayload.model_validate(
                    {"patientId": str(PATIENT_ID), "serviceId": str(SERVICE_ID)}
                ),
            )

        self.assertIsInstance(result, Ok)
        assert isinstance(result, Ok)
        assert isinstance(result.value.state, ChargeResponse)
        state = result.value.state
        self.assertEqual(state.status, "issued")
        self.assertEqual(state.issued_at, now)
        self.assertEqual(state.version, 1)
        self.assertEqual(state.amount, Decimal("25.00"))
        self.assertEqual(state.price_source, "offer")
        self.assertEqual(state.balance.state, "unpaid")
        self.assertEqual(len(result.value.changes), 1)
        self.assertEqual(
            (result.value.changes[0].entity_type, result.value.changes[0].audience),
            ("billing_charge", "billing"),
        )
        self.assertEqual(len(created_rows), 1)
        self.assertEqual(created_rows[0]["status"], "issued")
        self.assertEqual(created_rows[0]["issued_at"], now)
        self.assertEqual(created_rows[0]["created_at"], now)
        self.assertEqual(created_rows[0]["updated_at"], now)
        self.assertEqual([entry[3] for entry in history_entries], ["created", "issued"])
        self.assertEqual([entry[4] for entry in history_entries], [1, 1])
        self.assertEqual([entry[7] for entry in history_entries], [now, now])
        self.assertLess(history_entries[0][0], history_entries[1][0])

    async def test_manual_adjustment_preserves_reason_on_created_history(self):
        charge_id = uuid7()
        now = datetime(2026, 12, 30, 14, 5, tzinfo=UTC)
        history_entries: list[tuple] = []

        async def fake_create(_db, *, commit=True, obj_in):
            return SimpleNamespace(
                id=obj_in["id"],
                account_id=obj_in["account_id"],
                patient_id=obj_in["patient_id"],
                appointment_id=None,
                encounter_id=None,
                service_id=None,
                description=obj_in["description"],
                amount=obj_in["amount"],
                currency=obj_in["currency"],
                price_source=obj_in["price_source"],
                status=obj_in["status"],
                issued_at=obj_in["issued_at"],
                cancelled_at=None,
                cancellation_reason=None,
                created_by=obj_in["created_by"],
                created_at=now,
                updated_at=now,
                version=1,
            )

        async def fake_insert_history(*args):
            history_entries.append(args)

        with (
            patch(
                "src.api.billing.application.charge_cases.datetime_now",
                return_value=now,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=fake_create,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charge_histories.insert_entry",
                new=fake_insert_history,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_payments.active_amounts_of",
                new=AsyncMock(return_value=[]),
            ),
        ):
            result = await apply_charge_operation(
                AsyncMock(),
                _context(
                    owner=False,
                    billing=BillingPermissions(billing_charges="granted"),
                ),
                "CreateAndIssuePatientCharge",
                charge_id,
                0,
                CreatePatientChargePayload.model_validate(
                    {
                        "patientId": str(PATIENT_ID),
                        "description": "Procedimiento libre",
                        "amount": "40.00",
                        "currency": "USD",
                        "adjustReason": "Tarifa acordada",
                    }
                ),
            )

        self.assertIsInstance(result, Ok)
        self.assertEqual([e[4] for e in history_entries], ["created", "issued"])
        self.assertEqual(history_entries[0][7], "Tarifa acordada")
        self.assertIsNone(history_entries[1][7])

    async def test_validation_and_permission_failures_perform_zero_writes(self):
        create_mock = AsyncMock()
        history_mock = AsyncMock()
        payload = CreatePatientChargePayload.model_validate(
            {"patientId": str(PATIENT_ID), "serviceId": str(SERVICE_ID)}
        )

        # Assistant without billing_charges is denied immediately.
        denied = await apply_charge_operation(
            AsyncMock(),
            _context(owner=False),
            "CreateAndIssuePatientCharge",
            uuid7(),
            0,
            payload,
        )
        self.assertIsInstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)

        # Non-zero expected_version returns VERSION_CONFLICT without writes.
        version_err = await apply_charge_operation(
            AsyncMock(),
            _context(owner=True),
            "CreateAndIssuePatientCharge",
            uuid7(),
            1,
            payload,
        )
        self.assertIsInstance(version_err, Err)
        assert isinstance(version_err.error, AccountRuleError)
        self.assertEqual(version_err.error.code, "VERSION_CONFLICT")

        # Missing price leaves zero rows.
        with (
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.charge_service_reference",
                new=AsyncMock(
                    return_value={
                        "name": "Consulta",
                        "professional_id": PROFESSIONAL_ID,
                    }
                ),
            ),
            patch(
                "src.api.billing.application.charge_cases.resolve_service_price",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=create_mock,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charge_histories.insert_entry",
                new=history_mock,
            ),
        ):
            missing_price = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                payload,
            )

        self.assertIsInstance(missing_price, Err)
        assert isinstance(missing_price.error, AccountRuleError)
        self.assertEqual(missing_price.error.code, "PRICE_NOT_DEFINED")
        create_mock.assert_not_awaited()
        history_mock.assert_not_awaited()

        # Cross-account collision returns uniform 404.
        with patch(
            "src.api.billing.application.charge_cases.dao_charges.get",
            new=AsyncMock(return_value=SimpleNamespace(account_id=uuid7())),
        ):
            cross = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                payload,
            )
        self.assertIsInstance(cross, Err)
        self.assertIsInstance(cross.error, AccountObjectNotFound)

    async def test_accept_operation_single_transaction_and_idempotent_replay(self):
        op_id = uuid7()
        charge_id = uuid7()
        now = datetime(2026, 12, 30, 15, 0, tzinfo=UTC)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=0,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        envelope = OperationEnvelope.model_validate(
            {
                "operationId": str(op_id),
                "contractVersion": 1,
                "action": "CreateAndIssuePatientCharge",
                "entityKey": str(charge_id),
                "expectedVersion": 0,
                "payload": {
                    "patientId": str(PATIENT_ID),
                    "description": "Cargo atómico",
                    "amount": "30.00",
                    "currency": "USD",
                    "adjustReason": "Emisión directa",
                },
            }
        )
        receipts_store: dict[UUID, SimpleNamespace] = {}
        tx_entries = 0

        @asynccontextmanager
        async def fake_tx(_db):
            nonlocal tx_entries
            tx_entries += 1
            yield

        async def fake_receipt_get(_db, *, where, **_kwargs):
            return receipts_store.get(where["operation_id"], Empty)

        async def fake_receipt_record(_db, values, *, commit=True, flush=True):
            self.assertFalse(commit)
            receipts_store[values["operation_id"]] = SimpleNamespace(**values)

        async def fake_charge_create(_db, *, commit=True, obj_in):
            self.assertFalse(commit)
            self.assertEqual(obj_in["created_at"], now)
            self.assertEqual(obj_in["updated_at"], now)
            self.assertEqual(obj_in["issued_at"], now)
            return SimpleNamespace(
                **obj_in,
                cancelled_at=None,
                cancellation_reason=None,
                version=1,
            )

        with (
            patch(
                "src.api.sync.application.operations_cases.transaction",
                new=fake_tx,
            ),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                new=AsyncMock(return_value=Ok((ctx, head))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.advance",
                new=AsyncMock(return_value=1),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_by",
                new=fake_receipt_get,
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.record",
                new=fake_receipt_record,
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_changes.append_many",
                new=AsyncMock(),
            ) as changes_append_mock,
            patch(
                "src.api.sync.application.operations_cases.record_operation",
                new=AsyncMock(),
            ),
            patch(
                "src.api.billing.application.charge_cases.datetime_now",
                return_value=now,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=fake_charge_create,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charge_histories.insert_entry",
                new=AsyncMock(),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_payments.active_amounts_of",
                new=AsyncMock(return_value=[]),
            ),
        ):
            first = await accept_operation(
                AsyncMock(), "ngt_dummy", ACCOUNT_ID, envelope, uuid7()
            )
            replay = await accept_operation(
                AsyncMock(), "ngt_dummy", ACCOUNT_ID, envelope, uuid7()
            )

        self.assertEqual(tx_entries, 2)  # 1 tx for initial write, 1 tx for replay
        self.assertIsInstance(first, Ok)
        assert isinstance(first, Ok)
        self.assertEqual(first.value.status, "accepted")
        assert isinstance(first.value.state, ChargeResponse)
        self.assertEqual(first.value.state.status, "issued")
        self.assertEqual(first.value.entity_version, 1)
        changes_append_mock.assert_awaited_once()
        change_rows = changes_append_mock.await_args.args[1]
        self.assertEqual(len(change_rows), 1)
        self.assertEqual(change_rows[0]["entity_type"], "billing_charge")
        self.assertEqual(change_rows[0]["audience"], "billing")
        self.assertEqual(change_rows[0]["projection_json"]["status"], "issued")

        self.assertIsInstance(replay, Ok)
        assert isinstance(replay, Ok)
        self.assertEqual(replay.value.status, "duplicate")
        self.assertEqual(replay.value.entity_version, 1)

    async def test_invalid_references_duplicate_id_and_free_zero_amount_charge(self):
        now = datetime(2026, 12, 30, 15, 30, tzinfo=UTC)
        create_mock = AsyncMock()
        history_mock = AsyncMock()

        # 1. Duplicate charge_id in the same account -> ALREADY_EXISTS, zero writes.
        with (
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=SimpleNamespace(account_id=ACCOUNT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=create_mock,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charge_histories.insert_entry",
                new=history_mock,
            ),
        ):
            dup = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                CreatePatientChargePayload.model_validate(
                    {"patientId": str(PATIENT_ID), "serviceId": str(SERVICE_ID)}
                ),
            )
        self.assertIsInstance(dup, Err)
        assert isinstance(dup, Err)
        self.assertIsInstance(dup.error, AccountRuleError)
        self.assertEqual(dup.error.code, "ALREADY_EXISTS")

        # 2. Invalid appointmentId -> 404 AccountObjectNotFound, zero writes.
        with (
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=False),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=create_mock,
            ),
        ):
            bad_appt = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                CreatePatientChargePayload.model_validate(
                    {
                        "patientId": str(PATIENT_ID),
                        "appointmentId": str(uuid7()),
                        "description": "Cargo cita",
                        "amount": "15.00",
                        "currency": "USD",
                        "adjustReason": "Manual",
                    }
                ),
            )
        self.assertIsInstance(bad_appt, Err)
        self.assertIsInstance(bad_appt.error, AccountObjectNotFound)

        # 3. Invalid encounterId -> 404 AccountObjectNotFound, zero writes.
        with (
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=False),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=create_mock,
            ),
        ):
            bad_enc = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                CreatePatientChargePayload.model_validate(
                    {
                        "patientId": str(PATIENT_ID),
                        "encounterId": str(uuid7()),
                        "description": "Cargo atención",
                        "amount": "15.00",
                        "currency": "USD",
                        "adjustReason": "Manual",
                    }
                ),
            )
        self.assertIsInstance(bad_enc, Err)
        self.assertIsInstance(bad_enc.error, AccountObjectNotFound)

        # 4. Invalid serviceId -> 404 AccountObjectNotFound, zero writes.
        with (
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.charge_service_reference",
                new=AsyncMock(return_value=None),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=create_mock,
            ),
        ):
            bad_svc = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                CreatePatientChargePayload.model_validate(
                    {"patientId": str(PATIENT_ID), "serviceId": str(SERVICE_ID)}
                ),
            )
        self.assertIsInstance(bad_svc, Err)
        self.assertIsInstance(bad_svc.error, AccountObjectNotFound)
        create_mock.assert_not_awaited()
        history_mock.assert_not_awaited()

        # 5. Free charge (amount=0.00) -> issued with balance.state == "paid" and uniform timestamps.
        async def fake_create_free(_db, *, commit=True, obj_in):
            self.assertFalse(commit)
            self.assertEqual(obj_in["created_at"], now)
            self.assertEqual(obj_in["updated_at"], now)
            self.assertEqual(obj_in["issued_at"], now)
            return SimpleNamespace(
                **obj_in,
                cancelled_at=None,
                cancellation_reason=None,
                version=1,
            )

        with (
            patch(
                "src.api.billing.application.charge_cases.datetime_now",
                return_value=now,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.charge_cases.clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=PATIENT_ID)),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.encounter_matches_charge",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charges.create",
                new=fake_create_free,
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_charge_histories.insert_entry",
                new=AsyncMock(),
            ),
            patch(
                "src.api.billing.application.charge_cases.dao_payments.active_amounts_of",
                new=AsyncMock(return_value=[]),
            ),
        ):
            free = await apply_charge_operation(
                AsyncMock(),
                _context(owner=True),
                "CreateAndIssuePatientCharge",
                uuid7(),
                0,
                CreatePatientChargePayload.model_validate(
                    {
                        "patientId": str(PATIENT_ID),
                        "description": "Control cortesía",
                        "amount": "0.00",
                        "currency": "USD",
                        "adjustReason": "Cortesía",
                    }
                ),
            )
        self.assertIsInstance(free, Ok)
        assert isinstance(free, Ok)
        assert isinstance(free.value.state, ChargeResponse)
        self.assertEqual(free.value.state.status, "issued")
        self.assertEqual(free.value.state.amount, Decimal("0.00"))
        self.assertEqual(free.value.state.balance.state, "paid")
        self.assertEqual(free.value.state.balance.outstanding, Decimal("0.00"))
        self.assertEqual(free.value.state.created_at, now)
        self.assertEqual(free.value.state.issued_at, now)


if __name__ == "__main__":
    unittest.main()
