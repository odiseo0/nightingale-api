import re
import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import AccountContext, ClinicalDocumentPermissions
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.clinical_documents.application.document_cases import (
    create_specialist_referral_draft,
    emit_clinical_document,
    update_specialist_referral_draft,
)
from src.api.clinical_documents.application.general_templates import (
    render_specialist_referral_pdf,
)
from src.api.clinical_documents.application.patient_cases import issue_document_grant
from src.api.clinical_documents.application.verification_cases import (
    verify_clinical_document_qr,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    CreateSpecialistReferralDraftPayload,
    DocumentGrantCreateRequest,
    EmitClinicalDocumentPayload,
    PatientSnapshot,
    ProfessionalSnapshot,
    SpecialistReferralDetailResponse,
    UpdateSpecialistReferralDraftPayload,
    format_document_number,
)
from src.api.clinical_documents.domain.errors import ClinicalDocumentRuleError
from src.api.clinical_documents.repository.models import (
    ClinicalDocument,
    SpecialistReferralDetail,
)
from src.api.sync.application.capabilities_cases import get_capabilities
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _decode_pdf_text(pdf: bytes) -> str:
    tokens: list[str] = []
    for stream_match in re.finditer(rb"stream\n(.*?)\nendstream", pdf, flags=re.DOTALL):
        stream = stream_match.group(1).decode("ascii")
        for match in re.finditer(r"\(([^()]*(?:\\.[^()]*)*)\)\s*Tj", stream):
            raw = match.group(1)
            out = bytearray()
            i = 0
            while i < len(raw):
                ch = raw[i]
                if ch == "\\" and i + 1 < len(raw):
                    nxt = raw[i + 1]
                    if nxt in ("\\", "(", ")"):
                        out.append(ord(nxt))
                        i += 2
                        continue
                    if i + 3 < len(raw) and all(
                        c in "01234567" for c in raw[i + 1 : i + 4]
                    ):
                        out.append(int(raw[i + 1 : i + 4], 8))
                        i += 4
                        continue
                out.append(ord(ch))
                i += 1
            tokens.append(out.decode("cp1252"))
    return "\n".join(tokens)


def _ctx(*, owner: bool = True):
    return AccountContext(
        actor=AuthenticatedActor(user_id=uuid7(), device_id=uuid7(), token_id=uuid7()),
        account=SimpleNamespace(
            id=uuid7(),
            display_name="Consultorio Médico Central",
            location_name="Sede Principal",
            location_address="Av. Bolívar 123",
            location_city="Caracas",
            location_state="Distrito Capital",
            location_country="VE",
            time_zone="America/Caracas",
            status="active",
            enabled_specialty_modules=[],
        ),
        device_status="active",
        owner=owner,
        clinical_document_permissions=ClinicalDocumentPermissions(
            clinical_documents_read="granted",
            clinical_documents_draft="granted",
        ),
    )


