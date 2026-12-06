import unittest
from datetime import datetime, timezone
from uuid import uuid7

from src.api.accounts.domain.policies import projection_allowed, projection_audiences
from src.api.clinical_documents.domain.documents import ClinicalDocumentResponse
from src.api.clinical_documents.domain.prescriptions import PrescriptionItemResponse
from src.api.sync.domain.downloads import PROJECTION_SCHEMAS, SyncItem


class ClinicalDocumentSyncUnitTests(unittest.TestCase):
    def test_closed_clinical_documents_audience_and_isolation(self) -> None:
        self.assertEqual(
            projection_audiences()["clinical_document"], ("clinical_documents",)
        )
        self.assertTrue(
            projection_allowed("clinical_document", "clinical_documents", True, [])
        )
        self.assertTrue(
            projection_allowed(
                "clinical_document",
                "clinical_documents",
                False,
                [],
                clinical_documents=True,
            )
        )
        self.assertFalse(
            projection_allowed(
                "clinical_document",
                "clinical_documents",
                False,
                ["notes", "encounters"],
                billing=True,
                clinical_documents=False,
            )
        )
        self.assertFalse(
            projection_allowed("clinical_document", "members", True, [])
        )
        self.assertFalse(
            projection_allowed("clinical_document", "clinical_notes", True, ["notes"])
        )

    def test_sync_item_accepts_clinical_document_projection(self) -> None:
        self.assertIs(
            PROJECTION_SCHEMAS["clinical_document"], ClinicalDocumentResponse
        )
        now = datetime(2026, 12, 6, 16, 0, tzinfo=timezone.utc)
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="prescription",
            status="draft",
            draft_author_user_id=uuid7(),
            template_version="v1",
            prescription_items=[
                PrescriptionItemResponse(
                    id=uuid7(),
                    position=1,
                    medication_name="Amoxicilina",
                    dosage_instructions="1 cápsula cada 8 horas",
                )
            ],
            created_at=now,
            updated_at=now,
            version=1,
        )
        item = SyncItem(
            entity_type="clinical_document",
            entity_key=doc.id,
            entity_version=1,
            state=doc,
        )
        self.assertEqual(item.entity_type, "clinical_document")
