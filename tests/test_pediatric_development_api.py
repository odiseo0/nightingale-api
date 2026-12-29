import re
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.application.pediatric_cases import (
    apply_pediatric_development_operation,
    apply_pediatric_physical_exam_operation,
    apply_pediatric_screening_operation,
    read_pediatric_development,
    read_pediatric_screenings,
)
from src.api.clinical_records.domain.pediatric_development import (
    InvalidatePediatricDevelopmentAssessmentPayload,
    PediatricDevelopmentAssessmentResponse,
    PediatricQuery,
    PediatricScreeningResponse,
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
    UpdatePediatricDevelopmentAssessmentPayload,
    UpdatePediatricScreeningPayload,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    PHYSICAL_EXAM_SYSTEMS,
    PHYSICAL_EXAM_TARGETED_FIELDS,
    InvalidatePediatricPhysicalExamPayload,
    PediatricPhysicalExamResponse,
    RecordPediatricPhysicalExamPayload,
    UpdatePediatricPhysicalExamPayload,
)
from src.api.clinical_records.repository.models import (
    PediatricDevelopmentAssessment,
    PediatricPhysicalExam,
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
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, AccessDenied)

    async def test_record_update_invalidate_and_terminal_conflict(self):
        ctx = _context("read_write")
        patient_id = uuid7()
        entity_id = uuid7()
        now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
        stored: dict[str, PediatricDevelopmentAssessment] = {}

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
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_development_assessment",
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
            assert isinstance(created, Ok)
            assert isinstance(
                created.value.state, PediatricDevelopmentAssessmentResponse
            )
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
            assert isinstance(invalidated, Ok)
            assert isinstance(
                invalidated.value.state, PediatricDevelopmentAssessmentResponse
            )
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
            assert isinstance(conflict, Err)
            self.assertIsInstance(conflict.error, AccountRuleError)
            assert isinstance(conflict.error, AccountRuleError)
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
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_screening",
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
                    raw_score=Decimal(4),
                    risk_band="medium",
                ),
                uuid7(),
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        assert isinstance(res.value.state, PediatricScreeningResponse)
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
                raw_score=Decimal(4),
                risk_band="medium",
            ),
            uuid7(),
        )
        self.assertIsInstance(mod_denied, Err)
        assert isinstance(mod_denied, Err)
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
                patch(
                    "src.api.clinical_records.application.pediatric_cases.transaction",
                    _noop_tx,
                ),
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
                res = await fn(
                    SimpleNamespace(), "tok", ctx.account.id, uuid7(), PediatricQuery()
                )
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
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
                raw_score=Decimal(16),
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

    async def test_development_milestones_disjoint_check_on_update_and_new_screenings(
        self,
    ):
        ctx = _context("read_write")
        patient_id = uuid7()
        entity_id = uuid7()
        now = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
        stored: dict[str, PediatricDevelopmentAssessment] = {}

        async def _add_dev(_db, row):
            stored["row"] = row

        async def _get_dev(_db, where, **_kwargs):
            row = stored.get("row")
            return row if row is not None and row.id == where["id"] else Empty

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
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_development_assessment",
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
                    age_months_at_assessment=24,
                    gross_motor_status="expected",
                    fine_motor_status="expected",
                    language_hearing_status="expected",
                    social_adaptive_status="expected",
                    milestones_achieved_codes=["walk_alone"],
                    milestones_pending_codes=["jump_both_feet"],
                    executive_function_notes="Buen control inhibitorio inicial",
                ),
                uuid7(),
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            assert isinstance(
                created.value.state, PediatricDevelopmentAssessmentResponse
            )
            self.assertEqual(
                created.value.state.milestones_achieved_codes, ["walk_alone"]
            )
            self.assertEqual(
                created.value.state.executive_function_notes,
                "Buen control inhibitorio inicial",
            )

            overlap = await apply_pediatric_development_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricDevelopmentAssessment",
                entity_id,
                1,
                UpdatePediatricDevelopmentAssessmentPayload(
                    milestones_pending_codes=["walk_alone"]
                ),
                uuid7(),
            )
            self.assertIsInstance(overlap, Err)
            assert isinstance(overlap, Err)
            assert isinstance(overlap.error, AccountRuleError)
            self.assertEqual(overlap.error.code, "VALIDATION_ERROR")

        # D55: pediatrics alone cannot write rop_screening without neonatology
        rop_denied = await apply_pediatric_screening_operation(
            SimpleNamespace(),
            ctx,
            "RecordPediatricScreening",
            uuid7(),
            0,
            RecordPediatricScreeningPayload(
                patient_id=patient_id,
                instrument_code="rop_screening",
                screened_at=now,
                risk_band="pass",
            ),
            uuid7(),
        )
        self.assertIsInstance(rop_denied, Err)
        assert isinstance(rop_denied, Err)
        self.assertIsInstance(rop_denied.error, AccessDenied)

        ctx_neo = _context("read_write", modules=["pediatrics", "neonatology"])
        for inst in ("rop_screening", "headsss"):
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
                patch(
                    "src.api.clinical_records.application.pediatric_cases.project_pediatric_screening",
                    AsyncMock(),
                ),
            ):
                res = await apply_pediatric_screening_operation(
                    SimpleNamespace(),
                    ctx_neo if inst == "rop_screening" else ctx,
                    "RecordPediatricScreening",
                    uuid7(),
                    0,
                    RecordPediatricScreeningPayload(
                        patient_id=patient_id,
                        instrument_code=inst,
                        screened_at=now,
                        risk_band="pass",
                    ),
                    uuid7(),
                )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            assert isinstance(res.value.state, PediatricScreeningResponse)
            self.assertEqual(res.value.state.instrument_code, inst)

    async def test_pediatric_physical_exam_defaults_not_examined_and_enforces_encounter_uniqueness(
        self,
    ):
        capabilities = get_capabilities().value
        for action in (
            "RecordPediatricPhysicalExam",
            "UpdatePediatricPhysicalExam",
            "InvalidatePediatricPhysicalExam",
        ):
            self.assertIn(action, capabilities.operation_catalog)
            self.assertNotIn(action, capabilities.online_only_actions)

        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        encounter_id = uuid7()
        minimal = RecordPediatricPhysicalExamPayload.model_validate(
            {"patientId": str(patient_id), "examinedAt": now.isoformat()}
        )
        for sys_name in PHYSICAL_EXAM_SYSTEMS:
            self.assertEqual(getattr(minimal, f"{sys_name}_status"), "not_examined")
            self.assertIsNone(getattr(minimal, f"{sys_name}_note"))
        for field in PHYSICAL_EXAM_TARGETED_FIELDS:
            self.assertEqual(getattr(minimal, field), "not_examined")

        with self.assertRaises(ValidationError):
            RecordPediatricPhysicalExamPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "examinedAt": now.isoformat(),
                    "skinNote": "Exantema macular",
                }
            )
        with self.assertRaises(ValidationError):
            UpdatePediatricPhysicalExamPayload.model_validate(
                {"skinStatus": "not_examined", "skinNote": "Exantema"}
            )

        ctx = _context("read_write")
        stored: dict[str, PediatricPhysicalExam] = {}

        async def _add_exam(_db, row):
            stored["row"] = row

        async def _get_exam(_db, where, **_kwargs):
            row = stored.get("row")
            return row if row is not None and row.id == where["id"] else Empty

        exam_id = uuid7()
        history_mock = AsyncMock()
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.get_by",
                side_effect=_get_exam,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.valid_encounter_for_record",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.active_for_encounter",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.add",
                side_effect=_add_exam,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exam_histories.add",
                history_mock,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_physical_exam",
                AsyncMock(),
            ),
        ):
            created = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricPhysicalExam",
                exam_id,
                0,
                RecordPediatricPhysicalExamPayload(
                    patient_id=patient_id,
                    encounter_id=encounter_id,
                    examined_at=now,
                    age_stage="newborn_0_2m",
                    skin_status="abnormal",
                    skin_note="Ictericia leve zona I",
                    anterior_fontanelle_status="normotensive",
                    reflex_moro_status="present_symmetric",
                ),
                uuid7(),
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            assert isinstance(created.value.state, PediatricPhysicalExamResponse)
            dumped = created.value.state.model_dump(mode="json", by_alias=True)
            self.assertEqual(dumped["skinStatus"], "abnormal")
            self.assertEqual(dumped["skinNote"], "Ictericia leve zona I")
            self.assertEqual(dumped["abdomenStatus"], "not_examined")
            self.assertEqual(dumped["reflexRootingStatus"], "not_examined")
            self.assertEqual(
                created.value.changes[0].entity_type, "pediatric_physical_exam"
            )
            self.assertEqual(created.value.changes[0].audience, "clinical_encounters")

            # Reverting status to not_examined while note stays set must fail
            bad_update = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricPhysicalExam",
                exam_id,
                1,
                UpdatePediatricPhysicalExamPayload(skin_status="not_examined"),
                uuid7(),
            )
            self.assertIsInstance(bad_update, Err)
            assert isinstance(bad_update, Err)
            assert isinstance(bad_update.error, AccountRuleError)
            self.assertEqual(bad_update.error.code, "VALIDATION_ERROR")

            # Setting a note while persisted status is not_examined must fail
            bad_note = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricPhysicalExam",
                exam_id,
                1,
                UpdatePediatricPhysicalExamPayload(abdomen_note="Blando depresible"),
                uuid7(),
            )
            self.assertIsInstance(bad_note, Err)
            assert isinstance(bad_note, Err)
            assert isinstance(bad_note.error, AccountRuleError)
            self.assertEqual(bad_note.error.code, "VALIDATION_ERROR")

            # Simultaneously setting not_examined and clearing the note is allowed
            clear_both = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "UpdatePediatricPhysicalExam",
                exam_id,
                1,
                UpdatePediatricPhysicalExamPayload(
                    skin_status="not_examined", skin_note=None
                ),
                uuid7(),
            )
            self.assertIsInstance(clear_both, Ok)
            assert isinstance(clear_both, Ok)
            assert isinstance(clear_both.value.state, PediatricPhysicalExamResponse)
            self.assertEqual(clear_both.value.version, 2)
            self.assertEqual(clear_both.value.state.skin_status, "not_examined")
            self.assertIsNone(clear_both.value.state.skin_note)

            invalidated = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "InvalidatePediatricPhysicalExam",
                exam_id,
                2,
                InvalidatePediatricPhysicalExamPayload(
                    correction_reason="Error de registro"
                ),
                uuid7(),
            )
            self.assertIsInstance(invalidated, Ok)
            assert isinstance(invalidated, Ok)
            assert isinstance(invalidated.value.state, PediatricPhysicalExamResponse)
            self.assertEqual(invalidated.value.state.record_status, "entered-in-error")
            assert history_mock.await_args is not None
            self.assertEqual(history_mock.await_args.args[1].action, "invalidated")

        # Duplicate active exam on the same encounter is rejected
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.valid_encounter_for_record",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.active_for_encounter",
                AsyncMock(return_value=SimpleNamespace(version=1)),
            ),
        ):
            dup = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricPhysicalExam",
                uuid7(),
                0,
                RecordPediatricPhysicalExamPayload(
                    patient_id=patient_id, encounter_id=encounter_id, examined_at=now
                ),
                uuid7(),
            )
        self.assertIsInstance(dup, Err)
        assert isinstance(dup, Err)
        assert isinstance(dup.error, AccountRuleError)
        self.assertEqual(dup.error.code, "INVALID_STATE_TRANSITION")

        # Duplicate entity_key reports the persisted version instead of hardcoded 1
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_physical_exams.get_by",
                AsyncMock(return_value=SimpleNamespace(version=3)),
            ),
        ):
            dup_key = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricPhysicalExam",
                uuid7(),
                0,
                minimal,
                uuid7(),
            )
        self.assertIsInstance(dup_key, Err)
        assert isinstance(dup_key, Err)
        assert isinstance(dup_key.error, AccountRuleError)
        self.assertEqual(dup_key.error.code, "VERSION_CONFLICT")
        self.assertEqual(dup_key.error.version, 3)

        # Router exposes every pediatric route and operation_id exactly once (no DB env needed)
        import ast

        api_path = (
            Path(__file__).resolve().parents[1]
            / "src/api/clinical_records/infrastructure/pediatric_api.py"
        )
        tree = ast.parse(api_path.read_text(encoding="utf-8"), filename=str(api_path))
        routes: list[tuple[str, str]] = []
        op_ids: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and isinstance(dec.func.value, ast.Name)
                        and dec.func.value.id == "router"
                    ):
                        path_arg = ast.literal_eval(dec.args[0])
                        op_kw = next(
                            ast.literal_eval(kw.value)
                            for kw in dec.keywords
                            if kw.arg == "operation_id"
                        )
                        routes.append((dec.func.attr.upper(), path_arg))
                        op_ids.append(op_kw)
        self.assertEqual(len(routes), 8)
        self.assertEqual(len(routes), len(set(routes)))
        self.assertEqual(len(op_ids), len(set(op_ids)))
        self.assertIn("listPatientPediatricPhysicalExams", op_ids)
        self.assertIn("listPatientPediatricPhysicalExamHistory", op_ids)

        # Duplicate entity_key on development and screening reports persisted version (not 1)
        from src.api.clinical_records.application.pediatric_cases import (
            apply_pediatric_development_operation,
        )
        from src.api.clinical_records.domain.pediatric_development import (
            RecordPediatricDevelopmentAssessmentPayload,
        )

        with patch(
            "src.api.clinical_records.application.pediatric_cases.dao_pediatric_development.get_by",
            AsyncMock(return_value=SimpleNamespace(version=4)),
        ):
            dup_dev = await apply_pediatric_development_operation(
                SimpleNamespace(),
                ctx,
                "RecordPediatricDevelopmentAssessment",
                uuid7(),
                0,
                RecordPediatricDevelopmentAssessmentPayload(
                    patient_id=patient_id,
                    assessed_at=now,
                    age_months_at_assessment=12,
                    gross_motor_status="expected",
                    fine_motor_status="expected",
                    language_hearing_status="expected",
                    social_adaptive_status="expected",
                ),
                uuid7(),
            )
        self.assertIsInstance(dup_dev, Err)
        assert isinstance(dup_dev, Err)
        assert isinstance(dup_dev.error, AccountRuleError)
        self.assertEqual(dup_dev.error.code, "VERSION_CONFLICT")
        self.assertEqual(dup_dev.error.version, 4)

        with patch(
            "src.api.clinical_records.application.pediatric_cases.dao_pediatric_screenings.get_by",
            AsyncMock(return_value=SimpleNamespace(version=4)),
        ):
            dup_scr = await apply_pediatric_screening_operation(
                SimpleNamespace(),
                _context("read_write", modules=["pediatrics", "neonatology"]),
                "RecordPediatricScreening",
                uuid7(),
                0,
                RecordPediatricScreeningPayload(
                    patient_id=patient_id,
                    instrument_code="rop_screening",
                    screened_at=now,
                    risk_band="pass",
                ),
                uuid7(),
            )
        self.assertIsInstance(dup_scr, Err)
        assert isinstance(dup_scr, Err)
        assert isinstance(dup_scr.error, AccountRuleError)
        self.assertEqual(dup_scr.error.code, "VERSION_CONFLICT")
        self.assertEqual(dup_scr.error.version, 4)

        # Snapshot DAOs skip discarded COUNT(*) queries
        from src.api.clinical_records.repository.pediatric_dao import (
            dao_pediatric_adolescent,
            dao_pediatric_development,
            dao_pediatric_physical_exams,
            dao_pediatric_screenings,
        )

        for dao in (
            dao_pediatric_development,
            dao_pediatric_screenings,
            dao_pediatric_physical_exams,
            dao_pediatric_adolescent,
        ):
            mock_multi = AsyncMock(return_value=([], 0))
            with patch.object(dao, "get_multi", mock_multi):
                await dao.valid_snapshot(SimpleNamespace(), ctx.account.id)
            assert mock_multi.await_args is not None
            self.assertFalse(mock_multi.await_args.kwargs["include_total"])
            assert mock_multi.await_args is not None
            self.assertIsNone(mock_multi.await_args.kwargs["ordering"])

        # Migration invariants for 20261221_02, 20261221_03, and 20261221_04
        import re

        root = Path(__file__).resolve().parents[1] / "migrations/versions"
        m2 = (root / "20261221_02_pediatric_perinatal_and_history_fields.py").read_text(
            encoding="utf-8"
        )
        for token in (
            "check_clinical_profile",
            "check_patient_allergy",
            "check_declared_medication",
            "REVOKE ALL ON FUNCTION",
        ):
            self.assertIn(token, m2)
        m3 = (root / "20261221_03_pediatric_encounters_and_screenings.py").read_text(
            encoding="utf-8"
        )
        for token in (
            "WHERE informant_contact_id IS NOT NULL",
            "ck_{pfx}_milestones_nonempty",
            "check_clinical_encounter",
            "REVOKE ALL ON FUNCTION nightingale.check_clinical_encounter() FROM PUBLIC",
        ):
            self.assertIn(token, m3)
        m4 = (root / "20261221_04_pediatric_physical_exams.py").read_text(
            encoding="utf-8"
        )
        for token in (
            "DEFAULT CURRENT_TIMESTAMP",
            "check_pediatric_physical_exam",
            "REVOKE ALL ON FUNCTION nightingale.check_pediatric_physical_exam() FROM PUBLIC",
            "uq_ped_pe_account_id",
            "fk_ped_pe_patient",
            "fk_ped_pe_encounter",
            "fk_ped_pe_created_by",
            "fk_ped_pe_updated_by",
            "fk_ped_peh_exam",
            "fk_ped_peh_receipt",
            "(account_id, patient_id, record_status, examined_at DESC, id)",
        ):
            self.assertIn(token, m4)
        for name in re.findall(
            r"CONSTRAINT\s+([a-z0-9_]+)\s+(?:UNIQUE|FOREIGN KEY)", m4
        ):
            self.assertLessEqual(len(name), 63, name)

        # Permission and module checks
        for bad_ctx in (_context("read"), _context("read_write", modules=[])):
            denied = await apply_pediatric_physical_exam_operation(
                SimpleNamespace(),
                bad_ctx,
                "RecordPediatricPhysicalExam",
                uuid7(),
                0,
                minimal,
                uuid7(),
            )
            self.assertIsInstance(denied, Err)
            assert isinstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

    async def test_pediatric_adolescent_assessment_domain_guards_and_audiences(self):
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.clinical_records.application.pediatric_cases import (
            apply_pediatric_adolescent_operation,
            read_pediatric_adolescent,
            read_pediatric_adolescent_history,
        )
        from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
        from src.api.clinical_records.domain.pediatric_adolescent import (
            RecordPediatricAdolescentAssessmentPayload,
            UpdatePediatricAdolescentAssessmentPayload,
        )

        patient_id = uuid7()
        assessment_id = uuid7()
        now = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)

        # Validation bounds
        valid_payload = RecordPediatricAdolescentAssessmentPayload.model_validate(
            {
                "patientId": str(patient_id),
                "assessedAt": now.isoformat(),
                "tannerBreastGenital": 3,
                "tannerPubicHair": 3,
                "tannerTesticularVolumeMl": 12,
                "thelarcheAgeYears": "10.5",
                "pubarcheAgeYears": "11.0",
                "menarcheAgeYears": "12.5",
                "lastMenstrualPeriodDate": "2026-12",
                "headsssHome": "Apoyo familiar adecuado",
                "headsssEducation": "Buen rendimiento",
                "headsssActivities": "Deporte",
                "headsssDrugs": "Niega",
                "headsssSexuality": "Orientación preventiva",
                "headsssSuicideMood": "Eutímico",
                "headsssSafety": "Sin riesgos",
            }
        )
        self.assertTrue(valid_payload.is_confidential)
        # AUD-29: precocious puberty allowed down to 1.0y
        precocious = RecordPediatricAdolescentAssessmentPayload.model_validate(
            {
                "patientId": str(patient_id),
                "assessedAt": now.isoformat(),
                "thelarcheAgeYears": "2.5",
            }
        )
        self.assertEqual(precocious.thelarche_age_years, Decimal("2.5"))
        for bad in (
            {"tannerBreastGenital": 6},
            {"tannerPubicHair": 0},
            {"tannerTesticularVolumeMl": 31},
            {"thelarcheAgeYears": "0.9"},
            {"thelarcheAgeYears": "12.125"},
            {"pubarcheAgeYears": "12.125"},
            {"menarcheAgeYears": "6.5"},
            {"menarcheAgeYears": "12.125"},
            {"lastMenstrualPeriodDate": "not-a-date"},
            {"headsssHome": ""},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                RecordPediatricAdolescentAssessmentPayload.model_validate(
                    {"patientId": str(patient_id), "assessedAt": now.isoformat(), **bad}
                )
        with self.assertRaises(ValidationError):
            UpdatePediatricAdolescentAssessmentPayload.model_validate(
                {"isConfidential": None}
            )

        # Migration checks
        m7 = (
            Path(__file__).resolve().parents[1]
            / "migrations/versions/20261221_07_pediatric_adolescent_and_confidentiality.py"
        ).read_text(encoding="utf-8")
        for token in (
            "pediatric_adolescent_assessments",
            "pediatric_adolescent_assessment_histories",
            "is_adolescent_confidential",
            "check_pediatric_adolescent_assessment",
            "check_clinical_encounter",
            "check_patient_note",
            "ck_ped_adolh_cap_local",
            "ix_ped_adol_encounter",
            "(account_id, patient_id, record_status, assessed_at DESC, id)",
            "REVOKE ALL ON FUNCTION nightingale.check_pediatric_adolescent_assessment() FROM PUBLIC",
        ):
            self.assertIn(token, m7)
        self.assertIsNone(re.search(r"captured_at_local\s+timestamptz\s+CHECK\b", m7))
        for name in re.findall(
            r"CONSTRAINT\s+([a-z0-9_]+)\s+(?:UNIQUE|FOREIGN KEY|CHECK)", m7
        ):
            self.assertLessEqual(len(name), 63, name)

        # Disabled module -> SPECIALTY_MODULE_DISABLED
        no_mod_owner = _context("read_write", modules=["pediatrics"])
        no_mod_owner.owner = True
        r_disabled = await apply_pediatric_adolescent_operation(
            SimpleNamespace(),
            no_mod_owner,
            "RecordPediatricAdolescentAssessment",
            assessment_id,
            0,
            valid_payload,
            uuid7(),
        )
        self.assertIsInstance(r_disabled, Err)
        assert isinstance(r_disabled, Err)
        self.assertIsInstance(r_disabled.error, AccountRuleError)
        assert isinstance(r_disabled.error, AccountRuleError)
        self.assertEqual(r_disabled.error.code, "SPECIALTY_MODULE_DISABLED")

        # Assistant cannot write confidential assessment
        asst_mod = _context("read_write", modules=["pediatrics", "adolescent_medicine"])
        asst_mod.owner = False
        r_asst = await apply_pediatric_adolescent_operation(
            SimpleNamespace(),
            asst_mod,
            "RecordPediatricAdolescentAssessment",
            assessment_id,
            0,
            valid_payload,
            uuid7(),
        )
        self.assertIsInstance(r_asst, Err)
        assert isinstance(r_asst, Err)
        self.assertIsInstance(r_asst.error, AccessDenied)

        # Owner with adolescent_medicine creates confidential -> audience='owner'
        owner_mod = _context(
            "read_write", modules=["pediatrics", "adolescent_medicine"]
        )
        owner_mod.owner = True
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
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
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_adolescent_assessment",
                AsyncMock(),
            ),
        ):
            r_conf = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                owner_mod,
                "RecordPediatricAdolescentAssessment",
                assessment_id,
                0,
                valid_payload,
                uuid7(),
            )
        self.assertIsInstance(r_conf, Ok)
        assert isinstance(r_conf, Ok)
        self.assertEqual(r_conf.value.changes[0].audience, "owner")

        # Non-confidential -> audience='clinical_encounters'
        non_conf_payload = valid_payload.model_copy(update={"is_confidential": False})
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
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
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent_histories.add",
                AsyncMock(),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.project_pediatric_adolescent_assessment",
                AsyncMock(),
            ),
        ):
            r_non_conf = await apply_pediatric_adolescent_operation(
                SimpleNamespace(),
                asst_mod,
                "RecordPediatricAdolescentAssessment",
                uuid7(),
                0,
                non_conf_payload,
                uuid7(),
            )
        self.assertIsInstance(r_non_conf, Ok)
        assert isinstance(r_non_conf, Ok)
        self.assertEqual(r_non_conf.value.changes[0].audience, "clinical_encounters")

        # Historical reads allowed even when module disabled; assistant filtered & history 403
        @asynccontextmanager
        async def _fake_tx(_db):
            yield

        page_mock = AsyncMock(return_value=([], 0))
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.transaction",
                _fake_tx,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(no_mod_owner)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.page",
                page_mock,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            hist_ok = await read_pediatric_adolescent(
                SimpleNamespace(),
                "tok",
                no_mod_owner.account.id,
                patient_id,
                PediatricQuery(),
            )
        self.assertIsInstance(hist_ok, Ok)
        assert page_mock.await_args is not None
        self.assertIs(page_mock.await_args.kwargs["include_confidential"], True)

        conf_row = SimpleNamespace(
            id=assessment_id, patient_id=patient_id, is_confidential=True
        )
        with (
            patch(
                "src.api.clinical_records.application.pediatric_cases.transaction",
                _fake_tx,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(asst_mod)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.page",
                page_mock,
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.dao_pediatric_adolescent.get_by",
                AsyncMock(return_value=conf_row),
            ),
            patch(
                "src.api.clinical_records.application.pediatric_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            await read_pediatric_adolescent(
                SimpleNamespace(),
                "tok",
                asst_mod.account.id,
                patient_id,
                PediatricQuery(),
            )
            assert page_mock.await_args is not None
            self.assertIs(page_mock.await_args.kwargs["include_confidential"], False)
            hist_denied = await read_pediatric_adolescent_history(
                SimpleNamespace(),
                "tok",
                asst_mod.account.id,
                patient_id,
                assessment_id,
                ClinicalHistoryQuery(),
            )
        self.assertIsInstance(hist_denied, Err)
        assert isinstance(hist_denied, Err)
        self.assertIsInstance(hist_denied.error, AccessDenied)
