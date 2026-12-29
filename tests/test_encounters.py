import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.encounters.application.encounters_cases import (
    apply_encounter_operation,
    encounter_response,
)
from src.api.encounters.domain.encounters import (
    CreatePatientEncounterPayload,
    EncounterQuery,
    PatientEncounterResponse,
    UpdatePatientEncounterPayload,
)
from src.api.sync.application.capabilities_cases import get_capabilities
from src.core import Err, Ok
from src.core.utils.utils import Empty


class EncounterSchemaTests(unittest.TestCase):
    def test_reason_does_not_require_appointment_or_service(self):
        payload = CreatePatientEncounterPayload.model_validate(
            {
                "patientId": str(uuid7()),
                "attendingProfessionalId": str(uuid7()),
                "reason": "PRIV-E06-MOTIVO",
            }
        )
        self.assertIsNone(payload.appointment_id)
        self.assertIsNone(payload.occurred_at)
        self.assertNotIn("serviceId", type(payload).model_fields)

    def test_patch_preserves_absence_and_rejects_empty_or_null_time(self):
        patch = UpdatePatientEncounterPayload.model_validate({"reason": "Corrected"})
        self.assertEqual(patch.model_dump(exclude_unset=True), {"reason": "Corrected"})
        for payload in ({}, {"occurredAt": None}):
            with self.assertRaises(ValidationError):
                UpdatePatientEncounterPayload.model_validate(payload)

    def test_query_uses_camel_case_and_ordered_range(self):
        query = EncounterQuery.model_validate(
            {
                "from": "2026-11-01T04:00:00Z",
                "until": "2026-11-02T04:00:00Z",
            }
        )
        self.assertIsNotNone(query.from_)
        with self.assertRaises(ValidationError):
            EncounterQuery.model_validate(
                {
                    "from": "2026-11-02T04:00:00Z",
                    "until": "2026-11-01T04:00:00Z",
                }
            )

    def test_encounter_actions_are_offline_capabilities(self):
        capabilities = get_capabilities().value
        for action in (
            "CreatePatientEncounter",
            "UpdatePatientEncounter",
            "InvalidatePatientEncounter",
        ):
            self.assertIn(action, capabilities.operation_catalog)
            self.assertNotIn(action, capabilities.online_only_actions)

    def test_encounter_kind_orthogonality_and_ice_socrates_validation(self):
        base = {
            "patientId": str(uuid7()),
            "attendingProfessionalId": str(uuid7()),
        }
        default_payload = CreatePatientEncounterPayload.model_validate(base)
        self.assertEqual(default_payload.encounter_kind, "general")
        for kind in ("general", "well_child", "morbidity"):
            payload = CreatePatientEncounterPayload.model_validate(
                {**base, "encounterKind": kind}
            )
            self.assertEqual(payload.encounter_kind, kind)
        with self.assertRaises(ValidationError):
            CreatePatientEncounterPayload.model_validate(
                {**base, "encounterKind": "adolescent_confidential"}
            )
        with self.assertRaises(ValidationError):
            UpdatePatientEncounterPayload.model_validate({"encounterKind": None})
        for field in (
            "iceIdeas",
            "iceConcerns",
            "iceExpectations",
            "whyNowNote",
            "socratesSummary",
        ):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                CreatePatientEncounterPayload.model_validate({**base, field: "   "})
            cleared = UpdatePatientEncounterPayload.model_validate({field: None})
            self.assertIn(field, cleared.model_dump(by_alias=True, exclude_unset=True))


