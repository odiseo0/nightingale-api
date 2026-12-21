from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from src.api.accounts.domain.accounts import ClinicalPermissions
from src.api.analytics.application.growth_cases import read_pediatric_vitals
from src.api.analytics.domain.growth import GrowthPoint, evaluate_growth_signals
from src.api.analytics.domain.pediatric_vitals import (
    AAP2017_BP_DATA_DIR,
    AAP2017_BP_DATASET_SHA256,
    AAP2017_BP_VERSION,
    evaluate_heart_rate,
    evaluate_pediatric_bp,
    evaluate_respiratory_rate,
    verify_aap2017_bp_integrity,
)
from src.core import Ok


class Aap2017IntegrityTests(unittest.TestCase):
    def test_aap2017_manifest_sha256_verified(self):
        manifest = verify_aap2017_bp_integrity()
        self.assertEqual(manifest.version, AAP2017_BP_VERSION)
        self.assertEqual(manifest.dataset_sha256, AAP2017_BP_DATASET_SHA256)

    def test_tampered_aap2017_table_raises(self):
        with TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / "aap2017_bp"
            shutil.copytree(AAP2017_BP_DATA_DIR, copy_dir)
            target = copy_dir / "bp_tables.json"
            target.write_bytes(target.read_bytes() + b" ")
            with self.assertRaises(RuntimeError):
                verify_aap2017_bp_integrity(copy_dir)


class GrowthVelocityAndSignalsTests(unittest.TestCase):
    def test_velocity_neonatal_loss_delayed_recovery_and_lane_crossing(self):
        pts = [
            GrowthPoint(
                measured_at="2026-01-05",
                value="2.80",
                age_days=4,
                x_value="4",
                x_unit="days",
                z_score="-1.4000",
                percentile="8.08",
                source_measurement_id="m1",
                source_version=1,
            ),
            GrowthPoint(
                measured_at="2026-01-16",
                value="3.05",
                age_days=15,
                x_value="15",
                x_unit="days",
                z_score="-1.1000",
                percentile="13.57",
                source_measurement_id="m2",
                source_version=1,
            ),
            GrowthPoint(
                measured_at="2026-02-15",
                value="3.45",
                age_days=45,
                x_value="45",
                x_unit="days",
                z_score="1.1000",
                percentile="86.43",
                source_measurement_id="m3",
                source_version=1,
            ),
        ]
        vel, signals = evaluate_growth_signals(
            "weight_for_age", pts, birth_weight_g=3200
        )
        self.assertEqual(vel, "13.3")
        codes = [s.code for s in signals]
        self.assertIn("neonatal_excessive_weight_loss", codes)
        self.assertIn("neonatal_weight_recovery_delayed", codes)
        self.assertIn("growth_velocity_low", codes)
        self.assertIn("percentile_lane_crossing_up", codes)


