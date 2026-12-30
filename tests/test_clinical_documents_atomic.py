import unittest
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    ClinicalDocumentPermissions,
    ProfessionalResponse,
)
from src.api.accounts.domain.policies import operation_policies, policy_allows
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_documents.application.artifact_cases import (
    render_and_store_artifact,
)
from src.api.clinical_documents.application.document_cases import (
    create_and_emit_clinical_document,
)
from src.api.clinical_documents.application.offline_cases import (
    apply_clinical_document_operation,
    validate_offline_submission,
)
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentResponse,
    CreateAndEmitClinicalDocumentPayload,
    CreateMedicalLeaveDraftPayload,
    CreateVaccinationCertificateDraftPayload,
    GuardianSnapshot,
    PatientSnapshot,
    VaccinationSnapshot,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
)
from src.api.encounters.application.encounters_cases import valid_encounter_for_record
from src.api.sync.application.capabilities_cases import get_capabilities
from src.api.sync.application.operations_cases import accept_operation
from src.api.sync.domain.operations import OperationEnvelope
from src.core import Err, Ok
from src.core.constants import ONLINE_ONLY_DOCUMENT_ACTIONS
from src.core.utils.utils import Empty

USER_ID = UUID("019c0000-0000-7000-8000-0000000000a1")
ASSISTANT_ID = UUID("019c0000-0000-7000-8000-0000000000a4")
ACCOUNT_ID = UUID("019c0000-0000-7000-8000-0000000000a2")
PROFESSIONAL_ID = UUID("019c0000-0000-7000-8000-0000000000b1")
PATIENT_ID = UUID("019c0000-0000-7000-8000-0000000000c1")
ENCOUNTER_ID = UUID("019c0000-0000-7000-8000-0000000000e1")


def _context(
    *,
    owner: bool = True,
    modules: list[str] | None = None,
    doc_perms: ClinicalDocumentPermissions | None = None,
) -> AccountContext:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=USER_ID if owner else ASSISTANT_ID,
            device_id=uuid7(),
            token_id=uuid7(),
        ),
        account=AccountResponse(
            id=ACCOUNT_ID,
            kind="independent",
            owner_user_id=USER_ID,
            display_name="Consulta Medicina General",
            time_zone="America/Caracas",
            location_name="Consultorio Principal",
            location_address="Av. Principal 123",
            location_country="VE",
            location_state="Miranda",
            location_city="Caracas",
            status="active",
            no_show_grace_minutes=15,
            enabled_specialty_modules=modules or [],
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=owner,
        clinical_document_permissions=doc_perms or ClinicalDocumentPermissions(),
    )


def _professional() -> ProfessionalResponse:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    return ProfessionalResponse(
        id=PROFESSIONAL_ID,
        user_id=USER_ID,
        public_name="Dra. Elena Vargas",
        license_mpps="MPPS-12345",
        medical_board_number="CMDF-9876",
        specialty_title="Medicina General",
        professional_subtitle="Atención Primaria",
        status="active",
        created_at=now,
        updated_at=now,
        version=1,
    )


def _sample_drafts() -> dict[str, dict[str, object]]:
    return {
        "prescription": {
            "patientId": str(PATIENT_ID),
            "encounterId": str(ENCOUNTER_ID),
            "items": [
                {
                    "medicationName": "Amoxicilina",
                    "strength": "500 mg",
                    "dosageInstructions": "1 cápsula cada 8 horas por 7 días",
                }
            ],
            "generalInstructions": "Completar esquema antibiótico.",
        },
        "diagnostic_order": {
            "patientId": str(PATIENT_ID),
            "clinicalReason": "Control metabólico anual",
            "items": [{"examName": "Hematología completa"}],
        },
        "informed_consent": {
            "patientId": str(PATIENT_ID),
            "procedureName": "Exodoncia pieza 38",
            "teethFdi": [38],
            "specificRisks": "Dolor postoperatorio, edema, sangrado leve.",
            "alternativesDiscussed": "Observación clínica periódica.",
        },
        "parent_guidance": {
            "patientId": str(PATIENT_ID),
            "safetyNettingNotes": "Acudir a urgencias si fiebre >39°C persistente.",
            "anticipatoryGuidanceNotes": "Hidratación oral frecuente.",
        },
        "vaccination_certificate": {
            "patientId": str(PATIENT_ID),
            "scheduleProfile": "ve_pai_svpp",
        },
        "medical_leave": {
            "patientId": str(PATIENT_ID),
            "encounterId": str(ENCOUNTER_ID),
            "scope": "work",
            "startDate": "2026-12-30",
            "endDate": "2027-01-02",
            "includeDiagnosis": True,
            "diagnosisText": "Faringoamigdalitis aguda",
            "recommendations": "Reposo relativo e hidratación.",
        },
        "medical_certificate": {
            "patientId": str(PATIENT_ID),
            "purpose": "Constancia de aptitud laboral",
            "certificateBody": "Paciente evaluado en consulta sin contraindicación.",
            "recipient": "Departamento de Recursos Humanos",
        },
        "specialist_referral": {
            "patientId": str(PATIENT_ID),
            "targetSpecialty": "Cardiología",
            "priority": "priority",
            "referralReason": "Evaluación de hipertensión de reciente diagnóstico",
            "clinicalSummary": "PA sostenida 150/95 mmHg en dos controles.",
        },
    }


