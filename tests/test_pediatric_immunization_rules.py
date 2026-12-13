from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.immunizations_cases import (
    read_immunization_schedule_evaluation,
)
from src.api.clinical_records.domain.immunization_rules import (
    ImmunizationRecordInput,
    evaluate_immunization_schedule,
)
from src.core import Err, Ok


class PediatricImmunizationRulesTests(unittest.TestCase):
    def test_catch_up_never_restarts_series(self):
        birth = date(2026, 1, 1)
        eval_date = date(2026, 11, 1)  # 10 months old
        records = [
            ImmunizationRecordInput(
                immunization_id="1",
                vaccine_name="Hexavalente",
                cvx_code="146",
                occurrence_date="2026-03-05",
            )
        ]
        res = evaluate_immunization_schedule("p1", birth, eval_date, records)
        dtap = next(s for s in res.series if s.antigen == "dtap_hib_polio")
        self.assertEqual(dtap.valid_doses_recorded, 1)
        self.assertEqual(dtap.status, "catch_up_due")
        self.assertTrue(dtap.catch_up_no_restart)
        self.assertEqual(dtap.next_due_dose_number, 2)

    def test_live_vaccines_same_day_valid_vs_14_days_apart_flagged(self):
        birth = date(2025, 1, 1)
        eval_date = date(2026, 3, 1)

        same_day = evaluate_immunization_schedule(
            "p1",
            birth,
            eval_date,
            [
                ImmunizationRecordInput(
                    immunization_id="1",
                    vaccine_name="SRP",
                    cvx_code="03",
                    occurrence_date="2026-01-10",
                ),
                ImmunizationRecordInput(
                    immunization_id="2",
                    vaccine_name="Varicela",
                    cvx_code="21",
                    occurrence_date="2026-01-10",
                ),
            ],
        )
        self.assertFalse(
            any(s.code == "live_vaccine_28d_spacing" for s in same_day.signals)
        )

        too_close = evaluate_immunization_schedule(
            "p1",
            birth,
            eval_date,
            [
                ImmunizationRecordInput(
                    immunization_id="1",
                    vaccine_name="SRP",
                    cvx_code="03",
                    occurrence_date="2026-01-10",
                ),
                ImmunizationRecordInput(
                    immunization_id="2",
                    vaccine_name="Varicela",
                    cvx_code="21",
                    occurrence_date="2026-01-24",
                ),
            ],
        )
        self.assertTrue(
            any(s.code == "live_vaccine_28d_spacing" for s in too_close.signals)
        )

    def test_rotavirus_window_and_aged_out_behavior(self):
        birth = date(2026, 1, 1)
        # 14w 6d = 104 days -> valid 1st dose
        ok_res = evaluate_immunization_schedule(
            "p1",
            birth,
            date(2026, 4, 15),
            [
                ImmunizationRecordInput(
                    immunization_id="1",
                    vaccine_name="Rotavirus",
                    cvx_code="116",
                    occurrence_date="2026-04-15",
                )
            ],
        )
        self.assertFalse(
            any(s.code == "rotavirus_window_exceeded" for s in ok_res.signals)
        )

        # 15w 0d = 105 days -> aged_out if unstarted, or window exceeded if given
        late_res = evaluate_immunization_schedule(
            "p1",
            birth,
            date(2026, 9, 15),
            [
                ImmunizationRecordInput(
                    immunization_id="1",
                    vaccine_name="Rotavirus",
                    cvx_code="116",
                    occurrence_date="2026-04-16",
                )
            ],
        )
        self.assertTrue(
            any(s.code == "rotavirus_window_exceeded" for s in late_res.signals)
        )
        rota = next(s for s in late_res.series if s.antigen == "rotavirus")
        self.assertEqual(rota.status, "aged_out")

    def test_min_age_partial_date_and_adverse_event_surfacing(self):
        birth = date(2025, 6, 1)
        res = evaluate_immunization_schedule(
            "p1",
            birth,
            date(2026, 6, 15),
            [
                ImmunizationRecordInput(
                    immunization_id="1",
                    vaccine_name="SRP",
                    cvx_code="03",
                    occurrence_date="2026-03-01",  # 9 months < 12 months
                    adverse_event_note="Rash leve",
                ),
                ImmunizationRecordInput(
                    immunization_id="2",
                    vaccine_name="BCG",
                    occurrence_date="2025",
                ),
            ],
        )
        codes = [s.code for s in res.signals]
        self.assertIn("min_age_not_met", codes)
        self.assertIn("adverse_event_recorded", codes)
        bcg = next(s for s in res.series if s.antigen == "bcg")
        self.assertEqual(bcg.status, "complete")


class ImmunizationScheduleUseCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_immunizations_read_and_evaluates(self):
        account_id = uuid7()
        patient_id = uuid7()

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch(
                "src.api.clinical_records.application.immunizations_cases.transaction",
                fake_tx,
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.clinical_read_scope",
                AsyncMock(return_value=Err(AccessDenied())),
            ),
        ):
            denied = await read_immunization_schedule_evaluation(
                SimpleNamespace(), "tok", account_id, patient_id
            )
            self.assertIsInstance(denied, Err)

        scope = SimpleNamespace(account_id=account_id, user_id=uuid7(), device_id=uuid7())
        patient = SimpleNamespace(id=patient_id, birth_date=date(2026, 1, 1))
        rows = [
            SimpleNamespace(
                id=uuid7(),
                vaccine_name="BCG",
                cvx_code="19",
                occurrence_date="2026-01-02",
                record_status="valid",
                adverse_event_note=None,
                contraindication_note=None,
            )
        ]
        with (
            patch(
                "src.api.clinical_records.application.immunizations_cases.transaction",
                fake_tx,
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.dao_immunizations.page",
                AsyncMock(return_value=(rows, 1)),
            ),
            patch(
                "src.api.clinical_records.application.immunizations_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            ok = await read_immunization_schedule_evaluation(
                SimpleNamespace(), "tok", account_id, patient_id
            )
            self.assertIsInstance(ok, Ok)
            bcg = next(s for s in ok.value.series if s.antigen == "bcg")
            self.assertEqual(bcg.status, "complete")
