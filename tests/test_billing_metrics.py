import asyncio
import runpy
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid7

import asyncpg
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.api.billing.application.correction_cases import annul_payment
from src.api.billing.application.direct_payment_cases import (
    DirectPaymentRequest,
    register_direct_payment,
)
from src.api.billing.application.metrics_cases import billing_metrics
from src.core import Ok
from tests.test_billing_corrections import (
    ACCOUNT_ID,
    CHARGE_ID,
    PATIENT_ID,
    USER_ID,
    context,
)

ROOT = Path(__file__).resolve().parents[1]
support = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))


def direct(amount: str, currency: str = "USD", *, paid_on: str) -> DirectPaymentRequest:
    return DirectPaymentRequest.model_validate(
        {
            "operationId": str(uuid7()),
            "expectedVersion": 1,
            "paidOn": paid_on,
            "amount": amount,
            "currency": currency,
            "method": "efectivo ficticio",
            "evidenceNote": "recibo ficticio",
        }
    )


class BillingMetricsTests(unittest.IsolatedAsyncioTestCase):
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
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.window_from = self.now - timedelta(days=5)
        self.window_until = self.now + timedelta(days=5)
        self.admin = await asyncpg.connect(
            host="127.0.0.1",
            port=support["PORT"],
            user="nightingale_fixture",
            password="Fixture-postgres-only-2026!",
            database=support["DATABASE"],
            timeout=10,
        )
        await self.admin.execute(f"""
            TRUNCATE nightingale.billing_reviews, nightingale.patient_payments,
                     nightingale.patient_payment_reports, nightingale.patient_billing_grants,
                     nightingale.charge_histories, nightingale.audit_events,
                     nightingale.devices, nightingale.patient_charges,
                     nightingale.account_patients, nightingale.patients,
                     nightingale.account_sync_heads, nightingale.account_memberships,
                     nightingale.accounts, nightingale.app_users CASCADE;
            INSERT INTO nightingale.app_users (id,oidc_issuer,oidc_subject,display_name)
            VALUES ('{USER_ID}','fixture','metrics-owner','Fixture');
            INSERT INTO nightingale.accounts
                (id,kind,owner_user_id,display_name,time_zone,location_name,location_address,
                 location_country,location_state,location_city)
            VALUES ('{ACCOUNT_ID}','clinic','{USER_ID}','Fixture','America/Caracas',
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
            VALUES ('{ACCOUNT_ID}','{PATIENT_ID}','Paciente ficticio');
            INSERT INTO nightingale.patient_charges
                (id,account_id,patient_id,description,amount,currency,price_source,
                 status,issued_at,created_by)
            VALUES
                ('{CHARGE_ID}','{ACCOUNT_ID}','{PATIENT_ID}','Consulta ficticia',
                 100.00,'USD','base','issued','{self.now.isoformat()}','{USER_ID}'),
                ('019ca000-0000-7000-8000-000000000032','{ACCOUNT_ID}','{PATIENT_ID}',
                 'Control ficticio',7204.50,'VES','base','issued',
                 '{self.now.isoformat()}','{USER_ID}'),
                ('019ca000-0000-7000-8000-000000000033','{ACCOUNT_ID}','{PATIENT_ID}',
                 'Borrador ficticio',50.00,'USD','base','draft',NULL,'{USER_ID}');
        """)
        self.engine = create_async_engine(
            support["database_url"]("nightingale_app", support["APP_PASSWORD"])
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()
        await self.admin.close()

    async def test_panel_separates_currencies_and_states(self):
        paid_on = self.now.date().isoformat()
        before_window = self.window_from - timedelta(days=2)
        after_window = self.window_until + timedelta(days=2)
        prior_charge = uuid7()
        cancelled_charge = uuid7()
        free_charge = uuid7()
        future_paid_charge = uuid7()
        service_a = uuid7()
        service_b = uuid7()
        prof_a = uuid7()
        await self.admin.execute(f"""
            INSERT INTO nightingale.professionals (id,user_id,public_name)
            VALUES ('{prof_a}','{USER_ID}','Dr Metrics');
            INSERT INTO nightingale.account_professionals (account_id,professional_id,user_id)
            VALUES ('{ACCOUNT_ID}','{prof_a}','{USER_ID}');
            INSERT INTO nightingale.services (id,professional_id,name,default_duration_minutes)
            VALUES ('{service_a}','{prof_a}','Consulta A',30),
                   ('{service_b}','{prof_a}','Consulta B',30);
            INSERT INTO nightingale.professional_services (account_id,professional_id,service_id)
            VALUES ('{ACCOUNT_ID}','{prof_a}','{service_a}'),
                   ('{ACCOUNT_ID}','{prof_a}','{service_b}');
            INSERT INTO nightingale.patient_charges
                (id,account_id,patient_id,service_id,description,amount,currency,price_source,
                 status,issued_at,cancelled_at,cancellation_reason,created_by)
            VALUES
                ('{prior_charge}','{ACCOUNT_ID}','{PATIENT_ID}','{service_a}',
                 'Cargo mes anterior',50.00,'USD','base','issued',
                 '{before_window.isoformat()}',NULL,NULL,'{USER_ID}'),
                ('{cancelled_charge}','{ACCOUNT_ID}','{PATIENT_ID}','{service_a}',
                 'Cargo cancelado',77.00,'USD','base','cancelled',
                 '{self.now.isoformat()}','{self.now.isoformat()}','error','{USER_ID}'),
                ('{free_charge}','{ACCOUNT_ID}','{PATIENT_ID}','{service_b}',
                 'Cargo gratuito',0.00,'USD','manual','issued',
                 '{self.now.isoformat()}',NULL,NULL,'{USER_ID}'),
                ('{future_paid_charge}','{ACCOUNT_ID}','{PATIENT_ID}','{service_a}',
                 'Cargo pagado luego',30.00,'USD','base','issued',
                 '{self.now.isoformat()}',NULL,NULL,'{USER_ID}');
            INSERT INTO nightingale.patient_billing_grants
                (id,account_id,patient_id,charge_id,token_hash,actions,expires_at,created_by)
            VALUES ('{uuid7()}','{ACCOUNT_ID}','{PATIENT_ID}','{CHARGE_ID}',
                    '{"e" * 64}',ARRAY['read_charge','submit_report'],
                    '{after_window.isoformat()}','{USER_ID}');
            INSERT INTO nightingale.patient_payment_reports
                (id,account_id,charge_id,patient_id,grant_id,declared_paid_on,
                 declared_amount,declared_currency,declared_method,status)
            SELECT '{uuid7()}','{ACCOUNT_ID}','{CHARGE_ID}','{PATIENT_ID}',id,
                   '{paid_on}',20.00,'USD','pago movil','pending'
            FROM nightingale.patient_billing_grants
            WHERE charge_id='{CHARGE_ID}' LIMIT 1;
        """)
        async with self.sessions() as db, db.begin():
            await register_direct_payment(
                db, context(), CHARGE_ID, direct("40.00", paid_on=paid_on)
            )
            # Payment inside window for a charge issued BEFORE the window.
            await register_direct_payment(
                db, context(), prior_charge, direct("50.00", paid_on=paid_on)
            )
            await register_direct_payment(
                db,
                context(),
                "019ca000-0000-7000-8000-000000000032",
                direct("7204.50", "VES", paid_on=paid_on),
            )
            annulled = await register_direct_payment(
                db, context(), CHARGE_ID, direct("10.00", paid_on=paid_on)
            )
            from src.api.billing.application.correction_cases import (
                PaymentAnnulmentRequest,
            )

            assert isinstance(annulled, Ok)
            await annul_payment(
                db,
                context(),
                annulled.value.payment_id,
                PaymentAnnulmentRequest.model_validate(
                    {
                        "operationId": str(uuid7()),
                        "expectedVersion": 1,
                        "reason": "duplicado ficticio",
                    }
                ),
            )

            panel = await billing_metrics(
                db, ACCOUNT_ID, self.window_from, self.window_until
            )
            charged = {a.currency: a.amount for a in panel.charged}
            # Cancelled (77.00) and draft (50.00) excluded; issued window charges: 100 + 0 + 30 = 130 USD, 7204.50 VES.
            self.assertEqual(
                charged, {"USD": Decimal("130.00"), "VES": Decimal("7204.50")}
            )
            collected = {a.currency: a.amount for a in panel.collected}
            # Annulled (10) excluded; prior_charge payment (50) IS collected in window!
            self.assertEqual(
                collected, {"USD": Decimal("90.00"), "VES": Decimal("7204.50")}
            )
            outstanding = {a.currency: a.amount for a in panel.outstanding}
            # Outstanding is strictly per-charge from window-issued charges: (100-40) + 0 + 30 = 90 USD, 0 VES.
            self.assertEqual(
                outstanding, {"USD": Decimal("90.00"), "VES": Decimal("0.00")}
            )
            annulments = {a.currency: a.amount for a in panel.annulments}
            self.assertEqual(annulments, {"USD": Decimal("10.00")})
            self.assertEqual(panel.partially_paid, 1)
            # Paid charges: VES charge (7204.50) + free USD charge (0.00) = 2.
            self.assertEqual(panel.paid_charges, 2)
            self.assertEqual(panel.pending_review, 1)
            self.assertEqual(panel.basis_charged_by, "issueDate")
            self.assertEqual(panel.basis_collected_by, "approvalDate")

            # Filter by currency.
            only_ves = await billing_metrics(
                db, ACCOUNT_ID, self.window_from, self.window_until, currency="VES"
            )
            self.assertEqual(
                {a.currency: a.amount for a in only_ves.charged},
                {"VES": Decimal("7204.50")},
            )
            self.assertEqual(only_ves.pending_review, 0)

            # Filter by serviceId / professionalId.
            only_service_b = await billing_metrics(
                db,
                ACCOUNT_ID,
                self.window_from,
                self.window_until,
                service_id=service_b,
            )
            self.assertEqual(
                {a.currency: a.amount for a in only_service_b.charged},
                {"USD": Decimal("0.00")},
            )
            self.assertEqual(only_service_b.paid_charges, 1)

            by_prof = await billing_metrics(
                db,
                ACCOUNT_ID,
                self.window_from,
                self.window_until,
                professional_id=prof_a,
            )
            self.assertEqual(
                {a.currency: a.amount for a in by_prof.charged},
                {"USD": Decimal("30.00")},
            )

            empty = await billing_metrics(
                db,
                ACCOUNT_ID,
                self.window_until,
                self.window_until + timedelta(days=30),
            )
            self.assertEqual(empty.charged, [])
            self.assertEqual(empty.paid_charges, 0)


if __name__ == "__main__":
    unittest.main()
