import os
import unittest
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import get_args, get_type_hints
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://test:test@localhost:5432/test",
)

from pydantic import ValidationError

from src.api.accounts.domain.accounts import AccountChange, AccountContext, AccountResponse
from src.api.appointments.application import snapshot_cases as appointment_snapshots
from src.api.appointments.domain.appointments import AppointmentHistoryProjection
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.clinical_records.application import entries_cases
from src.api.sync.application.download_cases import CLINICAL_AUDIENCES, clinical_change_allowed, visible_change
from src.api.sync.domain.downloads import ChangeGroup, ChangeQuery, SnapshotRequest, SnapshotResponse, SyncChange, SyncPosition, SyncWindow
from src.api.sync.domain.events import Heartbeat
from src.core.services.sync_signatures import sign_position, verify_position


class DownloadSchemaTests(unittest.TestCase):
    def test_projection_catalog_covers_entities_and_filters_roles_and_sections(self):
        from src.api.accounts.domain.policies import projection_allowed, projection_audiences
        from src.api.sync.domain.downloads import PROJECTION_SCHEMAS

        self.assertEqual(set(projection_audiences()), set(PROJECTION_SCHEMAS))
        for entity in ("account_device", "membership", "invitation", "service"):
            self.assertFalse(projection_allowed(entity, None, False, []))
            self.assertTrue(projection_allowed(entity, None, True, []))
        for entity, section in (
            ("patient_clinical_profile", "profile"), ("patient_condition", "conditions"),
            ("patient_allergy_intolerance", "allergies"), ("clinical_encounter", "encounters"),
            ("patient_note", "notes"), ("patient_measurement", "measurements"),
            ("patient_immunization", "immunizations"), ("patient_antecedent", "antecedents"),
            ("declared_medication", "declared_medications"),
            ("care_plan", "care_plans"), ("care_plan_goal", "care_plans"),
            ("care_plan_action", "care_plans"), ("care_plan_review", "care_plans"),
            ("diagnostic_report", "diagnostic_reports"),
            ("diagnostic_report_result", "diagnostic_reports"),
            ("report_attachment", "diagnostic_reports"),
            ("specialty_template", "specialty_templates"),
            ("specialty_record", "specialty_templates"),
            ("dental_finding", "specialty_templates"),
            ("dental_treatment", "specialty_templates"),
        ):
            for level in ("none", "read", "read_write"):
                sections = [] if level == "none" else [section]
                self.assertEqual(projection_allowed(entity, None, False, sections), level != "none")
                self.assertEqual(projection_allowed(entity, "clinical_" + section, False, sections), level != "none")
        for section in ("conditions", "allergies"):
            self.assertTrue(projection_allowed("patient_clinical_section_review", None, False, [section], section))
        self.assertFalse(projection_allowed("patient_clinical_section_review", None, True, ["conditions"]))
        self.assertFalse(projection_allowed("patient_note", "clinical_conditions", True, ["conditions"]))
        self.assertFalse(projection_allowed("unknown", "members", True, []))
        self.assertFalse(clinical_change_allowed("unknown", []))

    def test_public_instants_use_utc_z_with_an_offset_input(self):
        instant = "2026-11-01T03:00:00-04:00"
        expected = "2026-11-01T07:00:00Z"
        group = ChangeGroup(group_id=uuid7(), operation_id=uuid7(), changes=[], accepted_at=instant)
        self.assertEqual(group.model_dump(mode="json", by_alias=True)["acceptedAt"], expected)
        capture = SnapshotResponse(snapshot_id=uuid7(), account_id=uuid7(), model_revision="api-v1.1", base_cursor="fixture",
                                   window=SyncWindow(appointments_from="2026-11-01", appointments_until="2026-11-02", time_zone="America/Caracas",
                                                     starts_at="2026-11-01T04:00:00Z", ends_at="2026-11-02T04:00:00Z"), expires_at=instant, item_count=0)
        self.assertEqual(capture.model_dump(mode="json", by_alias=True)["expiresAt"], expected)
        self.assertEqual(Heartbeat(server_time=instant).model_dump(mode="json", by_alias=True)["serverTime"], expected)

    def test_snapshot_dates_are_explicit_bounded_and_separate_from_page_parameters(self):
        self.assertIsNone(SnapshotRequest().appointments_from)
        self.assertEqual(SnapshotRequest(appointmentsFrom="2026-11-01").appointments_from.isoformat(), "2026-11-01")
        for data in ({"appointmentsFrom": None}, {"appointmentsFrom": "20261101"}, {"page": 1},
                     {"appointmentsFrom": "2026-11-01", "appointmentsUntil": "2026-11-01"},
                     {"appointmentsFrom": "2026-01-01", "appointmentsUntil": "2028-01-01"}):
            with self.assertRaises(ValidationError):
                SnapshotRequest.model_validate(data)

    def test_mac_rejects_altered_body_signature_wrong_key_and_noncanonical_encoding(self):
        key = b"fictional-signing-key-for-tests-only"
        body = b'{"sequence":12}'
        signed = sign_position(body, key)
        self.assertEqual(verify_position(signed, key), body)
        for value in (signed + "=", "x" + signed, signed[:-1], ".", "é", signed.replace(".", "..")):
            self.assertIsNone(verify_position(value, key))
        self.assertIsNone(verify_position(signed, b"other-key"))

    def test_change_query_requires_only_incremental_cursor(self):
        for value in ({}, {"cursor": "a", "page": 2}, {"cursor": "a", "shows": 1}, {"cursor": "x" * 8193}):
            with self.assertRaises(ValidationError):
                ChangeQuery.model_validate(value)

    def test_cursor_carries_scope_and_fixed_window_and_rejects_unbounded_lifetime(self):
        now = datetime.now(UTC)
        data = dict(account_id=uuid7(), user_id=uuid7(), device_id=uuid7(), audience="members",
                    permission_epoch=1, sequence=0, issued_at=now, expires_at=now + timedelta(days=90),
                    window=SyncWindow(appointments_from="2026-11-01", appointments_until="2026-11-03",
                                      time_zone="America/Caracas", starts_at="2026-11-01T04:00:00Z", ends_at="2026-11-03T04:00:00Z"))
        parsed = SyncPosition.model_validate_json(SyncPosition(**data).model_dump_json(by_alias=True))
        self.assertEqual(parsed.window.time_zone, "America/Caracas")
        for patch in ({"expires_at": now}, {"sequence": -1}, {"permission_epoch": 0}, {"expires_at": now + timedelta(days=91)}):
            with self.assertRaises(ValidationError):
                SyncPosition(**{**data, **patch})

    def test_remove_has_no_state_and_unknown_entity_cannot_leak_a_projection(self):
        data = dict(entity_type="appointment", entity_key=uuid7(), entity_version=2, change_kind="remove", state=None)
        self.assertIsNone(SyncChange(**data).state)
        for patch in ({"change_kind": "upsert"}, {"entity_type": "unknown"}, {"state": {"private": "fixture"}}):
            with self.assertRaises(ValidationError):
                SyncChange(**{**data, **patch})

    def test_every_journal_audience_has_exactly_one_section_rule(self):
        audience_type = get_type_hints(AccountChange)["audience"]
        audiences = set(get_args(audience_type))
        administrative = {"members", "owner"}
        # Closed non-section audiences (D27/D28 billing, D29 clinical_documents,
        # D44 inventory) are never derived from clinical sections.
        closed = {"billing", "clinical_documents", "inventory"}
        self.assertEqual(audiences, administrative | closed | set(CLINICAL_AUDIENCES))
        self.assertFalse(administrative & set(CLINICAL_AUDIENCES))
        self.assertEqual(set(CLINICAL_AUDIENCES.values()), set(get_args(get_type_hints(AccountChange)["audience"])[2:-1]) and {
            "profile", "conditions", "allergies", "encounters", "notes",
            "measurements", "immunizations", "antecedents", "declared_medications", "care_plans", "diagnostic_reports", "specialty_templates",
        })
        for audience in administrative:
            for sections in ([], ["conditions"]):
                self.assertTrue(clinical_change_allowed(audience, sections))
        for sections in ([], ["conditions"], ["notes"]):
            self.assertFalse(clinical_change_allowed("billing", sections))
        for audience, section in CLINICAL_AUDIENCES.items():
            self.assertTrue(clinical_change_allowed(audience, [section]))
            self.assertFalse(clinical_change_allowed(audience, [s for s in CLINICAL_AUDIENCES.values() if s != section]))

    def test_visible_change_normalizes_legacy_section_review_string_key(self):
        patient_id = uuid7()
        reviewer_id = uuid7()
        now = datetime.now(UTC)
        row = SimpleNamespace(
            entity_type="patient_clinical_section_review",
            entity_key=str(patient_id),
            entity_version=1,
            change_kind="upsert",
            projection_json={
                "patientId": str(patient_id),
                "section": "conditions",
                "informationStatus": "none_known",
                "sourceType": "professional",
                "reviewedByUserId": str(reviewer_id),
                "reviewedAt": now.isoformat(),
                "activeCount": 0,
                "version": 1,
                "createdAt": now.isoformat(),
                "updatedAt": now.isoformat(),
            },
        )
        window = SyncWindow(
            appointments_from="2026-11-01",
            appointments_until="2026-11-02",
            time_zone="America/Caracas",
            starts_at="2026-11-01T04:00:00Z",
            ends_at="2026-11-02T04:00:00Z",
        )
        parsed = visible_change(row, window)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(
            parsed.model_dump(mode="json", by_alias=True)["entityKey"],
            {"patientId": str(patient_id), "section": "conditions"},
        )


class SectionReviewChangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_derive_section_review_emits_composite_entity_key(self):
        account_id = uuid7()
        user_id = uuid7()
        patient_id = uuid7()
        now = datetime.now(UTC)
        context = AccountContext(
            actor=AuthenticatedActor(user_id=user_id, device_id=uuid7(), token_id=uuid7()),
            account=AccountResponse(
                id=account_id,
                kind="independent",
                owner_user_id=user_id,
                display_name="Consulta Demo",
                time_zone="America/Caracas",
                location_name="Consultorio",
                location_address="Av. 1",
                location_country="VE",
                location_state="Lara",
                location_city="Barquisimeto",
                status="active",
                no_show_grace_minutes=15,
                created_at=now,
                updated_at=now,
                version=1,
            ),
            device_status="active",
            owner=True,
        )
        fake_reviews = SimpleNamespace(
            get_by=AsyncMock(return_value=entries_cases.Empty),
            add=AsyncMock(),
        )
        fake_histories = SimpleNamespace(add=AsyncMock())
        fake_conditions = SimpleNamespace(active_count=AsyncMock(return_value=1))
        with (
            patch.object(entries_cases, "dao_section_reviews", fake_reviews),
            patch.object(entries_cases, "dao_section_review_histories", fake_histories),
            patch.object(entries_cases, "dao_conditions", fake_conditions),
            patch.object(entries_cases, "clinical_server_time", AsyncMock(return_value=now)),
        ):
            changes = await entries_cases.derive_section_review(
                None,
                context,
                patient_id,
                "conditions",
                uuid7(),
                False,
                True,
            )
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0].entity_type, "patient_clinical_section_review")
        self.assertEqual(
            changes[0].entity_key,
            {"patientId": str(patient_id), "section": "conditions"},
        )


class AppointmentSnapshotRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_snapshot_appointments_projects_multiple_rows_and_histories(self):
        account_id = uuid7()
        user_id = uuid7()
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        context = AccountContext(
            actor=AuthenticatedActor(user_id=user_id, device_id=uuid7(), token_id=uuid7()),
            account=AccountResponse(
                id=account_id,
                kind="independent",
                owner_user_id=user_id,
                display_name="Consulta Demo",
                time_zone="America/Caracas",
                location_name="Consultorio",
                location_address="Av. 1",
                location_country="VE",
                location_state="Lara",
                location_city="Barquisimeto",
                status="active",
                no_show_grace_minutes=15,
                created_at=now,
                updated_at=now,
                version=1,
            ),
            device_status="active",
            owner=True,
        )

        def make_row(offset_hours: int, booking_reason: str | None) -> SimpleNamespace:
            starts = now + timedelta(hours=offset_hours)
            return SimpleNamespace(
                id=uuid7(),
                account_id=account_id,
                patient_id=uuid7(),
                professional_id=uuid7(),
                service_id=uuid7(),
                responsible_contact_id=uuid7(),
                starts_at=starts,
                ends_at=starts + timedelta(minutes=30),
                status="scheduled",
                confirmed_at=None,
                version=1,
                booking_reason=booking_reason,
                service_name_snapshot="Control",
                offered_duration_minutes_snapshot=30,
                professional_name_snapshot="Dra. Demo",
                location_name_snapshot="Consultorio",
                location_address_snapshot="Av. 1",
                location_country_snapshot="VE",
                location_state_snapshot="Lara",
                location_city_snapshot="Barquisimeto",
                time_zone_snapshot="America/Caracas",
                date_added=now,
                date_updated=now,
            )

        rows = [make_row(2, "Control anual"), make_row(4, None)]
        histories = {
            (row.id, row.version): AppointmentHistoryProjection(
                appointment_id=row.id,
                account_id=account_id,
                version=row.version,
                starts_at=row.starts_at,
                ends_at=row.ends_at,
                items=[],
            )
            for row in rows
        }
        window = SyncWindow(
            starts_at=now,
            ends_at=now + timedelta(days=7),
            appointments_from=date(now.year, now.month, now.day),
            appointments_until=(now + timedelta(days=7)).date(),
            time_zone="America/Caracas",
        )
        with (
            patch.object(
                appointment_snapshots.dao_appointments,
                "page",
                AsyncMock(return_value=(rows, 2)),
            ),
            patch.object(
                appointment_snapshots,
                "captured_histories",
                AsyncMock(return_value=histories),
            ),
        ):
            items = await appointment_snapshots.snapshot_appointments(
                None, context, window
            )

        self.assertEqual(
            [item.entity_type for item in items],
            [
                "appointment",
                "appointment_history",
                "appointment_booking_reason",
                "appointment",
                "appointment_history",
            ],
        )
        self.assertIsInstance(items[1].state, AppointmentHistoryProjection)
        self.assertIsInstance(items[4].state, AppointmentHistoryProjection)
        self.assertEqual(items[1].state.appointment_id, rows[0].id)
        self.assertEqual(items[4].state.appointment_id, rows[1].id)


