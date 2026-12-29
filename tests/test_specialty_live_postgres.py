from __future__ import annotations

import asyncio
import os
import runpy
import subprocess
import sys
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid7

import asyncpg
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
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
    f"postgresql+asyncpg://{PG_APP}:{PG_APP_PASS}@{PG_HOST}:{PG_PORT}/postgres",
)

from src.api.accounts.repository.models import (
    Account,
    AccountDeviceAccess,
    AccountMembership,
    AccountProfessional,
    Professional,
)
from src.api.authorization.repository.models import AppUser, Device, DeviceToken
from src.api.specialties.application.anesthetic_cases import (
    read_dental_anesthetic_ceiling,
)
from src.api.specialties.application.synergy_cases import (
    read_clinical_follow_up_suggestions,
)
from src.api.specialties.domain.local_anesthetic_ceiling import (
    DentalAnestheticCeilingQuery,
)
from src.api.sync.application.operations_cases import accept_operation
from src.api.sync.domain.operations import OperationEnvelope
from src.api.sync.repository.models import AccountSyncHead
from src.core import Ok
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
    entity_key: UUID | str,
    expected_version: int,
    payload: dict[str, object] | None = None,
) -> OperationEnvelope:
    return OperationEnvelope.model_validate(
        {
            "operationId": str(uuid7()),
            "contractVersion": 1,
            "action": action,
            "entityKey": str(entity_key),
            "expectedVersion": expected_version,
            "payload": payload if payload is not None else {},
            "dependsOn": [],
        }
    )