class CreateAndEmitClinicalDocumentPayloadTests(unittest.TestCase):
    def test_discriminated_payload_validates_all_eight_document_types(self):
        for doc_type, draft in _sample_drafts().items():
            with self.subTest(document_type=doc_type):
                parsed = CreateAndEmitClinicalDocumentPayload.model_validate(
                    {"documentType": doc_type, "draft": draft}
                )
                self.assertEqual(parsed.document_type, doc_type)
                self.assertEqual(parsed.draft.patient_id, PATIENT_ID)
                dumped = parsed.model_dump(mode="json", by_alias=True)
                self.assertEqual(dumped["documentType"], doc_type)
                self.assertEqual(dumped["draft"]["patientId"], str(PATIENT_ID))
                for key in draft:
                    self.assertIn(key, dumped["draft"])

    def test_rejects_mismatched_draft_type_and_forged_fields(self):
        # parent_guidance missing safety/anticipatory notes MUST fail (never fall through to vaccination_certificate).
        with self.assertRaises(ValidationError):
            CreateAndEmitClinicalDocumentPayload.model_validate(
                {
                    "documentType": "parent_guidance",
                    "draft": {
                        "patientId": str(PATIENT_ID),
                        "generalInstructions": "Solo notas generales",
                    },
                }
            )

        # Mismatched documentType vs draft payload fields.
        with self.assertRaises(ValidationError):
            CreateAndEmitClinicalDocumentPayload.model_validate(
                {
                    "documentType": "prescription",
                    "draft": _sample_drafts()["medical_leave"],
                }
            )

        # Mismatched programmatic BaseModel instance.
        with self.assertRaises(ValidationError):
            CreateAndEmitClinicalDocumentPayload(
                document_type="prescription",
                draft=CreateVaccinationCertificateDraftPayload(patient_id=PATIENT_ID),
            )

        # Extra forged issuance fields rejected.
        with self.assertRaises(ValidationError):
            CreateAndEmitClinicalDocumentPayload.model_validate(
                {
                    "documentType": "medical_leave",
                    "draft": _sample_drafts()["medical_leave"],
                    "documentNumber": "REP-2026-000001",
                }
            )

    def test_policy_constants_and_capabilities_wire_as_online_only_owner_action(self):
        self.assertIn("CreateAndEmitClinicalDocument", ONLINE_ONLY_DOCUMENT_ACTIONS)
        caps = get_capabilities().value
        self.assertIn("CreateAndEmitClinicalDocument", caps.operation_catalog)
        self.assertIn("CreateAndEmitClinicalDocument", caps.online_only_actions)
        policy = operation_policies()["CreateAndEmitClinicalDocument"]
        self.assertTrue(policy.owner_only)
        self.assertEqual(policy.object_rule, "clinical_document")
        self.assertTrue(
            policy_allows(_context(owner=True), "CreateAndEmitClinicalDocument")
        )
        self.assertFalse(
            policy_allows(
                _context(
                    owner=False,
                    doc_perms=ClinicalDocumentPermissions(
                        clinical_documents_read="granted",
                        clinical_documents_draft="granted",
                    ),
                ),
                "CreateAndEmitClinicalDocument",
            )
        )
        offline_err = validate_offline_submission(
            "CreateAndEmitClinicalDocument", offline_queued=True
        )
        self.assertIsInstance(offline_err, Err)
        assert isinstance(offline_err, Err)
        self.assertEqual(offline_err.error.code, "ONLINE_ONLY_ACTION")


class CreateAndEmitClinicalDocumentCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_eight_types_emit_atomically_with_pending_artifacts_and_no_storage_io(
        self,
    ):
        now = datetime(2026, 12, 30, 16, 0, tzinfo=UTC)
        today = date(2026, 12, 30)
        expected_prefixes = {
            "prescription": ("REC-2026-000001", ["pharmacy", "patient"]),
            "diagnostic_order": ("ORD-2026-000001", ["diagnostic_order"]),
            "informed_consent": ("CON-2026-000001", ["informed_consent"]),
            "parent_guidance": ("GUI-2026-000001", ["parent_guidance"]),
            "vaccination_certificate": (
                "VAC-2026-000001",
                ["vaccination_certificate"],
            ),
            "medical_leave": ("REP-2026-000001", ["medical_leave"]),
            "medical_certificate": ("CST-2026-000001", ["medical_certificate"]),
            "specialist_referral": ("REF-2026-000001", ["specialist_referral"]),
        }
        ctx = _context(owner=True, modules=["pediatrics", "dentistry"])
        patient_snap = PatientSnapshot(
            patient_id=PATIENT_ID,
            full_name="Sofía Pérez",
            birth_date=date(2018, 5, 10),
            sex_at_birth="female",
            document_label="V-25000001",
        )
        vac_snap = VaccinationSnapshot(
            schedule_profile="ve_pai_svpp",
            schedule_version="2026.1",
            evaluated_on=today,
            doses=[],
            vaccination_summary=[],
        )

        for doc_type, draft in _sample_drafts().items():
            with self.subTest(document_type=doc_type):
                payload = CreateAndEmitClinicalDocumentPayload.model_validate(
                    {"documentType": doc_type, "draft": draft}
                )
                doc_id = uuid7()
                storage_save_spy = AsyncMock()
                history_mock = AsyncMock()
                timeline_mock = AsyncMock()
                added_docs: list[object] = []

                async def fake_add_doc(_db, doc):
                    added_docs.append(doc)

                with ExitStack() as stack:
                    for ctx_mgr in (
                        patch(
                            "src.api.clinical_documents.application.document_cases.own_professional",
                            new=AsyncMock(return_value=Ok(_professional())),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.account_professional",
                            new=AsyncMock(return_value=Ok(_professional())),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_documents.get",
                            new=AsyncMock(return_value=Empty),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                            new=AsyncMock(
                                return_value=SimpleNamespace(patient_id=PATIENT_ID)
                            ),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.encounter_appointment",
                            new=AsyncMock(return_value=True),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.valid_encounter_for_record",
                            new=AsyncMock(return_value=True),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                            new=AsyncMock(return_value=Ok(patient_snap)),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.build_guardian_snapshot",
                            new=AsyncMock(
                                return_value=GuardianSnapshot(
                                    contact_person_id=uuid7(),
                                    full_name="María Pérez",
                                    relationship_kind="mother",
                                    phone="+584121112233",
                                )
                            ),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.build_vaccination_snapshot",
                            new=AsyncMock(return_value=vac_snap),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.clinical_server_time",
                            new=AsyncMock(return_value=now),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.clinical_date",
                            new=AsyncMock(return_value=today),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                            new=AsyncMock(return_value=1),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_documents.add",
                            new=fake_add_doc,
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_rx_items.replace_for_document",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_order_items.replace_for_document",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_medical_leave_details.upsert_for_document",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_medical_certificate_details.upsert_for_document",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_specialist_referral_details.upsert_for_document",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.dao_artifacts.add_many",
                            new=AsyncMock(),
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases._record_history",
                            new=history_mock,
                        ),
                        patch(
                            "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                            new=timeline_mock,
                        ),
                        patch(
                            "src.core.services.report_storage.save",
                            new=storage_save_spy,
                        ),
                    ):
                        stack.enter_context(ctx_mgr)
                    result = await create_and_emit_clinical_document(
                        AsyncMock(),
                        ctx,
                        payload,
                        document_id=doc_id,
                        operation_id=uuid7(),
                    )

                self.assertIsInstance(result, Ok)
                assert isinstance(result, Ok)
                state = result.value
                expected_number, expected_copies = expected_prefixes[doc_type]
                self.assertEqual(state.id, doc_id)
                self.assertEqual(state.document_type, doc_type)
                self.assertEqual(state.status, "issued")
                self.assertEqual(state.version, 1)
                self.assertEqual(state.document_number, expected_number)
                self.assertEqual(state.issued_at, now)
                self.assertIsNotNone(state.header_snapshot)
                self.assertIsNotNone(state.professional_snapshot)
                self.assertIsNotNone(state.patient_snapshot)
                self.assertEqual(
                    [art.copy_kind for art in state.artifacts], expected_copies
                )
                self.assertTrue(all(art.status == "pending" for art in state.artifacts))
                # D03: zero object storage I/O inside create-and-emit transaction.
                storage_save_spy.assert_not_awaited()
                history_mock.assert_awaited_once()
                self.assertEqual(
                    history_mock.await_args.kwargs["event_kind"], "issued"
                )
                timeline_mock.assert_awaited_once()
                # QR hash must exist on all types except informed_consent (D40).
                self.assertEqual(len(added_docs), 1)
                if doc_type == "informed_consent":
                    self.assertIsNone(added_docs[0].qr_token_hash)
                else:
                    self.assertIsNotNone(added_docs[0].qr_token_hash)

    async def test_validation_and_d58_d62_guards_never_consume_sequence_or_write_rows(
        self,
    ):
        seq_mock = AsyncMock(return_value=1)
        add_doc_mock = AsyncMock()
        leave_payload = CreateAndEmitClinicalDocumentPayload.model_validate(
            {"documentType": "medical_leave", "draft": _sample_drafts()["medical_leave"]}
        )

        # 1. Assistant denied before any DB read/sequence.
        denied = await create_and_emit_clinical_document(
            AsyncMock(),
            _context(
                owner=False,
                doc_perms=ClinicalDocumentPermissions(
                    clinical_documents_draft="granted",
                    clinical_documents_read="granted",
                ),
            ),
            leave_payload,
            document_id=uuid7(),
        )
        self.assertIsInstance(denied, Err)
        self.assertIsInstance(denied.error, AccessDenied)

        # 2. Disabled dentistry module blocks informed_consent before sequence.
        con_payload = CreateAndEmitClinicalDocumentPayload.model_validate(
            {
                "documentType": "informed_consent",
                "draft": _sample_drafts()["informed_consent"],
            }
        )
        no_dentistry = await create_and_emit_clinical_document(
            AsyncMock(),
            _context(owner=True, modules=[]),
            con_payload,
            document_id=uuid7(),
        )
        self.assertIsInstance(no_dentistry, Err)
        self.assertIsInstance(no_dentistry.error, AccessDenied)

        # 3. D58/D62: confidential or entered-in-error encounter rejected BEFORE sequence.
        with (
            patch(
                "src.api.clinical_documents.application.document_cases.own_professional",
                new=AsyncMock(return_value=Ok(_professional())),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.account_professional",
                new=AsyncMock(return_value=Ok(_professional())),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.valid_encounter_for_record",
                new=AsyncMock(return_value=False),
            ) as enc_check,
            patch(
                "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                new=seq_mock,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.add",
                new=add_doc_mock,
            ),
        ):
            bad_enc = await create_and_emit_clinical_document(
                AsyncMock(), _context(owner=True), leave_payload, document_id=uuid7()
            )
        self.assertIsInstance(bad_enc, Err)
        assert isinstance(bad_enc.error, ClinicalDocumentRuleError)
        self.assertEqual(bad_enc.error.code, "INVALID_ENCOUNTER_LINK")
        enc_check.assert_awaited_once()
        self.assertIs(enc_check.await_args.kwargs["include_confidential"], False)
        seq_mock.assert_not_awaited()
        add_doc_mock.assert_not_awaited()

        # 4. Missing QR signing key rejected BEFORE sequence.
        with (
            patch(
                "src.api.clinical_documents.application.document_cases.own_professional",
                new=AsyncMock(return_value=Ok(_professional())),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.account_professional",
                new=AsyncMock(return_value=Ok(_professional())),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.encounter_appointment",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.valid_encounter_for_record",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                new=AsyncMock(
                    return_value=Ok(
                        PatientSnapshot(patient_id=PATIENT_ID, full_name="Paciente")
                    )
                ),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_server_time",
                new=AsyncMock(return_value=datetime(2026, 12, 30, 16, 0, tzinfo=UTC)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.clinical_date",
                new=AsyncMock(return_value=date(2026, 12, 30)),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.derive_document_qr_token",
                return_value=None,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                new=seq_mock,
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.add",
                new=add_doc_mock,
            ),
        ):
            no_qr = await create_and_emit_clinical_document(
                AsyncMock(), _context(owner=True), leave_payload, document_id=uuid7()
            )
        self.assertIsInstance(no_qr, Err)
        assert isinstance(no_qr.error, ClinicalDocumentRuleError)
        self.assertEqual(no_qr.error.code, "QR_SIGNING_KEY_NOT_CONFIGURED")
        seq_mock.assert_not_awaited()
        add_doc_mock.assert_not_awaited()

        # 5. Cross-account document_id collision returns uniform 404.
        with (
            patch(
                "src.api.clinical_documents.application.document_cases.own_professional",
                new=AsyncMock(return_value=Ok(_professional())),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.account_professional",
                new=AsyncMock(return_value=Ok(_professional())),
            ),
            patch(
                "src.api.clinical_documents.application.document_cases.dao_documents.get",
                new=AsyncMock(
                    return_value=SimpleNamespace(account_id=uuid7(), version=1)
                ),
            ),
        ):
            cross = await create_and_emit_clinical_document(
                AsyncMock(), _context(owner=True), leave_payload, document_id=uuid7()
            )
        self.assertIsInstance(cross, Err)
        self.assertIsInstance(cross.error, ClinicalDocumentNotFound)

    async def test_offline_cases_rejects_nonzero_expected_version(self):
        payload = CreateAndEmitClinicalDocumentPayload(
            document_type="medical_leave",
            draft=CreateMedicalLeaveDraftPayload.model_validate(
                _sample_drafts()["medical_leave"]
            ),
        )
        res = await apply_clinical_document_operation(
            AsyncMock(),
            _context(owner=True),
            "CreateAndEmitClinicalDocument",
            uuid7(),
            1,
            payload,
        )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertEqual(res.error.code, "VALIDATION_ERROR")

    async def test_accept_operation_emits_rx_and_leave_and_renders_pdf_outside_tx(self):
        now = datetime(2026, 12, 30, 17, 0, tzinfo=UTC)
        today = date(2026, 12, 30)
        ctx = _context(owner=True)
        head = SimpleNamespace(
            account_id=ACCOUNT_ID,
            last_sequence=0,
            retained_from_sequence=0,
            permission_epoch=1,
            date_added=now,
            date_updated=now,
        )
        patient_snap = PatientSnapshot(
            patient_id=PATIENT_ID,
            full_name="Carlos Mendoza",
            birth_date=date(1990, 4, 15),
            sex_at_birth="male",
            document_label="V-20111222",
        )
        stored_docs: dict[UUID, object] = {}
        stored_rx: dict[UUID, list[object]] = {}
        stored_leaves: dict[UUID, object] = {}
        stored_artifacts: dict[tuple[UUID, str], object] = {}
        receipts_store: dict[UUID, SimpleNamespace] = {}
        seq_counter: dict[str, int] = {}
        tx_entries = 0

        @asynccontextmanager
        async def fake_tx(_db):
            nonlocal tx_entries
            tx_entries += 1
            yield

        async def fake_next_seq(_db, _acc, doc_type, _year, _now):
            seq_counter[doc_type] = seq_counter.get(doc_type, 0) + 1
            return seq_counter[doc_type]

        async def fake_add_doc(_db, doc):
            stored_docs[doc.id] = doc

        async def fake_replace_rx(_db, _acc, doc_id, items):
            stored_rx[doc_id] = list(items)

        async def fake_upsert_leave(_db, detail):
            stored_leaves[detail.document_id] = detail

        async def fake_add_artifacts(_db, artifacts):
            for art in artifacts:
                stored_artifacts[(art.document_id, art.copy_kind)] = art

        async def fake_receipt_get(_db, *, where, **_kwargs):
            return receipts_store.get(where["operation_id"], Empty)

        async def fake_receipt_record(_db, values, *, commit=True, flush=True):
            self.assertFalse(commit)
            receipts_store[values["operation_id"]] = SimpleNamespace(**values)

        rx_op_id, rx_doc_id = uuid7(), uuid7()
        rep_op_id, rep_doc_id = uuid7(), uuid7()
        rx_env = OperationEnvelope.model_validate(
            {
                "operationId": str(rx_op_id),
                "contractVersion": 1,
                "action": "CreateAndEmitClinicalDocument",
                "entityKey": str(rx_doc_id),
                "expectedVersion": 0,
                "payload": {
                    "documentType": "prescription",
                    "draft": _sample_drafts()["prescription"],
                },
            }
        )
        rep_env = OperationEnvelope.model_validate(
            {
                "operationId": str(rep_op_id),
                "contractVersion": 1,
                "action": "CreateAndEmitClinicalDocument",
                "entityKey": str(rep_doc_id),
                "expectedVersion": 0,
                "payload": {
                    "documentType": "medical_leave",
                    "draft": _sample_drafts()["medical_leave"],
                },
            }
        )

        changes_mock = AsyncMock()
        with ExitStack() as stack:
            for ctx_mgr in (
                patch(
                    "src.api.sync.application.operations_cases.transaction",
                    new=fake_tx,
                ),
                patch(
                    "src.api.sync.application.operations_cases.authorized_context",
                    new=AsyncMock(return_value=Ok((ctx, head))),
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_heads.get_server_time",
                    new=AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_heads.advance",
                    new=AsyncMock(return_value=1),
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_receipts.get_by",
                    new=fake_receipt_get,
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_receipts.record",
                    new=fake_receipt_record,
                ),
                patch(
                    "src.api.sync.application.operations_cases.dao_changes.append_many",
                    new=changes_mock,
                ),
                patch(
                    "src.api.sync.application.operations_cases.record_operation",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.own_professional",
                    new=AsyncMock(return_value=Ok(_professional())),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.account_professional",
                    new=AsyncMock(return_value=Ok(_professional())),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.get",
                    new=AsyncMock(return_value=Empty),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                    new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.encounter_appointment",
                    new=AsyncMock(return_value=True),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.valid_encounter_for_record",
                    new=AsyncMock(return_value=True),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                    new=AsyncMock(return_value=Ok(patient_snap)),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_server_time",
                    new=AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_date",
                    new=AsyncMock(return_value=today),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                    new=fake_next_seq,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.add",
                    new=fake_add_doc,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_rx_items.replace_for_document",
                    new=fake_replace_rx,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_medical_leave_details.upsert_for_document",
                    new=fake_upsert_leave,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_artifacts.add_many",
                    new=fake_add_artifacts,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases._record_history",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                    new=AsyncMock(),
                ),
            ):
                stack.enter_context(ctx_mgr)
            rx_first = await accept_operation(
                AsyncMock(), "ngt_dummy", ACCOUNT_ID, rx_env, uuid7()
            )
            rx_replay = await accept_operation(
                AsyncMock(), "ngt_dummy", ACCOUNT_ID, rx_env, uuid7()
            )
            rep_first = await accept_operation(
                AsyncMock(), "ngt_dummy", ACCOUNT_ID, rep_env, uuid7()
            )

        self.assertEqual(tx_entries, 3)
        self.assertIsInstance(rx_first, Ok)
        assert isinstance(rx_first, Ok)
        self.assertEqual(rx_first.value.status, "accepted")
        assert isinstance(rx_first.value.state, ClinicalDocumentResponse)
        self.assertEqual(rx_first.value.state.document_number, "REC-2026-000001")
        self.assertEqual(rx_first.value.state.status, "issued")

        self.assertIsInstance(rx_replay, Ok)
        assert isinstance(rx_replay, Ok)
        self.assertEqual(rx_replay.value.status, "duplicate")
        self.assertEqual(rx_replay.value.entity_version, 1)

        self.assertIsInstance(rep_first, Ok)
        assert isinstance(rep_first, Ok)
        self.assertEqual(rep_first.value.status, "accepted")
        assert isinstance(rep_first.value.state, ClinicalDocumentResponse)
        self.assertEqual(rep_first.value.state.document_number, "REP-2026-000001")
        self.assertEqual(changes_mock.await_count, 2)

        # Now render PDFs on demand outside the emit transaction via render_and_store_artifact.
        saved_blobs: dict[UUID, bytes] = {}

        async def fake_storage_save(account_id: UUID, artifact_id: UUID, content: bytes) -> str:
            saved_blobs[artifact_id] = content
            return f"local://{account_id}/{artifact_id}"

        with (
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_documents.get_for_account",
                side_effect=lambda _db, _acc, doc_id: stored_docs.get(doc_id),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.get_for_document_copy_update",
                side_effect=lambda _db, _acc, doc_id, copy_kind, _tpl: stored_artifacts.get(
                    (doc_id, copy_kind)
                ),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_rx_items.list_for_document",
                side_effect=lambda _db, _acc, doc_id: stored_rx.get(doc_id, []),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_medical_leave_details.get_for_document",
                side_effect=lambda _db, _acc, doc_id: stored_leaves.get(doc_id),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.clinical_server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.clinical_documents.application.artifact_cases.dao_artifacts.flush",
                new=AsyncMock(),
            ),
        ):
            rx_pdf = await render_and_store_artifact(
                AsyncMock(),
                ACCOUNT_ID,
                rx_doc_id,
                "patient",
                storage_save=fake_storage_save,
            )
            rep_pdf = await render_and_store_artifact(
                AsyncMock(),
                ACCOUNT_ID,
                rep_doc_id,
                "medical_leave",
                storage_save=fake_storage_save,
            )

        self.assertIsInstance(rx_pdf, Ok)
        assert isinstance(rx_pdf, Ok)
        self.assertEqual(rx_pdf.value.status, "ready")
        self.assertEqual(rx_pdf.value.content_type, "application/pdf")
        self.assertTrue(saved_blobs[rx_pdf.value.id].startswith(b"%PDF-"))

        self.assertIsInstance(rep_pdf, Ok)
        assert isinstance(rep_pdf, Ok)
        self.assertEqual(rep_pdf.value.status, "ready")
        self.assertEqual(rep_pdf.value.content_type, "application/pdf")
        self.assertTrue(saved_blobs[rep_pdf.value.id].startswith(b"%PDF-"))

    async def test_edge_cases_leave_no_diagnosis_adult_vac_identifier_forwarding_and_pediatrics_guard(
        self,
    ):
        now = datetime(2026, 12, 30, 17, 30, tzinfo=UTC)
        today = date(2026, 12, 30)
        seq_mock = AsyncMock(return_value=1)

        # 1. Missing pediatrics module blocks both parent_guidance and vaccination_certificate before sequence.
        for ped_type in ("parent_guidance", "vaccination_certificate"):
            with self.subTest(blocked_ped_type=ped_type):
                ped_payload = CreateAndEmitClinicalDocumentPayload.model_validate(
                    {"documentType": ped_type, "draft": _sample_drafts()[ped_type]}
                )
                with patch(
                    "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                    new=seq_mock,
                ):
                    res = await create_and_emit_clinical_document(
                        AsyncMock(),
                        _context(owner=True, modules=[]),
                        ped_payload,
                        document_id=uuid7(),
                    )
                self.assertIsInstance(res, Err)
                self.assertIsInstance(res.error, AccessDenied)
        seq_mock.assert_not_awaited()

        # 2. medical_leave with includeDiagnosis=False + selectedPatientIdentifierId forwarding.
        selected_id = uuid7()
        leave_no_diag = CreateAndEmitClinicalDocumentPayload.model_validate(
            {
                "documentType": "medical_leave",
                "selectedPatientIdentifierId": str(selected_id),
                "draft": {
                    "patientId": str(PATIENT_ID),
                    "scope": "work",
                    "startDate": "2026-12-30",
                    "endDate": "2027-01-01",
                    "includeDiagnosis": False,
                    "recommendations": "Reposo domiciliario.",
                },
            }
        )
        adult_snap = PatientSnapshot(
            patient_id=PATIENT_ID,
            full_name="Andrés Bolívar",
            birth_date=date(1985, 3, 20),
            sex_at_birth="male",
            document_label="V-16555000",
        )
        snap_mock = AsyncMock(return_value=Ok(adult_snap))
        leave_upsert_spy = AsyncMock()
        with ExitStack() as stack:
            for cm in (
                patch(
                    "src.api.clinical_documents.application.document_cases.own_professional",
                    new=AsyncMock(return_value=Ok(_professional())),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.account_professional",
                    new=AsyncMock(return_value=Ok(_professional())),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.get",
                    new=AsyncMock(return_value=Empty),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                    new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.encounter_appointment",
                    new=AsyncMock(return_value=True),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                    new=snap_mock,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_server_time",
                    new=AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_date",
                    new=AsyncMock(return_value=today),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                    new=AsyncMock(return_value=2),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.add",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_medical_leave_details.upsert_for_document",
                    new=leave_upsert_spy,
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_artifacts.add_many",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases._record_history",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                    new=AsyncMock(),
                ),
            ):
                stack.enter_context(cm)
            leave_res = await create_and_emit_clinical_document(
                AsyncMock(), _context(owner=True), leave_no_diag, document_id=uuid7()
            )
        self.assertIsInstance(leave_res, Ok)
        assert isinstance(leave_res, Ok)
        self.assertEqual(leave_res.value.document_number, "REP-2026-000002")
        self.assertIsNotNone(leave_res.value.medical_leave)
        assert leave_res.value.medical_leave is not None
        self.assertFalse(leave_res.value.medical_leave.include_diagnosis)
        self.assertIsNone(leave_res.value.medical_leave.diagnosis_text)
        snap_mock.assert_awaited_once()
        self.assertEqual(
            snap_mock.await_args.kwargs["selected_patient_identifier_id"], selected_id
        )
        leave_upsert_spy.assert_awaited_once()

        # 3. Adult vaccination_certificate emits without guardian_snapshot.
        vac_payload = CreateAndEmitClinicalDocumentPayload.model_validate(
            {
                "documentType": "vaccination_certificate",
                "draft": _sample_drafts()["vaccination_certificate"],
            }
        )
        vac_snap = VaccinationSnapshot(
            schedule_profile="ve_pai_svpp",
            schedule_version="2026.1",
            evaluated_on=today,
            doses=[],
            vaccination_summary=[],
        )
        with ExitStack() as stack:
            for cm in (
                patch(
                    "src.api.clinical_documents.application.document_cases.own_professional",
                    new=AsyncMock(return_value=Ok(_professional())),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.account_professional",
                    new=AsyncMock(return_value=Ok(_professional())),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.get",
                    new=AsyncMock(return_value=Empty),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.lock_clinical_patient",
                    new=AsyncMock(return_value=SimpleNamespace(patient_id=PATIENT_ID)),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.encounter_appointment",
                    new=AsyncMock(return_value=True),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.build_patient_snapshot",
                    new=AsyncMock(return_value=Ok(adult_snap)),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.build_guardian_snapshot",
                    new=AsyncMock(return_value=None),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.build_vaccination_snapshot",
                    new=AsyncMock(return_value=vac_snap),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_server_time",
                    new=AsyncMock(return_value=now),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.clinical_date",
                    new=AsyncMock(return_value=today),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_sequences.next_value",
                    new=AsyncMock(return_value=3),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_documents.add",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.dao_artifacts.add_many",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases._record_history",
                    new=AsyncMock(),
                ),
                patch(
                    "src.api.clinical_documents.application.document_cases.project_stage3_entry",
                    new=AsyncMock(),
                ),
            ):
                stack.enter_context(cm)
            vac_res = await create_and_emit_clinical_document(
                AsyncMock(),
                _context(owner=True, modules=["pediatrics"]),
                vac_payload,
                document_id=uuid7(),
            )
        self.assertIsInstance(vac_res, Ok)
        assert isinstance(vac_res, Ok)
        self.assertEqual(vac_res.value.document_number, "VAC-2026-000003")
        self.assertIsNone(vac_res.value.guardian_snapshot)

    async def test_valid_encounter_for_record_direct_d58_d62_matrix(self):
        # None encounter_id -> False
        self.assertFalse(
            await valid_encounter_for_record(AsyncMock(), ACCOUNT_ID, PATIENT_ID, None)
        )

        # Open valid non-confidential encounter -> True
        open_row = SimpleNamespace(
            patient_id=PATIENT_ID,
            record_status="valid",
            clinical_lock_status="open",
            is_adolescent_confidential=False,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            new=AsyncMock(return_value=open_row),
        ):
            self.assertTrue(
                await valid_encounter_for_record(
                    AsyncMock(), ACCOUNT_ID, PATIENT_ID, ENCOUNTER_ID
                )
            )

        # Closed valid non-confidential encounter -> True (D62 allows post-closure links)
        closed_row = SimpleNamespace(
            patient_id=PATIENT_ID,
            record_status="valid",
            clinical_lock_status="closed",
            is_adolescent_confidential=False,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            new=AsyncMock(return_value=closed_row),
        ):
            self.assertTrue(
                await valid_encounter_for_record(
                    AsyncMock(), ACCOUNT_ID, PATIENT_ID, ENCOUNTER_ID
                )
            )

        # Entered-in-error encounter -> False (D62 forbids links to invalidated encounters)
        void_row = SimpleNamespace(
            patient_id=PATIENT_ID,
            record_status="entered-in-error",
            clinical_lock_status="closed",
            is_adolescent_confidential=False,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            new=AsyncMock(return_value=void_row),
        ):
            self.assertFalse(
                await valid_encounter_for_record(
                    AsyncMock(), ACCOUNT_ID, PATIENT_ID, ENCOUNTER_ID
                )
            )

        # Confidential encounter -> False by default (D58), True only when include_confidential=True
        conf_row = SimpleNamespace(
            patient_id=PATIENT_ID,
            record_status="valid",
            clinical_lock_status="open",
            is_adolescent_confidential=True,
        )
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            new=AsyncMock(return_value=conf_row),
        ):
            self.assertFalse(
                await valid_encounter_for_record(
                    AsyncMock(),
                    ACCOUNT_ID,
                    PATIENT_ID,
                    ENCOUNTER_ID,
                    include_confidential=False,
                )
            )
            self.assertTrue(
                await valid_encounter_for_record(
                    AsyncMock(),
                    ACCOUNT_ID,
                    PATIENT_ID,
                    ENCOUNTER_ID,
                    include_confidential=True,
                )
            )

        # Missing or wrong patient -> False
        with patch(
            "src.api.encounters.application.encounters_cases.dao_encounters.get_by",
            new=AsyncMock(return_value=Empty),
        ):
            self.assertFalse(
                await valid_encounter_for_record(
                    AsyncMock(), ACCOUNT_ID, PATIENT_ID, ENCOUNTER_ID
                )
            )


if __name__ == "__main__":
    unittest.main()
