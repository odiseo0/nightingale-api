from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.pediatric_cases import (
    apply_pediatric_development_operation,
    apply_pediatric_screening_operation,
    read_pediatric_development,
    read_pediatric_screenings,
)
from src.api.clinical_records.domain.pediatric_development import (
    InvalidatePediatricDevelopmentAssessmentPayload,
    PediatricQuery,
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
    UpdatePediatricDevelopmentAssessmentPayload,
    UpdatePediatricScreeningPayload,
)
from src.api.sync.application.capabilities_cases import get_capabilities
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _context(encounters_level: str = "read_write", modules: list[str] | None = None):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            enabled_specialty_modules=["pediatrics"] if modules is None else modules,
        ),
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
        stored: dict[str, object] = {}

        async def _add_dev(_db, row):
            stored["row"] = row

        async def _get_dev(_db, where, **_kwargs):
            row = stored.get("row")
            if row is not None and row.id == where["id"]:
                return row
            return Empty

        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development.get_by",
                side_effect=_get_dev,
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
                side_effect=_add_dev,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development.flush",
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

            invalidated = await apply_pediatric_development_operation(
                SimpleNamespace(),
                ctx,
                "InvalidatePediatricDevelopmentAssessment",
                entity_id,
                1,
                InvalidatePediatricDevelopmentAssessmentPayload(
                    correction_reason="Error de digitación"
                ),
                uuid7(),
            )
            self.assertIsInstance(invalidated, Ok)
            self.assertEqual(invalidated.value.state.record_status, "entered-in-error")
            self.assertIsNone(invalidated.value.state.red_flag_signal)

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

        # Disabled pediatrics module rejected
        mod_denied = await apply_pediatric_screening_operation(
            SimpleNamespace(),
            _context("read_write", modules=[]),
            "RecordPediatricScreening",
            uuid7(),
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
        self.assertIsInstance(mod_denied, Err)
        self.assertIsInstance(mod_denied.error, AccessDenied)

    async def test_reads_missing_patient_return_not_found_without_auditing(self):
        @asynccontextmanager
        async def _noop_tx(_db):
            yield

        ctx = _context("read")
        audit_mock = AsyncMock()
        for fn in (read_pediatric_development, read_pediatric_screenings):
            audit_mock.reset_mock()
            with (
                patch("src.api.clinical_records.application.pediatric_cases.transaction", _noop_tx),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.clinical_read_scope",
                    AsyncMock(return_value=Ok(ctx)),
                ),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.clinical_patient",
                    AsyncMock(return_value=Empty),
                ),
                patch(
                    "src.api.clinical_records.application.pediatric_cases.record_clinical_read",
                    audit_mock,
                ),
            ):
                res = await fn(SimpleNamespace(), "tok", ctx.account.id, uuid7(), PediatricQuery())
            self.assertIsInstance(res, Err)
            self.assertIsInstance(res.error, AccountObjectNotFound)
            audit_mock.assert_not_awaited()

    def test_screening_band_and_hardening_migration_invariants(self):
        with self.assertRaises(ValidationError):
            RecordPediatricScreeningPayload(
                patient_id=uuid7(),
                instrument_code="mchat_rf",
                screened_at=datetime(2026, 12, 13, 10, 0, tzinfo=UTC),
                raw_score=None,
                risk_band="pass",
            )
        with self.assertRaises(ValidationError):
            RecordPediatricScreeningPayload(
                patient_id=uuid7(),
                instrument_code="phq9a",
                screened_at=datetime(2026, 12, 13, 10, 0, tzinfo=UTC),
                raw_score=Decimal("16"),
                risk_band="low",
            )
        with self.assertRaises(ValidationError):
            UpdatePediatricScreeningPayload(
                instrument_code="mchat_rf",
                risk_band="refer",
            )

        hardening = (
            Path(__file__).resolve().parents[1]
            / "migrations/versions/20261216_01_specialty_audit_hardening.py"
        ).read_text(encoding="utf-8")
        for token in (
            "ck_clinical_document_sequences_type",
            "ck_clinical_documents_diagnostic_reason_issued",
            "check_patient_immunization",
            "fk_pda_patient",
            "fk_ps_patient",
            "guard_clinical_history",
            "guard_clinical_identity",
        ):
            self.assertIn(token, hardening)
