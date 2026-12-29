import ast
import os
import re
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fixture@127.0.0.1:1/fixture",
)

from pydantic import ValidationError

from src.api.accounts.domain.accounts import ClinicalPermissions
from src.api.accounts.domain.policies import operation_policies, projection_audiences
from src.api.authorization.domain.errors import AccessDenied
from src.api.specialties.application.anesthetic_cases import (
    read_dental_anesthetic_ceiling,
)
from src.api.specialties.application.odontogram_cases import apply_dental_operation
from src.api.specialties.domain.local_anesthetic_ceiling import (
    DentalAnestheticCeilingQuery,
    evaluate_dental_anesthetic_ceiling,
)
from src.api.specialties.domain.pediatric_preventive import (
    InvalidatePediatricDentalPreventivePayload,
    PediatricDentalPreventiveResponse,
    RecordPediatricDentalPreventivePayload,
    UpdatePediatricDentalPreventivePayload,
)
from src.api.specialties.repository.models import (
    PediatricDentalPreventiveRecord,
    PediatricDentalPreventiveRecordHistory,
)
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.domain.downloads import PROJECTION_SCHEMAS
from src.application import app
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _context(
    specialty_level: str = "read_write",
    measurements_level: str = "read",
    modules: list[str] | None = None,
):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            enabled_specialty_modules=["pediatric_dentistry"]
            if modules is None
            else modules,
        ),
        actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
        clinical_permissions=ClinicalPermissions(
            specialty_templates=specialty_level,
            measurements=measurements_level,
        ),
    )


@asynccontextmanager
async def _noop_tx(_db, **_kwargs):
    yield


