import asyncio
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from src.core import Err, Ok
from src.core.services.cache.memory import InMemoryCache


class AuthentikFlowExecutorTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = TemporaryDirectory()
        cls.previous_directory = Path.cwd()
        os.chdir(cls.directory.name)
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith(("API_", "OIDC_"))
        }
        cls.environment = patch.dict(os.environ, environment, clear=True)
        cls.environment.start()

        from src.core.services import authentik
        from src.settings.oidc_settings import OIDCSettings

        cls.authentik = authentik
        cls.Settings = OIDCSettings

    @classmethod
    def tearDownClass(cls):
        cls.environment.stop()
        os.chdir(cls.previous_directory)
        cls.directory.cleanup()

    def setUp(self):
        self.settings = self.Settings(
            _env_file=None,
            issuer="https://127.0.0.1:19443/application/o/nightingale-test/",
            authentik_base_url="https://authentik-server:9443",
            authentik_flow_slug="default-authentication-flow",
            authentik_mfa_ttl_seconds=300,
        )
        self.patch_settings = patch.object(self.authentik, "oidc_settings", self.settings)
        self.patch_settings.start()
        self.addCleanup(self.patch_settings.stop)
        self.cache = InMemoryCache()
        self.requests: list[tuple[str, str, str | None]] = []
        self._transport_patcher = None

    def _install_transport(self, handler):
        if self._transport_patcher is not None:
            self._transport_patcher.stop()
            self._transport_patcher = None

        client_type = self.authentik.httpx.AsyncClient
        patcher = patch.object(
            self.authentik.httpx,
            "AsyncClient",
            side_effect=lambda **kwargs: client_type(
                transport=httpx.MockTransport(handler), **kwargs
            ),
        )
        patcher.start()
        self._transport_patcher = patcher
        self.addCleanup(patcher.stop)

    async def test_direct_login_follows_same_origin_redirects_and_invalidates_session(self):
        step = {"count": 0}

        def stateful_handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(
                (request.method, request.url.path, request.headers.get("X-CSRFToken"))
            )
            path = request.url.path
            if request.method == "GET" and path.endswith("/default-authentication-flow/"):
                step["count"] += 1
                if step["count"] == 1:
                    return httpx.Response(
                        200,
                        json={"component": "ak-stage-identification"},
                        headers={"Set-Cookie": "authentik_csrf=csrf-123; Path=/"},
                    )
                return httpx.Response(200, json={"component": "ak-stage-password"})
            if request.method == "POST" and path.endswith("/default-authentication-flow/"):
                body = json.loads(request.content.decode())
                self.assertEqual(request.headers.get("X-CSRFToken"), "csrf-123")
                if body["component"] == "ak-stage-identification":
                    return httpx.Response(
                        302,
                        headers={
                            "Location": "/api/v3/flows/executor/default-authentication-flow/?query=",
                            "Set-Cookie": "authentik_session=sess-1; Path=/",
                        },
                    )
                if body["component"] == "ak-stage-password":
                    return httpx.Response(
                        200,
                        json={"component": "xak-flow-redirect", "final_redirect": True, "to": "/"},
                    )
            if path == "/api/v3/core/users/me/":
                return httpx.Response(
                    200,
                    json={
                        "user": {
                            "uid": "authentik-uid-1",
                            "username": "fixture-owner",
                            "name": "Fixture Owner",
                            "is_active": True,
                        }
                    },
                )
            if path.endswith("/default-invalidation-flow/"):
                return httpx.Response(
                    200,
                    json={"component": "xak-flow-redirect", "final_redirect": True, "to": "/"},
                )
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(stateful_handler)
        result = await self.authentik.authenticate_credentials(
            identifier="fixture-owner",
            password="Fixture-only-2026!",
            target_kind="device",
            metadata={"device_name": "Consultorio 1"},
            cache=self.cache,
        )

        self.assertEqual(
            result,
            Ok(
                self.authentik.AuthentikAuthenticated(
                    issuer=self.settings.issuer,
                    subject="authentik-uid-1",
                    display_name="Fixture Owner",
                )
            ),
        )
        self.assertTrue(
            any(path.endswith("/default-invalidation-flow/") for _, path, _ in self.requests)
        )

    async def test_invalid_password_unknown_user_and_inactive_user_return_uniform_error(self):
        secret = "SecretPassword-Never-Leak-2026!"
        self.assertEqual(
            await self.authentik.authenticate_credentials(
                identifier="   ",
                password=secret,
                target_kind="device",
                metadata={},
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.INVALID_CREDENTIALS),
        )

        def bad_password_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(200, json={"component": "ak-stage-identification"})
            body = json.loads(request.content.decode())
            if body["component"] == "ak-stage-identification":
                return httpx.Response(200, json={"component": "ak-stage-password"})
            return httpx.Response(
                200,
                json={
                    "component": "ak-stage-password",
                    "response_errors": {"password": [{"string": "Invalid password"}]},
                },
            )

        self._install_transport(bad_password_handler)
        self.assertEqual(
            await self.authentik.authenticate_credentials(
                identifier="fixture-owner",
                password=secret,
                target_kind="device",
                metadata={},
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.INVALID_CREDENTIALS),
        )

        def inactive_user_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path.endswith("/default-authentication-flow/"):
                return httpx.Response(200, json={"component": "ak-stage-identification"})
            if request.method == "POST":
                body = json.loads(request.content.decode())
                if body["component"] == "ak-stage-identification":
                    return httpx.Response(200, json={"component": "ak-stage-password"})
                return httpx.Response(
                    200,
                    json={"component": "xak-flow-redirect", "final_redirect": True},
                )
            if path == "/api/v3/core/users/me/":
                return httpx.Response(
                    200,
                    json={"user": {"uid": "u-inactive", "is_active": False}},
                )
            return httpx.Response(200, json={})

        self._install_transport(inactive_user_handler)
        self.assertEqual(
            await self.authentik.authenticate_credentials(
                identifier="fixture-owner",
                password=secret,
                target_kind="device",
                metadata={},
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.INVALID_CREDENTIALS),
        )

    async def test_mfa_challenge_hides_password_enforces_target_and_is_single_use(self):
        secret = "SuperSecret-Mfa-Password!"

        def mfa_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path.endswith("/default-authentication-flow/"):
                return httpx.Response(
                    200,
                    json={"component": "ak-stage-identification"},
                    headers={"Set-Cookie": "authentik_csrf=csrf-mfa; Path=/"},
                )
            if request.method == "POST":
                body = json.loads(request.content.decode())
                if body["component"] == "ak-stage-identification":
                    return httpx.Response(200, json={"component": "ak-stage-password"})
                if body["component"] == "ak-stage-password":
                    return httpx.Response(
                        200,
                        json={
                            "component": "ak-stage-authenticator-validate",
                            "device_challenges": [{"device_class": "totp"}],
                        },
                        headers={"Set-Cookie": "authentik_session=mfa-sess; Path=/"},
                    )
                if body["component"] == "ak-stage-authenticator-validate":
                    self.assertEqual(body["code"], "123456")
                    return httpx.Response(
                        200,
                        json={"component": "xak-flow-redirect", "final_redirect": True},
                    )
            if path == "/api/v3/core/users/me/":
                return httpx.Response(
                    200,
                    json={
                        "user": {
                            "uid": "authentik-mfa-uid",
                            "username": "fixture-owner",
                            "name": "Fixture Owner",
                            "is_active": True,
                        }
                    },
                )
            if path.endswith("/default-invalidation-flow/"):
                return httpx.Response(
                    200, json={"component": "xak-flow-redirect", "final_redirect": True}
                )
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(mfa_handler)
        pending = await self.authentik.authenticate_credentials(
            identifier="fixture-owner",
            password=secret,
            target_kind="device",
            metadata={"device_name": "Consultorio", "local_schema_version": 1},
            cache=self.cache,
        )
        self.assertIsInstance(pending, Ok)
        outcome = pending.value
        self.assertIsInstance(outcome, self.authentik.AuthentikMfaPending)
        self.assertEqual(outcome.methods, ("totp",))

        cached_raw = await self.cache.get(f"auth:mfa:device:{outcome.challenge_id}")
        self.assertIsNotNone(cached_raw)
        self.assertNotIn(secret, cached_raw or "")
        self.assertNotIn("fixture-owner", cached_raw or "")

        # Cross-target isolation: operator endpoint cannot consume a device challenge.
        self.assertEqual(
            await self.authentik.complete_mfa(
                challenge_id=outcome.challenge_id,
                code="123456",
                expected_target_kind="operator",
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.INVALID_CREDENTIALS),
        )

        # Concurrent attempts with the same challenge_id allow exactly one completion.
        first, second = await asyncio.gather(
            self.authentik.complete_mfa(
                challenge_id=outcome.challenge_id,
                code="123456",
                expected_target_kind="device",
                cache=self.cache,
            ),
            self.authentik.complete_mfa(
                challenge_id=outcome.challenge_id,
                code="123456",
                expected_target_kind="device",
                cache=self.cache,
            ),
        )
        ok_results = [r for r in (first, second) if isinstance(r, Ok)]
        err_results = [r for r in (first, second) if isinstance(r, Err)]
        self.assertEqual(len(ok_results), 1)
        self.assertEqual(err_results, [Err(self.authentik.AuthentikError.INVALID_CREDENTIALS)])
        identity, metadata = ok_results[0].value
        self.assertEqual(identity.subject, "authentik-mfa-uid")
        self.assertEqual(metadata["device_name"], "Consultorio")

        # Single-use replay is rejected.
        self.assertEqual(
            await self.authentik.complete_mfa(
                challenge_id=outcome.challenge_id,
                code="123456",
                expected_target_kind="device",
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.INVALID_CREDENTIALS),
        )

    async def test_off_origin_redirect_and_network_failure_return_unavailable(self):
        def off_origin_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(200, json={"component": "ak-stage-identification"})
            return httpx.Response(
                302, headers={"Location": "https://evil.example.invalid/steal"}
            )

        self._install_transport(off_origin_handler)
        self.assertEqual(
            await self.authentik.authenticate_credentials(
                identifier="fixture-owner",
                password="Fixture-only-2026!",
                target_kind="device",
                metadata={},
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.UNAVAILABLE),
        )

        def network_fail(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("authentik unreachable")

        self._install_transport(network_fail)
        self.assertEqual(
            await self.authentik.authenticate_credentials(
                identifier="fixture-owner",
                password="Fixture-only-2026!",
                target_kind="device",
                metadata={},
                cache=self.cache,
            ),
            Err(self.authentik.AuthentikError.UNAVAILABLE),
        )

    async def test_embedded_password_fields_and_non_oserror_cache_failure(self):
        def embedded_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path.endswith("/default-authentication-flow/"):
                return httpx.Response(
                    200,
                    json={
                        "component": "ak-stage-identification",
                        "password_fields": True,
                    },
                    headers={"Set-Cookie": "authentik_csrf=csrf-emb; Path=/"},
                )
            if request.method == "POST" and path.endswith("/default-authentication-flow/"):
                body = json.loads(request.content.decode())
                self.assertEqual(body["component"], "ak-stage-identification")
                self.assertEqual(body["uid_field"], "fixture-owner")
                self.assertEqual(body["password"], "Fixture-only-2026!")
                return httpx.Response(
                    200,
                    json={
                        "component": "ak-stage-authenticator-validate",
                        "device_challenges": [{"device_class": "totp"}],
                    },
                )
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        class BrokenCache(InMemoryCache):
            async def set(self, key: str, value: str, *, ttl_seconds: int | None = None) -> None:
                raise RuntimeError("valkey connection lost")

            async def pop(self, key: str) -> str | None:
                raise RuntimeError("valkey connection lost")

        self._install_transport(embedded_handler)
        broken = BrokenCache()
        self.assertEqual(
            await self.authentik.authenticate_credentials(
                identifier="fixture-owner",
                password="Fixture-only-2026!",
                target_kind="device",
                metadata={},
                cache=broken,
            ),
            Err(self.authentik.AuthentikError.UNAVAILABLE),
        )
        self.assertEqual(
            await self.authentik.complete_mfa(
                challenge_id="chal-any",
                code="123456",
                expected_target_kind="device",
                cache=broken,
            ),
            Err(self.authentik.AuthentikError.UNAVAILABLE),
        )

        # Normal cache succeeds through embedded password_fields into MFA pending.
        res = await self.authentik.authenticate_credentials(
            identifier="fixture-owner",
            password="Fixture-only-2026!",
            target_kind="device",
            metadata={},
            cache=self.cache,
        )
        self.assertIsInstance(res, Ok)
        self.assertIsInstance(res.value, self.authentik.AuthentikMfaPending)

    async def test_authentik_base_url_alone_acts_as_issuer_without_oidc_provider(self):
        base_only = self.Settings(
            _env_file=None,
            authentik_base_url="https://auth.example.invalid/",
            authentik_flow_slug="default-authentication-flow",
        )
        self.assertIsNone(base_only.issuer)
        self.assertIsNone(base_only.jwks_uri)
        self.assertEqual(base_only.effective_issuer, "https://auth.example.invalid")

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/api/v3/flows/executor/default-authentication-flow/" and request.method == "GET":
                return httpx.Response(
                    200,
                    json={"component": "ak-stage-identification", "password_fields": True},
                )
            if path == "/api/v3/flows/executor/default-authentication-flow/" and request.method == "POST":
                return httpx.Response(
                    200,
                    json={"component": "xak-flow-redirect", "final_redirect": True},
                )
            if path == "/api/v3/core/users/me/":
                return httpx.Response(
                    200,
                    json={"user": {"uid": "uid-base-only", "is_active": True, "name": "Dra. Ana"}},
                )
            if path == "/api/v3/flows/executor/default-invalidation-flow/":
                return httpx.Response(200, json={"component": "xak-flow-redirect"})
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(handler)
        with patch.object(self.authentik, "oidc_settings", base_only):
            res = await self.authentik.authenticate_credentials(
                identifier="ana@example.invalid",
                password="Fixture-only-2026!",
                target_kind="device",
                metadata={},
                cache=self.cache,
            )

        self.assertIsInstance(res, Ok)
        self.assertEqual(res.value.issuer, "https://auth.example.invalid")
        self.assertEqual(res.value.subject, "uid-base-only")
        self.assertEqual(res.value.display_name, "Dra. Ana")


if __name__ == "__main__":
    unittest.main()
