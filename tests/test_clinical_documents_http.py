import asyncio
import os
import runpy
import subprocess
import sys
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid7

import asyncpg
import httpx
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/test",
)

from src.api.clinical_documents.application.snapshot_cases import (
    derive_document_qr_token,
)
from src.application import app
from src.core.db import get_db
from src.core.services.device_tokens import issue_token
from src.settings.api_settings import api_settings
from src.settings.storage_settings import storage_settings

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
class ClinicalDocumentsHttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_end_to_end_http_batch_staff_patient_and_qr(self) -> None:
        db_name = f"nightingale_http_{uuid7().hex}"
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

        tmp_storage = TemporaryDirectory(prefix="cd-http-")
        prev_storage_root = storage_settings.STORAGE_ROOT
        prev_signing_key = api_settings.sync_signing_key
        storage_settings.STORAGE_ROOT = str(Path(tmp_storage.name))
        api_settings.sync_signing_key = SecretStr("test-clinical-docs-signing-key-2026")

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
            assistant_device_id = uuid7()
            account_id = uuid7()
            professional_id = uuid7()
            patient_id = uuid7()
            now = datetime.now(UTC)

            owner_tok_id, owner_bearer, owner_tok_hash = issue_token()
            asst_tok_id, asst_bearer, asst_tok_hash = issue_token()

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
                        VALUES ($1, 'https://idp.test', 'owner-http', 'Dra. HTTP', 'active', $3, $3, 1),
                               ($2, 'https://idp.test', 'asst-http', 'Asistente HTTP', 'active', $3, $3, 1)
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
                        VALUES ($1, $2, 'PC Owner', 'active', '1.0.0', 1, $5, $5, 1),
                               ($3, $4, 'PC Asst', 'active', '1.0.0', 1, $5, $5, 1)
                        """,
                        owner_device_id,
                        owner_user_id,
                        assistant_device_id,
                        assistant_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.device_tokens (id, device_id, user_id, secret_hash, created_at)
                        VALUES ($1, $2, $3, $4, $7),
                               ($5, $6, $8, $9, $7)
                        """,
                        owner_tok_id,
                        owner_device_id,
                        owner_user_id,
                        owner_tok_hash,
                        asst_tok_id,
                        assistant_device_id,
                        now,
                        assistant_user_id,
                        asst_tok_hash,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.accounts (
                            id, kind, owner_user_id, display_name, time_zone,
                            location_name, location_address, location_country, location_state, location_city,
                            status, no_show_grace_minutes, created_at, updated_at, version
                        )
                        VALUES (
                            $1, 'independent', $2, 'Consultorio HTTP', 'America/Caracas',
                            'Sede Central', 'Av. Principal 10', 'VE', 'Distrito Capital', 'Caracas',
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
                               ($1, $3, 'active', 'none', 'none', $4, $4, 1)
                        """,
                        account_id,
                        owner_user_id,
                        assistant_user_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_device_accesses (
                            account_id, user_id, device_id, status, created_by_user_id, changed_by_user_id, created_at, updated_at, version
                        )
                        VALUES ($1, $2, $3, 'active', $2, $2, $6, $6, 1),
                               ($1, $4, $5, 'active', $4, $4, $6, $6, 1)
                        """,
                        account_id,
                        owner_user_id,
                        owner_device_id,
                        assistant_user_id,
                        assistant_device_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.professionals (id, user_id, public_name, status, created_at, updated_at, version)
                        VALUES ($1, $2, 'Dra. María HTTP', 'active', $3, $3, 1)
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
                        VALUES ($1, $2, 'Paciente HTTP', $3, 'draft', 'active', $4, $4, 1)
                        """,
                        account_id,
                        patient_id,
                        date(1991, 3, 15),
                        now,
                    )
            finally:
                await admin_db.close()

            async def _override_db():
                async with session_factory() as session:
                    yield session

            app.dependency_overrides[get_db] = _override_db
            try:
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://testserver"
                ) as client:
                    # 1. Capabilities
                    cap = await client.get("/v1/capabilities")
                    self.assertEqual(cap.status_code, 200)
                    cap_json = cap.json()
                    for action in (
                        "CreatePrescriptionDraft",
                        "EmitClinicalDocument",
                        "SetMemberClinicalDocumentPermissions",
                    ):
                        self.assertIn(action, cap_json["operationCatalog"])
                    self.assertIn("EmitClinicalDocument", cap_json["onlineOnlyActions"])
                    self.assertNotIn(
                        "CreatePrescriptionDraft", cap_json["onlineOnlyActions"]
                    )

                    # 2. Batch create draft + emit + set member permissions
                    doc_id = str(uuid7())
                    batch = await client.post(
                        f"/v1/accounts/{account_id}/sync/operations",
                        headers={"Authorization": f"Bearer {owner_bearer}"},
                        json={
                            "operations": [
                                {
                                    "operationId": str(uuid7()),
                                    "contractVersion": 1,
                                    "action": "CreatePrescriptionDraft",
                                    "entityKey": doc_id,
                                    "expectedVersion": 0,
                                    "payload": {
                                        "patientId": str(patient_id),
                                        "items": [
                                            {
                                                "medicationName": "Paracetamol",
                                                "dosageInstructions": "500 mg cada 8 horas",
                                            }
                                        ],
                                    },
                                },
                                {
                                    "operationId": str(uuid7()),
                                    "contractVersion": 1,
                                    "action": "EmitClinicalDocument",
                                    "entityKey": doc_id,
                                    "expectedVersion": 1,
                                    "payload": {},
                                },
                                {
                                    "operationId": str(uuid7()),
                                    "contractVersion": 1,
                                    "action": "SetMemberClinicalDocumentPermissions",
                                    "entityKey": str(assistant_user_id),
                                    "expectedVersion": 1,
                                    "payload": {
                                        "clinicalDocumentPermissions": {
                                            "clinicalDocumentsRead": "granted",
                                            "clinicalDocumentsDraft": "none",
                                        }
                                    },
                                },
                            ]
                        },
                    )
                    self.assertEqual(batch.status_code, 200, batch.text)
                    results = batch.json()["results"]
                    self.assertEqual(
                        [r["status"] for r in results],
                        ["accepted", "accepted", "accepted"],
                    )
                    self.assertEqual(results[1]["state"]["status"], "issued")
                    self.assertTrue(
                        results[1]["state"]["documentNumber"].startswith("REC-")
                    )

                    # 3. Staff HTTP read & PDF download
                    list_res = await client.get(
                        f"/v1/accounts/{account_id}/clinical-documents",
                        headers={"Authorization": f"Bearer {asst_bearer}"},
                    )
                    self.assertEqual(list_res.status_code, 200)
                    self.assertEqual(list_res.json()["total"], 1)

                    dl_res = await client.get(
                        f"/v1/accounts/{account_id}/clinical-documents/{doc_id}/artifacts/patient/download",
                        headers={"Authorization": f"Bearer {owner_bearer}"},
                    )
                    self.assertEqual(dl_res.status_code, 200)
                    self.assertEqual(dl_res.headers["content-type"], "application/pdf")
                    self.assertTrue(dl_res.content.startswith(b"%PDF-1.4\n"))
                    self.assertIn(b" re f", dl_res.content)  # Vector QR embedded

                    # Timeline endpoint returns clinical_document entry
                    tl_res = await client.get(
                        f"/v1/accounts/{account_id}/patients/{patient_id}/clinical-history",
                        headers={"Authorization": f"Bearer {asst_bearer}"},
                    )
                    self.assertEqual(tl_res.status_code, 200, tl_res.text)
                    self.assertTrue(
                        any(
                            item["entryType"] == "clinical_document"
                            and item["sourceSection"] == "clinical_documents"
                            for item in tl_res.json()["items"]
                        )
                    )

                    # Assistant (even with read) cannot issue patient grant
                    asst_grant = await client.post(
                        f"/v1/accounts/{account_id}/clinical-documents/{doc_id}/grants",
                        headers={"Authorization": f"Bearer {asst_bearer}"},
                        json={
                            "operationId": str(uuid7()),
                            "documentId": doc_id,
                            "actions": ["read_document"],
                        },
                    )
                    self.assertEqual(asst_grant.status_code, 403)

                    # Public QR verification with derived token returns 200 and 6 minimal fields
                    issued_at = datetime.fromisoformat(results[1]["state"]["issuedAt"])
                    derived_tok = derive_document_qr_token(
                        account_id, results[1]["state"]["id"], issued_at
                    )
                    self.assertIsNotNone(derived_tok)
                    qr_200 = await client.get(
                        f"/v1/public/clinical-documents/verify/{derived_tok}"
                    )
                    self.assertEqual(qr_200.status_code, 200, qr_200.text)
                    self.assertEqual(
                        set(qr_200.json().keys()),
                        {
                            "documentNumber",
                            "documentType",
                            "status",
                            "issuedDate",
                            "accountDisplayName",
                            "professionalPublicName",
                        },
                    )

                    # 4. Patient grant + patient HTTP + pharmacy blocked + revoke
                    grant_op = str(uuid7())
                    grant_res = await client.post(
                        f"/v1/accounts/{account_id}/clinical-documents/{doc_id}/grants",
                        headers={"Authorization": f"Bearer {owner_bearer}"},
                        json={
                            "operationId": grant_op,
                            "documentId": doc_id,
                            "actions": ["read_document", "download_pdf"],
                        },
                    )
                    self.assertEqual(grant_res.status_code, 200)
                    secret = grant_res.json()["secret"]

                    p_list = await client.get(
                        "/v1/patient/clinical-documents",
                        headers={"Authorization": f"Bearer {secret}"},
                    )
                    self.assertEqual(p_list.status_code, 200)
                    self.assertEqual(len(p_list.json()["items"]), 1)

                    p_dl_ok = await client.get(
                        f"/v1/patient/clinical-documents/{doc_id}/artifacts/patient/download",
                        headers={"Authorization": f"Bearer {secret}"},
                    )
                    self.assertEqual(p_dl_ok.status_code, 200)

                    p_dl_pharm = await client.get(
                        f"/v1/patient/clinical-documents/{doc_id}/artifacts/pharmacy/download",
                        headers={"Authorization": f"Bearer {secret}"},
                    )
                    self.assertEqual(p_dl_pharm.status_code, 404)

                    rev_res = await client.post(
                        f"/v1/accounts/{account_id}/clinical-documents/grants/{grant_op}/revoke",
                        headers={"Authorization": f"Bearer {owner_bearer}"},
                    )
                    self.assertEqual(rev_res.status_code, 200)
                    p_after = await client.get(
                        "/v1/patient/clinical-documents",
                        headers={"Authorization": f"Bearer {secret}"},
                    )
                    self.assertEqual(p_after.status_code, 404)

                    # 5. Public QR unknown returns 404
                    qr_404 = await client.get(
                        "/v1/public/clinical-documents/verify/nonexistent_token_00001"
                    )
                    self.assertEqual(qr_404.status_code, 404)
            finally:
                app.dependency_overrides.clear()
                await engine.dispose()
        finally:
            api_settings.sync_signing_key = prev_signing_key
            storage_settings.STORAGE_ROOT = prev_storage_root
            tmp_storage.cleanup()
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