class PediatricVitalsTests(unittest.TestCase):
    def test_hr_and_rr_age_brackets(self):
        hr_nb = evaluate_heart_rate(10, 145, "2026-01-11")
        self.assertIsNotNone(hr_nb)
        self.assertEqual(hr_nb.status, "within_reference")

        rr_preschool = evaluate_respiratory_rate(1500, 34, "2026-01-11")
        self.assertIsNotNone(rr_preschool)
        self.assertEqual(rr_preschool.status, "above_reference")

    def test_aap2017_bp_under_3_vs_child_height_percentile_vs_adolescent(self):
        under3 = evaluate_pediatric_bp("male", 2, 50.0, 95, 55, "2026-01-11")
        self.assertEqual(under3.category, "orientative_under_3y")
        self.assertEqual(under3.reference_source, "neonatal_under_3y_orientative")
        self.assertEqual(under3.map_mmhg, "68.3")
        self.assertEqual(under3.hypotension_threshold_sbp, "74")
        self.assertFalse(under3.hypotension_signal)
        self.assertIsNotNone(under3.orientative_range_summary)
        self.assertEqual(under3.severity, "info")
        self.assertIsNotNone(under3.limit_explanation)

        boy5_normal = evaluate_pediatric_bp("male", 5, 50.0, 102, 60, "2026-01-11")
        self.assertEqual(boy5_normal.category, "normal")
        self.assertEqual(boy5_normal.reference_source, "aap_2017")
        self.assertEqual(boy5_normal.map_mmhg, "74")
        self.assertEqual(boy5_normal.hypotension_threshold_sbp, "80")
        self.assertFalse(boy5_normal.hypotension_signal)
        self.assertEqual(boy5_normal.p90_sbp, "108")
        self.assertEqual(boy5_normal.p95_sbp, "112")

        boy5_stage1 = evaluate_pediatric_bp("male", 5, 50.0, 114, 72, "2026-01-11")
        self.assertEqual(boy5_stage1.category, "stage_1_range")
        self.assertEqual(boy5_stage1.reference_source, "aap_2017")
        self.assertEqual(boy5_stage1.map_mmhg, "86")

        teen_elevated = evaluate_pediatric_bp("female", 14, None, 124, 76, "2026-01-11")
        self.assertEqual(teen_elevated.category, "elevated")
        self.assertEqual(teen_elevated.reference_source, "aap_2017")
        self.assertEqual(teen_elevated.map_mmhg, "92")

    def test_under_3y_orientative_brackets_and_hypotension_thresholds(self):
        neonate_hypo = evaluate_pediatric_bp(
            None, 0, None, 55, 35, "2026-01-11", age_days=5
        )
        self.assertEqual(neonate_hypo.category, "below_hypotension_threshold")
        self.assertEqual(neonate_hypo.reference_source, "neonatal_under_3y_orientative")
        self.assertEqual(neonate_hypo.hypotension_threshold_sbp, "60")
        self.assertTrue(neonate_hypo.hypotension_signal)
        self.assertEqual(neonate_hypo.map_mmhg, "41.7")
        self.assertEqual(neonate_hypo.severity, "info")

        infant_ok = evaluate_pediatric_bp(
            None, 0, None, 82, 52, "2026-01-11", age_days=120
        )
        self.assertEqual(infant_ok.category, "orientative_under_3y")
        self.assertEqual(infant_ok.reference_source, "neonatal_under_3y_orientative")
        self.assertEqual(infant_ok.hypotension_threshold_sbp, "70")
        self.assertFalse(infant_ok.hypotension_signal)
        self.assertEqual(infant_ok.map_mmhg, "62")
        self.assertEqual(infant_ok.severity, "info")

        child5_hypo = evaluate_pediatric_bp("male", 5, 50.0, 74, 48, "2026-01-11")
        self.assertEqual(child5_hypo.category, "below_hypotension_threshold")
        self.assertEqual(child5_hypo.reference_source, "aap_2017")
        self.assertEqual(child5_hypo.hypotension_threshold_sbp, "80")
        self.assertTrue(child5_hypo.hypotension_signal)
        self.assertEqual(child5_hypo.p90_sbp, "108")
        self.assertEqual(child5_hypo.severity, "info")

        teen14_hypo = evaluate_pediatric_bp("female", 14, None, 85, 55, "2026-01-11")
        self.assertEqual(teen14_hypo.category, "below_hypotension_threshold")
        self.assertEqual(teen14_hypo.reference_source, "aap_2017")
        self.assertEqual(teen14_hypo.hypotension_threshold_sbp, "90")
        self.assertTrue(teen14_hypo.hypotension_signal)
        self.assertEqual(teen14_hypo.severity, "info")


class ReadPediatricVitalsUseCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_pediatric_vitals_evaluates_latest_records(self):
        account_id = uuid7()
        patient_id = uuid7()
        scope = SimpleNamespace(
            account_id=account_id,
            user_id=uuid7(),
            device_id=uuid7(),
            owner=True,
            clinical_permissions=ClinicalPermissions(),
        )
        patient = SimpleNamespace(id=patient_id, birth_date=date(2020, 6, 1))
        profile = SimpleNamespace(sex_at_birth="female")
        measured_at = datetime(2026, 6, 10, 10, 0, tzinfo=UTC)
        hr_row = SimpleNamespace(
            id=uuid7(), kind="heart_rate", value=96, measured_at=measured_at, record_status="valid"
        )
        rr_row = SimpleNamespace(
            id=uuid7(), kind="respiratory_rate", value=22, measured_at=measured_at, record_status="valid"
        )
        bp_row = SimpleNamespace(
            id=uuid7(),
            kind="blood_pressure",
            systolic_value=114,
            diastolic_value=74,
            measured_at=measured_at,
            record_status="valid",
        )
        ht_row = SimpleNamespace(
            id=uuid7(), kind="height", value=115, measured_at=measured_at, record_status="valid"
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        async def fake_series(_db, _acc, _pat, kind, *, from_at=None, until_at=None):
            return {
                "length": [],
                "height": [ht_row],
            }[kind]

        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_today",
                AsyncMock(return_value=date(2026, 4, 2)),
            ),
            patch(
                "src.api.clinical_records.repository.dao.dao_clinical_profiles.get_by",
                AsyncMock(return_value=profile),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_latest",
                AsyncMock(return_value=[hr_row, rr_row, bp_row]),
            ),
            patch(
                "src.api.clinical_records.repository.dao.dao_measurements.series_for_kind",
                AsyncMock(side_effect=fake_series),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            result = await read_pediatric_vitals(
                SimpleNamespace(), "token", account_id, patient_id
            )

        self.assertIsInstance(result, Ok)
        resp = result.value
        self.assertEqual(resp.heart_rate.status, "within_reference")
        self.assertEqual(resp.respiratory_rate.status, "within_reference")
        self.assertEqual(resp.blood_pressure.category, "stage_1_range")
        self.assertEqual(resp.reference_version, AAP2017_BP_VERSION)

    async def test_read_pediatric_vitals_under_3y_skips_length_height_queries(self):
        account_id = uuid7()
        patient_id = uuid7()
        scope = SimpleNamespace(
            account_id=account_id,
            user_id=uuid7(),
            device_id=uuid7(),
            owner=True,
            clinical_permissions=ClinicalPermissions(),
        )
        patient = SimpleNamespace(id=patient_id, birth_date=date(2026, 6, 1))
        profile = SimpleNamespace(sex_at_birth="male")
        measured_at = datetime(2026, 6, 11, 14, 0, tzinfo=UTC)
        bp_row = SimpleNamespace(
            id=uuid7(),
            kind="blood_pressure",
            systolic_value=56,
            diastolic_value=36,
            measured_at=measured_at,
            record_status="valid",
        )
        queried_kinds: list[str] = []

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        async def fake_series(_db, _acc, _pat, kind, *, from_at=None, until_at=None):
            queried_kinds.append(kind)
            return []

        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_today",
                AsyncMock(return_value=date(2026, 6, 11)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                AsyncMock(return_value=profile),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_latest",
                AsyncMock(return_value=[bp_row]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_series",
                AsyncMock(side_effect=fake_series),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            result = await read_pediatric_vitals(
                SimpleNamespace(), "token", account_id, patient_id
            )

        self.assertIsInstance(result, Ok)
        self.assertNotIn("length", queried_kinds)
        self.assertNotIn("height", queried_kinds)
        bp = result.value.blood_pressure
        self.assertIsNotNone(bp)
        self.assertEqual(bp.category, "below_hypotension_threshold")
        self.assertEqual(bp.reference_source, "neonatal_under_3y_orientative")
        self.assertEqual(bp.hypotension_threshold_sbp, "60")
        self.assertTrue(bp.hypotension_signal)
        self.assertEqual(bp.map_mmhg, "42.7")

    async def test_18yo_hr_rr_and_unavailable_bp(self):
        from src.api.analytics.domain.pediatric_vitals import (
            evaluate_heart_rate,
            evaluate_pediatric_bp,
            evaluate_respiratory_rate,
        )

        # 18-year-old (6575 days): HR/RR evaluated; BP out of 3-17y AAP 2017 range
        hr_18 = evaluate_heart_rate(6575, 72.0, "2026-06-10")
        rr_18 = evaluate_respiratory_rate(6575, 16.0, "2026-06-10")
        self.assertIsNotNone(hr_18)
        self.assertIsNotNone(rr_18)
        self.assertEqual(hr_18.status, "within_reference")
        self.assertEqual(rr_18.status, "within_reference")

        bp_empty = evaluate_pediatric_bp(
            age_years=6,
            sex="female",
            height_percentile=50.0,
            systolic_mmhg=None,
            diastolic_mmhg=None,
            measured_at="2026-06-10",
        )
        self.assertEqual(bp_empty.category, "unavailable")

    def test_bp_audit_regressions_leap_year_missing_sex_and_concurrent_dbp(self):
        # Leap-year infant: age_years=0, age_days=365 -> infant 70 mmHg, NOT adolescent 90
        leap_infant = evaluate_pediatric_bp(
            None, 0, None, 82, 52, "2024-12-31", age_days=365
        )
        self.assertEqual(leap_infant.category, "orientative_under_3y")
        self.assertEqual(leap_infant.hypotension_threshold_sbp, "70")
        self.assertFalse(leap_infant.hypotension_signal)
        self.assertIn("Lactante menor", leap_infant.message)
        self.assertNotIn("PA en rango orientativo", leap_infant.message)

        # <3y severe HTN copy must not claim BP is within normal range
        under3_high = evaluate_pediatric_bp(
            None, 1, None, 180, 110, "2026-06-10", age_days=500
        )
        self.assertEqual(under3_high.category, "orientative_under_3y")
        self.assertIn("Referencia orientativa", under3_high.message)
        self.assertNotIn("PA en rango orientativo", under3_high.message)

        # 13-17y AAP 2017 does not require sex
        teen_no_sex = evaluate_pediatric_bp(
            None, 15, None, 145, 95, "2026-06-10"
        )
        self.assertEqual(teen_no_sex.category, "stage_2_range")
        self.assertEqual(teen_no_sex.reference_source, "aap_2017")

        # 3-12y missing sex / height must still surface hypotension signal
        child_no_sex_hypo = evaluate_pediatric_bp(
            None, 10, None, 75, 50, "2026-06-10"
        )
        self.assertEqual(child_no_sex_hypo.category, "below_hypotension_threshold")
        self.assertTrue(child_no_sex_hypo.hypotension_signal)
        self.assertEqual(child_no_sex_hypo.hypotension_threshold_sbp, "90")

        child_no_ht_hypo = evaluate_pediatric_bp(
            "male", 5, None, 70, 45, "2026-06-10"
        )
        self.assertEqual(child_no_ht_hypo.category, "below_hypotension_threshold")
        self.assertTrue(child_no_ht_hypo.hypotension_signal)

        # Concurrent low SBP + Stage 2 DBP surfaces DBP warning
        teen_mixed = evaluate_pediatric_bp(
            "female", 14, None, 85, 100, "2026-06-10"
        )
        self.assertEqual(teen_mixed.category, "below_hypotension_threshold")
        self.assertIn("PAD 100", teen_mixed.message)
        self.assertIn("estadio 2", teen_mixed.message)

    async def test_read_pediatric_vitals_bp_before_birth_date_message(self):
        account_id = uuid7()
        patient_id = uuid7()
        scope = SimpleNamespace(
            account_id=account_id,
            user_id=uuid7(),
            device_id=uuid7(),
            owner=True,
            clinical_permissions=ClinicalPermissions(),
        )
        patient = SimpleNamespace(id=patient_id, birth_date=date(2026, 6, 15))
        bp_row = SimpleNamespace(
            id=uuid7(),
            kind="blood_pressure",
            systolic_value=70,
            diastolic_value=45,
            measured_at=datetime(2026, 6, 10, 12, 0, tzinfo=UTC),
            record_status="valid",
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_today",
                AsyncMock(return_value=date(2026, 6, 11)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                AsyncMock(return_value=SimpleNamespace(sex_at_birth="male")),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_latest",
                AsyncMock(return_value=[bp_row]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_pediatric_vitals(
                SimpleNamespace(), "tok", account_id, patient_id
            )
        self.assertIsInstance(res, Ok)
        self.assertEqual(res.value.age_days, 0)
        self.assertEqual(res.value.blood_pressure.category, "unavailable")
        self.assertIn("precede", res.value.blood_pressure.message)