class PediatricDentistry4ATests(unittest.TestCase):
    def test_aapd_golden_cases_low_standard_and_high_weight(self):
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)

        # Low weight: 12 kg, 3 years old -> triggers articaine (<4) and bupivacaine (<12) notices
        low = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal(12),
            latest_weight_measured_at=now - timedelta(days=5),
            patient_age_years=3,
            missing_read_sections=[],
        )
        self.assertEqual(low.weight_source, "measured")
        self.assertEqual(low.warnings, [])
        by_code = {a.agent_code: a for a in low.agents}
        self.assertEqual(
            set(by_code),
            {
                "lidocaine_2",
                "articaine_4",
                "mepivacaine_2",
                "mepivacaine_3",
                "prilocaine_4",
                "bupivacaine_0_5",
            },
        )
        # Lidocaine 2%: 36 mg/cartridge, 12 * 4.4 = 52.80 mg -> 1.46 exact (rounded down), 1.25 safe floor
        self.assertEqual(by_code["lidocaine_2"].mg_per_cartridge, Decimal("36.00"))
        self.assertEqual(by_code["lidocaine_2"].effective_max_mg, Decimal("52.80"))
        self.assertEqual(by_code["lidocaine_2"].max_cartridges_exact, Decimal("1.46"))
        self.assertEqual(
            by_code["lidocaine_2"].max_cartridges_safe_floor, Decimal("1.25")
        )
        # Mepivacaine 3%: 54 mg/cartridge, 52.80 mg -> 0.98 exact, 0.75 safe floor
        self.assertEqual(by_code["mepivacaine_3"].mg_per_cartridge, Decimal("54.00"))
        self.assertEqual(
            by_code["mepivacaine_3"].max_cartridges_safe_floor, Decimal("0.75")
        )
        # Age notices
        self.assertIsNotNone(by_code["articaine_4"].age_precaution)
        self.assertIsNotNone(by_code["bupivacaine_0_5"].age_precaution)
        self.assertIsNone(by_code["lidocaine_2"].age_precaution)

        # Standard 7-year-old: 22 kg -> bupivacaine notice only, articaine cleared
        std = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal(22),
            latest_weight_measured_at=now - timedelta(days=10),
            patient_age_years=7,
            missing_read_sections=[],
        )
        std_map = {a.agent_code: a for a in std.agents}
        self.assertIsNone(std_map["articaine_4"].age_precaution)
        self.assertIsNotNone(std_map["bupivacaine_0_5"].age_precaution)
        # Articaine 4%: 22 * 7.0 = 154.00 mg / 72 mg = 2.1388 -> 2.13 exact (rounded down), 2.00 safe floor
        self.assertEqual(std_map["articaine_4"].effective_max_mg, Decimal("154.00"))
        self.assertEqual(std_map["articaine_4"].max_cartridges_exact, Decimal("2.13"))
        self.assertEqual(
            std_map["articaine_4"].max_cartridges_safe_floor, Decimal("2.00")
        )
        # Prilocaine 4%: 22 * 6.0 = 132.00 mg / 72 mg = 1.8333 -> 1.75 safe floor
        self.assertEqual(std_map["prilocaine_4"].effective_max_mg, Decimal("132.00"))
        self.assertEqual(
            std_map["prilocaine_4"].max_cartridges_safe_floor, Decimal("1.75")
        )

        # High weight (75 kg, 14y) hits all absolute ceilings and clears all age precautions
        high = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal(75),
            latest_weight_measured_at=now,
            patient_age_years=14,
            missing_read_sections=[],
            cartridge_volume_ml=Decimal("2.2"),
        )
        high_map = {a.agent_code: a for a in high.agents}
        self.assertEqual(high_map["lidocaine_2"].effective_max_mg, Decimal("300.00"))
        self.assertEqual(high_map["articaine_4"].effective_max_mg, Decimal("500.00"))
        self.assertEqual(high_map["mepivacaine_2"].effective_max_mg, Decimal("300.00"))
        self.assertEqual(high_map["mepivacaine_3"].effective_max_mg, Decimal("300.00"))
        self.assertEqual(high_map["prilocaine_4"].effective_max_mg, Decimal("400.00"))
        self.assertEqual(high_map["bupivacaine_0_5"].effective_max_mg, Decimal("90.00"))
        self.assertEqual(high_map["lidocaine_2"].mg_per_cartridge, Decimal("44.00"))
        for agent in high.agents:
            self.assertIsNone(agent.age_precaution)
            self.assertLessEqual(
                agent.max_cartridges_exact * agent.mg_per_cartridge,
                agent.effective_max_mg,
            )
            self.assertLessEqual(
                agent.max_cartridges_safe_floor * agent.mg_per_cartridge,
                agent.effective_max_mg,
            )

        # Unrounded Decimal precision on boundary weights (8.65 kg, 10.227 kg)
        p_865 = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal("8.65"),
            latest_weight_measured_at=now,
            patient_age_years=2,
            missing_read_sections=[],
        )
        lido_865 = next(a for a in p_865.agents if a.agent_code == "lidocaine_2")
        self.assertEqual(lido_865.effective_max_mg, Decimal("38.06"))
        self.assertEqual(lido_865.max_cartridges_exact, Decimal("1.05"))
        self.assertEqual(lido_865.max_cartridges_safe_floor, Decimal("1.00"))

        p_10227 = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal("10.227"),
            latest_weight_measured_at=now,
            patient_age_years=2,
            missing_read_sections=[],
        )
        lido_10227 = next(a for a in p_10227.agents if a.agent_code == "lidocaine_2")
        self.assertEqual(lido_10227.effective_max_mg, Decimal("44.99"))
        self.assertEqual(lido_10227.max_cartridges_exact, Decimal("1.24"))
        self.assertEqual(lido_10227.max_cartridges_safe_floor, Decimal("1.00"))

    def test_aapd_missing_stale_override_and_isolation(self):
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)

        missing = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=None,
            latest_weight_measured_at=None,
            patient_age_years=7,
            missing_read_sections=["measurements"],
        )
        self.assertEqual(missing.weight_source, "missing")
        self.assertEqual(missing.agents, [])
        self.assertEqual(missing.missing_read_sections, ["measurements"])
        self.assertTrue(any("permiso" in w.lower() for w in missing.warnings))

        stale = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal(20),
            latest_weight_measured_at=now - timedelta(days=200),
            patient_age_years=6,
            missing_read_sections=[],
        )
        self.assertTrue(any("180" in w for w in stale.warnings))

        override = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal(20),
            latest_weight_measured_at=now,
            patient_age_years=6,
            missing_read_sections=["measurements"],
            weight_kg_override=Decimal(24),
        )
        self.assertEqual(override.weight_source, "override")
        self.assertEqual(override.weight_kg_used, Decimal(24))
        self.assertIsNone(override.weight_measured_at)
        self.assertEqual(len(override.agents), 6)

        for rel in (
            "src/api/specialties/domain/local_anesthetic_ceiling.py",
            "src/api/specialties/application/anesthetic_cases.py",
        ):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn("vademecum", node.module)
                    self.assertNotIn("billing", node.module)


