"""Live PostgreSQL verification suite for General Medicine Core Wave 1 (T01-T08).

Covers migration 20261227_01 on top of 20261226_01, downgrade/re-upgrade symmetry,
new tables/columns, deferred parity triggers, partial unique indexes, grants,
and SQL CHECK constraints across patient_conditions, encounter_diagnoses,
professionals, clinical_documents satellites, general_physical_exams,
patient_clinical_timeline, and specialty_templates.
"""

from __future__ import annotations

import asyncio
import os
import runpy
import socket
import subprocess
import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid7

import asyncpg

ROOT = Path(__file__).resolve().parent.parent
PG_HOST = os.environ.get("NIGHTINGALE_PG_HOST", "127.0.0.1")
PG_PORT = int(runpy.run_path(str(ROOT / "test-support/persistence/check.py"))["PORT"])
PG_SUPERUSER = os.environ.get("NIGHTINGALE_PG_SUPERUSER", "nightingale_fixture")
PG_SUPERPASS = os.environ.get("NIGHTINGALE_PG_SUPERPASS", "Fixture-postgres-only-2026!")
PG_MIGRATOR = os.environ.get("NIGHTINGALE_PG_MIGRATOR", "nightingale_migrator")
PG_MIGRATOR_PASS = os.environ.get(
    "NIGHTINGALE_PG_MIGRATOR_PASS", "Fixture-migrator-2026!"
)


def _pg_reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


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


