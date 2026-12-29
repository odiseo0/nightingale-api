import asyncio
import json
import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid7

import asyncpg
import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.core.services.cache.memory import InMemoryCache
from src.settings.oidc_settings import OIDCSettings


def _make_settings(settings_cls, /, **kwargs: object):
    return settings_cls(**kwargs)


ROOT = Path(__file__).resolve().parents[1]
SUPPORT = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))

ISSUER = "https://localhost:19443/application/o/nightingale-test/"
AUTHENTIK_BASE = "https://authentik-server:9443"
API_TOKEN = "fixture-registrar-api-token"


class NativeRegisterHttpTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault(
            "SQLALCHEMY_DATABASE_URI",
            "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
        )
        os.environ.setdefault("API_ENVIRONMENT", "test")

        from src.api.authorization.application import authorization_cases
        from src.application import app
        from src.core.db import get_db
        from src.core.db import session as db_session
        from src.core.services import authentik
        from src.core.services.cache import deps as cache_deps

        cls.authorization_cases = authorization_cases
        cls.app = app
        cls.get_db = staticmethod(get_db)
        cls.db_session = db_session
        cls.authentik = authentik
        cls.cache_deps = cache_deps
        asyncio.run(cls._prepare())

    @classmethod
    async def _prepare(cls):
        await SUPPORT["prepare_database"]()
        result = SUPPORT["migrate"]("upgrade", "head")
        assert result.returncode == 0, result.stderr or result.stdout

    @classmethod
    def tearDownClass(cls):
        async def drop():
            admin = await SUPPORT["connect_admin"]()
            try:
                await admin.execute(
                    f'DROP DATABASE IF EXISTS "{SUPPORT["DATABASE"]}" WITH (FORCE)'
                )
            finally:
                await admin.close()

        asyncio.run(drop())

    async def asyncSetUp(self):
        url = SUPPORT["database_url"]("nightingale_app", SUPPORT["APP_PASSWORD"])
        self.engine = create_async_engine(url)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.admin = await asyncpg.connect(
            host="127.0.0.1",
            port=SUPPORT["PORT"],
            user="nightingale_fixture",
            password="Fixture-postgres-only-2026!",
            database=SUPPORT["DATABASE"],
            timeout=10,
        )
        await self.admin.execute(
            """
            TRUNCATE nightingale.audit_events,
                     nightingale.change_log,
                     nightingale.operation_receipts,
                     nightingale.account_invitations,
                     nightingale.account_device_accesses,
                     nightingale.account_professionals,
                     nightingale.account_memberships,
                     nightingale.account_sync_heads,
                     nightingale.professionals,
                     nightingale.accounts,
                     nightingale.device_tokens,
                     nightingale.devices,
                     nightingale.app_users CASCADE;
            """
        )

        self.settings = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_api_token=API_TOKEN,
            authentik_register_rate_limit=10,
            authentik_register_rate_window_seconds=600,
        )
        self.cache = InMemoryCache()
        self.previous_overrides = dict(self.app.dependency_overrides)

        async def override_get_db():
            async with self.sessions() as db:
                yield db

        self.app.dependency_overrides[self.get_db] = override_get_db

        self.patch_settings = patch.object(
            self.authentik, "oidc_settings", self.settings
        )
        self.patch_auth_settings = patch.object(
            self.authorization_cases, "oidc_settings", self.settings
        )
        self.patch_cache = patch.object(
            self.authentik, "get_cache", return_value=self.cache
        )
        self.patch_deps_cache = patch.object(
            self.cache_deps, "get_cache", return_value=self.cache
        )
        from src.core.db import session as db_session

        self.patch_session_factory = patch.object(
            db_session, "async_session_factory", self.sessions
        )
        self.patch_settings.start()
        self.patch_auth_settings.start()
        self.patch_cache.start()
        self.patch_deps_cache.start()
        self.patch_session_factory.start()
        self._transport_patcher = None

        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://testserver",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        if self._transport_patcher is not None:
            self._transport_patcher.stop()
        self.patch_session_factory.stop()
        self.patch_deps_cache.stop()
        self.patch_cache.stop()
        self.patch_auth_settings.stop()
        self.patch_settings.stop()
        self.app.dependency_overrides.clear()
        self.app.dependency_overrides.update(self.previous_overrides)
        await self.admin.close()
        await self.engine.dispose()

    def _install_authentik_transport(self, handler):
        if self._transport_patcher is not None:
            self._transport_patcher.stop()
            self._transport_patcher = None

        real_client = self.authentik.httpx.AsyncClient

        def build_client(**kwargs):
            kwargs.pop("transport", None)
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        patcher = patch.object(
            self.authentik.httpx, "AsyncClient", side_effect=build_client
        )
        patcher.start()
        self._transport_patcher = patcher

    def _directory_handler(self, *, set_password_status: int = 204):
        state = {"next_pk": 10, "users": [], "deleted": []}

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path == "/api/v3/core/users/":
                term = (request.url.params.get("search") or "").lower()
                matches = [
                    u
                    for u in state["users"]
                    if term in u["email"].lower() or term in u["username"].lower()
                ]
                return httpx.Response(
                    200, json={"results": matches, "pagination": {"next": 0}}
                )
            if request.method == "POST" and path == "/api/v3/core/users/":
                body = json.loads(request.content.decode())
                pk = state["next_pk"]
                state["next_pk"] += 1
                user = {
                    "pk": pk,
                    "uid": f"uid-{pk}",
                    "username": body["username"],
                    "name": body["name"],
                    "email": body["email"],
                    "is_active": body["is_active"],
                }
                state["users"].append(user)
                return httpx.Response(201, json=user)
            if request.method == "POST" and path.endswith("/set_password/"):
                return httpx.Response(set_password_status, json={})
            if request.method == "DELETE" and path.startswith("/api/v3/core/users/"):
                pk = int(path.rstrip("/").split("/")[-1])
                state["deleted"].append(pk)
                state["users"] = [u for u in state["users"] if u["pk"] != pk]
                return httpx.Response(204)
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        return handler, state

    def _payload(self, **overrides):
        base = {
            "fullName": "Dra. Elena Ruiz",
            "email": "Elena.Ruiz@Example.Invalid",
            "username": "Elena.Ruiz",
            "password": "Strong-Password-2026!",
            "deviceName": "Consultorio Desktop",
            "clientVersion": "0.1.0",
            "localSchemaVersion": 1,
        }
        base.update(overrides)
        return base

    async def test_register_success_issues_token_audit_and_authenticates_me(self):
        handler, state = self._directory_handler()
        self._install_authentik_transport(handler)

        response = await self.client.post("/v1/auth/register", json=self._payload())
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        self.assertEqual(UUID(response.headers["x-correlation-id"]).version, 7)

        body = response.json()
        self.assertEqual(body["status"], "authenticated")
        self.assertEqual(body["oidcIssuer"], ISSUER)
        self.assertEqual(body["oidcSubject"], "uid-10")
        self.assertEqual(body["displayName"], "Dra. Elena Ruiz")
        self.assertNotIn("Strong-Password-2026!", response.text)
        self.assertEqual(state["users"][0]["email"], "elena.ruiz@example.invalid")
        self.assertEqual(state["users"][0]["username"], "elena.ruiz")

        cred = body["credential"]
        self.assertEqual(cred["tokenType"], "Bearer")
        self.assertTrue(cred["accessToken"].startswith("ngt_"))

        audit_row = await self.admin.fetchrow(
            "SELECT action, outcome, actor_device_id FROM nightingale.audit_events ORDER BY occurred_at DESC LIMIT 1"
        )
        self.assertIsNotNone(audit_row)
        self.assertEqual(audit_row["action"], "IssueDeviceToken")
        self.assertEqual(audit_row["outcome"], "accepted")
        self.assertEqual(str(audit_row["actor_device_id"]), cred["deviceId"])

        me = await self.client.get(
            "/v1/me", headers={"Authorization": f"Bearer {cred['accessToken']}"}
        )
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["oidcSubject"], "uid-10")

        devices = await self.client.get(
            "/v1/me/devices", headers={"Authorization": f"Bearer {cred['accessToken']}"}
        )
        self.assertEqual(devices.status_code, 200)
        self.assertEqual(devices.json()["total"], 1)

    async def test_register_duplicate_email_and_username_return_409_already_exists(
        self,
    ):
        handler, state = self._directory_handler()
        self._install_authentik_transport(handler)

        first = await self.client.post("/v1/auth/register", json=self._payload())
        self.assertEqual(first.status_code, 201)

        dup_email = await self.client.post(
            "/v1/auth/register",
            json=self._payload(
                email="ELENA.RUIZ@EXAMPLE.INVALID", username="other.user"
            ),
        )
        self.assertEqual(dup_email.status_code, 409)
        self.assertEqual(dup_email.json()["code"], "ALREADY_EXISTS")

        dup_username = await self.client.post(
            "/v1/auth/register",
            json=self._payload(email="other@example.invalid", username="ELENA.RUIZ"),
        )
        self.assertEqual(dup_username.status_code, 409)
        self.assertEqual(dup_username.json()["code"], "ALREADY_EXISTS")

        self.assertEqual(len(state["users"]), 1)
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.app_users"), 1
        )

    async def test_register_invalid_input_and_password_policy_return_422_with_compensation(
        self,
    ):
        secret = "SecretPassword-Never-Leak-2026!"
        handler, state = self._directory_handler(set_password_status=400)
        self._install_authentik_transport(handler)

        for bad in (
            self._payload(userId=str(uuid7())),
            self._payload(email="invalid-email"),
            self._payload(password="        "),
            self._payload(fullName="Dra\nElena"),
        ):
            resp = await self.client.post("/v1/auth/register", json=bad)
            self.assertEqual(resp.status_code, 422)
            self.assertEqual(resp.json()["code"], "VALIDATION_ERROR")
            self.assertNotIn(secret, resp.text)

        policy_fail = await self.client.post(
            "/v1/auth/register", json=self._payload(password=secret)
        )
        self.assertEqual(policy_fail.status_code, 422)
        self.assertEqual(policy_fail.json()["code"], "VALIDATION_ERROR")
        self.assertNotIn(secret, policy_fail.text)
        self.assertEqual(state["deleted"], [10])
        self.assertEqual(state["users"], [])
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.app_users"), 0
        )

    async def test_register_rate_limit_returns_429_connection_limit(self):
        limited = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_api_token=API_TOKEN,
            authentik_register_rate_limit=2,
            authentik_register_rate_window_seconds=600,
        )
        handler, state = self._directory_handler()
        self._install_authentik_transport(handler)

        with (
            patch.object(self.authentik, "oidc_settings", limited),
            patch.object(self.authorization_cases, "oidc_settings", limited),
        ):
            r1 = await self.client.post(
                "/v1/auth/register",
                json=self._payload(email="u1@example.invalid", username="user.one"),
            )
            r2 = await self.client.post(
                "/v1/auth/register",
                json=self._payload(email="u2@example.invalid", username="user.two"),
            )
            r3 = await self.client.post(
                "/v1/auth/register",
                json=self._payload(email="u3@example.invalid", username="user.three"),
            )

        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r3.status_code, 429)
        self.assertEqual(r3.json()["code"], "CONNECTION_LIMIT")
        self.assertEqual(len(state["users"]), 2)

    async def test_register_missing_token_or_authentik_down_returns_503(self):
        no_token = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_api_token=None,
        )
        with (
            patch.object(self.authentik, "oidc_settings", no_token),
            patch.object(self.authorization_cases, "oidc_settings", no_token),
        ):
            resp = await self.client.post("/v1/auth/register", json=self._payload())
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()["code"], "DEPENDENCY_UNAVAILABLE")

        self._install_authentik_transport(
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("down"))
        )
        down = await self.client.post("/v1/auth/register", json=self._payload())
        self.assertEqual(down.status_code, 503)
        self.assertEqual(down.json()["code"], "DEPENDENCY_UNAVAILABLE")

    async def test_register_compensates_authentik_delete_when_db_fails(self):
        handler, state = self._directory_handler()
        self._install_authentik_transport(handler)

        with patch.object(
            self.authorization_cases,
            "issue_token",
            return_value=(uuid7(), "fixture-not-issued", b"x" * 31),
        ):
            resp = await self.client.post("/v1/auth/register", json=self._payload())

        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()["code"], "DEPENDENCY_UNAVAILABLE")
        self.assertEqual(state["deleted"], [10])
        self.assertEqual(state["users"], [])
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.app_users"), 0
        )
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.devices"), 0
        )

    async def test_invitations_include_account_display_name_for_assistant_and_owner(
        self,
    ):
        handler, _ = self._directory_handler()
        self._install_authentik_transport(handler)

        owner_res = await self.client.post(
            "/v1/auth/register",
            json=self._payload(email="owner@example.invalid", username="owner.elena"),
        )
        assistant_res = await self.client.post(
            "/v1/auth/register",
            json=self._payload(
                fullName="Sofía Gómez",
                email="assistant@example.invalid",
                username="sofia.gomez",
            ),
        )
        self.assertEqual(owner_res.status_code, 201)
        self.assertEqual(assistant_res.status_code, 201)

        owner_cred = owner_res.json()["credential"]
        assistant_cred = assistant_res.json()["credential"]
        owner_headers = {"Authorization": f"Bearer {owner_cred['accessToken']}"}
        assistant_headers = {"Authorization": f"Bearer {assistant_cred['accessToken']}"}

        practice = await self.client.post(
            "/v1/accounts",
            headers=owner_headers,
            json={
                "displayName": "Consultorio Dra. Elena",
                "professionalName": "Dra. Elena Ruiz",
                "timeZone": "America/Caracas",
                "locationName": "Centro Médico Norte",
                "locationAddress": "Av. Principal 12",
                "locationState": "Miranda",
                "locationCity": "Caracas",
            },
        )
        self.assertEqual(practice.status_code, 201, practice.text)
        account_id = practice.json()["id"]

        reg_device = await self.client.post(
            f"/v1/accounts/{account_id}/sync/operations",
            headers=owner_headers,
            json={
                "operations": [
                    {
                        "operationId": str(uuid7()),
                        "contractVersion": 1,
                        "entityKey": owner_cred["deviceId"],
                        "action": "RegisterAccountDevice",
                        "expectedVersion": 0,
                        "occurredAtLocal": "2026-12-21T12:00:00Z",
                        "payload": {},
                    }
                ]
            },
        )
        self.assertEqual(reg_device.status_code, 200, reg_device.text)
        self.assertEqual(
            reg_device.json()["results"][0]["status"], "accepted", reg_device.text
        )

        invite = await self.client.post(
            f"/v1/accounts/{account_id}/sync/operations",
            headers=owner_headers,
            json={
                "operations": [
                    {
                        "operationId": str(uuid7()),
                        "contractVersion": 1,
                        "entityKey": str(uuid7()),
                        "action": "CreateInvitation",
                        "expectedVersion": 0,
                        "occurredAtLocal": "2026-12-21T12:01:00Z",
                        "payload": {"inviteeUserId": assistant_cred["userId"]},
                    }
                ]
            },
        )
        self.assertEqual(invite.status_code, 200, invite.text)
        self.assertEqual(invite.json()["results"][0]["status"], "accepted", invite.text)

        own_list = await self.client.get(
            "/v1/me/invitations?status=pending", headers=assistant_headers
        )
        self.assertEqual(own_list.status_code, 200, own_list.text)
        self.assertEqual(own_list.json()["total"], 1)
        self.assertEqual(own_list.json()["items"][0]["accountId"], account_id)
        self.assertEqual(
            own_list.json()["items"][0]["accountDisplayName"], "Consultorio Dra. Elena"
        )

        acct_list = await self.client.get(
            f"/v1/accounts/{account_id}/invitations", headers=owner_headers
        )
        self.assertEqual(acct_list.status_code, 200, acct_list.text)
        self.assertEqual(acct_list.json()["total"], 1)
        self.assertEqual(
            acct_list.json()["items"][0]["accountDisplayName"], "Consultorio Dra. Elena"
        )

    async def test_register_strict_email_and_device_validation(self):
        from pydantic import ValidationError

        from src.api.authorization.domain.authorization import NativeRegisterRequest

        for valid_email in (
            "ana+clinic@example.invalid",
            "dr.elena_1@sub.example.invalid",
        ):
            parsed = NativeRegisterRequest.model_validate(
                self._payload(email=valid_email)
            )
            self.assertEqual(parsed.email, valid_email.lower())

        for bad_overrides in (
            {"email": "user@-example.com"},
            {"email": "user@example-.com"},
            {"email": "user@a.b"},
            {"email": "user@example.123"},
            {"email": f"{'a' * 65}@example.invalid"},
            {"deviceName": "Consultorio\n1"},
            {"deviceName": "x" * 151},
            {"clientVersion": "0.1.0\r"},
            {"clientVersion": "1" * 65},
        ):
            with self.subTest(bad=bad_overrides), self.assertRaises(ValidationError):
                NativeRegisterRequest.model_validate(self._payload(**bad_overrides))

    async def test_register_concurrent_burst_rate_limit_and_retry_after(self):
        limited = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_api_token=API_TOKEN,
            authentik_register_rate_limit=2,
            authentik_register_rate_window_seconds=600,
        )
        handler, state = self._directory_handler()
        self._install_authentik_transport(handler)

        with (
            patch.object(self.authentik, "oidc_settings", limited),
            patch.object(self.authorization_cases, "oidc_settings", limited),
        ):
            responses = await asyncio.gather(
                *(
                    self.client.post(
                        "/v1/auth/register",
                        json=self._payload(
                            email=f"burst{i}@example.invalid",
                            username=f"burst.user.{i}",
                        ),
                    )
                    for i in range(6)
                )
            )

        ok = [r for r in responses if r.status_code == 201]
        throttled = [r for r in responses if r.status_code == 429]
        self.assertEqual(len(ok), 2)
        self.assertEqual(len(throttled), 4)
        self.assertEqual(len(state["users"]), 2)
        for resp in throttled:
            self.assertEqual(resp.json()["code"], "CONNECTION_LIMIT")
            retry_after = resp.headers.get("retry-after")
            self.assertIsNotNone(retry_after)
            self.assertGreaterEqual(int(retry_after), 1)
            self.assertLessEqual(int(retry_after), 600)

    async def test_register_rate_limit_is_isolated_per_client(self):
        from src.api.errors import request_client_key

        limited = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_api_token=API_TOKEN,
            authentik_register_rate_limit=1,
            authentik_register_rate_window_seconds=600,
        )
        handler, state = self._directory_handler()
        self._install_authentik_transport(handler)

        current_client = {"host": "198.51.100.10"}
        self.app.dependency_overrides[request_client_key] = lambda: current_client[
            "host"
        ]
        with (
            patch.object(self.authentik, "oidc_settings", limited),
            patch.object(self.authorization_cases, "oidc_settings", limited),
        ):
            r_a1 = await self.client.post(
                "/v1/auth/register",
                json=self._payload(email="a1@example.invalid", username="client.a1"),
            )
            r_a2 = await self.client.post(
                "/v1/auth/register",
                json=self._payload(email="a2@example.invalid", username="client.a2"),
            )
            current_client["host"] = "198.51.100.20"
            r_b1 = await self.client.post(
                "/v1/auth/register",
                json=self._payload(email="b1@example.invalid", username="client.b1"),
            )

        self.assertEqual(r_a1.status_code, 201)
        self.assertEqual(r_a2.status_code, 429)
        self.assertEqual(r_b1.status_code, 201)
        self.assertEqual(len(state["users"]), 2)

    async def test_cache_increment_memory_and_valkey_semantics(self):
        from src.core.services.cache.valkey import ValkeyCache

        mem = InMemoryCache()
        self.assertEqual(await mem.increment("k1", ttl_seconds=60), 1)
        first_expiry = mem._entries["k1"].expires_at
        self.assertIsNotNone(first_expiry)
        self.assertEqual(await mem.increment("k1", ttl_seconds=300), 2)
        self.assertEqual(mem._entries["k1"].expires_at, first_expiry)

        # Corrupt value resets counter to 1 with fresh TTL.
        await mem.set("k2", "not-a-number", ttl_seconds=10)
        self.assertEqual(await mem.increment("k2", ttl_seconds=45), 1)

        class FakeValkey:
            def __init__(self):
                self.counts: dict[str, int] = {}
                self.ttls: dict[str, int] = {}
                self.expire_calls: list[tuple[str, int]] = []

            async def ping(self) -> bool:
                return True

            async def get(self, key: str):
                return str(self.counts[key]) if key in self.counts else None

            async def getdel(self, key: str):
                return self.counts.pop(key, None)

            async def set(self, key: str, value: str, *, ex: int | None = None) -> bool:
                self.counts[key] = int(value)
                self.ttls[key] = ex if ex is not None else -1
                return True

            async def incr(self, key: str) -> int:
                self.counts[key] = self.counts.get(key, 0) + 1
                self.ttls.setdefault(key, -1)
                return self.counts[key]

            async def ttl(self, key: str) -> int:
                return self.ttls.get(key, -2)

            async def expire(self, key: str, time: int) -> bool:
                self.ttls[key] = time
                self.expire_calls.append((key, time))
                return True

            async def delete(self, *keys: str | bytes) -> int:
                return 0

            async def scan_iter(self, *, match: str, count: int):
                if False:
                    yield ""

            async def aclose(self) -> None:
                pass

        fake = FakeValkey()
        vk = ValkeyCache(fake, key_prefix="test:")
        self.assertEqual(await vk.increment("rl:1", ttl_seconds=120), 1)
        self.assertEqual(fake.expire_calls, [("test:rl:1", 120)])

        # Normal second increment keeps existing TTL without re-calling expire.
        self.assertEqual(await vk.increment("rl:1", ttl_seconds=120), 2)
        self.assertEqual(len(fake.expire_calls), 1)

        # Simulate a key that survived without TTL (prior expire missed) -> recovers TTL.
        fake.ttls["test:rl:1"] = -1
        self.assertEqual(await vk.increment("rl:1", ttl_seconds=90), 3)
        self.assertEqual(fake.expire_calls[-1], ("test:rl:1", 90))


if __name__ == "__main__":
    unittest.main()