class SpecialtyLivePostgresTests(unittest.IsolatedAsyncioTestCase):
    temp_db: str = ""
    app_uri: str = ""
    migrator_uri: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_db = f"nightingale_spec_test_{uuid7().hex[:12]}"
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
        _run_alembic(cls.migrator_uri, "downgrade", "20261206_03")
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
        self, uri: str | None = None
    ) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
        engine = create_async_engine(uri or self.app_uri, pool_pre_ping=True)
        return engine, async_sessionmaker(engine, expire_on_commit=False)

    async def _seed_practice(
        self,
        maker: async_sessionmaker[AsyncSession],
    ) -> tuple[UUID, UUID, str]:
        now = datetime.now(UTC)
        owner_id = uuid7()
        owner_device_id = uuid7()
        owner_prof_id = uuid7()
        token_id, owner_cred, secret_hash = issue_token()
        account_id = uuid7()

        async with maker() as db, db.begin():
            db.add(
                AppUser(
                    id=owner_id,
                    oidc_issuer="https://test.local/realm",
                    oidc_subject=f"sub-{owner_id}",
                    display_name="Dra. Especialista",
                    status="active",
                    date_added=now,
                    date_updated=now,
                )
            )
            await db.flush()
            db.add_all(
                [
                    Device(
                        id=owner_device_id,
                        user_id=owner_id,
                        display_name="Specialty PC",
                        status="active",
                        client_version="1.0.0",
                        local_schema_version=29,
                        date_added=now,
                        date_updated=now,
                    ),
                    Account(
                        id=account_id,
                        kind="independent",
                        owner_user_id=owner_id,
                        display_name="Consultorio Especialidades",
                        time_zone="America/Caracas",
                        location_name="Sede Principal",
                        location_address="Av. 1",
                        location_country="VE",
                        location_state="Miranda",
                        location_city="Caracas",
                        status="active",
                        date_added=now,
                        date_updated=now,
                    ),
                    Professional(
                        id=owner_prof_id,
                        user_id=owner_id,
                        public_name="Dra. Especialista",
                        status="active",
                        date_added=now,
                        date_updated=now,
                    ),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    DeviceToken(
                        id=token_id,
                        device_id=owner_device_id,
                        user_id=owner_id,
                        secret_hash=secret_hash,
                        date_added=now,
                    ),
                    AccountSyncHead(
                        account_id=account_id,
                        date_added=now,
                        date_updated=now,
                    ),
                    AccountMembership(
                        account_id=account_id,
                        user_id=owner_id,
                        status="active",
                        date_added=now,
                        date_updated=now,
                    ),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    AccountDeviceAccess(
                        account_id=account_id,
                        device_id=owner_device_id,
                        user_id=owner_id,
                        status="active",
                        created_by_user_id=owner_id,
                        changed_by_user_id=owner_id,
                        date_added=now,
                        date_updated=now,
                    ),
                    AccountProfessional(
                        account_id=account_id,
                        professional_id=owner_prof_id,
                        user_id=owner_id,
                        status="active",
                        date_added=now,
                        date_updated=now,
                    ),
                ]
            )

        return account_id, owner_id, owner_cred

    async def _op(
        self,
        maker: async_sessionmaker[AsyncSession],
        cred: str,
        account_id: UUID,
        action: str,
        entity_key: UUID | str,
        expected_version: int,
        payload: dict[str, object] | None = None,
    ):
        async with maker() as db:
            return await accept_operation(
                db,
                cred,
                account_id,
                _envelope(action, entity_key, expected_version, payload),
                uuid7(),
            )

    async def _register_patient(
        self,
        maker: async_sessionmaker[AsyncSession],
        cred: str,
        account_id: UUID,
        *,
        birth_date: str = "2020-05-10",
        doc_num: str = "20123456",
    ) -> UUID:
        patient_id = uuid7()
        res = await self._op(
            maker,
            cred,
            account_id,
            "RegisterPatient",
            patient_id,
            0,
            {
                "fullName": "Paciente Prueba",
                "birthDate": birth_date,
                "phoneCode": "+58",
                "phone": "4141234567",
                "identificationBasis": "own_document",
                "identifiers": [
                    {
                        "id": str(uuid7()),
                        "issuingCountry": "VE",
                        "documentType": "national_id",
                        "documentNumber": doc_num,
                    }
                ],
            },
        )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(res.value.status, "accepted", res.value)
        return patient_id

    async def test_fase1_modules_perinatal_measurements_and_pediatric_templates(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker()
        try:
            acc, _, cred = await self._seed_practice(maker)
            patient_id = await self._register_patient(
                maker, cred, acc, birth_date="2026-08-01", doc_num="31000001"
            )

            # 1. Valid modular composition (D31)
            res_mod = await self._op(
                maker,
                cred,
                acc,
                "UpdateAccountSpecialtyModules",
                acc,
                1,
                {"enabledSpecialtyModules": ["pediatrics", "neonatology"]},
            )
            self.assertIsInstance(res_mod, Ok)
            assert isinstance(res_mod, Ok)
            self.assertEqual(res_mod.value.status, "accepted")

            # SQL CHECK rejects unknown module & child module without parent
            async with maker() as db:
                for bad_modules, expected_ck in (
                    (["cardiology"], "ck_accounts_specialty_modules_allowed"),
                    (["neonatology"], "ck_accounts_specialty_modules_parents"),
                ):
                    with self.assertRaises(IntegrityError) as ctx_mod:
                        async with db.begin():
                            await db.execute(
                                text(
                                    "UPDATE nightingale.accounts SET enabled_specialty_modules = :mods WHERE id = :id"
                                ),
                                {"mods": bad_modules, "id": acc},
                            )
                    self.assertEqual(
                        getattr(ctx_mod.exception.orig, "sqlstate", None), "23514"
                    )
                    self.assertIn(expected_ck, str(ctx_mod.exception.orig))

            # 2. Perinatal profile (D32) + CHECK ranges
            res_peri = await self._op(
                maker,
                cred,
                acc,
                "SetPatientPerinatalProfile",
                patient_id,
                0,
                {
                    "gestationalAgeWeeks": 32,
                    "gestationalAgeDays": 4,
                    "birthWeightG": 1650,
                    "sourceType": "external_document",
                },
            )
            self.assertIsInstance(res_peri, Ok)
            assert isinstance(res_peri, Ok)
            self.assertEqual(res_peri.value.status, "accepted", res_peri.value)

            async with maker() as db:
                with self.assertRaises(IntegrityError) as ctx_ga:
                    async with db.begin():
                        await db.execute(
                            text(
                                "UPDATE nightingale.patient_clinical_profiles "
                                "SET gestational_age_weeks = 21 WHERE account_id = :acc AND patient_id = :pat"
                            ),
                            {"acc": acc, "pat": patient_id},
                        )
                self.assertEqual(
                    getattr(ctx_ga.exception.orig, "sqlstate", None), "23514"
                )
                self.assertIn(
                    "ck_patient_clinical_profiles_ga_weeks", str(ctx_ga.exception.orig)
                )

            # 3. Extended measurements (length, height, head_circumference, respiratory_rate)
            now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            for kind, unit, value in (
                ("length", "cm", "50.5"),
                ("height", "cm", "105.0"),
                ("head_circumference", "cm", "36.2"),
                ("respiratory_rate", "/min", "24"),
            ):
                res_m = await self._op(
                    maker,
                    cred,
                    acc,
                    "RecordPatientMeasurement",
                    uuid7(),
                    0,
                    {
                        "patientId": str(patient_id),
                        "kind": kind,
                        "measuredAt": now_iso,
                        "unit": unit,
                        "value": value,
                    },
                )
                self.assertIsInstance(res_m, Ok)
                assert isinstance(res_m, Ok)
                self.assertEqual(
                    res_m.value.status, "accepted", f"{kind}: {res_m.value}"
                )

            # 4. specialty="pediatrics" in specialty_templates
            tpl_res = await self._op(
                maker,
                cred,
                acc,
                "CreateSpecialtyTemplate",
                uuid7(),
                0,
                {
                    "name": "Control Neonatal",
                    "specialty": "pediatrics",
                    "fields": [
                        {
                            "fieldKey": "feeding",
                            "label": "Alimentación",
                            "fieldKind": "text",
                            "required": True,
                            "displayOrder": 1,
                        }
                    ],
                },
            )
            self.assertIsInstance(tpl_res, Ok)
            assert isinstance(tpl_res, Ok)
            self.assertEqual(tpl_res.value.status, "accepted")
        finally:
            await engine.dispose()

    async def test_fase2_immunizations_development_screenings_and_parent_guidance(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker()
        mig_engine, mig_maker = self._engine_and_maker(self.migrator_uri)
        try:
            acc, _, cred = await self._seed_practice(maker)
            res_mod = await self._op(
                maker,
                cred,
                acc,
                "UpdateAccountSpecialtyModules",
                acc,
                1,
                {"enabledSpecialtyModules": ["pediatrics"]},
            )
            self.assertIsInstance(res_mod, Ok)
            assert isinstance(res_mod, Ok)
            self.assertEqual(res_mod.value.status, "accepted")

            patient_id = await self._register_patient(
                maker, cred, acc, birth_date="2024-06-01", doc_num="31000002"
            )

            # 1. Extended immunization (2B)
            res_imm = await self._op(
                maker,
                cred,
                acc,
                "RecordPatientImmunization",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "vaccineName": "Hexavalente",
                    "occurrenceDate": "2026-10-01",
                    "recordKind": "reported",
                    "sourceType": "external_document",
                    "cvxCode": "146",
                    "manufacturer": "Sanofi",
                    "expirationDate": "2027-08-01",
                    "fundingSource": "public",
                    "adverseEventNote": "Febrícula leve",
                    "contraindicationNote": "Ninguna",
                },
            )
            self.assertIsInstance(res_imm, Ok)
            assert isinstance(res_imm, Ok)
            self.assertEqual(res_imm.value.status, "accepted", res_imm.value)

            # 2. Neurodevelopment & screening (2C) + append-only history guards
            now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            res_dev = await self._op(
                maker,
                cred,
                acc,
                "RecordPediatricDevelopmentAssessment",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "assessedAt": now_iso,
                    "ageMonthsAtAssessment": 18,
                    "grossMotorStatus": "expected",
                    "fineMotorStatus": "expected",
                    "languageHearingStatus": "monitor",
                    "socialAdaptiveStatus": "expected",
                    "regressionDetected": False,
                },
            )
            self.assertIsInstance(res_dev, Ok)
            assert isinstance(res_dev, Ok)
            self.assertEqual(res_dev.value.status, "accepted", res_dev.value)

            res_scr = await self._op(
                maker,
                cred,
                acc,
                "RecordPediatricScreening",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "instrumentCode": "mchat_rf",
                    "screenedAt": now_iso,
                    "rawScore": "4.0",
                    "riskBand": "medium",
                },
            )
            self.assertIsInstance(res_scr, Ok)
            assert isinstance(res_scr, Ok)
            self.assertEqual(res_scr.value.status, "accepted", res_scr.value)

            # Runtime role cannot DELETE histories (42501); migrator UPDATE blocked by guard_history
            async with maker() as db:
                for table in (
                    "pediatric_development_assessment_histories",
                    "pediatric_screening_histories",
                ):
                    with self.assertRaises(DBAPIError) as ctx_del:
                        async with db.begin():
                            await db.execute(
                                text(
                                    f"DELETE FROM nightingale.{table} WHERE account_id = :acc"
                                ),
                                {"acc": acc},
                            )
                    self.assertEqual(
                        getattr(ctx_del.exception.orig, "sqlstate", None), "42501"
                    )

            async with mig_maker() as db:
                with self.assertRaises(DBAPIError) as ctx_upd:
                    async with db.begin():
                        await db.execute(
                            text(
                                "UPDATE nightingale.pediatric_screening_histories "
                                "SET risk_band = 'low' WHERE account_id = :acc"
                            ),
                            {"acc": acc},
                        )
                self.assertEqual(
                    getattr(ctx_upd.exception.orig, "sqlstate", None), "42501"
                )
                self.assertIn(
                    "Clinical history is append-only", str(ctx_upd.exception.orig)
                )

            # 3. Pediatric Rx metadata + parent_guidance deliverable (2D)
            res_rx = await self._op(
                maker,
                cred,
                acc,
                "CreatePrescriptionDraft",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "items": [
                        {
                            "medicationName": "Acetaminofén suspensión 160 mg/5 ml",
                            "dosageInstructions": "Administrar 7.5 ml cada 6 horas si fiebre",
                            "weightKgBasis": "16.50",
                            "mgPerKgBasis": "15.000",
                            "scheduleKind": "conditional",
                            "conditionText": "Si fiebre >= 38.0 °C",
                            "bottlesCount": 1,
                        }
                    ],
                },
            )
            self.assertIsInstance(res_rx, Ok)
            assert isinstance(res_rx, Ok)
            self.assertEqual(res_rx.value.status, "accepted", res_rx.value)

            pg_id = uuid7()
            res_pg = await self._op(
                maker,
                cred,
                acc,
                "CreateParentGuidanceDraft",
                pg_id,
                0,
                {
                    "patientId": str(patient_id),
                    "safetyNettingNotes": "Acudir a urgencias si dificultad respiratoria.",
                    "anticipatoryGuidanceNotes": "Mantener hidratación oral frecuente.",
                },
            )
            self.assertIsInstance(res_pg, Ok)
            assert isinstance(res_pg, Ok)
            self.assertEqual(res_pg.value.status, "accepted", res_pg.value)

            res_emit_pg = await self._op(
                maker,
                cred,
                acc,
                "EmitClinicalDocument",
                pg_id,
                1,
                {},
            )
            self.assertIsInstance(res_emit_pg, Ok)
            assert isinstance(res_emit_pg, Ok)
            self.assertEqual(res_emit_pg.value.status, "accepted", res_emit_pg.value)

            async with maker() as db:
                row = (
                    await db.execute(
                        text(
                            "SELECT document_type, document_number, qr_token_hash "
                            "FROM nightingale.clinical_documents WHERE account_id = :acc AND id = :id"
                        ),
                        {"acc": acc, "id": pg_id},
                    )
                ).one()
                self.assertEqual(row.document_type, "parent_guidance")
                self.assertTrue(row.document_number.startswith("GUI-"))
                self.assertIsNotNone(row.qr_token_hash)
        finally:
            await engine.dispose()
            await mig_engine.dispose()

    async def test_fase3_dentistry_preexisting_periodontogram_careplans_sessions_lab_imaging_consents(
        self,
    ) -> None:
        engine, maker = self._engine_and_maker()
        try:
            acc, _, cred = await self._seed_practice(maker)
            res_mod = await self._op(
                maker,
                cred,
                acc,
                "UpdateAccountSpecialtyModules",
                acc,
                1,
                {"enabledSpecialtyModules": ["dentistry"]},
            )
            self.assertIsInstance(res_mod, Ok)
            assert isinstance(res_mod, Ok)
            self.assertEqual(res_mod.value.status, "accepted")

            patient_id = await self._register_patient(
                maker, cred, acc, birth_date="2018-04-12", doc_num="31000003"
            )

            # 1. 3A: Preexisting odontogram layer immutability + mixed dentition
            pre_id = uuid7()
            res_pre = await self._op(
                maker,
                cred,
                acc,
                "RecordDentalFinding",
                pre_id,
                0,
                {
                    "patientId": str(patient_id),
                    "layer": "preexisting",
                    "toothFdi": 16,
                    "surface": "oclusal",
                    "findingKind": "amalgam",
                    "note": "Amalgama previa",
                },
            )
            self.assertIsInstance(res_pre, Ok)
            assert isinstance(res_pre, Ok)
            self.assertEqual(res_pre.value.status, "accepted", res_pre.value)

            res_upd = await self._op(
                maker,
                cred,
                acc,
                "UpdateDentalFinding",
                pre_id,
                1,
                {"note": "Cambio prohibido", "correctionReason": "No debería pasar"},
            )
            self.assertIsInstance(res_upd, Ok)
            assert isinstance(res_upd, Ok)
            self.assertEqual(res_upd.value.status, "rejected")
            self.assertIsNotNone(res_upd.value.error)
            assert res_upd.value.error is not None
            self.assertEqual(res_upd.value.error.code, "INVALID_STATE_TRANSITION")

            res_res = await self._op(
                maker,
                cred,
                acc,
                "ResolveDentalFinding",
                pre_id,
                1,
                {"correctionReason": "No debería resolver"},
            )
            self.assertIsInstance(res_res, Ok)
            assert isinstance(res_res, Ok)
            self.assertEqual(res_res.value.status, "rejected")
            self.assertIsNotNone(res_res.value.error)
            assert res_res.value.error is not None
            self.assertEqual(res_res.value.error.code, "INVALID_STATE_TRANSITION")

            # Direct SQL trigger check on preexisting layer
            async with maker() as db:
                with self.assertRaises(IntegrityError) as ctx_pre:
                    async with db.begin():
                        await db.execute(
                            text(
                                "UPDATE nightingale.dental_findings SET note = 'Direct edit' "
                                "WHERE account_id = :acc AND id = :id"
                            ),
                            {"acc": acc, "id": pre_id},
                        )
                self.assertEqual(
                    getattr(ctx_pre.exception.orig, "sqlstate", None), "23514"
                )
                self.assertIn(
                    "Preexisting odontogram layer is immutable after creation",
                    str(ctx_pre.exception.orig),
                )

            res_inv = await self._op(
                maker,
                cred,
                acc,
                "InvalidateDentalFinding",
                pre_id,
                1,
                {"correctionReason": "Registro inicial en pieza equivocada"},
            )
            self.assertIsInstance(res_inv, Ok)
            assert isinstance(res_inv, Ok)
            self.assertEqual(res_inv.value.status, "accepted", res_inv.value)

            # Mixed dentition (55 primary + 16 permanent)
            res_mix = await self._op(
                maker,
                cred,
                acc,
                "RecordDentalFinding",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "layer": "active_finding",
                    "toothFdi": 55,
                    "surface": "radicular",
                    "findingKind": "caries",
                },
            )
            self.assertIsInstance(res_mix, Ok)
            assert isinstance(res_mix, Ok)
            self.assertEqual(res_mix.value.status, "accepted")

            # 2. 3B: 6-point periodontogram
            now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            sites = [
                {
                    "siteCode": code,
                    "probingDepthMm": 4 if code == "MB" else 2,
                    "gingivalMarginMm": -1 if code == "MB" else 0,
                    "bleedingOnProbing": code == "MB",
                    "suppuration": False,
                    "plaque": True,
                }
                for code in ("MB", "B", "DB", "ML", "L", "DL")
            ]
            res_perio = await self._op(
                maker,
                cred,
                acc,
                "RecordDentalPeriodontalChart",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "chartedAt": now_iso,
                    "teeth": [{"toothFdi": 16, "sites": sites}],
                },
            )
            self.assertIsInstance(res_perio, Ok)
            assert isinstance(res_perio, Ok)
            self.assertEqual(res_perio.value.status, "accepted", res_perio.value)

            # 3. 3C: Care plans 5 biological phases + Plan A/B/C + partial unique selected alternative
            alt_group = uuid7()
            cp_a_id = uuid7()
            res_cp_a = await self._op(
                maker,
                cred,
                acc,
                "CreatePatientCarePlan",
                cp_a_id,
                0,
                {
                    "patientId": str(patient_id),
                    "title": "Plan A Endodoncia + Corona",
                    "treatmentPhase": "3_restorative_endodontic",
                    "clinicalLifecycleStatus": "in_progress_provisional",
                    "alternativeGroupId": str(alt_group),
                    "alternativeLabel": "plan_a",
                    "isSelectedAlternative": True,
                    "provisionalDueDate": "2026-12-28",
                },
            )
            self.assertIsInstance(res_cp_a, Ok)
            assert isinstance(res_cp_a, Ok)
            self.assertEqual(res_cp_a.value.status, "accepted", res_cp_a.value)

            cp_b_id = uuid7()
            res_cp_b = await self._op(
                maker,
                cred,
                acc,
                "CreatePatientCarePlan",
                cp_b_id,
                0,
                {
                    "patientId": str(patient_id),
                    "title": "Plan B Exodoncia",
                    "treatmentPhase": "1_urgency",
                    "clinicalLifecycleStatus": "proposed",
                    "alternativeGroupId": str(alt_group),
                    "alternativeLabel": "plan_b",
                    "isSelectedAlternative": False,
                },
            )
            self.assertIsInstance(res_cp_b, Ok)
            assert isinstance(res_cp_b, Ok)
            self.assertEqual(res_cp_b.value.status, "accepted", res_cp_b.value)

            async with maker() as db:
                with self.assertRaises(IntegrityError) as ctx_alt:
                    async with db.begin():
                        await db.execute(
                            text(
                                "UPDATE nightingale.care_plans SET is_selected_alternative = true "
                                "WHERE account_id = :acc AND id = :id"
                            ),
                            {"acc": acc, "id": cp_b_id},
                        )
                self.assertEqual(
                    getattr(ctx_alt.exception.orig, "sqlstate", None), "23505"
                )
                self.assertIn(
                    "uq_care_plans_selected_alternative", str(ctx_alt.exception.orig)
                )

            # 4. 3D: Dental session note & lab order
            res_sess = await self._op(
                maker,
                cred,
                acc,
                "RecordDentalSessionNote",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "carePlanId": str(cp_a_id),
                    "sessionAt": now_iso,
                    "branch": "endodontics",
                    "teethFdi": [16],
                    "canalCount": 3,
                    "workingLengthMm": "20.50",
                },
            )
            self.assertIsInstance(res_sess, Ok)
            assert isinstance(res_sess, Ok)
            self.assertEqual(res_sess.value.status, "accepted", res_sess.value)

            res_lab = await self._op(
                maker,
                cred,
                acc,
                "CreateDentalLabOrder",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "carePlanId": str(cp_a_id),
                    "laboratoryName": "Lab Dental Central",
                    "workType": "Corona zirconia",
                    "teethFdi": [16],
                    "promisedDate": "2026-12-30",
                },
            )
            self.assertIsInstance(res_lab, Ok)
            assert isinstance(res_lab, Ok)
            self.assertEqual(res_lab.value.status, "accepted", res_lab.value)

            # 5. 3D: Dental imaging diagnostic report
            res_img = await self._op(
                maker,
                cred,
                acc,
                "CreateDiagnosticReport",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "sourceName": "Rx Periapical Consultorio",
                    "reportKind": "imaging",
                    "reportStatus": "final",
                    "imagingModality": "periapical",
                    "teethFdi": [16, 55],
                },
            )
            self.assertIsInstance(res_img, Ok)
            assert isinstance(res_img, Ok)
            self.assertEqual(res_img.value.status, "accepted", res_img.value)

            # 6. 3D: Private informed consent CON without public QR
            con_id = uuid7()
            res_con = await self._op(
                maker,
                cred,
                acc,
                "CreateInformedConsentDraft",
                con_id,
                0,
                {
                    "patientId": str(patient_id),
                    "procedureName": "Endodoncia pieza 16",
                    "teethFdi": [16],
                    "specificRisks": "Fractura de instrumento, persistencia de síntomas.",
                    "alternativesDiscussed": "Exodoncia",
                },
            )
            self.assertIsInstance(res_con, Ok)
            assert isinstance(res_con, Ok)
            self.assertEqual(res_con.value.status, "accepted", res_con.value)

            res_emit_con = await self._op(
                maker,
                cred,
                acc,
                "EmitClinicalDocument",
                con_id,
                1,
                {},
            )
            self.assertIsInstance(res_emit_con, Ok)
            assert isinstance(res_emit_con, Ok)
            self.assertEqual(res_emit_con.value.status, "accepted", res_emit_con.value)

            async with maker() as db:
                row = (
                    await db.execute(
                        text(
                            "SELECT document_type, document_number, qr_token_hash "
                            "FROM nightingale.clinical_documents WHERE account_id = :acc AND id = :id"
                        ),
                        {"acc": acc, "id": con_id},
                    )
                ).one()
                self.assertEqual(row.document_type, "informed_consent")
                self.assertTrue(row.document_number.startswith("CON-"))
                self.assertIsNone(row.qr_token_hash)
        finally:
            await engine.dispose()

    async def test_fase4_pediatric_dental_preventive_live_constraints(self) -> None:
        engine, maker = self._engine_and_maker()
        try:
            acc, owner_id, cred = await self._seed_practice(maker)
            res_mod = await self._op(
                maker,
                cred,
                acc,
                "UpdateAccountSpecialtyModules",
                acc,
                1,
                {"enabledSpecialtyModules": ["pediatric_dentistry"]},
            )
            self.assertIsInstance(res_mod, Ok)
            assert isinstance(res_mod, Ok)
            self.assertEqual(res_mod.value.status, "accepted")

            patient_id = await self._register_patient(
                maker, cred, acc, birth_date="2019-03-15", doc_num="31000004"
            )

            now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            prev_id = uuid7()
            res_prev = await self._op(
                maker,
                cred,
                acc,
                "RecordPediatricDentalPreventive",
                prev_id,
                0,
                {
                    "patientId": str(patient_id),
                    "recordedAt": now_iso,
                    "cariesRiskLevel": "moderate",
                    "fluorideVarnishApplied": True,
                    "fluorideVarnishProduct": "Barniz NaF 5%",
                    "fluorideNextDueDate": "2027-06-15",
                    "sealantTeethFdi": [55, 16],
                    "eruptionStage": "mixed",
                    "eruptingTeethFdi": [16],
                    "exfoliatingTeethFdi": [51],
                    "hygieneGuidanceGiven": True,
                    "dietCounselingGiven": True,
                    "ageGuidanceBand": "6_12y",
                },
            )
            self.assertIsInstance(res_prev, Ok)
            assert isinstance(res_prev, Ok)
            self.assertEqual(res_prev.value.status, "accepted", res_prev.value)

            # Reject permanent tooth in exfoliating_teeth_fdi
            res_bad_exf = await self._op(
                maker,
                cred,
                acc,
                "RecordPediatricDentalPreventive",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "recordedAt": now_iso,
                    "cariesRiskLevel": "low",
                    "eruptionStage": "mixed",
                    "exfoliatingTeethFdi": [16],
                },
            )
            self.assertIsInstance(res_bad_exf, Ok)
            assert isinstance(res_bad_exf, Ok)
            self.assertEqual(res_bad_exf.value.status, "rejected")
            self.assertIsNotNone(res_bad_exf.value.error)
            assert res_bad_exf.value.error is not None
            self.assertEqual(res_bad_exf.value.error.code, "VALIDATION_ERROR")

            # Runtime role cannot DELETE append-only preventive history (42501)
            # & SQL CHECK rejects fluoride_varnish_product when fluoride_varnish_applied = false
            async with maker() as db:
                with self.assertRaises(DBAPIError) as ctx_del:
                    async with db.begin():
                        await db.execute(
                            text(
                                "DELETE FROM nightingale.pediatric_dental_preventive_record_histories "
                                "WHERE account_id = :acc"
                            ),
                            {"acc": acc},
                        )
                self.assertEqual(
                    getattr(ctx_del.exception.orig, "sqlstate", None), "42501"
                )

                with self.assertRaises(IntegrityError) as ctx_fl:
                    async with db.begin():
                        await db.execute(
                            text(
                                "INSERT INTO nightingale.pediatric_dental_preventive_records "
                                "(id, account_id, patient_id, recorded_at, caries_risk_level, "
                                "fluoride_varnish_applied, fluoride_varnish_product, eruption_stage, "
                                "created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                                "VALUES (:id, :acc, :pat, now(), 'low', false, 'NaF 5%', 'mixed', "
                                ":usr, :usr, now(), now(), 1)"
                            ),
                            {
                                "id": uuid7(),
                                "acc": acc,
                                "pat": patient_id,
                                "usr": owner_id,
                            },
                        )
                self.assertEqual(
                    getattr(ctx_fl.exception.orig, "sqlstate", None), "23514"
                )
                self.assertIn("ck_pd_prev_fluoride_prod", str(ctx_fl.exception.orig))

            # 4A: AAPD weight-based local anesthetic ceiling reading live weight measurement
            res_weight = await self._op(
                maker,
                cred,
                acc,
                "RecordPatientMeasurement",
                uuid7(),
                0,
                {
                    "patientId": str(patient_id),
                    "kind": "weight",
                    "measuredAt": now_iso,
                    "unit": "kg",
                    "value": "22.0",
                },
            )
            self.assertIsInstance(res_weight, Ok)
            assert isinstance(res_weight, Ok)
            self.assertEqual(res_weight.value.status, "accepted", res_weight.value)

            async with maker() as db:
                ceiling_res = await read_dental_anesthetic_ceiling(
                    db, cred, acc, patient_id, DentalAnestheticCeilingQuery()
                )
            self.assertIsInstance(ceiling_res, Ok)
            assert isinstance(ceiling_res, Ok)
            self.assertEqual(ceiling_res.value.weight_source, "measured")
            self.assertEqual(ceiling_res.value.weight_kg_used, Decimal("22.0"))
            lido = next(
                agent
                for agent in ceiling_res.value.agents
                if agent.agent_code == "lidocaine_2"
            )
            self.assertEqual(lido.effective_max_mg, Decimal("96.80"))

            # 4C: Non-invasive Agenda <-> Clinical follow-up suggestions from live PG
            async with maker() as db:
                syn_res = await read_clinical_follow_up_suggestions(
                    db, cred, acc, patient_id
                )
            self.assertIsInstance(syn_res, Ok)
            assert isinstance(syn_res, Ok)
            self.assertTrue(
                any(
                    s.source_kind == "fluoride_varnish"
                    and s.source_entity_id == prev_id
                    and s.neutral_booking_label == "Control preventivo odontopediátrico"
                    for s in syn_res.value.suggestions
                ),
                syn_res.value.suggestions,
            )
        finally:
            await engine.dispose()


if __name__ == "__main__":
    unittest.main()
