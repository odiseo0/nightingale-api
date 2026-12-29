import os
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.accounts import AccountResponse, CreatePracticeRequest
from src.api.accounts.domain.errors import PracticeAlreadyExists, UnknownTimeZone
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.core import Err, Ok
from src.core.utils.utils import Empty


def _valid_payload(**overrides) -> dict[str, object]:
    base: dict[str, object] = {
        "displayName": "Consultorio Dra. Ana",
        "professionalName": "Dra. Ana Pérez",
        "timeZone": "America/Caracas",
        "locationName": "Centro Médico Norte",
        "locationAddress": "Av. Principal 12",
        "locationState": "Miranda",
        "locationCity": "Caracas",
    }
    base.update(overrides)
    return base


class CreatePracticeSchemaTests(unittest.TestCase):
    def test_valid_payload_defaults_country_to_ve_and_allows_empty_modules(self):
        model = CreatePracticeRequest.model_validate(_valid_payload())
        self.assertEqual(model.location_country, "VE")
        self.assertEqual(model.enabled_specialty_modules, [])

    def test_rejects_invalid_country_duplicates_and_orphan_submodule(self):
        with self.assertRaises(ValidationError):
            CreatePracticeRequest.model_validate(_valid_payload(locationCountry="XX"))

        with self.assertRaises(ValidationError):
            CreatePracticeRequest.model_validate(
                _valid_payload(enabledSpecialtyModules=["pediatrics", "pediatrics"])
            )

        with self.assertRaises(ValidationError):
            CreatePracticeRequest.model_validate(
                _valid_payload(enabledSpecialtyModules=["neonatology"])
            )

        valid_with_parent = CreatePracticeRequest.model_validate(
            _valid_payload(enabledSpecialtyModules=["pediatrics", "neonatology"])
        )
        self.assertEqual(
            valid_with_parent.enabled_specialty_modules,
            ["pediatrics", "neonatology"],
        )


class CreateOwnPracticeUseCaseTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault(
            "SQLALCHEMY_DATABASE_URI",
            "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/fixture",
        )
        os.environ.setdefault("API_ENVIRONMENT", "test")

        from src.api.accounts.application import accounts_cases
        from src.application import app

        cls.cases = accounts_cases
        cls.app = app

    def test_openapi_exposes_post_accounts_create_practice(self):
        schema = self.app.openapi()
        post_op = schema["paths"]["/v1/accounts"]["post"]
        self.assertEqual(post_op["operationId"], "createPractice")
        self.assertIn("201", post_op["responses"])
        self.assertIn("409", post_op["responses"])

    async def test_create_own_practice_success(self):
        user_id = uuid7()
        device_id = uuid7()
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        payload = CreatePracticeRequest.model_validate(
            _valid_payload(enabledSpecialtyModules=["pediatrics"])
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        async def fake_create_account(_db, *, commit=True, obj_in):
            self.assertFalse(commit)
            self.assertEqual(obj_in["kind"], "independent")
            self.assertEqual(obj_in["owner_user_id"], user_id)
            self.assertEqual(obj_in["enabled_specialty_modules"], ["pediatrics"])
            return SimpleNamespace(
                id=obj_in["id"],
                kind="independent",
                owner_user_id=user_id,
                display_name=obj_in["display_name"],
                time_zone=obj_in["time_zone"],
                location_name=obj_in["location_name"],
                location_address=obj_in["location_address"],
                location_country=obj_in["location_country"],
                location_state=obj_in["location_state"],
                location_city=obj_in["location_city"],
                status="active",
                no_show_grace_minutes=15,
                reminders_enabled=True,
                reminder_include_appointment_link=True,
                enabled_specialty_modules=obj_in["enabled_specialty_modules"],
                created_at=now,
                updated_at=now,
                version=1,
            )

        prof_id = uuid7()
        fake_prof = SimpleNamespace(id=prof_id, status="active")

        with (
            patch.object(self.cases, "transaction", fake_tx),
            patch.object(
                self.cases,
                "authenticate",
                AsyncMock(
                    return_value=Ok(AuthenticatedActor(user_id, device_id, uuid7()))
                ),
            ),
            patch.object(
                self.cases.dao_accounts, "get_server_time", AsyncMock(return_value=now)
            ),
            patch.object(
                self.cases.dao_accounts,
                "is_known_time_zone",
                AsyncMock(return_value=True),
            ),
            patch.object(
                self.cases.dao_accounts, "get_by", AsyncMock(return_value=Empty)
            ),
            patch.object(
                self.cases.dao_professionals, "get_by", AsyncMock(return_value=Empty)
            ),
            patch.object(
                self.cases.dao_accounts, "create", side_effect=fake_create_account
            ),
            patch.object(
                self.cases.dao_memberships, "create_membership", AsyncMock()
            ) as mock_mem,
            patch.object(
                self.cases.dao_professionals,
                "create",
                AsyncMock(return_value=fake_prof),
            ) as mock_prof,
            patch.object(
                self.cases.dao_account_professionals, "link", AsyncMock()
            ) as mock_link,
            patch.object(self.cases, "create_head", AsyncMock()) as mock_head,
            patch.object(self.cases, "record_control", AsyncMock()) as mock_audit,
        ):
            result = await self.cases.create_own_practice(
                object(), "ngt_token", payload
            )

        self.assertIsInstance(result, Ok)
        assert isinstance(result, Ok)
        self.assertIsInstance(result.value, AccountResponse)
        assert isinstance(result.value, AccountResponse)
        self.assertEqual(result.value.owner_user_id, user_id)
        self.assertEqual(result.value.enabled_specialty_modules, ["pediatrics"])
        mock_mem.assert_awaited_once()
        mock_prof.assert_awaited_once()
        mock_link.assert_awaited_once()
        mock_head.assert_awaited_once()
        mock_audit.assert_awaited_once()

    async def test_create_own_practice_rejects_invalid_credential_duplicate_tz_and_inactive_prof(
        self,
    ):
        payload = CreatePracticeRequest.model_validate(_valid_payload())
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        actor = AuthenticatedActor(uuid7(), uuid7(), uuid7())

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        with (
            patch.object(self.cases, "transaction", fake_tx),
            patch.object(
                self.cases,
                "authenticate",
                AsyncMock(return_value=Err(InvalidCredential())),
            ),
        ):
            res = await self.cases.create_own_practice(object(), None, payload)
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, InvalidCredential)

        with (
            patch.object(self.cases, "transaction", fake_tx),
            patch.object(self.cases, "authenticate", AsyncMock(return_value=Ok(actor))),
            patch.object(
                self.cases.dao_accounts, "get_server_time", AsyncMock(return_value=now)
            ),
            patch.object(
                self.cases.dao_accounts,
                "is_known_time_zone",
                AsyncMock(return_value=False),
            ),
        ):
            res = await self.cases.create_own_practice(object(), "ngt_token", payload)
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, UnknownTimeZone)

        with (
            patch.object(self.cases, "transaction", fake_tx),
            patch.object(self.cases, "authenticate", AsyncMock(return_value=Ok(actor))),
            patch.object(
                self.cases.dao_accounts, "get_server_time", AsyncMock(return_value=now)
            ),
            patch.object(
                self.cases.dao_accounts,
                "is_known_time_zone",
                AsyncMock(return_value=True),
            ),
            patch.object(
                self.cases.dao_accounts,
                "get_by",
                AsyncMock(return_value=SimpleNamespace(id=uuid7())),
            ),
        ):
            res = await self.cases.create_own_practice(object(), "ngt_token", payload)
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, PracticeAlreadyExists)

        with (
            patch.object(self.cases, "transaction", fake_tx),
            patch.object(self.cases, "authenticate", AsyncMock(return_value=Ok(actor))),
            patch.object(
                self.cases.dao_accounts, "get_server_time", AsyncMock(return_value=now)
            ),
            patch.object(
                self.cases.dao_accounts,
                "is_known_time_zone",
                AsyncMock(return_value=True),
            ),
            patch.object(
                self.cases.dao_accounts, "get_by", AsyncMock(return_value=Empty)
            ),
            patch.object(
                self.cases.dao_professionals,
                "get_by",
                AsyncMock(return_value=SimpleNamespace(id=uuid7(), status="inactive")),
            ),
        ):
            res = await self.cases.create_own_practice(object(), "ngt_token", payload)
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, AccessDenied)

    async def test_bootstrap_practice_checks_time_zone_before_identity_and_rolls_back_on_error(
        self,
    ):
        from src.api.accounts.domain.accounts import BootstrapPracticeInput

        payload = BootstrapPracticeInput.model_validate(
            {
                **_valid_payload(timeZone="Mars/Olympus"),
                "ownerIssuer": "https://auth.example.invalid",
                "ownerSubject": "subject-1",
                "ownerName": "Dra. Ana",
            }
        )
        tx_exceptions: list[BaseException | None] = []

        @asynccontextmanager
        async def recording_tx(_db):
            try:
                yield
            except BaseException as exc:
                tx_exceptions.append(exc)
                raise
            else:
                tx_exceptions.append(None)

        with (
            patch.object(self.cases, "transaction", recording_tx),
            patch.object(
                self.cases.dao_accounts, "can_bootstrap", AsyncMock(return_value=True)
            ),
            patch.object(
                self.cases.dao_accounts,
                "is_known_time_zone",
                AsyncMock(return_value=False),
            ),
            patch.object(self.cases, "ensure_identity", AsyncMock()) as mock_ensure,
        ):
            res = await self.cases.bootstrap_practice(object(), payload)

        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, UnknownTimeZone)
        assert isinstance(res.error, UnknownTimeZone)
        mock_ensure.assert_not_awaited()

        tx_exceptions.clear()
        user_id = uuid7()
        valid_payload = BootstrapPracticeInput.model_validate(
            {
                **_valid_payload(),
                "ownerIssuer": "https://auth.example.invalid",
                "ownerSubject": "subject-1",
                "ownerName": "Dra. Ana",
            }
        )
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        with (
            patch.object(self.cases, "transaction", recording_tx),
            patch.object(
                self.cases.dao_accounts, "can_bootstrap", AsyncMock(return_value=True)
            ),
            patch.object(
                self.cases.dao_accounts,
                "is_known_time_zone",
                AsyncMock(return_value=True),
            ),
            patch.object(
                self.cases.dao_accounts, "get_server_time", AsyncMock(return_value=now)
            ),
            patch.object(
                self.cases,
                "ensure_identity",
                AsyncMock(return_value=Ok(SimpleNamespace(id=user_id))),
            ),
            patch.object(
                self.cases,
                "_create_independent_practice",
                AsyncMock(return_value=Err(PracticeAlreadyExists(user_id))),
            ),
        ):
            res = await self.cases.bootstrap_practice(object(), valid_payload)

        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        self.assertIsInstance(res.error, PracticeAlreadyExists)
        self.assertEqual(len(tx_exceptions), 1)
        self.assertIsNotNone(tx_exceptions[0])


if __name__ == "__main__":
    unittest.main()
