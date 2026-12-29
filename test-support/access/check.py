import asyncio
import base64
import hashlib
import os
import runpy
import ssl
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid7

import httpx
from sqlalchemy import func, select, text

ROOT = Path(__file__).resolve().parents[2]
postgres = SimpleNamespace(
    **runpy.run_path(str(ROOT / "test-support/persistence/check.py"))
)
oidc = SimpleNamespace(**runpy.run_path(str(ROOT / "test-support/oidc/check.py")))
CERTIFICATE = oidc.resolve_certificate()
REGISTRAR_API_TOKEN = os.environ.get(
    "OIDC_AUTHENTIK_API_TOKEN", "Fixture-authentik-registrar-token-only-2026!"
)


def expect(response, status):
    assert response.status_code == status, (
        f"Expected HTTP {status}, got {response.status_code}"
    )
    assert response.headers.get("cache-control") == "no-store"
    assert UUID(response.headers["x-correlation-id"]).version == 7
    if status >= 400:
        assert response.json()["correlationId"] == response.headers["x-correlation-id"]


def provider_tokens(user):
    tls = ssl.create_default_context(cafile=str(CERTIFICATE))
    with httpx.Client(
        timeout=15, trust_env=False, verify=tls, follow_redirects=False
    ) as client:
        discovery = client.get(f"{oidc.ISSUER}.well-known/openid-configuration").json()
        code, verifier = oidc.authorize(
            client, discovery["authorization_endpoint"], user
        )
        response = oidc.exchange(client, discovery["token_endpoint"], code, verifier)
        assert response.status_code == 200, "Fixture OIDC exchange failed"

        return response.json()


def fixture_tokens():
    return [provider_tokens(user) for user in oidc.FIXTURE_USERS]


def oidc_env():
    return {
        "OIDC_ISSUER": oidc.ISSUER,
        "OIDC_JWKS_URI": oidc.JWKS_URI,
        "OIDC_TLS_CA_FILE": str(CERTIFICATE),
        "OIDC_AUTHENTIK_BASE_URL": oidc.BASE_URL,
        "OIDC_AUTHENTIK_FLOW_SLUG": oidc.FLOW_SLUG,
        "OIDC_AUTHENTIK_API_TOKEN": REGISTRAR_API_TOKEN,
    }


async def issue(client, token):
    response = await client.post(
        "/v1/auth/device-tokens",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "deviceName": "Fixture Desktop",
            "clientVersion": "0.1.0",
            "localSchemaVersion": 1,
        },
    )
    expect(response, 201)
    result = response.json()
    assert set(result) == {
        "tokenType",
        "accessToken",
        "tokenId",
        "deviceId",
        "userId",
        "issuedAt",
    }
    assert "expiresAt" not in result and "secretHash" not in result
    assert result["issuedAt"].endswith("Z")

    return result


def authorization(issued):
    return {"Authorization": f"Bearer {issued['accessToken']}"}


