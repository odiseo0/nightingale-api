import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.care_plans.application.plan_cases import (
    apply_care_plan_operation,
    plan_response,
)
from src.api.care_plans.application.read_cases import read_care_plans
from src.api.care_plans.domain.plans import (
    CarePlanQuery,
    CarePlanResponse,
    CreatePatientCarePlanPayload,
    UpdatePatientCarePlanPayload,
    is_provisional_overdue,
)
from src.api.care_plans.repository.dao import CarePlanDAO
from src.api.care_plans.repository.models import CarePlan
from src.core import Err, Ok
from src.core.schema import PaginatedResponse
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _context(modules: list[str] | None = None):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            time_zone="America/Caracas",
            enabled_specialty_modules=["dentistry"] if modules is None else modules,
        ),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(care_plans="read_write"),
    )


class DentalCarePlans3CDomainTests(unittest.TestCase):
    def test_five_phases_plan_abc_and_zero_financial_fields(self):
        group_id = uuid7()
        patient_id = uuid7()
        plan_a = CreatePatientCarePlanPayload.model_validate(
            {
                "patientId": str(patient_id),
                "title": "Plan A: Implante pieza 36",
                "treatmentPhase": "4_rehabilitation_prosthetic_orthodontic",
                "clinicalLifecycleStatus": "approved",
                "alternativeGroupId": str(group_id),
                "alternativeLabel": "plan_a",
                "isSelectedAlternative": True,
            }
        )
        self.assertEqual(plan_a.alternative_label, "plan_a")
        self.assertTrue(plan_a.is_selected_alternative)

        for forbidden in ("price", "amount", "currency", "budgetTotal"):
            with self.subTest(field=forbidden), self.assertRaises(ValidationError):
                CreatePatientCarePlanPayload.model_validate(
                    {
                        "patientId": str(patient_id),
                        "title": "Plan con precio prohibido",
                        forbidden: "100.00",
                    }
                )
        self.assertFalse(
            any(
                name in CarePlanResponse.model_fields
                for name in ("price", "amount", "currency", "budget_total")
            )
        )

    def test_provisional_overdue_and_coupling_validation(self):
        today = date(2026, 12, 14)
        self.assertTrue(
            is_provisional_overdue("in_progress_provisional", "2026-12-10", today)
        )
        self.assertFalse(
            is_provisional_overdue("in_progress_provisional", "2026-12-20", today)
        )
        self.assertFalse(is_provisional_overdue("completed", "2026-12-10", today))
        self.assertTrue(
            is_provisional_overdue("in_progress_provisional", "2026-11", today)
        )

        with self.assertRaises(ValidationError):
            CreatePatientCarePlanPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "title": "Plan sin grupo",
                    "alternativeLabel": "plan_a",
                }
            )

        with self.assertRaises(ValidationError):
            CreatePatientCarePlanPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "title": "Provisional con estado incompatible",
                    "clinicalLifecycleStatus": "proposed",
                    "provisionalDueDate": "2026-12-20",
                }
            )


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
        assert isinstance(res, Err)
        assert isinstance(res.error, AccountRuleError)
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
            created_by_user_id=uuid7(),
            updated_by_user_id=uuid7(),
            date_added=now,
            date_updated=now,
            version=1,
        )
        res = plan_response(row, today=date(2026, 12, 14))
        self.assertTrue(res.is_provisional_overdue)
        self.assertEqual(res.treatment_phase, "3_restorative_endodontic")

    async def test_update_plan_abc_partial_lock_order_cross_dates_and_module_gate(self):
        patient_id = uuid7()
        plan_id = uuid7()
        group_id = uuid7()
        now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)

        # Disabled dentistry rejects dental care plan fields, allows general care plan
        denied = await apply_care_plan_operation(
            SimpleNamespace(),
            _context(modules=[]),
            "CreatePatientCarePlan",
            uuid7(),
            0,
            CreatePatientCarePlanPayload(
                patient_id=patient_id,
                title="Plan A dental",
                treatment_phase="1_urgency",
            ),
            uuid7(),
        )
        self.assertIsInstance(denied, Err)
        assert isinstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)

        # General care plan succeeds without dentistry enabled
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
                "src.api.care_plans.application.plan_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.clinical_date",
                AsyncMock(return_value=now.date()),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.add",
                AsyncMock(),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plan_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.timeline_cases.project_stage3_entry",
                AsyncMock(),
            ),
        ):
            general_ok = await apply_care_plan_operation(
                SimpleNamespace(),
                _context(modules=[]),
                "CreatePatientCarePlan",
                uuid7(),
                0,
                CreatePatientCarePlanPayload(
                    patient_id=patient_id,
                    title="Plan clínico general",
                ),
                uuid7(),
            )
            self.assertIsInstance(general_ok, Ok)

        existing = SimpleNamespace(
            id=plan_id,
            account_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            condition_id=None,
            title="Plan B: Corona",
            purpose="Rehabilitación",
            start_date="2026-12-10",
            expected_end_date="2026-12-20",
            treatment_phase="4_rehabilitation_prosthetic_orthodontic",
            clinical_lifecycle_status="proposed",
            alternative_group_id=group_id,
            alternative_label="plan_b",
            is_selected_alternative=False,
            provisional_due_date=None,
            plan_status="active",
            status_reason=None,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=uuid7(),
            updated_by_user_id=uuid7(),
            date_added=now,
            date_updated=now,
            version=1,
        )
        call_order: list[str] = []

        async def _get_by(_db, **_kwargs):
            call_order.append("for_update" if _kwargs.get("for_update") else "probe")
            return existing

        async def _lock_pat(_db, _acc, _pat):
            call_order.append("lock_patient")
            return SimpleNamespace(id=patient_id)

        with (
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.get_by",
                side_effect=_get_by,
            ),
            patch(
                "src.api.care_plans.application.plan_cases.lock_clinical_patient",
                side_effect=_lock_pat,
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.has_alternative_label_conflict",
                AsyncMock(return_value=False),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.has_selected_alternative_conflict",
                AsyncMock(return_value=False),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plans.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.dao_care_plan_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.care_plans.application.plan_cases.clinical_date",
                AsyncMock(return_value=now.date()),
            ),
            patch(
                "src.api.clinical_records.application.timeline_cases.project_stage3_entry",
                AsyncMock(),
            ),
        ):
            # Partial cross-date error (expected_end_date < existing start_date)
            bad_dates = await apply_care_plan_operation(
                SimpleNamespace(),
                _context(),
                "UpdatePatientCarePlan",
                plan_id,
                1,
                UpdatePatientCarePlanPayload.model_validate(
                    {"expectedEndDate": "2026-12-01"}
                ),
                uuid7(),
            )
            self.assertIsInstance(bad_dates, Err)
            assert isinstance(bad_dates, Err)
            assert isinstance(bad_dates.error, AccountRuleError)
            self.assertEqual(bad_dates.error.code, "VALIDATION_ERROR")

            call_order.clear()
            approved = await apply_care_plan_operation(
                SimpleNamespace(),
                _context(),
                "UpdatePatientCarePlan",
                plan_id,
                1,
                UpdatePatientCarePlanPayload.model_validate(
                    {
                        "clinicalLifecycleStatus": "approved",
                        "isSelectedAlternative": True,
                    }
                ),
                uuid7(),
            )
            self.assertIsInstance(approved, Ok)
            assert isinstance(approved, Ok)
            assert isinstance(approved.value.state, CarePlanResponse)
            self.assertTrue(approved.value.state.is_selected_alternative)
            self.assertEqual(call_order, ["probe", "lock_patient", "for_update"])

    async def test_overdue_provisionals_pagination_and_read_care_plans(self):
        from contextlib import asynccontextmanager

        dao = CarePlanDAO(CarePlan)
        now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)

        def _row(idx: int, due: str | None, lifecycle: str = "in_progress_provisional"):
            return SimpleNamespace(
                id=uuid7(),
                account_id=uuid7(),
                patient_id=uuid7(),
                encounter_id=None,
                condition_id=None,
                title=f"Plan {idx}",
                purpose=None,
                start_date=None,
                expected_end_date=None,
                treatment_phase="3_restorative_endodontic",
                clinical_lifecycle_status=lifecycle,
                alternative_group_id=None,
                alternative_label=None,
                is_selected_alternative=None,
                provisional_due_date=due,
                plan_status="active",
                status_reason=None,
                captured_at_local=None,
                record_status="valid",
                correction_reason=None,
                date_added=now,
                date_updated=now,
                version=1,
            )

        all_rows = [
            _row(1, "2026-12-20"),  # NOT overdue
            _row(2, "2026-12-01"),  # overdue #1
            _row(3, "2026-12-05"),  # overdue #2
            _row(4, "2026-12-25"),  # NOT overdue
            _row(5, "2026-12-10"),  # overdue #3
        ]

        class _FakeScalars:
            def __init__(self, items):
                self._items = items

            def __iter__(self):
                return iter(self._items)

            def all(self):
                return self._items

        fake_db = SimpleNamespace(
            scalars=AsyncMock(return_value=_FakeScalars(all_rows))
        )
        page2_rows, page2_total = await dao.page(
            fake_db,
            uuid7(),
            uuid7(),
            CarePlanQuery(page=2, shows=2, only_overdue_provisionals=True),
            today=date(2026, 12, 14),
        )
        self.assertEqual(page2_total, 3)
        self.assertEqual([r.title for r in page2_rows], ["Plan 5"])

        @asynccontextmanager
        async def _noop_tx(_db):
            yield

        ctx = _context()
        with (
            patch("src.api.care_plans.application.read_cases.transaction", _noop_tx),
            patch(
                "src.api.care_plans.application.read_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(ctx)),
            ),
            patch(
                "src.api.care_plans.application.read_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=uuid7())),
            ),
            patch(
                "src.api.care_plans.application.read_cases.clinical_date",
                AsyncMock(return_value=date(2026, 12, 14)),
            ),
            patch(
                "src.api.care_plans.application.read_cases.dao_care_plans.page",
                AsyncMock(return_value=([all_rows[4]], 3)),
            ),
            patch(
                "src.api.care_plans.application.read_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_care_plans(
                SimpleNamespace(),
                "tok",
                ctx.account.id,
                uuid7(),
                CarePlanQuery(page=2, shows=2, only_overdue_provisionals=True),
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            assert isinstance(res.value, PaginatedResponse)
            self.assertEqual(res.value.total, 3)
            self.assertEqual(len(res.value.items), 1)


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
        self.assertIn(
            'down_revision: str | Sequence[str] | None = "20261213_05"', source
        )
        self.assertIn("uq_care_plans_selected_alternative", source)


if __name__ == "__main__":
    unittest.main()
