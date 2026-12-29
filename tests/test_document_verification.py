import unittest
from datetime import date

from src.api.clinical_documents.application.verification_cases import (
    verify_clinical_document_qr,
)
from src.api.clinical_documents.domain.documents import QrVerificationResponse
from src.api.clinical_documents.domain.errors import ClinicalDocumentNotFound
from src.core import Err


class _UnusedSession:
    pass


class DocumentVerificationUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_malformed_or_empty_tokens_fail_uniformly_before_db(self) -> None:
        session = _UnusedSession()
        for bad in (None, "", "short", "x" * 129, "tökén_ñ_no_ascii_123456"):
            result = await verify_clinical_document_qr(session, bad)
            self.assertIsInstance(result, Err)
            assert isinstance(result, Err)
            self.assertIsInstance(result.error, ClinicalDocumentNotFound)

    def test_qr_verification_response_only_exposes_approved_fields(self) -> None:
        payload = QrVerificationResponse(
            document_number="REC-2026-000001",
            document_type="prescription",
            status="issued",
            issued_date=date(2026, 12, 6),
            account_display_name="Consultorio Dra. Prueba",
            professional_public_name="Dra. María Prueba",
        ).model_dump(mode="json", by_alias=True)
        self.assertEqual(
            set(payload.keys()),
            {
                "documentNumber",
                "documentType",
                "status",
                "issuedDate",
                "accountDisplayName",
                "professionalPublicName",
            },
        )
