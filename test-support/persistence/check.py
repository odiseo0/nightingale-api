import asyncio
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4, uuid7

import asyncpg
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError, IntegrityError

ROOT = Path(__file__).resolve().parents[2]
DATABASE = f"nightingale_test_{uuid4().hex}"
MIGRATOR_PASSWORD = "Fixture-migrator-2026!"
APP_PASSWORD = "Fixture-app-2026!"


def resolve_pg_port() -> int:
    override = os.environ.get("NIGHTINGALE_PG_PORT")
    if override is not None:
        return int(override)
    for candidate in (55433, 55432):
        try:
            with socket.create_connection(("127.0.0.1", candidate), timeout=0.5):
                return candidate
        except OSError:
            continue
    return 55433


PORT = resolve_pg_port()


def database_url(username, password):
    return URL.create(
        "postgresql+asyncpg",
        username=username,
        password=password,
        host="127.0.0.1",
        port=PORT,
        database=DATABASE,
    ).render_as_string(hide_password=False)


async def connect_admin():
    connection = await asyncpg.connect(
        host="127.0.0.1",
        port=PORT,
        user="nightingale_fixture",
        password="Fixture-postgres-only-2026!",
        database="postgres",
        timeout=10,
    )
    directory = await connection.fetchval("SHOW data_directory")
    expected = ROOT / ".tmp/test-services/postgres-test/data"

    if Path(directory).resolve() != expected.resolve() and not (
        directory == "/var/lib/postgresql/18/docker" and PORT in (55432, 55433)
    ):
        await connection.close()

        raise RuntimeError(
            "Refusing to use a PostgreSQL cluster outside the test folder"
        )

    return connection


async def prepare_database():
    admin = await connect_admin()

    try:
        roles = {
            "nightingale_runtime": "NOLOGIN",
            "nightingale_migrator": f"LOGIN PASSWORD '{MIGRATOR_PASSWORD}'",
            "nightingale_app": f"LOGIN PASSWORD '{APP_PASSWORD}' IN ROLE nightingale_runtime",
        }

        for name, options in roles.items():
            exists = await admin.fetchval(
                "SELECT EXISTS(SELECT FROM pg_roles WHERE rolname=$1)", name
            )

            if not exists:
                await admin.execute(
                    f"CREATE ROLE {name} {options} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )

        for name in roles:
            privileges = await admin.fetchrow(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
                "FROM pg_roles WHERE rolname=$1",
                name,
            )

            assert not any(privileges.values()), (
                "Fixture role has unexpected privileges"
            )

        assert await admin.fetchval(
            "SELECT pg_has_role('nightingale_app', 'nightingale_runtime', 'MEMBER')"
        )
        assert not await admin.fetchval(
            "SELECT pg_has_role('nightingale_app', 'nightingale_migrator', 'MEMBER')"
        )
        assert not await admin.fetchval(
            "SELECT pg_has_role('nightingale_migrator', 'nightingale_runtime', 'MEMBER')"
        )
        await admin.execute(f'CREATE DATABASE "{DATABASE}" OWNER nightingale_migrator')
        await admin.execute(f'REVOKE ALL ON DATABASE "{DATABASE}" FROM PUBLIC')
        await admin.execute(
            f'GRANT CONNECT ON DATABASE "{DATABASE}" TO nightingale_runtime'
        )
        await admin.execute(
            f'ALTER DATABASE "{DATABASE}" SET search_path=nightingale,public'
        )
    finally:
        await admin.close()


def migrate(
    *arguments, config=None, username="nightingale_migrator", password=MIGRATOR_PASSWORD
):
    environment = dict(os.environ)
    environment["ALEMBIC_DATABASE_URI"] = database_url(username, password)

    return subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(config or ROOT / "alembic.ini"),
            *arguments,
        ],
        check=False,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


