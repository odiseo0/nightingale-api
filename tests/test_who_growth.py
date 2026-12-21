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
    compute_pma_days,
    percentile_from_z_score,
    sample_growth_reference_bands,
    value_from_lms_z,
    z_score_from_lms,
)
from src.api.analytics.domain.references import (
    INTERGROWTH21_PRETERM_DATA_DIR,
    INTERGROWTH21_PRETERM_DATASET_SHA256,
    INTERGROWTH21_PRETERM_MAX_PMA_DAYS,
    INTERGROWTH21_PRETERM_MIN_PMA_DAYS,
    INTERGROWTH21_PRETERM_VERSION,
    LmsParams,
    LmsRow,
    WHO_DAYS_PER_MONTH,
    WHO_LMS_DATA_DIR,
    WHO_LMS_DATASET_SHA256,
    WHO_LMS_VERSION,
    lookup_intergrowth21_preterm_pma_lms,
    lookup_who2006_day_lms,
    lookup_who2006_lenhei_lms,
    lookup_who2007_month_lms,
    verify_intergrowth21_preterm_integrity,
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

        negative_corrected_who = compute_growth(
            GrowthInput(
                reference_code="who2006",
                indicator="weight_for_age",
                sex="male",
                age_days=14,
                value=Decimal("2.1"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(negative_corrected_who, GrowthLimit)
        self.assertEqual(negative_corrected_who.corrected_age_days, -42)
        self.assertIn("no se extrapola", negative_corrected_who.limit_explanation)

        negative_corrected_auto = compute_growth(
            GrowthInput(
                indicator="weight_for_age",
                sex="male",
                age_days=14,
                value=Decimal("2.1"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(negative_corrected_auto, GrowthResult)
        self.assertEqual(negative_corrected_auto.reference_code, "intergrowth21_preterm")
        self.assertEqual(negative_corrected_auto.corrected_age_days, -42)
        self.assertEqual(negative_corrected_auto.x_value, "238")
        self.assertEqual(negative_corrected_auto.postmenstrual_weeks, "34.0")
        self.assertEqual(
            negative_corrected_auto.reference_sha256,
            INTERGROWTH21_PRETERM_DATASET_SHA256,
        )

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


class Intergrowth21PretermIntegrityTests(unittest.TestCase):
    def test_manifest_sha256_and_row_counts_verified(self):
        manifest = verify_intergrowth21_preterm_integrity()
        self.assertEqual(manifest.version, INTERGROWTH21_PRETERM_VERSION)
        self.assertEqual(manifest.dataset_sha256, INTERGROWTH21_PRETERM_DATASET_SHA256)
        self.assertEqual(len(manifest.file_hashes), 3)
        self.assertEqual(manifest.total_rows, 1560)
        self.assertEqual(manifest.pma_min_days, INTERGROWTH21_PRETERM_MIN_PMA_DAYS)
        self.assertEqual(manifest.pma_max_days, INTERGROWTH21_PRETERM_MAX_PMA_DAYS)

    def test_tampered_preterm_table_fails_sha256_verification(self):
        with TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / "intergrowth21_preterm"
            shutil.copytree(INTERGROWTH21_PRETERM_DATA_DIR, copy_dir)
            target = copy_dir / "ig_png_wfa.txt"
            target.write_bytes(target.read_bytes() + b"\n")
            with self.assertRaises(RuntimeError):
                verify_intergrowth21_preterm_integrity(copy_dir)


def _villar_2015_oracle_z(indicator: str, sex: str, pma_days: int, value: float) -> float:
    x = pma_days / 7.0
    is_male = 1.0 if sex == "male" else 0.0
    if indicator == "weight_for_age":
        mu = 2.591277 - 0.01155 * (x**0.5) - 2201.705 * (x**-2) + 0.0911639 * is_male
        sd = 0.1470258 + 505.92394 / (x**2) - 140.0576 / (x**2) * math.log(x)
        return (math.log(value) - mu) / sd
    if indicator == "length_height_for_age":
        mu = 4.136244 - 547.0018 * (x**-2) + 0.0026066 * x + 0.0314961 * is_male
        sd = 0.050489 + 310.44761 * (x**-2) - 90.0742 * (x**-2) * math.log(x)
        return (math.log(value) - mu) / sd
    mu = 55.53617 - 852.0059 * (x**-1) + 0.7957903 * is_male
    sd = 3.0582292 + 3910.05 * (x**-2) - 180.5625 * (x**-1)
    return (value - mu) / sd


class Intergrowth21PretermAndBandsTests(unittest.TestCase):
    def test_preterm_equation_oracle_parity_across_bounds(self):
        self.assertEqual(compute_pma_days(0, 27, 0), 189)
        self.assertIsNone(compute_pma_days(10, 37, 0))
        cases = (
            ("weight_for_age", "male", 27, 0, Decimal("0.70")),
            ("weight_for_age", "female", 32, 0, Decimal("1.45")),
            ("weight_for_age", "male", 40, 0, Decimal("3.40")),
            ("weight_for_age", "female", 50, 0, Decimal("5.10")),
            ("weight_for_age", "male", 64, 0, Decimal("7.80")),
            ("length_height_for_age", "male", 27, 0, Decimal("32.7")),
            ("length_height_for_age", "female", 40, 0, Decimal("49.5")),
            ("length_height_for_age", "male", 64, 0, Decimal("66.8")),
            ("head_circumference_for_age", "male", 27, 0, Decimal("24.8")),
            ("head_circumference_for_age", "female", 50, 0, Decimal("38.5")),
            ("head_circumference_for_age", "male", 64, 0, Decimal("43.0")),
        )
        for indicator, sex, pma_w, age_d, val in cases:
            ga_w = min(pma_w, 32)
            extra_age = (pma_w - ga_w) * 7 + age_d
            pma_days = ga_w * 7 + extra_age
            expected = _villar_2015_oracle_z(indicator, sex, pma_days, float(val))
            with self.subTest(indicator=indicator, sex=sex, pma_days=pma_days):
                res = compute_growth(
                    GrowthInput(
                        reference_code="intergrowth21_preterm",
                        indicator=indicator,
                        sex=sex,
                        age_days=extra_age,
                        value=val,
                        gestational_age_weeks=ga_w,
                        gestational_age_days=0,
                    )
                )
                self.assertIsInstance(res, GrowthResult)
                self.assertEqual(res.reference_code, "intergrowth21_preterm")
                self.assertEqual(res.reference_version, INTERGROWTH21_PRETERM_VERSION)
                self.assertEqual(res.reference_sha256, INTERGROWTH21_PRETERM_DATASET_SHA256)
                self.assertEqual(res.x_value, str(pma_days))
                self.assertEqual(res.postmenstrual_weeks, f"{pma_w:.1f}")
                self.assertLessEqual(abs(float(res.z_score) - expected), 0.0001)

    def test_preterm_limits_no_extrapolation_and_indicator_restrictions(self):
        below = compute_growth(
            GrowthInput(
                indicator="weight_for_age",
                sex="male",
                age_days=6,
                value=Decimal("0.65"),
                gestational_age_weeks=26,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(below, GrowthLimit)
        self.assertEqual(below.x_value, "188")
        self.assertIn("no se extrapola", below.limit_explanation)

        above = compute_growth(
            GrowthInput(
                reference_code="intergrowth21_preterm",
                indicator="weight_for_age",
                sex="male",
                age_days=225,
                value=Decimal("7.8"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(above, GrowthLimit)
        self.assertEqual(above.x_value, "449")
        self.assertIn("no se extrapola", above.limit_explanation)

        for disallowed in ("bmi_for_age", "weight_for_length"):
            lim = compute_growth(
                GrowthInput(
                    reference_code="intergrowth21_preterm",
                    indicator=disallowed,
                    sex="female",
                    age_days=14,
                    value=Decimal("12.0"),
                    length_cm=Decimal("45.0"),
                    gestational_age_weeks=32,
                    gestational_age_days=0,
                )
            )
            self.assertIsInstance(lim, GrowthLimit)

        term_rejected = compute_growth(
            GrowthInput(
                reference_code="intergrowth21_preterm",
                indicator="weight_for_age",
                sex="male",
                age_days=10,
                value=Decimal("3.4"),
                gestational_age_weeks=38,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(term_rejected, GrowthLimit)

        auto_bmi_negative = compute_growth(
            GrowthInput(
                indicator="bmi_for_age",
                sex="male",
                age_days=14,
                value=Decimal("10.0"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(auto_bmi_negative, GrowthLimit)
        self.assertEqual(auto_bmi_negative.postmenstrual_weeks, "34.0")

    def test_sampled_reference_bands_40_to_60_points_and_lms_roundtrip(self):
        configs = (
            ("intergrowth21_preterm", "weight_for_age", "male", Decimal("200"), Decimal("300"), "length", "days"),
            ("who2006", "weight_for_age", "female", Decimal("0"), Decimal("365"), "length", "days"),
            ("who2006", "weight_for_length", "male", Decimal("55"), Decimal("85"), "length", "cm"),
            ("who2007", "bmi_for_age", "female", Decimal("2000"), Decimal("4500"), "height", "days"),
        )
        for ref_code, indicator, sex, wmin, wmax, mode, expected_unit in configs:
            with self.subTest(ref_code=ref_code, indicator=indicator):
                bands = sample_growth_reference_bands(
                    ref_code, indicator, sex, wmin, wmax, lenhei_mode=mode
                )
                self.assertGreaterEqual(len(bands), 40)
                self.assertLessEqual(len(bands), 60)
                self.assertEqual(len(bands), 50)
                xs = [Decimal(b.x_value) for b in bands]
                self.assertEqual(xs, sorted(set(xs)))
                for b in bands:
                    self.assertEqual(b.x_unit, expected_unit)
                    self.assertEqual(b.p50, b.sd_0)
                    ordered = [
                        Decimal(b.sd_neg_3),
                        Decimal(b.sd_neg_2),
                        Decimal(b.p3),
                        Decimal(b.p15),
                        Decimal(b.sd_neg_1),
                        Decimal(b.p50),
                        Decimal(b.sd_pos_1),
                        Decimal(b.p85),
                        Decimal(b.p97),
                        Decimal(b.sd_pos_2),
                        Decimal(b.sd_pos_3),
                    ]
                    self.assertEqual(ordered, sorted(ordered))

        sample_lms = lookup_intergrowth21_preterm_pma_lms("weight_for_age", "male", 224)
        self.assertIsNotNone(sample_lms)
        p50 = value_from_lms_z(sample_lms, 0.0)
        self.assertLessEqual(abs(float(z_score_from_lms(p50, sample_lms))), 0.0001)
        self.assertEqual(
            sample_growth_reference_bands("intergrowth21_preterm", "bmi_for_age", "male"),
            [],
        )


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

        async def fake_series(_db, _acc, _pat, kind, *, from_at=None, until_at=None):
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
        self.assertEqual(mixed.value.reference_bands, [])

    async def test_read_growth_with_intergrowth21_preterm_and_reference_bands(self):
        account_id = uuid7()
        patient_id = uuid7()
        birth = date(2026, 6, 1)
        measured_on = date(2026, 6, 15)  # 14d age; 32w GA -> 238 PMA days (34.0w)
        patient = SimpleNamespace(id=patient_id, birth_date=birth)
        profile = SimpleNamespace(
            sex_at_birth="male",
            gestational_age_weeks=32,
            gestational_age_days=0,
            birth_weight_g=1600,
        )
        w_row = self._row("weight", Decimal("1.95"), measured_on)

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            owner=True,
                            clinical_permissions=ClinicalPermissions(),
                            account=SimpleNamespace(time_zone="America/Caracas"),
                        )
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                AsyncMock(return_value=profile),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_series",
                AsyncMock(return_value=[w_row]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_growth(
                None,
                "tok",
                account_id,
                patient_id,
                "weight_for_age",
                include_reference_bands=True,
            )

        self.assertIsInstance(res, Ok)
        resp = res.value
        self.assertEqual(resp.reference_code, "intergrowth21_preterm")
        self.assertEqual(resp.reference_version, INTERGROWTH21_PRETERM_VERSION)
        self.assertEqual(resp.reference_sha256, INTERGROWTH21_PRETERM_DATASET_SHA256)
        self.assertEqual(resp.points[0].postmenstrual_weeks, "34.0")
        self.assertEqual(len(resp.reference_bands), 50)
        self.assertEqual(resp.reference_bands[0].x_unit, "days")

    async def test_t09_audit_regressions(self):
        from src.api.analytics.domain.growth import evaluate_growth_signals

        # H1: Crossing intergrowth21_preterm -> who2006 at 40w PMA with identical 33.0 cm HC
        # must NOT produce a false-positive percentile_lane_crossing_* signal.
        p_ig = compute_growth(
            GrowthInput(
                indicator="head_circumference_for_age",
                sex="male",
                age_days=55,
                value=Decimal("33.0"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        p_who = compute_growth(
            GrowthInput(
                indicator="head_circumference_for_age",
                sex="male",
                age_days=56,
                value=Decimal("33.0"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(p_ig, GrowthResult)
        self.assertIsInstance(p_who, GrowthResult)
        self.assertEqual(p_ig.reference_code, "intergrowth21_preterm")
        self.assertEqual(p_who.reference_code, "who2006")
        from src.api.analytics.domain.growth import GrowthPoint

        _vel, signals = evaluate_growth_signals(
            "head_circumference_for_age",
            [
                GrowthPoint(
                    measured_at="2026-07-26",
                    value="33.0",
                    age_days=55,
                    corrected_age_days=-1,
                    postmenstrual_weeks=p_ig.postmenstrual_weeks,
                    x_value=p_ig.x_value,
                    x_unit="days",
                    z_score=str(p_ig.z_score),
                    percentile=str(p_ig.percentile),
                    reference_code="intergrowth21_preterm",
                    source_measurement_id="m1",
                    source_version=1,
                ),
                GrowthPoint(
                    measured_at="2026-07-27",
                    value="33.0",
                    age_days=56,
                    corrected_age_days=0,
                    postmenstrual_weeks=p_who.postmenstrual_weeks,
                    x_value=p_who.x_value,
                    x_unit="days",
                    z_score=str(p_who.z_score),
                    percentile=str(p_who.percentile),
                    reference_code="who2006",
                    source_measurement_id="m2",
                    source_version=1,
                ),
            ],
        )
        self.assertEqual(signals, [])

        # H2: Former preterm >64w PMA on WHO 2006/2007 must not expose postmenstrual_weeks
        former_3y = compute_growth(
            GrowthInput(
                indicator="weight_for_age",
                sex="male",
                age_days=1000,
                value=Decimal("13.5"),
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(former_3y, GrowthResult)
        self.assertIsNone(former_3y.postmenstrual_weeks)

        # M3: INTERGROWTH-21st Preterm must not apply WHO +0.7 cm posture offset
        ig_height = compute_growth(
            GrowthInput(
                reference_code="intergrowth21_preterm",
                indicator="length_height_for_age",
                sex="male",
                age_days=56,
                value=Decimal("50.9"),
                measurement_kind="height",
                gestational_age_weeks=32,
                gestational_age_days=0,
            )
        )
        self.assertIsInstance(ig_height, GrowthResult)
        self.assertIsNone(ig_height.length_height_adjustment_cm)

        # C2: Unsorted series_for_kind rows are sorted chronologically in read_growth
        account_id = uuid7()
        patient_id = uuid7()
        w_later = self._row("weight", Decimal("8.0"), date(2026, 4, 1))
        w_earlier = self._row("weight", Decimal("6.5"), date(2026, 2, 1))

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            owner=True,
                            clinical_permissions=ClinicalPermissions(),
                            account=SimpleNamespace(time_zone="America/Caracas"),
                        )
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id, birth_date=date(2025, 10, 1))),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                AsyncMock(
                    return_value=SimpleNamespace(
                        sex_at_birth="male",
                        gestational_age_weeks=None,
                        gestational_age_days=None,
                        birth_weight_g=None,
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_series",
                AsyncMock(return_value=[w_later, w_earlier]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            sorted_res = await read_growth(
                None, "tok", account_id, patient_id, "weight_for_age"
            )
        self.assertIsInstance(sorted_res, Ok)
        self.assertEqual(
            [p.measured_at for p in sorted_res.value.points],
            ["2026-02-01", "2026-04-01"],
        )
        self.assertEqual(sorted_res.value.velocity_g_per_day, "25.4")

        # H5: Term patient requesting intergrowth21_preterm + bands gets empty bands & None ref
        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            owner=True,
                            clinical_permissions=ClinicalPermissions(),
                            account=SimpleNamespace(time_zone="America/Caracas"),
                        )
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id, birth_date=date(2026, 6, 1))),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                AsyncMock(
                    return_value=SimpleNamespace(
                        sex_at_birth="male",
                        gestational_age_weeks=39,
                        gestational_age_days=0,
                        birth_weight_g=3300,
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_series",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            term_ig = await read_growth(
                None,
                "tok",
                account_id,
                patient_id,
                "weight_for_age",
                include_reference_bands=True,
                reference_code="intergrowth21_preterm",
            )
        self.assertIsInstance(term_ig, Ok)
        self.assertEqual(term_ig.value.reference_bands, [])
        self.assertIsNone(term_ig.value.reference_code)

        # M2: 4yo with empty points requesting weight_for_length + bands gets height (65-120 cm)
        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            owner=True,
                            clinical_permissions=ClinicalPermissions(),
                            account=SimpleNamespace(time_zone="America/Caracas"),
                        )
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id, birth_date=date(2022, 6, 1))),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_today",
                AsyncMock(return_value=date(2026, 6, 1)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                AsyncMock(
                    return_value=SimpleNamespace(
                        sex_at_birth="female",
                        gestational_age_weeks=None,
                        gestational_age_days=None,
                        birth_weight_g=None,
                    )
                ),
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_series",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            empty_4yo = await read_growth(
                None,
                "tok",
                account_id,
                patient_id,
                "weight_for_length",
                include_reference_bands=True,
            )
        self.assertIsInstance(empty_4yo, Ok)
        self.assertEqual(len(empty_4yo.value.reference_bands), 50)
        self.assertEqual(empty_4yo.value.reference_bands[0].x_value, "65.0")
        self.assertEqual(empty_4yo.value.reference_bands[-1].x_value, "120.0")


if __name__ == "__main__":
    unittest.main()
