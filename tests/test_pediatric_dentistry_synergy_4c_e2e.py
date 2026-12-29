import ast
import os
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
from src.api.appointments.application.appointments_cases import (
    read_appointment_clinical_context,
)
from src.api.appointments.domain.appointments import (
    resolve_recommended_clinical_module,
)
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.domain.immunization_rules import ImmunizationRecordInput
from src.api.specialties.application.synergy_cases import (
    read_clinical_follow_up_suggestions,
)
from src.api.specialties.domain.local_anesthetic_ceiling import (
    evaluate_dental_anesthetic_ceiling,
)
from src.api.specialties.domain.odontogram import RecordDentalFindingPayload
from src.api.specialties.domain.pediatric_preventive import (
    RecordPediatricDentalPreventivePayload,
)
from src.api.specialties.domain.synergy import (
    LabOrderFollowUpInput,
    PreventiveFollowUpInput,
    ProvisionalPlanFollowUpInput,
    evaluate_clinical_follow_up_suggestions,
)
from src.application import app
from src.core import Err, Ok

ROOT = Path(__file__).resolve().parents[1]

_NEUTRAL_LABELS = {
    "Control pediátrico sugerido",
    "Refuerzo de vacunación",
    "Prueba o cementado dental",
    "Control de provisional dental",
    "Control preventivo odontopediátrico",
}


@asynccontextmanager
async def _noop_tx(_db):
    yield


def _context(
    *,
    specialty_templates: str = "read",
    encounters: str = "read",
    immunizations: str = "read",
    care_plans: str = "read",
    modules: list[str] | None = None,
):
    return SimpleNamespace(
        account=SimpleNamespace(
            id=uuid7(),
            status="active",
            time_zone="America/Caracas",
            enabled_specialty_modules=modules or ["pediatric_dentistry"],
        ),
        actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
        clinical_permissions=ClinicalPermissions(
            clinical_profile="none",
            conditions="none",
            allergies="none",
            encounters=encounters,
            notes="none",
            measurements="none",
            immunizations=immunizations,
            antecedents="none",
            declared_medications="none",
            care_plans=care_plans,
            diagnostic_reports="none",
            specialty_templates=specialty_templates,
        ),
    )


