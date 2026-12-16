from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from src.api.accounts.domain.accounts import ClinicalPermissions
from src.api.analytics.application.growth_cases import read_growth
from src.api.analytics.domain.growth import (
    GrowthInput,
    GrowthLimit,
    GrowthResult,
    adjust_length_height_cm,
    adjusted_z_score_from_lms,
    compute_corrected_age_days,
    compute_growth,
    percentile_from_z_score,
    z_score_from_lms,
)
from src.api.analytics.domain.references import (
    LmsParams,
    LmsRow,
    WHO_DAYS_PER_MONTH,
    WHO_LMS_DATA_DIR,
    WHO_LMS_DATASET_SHA256,
    WHO_LMS_VERSION,
    lookup_who2006_day_lms,
    lookup_who2006_lenhei_lms,
    lookup_who2007_month_lms,
    verify_who_lms_integrity,
)
from src.core import Ok


def _who_anthro_reference_z(y: float, l: float, m: float, s: float, adjusted: bool = True) -> float:
    """Reference implementation matching WorldHealthOrganization/anthro R/z-score-helper.R."""
    raw = math.log(y / m) / s if l == 0 else ((y / m) ** l - 1.0) / (s * l)
    if not adjusted:
        return raw
    calc_sd = (lambda sd: m * math.exp(s * sd)) if l == 0 else (lambda sd: m * ((1.0 + l * s * sd) ** (1.0 / l)))
    if raw > 3.0:
        sd3_pos = calc_sd(3.0)
        sd23_pos = sd3_pos - calc_sd(2.0)
        return 3.0 + (y - sd3_pos) / sd23_pos
    if raw < -3.0:
        sd3_neg = calc_sd(-3.0)
        sd23_neg = calc_sd(-2.0) - sd3_neg
        return -3.0 + (y - sd3_neg) / sd23_neg
    return raw


class WhoDatasetIntegrityTests(unittest.TestCase):
    def test_manifest_sha256_and_row_counts_are_verified(self):
        manifest = verify_who_lms_integrity()
        self.assertEqual(manifest.version, WHO_LMS_VERSION)
        self.assertEqual(manifest.dataset_sha256, WHO_LMS_DATASET_SHA256)
        self.assertEqual(len(manifest.file_hashes), 9)
        self.assertEqual(manifest.total_rows, 3654 * 4 + 1302 + 1102 + 124 + 340 * 2)

    def test_tampered_table_fails_sha256_verification(self):
        with TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / "who_lms"
            shutil.copytree(WHO_LMS_DATA_DIR, copy_dir)
            target = copy_dir / "weianthro.txt"
            target.write_bytes(target.read_bytes() + b"\n")
            with self.assertRaises(RuntimeError):
                verify_who_lms_integrity(copy_dir)