async def check_result_scope_backfill(migrator):
    result = migrate("downgrade", "20261116_01")
    assert result.returncode == 0, result.stderr or result.stdout
    async with migrator.transaction():
        await migrator.execute("""
            INSERT INTO nightingale.app_users
                (id,oidc_issuer,oidc_subject,display_name,created_at,updated_at)
            VALUES ('019a1234-0000-7000-8000-000000000001','fixture','scope','Fixture','2026-11-15T00:00:00Z','2026-11-15T00:00:00Z');
            INSERT INTO nightingale.accounts
                (id,kind,owner_user_id,display_name,time_zone,location_name,location_address,location_country,location_state,location_city,created_at,updated_at)
            VALUES ('019a1234-0000-7000-8000-000000000002','clinic','019a1234-0000-7000-8000-000000000001','Fixture','America/Caracas','Fixture','Fixture','VE','Fixture','Fixture','2026-11-15T00:00:00Z','2026-11-15T00:00:00Z');
            INSERT INTO nightingale.account_memberships
                (account_id,user_id,created_at,updated_at)
            VALUES ('019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','2026-11-15T00:00:00Z','2026-11-15T00:00:00Z');
            INSERT INTO nightingale.devices
                (id,user_id,display_name,client_version,local_schema_version,created_at,updated_at)
            VALUES ('019a1234-0000-7000-8000-000000000003','019a1234-0000-7000-8000-000000000001','Fixture','1',1,'2026-11-15T00:00:00Z','2026-11-15T00:00:00Z');
            INSERT INTO nightingale.account_sync_heads
                (account_id,last_sequence,created_at,updated_at)
            VALUES ('019a1234-0000-7000-8000-000000000002',2,'2026-11-15T00:00:00Z','2026-11-15T00:00:00Z');
            INSERT INTO nightingale.operation_receipts
                (account_id,actor_user_id,operation_id,source_device_id,contract_version,action,entity_type,entity_key,request_hash,status,entity_version,result_json,completed_at,result_expires_at,purged_at)
            VALUES
                ('019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','019a1234-0000-7000-8000-000000000101','019a1234-0000-7000-8000-000000000003',1,'SetPatientClinicalSectionReview','patient_clinical_section_review','"019a1234-0000-7000-8000-000000000004"','fixture-scope-hash-32-bytes-0001','accepted',1,'{"operationId":"019a1234-0000-7000-8000-000000000101","status":"accepted","entityVersion":1,"state":{"section":"allergies"},"error":null}','2026-11-15T00:00:00Z','2027-02-13T00:00:00Z',NULL),
                ('019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','019a1234-0000-7000-8000-000000000102','019a1234-0000-7000-8000-000000000003',1,'SetPatientClinicalSectionReview','patient_clinical_section_review','"019a1234-0000-7000-8000-000000000004"','fixture-scope-hash-32-bytes-0002','rejected',NULL,'{"operationId":"019a1234-0000-7000-8000-000000000102","status":"rejected","entityVersion":null,"state":null,"error":null}','2026-11-15T00:00:00Z','2027-02-13T00:00:00Z',NULL),
                ('019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','019a1234-0000-7000-8000-000000000103','019a1234-0000-7000-8000-000000000003',1,'SetPatientClinicalSectionReview','patient_clinical_section_review','"019a1234-0000-7000-8000-000000000004"','fixture-scope-hash-32-bytes-0003','accepted',1,NULL,'2026-11-15T00:00:00Z','2027-02-13T00:00:00Z','2027-02-14T00:00:00Z'),
                ('019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','019a1234-0000-7000-8000-000000000104','019a1234-0000-7000-8000-000000000003',1,'SetPatientSexAtBirth','patient_clinical_profile','"019a1234-0000-7000-8000-000000000004"','fixture-scope-hash-32-bytes-0004','rejected',NULL,'{"operationId":"019a1234-0000-7000-8000-000000000104","status":"rejected","entityVersion":null,"state":null,"error":null}','2026-11-15T00:00:00Z','2027-02-13T00:00:00Z',NULL);
            INSERT INTO nightingale.audit_events
                (id,account_id,actor_kind,actor_user_id,actor_device_id,action,object_type,object_key,outcome,operation_id,correlation_id,occurred_at)
            SELECT
                ('019a1234-0000-7000-8000-00000000' || lpad((200 + n)::text,4,'0'))::uuid,
                account_id,'staff',actor_user_id,source_device_id,action,entity_type,entity_key,status,operation_id,
                ('019a1234-0000-7000-8000-00000000' || lpad((300 + n)::text,4,'0'))::uuid,completed_at
            FROM nightingale.operation_receipts, generate_series(1,4) AS n
            WHERE operation_id=('019a1234-0000-7000-8000-00000000' || lpad((100 + n)::text,4,'0'))::uuid;
            INSERT INTO nightingale.change_log
                (account_id,sequence,ordinal,group_id,group_size,source_account_id,actor_user_id,operation_id,entity_type,entity_key,entity_version,change_kind,projection_json,accepted_at)
            VALUES
                ('019a1234-0000-7000-8000-000000000002',1,1,'019a1234-0000-7000-8000-000000000401',1,'019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','019a1234-0000-7000-8000-000000000101','patient_clinical_section_review','"019a1234-0000-7000-8000-000000000004"',1,'upsert','{}','2026-11-15T00:00:00Z'),
                ('019a1234-0000-7000-8000-000000000002',2,1,'019a1234-0000-7000-8000-000000000402',1,'019a1234-0000-7000-8000-000000000002','019a1234-0000-7000-8000-000000000001','019a1234-0000-7000-8000-000000000103','patient_clinical_section_review','"019a1234-0000-7000-8000-000000000004"',1,'upsert','{}','2026-11-15T00:00:00Z');
        """)
    result = migrate("upgrade", "head")
    assert result.returncode == 0, result.stderr or result.stdout
    rows = await migrator.fetch("""
        SELECT operation_id,clinical_section FROM nightingale.operation_receipts
        ORDER BY operation_id
    """)
    assert [row["clinical_section"] for row in rows] == [
        "allergies",
        None,
        None,
        "profile",
    ]
    try:
        await migrator.execute("""
            UPDATE nightingale.operation_receipts SET clinical_section='conditions'
            WHERE operation_id='019a1234-0000-7000-8000-000000000104'
        """)
    except asyncpg.PostgresError:
        pass
    else:
        raise AssertionError("Clinical result scope is mutable")


