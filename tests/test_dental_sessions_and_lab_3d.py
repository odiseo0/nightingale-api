from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.policies import operation_policies, projection_audiences
from src.api.authorization.domain.errors import AccessDenied
from src.api.specialties.application.odontogram_cases import apply_dental_operation
from src.api.specialties.domain.dental_sessions import (
    CreateDentalLabOrderPayload,
    RecordDentalSessionNotePayload,
    UpdateDentalLabOrderPayload,
)
from src.api.specialties.repository.models import DentalLabOrder, DentalSessionNote
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.domain.downloads import PROJECTION_SCHEMAS
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _context(level: str = "read_write"):
    return SimpleNamespace(
        account=SimpleNamespace(id=uuid7()),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(specialty_templates=level),
    )


class DentalSessionsAndLab3DTests(unittest.TestCase):
    def test_session_and_lab_domain_validation(self):
        patient_id = uuid7()
        endo = RecordDentalSessionNotePayload.model_validate({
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
        })
        self.assertEqual(endo.canal_count, 3)
        self.assertTrue(endo.post_op_bite_precaution)

        lab = CreateDentalLabOrderPayload.model_validate({
            "patientId": str(patient_id),
            "laboratoryName": "Lab Cerámica Central",
            "workType": "Corona de zirconia monolítica",
            "teethFdi": [36],
            "shadeSpec": "A2",
            "clinicalStage": "structure_try_in",
            "orderStatus": "sent_to_lab",
            "sentDate": "2026-12-14",
            "promisedDate": "2026-12-21",
        })
        self.assertEqual(lab.clinical_stage, "structure_try_in")

        with self.assertRaises(ValidationError):
            RecordDentalSessionNotePayload.model_validate({
                "patientId": str(patient_id),
                "sessionAt": "2026-12-14T10:00:00Z",
                "branch": "operative",
                "teethFdi": [56],
            })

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
        self.assertTrue(actions.issubset(set(get_capabilities().value.operation_catalog)))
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
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "20261213_06"', source)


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
        self.assertIsInstance(denied.error, AccessDenied)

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
        self.assertEqual(ok.value.changes[0].audience, "clinical_specialty_templates")


if __name__ == "__main__":
    unittest.main()
