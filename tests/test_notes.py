import unittest
from uuid import uuid7

from pydantic import ValidationError

from src.api.clinical_records.domain.notes import (
    CreatePatientNotePayload,
    UpdatePatientNotePayload,
)
from src.api.sync.application.capabilities_cases import get_capabilities


class NoteSchemaTests(unittest.TestCase):
    def test_note_can_be_independent_and_keeps_author_out_of_payload(self):
        note = CreatePatientNotePayload.model_validate(
            {
                "patientId": str(uuid7()),
                "body": "PRIV-E07-NOTA",
            }
        )
        self.assertIsNone(note.encounter_id)
        self.assertNotIn("actorUserId", type(note).model_fields)

    def test_patch_distinguishes_absence_and_null(self):
        patch = UpdatePatientNotePayload.model_validate({"capturedAtLocal": None})
        self.assertEqual(
            patch.model_dump(exclude_unset=True), {"captured_at_local": None}
        )
        for value in ({}, {"body": None}):
            with self.assertRaises(ValidationError):
                UpdatePatientNotePayload.model_validate(value)

    def test_note_actions_are_available_offline(self):
        catalog = get_capabilities().value.operation_catalog
        self.assertTrue(
            {
                "CreatePatientNote",
                "UpdatePatientNote",
                "InvalidatePatientNote",
            }.issubset(catalog)
        )

    def test_note_confidential_validation_and_legacy_fingerprint(self):
        from src.api.sync.application.operations_cases import _operation_fingerprint
        from src.api.sync.domain.operations import OperationEnvelope

        pat_id = uuid7()
        note_id = uuid7()
        op_id = uuid7()
        note = CreatePatientNotePayload.model_validate(
            {"patientId": str(pat_id), "body": "Nota", "isAdolescentConfidential": True}
        )
        self.assertTrue(note.is_adolescent_confidential)
        with self.assertRaises(ValidationError):
            UpdatePatientNotePayload.model_validate({"isAdolescentConfidential": None})

        base = {
            "operationId": str(op_id),
            "contractVersion": 1,
            "action": "CreatePatientNote",
            "entityKey": str(note_id),
            "expectedVersion": 0,
        }
        p_leg = CreatePatientNotePayload.model_validate(
            {"patientId": str(pat_id), "body": "Nota"}
        )
        p_def = CreatePatientNotePayload.model_validate(
            {
                "patientId": str(pat_id),
                "body": "Nota",
                "isAdolescentConfidential": False,
            }
        )
        self.assertEqual(
            _operation_fingerprint(
                OperationEnvelope.model_validate(
                    {**base, "payload": {"patientId": str(pat_id), "body": "Nota"}}
                ),
                p_leg,
            ),
            _operation_fingerprint(
                OperationEnvelope.model_validate(
                    {
                        **base,
                        "payload": {
                            "patientId": str(pat_id),
                            "body": "Nota",
                            "isAdolescentConfidential": False,
                        },
                    }
                ),
                p_def,
            ),
        )


class NoteConfidentialityUseCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_confidential_note_requires_module_and_owner(self):
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from src.api.accounts.domain.errors import AccountRuleError
        from src.api.authorization.domain.errors import AccessDenied
        from src.api.clinical_records.application.notes_cases import (
            apply_note_operation,
            read_note_history,
            read_notes,
        )
        from src.api.clinical_records.domain.clinical import ClinicalHistoryQuery
        from src.api.clinical_records.domain.notes import NoteQuery
        from src.core import Err, Ok
        from src.core.utils.utils import Empty

        patient_id = uuid7()
        note_id = uuid7()
        payload = CreatePatientNotePayload(
            patient_id=patient_id,
            body="Nota confidencial",
            is_adolescent_confidential=True,
        )
        no_mod = SimpleNamespace(
            account=SimpleNamespace(
                id=uuid7(), enabled_specialty_modules=["pediatrics"]
            ),
            actor=SimpleNamespace(user_id=uuid7()),
            owner=True,
            clinical_permissions=SimpleNamespace(notes="read_write"),
        )
        asst = SimpleNamespace(
            account=SimpleNamespace(
                id=uuid7(),
                enabled_specialty_modules=["pediatrics", "adolescent_medicine"],
            ),
            actor=SimpleNamespace(user_id=uuid7()),
            owner=False,
            clinical_permissions=SimpleNamespace(notes="read_write"),
        )
        with patch(
            "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
            AsyncMock(return_value=Empty),
        ):
            r_mod = await apply_note_operation(
                SimpleNamespace(),
                no_mod,
                "CreatePatientNote",
                note_id,
                0,
                payload,
                uuid7(),
            )
            r_asst = await apply_note_operation(
                SimpleNamespace(),
                asst,
                "CreatePatientNote",
                note_id,
                0,
                payload,
                uuid7(),
            )
        self.assertIsInstance(r_mod, Err)
        assert isinstance(r_mod, Err)
        self.assertIsInstance(r_mod.error, AccountRuleError)
        assert isinstance(r_mod.error, AccountRuleError)
        self.assertEqual(r_mod.error.code, "SPECIALTY_MODULE_DISABLED")
        self.assertIsInstance(r_asst, Err)
        assert isinstance(r_asst, Err)
        self.assertIsInstance(r_asst.error, AccessDenied)

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        conf_note = SimpleNamespace(
            id=note_id, patient_id=patient_id, is_adolescent_confidential=True
        )
        page_mock = AsyncMock(return_value=([], 0))
        with (
            patch(
                "src.api.clinical_records.application.notes_cases.transaction", fake_tx
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(asst)),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.clinical_patient",
                AsyncMock(return_value=SimpleNamespace(id=patient_id)),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.get_by",
                AsyncMock(return_value=conf_note),
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.dao_notes.page",
                page_mock,
            ),
            patch(
                "src.api.clinical_records.application.notes_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            read_res = await read_notes(
                SimpleNamespace(),
                "tok",
                asst.account.id,
                patient_id,
                NoteQuery(),
                note_id,
            )
            assert isinstance(read_res, Err)
            self.assertIsInstance(read_res.error, AccessDenied)
            hist_res = await read_note_history(
                SimpleNamespace(),
                "tok",
                asst.account.id,
                patient_id,
                note_id,
                ClinicalHistoryQuery(),
            )
            assert isinstance(hist_res, Err)
            self.assertIsInstance(hist_res.error, AccessDenied)
            await read_notes(
                SimpleNamespace(), "tok", asst.account.id, patient_id, NoteQuery()
            )
        assert page_mock.await_args is not None
        self.assertIs(page_mock.await_args.kwargs["include_confidential"], False)


if __name__ == "__main__":
    unittest.main()