async def check_timestamp_inventory(connection: asyncpg.Connection) -> None:
    defaults = await connection.fetchval("""
        SELECT count(*) FROM information_schema.columns
        WHERE ((table_schema='nightingale' AND column_name IN ('created_at','updated_at'))
            OR (table_schema='analytics' AND table_name='etl_state' AND column_name='updated_at'))
            AND column_default='CURRENT_TIMESTAMP'
    """)
    assert defaults == 153
    assert (
        await connection.fetchval("SELECT to_regproc('nightingale.set_row_updated_at')")
        is None
    )


async def check_migrations(directory):
    result = migrate("upgrade", "head")

    assert result.returncode == 0, result.stderr or result.stdout
    head = migrate("heads")
    assert head.returncode == 0, head.stderr
    revision = head.stdout.strip().split()[0]

    migrator = await asyncpg.connect(
        database_url("nightingale_migrator", MIGRATOR_PASSWORD).replace(
            "postgresql+asyncpg", "postgresql", 1
        )
    )

    try:
        assert (
            await migrator.fetchval("SELECT version_num FROM public.alembic_version")
            == revision
        )
        assert (
            await migrator.fetchval(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema='nightingale'"
            )
            >= 28
        )
        await check_timestamp_inventory(migrator)
        await check_result_scope_backfill(migrator)

        # A failing revision must roll back both its DDL and its version update.
        shutil.copytree(ROOT / "migrations", directory / "migrations")
        (directory / "alembic.ini").write_text(
            f"[alembic]\nscript_location = {directory / 'migrations'}\n",
            encoding="utf-8",
        )
        (directory / "migrations/versions/failed_probe.py").write_text(
            f'from alembic import op\nrevision="failed_probe"\ndown_revision="{revision}"\n'
            'def upgrade():\n    op.execute("CREATE TABLE nightingale.failed_probe (id integer)")\n'
            '    op.execute("SELECT 1/0")\n',
            encoding="utf-8",
        )
        result = migrate("upgrade", "head", config=directory / "alembic.ini")
        assert result.returncode != 0, "Broken revision unexpectedly succeeded"
        assert (
            await migrator.fetchval("SELECT to_regclass('nightingale.failed_probe')")
            is None
        )
        assert (
            await migrator.fetchval("SELECT version_num FROM public.alembic_version")
            == revision
        )

        result = migrate("downgrade", "base")
        assert result.returncode == 0, result.stderr
        assert await migrator.fetchval("SELECT to_regnamespace('nightingale')") is None
        result = migrate("upgrade", "head")
        assert result.returncode == 0, result.stderr
        await migrator.execute(
            "CREATE TABLE nightingale.transaction_probe (id integer PRIMARY KEY, value integer NOT NULL CHECK(value>=0))"
        )
        await migrator.execute(
            "GRANT SELECT,INSERT,UPDATE,DELETE ON nightingale.transaction_probe TO nightingale_runtime"
        )
        await migrator.execute("INSERT INTO nightingale.transaction_probe VALUES (1,0)")
    finally:
        await migrator.close()


