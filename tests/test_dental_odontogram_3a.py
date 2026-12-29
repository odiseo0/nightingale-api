import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.specialties.application.odontogram_cases import apply_dental_operation
from src.api.specialties.domain.odontogram import (
    AddDentalTreatmentPayload,
    DentalFindingResponse,
    InvalidateDentalFindingPayload,
    RecordDentalFindingPayload,
    ResolveDentalFindingPayload,
    UpdateDentalFindingPayload,
)
from src.api.specialties.repository.models import DentalFinding
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _context(level: str = "read_write", modules: list[str] | None = None):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            enabled_specialty_modules=["dentistry"] if modules is None else modules,
        ),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(specialty_templates=level),
    )


class DentalOdontogram3ADomainTests(unittest.TestCase):
    def test_three_layers_and_expanded_catalogs(self):
        patient_id = uuid7()
        default_finding = RecordDentalFindingPayload.model_validate(
            {
                "patientId": str(patient_id),
                "toothFdi": 16,
                "surface": "radicular",
                "findingKind": "periapical_lesion",
            }
        )
        self.assertEqual(default_finding.layer, "active_finding")
        self.assertEqual(default_finding.surface, "radicular")

        preexisting = RecordDentalFindingPayload.model_validate(
            {
                "patientId": str(patient_id),
                "layer": "preexisting",
                "toothFdi": 36,
                "surface": "oclusal",
                "findingKind": "amalgam",
            }
        )
        self.assertEqual(preexisting.layer, "preexisting")

        treatment = AddDentalTreatmentPayload.model_validate(
            {
                "findingId": str(uuid7()),
                "patientId": str(patient_id),
                "treatmentKind": "endodontics",
            }
        )
        self.assertEqual(treatment.treatment_kind, "endodontics")

    def test_mixed_dentition_fdi_validation(self):
        patient_id = uuid7()
        for valid_fdi in (11, 18, 28, 38, 48, 51, 55, 65, 75, 85):
            row = RecordDentalFindingPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "toothFdi": valid_fdi,
                    "findingKind": "caries",
                }
            )
            self.assertEqual(row.tooth_fdi, valid_fdi)

        for invalid_fdi in (0, 10, 19, 49, 50, 56, 69, 86, 89, 91):
            with self.subTest(fdi=invalid_fdi), self.assertRaises(ValidationError):
                RecordDentalFindingPayload.model_validate(
                    {
                        "patientId": str(patient_id),
                        "toothFdi": invalid_fdi,
                        "findingKind": "caries",
                    }
                )

    def test_extra_fields_forbidden(self):
        with self.assertRaises(ValidationError):
            RecordDentalFindingPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "toothFdi": 11,
                    "findingKind": "caries",
                    "price": "100.00",
                }
            )


