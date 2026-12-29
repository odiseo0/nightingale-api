import os
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/test",
)

from pydantic import ValidationError

from src.api.accounts.domain.policies import operation_policies, projection_audiences
from src.api.authorization.domain.errors import AccessDenied
from src.api.specialties.application.odontogram_cases import apply_dental_operation
from src.api.specialties.domain.periodontogram import (
    PERIODONTAL_SITE_ORDER,
    DentalPeriodontalChartResponse,
    DentalPeriodontalCompareQuery,
    PeriodontalSiteResponse,
    PeriodontalToothResponse,
    RecordDentalPeriodontalChartPayload,
    UpdateDentalPeriodontalChartPayload,
    compare_periodontal_charts,
    compute_nic_mm,
    summarize_periodontal_teeth,
)
from src.api.specialties.repository.models import DentalPeriodontalTooth
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.domain.downloads import PROJECTION_SCHEMAS
from src.application import app
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]


def _six_sites(
    probing: int = 3,
    margin: int = 0,
    *,
    bop_codes: set[str] | None = None,
    suppuration_codes: set[str] | None = None,
    plaque_codes: set[str] | None = None,
) -> list[dict]:
    bop_codes = bop_codes or set()
    suppuration_codes = suppuration_codes or set()
    plaque_codes = plaque_codes or set()
    return [
        {
            "siteCode": code,
            "probingDepthMm": probing,
            "gingivalMarginMm": margin,
            "bleedingOnProbing": code in bop_codes,
            "suppuration": code in suppuration_codes,
            "plaque": code in plaque_codes,
        }
        for code in PERIODONTAL_SITE_ORDER
    ]


def _context(level: str = "read_write", modules: list[str] | None = None):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            enabled_specialty_modules=["dentistry"] if modules is None else modules,
        ),
        actor=SimpleNamespace(user_id=uuid7()),
        clinical_permissions=SimpleNamespace(specialty_templates=level),
    )


