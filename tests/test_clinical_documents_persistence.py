import asyncio
import os
import runpy
import subprocess
import sys
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid7

import asyncpg
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    AuthenticatedActor,
    ClinicalDocumentPermissions,
)
from src.api.accounts.domain.errors import AccountRuleError
from src.api.authorization.domain.errors import AccessDenied
from src.api.clinical_documents.application import (
    apply_clinical_document_operation,
    create_diagnostic_order_draft,
    create_prescription_draft,
    download_document_artifact,
    download_patient_document_artifact,
    emit_clinical_document,
    get_document,
    get_document_chain,
    get_document_history,
    issue_document_grant,
    list_document_grants,
    read_patient_documents,
    retry_document_artifact,
    revoke_document_grant,
    snapshot_clinical_documents,
    supersede_clinical_document,
    update_prescription_draft,
    verify_clinical_document_qr,
    void_clinical_document,
)
from src.api.clinical_documents.domain.diagnostic_orders import DiagnosticOrderItemInput
from src.api.clinical_documents.domain.documents import (
    CreateDiagnosticOrderDraftPayload,
    CreatePrescriptionDraftPayload,
    DocumentGrantCreateRequest,
    EmitClinicalDocumentPayload,
    SupersedeClinicalDocumentPayload,
    UpdatePrescriptionDraftPayload,
    VoidClinicalDocumentPayload,
)
from src.api.clinical_documents.domain.errors import (
    ClinicalDocumentNotFound,
    ClinicalDocumentRuleError,
    DocumentGrantNotUsable,
)
from src.api.clinical_documents.domain.prescriptions import PrescriptionItemInput
from src.core import Err, Ok
from src.core.db import transaction
from src.core.services import report_storage

MIGRATOR_PASS = "Fixture-migrator-2026!"
APP_PASS = "Fixture-app-2026!"
ADMIN_PASS = "Fixture-postgres-only-2026!"


ROOT = Path(__file__).resolve().parent.parent
PG_PORT = int(runpy.run_path(str(ROOT / "test-support/persistence/check.py"))["PORT"])


def _dsn(user: str, password: str, db: str) -> str:
    return f"postgresql+asyncpg://{user}:{password}@127.0.0.1:{PG_PORT}/{db}"


