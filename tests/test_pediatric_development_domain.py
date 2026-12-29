import unittest
from decimal import Decimal
from uuid import uuid7

from pydantic import ValidationError

from src.api.clinical_records.domain.pediatric_development import (
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
    UpdatePediatricDevelopmentAssessmentPayload,
    UpdatePediatricScreeningPayload,
)


class PediatricDevelopmentDomainTests(unittest.TestCase):
    def test_valid_development_assessment_and_null_patch_rejection(self):
        payload = RecordPediatricDevelopmentAssessmentPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "assessedAt": "2026-12-13T10:00:00Z",
                "ageMonthsAtAssessment": 18,
                "grossMotorStatus": "expected",
                "fineMotorStatus": "expected",
                "languageHearingStatus": "concern",
                "socialAdaptiveStatus": "monitor",
                "regressionDetected": True,
                "regressionNotes": "Pérdida de 5 palabras previamente adquiridas",
            }
        )
        self.assertTrue(payload.regression_detected)

        with self.assertRaises(ValidationError):
            UpdatePediatricDevelopmentAssessmentPayload.model_validate({})

        with self.assertRaises(ValidationError):
            UpdatePediatricDevelopmentAssessmentPayload.model_validate(
                {
                    "grossMotorStatus": None,
                }
            )

    def test_screening_score_bounds_and_instruments(self):
        ok = RecordPediatricScreeningPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "instrumentCode": "mchat_rf",
                "screenedAt": "2026-12-13T10:00:00Z",
                "rawScore": Decimal(5),
                "riskBand": "medium",
            }
        )
        self.assertEqual(ok.raw_score, Decimal(5))

        with self.assertRaises(ValidationError):
            RecordPediatricScreeningPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "instrumentCode": "mchat_rf",
                    "screenedAt": "2026-12-13T10:00:00Z",
                    "rawScore": Decimal(25),
                    "riskBand": "high",
                }
            )

        with self.assertRaises(ValidationError):
            UpdatePediatricScreeningPayload.model_validate(
                {
                    "riskBand": None,
                }
            )

        # ASQ-3 max bound (300) and M-CHAT-R/F risk-band coherence
        ok_asq3 = RecordPediatricScreeningPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "instrumentCode": "asq3",
                "screenedAt": "2026-12-13T10:00:00Z",
                "rawScore": Decimal(300),
                "riskBand": "pass",
            }
        )
        self.assertEqual(ok_asq3.raw_score, Decimal(300))
        with self.assertRaises(ValidationError):
            RecordPediatricScreeningPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "instrumentCode": "asq3",
                    "screenedAt": "2026-12-13T10:00:00Z",
                    "rawScore": Decimal(301),
                    "riskBand": "pass",
                }
            )
        with self.assertRaises(ValidationError):
            RecordPediatricScreeningPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "instrumentCode": "mchat_rf",
                    "screenedAt": "2026-12-13T10:00:00Z",
                    "rawScore": Decimal(5),
                    "riskBand": "low",
                }
            )
        for inst, score in (
            ("phq9a", Decimal(25)),
            ("epds", Decimal(28)),
            ("phq9a", None),
        ):
            with self.assertRaises(ValidationError):
                RecordPediatricScreeningPayload.model_validate(
                    {
                        "patientId": str(uuid7()),
                        "instrumentCode": inst,
                        "screenedAt": "2026-12-13T10:00:00Z",
                        "rawScore": score,
                        "riskBand": "not_applicable",
                    }
                )

    def test_rop_screening_headsss_and_milestone_lists(self):
        for inst in ("rop_screening", "headsss"):
            rec = RecordPediatricScreeningPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "instrumentCode": inst,
                    "screenedAt": "2026-12-21T10:00:00Z",
                    "riskBand": "pass",
                }
            )
            self.assertEqual(rec.instrument_code, inst)
            upd = UpdatePediatricScreeningPayload.model_validate(
                {"instrumentCode": inst}
            )
            self.assertEqual(upd.instrument_code, inst)

        dev = RecordPediatricDevelopmentAssessmentPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "assessedAt": "2026-12-21T10:00:00Z",
                "ageMonthsAtAssessment": 36,
                "grossMotorStatus": "expected",
                "fineMotorStatus": "expected",
                "languageHearingStatus": "expected",
                "socialAdaptiveStatus": "expected",
                "milestonesAchievedCodes": ["  walk_alone ", "two_word_phrases"],
                "milestonesPendingCodes": ["hop_one_foot"],
                "executiveFunctionNotes": "Atención sostenida acorde a la edad",
            }
        )
        self.assertEqual(
            dev.milestones_achieved_codes, ["walk_alone", "two_word_phrases"]
        )
        self.assertEqual(dev.milestones_pending_codes, ["hop_one_foot"])

        base = {
            "patientId": str(uuid7()),
            "assessedAt": "2026-12-21T10:00:00Z",
            "ageMonthsAtAssessment": 36,
            "grossMotorStatus": "expected",
            "fineMotorStatus": "expected",
            "languageHearingStatus": "expected",
            "socialAdaptiveStatus": "expected",
        }
        for bad in (
            {"milestonesAchievedCodes": ["dup", "dup"]},
            {"milestonesPendingCodes": ["   "]},
            {"milestonesAchievedCodes": ["m1"], "milestonesPendingCodes": ["m1"]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                RecordPediatricDevelopmentAssessmentPayload.model_validate(
                    {**base, **bad}
                )
        for bad_patch in (
            {"milestonesAchievedCodes": None},
            {"milestonesPendingCodes": None},
            {"milestonesAchievedCodes": ["m1"], "milestonesPendingCodes": ["m1"]},
        ):
            with self.subTest(bad_patch=bad_patch), self.assertRaises(ValidationError):
                UpdatePediatricDevelopmentAssessmentPayload.model_validate(bad_patch)
