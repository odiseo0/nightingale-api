import unittest
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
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

        scope = SimpleNamespace(
            account_id=account_id, user_id=uuid7(), device_id=uuid7(), owner=True
        )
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
                "src.api.clinical_records.application.immunizations_cases.clinical_today",
                AsyncMock(return_value=date(2026, 4, 2)),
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
            assert isinstance(ok, Ok)
            bcg = next(s for s in ok.value.series if s.antigen == "bcg")
            self.assertEqual(bcg.status, "complete")

    def test_invalid_dose_excluded_rotateq_3_doses_cvx_norm_and_contraindicated(self):
        birth = date(2025, 1, 1)
        res = evaluate_immunization_schedule(
            patient_id="p-edge",
            birth_date=birth,
            evaluated_on=date(2026, 3, 1),
            records=[
                ImmunizationRecordInput(
                    immunization_id="r-early",
                    vaccine_name="Pentavalente",
                    cvx_code="20",
                    occurrence_date="2025-01-15",  # < 42d min_age -> invalid
                    record_status="valid",
                ),
                ImmunizationRecordInput(
                    immunization_id="r-mmr",
                    vaccine_name="SRP",
                    cvx_code="3",  # stripped leading zero -> matches 03
                    occurrence_date="2026-01-10",
                    record_status="valid",
                    contraindication_note="Inmunodeficiencia severa para dosis futuras",
                ),
                ImmunizationRecordInput(
                    immunization_id="r-rv",
                    vaccine_name="RotaTeq",
                    cvx_code="116",
                    occurrence_date="2025-03-05",
                    record_status="valid",
                ),
            ],
        )
        by_ag = {s.antigen: s for s in res.series}
        self.assertEqual(by_ag["dtap_hib_polio"].valid_doses_recorded, 0)
        self.assertEqual(by_ag["mmr"].valid_doses_recorded, 1)
        self.assertEqual(by_ag["mmr"].status, "contraindicated")
        self.assertIsNone(by_ag["mmr"].next_due_dose_number)
        self.assertEqual(by_ag["rotavirus"].target_doses, 3)
        self.assertEqual(by_ag["rotavirus"].status, "aged_out")
        self.assertIsNone(by_ag["rotavirus"].next_due_dose_number)

    def test_rotavirus_aged_out_between_105_and_244_days_and_unpadded_cvx_08(self):
        birth = date(2026, 1, 1)
        # Evaluado a los 150 días (entre 105 y 244 días), tras 1ra dosis inválida al día 106
        res = evaluate_immunization_schedule(
            patient_id="p-rv-150",
            birth_date=birth,
            evaluated_on=date(2026, 5, 31),
            records=[
                ImmunizationRecordInput(
                    immunization_id="rv-late-1",
                    vaccine_name="Rotavirus",
                    cvx_code="119",
                    occurrence_date="2026-04-17",  # día 106 >= 105d -> inválida
                    record_status="valid",
                ),
                ImmunizationRecordInput(
                    immunization_id="hepb-8",
                    vaccine_name="HepB",
                    cvx_code="8",  # normaliza a "08"
                    occurrence_date="2026-01-01",
                    record_status="valid",
                ),
            ],
        )
        by_ag = {s.antigen: s for s in res.series}
        self.assertEqual(by_ag["rotavirus"].valid_doses_recorded, 0)
        self.assertEqual(by_ag["rotavirus"].status, "aged_out")
        self.assertIsNone(by_ag["rotavirus"].next_due_dose_number)
        self.assertEqual(by_ag["hepb"].valid_doses_recorded, 1)

    def test_rotateq_by_name_and_partial_first_dose_rotavirus_second_dose(self):
        birth = date(2026, 1, 1)
        res = evaluate_immunization_schedule(
            patient_id="p-rv-partial",
            birth_date=birth,
            evaluated_on=date(2026, 5, 10),
            records=[
                ImmunizationRecordInput(
                    immunization_id="rv-partial-1",
                    vaccine_name="RotaTeq",
                    cvx_code=None,
                    occurrence_date="2026-03",
                    record_status="valid",
                ),
                ImmunizationRecordInput(
                    immunization_id="rv-exact-2",
                    vaccine_name="RotaTeq",
                    cvx_code=None,
                    occurrence_date="2026-05-01",  # 120d: válida como 2da dosis
                    record_status="valid",
                ),
            ],
        )
        rv = next(s for s in res.series if s.antigen == "rotavirus")
        self.assertEqual(rv.target_doses, 3)
        self.assertEqual(rv.valid_doses_recorded, 2)
        self.assertEqual(rv.next_due_dose_number, 3)
        self.assertFalse(
            any(sig.code == "rotavirus_window_exceeded" for sig in res.signals)
        )