async def check_row_timestamps() -> None:
    from src.api.patients.repository.dao import dao_patients
    from src.api.patients.repository.models import Patient
    from src.core.db.session import async_session_factory
    from src.core.utils.utils import datetime_now

    orm_id, core_id, sql_id, explicit_id, rollback_id = (uuid7() for _ in range(5))

    async with async_session_factory() as db:
        async with db.begin():
            orm_row = Patient(id=orm_id)
            db.add(orm_row)
            await db.flush()
            await db.refresh(orm_row)
            assert orm_row.date_added <= orm_row.date_updated
            assert orm_row.date_added.utcoffset() is not None

            core_row = await dao_patients.create(
                db, obj_in={"id": core_id}, commit=False
            )
            assert core_row.date_added <= core_row.date_updated
            assert core_row.date_added.utcoffset() is not None

            sql_row = (
                await db.execute(
                    text(
                        "INSERT INTO nightingale.patients(id) VALUES (:id) RETURNING created_at,updated_at"
                    ),
                    {"id": sql_id},
                )
            ).one()
            assert sql_row.created_at == sql_row.updated_at
            assert sql_row.created_at.utcoffset() is not None

            instant = datetime_now().replace(microsecond=123456)
            db.add(Patient(id=explicit_id, date_added=instant, date_updated=instant))
            await db.flush()
            explicit_row = await db.get(Patient, explicit_id, populate_existing=True)
            assert explicit_row is not None
            assert explicit_row.date_added == instant
            assert explicit_row.date_updated == instant
            assert explicit_row.date_added.microsecond == 123456

        async with db.begin():
            previous_row = await db.get(Patient, orm_id)
            assert previous_row is not None
            previous = previous_row.date_updated
            await asyncio.sleep(0.001)
            updated = await dao_patients.update(
                db,
                orm_id,
                {"date_added": previous_row.date_added},
                commit=False,
            )
            assert updated.date_updated > previous

            instant = datetime_now()
            updated = await dao_patients.update(
                db, orm_id, {"date_updated": instant}, commit=False
            )
            assert updated.date_updated == instant

        try:
            async with db.begin():
                await db.execute(
                    text("INSERT INTO nightingale.patients(id) VALUES (:id)"),
                    {"id": rollback_id},
                )
                raise RuntimeError("Fixture rollback")
        except RuntimeError:
            pass

        assert (
            await db.scalar(
                text("SELECT count(*) FROM nightingale.patients WHERE id=:id"),
                {"id": rollback_id},
            )
            == 0
        )


