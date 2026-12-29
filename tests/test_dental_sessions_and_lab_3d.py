import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountRuleError
from src.api.accounts.domain.policies import operation_policies, projection_audiences
from src.api.authorization.domain.errors import AccessDenied
from src.api.specialties.application.odontogram_cases import apply_dental_operation
from src.api.specialties.domain.dental_sessions import (
    CreateDentalLabOrderPayload,
    DentalLabOrderResponse,
    InvalidateDentalLabOrderPayload,
    RecordDentalSessionNotePayload,
    UpdateDentalLabOrderPayload,
)
from src.api.specialties.repository.models import DentalLabOrder, DentalSessionNote
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.domain.downloads import PROJECTION_SCHEMAS
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _context(level: str = "read_write", modules: list[str] | None = None):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            enabled_specialty_modules=["dentistry"] if modules is None else modules,
        ),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(specialty_templates=level),
    )


class DentalSessionsAndLab3DTests(unittest.TestCase):
    def test_session_and_lab_domain_validation(self):
        patient_id = uuid7()
        endo = RecordDentalSessionNotePayload.model_validate(
            {
                "patientId": str(patient_id),
                "sessionAt": "2026-12-14T10:00:00Z",
                "branch": "endodontics",
                "teethFdi": [36],
                "anesthesiaTechnique": "Troncular alveolar inferior",
                "anestheticDrug": "Lidocaína 2%",
                "vasoconstrictor": "Epinefrina 1:80000",
                "anesthesiaCarpules": Decimal("1.5"),
                "isolationKind": "absolute_rubber_dam",
                "canalCount": 3,
                "workingLengthMm": Decimal("21.5"),
                "referencePoint": "Cúspide MV",
                "masterApicalFile": "K30",
                "irrigant": "NaOCl 2.5%",
                "obturationOrMedication": "Hidróxido de calcio",
                "postOpBitePrecaution": True,
            }
        )
        self.assertEqual(endo.canal_count, 3)
        self.assertTrue(endo.post_op_bite_precaution)

        lab = CreateDentalLabOrderPayload.model_validate(
            {
                "patientId": str(patient_id),
                "laboratoryName": "Lab Cerámica Central",
                "workType": "Corona de zirconia monolítica",
                "teethFdi": [36],
                "shadeSpec": "A2",
                "clinicalStage": "structure_try_in",
                "orderStatus": "sent_to_lab",
                "sentDate": "2026-12-14",
                "promisedDate": "2026-12-21",
            }
        )
        self.assertEqual(lab.clinical_stage, "structure_try_in")

        with self.assertRaises(ValidationError):
            RecordDentalSessionNotePayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "sessionAt": "2026-12-14T10:00:00Z",
                    "branch": "operative",
                    "teethFdi": [56],
                }
            )

        with self.assertRaises(ValidationError):
            UpdateDentalLabOrderPayload.model_validate({})

    def test_capabilities_policies_and_projections(self):
        actions = {
            "RecordDentalSessionNote",
            "UpdateDentalSessionNote",
            "InvalidateDentalSessionNote",
            "CreateDentalLabOrder",
            "UpdateDentalLabOrder",
            "InvalidateDentalLabOrder",
        }
        self.assertTrue(
            actions.issubset(set(get_capabilities().value.operation_catalog))
        )
        policies = operation_policies()
        for action in actions:
            self.assertEqual(policies[action].sections, ("specialty_templates",))
        for entity in ("dental_session_note", "dental_lab_order"):
            self.assertIn(entity, projection_audiences())
            self.assertIn(entity, PROJECTION_SCHEMAS)

    def test_migration_and_tablenames(self):
        self.assertEqual(DentalSessionNote.__tablename__, "dental_session_notes")
        self.assertEqual(DentalLabOrder.__tablename__, "dental_lab_orders")
        source = (
            ROOT / "migrations/versions/20261213_07_dental_sessions_and_lab_orders.py"
        ).read_text(encoding="utf-8")
        self.assertIn('revision: str = "20261213_07"', source)
        self.assertIn(
            'down_revision: str | Sequence[str] | None = "20261213_06"', source
        )


