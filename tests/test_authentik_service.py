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


def _make_settings(settings_cls, /, **kwargs: object):
    return settings_cls(**kwargs)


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
        self.settings = _make_settings(
            self.Settings,
            _env_file=None,
            issuer="https://127.0.0.1:19443/application/o/nightingale-test/",
            authentik_base_url="https://authentik-server:9443",
            authentik_flow_slug="default-authentication-flow",
            authentik_mfa_ttl_seconds=300,
        )
        self.patch_settings = patch.object(
            self.authentik, "oidc_settings", self.settings
        )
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

    async def test_direct_login_follows_same_origin_redirects_and_invalidates_session(
        self,
    ):
        step = {"count": 0}

        def stateful_handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(
                (request.method, request.url.path, request.headers.get("X-CSRFToken"))
            )
            path = request.url.path
            if request.method == "GET" and path.endswith(
                "/default-authentication-flow/"
            ):
                step["count"] += 1
                if step["count"] == 1:
                    return httpx.Response(
                        200,
                        json={"component": "ak-stage-identification"},
                        headers={"Set-Cookie": "authentik_csrf=csrf-123; Path=/"},
                    )
                return httpx.Response(200, json={"component": "ak-stage-password"})
            if request.method == "POST" and path.endswith(
                "/default-authentication-flow/"
            ):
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
                        json={
                            "component": "xak-flow-redirect",
                            "final_redirect": True,
                            "to": "/",
                        },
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
                    json={
                        "component": "xak-flow-redirect",
                        "final_redirect": True,
                        "to": "/",
                    },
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
            any(
                path.endswith("/default-invalidation-flow/")
                for _, path, _ in self.requests
            )
        )

    async def test_invalid_password_unknown_user_and_inactive_user_return_uniform_error(
        self,
    ):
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
                return httpx.Response(
                    200, json={"component": "ak-stage-identification"}
                )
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
            if request.method == "GET" and path.endswith(
                "/default-authentication-flow/"
            ):
                return httpx.Response(
                    200, json={"component": "ak-stage-identification"}
                )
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
            if request.method == "GET" and path.endswith(
                "/default-authentication-flow/"
            ):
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
        assert isinstance(pending, Ok)
        outcome = pending.value
        self.assertIsInstance(outcome, self.authentik.AuthentikMfaPending)
        assert isinstance(outcome, self.authentik.AuthentikMfaPending)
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
        self.assertEqual(
            err_results, [Err(self.authentik.AuthentikError.INVALID_CREDENTIALS)]
        )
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
                return httpx.Response(
                    200, json={"component": "ak-stage-identification"}
                )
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
            if request.method == "GET" and path.endswith(
                "/default-authentication-flow/"
            ):
                return httpx.Response(
                    200,
                    json={
                        "component": "ak-stage-identification",
                        "password_fields": True,
                    },
                    headers={"Set-Cookie": "authentik_csrf=csrf-emb; Path=/"},
                )
            if request.method == "POST" and path.endswith(
                "/default-authentication-flow/"
            ):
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
            async def set(
                self, key: str, value: str, *, ttl_seconds: int | None = None
            ) -> None:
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
        assert isinstance(res, Ok)
        self.assertIsInstance(res.value, self.authentik.AuthentikMfaPending)

    async def test_authentik_base_url_alone_acts_as_issuer_without_oidc_provider(self):
        base_only = _make_settings(
            self.Settings,
            _env_file=None,
            authentik_base_url="https://auth.example.invalid/",
            authentik_flow_slug="default-authentication-flow",
        )
        self.assertIsNone(base_only.issuer)
        self.assertIsNone(base_only.jwks_uri)
        self.assertEqual(base_only.effective_issuer, "https://auth.example.invalid")

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if (
                path == "/api/v3/flows/executor/default-authentication-flow/"
                and request.method == "GET"
            ):
                return httpx.Response(
                    200,
                    json={
                        "component": "ak-stage-identification",
                        "password_fields": True,
                    },
                )
            if (
                path == "/api/v3/flows/executor/default-authentication-flow/"
                and request.method == "POST"
            ):
                return httpx.Response(
                    200,
                    json={"component": "xak-flow-redirect", "final_redirect": True},
                )
            if path == "/api/v3/core/users/me/":
                return httpx.Response(
                    200,
                    json={
                        "user": {
                            "uid": "uid-base-only",
                            "is_active": True,
                            "name": "Dra. Ana",
                        }
                    },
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
        assert isinstance(res, Ok)
        assert isinstance(res.value, self.authentik.AuthentikAuthenticated)
        self.assertEqual(res.value.issuer, "https://auth.example.invalid")
        self.assertEqual(res.value.subject, "uid-base-only")
        self.assertEqual(res.value.display_name, "Dra. Ana")


class AuthentikRegistrationTests(unittest.IsolatedAsyncioTestCase):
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
        self.settings = _make_settings(
            self.Settings,
            _env_file=None,
            issuer="https://127.0.0.1:19443/application/o/nightingale-test/",
            authentik_base_url="https://authentik-server:9443",
            authentik_api_token="fixture-registrar-token",
        )
        self.patch_settings = patch.object(
            self.authentik, "oidc_settings", self.settings
        )
        self.patch_settings.start()
        self.addCleanup(self.patch_settings.stop)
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

    async def test_register_user_success_normalizes_email_and_sets_password(self):
        seen: list[tuple[str, str, str, str | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(
                (
                    request.method,
                    request.url.path,
                    str(request.url.query, "utf-8")
                    if isinstance(request.url.query, bytes)
                    else request.url.query,
                    request.headers.get("Authorization"),
                )
            )
            if request.method == "GET" and request.url.path == "/api/v3/core/users/":
                return httpx.Response(
                    200, json={"results": [], "pagination": {"next": 0}}
                )
            if request.method == "POST" and request.url.path == "/api/v3/core/users/":
                body = json.loads(request.content.decode())
                self.assertEqual(body["email"], "dra.ana@example.invalid")
                self.assertIs(body["is_active"], True)
                self.assertEqual(body["type"], "internal")
                self.assertEqual(body["username"], "dra.ana")
                self.assertEqual(body["name"], "Dra. Ana Perez")
                return httpx.Response(
                    201,
                    json={"pk": 42, "uid": "uid-42", "name": "Dra. Ana Perez"},
                )
            if (
                request.method == "POST"
                and request.url.path == "/api/v3/core/users/42/set_password/"
            ):
                body = json.loads(request.content.decode())
                self.assertEqual(body, {"password": "Strong-Password-2026!"})
                return httpx.Response(204)
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(handler)
        result = await self.authentik.register_user(
            full_name="  Dra. Ana Perez  ",
            email="  Dra.Ana@Example.Invalid  ",
            username=" Dra.Ana ",
            password="Strong-Password-2026!",
        )

        self.assertEqual(
            result,
            Ok(
                (
                    42,
                    self.authentik.AuthentikAuthenticated(
                        issuer=self.settings.issuer,
                        subject="uid-42",
                        display_name="Dra. Ana Perez",
                    ),
                )
            ),
        )
        # Pre-check (email + username), POST create, post-create TOCTOU (email + username), POST set_password.
        self.assertEqual(len(seen), 6)
        self.assertIn("search=dra.ana%40example.invalid", seen[0][2])
        self.assertIn("page_size=100", seen[0][2])
        self.assertIn("search=dra.ana", seen[1][2])
        self.assertEqual(seen[0][3], "Bearer fixture-registrar-token")

    async def test_register_user_blocks_case_insensitive_duplicate_email_across_pages(
        self,
    ):
        created_called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal created_called
            if request.method == "GET" and request.url.path == "/api/v3/core/users/":
                page = request.url.params.get("page")
                if page == "1":
                    return httpx.Response(
                        200,
                        json={
                            "results": [
                                {
                                    "email": "other-dra.ana@example.invalid",
                                    "username": "other",
                                }
                            ],
                            "pagination": {"next": 2},
                        },
                    )
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {"email": "Dra.Ana@Example.Invalid", "username": "existing"}
                        ],
                        "pagination": {"next": 0},
                    },
                )
            if request.method == "POST":
                created_called = True
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(handler)
        result = await self.authentik.register_user(
            full_name="Dra. Ana",
            email="dra.ana@example.invalid",
            username="dra.ana.new",
            password="Strong-Password-2026!",
        )
        self.assertEqual(
            result,
            Err(self.authentik.AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN),
        )
        self.assertFalse(created_called)

    async def test_register_user_blocks_case_insensitive_username_and_cross_field_collision(
        self,
    ):
        for existing_email, existing_username, new_email, new_username in (
            ("other@example.invalid", "Dra.Ana", "unique@example.invalid", "dra.ana"),
            (
                "other@example.invalid",
                "ana@example.invalid",
                "ana@example.invalid",
                "new.user",
            ),
        ):
            created_called = False

            def handler(
                request: httpx.Request,
                *,
                _existing_email: str = existing_email,
                _existing_username: str = existing_username,
            ) -> httpx.Response:
                nonlocal created_called
                if (
                    request.method == "GET"
                    and request.url.path == "/api/v3/core/users/"
                ):
                    return httpx.Response(
                        200,
                        json={
                            "results": [
                                {
                                    "pk": 10,
                                    "email": _existing_email,
                                    "username": _existing_username,
                                }
                            ],
                            "pagination": {"next": 0},
                        },
                    )
                if request.method == "POST":
                    created_called = True
                raise AssertionError(
                    f"Unexpected request: {request.method} {request.url}"
                )

            self._install_transport(handler)
            result = await self.authentik.register_user(
                full_name="Dra. Ana",
                email=new_email,
                username=new_username,
                password="Strong-Password-2026!",
            )
            self.assertEqual(
                result,
                Err(self.authentik.AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN),
            )
            self.assertFalse(created_called)

    async def test_register_user_post_create_toctou_tie_breaker(self):
        # Earlier concurrent pk (50 < 51) wins; pk=51 must compensate and return 409.
        deleted: list[str] = []
        created = False

        def lose_handler(request: httpx.Request) -> httpx.Response:
            nonlocal created
            if request.method == "GET" and request.url.path == "/api/v3/core/users/":
                if not created:
                    return httpx.Response(
                        200, json={"results": [], "pagination": {"next": 0}}
                    )
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "pk": 50,
                                "email": "race@example.invalid",
                                "username": "race.a",
                            },
                            {
                                "pk": 51,
                                "email": "race@example.invalid",
                                "username": "race.b",
                            },
                        ],
                        "pagination": {"next": 0},
                    },
                )
            if request.method == "POST" and request.url.path == "/api/v3/core/users/":
                created = True
                return httpx.Response(
                    201, json={"pk": 51, "uid": "uid-51", "name": "Race B"}
                )
            if (
                request.method == "DELETE"
                and request.url.path == "/api/v3/core/users/51/"
            ):
                deleted.append(request.url.path)
                return httpx.Response(204)
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(lose_handler)
        result = await self.authentik.register_user(
            full_name="Race B",
            email="race@example.invalid",
            username="race.b",
            password="Strong-Password-2026!",
        )
        self.assertEqual(
            result,
            Err(self.authentik.AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN),
        )
        self.assertEqual(deleted, ["/api/v3/core/users/51/"])

        # Smaller pk (50 < 51) wins and proceeds to set_password.
        created = False

        def win_handler(request: httpx.Request) -> httpx.Response:
            nonlocal created
            if request.method == "GET" and request.url.path == "/api/v3/core/users/":
                if not created:
                    return httpx.Response(
                        200, json={"results": [], "pagination": {"next": 0}}
                    )
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "pk": 50,
                                "email": "race@example.invalid",
                                "username": "race.a",
                            },
                            {
                                "pk": 51,
                                "email": "race@example.invalid",
                                "username": "race.b",
                            },
                        ],
                        "pagination": {"next": 0},
                    },
                )
            if request.method == "POST" and request.url.path == "/api/v3/core/users/":
                created = True
                return httpx.Response(
                    201, json={"pk": 50, "uid": "uid-50", "name": "Race A"}
                )
            if (
                request.method == "POST"
                and request.url.path == "/api/v3/core/users/50/set_password/"
            ):
                return httpx.Response(204)
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(win_handler)
        win = await self.authentik.register_user(
            full_name="Race A",
            email="race@example.invalid",
            username="race.a",
            password="Strong-Password-2026!",
        )
        self.assertIsInstance(win, Ok)
        assert isinstance(win, Ok)
        self.assertEqual(win.value[0], 50)

    async def test_register_user_rejects_blank_password_and_classifies_drf_dict_unique_error(
        self,
    ):
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Ana",
                email="ana@example.invalid",
                username="ana",
                password="        ",
            ),
            Err(self.authentik.AuthentikRegistrationError.INVALID_INPUT),
        )

        def dict_dup_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(
                    200, json={"results": [], "pagination": {"next": 0}}
                )
            return httpx.Response(
                400,
                json={"username": [{"string": "Already exists.", "code": "unique"}]},
            )

        self._install_transport(dict_dup_handler)
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Ana",
                email="ana@example.invalid",
                username="ana",
                password="Strong-Password-2026!",
            ),
            Err(self.authentik.AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN),
        )

    async def test_register_user_maps_duplicate_username_and_invalid_create_400(self):
        def dup_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(
                    200, json={"results": [], "pagination": {"next": 0}}
                )
            return httpx.Response(
                400,
                json={"username": ["A user with that username already exists."]},
            )

        self._install_transport(dup_handler)
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Dra. Ana",
                email="unique@example.invalid",
                username="existing",
                password="Strong-Password-2026!",
            ),
            Err(self.authentik.AuthentikRegistrationError.EMAIL_OR_USERNAME_TAKEN),
        )

        def invalid_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(
                    200, json={"results": [], "pagination": {"next": 0}}
                )
            return httpx.Response(400, json={"username": ["Enter a valid username."]})

        self._install_transport(invalid_handler)
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Dra. Ana",
                email="unique@example.invalid",
                username="bad/name",
                password="Strong-Password-2026!",
            ),
            Err(self.authentik.AuthentikRegistrationError.INVALID_INPUT),
        )

    async def test_register_user_compensates_delete_when_set_password_fails(self):
        for status_code, expected_err, raise_network in (
            (400, self.authentik.AuthentikRegistrationError.INVALID_INPUT, False),
            (500, self.authentik.AuthentikRegistrationError.UNAVAILABLE, False),
            (0, self.authentik.AuthentikRegistrationError.UNAVAILABLE, True),
        ):
            deleted: list[str] = []

            def handler(
                request: httpx.Request,
                *,
                _status_code: int = status_code,
                _raise_network: bool = raise_network,
                _deleted: list[str] = deleted,
            ) -> httpx.Response:
                if request.method == "GET":
                    return httpx.Response(
                        200, json={"results": [], "pagination": {"next": 0}}
                    )
                if (
                    request.method == "POST"
                    and request.url.path == "/api/v3/core/users/"
                ):
                    return httpx.Response(
                        201, json={"pk": 77, "uid": "uid-77", "name": "Temp"}
                    )
                if (
                    request.method == "POST"
                    and request.url.path == "/api/v3/core/users/77/set_password/"
                ):
                    if _raise_network:
                        raise httpx.ConnectError("boom")
                    return httpx.Response(_status_code, json={})
                if (
                    request.method == "DELETE"
                    and request.url.path == "/api/v3/core/users/77/"
                ):
                    _deleted.append(request.url.path)
                    return httpx.Response(204)
                raise AssertionError(
                    f"Unexpected request: {request.method} {request.url}"
                )

            self._install_transport(handler)
            result = await self.authentik.register_user(
                full_name="Temp User",
                email="temp@example.invalid",
                username="temp.user",
                password="weak",
            )
            self.assertEqual(result, Err(expected_err))
            self.assertEqual(deleted, ["/api/v3/core/users/77/"])

    async def test_register_user_missing_token_and_403_return_unavailable(self):
        no_token = _make_settings(
            self.Settings,
            _env_file=None,
            authentik_base_url="https://authentik-server:9443",
            authentik_api_token=None,
        )
        with patch.object(self.authentik, "oidc_settings", no_token):
            self.assertEqual(
                await self.authentik.register_user(
                    full_name="Ana",
                    email="ana@example.invalid",
                    username="ana",
                    password="Strong-Password-2026!",
                ),
                Err(self.authentik.AuthentikRegistrationError.UNAVAILABLE),
            )
            self.assertFalse(await self.authentik.delete_user(10))

        self._install_transport(
            lambda request: httpx.Response(403, json={"detail": "denied"})
        )
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Ana",
                email="ana@example.invalid",
                username="ana",
                password="Strong-Password-2026!",
            ),
            Err(self.authentik.AuthentikRegistrationError.UNAVAILABLE),
        )

    async def test_delete_user_handles_204_404_and_network_error(self):
        for status_code, raise_err, expected in (
            (204, False, True),
            (404, False, True),
            (500, False, False),
            (0, True, False),
        ):

            def handler(
                request: httpx.Request,
                *,
                _status_code: int = status_code,
                _raise_err: bool = raise_err,
            ) -> httpx.Response:
                if _raise_err:
                    raise httpx.ConnectError("down")
                return httpx.Response(_status_code)

            self._install_transport(handler)
            self.assertIs(await self.authentik.delete_user(99), expected)

    async def test_register_user_fails_closed_on_malformed_pagination_pk_and_null_password(
        self,
    ):
        # Null byte in password is rejected before network I/O.
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Ana",
                email="ana@example.invalid",
                username="ana",
                password="Strong-Password\x00!",
            ),
            Err(self.authentik.AuthentikRegistrationError.INVALID_INPUT),
        )

        # Missing or malformed pagination fails closed (UNAVAILABLE).
        for bad_payload in (
            {"results": []},
            {"results": [], "pagination": "bad"},
            {"results": [], "pagination": {"next": "2"}},
        ):
            self._install_transport(
                lambda request, p=bad_payload: httpx.Response(200, json=p)
            )
            self.assertEqual(
                await self.authentik.register_user(
                    full_name="Ana",
                    email="ana@example.invalid",
                    username="ana",
                    password="Strong-Password-2026!",
                ),
                Err(self.authentik.AuthentikRegistrationError.UNAVAILABLE),
            )

        # Non-positive pk on create fails closed (UNAVAILABLE).
        def zero_pk_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(
                    200, json={"results": [], "pagination": {"next": 0}}
                )
            return httpx.Response(201, json={"pk": 0, "uid": "uid-0", "name": "Zero"})

        self._install_transport(zero_pk_handler)
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Zero",
                email="zero@example.invalid",
                username="zero.user",
                password="Strong-Password-2026!",
            ),
            Err(self.authentik.AuthentikRegistrationError.UNAVAILABLE),
        )

        # Malformed pk on a conflicting user during post-create TOCTOU fails closed and deletes pk.
        deleted: list[str] = []
        created = False

        def bad_toctou_handler(request: httpx.Request) -> httpx.Response:
            nonlocal created
            if request.method == "GET":
                if not created:
                    return httpx.Response(
                        200, json={"results": [], "pagination": {"next": 0}}
                    )
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "pk": "not-an-int",
                                "email": "race@example.invalid",
                                "username": "race.a",
                            },
                        ],
                        "pagination": {"next": 0},
                    },
                )
            if request.method == "POST" and request.url.path == "/api/v3/core/users/":
                created = True
                return httpx.Response(
                    201, json={"pk": 61, "uid": "uid-61", "name": "Race"}
                )
            if (
                request.method == "DELETE"
                and request.url.path == "/api/v3/core/users/61/"
            ):
                deleted.append(request.url.path)
                return httpx.Response(204)
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(bad_toctou_handler)
        self.assertEqual(
            await self.authentik.register_user(
                full_name="Race",
                email="race@example.invalid",
                username="race.b",
                password="Strong-Password-2026!",
            ),
            Err(self.authentik.AuthentikRegistrationError.UNAVAILABLE),
        )
        self.assertEqual(deleted, ["/api/v3/core/users/61/"])

    async def test_delete_user_failure_logs_pk_only_without_secrets(self):
        secret_password = "Never-Log-This-Password-2026!"
        secret_token = "fixture-secret-bearer-token-2026!"
        settings = _make_settings(
            self.Settings,
            _env_file=None,
            issuer="https://127.0.0.1:19443/application/o/nightingale-test/",
            authentik_base_url="https://authentik-server:9443",
            authentik_api_token=secret_token,
        )

        def fail_delete_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(
                    200, json={"results": [], "pagination": {"next": 0}}
                )
            if request.method == "POST" and request.url.path == "/api/v3/core/users/":
                return httpx.Response(
                    201, json={"pk": 88, "uid": "uid-88", "name": "Temp"}
                )
            if (
                request.method == "POST"
                and request.url.path == "/api/v3/core/users/88/set_password/"
            ):
                return httpx.Response(500, json={})
            if request.method == "DELETE":
                return httpx.Response(500, json={})
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        self._install_transport(fail_delete_handler)
        with (
            patch.object(self.authentik, "oidc_settings", settings),
            self.assertLogs("src.core.services.authentik", level="WARNING") as logs,
        ):
            res = await self.authentik.register_user(
                full_name="Private Person",
                email="private@example.invalid",
                username="private.user",
                password=secret_password,
            )

        self.assertEqual(
            res, Err(self.authentik.AuthentikRegistrationError.UNAVAILABLE)
        )
        joined = "\n".join(logs.output)
        self.assertIn("pk=88", joined)
        for sensitive in (
            secret_password,
            secret_token,
            "private@example.invalid",
            "private.user",
        ):
            self.assertNotIn(sensitive, joined)


if __name__ == "__main__":
    unittest.main()
