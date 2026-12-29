import asyncio
import os
import runpy
import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from uuid import uuid7

import asyncpg
import httpx
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/test",
)

from src.application import app
from src.core.db import get_db
from src.core.services import report_storage
from src.core.services.device_tokens import issue_token
from src.settings.api_settings import api_settings
from src.settings.storage_settings import storage_settings

ROOT = Path(__file__).resolve().parent.parent
support = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))
PG_PORT = int(support["PORT"])
MIGRATOR_PASS = support["MIGRATOR_PASSWORD"]
APP_PASS = support["APP_PASSWORD"]
ADMIN_PASS = "Fixture-postgres-only-2026!"

PNG = b"\x89PNG\r\n\x1a\n" + b"billing-http-capture" * 4


def _dsn(user: str, password: str, db: str) -> str:
    return f"postgresql+asyncpg://{user}:{password}@127.0.0.1:{PG_PORT}/{db}"


class BillingHttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_billing_http_endpoints_and_audit_fixes(self) -> None:
        db_name = f"nightingale_billing_http_{uuid7().hex}"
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

        tmp_storage = TemporaryDirectory(prefix="billing-http-")
        prev_storage_root = storage_settings.STORAGE_ROOT
        prev_signing_key = api_settings.sync_signing_key
        storage_settings.STORAGE_ROOT = str(Path(tmp_storage.name))
        api_settings.sync_signing_key = SecretStr("test-billing-http-signing-key-2026")
        engine = None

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

            owner_id = uuid7()
            owner_device_id = uuid7()
            asst_id = uuid7()
            asst_device_id = uuid7()
            account_id = uuid7()
            prof_id = uuid7()
            service_id = uuid7()
            patient_id = uuid7()
            cancelled_appt_id = uuid7()
            issued_charge_id = uuid7()
            ves_charge_id = uuid7()
            prior_charge_id = uuid7()
            cancelled_charge_id = uuid7()
            free_charge_id = uuid7()
            draft_charge_id = uuid7()
            now = datetime.now(UTC).replace(microsecond=0)
            old_issued = now - timedelta(days=45)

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
                        INSERT INTO nightingale.app_users
                            (id,oidc_issuer,oidc_subject,display_name,status,created_at,updated_at,version)
                        VALUES ($1,'https://idp.test','billing-owner','Dra. Billing','active',$3,$3,1),
                               ($2,'https://idp.test','billing-asst','Asistente Billing','active',$3,$3,1)
                        """,
                        owner_id,
                        asst_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.accounts
                            (id,kind,owner_user_id,display_name,time_zone,location_name,
                             location_address,location_country,location_state,location_city)
                        VALUES ($1,'independent',$2,'Consulta Billing','America/Caracas',
                                'Consultorio','Av. 1','VE','Miranda','Caracas')
                        """,
                        account_id,
                        owner_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_memberships (account_id,user_id)
                        VALUES ($1,$2),($1,$3)
                        """,
                        account_id,
                        owner_id,
                        asst_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_sync_heads (account_id,last_sequence)
                        VALUES ($1,0)
                        """,
                        account_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.devices
                            (id,user_id,display_name,client_version,local_schema_version,status)
                        VALUES ($1,$2,'Owner PC','0.1.0',1,'active'),
                               ($3,$4,'Asst PC','0.1.0',1,'active')
                        """,
                        owner_device_id,
                        owner_id,
                        asst_device_id,
                        asst_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_device_accesses
                            (account_id,user_id,device_id,status,created_by_user_id,changed_by_user_id,created_at,updated_at,version)
                        VALUES ($1,$2,$3,'active',$2,$2,$6,$6,1),
                               ($1,$4,$5,'active',$4,$4,$6,$6,1)
                        """,
                        account_id,
                        owner_id,
                        owner_device_id,
                        asst_id,
                        asst_device_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.device_tokens
                            (id,user_id,device_id,secret_hash,created_at)
                        VALUES ($1,$2,$3,$4,$5),($6,$7,$8,$9,$5)
                        """,
                        owner_tok_id,
                        owner_id,
                        owner_device_id,
                        owner_tok_hash,
                        now,
                        asst_tok_id,
                        asst_id,
                        asst_device_id,
                        asst_tok_hash,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.professionals (id,user_id,public_name)
                        VALUES ($1,$2,'Dra. Billing')
                        """,
                        prof_id,
                        owner_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_professionals (account_id,professional_id,user_id)
                        VALUES ($1,$2,$3)
                        """,
                        account_id,
                        prof_id,
                        owner_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.services (id,professional_id,name,default_duration_minutes)
                        VALUES ($1,$2,'Consulta general',30)
                        """,
                        service_id,
                        prof_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.professional_services (account_id,professional_id,service_id)
                        VALUES ($1,$2,$3)
                        """,
                        account_id,
                        prof_id,
                        service_id,
                    )
                    await admin_db.execute(
                        "INSERT INTO nightingale.patients (id) VALUES ($1)",
                        patient_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.account_patients (account_id,patient_id,full_name)
                        VALUES ($1,$2,'Paciente HTTP')
                        """,
                        account_id,
                        patient_id,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.patient_charges
                            (id,account_id,patient_id,service_id,description,amount,currency,
                             price_source,status,issued_at,cancelled_at,cancellation_reason,created_by)
                        VALUES
                            ($1,$6,$7,$8,'Consulta actual',100.00,'USD','base','issued',$9,NULL,NULL,$10),
                            ($2,$6,$7,$8,'Consulta previa',50.00,'USD','base','issued',$11,NULL,NULL,$10),
                            ($3,$6,$7,$8,'Cargo cancelado',70.00,'USD','base','cancelled',$9,$9,'error',$10),
                            ($4,$6,$7,$8,'Cargo gratis',0.00,'USD','manual','issued',$9,NULL,NULL,$10),
                            ($5,$6,$7,$8,'Borrador',25.00,'USD','base','draft',NULL,NULL,NULL,$10),
                            ($12,$6,$7,$8,'Consulta VES',4000.00,'VES','base','issued',$9,NULL,NULL,$10)
                        """,
                        issued_charge_id,
                        prior_charge_id,
                        cancelled_charge_id,
                        free_charge_id,
                        draft_charge_id,
                        account_id,
                        patient_id,
                        service_id,
                        now,
                        owner_id,
                        old_issued,
                        ves_charge_id,
                    )
                    appt_start = (now + timedelta(days=1)).replace(
                        second=0, microsecond=0
                    )
                    appt_end = appt_start + timedelta(minutes=30)
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.appointments
                            (id,account_id,patient_id,professional_id,service_id,starts_at,ends_at,status,
                             version,service_name_snapshot,offered_duration_minutes_snapshot,
                             professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                             location_country_snapshot,location_state_snapshot,location_city_snapshot,
                             time_zone_snapshot,created_at,updated_at)
                        VALUES ($1,$2,$3,$4,$5,$6,$7,'cancelled',2,'Consulta general',30,'Dra. Billing',
                                'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',$8,$8)
                        """,
                        cancelled_appt_id,
                        account_id,
                        patient_id,
                        prof_id,
                        service_id,
                        appt_start,
                        appt_end,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.appointment_histories
                            (appointment_id,account_id,starts_at,ends_at,status,version,
                             service_name_snapshot,offered_duration_minutes_snapshot,
                             professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                             location_country_snapshot,location_state_snapshot,location_city_snapshot,
                             time_zone_snapshot,action,actor_kind,actor_user_id,change_reason,changed_at)
                        VALUES
                            ($1,$2,$3,$4,'scheduled',1,'Consulta general',30,'Dra. Billing',
                             'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',
                             'created','staff',$5,NULL,$6),
                            ($1,$2,$3,$4,'cancelled',2,'Consulta general',30,'Dra. Billing',
                             'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',
                             'cancelled','staff',$5,'paciente cancelo',$6)
                        """,
                        cancelled_appt_id,
                        account_id,
                        appt_start,
                        appt_end,
                        owner_id,
                        now,
                    )
                    await admin_db.execute(
                        """
                        INSERT INTO nightingale.charge_histories
                            (id,charge_id,account_id,action,charge_version,actor_id,reason,created_at)
                        VALUES ($1,$2,$3,'issued',1,$4,NULL,$5)
                        """,
                        uuid7(),
                        issued_charge_id,
                        account_id,
                        owner_id,
                        now,
                    )
            finally:
                await admin_db.close()

            async def _override_get_db():
                async with session_factory() as session:
                    yield session

            app.dependency_overrides[get_db] = _override_get_db
            owner_headers = {"Authorization": f"Bearer {owner_bearer}"}
            asst_headers = {"Authorization": f"Bearer {asst_bearer}"}

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                # 1. GET /v1/accounts/{id}/members/{uid}/billing-permissions
                r = await client.get(
                    f"/v1/accounts/{account_id}/members/{asst_id}/billing-permissions",
                    headers=owner_headers,
                )
                self.assertEqual(r.status_code, 200, r.text)
                body = r.json()
                self.assertEqual(body["userId"], str(asst_id))
                self.assertEqual(
                    body["billingPermissions"],
                    {
                        "billingRead": "none",
                        "billingCharges": "none",
                        "billingReview": "none",
                    },
                )
                r_asst = await client.get(
                    f"/v1/accounts/{account_id}/members/{asst_id}/billing-permissions",
                    headers=asst_headers,
                )
                self.assertEqual(r_asst.status_code, 403)

                # 1b. PRICE_NOT_DEFINED preserved on 404 (BIL-19)
                r_no_price = await client.get(
                    f"/v1/accounts/{account_id}/billing/price-resolution",
                    headers=owner_headers,
                    params={
                        "serviceId": str(service_id),
                        "professionalId": str(prof_id),
                    },
                )
                self.assertEqual(r_no_price.status_code, 404, r_no_price.text)
                self.assertEqual(r_no_price.json()["code"], "PRICE_NOT_DEFINED")

                # 1c. AUD-C1: foreign/unknown account on GET /charges/{id} returns uniform 404 (not 500)
                r_foreign = await client.get(
                    f"/v1/accounts/{uuid7()}/billing/charges/{issued_charge_id}",
                    headers=owner_headers,
                )
                self.assertEqual(r_foreign.status_code, 404, r_foreign.text)

                # 1d. AUD-H3: UUIDv4 operationId rejected with 422 on grants/rates (not 503)
                r_rate_v4 = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json={
                        "operationId": "00000000-0000-4000-8000-000000000001",
                        "rateDate": (now.date() - timedelta(days=2)).isoformat(),
                        "rateVesPerUsd": "400.00",
                        "source": "BCV",
                    },
                )
                self.assertEqual(r_rate_v4.status_code, 422, r_rate_v4.text)
                r_grant_v4 = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    json={
                        "operationId": "00000000-0000-4000-8000-000000000002",
                        "patientId": str(patient_id),
                        "chargeId": str(issued_charge_id),
                        "actions": ["read_charge"],
                    },
                )
                self.assertEqual(r_grant_v4.status_code, 422, r_grant_v4.text)

                # 2. Exchange rates: idempotency, conflict, date collision, date filters
                rate_op = str(uuid7())
                rate_payload = {
                    "operationId": rate_op,
                    "rateDate": now.date().isoformat(),
                    "rateVesPerUsd": "400.25",
                    "source": "BCV",
                }
                r1 = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json=rate_payload,
                )
                self.assertEqual(r1.status_code, 201, r1.text)
                r_replay = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json=rate_payload,
                )
                self.assertEqual(r_replay.status_code, 201, r_replay.text)
                self.assertEqual(r_replay.json()["rateId"], rate_op)
                r_conflict = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json={**rate_payload, "rateVesPerUsd": "401.00"},
                )
                self.assertEqual(r_conflict.status_code, 409)
                self.assertEqual(r_conflict.json()["code"], "IDEMPOTENCY_CONFLICT")
                r_date_dup = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json={**rate_payload, "operationId": str(uuid7())},
                )
                self.assertEqual(r_date_dup.status_code, 409)
                self.assertEqual(r_date_dup.json()["code"], "RATE_DATE_EXISTS")
                r_rates = await client.get(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    params={
                        "from": now.date().isoformat(),
                        "until": now.date().isoformat(),
                    },
                )
                self.assertEqual(r_rates.status_code, 200)
                self.assertEqual(r_rates.json()["total"], 1)

                # 3. Direct payments + evidenceNote + listBillingPayments + receipt PDF
                pay_op = str(uuid7())
                r_pay = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": pay_op,
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "40.00",
                        "currency": "USD",
                        "method": "efectivo",
                        "referenceLast4": "0071",
                        "evidenceNote": "Recibo #42 firmado",
                    },
                )
                self.assertEqual(r_pay.status_code, 201, r_pay.text)
                self.assertEqual(r_pay.json()["evidenceNote"], "Recibo #42 firmado")

                # Payment on prior charge (issued 45 days ago, paid inside current window)
                r_prior = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{prior_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "50.00",
                        "currency": "USD",
                        "method": "transferencia",
                        "evidenceNote": "Abono tardío",
                    },
                )
                self.assertEqual(r_prior.status_code, 201, r_prior.text)

                r_pay_list = await client.get(
                    f"/v1/accounts/{account_id}/billing/payments",
                    headers=owner_headers,
                    params={"chargeId": str(issued_charge_id), "origin": "staff_entry"},
                )
                self.assertEqual(r_pay_list.status_code, 200, r_pay_list.text)
                self.assertEqual(r_pay_list.json()["total"], 1)
                self.assertEqual(
                    r_pay_list.json()["items"][0]["evidenceNote"], "Recibo #42 firmado"
                )

                # ChargeDetailResponse includes history[] and payments[]
                r_detail = await client.get(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}",
                    headers=owner_headers,
                )
                self.assertEqual(r_detail.status_code, 200, r_detail.text)
                detail = r_detail.json()
                self.assertEqual(len(detail["history"]), 1)
                self.assertEqual(len(detail["payments"]), 1)
                self.assertEqual(
                    detail["payments"][0]["evidenceNote"], "Recibo #42 firmado"
                )

                # List charges filtered by currency and window
                r_charges = await client.get(
                    f"/v1/accounts/{account_id}/billing/charges",
                    headers=owner_headers,
                    params={
                        "currency": "USD",
                        "status": "issued",
                        "from": (now - timedelta(days=5)).isoformat(),
                        "until": (now + timedelta(days=5)).isoformat(),
                    },
                )
                self.assertEqual(r_charges.status_code, 200, r_charges.text)
                self.assertEqual(r_charges.json()["total"], 2)  # current + free

                # Receipt PDF matches DB id
                r_pdf = await client.get(
                    f"/v1/accounts/{account_id}/billing/payments/{pay_op}/receipt",
                    headers=owner_headers,
                )
                self.assertEqual(r_pdf.status_code, 200)
                self.assertTrue(r_pdf.content.startswith(b"%PDF-1.4"))

                # 3b. Direct payment errors preserved on 422 (BIL-19)
                r_exceeds = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "999.00",
                        "currency": "USD",
                        "method": "efectivo",
                        "evidenceNote": "Excede saldo",
                    },
                )
                self.assertEqual(r_exceeds.status_code, 422, r_exceeds.text)
                self.assertEqual(r_exceeds.json()["code"], "PAYMENT_EXCEEDS_BALANCE")

                # Paying VES on a USD charge auto-converts using today's BCV rate (400.25 -> 1.25 USD)
                r_ves_auto = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "500.00",
                        "currency": "VES",
                        "method": "pago movil",
                        "evidenceNote": "Auto conversion BCV",
                    },
                )
                self.assertEqual(r_ves_auto.status_code, 201, r_ves_auto.text)
                self.assertEqual(Decimal(r_ves_auto.json()["amount"]), Decimal("1.25"))
                self.assertEqual(r_ves_auto.json()["currency"], "USD")

                # Paying USD on a VES charge is rejected cleanly with 422 PAYMENT_MISMATCH (BIL-05 + BIL-19)
                r_mismatch = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{ves_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "10.00",
                        "currency": "USD",
                        "method": "efectivo",
                        "evidenceNote": "USD en cargo VES",
                    },
                )
                self.assertEqual(r_mismatch.status_code, 422, r_mismatch.text)
                self.assertEqual(r_mismatch.json()["code"], "PAYMENT_MISMATCH")

                # AUD-C2: tiny VES payment rounding to 0.00 USD returns 422 PAYMENT_MISMATCH (not 500)
                r_tiny_ves = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "1.00",
                        "currency": "VES",
                        "method": "pago movil",
                        "evidenceNote": "Monto minimo",
                    },
                )
                self.assertEqual(r_tiny_ves.status_code, 422, r_tiny_ves.text)
                self.assertEqual(r_tiny_ves.json()["code"], "PAYMENT_MISMATCH")

                # AUD-C3: CreatePatientCharge with serviceId + manual amount + omitted description
                r_manual_svc = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CreatePatientCharge",
                                "entityKey": str(uuid7()),
                                "expectedVersion": 0,
                                "payload": {
                                    "patientId": str(patient_id),
                                    "serviceId": str(service_id),
                                    "amount": "15.00",
                                    "currency": "USD",
                                    "adjustReason": "Tarifa especial",
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(r_manual_svc.status_code, 200, r_manual_svc.text)
                self.assertEqual(
                    r_manual_svc.json()["results"][0]["status"],
                    "accepted",
                    r_manual_svc.text,
                )
                self.assertEqual(
                    r_manual_svc.json()["results"][0]["state"]["description"],
                    "Consulta general",
                )

                # AUD-H6: duplicate entity_key returns rejected (not retryable_failure)
                dup_charge_key = str(uuid7())
                r_dup1 = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CreatePatientCharge",
                                "entityKey": dup_charge_key,
                                "expectedVersion": 0,
                                "payload": {
                                    "patientId": str(patient_id),
                                    "description": "Cargo A",
                                    "amount": "10.00",
                                    "currency": "USD",
                                    "adjustReason": "Inicial",
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(r_dup1.json()["results"][0]["status"], "accepted")
                r_dup2 = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CreatePatientCharge",
                                "entityKey": dup_charge_key,
                                "expectedVersion": 0,
                                "payload": {
                                    "patientId": str(patient_id),
                                    "description": "Cargo B",
                                    "amount": "10.00",
                                    "currency": "USD",
                                    "adjustReason": "Duplicado",
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(r_dup2.json()["results"][0]["status"], "rejected")
                self.assertEqual(
                    r_dup2.json()["results"][0]["error"]["code"], "ALREADY_EXISTS"
                )

                # 4. Grants: Cache-Control: no-store, 403 for ungranted assistant, status filter
                grant_op = str(uuid7())
                r_grant = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    json={
                        "operationId": grant_op,
                        "patientId": str(patient_id),
                        "chargeId": str(issued_charge_id),
                        "actions": [
                            "read_charge",
                            "submit_report",
                            "read_result",
                            "read_receipt",
                        ],
                    },
                )
                self.assertEqual(r_grant.status_code, 201, r_grant.text)
                self.assertEqual(r_grant.headers.get("cache-control"), "no-store")
                secret = r_grant.json()["secret"]
                self.assertIsNotNone(secret)

                r_grant_asst = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=asst_headers,
                    json={
                        "operationId": str(uuid7()),
                        "patientId": str(patient_id),
                        "chargeId": str(issued_charge_id),
                        "actions": ["read_charge"],
                    },
                )
                self.assertEqual(r_grant_asst.status_code, 403)

                r_grant_conflict = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    json={
                        "operationId": grant_op,
                        "patientId": str(patient_id),
                        "chargeId": str(issued_charge_id),
                        "actions": ["read_charge"],
                    },
                )
                self.assertEqual(r_grant_conflict.status_code, 409)

                r_grant_cancelled = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "patientId": str(patient_id),
                        "appointmentId": str(cancelled_appt_id),
                        "actions": ["read_charge"],
                    },
                )
                self.assertEqual(
                    r_grant_cancelled.status_code, 404, r_grant_cancelled.text
                )

                # 4b. SetServiceOfferPrice -> RemoveServiceOfferPrice emits tombstone change_kind="remove" (BIL-20)
                offer_key = {
                    "professionalId": str(prof_id),
                    "serviceId": str(service_id),
                }
                r_set_offer = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "SetServiceOfferPrice",
                                "entityKey": offer_key,
                                "expectedVersion": 0,
                                "payload": {"amount": "35.00", "currency": "USD"},
                            }
                        ]
                    },
                )
                self.assertEqual(r_set_offer.status_code, 200, r_set_offer.text)
                self.assertEqual(r_set_offer.json()["results"][0]["status"], "accepted")

                r_rem_offer = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "RemoveServiceOfferPrice",
                                "entityKey": offer_key,
                                "expectedVersion": 1,
                                "payload": {},
                            }
                        ]
                    },
                )
                self.assertEqual(r_rem_offer.status_code, 200, r_rem_offer.text)
                self.assertEqual(r_rem_offer.json()["results"][0]["status"], "accepted")
                async with session_factory() as check_db:
                    from sqlalchemy import text as sa_text

                    row = (
                        await check_db.execute(
                            sa_text(
                                "SELECT change_kind, projection_json FROM nightingale.change_log "
                                "WHERE account_id=:aid AND entity_type='service_offer_price' "
                                "ORDER BY sequence DESC LIMIT 1"
                            ),
                            {"aid": account_id},
                        )
                    ).one()
                    self.assertEqual(row.change_kind, "remove")
                    self.assertIsNone(row.projection_json)

                r_grants_active = await client.get(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    params={"status": "active"},
                )
                self.assertEqual(r_grants_active.status_code, 200)
                self.assertEqual(r_grants_active.json()["total"], 1)

                # M3: invalid grant status filter returns 422 instead of silently ignoring
                r_grants_bad = await client.get(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    params={"status": "invalid"},
                )
                self.assertEqual(r_grants_bad.status_code, 422)

                # 5. Patient report submission, atomic storage error (503), UUIDv4 (422), idempotency conflict
                patient_headers = {"Authorization": f"Bearer {secret}"}
                r_rep_v4 = await client.post(
                    "/v1/patient/billing/reports",
                    headers=patient_headers,
                    data={
                        "operationId": "00000000-0000-4000-8000-000000000003",
                        "chargeId": str(issued_charge_id),
                        "paidOn": now.date().isoformat(),
                        "amount": "20.00",
                        "currency": "USD",
                        "method": "pago movil",
                    },
                    files={"capture": ("cap.png", PNG, "image/png")},
                )
                self.assertEqual(r_rep_v4.status_code, 422)
                with patch.object(
                    report_storage,
                    "save",
                    new=AsyncMock(side_effect=report_storage.StorageError("boom")),
                ):
                    r_fail = await client.post(
                        "/v1/patient/billing/reports",
                        headers=patient_headers,
                        data={
                            "operationId": str(uuid7()),
                            "chargeId": str(issued_charge_id),
                            "paidOn": now.date().isoformat(),
                            "amount": "20.00",
                            "currency": "USD",
                            "method": "pago movil",
                        },
                        files={"capture": ("cap.png", PNG, "image/png")},
                    )
                    self.assertEqual(r_fail.status_code, 503)

                rep1_op = str(uuid7())
                r_rep1 = await client.post(
                    "/v1/patient/billing/reports",
                    headers=patient_headers,
                    data={
                        "operationId": rep1_op,
                        "chargeId": str(issued_charge_id),
                        "paidOn": now.date().isoformat(),
                        "amount": "20.00",
                        "currency": "USD",
                        "method": "pago movil",
                    },
                    files={"capture": ("cap.png", PNG, "image/png")},
                )
                self.assertEqual(r_rep1.status_code, 201, r_rep1.text)

                r_rep_conflict = await client.post(
                    "/v1/patient/billing/reports",
                    headers=patient_headers,
                    data={
                        "operationId": rep1_op,
                        "chargeId": str(issued_charge_id),
                        "paidOn": now.date().isoformat(),
                        "amount": "25.00",
                        "currency": "USD",
                        "method": "pago movil",
                    },
                    files={"capture": ("cap.png", PNG, "image/png")},
                )
                self.assertEqual(r_rep_conflict.status_code, 409)
                self.assertEqual(r_rep_conflict.json()["code"], "IDEMPOTENCY_CONFLICT")

                # Reject first report, submit second report, confirm patient sees "pending" (not "rejected")
                r_rej = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep1_op}/rejection",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "reason": "foto borrosa",
                    },
                )
                self.assertEqual(r_rej.status_code, 200, r_rej.text)

                rep2_op = str(uuid7())
                r_rep2 = await client.post(
                    "/v1/patient/billing/reports",
                    headers=patient_headers,
                    data={
                        "operationId": rep2_op,
                        "chargeId": str(issued_charge_id),
                        "paidOn": now.date().isoformat(),
                        "amount": "20.00",
                        "currency": "USD",
                        "method": "pago movil",
                        "previousReportId": rep1_op,
                    },
                    files={"capture": ("cap2.png", PNG + b"2", "image/png")},
                )
                self.assertEqual(r_rep2.status_code, 201, r_rep2.text)

                r_pt_charge = await client.get(
                    "/v1/patient/billing/charge", headers=patient_headers
                )
                self.assertEqual(r_pt_charge.status_code, 200, r_pt_charge.text)
                self.assertEqual(
                    r_pt_charge.json()["items"][0]["reviewState"], "pending"
                )

                # AUD-H12: GET /billing/reports?status=all returns rejected + pending
                r_all_reports = await client.get(
                    f"/v1/accounts/{account_id}/billing/reports",
                    headers=owner_headers,
                    params={"status": "all"},
                )
                self.assertEqual(r_all_reports.status_code, 200, r_all_reports.text)
                self.assertEqual(r_all_reports.json()["total"], 2)
                self.assertIn("sizeBytes", r_all_reports.json()["items"][0]["evidence"])
                self.assertIn(
                    "uploadedAt", r_all_reports.json()["items"][0]["evidence"]
                )

                # Evidence download route (owner authorized)
                r_ev = await client.get(
                    f"/v1/accounts/{account_id}/billing/reports/{rep1_op}/evidence",
                    headers=owner_headers,
                )
                self.assertEqual(r_ev.status_code, 200)
                self.assertEqual(r_ev.content, PNG)

                # Approve rep2 with tiny VES -> 422 PAYMENT_MISMATCH (not 500)
                r_app_tiny = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}/approval",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "verifiedPaidOn": now.date().isoformat(),
                        "verifiedAmount": "1.00",
                        "verifiedCurrency": "VES",
                        "method": "pago movil",
                    },
                )
                self.assertEqual(r_app_tiny.status_code, 422, r_app_tiny.text)
                self.assertEqual(r_app_tiny.json()["code"], "PAYMENT_MISMATCH")

                # Patient receipt download route
                r_pt_pdf = await client.get(
                    f"/v1/patient/billing/payments/{pay_op}/receipt",
                    headers=patient_headers,
                )
                self.assertEqual(r_pt_pdf.status_code, 200)
                self.assertTrue(r_pt_pdf.content.startswith(b"%PDF-1.4"))

                # 6. Metrics endpoint: naive datetime rejected with 422 (AUD-H1), "from" key (M2), cross-window accuracy
                r_naive = await client.get(
                    f"/v1/accounts/{account_id}/billing/metrics",
                    headers=owner_headers,
                    params={"from": "2026-12-01T00:00:00"},
                )
                self.assertEqual(r_naive.status_code, 422, r_naive.text)

                r_metrics = await client.get(
                    f"/v1/accounts/{account_id}/billing/metrics",
                    headers=owner_headers,
                    params={
                        "from": (now - timedelta(days=5)).isoformat(),
                        "until": (now + timedelta(days=5)).isoformat(),
                        "professionalId": str(prof_id),
                        "currency": "USD",
                    },
                )
                self.assertEqual(r_metrics.status_code, 200, r_metrics.text)
                m = r_metrics.json()
                self.assertIn("from", m)
                self.assertNotIn("from_", m)
                self.assertEqual(Decimal(m["charged"][0]["amount"]), Decimal("100.00"))
                self.assertEqual(Decimal(m["collected"][0]["amount"]), Decimal("91.25"))
                self.assertEqual(
                    Decimal(m["outstanding"][0]["amount"]), Decimal("58.75")
                )
                self.assertEqual(m["partiallyPaid"], 1)
                self.assertEqual(m["paidCharges"], 1)
                self.assertEqual(m["pendingReview"], 1)

                # 7. Revoke grant: assistant gets 403, owner gets 200
                r_rev_asst = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants/{grant_op}/revocation",
                    headers=asst_headers,
                )
                self.assertEqual(r_rev_asst.status_code, 403)
                r_rev = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants/{grant_op}/revocation",
                    headers=owner_headers,
                )
                self.assertEqual(r_rev.status_code, 200)
                self.assertEqual(r_rev.json()["status"], "revoked")

                # 8. Annulment route + replay + conflict (R2-18)
                annul_op = str(uuid7())
                r_ann = await client.post(
                    f"/v1/accounts/{account_id}/billing/payments/{pay_op}/annulment",
                    headers=owner_headers,
                    json={
                        "operationId": annul_op,
                        "expectedVersion": 1,
                        "reason": "Error de registro",
                    },
                )
                self.assertEqual(r_ann.status_code, 200, r_ann.text)
                self.assertEqual(r_ann.json()["status"], "annulled")
                # Replay with the exact same operationId and reason returns 200.
                r_ann_replay = await client.post(
                    f"/v1/accounts/{account_id}/billing/payments/{pay_op}/annulment",
                    headers=owner_headers,
                    json={
                        "operationId": annul_op,
                        "expectedVersion": 1,
                        "reason": "Error de registro",
                    },
                )
                self.assertEqual(r_ann_replay.status_code, 200, r_ann_replay.text)
                self.assertEqual(r_ann_replay.json()["status"], "annulled")
                # Same operationId with different reason returns 409 IDEMPOTENCY_CONFLICT.
                r_ann_conflict = await client.post(
                    f"/v1/accounts/{account_id}/billing/payments/{pay_op}/annulment",
                    headers=owner_headers,
                    json={
                        "operationId": annul_op,
                        "expectedVersion": 1,
                        "reason": "Motivo distinto",
                    },
                )
                self.assertEqual(r_ann_conflict.status_code, 409, r_ann_conflict.text)
                self.assertEqual(r_ann_conflict.json()["code"], "IDEMPOTENCY_CONFLICT")
                r_ann_dup = await client.post(
                    f"/v1/accounts/{account_id}/billing/payments/{pay_op}/annulment",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "reason": "Segundo intento",
                    },
                )
                self.assertEqual(r_ann_dup.status_code, 409)
                self.assertEqual(r_ann_dup.json()["code"], "PAYMENT_ALREADY_ANNULLED")

                # 9. Review fixes regression suite:
                # 9a. Whitespace-only strings rejected with 422 and never corrupt report status.
                r_blank_rate = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "rateDate": (now.date() - timedelta(days=5)).isoformat(),
                        "rateVesPerUsd": "400.00",
                        "source": "   ",
                    },
                )
                self.assertEqual(r_blank_rate.status_code, 422, r_blank_rate.text)

                r_blank_pay = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "5.00",
                        "currency": "USD",
                        "method": "efectivo",
                        "evidenceNote": "   ",
                    },
                )
                self.assertEqual(r_blank_pay.status_code, 422, r_blank_pay.text)

                r_blank_app = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}/approval",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "verifiedPaidOn": now.date().isoformat(),
                        "verifiedAmount": "5.00",
                        "verifiedCurrency": "USD",
                        "method": "   ",
                    },
                )
                self.assertEqual(r_blank_app.status_code, 422, r_blank_app.text)

                r_blank_rej = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}/rejection",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "reason": "   ",
                    },
                )
                self.assertEqual(r_blank_rej.status_code, 422, r_blank_rej.text)

                # rep2 must remain 'pending' (no partial-commit corruption).
                r_rep2_detail = await client.get(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}",
                    headers=owner_headers,
                )
                self.assertEqual(r_rep2_detail.status_code, 200, r_rep2_detail.text)
                self.assertEqual(r_rep2_detail.json()["status"], "pending")

                # 9b. Full /sync/operations lifecycle across draft + non-draft (check_operation_journal 20261223_03)
                life_charge_id = str(uuid7())
                r_lc1 = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CreatePatientCharge",
                                "entityKey": life_charge_id,
                                "expectedVersion": 0,
                                "payload": {
                                    "patientId": str(patient_id),
                                    "serviceId": str(service_id),
                                    "amount": "20.00",
                                    "currency": "USD",
                                    "adjustReason": "Inicial",
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_lc1.json()["results"][0]["status"], "accepted", r_lc1.text
                )
                r_lc2 = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "UpdatePatientCharge",
                                "entityKey": life_charge_id,
                                "expectedVersion": 1,
                                "payload": {"description": "Ajustado"},
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_lc2.json()["results"][0]["status"], "accepted", r_lc2.text
                )
                r_lc3 = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "IssuePatientCharge",
                                "entityKey": life_charge_id,
                                "expectedVersion": 2,
                                "payload": {},
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_lc3.json()["results"][0]["status"], "accepted", r_lc3.text
                )
                r_lc4 = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CancelPatientCharge",
                                "entityKey": life_charge_id,
                                "expectedVersion": 3,
                                "payload": {"reason": "No procedió"},
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_lc4.json()["results"][0]["status"], "accepted", r_lc4.text
                )

                # Whitespace-only CreatePatientCharge description rejected at validation.
                r_blank_charge = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CreatePatientCharge",
                                "entityKey": str(uuid7()),
                                "expectedVersion": 0,
                                "payload": {
                                    "patientId": str(patient_id),
                                    "serviceId": str(service_id),
                                    "description": "   ",
                                    "amount": "10.00",
                                    "currency": "USD",
                                    "adjustReason": "Ajuste",
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_blank_charge.json()["results"][0]["status"], "rejected"
                )

                # 9c. Receipt storage failure on save returns 503 (not 500) for both staff and patient.
                pay_no_receipt = str(uuid7())
                r_pay2 = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": pay_no_receipt,
                        "expectedVersion": 1,
                        "paidOn": now.date().isoformat(),
                        "amount": "5.00",
                        "currency": "USD",
                        "method": "efectivo",
                        "evidenceNote": "Sin pdf",
                    },
                )
                self.assertEqual(r_pay2.status_code, 201, r_pay2.text)
                with patch.object(
                    report_storage,
                    "save",
                    new=AsyncMock(side_effect=report_storage.StorageError("disk full")),
                ):
                    r_staff_503 = await client.get(
                        f"/v1/accounts/{account_id}/billing/payments/{pay_no_receipt}/receipt",
                        headers=owner_headers,
                    )
                    self.assertEqual(r_staff_503.status_code, 503, r_staff_503.text)

                    # Fresh grant for patient receipt test (prior grant was revoked in step 7).
                    r_g2 = await client.post(
                        f"/v1/accounts/{account_id}/billing/grants",
                        headers=owner_headers,
                        json={
                            "operationId": str(uuid7()),
                            "patientId": str(patient_id),
                            "chargeId": str(issued_charge_id),
                            "actions": ["read_receipt"],
                        },
                    )
                    self.assertEqual(r_g2.status_code, 201, r_g2.text)
                    r_pt_503 = await client.get(
                        f"/v1/patient/billing/payments/{pay_no_receipt}/receipt",
                        headers={"Authorization": f"Bearer {r_g2.json()['secret']}"},
                    )
                    self.assertEqual(r_pt_503.status_code, 503, r_pt_503.text)

                # 9d. GRANT_ANCHOR_EXPIRED preserved on 422 (not rewritten to VALIDATION_ERROR).
                old_appt_id = uuid7()
                old_start = (now - timedelta(days=40)).replace(second=0, microsecond=0)
                old_end = old_start + timedelta(minutes=30)
                admin_extra = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_extra.transaction():
                        await admin_extra.execute(
                            """
                            INSERT INTO nightingale.appointments
                                (id,account_id,patient_id,professional_id,service_id,starts_at,ends_at,status,
                                 version,service_name_snapshot,offered_duration_minutes_snapshot,
                                 professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                                 location_country_snapshot,location_state_snapshot,location_city_snapshot,
                                 time_zone_snapshot,created_at,updated_at)
                            VALUES ($1,$2,$3,$4,$5,$6,$7,'completed',2,'Consulta general',30,'Dra. Billing',
                                    'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',$6,$7)
                            """,
                            old_appt_id,
                            account_id,
                            patient_id,
                            prof_id,
                            service_id,
                            old_start,
                            old_end,
                        )
                        await admin_extra.execute(
                            """
                            INSERT INTO nightingale.appointment_histories
                                (appointment_id,account_id,starts_at,ends_at,status,version,
                                 service_name_snapshot,offered_duration_minutes_snapshot,
                                 professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                                 location_country_snapshot,location_state_snapshot,location_city_snapshot,
                                 time_zone_snapshot,action,actor_kind,actor_user_id,change_reason,changed_at)
                            VALUES
                                ($1,$2,$3,$4,'scheduled',1,'Consulta general',30,'Dra. Billing',
                                 'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',
                                 'created','staff',$5,NULL,$3),
                                ($1,$2,$3,$4,'completed',2,'Consulta general',30,'Dra. Billing',
                                 'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',
                                 'completed','staff',$5,NULL,$4)
                            """,
                            old_appt_id,
                            account_id,
                            old_start,
                            old_end,
                            owner_id,
                        )
                finally:
                    await admin_extra.close()
                r_expired_anchor = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "patientId": str(patient_id),
                        "appointmentId": str(old_appt_id),
                        "actions": ["read_charge"],
                    },
                )
                self.assertEqual(
                    r_expired_anchor.status_code, 422, r_expired_anchor.text
                )
                self.assertEqual(
                    r_expired_anchor.json()["code"], "GRANT_ANCHOR_EXPIRED"
                )

                # 9e. Cross-account operation_id collision on approve_report returns 404 (not 409).
                other_owner_id = uuid7()
                other_acct_id = uuid7()
                other_prof_id = uuid7()
                other_pt_id = uuid7()
                other_chg_id = uuid7()
                other_pay_id = uuid7()
                admin_cross = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_cross.transaction():
                        await admin_cross.execute(
                            """
                            INSERT INTO nightingale.app_users
                                (id,oidc_issuer,oidc_subject,display_name,status,created_at,updated_at,version)
                            VALUES ($1,'https://idp.test','other-owner','Otro','active',$2,$2,1)
                            """,
                            other_owner_id,
                            now,
                        )
                        await admin_cross.execute(
                            """
                            INSERT INTO nightingale.accounts
                                (id,kind,owner_user_id,display_name,time_zone,location_name,
                                 location_address,location_country,location_state,location_city)
                            VALUES ($1,'independent',$2,'Otra Cuenta','America/Caracas',
                                    'Otro','Av. 2','VE','Miranda','Caracas')
                            """,
                            other_acct_id,
                            other_owner_id,
                        )
                        await admin_cross.execute(
                            "INSERT INTO nightingale.account_memberships (account_id,user_id) VALUES ($1,$2)",
                            other_acct_id,
                            other_owner_id,
                        )
                        await admin_cross.execute(
                            "INSERT INTO nightingale.account_sync_heads (account_id,last_sequence) VALUES ($1,0)",
                            other_acct_id,
                        )
                        await admin_cross.execute(
                            "INSERT INTO nightingale.professionals (id,user_id,public_name) VALUES ($1,$2,'Dr. Otro')",
                            other_prof_id,
                            other_owner_id,
                        )
                        await admin_cross.execute(
                            "INSERT INTO nightingale.account_professionals (account_id,professional_id,user_id) VALUES ($1,$2,$3)",
                            other_acct_id,
                            other_prof_id,
                            other_owner_id,
                        )
                        await admin_cross.execute(
                            "INSERT INTO nightingale.patients (id) VALUES ($1)",
                            other_pt_id,
                        )
                        await admin_cross.execute(
                            "INSERT INTO nightingale.account_patients (account_id,patient_id,full_name) VALUES ($1,$2,'Otro Px')",
                            other_acct_id,
                            other_pt_id,
                        )
                        await admin_cross.execute(
                            """
                            INSERT INTO nightingale.patient_charges
                                (id,account_id,patient_id,description,amount,currency,price_source,
                                 status,issued_at,created_by)
                            VALUES ($1,$2,$3,'Otro cargo',50.00,'USD','base','issued',$4,$5)
                            """,
                            other_chg_id,
                            other_acct_id,
                            other_pt_id,
                            now,
                            other_owner_id,
                        )
                        await admin_cross.execute(
                            """
                            INSERT INTO nightingale.patient_payments
                                (id,account_id,charge_id,patient_id,origin,amount,currency,paid_on,
                                 method,evidence_note,registered_by)
                            VALUES ($1,$2,$3,$4,'staff_entry',10.00,'USD',$5,'efectivo','nota',$6)
                            """,
                            other_pay_id,
                            other_acct_id,
                            other_chg_id,
                            other_pt_id,
                            now.date(),
                            other_owner_id,
                        )
                finally:
                    await admin_cross.close()
                r_cross_op = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}/approval",
                    headers=owner_headers,
                    json={
                        "operationId": str(other_pay_id),
                        "expectedVersion": 1,
                        "verifiedPaidOn": now.date().isoformat(),
                        "verifiedAmount": "20.00",
                        "verifiedCurrency": "USD",
                        "method": "pago movil",
                    },
                )
                self.assertEqual(r_cross_op.status_code, 404, r_cross_op.text)

                # 9e2. C1: cross-account GET /billing/price-resolution returns uniform 404 PRICE_NOT_DEFINED.
                other_svc_id = uuid7()
                admin_parity = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_parity.transaction():
                        await admin_parity.execute(
                            "INSERT INTO nightingale.services (id,professional_id,name,default_duration_minutes,status) VALUES ($1,$2,'Ajeno',30,'active')",
                            other_svc_id,
                            other_prof_id,
                        )
                        await admin_parity.execute(
                            "INSERT INTO nightingale.professional_services (account_id,professional_id,service_id) VALUES ($1,$2,$3)",
                            other_acct_id,
                            other_prof_id,
                            other_svc_id,
                        )
                        await admin_parity.execute(
                            "INSERT INTO nightingale.service_prices (service_id,professional_id,amount,currency) VALUES ($1,$2,99.00,'USD')",
                            other_svc_id,
                            other_prof_id,
                        )
                finally:
                    await admin_parity.close()
                r_idor = await client.get(
                    f"/v1/accounts/{account_id}/billing/price-resolution",
                    headers=owner_headers,
                    params={
                        "serviceId": str(other_svc_id),
                        "professionalId": str(other_prof_id),
                    },
                )
                self.assertEqual(r_idor.status_code, 404, r_idor.text)
                self.assertEqual(r_idor.json()["code"], "PRICE_NOT_DEFINED")

                # 9e3. H1: VES->USD payment persists sourceAmount & rejects rounding collision with 409.
                ves_rate_date = (now.date() - timedelta(days=5)).isoformat()
                r_ves_rate = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "rateDate": ves_rate_date,
                        "rateVesPerUsd": "40.000000",
                        "source": "BCV",
                    },
                )
                self.assertEqual(r_ves_rate.status_code, 201, r_ves_rate.text)
                ves_op_id = str(uuid7())
                r_ves1 = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": ves_op_id,
                        "expectedVersion": 1,
                        "paidOn": ves_rate_date,
                        "amount": "100.00",
                        "currency": "VES",
                        "method": "pago movil",
                        "evidenceNote": "VES exacto",
                    },
                )
                self.assertEqual(r_ves1.status_code, 201, r_ves1.text)
                ves_body = r_ves1.json()
                self.assertEqual(ves_body["amount"], "2.50")
                self.assertEqual(ves_body["sourceAmount"], "100.00")
                self.assertEqual(ves_body["patientId"], str(patient_id))
                self.assertIn("updatedAt", ves_body)
                # Same operationId, different VES amount (100.19/40 = 2.50475 -> 2.50 USD) => 409!
                r_ves_collide = await client.post(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}/payments",
                    headers=owner_headers,
                    json={
                        "operationId": ves_op_id,
                        "expectedVersion": 1,
                        "paidOn": ves_rate_date,
                        "amount": "100.19",
                        "currency": "VES",
                        "method": "pago movil",
                        "evidenceNote": "VES exacto",
                    },
                )
                self.assertEqual(r_ves_collide.status_code, 409, r_ves_collide.text)

                # 9e4. H6: Appointment-anchored grant without issued charge returns non-binding estimate.
                est_appt_id = uuid7()
                est_start = (now + timedelta(days=1)).replace(second=0, microsecond=0)
                est_end = est_start + timedelta(minutes=30)
                admin_est = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_est.transaction():
                        await admin_est.execute(
                            """
                            INSERT INTO nightingale.service_prices (service_id,professional_id,amount,currency)
                            VALUES ($1,$2,50.00,'USD')
                            ON CONFLICT (professional_id, service_id) DO NOTHING
                            """,
                            service_id,
                            prof_id,
                        )
                        await admin_est.execute(
                            """
                            INSERT INTO nightingale.appointments
                                (id,account_id,patient_id,professional_id,service_id,starts_at,ends_at,status,
                                 version,service_name_snapshot,offered_duration_minutes_snapshot,
                                 professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                                 location_country_snapshot,location_state_snapshot,location_city_snapshot,
                                 time_zone_snapshot,created_at,updated_at)
                            VALUES ($1,$2,$3,$4,$5,$6,$7,'scheduled',1,'Consulta general',30,'Dra. Billing',
                                    'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',$8,$8)
                            """,
                            est_appt_id,
                            account_id,
                            patient_id,
                            prof_id,
                            service_id,
                            est_start,
                            est_end,
                            now,
                        )
                        await admin_est.execute(
                            """
                            INSERT INTO nightingale.appointment_histories
                                (appointment_id,account_id,starts_at,ends_at,status,version,
                                 service_name_snapshot,offered_duration_minutes_snapshot,
                                 professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                                 location_country_snapshot,location_state_snapshot,location_city_snapshot,
                                 time_zone_snapshot,action,actor_kind,actor_user_id,change_reason,changed_at)
                            VALUES ($1,$2,$3,$4,'scheduled',1,'Consulta general',30,'Dra. Billing',
                                    'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas',
                                    'created','staff',$5,NULL,$6)
                            """,
                            est_appt_id,
                            account_id,
                            est_start,
                            est_end,
                            owner_id,
                            now,
                        )
                finally:
                    await admin_est.close()
                r_est_grant = await client.post(
                    f"/v1/accounts/{account_id}/billing/grants",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "patientId": str(patient_id),
                        "appointmentId": str(est_appt_id),
                        "actions": ["read_charge"],
                    },
                )
                self.assertEqual(r_est_grant.status_code, 201, r_est_grant.text)
                r_est_read = await client.get(
                    "/v1/patient/billing/charge",
                    headers={"Authorization": f"Bearer {r_est_grant.json()['secret']}"},
                )
                self.assertEqual(r_est_read.status_code, 200, r_est_read.text)
                est_payload = r_est_read.json()
                self.assertEqual(est_payload["items"], [])
                self.assertIsNotNone(est_payload["estimate"])
                self.assertTrue(est_payload["estimate"]["nonBinding"])

                # 9e5. M2: referenceWarnings catches same last-4 across different charges.
                chg2_id = uuid7()
                rep_other_chg = uuid7()
                admin_ref = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_ref.transaction():
                        await admin_ref.execute(
                            """
                            INSERT INTO nightingale.patient_charges
                                (id,account_id,patient_id,description,amount,currency,price_source,
                                 status,issued_at,created_by)
                            VALUES ($1,$2,$3,'Segundo cargo',20.00,'USD','base','issued',$4,$5)
                            """,
                            chg2_id,
                            account_id,
                            patient_id,
                            now,
                            owner_id,
                        )
                        await admin_ref.execute(
                            "UPDATE nightingale.patient_payment_reports SET declared_reference_last4='4321' WHERE id=$1",
                            rep2_op,
                        )
                        g_ref_id = uuid7()
                        await admin_ref.execute(
                            """
                            INSERT INTO nightingale.patient_billing_grants
                                (id,account_id,patient_id,charge_id,token_hash,actions,expires_at,created_by)
                            VALUES ($1,$2,$3,$4,$5,ARRAY['submit_report'],$6,$7)
                            """,
                            g_ref_id,
                            account_id,
                            patient_id,
                            chg2_id,
                            "a" * 64,
                            now + timedelta(days=10),
                            owner_id,
                        )
                        await admin_ref.execute(
                            """
                            INSERT INTO nightingale.patient_payment_reports
                                (id,account_id,charge_id,patient_id,grant_id,status,
                                 declared_paid_on,declared_amount,declared_currency,declared_method,
                                 declared_reference_last4)
                            VALUES ($1,$2,$3,$4,$5,'pending',$6,20.00,'USD','pago movil','4321')
                            """,
                            rep_other_chg,
                            account_id,
                            chg2_id,
                            patient_id,
                            g_ref_id,
                            now.date(),
                        )
                finally:
                    await admin_ref.close()
                r_ref_detail = await client.get(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}",
                    headers=owner_headers,
                )
                self.assertEqual(r_ref_detail.status_code, 200, r_ref_detail.text)
                warn_ids = [
                    w["reportId"] for w in r_ref_detail.json()["referenceWarnings"]
                ]
                self.assertIn(str(rep_other_chg), warn_ids)

                # 9e6. M3: transient StorageError on receipt fetch returns 503 (not 404).
                # Generate receipt once on ves_op_id first, then fail fetch with StorageError.
                r_rcpt_ok = await client.get(
                    f"/v1/accounts/{account_id}/billing/payments/{ves_op_id}/receipt",
                    headers=owner_headers,
                )
                self.assertEqual(r_rcpt_ok.status_code, 200, r_rcpt_ok.text)
                self.assertIn(b"/Encoding /WinAnsiEncoding", r_rcpt_ok.content)
                self.assertIn(b"Consulta: Consulta Billing", r_rcpt_ok.content)
                self.assertIn(b"Paciente: Paciente HTTP", r_rcpt_ok.content)
                self.assertIn(
                    b"Importe original verificado: 100.00 VES", r_rcpt_ok.content
                )
                with patch.object(
                    report_storage,
                    "fetch",
                    new=AsyncMock(side_effect=report_storage.StorageError("s3 outage")),
                ):
                    r_rcpt_fetch_503 = await client.get(
                        f"/v1/accounts/{account_id}/billing/payments/{ves_op_id}/receipt",
                        headers=owner_headers,
                    )
                    self.assertEqual(
                        r_rcpt_fetch_503.status_code, 503, r_rcpt_fetch_503.text
                    )

                # Evidence 404 vs 503 (R2-14 / R2-25)
                with patch.object(
                    report_storage,
                    "fetch",
                    new=AsyncMock(
                        side_effect=report_storage.StorageNotFoundError("gone")
                    ),
                ):
                    r_ev_404 = await client.get(
                        f"/v1/accounts/{account_id}/billing/reports/{rep1_op}/evidence",
                        headers=owner_headers,
                    )
                    self.assertEqual(r_ev_404.status_code, 404, r_ev_404.text)
                with patch.object(
                    report_storage,
                    "fetch",
                    new=AsyncMock(side_effect=report_storage.StorageError("s3 down")),
                ):
                    r_ev_503 = await client.get(
                        f"/v1/accounts/{account_id}/billing/reports/{rep1_op}/evidence",
                        headers=owner_headers,
                    )
                    self.assertEqual(r_ev_503.status_code, 503, r_ev_503.text)

                # 9e7. R2-02: approve VES->USD report, annul payment, replay returns annulled + sourceAmount.
                approve_ves_op = str(uuid7())
                r_app_ves = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}/approval",
                    headers=owner_headers,
                    json={
                        "operationId": approve_ves_op,
                        "expectedVersion": 1,
                        "verifiedPaidOn": ves_rate_date,
                        "verifiedAmount": "100.00",
                        "verifiedCurrency": "VES",
                        "method": "pago movil",
                    },
                )
                self.assertEqual(r_app_ves.status_code, 200, r_app_ves.text)
                app_ves_body = r_app_ves.json()
                self.assertEqual(app_ves_body["status"], "active")
                self.assertEqual(app_ves_body["sourceAmount"], "100.00")
                r_detail_src = await client.get(
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}",
                    headers=owner_headers,
                )
                self.assertEqual(r_detail_src.status_code, 200, r_detail_src.text)
                approved_entry = next(
                    p
                    for p in r_detail_src.json()["payments"]
                    if p["paymentId"] == approve_ves_op
                )
                self.assertEqual(approved_entry["sourceAmount"], "100.00")
                r_ann_app = await client.post(
                    f"/v1/accounts/{account_id}/billing/payments/{approve_ves_op}/annulment",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "reason": "Error de verificacion",
                    },
                )
                self.assertEqual(r_ann_app.status_code, 200, r_ann_app.text)
                r_app_replay = await client.post(
                    f"/v1/accounts/{account_id}/billing/reports/{rep2_op}/approval",
                    headers=owner_headers,
                    json={
                        "operationId": approve_ves_op,
                        "expectedVersion": 1,
                        "verifiedPaidOn": ves_rate_date,
                        "verifiedAmount": "100.00",
                        "verifiedCurrency": "VES",
                        "method": "pago movil",
                    },
                )
                self.assertEqual(r_app_replay.status_code, 200, r_app_replay.text)
                self.assertTrue(r_app_replay.json()["duplicate"])
                self.assertEqual(r_app_replay.json()["status"], "annulled")
                self.assertEqual(r_app_replay.json()["sourceAmount"], "100.00")

                # 9e8. R2-13: UpdatePatientCharge with {"amount": null} is rejected.
                r_null_upd = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "UpdatePatientCharge",
                                "entityKey": str(draft_charge_id),
                                "expectedVersion": 1,
                                "payload": {"amount": None},
                            }
                        ]
                    },
                )
                self.assertEqual(r_null_upd.status_code, 200, r_null_upd.text)
                self.assertEqual(
                    r_null_upd.json()["results"][0]["status"],
                    "rejected",
                    r_null_upd.text,
                )
                self.assertEqual(
                    r_null_upd.json()["results"][0]["error"]["code"],
                    "VALIDATION_ERROR",
                    r_null_upd.text,
                )

                # 9e9. R2-01 + R2-15: real assistant permission matrix & receipt revocation bypass check.
                asst_grant_op = {
                    "operationId": str(uuid7()),
                    "contractVersion": 1,
                    "action": "SetMemberBillingPermissions",
                    "entityKey": str(asst_id),
                    "expectedVersion": 1,
                    "payload": {
                        "billingPermissions": {
                            "billingRead": "none",
                            "billingCharges": "granted",
                            "billingReview": "none",
                        }
                    },
                }
                r_grant_c = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={"operations": [asst_grant_op]},
                )
                self.assertEqual(
                    r_grant_c.json()["results"][0]["status"], "accepted", r_grant_c.text
                )
                # billing_charges alone CAN resolve price, CANNOT read reports/payments.
                r_c_price = await client.get(
                    f"/v1/accounts/{account_id}/billing/price-resolution",
                    headers=asst_headers,
                    params={
                        "serviceId": str(service_id),
                        "professionalId": str(prof_id),
                    },
                )
                self.assertEqual(r_c_price.status_code, 200, r_c_price.text)
                self.assertEqual(
                    (
                        await client.get(
                            f"/v1/accounts/{account_id}/billing/reports",
                            headers=asst_headers,
                        )
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    (
                        await client.get(
                            f"/v1/accounts/{account_id}/billing/payments",
                            headers=asst_headers,
                        )
                    ).status_code,
                    403,
                )
                # Assistant creates a charge draft via sync.
                asst_charge_op_id = str(uuid7())
                asst_charge_op = {
                    "operationId": asst_charge_op_id,
                    "contractVersion": 1,
                    "action": "CreatePatientCharge",
                    "entityKey": str(uuid7()),
                    "expectedVersion": 0,
                    "payload": {
                        "patientId": str(patient_id),
                        "description": "Cargo asistente",
                        "amount": "12.00",
                        "currency": "USD",
                        "adjustReason": "Manual",
                    },
                }
                r_ac = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=asst_headers,
                    json={"operations": [asst_charge_op]},
                )
                self.assertEqual(
                    r_ac.json()["results"][0]["status"], "accepted", r_ac.text
                )
                # Switch assistant to billing_read ONLY (revoking billing_charges).
                r_grant_r = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "SetMemberBillingPermissions",
                                "entityKey": str(asst_id),
                                "expectedVersion": 2,
                                "payload": {
                                    "billingPermissions": {
                                        "billingRead": "granted",
                                        "billingCharges": "none",
                                        "billingReview": "none",
                                    }
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_grant_r.json()["results"][0]["status"], "accepted", r_grant_r.text
                )
                # R2-01: revoked assistant gets 403 on GET /sync/operations/{op} and replay POST.
                r_rev_get = await client.get(
                    f"/v1/accounts/{account_id}/sync/operations/{asst_charge_op_id}",
                    headers=asst_headers,
                )
                self.assertEqual(r_rev_get.status_code, 403, r_rev_get.text)
                r_rev_replay = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=asst_headers,
                    json={"operations": [asst_charge_op]},
                )
                self.assertEqual(r_rev_replay.status_code, 403, r_rev_replay.text)
                # R2-15: billing_read assistant CAN read reports, detail, evidence, payments, receipt, price, charges/{id}, rates, grants.
                for url in (
                    f"/v1/accounts/{account_id}/billing/reports",
                    f"/v1/accounts/{account_id}/billing/reports/{rep1_op}",
                    f"/v1/accounts/{account_id}/billing/reports/{rep1_op}/evidence",
                    f"/v1/accounts/{account_id}/billing/payments",
                    f"/v1/accounts/{account_id}/billing/payments/{ves_op_id}/receipt",
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}",
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    f"/v1/accounts/{account_id}/billing/grants",
                ):
                    r_ok = await client.get(url, headers=asst_headers)
                    self.assertEqual(
                        r_ok.status_code, 200, f"{url}: {r_ok.status_code} {r_ok.text}"
                    )
                # Switch assistant to billing_review ONLY.
                r_grant_v = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "SetMemberBillingPermissions",
                                "entityKey": str(asst_id),
                                "expectedVersion": 3,
                                "payload": {
                                    "billingPermissions": {
                                        "billingRead": "none",
                                        "billingCharges": "none",
                                        "billingReview": "granted",
                                    }
                                },
                            }
                        ]
                    },
                )
                self.assertEqual(
                    r_grant_v.json()["results"][0]["status"], "accepted", r_grant_v.text
                )
                for url in (
                    f"/v1/accounts/{account_id}/billing/reports",
                    f"/v1/accounts/{account_id}/billing/reports/{rep1_op}",
                    f"/v1/accounts/{account_id}/billing/reports/{rep1_op}/evidence",
                    f"/v1/accounts/{account_id}/billing/payments",
                    f"/v1/accounts/{account_id}/billing/payments/{ves_op_id}/receipt",
                    f"/v1/accounts/{account_id}/billing/charges/{issued_charge_id}",
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    f"/v1/accounts/{account_id}/billing/grants",
                ):
                    r_ok = await client.get(url, headers=asst_headers)
                    self.assertEqual(
                        r_ok.status_code, 200, f"{url}: {r_ok.status_code} {r_ok.text}"
                    )
                self.assertEqual(
                    (
                        await client.get(
                            f"/v1/accounts/{account_id}/billing/price-resolution",
                            headers=asst_headers,
                            params={
                                "serviceId": str(service_id),
                                "professionalId": str(prof_id),
                            },
                        )
                    ).status_code,
                    403,
                )

                # 9e10. R2-12: inactive service/offer returns 404 PRICE_NOT_DEFINED and blocks CreatePatientCharge.
                inactive_svc_id = uuid7()
                admin_inact = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_inact.transaction():
                        await admin_inact.execute(
                            "INSERT INTO nightingale.services (id,professional_id,name,default_duration_minutes,status) VALUES ($1,$2,'Servicio inactivo',30,'inactive')",
                            inactive_svc_id,
                            prof_id,
                        )
                        await admin_inact.execute(
                            "INSERT INTO nightingale.professional_services (account_id,professional_id,service_id,status) VALUES ($1,$2,$3,'active')",
                            account_id,
                            prof_id,
                            inactive_svc_id,
                        )
                        await admin_inact.execute(
                            "INSERT INTO nightingale.service_prices (service_id,professional_id,amount,currency) VALUES ($1,$2,45.00,'USD')",
                            inactive_svc_id,
                            prof_id,
                        )
                finally:
                    await admin_inact.close()
                r_inact_price = await client.get(
                    f"/v1/accounts/{account_id}/billing/price-resolution",
                    headers=owner_headers,
                    params={
                        "serviceId": str(inactive_svc_id),
                        "professionalId": str(prof_id),
                    },
                )
                self.assertEqual(r_inact_price.status_code, 404, r_inact_price.text)
                self.assertEqual(r_inact_price.json()["code"], "PRICE_NOT_DEFINED")
                r_inact_chg = await client.post(
                    f"/v1/accounts/{account_id}/sync/operations",
                    headers=owner_headers,
                    json={
                        "operations": [
                            {
                                "operationId": str(uuid7()),
                                "contractVersion": 1,
                                "action": "CreatePatientCharge",
                                "entityKey": str(uuid7()),
                                "expectedVersion": 0,
                                "payload": {
                                    "patientId": str(patient_id),
                                    "serviceId": str(inactive_svc_id),
                                },
                            }
                        ]
                    },
                )
                # Single-op batch with AccountObjectNotFound returns HTTP 404 directly.
                self.assertEqual(r_inact_chg.status_code, 404, r_inact_chg.text)

                # 9f. AUD-H2: commercially suspended account blocked with 403 SUBSCRIPTION_SUSPENDED.
                sub_id = uuid7()
                op_id = uuid7()
                sub_rep_id = uuid7()
                sub_rev_id = uuid7()
                admin_sub = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    async with admin_sub.transaction():
                        plan_ver_id = await admin_sub.fetchval(
                            "SELECT id FROM nightingale.subscription_plan_versions LIMIT 1"
                        )
                        await admin_sub.execute(
                            """
                            INSERT INTO nightingale.platform_operators
                                (id,oidc_issuer,oidc_subject,display_name,actions)
                            VALUES ($1,'fixture','billing-http-op','op',ARRAY['review'])
                            """,
                            op_id,
                        )
                        await admin_sub.execute(
                            """
                            INSERT INTO nightingale.account_subscriptions
                                (id,account_id,plan_version_id,status,created_at,updated_at,version)
                            VALUES ($1,$2,$3,'suspended',$4,$4,1)
                            """,
                            sub_id,
                            account_id,
                            plan_ver_id,
                            now - timedelta(days=45),
                        )
                        await admin_sub.execute(
                            """
                            INSERT INTO nightingale.payment_reports
                                (id,account_id,subscription_id,plan_version_id,periodicity,
                                 declared_paid_on,declared_amount,declared_currency,declared_method,submitted_by)
                            VALUES ($1,$2,$3,$4,'days_30',$5,18.00,'USD','fixture',$6)
                            """,
                            sub_rep_id,
                            account_id,
                            sub_id,
                            plan_ver_id,
                            (now - timedelta(days=40)).date(),
                            owner_id,
                        )
                        await admin_sub.execute(
                            """
                            INSERT INTO nightingale.subscription_reviews
                                (id,report_id,operator_id,decision,verified_paid_on,verified_amount,verified_currency)
                            VALUES ($1,$2,$3,'approved',$4,18.00,'USD')
                            """,
                            sub_rev_id,
                            sub_rep_id,
                            op_id,
                            (now - timedelta(days=40)).date(),
                        )
                        await admin_sub.execute(
                            """
                            INSERT INTO nightingale.subscription_periods
                                (id,subscription_id,plan_version_id,periodicity,starts_at,ends_at,sequence,origin_review_id,created_at)
                            VALUES ($1,$2,$3,'days_30',$4,$5,1,$6,$4)
                            """,
                            uuid7(),
                            sub_id,
                            plan_ver_id,
                            now - timedelta(days=40),
                            now - timedelta(days=10),
                            sub_rev_id,
                        )
                finally:
                    await admin_sub.close()
                r_susp = await client.post(
                    f"/v1/accounts/{account_id}/billing/exchange-rates",
                    headers=owner_headers,
                    json={
                        "operationId": str(uuid7()),
                        "rateDate": (now.date() - timedelta(days=9)).isoformat(),
                        "rateVesPerUsd": "400.00",
                        "source": "BCV",
                    },
                )
                self.assertEqual(r_susp.status_code, 403, r_susp.text)
                self.assertEqual(r_susp.json()["code"], "SUBSCRIPTION_SUSPENDED")

                # 10. AUD-H2: inactive account owner blocked from billing HTTP
                admin_check = await asyncpg.connect(
                    host="127.0.0.1",
                    port=PG_PORT,
                    user="nightingale_migrator",
                    password=MIGRATOR_PASS,
                    database=db_name,
                )
                try:
                    await admin_check.execute(
                        "UPDATE nightingale.accounts SET status='inactive' WHERE id=$1",
                        account_id,
                    )
                finally:
                    await admin_check.close()
                r_inactive = await client.get(
                    f"/v1/accounts/{account_id}/billing/charges",
                    headers=owner_headers,
                )
                self.assertEqual(r_inactive.status_code, 403, r_inactive.text)
        finally:
            app.dependency_overrides.pop(get_db, None)
            storage_settings.STORAGE_ROOT = prev_storage_root
            api_settings.sync_signing_key = prev_signing_key
            if engine is not None:
                await engine.dispose()
            tmp_storage.cleanup()
            admin = await asyncpg.connect(
                host="127.0.0.1",
                port=PG_PORT,
                user="nightingale_fixture",
                password=ADMIN_PASS,
                database="postgres",
            )
            try:
                await admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
            finally:
                await admin.close()


if __name__ == "__main__":
    unittest.main()