class SnapshotDomainPresenceTests(unittest.IsolatedAsyncioTestCase):
    async def _run_create_snapshot(self, presence: dict[str, bool], clinical_sections: list[str]):
        from contextlib import ExitStack, asynccontextmanager
        from pydantic import SecretStr
        from src.api.sync.application import snapshot_cases
        from src.api.sync.domain.downloads import SnapshotRequest

        account_id = uuid7()
        user_id = uuid7()
        device_id = uuid7()
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        today = date(2026, 12, 20)
        context = AccountContext(
            actor=AuthenticatedActor(user_id=user_id, device_id=device_id, token_id=uuid7()),
            account=AccountResponse(
                id=account_id,
                kind="independent",
                owner_user_id=user_id,
                display_name="Consulta Demo",
                time_zone="America/Caracas",
                location_name="Consultorio",
                location_address="Av. 1",
                location_country="VE",
                location_state="Lara",
                location_city="Barquisimeto",
                status="active",
                no_show_grace_minutes=15,
                created_at=now,
                updated_at=now,
                version=1,
            ),
            device_status="active",
            owner=True,
        )
        head = SimpleNamespace(last_sequence=1, permission_epoch=1)

        @asynccontextmanager
        async def fake_tx(_db, **_kwargs):
            yield

        async def fake_create(_db, *, commit=False, obj_in):
            return SimpleNamespace(**obj_in)

        mocks = {
            "snapshot_accounts": AsyncMock(return_value=[]),
            "snapshot_subscription": AsyncMock(return_value=[]),
            "snapshot_appointments": AsyncMock(return_value=[]),
            "snapshot_clinical": AsyncMock(return_value=[]),
            "snapshot_encounters": AsyncMock(return_value=[]),
            "snapshot_declared_medications": AsyncMock(return_value=[]),
            "snapshot_care_plans": AsyncMock(return_value=[]),
            "snapshot_diagnostic_reports": AsyncMock(return_value=[]),
            "snapshot_specialty_templates": AsyncMock(return_value=[]),
            "snapshot_patients": AsyncMock(return_value=[]),
            "snapshot_services": AsyncMock(return_value=[]),
            "snapshot_schedule": AsyncMock(return_value=[]),
            "snapshot_billing": AsyncMock(return_value=[]),
            "snapshot_clinical_documents": AsyncMock(return_value=[]),
            "snapshot_inventory": AsyncMock(return_value=[]),
        }

        fake_settings = SimpleNamespace(sync_signing_key=SecretStr("test-signing-key-32-bytes-minimum!"))
        with ExitStack() as stack:
            stack.enter_context(patch.object(snapshot_cases, "transaction", fake_tx))
            stack.enter_context(patch.object(snapshot_cases, "authorized_context", AsyncMock(return_value=snapshot_cases.Ok((context, head)))))
            stack.enter_context(patch.object(snapshot_cases, "api_settings", fake_settings))
            stack.enter_context(patch.object(snapshot_cases.dao_heads, "get_server_time", AsyncMock(return_value=now)))
            stack.enter_context(patch.object(snapshot_cases.dao_heads, "local_date", AsyncMock(return_value=today)))
            stack.enter_context(patch.object(
                snapshot_cases.dao_heads,
                "window_bounds",
                AsyncMock(return_value=(now, now + timedelta(days=7))),
            ))
            stack.enter_context(patch.object(snapshot_cases, "readable_clinical_sections", return_value=clinical_sections))
            stack.enter_context(patch.object(snapshot_cases.dao_snapshots, "domain_presence", AsyncMock(return_value=presence)))
            stack.enter_context(patch.object(snapshot_cases.dao_snapshots, "create", side_effect=fake_create))
            stack.enter_context(patch.object(snapshot_cases.dao_snapshot_items, "record_many", AsyncMock()))
            stack.enter_context(patch.object(snapshot_cases, "record_control", AsyncMock()))
            for name, mock in mocks.items():
                stack.enter_context(patch.object(snapshot_cases, name, mock))
            res = await snapshot_cases.create_snapshot(
                object(),
                "ngt_token",
                account_id,
                SnapshotRequest(includeClinical=bool(clinical_sections)),
            )

        self.assertIsInstance(res, snapshot_cases.Ok)
        return mocks

    async def test_create_snapshot_skips_absent_domains(self):
        presence = {
            "subscription": False,
            "appointments": False,
            "patients": False,
            "contacts": False,
            "services": False,
            "schedule": False,
            "billing": False,
            "clinical_documents": False,
            "inventory": False,
            "specialty_templates": False,
        }
        mocks = await self._run_create_snapshot(presence, ["encounters", "specialty_templates"])

        mocks["snapshot_accounts"].assert_awaited_once()
        for name in (
            "snapshot_subscription",
            "snapshot_appointments",
            "snapshot_clinical",
            "snapshot_encounters",
            "snapshot_declared_medications",
            "snapshot_care_plans",
            "snapshot_diagnostic_reports",
            "snapshot_specialty_templates",
            "snapshot_patients",
            "snapshot_services",
            "snapshot_schedule",
            "snapshot_billing",
            "snapshot_clinical_documents",
            "snapshot_inventory",
        ):
            mocks[name].assert_not_awaited()

    async def test_create_snapshot_includes_specialty_templates_without_patients(self):
        presence = {
            "subscription": False,
            "appointments": False,
            "patients": False,
            "contacts": False,
            "services": False,
            "schedule": False,
            "billing": False,
            "clinical_documents": False,
            "inventory": False,
            "specialty_templates": True,
        }
        mocks = await self._run_create_snapshot(
            presence,
            ["encounters", "declared_medications", "care_plans", "diagnostic_reports", "specialty_templates"],
        )

        mocks["snapshot_accounts"].assert_awaited_once()
        mocks["snapshot_specialty_templates"].assert_awaited_once()
        for name in (
            "snapshot_clinical",
            "snapshot_encounters",
            "snapshot_declared_medications",
            "snapshot_care_plans",
            "snapshot_diagnostic_reports",
            "snapshot_patients",
        ):
            mocks[name].assert_not_awaited()