class DentalSessionsAndLab3DCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_read_write_and_records_session_and_lab(self):
        patient_id = uuid7()
        now = datetime(2026, 12, 14, 11, 0, tzinfo=UTC)
        session_payload = RecordDentalSessionNotePayload(
            patient_id=patient_id,
            session_at=datetime(2026, 12, 14, 10, 30, tzinfo=UTC),
            branch="operative",
            teeth_fdi=[16],
            resin_brand="Filtek Z350",
            resin_shade="A2",
        )
        denied = await apply_dental_operation(
            SimpleNamespace(),
            _context("read"),
            "RecordDentalSessionNote",
            uuid7(),
            0,
            session_payload,
            uuid7(),
        )
        self.assertIsInstance(denied, Err)
        assert isinstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)
        assert isinstance(denied.error, AccessDenied)

        with (
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_session_notes.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_session_notes.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_session_note_histories.add",
                AsyncMock(),
            ),
        ):
            ok = await apply_dental_operation(
                SimpleNamespace(),
                _context("read_write"),
                "RecordDentalSessionNote",
                uuid7(),
                0,
                session_payload,
                uuid7(),
            )
        self.assertIsInstance(ok, Ok)
        assert isinstance(ok, Ok)
        self.assertEqual(ok.value.changes[0].audience, "clinical_specialty_templates")

        # Disabled dentistry module rejects session & lab writes
        mod_denied = await apply_dental_operation(
            SimpleNamespace(),
            _context("read_write", modules=[]),
            "RecordDentalSessionNote",
            uuid7(),
            0,
            session_payload,
            uuid7(),
        )
        self.assertIsInstance(mod_denied, Err)
        assert isinstance(mod_denied, Err)
        self.assertIsInstance(mod_denied.error, AccessDenied)

    async def test_lab_order_lifecycle_dates_transitions_and_appointment_edit(self):
        patient_id = uuid7()
        order_id = uuid7()
        appt_id = uuid7()
        now = datetime(2026, 12, 14, 11, 0, tzinfo=UTC)
        stored: dict[str, DentalLabOrder] = {}

        async def _get_lab(_db, where, **_kwargs):
            row = stored.get("order")
            if row is not None and row.id == where["id"]:
                return row
            return Empty

        async def _add_lab(_db, row):
            stored["order"] = row

        create_payload = CreateDentalLabOrderPayload.model_validate(
            {
                "patientId": str(patient_id),
                "laboratoryName": "Lab Central",
                "workType": "Corona zirconia",
                "teethFdi": [36],
                "clinicalStage": "structure_try_in",
                "orderStatus": "sent_to_lab",
                "sentDate": "2026-12-10",
                "promisedDate": "2026-12-18",
            }
        )

        mod_denied = await apply_dental_operation(
            SimpleNamespace(),
            _context("read_write", modules=[]),
            "CreateDentalLabOrder",
            order_id,
            0,
            create_payload,
            uuid7(),
        )
        self.assertIsInstance(mod_denied, Err)
        assert isinstance(mod_denied, Err)
        self.assertIsInstance(mod_denied.error, AccessDenied)

        with (
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_lab_orders.get_by",
                side_effect=_get_lab,
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_lab_orders.add",
                side_effect=_add_lab,
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_lab_orders.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.dao_dental_lab_order_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.dental_sessions_cases.encounter_appointment",
                AsyncMock(return_value=True),
            ),
        ):
            created = await apply_dental_operation(
                SimpleNamespace(),
                _context("read_write"),
                "CreateDentalLabOrder",
                order_id,
                0,
                create_payload,
                uuid7(),
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            self.assertEqual(created.value.version, 1)

            # Reject promisedDate < existing sentDate
            bad_dates = await apply_dental_operation(
                SimpleNamespace(),
                _context("read_write"),
                "UpdateDentalLabOrder",
                order_id,
                1,
                UpdateDentalLabOrderPayload.model_validate(
                    {"promisedDate": "2026-12-05"}
                ),
                uuid7(),
            )
            self.assertIsInstance(bad_dates, Err)
            assert isinstance(bad_dates, Err)
            self.assertIsInstance(bad_dates.error, AccountRuleError)
            assert isinstance(bad_dates.error, AccountRuleError)
            self.assertEqual(bad_dates.error.code, "VALIDATION_ERROR")

            from src.api.specialties.domain.dental_sessions import lab_order_dates_valid

            self.assertFalse(lab_order_dates_valid("2026-06-15", "2025-01", None))
            self.assertFalse(lab_order_dates_valid("2026-06", None, "2025-12-01"))
            self.assertTrue(
                lab_order_dates_valid("2026-06", "2026-06-15", "2026-06-20")
            )

            # Update appointmentId + advance to cemented
            updated = await apply_dental_operation(
                SimpleNamespace(),
                _context("read_write"),
                "UpdateDentalLabOrder",
                order_id,
                1,
                UpdateDentalLabOrderPayload.model_validate(
                    {
                        "appointmentId": str(appt_id),
                        "orderStatus": "cemented",
                    }
                ),
                uuid7(),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            assert isinstance(updated.value.state, DentalLabOrderResponse)
            self.assertEqual(updated.value.state.appointment_id, appt_id)
            self.assertEqual(updated.value.state.order_status, "cemented")

            # Terminal state transition from cemented rejected
            reopen_denied = await apply_dental_operation(
                SimpleNamespace(),
                _context("read_write"),
                "UpdateDentalLabOrder",
                order_id,
                2,
                UpdateDentalLabOrderPayload.model_validate({"orderStatus": "ordered"}),
                uuid7(),
            )
            self.assertIsInstance(reopen_denied, Err)
            assert isinstance(reopen_denied, Err)
            assert isinstance(reopen_denied.error, AccountRuleError)
            self.assertEqual(reopen_denied.error.code, "INVALID_STATE_TRANSITION")

            inv = await apply_dental_operation(
                SimpleNamespace(),
                _context("read_write"),
                "InvalidateDentalLabOrder",
                order_id,
                2,
                InvalidateDentalLabOrderPayload(correction_reason="Orden duplicada"),
                uuid7(),
            )
            self.assertIsInstance(inv, Ok)
            assert isinstance(inv, Ok)
            assert isinstance(inv.value.state, DentalLabOrderResponse)
            self.assertEqual(inv.value.state.record_status, "entered-in-error")


if __name__ == "__main__":
    unittest.main()
