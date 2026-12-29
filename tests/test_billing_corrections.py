import asyncio
import runpy
import unittest
from datetime import UTC
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid7

import asyncpg
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.api.accounts.domain.accounts import AccountContext, AccountResponse
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.audit.application.audit_cases import (
    find_control_event as real_find_control_event,
)
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.billing.application.charge_cases import apply_charge_operation
from src.api.billing.application.correction_cases import (
    PaymentAlreadyAnnulledError,
    PaymentAnnulmentRequest,
    annul_payment,
)
from src.api.billing.application.direct_payment_cases import (
    DirectPaymentRequest,
    register_direct_payment,
)
from src.api.billing.application.review_cases import IdempotencyConflictError
from src.api.billing.domain.charges import CancelPatientChargePayload, ChargeResponse
from src.core import Err, Ok
from src.core.utils.utils import Empty

ROOT = Path(__file__).resolve().parents[1]
support = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))

USER_ID = UUID("019ca000-0000-7000-8000-000000000001")
ACCOUNT_ID = UUID("019ca000-0000-7000-8000-000000000010")
PATIENT_ID = UUID("019ca000-0000-7000-8000-000000000020")
CHARGE_ID = UUID("019ca000-0000-7000-8000-000000000030")
DEVICE_ID = UUID("019ca000-0000-7000-8000-000000000070")


def context() -> AccountContext:
    from datetime import datetime

    now = datetime(2026, 11, 27, tzinfo=UTC)
    return AccountContext(
        actor=AuthenticatedActor(
            user_id=USER_ID, device_id=DEVICE_ID, token_id=uuid7()
        ),
        account=AccountResponse(
            id=ACCOUNT_ID,
            kind="independent",
            owner_user_id=USER_ID,
            display_name="Fixture",
            time_zone="America/Caracas",
            location_name="Fixture",
            location_address="Fixture",
            location_country="VE",
            location_state="Fixture",
            location_city="Fixture",
            status="active",
            no_show_grace_minutes=15,
            created_at=now,
            updated_at=now,
            version=1,
        ),
        device_status="active",
        owner=True,
    )


def direct(amount: str) -> DirectPaymentRequest:
    return DirectPaymentRequest.model_validate(
        {
            "operationId": str(uuid7()),
            "expectedVersion": 1,
            "paidOn": "2026-11-27",
            "amount": amount,
            "currency": "USD",
            "method": "efectivo ficticio",
            "evidenceNote": "recibo interno ficticio",
        }
    )


def annulment(reason: str = "duplicado ficticio") -> PaymentAnnulmentRequest:
    return PaymentAnnulmentRequest.model_validate(
        {
            "operationId": str(uuid7()),
            "expectedVersion": 1,
            "reason": reason,
        }
    )


