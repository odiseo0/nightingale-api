from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountRuleError
from src.api.care_plans.application.plan_cases import (
    apply_care_plan_operation,
    plan_response,
)
from src.api.care_plans.domain.plans import (
    CarePlanResponse,
    CreatePatientCarePlanPayload,
    UpdatePatientCarePlanPayload,
    is_provisional_overdue,
)
from src.api.care_plans.repository.models import CarePlan
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _context():
    return SimpleNamespace(
        account=SimpleNamespace(id=uuid7(), time_zone="America/Caracas"),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(care_plans="read_write"),
    )


class DentalCarePlans3CDomainTests(unittest.TestCase):
    def test_five_phases_plan_abc_and_zero_financial_fields(self):
        group_id = uuid7()
        patient_id = uuid7()
        plan_a = CreatePatientCarePlanPayload.model_validate({
            "patientId": str(patient_id),
            "title": "Plan A: Implante pieza 36",
            "treatmentPhase": "4_rehabilitation_prosthetic_orthodontic",
            "clinicalLifecycleStatus": "approved",
            "alternativeGroupId": str(group_id),
            "alternativeLabel": "plan_a",
            "isSelectedAlternative": True,
        })
        self.assertEqual(plan_a.alternative_label, "plan_a")
        self.assertTrue(plan_a.is_selected_alternative)

        for forbidden in ("price", "amount", "currency", "budgetTotal"):
            with self.subTest(field=forbidden):
                with self.assertRaises(ValidationError):
                    CreatePatientCarePlanPayload.model_validate({
                        "patientId": str(patient_id),
                        "title": "Plan con precio prohibido",
                        forbidden: "100.00",
                    })
        self.assertFalse(
            any(
                name in CarePlanResponse.model_fields
                for name in ("price", "amount", "currency", "budget_total")
            )
        )

    def test_provisional_overdue_and_coupling_validation(self):
        today = date(2026, 12, 14)
        self.assertTrue(is_provisional_overdue("in_progress_provisional", "2026-12-10", today))
        self.assertFalse(is_provisional_overdue("in_progress_provisional", "2026-12-20", today))
        self.assertFalse(is_provisional_overdue("completed", "2026-12-10", today))
        self.assertTrue(is_provisional_overdue("in_progress_provisional", "2026-11", today))

        with self.assertRaises(ValidationError):
            CreatePatientCarePlanPayload.model_validate({
                "patientId": str(uuid7()),
                "title": "Plan sin grupo",
                "alternativeLabel": "plan_a",
            })

        with self.assertRaises(ValidationError):
            CreatePatientCarePlanPayload.model_validate({
                "patientId": str(uuid7()),
                "title": "Provisional con estado incompatible",
                "clinicalLifecycleStatus": "proposed",
                "provisionalDueDate": "2026-12-20",
            })


class DentalCarePlans3CCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_alternative_conflict_rejected(self):
        ctx = _context()
        patient_id = uuid7()
        group_id = uuid7()
        with (
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.has_alternative_label_conflict",
                AsyncMock(return_value=False),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.has_selected_alternative_conflict",
                AsyncMock(return_value=True),
            ),
        ):
            res = await apply_care_plan_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientCarePlan",
                uuid7(),
                0,
                CreatePatientCarePlanPayload(
                    patient_id=patient_id,
                    title="Plan B: Puente fijo",
                    alternative_group_id=group_id,
                    alternative_label="plan_b",
                    is_selected_alternative=True,
                ),
                uuid7(),
            )
        self.assertIsInstance(res, Err)
        self.assertEqual(res.error.code, "INVALID_STATE_TRANSITION")

    async def test_provisional_due_date_response_marks_overdue(self):
        now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
        row = SimpleNamespace(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            encounter_id=None,
            condition_id=None,
            title="Endodoncia con curación provisional",
            purpose="Controlar dolor",
            start_date="2026-11-01",
            expected_end_date=None,
            treatment_phase="3_restorative_endodontic",
            clinical_lifecycle_status="in_progress_provisional",
            alternative_group_id=None,
            alternative_label=None,
            is_selected_alternative=None,
            provisional_due_date="2026-12-01",
            plan_status="active",
            status_reason=None,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        res = plan_response(row, today=date(2026, 12, 14))
        self.assertTrue(res.is_provisional_overdue)
        self.assertEqual(res.treatment_phase, "3_restorative_endodontic")


class DentalCarePlans3CMigrationTests(unittest.TestCase):
    def test_migration_and_model_columns(self):
        for attr in (
            "treatment_phase",
            "clinical_lifecycle_status",
            "alternative_group_id",
            "alternative_label",
            "is_selected_alternative",
            "provisional_due_date",
        ):
            self.assertTrue(hasattr(CarePlan, attr))
        source = (
            ROOT / "migrations/versions/20261213_06_care_plans_dental_phases.py"
        ).read_text(encoding="utf-8")
        self.assertIn('revision: str = "20261213_06"', source)
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "20261213_05"', source)
        self.assertIn("uq_care_plans_selected_alternative", source)


if __name__ == "__main__":
    unittest.main()
