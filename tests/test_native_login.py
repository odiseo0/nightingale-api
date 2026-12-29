import asyncio
import json
import os
import runpy
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid7

import asyncpg
import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.core.services.cache.memory import InMemoryCache
from src.settings.oidc_settings import OIDCSettings


def _make_settings(settings_cls, /, **kwargs: object):
    return settings_cls(**kwargs)


ROOT = Path(__file__).resolve().parents[1]
SUPPORT = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))

ISSUER = "https://127.0.0.1:19443/application/o/nightingale-desktop/"
AUTHENTIK_BASE = "https://authentik-server:9443"


class NativeLoginHttpTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault(
            "SQLALCHEMY_DATABASE_URI",
            "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
        )
        os.environ.setdefault("API_ENVIRONMENT", "test")

        from http.cookies import SimpleCookie

        from src.api.authorization.application import authorization_cases
        from src.application import app
        from src.core.db import get_db
        from src.core.db import session as db_session
        from src.core.services import authentik
        from src.core.services.cache import deps as cache_deps

        cls.SimpleCookie = SimpleCookie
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
                     nightingale.device_tokens,
                     nightingale.devices,
                     nightingale.platform_operator_credentials,
                     nightingale.platform_operators,
                     nightingale.app_users CASCADE;
            """
        )

        self.settings = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_flow_slug="default-authentication-flow",
            authentik_mfa_ttl_seconds=300,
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
            self.authentik.httpx,
            "AsyncClient",
            side_effect=build_client,
        )
        patcher.start()
        self._transport_patcher = patcher

    def _flow_handler(
        self,
        *,
        uid: str = "uid-owner-1",
        name: str = "Fixture Owner",
        expected_identifier: str = "fixture-owner",
        expected_password: str = "Correct-horse-battery-2026!",
        require_mfa: bool = False,
        expected_code: str = "654321",
        user_active_in_authentik: bool = True,
    ):
        def parse_cookies(request: httpx.Request) -> dict[str, str]:
            jar = self.SimpleCookie()
            raw = request.headers.get("cookie")
            if raw:
                jar.load(raw)
            return {name: morsel.value for name, morsel in jar.items()}

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            cookies = parse_cookies(request)
            if request.method == "GET" and path.endswith(
                "/default-authentication-flow/"
            ):
                if cookies.get("authentik_session") == f"sess-{uid}":
                    return httpx.Response(
                        200,
                        json={
                            "component": "xak-flow-redirect",
                            "final_redirect": True,
                            "to": "/",
                        },
                    )
                if cookies.get("authentik_stage") == "password":
                    return httpx.Response(200, json={"component": "ak-stage-password"})
                if cookies.get("authentik_stage") == "mfa":
                    return httpx.Response(
                        200,
                        json={
                            "component": "ak-stage-authenticator-validate",
                            "device_challenges": [{"device_class": "totp"}],
                        },
                    )
                return httpx.Response(
                    200,
                    json={"component": "ak-stage-identification"},
                    headers=[("Set-Cookie", "authentik_csrf=csrf-tok; Path=/")],
                )

            if request.method == "POST" and path.endswith(
                "/default-authentication-flow/"
            ):
                body = json.loads(request.content.decode())
                component = body.get("component")
                if component == "ak-stage-identification":
                    return httpx.Response(
                        302,
                        headers=[
                            (
                                "Location",
                                "/api/v3/flows/executor/default-authentication-flow/?query=",
                            ),
                            ("Set-Cookie", "authentik_stage=password; Path=/"),
                            (
                                "Set-Cookie",
                                f"authentik_ident={body.get('uid_field')}; Path=/",
                            ),
                        ],
                    )
                if component == "ak-stage-password":
                    ident = cookies.get("authentik_ident")
                    if (
                        ident != expected_identifier
                        or body.get("password") != expected_password
                    ):
                        return httpx.Response(
                            200,
                            json={
                                "component": "ak-stage-password",
                                "response_errors": {
                                    "non_field_errors": [{"string": "Invalid password"}]
                                },
                            },
                        )
                    if require_mfa:
                        return httpx.Response(
                            302,
                            headers=[
                                (
                                    "Location",
                                    "/api/v3/flows/executor/default-authentication-flow/?query=",
                                ),
                                ("Set-Cookie", "authentik_stage=mfa; Path=/"),
                            ],
                        )
                    return httpx.Response(
                        302,
                        headers=[
                            (
                                "Location",
                                "/api/v3/flows/executor/default-authentication-flow/?query=",
                            ),
                            ("Set-Cookie", f"authentik_session=sess-{uid}; Path=/"),
                        ],
                    )
                if component == "ak-stage-authenticator-validate":
                    if body.get("code") != expected_code:
                        return httpx.Response(
                            200,
                            json={
                                "component": "ak-stage-authenticator-validate",
                                "response_errors": {
                                    "code": [{"string": "Invalid code"}]
                                },
                            },
                        )
                    return httpx.Response(
                        302,
                        headers=[
                            (
                                "Location",
                                "/api/v3/flows/executor/default-authentication-flow/?query=",
                            ),
                            ("Set-Cookie", f"authentik_session=sess-{uid}; Path=/"),
                        ],
                    )

            if request.method == "GET" and path.endswith("/default-invalidation-flow/"):
                return httpx.Response(
                    200,
                    json={
                        "component": "xak-flow-redirect",
                        "final_redirect": True,
                        "to": "/",
                    },
                )

            if request.method == "GET" and path == "/api/v3/core/users/me/":
                return httpx.Response(
                    200,
                    json={
                        "user": {
                            "uid": uid,
                            "username": expected_identifier,
                            "name": name,
                            "is_active": user_active_in_authentik,
                        }
                    },
                )

            return httpx.Response(500)

        return handler

    async def test_auth_config_reports_native_credentials_and_mfa_support(self):
        response = await self.client.get("/v1/auth/config")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["issuer"], ISSUER)
        self.assertEqual(body["authenticationMode"], "native_credentials")
        self.assertIs(body["mfaSupported"], True)
        self.assertIs(body["registrationSupported"], False)

        with_token = _make_settings(
            OIDCSettings,
            _env_file=None,
            issuer=ISSUER,
            jwks_uri=f"{ISSUER}jwks/",
            authentik_base_url=AUTHENTIK_BASE,
            authentik_api_token="fixture-secret-config-token",
        )
        with patch.object(self.authorization_cases, "oidc_settings", with_token):
            enabled = await self.client.get("/v1/auth/config")
        self.assertEqual(enabled.status_code, 200)
        self.assertIs(enabled.json()["registrationSupported"], True)
        self.assertNotIn("fixture-secret-config-token", enabled.text)

    async def test_direct_login_issues_device_token_audit_and_authenticates_me(self):
        self._install_authentik_transport(self._flow_handler())

        response = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
                "deviceName": "Consultorio Desktop",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        body = response.json()
        self.assertEqual(body["status"], "authenticated")
        self.assertEqual(body["oidcIssuer"], ISSUER)
        self.assertEqual(body["oidcSubject"], "uid-owner-1")
        self.assertEqual(body["displayName"], "Fixture Owner")
        credential = body["credential"]
        self.assertEqual(credential["tokenType"], "Bearer")
        self.assertTrue(credential["accessToken"].startswith("ngt_"))

        # Verify ControlAudit record persisted atomically.
        audit_row = await self.admin.fetchrow(
            "SELECT action, outcome, actor_device_id FROM nightingale.audit_events ORDER BY occurred_at DESC LIMIT 1"
        )
        self.assertIsNotNone(audit_row)
        self.assertEqual(audit_row["action"], "IssueDeviceToken")
        self.assertEqual(audit_row["outcome"], "accepted")
        self.assertEqual(str(audit_row["actor_device_id"]), credential["deviceId"])

        # Issued opaque device token authenticates /v1/me and /v1/me/devices immediately.
        headers = {"Authorization": f"Bearer {credential['accessToken']}"}
        me = await self.client.get("/v1/me", headers=headers)
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["oidcSubject"], "uid-owner-1")

        devices = await self.client.get("/v1/me/devices", headers=headers)
        self.assertEqual(devices.status_code, 200, devices.text)
        self.assertEqual(devices.json()["total"], 1)

    async def test_uniform_401_for_bad_password_unknown_user_and_disabled_authentik_user(
        self,
    ):
        self._install_authentik_transport(
            self._flow_handler(user_active_in_authentik=False)
        )
        scenarios = [
            ("wrong-password", "fixture-owner", "Wrong-password!"),
            ("unknown-user", "nonexistent-user", "Correct-horse-battery-2026!"),
            ("disabled-in-authentik", "fixture-owner", "Correct-horse-battery-2026!"),
        ]
        for label, identifier, secret in scenarios:
            with self.subTest(scenario=label):
                resp = await self.client.post(
                    "/v1/auth/login",
                    json={
                        "identifier": identifier,
                        "password": secret,
                        "deviceName": "PC",
                        "clientVersion": "0.1.0",
                        "localSchemaVersion": 1,
                    },
                )
                self.assertEqual(resp.status_code, 401)
                self.assertEqual(resp.json()["code"], "AUTHENTICATION_REQUIRED")
                self.assertNotIn(secret, resp.text)

    async def test_inactive_local_app_user_returns_403_without_creating_device(self):
        await self.admin.execute(
            """
            INSERT INTO nightingale.app_users
                (id, oidc_issuer, oidc_subject, display_name, status, created_at, updated_at, version)
            VALUES ($1, $2, $3, 'Disabled Local', 'inactive', now(), now(), 1)
            """,
            uuid7(),
            ISSUER,
            "uid-inactive-1",
        )
        self._install_authentik_transport(self._flow_handler(uid="uid-inactive-1"))

        resp = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
                "deviceName": "PC",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["code"], "PERMISSION_DENIED")
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.devices"), 0
        )

    async def test_mfa_flow_202_to_201_single_use_and_expiry(self):
        self._install_authentik_transport(self._flow_handler(require_mfa=True))

        step1 = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
                "deviceName": "Consultorio Mac",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(step1.status_code, 202, step1.text)
        pending = step1.json()
        self.assertEqual(pending["status"], "mfa_required")
        self.assertEqual(pending["methods"], ["totp"])
        self.assertTrue(pending["expiresAt"].endswith("Z"))
        challenge_id = pending["challengeId"]

        step2 = await self.client.post(
            "/v1/auth/login/mfa",
            json={"challengeId": challenge_id, "code": "654321"},
        )
        self.assertEqual(step2.status_code, 201, step2.text)
        auth_body = step2.json()
        self.assertEqual(auth_body["status"], "authenticated")
        self.assertEqual(auth_body["oidcSubject"], "uid-owner-1")
        token = auth_body["credential"]["accessToken"]
        self.assertTrue(token.startswith("ngt_"))

        # Challenge replay must fail with 401.
        replay = await self.client.post(
            "/v1/auth/login/mfa",
            json={"challengeId": challenge_id, "code": "654321"},
        )
        self.assertEqual(replay.status_code, 401)
        self.assertEqual(replay.json()["code"], "AUTHENTICATION_REQUIRED")

        # Issued token works on /v1/me.
        me = await self.client.get(
            "/v1/me", headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(me.status_code, 200)

        # Expired challenge returns 401.
        expired_id = "expired-chal-1"
        await self.cache.set(
            f"auth:mfa:device:{expired_id}",
            json.dumps(
                {
                    "target_kind": "device",
                    "flow_slug": "default-authentication-flow",
                    "cookies": {},
                    "metadata": {
                        "device_name": "PC",
                        "client_version": "0.1.0",
                        "local_schema_version": 1,
                    },
                    "expires_at": (
                        datetime.now(UTC) - timedelta(seconds=5)
                    ).isoformat(),
                }
            ),
            ttl_seconds=60,
        )
        expired = await self.client.post(
            "/v1/auth/login/mfa",
            json={"challengeId": expired_id, "code": "654321"},
        )
        self.assertEqual(expired.status_code, 401)
        self.assertEqual(expired.json()["code"], "AUTHENTICATION_REQUIRED")

    async def test_authentik_unavailable_returns_503_with_zero_partial_db_rows(self):
        def failing_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("authentik offline")

        self._install_authentik_transport(failing_handler)

        resp = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
                "deviceName": "PC",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()["code"], "DEPENDENCY_UNAVAILABLE")
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.app_users"), 0
        )
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.devices"), 0
        )
        self.assertEqual(
            await self.admin.fetchval("SELECT count(*) FROM nightingale.device_tokens"),
            0,
        )

    async def test_operator_native_login_mfa_and_strict_cross_target_isolation(self):
        op_id = uuid7()
        await self.admin.execute(
            """
            INSERT INTO nightingale.platform_operators
                (id, oidc_issuer, oidc_subject, display_name, actions, status, version)
            VALUES ($1, $2, $3, 'Fixture Operator', ARRAY['operators', 'review'], 'active', 1)
            """,
            op_id,
            ISSUER,
            "uid-operator-1",
        )

        # Direct operator login (no MFA).
        self._install_authentik_transport(
            self._flow_handler(
                uid="uid-operator-1",
                name="Fixture Operator",
                expected_identifier="fixture-operator",
                require_mfa=False,
            )
        )
        direct = await self.client.post(
            "/v1/operator/login",
            json={
                "identifier": "fixture-operator",
                "password": "Correct-horse-battery-2026!",
            },
        )
        self.assertEqual(direct.status_code, 201, direct.text)
        self.assertEqual(direct.headers.get("Cache-Control"), "no-store")
        direct_body = direct.json()
        self.assertEqual(direct_body["status"], "authenticated")
        self.assertEqual(direct_body["credential"]["operatorId"], str(op_id))
        op_token = direct_body["credential"]["accessToken"]
        self.assertTrue(op_token.startswith("ngt_"))

        # Operator credential works on operator endpoints...
        op_list = await self.client.get(
            "/v1/operator/operators",
            headers={"Authorization": f"Bearer {op_token}"},
        )
        self.assertEqual(op_list.status_code, 200, op_list.text)

        # ...and NEVER works on staff endpoints (D23 strict isolation).
        staff_me = await self.client.get(
            "/v1/me",
            headers={"Authorization": f"Bearer {op_token}"},
        )
        self.assertEqual(staff_me.status_code, 401)
        self.assertEqual(staff_me.json()["code"], "AUTHENTICATION_REQUIRED")

        # Operator MFA flow + cross-target isolation against device MFA endpoint.
        self._install_authentik_transport(
            self._flow_handler(
                uid="uid-operator-1",
                name="Fixture Operator",
                expected_identifier="fixture-operator",
                require_mfa=True,
            )
        )
        op_mfa_step1 = await self.client.post(
            "/v1/operator/login",
            json={
                "identifier": "fixture-operator",
                "password": "Correct-horse-battery-2026!",
            },
        )
        self.assertEqual(op_mfa_step1.status_code, 202, op_mfa_step1.text)
        op_challenge = op_mfa_step1.json()["challengeId"]

        # Submitting an operator challengeId to /v1/auth/login/mfa must fail 401.
        cross_to_device = await self.client.post(
            "/v1/auth/login/mfa",
            json={"challengeId": op_challenge, "code": "654321"},
        )
        self.assertEqual(cross_to_device.status_code, 401)
        self.assertEqual(cross_to_device.json()["code"], "AUTHENTICATION_REQUIRED")

        # Operator challenge remains usable by /v1/operator/login/mfa.
        op_mfa_step2 = await self.client.post(
            "/v1/operator/login/mfa",
            json={"challengeId": op_challenge, "code": "654321"},
        )
        self.assertEqual(op_mfa_step2.status_code, 201, op_mfa_step2.text)

        # Conversely, a device challengeId must fail 401 on /v1/operator/login/mfa.
        self._install_authentik_transport(
            self._flow_handler(
                uid="uid-owner-1",
                name="Fixture Owner",
                expected_identifier="fixture-owner",
                require_mfa=True,
            )
        )
        dev_mfa_step1 = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
                "deviceName": "PC",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(dev_mfa_step1.status_code, 202)
        cross_to_operator = await self.client.post(
            "/v1/operator/login/mfa",
            json={"challengeId": dev_mfa_step1.json()["challengeId"], "code": "654321"},
        )
        self.assertEqual(cross_to_operator.status_code, 401)

        # Unregistered operator returns 404.
        self._install_authentik_transport(
            self._flow_handler(
                uid="uid-unknown-op",
                expected_identifier="fixture-owner",
                require_mfa=False,
            )
        )
        not_registered = await self.client.post(
            "/v1/operator/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
            },
        )
        self.assertEqual(not_registered.status_code, 404)
        self.assertEqual(not_registered.json()["code"], "NOT_FOUND")

        # Revoked operator returns 401.
        await self.admin.execute(
            "UPDATE nightingale.platform_operators SET status = 'revoked' WHERE id = $1",
            op_id,
        )
        self._install_authentik_transport(
            self._flow_handler(
                uid="uid-operator-1",
                expected_identifier="fixture-operator",
                require_mfa=False,
            )
        )
        revoked_resp = await self.client.post(
            "/v1/operator/login",
            json={
                "identifier": "fixture-operator",
                "password": "Correct-horse-battery-2026!",
            },
        )
        self.assertEqual(revoked_resp.status_code, 401)
        self.assertEqual(revoked_resp.json()["code"], "AUTHENTICATION_REQUIRED")

        # Operator Authentik outage returns 503 DEPENDENCY_UNAVAILABLE.
        def op_unavailable(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("authentik offline")

        self._install_authentik_transport(op_unavailable)
        op_down = await self.client.post(
            "/v1/operator/login",
            json={
                "identifier": "fixture-operator",
                "password": "Correct-horse-battery-2026!",
            },
        )
        self.assertEqual(op_down.status_code, 503)
        self.assertEqual(op_down.json()["code"], "DEPENDENCY_UNAVAILABLE")

    async def test_existing_app_user_display_name_and_input_bounds(self):
        await self.admin.execute(
            """
            INSERT INTO nightingale.app_users
                (id, oidc_issuer, oidc_subject, display_name, status, created_at, updated_at, version)
            VALUES ($1, $2, $3, 'Dra. Custom Local', 'active', now(), now(), 1)
            """,
            uuid7(),
            ISSUER,
            "uid-custom-name",
        )
        self._install_authentik_transport(
            self._flow_handler(uid="uid-custom-name", name="Authentik Name Ignored")
        )
        resp = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "Correct-horse-battery-2026!",
                "deviceName": "PC",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        body = resp.json()
        self.assertEqual(body["displayName"], "Dra. Custom Local")
        me = await self.client.get(
            "/v1/me",
            headers={"Authorization": f"Bearer {body['credential']['accessToken']}"},
        )
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["displayName"], body["displayName"])

        oversized = await self.client.post(
            "/v1/auth/login",
            json={
                "identifier": "fixture-owner",
                "password": "p" * 1025,
                "deviceName": "PC",
                "clientVersion": "0.1.0",
                "localSchemaVersion": 1,
            },
        )
        self.assertEqual(oversized.status_code, 422)
        self.assertEqual(oversized.json()["code"], "VALIDATION_ERROR")


if __name__ == "__main__":
    unittest.main()