class PediatricDentistrySynergy4CTests(unittest.TestCase):
    def test_follow_up_suggestions_all_sources_sorting_and_neutral_labels(self):
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 15, 0, tzinfo=UTC)
        today = date(2026, 12, 15)
        lab_id = uuid7()
        plan_id = uuid7()
        prev_id = uuid7()

        result = evaluate_clinical_follow_up_suggestions(
            patient_id=patient_id,
            evaluated_at=now,
            today=today,
            birth_date=date(2019, 6, 1),  # 7 years old
            enabled_specialty_modules=["pediatric_dentistry"],
            missing_read_sections=[],
            last_encounter_date=date(
                2025, 11, 1
            ),  # > 365d -> overdue pediatric control
            immunization_records=[
                ImmunizationRecordInput(
                    immunization_id=str(uuid7()),
                    vaccine_name="Pentavalente",
                    cvx_code="110",
                    occurrence_date="2020-01-10",
                )
            ],
            lab_orders=[
                LabOrderFollowUpInput(
                    order_id=lab_id,
                    promised_date="2026-12-20",
                    order_status="sent_to_lab",
                    clinical_stage="structure_try_in",
                ),
                LabOrderFollowUpInput(
                    order_id=uuid7(),
                    promised_date="2026-12-10",
                    order_status="cemented",
                    clinical_stage="final_cementation",
                ),
            ],
            provisional_plans=[
                ProvisionalPlanFollowUpInput(
                    plan_id=plan_id,
                    provisional_due_date="2026-12-12",
                    title="Corona provisional 55",
                )
            ],
            preventive_records=[
                PreventiveFollowUpInput(
                    record_id=prev_id,
                    fluoride_next_due_date="2027-03-15",
                    caries_risk_level="high",
                )
            ],
        )

        kinds = {item.source_kind for item in result.suggestions}
        self.assertEqual(
            kinds,
            {
                "pediatric_control",
                "immunization_next_dose",
                "dental_lab_order",
                "dental_provisional",
                "fluoride_varnish",
            },
        )
        # Sorted overdue -> upcoming -> routine
        ranks = [
            {"overdue": 0, "upcoming": 1, "routine": 2}[s.urgency]
            for s in result.suggestions
        ]
        self.assertEqual(ranks, sorted(ranks))

        # Neutral labels must stay strictly inside closed non-clinical set
        for suggestion in result.suggestions:
            self.assertIn(suggestion.neutral_booking_label, _NEUTRAL_LABELS)
            self.assertNotIn("Corona provisional", suggestion.neutral_booking_label)
            self.assertNotIn("Pentavalente", suggestion.neutral_booking_label)
            self.assertNotIn("55", suggestion.neutral_booking_label)

    def test_recommended_clinical_module_matrix(self):
        self.assertEqual(
            resolve_recommended_clinical_module(["pediatric_dentistry"], True),
            "pediatric_dentistry",
        )
        self.assertEqual(
            resolve_recommended_clinical_module(["pediatrics", "dentistry"], True),
            "pediatric_dentistry",
        )
        self.assertEqual(
            resolve_recommended_clinical_module(["pediatrics", "dentistry"], False),
            "dentistry",
        )
        self.assertEqual(
            resolve_recommended_clinical_module(["pediatrics"], True),
            "pediatrics",
        )
        self.assertEqual(
            resolve_recommended_clinical_module(["pediatrics"], False),
            "general",
        )
        self.assertEqual(
            resolve_recommended_clinical_module(["dentistry"], True),
            "dentistry",
        )
        self.assertEqual(
            resolve_recommended_clinical_module([], True),
            "general",
        )

    def test_scenario_6_consultorio_7yo_mixed_dentition_aapd_and_synergy(self):
        # Escenario 6: niño 7 años (22 kg), dentición mixta, tope AAPD, preventivo + sugerencia editable
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 16, 0, tzinfo=UTC)

        # Mixed dentition: 55 (primary), 16 & 11 (permanent) valid; 56 rejected
        for tooth in (55, 16, 11):
            finding = RecordDentalFindingPayload(
                patient_id=patient_id,
                tooth_fdi=tooth,
                surface="oclusal" if tooth != 11 else "vestibular",
                finding_kind="caries" if tooth == 55 else "healthy",
                layer="active_finding",
            )
            self.assertEqual(finding.tooth_fdi, tooth)
        with self.assertRaises(ValidationError):
            RecordDentalFindingPayload(
                patient_id=patient_id,
                tooth_fdi=56,
                finding_kind="caries",
            )

        # AAPD ceiling for 22 kg, 7 years old
        ceiling = evaluate_dental_anesthetic_ceiling(
            patient_id=patient_id,
            evaluated_at=now,
            latest_weight_kg=Decimal(22),
            latest_weight_measured_at=now - timedelta(days=3),
            patient_age_years=7,
            missing_read_sections=[],
        )
        agents = {a.agent_code: a for a in ceiling.agents}
        self.assertEqual(agents["lidocaine_2"].effective_max_mg, Decimal("96.80"))
        self.assertEqual(agents["lidocaine_2"].max_cartridges_exact, Decimal("2.68"))
        self.assertEqual(
            agents["lidocaine_2"].max_cartridges_safe_floor, Decimal("2.50")
        )
        self.assertIsNone(agents["articaine_4"].age_precaution)
        self.assertIsNotNone(agents["bupivacaine_0_5"].age_precaution)

        # Preventive protocol
        prev = RecordPediatricDentalPreventivePayload(
            patient_id=patient_id,
            recorded_at=now,
            caries_risk_level="high",
            fluoride_varnish_applied=True,
            fluoride_varnish_product="NaF 5%",
            fluoride_next_due_date="2027-03-15",
            sealant_teeth_fdi=[16, 26],
            eruption_stage="mixed",
            erupting_teeth_fdi=[16, 46],
            exfoliating_teeth_fdi=[51, 61],
            hygiene_guidance_given=True,
            diet_counseling_given=True,
            age_guidance_band="6_12y",
        )
        self.assertEqual(prev.eruption_stage, "mixed")

        # Synergy suggestion emitted without automatic appointment creation
        synergy = evaluate_clinical_follow_up_suggestions(
            patient_id=patient_id,
            evaluated_at=now,
            today=now.date(),
            birth_date=date(2019, 6, 1),
            enabled_specialty_modules=["pediatric_dentistry"],
            missing_read_sections=[],
            preventive_records=[
                PreventiveFollowUpInput(
                    record_id=uuid7(),
                    fluoride_next_due_date=prev.fluoride_next_due_date,
                    caries_risk_level=prev.caries_risk_level,
                )
            ],
        )
        self.assertTrue(
            any(s.source_kind == "fluoride_varnish" for s in synergy.suggestions)
        )

    def test_privacy_and_hub_isolation(self):
        spec = app.openapi()
        phase4_op_ids = {
            "evaluateDentalAnestheticCeiling",
            "listPatientPediatricDentalPreventive",
            "getPatientPediatricDentalPreventive",
            "listPatientPediatricDentalPreventiveHistory",
            "listPatientClinicalFollowUpSuggestions",
            "getAppointmentClinicalContext",
        }
        found_paths: dict[str, str] = {}
        for path, path_item in spec["paths"].items():
            for method, op in path_item.items():
                if isinstance(op, dict) and op.get("operationId") in phase4_op_ids:
                    found_paths[op["operationId"]] = path
                    self.assertTrue(
                        path.startswith("/v1/accounts/{account_id}/"),
                        f"Non-account path exposed: {method} {path}",
                    )
                    self.assertNotIn("/public/", path)
                    self.assertNotIn("/patient/", path)
        self.assertEqual(set(found_paths), phase4_op_ids)

        for rel in (
            "src/api/specialties/domain/synergy.py",
            "src/api/specialties/application/synergy_cases.py",
        ):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn("billing", node.module)
                    self.assertNotIn("vademecum", node.module)
                    self.assertNotIn("appointments", node.module)


