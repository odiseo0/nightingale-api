from __future__ import annotations

import asyncio
import os
import runpy
import subprocess
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid7

import asyncpg
import httpx
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

ROOT = Path(__file__).resolve().parent.parent
PG_HOST = os.environ.get("NIGHTINGALE_PG_HOST", "127.0.0.1")
PG_PORT = int(runpy.run_path(str(ROOT / "test-support/persistence/check.py"))["PORT"])
PG_SUPERUSER = os.environ.get("NIGHTINGALE_PG_SUPERUSER", "nightingale_fixture")
PG_SUPERPASS = os.environ.get("NIGHTINGALE_PG_SUPERPASS", "Fixture-postgres-only-2026!")
PG_MIGRATOR = os.environ.get("NIGHTINGALE_PG_MIGRATOR", "nightingale_migrator")
PG_MIGRATOR_PASS = os.environ.get(
    "NIGHTINGALE_PG_MIGRATOR_PASS", "Fixture-migrator-2026!"
)
PG_APP = os.environ.get("NIGHTINGALE_PG_APP", "nightingale_app")
PG_APP_PASS = os.environ.get("NIGHTINGALE_PG_APP_PASS", "Fixture-app-2026!")

os.environ.setdefault(
    "API_SYNC_SIGNING_KEY",
    "fixture-local-dev-sync-signing-key-only-2026",
)
os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
)

from src.api.accounts.application.accounts_cases import bootstrap_practice
from src.api.accounts.domain.accounts import BootstrapPracticeInput
from src.api.accounts.domain.errors import PracticeAlreadyExists, UnknownTimeZone
from src.api.accounts.repository.models import AccountDeviceAccess, Professional
from src.api.authorization.repository.models import AppUser, Device, DeviceToken
from src.api.sync.application import snapshot_cases
from src.api.sync.application.operations_cases import accept_operation
from src.api.sync.application.snapshot_cases import create_snapshot, snapshot_page
from src.api.sync.domain.downloads import SnapshotRequest
from src.api.sync.domain.operations import OperationEnvelope
from src.api.sync.repository.dao import dao_snapshots
from src.application import app
from src.core import Err, Ok
from src.core.db import get_db
from src.core.schema import PageQuery
from src.core.services.device_tokens import issue_token


async def _admin_connect(database: str = "postgres") -> asyncpg.Connection:
    return await asyncpg.connect(
        host=PG_HOST,
        port=PG_PORT,
        user=PG_SUPERUSER,
        password=PG_SUPERPASS,
        database=database,
    )


def _run_alembic(uri: str, *args: str) -> None:
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URI"] = uri
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"alembic {' '.join(args)} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )


def _envelope(
    action: str,
    entity_key: UUID | str | dict[str, str],
    expected_version: int,
    payload: dict[str, object] | None = None,
) -> OperationEnvelope:
    return OperationEnvelope.model_validate(
        {
            "operationId": str(uuid7()),
            "contractVersion": 1,
            "action": action,
            "entityKey": str(entity_key)
            if isinstance(entity_key, UUID)
            else entity_key,
            "expectedVersion": expected_version,
            "payload": payload if payload is not None else {},
            "dependsOn": [],
        }
    )


