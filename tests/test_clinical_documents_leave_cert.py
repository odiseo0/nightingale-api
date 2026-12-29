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
    create_medical_certificate_draft,
    create_medical_leave_draft,
    emit_clinical_document,
    update_medical_leave_draft,
)
from src.api.clinical_documents.application.general_templates import (
    render_medical_certificate_pdf,
    render_medical_leave_pdf,
)
from src.api.clinical_documents.application.patient_cases import issue_document_grant
from src.api.clinical_documents.application.verification_cases import (
    verify_clinical_document_qr,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    CreateMedicalCertificateDraftPayload,
    CreateMedicalLeaveDraftPayload,
    DocumentGrantCreateRequest,
    EmitClinicalDocumentPayload,
    MedicalCertificateDetailResponse,
    MedicalLeaveDetailResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
    format_document_number,
)
from src.api.clinical_documents.domain.errors import ClinicalDocumentRuleError
from src.api.clinical_documents.repository.models import (
    ClinicalDocument,
    MedicalCertificateDetail,
    MedicalLeaveDetail,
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


class ClinicalDocumentsLeaveCertTests(unittest.IsolatedAsyncioTestCase):
    def test_domain_validation_numbering_and_capabilities(self):
        self.assertEqual(
            format_document_number("medical_leave", 2026, 1), "REP-2026-000001"
        )
        self.assertEqual(
            format_document_number("medical_certificate", 2026, 12), "CST-2026-000012"
        )

        with self.assertRaises(ValidationError):
            CreateMedicalLeaveDraftPayload.model_validate(
                {
                    "patientId": uuid7(),
                    "scope": "work",
                    "startDate": date(2026, 12, 28),
                    "endDate": date(2026, 12, 27),
                }
            )

        with self.assertRaises(ValidationError):
            CreateMedicalLeaveDraftPayload.model_validate(
                {
                    "patientId": uuid7(),
                    "scope": "work",
                    "startDate": date(2026, 12, 27),
                    "endDate": date(2026, 12, 29),
                    "includeDiagnosis": True,
                    "diagnosisText": None,
                }
            )

        caps = get_capabilities().value
        for action in (
            "CreateMedicalLeaveDraft",
            "UpdateMedicalLeaveDraft",
            "CreateMedicalCertificateDraft",
            "UpdateMedicalCertificateDraft",
        ):
            self.assertIn(action, caps.operation_catalog)
            self.assertNotIn(action, caps.online_only_actions)

    def test_medical_leave_pdf_omits_diagnosis_when_disabled_and_renders_credentials(
        self,
    ):
        now = datetime(2026, 12, 27, 17, 0, tzinfo=UTC)
        prof = ProfessionalSnapshot(
            professional_id=uuid7(),
            user_id=uuid7(),
            public_name="Dr. Andrés Rojas",
            license_mpps="MPPS-5544",
            medical_board_number="CM-1122",
            specialty_title="Médico Cirujano",
            professional_subtitle="Medicina General",
        )
        header = AccountHeaderSnapshot(
            account_id=uuid7(),
            display_name="Consultorio Médico Central",
            location_name="Sede Principal",
            location_address="Av. Bolívar 123",
            location_city="Caracas",
            location_state="Distrito Capital",
            location_country="VE",
        )
        patient = PatientSnapshot(
            patient_id=uuid7(),
            full_name="Carlos Mendoza",
            birth_date=date(1985, 3, 15),
            sex_at_birth="male",
            document_label="V-15222333",
        )

        hidden_diag = "F32.1 Episodio depresivo moderado"
        doc_hidden = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=header.account_id,
            patient_id=patient.patient_id,
            document_type="medical_leave",
            status="issued",
            draft_author_user_id=prof.user_id,
            document_number="REP-2026-000001",
            issued_at=now,
            issued_date=date(2026, 12, 27),
            header_snapshot=header,
            professional_snapshot=prof,
            patient_snapshot=patient,
            medical_leave=MedicalLeaveDetailResponse(
                scope="work",
                start_date=date(2026, 12, 27),
                end_date=date(2026, 12, 30),
                rest_days=4,
                include_diagnosis=False,
                diagnosis_text=hidden_diag,
                recommendations="Reposo relativo e hidratación",
            ),
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=2,
        )
        pdf_hidden = render_medical_leave_pdf(
            doc_hidden, verification_url="https://verify.example.test/v/rep1"
        )
        text_hidden = _decode_pdf_text(pdf_hidden)
        self.assertIn("REPOSO MÉDICO", text_hidden)
        self.assertIn("REP-2026-000001", text_hidden)
        self.assertIn("MPPS: MPPS-5544", text_hidden)
        self.assertNotIn(hidden_diag, text_hidden)
        self.assertNotIn("Diagnóstico:", text_hidden)

        assert doc_hidden.medical_leave is not None
        doc_visible = doc_hidden.model_copy(
            update={
                "medical_leave": doc_hidden.medical_leave.model_copy(
                    update={"include_diagnosis": True}
                )
            }
        )
        pdf_visible = render_medical_leave_pdf(
            doc_visible, verification_url="https://verify.example.test/v/rep1"
        )
        text_visible = _decode_pdf_text(pdf_visible)
        self.assertIn(hidden_diag, text_visible)

        doc_cert = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=header.account_id,
            patient_id=patient.patient_id,
            document_type="medical_certificate",
            status="issued",
            draft_author_user_id=prof.user_id,
            document_number="CST-2026-000001",
            issued_at=now,
            issued_date=date(2026, 12, 27),
            header_snapshot=header,
            professional_snapshot=prof,
            patient_snapshot=patient,
            medical_certificate=MedicalCertificateDetailResponse(
                purpose="Aptitud física laboral",
                certificate_body="Paciente evaluado en consulta sin contraindicaciones actuales.",
                recipient="Departamento de Recursos Humanos",
            ),
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=2,
        )
        pdf_cert = render_medical_certificate_pdf(
            doc_cert, verification_url="https://verify.example.test/v/cst1"
        )
        text_cert = _decode_pdf_text(pdf_cert)
        self.assertIn("CONSTANCIA MÉDICA", text_cert)
        self.assertIn("CST-2026-000001", text_cert)
        self.assertIn("Departamento de Recursos Humanos", text_cert)
        self.assertIn("MPPS: MPPS-5544", text_cert)

    async def test_leave_and_cert_draft_emit_hub_block_and_d58_guard(self):
        ctx = _ctx(owner=True)
        patient_id = uuid7()
        now = datetime(2026, 12, 27, 17, 0, tzinfo=UTC)
        stored_docs: dict[object, ClinicalDocument] = {}
        stored_leave: dict[object, MedicalLeaveDetail] = {}
        stored_cert: dict[object, MedicalCertificateDetail] = {}

        async def fake_add_doc(db, row):
            stored_docs[row.id] = row
            return row

        async def fake_get_doc(db, account_id, doc_id):
            row = stored_docs.get(doc_id)
            return row if row and row.account_id == account_id else None

        async def fake_upsert_leave(db, row):
            stored_leave[row.document_id] = row
            return row

        async def fake_upsert_cert(db, row):
            stored_cert[row.document_id] = row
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
                "src.api.clinical_documents.application.document_cases.dao_medical_leave_details.upsert_for_document",
                side_effect=fake_upsert_leave,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_medical_leave_details.get_for_document",
                side_effect=lambda db, aid, did: stored_leave.get(did),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_medical_certificate_details.upsert_for_document",
                side_effect=fake_upsert_cert,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_medical_certificate_details.get_for_document",
                side_effect=lambda db, aid, did: stored_cert.get(did),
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
            leave_draft = await create_medical_leave_draft(
                fake_db,
                ctx,
                CreateMedicalLeaveDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "scope": "school",
                        "startDate": date(2026, 12, 27),
                        "endDate": date(2026, 12, 28),
                        "includeDiagnosis": False,
                    }
                ),
            )
            self.assertIsInstance(leave_draft, Ok)
            assert isinstance(leave_draft, Ok)
            assert leave_draft.value.medical_leave is not None
            self.assertEqual(leave_draft.value.medical_leave.rest_days, 2)

            emitted_leave = await emit_clinical_document(
                fake_db,
                ctx,
                leave_draft.value.id,
                1,
                EmitClinicalDocumentPayload(),
                qr_token="test-qr-token-rep-123456",
            )
            self.assertIsInstance(emitted_leave, Ok)
            assert isinstance(emitted_leave, Ok)
            self.assertEqual(emitted_leave.value.document_number, "REP-2026-000001")

            cert_draft = await create_medical_certificate_draft(
                fake_db,
                ctx,
                CreateMedicalCertificateDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "purpose": "Constancia de asistencia",
                        "certificateBody": "Asistió a consulta médica hoy.",
                    }
                ),
            )
            self.assertIsInstance(cert_draft, Ok)
            assert isinstance(cert_draft, Ok)

            emitted_cert = await emit_clinical_document(
                fake_db,
                ctx,
                cert_draft.value.id,
                1,
                EmitClinicalDocumentPayload(),
                qr_token="test-qr-token-cst-123456",
            )
            self.assertIsInstance(emitted_cert, Ok)
            assert isinstance(emitted_cert, Ok)
            self.assertEqual(emitted_cert.value.document_number, "CST-2026-000001")

            # D56: Hub grant forbidden for REP and CST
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
                rep_grant = await issue_document_grant(
                    fake_db,
                    ctx,
                    DocumentGrantCreateRequest.model_validate(
                        {
                            "operationId": uuid7(),
                            "documentId": leave_draft.value.id,
                            "actions": ["read_document"],
                        }
                    ),
                )
                self.assertIsInstance(rep_grant, Err)
                assert isinstance(rep_grant, Err)
                assert isinstance(rep_grant.error, ClinicalDocumentRuleError)
                self.assertEqual(rep_grant.error.code, "MEDICAL_LEAVE_HUB_FORBIDDEN")

                cst_grant = await issue_document_grant(
                    fake_db,
                    ctx,
                    DocumentGrantCreateRequest.model_validate(
                        {
                            "operationId": uuid7(),
                            "documentId": cert_draft.value.id,
                            "actions": ["read_document"],
                        }
                    ),
                )
                self.assertIsInstance(cst_grant, Err)
                assert isinstance(cst_grant, Err)
                assert isinstance(cst_grant.error, ClinicalDocumentRuleError)
                self.assertEqual(
                    cst_grant.error.code, "MEDICAL_CERTIFICATE_HUB_FORBIDDEN"
                )

            # D30: Minimal QR verification without PHI
            with patch(
                "src.api.clinical_documents.application.verification_cases.dao_documents.by_qr_token_hash",
                new=AsyncMock(return_value=stored_docs[leave_draft.value.id]),
            ):
                qr_res = await verify_clinical_document_qr(
                    fake_db, "test-qr-token-rep-123456"
                )
                self.assertIsInstance(qr_res, Ok)
                assert isinstance(qr_res, Ok)
                self.assertEqual(qr_res.value.document_number, "REP-2026-000001")
                self.assertEqual(qr_res.value.document_type, "medical_leave")

            # D58: Emit rejects if linked encounter escalated to confidential LOPNNA
            enc_leave = await create_medical_leave_draft(
                fake_db,
                ctx,
                CreateMedicalLeaveDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "encounterId": uuid7(),
                        "scope": "work",
                        "startDate": date(2026, 12, 27),
                        "endDate": date(2026, 12, 27),
                    }
                ),
            )
            self.assertIsInstance(enc_leave, Ok)
            assert isinstance(enc_leave, Ok)
            with patch(
                "src.api.clinical_documents.application.document_cases.encounter_for_record",
                new=AsyncMock(return_value=False),
            ):
                blocked_emit = await emit_clinical_document(
                    fake_db,
                    ctx,
                    enc_leave.value.id,
                    1,
                    EmitClinicalDocumentPayload(),
                    qr_token="test-qr-token-blocked-123",
                )
                self.assertIsInstance(blocked_emit, Err)
                assert isinstance(blocked_emit, Err)
                self.assertIsInstance(blocked_emit.error, ClinicalDocumentRuleError)
                assert isinstance(blocked_emit.error, ClinicalDocumentRuleError)
                self.assertEqual(blocked_emit.error.code, "INVALID_ENCOUNTER_LINK")

            # Contradictory create payload (include_diagnosis=False with diagnosisText) is rejected
            with self.assertRaises(ValidationError):
                CreateMedicalLeaveDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "scope": "work",
                        "startDate": date(2026, 12, 27),
                        "endDate": date(2026, 12, 27),
                        "includeDiagnosis": False,
                        "diagnosisText": "Secreto",
                    }
                )

            # Draft PDF omits QR and renders singular 1-day rest label
            one_day_leave = await create_medical_leave_draft(
                fake_db,
                ctx,
                CreateMedicalLeaveDraftPayload.model_validate(
                    {
                        "patientId": patient_id,
                        "scope": "work",
                        "startDate": date(2026, 12, 27),
                        "endDate": date(2026, 12, 27),
                        "includeDiagnosis": False,
                    }
                ),
            )
            self.assertIsInstance(one_day_leave, Ok)
            assert isinstance(one_day_leave, Ok)
            assert one_day_leave.value.medical_leave is not None
            self.assertIsNone(one_day_leave.value.medical_leave.diagnosis_text)
            draft_pdf = render_medical_leave_pdf(
                one_day_leave.value,
                verification_url="https://verify.example.test/should-not-appear",
                preview_header=AccountHeaderSnapshot(
                    account_id=ctx.account.id,
                    display_name="Consultorio",
                    location_name="Sede",
                    location_address="Av. 1",
                    location_city="Caracas",
                    location_state="Distrito Capital",
                    location_country="VE",
                ),
                preview_professional=ProfessionalSnapshot(
                    professional_id=uuid7(),
                    user_id=ctx.actor.user_id,
                    public_name="Dr. Andrés Rojas",
                ),
                preview_patient=PatientSnapshot(
                    patient_id=patient_id,
                    full_name="Carlos Mendoza",
                ),
            )
            draft_text = _decode_pdf_text(draft_pdf)
            self.assertIn("(1 día)", draft_text)
            self.assertIn("Sin código QR", draft_text)
            self.assertNotIn("Verificar autenticidad", draft_text)

            # End-to-end HTTP download & retry for REP and CST with verification_url=None (uses state.id + satellite loader)
            from contextlib import ExitStack

            from src.api.clinical_documents.application.artifact_cases import (
                download_document_artifact_http,
                retry_document_artifact_http,
            )
            from src.api.clinical_documents.application.patient_cases import (
                _accessible_documents,
            )

            async def _verify_http_and_hub():
                import hashlib

                class _NoopTx:
                    async def __aenter__(self):
                        return None

                    async def __aexit__(self, *args):
                        return False

                for doc_id, expected_copy in (
                    (leave_draft.value.id, "medical_leave"),
                    (cert_draft.value.id, "medical_certificate"),
                ):
                    art = SimpleNamespace(
                        id=uuid7(),
                        account_id=ctx.account.id,
                        document_id=doc_id,
                        copy_kind=expected_copy,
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
                                AsyncMock(return_value=art),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy_update",
                                AsyncMock(return_value=art),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.flush",
                                AsyncMock(),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.dao_medical_leave_details.get_for_document",
                                AsyncMock(
                                    side_effect=lambda _db, _acc, did: stored_leave.get(
                                        did
                                    )
                                ),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.dao_medical_certificate_details.get_for_document",
                                AsyncMock(
                                    side_effect=lambda _db, _acc, did: stored_cert.get(
                                        did
                                    )
                                ),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.dao_specialist_referral_details.get_for_document",
                                AsyncMock(return_value=None),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.clinical_server_time",
                                AsyncMock(return_value=now),
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.derive_document_qr_token",
                                lambda *_a: "derived-qr-tok",
                            ),
                            (
                                "src.api.clinical_documents.application.artifact_cases.report_storage.save",
                                AsyncMock(return_value="s3://key"),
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
                        stored_docs[doc_id].qr_token_hash = hashlib.sha256(
                            b"derived-qr-tok"
                        ).hexdigest()
                        dl = await download_document_artifact_http(
                            fake_db, "tok", ctx.account.id, doc_id, expected_copy
                        )
                        self.assertIsInstance(dl, Ok)
                        assert isinstance(dl, Ok)
                        self.assertTrue(dl.value[1].startswith(b"%PDF-1.4"))

                        art.status = "failed"
                        art.storage_key = None
                        rt = await retry_document_artifact_http(
                            fake_db, "tok", ctx.account.id, doc_id, expected_copy
                        )
                        self.assertIsInstance(rt, Ok)
                        assert isinstance(rt, Ok)
                        self.assertEqual(rt.value.status, "ready")

                with patch(
                    "src.api.clinical_documents.application.patient_cases.dao_documents.get_for_account",
                    side_effect=fake_get_doc,
                ):
                    for doc_id in (leave_draft.value.id, cert_draft.value.id):
                        grant_stub = SimpleNamespace(
                            account_id=ctx.account.id,
                            patient_id=patient_id,
                            document_id=doc_id,
                        )
                        self.assertEqual(
                            await _accessible_documents(fake_db, grant_stub), []
                        )

            await _verify_http_and_hub()

    async def test_audit_hardening_error_codes_inactive_scope_leave_privacy_and_pdf_geometry(
        self,
    ):
        import re
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        from fastapi import HTTPException
        from starlette.requests import Request

        from src.api.authorization.domain.errors import AccessDenied
        from src.api.clinical_documents.application.document_cases import (
            clinical_document_scope,
        )
        from src.api.clinical_documents.domain.documents import (
            AccountHeaderSnapshot,
            ClinicalDocumentResponse,
            MedicalCertificateDetailResponse,
            PatientSnapshot,
            ProfessionalSnapshot,
            UpdateMedicalLeaveDraftPayload,
        )
        from src.api.clinical_documents.domain.errors import ClinicalDocumentRuleError
        from src.api.errors import http_error
        from src.core import Err, Ok

        # 1. HTTP 409 hub codes must not be masked as CONFLICT
        req = Request({"type": "http", "method": "POST", "path": "/", "headers": []})
        req.state.correlation_id = str(uuid7())
        for code in (
            "MEDICAL_LEAVE_HUB_FORBIDDEN",
            "MEDICAL_CERTIFICATE_HUB_FORBIDDEN",
            "SPECIALIST_REFERRAL_HUB_FORBIDDEN",
        ):
            resp = await http_error(req, HTTPException(status_code=409, detail=code))
            self.assertEqual(resp.status_code, 409)
            self.assertIn(f'"code":"{code}"', bytes(resp.body).decode("utf-8"))

        # 2. Inactive account rejected on clinical_document_scope
        inactive_ctx = SimpleNamespace(account=SimpleNamespace(status="inactive"))
        with (
            patch(
                "src.api.clinical_documents.application.document_cases.authenticate",
                AsyncMock(return_value=Ok(SimpleNamespace(user_id=uuid7()))),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.account_context",
                AsyncMock(return_value=Ok(inactive_ctx)),
            ),
        ):
            scope_res = await clinical_document_scope(object(), "tok", uuid7())
            self.assertEqual(scope_res, Err(AccessDenied()))

        # 3. UpdateMedicalLeaveDraft with diagnosisText on include_diagnosis=False -> VALIDATION_ERROR (not NO_CHANGES)
        doc_id = uuid7()
        fake_doc = SimpleNamespace(
            id=doc_id,
            account_id=uuid7(),
            patient_id=uuid7(),
            document_type="medical_leave",
            status="draft",
            appointment_id=None,
            encounter_id=None,
            version=1,
        )
        fake_detail = SimpleNamespace(
            account_id=fake_doc.account_id,
            document_id=doc_id,
            scope="work",
            start_date=date(2026, 12, 27),
            end_date=date(2026, 12, 28),
            rest_days=2,
            include_diagnosis=False,
            diagnosis_text=None,
            recommendations=None,
        )
        owner_ctx = SimpleNamespace(
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            account=SimpleNamespace(
                id=fake_doc.account_id,
                status="active",
                time_zone="America/Caracas",
                enabled_specialty_modules=[],
            ),
            owner=True,
            device_status="active",
        )
        with (
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get_for_account_update",
                AsyncMock(return_value=fake_doc),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_medical_leave_details.get_for_document",
                AsyncMock(return_value=fake_detail),
            ),
        ):
            upd_res = await update_medical_leave_draft(
                object(),
                owner_ctx,
                doc_id,
                1,
                UpdateMedicalLeaveDraftPayload.model_validate(
                    {"diagnosisText": "Lumbalgia aguda"}
                ),
            )
            self.assertIsInstance(upd_res, Err)
            assert isinstance(upd_res, Err)
            self.assertEqual(
                upd_res.error, ClinicalDocumentRuleError("VALIDATION_ERROR", 1)
            )

        # 4. Multi-page PDF geometry, long void watermark wrapping, and paragraph preservation
        now = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
        long_body = "\n\n".join(
            f"Párrafo {i}: Paciente evaluado en consulta externa con evolución clínica estable y seguimiento ambulatorio indicado."
            for i in range(1, 55)
        )
        cert_doc = ClinicalDocumentResponse.model_validate(
            {
                "id": uuid7(),
                "accountId": uuid7(),
                "patientId": uuid7(),
                "documentType": "medical_certificate",
                "status": "voided",
                "draftAuthorUserId": uuid7(),
                "documentNumber": "CST-2026-000099",
                "issuedAt": now,
                "issuedDate": date(2026, 12, 27),
                "issuedTimeZone": "America/Caracas",
                "voidedAt": now,
                "voidReason": "Anulación por corrección extensa de datos administrativos y clínicos registrados en el borrador original. "
                * 3,
                "medicalCertificate": MedicalCertificateDetailResponse.model_validate(
                    {
                        "purpose": "Constancia extensa",
                        "certificateBody": long_body,
                        "recipient": "A quien corresponda",
                    }
                ),
                "templateVersion": "v1",
                "createdAt": now,
                "updatedAt": now,
                "version": 3,
            }
        )
        pdf_bytes = render_medical_certificate_pdf(
            cert_doc,
            verification_url="https://verify.example.test/v/cst99",
            preview_header=AccountHeaderSnapshot(
                account_id=cert_doc.account_id,
                display_name="Centro Médico Integral de Atención Ambulatoria Prolongada",
                location_name="Sede Principal",
                location_address="Av. Principal, Torre Salud, Piso 4",
                location_city="Caracas",
                location_state="Distrito Capital",
                location_country="VE",
            ),
            preview_professional=ProfessionalSnapshot(
                professional_id=uuid7(),
                user_id=uuid7(),
                public_name="Dra. Elena Vargas",
                license_mpps="MPPS-12345",
            ),
            preview_patient=PatientSnapshot(
                patient_id=cert_doc.patient_id,
                full_name="Carlos Pérez",
            ),
        )
        streams = [
            m.group(1).decode("latin-1")
            for m in re.finditer(
                rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.DOTALL
            )
        ]
        self.assertGreaterEqual(len(streams), 2)
        for stream in streams:
            for y_match in re.finditer(
                r"BT /F[12] \d+ Tf [\d.]+ ([\d.]+) Td \((.*?)\) Tj ET", stream
            ):
                y_val = float(y_match.group(1))
                # Footer text lives below footer_top=152; body lines must never enter [152.0, 161.9]
                self.assertFalse(
                    152.0 <= y_val < 162.0, f"Body line collided with footer: y={y_val}"
                )

        # 5. Exact-fill single block (34 lines == first_capacity) must NOT emit a ghost blank Page 2
        from src.core.services.clinical_document_renderer import (
            DocumentTextBlock,
            RenderedDocumentLayout,
            _build_body_blocks,
            _paginate_body,
            render_clinical_document_pdf,
        )

        exact_layout = RenderedDocumentLayout(
            title="CONSTANCIA MÉDICA",
            subtitle="Constancia médica",
            copy_label="Original del paciente",
            document_number="CST-2026-000100",
            issued_date_label="2026-12-27",
            template_version="v1",
            watermark_text=None,
            account_lines=("Consultorio", "Sede", "Caracas"),
            metadata_lines=(
                "Médico: Dra. Vargas",
                "Paciente: Carlos Pérez",
                "Cédula: V-123",
                "Fecha: 2026-12-27",
            ),
            blocks=(
                DocumentTextBlock(
                    heading="Constancia clínica",
                    lines=tuple(f"Línea {i}" for i in range(1, 34)),
                ),
            ),
            signature_heading="Firma",
            signature_lines=("Dra. Vargas",),
            qr_payload=None,
            qr_caption="Verificar",
        )
        exact_pdf = render_clinical_document_pdf(exact_layout)
        exact_streams = [
            m.group(1).decode("latin-1")
            for m in re.finditer(
                rb"stream\r?\n(.*?)\r?\nendstream", exact_pdf, re.DOTALL
            )
        ]
        self.assertEqual(len(exact_streams), 1)
        paginated = _paginate_body(
            _build_body_blocks(
                RenderedDocumentLayout(
                    title="T",
                    subtitle="S",
                    copy_label="C",
                    document_number="N",
                    issued_date_label="D",
                    template_version="v1",
                    watermark_text=None,
                    account_lines=("A",),
                    metadata_lines=("M",),
                    blocks=(
                        DocumentTextBlock(
                            heading="B1", lines=tuple(f"L{i}" for i in range(1, 10))
                        ),
                        DocumentTextBlock(heading="B2", lines=("X1",)),
                    ),
                    signature_heading="F",
                    signature_lines=("S",),
                    qr_payload=None,
                    qr_caption="Q",
                )
            ),
            10,
            10,
        )
        self.assertEqual(len(paginated), 2)
        self.assertTrue(paginated[1][0].text)


if __name__ == "__main__":
    unittest.main()
