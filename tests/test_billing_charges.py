import asyncio
import runpy
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid7

import asyncpg
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.api.accounts.domain.accounts import (
    AccountContext,
    AccountResponse,
    BillingPermissions,
)
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied
from src.api.billing.application.charge_cases import (
    apply_charge_operation,
)
from src.api.billing.domain.charges import (
    CancelPatientChargePayload,
    ChargeResponse,
    CreatePatientChargePayload,
    IssuePatientChargePayload,
    UpdatePatientChargePayload,
)
from src.core import Err, Ok

ROOT = Path(__file__).resolve().parents[1]
support = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))

USER_ID = UUID("019c0000-0000-7000-8000-0000000000a1")
ASSISTANT_ID = UUID("019c0000-0000-7000-8000-0000000000a4")
ACCOUNT_ID = UUID("019c0000-0000-7000-8000-0000000000a2")
PROFESSIONAL_ID = UUID("019c0000-0000-7000-8000-0000000000b1")
PATIENT_ID = UUID("019c0000-0000-7000-8000-0000000000c1")
SERVICE_ID = UUID("019c0000-0000-7000-8000-0000000000d1")


def context(
    owner: bool = True, billing: BillingPermissions | None = None
) -> AccountContext:
    now = datetime(2026, 11, 27, tzinfo=UTC)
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
        owner=owner,
        billing_permissions=billing or BillingPermissions(),
    )


