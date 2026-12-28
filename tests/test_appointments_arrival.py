import ast
import os
import unittest
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
)
os.environ.setdefault(
    "API_SYNC_SIGNING_KEY",
    "fixture-local-dev-sync-signing-key-only-2026",
)

from pydantic import SecretStr, ValidationError

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    ClinicalPermissions,
)
from src.api.accounts.domain.errors import AccountRuleError
from src.api.accounts.domain.policies import operation_policies, policy_allows
from src.api.appointments.application import appointments_cases
from src.api.appointments.application import snapshot_cases as appointment_snapshots
from src.api.appointments.domain.appointments import (
    AppointmentHistoryProjection,
    AppointmentHistoryResponse,
    AppointmentInterval,
    AppointmentQuery,
    AppointmentReasonPayload,
    AppointmentResponse,
    EmptyAppointmentPayload,
)
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.sync.application import download_cases, events_cases
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.domain.downloads import SyncPosition, SyncWindow
from src.api.sync.domain.events import EventConnection, EventStatus
from src.api.sync.domain.operations import APPOINTMENT_SCHEMAS
from src.core import Err, Ok
from src.core.services.pg_notifications import notifications
from src.core.services.sync_signatures import sign_position

ROOT = Path(__file__).resolve().parents[1]
BASE_TIME = datetime(2026, 12, 28, 13, 0, tzinfo=UTC)


def _make_context(
    *,
    owner: bool = False,
    account_id=None,
    user_id=None,
    device_id=None,
    clinical_permissions: ClinicalPermissions | None = None,
) -> AccountContext:
    account_id = account_id or uuid7()
    user_id = user_id or uuid7()
    device_id = device_id or uuid7()
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=user_id, device_id=device_id, token_id=uuid7()
        ),
        account=AccountResponse(
            id=account_id,
            kind="independent",
            owner_user_id=user_id if owner else uuid7(),
            display_name="Consultorio General",
            time_zone="America/Caracas",
            location_name="Consultorio",
            location_address="Av. 1",
            location_country="VE",
            location_state="Lara",
            location_city="Barquisimeto",
            status="active",
            no_show_grace_minutes=15,
            created_at=BASE_TIME - timedelta(days=5),
            updated_at=BASE_TIME - timedelta(days=5),
            version=1,
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=clinical_permissions or ClinicalPermissions(),
    )


def _make_appointment_row(
    account_id,
    *,
    appointment_id=None,
    status: str = "scheduled",
    confirmed_at: datetime | None = None,
    arrival_status: str = "not_arrived",
    arrived_at: datetime | None = None,
    consultation_started_at: datetime | None = None,
    checked_out_at: datetime | None = None,
    starts_at: datetime = BASE_TIME,
    ends_at: datetime = BASE_TIME + timedelta(minutes=30),
    version: int = 1,
    booking_reason: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=appointment_id or uuid7(),
        account_id=account_id,
        patient_id=uuid7(),
        professional_id=uuid7(),
        service_id=uuid7(),
        responsible_contact_id=None,
        booking_reason=booking_reason,
        starts_at=starts_at,
        ends_at=ends_at,
        status=status,
        confirmed_at=confirmed_at,
        arrival_status=arrival_status,
        arrived_at=arrived_at,
        consultation_started_at=consultation_started_at,
        checked_out_at=checked_out_at,
        version=version,
        service_name_snapshot="Consulta General",
        offered_duration_minutes_snapshot=30,
        professional_name_snapshot="Dr. Demo",
        location_name_snapshot="Consultorio",
        location_address_snapshot="Av. 1",
        location_country_snapshot="VE",
        location_state_snapshot="Lara",
        location_city_snapshot="Barquisimeto",
        time_zone_snapshot="America/Caracas",
        date_added=BASE_TIME - timedelta(hours=2),
        date_updated=BASE_TIME - timedelta(hours=2),
    )


