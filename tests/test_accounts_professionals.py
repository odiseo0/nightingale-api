import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.application.management_cases import apply_management_operation
from src.api.accounts.domain.accounts import (
    AccountContext,
    ProfessionalPayload,
    ProfessionalResponse,
)
from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.core import Err, Ok


def _owner_context(*, user_id=None):
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=user_id or uuid7(), device_id=uuid7(), token_id=uuid7()
        ),
        account=SimpleNamespace(
            id=uuid7(),
            time_zone="America/Caracas",
            status="active",
            enabled_specialty_modules=[],
        ),
        device_status="active",
        owner=True,
    )


class AccountsProfessionalsTests(unittest.IsolatedAsyncioTestCase):
    def test_professional_payload_backward_compatible_and_validates_credentials(self):
        legacy = ProfessionalPayload.model_validate({"publicName": "Dra. Ana Pérez"})
        self.assertEqual(legacy.public_name, "Dra. Ana Pérez")
        self.assertEqual(legacy.model_fields_set, {"public_name"})

        creds_only = ProfessionalPayload.model_validate(
            {
                "licenseMpps": "MPPS-12345",
                "medicalBoardNumber": "CM-6789",
                "specialtyTitle": "Médico Cirujano",
                "professionalSubtitle": "Medicina General",
            }
        )
        self.assertEqual(creds_only.license_mpps, "MPPS-12345")
        self.assertIsNone(creds_only.public_name)

        cleared = ProfessionalPayload.model_validate({"licenseMpps": None})
        self.assertIn("license_mpps", cleared.model_fields_set)
        self.assertIsNone(cleared.license_mpps)

        for invalid in ({}, {"publicName": None}, {"publicName": ""}):
            with self.assertRaises(ValidationError):
                ProfessionalPayload.model_validate(invalid)

    async def test_update_professional_profile_revises_credentials_and_emits_sync(self):
        user_id = uuid7()
        prof_id = uuid7()
        now = datetime(2026, 12, 27, 16, 0, tzinfo=UTC)
        ctx = _owner_context(user_id=user_id)

        row = SimpleNamespace(
            id=prof_id,
            user_id=user_id,
            public_name="Dr. Carlos Ruiz",
            license_mpps=None,
            medical_board_number=None,
            specialty_title=None,
            professional_subtitle=None,
            status="active",
            created_at=now,
            updated_at=now,
            date_added=now,
            date_updated=now,
            version=1,
        )

        async def fake_revise(db, entity_id, changes):
            for key, value in changes.items():
                setattr(row, key, value)
            row.version += 1
            row.date_updated = now
            return row

        with (
            patch(
                "src.api.accounts.application.management_cases.dao_professionals.get_by",
                new=AsyncMock(return_value=row),
            ),
            patch(
                "src.api.accounts.application.management_cases.dao_professionals.revise",
                side_effect=fake_revise,
            ),
        ):
            res = await apply_management_operation(
                object(),
                ctx,
                "UpdateProfessionalProfile",
                prof_id,
                1,
                ProfessionalPayload.model_validate(
                    {
                        "licenseMpps": "MPPS-9081",
                        "medicalBoardNumber": "CMDF-4421",
                        "specialtyTitle": "Médico Cirujano",
                        "professionalSubtitle": "Medicina Familiar",
                    }
                ),
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(res.value.version, 2)
            assert isinstance(res.value.state, ProfessionalResponse)
            self.assertEqual(res.value.state.license_mpps, "MPPS-9081")
            self.assertEqual(res.value.state.medical_board_number, "CMDF-4421")
            self.assertEqual(res.value.state.specialty_title, "Médico Cirujano")
            self.assertEqual(res.value.state.professional_subtitle, "Medicina Familiar")
            self.assertEqual(res.value.changes[0].entity_type, "professional")
            self.assertEqual(res.value.changes[0].audience, "members")

            no_changes = await apply_management_operation(
                object(),
                ctx,
                "UpdateProfessionalProfile",
                prof_id,
                2,
                ProfessionalPayload.model_validate({"licenseMpps": "MPPS-9081"}),
            )
            self.assertIsInstance(no_changes, Err)
            assert isinstance(no_changes, Err)
            self.assertIsInstance(no_changes.error, AccountRuleError)
            assert isinstance(no_changes.error, AccountRuleError)
            self.assertEqual(no_changes.error.code, "NO_CHANGES")


if __name__ == "__main__":
    unittest.main()