class PediatricDentistrySynergy4CCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_suggestions_require_at_least_one_clinical_read_and_degrade(self):
        account_id = uuid7()
        patient_id = uuid7()
        now = datetime(2026, 12, 15, 16, 0, tzinfo=UTC)

        no_access = _context(
            specialty_templates="none",
            encounters="none",
            immunizations="none",
            care_plans="none",
        )
        with (
            patch(
                "src.api.specialties.application.synergy_cases.transaction",
                side_effect=_noop_tx,
            ),
            patch(
                "src.api.specialties.application.synergy_cases.authenticate",
                new=AsyncMock(
                    return_value=Ok(SimpleNamespace(user_id=no_access.actor.user_id))
                ),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.account_context",
                new=AsyncMock(return_value=Ok(no_access)),
            ),
        ):
            denied = await read_clinical_follow_up_suggestions(
                object(), "tok", account_id, patient_id
            )
            self.assertIsInstance(denied, Err)
            assert isinstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

        partial = _context(
            specialty_templates="read",
            encounters="none",
            immunizations="none",
            care_plans="none",
        )
        patient = SimpleNamespace(birth_date=date(2019, 6, 1))
        with (
            patch(
                "src.api.specialties.application.synergy_cases.transaction",
                side_effect=_noop_tx,
            ),
            patch(
                "src.api.specialties.application.synergy_cases.authenticate",
                new=AsyncMock(
                    return_value=Ok(SimpleNamespace(user_id=partial.actor.user_id))
                ),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.account_context",
                new=AsyncMock(return_value=Ok(partial)),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.clinical_patient",
                new=AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.dao_dental_lab_orders.page",
                new=AsyncMock(return_value=([], 0)),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.dao_pediatric_dental_preventive.page",
                new=AsyncMock(
                    return_value=(
                        [
                            SimpleNamespace(
                                id=uuid7(),
                                fluoride_next_due_date="2027-01-10",
                                caries_risk_level="moderate",
                            )
                        ],
                        1,
                    )
                ),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.clinical_today",
                new=AsyncMock(return_value=now.date()),
            ),
            patch(
                "src.api.specialties.application.synergy_cases.record_clinical_read",
                new=AsyncMock(),
            ),
        ):
            res = await read_clinical_follow_up_suggestions(
                object(), "tok", account_id, patient_id
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(
                res.value.missing_read_sections,
                ["encounters", "immunizations", "care_plans"],
            )
            self.assertEqual(len(res.value.suggestions), 1)
            self.assertEqual(res.value.suggestions[0].source_kind, "fluoride_varnish")

    async def test_appointment_clinical_context_reads_without_history_writes(self):
        ctx = _context(modules=["pediatric_dentistry"])
        appt_id = uuid7()
        patient_id = uuid7()
        service_id = uuid7()
        appt_row = SimpleNamespace(
            id=appt_id,
            patient_id=patient_id,
            service_id=service_id,
            service_name_snapshot="Odontopediatría primera vez",
        )
        history_append_mock = AsyncMock()
        with (
            patch(
                "src.api.appointments.application.appointments_cases.transaction",
                side_effect=_noop_tx,
            ),
            patch(
                "src.api.appointments.application.appointments_cases.authenticate",
                new=AsyncMock(
                    return_value=Ok(SimpleNamespace(user_id=ctx.actor.user_id))
                ),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.account_context",
                new=AsyncMock(return_value=Ok(ctx)),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.dao_appointments.get_by",
                new=AsyncMock(return_value=appt_row),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.clinical_patient",
                new=AsyncMock(
                    return_value=SimpleNamespace(birth_date=date(2019, 6, 1))
                ),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.clinical_today",
                new=AsyncMock(return_value=date(2026, 12, 15)),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.dao_histories.append",
                history_append_mock,
            ),
        ):
            res = await read_appointment_clinical_context(
                object(), "tok", ctx.account.id, appt_id
            )
            self.assertIsInstance(res, Ok)
            assert isinstance(res, Ok)
            self.assertEqual(res.value.recommended_module, "pediatric_dentistry")
            self.assertIs(res.value.is_pediatric_patient, True)
            self.assertEqual(res.value.service_name, "Odontopediatría primera vez")
            history_append_mock.assert_not_awaited()

    def test_adult_no_vaccine_suggestions_and_latest_only_fluoride(self):
        from src.api.specialties.domain.synergy import (
            PreventiveFollowUpInput,
            evaluate_clinical_follow_up_suggestions,
        )

        today = date(2026, 12, 15)
        now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
        adult = evaluate_clinical_follow_up_suggestions(
            patient_id=uuid7(),
            evaluated_at=now,
            today=today,
            birth_date=date(1990, 5, 1),
            enabled_specialty_modules=["pediatrics", "pediatric_dentistry"],
            missing_read_sections=[],
            last_encounter_date=date(2025, 11, 1),
            immunization_records=[],
            lab_orders=[],
            provisional_plans=[],
            preventive_records=[
                PreventiveFollowUpInput(
                    record_id=uuid7(),
                    caries_risk_level="low",
                    fluoride_next_due_date=None,
                ),
                PreventiveFollowUpInput(
                    record_id=uuid7(),
                    caries_risk_level="high",
                    fluoride_next_due_date="2026-12-20",
                ),
            ],
        )
        self.assertEqual(adult.suggestions, [])

    async def test_valid_provisional_care_plans_excludes_closed_and_cancelled(self):
        from src.api.care_plans.application.plan_cases import (
            valid_provisional_care_plans_for_patient,
        )

        patient_id = uuid7()
        rows = [
            SimpleNamespace(
                id=uuid7(),
                patient_id=patient_id,
                title="Provisional activo",
                clinical_lifecycle_status="in_progress_provisional",
                provisional_due_date="2026-12-20",
                plan_status="active",
                record_status="valid",
            ),
            SimpleNamespace(
                id=uuid7(),
                patient_id=patient_id,
                title="Provisional cerrado",
                clinical_lifecycle_status="in_progress_provisional",
                provisional_due_date="2026-12-10",
                plan_status="closed",
                record_status="valid",
            ),
            SimpleNamespace(
                id=uuid7(),
                patient_id=patient_id,
                title="Provisional anulado",
                clinical_lifecycle_status="in_progress_provisional",
                provisional_due_date="2026-12-10",
                plan_status="active",
                record_status="entered-in-error",
            ),
        ]
        with patch(
            "src.api.care_plans.application.plan_cases.dao_care_plans.valid_provisionals_for_patient",
            AsyncMock(return_value=rows),
        ):
            valid = await valid_provisional_care_plans_for_patient(
                SimpleNamespace(), uuid7(), patient_id
            )
        self.assertEqual([r.title for r in valid], ["Provisional activo"])

    def test_synergy_uses_ve_pai_svpp_schedule_profile(self):
        from src.api.clinical_records.domain.immunization_rules import (
            ImmunizationRecordInput,
        )
        from src.api.specialties.domain.synergy import (
            evaluate_clinical_follow_up_suggestions,
        )

        res = evaluate_clinical_follow_up_suggestions(
            patient_id=uuid7(),
            evaluated_at=datetime(2026, 6, 1, 12, 0, tzinfo=UTC),
            today=date(2026, 6, 1),
            birth_date=date(2026, 1, 1),
            enabled_specialty_modules=["pediatrics"],
            missing_read_sections=[],
            last_encounter_date=date(2026, 5, 1),
            immunization_records=[
                ImmunizationRecordInput(
                    immunization_id="p1",
                    vaccine_name="Pentavalente",
                    cvx_code="198",
                    occurrence_date="2026-03-05",
                )
            ],
            lab_orders=[],
            provisional_plans=[],
            preventive_records=[],
            schedule_profile="ve_pai_svpp",
        )
        keys = {s.suggestion_key for s in res.suggestions}
        self.assertIn("immunization:polio", keys)
        self.assertIn("immunization:dtap_hib", keys)
