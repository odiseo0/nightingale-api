from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.pediatric_cases import (
    apply_pediatric_development_operation,
    apply_pediatric_screening_operation,
)
from src.api.clinical_records.domain.pediatric_development import (
    InvalidatePediatricDevelopmentAssessmentPayload,
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
    UpdatePediatricDevelopmentAssessmentPayload,
)
from src.api.sync.application.capabilities_cases import get_capabilities
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _context(encounters_level: str = "read_write"):
    return SimpleNamespace(
        account=SimpleNamespace(id=uuid7()),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(encounters=encounters_level),
    )


class PediatricDevelopmentApiTests(unittest.IsolatedAsyncioTestCase):
    def test_capabilities_include_phase2_pediatric_actions(self):
        catalog = set(get_capabilities().value.operation_catalog)
        expected = {
            "RecordPediatricDevelopmentAssessment",
            "UpdatePediatricDevelopmentAssessment",
            "InvalidatePediatricDevelopmentAssessment",
            "RecordPediatricScreening",
            "UpdatePediatricScreening",
            "InvalidatePediatricScreening",
        }
        self.assertTrue(expected.issubset(catalog))

    async def test_requires_encounters_read_write_permission(self):
        ctx = _context(encounters_level="read")
        res = await apply_pediatric_development_operation(
            SimpleNamespace(),
            ctx,
            "RecordPediatricDevelopmentAssessment",
            uuid7(),
            0,
            RecordPediatricDevelopmentAssessmentPayload(
                patient_id=uuid7(),
                assessed_at=datetime(2026, 12, 13, 10, 0, tzinfo=UTC),
                age_months_at_assessment=18,
                gross_motor_status="expected",
                fine_motor_status="expected",
                language_hearing_status="expected",
                social_adaptive_status="expected",
            ),
            uuid7(),
        )
        self.assertIsInstance(res, Err)
        self.assertIsInstance(res.error, AccessDenied)

    async def test_record_update_invalidate_and_terminal_conflict(self):
        ctx = _context("read_write")
        patient_id = uuid7()
        entity_id = uuid7()
        now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development_histories.add",
                AsyncMock(),
            ),
        ):
            created = await apply_pediatric_development_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricDevelopmentAssessment",
                entity_id,
                0,
                RecordPediatricDevelopmentAssessmentPayload(
                    patient_id=patient_id,
                    assessed_at=now,
                    age_months_at_assessment=18,
                    gross_motor_status="expected",
                    fine_motor_status="expected",
                    language_hearing_status="concern",
                    social_adaptive_status="monitor",
                    regression_detected=True,
                ),
                uuid7(),
            )
        self.assertIsInstance(created, Ok)
        self.assertIsNotNone(created.value.state.red_flag_signal)

        invalidated_row = SimpleNamespace(
            id=entity_id,
            account_id=ctx.account.id,
            patient_id=patient_id,
            encounter_id=None,
            assessed_at=now,
            age_months_at_assessment=18,
            gross_motor_status="expected",
            fine_motor_status="expected",
            language_hearing_status="concern",
            social_adaptive_status="monitor",
            regression_detected=True,
            regression_notes=None,
            summary_notes=None,
            record_status="entered-in-error",
            correction_reason="error",
            version=2,
            date_added=now,
            date_updated=now,
        )
        with patch(
            "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development.get_by",
            AsyncMock(return_value=invalidated_row),
        ):
            conflict = await apply_pediatric_development_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricDevelopmentAssessment",
                entity_id,
                2,
                UpdatePediatricDevelopmentAssessmentPayload(
                    gross_motor_status="monitor"
                ),
                uuid7(),
            )
        self.assertIsInstance(conflict, Err)
        self.assertIsInstance(conflict.error, AccountRuleError)
        self.assertEqual(conflict.error.code, "INVALID_STATE_TRANSITION")

    async def test_record_screening_persists_with_encounters_permission(self):
        ctx = _context("read_write")
        patient_id = uuid7()
        entity_id = uuid7()
        now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_screenings.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_screenings.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_screening_histories.add",
                AsyncMock(),
            ),
        ):
            res = await apply_pediatric_screening_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricScreening",
                entity_id,
                0,
                RecordPediatricScreeningPayload(
                    patient_id=patient_id,
                    instrument_code="mchat_rf",
                    screened_at=now,
                    raw_score=Decimal("4"),
                    risk_band="medium",
                ),
                uuid7(),
            )
        self.assertIsInstance(res, Ok)
        self.assertEqual(res.value.state.instrument_code, "mchat_rf")