class DentalPeriodontogram3BOracleTests(unittest.TestCase):
    def test_nic_oracle_including_negative_coronal_margin(self):
        # Normal: 3 + 0 = 3
        self.assertEqual(compute_nic_mm(3, 0), 3)
        # Recession: 5 + 2 = 7
        self.assertEqual(compute_nic_mm(5, 2), 7)
        # Coronal overgrowth (negative gingival margin): 5 + (-2) = 3, 3 + (-3) = 0, 2 + (-3) = -1
        self.assertEqual(compute_nic_mm(5, -2), 3)
        self.assertEqual(compute_nic_mm(3, -3), 0)
        self.assertEqual(compute_nic_mm(2, -3), -1)

    def test_summary_bop_percent_and_active_pockets_oracle(self):
        tooth_16 = PeriodontalToothResponse(
            tooth_fdi=16,
            is_missing=False,
            is_implant=False,
            mobility_grade=1,
            furcation_grade=2,
            note=None,
            sites=[
                PeriodontalSiteResponse(
                    site_code="MB",
                    probing_depth_mm=5,
                    gingival_margin_mm=-2,
                    bleeding_on_probing=True,
                    suppuration=True,
                    plaque=True,
                    nic_mm=compute_nic_mm(5, -2),
                    is_active_pocket=True,
                ),
                PeriodontalSiteResponse(
                    site_code="B",
                    probing_depth_mm=4,
                    gingival_margin_mm=1,
                    bleeding_on_probing=True,
                    suppuration=False,
                    plaque=True,
                    nic_mm=compute_nic_mm(4, 1),
                    is_active_pocket=True,
                ),
                *[
                    PeriodontalSiteResponse(
                        site_code=code,
                        probing_depth_mm=2,
                        gingival_margin_mm=0,
                        bleeding_on_probing=False,
                        suppuration=False,
                        plaque=False,
                        nic_mm=2,
                        is_active_pocket=False,
                    )
                    for code in ("DB", "ML", "L", "DL")
                ],
            ],
        )
        tooth_17_missing = PeriodontalToothResponse(
            tooth_fdi=17,
            is_missing=True,
            is_implant=False,
            mobility_grade=None,
            furcation_grade=None,
            note=None,
            sites=[],
        )
        summary = summarize_periodontal_teeth([tooth_16, tooth_17_missing])
        self.assertEqual(summary.charted_teeth_count, 2)
        self.assertEqual(summary.missing_teeth_count, 1)
        self.assertEqual(summary.total_sites, 6)
        self.assertEqual(summary.bop_sites_count, 2)
        self.assertEqual(summary.bop_percent, Decimal("33.33"))
        self.assertEqual(summary.suppuration_sites_count, 1)
        self.assertEqual(summary.plaque_sites_count, 2)
        self.assertEqual(summary.pockets_ge_4mm_count, 2)
        self.assertEqual(summary.max_probing_depth_mm, 5)
        self.assertEqual(summary.max_nic_mm, 5)

    def test_domain_rejects_invalid_fdi_incomplete_sites_and_extra_fields(self):
        patient_id = uuid7()
        now = "2026-12-14T09:00:00Z"

        # Invalid FDI 56
        with self.assertRaises(ValidationError):
            RecordDentalPeriodontalChartPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "chartedAt": now,
                    "teeth": [{"toothFdi": 56, "sites": _six_sites()}],
                }
            )

        # Missing one site (only 5)
        with self.assertRaises(ValidationError):
            RecordDentalPeriodontalChartPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "chartedAt": now,
                    "teeth": [{"toothFdi": 16, "sites": _six_sites()[:5]}],
                }
            )

        # Out-of-range probing depth (16 > 15)
        with self.assertRaises(ValidationError):
            RecordDentalPeriodontalChartPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "chartedAt": now,
                    "teeth": [{"toothFdi": 16, "sites": _six_sites(probing=16)}],
                }
            )

        # Extra field rejected
        with self.assertRaises(ValidationError):
            RecordDentalPeriodontalChartPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "chartedAt": now,
                    "teeth": [{"toothFdi": 16, "sites": _six_sites()}],
                    "freeJson": {},
                }
            )

        # Compare requires two distinct charts
        same_id = str(uuid7())
        with self.assertRaises(ValidationError):
            DentalPeriodontalCompareQuery.model_validate(
                {
                    "baselineChartId": same_id,
                    "currentChartId": same_id,
                }
            )

    def test_longitudinal_comparison_oracle(self):
        patient_id = uuid7()
        t0 = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
        t1 = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)

        base_teeth = [
            PeriodontalToothResponse(
                tooth_fdi=16,
                is_missing=False,
                is_implant=False,
                mobility_grade=1,
                furcation_grade=1,
                note=None,
                sites=[
                    PeriodontalSiteResponse(
                        site_code=code,
                        probing_depth_mm=6 if code == "MB" else 3,
                        gingival_margin_mm=0,
                        bleeding_on_probing=(code == "MB"),
                        suppuration=False,
                        plaque=False,
                        nic_mm=6 if code == "MB" else 3,
                        is_active_pocket=(code == "MB"),
                    )
                    for code in PERIODONTAL_SITE_ORDER
                ],
            )
        ]
        curr_teeth = [
            PeriodontalToothResponse(
                tooth_fdi=16,
                is_missing=False,
                is_implant=False,
                mobility_grade=0,
                furcation_grade=1,
                note=None,
                sites=[
                    PeriodontalSiteResponse(
                        site_code=code,
                        probing_depth_mm=3,
                        gingival_margin_mm=0,
                        bleeding_on_probing=False,
                        suppuration=False,
                        plaque=False,
                        nic_mm=3,
                        is_active_pocket=False,
                    )
                    for code in PERIODONTAL_SITE_ORDER
                ],
            )
        ]
        baseline = DentalPeriodontalChartResponse(
            chart_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            charted_at=t0,
            notes=None,
            captured_at_local=None,
            teeth=base_teeth,
            summary=summarize_periodontal_teeth(base_teeth),
            record_status="valid",
            correction_reason=None,
            created_at=t0,
            updated_at=t0,
            version=1,
        )
        current = DentalPeriodontalChartResponse(
            chart_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            charted_at=t1,
            notes=None,
            captured_at_local=None,
            teeth=curr_teeth,
            summary=summarize_periodontal_teeth(curr_teeth),
            record_status="valid",
            correction_reason=None,
            created_at=t1,
            updated_at=t1,
            version=1,
        )

        diff = compare_periodontal_charts(baseline, current)
        self.assertEqual(diff.bop_percent_delta, Decimal("-16.67"))
        self.assertEqual(diff.pockets_ge_4mm_delta, -1)
        mb_delta = diff.teeth[0].site_deltas[0]
        self.assertEqual(mb_delta.site_code, "MB")
        self.assertEqual(mb_delta.probing_depth_delta_mm, -3)
        self.assertEqual(mb_delta.nic_delta_mm, -3)