class BillingCorrectionTests(unittest.IsolatedAsyncioTestCase):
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
            TRUNCATE nightingale.patient_payments, nightingale.charge_histories,
                     nightingale.audit_events, nightingale.devices,
                     nightingale.patient_charges, nightingale.account_patients,
                     nightingale.patients, nightingale.account_sync_heads,
                     nightingale.account_memberships, nightingale.accounts,
                     nightingale.app_users CASCADE;
            INSERT INTO nightingale.app_users (id,oidc_issuer,oidc_subject,display_name)
            VALUES ('{USER_ID}','fixture','corrections-owner','Fixture');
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
            VALUES ('{DEVICE_ID}','{USER_ID}','Fixture device','0.1.0',1);
            INSERT INTO nightingale.patients (id) VALUES ('{PATIENT_ID}');
            INSERT INTO nightingale.account_patients (account_id,patient_id,full_name)
            VALUES ('{ACCOUNT_ID}','{PATIENT_ID}','Paciente ficticio');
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

    async def test_annulment_excludes_the_payment_without_deleting_history(self):
        async with self.sessions() as db, db.begin():
            first = await register_direct_payment(
                db, context(), CHARGE_ID, direct("40.00")
            )
            await register_direct_payment(db, context(), CHARGE_ID, direct("25.00"))

            assert isinstance(first, Ok)
            annulled = await annul_payment(
                db, context(), first.value.payment_id, annulment()
            )
            self.assertIsInstance(annulled, Ok)
            assert isinstance(annulled, Ok)
            self.assertEqual(annulled.value.status, "annulled")
            # The annulled 40.00 stops summing; the active 25.00 remains (§13.5).
            assert annulled.value.balance is not None
            self.assertEqual(annulled.value.balance.paid, Decimal("25.00"))
            self.assertEqual(annulled.value.balance.outstanding, Decimal("75.00"))
            self.assertNotIn("refund", annulled.value.model_dump_json().lower())

            assert isinstance(first, Ok)
            row = await db.execute(
                text(
                    "SELECT annulled_by, annulment_reason, version "
                    f"FROM nightingale.patient_payments WHERE id='{first.value.payment_id}'"
                )
            )
            actor, reason, version = row.one()
            self.assertEqual(
                (actor, reason, version), (USER_ID, "duplicado ficticio", 2)
            )

            assert isinstance(first, Ok)
            again = await annul_payment(
                db, context(), first.value.payment_id, annulment()
            )
            assert isinstance(again, Err)
            self.assertIsInstance(again.error, PaymentAlreadyAnnulledError)
            missing = await annul_payment(db, context(), uuid7(), annulment())
            assert isinstance(missing, Err)
            self.assertIsInstance(missing.error, AccountObjectNotFound)

    async def test_charge_with_annulled_payments_can_be_cancelled(self):
        async with self.sessions() as db, db.begin():
            paid = await register_direct_payment(
                db, context(), CHARGE_ID, direct("100.00")
            )
            blocked = await apply_charge_operation(
                db,
                context(),
                "CancelPatientCharge",
                CHARGE_ID,
                1,
                CancelPatientChargePayload(reason="error ficticio"),
            )
            assert isinstance(blocked, Err)
            assert isinstance(blocked.error, AccountRuleError)
            self.assertEqual(blocked.error.code, "CHARGE_HAS_ACTIVE_PAYMENTS")

            # D27: annul the payments first, then the charge can be cancelled
            # keeping all history.
            assert isinstance(paid, Ok)
            await annul_payment(db, context(), paid.value.payment_id, annulment())
            cancelled = await apply_charge_operation(
                db,
                context(),
                "CancelPatientCharge",
                CHARGE_ID,
                1,
                CancelPatientChargePayload(reason="cargo duplicado ficticio"),
            )
            self.assertIsInstance(cancelled, Ok)
            assert isinstance(cancelled, Ok)
            assert isinstance(cancelled.value.state, ChargeResponse)
            self.assertEqual(cancelled.value.state.status, "cancelled")
            kept = await db.scalar(
                text(
                    "SELECT count(*) FROM nightingale.patient_payments "
                    f"WHERE charge_id='{CHARGE_ID}'"
                )
            )
            self.assertEqual(kept, 1)

    async def test_annul_payment_savepoint_rolls_back_on_unique_operation_id_race(self):
        charge_2_id = uuid7()
        await self.admin.execute(f"""
            INSERT INTO nightingale.patient_charges
                (id,account_id,patient_id,description,amount,currency,price_source,
                 status,issued_at,created_by)
            VALUES ('{charge_2_id}','{ACCOUNT_ID}','{PATIENT_ID}','Consulta 2 ficticia',
                    100.00,'USD','base','issued','2026-11-27T15:00:00Z','{USER_ID}');
        """)
        shared_op_id = uuid7()
        async with self.sessions() as db, db.begin():
            p1 = await register_direct_payment(
                db, context(), CHARGE_ID, direct("40.00")
            )
            p2 = await register_direct_payment(
                db, context(), charge_2_id, direct("40.00")
            )
            assert isinstance(p1, Ok)
            p1_id = p1.value.payment_id
            assert isinstance(p2, Ok)
            p2_id = p2.value.payment_id

        async with self.sessions() as db, db.begin():
            first_annul = await annul_payment(
                db,
                context(),
                p1_id,
                PaymentAnnulmentRequest.model_validate(
                    {
                        "operationId": str(shared_op_id),
                        "expectedVersion": 1,
                        "reason": "error original",
                    }
                ),
            )
            self.assertIsInstance(first_annul, Ok)

        calls = 0

        async def racing_find_control(db, account_id, action, correlation_id):
            nonlocal calls
            calls += 1
            if calls == 1:
                return Empty
            return await real_find_control_event(db, account_id, action, correlation_id)

        with patch(
            "src.api.billing.application.correction_cases.find_control_event",
            side_effect=racing_find_control,
        ):
            async with self.sessions() as db, db.begin():
                raced = await annul_payment(
                    db,
                    context(),
                    p2_id,
                    PaymentAnnulmentRequest.model_validate(
                        {
                            "operationId": str(shared_op_id),
                            "expectedVersion": 1,
                            "reason": "carrera",
                        }
                    ),
                )
                self.assertEqual(calls, 2)
                self.assertIsInstance(raced, Err)
                assert isinstance(raced, Err)
                self.assertIsInstance(raced.error, IdempotencyConflictError)

        row = await self.admin.fetchrow(
            "SELECT status, version, annulled_at FROM nightingale.patient_payments WHERE id=$1",
            p2_id,
        )
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["version"], 1)
        self.assertIsNone(row["annulled_at"])


if __name__ == "__main__":
    unittest.main()