class PediatricDentistry4ACaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_anesthetic_ceiling_permissions_and_latest_weight(self):
        account_id = uuid7()
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
        ctx_denied = _context("none", "read")
        ctx_no_meas = _context("read", "none")
        ctx_ok = _context("read", "read")

        with (
            patch(
                "src.api.specialties.application.anesthetic_cases.transaction",
                side_effect=_noop_tx,
            ),
            patch(
                "src.api.clinical_records.application.access_cases.authenticate",
                new=AsyncMock(
                    return_value=Ok(SimpleNamespace(user_id=ctx_denied.actor.user_id))
                ),
            ),
            patch(
                "src.api.clinical_records.application.access_cases.account_context",
                new=AsyncMock(
                    return_value=Ok(
                        SimpleNamespace(
                            account=SimpleNamespace(id=account_id, status="active"),
                            actor=ctx_denied.actor,
                            owner=False,
                            clinical_permissions=ctx_denied.clinical_permissions,
                        )
                    )
                ),
            ),
        ):
            res = await read_dental_anesthetic_ceiling(
                object(), "tok", account_id, patient_id, DentalAnestheticCeilingQuery()
            )
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, AccessDenied)

        patient = SimpleNamespace(birth_date=date(2019, 5, 10))
        with (
            patch(
                "src.api.specialties.application.anesthetic_cases.transaction",
                side_effect=_noop_tx,
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.clinical_read_scope",
                new=AsyncMock(return_value=Ok(ctx_no_meas)),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.clinical_patient",
                new=AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.record_clinical_read",
                new=AsyncMock(),
            ),
        ):
            res = await read_dental_anesthetic_ceiling(
                object(), "tok", account_id, patient_id, DentalAnestheticCeilingQuery()
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(res.value.missing_read_sections, ["measurements"])
            self.assertEqual(res.value.weight_source, "missing")
            self.assertEqual(res.value.patient_age_years, 7)

        rows = [
            SimpleNamespace(
                id=uuid7(),
                record_status="valid",
                value=Decimal("21.0"),
                measured_at=now - timedelta(days=30),
            ),
            SimpleNamespace(
                id=uuid7(),
                record_status="entered-in-error",
                value=Decimal("99.0"),
                measured_at=now - timedelta(days=1),
            ),
            SimpleNamespace(
                id=uuid7(),
                record_status="valid",
                value=Decimal("22.5"),
                measured_at=now - timedelta(days=2),
            ),
        ]
        with (
            patch(
                "src.api.specialties.application.anesthetic_cases.transaction",
                side_effect=_noop_tx,
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.clinical_read_scope",
                new=AsyncMock(return_value=Ok(ctx_ok)),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.clinical_patient",
                new=AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.read_patient_measurement_series",
                new=AsyncMock(return_value=rows),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.anesthetic_cases.record_clinical_read",
                new=AsyncMock(),
            ),
        ):
            res = await read_dental_anesthetic_ceiling(
                object(), "tok", account_id, patient_id, DentalAnestheticCeilingQuery()
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(res.value.weight_source, "measured")
            self.assertEqual(res.value.weight_kg_used, Decimal("22.5"))
            self.assertEqual(len(res.value.agents), 6)


class PediatricDentistry4BTests(unittest.TestCase):
    def test_preventive_domain_validation(self):
        patient_id = uuid7()
        valid = RecordPediatricDentalPreventivePayload.model_validate(
            {
                "patientId": str(patient_id),
                "recordedAt": "2026-12-15T10:00:00Z",
                "cariesRiskLevel": "moderate",
                "fluorideVarnishApplied": True,
                "fluorideVarnishProduct": "NaF 5% Barniz",
                "fluorideNextDueDate": "2027-06-15",
                "sealantTeethFdi": [55, 16, 26],
                "eruptionStage": "mixed",
                "eruptingTeethFdi": [16, 46],
                "exfoliatingTeethFdi": [51, 61],
                "hygieneGuidanceGiven": True,
                "dietCounselingGiven": True,
                "ageGuidanceBand": "6_12y",
            }
        )
        self.assertEqual(valid.sealant_teeth_fdi, [55, 16, 26])

        # Invalid FDI 56
        with self.assertRaises(ValidationError):
            RecordPediatricDentalPreventivePayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "recordedAt": "2026-12-15T10:00:00Z",
                    "cariesRiskLevel": "low",
                    "eruptionStage": "mixed",
                    "sealantTeethFdi": [56],
                }
            )

        # Permanent tooth rejected in exfoliating_teeth_fdi
        with self.assertRaises(ValidationError):
            RecordPediatricDentalPreventivePayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "recordedAt": "2026-12-15T10:00:00Z",
                    "cariesRiskLevel": "low",
                    "eruptionStage": "mixed",
                    "exfoliating_teeth_fdi": [16],
                }
            )

        # Duplicate FDI rejected
        with self.assertRaises(ValidationError):
            RecordPediatricDentalPreventivePayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "recordedAt": "2026-12-15T10:00:00Z",
                    "cariesRiskLevel": "low",
                    "eruptionStage": "mixed",
                    "erupting_teeth_fdi": [16, 16],
                }
            )

        # Fluoride product without fluoride_varnish_applied=True rejected
        with self.assertRaises(ValidationError):
            RecordPediatricDentalPreventivePayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "recordedAt": "2026-12-15T10:00:00Z",
                    "cariesRiskLevel": "low",
                    "eruptionStage": "mixed",
                    "fluorideVarnishApplied": False,
                    "fluorideVarnishProduct": "NaF 5%",
                }
            )

        # Extra / billing fields forbidden
        with self.assertRaises(ValidationError):
            RecordPediatricDentalPreventivePayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "recordedAt": "2026-12-15T10:00:00Z",
                    "cariesRiskLevel": "low",
                    "eruptionStage": "mixed",
                    "priceUsd": "25.00",
                }
            )

        # Empty update rejected
        with self.assertRaises(ValidationError):
            UpdatePediatricDentalPreventivePayload.model_validate({})

    def test_capabilities_policies_projections_migration_and_routes(self):
        actions = {
            "RecordPediatricDentalPreventive",
            "UpdatePediatricDentalPreventive",
            "InvalidatePediatricDentalPreventive",
        }
        self.assertTrue(
            actions.issubset(set(get_capabilities().value.operation_catalog))
        )
        policies = operation_policies()
        for action in actions:
            self.assertEqual(policies[action].sections, ("specialty_templates",))
        self.assertIn("pediatric_dental_preventive_record", projection_audiences())
        self.assertIs(
            PROJECTION_SCHEMAS["pediatric_dental_preventive_record"],
            PediatricDentalPreventiveResponse,
        )

        self.assertEqual(
            PediatricDentalPreventiveRecord.__tablename__,
            "pediatric_dental_preventive_records",
        )
        self.assertEqual(
            PediatricDentalPreventiveRecordHistory.__tablename__,
            "pediatric_dental_preventive_record_histories",
        )

        mig_src = (
            ROOT / "migrations/versions/20261215_01_pediatric_dental_preventive.py"
        ).read_text(encoding="utf-8")
        self.assertIn('revision: str = "20261215_01"', mig_src)
        self.assertIn(
            'down_revision: str | Sequence[str] | None = "20261213_08"', mig_src
        )
        self.assertIn("guard_clinical_history()", mig_src)
        self.assertIn("nightingale_runtime", mig_src)
        for name in re.findall(r"CONSTRAINT\s+(ck_pd_prev_[a-z0-9_]+)", mig_src):
            self.assertLessEqual(len(name), 63, f"Constraint name too long: {name}")

        spec = app.openapi()
        op_ids = {
            operation.get("operationId")
            for path_item in spec["paths"].values()
            for operation in path_item.values()
            if isinstance(operation, dict)
        }
        for expected in (
            "evaluateDentalAnestheticCeiling",
            "listPatientPediatricDentalPreventive",
            "getPatientPediatricDentalPreventive",
            "listPatientPediatricDentalPreventiveHistory",
        ):
            self.assertIn(expected, op_ids)