async def check_access(client, factory, tokens):
    from src.api.authorization.application import authorization_cases as cases
    from src.api.authorization.repository.models import AppUser, Device, DeviceToken

    owner, assistant, outsider = tokens
    registration = {
        "deviceName": "Fixture",
        "clientVersion": "0.1.0",
        "localSchemaVersion": 1,
    }
    response = await client.get("/v1/auth/config")
    expect(response, 200)
    assert response.json()["issuer"] == oidc.ISSUER
    assert set(response.json()) == {
        "issuer",
        "publicClientId",
        "audience",
        "authorizationFlow",
        "pkceMethod",
        "authenticationMode",
        "mfaSupported",
        "registrationSupported",
    }
    assert response.json()["authorizationFlow"] == "authorization_code"
    assert response.json()["authenticationMode"] == "native_credentials"
    assert response.json()["mfaSupported"] is True
    assert response.json()["registrationSupported"] is True
    expect(await client.get("/v1/auth/config?unexpected=fixture"), 422)
    expect(await client.post("/v1/auth/device-tokens", json=registration), 401)
    expect(
        await client.post(
            "/v1/auth/device-tokens",
            json=registration,
            headers={"Authorization": f"Bearer {owner['id_token']}"},
        ),
        401,
    )
    response = await client.post(
        "/v1/auth/device-tokens",
        json=dict(registration, userId="fixture-private-marker"),
        headers={"Authorization": f"Bearer {owner['access_token']}"},
    )
    expect(response, 422)
    assert "fixture-private-marker" not in response.text
    expect(
        await client.post(
            "/v1/auth/device-tokens",
            json=dict(registration, localSchemaVersion=True),
            headers={"Authorization": f"Bearer {owner['access_token']}"},
        ),
        422,
    )

    for field in ("userId", "deviceId", "role", "issuedAt"):
        forged = "fixture-untrusted-identity-" + str(uuid7())
        response = await client.post(
            "/v1/auth/device-tokens",
            json={**registration, field: forged},
            headers={"Authorization": f"Bearer {owner['access_token']}"},
        )
        expect(response, 422)
        assert forged not in response.text

    primary = await issue(client, owner["access_token"])
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(AppUser)) == 1
        assert await db.scalar(select(func.count()).select_from(Device)) == 1
        stored = await db.get(DeviceToken, UUID(primary["tokenId"]))
        secret = base64.urlsafe_b64decode(primary["accessToken"].split(".")[1] + "=")
        assert stored.secret_hash == hashlib.sha256(secret).digest()
        assert len(stored.secret_hash) == 32 and stored.revoked_at is None

    device_id = primary["deviceId"]
    responses = await asyncio.gather(
        *(
            client.post(
                f"/v1/me/devices/{device_id}/rotate-token",
                json={},
                headers=authorization(primary),
            )
            for _ in range(2)
        )
    )
    assert sorted(response.status_code for response in responses) == [201, 401]
    for response in responses:
        expect(response, response.status_code)
    winner = next(
        response.json() for response in responses if response.status_code == 201
    )
    expect(
        await client.post(
            f"/v1/me/devices/{device_id}/rotate-token",
            json={},
            headers=authorization(primary),
        ),
        401,
    )

    primary = winner

    # Force a real CHECK failure after revoking the old credential. Both writes
    # must roll back, so the old credential remains usable.
    with patch.object(
        cases, "issue_token", return_value=(uuid7(), "fixture-not-issued", b"x" * 31)
    ):
        response = await client.post(
            f"/v1/me/devices/{device_id}/rotate-token",
            json={},
            headers=authorization(primary),
        )
        expect(response, 503)
        assert response.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    response = await client.post(
        f"/v1/me/devices/{device_id}/rotate-token",
        json={},
        headers=authorization(primary),
    )
    expect(response, 201)
    primary = response.json()

    async with factory() as db:
        before_users = await db.scalar(select(func.count()).select_from(AppUser))
        before_devices = await db.scalar(select(func.count()).select_from(Device))
    with patch.object(
        cases, "issue_token", return_value=(uuid7(), "fixture-not-issued", b"x" * 31)
    ):
        response = await client.post(
            "/v1/auth/device-tokens",
            json=registration,
            headers={"Authorization": f"Bearer {outsider['access_token']}"},
        )
        expect(response, 503)
    async with factory() as db:
        assert (
            await db.scalar(select(func.count()).select_from(AppUser)) == before_users
        )
        assert (
            await db.scalar(select(func.count()).select_from(Device)) == before_devices
        )

    other_installation = await issue(client, owner["access_token"])
    foreign = await issue(client, assistant["access_token"])
    assert primary["userId"] == other_installation["userId"] != foreign["userId"]
    for target in (other_installation, foreign):
        expect(
            await client.post(
                f"/v1/me/devices/{target['deviceId']}/rotate-token",
                json={},
                headers=authorization(primary),
            ),
            403,
        )
    expect(
        await client.post(
            f"/v1/me/devices/{foreign['deviceId']}/revoke",
            headers=authorization(primary),
        ),
        404,
    )

    target_id = other_installation["deviceId"]
    for _ in range(2):
        response = await client.post(
            f"/v1/me/devices/{target_id}/revoke",
            headers=authorization(primary),
        )
        expect(response, 204)
        assert response.content == b""
    expect(
        await client.post(
            f"/v1/me/devices/{target_id}/rotate-token",
            json={},
            headers=authorization(other_installation),
        ),
        401,
    )

    from sqlalchemy.exc import IntegrityError

    async with factory() as db, db.begin():
        try:
            async with db.begin_nested():
                await db.execute(
                    text("UPDATE nightingale.devices SET status='active' WHERE id=:id"),
                    {"id": UUID(target_id)},
                )
        except IntegrityError as error:
            assert getattr(error.orig, "sqlstate", None) == "23514"
        else:
            raise AssertionError("Revoked installation was restored")

    racing = await issue(client, owner["access_token"])
    response_rotate, response_revoke = await asyncio.gather(
        client.post(
            f"/v1/me/devices/{racing['deviceId']}/rotate-token",
            json={},
            headers=authorization(racing),
        ),
        client.post(
            f"/v1/me/devices/{racing['deviceId']}/revoke",
            headers=authorization(primary),
        ),
    )
    assert response_rotate.status_code in (201, 401)
    expect(response_revoke, 204)
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(DeviceToken)
                .where(
                    DeviceToken.device_id == UUID(racing["deviceId"]),
                    DeviceToken.revoked_at.is_(None),
                )
            )
            == 0
        )

    expect(
        await client.post(
            f"/v1/me/devices/{device_id}/revoke",
            headers=authorization(primary),
        ),
        204,
    )
    expect(
        await client.post(
            f"/v1/me/devices/{device_id}/rotate-token",
            json={},
            headers=authorization(primary),
        ),
        401,
    )

    # Native login probe against live Authentik Flow Executor.
    bad_native = await client.post(
        "/v1/auth/login",
        json={
            "identifier": oidc.FIXTURE_USERS[0]["username"],
            "password": "Wrong-password!",
            **registration,
        },
    )
    expect(bad_native, 401)
    assert bad_native.json()["code"] == "AUTHENTICATION_REQUIRED"

    good_native = await client.post(
        "/v1/auth/login",
        json={
            "identifier": oidc.FIXTURE_USERS[0]["username"],
            "password": oidc.FIXTURE_USERS[0]["password"],
            **registration,
        },
    )
    expect(good_native, 201)
    native_body = good_native.json()
    assert native_body["status"] == "authenticated"
    assert native_body["oidcIssuer"] == oidc.ISSUER
    native_cred = native_body["credential"]
    expect(await client.get("/v1/me", headers=authorization(native_cred)), 200)
    expect(
        await client.post(
            f"/v1/me/devices/{native_cred['deviceId']}/revoke",
            headers=authorization(native_cred),
        ),
        204,
    )

    # Live self-registration probe (validation -> create -> set_password -> login -> 409 dup -> live compensation -> cleanup).
    from src.core.services import authentik

    probe_suffix = uuid7().hex[:8]
    probe_username = f"probe.reg.{probe_suffix}"
    probe_email = f"Probe.Reg.{probe_suffix}@Example.Invalid"
    comp_username = f"probe.comp.{probe_suffix}"
    comp_email = f"Probe.Comp.{probe_suffix}@Example.Invalid"
    probe_usernames = [probe_username, comp_username]
    probe_password = "Probe-Register-Strong-2026!"
    tls = ssl.create_default_context(cafile=str(CERTIFICATE))
    admin_headers = {"Authorization": f"Bearer {REGISTRAR_API_TOKEN}"}
    try:
        expect(
            await client.post(
                "/v1/auth/register?unexpected=fixture",
                json={
                    "fullName": "Probe Query Reject",
                    "email": probe_email,
                    "username": probe_username,
                    "password": probe_password,
                    **registration,
                },
            ),
            422,
        )
        forged_user_id = f"fixture-untrusted-register-{uuid7()}"
        forged_resp = await client.post(
            "/v1/auth/register",
            json={
                "fullName": "Probe Extra Reject",
                "email": probe_email,
                "username": probe_username,
                "password": probe_password,
                "userId": forged_user_id,
                **registration,
            },
        )
        expect(forged_resp, 422)
        assert forged_user_id not in forged_resp.text

        reg_resp = await client.post(
            "/v1/auth/register",
            json={
                "fullName": "Probe Registrar",
                "email": probe_email,
                "username": probe_username,
                "password": probe_password,
                **registration,
            },
        )
        expect(reg_resp, 201)
        reg_body = reg_resp.json()
        assert reg_body["status"] == "authenticated"
        assert reg_body["oidcIssuer"] == oidc.ISSUER
        assert reg_body["credential"]["accessToken"].startswith("ngt_")
        expect(
            await client.get("/v1/me", headers=authorization(reg_body["credential"])),
            200,
        )

        for login_identifier in (probe_email.upper(), probe_username):
            login_resp = await client.post(
                "/v1/auth/login",
                json={
                    "identifier": login_identifier,
                    "password": probe_password,
                    **registration,
                },
            )
            expect(login_resp, 201)
            assert login_resp.json()["oidcSubject"] == reg_body["oidcSubject"]
            login_cred = login_resp.json()["credential"]
            expect(
                await client.post(
                    f"/v1/me/devices/{login_cred['deviceId']}/revoke",
                    headers=authorization(login_cred),
                ),
                204,
            )

        dup_email_resp = await client.post(
            "/v1/auth/register",
            json={
                "fullName": "Probe Duplicate Email",
                "email": probe_email.upper(),
                "username": f"other.{probe_suffix}",
                "password": probe_password,
                **registration,
            },
        )
        expect(dup_email_resp, 409)
        assert dup_email_resp.json()["code"] == "ALREADY_EXISTS"

        dup_user_resp = await client.post(
            "/v1/auth/register",
            json={
                "fullName": "Probe Duplicate User",
                "email": f"other.{probe_suffix}@example.invalid",
                "username": probe_username.upper(),
                "password": probe_password,
                **registration,
            },
        )
        expect(dup_user_resp, 409)
        assert dup_user_resp.json()["code"] == "ALREADY_EXISTS"

        # Live compensation probe: real Authentik create + set_password followed by
        # real PostgreSQL CHECK failure must roll back DB and DELETE user in Authentik.
        async with factory() as db:
            before_users = await db.scalar(select(func.count()).select_from(AppUser))
            before_devices = await db.scalar(select(func.count()).select_from(Device))
        with patch.object(
            cases,
            "issue_token",
            return_value=(uuid7(), "fixture-not-issued", b"x" * 31),
        ):
            comp_resp = await client.post(
                "/v1/auth/register",
                json={
                    "fullName": "Probe Compensation",
                    "email": comp_email,
                    "username": comp_username,
                    "password": probe_password,
                    **registration,
                },
            )
            expect(comp_resp, 503)
            assert comp_resp.json()["code"] == "DEPENDENCY_UNAVAILABLE"
        async with factory() as db:
            assert (
                await db.scalar(select(func.count()).select_from(AppUser))
                == before_users
            )
            assert (
                await db.scalar(select(func.count()).select_from(Device))
                == before_devices
            )
        async with httpx.AsyncClient(
            base_url=oidc.BASE_URL,
            timeout=15,
            trust_env=False,
            verify=tls,
            follow_redirects=False,
        ) as check_client:
            comp_lookup = await check_client.get(
                "/api/v3/core/users/",
                params={"search": comp_username, "page_size": 100},
                headers=admin_headers,
            )
            assert comp_lookup.status_code == 200
            assert not any(
                item.get("username") == comp_username
                for item in comp_lookup.json().get("results", [])
            ), "Compensation DELETE failed to remove user from live Authentik"
    finally:
        async with httpx.AsyncClient(
            base_url=oidc.BASE_URL,
            timeout=15,
            trust_env=False,
            verify=tls,
            follow_redirects=False,
        ) as admin_client:
            for target_username in probe_usernames:
                found = await admin_client.get(
                    "/api/v3/core/users/",
                    params={"search": target_username, "page_size": 100},
                    headers=admin_headers,
                )
                assert found.status_code == 200, (
                    f"Cleanup lookup failed: {found.status_code}"
                )
                for item in found.json().get("results", []):
                    if item.get("username") == target_username:
                        assert await authentik.delete_user(item["pk"]) is True
                after = await admin_client.get(
                    "/api/v3/core/users/",
                    params={"search": target_username, "page_size": 100},
                    headers=admin_headers,
                )
                assert after.status_code == 200
                assert not any(
                    item.get("username") == target_username
                    for item in after.json().get("results", [])
                )


