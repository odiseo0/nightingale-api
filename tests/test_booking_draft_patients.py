import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from src.api.patients.application.patients_cases import (
    booking_patient,
    profile_bookable,
    profile_satisfies,
)
from src.api.patients.domain.patients import PatientProfileResponse
from src.core import Err, Ok


def _context(status: str = "active") -> SimpleNamespace:
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            status=status,
            time_zone="America/Caracas",
        )
    )


def _profile_row(**overrides) -> SimpleNamespace:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    base = {
        "account_id": uuid7(),
        "patient_id": uuid7(),
        "full_name": "Paciente Prueba",
        "birth_date": None,
        "phone_code": "+58",
        "phone": "4121234567",
        "identification_basis": "own_document",
        "completion_status": "draft",
        "status": "active",
        "created_at": now,
        "updated_at": now,
        "version": 1,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _responsible_pair(*, valid_from=None, valid_until=None, phone="4140000000", status="active"):
    rel = SimpleNamespace(
        contact_person_id=uuid7(),
        status=status,
        is_responsible_contact=True,
        valid_from=valid_from or datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
        valid_until=valid_until,
    )
    contact = SimpleNamespace(
        id=rel.contact_person_id,
        status="active",
        phone_code="+58" if phone else None,
        phone=phone,
    )
    return [(rel, contact)]


class BookingDraftPatientsTests(unittest.IsolatedAsyncioTestCase):
    async def test_active_draft_adult_with_phone_and_no_document_is_bookable(self):
        ctx = _context()
        row = _profile_row(completion_status="draft", identification_basis="own_document")
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.has_document",
                new=AsyncMock(return_value=False),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Ok)

            profile = PatientProfileResponse.model_validate(row)
            self.assertFalse(await profile_satisfies(AsyncMock(), ctx, profile, appt_at))

    async def test_active_draft_minor_without_birth_date_but_with_responsible_is_bookable(self):
        ctx = _context()
        row = _profile_row(
            completion_status="draft",
            identification_basis="minor_without_document",
            birth_date=None,
            phone_code=None,
            phone=None,
        )
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)
        candidates = _responsible_pair()

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=candidates),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 24)),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Ok)

            profile = PatientProfileResponse.model_validate(row)
            self.assertFalse(await profile_satisfies(AsyncMock(), ctx, profile, appt_at))

    async def test_minor_turning_18_on_appointment_date_is_rejected(self):
        ctx = _context()
        row = _profile_row(
            completion_status="draft",
            identification_basis="minor_without_document",
            birth_date=date(2008, 12, 24),
            phone_code=None,
            phone=None,
        )
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)
        candidates = _responsible_pair()

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=candidates),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 24)),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Err)
            self.assertEqual(res.error.code, "COMPLETENESS_CONFLICT")

    async def test_draft_adult_without_phone_or_responsible_is_rejected(self):
        ctx = _context()
        row = _profile_row(
            completion_status="draft",
            identification_basis=None,
            phone_code=None,
            phone=None,
        )
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[]),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Err)
            self.assertEqual(res.error.code, "COMPLETENESS_CONFLICT")

    async def test_adult_without_own_phone_requires_explicit_responsible_contact(self):
        from src.api.patients.application.contacts_cases import booking_responsible

        ctx = _context()
        row = _profile_row(
            completion_status="draft",
            identification_basis="own_document",
            phone_code=None,
            phone=None,
        )
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)
        candidates = _responsible_pair()
        rel, contact = candidates[0]

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=candidates),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Ok)
            need_responsible = (
                res.value.identification_basis == "minor_without_document"
                or res.value.phone is None
            )
            self.assertTrue(need_responsible)

            missing = await booking_responsible(
                AsyncMock(),
                ctx,
                row.patient_id,
                None,
                appt_at,
                required=need_responsible,
            )
            self.assertIsInstance(missing, Err)
            self.assertEqual(missing.error.code, "COMPLETENESS_CONFLICT")

        with (
            patch(
                "src.api.patients.application.contacts_cases.dao_relationships.get_by",
                new=AsyncMock(return_value=rel),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_contacts.get_by",
                new=AsyncMock(return_value=contact),
            ),
        ):
            chosen = await booking_responsible(
                AsyncMock(),
                ctx,
                row.patient_id,
                rel.contact_person_id,
                appt_at,
                required=True,
            )
            self.assertIsInstance(chosen, Ok)

    async def test_inactive_patient_is_rejected(self):
        ctx = _context()
        row = _profile_row(status="inactive", completion_status="complete")
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[]),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Err)
            self.assertEqual(res.error.code, "COMPLETENESS_CONFLICT")

    async def test_adult_without_own_phone_requires_explicit_responsible_contact(self):
        from src.api.patients.application.contacts_cases import booking_responsible

        ctx = _context()
        row = _profile_row(
            completion_status="draft",
            identification_basis="own_document",
            phone_code=None,
            phone=None,
        )
        appt_at = datetime(2026, 12, 24, 14, 0, tzinfo=UTC)
        candidates = _responsible_pair()
        rel, contact = candidates[0]

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=candidates),
            ),
        ):
            res = await booking_patient(AsyncMock(), ctx, row.patient_id, appt_at)
            self.assertIsInstance(res, Ok)
            need_responsible = (
                res.value.identification_basis == "minor_without_document"
                or res.value.phone is None
            )
            self.assertTrue(need_responsible)

            missing = await booking_responsible(
                AsyncMock(),
                ctx,
                row.patient_id,
                None,
                appt_at,
                required=need_responsible,
            )
            self.assertIsInstance(missing, Err)
            self.assertEqual(missing.error.code, "COMPLETENESS_CONFLICT")

        with (
            patch(
                "src.api.patients.application.contacts_cases.dao_relationships.get_by",
                new=AsyncMock(return_value=rel),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_contacts.get_by",
                new=AsyncMock(return_value=contact),
            ),
        ):
            chosen = await booking_responsible(
                AsyncMock(),
                ctx,
                row.patient_id,
                rel.contact_person_id,
                appt_at,
                required=True,
            )
            self.assertIsInstance(chosen, Ok)