class DentalPeriodontogram3BContractAndCaseTests(unittest.IsolatedAsyncioTestCase):
    def test_capabilities_policies_projections_and_route_order(self):
        actions = {
            "RecordDentalPeriodontalChart",
            "UpdateDentalPeriodontalChart",
            "InvalidateDentalPeriodontalChart",
        }
        self.assertTrue(
            actions.issubset(set(get_capabilities().value.operation_catalog))
        )
        policies = operation_policies()
        for action in actions:
            self.assertIn(action, policies)
            self.assertEqual(policies[action].sections, ("specialty_templates",))
        self.assertIn("dental_periodontal_chart", projection_audiences())
        self.assertIn("dental_periodontal_chart", PROJECTION_SCHEMAS)

        paths = [
            path for path in app.openapi()["paths"] if "periodontal-charts" in path
        ]
        compare_idx = next(
            i for i, p in enumerate(paths) if p.endswith("/periodontal-charts/compare")
        )
        detail_idx = next(
            i
            for i, p in enumerate(paths)
            if p.endswith("/periodontal-charts/{chart_id}")
        )
        self.assertLess(compare_idx, detail_idx)

    async def test_requires_specialty_templates_read_write(self):
        payload = RecordDentalPeriodontalChartPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "chartedAt": "2026-12-14T09:00:00Z",
                "teeth": [{"toothFdi": 16, "sites": _six_sites()}],
            }
        )
        res = await apply_dental_operation(
            SimpleNamespace(),
            _context("read"),
            "RecordDentalPeriodontalChart",
            uuid7(),
            0,
            payload,
            uuid7(),
        )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, AccessDenied)

    async def test_record_periodontal_chart_and_empty_patch(self):
        ctx = _context("read_write")
        patient_id = uuid7()
        chart_id = uuid7()
        now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
        payload = RecordDentalPeriodontalChartPayload.model_validate(
            {
                "patientId": str(patient_id),
                "chartedAt": "2026-12-14T09:30:00Z",
                "teeth": [
                    {
                        "toothFdi": 16,
                        "mobilityGrade": 1,
                        "sites": _six_sites(
                            probing=4, margin=-1, bop_codes={"MB", "B"}
                        ),
                    }
                ],
            }
        )

        persisted_teeth = []
        persisted_sites = []

        async def _add_teeth(_db, rows):
            persisted_teeth.extend(rows)

        async def _add_sites(_db, rows):
            persisted_sites.extend(rows)

        with (
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_charts.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_charts.add",
                AsyncMock(),
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_teeth.add_many",
                side_effect=_add_teeth,
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_sites.add_many",
                side_effect=_add_sites,
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_teeth.for_chart_version",
                AsyncMock(side_effect=lambda *_args: persisted_teeth),
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_sites.for_tooth_ids",
                AsyncMock(side_effect=lambda *_args: persisted_sites),
            ),
            patch(
                "src.api.specialties.application.periodontogram_cases.dao_periodontal_chart_histories.add",
                AsyncMock(),
            ),
        ):
            res = await apply_dental_operation(
                SimpleNamespace(),
                ctx,
                "RecordDentalPeriodontalChart",
                chart_id,
                0,
                payload,
                uuid7(),
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        assert isinstance(res.value.state, DentalPeriodontalChartResponse)
        self.assertEqual(res.value.state.summary.pockets_ge_4mm_count, 6)
        self.assertEqual(res.value.state.summary.bop_percent, Decimal("33.33"))
        self.assertEqual(res.value.state.teeth[0].sites[0].nic_mm, 3)

        with self.assertRaises(ValidationError):
            UpdateDentalPeriodontalChartPayload.model_validate({})


class DentalPeriodontogram3BMigrationTests(unittest.TestCase):
    def test_migration_and_tooth_tablename(self):
        self.assertEqual(
            DentalPeriodontalTooth.__tablename__, "dental_periodontal_teeth"
        )
        source = (
            ROOT / "migrations/versions/20261213_05_dental_periodontogram.py"
        ).read_text(encoding="utf-8")
        self.assertIn('revision: str = "20261213_05"', source)
        self.assertIn(
            'down_revision: str | Sequence[str] | None = "20261213_04"', source
        )
        self.assertIn("dental_periodontal_teeth", source)
        self.assertIn("dental_periodontal_sites", source)
        self.assertIn("gingival_margin_mm BETWEEN -10 AND 15", source)


if __name__ == "__main__":
    unittest.main()