@unittest.skipUnless(
    _pg_reachable(PG_HOST, PG_PORT),
    f"Live PostgreSQL not reachable at {PG_HOST}:{PG_PORT}",
)
class GeneralMedicineWave1LivePostgresTests(unittest.TestCase):
    db_name: str = ""
    migrator_uri: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_name = f"nightingale_gm_wave1_{uuid7().hex[:12]}"
        cls.migrator_uri = (
            f"postgresql+asyncpg://{PG_MIGRATOR}:{PG_MIGRATOR_PASS}"
            f"@{PG_HOST}:{PG_PORT}/{cls.db_name}"
        )

        async def _create_db() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_SUPERUSER,
                password=PG_SUPERPASS,
                database="postgres",
            )
            try:
                await conn.execute(
                    f'CREATE DATABASE "{cls.db_name}" OWNER "{PG_MIGRATOR}"'
                )
            finally:
                await conn.close()

        asyncio.run(_create_db())
        _run_alembic(cls.migrator_uri, "upgrade", "head")

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls.db_name:
            return

        async def _drop_db() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_SUPERUSER,
                password=PG_SUPERPASS,
                database="postgres",
            )
            try:
                await conn.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = $1 AND pid <> pg_backend_pid()",
                    cls.db_name,
                )
                await conn.execute(f'DROP DATABASE IF EXISTS "{cls.db_name}"')
            finally:
                await conn.close()

        asyncio.run(_drop_db())

    def test_downgrade_and_reupgrade_20261227_01_symmetry(self) -> None:
        _run_alembic(self.migrator_uri, "downgrade", "20261226_01")
        _run_alembic(self.migrator_uri, "upgrade", "20261227_01")

    def test_wave1_tables_columns_triggers_indexes_and_grants(self) -> None:
        async def _check() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_MIGRATOR,
                password=PG_MIGRATOR_PASS,
                database=self.db_name,
            )
            try:
                tables = {
                    row["tablename"]
                    for row in await conn.fetch(
                        "SELECT tablename FROM pg_tables WHERE schemaname = 'nightingale'"
                    )
                }
                for expected_table in (
                    "encounter_diagnoses",
                    "encounter_diagnosis_histories",
                    "medical_leave_details",
                    "medical_certificate_details",
                    "specialist_referral_details",
                    "general_physical_exams",
                    "general_physical_exam_histories",
                ):
                    self.assertIn(expected_table, tables)

                prof_cols = {
                    row["column_name"]
                    for row in await conn.fetch(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = 'nightingale' AND table_name = 'professionals'"
                    )
                }
                self.assertTrue(
                    {
                        "license_mpps",
                        "medical_board_number",
                        "specialty_title",
                        "professional_subtitle",
                    }.issubset(prof_cols)
                )

                cond_cols = {
                    row["column_name"]
                    for row in await conn.fetch(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = 'nightingale' AND table_name = 'patient_conditions'"
                    )
                }
                self.assertTrue({"icd10_code", "icd10_display"}.issubset(cond_cols))

                triggers = {
                    row["tgname"]
                    for row in await conn.fetch(
                        "SELECT tgname FROM pg_trigger t "
                        "JOIN pg_class c ON c.oid = t.tgrelid "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE n.nspname = 'nightingale' AND NOT t.tgisinternal"
                    )
                }
                self.assertTrue(
                    {
                        "check_encounter_diagnosis_current",
                        "check_encounter_diagnosis_history",
                        "check_general_physical_exam_current",
                        "check_general_physical_exam_history",
                    }.issubset(triggers)
                )

                indexes = {
                    row["indexname"]
                    for row in await conn.fetch(
                        "SELECT indexname FROM pg_indexes WHERE schemaname = 'nightingale'"
                    )
                }
                self.assertIn("uq_gen_pe_active_encounter", indexes)

                for table in (
                    "encounter_diagnoses",
                    "medical_leave_details",
                    "medical_certificate_details",
                    "specialist_referral_details",
                    "general_physical_exams",
                ):
                    for priv in ("SELECT", "INSERT", "UPDATE"):
                        has_priv = await conn.fetchval(
                            "SELECT has_table_privilege('nightingale_runtime', $1, $2)",
                            f"nightingale.{table}",
                            priv,
                        )
                        self.assertTrue(has_priv, f"Missing {priv} on {table}")
            finally:
                await conn.close()

    def test_wave1_check_constraints_enforced(self) -> None:
        async def _check() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_MIGRATOR,
                password=PG_MIGRATOR_PASS,
                database=self.db_name,
            )
            try:
                async with conn.transaction():
                    user_id = uuid7()
                    account_id = uuid7()
                    patient_id = uuid7()
                    doc_id = uuid7()
                    now = datetime(2026, 12, 27, 20, 0, tzinfo=UTC)

                    await conn.execute(
                        "INSERT INTO nightingale.app_users (id, oidc_issuer, oidc_subject, display_name, created_at, updated_at) "
                        "VALUES ($1, 'https://auth.example', $2, 'Dr. Test', $3, $3)",
                        user_id,
                        f"sub-{user_id}",
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.accounts (id, kind, owner_user_id, display_name, time_zone, location_name, location_address, location_state, location_city, created_at, updated_at) "
                        "VALUES ($1, 'independent', $2, 'Clinica', 'America/Caracas', 'Sede', 'Av 1', 'Miranda', 'Caracas', $3, $3)",
                        account_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_memberships (account_id, user_id, created_at, updated_at) "
                        "VALUES ($1, $2, $3, $3)",
                        account_id,
                        user_id,
                        now,
                    )
                    prof_id = uuid7()
                    await conn.execute(
                        "INSERT INTO nightingale.professionals (id, user_id, public_name, license_mpps, medical_board_number, specialty_title, professional_subtitle, created_at, updated_at) "
                        "VALUES ($1, $2, 'Dr. Test', 'MPPS-12345', 'CM-9876', 'Médico Cirujano', 'Medicina General', $3, $3)",
                        prof_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_professionals (account_id, professional_id, user_id, created_at, updated_at) "
                        "VALUES ($1, $2, $3, $4, $4)",
                        account_id,
                        prof_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_sync_heads (account_id, created_at, updated_at) "
                        "VALUES ($1, $2, $2)",
                        account_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.patients (id, created_at, updated_at) VALUES ($1, $2, $2)",
                        patient_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_patients (account_id, patient_id, full_name, birth_date, created_at, updated_at) "
                        "VALUES ($1, $2, 'Paciente Test', $3, $4, $4)",
                        account_id,
                        patient_id,
                        date(1990, 1, 1),
                        now,
                    )

                    # 1. specialty_templates accepts 'general' and rejects 'cardiology'
                    class _RollbackProbe(Exception):
                        pass

                    try:
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.specialty_templates (id, account_id, name, specialty, created_by_user_id, updated_by_user_id, created_at, updated_at) "
                                "VALUES ($1, $2, 'Plantilla GP', 'general', $3, $3, $4, $4)",
                                uuid7(),
                                account_id,
                                user_id,
                                now,
                            )
                            raise _RollbackProbe()
                    except _RollbackProbe:
                        pass
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.specialty_templates (id, account_id, name, specialty, created_by_user_id, updated_by_user_id, created_at, updated_at) "
                                "VALUES ($1, $2, 'Bad', 'cardiology', $3, $3, $4, $4)",
                                uuid7(),
                                account_id,
                                user_id,
                                now,
                            )

                    # 2. clinical_documents accepts medical_leave, medical_certificate, specialist_referral
                    for doc_type in (
                        "medical_leave",
                        "medical_certificate",
                        "specialist_referral",
                    ):
                        await conn.execute(
                            "INSERT INTO nightingale.clinical_documents (id, account_id, patient_id, document_type, status, draft_author_user_id, created_at, updated_at) "
                            "VALUES ($1, $2, $3, $4, 'draft', $5, $6, $6)",
                            doc_id if doc_type == "medical_leave" else uuid7(),
                            account_id,
                            patient_id,
                            doc_type,
                            user_id,
                            now,
                        )

                    # 3. medical_leave_details rejects include_diagnosis=true without diagnosis_text & mismatched rest_days
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.medical_leave_details (account_id, document_id, scope, start_date, end_date, rest_days, include_diagnosis, diagnosis_text) "
                                "VALUES ($1, $2, 'work', $3, $4, 3, true, NULL)",
                                account_id,
                                doc_id,
                                date(2026, 12, 27),
                                date(2026, 12, 29),
                            )
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.medical_leave_details (account_id, document_id, scope, start_date, end_date, rest_days, include_diagnosis) "
                                "VALUES ($1, $2, 'work', $3, $4, 9, false)",
                                account_id,
                                doc_id,
                                date(2026, 12, 27),
                                date(2026, 12, 29),
                            )
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.medical_leave_details (account_id, document_id, scope, start_date, end_date, rest_days, include_diagnosis, diagnosis_text) "
                                "VALUES ($1, $2, 'work', $3, $4, 3, false, 'Secreto')",
                                account_id,
                                doc_id,
                                date(2026, 12, 27),
                                date(2026, 12, 29),
                            )
                    with self.assertRaises(asyncpg.ForeignKeyViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.medical_certificate_details (account_id, document_id, purpose, certificate_body) "
                                "VALUES ($1, $2, 'Motivo', 'Cuerpo')",
                                account_id,
                                doc_id,
                            )

                    # 4. patient_clinical_timeline accepts encounter_diagnosis and general_physical_exam
                    for entry_type in ("encounter_diagnosis", "general_physical_exam"):
                        await conn.execute(
                            "INSERT INTO nightingale.patient_clinical_timeline (account_id, patient_id, entry_type, entry_id, source_section, occurred_at, date_precision, sort_key, accepted_at, entity_version, record_status, is_confidential) "
                            "VALUES ($1, $2, $3, $4, 'encounters', $5, 'instant', '2026-12-27T20:00:00Z', $5, 1, 'valid', false)",
                            account_id,
                            patient_id,
                            entry_type,
                            uuid7(),
                            now,
                        )

                    # 5. patient_conditions rejects icd10_display without icd10_code and bad icd10_code
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.patient_conditions (id, account_id, patient_id, name, icd10_display, created_by_user_id, updated_by_user_id, created_at, updated_at) "
                                "VALUES ($1, $2, $3, 'Hipertension', 'Hipertension', $4, $4, $5, $5)",
                                uuid7(),
                                account_id,
                                patient_id,
                                user_id,
                                now,
                            )
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.patient_conditions (id, account_id, patient_id, name, icd10_code, created_by_user_id, updated_by_user_id, created_at, updated_at) "
                                "VALUES ($1, $2, $3, 'Bad Code', 'BAD1234', $4, $4, $5, $5)",
                                uuid7(),
                                account_id,
                                patient_id,
                                user_id,
                                now,
                            )

                    # 6. general_physical_exams rejects note when status is not_examined
                    with self.assertRaises(asyncpg.CheckViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.general_physical_exams (id, account_id, patient_id, examined_at, general_appearance_status, general_appearance_note, created_by_user_id, updated_by_user_id, created_at, updated_at) "
                                "VALUES ($1, $2, $3, $4, 'not_examined', 'No deberia permitirse', $5, $5, $4, $4)",
                                uuid7(),
                                account_id,
                                patient_id,
                                now,
                                user_id,
                            )
            finally:
                await conn.close()

        asyncio.run(_check())

    def test_wave1_deferred_parity_triggers_and_cross_patient_condition_fk(
        self,
    ) -> None:
        async def _check() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_MIGRATOR,
                password=PG_MIGRATOR_PASS,
                database=self.db_name,
            )
            try:
                now = datetime(2026, 12, 27, 21, 0, tzinfo=UTC)
                user_id = uuid7()
                account_id = uuid7()
                prof_id = uuid7()
                patient_a = uuid7()
                patient_b = uuid7()
                enc_id = uuid7()
                cond_a = uuid7()
                cond_b = uuid7()
                diag_id = uuid7()
                exam_id = uuid7()
                op_1 = uuid7()
                op_2 = uuid7()
                op_3 = uuid7()

                async with conn.transaction():
                    await conn.execute(
                        "INSERT INTO nightingale.app_users (id, oidc_issuer, oidc_subject, display_name, created_at, updated_at) "
                        "VALUES ($1, 'https://auth.example', $2, 'Dr. Parity', $3, $3)",
                        user_id,
                        f"sub-{user_id}",
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.accounts (id, kind, owner_user_id, display_name, time_zone, location_name, location_address, location_state, location_city, created_at, updated_at) "
                        "VALUES ($1, 'independent', $2, 'Clinica Parity', 'America/Caracas', 'Sede', 'Av 1', 'Miranda', 'Caracas', $3, $3)",
                        account_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_memberships (account_id, user_id, created_at, updated_at) VALUES ($1, $2, $3, $3)",
                        account_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.professionals (id, user_id, public_name, created_at, updated_at) VALUES ($1, $2, 'Dr. Parity', $3, $3)",
                        prof_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_professionals (account_id, professional_id, user_id, created_at, updated_at) VALUES ($1, $2, $3, $4, $4)",
                        account_id,
                        prof_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_sync_heads (account_id, last_sequence, created_at, updated_at) VALUES ($1, 3, $2, $2)",
                        account_id,
                        now,
                    )
                    for pid, name in (
                        (patient_a, "Paciente A"),
                        (patient_b, "Paciente B"),
                    ):
                        await conn.execute(
                            "INSERT INTO nightingale.patients (id, created_at, updated_at) VALUES ($1, $2, $2)",
                            pid,
                            now,
                        )
                        await conn.execute(
                            "INSERT INTO nightingale.account_patients (account_id, patient_id, full_name, birth_date, created_at, updated_at) VALUES ($1, $2, $3, $4, $5, $5)",
                            account_id,
                            pid,
                            name,
                            date(1990, 1, 1),
                            now,
                        )
                    device_id = uuid7()
                    await conn.execute(
                        "INSERT INTO nightingale.devices (id, user_id, display_name, status, client_version, local_schema_version, created_at, updated_at) "
                        "VALUES ($1, $2, 'Test Device', 'active', '1.0.0', 1, $3, $3)",
                        device_id,
                        user_id,
                        now,
                    )
                    for seq, oid in enumerate((op_1, op_2, op_3), start=1):
                        key_text = str(uuid7())
                        await conn.execute(
                            "INSERT INTO nightingale.operation_receipts (account_id, actor_user_id, operation_id, source_device_id, contract_version, action, entity_type, entity_key, request_hash, status, entity_version, result_json, completed_at, result_expires_at) "
                            "VALUES ($1, $2, $3, $4, 1, 'TestOp', 'test', to_jsonb($5::text), decode(repeat('aa', 32), 'hex'), 'accepted', 1, '{}'::jsonb, $6, $7)",
                            account_id,
                            user_id,
                            oid,
                            device_id,
                            key_text,
                            now,
                            now + timedelta(days=90),
                        )
                        await conn.execute(
                            "INSERT INTO nightingale.audit_events (id, actor_kind, account_id, actor_user_id, actor_device_id, action, object_type, object_key, outcome, operation_id, correlation_id, occurred_at) "
                            "VALUES ($1, 'staff', $2, $3, $4, 'TestOp', 'test', to_jsonb($5::text), 'accepted', $6, $7, $8)",
                            uuid7(),
                            account_id,
                            user_id,
                            device_id,
                            key_text,
                            oid,
                            uuid7(),
                            now,
                        )
                        await conn.execute(
                            "INSERT INTO nightingale.change_log (account_id, sequence, ordinal, group_id, group_size, source_account_id, actor_user_id, operation_id, entity_type, entity_key, entity_version, change_kind, audience, projection_json, accepted_at) "
                            "VALUES ($1, $2, 1, $3, 1, $1, $4, $5, 'test', to_jsonb($6::text), 1, 'upsert', 'members', '{}'::jsonb, $7)",
                            account_id,
                            seq,
                            uuid7(),
                            user_id,
                            oid,
                            key_text,
                            now,
                        )
                    # Encounter for patient A
                    await conn.execute(
                        "INSERT INTO nightingale.clinical_encounters (id, account_id, patient_id, attending_professional_id, occurred_at, reason_source_type, encounter_kind, is_adolescent_confidential, record_status, created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                        "VALUES ($1, $2, $3, $4, $5, 'unknown', 'general', false, 'valid', $6, $6, $5, $5, 1)",
                        enc_id,
                        account_id,
                        patient_a,
                        prof_id,
                        now,
                        user_id,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.clinical_encounter_histories (account_id, id, patient_id, attending_professional_id, occurred_at, reason_source_type, encounter_kind, is_adolescent_confidential, record_status, version, action, actor_user_id, operation_id, changed_at) "
                        "VALUES ($1, $2, $3, $4, $5, 'unknown', 'general', false, 'valid', 1, 'created', $6, $7, $5)",
                        account_id,
                        enc_id,
                        patient_a,
                        prof_id,
                        now,
                        user_id,
                        op_1,
                    )
                    # Conditions for patient A and B (exercises check_patient_condition with icd10_code)
                    for cid, pid, code in (
                        (cond_a, patient_a, "J06.9"),
                        (cond_b, patient_b, "I10"),
                    ):
                        await conn.execute(
                            "INSERT INTO nightingale.patient_conditions (id, account_id, patient_id, name, icd10_code, icd10_display, created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                            "VALUES ($1, $2, $3, 'Cond', $4, 'Desc', $5, $5, $6, $6, 1)",
                            cid,
                            account_id,
                            pid,
                            code,
                            user_id,
                            now,
                        )
                        await conn.execute(
                            "INSERT INTO nightingale.patient_condition_histories (account_id, id, patient_id, version, name, icd10_code, icd10_display, clinical_status, verification_status, source_type, action, actor_user_id, operation_id, changed_at) "
                            "VALUES ($1, $2, $3, 1, 'Cond', $4, 'Desc', 'active', 'unconfirmed', 'unknown', 'created', $5, $6, $7)",
                            account_id,
                            cid,
                            pid,
                            code,
                            user_id,
                            op_1,
                            now,
                        )
                        await conn.execute(
                            "INSERT INTO nightingale.patient_clinical_section_reviews (account_id, patient_id, section, information_status, source_type, reviewed_by_user_id, reviewed_at, created_at, updated_at, version) "
                            "VALUES ($1, $2, 'conditions', 'has_entries', 'unknown', $3, $4, $4, $4, 1)",
                            account_id,
                            pid,
                            user_id,
                            now,
                        )
                        await conn.execute(
                            "INSERT INTO nightingale.patient_clinical_section_review_histories (account_id, patient_id, section, version, information_status, source_type, action, actor_user_id, operation_id, changed_at) "
                            "VALUES ($1, $2, 'conditions', 1, 'has_entries', 'unknown', 'derived', $3, $4, $5)",
                            account_id,
                            pid,
                            user_id,
                            op_1,
                            now,
                        )
                    # Valid encounter_diagnosis + history
                    await conn.execute(
                        "INSERT INTO nightingale.encounter_diagnoses (id, account_id, patient_id, encounter_id, condition_id, icd10_code, icd10_display, label, created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                        "VALUES ($1, $2, $3, $4, $5, 'J06.9', 'Rinofaringitis', 'Rinofaringitis', $6, $6, $7, $7, 1)",
                        diag_id,
                        account_id,
                        patient_a,
                        enc_id,
                        cond_a,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.encounter_diagnosis_histories (account_id, id, patient_id, encounter_id, condition_id, icd10_code, icd10_display, label, diagnosis_role, is_adolescent_confidential, record_status, version, action, actor_user_id, operation_id, changed_at) "
                        "VALUES ($1, $2, $3, $4, $5, 'J06.9', 'Rinofaringitis', 'Rinofaringitis', 'primary', false, 'valid', 1, 'created', $6, $7, $8)",
                        account_id,
                        diag_id,
                        patient_a,
                        enc_id,
                        cond_a,
                        user_id,
                        op_1,
                        now,
                    )
                    # Valid general_physical_exam + history
                    await conn.execute(
                        "INSERT INTO nightingale.general_physical_exams (id, account_id, patient_id, encounter_id, examined_at, general_appearance_status, general_appearance_note, created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                        "VALUES ($1, $2, $3, $4, $5, 'normal', 'Buen estado', $6, $6, $5, $5, 1)",
                        exam_id,
                        account_id,
                        patient_a,
                        enc_id,
                        now,
                        user_id,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.general_physical_exam_histories (account_id, id, patient_id, encounter_id, examined_at, general_appearance_status, general_appearance_note, head_ent_status, neck_thyroid_status, cardiopulmonary_status, abdomen_status, genitourinary_status, musculoskeletal_extremities_status, neurological_skin_status, record_status, version, action, actor_user_id, operation_id, changed_at) "
                        "VALUES ($1, $2, $3, $4, $5, 'normal', 'Buen estado', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'valid', 1, 'created', $6, $7, $5)",
                        account_id,
                        exam_id,
                        patient_a,
                        enc_id,
                        now,
                        user_id,
                        op_1,
                    )
                    # Cross-patient condition_id must fail FK
                    with self.assertRaises(asyncpg.ForeignKeyViolationError):
                        async with conn.transaction():
                            await conn.execute(
                                "INSERT INTO nightingale.encounter_diagnoses (id, account_id, patient_id, encounter_id, condition_id, label, created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                                "VALUES ($1, $2, $3, $4, $5, 'Cross', $6, $6, $7, $7, 1)",
                                uuid7(),
                                account_id,
                                patient_a,
                                enc_id,
                                cond_b,
                                user_id,
                                now,
                            )

                # Extra history row (version=2 while current=1) must fail deferred parity trigger on commit
                with self.assertRaises(asyncpg.CheckViolationError):
                    async with conn.transaction():
                        await conn.execute(
                            "INSERT INTO nightingale.encounter_diagnosis_histories (account_id, id, patient_id, encounter_id, condition_id, icd10_code, icd10_display, label, diagnosis_role, is_adolescent_confidential, record_status, version, action, actor_user_id, operation_id, changed_at) "
                            "VALUES ($1, $2, $3, $4, $5, 'J06.9', 'Rinofaringitis', 'Rinofaringitis', 'primary', false, 'valid', 2, 'updated', $6, $7, $8)",
                            account_id,
                            diag_id,
                            patient_a,
                            enc_id,
                            cond_a,
                            user_id,
                            op_2,
                            now,
                        )
                with self.assertRaises(asyncpg.CheckViolationError):
                    async with conn.transaction():
                        await conn.execute(
                            "INSERT INTO nightingale.general_physical_exam_histories (account_id, id, patient_id, encounter_id, examined_at, general_appearance_status, general_appearance_note, head_ent_status, neck_thyroid_status, cardiopulmonary_status, abdomen_status, genitourinary_status, musculoskeletal_extremities_status, neurological_skin_status, record_status, version, action, actor_user_id, operation_id, changed_at) "
                            "VALUES ($1, $2, $3, $4, $5, 'normal', 'Buen estado', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'not_examined', 'valid', 2, 'updated', $6, $7, $5)",
                            account_id,
                            exam_id,
                            patient_a,
                            enc_id,
                            now,
                            user_id,
                            op_3,
                        )
            finally:
                await conn.close()

        asyncio.run(_check())

    def test_z_downgrade_with_populated_wave1_rows_succeeds(self) -> None:
        async def _seed() -> None:
            conn = await asyncpg.connect(
                host=PG_HOST,
                port=PG_PORT,
                user=PG_MIGRATOR,
                password=PG_MIGRATOR_PASS,
                database=self.db_name,
            )
            try:
                now = datetime(2026, 12, 27, 22, 0, tzinfo=UTC)
                user_id = uuid7()
                account_id = uuid7()
                prof_id = uuid7()
                patient_id = uuid7()
                device_id = uuid7()
                op_id = uuid7()
                tpl_id = uuid7()
                doc_1 = uuid7()
                doc_2 = uuid7()

                async with conn.transaction():
                    await conn.execute(
                        "INSERT INTO nightingale.app_users (id, oidc_issuer, oidc_subject, display_name, created_at, updated_at) "
                        "VALUES ($1, 'https://auth.example', $2, 'Dr. Downgrade', $3, $3)",
                        user_id,
                        f"sub-{user_id}",
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.accounts (id, kind, owner_user_id, display_name, time_zone, location_name, location_address, location_state, location_city, created_at, updated_at) "
                        "VALUES ($1, 'independent', $2, 'Clinica Downgrade', 'America/Caracas', 'Sede', 'Av 1', 'Miranda', 'Caracas', $3, $3)",
                        account_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_memberships (account_id, user_id, created_at, updated_at) VALUES ($1, $2, $3, $3)",
                        account_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.professionals (id, user_id, public_name, created_at, updated_at) VALUES ($1, $2, 'Dr. Downgrade', $3, $3)",
                        prof_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_professionals (account_id, professional_id, user_id, created_at, updated_at) VALUES ($1, $2, $3, $4, $4)",
                        account_id,
                        prof_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_sync_heads (account_id, last_sequence, created_at, updated_at) VALUES ($1, 1, $2, $2)",
                        account_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.patients (id, created_at, updated_at) VALUES ($1, $2, $2)",
                        patient_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.account_patients (account_id, patient_id, full_name, birth_date, created_at, updated_at) VALUES ($1, $2, 'Paciente DG', $3, $4, $4)",
                        account_id,
                        patient_id,
                        date(1990, 1, 1),
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.devices (id, user_id, display_name, status, client_version, local_schema_version, created_at, updated_at) VALUES ($1, $2, 'Dev', 'active', '1.0.0', 1, $3, $3)",
                        device_id,
                        user_id,
                        now,
                    )
                    key_text = str(uuid7())
                    await conn.execute(
                        "INSERT INTO nightingale.operation_receipts (account_id, actor_user_id, operation_id, source_device_id, contract_version, action, entity_type, entity_key, request_hash, status, entity_version, result_json, completed_at, result_expires_at) "
                        "VALUES ($1, $2, $3, $4, 1, 'CreateSpecialtyTemplate', 'specialty_template', to_jsonb($5::text), decode(repeat('bb', 32), 'hex'), 'accepted', 1, '{}'::jsonb, $6, $7)",
                        account_id,
                        user_id,
                        op_id,
                        device_id,
                        key_text,
                        now,
                        now + timedelta(days=90),
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.audit_events (id, actor_kind, account_id, actor_user_id, actor_device_id, action, object_type, object_key, outcome, operation_id, correlation_id, occurred_at) "
                        "VALUES ($1, 'staff', $2, $3, $4, 'CreateSpecialtyTemplate', 'specialty_template', to_jsonb($5::text), 'accepted', $6, $7, $8)",
                        uuid7(),
                        account_id,
                        user_id,
                        device_id,
                        key_text,
                        op_id,
                        uuid7(),
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.change_log (account_id, sequence, ordinal, group_id, group_size, source_account_id, actor_user_id, operation_id, entity_type, entity_key, entity_version, change_kind, audience, projection_json, accepted_at) "
                        "VALUES ($1, 1, 1, $2, 1, $1, $3, $4, 'specialty_template', to_jsonb($5::text), 1, 'upsert', 'members', '{}'::jsonb, $6)",
                        account_id,
                        uuid7(),
                        user_id,
                        op_id,
                        key_text,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.specialty_templates (id, account_id, name, specialty, created_by_user_id, updated_by_user_id, created_at, updated_at, version) "
                        "VALUES ($1, $2, 'GP Template', 'general', $3, $3, $4, $4, 1)",
                        tpl_id,
                        account_id,
                        user_id,
                        now,
                    )
                    await conn.execute(
                        "INSERT INTO nightingale.specialty_template_histories (account_id, id, name, specialty, template_status, created_by_user_id, updated_by_user_id, version, action, actor_user_id, operation_id, changed_at, created_at, updated_at) "
                        "VALUES ($1, $2, 'GP Template', 'general', 'active', $3, $3, 1, 'created', $3, $4, $5, $5, $5)",
                        account_id,
                        tpl_id,
                        user_id,
                        op_id,
                        now,
                    )
                    for did in (doc_1, doc_2):
                        await conn.execute(
                            "INSERT INTO nightingale.clinical_documents (id, account_id, patient_id, document_type, status, draft_author_user_id, created_at, updated_at) "
                            "VALUES ($1, $2, $3, 'medical_leave', 'draft', $4, $5, $5)",
                            did,
                            account_id,
                            patient_id,
                            user_id,
                            now,
                        )
                    await conn.execute(
                        "UPDATE nightingale.clinical_documents SET superseded_by_document_id = $1 WHERE id = $2",
                        doc_2,
                        doc_1,
                    )
                    await conn.execute(
                        "UPDATE nightingale.clinical_documents SET supersedes_document_id = $1 WHERE id = $2",
                        doc_1,
                        doc_2,
                    )
            finally:
                await conn.close()

        asyncio.run(_seed())
        _run_alembic(self.migrator_uri, "downgrade", "20261226_01")
        _run_alembic(self.migrator_uri, "upgrade", "20261227_01")


if __name__ == "__main__":
    unittest.main()
