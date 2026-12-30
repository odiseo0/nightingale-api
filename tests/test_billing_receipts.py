import asyncio
import runpy
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid7

import asyncpg
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.api.accounts.domain.errors import AccountObjectNotFound
from src.api.billing.application.direct_payment_cases import (
    DirectPaymentRequest,
    register_direct_payment,
)
from src.api.billing.application.receipt_cases import read_receipt_detached
from src.api.billing.application.report_cases import StorageUnavailableError
from src.core import Err, Ok
from src.core.services import report_storage
from src.settings.storage_settings import storage_settings
from tests.test_billing_corrections import (
    ACCOUNT_ID,
    CHARGE_ID,
    PATIENT_ID,
    USER_ID,
    context,
)

ROOT = Path(__file__).resolve().parents[1]
support = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))


class BillingReceiptTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        asyncio.run(cls._prepare())

    @classmethod
    async def _prepare(cls):
        await support["prepare_database"]()
        result = support["migrate"]("upgrade", "head")
        assert result.returncode == 0, result.stderr or result.stdout

    @classmethod
    def tearDownClass(cls):
        async def drop():
            admin = await support["connect_admin"]()
            try:
                await admin.execute(
                    f'DROP DATABASE IF EXISTS "{support["DATABASE"]}" WITH (FORCE)'
                )
            finally:
                await admin.close()

        asyncio.run(drop())

    async def asyncSetUp(self):
        self.admin = await asyncpg.connect(
            host="127.0.0.1",
            port=support["PORT"],
            user="nightingale_fixture",
            password="Fixture-postgres-only-2026!",
            database=support["DATABASE"],
            timeout=10,
        )
        await self.admin.execute(f"""
            TRUNCATE nightingale.payment_receipts, nightingale.patient_payments,
                     nightingale.charge_histories, nightingale.audit_events,
                     nightingale.devices, nightingale.patient_charges,
                     nightingale.account_patients, nightingale.patients,
                     nightingale.account_sync_heads, nightingale.account_memberships,
                     nightingale.accounts, nightingale.app_users CASCADE;
            INSERT INTO nightingale.app_users (id,oidc_issuer,oidc_subject,display_name)
            VALUES ('{USER_ID}','fixture','receipts-owner','Fixture');
            INSERT INTO nightingale.accounts
                (id,kind,owner_user_id,display_name,time_zone,location_name,location_address,
                 location_country,location_state,location_city)
            VALUES ('{ACCOUNT_ID}','clinic','{USER_ID}','Clínica Niño Jesús','America/Caracas',
                    'Fixture','Fixture','VE','Fixture','Fixture');
            INSERT INTO nightingale.account_memberships (account_id,user_id)
            VALUES ('{ACCOUNT_ID}','{USER_ID}');
            INSERT INTO nightingale.account_sync_heads (account_id,last_sequence)
            VALUES ('{ACCOUNT_ID}',0);
            INSERT INTO nightingale.devices
                (id,user_id,display_name,client_version,local_schema_version)
            VALUES ('019ca000-0000-7000-8000-000000000070','{USER_ID}','Fixture device','0.1.0',1);
            INSERT INTO nightingale.patients (id) VALUES ('{PATIENT_ID}');
            INSERT INTO nightingale.account_patients (account_id,patient_id,full_name)
            VALUES ('{ACCOUNT_ID}','{PATIENT_ID}','María José Peña');
            INSERT INTO nightingale.patient_charges
                (id,account_id,patient_id,description,amount,currency,price_source,
                 status,issued_at,created_by)
            VALUES ('{CHARGE_ID}','{ACCOUNT_ID}','{PATIENT_ID}','Consulta ficticia',
                    100.00,'USD','base','issued','2026-11-27T15:00:00Z','{USER_ID}');
        """)
        self.engine = create_async_engine(
            support["database_url"]("nightingale_app", support["APP_PASSWORD"])
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()
        await self.admin.close()
        folder = Path(storage_settings.STORAGE_ROOT) / str(ACCOUNT_ID)
        if folder.is_dir():
            for item in folder.iterdir():
                item.unlink()
            folder.rmdir()

    async def test_receipt_is_a_private_pdf_with_frozen_snapshot(self):
        async with self.sessions() as db, db.begin():
            await db.execute(
                text(
                    "INSERT INTO nightingale.billing_exchange_rates "
                    "(id,account_id,rate_date,rate_ves_per_usd,source,registered_by) "
                    "VALUES (:id,:aid,'2026-11-27',40.00,'BCV',:uid)"
                ),
                {"id": uuid7(), "aid": ACCOUNT_ID, "uid": USER_ID},
            )
            paid = await register_direct_payment(
                db,
                context(),
                CHARGE_ID,
                DirectPaymentRequest.model_validate(
                    {
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": "2026-11-27",
                        "amount": "1600.00",
                        "currency": "VES",
                        "method": "pago móvil",
                        "referenceLast4": "0071",
                        "evidenceNote": "recibo interno\ncon salto",
                    }
                ),
            )
            assert isinstance(paid, Ok)
            payment_id = paid.value.payment_id

        async with self.sessions() as db:
            r1 = await read_receipt_detached(db, ACCOUNT_ID, payment_id)
            assert isinstance(r1, Ok)
            content_type, content = r1.value

            self.assertEqual(content_type, "application/pdf")
            self.assertTrue(content.startswith(b"%PDF-1.4"))
            self.assertIn(b"/Encoding /WinAnsiEncoding", content)
            self.assertIn(b"56 756 Td", content)
            self.assertIn(b"no es una factura fiscal", content)
            self.assertIn(b"40.00 USD", content)
            self.assertIn(b"0071", content)
            self.assertIn("Consulta: Clínica Niño Jesús".encode("cp1252"), content)
            self.assertIn("Paciente: María José Peña".encode("cp1252"), content)
            self.assertIn(
                rb"Importe original verificado: 1600.00 VES \(redondeo half-up\)",
                content,
            )

            db_receipt_id = await db.scalar(
                text(
                    "SELECT id FROM nightingale.payment_receipts WHERE payment_id=:pid"
                ),
                {"pid": payment_id},
            )
            self.assertIn(f"Comprobante: {db_receipt_id}".encode(), content)

        async with self.sessions() as db:
            # One receipt per payment: a second download returns the same bytes.
            r2 = await read_receipt_detached(db, ACCOUNT_ID, payment_id)
            assert isinstance(r2, Ok)
            again_type, again = r2.value

            self.assertEqual((again_type, again), (content_type, content))

            missing = await read_receipt_detached(db, ACCOUNT_ID, uuid7())
            assert isinstance(missing, Err)
            self.assertIsInstance(missing.error, AccountObjectNotFound)

            # Cached fetch distinguishes 404 (StorageNotFoundError) from 503 (StorageError).
            with patch.object(
                report_storage,
                "fetch",
                new=AsyncMock(side_effect=report_storage.StorageNotFoundError("gone")),
            ):
                not_found = await read_receipt_detached(db, ACCOUNT_ID, payment_id)
                self.assertIsInstance(not_found, Err)
                assert isinstance(not_found, Err)
                self.assertIsInstance(not_found.error, AccountObjectNotFound)

            with patch.object(
                report_storage,
                "fetch",
                new=AsyncMock(side_effect=report_storage.StorageError("outage")),
            ):
                unavailable = await read_receipt_detached(db, ACCOUNT_ID, payment_id)
                self.assertIsInstance(unavailable, Err)
                assert isinstance(unavailable, Err)
                self.assertIsInstance(unavailable.error, StorageUnavailableError)

    async def test_report_storage_s3_404_raises_not_found(self):
        import httpx

        from src.core.services.garage_storage import GarageStorageClient

        def _make_client(status_code: int, body: bytes = b"") -> GarageStorageClient:
            return GarageStorageClient(
                endpoint="http://garage:3900",
                region="garage",
                access_key="GKTEST",
                secret_key="TESTSECRET",
                default_bucket="bucket",
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(status_code, content=body)
                ),
            )

        for key in ("s3://bucket/missing", "garage://bucket/missing"):
            with (
                patch.object(
                    report_storage,
                    "_get_garage_client",
                    return_value=_make_client(404, b"<Error><Code>NoSuchKey</Code></Error>"),
                ),
                self.assertRaises(report_storage.StorageNotFoundError),
            ):
                await report_storage.fetch(key)

        for key in ("s3://bucket/down", "garage://bucket/down"):
            with patch.object(
                report_storage,
                "_get_garage_client",
                return_value=_make_client(503, b"service down"),
            ):
                with self.assertRaises(report_storage.StorageError) as ctx:
                    await report_storage.fetch(key)
                self.assertNotIsInstance(ctx.exception, report_storage.StorageNotFoundError)

    async def test_read_receipt_detached_handles_first_and_cached_download(self):
        async with self.sessions() as db, db.begin():
            paid = await register_direct_payment(
                db,
                context(),
                CHARGE_ID,
                DirectPaymentRequest.model_validate(
                    {
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "paidOn": "2026-11-27",
                        "amount": "25.00",
                        "currency": "USD",
                        "method": "efectivo ficticio",
                        "evidenceNote": "recibo detached",
                    }
                ),
            )
            assert isinstance(paid, Ok)
            payment_id = paid.value.payment_id

        async with self.sessions() as db:
            rf = await read_receipt_detached(db, ACCOUNT_ID, payment_id)
            assert isinstance(rf, Ok)
            first_type, first_bytes = rf.value

            self.assertEqual(first_type, "application/pdf")
            self.assertTrue(first_bytes.startswith(b"%PDF-1.4"))
            rs = await read_receipt_detached(db, ACCOUNT_ID, payment_id)
            assert isinstance(rs, Ok)
            second_type, second_bytes = rs.value

            self.assertEqual((second_type, second_bytes), (first_type, first_bytes))
            missing = await read_receipt_detached(db, ACCOUNT_ID, uuid7())
            assert isinstance(missing, Err)
            self.assertIsInstance(missing.error, AccountObjectNotFound)


if __name__ == "__main__":
    unittest.main()