class PediatricDentistry4BCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_preventive_lifecycle_record_update_invalidate(self):
        patient_id = uuid7()
        record_id = uuid7()
        now = datetime(2026, 12, 15, 11, 0, tzinfo=UTC)
        payload = RecordPediatricDentalPreventivePayload(
            patient_id=patient_id,
            recorded_at=datetime(2026, 12, 15, 10, 30, tzinfo=UTC),
            caries_risk_level="high",
            fluoride_varnish_applied=True,
            fluoride_varnish_product="Duraphat 5%",
            sealant_teeth_fdi=[16, 46],
            eruption_stage="mixed",
            erupting_teeth_fdi=[26],
            exfoliating_teeth_fdi=[51],
            hygiene_guidance_given=True,
            age_guidance_band="6_12y",
        )

        read_only = _context("read")
        denied = await apply_dental_operation(
            object(),
            read_only,
            "RecordPediatricDentalPreventive",
            record_id,
            0,
            payload,
            uuid7(),
        )
        self.assertIsInstance(denied, Err)
        assert isinstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)

        rw = _context("read_write")
        stored: dict[str, PediatricDentalPreventiveRecord] = {}

        async def _add_record(_db, row):
            stored["row"] = row

        async def _get_record(_db, where, **_kwargs):
            row = stored.get("row")
            if row is not None and row.id == where["id"]:
                return row
            return Empty

        with (
            patch(
                "src.api.specialties.application.pediatric_preventive_cases.dao_pediatric_dental_preventive.get_by",
                side_effect=_get_record,
            ),
            patch(
                "src.api.specialties.application.pediatric_preventive_cases.dao_pediatric_dental_preventive.add",
                side_effect=_add_record,
            ),
            patch(
                "src.api.specialties.application.pediatric_preventive_cases.dao_pediatric_dental_preventive.flush",
                new=AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.pediatric_preventive_cases.dao_pediatric_dental_preventive_histories.add",
                new=AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.pediatric_preventive_cases.lock_clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.pediatric_preventive_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
        ):
            created = await apply_dental_operation(
                object(),
                rw,
                "RecordPediatricDentalPreventive",
                record_id,
                0,
                payload,
                uuid7(),
            )
            self.assertIsInstance(created, Ok)
            assert isinstance(created, Ok)
            self.assertEqual(created.value.version, 1)
            self.assertEqual(
                created.value.changes[0].entity_type,
                "pediatric_dental_preventive_record",
            )
            self.assertEqual(
                created.value.changes[0].audience,
                "clinical_specialty_templates",
            )

            updated = await apply_dental_operation(
                object(),
                rw,
                "UpdatePediatricDentalPreventive",
                record_id,
                1,
                UpdatePediatricDentalPreventivePayload(
                    caries_risk_level="moderate",
                    sealant_teeth_fdi=[16, 26, 36, 46],
                ),
                uuid7(),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            assert isinstance(updated.value.state, PediatricDentalPreventiveResponse)
            self.assertEqual(updated.value.version, 2)
            self.assertEqual(updated.value.state.caries_risk_level, "moderate")

            invalidated = await apply_dental_operation(
                object(),
                rw,
                "InvalidatePediatricDentalPreventive",
                record_id,
                2,
                InvalidatePediatricDentalPreventivePayload(
                    correction_reason="Registro cargado en paciente equivocado"
                ),
                uuid7(),
            )
            self.assertIsInstance(invalidated, Ok)
            assert isinstance(invalidated, Ok)
            assert isinstance(
                invalidated.value.state, PediatricDentalPreventiveResponse
            )
            self.assertEqual(invalidated.value.version, 3)
            self.assertEqual(invalidated.value.state.record_status, "entered-in-error")

    async def test_preventive_rejects_null_not_null_patch_and_disabled_module_and_snapshot_patients(
        self,
    ):
        from pydantic import ValidationError

        from src.api.sync.application.snapshot_cases import create_snapshot
        from src.api.sync.domain.downloads import SnapshotRequest, SyncItem

        for bad_field in (
            "recordedAt",
            "cariesRiskLevel",
            "fluorideVarnishApplied",
            "eruptionStage",
        ):
            with self.assertRaises(ValidationError):
                UpdatePediatricDentalPreventivePayload.model_validate({bad_field: None})

        mod_denied = await apply_dental_operation(
            object(),
            _context("read_write", modules=[]),
            "RecordPediatricDentalPreventive",
            uuid7(),
            0,
            RecordPediatricDentalPreventivePayload(
                patient_id=uuid7(),
                recorded_at=datetime(2026, 12, 15, 10, 30, tzinfo=UTC),
                caries_risk_level="low",
                fluoride_varnish_applied=False,
                eruption_stage="primary",
            ),
            uuid7(),
        )
        self.assertIsInstance(mod_denied, Err)
        assert isinstance(mod_denied, Err)
        self.assertIsInstance(mod_denied.error, AccessDenied)

        # PediatricDentalPreventiveResponse triggers patient inclusion in create_snapshot required_patients
        pat_id = uuid7()
        rec_id = uuid7()
        now = datetime(2026, 12, 15, 10, 30, tzinfo=UTC)
        prev_resp = PediatricDentalPreventiveResponse(
            record_id=rec_id,
            patient_id=pat_id,
            encounter_id=None,
            recorded_at=now,
            caries_risk_level="low",
            fluoride_varnish_applied=False,
            eruption_stage="primary",
            hygiene_guidance_given=True,
            diet_counseling_given=False,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        snap_ctx = SimpleNamespace(
            owner=True,
            account=SimpleNamespace(
                id=uuid7(), time_zone="America/Caracas", status="active"
            ),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            clinical_permissions=ClinicalPermissions(),
            billing_permissions=SimpleNamespace(granted=lambda _k: False),
            clinical_document_permissions=SimpleNamespace(granted=lambda _k: False),
            inventory_permissions=SimpleNamespace(granted=lambda _k: False),
        )
        captured_patients: set = set()

        async def _snap_patients(_db, _ctx, required_patients, _required_contacts):
            captured_patients.update(required_patients)
            return []

        async def _create_snap(_db, *, commit=False, obj_in):
            return SimpleNamespace(**obj_in)

        from contextlib import ExitStack

        with ExitStack() as stack:
            for target, obj in (
                ("src.api.sync.application.snapshot_cases.transaction", _noop_tx),
                (
                    "src.api.sync.application.snapshot_cases.authorized_context",
                    AsyncMock(
                        return_value=Ok(
                            (
                                snap_ctx,
                                SimpleNamespace(last_sequence=1, permission_epoch=1),
                            )
                        )
                    ),
                ),
                (
                    "src.api.sync.application.snapshot_cases.dao_heads.get_server_time",
                    AsyncMock(return_value=now),
                ),
                (
                    "src.api.sync.application.snapshot_cases.dao_heads.local_date",
                    AsyncMock(return_value=now.date()),
                ),
                (
                    "src.api.sync.application.snapshot_cases.dao_heads.window_bounds",
                    AsyncMock(return_value=(now, now + timedelta(days=212))),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_accounts",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_subscription",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_appointments",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_clinical",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_encounters",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_encounter_addenda",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_encounter_diagnoses",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_declared_medications",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_care_plans",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_diagnostic_reports",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_specialty_templates",
                    AsyncMock(
                        return_value=[
                            SyncItem(
                                entity_type="pediatric_dental_preventive_record",
                                entity_key=str(rec_id),
                                entity_version=1,
                                state=prev_resp,
                            )
                        ]
                    ),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_billing",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_clinical_documents",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_inventory",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_patients",
                    AsyncMock(side_effect=_snap_patients),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_services",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.snapshot_schedule",
                    AsyncMock(return_value=[]),
                ),
                (
                    "src.api.sync.application.snapshot_cases.dao_snapshots.create",
                    AsyncMock(side_effect=_create_snap),
                ),
                (
                    "src.api.sync.application.snapshot_cases.dao_snapshot_items.record_many",
                    AsyncMock(),
                ),
                ("src.api.sync.application.snapshot_cases.record_control", AsyncMock()),
                (
                    "src.api.sync.application.snapshot_cases.sign_position",
                    lambda *_a, **_kw: "sig",
                ),
                (
                    "src.api.sync.application.snapshot_cases.api_settings.sync_signing_key",
                    SimpleNamespace(get_secret_value=lambda: "secret"),
                ),
            ):
                stack.enter_context(patch(target, obj))
            snap_res = await create_snapshot(
                SimpleNamespace(),
                "tok",
                snap_ctx.account.id,
                SnapshotRequest(include_clinical=True),
            )
        self.assertIsInstance(snap_res, Ok)
        self.assertIn(pat_id, captured_patients)