class DentalOdontogram3ACaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_specialty_templates_read_write(self):
        res = await apply_dental_operation(
            SimpleNamespace(),
            _context("read"),
            "RecordDentalFinding",
            uuid7(),
            0,
            RecordDentalFindingPayload(
                patient_id=uuid7(),
                layer="preexisting",
                tooth_fdi=16,
                finding_kind="amalgam",
            ),
            uuid7(),
        )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, AccessDenied)

    async def test_preexisting_is_immutable_except_entered_in_error_with_reason(self):
        ctx = _context("read_write")
        now = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
        finding_id = uuid7()
        patient_id = uuid7()
        preexisting_row = SimpleNamespace(
            id=finding_id,
            account_id=ctx.account.id,
            patient_id=patient_id,
            encounter_id=None,
            layer="preexisting",
            tooth_fdi=36,
            surface="oclusal",
            finding_kind="amalgam",
            finding_status="active",
            note="Amalgama previa",
            recorded_date=None,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=ctx.actor.user_id,
            updated_by_user_id=ctx.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )

        with (
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.get_by",
                AsyncMock(return_value=preexisting_row),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=preexisting_row.patient_id)),
            ),
        ):
            upd = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "UpdateDentalFinding",
                finding_id,
                1,
                UpdateDentalFindingPayload(note="Intento de edición"),
                uuid7(),
            )
            self.assertIsInstance(upd, Err)
            assert isinstance(upd, Err)
            assert isinstance(upd.error, AccountRuleError)
            self.assertEqual(upd.error.code, "INVALID_STATE_TRANSITION")

            res = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "ResolveDentalFinding",
                finding_id,
                1,
                ResolveDentalFindingPayload(),
                uuid7(),
            )
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            assert isinstance(res.error, AccountRuleError)
            self.assertEqual(res.error.code, "INVALID_STATE_TRANSITION")

            inv_missing_reason = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "InvalidateDentalFinding",
                finding_id,
                1,
                InvalidateDentalFindingPayload(),
                uuid7(),
            )
            self.assertIsInstance(inv_missing_reason, Err)
            assert isinstance(inv_missing_reason, Err)
            assert isinstance(inv_missing_reason.error, AccountRuleError)
            self.assertEqual(inv_missing_reason.error.code, "VALIDATION_ERROR")

        with (
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.get_by",
                AsyncMock(return_value=preexisting_row),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.flush",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_finding_histories.add",
                AsyncMock(),
            ),
        ):
            inv_ok = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "InvalidateDentalFinding",
                finding_id,
                1,
                InvalidateDentalFindingPayload(
                    correction_reason="Pieza errónea en captura inicial"
                ),
                uuid7(),
            )
        self.assertIsInstance(inv_ok, Ok)
        assert isinstance(inv_ok, Ok)
        assert isinstance(inv_ok.value.state, DentalFindingResponse)
        self.assertEqual(inv_ok.value.state.record_status, "entered-in-error")

    async def test_cannot_reclassify_active_finding_into_preexisting(self):
        ctx = _context("read_write")
        now = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
        finding_id = uuid7()
        active_row = SimpleNamespace(
            id=finding_id,
            account_id=ctx.account.id,
            patient_id=uuid7(),
            encounter_id=None,
            layer="active_finding",
            tooth_fdi=16,
            surface="oclusal",
            finding_kind="caries",
            finding_status="active",
            note=None,
            recorded_date=None,
            captured_at_local=None,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=ctx.actor.user_id,
            updated_by_user_id=ctx.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )
        with (
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.get_by",
                AsyncMock(return_value=active_row),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=active_row.patient_id)),
            ),
        ):
            res = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "UpdateDentalFinding",
                finding_id,
                1,
                UpdateDentalFindingPayload(layer="preexisting"),
                uuid7(),
            )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        assert isinstance(res.error, AccountRuleError)
        self.assertEqual(res.error.code, "INVALID_STATE_TRANSITION")

    async def test_allows_same_tooth_across_distinct_layers(self):
        ctx = _context("read_write")
        patient_id = uuid7()
        now = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
        dup_mock = AsyncMock(return_value=False)

        with (
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.has_active_duplicate",
                dup_mock,
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_findings.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.odontogram_cases.dao_dental_finding_histories.add",
                AsyncMock(),
            ),
        ):
            res = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "RecordDentalFinding",
                uuid7(),
                0,
                RecordDentalFindingPayload(
                    patient_id=patient_id,
                    layer="performed_treatment",
                    tooth_fdi=16,
                    surface="oclusal",
                    finding_kind="filling",
                ),
                uuid7(),
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        assert isinstance(res.value.state, DentalFindingResponse)
        self.assertEqual(res.value.state.layer, "performed_treatment")
        self.assertEqual(dup_mock.call_args.kwargs["layer"], "performed_treatment")

        denied = await apply_dental_operation(
            SimpleNamespace(),
            _context("read_write", modules=[]),
            "RecordDentalFinding",
            uuid7(),
            0,
            RecordDentalFindingPayload(
                patient_id=patient_id,
                layer="active_finding",
                tooth_fdi=16,
                surface="oclusal",
                finding_kind="caries",
            ),
            uuid7(),
        )
        self.assertIsInstance(denied, Err)
        assert isinstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)


class DentalOdontogram3AMigrationTests(unittest.TestCase):
    def test_migration_and_model_layer(self):
        self.assertTrue(hasattr(DentalFinding, "layer"))
        source = (
            ROOT / "migrations/versions/20261213_04_dental_odontogram_3layers.py"
        ).read_text(encoding="utf-8")
        self.assertIn('revision: str = "20261213_04"', source)
        self.assertIn(
            'down_revision: str | Sequence[str] | None = "20261213_03"', source
        )
        self.assertIn("guard_dental_preexisting_immutable", source)
        self.assertIn("'radicular'", source)


if __name__ == "__main__":
    unittest.main()