class ChargePayloadTests(unittest.TestCase):
    def test_create_requires_price_source_or_manual_reason(self):
        base = {"patientId": str(PATIENT_ID)}
        # Service without amount resolves the price; free charge needs a description.
        CreatePatientChargePayload.model_validate(
            {**base, "serviceId": str(SERVICE_ID)}
        )
        CreatePatientChargePayload.model_validate(
            {
                **base,
                "description": "Curso ficticio",
                "amount": "0.00",
                "currency": "USD",
                "adjustReason": "beca ficticia",
            }
        )
        for invalid in (
            {**base, "amount": "18.00", "currency": "USD"},  # manual without reason
            {**base, "amount": "18.00", "adjustReason": "x"},  # amount without currency
            {**base, "currency": "USD"},  # currency without amount
            base,  # neither service nor description/amount
            {**base, "amount": "-1.00", "currency": "USD", "adjustReason": "x"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                CreatePatientChargePayload.model_validate(invalid)

    def test_update_requires_at_least_one_coherent_field(self):
        with self.assertRaises(ValidationError):
            UpdatePatientChargePayload.model_validate({})
        with self.assertRaises(ValidationError):
            UpdatePatientChargePayload.model_validate({"amount": "20.00"})
        UpdatePatientChargePayload.model_validate({"description": "Nueva descripción"})


class ChargeOperationTests(unittest.IsolatedAsyncioTestCase):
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
        await self.admin.execute("""
            TRUNCATE nightingale.charge_histories, nightingale.patient_payments,
                     nightingale.patient_charges, nightingale.service_offer_prices,
                     nightingale.service_prices, nightingale.account_patients,
                     nightingale.patients, nightingale.professional_services,
                     nightingale.services, nightingale.account_professionals,
                     nightingale.professionals, nightingale.account_sync_heads,
                     nightingale.account_memberships, nightingale.accounts,
                     nightingale.app_users CASCADE;
        """)
        await self.admin.execute(f"""
            INSERT INTO nightingale.app_users (id,oidc_issuer,oidc_subject,display_name)
            VALUES ('{USER_ID}','fixture','charges-owner','Fixture'),
                   ('{ASSISTANT_ID}','fixture','charges-assistant','Asistente');
            INSERT INTO nightingale.accounts
                (id,kind,owner_user_id,display_name,time_zone,location_name,location_address,
                 location_country,location_state,location_city)
            VALUES ('{ACCOUNT_ID}','independent','{USER_ID}','Fixture','America/Caracas',
                    'Fixture','Fixture','VE','Fixture','Fixture');
            INSERT INTO nightingale.account_memberships (account_id,user_id)
            VALUES ('{ACCOUNT_ID}','{USER_ID}'),('{ACCOUNT_ID}','{ASSISTANT_ID}');
            INSERT INTO nightingale.account_sync_heads (account_id,last_sequence)
            VALUES ('{ACCOUNT_ID}',0);
            INSERT INTO nightingale.professionals (id,user_id,public_name)
            VALUES ('{PROFESSIONAL_ID}','{USER_ID}','Profesional ficticio');
            INSERT INTO nightingale.account_professionals (account_id,professional_id,user_id)
            VALUES ('{ACCOUNT_ID}','{PROFESSIONAL_ID}','{USER_ID}');
            INSERT INTO nightingale.patients (id) VALUES ('{PATIENT_ID}');
            INSERT INTO nightingale.account_patients (account_id,patient_id,full_name)
            VALUES ('{ACCOUNT_ID}','{PATIENT_ID}','Paciente ficticio');
            INSERT INTO nightingale.services (id,professional_id,name,default_duration_minutes)
            VALUES ('{SERVICE_ID}','{PROFESSIONAL_ID}','Consulta ficticia',30);
            INSERT INTO nightingale.professional_services (account_id,professional_id,service_id)
            VALUES ('{ACCOUNT_ID}','{PROFESSIONAL_ID}','{SERVICE_ID}');
            INSERT INTO nightingale.service_prices (professional_id,service_id,amount,currency)
            VALUES ('{PROFESSIONAL_ID}','{SERVICE_ID}',18.00,'USD');
        """)
        self.engine = create_async_engine(
            support["database_url"]("nightingale_app", support["APP_PASSWORD"])
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()
        await self.admin.close()

    async def create_charge(self, db, ctx, **payload) -> tuple:
        charge_id = uuid7()
        result = await apply_charge_operation(
            db,
            ctx,
            "CreatePatientCharge",
            charge_id,
            0,
            CreatePatientChargePayload.model_validate(
                {"patientId": str(PATIENT_ID), **payload}
            ),
        )
        return charge_id, result

    async def test_create_from_service_snapshots_price_and_description(self):
        async with self.sessions() as db, db.begin():
            charge_id, result = await self.create_charge(
                db, context(), serviceId=str(SERVICE_ID)
            )
            self.assertIsInstance(result, Ok)
            state = result.value.state
            self.assertEqual(
                (state.amount, state.currency, state.price_source),
                (Decimal("18.00"), "USD", "base"),
            )
            self.assertEqual(state.description, "Consulta ficticia")
            self.assertEqual(state.status, "draft")
            self.assertEqual(state.balance.state, "unpaid")
            # Drafts are never emitted to the change_log (§16.1).
            self.assertEqual(result.value.changes, [])
            history = await db.scalar(
                text(
                    "SELECT action FROM nightingale.charge_histories "
                    "WHERE charge_id=:id"
                ),
                {"id": charge_id},
            )
            self.assertEqual(history, "created")

    async def test_assistant_needs_the_billing_charges_grant(self):
        async with self.sessions() as db, db.begin():
            _, denied = await self.create_charge(
                db, context(owner=False), serviceId=str(SERVICE_ID)
            )
            self.assertIsInstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

            granted = BillingPermissions(billing_charges="granted")
            _, allowed = await self.create_charge(
                db, context(owner=False, billing=granted), serviceId=str(SERVICE_ID)
            )
            self.assertIsInstance(allowed, Ok)

    async def test_unknown_patient_or_link_is_a_uniform_404(self):
        async with self.sessions() as db, db.begin():
            _, missing = await self.create_charge(
                db, context(), patientId=str(uuid7()), serviceId=str(SERVICE_ID)
            )
            self.assertIsInstance(missing.error, AccountObjectNotFound)
            _, bad_link = await self.create_charge(
                db, context(), serviceId=str(SERVICE_ID), appointmentId=str(uuid7())
            )
            self.assertIsInstance(bad_link.error, AccountObjectNotFound)

    async def test_manual_adjustment_and_draft_edition(self):
        async with self.sessions() as db, db.begin():
            charge_id, created = await self.create_charge(
                db,
                context(),
                description="Cargo libre ficticio",
                amount="25.00",
                currency="USD",
                adjustReason="ajuste autorizado ficticio",
            )
            self.assertEqual(created.value.state.price_source, "manual")
            updated = await apply_charge_operation(
                db,
                context(),
                "UpdatePatientCharge",
                charge_id,
                1,
                UpdatePatientChargePayload.model_validate(
                    {
                        "amount": "20.00",
                        "currency": "USD",
                        "adjustReason": "descuento ficticio",
                    }
                ),
            )
            self.assertIsInstance(updated, Ok)
            assert isinstance(updated, Ok)
            assert isinstance(updated.value.state, ChargeResponse)
            self.assertEqual(updated.value.state.amount, Decimal("20.00"))
            actions = await db.scalar(
                text(
                    "SELECT array_agg(action ORDER BY created_at, id) "
                    "FROM nightingale.charge_histories WHERE charge_id=:id"
                ),
                {"id": charge_id},
            )
            self.assertEqual(actions, ["created", "amount_adjusted"])

    async def test_issue_freeze_cancel_and_payment_guard(self):
        async with self.sessions() as db, db.begin():
            charge_id, _ = await self.create_charge(
                db, context(), serviceId=str(SERVICE_ID)
            )
            issued = await apply_charge_operation(
                db,
                context(),
                "IssuePatientCharge",
                charge_id,
                1,
                IssuePatientChargePayload(),
            )
            assert isinstance(issued, Ok)
            assert isinstance(issued.value.state, ChargeResponse)
            self.assertEqual(issued.value.state.status, "issued")
            self.assertEqual(len(issued.value.changes), 1)
            self.assertEqual(
                (issued.value.changes[0].entity_type, issued.value.changes[0].audience),
                ("billing_charge", "billing"),
            )
            # The snapshot is frozen: edits after issue are rejected.
            frozen = await apply_charge_operation(
                db,
                context(),
                "UpdatePatientCharge",
                charge_id,
                2,
                UpdatePatientChargePayload.model_validate({"description": "otra"}),
            )
            assert isinstance(frozen, Err)
            assert isinstance(frozen.error, AccountRuleError)
            self.assertEqual(frozen.error.code, "CHARGE_NOT_DRAFT")

            # An active payment blocks cancellation (D27).
            await db.execute(
                text("""
                INSERT INTO nightingale.patient_payments
                    (id,account_id,charge_id,patient_id,origin,amount,currency,paid_on,
                     method,registered_by)
                VALUES (:id,:account,:charge,:patient,'staff_entry',18.00,'USD',
                        '2026-11-27','efectivo ficticio',:actor)
            """),
                {
                    "id": uuid7(),
                    "account": ACCOUNT_ID,
                    "charge": charge_id,
                    "patient": PATIENT_ID,
                    "actor": USER_ID,
                },
            )
            blocked = await apply_charge_operation(
                db,
                context(),
                "CancelPatientCharge",
                charge_id,
                2,
                CancelPatientChargePayload(reason="error ficticio"),
            )
            assert isinstance(blocked, Err)
            self.assertIsInstance(blocked.error, AccountRuleError)
            assert isinstance(blocked.error, AccountRuleError)
            self.assertEqual(blocked.error.code, "CHARGE_HAS_ACTIVE_PAYMENTS")

    async def test_cancel_without_payments_keeps_history(self):
        async with self.sessions() as db, db.begin():
            charge_id, _ = await self.create_charge(
                db, context(), serviceId=str(SERVICE_ID)
            )
            # Cancelling a draft is rejected cleanly with CHARGE_NOT_ISSUED.
            draft_cancel = await apply_charge_operation(
                db,
                context(),
                "CancelPatientCharge",
                charge_id,
                1,
                CancelPatientChargePayload(reason="borrador descartado"),
            )
            self.assertIsInstance(draft_cancel, Err)
            assert isinstance(draft_cancel, Err)
            assert isinstance(draft_cancel.error, AccountRuleError)
            self.assertEqual(draft_cancel.error.code, "CHARGE_NOT_ISSUED")

            await apply_charge_operation(
                db,
                context(),
                "IssuePatientCharge",
                charge_id,
                1,
                IssuePatientChargePayload(),
            )
            cancelled = await apply_charge_operation(
                db,
                context(),
                "CancelPatientCharge",
                charge_id,
                2,
                CancelPatientChargePayload(reason="cita cancelada ficticia"),
            )
            assert isinstance(cancelled, Ok)
            assert isinstance(cancelled.value.state, ChargeResponse)
            self.assertEqual(cancelled.value.state.status, "cancelled")
            self.assertEqual(len(cancelled.value.changes), 1)
            stale = await apply_charge_operation(
                db,
                context(),
                "CancelPatientCharge",
                charge_id,
                2,
                CancelPatientChargePayload(reason="otra"),
            )
            assert isinstance(stale, Err)
            assert isinstance(stale.error, AccountRuleError)
            self.assertEqual(stale.error.code, "VERSION_CONFLICT")

    async def test_offline_prepared_draft_revalidates_the_current_price(self):
        # D28: the operation was prepared while offline; acceptance resolves the
        # CURRENT catalog price, never a stale local copy.
        async with self.sessions() as db, db.begin():
            from sqlalchemy import text as sql

            await db.execute(
                sql(
                    "UPDATE nightingale.service_prices SET amount=20.00, version=version+1 "
                    f"WHERE service_id='{SERVICE_ID}'"
                )
            )
            _, result = await self.create_charge(
                db, context(), serviceId=str(SERVICE_ID)
            )
            self.assertEqual(result.value.state.amount, Decimal("20.00"))

    async def test_missing_price_is_reported(self):
        async with self.sessions() as db, db.begin():
            await self.admin.execute(
                f"DELETE FROM nightingale.service_prices "
                f"WHERE service_id='{SERVICE_ID}'"
            )
            _, result = await self.create_charge(
                db, context(), serviceId=str(SERVICE_ID)
            )
            self.assertIsInstance(result, Err)
            self.assertEqual(result.error.code, "PRICE_NOT_DEFINED")

    async def test_encounter_from_another_appointment_is_rejected(self):
        appt_a = uuid7()
        appt_b = uuid7()
        enc_a = uuid7()
        op_id = uuid7()
        dev_id = uuid7()
        async with self.sessions() as db, db.begin():
            for appt_id, start, end in (
                (appt_a, "2026-12-01T13:00:00Z", "2026-12-01T13:30:00Z"),
                (appt_b, "2026-12-01T14:00:00Z", "2026-12-01T14:30:00Z"),
            ):
                await self.admin.execute(f"""
                    INSERT INTO nightingale.appointments
                        (id,account_id,patient_id,professional_id,service_id,starts_at,ends_at,status,
                         version,service_name_snapshot,offered_duration_minutes_snapshot,
                         professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                         location_country_snapshot,location_state_snapshot,location_city_snapshot,
                         time_zone_snapshot)
                    VALUES ('{appt_id}','{ACCOUNT_ID}','{PATIENT_ID}','{PROFESSIONAL_ID}','{SERVICE_ID}',
                            '{start}','{end}','scheduled',1,'Consulta ficticia',30,'Profesional ficticio',
                            'Fixture','Fixture','VE','Fixture','Fixture','America/Caracas');
                    INSERT INTO nightingale.appointment_histories
                        (appointment_id,account_id,starts_at,ends_at,status,version,
                         service_name_snapshot,offered_duration_minutes_snapshot,
                         professional_name_snapshot,location_name_snapshot,location_address_snapshot,
                         location_country_snapshot,location_state_snapshot,location_city_snapshot,
                         time_zone_snapshot,action,actor_kind,actor_user_id,changed_at)
                    VALUES ('{appt_id}','{ACCOUNT_ID}','{start}','{end}','scheduled',1,
                            'Consulta ficticia',30,'Profesional ficticio','Fixture','Fixture','VE',
                            'Fixture','Fixture','America/Caracas','created','staff','{USER_ID}',
                            CURRENT_TIMESTAMP);
                """)
            await self.admin.execute(f"""
                INSERT INTO nightingale.devices
                    (id,user_id,display_name,client_version,local_schema_version)
                VALUES ('{dev_id}','{USER_ID}','Fixture Device','0.1.0',1);
                INSERT INTO nightingale.operation_receipts
                    (account_id,actor_user_id,operation_id,source_device_id,contract_version,
                     action,entity_type,entity_key,request_hash,status,entity_version,
                     result_json,completed_at,result_expires_at)
                VALUES ('{ACCOUNT_ID}','{USER_ID}','{op_id}','{dev_id}',1,
                        'CreatePatientEncounter','clinical_encounter','"{enc_a}"'::jsonb,
                        decode(repeat('00',32),'hex'),'accepted',1,
                        '{{}}'::jsonb,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP + interval '90 days');
                INSERT INTO nightingale.audit_events
                    (id,account_id,actor_kind,actor_user_id,actor_device_id,action,object_type,
                     object_key,outcome,operation_id,correlation_id,occurred_at)
                VALUES ('{uuid7()}','{ACCOUNT_ID}','staff','{USER_ID}','{dev_id}',
                        'CreatePatientEncounter','clinical_encounter','"{enc_a}"'::jsonb,
                        'accepted','{op_id}','{uuid7()}',CURRENT_TIMESTAMP);
                INSERT INTO nightingale.change_log
                    (account_id,sequence,ordinal,group_id,group_size,source_account_id,actor_user_id,
                     operation_id,entity_type,entity_key,entity_version,change_kind,audience,
                     projection_json,accepted_at)
                VALUES ('{ACCOUNT_ID}',1,1,'{uuid7()}',1,'{ACCOUNT_ID}','{USER_ID}','{op_id}',
                        'clinical_encounter','"{enc_a}"'::jsonb,1,'upsert','members',
                        '{{}}'::jsonb,CURRENT_TIMESTAMP);
                UPDATE nightingale.account_sync_heads SET last_sequence=1 WHERE account_id='{ACCOUNT_ID}';
                INSERT INTO nightingale.clinical_encounters
                    (id,account_id,patient_id,appointment_id,attending_professional_id,
                     occurred_at,captured_at_local,reason,reason_source_type,record_status,
                     created_by_user_id,updated_by_user_id,version)
                VALUES ('{enc_a}','{ACCOUNT_ID}','{PATIENT_ID}','{appt_a}','{PROFESSIONAL_ID}',
                        '2026-12-01T13:05:00Z','2026-12-01T09:05:00','Control','patient',
                        'valid','{USER_ID}','{USER_ID}',1);
                INSERT INTO nightingale.clinical_encounter_histories
                    (id,account_id,patient_id,appointment_id,attending_professional_id,
                     occurred_at,captured_at_local,reason,reason_source_type,record_status,
                     clinical_lock_status,is_adolescent_confidential,version,action,
                     actor_user_id,operation_id,changed_at)
                VALUES ('{enc_a}','{ACCOUNT_ID}','{PATIENT_ID}','{appt_a}','{PROFESSIONAL_ID}',
                        '2026-12-01T13:05:00Z','2026-12-01T09:05:00','Control','patient',
                        'valid','open',false,1,'created','{USER_ID}','{op_id}',CURRENT_TIMESTAMP);
            """)
            _, mismatch = await self.create_charge(
                db,
                context(),
                serviceId=str(SERVICE_ID),
                appointmentId=str(appt_b),
                encounterId=str(enc_a),
            )
            self.assertIsInstance(mismatch, Err)
            self.assertIsInstance(mismatch.error, AccountObjectNotFound)

            _, matched = await self.create_charge(
                db,
                context(),
                serviceId=str(SERVICE_ID),
                appointmentId=str(appt_a),
                encounterId=str(enc_a),
            )
            self.assertIsInstance(matched, Ok)

    async def test_create_and_issue_atomically_issues_and_emits_change_log(self):
        async with self.sessions() as db, db.begin():
            charge_id = uuid7()
            result = await apply_charge_operation(
                db,
                context(),
                "CreateAndIssuePatientCharge",
                charge_id,
                0,
                CreatePatientChargePayload.model_validate(
                    {
                        "patientId": str(PATIENT_ID),
                        "serviceId": str(SERVICE_ID),
                    }
                ),
            )
            self.assertIsInstance(result, Ok)
            assert isinstance(result, Ok)
            assert isinstance(result.value.state, ChargeResponse)
            self.assertEqual(result.value.state.status, "issued")
            self.assertIsNotNone(result.value.state.issued_at)
            self.assertEqual(result.value.state.version, 1)
            self.assertEqual(len(result.value.changes), 1)
            self.assertEqual(
                (
                    result.value.changes[0].entity_type,
                    result.value.changes[0].audience,
                ),
                ("billing_charge", "billing"),
            )
            actions = await db.scalar(
                text(
                    "SELECT array_agg(action ORDER BY created_at, id) "
                    "FROM nightingale.charge_histories WHERE charge_id=:id"
                ),
                {"id": charge_id},
            )
            self.assertEqual(actions, ["created", "issued"])

    async def test_create_and_issue_failure_leaves_no_orphan_draft(self):
        async with self.sessions() as db, db.begin():
            await self.admin.execute(
                f"DELETE FROM nightingale.service_prices WHERE service_id='{SERVICE_ID}'"
            )
            charge_id = uuid7()
            result = await apply_charge_operation(
                db,
                context(),
                "CreateAndIssuePatientCharge",
                charge_id,
                0,
                CreatePatientChargePayload.model_validate(
                    {
                        "patientId": str(PATIENT_ID),
                        "serviceId": str(SERVICE_ID),
                    }
                ),
            )
            self.assertIsInstance(result, Err)
            assert isinstance(result, Err)
            assert isinstance(result.error, AccountRuleError)
            self.assertEqual(result.error.code, "PRICE_NOT_DEFINED")
            count = await db.scalar(
                text(
                    "SELECT count(*) FROM nightingale.patient_charges WHERE id=:id"
                ),
                {"id": charge_id},
            )
            self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
