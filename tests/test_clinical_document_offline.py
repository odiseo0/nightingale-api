import unittest
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import ClinicalDocumentPermissions
from src.api.clinical_documents.application.offline_cases import (
    OFFLINE_ALLOWED_DOCUMENT_ACTIONS,
    ONLINE_ONLY_DOCUMENT_ACTIONS,
    validate_offline_submission,
)
from src.api.clinical_documents.domain.documents import (
    CreateDiagnosticOrderDraftPayload,
    CreatePrescriptionDraftPayload,
)
from src.api.clinical_documents.domain.errors import ClinicalDocumentRuleError
from src.core import Err, Ok


class ClinicalDocumentOfflineTests(unittest.TestCase):
    def test_draft_payloads_reject_forged_issuance_fields(self) -> None:
        base_rx = {
            "patientId": str(uuid7()),
            "items": [
                {
                    "medicationName": "Ibuprofeno",
                    "dosageInstructions": "1 tableta cada 8 horas",
                }
            ],
        }
        payload = CreatePrescriptionDraftPayload.model_validate(base_rx)
        self.assertEqual(len(payload.items), 1)

        for forbidden in (
            {"documentNumber": "REC-2026-000001"},
            {"issuedAt": "2026-12-06T00:00:00Z"},
            {"status": "issued"},
            {"qrTokenHash": "a" * 64},
        ):
            with self.assertRaises(ValidationError):
                CreatePrescriptionDraftPayload.model_validate({**base_rx, **forbidden})

        base_ord = {
            "patientId": str(uuid7()),
            "clinicalReason": "Control anual",
            "items": [{"examName": "Hematología completa"}],
        }
        ord_payload = CreateDiagnosticOrderDraftPayload.model_validate(base_ord)
        self.assertEqual(ord_payload.clinical_reason, "Control anual")
        with self.assertRaises(ValidationError):
            CreateDiagnosticOrderDraftPayload.model_validate(
                {**base_ord, "documentNumber": "ORD-2026-000001"}
            )

    def test_local_permissions_default_to_denied(self) -> None:
        perms = ClinicalDocumentPermissions()
        self.assertFalse(perms.granted("clinical_documents_read"))
        self.assertFalse(perms.granted("clinical_documents_draft"))

    def test_offline_allows_drafts_and_rejects_online_only_actions(self) -> None:
        for action in OFFLINE_ALLOWED_DOCUMENT_ACTIONS:
            res = validate_offline_submission(action, offline_queued=True)
            self.assertIsInstance(res, Ok)

        for action in ONLINE_ONLY_DOCUMENT_ACTIONS:
            res = validate_offline_submission(action, offline_queued=True)
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, ClinicalDocumentRuleError)
            assert isinstance(res.error, ClinicalDocumentRuleError)
            self.assertEqual(res.error.code, "ONLINE_ONLY_ACTION")

            online_res = validate_offline_submission(action, offline_queued=False)
            self.assertIsInstance(online_res, Ok)
