import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import AccountContext, ClinicalPermissions
from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_records.domain.conditions import (
    CreatePatientConditionPayload,
    UpdatePatientConditionPayload,
)
from src.api.encounters.application.diagnoses_cases import (
    apply_encounter_diagnosis_operation,
)
from src.api.encounters.application.encounters_cases import apply_encounter_operation
from src.api.encounters.domain.diagnoses import (
    AddEncounterDiagnosisPayload,
    EncounterDiagnosisResponse,
    InvalidateEncounterDiagnosisPayload,
    UpdateEncounterDiagnosisPayload,
)
from src.api.encounters.domain.encounters import UpdatePatientEncounterPayload
from src.api.encounters.repository.models import ClinicalEncounter, EncounterDiagnosis
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.domain.operations import OperationEnvelope
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _ctx(
    *,
    owner: bool = True,
    encounters: str = "read_write",
    conditions: str = "read_write",
    modules=None,
    account=None,
):
    return AccountContext(
        actor=AuthenticatedActor(user_id=uuid7(), device_id=uuid7(), token_id=uuid7()),
        account=account
        or SimpleNamespace(
            id=uuid7(),
            time_zone="America/Caracas",
            status="active",
            enabled_specialty_modules=modules or [],
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(
            encounters=encounters,
            conditions=conditions,
        ),
    )


class EncountersDiagnosesTests(unittest.IsolatedAsyncioTestCase):
    def test_condition_optional_icd10_validation_and_free_text(self):
        patient_id = uuid7()

        free = CreatePatientConditionPayload.model_validate(
            {"patientId": str(patient_id), "name": "Cefalea tensional crónica"}
        )
        self.assertIsNone(free.icd10_code)
        self.assertIsNone(free.icd10_display)

        coded = CreatePatientConditionPayload.model_validate(
            {
                "patientId": str(patient_id),
                "name": "Hipertensión arterial",
                "icd10Code": "i10",
            }
        )
        self.assertEqual(coded.icd10_code, "I10")
        self.assertIsNotNone(coded.icd10_display)

        for bad in (
            {"patientId": str(patient_id), "name": "Test", "icd10Code": "I10.123"},
            {"patientId": str(patient_id), "name": "Test", "icd10Code": "Z999999"},
            {
                "patientId": str(patient_id),
                "name": "Test",
                "icd10Display": "Sin código",
            },
        ):
            with self.assertRaises(ValidationError):
                CreatePatientConditionPayload.model_validate(bad)

        clear_patch = UpdatePatientConditionPayload.model_validate({"icd10Code": None})
        self.assertIn("icd10_code", clear_patch.model_fields_set)
        self.assertIsNone(clear_patch.icd10_code)

        with self.assertRaises(ValidationError):
            UpdatePatientConditionPayload.model_validate(
                {"icd10Code": None, "icd10Display": "Inválido"}
            )

    def test_capabilities_and_operation_envelopes_for_encounter_diagnoses(self):
        caps = get_capabilities().value
        for action in (
            "AddEncounterDiagnosis",
            "UpdateEncounterDiagnosis",
            "InvalidateEncounterDiagnosis",
        ):
            self.assertIn(action, caps.operation_catalog)
            self.assertNotIn(action, caps.online_only_actions)

        env = OperationEnvelope.model_validate(
            {
                "operationId": str(uuid7()),
                "contractVersion": 1,
                "action": "AddEncounterDiagnosis",
                "entityKey": str(uuid7()),
                "expectedVersion": 0,
                "payload": {
                    "patientId": str(uuid7()),
                    "encounterId": str(uuid7()),
                    "label": "Faringitis aguda",
                    "icd10Code": "J02.9",
                    "diagnosisRole": "primary",
                },
            }
        )
        validated = env.validated_payload()
        self.assertIsInstance(validated, AddEncounterDiagnosisPayload)
        assert isinstance(validated, AddEncounterDiagnosisPayload)
        self.assertEqual(validated.icd10_code, "J02.9")
        self.assertIn("FARINGITIS", (validated.icd10_display or "").upper())

    async def test_encounter_diagnosis_lifecycle_and_confidentiality(self):
        ctx = _ctx(owner=True)
        assistant_ctx = _ctx(owner=False, encounters="read_write", account=ctx.account)
        patient_id = uuid7()
        encounter_id = uuid7()
        diag_id = uuid7()
        cond_id = uuid7()
        now = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)

        encounter = ClinicalEncounter(
            id=encounter_id,
            account_id=ctx.account.id,
            patient_id=patient_id,
            appointment_id=None,
            attending_professional_id=uuid7(),
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Control",
            reason_source_type="patient",
            history_present_illness=None,
            findings=None,
            assessment=None,
            indications=None,
            encounter_kind="general",
            informant_contact_id=None,
            ice_ideas=None,
            ice_concerns=None,
            ice_expectations=None,
            why_now_note=None,
            socrates_summary=None,
            is_adolescent_confidential=False,
            record_status="valid",
            correction_reason=None,
            created_by_user_id=ctx.actor.user_id,
            updated_by_user_id=ctx.actor.user_id,
            date_added=now,
            date_updated=now,
            version=1,
        )

        stored: dict[object, EncounterDiagnosis] = {}
        histories: list[object] = []
        timeline_calls: list[dict[str, object]] = []

        async def fake_get_diag(db, *, where, **kwargs):
            return stored.get(where["id"], Empty)

        async def fake_add_diag(db, row):
            stored[row.id] = row
            return row

        async def fake_add_hist(db, row):
            histories.append(row)
            return row

        async def fake_project(db, account_id, diagnosis, *, occurred_at):
            timeline_calls.append(
                {"id": diagnosis.diagnosis_id, "occurred_at": occurred_at}
            )

        fake_db = object()
        with (
            patch(
                "src.api.encounters.application.diagnoses_cases.dao_encounter_diagnoses.get_by",
                side_effect=fake_get_diag,
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.dao_encounter_diagnoses.add",
                side_effect=fake_add_diag,
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.dao_encounter_diagnoses.flush",
                new=AsyncMock(),
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.dao_encounter_diagnosis_histories.add",
                side_effect=fake_add_hist,
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.dao_encounters.get_by",
                new=AsyncMock(return_value=encounter),
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.lock_clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.condition_belongs_to_patient",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.encounters.application.diagnoses_cases.project_encounter_diagnosis",
                side_effect=fake_project,
            ),
        ):
            add_res = await apply_encounter_diagnosis_operation(
                fake_db,
                ctx,
                "AddEncounterDiagnosis",
                diag_id,
                0,
                AddEncounterDiagnosisPayload.model_validate(
                    {
                        "patientId": str(patient_id),
                        "encounterId": str(encounter_id),
                        "conditionId": str(cond_id),
                        "icd10Code": "I10",
                        "label": "Hipertensión esencial",
                        "diagnosisRole": "primary",
                    }
                ),
                uuid7(),
            )
            self.assertIsInstance(add_res, Ok)
            assert isinstance(add_res, Ok)
            assert isinstance(add_res.value.state, EncounterDiagnosisResponse)
            self.assertEqual(add_res.value.version, 1)
            self.assertEqual(add_res.value.changes[0].audience, "clinical_encounters")
            self.assertEqual(add_res.value.state.icd10_code, "I10")
            self.assertEqual(len(histories), 1)
            self.assertEqual(len(timeline_calls), 1)

            upd_res = await apply_encounter_diagnosis_operation(
                fake_db,
                ctx,
                "UpdateEncounterDiagnosis",
                diag_id,
                1,
                UpdateEncounterDiagnosisPayload.model_validate(
                    {"diagnosisRole": "secondary", "icd10Code": "E11.9"}
                ),
                uuid7(),
            )
            self.assertIsInstance(upd_res, Ok)
            assert isinstance(upd_res, Ok)
            assert isinstance(upd_res.value.state, EncounterDiagnosisResponse)
            self.assertEqual(upd_res.value.version, 2)
            self.assertEqual(upd_res.value.state.diagnosis_role, "secondary")
            self.assertEqual(upd_res.value.state.icd10_code, "E11.9")

            inv_res = await apply_encounter_diagnosis_operation(
                fake_db,
                ctx,
                "InvalidateEncounterDiagnosis",
                diag_id,
                2,
                InvalidateEncounterDiagnosisPayload.model_validate(
                    {"correctionReason": "Error de carga"}
                ),
                uuid7(),
            )
            self.assertIsInstance(inv_res, Ok)
            assert isinstance(inv_res, Ok)
            assert isinstance(inv_res.value.state, EncounterDiagnosisResponse)
            self.assertEqual(inv_res.value.version, 3)
            self.assertEqual(inv_res.value.state.record_status, "entered-in-error")

            # Confidential encounter rejects non-owner and emits owner audience for owner.
            encounter.is_adolescent_confidential = True
            conf_id = uuid7()
            conf_payload = AddEncounterDiagnosisPayload.model_validate(
                {
                    "patientId": str(patient_id),
                    "encounterId": str(encounter_id),
                    "label": "Motivo confidencial",
                    "diagnosisRole": "primary",
                }
            )
            denied = await apply_encounter_diagnosis_operation(
                fake_db,
                assistant_ctx,
                "AddEncounterDiagnosis",
                conf_id,
                0,
                conf_payload,
                uuid7(),
            )
            self.assertIsInstance(denied, Err)
            assert isinstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

            owner_ok = await apply_encounter_diagnosis_operation(
                fake_db, ctx, "AddEncounterDiagnosis", conf_id, 0, conf_payload, uuid7()
            )
            self.assertIsInstance(owner_ok, Ok)
            assert isinstance(owner_ok, Ok)
            self.assertEqual(owner_ok.value.changes[0].audience, "owner")

    async def test_d58_escalation_guard_blocks_when_encounter_diagnosis_linked(self):
        ctx = _ctx(owner=True, modules=["pediatrics", "adolescent_medicine"])
        patient_id = uuid7()
        encounter_id = uuid7()
        now = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)
        encounter = ClinicalEncounter(
            id=encounter_id,
            account_id=ctx.account.id,
            patient_id=patient_id,
            appointment_id=None,
            attending_professional_id=uuid7(),
            assistant_user_id=None,
            occurred_at=now,
            ended_at=None,
            captured_at_local=None,
            reason="Control",
            reason_source_type="patient",
            history_present_illness=None,
            findings=None,
            assessment=None,
            indications=None,
            encounter_kind="general",
            informant_contact_id=None,
            ice_ideas=None,
            ice_concerns=None,
            ice_expectations=None,
            why_now_note=None,
            socrates_summary=None,
            is_adolescent_confidential=False,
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
                "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
                new=AsyncMock(return_value=encounter),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.encounters.application.encounters_cases.dao_encounters.linked_non_confidential_child_types",
                new=AsyncMock(return_value=["encounter_diagnoses"]),
            ),
        ):
            res = await apply_encounter_operation(
                object(),
                ctx,
                "UpdatePatientEncounter",
                encounter_id,
                1,
                UpdatePatientEncounterPayload.model_validate(
                    {"isAdolescentConfidential": True}
                ),
                uuid7(),
                None,
            )
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, AccountRuleError)
            assert isinstance(res.error, AccountRuleError)
            self.assertEqual(res.error.code, "INVALID_STATE_TRANSITION")
            self.assertIn(("linkedChildren", "encounter_diagnoses"), res.error.details)

    async def test_accept_operation_dispatches_encounter_diagnoses_and_condition_legacy_fingerprint(
        self,
    ):
        from src.api.sync.application.operations_cases import (
            _operation_fingerprint,
            accept_operation,
        )
        from src.api.sync.domain.operations import OperationEnvelope

        ctx = _ctx(owner=True)
        op_id = uuid7()
        diag_id = uuid7()
        patient_id = uuid7()
        encounter_id = uuid7()
        now = datetime(2026, 12, 27, 16, 0, tzinfo=UTC)

        cond_payload = CreatePatientConditionPayload.model_validate(
            {"patientId": patient_id, "name": "Asma"}
        )
        env_cond = OperationEnvelope.model_validate(
            {
                "operationId": str(op_id),
                "contractVersion": 1,
                "action": "CreatePatientCondition",
                "entityKey": str(uuid7()),
                "expectedVersion": 0,
                "payload": {"patientId": str(patient_id), "name": "Asma"},
            }
        )
        import hashlib
        import json

        fp_with_defaults = _operation_fingerprint(env_cond, cond_payload)
        pre_wave1_dict = env_cond.model_dump(
            mode="json", by_alias=True, exclude={"payload"}
        )
        pre_wave1_dict["payload"] = {
            "abatementDate": None,
            "clinicalStatus": "active",
            "correctionReason": None,
            "name": "Asma",
            "onsetDate": None,
            "patientId": str(patient_id),
            "sourceType": "unknown",
            "verificationStatus": "unconfirmed",
        }
        pre_wave1_canonical = json.dumps(
            pre_wave1_dict,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        self.assertEqual(fp_with_defaults, hashlib.sha256(pre_wave1_canonical).digest())

        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            OperationEnvelope.model_validate(
                {
                    "operationId": str(uuid7()),
                    "contractVersion": 1,
                    "action": "AddEncounterDiagnosis",
                    "entityKey": {"accountId": str(uuid7()), "deviceId": str(uuid7())},
                    "expectedVersion": 0,
                    "payload": {
                        "patientId": str(patient_id),
                        "encounterId": str(encounter_id),
                        "label": "Faringitis",
                    },
                }
            )

        class _NoopTx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *args):
                return False

        with (
            patch(
                "src.api.sync.application.operations_cases.transaction",
                new=lambda *_a: _NoopTx(),
            ),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                new=AsyncMock(
                    return_value=Ok(
                        (ctx, SimpleNamespace(last_sequence=0, permission_epoch=1))
                    )
                ),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_by",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.add",
                new=AsyncMock(),
            ),
            patch(
                "src.api.sync.application.operations_cases.record_operation",
                new=AsyncMock(),
            ),
        ):
            good_env = OperationEnvelope.model_validate(
                {
                    "operationId": str(uuid7()),
                    "contractVersion": 1,
                    "action": "AddEncounterDiagnosis",
                    "entityKey": str(diag_id),
                    "expectedVersion": 0,
                    "payload": {
                        "patientId": str(patient_id),
                        "encounterId": str(encounter_id),
                        "label": "Faringitis",
                    },
                }
            )
            with patch(
                "src.api.sync.application.operations_cases.apply_encounter_diagnosis_operation",
                new=AsyncMock(
                    return_value=Err(AccountRuleError("VERSION_CONFLICT", 1))
                ),
            ) as mock_apply:
                good_res = await accept_operation(
                    SimpleNamespace(), "tok", ctx.account.id, good_env, uuid7()
                )
                mock_apply.assert_awaited_once()
                self.assertIsInstance(good_res, Ok)
                assert isinstance(good_res, Ok)
                assert good_res.value.error is not None
                self.assertEqual(good_res.value.error.code, "VERSION_CONFLICT")

    async def test_audit_hardening_icd10_update_utc_z_and_revoked_receipt_access(self):
        from datetime import datetime
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from uuid import uuid7

        from pydantic import ValidationError

        from src.api.accounts.domain.accounts import (
            ClinicalDocumentPermissions,
            ClinicalPermissions,
        )
        from src.api.authorization.domain.errors import AccessDenied
        from src.api.clinical_records.domain.conditions import (
            UpdatePatientConditionPayload,
        )
        from src.api.clinical_records.domain.icd10 import normalize_icd10_update_changes
        from src.api.encounters.domain.diagnoses import (
            EncounterDiagnosisHistoryResponse,
            EncounterDiagnosisResponse,
            UpdateEncounterDiagnosisPayload,
        )
        from src.api.sync.application.operations_cases import get_operation
        from src.core import Err, Ok

        # 1. ICD-10 update preserves custom display on unchanged code and rejects null display with non-null code
        unchanged = normalize_icd10_update_changes(
            {"icd10_code": "J06.9"}, "J06.9", "Faringoamigdalitis custom"
        )
        self.assertEqual(unchanged, {"icd10_code": "J06.9"})
        self.assertIsNone(
            normalize_icd10_update_changes(
                {"icd10_display": None}, "J06.9", "Faringoamigdalitis custom"
            )
        )
        with self.assertRaises(ValidationError):
            UpdateEncounterDiagnosisPayload.model_validate(
                {"icd10Code": "J06.9", "icd10Display": None}
            )
        with self.assertRaises(ValidationError):
            UpdatePatientConditionPayload.model_validate(
                {"icd10Code": "J06.9", "icd10Display": None}
            )

        # 2. UTC Z serialization on EncounterDiagnosisResponse & HistoryResponse
        from datetime import timedelta, timezone

        caracas_tz = timezone(timedelta(hours=-4))
        ts = datetime(2026, 12, 27, 14, 0, tzinfo=caracas_tz)
        diag_resp = EncounterDiagnosisResponse.model_validate(
            {
                "diagnosisId": uuid7(),
                "patientId": uuid7(),
                "encounterId": uuid7(),
                "label": "Faringitis",
                "recordStatus": "valid",
                "createdAt": ts,
                "updatedAt": ts,
                "version": 1,
            }
        ).model_dump(mode="json", by_alias=True)
        self.assertEqual(diag_resp["createdAt"], "2026-12-27T18:00:00Z")
        self.assertEqual(diag_resp["updatedAt"], "2026-12-27T18:00:00Z")
        hist_resp = EncounterDiagnosisHistoryResponse.model_validate(
            {
                "diagnosisId": uuid7(),
                "patientId": uuid7(),
                "encounterId": uuid7(),
                "label": "Faringitis",
                "recordStatus": "valid",
                "action": "created",
                "actorUserId": uuid7(),
                "operationId": uuid7(),
                "changedAt": ts,
                "version": 1,
            }
        ).model_dump(mode="json", by_alias=True)
        self.assertEqual(hist_resp["changedAt"], "2026-12-27T18:00:00Z")

        # 3. Revoked assistant cannot read clinical_document receipt via get_operation
        revoked_ctx = SimpleNamespace(
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            account=SimpleNamespace(
                id=uuid7(),
                status="active",
                time_zone="America/Caracas",
                enabled_specialty_modules=[],
            ),
            owner=False,
            device_status="active",
            clinical_permissions=ClinicalPermissions(),
            clinical_document_permissions=ClinicalDocumentPermissions(
                clinical_documents_read="none",
                clinical_documents_draft="none",
            ),
        )

        class _NoopTx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *args):
                return False

        with (
            patch(
                "src.api.sync.application.operations_cases.transaction",
                new=lambda *_a: _NoopTx(),
            ),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((revoked_ctx, SimpleNamespace()))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_scope",
                AsyncMock(return_value=("CreateMedicalLeaveDraft", None)),
            ),
        ):
            res = await get_operation(
                SimpleNamespace(), "tok", revoked_ctx.account.id, uuid7()
            )
            self.assertEqual(res, Err(AccessDenied()))


if __name__ == "__main__":
    unittest.main()