class VenezuelaPaiSvppImmunizationTests(unittest.IsolatedAsyncioTestCase):
    def test_pentavalente_never_satisfies_polio_and_hexavalente_satisfies_all_three(
        self,
    ):
        birth = date(2026, 1, 1)
        eval_date = date(2026, 7, 15)

        for label, rec in (
            (
                "cvx_198",
                ImmunizationRecordInput(
                    immunization_id="penta-1",
                    vaccine_name="Pentavalente",
                    cvx_code="198",
                    occurrence_date="2026-03-05",
                ),
            ),
            (
                "by_name",
                ImmunizationRecordInput(
                    immunization_id="penta-2",
                    vaccine_name="Pentavalente DTwP-HepB-Hib",
                    cvx_code=None,
                    occurrence_date="2026-03-05",
                ),
            ),
        ):
            with self.subTest(case=label):
                res = evaluate_immunization_schedule(
                    "p-ve", birth, eval_date, [rec], schedule_profile="ve_pai_svpp"
                )
                self.assertEqual(res.schedule_profile, "ve_pai_svpp")
                self.assertEqual(res.schedule_version, "ve-pai-svpp-2026")
                by_ag = {s.antigen: s for s in res.series}
                self.assertNotIn("dtap_hib_polio", by_ag)
                self.assertEqual(by_ag["dtap_hib"].valid_doses_recorded, 1)
                self.assertEqual(by_ag["dtap_hib"].target_doses, 5)
                self.assertEqual(by_ag["hepb"].valid_doses_recorded, 1)
                self.assertEqual(by_ag["polio"].valid_doses_recorded, 0)
                self.assertEqual(by_ag["polio"].target_doses, 5)

        # Hexavalente satisfies dtap_hib, hepb, and polio simultaneously.
        hexa = evaluate_immunization_schedule(
            "p-ve-hexa",
            birth,
            eval_date,
            [
                ImmunizationRecordInput(
                    immunization_id="h1",
                    vaccine_name="Hexavalente",
                    cvx_code="146",
                    occurrence_date="2026-03-05",
                )
            ],
            schedule_profile="ve_pai_svpp",
        )
        by_ag_h = {s.antigen: s for s in hexa.series}
        self.assertEqual(by_ag_h["dtap_hib"].valid_doses_recorded, 1)
        self.assertEqual(by_ag_h["hepb"].valid_doses_recorded, 1)
        self.assertEqual(by_ag_h["polio"].valid_doses_recorded, 1)

        # Standalone IPV / bOPV satisfies polio ONLY.
        polio_only = evaluate_immunization_schedule(
            "p-ve-polio",
            birth,
            eval_date,
            [
                ImmunizationRecordInput(
                    immunization_id="p1",
                    vaccine_name="IPV",
                    cvx_code="10",
                    occurrence_date="2026-03-05",
                ),
                ImmunizationRecordInput(
                    immunization_id="p2",
                    vaccine_name="Polio oral bOPV",
                    cvx_code="179",
                    occurrence_date="2026-05-05",
                ),
            ],
            schedule_profile="ve_pai_svpp",
        )
        by_ag_p = {s.antigen: s for s in polio_only.series}
        self.assertEqual(by_ag_p["polio"].valid_doses_recorded, 2)
        self.assertEqual(by_ag_p["dtap_hib"].valid_doses_recorded, 0)

    def test_program_tiers_and_meningococcal_svpp_matching(self):
        birth = date(2025, 1, 1)
        res = evaluate_immunization_schedule(
            "p-ve-tiers",
            birth,
            date(2026, 2, 1),
            [
                ImmunizationRecordInput(
                    immunization_id="men-1",
                    vaccine_name="Menactra MenACWY",
                    cvx_code="136",
                    occurrence_date="2025-10-15",
                ),
                ImmunizationRecordInput(
                    immunization_id="men-2",
                    vaccine_name="Menveo",
                    cvx_code=None,
                    occurrence_date="2026-01-15",
                ),
            ],
            schedule_profile="ve_pai_svpp",
        )
        by_ag = {s.antigen: s for s in res.series}
        for code in (
            "bcg",
            "hepb",
            "polio",
            "dtap_hib",
            "rotavirus",
            "pcv",
            "mmr",
            "yellow_fever",
            "influenza",
            "tdap",
        ):
            self.assertEqual(by_ag[code].program_tier, "pai_mpps", code)
        for code in ("hepa", "varicella", "meningococcal", "hpv"):
            self.assertEqual(by_ag[code].program_tier, "svpp_complementary", code)
        self.assertEqual(by_ag["meningococcal"].valid_doses_recorded, 2)
        self.assertEqual(by_ag["meningococcal"].status, "complete")

    def test_influenza_rolling_12_month_window_under_and_over_9_years(self):
        birth_young = date(2024, 1, 1)
        # 0 doses at 2 years -> due_now, target 2
        r0 = evaluate_immunization_schedule(
            "p-flu", birth_young, date(2026, 1, 10), [], schedule_profile="ve_pai_svpp"
        )
        f0 = next(s for s in r0.series if s.antigen == "influenza")
        self.assertEqual(
            (f0.status, f0.target_doses, f0.next_due_dose_number), ("due_now", 2, 1)
        )

        # 1 dose given 10 days ago -> upcoming for 2nd priming dose
        r1_wait = evaluate_immunization_schedule(
            "p-flu",
            birth_young,
            date(2026, 1, 20),
            [
                ImmunizationRecordInput(
                    immunization_id="f1",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2026-01-10",
                )
            ],
            schedule_profile="ve_pai_svpp",
        )
        f1_wait = next(s for s in r1_wait.series if s.antigen == "influenza")
        self.assertEqual(
            (f1_wait.status, f1_wait.next_due_dose_number), ("upcoming", 2)
        )

        # 1 dose given 35 days ago -> due_now for 2nd priming dose
        r1_due = evaluate_immunization_schedule(
            "p-flu",
            birth_young,
            date(2026, 2, 14),
            [
                ImmunizationRecordInput(
                    immunization_id="f1",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2026-01-10",
                )
            ],
            schedule_profile="ve_pai_svpp",
        )
        f1_due = next(s for s in r1_due.series if s.antigen == "influenza")
        self.assertEqual((f1_due.status, f1_due.next_due_dose_number), ("due_now", 2))

        # 2 priming doses spaced only 14 days apart -> 2nd rejected
        r_bad = evaluate_immunization_schedule(
            "p-flu",
            birth_young,
            date(2026, 3, 1),
            [
                ImmunizationRecordInput(
                    immunization_id="f1",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2026-01-10",
                ),
                ImmunizationRecordInput(
                    immunization_id="f2",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2026-01-24",
                ),
            ],
            schedule_profile="ve_pai_svpp",
        )
        self.assertTrue(
            any(sig.code == "min_interval_not_met" for sig in r_bad.signals)
        )
        f_bad = next(s for s in r_bad.series if s.antigen == "influenza")
        self.assertEqual((f_bad.valid_doses_recorded, f_bad.status), (1, "due_now"))

        # 2 valid priming doses spaced 35 days apart -> complete within 365d, due_now after 385d
        priming = [
            ImmunizationRecordInput(
                immunization_id="f1",
                vaccine_name="Influenza",
                cvx_code="140",
                occurrence_date="2025-01-10",
            ),
            ImmunizationRecordInput(
                immunization_id="f2",
                vaccine_name="Influenza",
                cvx_code="140",
                occurrence_date="2025-02-14",
            ),
        ]
        r_ok = evaluate_immunization_schedule(
            "p-flu",
            birth_young,
            date(2025, 5, 10),
            priming,
            schedule_profile="ve_pai_svpp",
        )
        self.assertEqual(
            next(s for s in r_ok.series if s.antigen == "influenza").status, "complete"
        )

        r_expired = evaluate_immunization_schedule(
            "p-flu",
            birth_young,
            date(2026, 3, 6),
            priming,
            schedule_profile="ve_pai_svpp",
        )
        f_exp = next(s for s in r_expired.series if s.antigen == "influenza")
        self.assertEqual((f_exp.status, f_exp.next_due_dose_number), ("due_now", 3))

        # >=9 years old: 1 dose annual window
        birth_old = date(2015, 1, 1)
        r_old_0 = evaluate_immunization_schedule(
            "p-flu-old", birth_old, date(2026, 3, 1), [], schedule_profile="ve_pai_svpp"
        )
        fo0 = next(s for s in r_old_0.series if s.antigen == "influenza")
        self.assertEqual(
            (fo0.status, fo0.target_doses, fo0.next_due_dose_number), ("due_now", 1, 1)
        )

        old_rec = [
            ImmunizationRecordInput(
                immunization_id="fo1",
                vaccine_name="Influenza",
                cvx_code="150",
                occurrence_date="2026-01-01",
            )
        ]
        r_old_ok = evaluate_immunization_schedule(
            "p-flu-old",
            birth_old,
            date(2026, 12, 31),
            old_rec,
            schedule_profile="ve_pai_svpp",
        )
        self.assertEqual(
            next(s for s in r_old_ok.series if s.antigen == "influenza").status,
            "complete",
        )
        r_old_due = evaluate_immunization_schedule(
            "p-flu-old",
            birth_old,
            date(2027, 1, 3),
            old_rec,
            schedule_profile="ve_pai_svpp",
        )
        self.assertEqual(
            next(s for s in r_old_due.series if s.antigen == "influenza").status,
            "due_now",
        )

    def test_ve_preserves_catch_up_live_spacing_and_rotavirus_windows(self):
        birth = date(2025, 1, 1)
        res = evaluate_immunization_schedule(
            "p-ve-rules",
            birth,
            date(2026, 3, 1),
            [
                ImmunizationRecordInput(
                    immunization_id="r1",
                    vaccine_name="Pentavalente",
                    cvx_code="198",
                    occurrence_date="2025-03-05",
                ),
                ImmunizationRecordInput(
                    immunization_id="l1",
                    vaccine_name="SRP",
                    cvx_code="03",
                    occurrence_date="2026-01-10",
                ),
                ImmunizationRecordInput(
                    immunization_id="l2",
                    vaccine_name="Fiebre Amarilla",
                    cvx_code="37",
                    occurrence_date="2026-01-20",
                ),
            ],
            schedule_profile="ve_pai_svpp",
        )
        by_ag = {s.antigen: s for s in res.series}
        self.assertEqual(by_ag["dtap_hib"].status, "catch_up_due")
        self.assertTrue(by_ag["dtap_hib"].catch_up_no_restart)
        self.assertEqual(by_ag["polio"].status, "catch_up_due")
        self.assertEqual(by_ag["polio"].valid_doses_recorded, 0)
        self.assertEqual(by_ag["rotavirus"].status, "aged_out")
        self.assertTrue(
            any(sig.code == "live_vaccine_28d_spacing" for sig in res.signals)
        )

    async def test_use_case_defaults_to_ve_for_venezuelan_accounts_and_allows_override(
        self,
    ):
        from pydantic import ValidationError

        from src.api.clinical_records.domain.immunization_rules import (
            ImmunizationScheduleEvaluationQuery,
        )

        with self.assertRaises(ValidationError):
            ImmunizationScheduleEvaluationQuery.model_validate({"unknown": "x"})
        with self.assertRaises(ValidationError):
            ImmunizationScheduleEvaluationQuery.model_validate(
                {"scheduleProfile": "who"}
            )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        account_id = uuid7()
        patient_id = uuid7()
        for country, requested, expected in (
            ("VE", None, "ve_pai_svpp"),
            ("CO", None, "cdc_cdsi"),
            ("VE", "cdc_cdsi", "cdc_cdsi"),
            ("CO", "ve_pai_svpp", "ve_pai_svpp"),
        ):
            scope = SimpleNamespace(
                account=SimpleNamespace(
                    location_country=country, time_zone="America/Caracas"
                ),
                owner=True,
            )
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
                    AsyncMock(
                        return_value=SimpleNamespace(
                            id=patient_id, birth_date=date(2025, 1, 1)
                        )
                    ),
                ),
                patch(
                    "src.api.clinical_records.application.immunizations_cases.clinical_today",
                    AsyncMock(return_value=date(2026, 3, 1)),
                ),
                patch(
                    "src.api.clinical_records.application.immunizations_cases.dao_immunizations.page",
                    AsyncMock(return_value=([], 0)),
                ),
                patch(
                    "src.api.clinical_records.application.immunizations_cases.record_clinical_read",
                    AsyncMock(),
                ),
            ):
                res = await read_immunization_schedule_evaluation(
                    SimpleNamespace(), "tok", account_id, patient_id, requested
                )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(res.value.schedule_profile, expected)

    def test_dtpa_does_not_credit_pediatric_dtap_hib(self):
        res = evaluate_immunization_schedule(
            "p-dtpa",
            date(2014, 1, 1),
            date(2026, 6, 1),
            [
                ImmunizationRecordInput(
                    immunization_id="d1",
                    vaccine_name="Boostrix dTpa",
                    occurrence_date="2025-11-10",
                )
            ],
            schedule_profile="ve_pai_svpp",
        )
        by_ag = {s.antigen: s for s in res.series}
        self.assertEqual(by_ag["tdap"].valid_doses_recorded, 1)
        self.assertEqual(by_ag["dtap_hib"].valid_doses_recorded, 0)

    def test_ve_influenza_partial_dates_cross_year_and_post_priming_targets(self):
        birth_young = date(2022, 1, 1)
        # 2 priming exact doses + recent partial YYYY-MM dose -> complete, target=3 (not 3/1)
        res_partial_over_exact = evaluate_immunization_schedule(
            "p-flu-p",
            birth_young,
            date(2026, 2, 15),
            [
                ImmunizationRecordInput(
                    immunization_id="f1",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2023-10-01",
                ),
                ImmunizationRecordInput(
                    immunization_id="f2",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2023-11-05",
                ),
                ImmunizationRecordInput(
                    immunization_id="f3",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2025-11",
                ),
            ],
            schedule_profile="ve_pai_svpp",
        )
        flu = next(s for s in res_partial_over_exact.series if s.antigen == "influenza")
        self.assertEqual(flu.status, "complete")
        self.assertEqual((flu.valid_doses_recorded, flu.target_doses), (3, 3))

        # Expired post-priming shows 2/3 due_now (not 2/1)
        res_expired = evaluate_immunization_schedule(
            "p-flu-e",
            birth_young,
            date(2026, 2, 15),
            [
                ImmunizationRecordInput(
                    immunization_id="f1",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2023-10-01",
                ),
                ImmunizationRecordInput(
                    immunization_id="f2",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="2023-11-05",
                ),
            ],
            schedule_profile="ve_pai_svpp",
        )
        flu_exp = next(s for s in res_expired.series if s.antigen == "influenza")
        self.assertEqual(
            (flu_exp.status, flu_exp.valid_doses_recorded, flu_exp.target_doses),
            ("due_now", 2, 3),
        )

        # Malformed partial string does not crash
        res_bad_str = evaluate_immunization_schedule(
            "p-flu-bad",
            date(2015, 1, 1),
            date(2026, 2, 15),
            [
                ImmunizationRecordInput(
                    immunization_id="fx",
                    vaccine_name="Influenza",
                    cvx_code="140",
                    occurrence_date="unknown",
                )
            ],
            schedule_profile="ve_pai_svpp",
        )
        flu_bad = next(s for s in res_bad_str.series if s.antigen == "influenza")
        self.assertEqual(flu_bad.status, "due_now")

        # Lowercase location_country still defaults to ve_pai_svpp
        from src.api.clinical_records.application.immunizations_cases import (
            default_schedule_profile_for_account,
        )

        self.assertEqual(
            default_schedule_profile_for_account(
                SimpleNamespace(location_country="ve ")
            ),
            "ve_pai_svpp",
        )

    def test_shared_golden_json_fixture_cases(self):
        import json
        from pathlib import Path

        fixture_path = (
            Path(__file__).resolve().parent
            / "fixtures"
            / "pediatric_immunization_golden.json"
        )
        raw_bytes = fixture_path.read_bytes()
        self.assertNotIn(b"\r\n", raw_bytes, "Golden fixture must use LF line endings")
        doc = json.loads(raw_bytes.decode("utf-8"))
        self.assertEqual(doc["schemaVersion"], 1)
        self.assertGreaterEqual(len(doc["cases"]), 12)
        for case in doc["cases"]:
            with self.subTest(case=case["id"]):
                records = [
                    ImmunizationRecordInput(
                        immunization_id=r["immunizationId"],
                        vaccine_name=r["vaccineName"],
                        cvx_code=r.get("cvxCode"),
                        occurrence_date=r["occurrenceDate"],
                        record_status=r.get("recordStatus", "valid"),
                        adverse_event_note=r.get("adverseEventNote"),
                        contraindication_note=r.get("contraindicationNote"),
                    )
                    for r in case["records"]
                ]
                res = evaluate_immunization_schedule(
                    patient_id=f"golden-{case['id']}",
                    birth_date=date.fromisoformat(case["birthDate"]),
                    evaluated_on=date.fromisoformat(case["evaluatedOn"]),
                    records=records,
                    schedule_profile=case["scheduleProfile"],
                )
                by_antigen = {s.antigen: s for s in res.series}
                for antigen, exp in case.get("expectSeries", {}).items():
                    self.assertIn(antigen, by_antigen)
                    actual = by_antigen[antigen]
                    if "validDosesRecorded" in exp:
                        self.assertEqual(
                            actual.valid_doses_recorded, exp["validDosesRecorded"]
                        )
                    if "targetDoses" in exp:
                        self.assertEqual(actual.target_doses, exp["targetDoses"])
                    if "status" in exp:
                        self.assertEqual(actual.status, exp["status"])
                    if "noteContains" in exp:
                        self.assertIn(exp["noteContains"], actual.note)
                sig_codes = {s.code for s in res.signals}
                for expected_sig in case.get("expectSignals", []):
                    self.assertIn(expected_sig, sig_codes)
                for forbidden_sig in case.get("expectForbiddenSignals", []):
                    self.assertNotIn(forbidden_sig, sig_codes)

    def test_future_live_vaccine_and_future_partial_date_are_ignored(self):
        res = evaluate_immunization_schedule(
            patient_id="future-guard",
            birth_date=date(2024, 1, 1),
            evaluated_on=date(2025, 6, 15),
            records=[
                ImmunizationRecordInput(
                    immunization_id="mmr-1",
                    vaccine_name="SRP",
                    cvx_code="03",
                    occurrence_date="2025-05-01",
                ),
                ImmunizationRecordInput(
                    immunization_id="var-future",
                    vaccine_name="Varicela",
                    cvx_code="21",
                    occurrence_date="2025-06-20",
                ),
                ImmunizationRecordInput(
                    immunization_id="hepb-future-partial",
                    vaccine_name="Hepatitis B",
                    cvx_code="08",
                    occurrence_date="2099",
                ),
                ImmunizationRecordInput(
                    immunization_id="hepb-future-ym",
                    vaccine_name="Hepatitis B",
                    cvx_code="08",
                    occurrence_date="2025-07",
                ),
            ],
            schedule_profile="cdc_cdsi",
        )
        sig_codes = {s.code for s in res.signals}
        self.assertNotIn("live_vaccine_28d_spacing", sig_codes)
        by_ag = {s.antigen: s for s in res.series}
        self.assertEqual(by_ag["hepb"].valid_doses_recorded, 0)