async def main():
    tokens = fixture_tokens()
    try:
        await postgres.prepare_database()
        result = postgres.migrate("upgrade", "head")
        assert result.returncode == 0, "Access migrations failed"
        with TemporaryDirectory(prefix="access-", dir=ROOT / ".tmp") as temporary:
            directory = Path(temporary).resolve()
            assert directory.is_relative_to(ROOT / ".tmp")
            for name in list(os.environ):
                if (
                    name.upper().startswith(("API_", "OIDC_", "DB_", "POOL_"))
                    or name.upper() == "SQLALCHEMY_DATABASE_URI"
                ):
                    del os.environ[name]
            os.environ.update(
                {
                    "API_ENVIRONMENT": "test",
                    "SQLALCHEMY_DATABASE_URI": postgres.database_url(
                        "nightingale_app", postgres.APP_PASSWORD
                    ),
                    **oidc_env(),
                }
            )
            sys.path.insert(0, str(ROOT))
            previous_directory = Path.cwd()
            os.chdir(directory)
            from src.application import app
            from src.core.db.session import async_session_factory, engine

            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app), base_url="http://fixture"
                ) as client:
                    await check_access(client, async_session_factory, tokens)
            finally:
                await engine.dispose()
                os.chdir(previous_directory)
    finally:
        admin = await postgres.connect_admin()
        try:
            assert (
                postgres.DATABASE.startswith("nightingale_test_")
                and len(postgres.DATABASE) == 49
            )
            exists = await admin.fetchval(
                "SELECT EXISTS(SELECT FROM pg_database WHERE datname=$1)",
                postgres.DATABASE,
            )
            if exists:
                await admin.execute(f'DROP DATABASE "{postgres.DATABASE}" WITH (FORCE)')
        finally:
            await admin.close()

    print(
        "Access checks passed: real Authentik and PostgreSQL, native login, native registration, hash-only storage, isolated devices, atomic rotation/revocation, concurrent rotation and rollback."
    )


if __name__ == "__main__":
    asyncio.run(main())