async def check_transactions():
    from typing import ClassVar

    from fastapi.responses import JSONResponse
    from sqlalchemy.orm import Mapped, mapped_column

    from src.api.accounts.repository.dao import dao_accounts
    from src.api.health import ready
    from src.core.db import DAO
    from src.core.db.model import Base
    from src.core.db.session import async_session_factory, engine
    from src.core.utils.utils import Empty

    class TransactionProbe(Base):
        __tablename__: str = "transaction_probe"
        __table_args__: ClassVar[dict[str, str]] = {"schema": "nightingale"}

        id: Mapped[int] = mapped_column(primary_key=True)
        value: Mapped[int]

    dao = DAO(TransactionProbe)

    try:
        async with async_session_factory() as db:
            readiness = await ready(db)
            if isinstance(readiness, JSONResponse):
                assert (
                    readiness.status_code == 503
                    and b'"database":"available"' in bytes(readiness.body)
                )
            else:
                assert readiness.status == "ready" and readiness.database == "available"

            assert await dao.get(db, 0) is Empty
            assert await dao.get_for_update(db, 0) is Empty
            assert await dao.get_by(db, {"id": 0}) is Empty
            assert await dao_accounts.get(db, uuid7()) is Empty

            row = await dao.get(db, 1)
            assert row is not Empty and row.id == 1
            assert await dao.get_for_update(db, 1) is row
            assert await dao.get_by(db, {"id": 1}) is row

        async with async_session_factory() as db:
            try:
                async with db.begin():
                    await dao.create(db, obj_in={"id": 2, "value": 0}, commit=False)
                    await db.execute(
                        text(
                            "UPDATE nightingale.transaction_probe SET value=-1 WHERE id=1"
                        )
                    )
            except IntegrityError:
                pass
            else:
                raise AssertionError("Invalid write unexpectedly succeeded")

        async with async_session_factory() as db:
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM nightingale.transaction_probe")
                )
                == 1
            )
            assert (
                await db.scalar(
                    text("SELECT value FROM nightingale.transaction_probe WHERE id=1")
                )
                == 0
            )
            assert (
                await db.scalar(text("SELECT current_setting('TimeZone')"))
                == "America/Caracas"
            )
            assert (await db.scalar(text("SELECT now()"))).utcoffset() is not None

        first_locked = asyncio.Event()
        second_started = asyncio.Event()
        release_first = asyncio.Event()
        writer_pids = {}

        async def first_writer():
            async with async_session_factory() as db, db.begin():
                writer_pids["first"] = await db.scalar(text("SELECT pg_backend_pid()"))
                await db.execute(
                    text(
                        "SELECT value FROM nightingale.transaction_probe WHERE id=1 FOR UPDATE"
                    )
                )
                await db.execute(
                    text(
                        "UPDATE nightingale.transaction_probe SET value=value+1 WHERE id=1"
                    )
                )
                first_locked.set()
                await release_first.wait()

        async def second_writer():
            await first_locked.wait()

            async with async_session_factory() as db, db.begin():
                await db.execute(text("SET LOCAL lock_timeout='5s'"))
                writer_pids["second"] = await db.scalar(text("SELECT pg_backend_pid()"))
                second_started.set()
                value = await db.scalar(
                    text(
                        "SELECT value FROM nightingale.transaction_probe WHERE id=1 FOR UPDATE"
                    )
                )
                assert value == 1, "Writer did not observe the prior commit"
                await db.execute(
                    text(
                        "UPDATE nightingale.transaction_probe SET value=value+1 WHERE id=1"
                    )
                )

        async with asyncio.timeout(10), asyncio.TaskGroup() as writers:
            writers.create_task(first_writer())
            writers.create_task(second_writer())

            try:
                await second_started.wait()
                observer = await connect_admin()

                try:
                    assert writer_pids["first"] != writer_pids["second"]

                    async with asyncio.timeout(3):
                        while not await observer.fetchval(
                            "SELECT $1::integer = ANY(pg_blocking_pids($2::integer))",
                            writer_pids["first"],
                            writer_pids["second"],
                        ):
                            await asyncio.sleep(0.01)
                finally:
                    await observer.close()
            finally:
                release_first.set()

        async with async_session_factory() as db:
            assert (
                await db.scalar(
                    text("SELECT value FROM nightingale.transaction_probe WHERE id=1")
                )
                == 2
            )

            for statement in (
                "CREATE TABLE nightingale.forbidden (id integer)",
                "CREATE TABLE public.forbidden (id integer)",
                "SET LOCAL ROLE nightingale_migrator",
            ):
                try:
                    async with db.begin_nested():
                        await db.execute(text(statement))
                except DBAPIError as error:
                    assert getattr(error.orig, "sqlstate", None) == "42501", (
                        "Expected insufficient privilege"
                    )
                else:
                    raise AssertionError("Runtime identity has migration privileges")

        await check_row_timestamps()
    finally:
        await engine.dispose()


async def main():
    try:
        await prepare_database()

        with TemporaryDirectory(prefix="persistence-", dir=ROOT / ".tmp") as temporary:
            directory = Path(temporary).resolve()
            assert directory.is_relative_to(ROOT / ".tmp")
            await check_migrations(directory)

            for name in list(os.environ):
                if (
                    name.upper().startswith(("API_", "DB_", "POOL_"))
                    or name.upper() == "SQLALCHEMY_DATABASE_URI"
                ):
                    del os.environ[name]
            os.environ["SQLALCHEMY_DATABASE_URI"] = database_url(
                "nightingale_app", APP_PASSWORD
            )
            sys.path.insert(0, str(ROOT))
            previous_directory = Path.cwd()
            os.chdir(directory)

            try:
                await check_transactions()
            finally:
                os.chdir(previous_directory)
    finally:
        admin = await connect_admin()

        try:
            # The name is generated here; never accept an external database name.
            assert DATABASE.startswith("nightingale_test_") and len(DATABASE) == 49
            exists = await admin.fetchval(
                "SELECT EXISTS(SELECT FROM pg_database WHERE datname=$1)", DATABASE
            )

            if exists:
                await admin.execute(f'DROP DATABASE "{DATABASE}" WITH (FORCE)')
        finally:
            await admin.close()

    print(
        "PostgreSQL checks passed: migrations up/down, failed revision rollback, runtime DDL denied, "
        "inherited row timestamp defaults/onupdate, explicit instant preservation, write rollback and two coordinated writers."
    )


if __name__ == "__main__":
    asyncio.run(main())