class ClinicalDocumentsReferralTests(unittest.IsolatedAsyncioTestCase):
    def test_domain_validation_numbering_and_capabilities(self):
        self.assertEqual(
            format_document_number("specialist_referral", 2026, 7), "REF-2026-000007"
        )

        for invalid in (
            {
                "patientId": uuid7(),
                "targetSpecialty": "   ",
                "referralReason": "Evaluación",
            },
            {
                "patientId": uuid7(),
                "targetSpecialty": "Cardiología",
                "referralReason": " ",
            },
            {
                "patientId": uuid7(),
                "targetSpecialty": "Cardiología",
                "referralReason": "Dolor torácico",
                "priority": "stat",
            },
        ):
            with self.assertRaises(ValidationError):
                CreateSpecialistReferralDraftPayload.model_validate(invalid)

        caps = get_capabilities().value
        for action in (
            "CreateSpecialistReferralDraft",
            "UpdateSpecialistReferralDraft",
        ):
            self.assertIn(action, caps.operation_catalog)
            self.assertNotIn(action, caps.online_only_actions)

    def test_urgent_referral_pdf_renders_specialty_priority_summary_and_credentials(
        self,
    ):
        now = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
        prof = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=uuid7(),
            public_name="Dr. Andrés Rojas",
            license_mpps="MPPS-5544",
            medical_board_number="CM-1122",
            specialty_title="Médico Cirujano",
            professional_subtitle="Medicina General",
        )
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="specialist_referral",
            status="issued",
            draft_author_user_id=prof.user_id,
            document_number="REF-2026-000001",
            issued_at=now,
            issued_date=date(2026, 12, 27),
            header_snapshot=AccountHeaderSnapshot(
                account_id=uuid7(),
                display_name="Consultorio Médico Central",
                location_name="Sede Principal",
                location_address="Av. Bolívar 123",
                location_city="Caracas",
                location_state="Distrito Capital",
                location_country="VE",
            ),
            professional_snapshot=prof,
            patient_snapshot=PatientSnapshot(
                patient_id=uuid7(),
                full_name="Elena Torres",
                birth_date=date(1979, 8, 20),
                sex_at_birth="female",
                document_label="V-14111222",
            ),
            specialist_referral=SpecialistReferralDetailResponse(
                target_specialty="Cardiología",
                priority="urgent",
                referral_reason="Dolor precordial de esfuerzo y cambios en ECG",
                clinical_summary="Paciente hipertensa con disnea progresiva de 48 horas.",
                studies_summary="ECG de 12 derivaciones adjunto; troponinas pendientes.",
                target_professional_name="Dra. Elena Vargas",
            ),
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=2,
        )
        pdf = render_specialist_referral_pdf(
            doc, verification_url="https://verify.example.test/v/ref1"
        )
        text = _decode_pdf_text(pdf)
        self.assertIn("REFERENCIA / INTERCONSULTA", text)
        self.assertIn("REF-2026-000001", text)
        self.assertIn("Cardiología", text)
        self.assertIn("Urgente", text)
        self.assertIn("Dra. Elena Vargas", text)
        self.assertIn("MPPS: MPPS-5544", text)

    async def test_referral_draft_update_emit_hub_block_and_d58_guard(self):
        ctx = _ctx(owner=True)
        patient_id = uuid7()
        now = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
        stored_docs: dict[object, ClinicalDocument] = {}
        stored_refs: dict[object, SpecialistReferralDetail] = {}

        async def fake_add_doc(db, row):
            stored_docs[row.id] = row
            return row

        async def fake_get_doc(db, account_id, doc_id):
            row = stored_docs.get(doc_id)
            return row if row and row.account_id == account_id else None

        async def fake_upsert_ref(db, row):
            stored_refs[row.document_id] = row
            return row

        prof_res = SimpleNamespace(
            id=uuid7(),
            user_id=ctx.actor.user_id,
            public_name="Dr. Test",
            license_mpps="MPPS-1",
            medical_board_number=None,
            specialty_title=None,
            professional_subtitle=None,
        )
        patient_snap = PatientSnapshot(
            patient_id=patient_id,
            full_name="Ana Silva",
            birth_date=date(1992, 1, 1),
            sex_at_birth="female",
            document_label="V-20111222",
        )
        fake_db = object()

        with (
            patch(
                "src.api.clinical_documents.application.document_cases._validate_links",
                new=AsyncMock(return_value=Ok(None)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_date",
                new=AsyncMock(return_value=date(2026, 12, 27)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.add",
                side_effect=fake_add_doc,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account",
                side_effect=fake_get_doc,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account_update",
                side_effect=fake_get_doc,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.flush",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_specialist_referral_details.upsert_for_document",
                side_effect=fake_upsert_ref,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_specialist_referral_details.get_for_document",
                side_effect=lambda db, aid, did: stored_refs.get(did),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_histories.add",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_artifacts.add_many",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                new=AsyncMock(return_value=1),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                new=AsyncMock(),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.own_professional",
                new=AsyncMock(return_value=Ok(prof_res)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.account_professional",
                new=AsyncMock(return_value=Ok(prof_res)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                new=AsyncMock(return_value=Ok(patient_snap)),
            ),
        ):
            draft = await create_specialist_referral_draft(
                fake_db,
                ctx,
                CreateSpecialistReferralDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "targetSpecialty": "Neurología",
                        "priority": "priority",
                        "referralReason": "Cefalea persistente con signos de alarma",
                    }
                ),
            )
            self.assertIsInstance(draft, Ok)
            assert isinstance(draft, Ok)
            assert draft.value.specialist_referral is not None
            self.assertEqual(
                draft.value.specialist_referral.target_specialty, "Neurología"
            )

            updated = await update_specialist_referral_draft(
                fake_db,
                ctx,
                draft.value.id,
                1,
                UpdateSpecialistReferralDraftPayload(priority="urgent"),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            self.assertEqual(updated.value.version, 2)
            assert updated.value.specialist_referral is not None
            self.assertEqual(updated.value.specialist_referral.priority, "urgent")

            emitted = await emit_clinical_document(
                fake_db,
                ctx,
                draft.value.id,
                2,
                EmitClinicalDocumentPayload(),
                qr_token="test-qr-token-ref-123456",
            )
            self.assertIsInstance(emitted, Ok)
            assert isinstance(emitted, Ok)
            self.assertEqual(emitted.value.document_number, "REF-2026-000001")

            with (
                patch(
                    "src.api.clinical_documents.application.patient_cases.dao_grants.get",
                    new=AsyncMock(return_value=Empty),
                ),
                patch(
                    "src.api.clinical_documents.application.patient_cases.dao_documents.get_for_account",
                    side_effect=fake_get_doc,
                ),
            ):
                grant = await issue_document_grant(
                    fake_db,
                    ctx,
                    DocumentGrantCreateRequest.model_validate(
                        {
                            "operationId": uuid7(),
                            "documentId": draft.value.id,
                            "actions": ["read_document"],
                        }
                    ),
                )
                self.assertIsInstance(grant, Err)
                assert isinstance(grant, Err)
                assert isinstance(grant.error, ClinicalDocumentRuleError)
                self.assertEqual(grant.error.code, "SPECIALIST_REFERRAL_HUB_FORBIDDEN")

            with patch(
                "src.api.clinical_documents.application.verification_cases.dao_documents.by_qr_token_hash",
                new=AsyncMock(return_value=stored_docs[draft.value.id]),
            ):
                qr_res = await verify_clinical_document_qr(
                    fake_db, "test-qr-token-ref-123456"
                )
                self.assertIsInstance(qr_res, Ok)
                assert isinstance(qr_res, Ok)
                self.assertEqual(qr_res.value.document_type, "specialist_referral")

            conf_draft = await create_specialist_referral_draft(
                fake_db,
                ctx,
                CreateSpecialistReferralDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "encounterId": uuid7(),
                        "targetSpecialty": "Psiquiatría",
                        "referralReason": "Seguimiento",
                    }
                ),
            )
            self.assertIsInstance(conf_draft, Ok)
            assert isinstance(conf_draft, Ok)
            with patch(
                "src.api.clinical_documents.application.document_cases.encounter_for_record",
                new=AsyncMock(return_value=False),
            ):
                blocked = await emit_clinical_document(
                    fake_db,
                    ctx,
                    conf_draft.value.id,
                    1,
                    EmitClinicalDocumentPayload(),
                    qr_token="test-qr-token-ref-blocked",
                )
                self.assertIsInstance(blocked, Err)
                assert isinstance(blocked, Err)
                self.assertIsInstance(blocked.error, ClinicalDocumentRuleError)
                assert isinstance(blocked.error, ClinicalDocumentRuleError)
                self.assertEqual(blocked.error.code, "INVALID_ENCOUNTER_LINK")

            import hashlib
            from contextlib import ExitStack

            from src.api.clinical_documents.application.artifact_cases import (
                download_document_artifact_http,
            )
            from src.api.clinical_documents.application.patient_cases import (
                _accessible_documents,
            )

            async def _verify_ref_http():
                class _NoopTx:
                    async def __aenter__(self):
                        return None

                    async def __aexit__(self, *args):
                        return False

                doc_id = draft.value.id
                ref_art = SimpleNamespace(
                    id=uuid7(),
                    account_id=ctx.account.id,
                    document_id=doc_id,
                    copy_kind="specialist_referral",
                    template_version="v1",
                    status="pending",
                    storage_key=None,
                    content_type=None,
                    sha256=None,
                    byte_size=None,
                    attempt_count=0,
                    last_error_code=None,
                    created_at=now,
                    updated_at=now,
                )
                stored_docs[doc_id].qr_token_hash = hashlib.sha256(
                    b"derived-ref-qr"
                ).hexdigest()
                with ExitStack() as stack:
                    for target, obj in (
                        (
                            "src.api.clinical_documents.application.artifact_cases.transaction",
                            lambda *_a: _NoopTx(),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.clinical_document_scope",
                            AsyncMock(return_value=Ok(ctx)),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_documents.get_for_account",
                            AsyncMock(side_effect=fake_get_doc),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy",
                            AsyncMock(return_value=ref_art),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy_update",
                            AsyncMock(return_value=ref_art),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_artifacts.flush",
                            AsyncMock(),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_medical_leave_details.get_for_document",
                            AsyncMock(return_value=None),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_medical_certificate_details.get_for_document",
                            AsyncMock(return_value=None),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.dao_specialist_referral_details.get_for_document",
                            AsyncMock(
                                side_effect=lambda _db, _acc, did: stored_refs.get(did)
                            ),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.clinical_server_time",
                            AsyncMock(return_value=now),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.derive_document_qr_token",
                            lambda *_a: "derived-ref-qr",
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.report_storage.save",
                            AsyncMock(return_value="s3://ref-key"),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.report_storage.fetch",
                            AsyncMock(return_value=b"%PDF-1.4\n"),
                        ),
                        (
                            "src.api.clinical_documents.application.artifact_cases.record_control",
                            AsyncMock(),
                        ),
                    ):
                        stack.enter_context(patch(target, obj))
                    dl = await download_document_artifact_http(
                        fake_db, "tok", ctx.account.id, doc_id, "specialist_referral"
                    )
                    self.assertIsInstance(dl, Ok)
                    assert isinstance(dl, Ok)
                    self.assertTrue(dl.value[1].startswith(b"%PDF-1.4"))

                with patch(
                    "src.api.clinical_documents.application.patient_cases.dao_documents.get_for_account",
                    side_effect=fake_get_doc,
                ):
                    grant_stub = SimpleNamespace(
                        account_id=ctx.account.id,
                        patient_id=patient_id,
                        document_id=doc_id,
                    )
                    self.assertEqual(
                        await _accessible_documents(fake_db, grant_stub), []
                    )

            await _verify_ref_http()


if __name__ == "__main__":
    unittest.main()