class WhoGrowthGoldenTests(unittest.TestCase):
    def test_birth_weight_matches_official_median(self):
        row = lookup_who2006_day_lms("weight_for_age", "male", 0)
        self.assertIsNotNone(row)
        self.assertEqual(row.mu, Decimal("3.3464"))
        result = compute_growth(
            GrowthInput(
                reference_code="who2006",
                indicator="weight_for_age",
                sex="male",
                age_days=0,
                value=Decimal("3.3464"),
            )
        )
        self.assertIsInstance(result, GrowthResult)
        self.assertEqual(result.z_score, Decimal("0.0000"))
        self.assertEqual(result.percentile, Decimal("50.00"))
        self.assertEqual(result.reference_sha256, WHO_LMS_DATASET_SHA256)

    def test_zero_lambda_uses_decimal_logarithm(self):
        row = LmsRow(
            reference_code="who2006",
            indicator="weight_for_age",
            sex="male",
            age_days=0,
            lambda_=Decimal("0"),
            mu=Decimal("10"),
            sigma=Decimal("0.1"),
        )
        result = z_score_from_lms(Decimal("20"), row)
        self.assertEqual(result, Decimal("2").ln() / Decimal("0.1"))

    def test_golden_who2006_daily_parity_across_all_age_indicators(self):
        cases = [
            ("weight_for_age", "male", 0, Decimal("3.3464")),
            ("weight_for_age", "female", 0, Decimal("3.2322")),
            ("weight_for_age", "male", 152, Decimal("7.5105")),
            ("weight_for_age", "female", 152, Decimal("6.8850")),
            ("weight_for_age", "male", 365, Decimal("9.6479")),
            ("weight_for_age", "female", 365, Decimal("8.9481")),
            ("weight_for_age", "male", 730, Decimal("12.1515")),
            ("weight_for_age", "female", 731, Decimal("11.4910")),
            ("weight_for_age", "male", 1826, Decimal("18.3328")),
            ("weight_for_age", "female", 1826, Decimal("18.2193")),
            ("length_height_for_age", "male", 0, Decimal("49.8842")),
            ("length_height_for_age", "female", 0, Decimal("49.1477")),
            ("length_height_for_age", "male", 365, Decimal("75.7488")),
            ("length_height_for_age", "female", 365, Decimal("74.0150")),
            ("length_height_for_age", "male", 730, Decimal("87.8161")),
            ("length_height_for_age", "female", 731, Decimal("85.7200")),
            ("length_height_for_age", "male", 1826, Decimal("109.9500")),
            ("bmi_for_age", "male", 0, Decimal("13.4069")),
            ("bmi_for_age", "female", 0, Decimal("13.3450")),
            ("bmi_for_age", "male", 365, Decimal("16.8200")),
            ("bmi_for_age", "female", 730, Decimal("15.4400")),
            ("bmi_for_age", "male", 1826, Decimal("15.2600")),
            ("head_circumference_for_age", "male", 0, Decimal("34.4618")),
            ("head_circumference_for_age", "female", 0, Decimal("33.8787")),
            ("head_circumference_for_age", "male", 152, Decimal("42.6000")),
            ("head_circumference_for_age", "female", 365, Decimal("44.9000")),
            ("head_circumference_for_age", "male", 730, Decimal("48.2000")),
            ("head_circumference_for_age", "female", 1826, Decimal("49.9000")),
        ]
        for indicator, sex, age_days, value in cases:
            with self.subTest(indicator=indicator, sex=sex, age_days=age_days):
                row = lookup_who2006_day_lms(indicator, sex, age_days)
                self.assertIsNotNone(row)
                adjusted = indicator in ("weight_for_age", "bmi_for_age")
                expected = _who_anthro_reference_z(
                    float(value), float(row.lambda_), float(row.mu), float(row.sigma), adjusted
                )
                result = compute_growth(
                    GrowthInput(
                        reference_code="who2006",
                        indicator=indicator,
                        sex=sex,
                        age_days=age_days,
                        value=value,
                    )
                )
                self.assertIsInstance(result, GrowthResult)
                self.assertLessEqual(abs(float(result.z_score) - expected), 0.0001)

    def test_sd23_extreme_tail_adjustment_for_abs_z_gt_3(self):
        row = lookup_who2006_day_lms("weight_for_age", "male", 365)
        self.assertIsNotNone(row)
        for value in (Decimal("16.5"), Decimal("5.5")):
            raw = z_score_from_lms(value, row)
            self.assertGreater(abs(raw), Decimal("3"))
            adj = adjusted_z_score_from_lms(value, row)
            expected = _who_anthro_reference_z(
                float(value), float(row.lambda_), float(row.mu), float(row.sigma), adjusted=True
            )
            self.assertNotAlmostEqual(float(adj), float(raw), places=2)
            self.assertLessEqual(abs(float(adj) - expected), 0.0001)

        # Independent published WHO 2006 / 2007 reference oracle passed through compute_growth
        # Boy 12 months (365d) published WHO median weight ~9.6 kg -> |Z| < 0.05
        med_wfa = compute_growth(
            GrowthInput(
                reference_code="who2006",
                indicator="weight_for_age",
                sex="male",
                age_days=365,
                value=Decimal("9.6"),
            )
        )
        self.assertIsInstance(med_wfa, GrowthResult)
        self.assertLess(abs(float(med_wfa.z_score)), 0.05)

        # Extreme tail |Z| > 3 through compute_growth (not only direct z_score_from_lms)
        ext_wfa = compute_growth(
            GrowthInput(
                reference_code="who2006",
                indicator="weight_for_age",
                sex="male",
                age_days=365,
                value=Decimal("16.5"),
            )
        )
        self.assertIsInstance(ext_wfa, GrowthResult)
        self.assertEqual(ext_wfa.z_score, Decimal("5.3257"))

        # WHO 2007 girl 10y (3650d) BMI 16.5 -> slightly below median (-0.0540)
        who2007_bfa = compute_growth(
            GrowthInput(
                reference_code="who2007",
                indicator="bmi_for_age",
                sex="female",
                age_days=3650,
                value=Decimal("16.5"),
            )
        )
        self.assertIsInstance(who2007_bfa, GrowthResult)
        self.assertEqual(who2007_bfa.z_score, Decimal("-0.0540"))

    def test_progressive_percentile_lane_crossing_signal(self):
        from src.api.analytics.domain.growth import GrowthPoint, evaluate_growth_signals

        pts = [
            GrowthPoint(
                measured_at=d,
                value=v,
                age_days=age,
                x_value=str(age),
                x_unit="days",
                percentile=pct,
                source_measurement_id=f"m{i}",
                source_version=1,
            )
            for i, (d, v, age, pct) in enumerate(
                [
                    ("2026-01-01", "8.0", 180, "76.00"),
                    ("2026-03-01", "8.2", 240, "55.00"),
                    ("2026-05-01", "8.3", 300, "26.00"),
                    ("2026-07-01", "8.4", 360, "12.00"),
                ]
            )
        ]
        _vel, signals = evaluate_growth_signals("weight_for_age", pts)
        self.assertIn("percentile_lane_crossing_down", {s.code for s in signals})

    def test_corrected_gestational_age_rules_and_limits(self):
        self.assertEqual(compute_corrected_age_days(100, 32, 0), 44)
        self.assertEqual(compute_corrected_age_days(730, 34, 3), 691)
        self.assertIsNone(compute_corrected_age_days(731, 32, 0))
        self.assertIsNone(compute_corrected_age_days(100, 37, 0))
        self.assertIsNone(compute_corrected_age_days(100, None, None))

        preterm_res = compute_growth(
            GrowthInput(
                indicator="weight_for_age",
                sex="male",
                age_days=100,
                value=Decimal("4.4"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(preterm_res, GrowthResult)
        self.assertEqual(preterm_res.corrected_age_days, 44)
        self.assertEqual(preterm_res.x_value, "44")

        cutoff_res = compute_growth(
            GrowthInput(
                indicator="weight_for_age",
                sex="male",
                age_days=731,
                value=Decimal("12.2"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(cutoff_res, GrowthResult)
        self.assertIsNone(cutoff_res.corrected_age_days)
        self.assertEqual(cutoff_res.x_value, "731")

        negative_corrected = compute_growth(
            GrowthInput(
                indicator="weight_for_age",
                sex="male",
                age_days=14,
                value=Decimal("2.1"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(negative_corrected, GrowthLimit)
        self.assertEqual(negative_corrected.corrected_age_days, -42)
        self.assertIn("no se extrapola", negative_corrected.limit_explanation)

    def test_length_height_07cm_conversion_at_730_731_days(self):
        self.assertEqual(adjust_length_height_cm(Decimal("85.0"), "height", 729), (Decimal("85.7"), Decimal("0.7")))
        self.assertEqual(adjust_length_height_cm(Decimal("85.0"), "height", 730), (Decimal("85.7"), Decimal("0.7")))
        self.assertEqual(adjust_length_height_cm(Decimal("85.0"), "length", 730), (Decimal("85.0"), None))
        self.assertEqual(adjust_length_height_cm(Decimal("85.0"), "length", 731), (Decimal("84.3"), Decimal("-0.7")))
        self.assertEqual(adjust_length_height_cm(Decimal("85.0"), "height", 731), (Decimal("85.0"), None))

        standing_under_2 = compute_growth(
            GrowthInput(
                indicator="length_height_for_age",
                sex="male",
                age_days=729,
                value=Decimal("87.1"),
                measurement_kind="height",
            )
        )
        self.assertIsInstance(standing_under_2, GrowthResult)
        self.assertEqual(standing_under_2.length_height_adjustment_cm, Decimal("0.7"))

        recumbent_over_2 = compute_growth(
            GrowthInput(
                indicator="length_height_for_age",
                sex="male",
                age_days=731,
                value=Decimal("87.9"),
                measurement_kind="length",
            )
        )
        self.assertIsInstance(recumbent_over_2, GrowthResult)
        self.assertEqual(recumbent_over_2.length_height_adjustment_cm, Decimal("-0.7"))

    def test_weight_for_length_grid_interpolation_and_limits(self):
        wfl_cases = [
            ("male", 200, Decimal("70.0"), Decimal("8.4"), "length"),
            ("female", 200, Decimal("70.05"), Decimal("8.2"), "length"),
            ("male", 900, Decimal("90.0"), Decimal("12.9"), "height"),
            ("female", 900, Decimal("90.04"), Decimal("12.6"), "height"),
        ]
        for sex, age_days, len_cm, weight_kg, kind in wfl_cases:
            with self.subTest(sex=sex, age_days=age_days, len_cm=len_cm):
                row = lookup_who2006_lenhei_lms(sex, len_cm, kind)
                self.assertIsNotNone(row)
                expected = _who_anthro_reference_z(
                    float(weight_kg), float(row.lambda_), float(row.mu), float(row.sigma), adjusted=True
                )
                res = compute_growth(
                    GrowthInput(
                        indicator="weight_for_length",
                        sex=sex,
                        age_days=age_days,
                        value=weight_kg,
                        length_cm=len_cm,
                        measurement_kind=kind,
                    )
                )
                self.assertIsInstance(res, GrowthResult)
                self.assertEqual(res.x_unit, "cm")
                self.assertLessEqual(abs(float(res.z_score) - expected), 0.0001)

        too_short = compute_growth(
            GrowthInput(
                indicator="weight_for_length",
                sex="male",
                age_days=100,
                value=Decimal("2.5"),
                length_cm=Decimal("44.9"),
                measurement_kind="length",
            )
        )
        self.assertIsInstance(too_short, GrowthLimit)

        too_tall = compute_growth(
            GrowthInput(
                indicator="weight_for_length",
                sex="male",
                age_days=1200,
                value=Decimal("24.0"),
                length_cm=Decimal("120.1"),
                measurement_kind="height",
            )
        )
        self.assertIsInstance(too_tall, GrowthLimit)

    def test_who2007_school_age_interpolation_and_limits(self):
        who2007_cases = [
            ("weight_for_age", "male", 2500, Decimal("22.5")),
            ("weight_for_age", "female", 3652, Decimal("31.9")),
            ("length_height_for_age", "male", 2500, Decimal("120.0")),
            ("length_height_for_age", "female", 5000, Decimal("158.0")),
            ("bmi_for_age", "male", 3000, Decimal("16.5")),
            ("bmi_for_age", "female", 6900, Decimal("21.4")),
        ]
        for indicator, sex, age_days, val in who2007_cases:
            with self.subTest(indicator=indicator, sex=sex, age_days=age_days):
                age_m = Decimal(age_days) / WHO_DAYS_PER_MONTH
                row = lookup_who2007_month_lms(indicator, sex, age_m)
                self.assertIsNotNone(row)
                adjusted = indicator in ("weight_for_age", "bmi_for_age")
                expected = _who_anthro_reference_z(
                    float(val), float(row.lambda_), float(row.mu), float(row.sigma), adjusted
                )
                res = compute_growth(
                    GrowthInput(
                        indicator=indicator,
                        sex=sex,
                        age_days=age_days,
                        value=val,
                    )
                )
                self.assertIsInstance(res, GrowthResult)
                self.assertEqual(res.reference_code, "who2007")
                self.assertLessEqual(abs(float(res.z_score) - expected), 0.0001)

        wfa_over_120m = compute_growth(
            GrowthInput(
                reference_code="who2007",
                indicator="weight_for_age",
                sex="male",
                age_days=3700,
                value=Decimal("40.0"),
            )
        )
        self.assertIsInstance(wfa_over_120m, GrowthLimit)

        hc_over_5y = compute_growth(
            GrowthInput(
                indicator="head_circumference_for_age",
                sex="male",
                age_days=1827,
                value=Decimal("51.0"),
            )
        )
        self.assertIsInstance(hc_over_5y, GrowthLimit)


class ReadGrowthUseCaseTests(unittest.IsolatedAsyncioTestCase):
    def _row(self, kind: str, value: Decimal, measured_on: date, version: int = 1):
        return SimpleNamespace(
            id=uuid7(),
            kind=kind,
            value=value,
            measured_at=datetime(measured_on.year, measured_on.month, measured_on.day, 10, 0, tzinfo=UTC),
            record_status="valid",
            version=version,
        )

    async def test_read_growth_covers_all_five_indicators_and_corrected_age(self):
        account_id = uuid7()
        patient_id = uuid7()
        birth = date(2025, 1, 1)
        measured_on = date(2025, 4, 11)  # 100 days chronological; 32w -> 44d corrected
        missing_partner_on = date(2025, 6, 1)

        patient = SimpleNamespace(birth_date=birth)
        profile = SimpleNamespace(
            sex_at_birth="male",
            gestational_age_weeks=32,
            gestational_age_days=0,
        )
        series_map = {
            "weight": [
                self._row("weight", Decimal("4.4"), measured_on),
                self._row("weight", Decimal("5.9"), missing_partner_on),
            ],
            "length": [self._row("length", Decimal("54.0"), measured_on)],
            "height": [self._row("height", Decimal("53.3"), measured_on)],
            "head_circumference": [self._row("head_circumference", Decimal("37.0"), measured_on)],
        }

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        async def fake_series(_db, _acc, _pat, kind):
            return series_map.get(kind, [])

        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            owner=True, clinical_permissions=ClinicalPermissions()
                        )
                    )
                ),
            ),
            patch("src.api.analytics.application.growth_cases.clinical_patient", AsyncMock(return_value=patient)),
            patch("src.api.clinical_records.repository.dao.dao_clinical_profiles.get_by", AsyncMock(return_value=profile)),
            patch("src.api.clinical_records.repository.dao.dao_measurements.series_for_kind", AsyncMock(side_effect=fake_series)),
            patch("src.api.analytics.application.growth_cases.record_clinical_read", AsyncMock()),
        ):
            for indicator in (
                "weight_for_age",
                "length_height_for_age",
                "weight_for_length",
                "bmi_for_age",
                "head_circumference_for_age",
            ):
                res = await read_growth(None, "tok", account_id, patient_id, indicator)
                self.assertIsInstance(res, Ok)
                resp = res.value
                self.assertTrue(resp.uses_corrected_age)
                self.assertEqual(resp.reference_code, "who2006")
                self.assertEqual(resp.reference_sha256, WHO_LMS_DATASET_SHA256)
                self.assertIsNotNone(resp.points[0].z_score)
                self.assertIsNotNone(resp.points[0].percentile)
                if indicator in ("weight_for_length", "bmi_for_age"):
                    self.assertEqual(len(resp.points), 2)
                    self.assertIsNotNone(resp.points[1].limit_explanation)

        # Longitudinal 0-19y series spanning who2006 (< 5y) and who2007 (>= 5y) preserves per-point reference_code
        longitudinal_patient = SimpleNamespace(id=patient_id, birth_date=date(2020, 1, 1))
        longitudinal_profile = SimpleNamespace(
            sex_at_birth="female",
            gestational_age_weeks=None,
            gestational_age_days=None,
            birth_weight_g=None,
        )
        w_young = SimpleNamespace(
            id=uuid7(),
            kind="weight",
            value=Decimal("16.0"),
            measured_at=datetime(2024, 1, 1, 10, 0, tzinfo=UTC),
            record_status="valid",
            version=1,
        )
        w_older = SimpleNamespace(
            id=uuid7(),
            kind="weight",
            value=Decimal("20.0"),
            measured_at=datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
            record_status="valid",
            version=1,
        )
        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(SimpleNamespace(owner=True, clinical_permissions=ClinicalPermissions(), account=SimpleNamespace(time_zone="America/Caracas")))),
            ),
            patch("src.api.analytics.application.growth_cases.clinical_patient", AsyncMock(return_value=longitudinal_patient)),
            patch("src.api.clinical_records.repository.dao.dao_clinical_profiles.get_by", AsyncMock(return_value=longitudinal_profile)),
            patch("src.api.clinical_records.repository.dao.dao_measurements.series_for_kind", AsyncMock(return_value=[w_young, w_older])),
            patch("src.api.analytics.application.growth_cases.record_clinical_read", AsyncMock()),
        ):
            mixed = await read_growth(None, "tok", account_id, patient_id, "weight_for_age")
        self.assertIsInstance(mixed, Ok)
        self.assertIsNone(mixed.value.reference_code)
        self.assertEqual([p.reference_code for p in mixed.value.points], ["who2006", "who2007"])


if __name__ == "__main__":
    unittest.main()