class PracticeAndDraftBookingLivePostgresTests(unittest.IsolatedAsyncioTestCase):
    temp_db: str = ""
    migrator_uri: str = ""
    app_uri: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_db = f"nightingale_practice_test_{uuid7().hex[:12]}"
        cls.migrator_uri = f"postgresql+asyncpg://{PG_MIGRATOR}:{PG_MIGRATOR_PASS}@{PG_HOST}:{PG_PORT}/{cls.temp_db}"
        cls.app_uri = f"postgresql+asyncpg://{PG_APP}:{PG_APP_PASS}@{PG_HOST}:{PG_PORT}/{cls.temp_db}"

        async def _create_db() -> None:
            conn = await _admin_connect("postgres")
            try:
                await conn.execute(
                    f'CREATE DATABASE "{cls.temp_db}" OWNER "{PG_MIGRATOR}"'
                )
                await conn.execute(
                    f'GRANT CONNECT ON DATABASE "{cls.temp_db}" TO nightingale_runtime'
                )
                await conn.execute(
                    f'ALTER DATABASE "{cls.temp_db}" SET search_path = nightingale, public'
                )
            finally:
                await conn.close()

        asyncio.run(_create_db())
        _run_alembic(cls.migrator_uri, "upgrade", "head")

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls.temp_db:
            return

        async def _drop_db() -> None:
            conn = await _admin_connect("postgres")
            try:
                await conn.execute(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = $1 AND pid <> pg_backend_pid()
                    """,
                    cls.temp_db,
                )
                await conn.execute(f'DROP DATABASE IF EXISTS "{cls.temp_db}"')
            finally:
                await conn.close()

        asyncio.run(_drop_db())

    def _engine_and_maker(
        self, uri: str
    ) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
        engine = create_async_engine(uri, pool_pre_ping=True)
        return engine, async_sessionmaker(engine, expire_on_commit=False)

    async def _seed_user_device(
        self,
        maker: async_sessionmaker[AsyncSession],
        display_name: str,
    ) -> tuple[UUID, UUID, str]:
        now = datetime.now(UTC)
        user_id = uuid7()
        device_id = uuid7()
        token_id, credential, secret_hash = issue_token()
        async with maker() as db, db.begin():
            db.add(
                AppUser(
                    id=user_id,
                    oidc_issuer="https://auth.example.invalid",
                    oidc_subject=f"sub-{user_id}",
                    display_name=display_name,
                    status="active",
                    date_added=now,
                    date_updated=now,
                )
            )
            db.add(
                Device(
                    id=device_id,
                    user_id=user_id,
                    display_name="Escritorio Demo",
                    client_version="0.1.0",
                    local_schema_version=1,
                    status="active",
                    date_added=now,
                    date_updated=now,
                )
            )
            db.add(
                DeviceToken(
                    id=token_id,
                    device_id=device_id,
                    user_id=user_id,
                    secret_hash=secret_hash,
                    date_added=now,
                )
            )
        return user_id, device_id, credential

    async def _grant_device_access(
        self,
        maker: async_sessionmaker[AsyncSession],
        account_id: UUID,
        user_id: UUID,
        device_id: UUID,
    ) -> None:
        now = datetime.now(UTC)
        async with maker() as db, db.begin():
            db.add(
                AccountDeviceAccess(
                    account_id=account_id,
                    device_id=device_id,
                    user_id=user_id,
                    status="active",
                    created_by_user_id=user_id,
                    changed_by_user_id=user_id,
                    date_added=now,
                    date_updated=now,
                )
            )

    async def test_post_accounts_create_practice_lifecycle_under_runtime_role(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker(self.app_uri)

        async def _override_get_db():
            async with maker() as db:
                yield db

        app.dependency_overrides[get_db] = _override_get_db
        try:
            user1_id, _, cred1 = await self._seed_user_device(maker, "Dra. Uno")
            _, _, cred2 = await self._seed_user_device(maker, "Dr. Dos")
            headers1 = {"Authorization": f"Bearer {cred1}"}
            headers2 = {"Authorization": f"Bearer {cred2}"}
            base_payload = {
                "displayName": "Consultorio Dra. Uno",
                "professionalName": "Dra. Uno",
                "timeZone": "America/Caracas",
                "locationName": "Centro Norte",
                "locationAddress": "Av. Principal 10",
                "locationState": "Miranda",
                "locationCity": "Caracas",
            }

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                bad_tz = await client.post(
                    "/v1/accounts",
                    headers=headers1,
                    json={**base_payload, "timeZone": "Mars/Olympus"},
                )
                self.assertEqual(bad_tz.status_code, 422)

                orphan = await client.post(
                    "/v1/accounts",
                    headers=headers1,
                    json={**base_payload, "enabledSpecialtyModules": ["neonatology"]},
                )
                self.assertEqual(orphan.status_code, 422)

                created = await client.post(
                    "/v1/accounts",
                    headers=headers1,
                    json={
                        **base_payload,
                        "enabledSpecialtyModules": ["pediatrics", "neonatology"],
                    },
                )
                self.assertEqual(created.status_code, 201, created.text)
                body = created.json()
                account_id = UUID(body["id"])
                self.assertEqual(UUID(body["ownerUserId"]), user1_id)
                self.assertEqual(body["status"], "active")
                self.assertEqual(
                    body["enabledSpecialtyModules"], ["pediatrics", "neonatology"]
                )

                duplicate = await client.post(
                    "/v1/accounts",
                    headers=headers1,
                    json=base_payload,
                )
                self.assertEqual(duplicate.status_code, 409)
                self.assertEqual(duplicate.json()["code"], "ALREADY_EXISTS")

                second = await client.post(
                    "/v1/accounts",
                    headers=headers2,
                    json={
                        **base_payload,
                        "displayName": "Consultorio Odontopediátrico",
                        "professionalName": "Dr. Dos",
                        "enabledSpecialtyModules": ["pediatric_dentistry"],
                    },
                )
                self.assertEqual(second.status_code, 201, second.text)
                self.assertEqual(
                    second.json()["enabledSpecialtyModules"], ["pediatric_dentistry"]
                )

            async with maker() as db:
                for table in (
                    "accounts",
                    "account_memberships",
                    "professionals",
                    "account_professionals",
                    "account_sync_heads",
                    "audit_events",
                ):
                    if table == "accounts":
                        sql = (
                            "SELECT count(*) FROM nightingale.accounts WHERE id = :aid"
                        )
                    elif table == "professionals":
                        sql = "SELECT count(*) FROM nightingale.professionals WHERE user_id = :uid"
                    else:
                        sql = f"SELECT count(*) FROM nightingale.{table} WHERE account_id = :aid"
                    count = await db.scalar(
                        text(sql), {"aid": account_id, "uid": user1_id}
                    )
                    self.assertEqual(
                        count, 1, f"Expected 1 row in {table} for created practice"
                    )
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()

    async def test_bootstrap_practice_real_postgres_rollback_leaves_no_orphan_user(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker(self.migrator_uri)
        try:
            missing_subject = f"orphan-{uuid7()}"
            bad_tz_input = BootstrapPracticeInput.model_validate(
                {
                    "ownerIssuer": "https://auth.example.invalid",
                    "ownerSubject": missing_subject,
                    "ownerName": "Usuario Inválido",
                    "displayName": "Consultorio Fallido",
                    "professionalName": "Dr. Fallido",
                    "timeZone": "Mars/Olympus",
                    "locationName": "Centro",
                    "locationAddress": "Calle 1",
                    "locationState": "Lara",
                    "locationCity": "Barquisimeto",
                }
            )
            async with maker() as db:
                res_tz = await bootstrap_practice(db, bad_tz_input)
            self.assertIsInstance(res_tz, Err)
            assert isinstance(res_tz, Err)
            self.assertIsInstance(res_tz.error, UnknownTimeZone)
            async with maker() as db:
                orphan_count = await db.scalar(
                    text(
                        "SELECT count(*) FROM nightingale.app_users WHERE oidc_subject = :s"
                    ),
                    {"s": missing_subject},
                )
            self.assertEqual(orphan_count, 0)

            now = datetime.now(UTC)
            existing_user_id = uuid7()
            existing_subject = f"existing-{existing_user_id}"
            async with maker() as db, db.begin():
                db.add(
                    AppUser(
                        id=existing_user_id,
                        oidc_issuer="https://auth.example.invalid",
                        oidc_subject=existing_subject,
                        display_name="Nombre Original",
                        status="active",
                        date_added=now,
                        date_updated=now,
                    )
                )
                await db.flush()
                db.add(
                    Professional(
                        id=uuid7(),
                        user_id=existing_user_id,
                        public_name="Dr. Inactivo",
                        status="inactive",
                        date_added=now,
                        date_updated=now,
                    )
                )

            inactive_prof_input = BootstrapPracticeInput.model_validate(
                {
                    "ownerIssuer": "https://auth.example.invalid",
                    "ownerSubject": existing_subject,
                    "ownerName": "Nombre Mutado",
                    "displayName": "Consultorio Inactivo",
                    "professionalName": "Dr. Inactivo",
                    "timeZone": "America/Caracas",
                    "locationName": "Centro",
                    "locationAddress": "Calle 2",
                    "locationState": "Lara",
                    "locationCity": "Barquisimeto",
                }
            )
            async with maker() as db:
                res_inactive = await bootstrap_practice(db, inactive_prof_input)
            self.assertIsInstance(res_inactive, Err)

            async with maker() as db:
                kept_name = await db.scalar(
                    text(
                        "SELECT display_name FROM nightingale.app_users WHERE id = :uid"
                    ),
                    {"uid": existing_user_id},
                )
                created_accounts = await db.scalar(
                    text(
                        "SELECT count(*) FROM nightingale.accounts WHERE owner_user_id = :uid"
                    ),
                    {"uid": existing_user_id},
                )
            self.assertEqual(kept_name, "Nombre Original")
            self.assertEqual(created_accounts, 0)

            # Verify rollback on PracticeAlreadyExists too (ensures display_name update reverts).
            ok_subject = f"dup-{uuid7()}"
            ok_input = BootstrapPracticeInput.model_validate(
                {
                    "ownerIssuer": "https://auth.example.invalid",
                    "ownerSubject": ok_subject,
                    "ownerName": "Titular Original",
                    "displayName": "Consultorio Primero",
                    "professionalName": "Dr. Primero",
                    "timeZone": "America/Caracas",
                    "locationName": "Centro",
                    "locationAddress": "Calle 3",
                    "locationState": "Lara",
                    "locationCity": "Barquisimeto",
                }
            )
            async with maker() as db:
                first_res = await bootstrap_practice(db, ok_input)
            self.assertIsInstance(first_res, Ok)

            dup_input = BootstrapPracticeInput.model_validate(
                {
                    "ownerIssuer": "https://auth.example.invalid",
                    "ownerSubject": ok_subject,
                    "ownerName": "Titular Sobrescrito",
                    "displayName": "Consultorio Duplicado",
                    "professionalName": "Dr. Primero",
                    "timeZone": "America/Caracas",
                    "locationName": "Centro",
                    "locationAddress": "Calle 3",
                    "locationState": "Lara",
                    "locationCity": "Barquisimeto",
                }
            )
            async with maker() as db:
                dup_res = await bootstrap_practice(db, dup_input)
            self.assertIsInstance(dup_res, Err)
            assert isinstance(dup_res, Err)
            self.assertIsInstance(dup_res.error, PracticeAlreadyExists)

            async with maker() as db:
                stored_name = await db.scalar(
                    text(
                        "SELECT display_name FROM nightingale.app_users WHERE oidc_subject = :s"
                    ),
                    {"s": ok_subject},
                )
            self.assertEqual(stored_name, "Titular Original")
        finally:
            await engine.dispose()

    async def test_domain_presence_and_create_snapshot_on_empty_and_template_only_practice(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker(self.app_uri)

        async def _override_get_db():
            async with maker() as db:
                yield db

        app.dependency_overrides[get_db] = _override_get_db
        try:
            user_id, device_id, cred = await self._seed_user_device(
                maker, "Dra. Snapshot"
            )
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                created = await client.post(
                    "/v1/accounts",
                    headers={"Authorization": f"Bearer {cred}"},
                    json={
                        "displayName": "Consultorio Vacío",
                        "professionalName": "Dra. Snapshot",
                        "timeZone": "America/Caracas",
                        "locationName": "Sede",
                        "locationAddress": "Av. 1",
                        "locationState": "Miranda",
                        "locationCity": "Caracas",
                        "enabledSpecialtyModules": ["dentistry"],
                    },
                )
            self.assertEqual(created.status_code, 201, created.text)
            account_id = UUID(created.json()["id"])
            await self._grant_device_access(maker, account_id, user_id, device_id)

            async with maker() as db:
                presence = await dao_snapshots.domain_presence(db, account_id)
            self.assertEqual(
                presence,
                {
                    "subscription": False,
                    "appointments": False,
                    "patients": False,
                    "contacts": False,
                    "services": False,
                    "schedule": False,
                    "billing": False,
                    "clinical_documents": False,
                    "inventory": False,
                    "specialty_templates": False,
                    "clinical_profiles": False,
                    "clinical_conditions": False,
                    "clinical_section_reviews": False,
                    "clinical_allergies": False,
                    "clinical_antecedents": False,
                    "clinical_immunizations": False,
                    "clinical_measurements": False,
                    "clinical_notes": False,
                    "clinical_encounters": False,
                    "clinical_encounter_addenda": False,
                    "encounter_diagnoses": False,
                    "clinical_pediatric_development": False,
                    "clinical_pediatric_screenings": False,
                    "clinical_pediatric_physical_exams": False,
                    "clinical_general_physical_exams": False,
                    "clinical_pediatric_adolescent": False,
                    "declared_medications": False,
                    "care_plans": False,
                    "diagnostic_reports": False,
                    "specialty_records": False,
                    "dental_records": False,
                },
            )

            with patch.object(
                snapshot_cases.api_settings,
                "sync_signing_key",
                SecretStr("fixture-signing-key-32-bytes-minimum!"),
            ):
                async with maker() as db:
                    snap_res = await create_snapshot(
                        db,
                        cred,
                        account_id,
                        SnapshotRequest.model_validate({"includeClinical": True}),
                    )
                self.assertIsInstance(snap_res, Ok)
                assert isinstance(snap_res, Ok)
                self.assertGreater(snap_res.value.item_count, 0)

                template_id = uuid7()
                async with maker() as db:
                    tpl_res = await accept_operation(
                        db,
                        cred,
                        account_id,
                        _envelope(
                            "CreateSpecialtyTemplate",
                            template_id,
                            0,
                            {
                                "name": "Ficha Dental Demo",
                                "specialty": "dentistry",
                                "fields": [
                                    {
                                        "fieldKey": "motivo",
                                        "label": "Motivo",
                                        "fieldKind": "text",
                                        "required": False,
                                        "displayOrder": 1,
                                    }
                                ],
                            },
                        ),
                        uuid7(),
                    )
                self.assertIsInstance(tpl_res, Ok)
                assert isinstance(tpl_res, Ok)
                self.assertEqual(tpl_res.value.status, "accepted", tpl_res.value)

                async with maker() as db:
                    presence2 = await dao_snapshots.domain_presence(db, account_id)
                assert presence2 is not None
                self.assertTrue(presence2["specialty_templates"])
                self.assertFalse(presence2["patients"])

                async with maker() as db:
                    snap2 = await create_snapshot(
                        db,
                        cred,
                        account_id,
                        SnapshotRequest.model_validate({"includeClinical": True}),
                    )
                self.assertIsInstance(snap2, Ok)
                assert isinstance(snap2, Ok)

                async with maker() as db:
                    page_res = await snapshot_page(
                        db,
                        cred,
                        account_id,
                        snap2.value.snapshot_id,
                        PageQuery(page=1, shows=100),
                    )
                self.assertIsInstance(page_res, Ok)
                assert isinstance(page_res, Ok)
                entity_types = {item.entity_type for item in page_res.value.items}
                self.assertIn("specialty_template", entity_types)
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()

    async def test_draft_patient_booking_and_reschedule_end_to_end_in_postgres(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker(self.app_uri)

        async def _override_get_db():
            async with maker() as db:
                yield db

        app.dependency_overrides[get_db] = _override_get_db
        try:
            user_id, device_id, cred = await self._seed_user_device(maker, "Dra. Citas")
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                created = await client.post(
                    "/v1/accounts",
                    headers={"Authorization": f"Bearer {cred}"},
                    json={
                        "displayName": "Consultorio Citas",
                        "professionalName": "Dra. Citas",
                        "timeZone": "America/Caracas",
                        "locationName": "Sede",
                        "locationAddress": "Av. 2",
                        "locationState": "Miranda",
                        "locationCity": "Caracas",
                    },
                )
            self.assertEqual(created.status_code, 201, created.text)
            account_id = UUID(created.json()["id"])
            await self._grant_device_access(maker, account_id, user_id, device_id)

            async with maker() as db:
                prof_id = await db.scalar(
                    text(
                        "SELECT professional_id FROM nightingale.account_professionals WHERE account_id = :aid"
                    ),
                    {"aid": account_id},
                )

            service_id = uuid7()
            rule_id = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreateService",
                        service_id,
                        0,
                        {
                            "professionalId": str(prof_id),
                            "name": "Consulta General",
                            "defaultDurationMinutes": 30,
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "OfferService",
                        {"professionalId": str(prof_id), "serviceId": str(service_id)},
                        0,
                        {},
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)
            # Every day 08:00-18:00 local (480..1080)
            for weekday in (1, 2, 3, 4, 5):
                async with maker() as db:
                    r = await accept_operation(
                        db,
                        cred,
                        account_id,
                        _envelope(
                            "CreateScheduleRule",
                            uuid7() if weekday != 1 else rule_id,
                            0,
                            {
                                "professionalId": str(prof_id),
                                "isoWeekday": weekday,
                                "localStartMinute": 480,
                                "localEndMinute": 1080,
                                "validFrom": "2026-01-01",
                                "validUntil": None,
                            },
                        ),
                        uuid7(),
                    )
                    assert isinstance(r, Ok)
                    self.assertEqual(r.value.status, "accepted", r)

            # Case A: Draft adult with own phone and no document.
            adult_id = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "RegisterPatient",
                        adult_id,
                        0,
                        {
                            "fullName": "Adulto Borrador",
                            "phoneCode": "+58",
                            "phone": "4121234567",
                            "identificationBasis": "own_document",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)
            async with maker() as db:
                cs = await db.scalar(
                    text(
                        "SELECT completion_status FROM nightingale.account_patients "
                        "WHERE account_id = :aid AND patient_id = :pid"
                    ),
                    {"aid": account_id, "pid": adult_id},
                )
                self.assertEqual(cs, "draft")

            appt_a = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreateAppointment",
                        appt_a,
                        0,
                        {
                            "patientId": str(adult_id),
                            "professionalId": str(prof_id),
                            "serviceId": str(service_id),
                            "startsAt": "2026-12-21T13:00:00Z",
                            "endsAt": "2026-12-21T13:30:00Z",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "RescheduleAppointment",
                        appt_a,
                        1,
                        {
                            "startsAt": "2026-12-21T14:00:00Z",
                            "endsAt": "2026-12-21T14:30:00Z",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)

            # Shared responsible contact for Cases B and C.
            contact_id = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreateContactPerson",
                        contact_id,
                        0,
                        {
                            "fullName": "Madre Responsable",
                            "phoneCode": "+58",
                            "phone": "4140000000",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)

            # Case B: Draft minor with valid responsible -> books, then turns 18 -> reschedule rejected.
            minor_id = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "RegisterPatient",
                        minor_id,
                        0,
                        {
                            "fullName": "Menor Borrador",
                            "birthDate": "2012-06-01",
                            "identificationBasis": "minor_without_document",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreatePatientContactRelationship",
                        {
                            "patientId": str(minor_id),
                            "contactPersonId": str(contact_id),
                        },
                        0,
                        {
                            "relationshipKind": "mother",
                            "isResponsibleContact": True,
                            "validFrom": "2026-12-01T04:00:00Z",
                            "validUntil": None,
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)

            appt_b = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreateAppointment",
                        appt_b,
                        0,
                        {
                            "patientId": str(minor_id),
                            "professionalId": str(prof_id),
                            "serviceId": str(service_id),
                            "responsibleContactId": str(contact_id),
                            "startsAt": "2026-12-21T15:00:00Z",
                            "endsAt": "2026-12-21T15:30:00Z",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)

            # Update minor birthDate so they turn 18 on 2026-12-22.
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "UpdatePatientProfile",
                        minor_id,
                        1,
                        {"birthDate": "2008-12-22"},
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)

            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "RescheduleAppointment",
                        appt_b,
                        1,
                        {
                            "startsAt": "2026-12-22T15:00:00Z",
                            "endsAt": "2026-12-22T15:30:00Z",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "rejected", r)
                assert r.value.error is not None
                self.assertEqual(r.value.error.code, "COMPLETENESS_CONFLICT")

            # Case C: Draft adult without own phone requires explicit responsibleContactId.
            adult_no_phone = uuid7()
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "RegisterPatient",
                        adult_no_phone,
                        0,
                        {
                            "fullName": "Adulto Sin Telefono",
                            "identificationBasis": "own_document",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)
            async with maker() as db:
                r = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreatePatientContactRelationship",
                        {
                            "patientId": str(adult_no_phone),
                            "contactPersonId": str(contact_id),
                        },
                        0,
                        {
                            "relationshipKind": "other",
                            "isResponsibleContact": True,
                            "validFrom": "2026-12-01T04:00:00Z",
                            "validUntil": None,
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(r, Ok)
                self.assertEqual(r.value.status, "accepted", r)

            async with maker() as db:
                missing_resp = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreateAppointment",
                        uuid7(),
                        0,
                        {
                            "patientId": str(adult_no_phone),
                            "professionalId": str(prof_id),
                            "serviceId": str(service_id),
                            "startsAt": "2026-12-21T16:00:00Z",
                            "endsAt": "2026-12-21T16:30:00Z",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(missing_resp, Ok)
                self.assertEqual(missing_resp.value.status, "rejected", missing_resp)
                assert missing_resp.value.error is not None
                self.assertEqual(missing_resp.value.error.code, "COMPLETENESS_CONFLICT")

            async with maker() as db:
                with_resp = await accept_operation(
                    db,
                    cred,
                    account_id,
                    _envelope(
                        "CreateAppointment",
                        uuid7(),
                        0,
                        {
                            "patientId": str(adult_no_phone),
                            "professionalId": str(prof_id),
                            "serviceId": str(service_id),
                            "responsibleContactId": str(contact_id),
                            "startsAt": "2026-12-21T16:00:00Z",
                            "endsAt": "2026-12-21T16:30:00Z",
                        },
                    ),
                    uuid7(),
                )
                assert isinstance(with_resp, Ok)
                self.assertEqual(with_resp.value.status, "accepted", with_resp)
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()
