from decimal import Decimal
import unittest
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
        payload = RecordPediatricDevelopmentAssessmentPayload.model_validate({
            "patientId": str(uuid7()),
            "assessedAt": "2026-12-13T10:00:00Z",
            "ageMonthsAtAssessment": 18,
            "grossMotorStatus": "expected",
            "fineMotorStatus": "expected",
            "languageHearingStatus": "concern",
            "socialAdaptiveStatus": "monitor",
            "regressionDetected": True,
            "regressionNotes": "Pérdida de 5 palabras previamente adquiridas",
        })
        self.assertTrue(payload.regression_detected)

        with self.assertRaises(ValidationError):
            UpdatePediatricDevelopmentAssessmentPayload.model_validate({})

        with self.assertRaises(ValidationError):
            UpdatePediatricDevelopmentAssessmentPayload.model_validate({
                "grossMotorStatus": None,
            })

    def test_screening_score_bounds_and_instruments(self):
        ok = RecordPediatricScreeningPayload.model_validate({
            "patientId": str(uuid7()),
            "instrumentCode": "mchat_rf",
            "screenedAt": "2026-12-13T10:00:00Z",
            "rawScore": Decimal("5"),
            "riskBand": "medium",
        })
        self.assertEqual(ok.raw_score, Decimal("5"))

        with self.assertRaises(ValidationError):
            RecordPediatricScreeningPayload.model_validate({
                "patientId": str(uuid7()),
                "instrumentCode": "mchat_rf",
                "screenedAt": "2026-12-13T10:00:00Z",
                "rawScore": Decimal("25"),
                "riskBand": "high",
            })

        with self.assertRaises(ValidationError):
            UpdatePediatricScreeningPayload.model_validate({
                "riskBand": None,
            })