class AppointmentArrivalSchemaTests(unittest.TestCase):
    def test_defaults_and_history_actions_and_query_filter(self):
        base = {
            "id": str(uuid7()),
            "accountId": str(uuid7()),
            "patientId": str(uuid7()),
            "professionalId": str(uuid7()),
            "serviceId": str(uuid7()),
            "responsibleContactId": None,
            "startsAt": "2026-12-28T13:00:00Z",
            "endsAt": "2026-12-28T13:30:00Z",
            "status": "scheduled",
            "confirmedAt": None,
            "version": 1,
            "serviceNameSnapshot": "Consulta",
            "offeredDurationMinutesSnapshot": 30,
            "professionalNameSnapshot": "Dr. Demo",
            "locationNameSnapshot": "Sede",
            "locationAddressSnapshot": "Av. 1",
            "locationCountrySnapshot": "VE",
            "locationStateSnapshot": "Lara",
            "locationCitySnapshot": "Barquisimeto",
            "timeZoneSnapshot": "America/Caracas",
            "createdAt": "2026-12-28T11:00:00Z",
            "updatedAt": "2026-12-28T11:00:00Z",
        }
        model = AppointmentResponse.model_validate(base)
        self.assertEqual(model.arrival_status, "not_arrived")
        self.assertIsNone(model.arrived_at)
        self.assertIsNone(model.consultation_started_at)
        self.assertIsNone(model.checked_out_at)

        # Invalid timestamp combinations
        invalid_cases = (
            {"arrivalStatus": "not_arrived", "arrivedAt": "2026-12-28T12:55:00Z"},
            {"arrivalStatus": "waiting", "arrivedAt": None},
            {
                "arrivalStatus": "waiting",
                "arrivedAt": "2026-12-28T12:55:00Z",
                "consultationStartedAt": "2026-12-28T13:00:00Z",
            },
            {"arrivalStatus": "in_consultation", "consultationStartedAt": None},
            {
                "arrivalStatus": "in_consultation",
                "arrivedAt": "2026-12-28T13:05:00Z",
                "consultationStartedAt": "2026-12-28T13:00:00Z",
            },
            {
                "arrivalStatus": "in_consultation",
                "consultationStartedAt": "2026-12-28T13:00:00Z",
                "checkedOutAt": "2026-12-28T13:20:00Z",
            },
            {
                "arrivalStatus": "checked_out",
                "consultationStartedAt": "2026-12-28T13:00:00Z",
                "checkedOutAt": None,
            },
            {
                "arrivalStatus": "checked_out",
                "consultationStartedAt": "2026-12-28T13:20:00Z",
                "checkedOutAt": "2026-12-28T13:10:00Z",
            },
            {
                "status": "cancelled",
                "arrivalStatus": "waiting",
                "arrivedAt": "2026-12-28T12:55:00Z",
            },
            {
                "status": "no_show",
                "arrivalStatus": "waiting",
                "arrivedAt": "2026-12-28T12:55:00Z",
            },
            {
                "status": "no_show",
                "arrivalStatus": "in_consultation",
                "consultationStartedAt": "2026-12-28T13:00:00Z",
            },
            {
                "status": "completed",
                "arrivalStatus": "waiting",
                "arrivedAt": "2026-12-28T12:55:00Z",
            },
        )
        for patch_data in invalid_cases:
            with self.subTest(patch=patch_data), self.assertRaises(ValidationError):
                AppointmentResponse.model_validate({**base, **patch_data})

        # Checked-out serializes startsAt/endsAt AND optional timestamps to UTC Z
        checked_out = AppointmentResponse.model_validate(
            {
                **base,
                "startsAt": "2026-12-28T09:00:00-04:00",
                "endsAt": "2026-12-28T09:30:00-04:00",
                "status": "completed",
                "arrivalStatus": "checked_out",
                "arrivedAt": "2026-12-28T08:50:00-04:00",
                "consultationStartedAt": "2026-12-28T09:00:00-04:00",
                "checkedOutAt": "2026-12-28T09:25:00-04:00",
            }
        )
        dumped = checked_out.model_dump(mode="json", by_alias=True)
        self.assertEqual(dumped["startsAt"], "2026-12-28T13:00:00Z")
        self.assertEqual(dumped["endsAt"], "2026-12-28T13:30:00Z")
        self.assertEqual(dumped["arrivedAt"], "2026-12-28T12:50:00Z")
        self.assertEqual(dumped["consultationStartedAt"], "2026-12-28T13:00:00Z")
        self.assertEqual(dumped["checkedOutAt"], "2026-12-28T13:25:00Z")

        # History accepts the three new actions
        for action, arr_status, arr_at, start_at, out_at in (
            ("checked_in", "waiting", "2026-12-28T12:50:00Z", None, None),
            (
                "consultation_started",
                "in_consultation",
                "2026-12-28T12:50:00Z",
                "2026-12-28T13:00:00Z",
                None,
            ),
            (
                "checked_out",
                "checked_out",
                "2026-12-28T12:50:00Z",
                "2026-12-28T13:00:00Z",
                "2026-12-28T13:25:00Z",
            ),
        ):
            history = AppointmentHistoryResponse.model_validate(
                {
                    **{
                        k: v
                        for k, v in base.items()
                        if k
                        not in (
                            "id",
                            "patientId",
                            "professionalId",
                            "serviceId",
                            "createdAt",
                            "updatedAt",
                        )
                    },
                    "appointmentId": base["id"],
                    "action": action,
                    "actorKind": "staff",
                    "actorUserId": str(uuid7()),
                    "actorContactPersonId": None,
                    "changeReason": None,
                    "changedAt": "2026-12-28T13:25:00Z",
                    "arrivalStatus": arr_status,
                    "arrivedAt": arr_at,
                    "consultationStartedAt": start_at,
                    "checkedOutAt": out_at,
                }
            )
            self.assertEqual(history.action, action)

        query = AppointmentQuery.model_validate(
            {
                "from": "2026-12-28T00:00:00Z",
                "until": "2026-12-29T00:00:00Z",
                "arrivalStatus": "waiting",
            }
        )
        self.assertEqual(query.arrival_status, "waiting")

    def test_policies_and_capabilities_include_arrival_actions(self):
        actions = (
            "CheckInAppointment",
            "StartAppointmentConsultation",
            "CheckOutAppointment",
        )
        caps = get_capabilities()
        assert isinstance(caps, Ok)
        catalog = caps.value.operation_catalog
        policies = operation_policies()
        member = _make_context(owner=False)
        owner = _make_context(owner=True)

        for action in actions:
            self.assertIn(action, catalog)
            self.assertIn(action, APPOINTMENT_SCHEMAS)
            self.assertIs(APPOINTMENT_SCHEMAS[action], EmptyAppointmentPayload)
            self.assertEqual(policies[action].object_rule, "appointment")
            self.assertFalse(policies[action].owner_only)
            self.assertTrue(policy_allows(member, action))
            self.assertTrue(policy_allows(owner, action))

    def test_appointments_module_billing_import_isolated_to_cancel(self):
        appointments_dir = ROOT / "src/api/appointments"
        billing_imports: list[tuple[str, int, str]] = []

        for path in appointments_dir.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and "billing" in (
                    node.module or ""
                ):
                    billing_imports.append((path.name, node.lineno, node.module or ""))
                elif isinstance(node, ast.Import):
                    billing_imports.extend(
                        (path.name, node.lineno, alias.name)
                        for alias in node.names
                        if "billing" in alias.name
                    )

        self.assertEqual(
            len(billing_imports), 1, f"Unexpected billing imports: {billing_imports}"
        )
        filename, target_line, module_name = billing_imports[0]
        self.assertEqual(filename, "appointments_cases.py")
        self.assertEqual(module_name, "src.api.billing.application.grant_cases")

        cases_tree = ast.parse(
            (appointments_dir / "application/appointments_cases.py").read_text(
                encoding="utf-8"
            )
        )
        guarded = False
        for node in ast.walk(cases_tree):
            if isinstance(node, ast.If):
                test_src = ast.unparse(node.test)
                if test_src == "action == 'CancelAppointment'":
                    for inner in ast.walk(node):
                        if (
                            isinstance(inner, ast.ImportFrom)
                            and inner.lineno == target_line
                        ):
                            guarded = True
        self.assertTrue(
            guarded, "Billing import must live strictly inside CancelAppointment branch"
        )


class AppointmentArrivalWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def _run_op(
        self,
        context: AccountContext,
        row: SimpleNamespace,
        action: str,
        payload,
        now: datetime,
        *,
        revoke_mock: AsyncMock | None = None,
    ):
        history_entries: list[dict[str, object]] = []

        async def fake_revise(_db, current, values, ts):
            for key, val in values.items():
                setattr(current, key, val)
            current.version += 1
            current.date_updated = ts
            return current

        async def fake_append(_db, values):
            history_entries.append(values)
            return SimpleNamespace(**values)

        revoke = revoke_mock if revoke_mock is not None else AsyncMock()
        with (
            patch.object(
                appointments_cases.dao_appointments,
                "get_by",
                AsyncMock(return_value=row),
            ),
            patch.object(
                appointments_cases.dao_appointments,
                "server_time",
                AsyncMock(return_value=now),
            ),
            patch.object(
                appointments_cases.dao_appointments,
                "revise",
                AsyncMock(side_effect=fake_revise),
            ),
            patch.object(
                appointments_cases.dao_histories,
                "append",
                AsyncMock(side_effect=fake_append),
            ),
            patch(
                "src.api.billing.application.grant_cases.revoke_appointment_grants",
                revoke,
            ),
        ):
            result = await appointments_cases.apply_appointment_operation(
                None, context, action, row.id, row.version, payload
            )
        return result, history_entries, revoke

    async def test_reception_and_doctor_flow_and_checkout_after_completed(self):
        context = _make_context(owner=False)
        row = _make_appointment_row(
            context.account.id,
            status="confirmed",
            confirmed_at=BASE_TIME - timedelta(hours=1),
        )
        t_arrive = BASE_TIME - timedelta(minutes=10)
        t_start = BASE_TIME + timedelta(minutes=2)
        t_complete = BASE_TIME + timedelta(minutes=20)
        t_out = BASE_TIME + timedelta(minutes=25)

        r1, h1, rev1 = await self._run_op(
            context, row, "CheckInAppointment", EmptyAppointmentPayload(), t_arrive
        )
        assert isinstance(r1, Ok)
        self.assertEqual(row.status, "confirmed")
        self.assertEqual(row.arrival_status, "waiting")
        self.assertEqual(row.arrived_at, t_arrive)
        self.assertIsNone(row.consultation_started_at)
        self.assertIsNone(row.checked_out_at)
        self.assertEqual(h1[0]["action"], "checked_in")
        self.assertEqual(r1.value.changes[0].audience, "members")
        rev1.assert_not_awaited()

        r2, h2, rev2 = await self._run_op(
            context,
            row,
            "StartAppointmentConsultation",
            EmptyAppointmentPayload(),
            t_start,
        )
        self.assertIsInstance(r2, Ok)
        self.assertEqual(row.status, "confirmed")
        self.assertEqual(row.arrival_status, "in_consultation")
        self.assertEqual(row.arrived_at, t_arrive)
        self.assertEqual(row.consultation_started_at, t_start)
        self.assertIsNone(row.checked_out_at)
        self.assertEqual(h2[0]["action"], "consultation_started")
        rev2.assert_not_awaited()

        # Doctor completes appointment while still in_consultation
        r3, h3, _ = await self._run_op(
            context, row, "CompleteAppointment", AppointmentReasonPayload(), t_complete
        )
        self.assertIsInstance(r3, Ok)
        self.assertEqual(row.status, "completed")
        self.assertEqual(row.arrival_status, "in_consultation")
        self.assertEqual(row.arrived_at, t_arrive)
        self.assertEqual(row.consultation_started_at, t_start)
        self.assertEqual(h3[0]["action"], "completed")

        # Reception checks out AFTER status is already completed
        r4, h4, rev4 = await self._run_op(
            context, row, "CheckOutAppointment", EmptyAppointmentPayload(), t_out
        )
        self.assertIsInstance(r4, Ok)
        self.assertEqual(row.status, "completed")
        self.assertEqual(row.arrival_status, "checked_out")
        self.assertEqual(row.checked_out_at, t_out)
        self.assertEqual(h4[0]["action"], "checked_out")
        rev4.assert_not_awaited()

    async def test_checkout_also_allowed_while_scheduled_or_confirmed(self):
        context = _make_context(owner=False)
        for status in ("scheduled", "confirmed"):
            with self.subTest(status=status):
                row = _make_appointment_row(
                    context.account.id,
                    status=status,
                    confirmed_at=BASE_TIME - timedelta(hours=1)
                    if status == "confirmed"
                    else None,
                    arrival_status="in_consultation",
                    consultation_started_at=BASE_TIME,
                )
                r, h, rev = await self._run_op(
                    context,
                    row,
                    "CheckOutAppointment",
                    EmptyAppointmentPayload(),
                    BASE_TIME + timedelta(minutes=15),
                )
                self.assertIsInstance(r, Ok)
                self.assertEqual(row.status, status)
                self.assertEqual(row.arrival_status, "checked_out")
                self.assertEqual(h[0]["action"], "checked_out")
                rev.assert_not_awaited()

    async def test_solo_doctor_can_start_and_complete_from_not_arrived(self):
        context = _make_context(owner=True)

        # Path A: Start directly from not_arrived (arrived_at remains None)
        row_a = _make_appointment_row(context.account.id, status="scheduled")
        r_start, h_start, rev_start = await self._run_op(
            context,
            row_a,
            "StartAppointmentConsultation",
            EmptyAppointmentPayload(),
            BASE_TIME,
        )
        self.assertIsInstance(r_start, Ok)
        self.assertEqual(row_a.arrival_status, "in_consultation")
        self.assertIsNone(row_a.arrived_at)
        self.assertEqual(row_a.consultation_started_at, BASE_TIME)
        self.assertEqual(h_start[0]["action"], "consultation_started")
        rev_start.assert_not_awaited()

        # Path B: Complete directly from not_arrived without CheckIn
        row_b = _make_appointment_row(context.account.id, status="scheduled")
        r_complete, h_complete, _ = await self._run_op(
            context,
            row_b,
            "CompleteAppointment",
            AppointmentReasonPayload(),
            BASE_TIME + timedelta(minutes=10),
        )
        self.assertIsInstance(r_complete, Ok)
        self.assertEqual(row_b.status, "completed")
        self.assertEqual(row_b.arrival_status, "not_arrived")
        self.assertIsNone(row_b.arrived_at)
        self.assertEqual(h_complete[0]["action"], "completed")

    async def test_cross_state_rejection_matrix(self):
        context = _make_context(owner=False)
        t_wait = BASE_TIME - timedelta(minutes=10)
        t_start = BASE_TIME
        t_out = BASE_TIME + timedelta(minutes=20)
        cases = (
            # CheckIn forbidden on terminal statuses and non-not_arrived
            ("CheckInAppointment", "cancelled", "not_arrived", None, None, None),
            ("CheckInAppointment", "completed", "not_arrived", None, None, None),
            ("CheckInAppointment", "no_show", "not_arrived", None, None, None),
            ("CheckInAppointment", "scheduled", "waiting", t_wait, None, None),
            ("CheckInAppointment", "scheduled", "in_consultation", None, t_start, None),
            ("CheckInAppointment", "scheduled", "checked_out", None, t_start, t_out),
            # Start forbidden on terminal statuses and already started/checked_out
            (
                "StartAppointmentConsultation",
                "cancelled",
                "not_arrived",
                None,
                None,
                None,
            ),
            (
                "StartAppointmentConsultation",
                "completed",
                "not_arrived",
                None,
                None,
                None,
            ),
            (
                "StartAppointmentConsultation",
                "no_show",
                "not_arrived",
                None,
                None,
                None,
            ),
            (
                "StartAppointmentConsultation",
                "scheduled",
                "in_consultation",
                None,
                t_start,
                None,
            ),
            (
                "StartAppointmentConsultation",
                "scheduled",
                "checked_out",
                None,
                t_start,
                t_out,
            ),
            # CheckOut forbidden on cancelled/no_show and non-in_consultation
            ("CheckOutAppointment", "cancelled", "not_arrived", None, None, None),
            ("CheckOutAppointment", "no_show", "not_arrived", None, None, None),
            ("CheckOutAppointment", "scheduled", "not_arrived", None, None, None),
            ("CheckOutAppointment", "confirmed", "waiting", t_wait, None, None),
            ("CheckOutAppointment", "completed", "checked_out", None, t_start, t_out),
            # Cancel forbidden while in_consultation and checked_out
            (
                "CancelAppointment",
                "scheduled",
                "in_consultation",
                t_wait,
                t_start,
                None,
            ),
            ("CancelAppointment", "confirmed", "in_consultation", None, t_start, None),
            ("CancelAppointment", "scheduled", "checked_out", t_wait, t_start, t_out),
            ("CancelAppointment", "confirmed", "checked_out", None, t_start, t_out),
            # Reschedule forbidden while in_consultation and checked_out (no bypass to Cancel)
            (
                "RescheduleAppointment",
                "scheduled",
                "in_consultation",
                t_wait,
                t_start,
                None,
            ),
            (
                "RescheduleAppointment",
                "confirmed",
                "checked_out",
                t_wait,
                t_start,
                t_out,
            ),
            # Confirm forbidden once patient has arrived / started / checked_out
            ("ConfirmAppointment", "scheduled", "waiting", t_wait, None, None),
            ("ConfirmAppointment", "scheduled", "in_consultation", None, t_start, None),
            ("ConfirmAppointment", "scheduled", "checked_out", None, t_start, t_out),
            # MarkAppointmentNoShow forbidden once patient has arrived / started / checked_out
            ("MarkAppointmentNoShow", "scheduled", "waiting", t_wait, None, None),
            (
                "MarkAppointmentNoShow",
                "confirmed",
                "in_consultation",
                t_wait,
                t_start,
                None,
            ),
            (
                "MarkAppointmentNoShow",
                "scheduled",
                "checked_out",
                t_wait,
                t_start,
                t_out,
            ),
            # Complete forbidden from waiting (would leave appointment stuck)
            ("CompleteAppointment", "scheduled", "waiting", t_wait, None, None),
            ("CompleteAppointment", "confirmed", "waiting", t_wait, None, None),
        )
        for action, status, arrival, arr_at, start_at, out_at in cases:
            with self.subTest(action=action, status=status, arrival=arrival):
                row = _make_appointment_row(
                    context.account.id,
                    status=status,
                    confirmed_at=BASE_TIME - timedelta(hours=1)
                    if status == "confirmed"
                    else None,
                    arrival_status=arrival,
                    arrived_at=arr_at,
                    consultation_started_at=start_at,
                    checked_out_at=out_at,
                )
                if action in (
                    "CancelAppointment",
                    "CompleteAppointment",
                    "MarkAppointmentNoShow",
                ):
                    payload = AppointmentReasonPayload()
                elif action == "RescheduleAppointment":
                    payload = AppointmentInterval(
                        starts_at=BASE_TIME + timedelta(days=1),
                        ends_at=BASE_TIME + timedelta(days=1, minutes=30),
                    )
                else:
                    payload = EmptyAppointmentPayload()
                result, histories, revoke = await self._run_op(
                    context, row, action, payload, BASE_TIME + timedelta(minutes=30)
                )
                assert isinstance(result, Err) and isinstance(
                    result.error, AccountRuleError
                )
                self.assertEqual(result.error.code, "INVALID_STATE_TRANSITION")
                self.assertEqual(histories, [])
                revoke.assert_not_awaited()

    async def test_clock_skew_is_clamped_monotonically_without_bypassing_time_gates(
        self,
    ):
        context = _make_context(owner=False)
        t_arrive = BASE_TIME + timedelta(minutes=5)
        row = _make_appointment_row(
            context.account.id,
            status="confirmed",
            confirmed_at=BASE_TIME - timedelta(hours=1),
            arrival_status="waiting",
            arrived_at=t_arrive,
        )
        row.date_updated = t_arrive

        # Worker clock slightly behind row.date_updated clamps cleanly to row.date_updated
        r_start, h_start, _ = await self._run_op(
            context,
            row,
            "StartAppointmentConsultation",
            EmptyAppointmentPayload(),
            t_arrive - timedelta(seconds=3),
        )
        self.assertIsInstance(r_start, Ok)
        self.assertEqual(row.consultation_started_at, t_arrive)
        self.assertEqual(row.date_updated, t_arrive)
        self.assertEqual(h_start[0]["changed_at"], t_arrive)

        # Premature CompleteAppointment / MarkAppointmentNoShow still reject against raw now
        row_early = _make_appointment_row(context.account.id, status="scheduled")
        row_early.date_updated = BASE_TIME + timedelta(minutes=1)
        r_comp, _, _ = await self._run_op(
            context,
            row_early,
            "CompleteAppointment",
            AppointmentReasonPayload(),
            BASE_TIME - timedelta(seconds=1),
        )
        assert isinstance(r_comp, Err) and isinstance(r_comp.error, AccountRuleError)
        self.assertEqual(r_comp.error.code, "INVALID_STATE_TRANSITION")

        r_ns, _, _ = await self._run_op(
            context,
            row_early,
            "MarkAppointmentNoShow",
            AppointmentReasonPayload(),
            BASE_TIME + timedelta(minutes=14),
        )
        assert isinstance(r_ns, Err) and isinstance(r_ns.error, AccountRuleError)
        self.assertEqual(r_ns.error.code, "INVALID_STATE_TRANSITION")

    async def test_reschedule_and_cancel_reset_arrival_state(self):
        context = _make_context(owner=False)

        # Cancel from waiting resets arrival_status and clears timestamps, keeping D28 grant revocation
        cancel_row = _make_appointment_row(
            context.account.id,
            status="confirmed",
            confirmed_at=BASE_TIME - timedelta(hours=1),
            arrival_status="waiting",
            arrived_at=BASE_TIME - timedelta(minutes=5),
        )
        cancel_res, cancel_hist, cancel_revoke = await self._run_op(
            context,
            cancel_row,
            "CancelAppointment",
            AppointmentReasonPayload(change_reason="Paciente se retiró"),
            BASE_TIME + timedelta(minutes=5),
        )
        self.assertIsInstance(cancel_res, Ok)
        self.assertEqual(cancel_row.status, "cancelled")
        self.assertEqual(cancel_row.arrival_status, "not_arrived")
        self.assertIsNone(cancel_row.arrived_at)
        self.assertIsNone(cancel_row.consultation_started_at)
        self.assertIsNone(cancel_row.checked_out_at)
        self.assertEqual(cancel_hist[0]["action"], "cancelled")
        cancel_revoke.assert_awaited_once()

        # Reschedule from waiting resets arrival_status and clears arrived_at
        resched_row = _make_appointment_row(
            context.account.id,
            status="confirmed",
            confirmed_at=BASE_TIME - timedelta(hours=1),
            arrival_status="waiting",
            arrived_at=BASE_TIME - timedelta(minutes=10),
        )
        new_interval = AppointmentInterval(
            starts_at=BASE_TIME + timedelta(days=1),
            ends_at=BASE_TIME + timedelta(days=1, minutes=30),
        )
        patient_ok = Ok(
            SimpleNamespace(
                identification_basis="own_document",
                phone_code="+58",
                phone="4120000000",
            )
        )
        with (
            patch.object(
                appointments_cases,
                "booking_patient",
                AsyncMock(return_value=patient_ok),
            ),
            patch.object(
                appointments_cases,
                "booking_responsible",
                AsyncMock(return_value=Ok(None)),
            ),
            patch.object(
                appointments_cases, "booking_service", AsyncMock(return_value=Ok(None))
            ),
            patch.object(appointments_cases, "occupancy", AsyncMock(return_value=())),
            patch.object(
                appointments_cases,
                "available_schedule",
                AsyncMock(return_value=Ok([new_interval])),
            ),
        ):
            r_resched, h_resched, rev_resched = await self._run_op(
                context,
                resched_row,
                "RescheduleAppointment",
                new_interval,
                BASE_TIME + timedelta(minutes=25),
            )
        self.assertIsInstance(r_resched, Ok)
        self.assertEqual(resched_row.status, "scheduled")
        self.assertIsNone(resched_row.confirmed_at)
        self.assertEqual(resched_row.arrival_status, "not_arrived")
        self.assertIsNone(resched_row.arrived_at)
        self.assertIsNone(resched_row.consultation_started_at)
        self.assertIsNone(resched_row.checked_out_at)
        self.assertEqual(h_resched[0]["action"], "rescheduled")
        rev_resched.assert_not_awaited()

    async def test_sync_snapshot_delta_and_sse_notify_include_arrival_fields(self):
        context = _make_context(
            owner=False,
            clinical_permissions=ClinicalPermissions(encounters="none"),
        )
        t_arrive = BASE_TIME - timedelta(minutes=10)
        row = _make_appointment_row(
            context.account.id,
            status="confirmed",
            confirmed_at=BASE_TIME - timedelta(hours=1),
            arrival_status="waiting",
            arrived_at=t_arrive,
            version=2,
            booking_reason="Motivo privado que no debe filtrarse",
        )
        state = AppointmentResponse.model_validate(
            appointments_cases.appointment_response(row)
        )
        self.assertNotIn("bookingReason", state.model_dump(mode="json", by_alias=True))
        hist_item = AppointmentHistoryResponse.model_validate(
            {
                **appointments_cases.appointment_state_response(row),
                "appointment_id": row.id,
                "account_id": row.account_id,
                "action": "checked_in",
                "actor_kind": "staff",
                "actor_user_id": context.actor.user_id,
                "actor_contact_person_id": None,
                "change_reason": None,
                "changed_at": t_arrive,
            }
        )
        projection = AppointmentHistoryProjection(
            appointment_id=row.id,
            account_id=row.account_id,
            version=2,
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            items=[hist_item],
        )
        window = SyncWindow(
            starts_at=BASE_TIME - timedelta(days=1),
            ends_at=BASE_TIME + timedelta(days=7),
            appointments_from=date(2026, 12, 27),
            appointments_until=date(2027, 1, 4),
            time_zone="America/Caracas",
        )

        # Snapshot projection
        with (
            patch.object(
                appointment_snapshots.dao_appointments,
                "page",
                AsyncMock(return_value=([row], 1)),
            ),
            patch.object(
                appointment_snapshots,
                "captured_histories",
                AsyncMock(return_value={(row.id, 2): projection}),
            ),
        ):
            snap_items = await appointment_snapshots.snapshot_appointments(
                None, context, window
            )

        self.assertEqual(
            [i.entity_type for i in snap_items], ["appointment", "appointment_history"]
        )
        snap_appt_json = snap_items[0].state.model_dump(mode="json", by_alias=True)
        self.assertEqual(snap_appt_json["arrivalStatus"], "waiting")
        self.assertEqual(snap_appt_json["arrivedAt"], "2026-12-28T12:50:00Z")
        self.assertNotIn("bookingReason", snap_appt_json)

        # Delta read_changes projection
        secret = "fixture-arrival-sync-key"
        position = SyncPosition(
            account_id=context.account.id,
            user_id=context.actor.user_id,
            device_id=context.actor.device_id,
            audience="members",
            clinical_sections=[],
            permission_epoch=1,
            sequence=1,
            window=window,
            issued_at=BASE_TIME - timedelta(minutes=30),
            expires_at=BASE_TIME + timedelta(days=30),
        )
        cursor = sign_position(
            position.model_dump_json(by_alias=True).encode("utf-8"),
            secret.encode("utf-8"),
        )
        change_row = SimpleNamespace(
            account_id=context.account.id,
            sequence=2,
            ordinal=1,
            group_id=uuid7(),
            group_size=1,
            source_account_id=context.account.id,
            actor_user_id=context.actor.user_id,
            operation_id=uuid7(),
            entity_type="appointment",
            entity_key=str(row.id),
            entity_version=2,
            change_kind="upsert",
            audience="members",
            projection_json=state.model_dump(mode="json", by_alias=True),
            previous_starts_at=row.starts_at,
            previous_ends_at=row.ends_at,
            accepted_at=t_arrive,
        )
        head = SimpleNamespace(
            account_id=context.account.id,
            last_sequence=2,
            retained_from_sequence=1,
            permission_epoch=1,
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with ExitStack() as stack:
            stack.enter_context(patch.object(download_cases, "transaction", fake_tx))
            stack.enter_context(
                patch.object(
                    download_cases,
                    "authorized_context",
                    AsyncMock(return_value=Ok((context, head))),
                )
            )
            stack.enter_context(
                patch.object(
                    download_cases.api_settings, "sync_signing_key", SecretStr(secret)
                )
            )
            stack.enter_context(
                patch.object(
                    download_cases.dao_heads,
                    "get_server_time",
                    AsyncMock(return_value=BASE_TIME),
                )
            )
            stack.enter_context(
                patch.object(
                    download_cases.dao_changes,
                    "groups_after",
                    AsyncMock(return_value=([change_row], False)),
                )
            )
            stack.enter_context(
                patch.object(
                    download_cases,
                    "captured_histories",
                    AsyncMock(return_value={(row.id, 2): projection}),
                )
            )
            page_result = await download_cases.read_changes(
                None, "tok", context.account.id, cursor
            )

        assert isinstance(page_result, Ok)
        changes = page_result.value.groups[0].changes
        self.assertEqual(
            [c.entity_type for c in changes], ["appointment", "appointment_history"]
        )
        assert isinstance(changes[0].state, AppointmentResponse)
        assert isinstance(changes[1].state, AppointmentHistoryProjection)
        self.assertEqual(changes[0].state.arrival_status, "waiting")
        self.assertEqual(changes[1].state.items[0].action, "checked_in")

        # SSE stream emits changes_available when sequence advances after arrival mutation
        @asynccontextmanager
        async def fake_session():
            yield None

        slot = notifications.subscribe(str(context.account.id))
        conn = EventConnection(lease_id=uuid7(), position=position)
        streamed = []
        try:
            with (
                patch.object(events_cases, "session", fake_session),
                patch.object(
                    events_cases,
                    "event_status",
                    AsyncMock(
                        return_value=Ok(
                            EventStatus(
                                sequence=2,
                                cursor="next-cursor",
                                server_time=BASE_TIME,
                            )
                        )
                    ),
                ),
            ):
                async for event in events_cases.stream_events("tok", conn, slot):
                    streamed.append(event)
                    if event.event == "changes_available":
                        break
        finally:
            notifications.unsubscribe(str(context.account.id), slot)

        self.assertEqual(
            [e.event for e in streamed], ["heartbeat", "changes_available"]
        )
        self.assertEqual(streamed[1].event_id, "2")


if __name__ == "__main__":
    unittest.main()