@unittest.skipUnless(
    os.environ.get("NIGHTINGALE_RUN_PG_TESTS") == "1",
    "Requires PostgreSQL Test cluster on port 55433 or 55432 (NIGHTINGALE_RUN_PG_TESTS=1)",
)
class ClinicalDocumentsPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_drafts_permissions_concurrent_emit_snapshots_and_append_only_history(
        self,
    ) -> None:
        db_name = f"nightingale_probe_{uuid7().hex}"
        admin = await asyncpg.connect(
            host="127.0.0.1",
            port=PG_PORT,
            user="nightingale_fixture",
            password=ADMIN_PASS,
            database="postgres",
        )
        await admin.execute(f'CREATE DATABASE "{db_name}" OWNER nightingale_migrator')
        await admin.execute(f'REVOKE ALL ON DATABASE "{db_name}" FROM PUBLIC')
        await admin.execute(
            f'GRANT CONNECT ON DATABASE "{db_name}" TO nightingale_runtime'
        )
        await admin.close()

        try:
            env = os.environ.copy()
            env["ALEMBIC_DATABASE_URI"] = _dsn(
                "nightingale_migrator", MIGRATOR_PASS, db_name
            )
            await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                check=True,
                env=env,
            )

            engine = create_async_engine(
                _dsn("nightingale_app", APP_PASS, db_name),
                connect_args={"server_settings": {"search_path": "nightingale"}},
            )
            session_factory = async_sessionmaker(
                engine, expire_on_commit=False, class_=AsyncSession
            )

            owner_user_id = uuid7()
            owner_device_id = uuid7()
            assistant_user_id = uuid7()
            account_id = uuid7()
            professional_id = uuid7()
            patient_id = uuid7()
            now = datetime.now(UTC)

            admin_db = await asyncpg.connect(
                host="127.0.0.1",
                port=PG_PORT,
                user="nightingale_migrator",
                password=MIGRATOR_PASS,
                database=db_name,
            )
            try:
                async with admin_db.transaction():
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.app_users (
                            id, oidc_issuer, oidc_subject, display_name, status, created_at, updated_at, version
                        )
                        VALUES ($1, 'https://idp.test', 'owner-sub', 'Dra. María Prueba', 'active', $3, $3, 1),
                               ($2, 'https://idp.test', 'assistant-sub', 'Asistente Prueba', 'active', $3, $3, 1)
                        """,
                        owner_user_id,
                        assistant_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.devices (
                            id, user_id, display_name, status, client_version, local_schema_version, created_at, updated_at, version
                        )
                        VALUES ($1, $2, 'Consultorio PC', 'active', '1.0.0', 1, $3, $3, 1)
                        """,
                        owner_device_id,
                        owner_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.accounts (
                            id, kind, owner_user_id, display_name, time_zone,
                            location_name, location_address, location_country, location_state, location_city,
                            status, no_show_grace_minutes, created_at, updated_at, version
                        )
                        VALUES (
                            $1, 'independent', $2, 'Consultorio Dra. Prueba', 'America/Caracas',
                            'Sede Principal', 'Av. Principal 100', 'VE', 'Distrito Capital', 'Caracas',
                            'active', 15, $3, $3, 1
                        )
                        """,
                        account_id,
                        owner_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_memberships (
                            account_id, user_id, status,
                            clinical_documents_read_access, clinical_documents_draft_access,
                            created_at, updated_at, version
                        )
                        VALUES ($1, $2, 'active', 'granted', 'granted', $4, $4, 1),
                               ($1, $3, 'active', 'granted', 'none', $4, $4, 1)
                        """,
                        account_id,
                        owner_user_id,
                        assistant_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.professionals (id, user_id, public_name, status, created_at, updated_at, version)
                        VALUES ($1, $2, 'Dra. María Prueba', 'active', $3, $3, 1)
                        """,
                        professional_id,
                        owner_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_professionals (
                            account_id, professional_id, user_id, status, created_at, updated_at, version
                        )
                        VALUES ($1, $2, $3, 'active', $4, $4, 1)
                        """,
                        account_id,
                        professional_id,
                        owner_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_sync_heads (
                            account_id, last_sequence, retained_from_sequence, permission_epoch, created_at, updated_at
                        )
                        VALUES ($1, 0, 1, 1, $2, $2)
                        """,
                        account_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.patients (id, created_at, updated_at)
                        VALUES ($1, $2, $2)
                        """,
                        patient_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_patients (
                            account_id, patient_id, full_name, birth_date, completion_status, status, created_at, updated_at, version
                        )
                        VALUES ($1, $2, 'Paciente Prueba', $3, 'draft', 'active', $4, $4, 1)
                        """,
                        account_id,
                        patient_id,
                        date(1990, 5, 10),
                        now,
                    )
            finally:
                await admin_db.close()

            account_resp = AccountResponse(
                id=account_id,
                kind="independent",
                owner_user_id=owner_user_id,
                display_name="Consultorio Dra. Prueba",
                time_zone="America/Caracas",
                location_name="Sede Principal",
                location_address="Av. Principal 100",
                location_country="VE",
                location_state="Distrito Capital",
                location_city="Caracas",
                status="active",
                no_show_grace_minutes=15,
                created_at=now,
                updated_at=now,
                version=1,
            )
            owner_ctx = AccountContext(
                actor=AuthenticatedActor(
                    user_id=owner_user_id,
                    device_id=owner_device_id,
                    token_id=uuid7(),
                ),
                account=account_resp,
                device_status="active",
                owner=True,
                clinical_document_permissions=ClinicalDocumentPermissions(
                    clinical_documents_read="granted",
                    clinical_documents_draft="granted",
                ),
            )
            assistant_no_draft_ctx = AccountContext(
                actor=AuthenticatedActor(
                    user_id=assistant_user_id,
                    device_id=uuid7(),
                    token_id=uuid7(),
                ),
                account=account_resp,
                device_status="active",
                owner=False,
                clinical_document_permissions=ClinicalDocumentPermissions(
                    clinical_documents_read="granted",
                    clinical_documents_draft="none",
                ),
            )
            assistant_with_draft_ctx = AccountContext(
                actor=assistant_no_draft_ctx.actor,
                account=account_resp,
                device_status="active",
                owner=False,
                clinical_document_permissions=ClinicalDocumentPermissions(
                    clinical_documents_read="granted",
                    clinical_documents_draft="granted",
                ),
            )

            rx_payload = CreatePrescriptionDraftPayload(
                patient_id=patient_id,
                items=[
                    PrescriptionItemInput(
                        medication_name="Amoxicilina",
                        strength="500 mg",
                        dosage_form="Cápsula",
                        dosage_instructions="Tomar 1 cápsula cada 8 horas por 7 días",
                        quantity="21 cápsulas",
                    )
                ],
                general_instructions="Tomar después de las comidas",
            )
            ord_payload = CreateDiagnosticOrderDraftPayload(
                patient_id=patient_id,
                clinical_reason="Control metabólico anual",
                items=[DiagnosticOrderItemInput(exam_name="Hematología completa")],
            )

            async with session_factory() as db, transaction(db):
                denied = await create_prescription_draft(
                    db, assistant_no_draft_ctx, rx_payload
                )
                self.assertIsInstance(denied, Err)
                assert isinstance(denied, Err)
                self.assertIsInstance(denied.error, AccessDenied)

            async with session_factory() as db, transaction(db):
                rx1 = await create_prescription_draft(
                    db, assistant_with_draft_ctx, rx_payload
                )
                self.assertIsInstance(rx1, Ok)
                assert isinstance(rx1, Ok)
                rx1_id = rx1.value.id

                upd = await update_prescription_draft(
                    db,
                    assistant_with_draft_ctx,
                    rx1_id,
                    1,
                    UpdatePrescriptionDraftPayload(
                        general_instructions="Tomar con abundante agua"
                    ),
                )
                self.assertIsInstance(upd, Ok)
                assert isinstance(upd, Ok)
                self.assertEqual(upd.value.version, 2)

                emit_denied = await emit_clinical_document(
                    db,
                    assistant_with_draft_ctx,
                    rx1_id,
                    2,
                    EmitClinicalDocumentPayload(),
                )
                self.assertIsInstance(emit_denied, Err)
                assert isinstance(emit_denied, Err)
                self.assertIsInstance(emit_denied.error, AccessDenied)

                rx2 = await create_prescription_draft(db, owner_ctx, rx_payload)
                self.assertIsInstance(rx2, Ok)
                assert isinstance(rx2, Ok)
                rx2_id = rx2.value.id

                ord1 = await create_diagnostic_order_draft(db, owner_ctx, ord_payload)
                self.assertIsInstance(ord1, Ok)
                assert isinstance(ord1, Ok)
                ord1_id = ord1.value.id

            async with session_factory() as db, transaction(db):
                hist = await get_document_history(db, owner_ctx, rx1_id)
                self.assertIsInstance(hist, Ok)
                assert isinstance(hist, Ok)
                self.assertEqual(
                    [item.event_kind for item in hist.value], ["created", "updated"]
                )

            async def _emit(doc_id, ver):
                async with session_factory() as db, transaction(db):
                    return await emit_clinical_document(
                        db, owner_ctx, doc_id, ver, EmitClinicalDocumentPayload()
                    )

            res1, res2 = await asyncio.gather(_emit(rx1_id, 2), _emit(rx2_id, 1))
            self.assertIsInstance(res1, Ok)
            assert isinstance(res1, Ok)
            self.assertIsInstance(res2, Ok)
            assert isinstance(res2, Ok)
            numbers = sorted([res1.value.document_number, res2.value.document_number])
            assert res1.value.issued_date is not None
            year = res1.value.issued_date.year
            self.assertEqual(
                numbers, [f"REC-{year:04d}-000001", f"REC-{year:04d}-000002"]
            )
            self.assertEqual(
                {a.copy_kind for a in res1.value.artifacts}, {"pharmacy", "patient"}
            )
            self.assertTrue(all(a.status == "pending" for a in res1.value.artifacts))

            res_ord = await _emit(ord1_id, 1)
            self.assertIsInstance(res_ord, Ok)
            assert isinstance(res_ord, Ok)
            self.assertEqual(res_ord.value.document_number, f"ORD-{year:04d}-000001")
            self.assertEqual(
                [a.copy_kind for a in res_ord.value.artifacts], ["diagnostic_order"]
            )

            async with session_factory() as db, transaction(db):
                edit_issued = await update_prescription_draft(
                    db,
                    owner_ctx,
                    rx1_id,
                    res1.value.version,
                    UpdatePrescriptionDraftPayload(
                        general_instructions="Intento inválido"
                    ),
                )
                self.assertIsInstance(edit_issued, Err)
                assert isinstance(edit_issued, Err)
                self.assertIsInstance(edit_issued.error, ClinicalDocumentRuleError)
                assert isinstance(edit_issued.error, ClinicalDocumentRuleError)
                self.assertEqual(edit_issued.error.code, "DOCUMENT_NOT_EDITABLE")

            admin_db2 = await asyncpg.connect(
                host="127.0.0.1",
                port=PG_PORT,
                user="nightingale_migrator",
                password=MIGRATOR_PASS,
                database=db_name,
            )
            try:
                await admin_db2.execute(
                    "UPDATE nightingale.accounts SET display_name = 'Nombre Cambiado' WHERE id = $1",
                    account_id,
                )
                await admin_db2.execute(
                    "UPDATE nightingale.professionals SET public_name = 'Dr. Otro Nombre' WHERE id = $1",
                    professional_id,
                )
                await admin_db2.execute(
                    "UPDATE nightingale.account_patients SET full_name = 'Paciente Renombrado', version = version + 1 WHERE account_id = $1 AND patient_id = $2",
                    account_id,
                    patient_id,
                )
                timeline_count = await admin_db2.fetchval(
                    """
                    SELECT count(*) FROM nightingale.patient_clinical_timeline
                    WHERE account_id = $1 AND patient_id = $2
                      AND entry_type = 'clinical_document' AND source_section = 'clinical_documents'
                    """,
                    account_id,
                    patient_id,
                )
                self.assertEqual(timeline_count, 3)
            finally:
                await admin_db2.close()

            async with session_factory() as db, transaction(db):
                fetched = await get_document(db, owner_ctx, rx1_id)
                self.assertIsInstance(fetched, Ok)
                assert isinstance(fetched, Ok)
                assert fetched.value.header_snapshot is not None
                assert fetched.value.professional_snapshot is not None
                assert fetched.value.patient_snapshot is not None
                self.assertEqual(
                    fetched.value.header_snapshot.display_name,
                    "Consultorio Dra. Prueba",
                )
                self.assertEqual(
                    fetched.value.professional_snapshot.public_name,
                    "Dra. María Prueba",
                )
                self.assertEqual(
                    fetched.value.patient_snapshot.full_name, "Paciente Prueba"
                )

            async with session_factory() as db:
                with self.assertRaises(Exception) as exc_ctx:
                    await db.execute(
                        text("DELETE FROM nightingale.clinical_document_histories")
                    )
                self.assertIn("permission denied", str(exc_ctx.exception).lower())

            # T19: Injected storage failure -> failed, retry -> ready, staff download, unauthorized assistant denied
            in_memory_store: dict[str, bytes] = {}

            async def failing_save(_acc_id, _art_id, _content):
                raise report_storage.StorageError("disk full")

            async def memory_save(acc_id, art_id, content):
                key = f"mem://{acc_id}/{art_id}"
                in_memory_store[key] = content
                return key

            async def memory_fetch(key):
                if key not in in_memory_store:
                    raise report_storage.StorageError("missing")
                return in_memory_store[key]

            async with session_factory() as db, transaction(db):
                failed = await retry_document_artifact(
                    db,
                    owner_ctx,
                    rx1_id,
                    "patient",
                    verification_url="https://verify.test/v/rx1",
                    storage_save=failing_save,
                )
                self.assertIsInstance(failed, Err)
                assert isinstance(failed, Err)
                self.assertIsInstance(failed.error, ClinicalDocumentRuleError)
                assert isinstance(failed.error, ClinicalDocumentRuleError)
                self.assertEqual(failed.error.code, "ARTIFACT_RENDER_FAILED")

            async with session_factory() as db, transaction(db):
                retried = await retry_document_artifact(
                    db,
                    owner_ctx,
                    rx1_id,
                    "patient",
                    verification_url="https://verify.test/v/rx1",
                    storage_save=memory_save,
                )
                self.assertIsInstance(retried, Ok)
                assert isinstance(retried, Ok)
                self.assertEqual(retried.value.status, "ready")
                self.assertEqual(retried.value.content_type, "application/pdf")
                self.assertGreater(retried.value.byte_size or 0, 100)

                dl_res = await download_document_artifact(
                    db,
                    owner_ctx,
                    rx1_id,
                    "patient",
                    storage_save=memory_save,
                    storage_fetch=memory_fetch,
                )
                assert isinstance(dl_res, Ok)
                ctype, pdf_bytes = dl_res.value
                self.assertEqual(ctype, "application/pdf")
                self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"))

                no_read_ctx = AccountContext(
                    actor=assistant_no_draft_ctx.actor,
                    account=account_resp,
                    device_status="active",
                    owner=False,
                    clinical_document_permissions=ClinicalDocumentPermissions(
                        clinical_documents_read="none",
                        clinical_documents_draft="none",
                    ),
                )
                denied_dl = await download_document_artifact(
                    db,
                    no_read_ctx,
                    rx1_id,
                    "patient",
                    storage_save=memory_save,
                    storage_fetch=memory_fetch,
                )
                self.assertIsInstance(denied_dl, Err)
                assert isinstance(denied_dl, Err)
                self.assertIsInstance(denied_dl.error, AccessDenied)

            # T20: Supersede rx1 -> rx2, chain, void ord1, timeline entered-in-error
            async with session_factory() as db, transaction(db):
                sup_res = await supersede_clinical_document(
                    db,
                    owner_ctx,
                    rx1_id,
                    res1.value.version,
                    SupersedeClinicalDocumentPayload(
                        replacement_document_id=rx2_id,
                        reason="Ajuste de dosis",
                    ),
                )
                self.assertIsInstance(sup_res, Ok)
                assert isinstance(sup_res, Ok)
                self.assertEqual(sup_res.value.status, "superseded")
                self.assertEqual(sup_res.value.superseded_by_document_id, rx2_id)
                self.assertTrue(
                    any(a.status == "ready" for a in sup_res.value.artifacts)
                )

                chain_res = await get_document_chain(db, owner_ctx, rx2_id)
                self.assertIsInstance(chain_res, Ok)
                assert isinstance(chain_res, Ok)
                self.assertEqual([d.id for d in chain_res.value], [rx1_id, rx2_id])

                void_res = await void_clinical_document(
                    db,
                    owner_ctx,
                    ord1_id,
                    res_ord.value.version,
                    VoidClinicalDocumentPayload(reason="Orden emitida por error"),
                )
                self.assertIsInstance(void_res, Ok)
                assert isinstance(void_res, Ok)
                self.assertEqual(void_res.value.status, "voided")
                self.assertEqual(void_res.value.void_reason, "Orden emitida por error")

                double_void = await void_clinical_document(
                    db,
                    owner_ctx,
                    ord1_id,
                    void_res.value.version,
                    VoidClinicalDocumentPayload(reason="Segundo intento"),
                )
                self.assertIsInstance(double_void, Err)
                assert isinstance(double_void, Err)
                self.assertIsInstance(double_void.error, ClinicalDocumentRuleError)
                assert isinstance(double_void.error, ClinicalDocumentRuleError)
                self.assertEqual(double_void.error.code, "DOCUMENT_NOT_VOIDABLE")

            # T21: Patient grant, idempotent retry, replacement inheritance, pharmacy blocked, revoke
            op_grant_id = uuid7()
            async with session_factory() as db, transaction(db):
                grant_res = await issue_document_grant(
                    db,
                    owner_ctx,
                    DocumentGrantCreateRequest(
                        operation_id=op_grant_id,
                        document_id=rx1_id,
                        actions=["read_document", "download_pdf"],
                    ),
                )
                self.assertIsInstance(grant_res, Ok)
                assert isinstance(grant_res, Ok)
                secret = grant_res.value.secret
                self.assertIsNotNone(secret)
                assert secret is not None
                self.assertFalse(grant_res.value.duplicate)

                dup_res = await issue_document_grant(
                    db,
                    owner_ctx,
                    DocumentGrantCreateRequest(
                        operation_id=op_grant_id,
                        document_id=rx1_id,
                        actions=["read_document", "download_pdf"],
                    ),
                )
                self.assertIsInstance(dup_res, Ok)
                assert isinstance(dup_res, Ok)
                self.assertTrue(dup_res.value.duplicate)
                self.assertIsNone(dup_res.value.secret)

                grants_list = await list_document_grants(db, owner_ctx, rx1_id)
                self.assertIsInstance(grants_list, Ok)
                assert isinstance(grants_list, Ok)
                self.assertEqual(len(grants_list.value), 1)

            async with session_factory() as db, transaction(db):
                views = await read_patient_documents(db, secret)
                self.assertIsInstance(views, Ok)
                assert isinstance(views, Ok)
                self.assertEqual([v.id for v in views.value], [rx1_id, rx2_id])
                self.assertEqual(views.value[0].status, "superseded")
                self.assertEqual(views.value[1].status, "issued")

                rx1_pdf = await download_patient_document_artifact(
                    db,
                    secret,
                    rx1_id,
                    "patient",
                    storage_save=memory_save,
                    storage_fetch=memory_fetch,
                )
                self.assertIsInstance(rx1_pdf, Ok)
                assert isinstance(rx1_pdf, Ok)
                self.assertTrue(rx1_pdf.value[1].startswith(b"%PDF-1.4\n"))

                pharm_blocked = await download_patient_document_artifact(
                    db,
                    secret,
                    rx1_id,
                    "pharmacy",
                    storage_save=memory_save,
                    storage_fetch=memory_fetch,
                )
                self.assertIsInstance(pharm_blocked, Err)
                assert isinstance(pharm_blocked, Err)
                self.assertIsInstance(pharm_blocked.error, DocumentGrantNotUsable)

            async with session_factory() as db, transaction(db):
                revoked = await revoke_document_grant(db, owner_ctx, op_grant_id)
                self.assertIsInstance(revoked, Ok)
                assert isinstance(revoked, Ok)
                self.assertEqual(revoked.value.status, "revoked")

            async with session_factory() as db, transaction(db):
                after_revoke = await read_patient_documents(db, secret)
                self.assertIsInstance(after_revoke, Err)
                assert isinstance(after_revoke, Err)
                self.assertIsInstance(after_revoke.error, DocumentGrantNotUsable)

            # T22: Public QR verification with known token across issued/voided & unknown
            qr_token_rx = "qr_token_public_verify_rx_0001"
            async with session_factory() as db, transaction(db):
                qr_draft = await create_prescription_draft(db, owner_ctx, rx_payload)
                self.assertIsInstance(qr_draft, Ok)
                assert isinstance(qr_draft, Ok)
                qr_emit = await emit_clinical_document(
                    db,
                    owner_ctx,
                    qr_draft.value.id,
                    1,
                    EmitClinicalDocumentPayload(),
                    qr_token=qr_token_rx,
                )
                self.assertIsInstance(qr_emit, Ok)
                assert isinstance(qr_emit, Ok)

                qr_ok = await verify_clinical_document_qr(db, qr_token_rx)
                self.assertIsInstance(qr_ok, Ok)
                assert isinstance(qr_ok, Ok)
                self.assertEqual(
                    qr_ok.value.document_number, qr_emit.value.document_number
                )
                self.assertEqual(qr_ok.value.status, "issued")
                self.assertEqual(
                    qr_ok.value.account_display_name, "Consultorio Dra. Prueba"
                )
                self.assertEqual(
                    qr_ok.value.professional_public_name, "Dr. Otro Nombre"
                )

                qr_void = await void_clinical_document(
                    db,
                    owner_ctx,
                    qr_draft.value.id,
                    qr_emit.value.version,
                    VoidClinicalDocumentPayload(reason="Prueba QR anulado"),
                )
                self.assertIsInstance(qr_void, Ok)
                assert isinstance(qr_void, Ok)

                qr_void_check = await verify_clinical_document_qr(db, qr_token_rx)
                self.assertIsInstance(qr_void_check, Ok)
                assert isinstance(qr_void_check, Ok)
                self.assertEqual(qr_void_check.value.status, "voided")

                qr_missing = await verify_clinical_document_qr(
                    db, "qr_token_unknown_00000000"
                )
                self.assertIsInstance(qr_missing, Err)
                assert isinstance(qr_missing, Err)
                self.assertIsInstance(qr_missing.error, ClinicalDocumentNotFound)

            # T23: Sync snapshot respects closed clinical_documents audience and omits bytes/hashes
            async with session_factory() as db, transaction(db):
                no_read_snap = await snapshot_clinical_documents(
                    db,
                    AccountContext(
                        actor=assistant_no_draft_ctx.actor,
                        account=account_resp,
                        device_status="active",
                        owner=False,
                        clinical_document_permissions=ClinicalDocumentPermissions(
                            clinical_documents_read="none",
                            clinical_documents_draft="none",
                        ),
                    ),
                )
                self.assertEqual(no_read_snap, [])

                owner_snap = await snapshot_clinical_documents(db, owner_ctx)
                self.assertGreaterEqual(len(owner_snap), 4)
                self.assertTrue(
                    all(item.entity_type == "clinical_document" for item in owner_snap)
                )

            # T24: Offline draft intent accepted with AccountEffect; offline Emit rejected
            offline_doc_id = uuid7()
            async with session_factory() as db, transaction(db):
                offline_effect = await apply_clinical_document_operation(
                    db,
                    assistant_with_draft_ctx,
                    "CreatePrescriptionDraft",
                    offline_doc_id,
                    0,
                    rx_payload,
                    operation_id=uuid7(),
                    offline_queued=True,
                )
                self.assertIsInstance(offline_effect, Ok)
                assert isinstance(offline_effect, Ok)
                self.assertEqual(
                    offline_effect.value.changes[0].audience, "clinical_documents"
                )

                offline_emit_rejected = await apply_clinical_document_operation(
                    db,
                    owner_ctx,
                    "EmitClinicalDocument",
                    offline_doc_id,
                    1,
                    EmitClinicalDocumentPayload(),
                    operation_id=uuid7(),
                    offline_queued=True,
                )
                self.assertIsInstance(offline_emit_rejected, Err)
                assert isinstance(offline_emit_rejected, Err)
                self.assertIsInstance(offline_emit_rejected.error, AccountRuleError)
                assert isinstance(offline_emit_rejected.error, AccountRuleError)
                self.assertEqual(offline_emit_rejected.error.code, "ONLINE_ONLY_ACTION")

            await engine.dispose()
        finally:
            admin_cleanup = await asyncpg.connect(
                host="127.0.0.1",
                port=PG_PORT,
                user="nightingale_fixture",
                password=ADMIN_PASS,
                database="postgres",
            )
            await admin_cleanup.execute(
                f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'
            )
            await admin_cleanup.close()