class EncounterPediatricUseCaseTests(unittest.IsolatedAsyncioTestCase):
    def _context(self) -> SimpleNamespace:
        return SimpleNamespace(
            account=SimpleNamespace(
                id=uuid7(), status="active", time_zone="America/Caracas"
            ),
            actor=SimpleNamespace(user_id=uuid7()),
            clinical_permissions=SimpleNamespace(encounters="read_write"),
        )

    def test_legacy_null_encounter_kind_defaults_to_general(self):
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        legacy = SimpleNamespace(
            id=uuid7(),
            patient_id=uuid7(),
            appointment_id=None,
            attending_professional_id=uuid7(),
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Control",
            reason_source_type="related_person",
            history_present_illness=None,
            findings=None,
            assessment=None,
            indications=None,
            encounter_kind=None,
            informant_contact_id=None,
            ice_ideas=None,
            ice_concerns=None,
            ice_expectations=None,
            why_now_note=None,
            socrates_summary=None,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        self.assertEqual(encounter_response(legacy).encounter_kind, "general")

    async def test_create_with_same_account_informant_and_reject_cross_account(self):
        ctx = self._context()
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        patient_id = uuid7()
        prof_id = uuid7()
        contact_id = uuid7()
        encounter_id = uuid7()
        payload = CreatePatientEncounterPayload.model_validate(
            {
                "patientId": str(patient_id),
                "attendingProfessionalId": str(prof_id),
                "encounterKind": "well_child",
                "informantContactId": str(contact_id),
                "iceIdeas": "Cree que es viral",
                "iceConcerns": "Fiebre nocturna",
                "iceExpectations": "Orientación preventiva",
                "whyNowNote": "Tercer día de evolución",
                "socratesSummary": "Inicio gradual, sin disnea",
            }
        )
        history_mock = AsyncMock()
        with (
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_appointment",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_participants",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_informant",
                AsyncMock(return_value=False),
            ),
        ):
            rejected = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientEncounter",
                encounter_id,
                0,
                payload,
                uuid7(),
                None,
            )
        self.assertIsInstance(rejected, Err)
        assert isinstance(rejected, Err)
        self.assertIsInstance(rejected.error, AccountObjectNotFound)

        with (
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.lock_clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_appointment",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_participants",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.encounter_informant",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.clinical_server_time",
                AsyncMock(return_value=now),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.add",
                AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounter_histories.add",
                history_mock,
            ),
            patch(
                "src.api.encounters.application.encounters_cases.project_encounter",
                AsyncMock(),
            ),
        ):
            created = await apply_encounter_operation(
                SimpleNamespace(),
                ctx,
                "CreatePatientEncounter",
                encounter_id,
                0,
                payload,
                uuid7(),
                None,
            )
        self.assertIsInstance(created, Ok)
        assert isinstance(created, Ok)
        assert isinstance(created.value.state, PatientEncounterResponse)
        self.assertEqual(created.value.state.encounter_kind, "well_child")
        self.assertEqual(created.value.state.informant_contact_id, contact_id)
        dumped = created.value.state.model_dump(mode="json", by_alias=True)
        self.assertEqual(dumped["iceIdeas"], "Cree que es viral")
        self.assertEqual(dumped["socratesSummary"], "Inicio gradual, sin disnea")
        history_mock.assert_awaited_once()

    async def test_is_adolescent_confidential_module_and_owner_guards(self):
        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.errors import AccessDenied
        from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
        from src.api.encounters.application.encounters_cases import (
            read_encounter_history,
            read_encounters,
            read_last_visit,
        )
        from src.api.sync.application.operations_cases import _operation_fingerprint
        from src.api.sync.domain.operations import OperationEnvelope

        patient_id = uuid7()
        encounter_id = uuid7()
        payload = CreatePatientEncounterPayload.model_validate(
            {
                "patientId": str(patient_id),
                "attendingProfessionalId": str(uuid7()),
                "encounterKind": "well_child",
                "isAdolescentConfidential": True,
                "reason": "Control adolescente privado",
            }
        )
        self.assertEqual(payload.encounter_kind, "well_child")
        self.assertTrue(payload.is_adolescent_confidential)
        with self.assertRaises(ValidationError):
            UpdatePatientEncounterPayload.model_validate(
                {"isAdolescentConfidential": None}
            )

        # Module disabled -> SPECIALTY_MODULE_DISABLED
        no_mod_ctx = SimpleNamespace(
            account=SimpleNamespace(
                id=uuid7(),
                status="active",
                time_zone="America/Caracas",
                enabled_specialty_modules=["pediatrics"],
            ),
            actor=SimpleNamespace(user_id=uuid7()),
            owner=True,
            clinical_permissions=SimpleNamespace(encounters="read_write"),
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=Empty),
        ):
            disabled_res = await apply_encounter_operation(
                SimpleNamespace(),
                no_mod_ctx,
                "CreatePatientEncounter",
                encounter_id,
                0,
                payload,
                uuid7(),
                None,
            )
        self.assertIsInstance(disabled_res, Err)
        assert isinstance(disabled_res, Err)
        self.assertIsInstance(disabled_res.error, AccountRuleError)
        assert isinstance(disabled_res.error, AccountRuleError)
        self.assertEqual(disabled_res.error.code, "SPECIALTY_MODULE_DISABLED")

        # Assistant with module enabled -> AccessDenied
        asst_ctx = SimpleNamespace(
            account=SimpleNamespace(
                id=uuid7(),
                status="active",
                time_zone="America/Caracas",
                enabled_specialty_modules=["pediatrics", "adolescent_medicine"],
            ),
            actor=SimpleNamespace(user_id=uuid7()),
            owner=False,
            clinical_permissions=SimpleNamespace(encounters="read_write"),
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            AsyncMock(return_value=Empty),
        ):
            asst_res = await apply_encounter_operation(
                SimpleNamespace(),
                asst_ctx,
                "CreatePatientEncounter",
                encounter_id,
                0,
                payload,
                uuid7(),
                None,
            )
        self.assertIsInstance(asst_res, Err)
        assert isinstance(asst_res, Err)
        self.assertIsInstance(asst_res.error, AccessDenied)

        # Direct read & history denied for assistant; list & last_visit pass include_confidential=False
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        conf_row = SimpleNamespace(
            id=encounter_id, patient_id=patient_id, is_adolescent_confidential=True
        )
        page_mock = AsyncMock(return_value=([], 0))
        latest_mock = AsyncMock(return_value=Empty)
        with (
            patch(
                "src.api.encounters.application.encounters_cases.transaction", fake_tx
            ),
            patch(
                "src.api.encounters.application.encounters_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(asst_ctx)),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                AsyncMock(return_value=conf_row),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.page",
                page_mock,
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.latest_valid",
                latest_mock,
            ),
            patch(
                "src.api.encounters.application.encounters_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            read_res = await read_encounters(
                SimpleNamespace(),
                "tok",
                asst_ctx.account.id,
                patient_id,
                EncounterQuery(),
                encounter_id,
            )
            assert isinstance(read_res, Err)
            self.assertIsInstance(read_res.error, AccessDenied)
            hist_res = await read_encounter_history(
                SimpleNamespace(),
                "tok",
                asst_ctx.account.id,
                patient_id,
                encounter_id,
                ClinicalHistoryQuery(),
            )
            assert isinstance(hist_res, Err)
            self.assertIsInstance(hist_res.error, AccessDenied)
            await read_encounters(
                SimpleNamespace(),
                "tok",
                asst_ctx.account.id,
                patient_id,
                EncounterQuery(),
            )
            await read_last_visit(
                SimpleNamespace(), "tok", asst_ctx.account.id, patient_id
            )
        assert page_mock.await_args is not None
        self.assertIs(page_mock.await_args.kwargs["include_confidential"], False)
        assert latest_mock.await_args is not None
        self.assertIs(latest_mock.await_args.kwargs["include_confidential"], False)

        # Legacy idempotency fingerprint ignores default isAdolescentConfidential=False
        op_id = uuid7()
        prof_id = uuid7()
        env_base = {
            "operationId": str(op_id),
            "contractVersion": 1,
            "action": "CreatePatientEncounter",
            "entityKey": str(encounter_id),
            "expectedVersion": 0,
        }
        p_leg = CreatePatientEncounterPayload.model_validate(
            {"patientId": str(patient_id), "attendingProfessionalId": str(prof_id)}
        )
        p_def = CreatePatientEncounterPayload.model_validate(
            {
                "patientId": str(patient_id),
                "attendingProfessionalId": str(prof_id),
                "isAdolescentConfidential": False,
            }
        )
        self.assertEqual(
            _operation_fingerprint(
                OperationEnvelope.model_validate(
                    {
                        **env_base,
                        "payload": {
                            "patientId": str(patient_id),
                            "attendingProfessionalId": str(prof_id),
                        },
                    }
                ),
                p_leg,
            ),
            _operation_fingerprint(
                OperationEnvelope.model_validate(
                    {
                        **env_base,
                        "payload": {
                            "patientId": str(patient_id),
                            "attendingProfessionalId": str(prof_id),
                            "isAdolescentConfidential": False,
                        },
                    }
                ),
                p_def,
            ),
        )


if __name__ == "__main__":
    unittest.main()
