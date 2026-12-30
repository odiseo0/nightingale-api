import asyncio
import hashlib
import json
import logging
import runpy
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid7

import asyncpg
import httpx
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.api.accounts.domain.errors import AccountNotFound
from src.api.ai_credits.application.balance_cases import (
    get_account_balance,
    list_account_ledger,
    reconcile_all_expired_reservations,
    reconcile_expired_reservations,
)
from src.api.ai_credits.application.operator_cases import (
    PaymentMismatch,
    VersionConflict,
    approve_topup_report,
    download_topup_evidence_for_operator,
    get_operator_ai_credits_summary,
    get_topup_report_for_operator,
    list_operator_account_ledger,
    list_topup_reports_for_operator,
    reject_topup_report,
)
from src.api.ai_credits.application.proxy_cases import (
    AiProviderError,
    AiProviderNotConfigured,
    InsufficientCredits,
    RequestInFlight,
    complete_ai_request,
)
from src.api.ai_credits.application.topup_cases import (
    IdempotencyConflict,
    ReportNotPending,
    download_topup_evidence,
    get_topup_quote,
    get_topup_report,
    list_topup_reports,
    submit_topup_report,
    upload_topup_evidence,
)
from src.api.ai_credits.domain.credits import (
    AiCreditLedgerEntryView,
    AiCreditsQuoteQuery,
    AiCreditTopupApprovalRequest,
    AiCreditTopupRejectionRequest,
    AiCreditTopupReportCreateRequest,
)
from src.api.ai_credits.domain.money import (
    EVIDENCE_MAX_BYTES,
    compute_bcv_base_ves,
    compute_billed_and_margin,
    compute_effective_ves_rate,
    compute_ves_amount,
    estimate_provider_cost_micro_usd,
    estimate_worst_case_reservation_micro_usd,
    micro_usd_to_usd,
    resolve_model_slug,
    usd_to_micro_usd,
)
from src.api.ai_credits.domain.proxy import (
    AiCompletionRequest,
    AiCompletionResponse,
    AiProxyMessage,
)
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.subscriptions.application.access_cases import CommerciallySuspended
from src.application import app
from src.core import Err, Ok
from src.core.constants import MAX_EVIDENCE_BODY_BYTES
from src.core.db import get_db
from src.core.services import openrouter_client, report_storage
from src.core.services.device_tokens import issue_token
from src.core.services.openrouter_client import (
    OpenRouterCompletionResult,
    OpenRouterError,
    OpenRouterMessage,
    OpenRouterNotConfiguredError,
)
from src.settings.api_settings import APISettings, api_settings
from src.settings.storage_settings import storage_settings

ROOT = Path(__file__).resolve().parents[1]
support = runpy.run_path(str(ROOT / "test-support/persistence/check.py"))

OWNER_ID = UUID("019d1000-0000-7000-8000-000000000001")
ASSISTANT_ID = UUID("019d1000-0000-7000-8000-000000000002")
OTHER_OWNER_ID = UUID("019d1000-0000-7000-8000-000000000003")
OWNER_PROF_ID = UUID("019d1000-0000-7000-8000-000000000004")
OTHER_PROF_ID = UUID("019d1000-0000-7000-8000-000000000005")

ACCOUNT_ID = UUID("019d1000-0000-7000-8000-000000000010")
OTHER_ACCOUNT_ID = UUID("019d1000-0000-7000-8000-000000000011")

OWNER_DEVICE_ID = UUID("019d1000-0000-7000-8000-000000000020")
ASSISTANT_DEVICE_ID = UUID("019d1000-0000-7000-8000-000000000021")
OTHER_DEVICE_ID = UUID("019d1000-0000-7000-8000-000000000022")

PLAN_ID = UUID("019d1000-0000-7000-8000-000000000030")
PLAN_VERSION_ID = UUID("019d1000-0000-7000-8000-000000000031")
SUBSCRIPTION_ID = UUID("019d1000-0000-7000-8000-000000000032")
REVIEW_OP_ID = UUID("019d1000-0000-7000-8000-000000000033")

REVIEWER_OP_ID = UUID("019d1000-0000-7000-8000-000000000040")
METRICS_OP_ID = UUID("019d1000-0000-7000-8000-000000000041")
BCV_RATE_ID = UUID("019d1000-0000-7000-8000-000000000050")

PNG_HEADER = b"\x89PNG\r\n\x1a\n"


class _LogCaptureHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


class AiCreditsMoneyDomainTests(unittest.TestCase):
    def test_exact_decimal_usd_ves_and_markup_identities(self):
        self.assertEqual(usd_to_micro_usd(Decimal("20.00")), 20_000_000)
        self.assertEqual(micro_usd_to_usd(20_000_000), Decimal("20.000000"))

        bcv = Decimal("50.000000")
        eff = compute_effective_ves_rate(bcv, 2000)
        self.assertEqual(eff, Decimal("60.000000"))
        ves_total = compute_ves_amount(Decimal("20.00"), eff)
        self.assertEqual(ves_total, Decimal("1200.00"))
        self.assertEqual(compute_bcv_base_ves(Decimal("20.00"), bcv), Decimal("1000.00"))

        billed, margin = compute_billed_and_margin(100_000, 2000)
        self.assertEqual(billed, 120_000)
        self.assertEqual(margin, 20_000)
        self.assertEqual(billed, 100_000 + margin)

        # Deterministic fallback when OpenRouter omits usage.cost
        est = estimate_provider_cost_micro_usd("google/gemini-helium", 1000, 200)
        self.assertEqual(est, 1500 + 1500)

        # Routing resolves fixed ZDR slugs without exposing slugs to client
        table = api_settings.ai_model_routing_table()
        self.assertEqual(
            resolve_model_slug(table, "openai", "fast"), "openai/gpt-6-luna"
        )
        self.assertEqual(
            resolve_model_slug(table, "openai", "deep"), "openai/gpt-6-luna-pro"
        )
        self.assertEqual(
            resolve_model_slug(table, "google", "fast"), "google/gemma-4-31b-it"
        )
        self.assertEqual(
            resolve_model_slug(table, "google", "deep"), "google/gemini-helium"
        )
        self.assertEqual(
            resolve_model_slug(table, "deepseek", "fast"),
            "deepseek/deepseek-v4.1-flash",
        )
        self.assertEqual(
            resolve_model_slug(table, "deepseek", "deep"),
            "deepseek/deepseek-v4.1-flash-1214",
        )

    def test_settings_reject_latest_alias_and_ttl_below_timeout(self):
        stripped = APISettings(
            ai_model_openai_fast="  openai/gpt-6-luna  ",
            _env_file=None,
        )
        self.assertEqual(stripped.ai_model_openai_fast, "openai/gpt-6-luna")
        for bad_slug in (
            "openai/gpt-latest",
            "openai/gpt-LATEST",
            "openai/gpt\t6",
            "openai/gpt\n6",
        ):
            with self.assertRaises(ValidationError):
                APISettings(
                    ai_model_openai_fast=bad_slug,
                    _env_file=None,
                )
        with self.assertRaises(ValidationError):
            APISettings(
                openrouter_timeout_seconds=120,
                ai_credits_reservation_ttl_seconds=140,
                _env_file=None,
            )

    def test_doctor_facing_schemas_hide_internal_cost_margin_and_slugs(self):
        forbidden = {
            "model_slug",
            "provider_cost_micro_usd",
            "margin_micro_usd",
            "openrouter_generation_id",
            "uncollected_micro_usd",
        }
        self.assertFalse(forbidden & set(AiCreditLedgerEntryView.model_fields))
        self.assertFalse(forbidden & set(AiCompletionResponse.model_fields))
        self.assertNotIn("model_slug", AiCompletionRequest.model_fields)


class OpenRouterClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_client_enforces_zdr_and_parses_decimal_cost_without_float(self):
        captured: dict[str, object] = {}

        class FakeResponse:
            status_code = 200
            content = json.dumps(
                {
                    "id": "gen-zdr-001",
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": "  indented ok  "},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 120,
                        "completion_tokens": 45,
                        "cost": 0.000123,
                    },
                }
            ).encode("utf-8")

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return None

            async def post(self, url, headers=None, json=None):
                captured["url"] = url
                captured["headers"] = headers
                captured["body"] = json
                return FakeResponse()

        sentinel = "SENTINEL-PATIENT-SECRET-PROMPT-XYZ"
        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(httpx, "AsyncClient", FakeClient),
        ):
            result = await openrouter_client.create_chat_completion(
                model_slug="openai/gpt-6-luna",
                messages=[OpenRouterMessage(role="user", content=sentinel)],
                max_tokens=256,
            )

        body = captured["body"]
        assert isinstance(body, dict)
        self.assertEqual(
            body["provider"],
            {"data_collection": "deny", "zdr": True, "allow_fallbacks": False},
        )
        self.assertEqual(body["usage"], {"include": True})
        self.assertEqual(result.generation_id, "gen-zdr-001")
        self.assertEqual(result.content, "  indented ok  ")
        self.assertIsInstance(result.provider_cost_usd, Decimal)
        self.assertEqual(result.provider_cost_usd, Decimal("0.000123"))

    async def test_client_errors_never_leak_prompt_or_raw_upstream_body(self):
        sentinel = "PATIENT-CONFIDENTIAL-98765"
        log_handler = _LogCaptureHandler()
        logging.getLogger("src.core.services.openrouter_client").addHandler(log_handler)

        class FakeErrorResponse:
            status_code = 502
            text = f"upstream echo {sentinel}"
            content = text.encode("utf-8")

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return None

            async def post(self, url, headers=None, json=None):
                return FakeErrorResponse()

        try:
            with (
                patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
                patch.object(httpx, "AsyncClient", FakeClient),
            ):
                with self.assertRaises(OpenRouterError) as ctx:
                    await openrouter_client.create_chat_completion(
                        model_slug="google/gemma-4-31b-it",
                        messages=[OpenRouterMessage(role="user", content=sentinel)],
                        max_tokens=64,
                    )
        finally:
            logging.getLogger("src.core.services.openrouter_client").removeHandler(
                log_handler
            )

        self.assertNotIn(sentinel, str(ctx.exception))
        for msg in log_handler.messages:
            self.assertNotIn(sentinel, msg)

    async def test_client_edge_cases_cost_variants_statuses_timeout_and_overflow(self):
        captured: dict[str, object] = {}

        def _make_client(status_code: int, raw_bytes: bytes):
            class FakeResp:
                pass

            resp = FakeResp()
            resp.status_code = status_code
            resp.content = raw_bytes

            class FakeClient:
                def __init__(self, **kwargs):
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, exc_type, exc, tb):
                    return None

                async def post(self, url, headers=None, json=None):
                    captured["body"] = json
                    return resp

            return FakeClient

        # Missing API key
        with patch.object(api_settings, "openrouter_api_key", None):
            with self.assertRaises(OpenRouterNotConfiguredError):
                await openrouter_client.create_chat_completion(
                    model_slug="openai/gpt-6-luna",
                    messages=[OpenRouterMessage(role="user", content="hi")],
                    max_tokens=16,
                )

        # Missing usage.cost + temperature forwarded
        no_cost_body = json.dumps(
            {
                "id": "gen-no-cost",
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }
        ).encode("utf-8")
        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(httpx, "AsyncClient", _make_client(200, no_cost_body)),
        ):
            res = await openrouter_client.create_chat_completion(
                model_slug="openai/gpt-6-luna",
                messages=[OpenRouterMessage(role="user", content="hi")],
                max_tokens=16,
                temperature=Decimal("0.25"),
            )
        self.assertIsNone(res.provider_cost_usd)
        self.assertEqual(captured["body"]["temperature"], 0.25)

        # Scientific notation usage.cost parsed via Decimal
        sci_body = (
            b'{"id":"gen-sci","choices":[{"message":{"content":"ok"},"finish_reason":"stop"}],'
            b'"usage":{"prompt_tokens":1,"completion_tokens":1,"cost":1.2e-5}}'
        )
        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(httpx, "AsyncClient", _make_client(200, sci_body)),
        ):
            res_sci = await openrouter_client.create_chat_completion(
                model_slug="openai/gpt-6-luna",
                messages=[OpenRouterMessage(role="user", content="hi")],
                max_tokens=16,
            )
        self.assertEqual(res_sci.provider_cost_usd, Decimal("0.000012"))

        # Token overflow > PG integer max -> invalid_upstream_response
        overflow_body = json.dumps(
            {
                "id": "gen-ovf",
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3_000_000_000, "completion_tokens": 1},
            }
        ).encode("utf-8")
        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(httpx, "AsyncClient", _make_client(200, overflow_body)),
        ):
            with self.assertRaises(OpenRouterError) as ovf_err:
                await openrouter_client.create_chat_completion(
                    model_slug="openai/gpt-6-luna",
                    messages=[OpenRouterMessage(role="user", content="hi")],
                    max_tokens=16,
                )
        self.assertEqual(ovf_err.exception.code, "invalid_upstream_response")

        # 429, 404, invalid JSON
        for status_code, body, expected_code in (
            (429, b"{}", "upstream_rate_limited"),
            (404, b"{}", "upstream_zdr_unavailable"),
            (200, b"{not-json", "invalid_upstream_response"),
        ):
            with (
                patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
                patch.object(httpx, "AsyncClient", _make_client(status_code, body)),
            ):
                with self.assertRaises(OpenRouterError) as err:
                    await openrouter_client.create_chat_completion(
                        model_slug="openai/gpt-6-luna",
                        messages=[OpenRouterMessage(role="user", content="hi")],
                        max_tokens=16,
                    )
            self.assertEqual(err.exception.code, expected_code)

        # TimeoutError caught as upstream_timeout
        class SlowClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return None

            async def post(self, url, headers=None, json=None):
                raise TimeoutError("deadline exceeded")

        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(httpx, "AsyncClient", SlowClient),
        ):
            with self.assertRaises(OpenRouterError) as timeout_err:
                await openrouter_client.create_chat_completion(
                    model_slug="openai/gpt-6-luna",
                    messages=[OpenRouterMessage(role="user", content="hi")],
                    max_tokens=16,
                )
        self.assertEqual(timeout_err.exception.code, "upstream_timeout")


class AiCreditsPostgresTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        asyncio.run(cls._prepare())

    @classmethod
    async def _prepare(cls):
        await support["prepare_database"]()
        result = support["migrate"]("upgrade", "head")
        assert result.returncode == 0, result.stderr or result.stdout

    @classmethod
    def tearDownClass(cls):
        async def drop():
            admin = await support["connect_admin"]()
            try:
                await admin.execute(
                    f'DROP DATABASE IF EXISTS "{support["DATABASE"]}" WITH (FORCE)'
                )
            finally:
                await admin.close()

        asyncio.run(drop())

    async def asyncSetUp(self):
        url = support["database_url"]("nightingale_app", support["APP_PASSWORD"])
        self.engine = create_async_engine(url, pool_size=10)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self._audit_session_patch = patch(
            "src.core.db.session.async_session_factory", self.sessions
        )
        self._audit_session_patch.start()
        self.admin = await asyncpg.connect(
            host="127.0.0.1",
            port=support["PORT"],
            user="nightingale_fixture",
            password="Fixture-postgres-only-2026!",
            database=support["DATABASE"],
            timeout=10,
        )

        owner_tok_id, self.owner_token, owner_fp = issue_token()
        asst_tok_id, self.assistant_token, asst_fp = issue_token()
        other_tok_id, self.other_owner_token, other_fp = issue_token()
        _, self.reviewer_token, reviewer_fp = issue_token()
        _, self.metrics_token, metrics_fp = issue_token()

        today = datetime.now(UTC).date()
        self.today = today
        await self.admin.execute(
            """
            TRUNCATE nightingale.ai_credit_ledger,
                     nightingale.ai_credit_topup_evidences,
                     nightingale.ai_credit_topup_reports,
                     nightingale.ai_credit_balances,
                     nightingale.audit_events,
                     nightingale.subscription_periods,
                     nightingale.subscription_reviews,
                     nightingale.payment_report_evidence,
                     nightingale.payment_reports,
                     nightingale.bcv_exchange_rates,
                     nightingale.platform_operator_credentials,
                     nightingale.platform_operators,
                     nightingale.account_subscriptions,
                     nightingale.subscription_plan_versions,
                     nightingale.subscription_plans,
                     nightingale.account_device_accesses,
                     nightingale.account_professionals,
                     nightingale.professionals,
                     nightingale.device_tokens,
                     nightingale.devices,
                     nightingale.account_memberships,
                     nightingale.account_sync_heads,
                     nightingale.accounts,
                     nightingale.app_users
                CASCADE
            """
        )
        async with self.admin.transaction():
            await self.admin.execute(
                """
                INSERT INTO nightingale.app_users (id, oidc_issuer, oidc_subject, display_name)
                VALUES
                    ($1, 'fixture', 'ai-owner', 'Owner'),
                    ($2, 'fixture', 'ai-asst', 'Assistant'),
                    ($3, 'fixture', 'ai-other', 'Other')
                """,
                OWNER_ID,
                ASSISTANT_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.accounts
                    (id, kind, owner_user_id, display_name, time_zone, location_name,
                     location_address, location_country, location_state, location_city)
                VALUES
                    ($1, 'independent', $2, 'Main Clinic', 'America/Caracas', 'Main', 'Av 1', 'VE', 'Miranda', 'Caracas'),
                    ($3, 'independent', $4, 'Other Clinic', 'America/Caracas', 'Other', 'Av 2', 'VE', 'Miranda', 'Caracas')
                """,
                ACCOUNT_ID,
                OWNER_ID,
                OTHER_ACCOUNT_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.account_sync_heads (account_id, last_sequence)
                VALUES ($1, 0), ($2, 0)
                """,
                ACCOUNT_ID,
                OTHER_ACCOUNT_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.account_memberships (account_id, user_id)
                VALUES ($1, $2), ($1, $3), ($4, $5)
                """,
                ACCOUNT_ID,
                OWNER_ID,
                ASSISTANT_ID,
                OTHER_ACCOUNT_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.professionals (id, user_id, public_name)
                VALUES ($1, $2, 'Dr. Owner'), ($3, $4, 'Dr. Other')
                """,
                OWNER_PROF_ID,
                OWNER_ID,
                OTHER_PROF_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.account_professionals (account_id, professional_id, user_id)
                VALUES ($1, $2, $3), ($4, $5, $6)
                """,
                ACCOUNT_ID,
                OWNER_PROF_ID,
                OWNER_ID,
                OTHER_ACCOUNT_ID,
                OTHER_PROF_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.devices
                    (id, user_id, display_name, client_version, local_schema_version)
                VALUES
                    ($1, $2, 'OwnerPC', '1.0', 1),
                    ($3, $4, 'AsstPC', '1.0', 1),
                    ($5, $6, 'OtherPC', '1.0', 1)
                """,
                OWNER_DEVICE_ID,
                OWNER_ID,
                ASSISTANT_DEVICE_ID,
                ASSISTANT_ID,
                OTHER_DEVICE_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.account_device_accesses
                    (account_id, device_id, user_id, status, created_by_user_id, changed_by_user_id)
                VALUES
                    ($1, $2, $3, 'active', $3, $3),
                    ($1, $4, $5, 'active', $3, $3),
                    ($6, $7, $8, 'active', $8, $8)
                """,
                ACCOUNT_ID,
                OWNER_DEVICE_ID,
                OWNER_ID,
                ASSISTANT_DEVICE_ID,
                ASSISTANT_ID,
                OTHER_ACCOUNT_ID,
                OTHER_DEVICE_ID,
                OTHER_OWNER_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.device_tokens (id, device_id, user_id, secret_hash)
                VALUES ($1, $2, $3, $4), ($5, $6, $7, $8), ($9, $10, $11, $12)
                """,
                owner_tok_id,
                OWNER_DEVICE_ID,
                OWNER_ID,
                owner_fp,
                asst_tok_id,
                ASSISTANT_DEVICE_ID,
                ASSISTANT_ID,
                asst_fp,
                other_tok_id,
                OTHER_DEVICE_ID,
                OTHER_OWNER_ID,
                other_fp,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.platform_operators
                    (id, oidc_issuer, oidc_subject, display_name, actions)
                VALUES
                    ($1, 'fixture-op', 'reviewer', 'Reviewer', ARRAY['review']::text[]),
                    ($2, 'fixture-op', 'metrics', 'Metrics', ARRAY['metrics']::text[])
                """,
                REVIEWER_OP_ID,
                METRICS_OP_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.platform_operator_credentials (id, operator_id, token_hash)
                VALUES ($1, $2, $3), ($4, $5, $6)
                """,
                uuid7(),
                REVIEWER_OP_ID,
                reviewer_fp.hex(),
                uuid7(),
                METRICS_OP_ID,
                metrics_fp.hex(),
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.bcv_exchange_rates
                    (id, rate_date, rate_ves_per_usd, source, registered_by)
                VALUES ($1, $2, 50.000000, 'bcv', $3)
                """,
                BCV_RATE_ID,
                today,
                REVIEWER_OP_ID,
            )

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        self._audit_session_patch.stop()
        await self.admin.close()
        await self.engine.dispose()
        for acct in (str(ACCOUNT_ID), str(OTHER_ACCOUNT_ID)):
            folder = Path(storage_settings.STORAGE_ROOT) / acct
            if folder.is_dir():
                for item in folder.iterdir():
                    item.unlink()
                folder.rmdir()

    async def _seed_balance(self, account_id: UUID, available_micro_usd: int) -> None:
        now = datetime.now(UTC)
        await self.admin.execute(
            """
            INSERT INTO nightingale.ai_credit_balances
                (account_id, balance_micro_usd, reserved_micro_usd,
                 total_credited_micro_usd, total_billed_micro_usd, version,
                 created_at, updated_at)
            VALUES ($1, $2, 0, $2, 0, 1, $3, $3)
            ON CONFLICT (account_id) DO UPDATE
                SET balance_micro_usd = EXCLUDED.balance_micro_usd,
                    reserved_micro_usd = 0,
                    total_credited_micro_usd = EXCLUDED.total_credited_micro_usd,
                    total_billed_micro_usd = 0,
                    updated_at = EXCLUDED.updated_at
            """,
            account_id,
            available_micro_usd,
            now,
        )

    async def test_topup_quote_report_idempotency_approval_and_operator_summary(self):
        # USD quote 1:1
        async with self.sessions() as db:
            usd_quote = await get_topup_quote(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditsQuoteQuery(credit_usd=Decimal("10.00"), currency="USD"),
            )
            self.assertIsInstance(usd_quote, Ok)
            assert isinstance(usd_quote, Ok)
            self.assertEqual(usd_quote.value.amount_usd, Decimal("10.00"))
            self.assertEqual(usd_quote.value.credit_micro_usd, 10_000_000)
            self.assertEqual(usd_quote.value.fx_spread_bps, 0)

            # VES quote +20% spread over BCV 50.00 -> effective 60.00 -> 1200.00 VES for $20
            ves_quote = await get_topup_quote(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditsQuoteQuery(credit_usd=Decimal("20.00"), currency="VES"),
            )
            self.assertIsInstance(ves_quote, Ok)
            assert isinstance(ves_quote, Ok)
            self.assertEqual(ves_quote.value.bcv_rate_ves, Decimal("50.000000"))
            self.assertEqual(ves_quote.value.fx_spread_bps, 2000)
            self.assertEqual(ves_quote.value.effective_rate_ves, Decimal("60.000000"))
            self.assertEqual(ves_quote.value.amount_ves, Decimal("1200.00"))

        # Concurrent submit with same operation_id resolves idempotently
        ves_op_id = uuid7()
        ves_req = AiCreditTopupReportCreateRequest(
            operation_id=ves_op_id,
            credit_usd=Decimal("20.00"),
            payment_currency="VES",
            declared_paid_on=self.today,
            declared_amount=Decimal("1200.00"),
            declared_method="pago_movil",
            declared_reference_last4="1234",
        )

        async def _submit_once():
            async with self.sessions() as db:
                return await submit_topup_report(
                    db, self.owner_token, ACCOUNT_ID, ves_req
                )

        res1, res2 = await asyncio.gather(_submit_once(), _submit_once())
        self.assertIsInstance(res1, Ok)
        self.assertIsInstance(res2, Ok)

        # Same operation_id with altered payload -> IdempotencyConflict
        async with self.sessions() as db:
            conflict = await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                ves_req.model_copy(update={"declared_amount": Decimal("1000.00")}),
            )
            self.assertIsInstance(conflict, Err)
            assert isinstance(conflict, Err)
            self.assertIsInstance(conflict.error, IdempotencyConflict)

        # Assistant cannot submit topup report
        async with self.sessions() as db:
            denied = await submit_topup_report(
                db, self.assistant_token, ACCOUNT_ID, ves_req.model_copy(update={"operation_id": uuid7()})
            )
            self.assertIsInstance(denied, Err)
            assert isinstance(denied, Err)
            self.assertIsInstance(denied.error, AccessDenied)

        # Submit a USD report too
        usd_op_id = uuid7()
        async with self.sessions() as db:
            usd_report = await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=usd_op_id,
                    credit_usd=Decimal("10.00"),
                    payment_currency="USD",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("10.00"),
                    declared_method="zelle",
                ),
            )
            self.assertIsInstance(usd_report, Ok)

        # Reject a third report and verify idempotent replay + conflict
        rej_report_id = uuid7()
        async with self.sessions() as db:
            await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=rej_report_id,
                    credit_usd=Decimal("5.00"),
                    payment_currency="USD",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("5.00"),
                    declared_method="zelle",
                ),
            )
        rej_op_id = uuid7()
        async with self.sessions() as db:
            rej_res = await reject_topup_report(
                db,
                self.reviewer_token,
                rej_report_id,
                AiCreditTopupRejectionRequest(
                    operation_id=rej_op_id, expected_version=1, reason="unmatched ref"
                ),
            )
            self.assertIsInstance(rej_res, Ok)
            rej_dup = await reject_topup_report(
                db,
                self.reviewer_token,
                rej_report_id,
                AiCreditTopupRejectionRequest(
                    operation_id=rej_op_id, expected_version=1, reason="unmatched ref"
                ),
            )
            self.assertIsInstance(rej_dup, Ok)
            assert isinstance(rej_dup, Ok)
            self.assertTrue(rej_dup.value.duplicate)
            rej_conflict = await reject_topup_report(
                db,
                self.reviewer_token,
                rej_report_id,
                AiCreditTopupRejectionRequest(
                    operation_id=rej_op_id, expected_version=1, reason="different"
                ),
            )
            self.assertIsInstance(rej_conflict, Err)
            assert isinstance(rej_conflict, Err)
            self.assertIsInstance(rej_conflict.error, IdempotencyConflict)

        # Wrong verified amount rejected as PaymentMismatch
        approve_ves_op = uuid7()
        async with self.sessions() as db:
            mismatch = await approve_topup_report(
                db,
                self.reviewer_token,
                ves_op_id,
                AiCreditTopupApprovalRequest(
                    operation_id=approve_ves_op,
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=Decimal("1000.00"),
                ),
            )
            self.assertIsInstance(mismatch, Err)
            assert isinstance(mismatch, Err)
            self.assertIsInstance(mismatch.error, PaymentMismatch)

        # Approve VES report and test idempotent replay + conflict + reused op id
        async with self.sessions() as db:
            approved_ves = await approve_topup_report(
                db,
                self.reviewer_token,
                ves_op_id,
                AiCreditTopupApprovalRequest(
                    operation_id=approve_ves_op,
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=Decimal("1200.00"),
                ),
            )
            self.assertIsInstance(approved_ves, Ok)
            assert isinstance(approved_ves, Ok)
            self.assertEqual(approved_ves.value.credited_micro_usd, 20_000_000)
            self.assertFalse(approved_ves.value.duplicate)

            dup_ves = await approve_topup_report(
                db,
                self.reviewer_token,
                ves_op_id,
                AiCreditTopupApprovalRequest(
                    operation_id=approve_ves_op,
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=Decimal("1200.00"),
                ),
            )
            self.assertIsInstance(dup_ves, Ok)
            assert isinstance(dup_ves, Ok)
            self.assertTrue(dup_ves.value.duplicate)

            conflict_dup = await approve_topup_report(
                db,
                self.reviewer_token,
                ves_op_id,
                AiCreditTopupApprovalRequest(
                    operation_id=approve_ves_op,
                    expected_version=1,
                    verified_paid_on=self.today - timedelta(days=1),
                    verified_amount=Decimal("1200.00"),
                ),
            )
            self.assertIsInstance(conflict_dup, Err)
            assert isinstance(conflict_dup, Err)
            self.assertIsInstance(conflict_dup.error, IdempotencyConflict)

            reused_op = await approve_topup_report(
                db,
                self.reviewer_token,
                usd_op_id,
                AiCreditTopupApprovalRequest(
                    operation_id=approve_ves_op,
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=Decimal("10.00"),
                ),
            )
            self.assertIsInstance(reused_op, Err)
            assert isinstance(reused_op, Err)
            self.assertIsInstance(reused_op.error, IdempotencyConflict)

            approved_usd = await approve_topup_report(
                db,
                self.reviewer_token,
                usd_op_id,
                AiCreditTopupApprovalRequest(
                    operation_id=uuid7(),
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=Decimal("10.00"),
                ),
            )
            self.assertIsInstance(approved_usd, Ok)

            # Metrics operator cannot review; reviewer cannot read metrics
            denied_metrics = await get_operator_ai_credits_summary(
                db, self.reviewer_token
            )
            self.assertIsInstance(denied_metrics, Err)
            assert isinstance(denied_metrics, Err)
            self.assertIsInstance(denied_metrics.error, AccessDenied)

            # Non-existent account returns AccountNotFound on operator ledger
            missing = await list_operator_account_ledger(
                db,
                self.metrics_token,
                uuid7(),
                entry_kind=None,
                status=None,
                page=1,
                shows=20,
            )
            self.assertIsInstance(missing, Err)
            assert isinstance(missing, Err)
            self.assertIsInstance(missing.error, AccountNotFound)

            summary = await get_operator_ai_credits_summary(db, self.metrics_token)
            self.assertIsInstance(summary, Ok)
            assert isinstance(summary, Ok)
            s = summary.value
            self.assertEqual(s.total_collected_usd, Decimal("10.00"))
            self.assertEqual(s.total_collected_ves, Decimal("1200.00"))
            self.assertEqual(s.total_ves_bcv_equivalent_ves, Decimal("1000.00"))
            self.assertEqual(s.total_ves_fx_spread_ves, Decimal("200.00"))
            self.assertEqual(s.approved_usd_topup_count, 1)
            self.assertEqual(s.approved_ves_topup_count, 1)
            self.assertEqual(s.total_credited_micro_usd, 30_000_000)
            self.assertEqual(s.total_outstanding_balance_micro_usd, 30_000_000)
            self.assertEqual(s.total_liability_micro_usd, 30_000_000)

    async def test_concurrent_completions_prevent_overdraft_and_enforce_d03(self):
        # Reserve for openai/gpt-6-luna with short prompt and max_tokens=200
        req_base = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="openai",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content="Hola")],
            max_tokens=200,
        )
        single_reserve = estimate_worst_case_reservation_micro_usd(
            "openai/gpt-6-luna",
            total_input_chars=4,
            message_count=1,
            max_tokens=200,
            markup_bps=2000,
        )
        await self._seed_balance(ACCOUNT_ID, single_reserve + 5)

        started = asyncio.Event()
        release = asyncio.Event()
        tx_states_during_upstream: list[bool] = []
        active_db_ref: dict[str, object] = {}
        calls = 0

        async def fake_openrouter(**kwargs):
            nonlocal calls
            calls += 1
            db_in_flight = active_db_ref.get("db")
            if db_in_flight is not None:
                tx_states_during_upstream.append(db_in_flight.in_transaction())
            started.set()
            await release.wait()
            return OpenRouterCompletionResult(
                generation_id="gen-conc-1",
                content="Respuesta segura",
                finish_reason="stop",
                prompt_tokens=10,
                completion_tokens=20,
                provider_cost_usd=Decimal("0.000010"),
            )

        async def _run_call(req: AiCompletionRequest, token: str):
            async with self.sessions() as db:
                if token == self.assistant_token:
                    active_db_ref["db"] = db
                res = await complete_ai_request(db, token, ACCOUNT_ID, req)
                tx_states_during_upstream.append(db.in_transaction())
                return res

        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(
                openrouter_client, "create_chat_completion", side_effect=fake_openrouter
            ),
        ):
            t1 = asyncio.create_task(_run_call(req_base, self.assistant_token))
            await asyncio.wait_for(started.wait(), timeout=10)
            t2 = asyncio.create_task(
                _run_call(
                    req_base.model_copy(update={"request_id": uuid7()}),
                    self.owner_token,
                )
            )
            t_dup = asyncio.create_task(_run_call(req_base, self.owner_token))
            res2, res_dup = await asyncio.wait_for(
                asyncio.gather(t2, t_dup), timeout=10
            )
            release.set()
            res1 = await asyncio.wait_for(t1, timeout=10)

        self.assertEqual(calls, 1)
        self.assertIsInstance(res1, Ok)
        self.assertIsInstance(res2, Err)
        assert isinstance(res2, Err)
        self.assertIsInstance(res2.error, InsufficientCredits)
        self.assertIsInstance(res_dup, Err)
        assert isinstance(res_dup, Err)
        self.assertIsInstance(res_dup.error, RequestInFlight)
        self.assertGreaterEqual(len(tx_states_during_upstream), 2)
        self.assertTrue(all(not in_tx for in_tx in tx_states_during_upstream))

        # Replay settled request_id returns duplicate=True without calling OpenRouter again
        async with self.sessions() as db:
            with patch.object(
                api_settings, "openrouter_api_key", SecretStr("sk-or-test")
            ):
                replay = await complete_ai_request(
                    db, self.owner_token, ACCOUNT_ID, req_base
                )
        self.assertIsInstance(replay, Ok)
        assert isinstance(replay, Ok)
        self.assertTrue(replay.value.duplicate)
        self.assertIsNone(replay.value.content)
        self.assertEqual(replay.value.billed_micro_usd, 12)

        # Cross-account isolation on same request_id
        async with self.sessions() as db:
            with patch.object(
                api_settings, "openrouter_api_key", SecretStr("sk-or-test")
            ):
                cross = await complete_ai_request(
                    db, self.other_owner_token, OTHER_ACCOUNT_ID, req_base
                )
        self.assertIsInstance(cross, Err)
        assert isinstance(cross, Err)
        self.assertIsInstance(cross.error, IdempotencyConflict)

    async def test_ttl_reconciliation_ledger_immutability_and_overrun_without_503(self):
        await self._seed_balance(ACCOUNT_ID, 1_000)
        expired_id = uuid7()
        expired_req_id = uuid7()
        past = datetime.now(UTC) - timedelta(minutes=10)
        await self.admin.execute(
            """
            UPDATE nightingale.ai_credit_balances
                SET balance_micro_usd = 600, reserved_micro_usd = 400
                WHERE account_id = $1
            """,
            ACCOUNT_ID,
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.ai_credit_ledger
                (id, account_id, entry_kind, status, request_id,
                 provider_preference, task_kind, model_slug,
                 reserved_micro_usd, markup_bps, balance_after_micro_usd,
                 actor_user_id, expires_at, created_at, updated_at)
            VALUES ($1, $2, 'usage', 'pending', $3,
                    'openai', 'fast', 'openai/gpt-6-luna',
                    400, 2000, 1000,
                    $4, $5, $5, $5)
            """,
            expired_id,
            ACCOUNT_ID,
            expired_req_id,
            OWNER_ID,
            past,
        )

        async with self.sessions() as db:
            released_first = await reconcile_all_expired_reservations(db)
        async with self.sessions() as db:
            released_second = await reconcile_all_expired_reservations(db)
        self.assertEqual(released_first, 1)
        self.assertEqual(released_second, 0)

        async with self.sessions() as db:
            bal = await get_account_balance(db, self.owner_token, ACCOUNT_ID)
        self.assertIsInstance(bal, Ok)
        assert isinstance(bal, Ok)
        self.assertEqual(bal.value.available_micro_usd, 1_000)
        self.assertEqual(bal.value.reserved_micro_usd, 0)

        # Finalized ledger rows are immutable (SQLSTATE 22023)
        with self.assertRaises(asyncpg.PostgresError) as pg_err:
            await self.admin.execute(
                "UPDATE nightingale.ai_credit_ledger SET billed_micro_usd = 10 WHERE id = $1",
                expired_id,
            )
        self.assertEqual(pg_err.exception.sqlstate, "22023")

        with self.assertRaises(asyncpg.PostgresError) as del_err:
            await self.admin.execute(
                "DELETE FROM nightingale.ai_credit_ledger WHERE id = $1", expired_id
            )
        self.assertEqual(del_err.exception.sqlstate, "22023")

        # Overrun where billed > total balance -> caps balance at 0, logs uncollected without PII
        sentinel_prompt = "DIAGNOSTICO-SECRETO-ALFA-7788"
        sentinel_reply = "RESPUESTA-CLINICA-OMEGA-9900"
        log_handler = _LogCaptureHandler()
        logging.getLogger("src.api.ai_credits.application.proxy_cases").addHandler(
            log_handler
        )

        async def expensive_completion(**kwargs):
            return OpenRouterCompletionResult(
                generation_id="gen-overrun-1",
                content=sentinel_reply,
                finish_reason="stop",
                prompt_tokens=100,
                completion_tokens=100,
                provider_cost_usd=Decimal("0.010000"),  # 10,000 micro-USD (+20% = 12,000)
            )

        overrun_req = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="openai",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content=sentinel_prompt)],
            max_tokens=100,
        )
        try:
            with (
                patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
                patch.object(
                    openrouter_client,
                    "create_chat_completion",
                    side_effect=expensive_completion,
                ),
            ):
                async with self.sessions() as db:
                    over_res = await complete_ai_request(
                        db, self.owner_token, ACCOUNT_ID, overrun_req
                    )
        finally:
            logging.getLogger(
                "src.api.ai_credits.application.proxy_cases"
            ).removeHandler(log_handler)

        self.assertIsInstance(over_res, Ok)
        assert isinstance(over_res, Ok)
        self.assertEqual(over_res.value.balance_after_micro_usd, 0)
        self.assertEqual(over_res.value.billed_micro_usd, 12_000)

        row = await self.admin.fetchrow(
            """
            SELECT provider_cost_micro_usd, billed_micro_usd, margin_micro_usd,
                   uncollected_micro_usd, balance_after_micro_usd
            FROM nightingale.ai_credit_ledger
            WHERE request_id = $1
            """,
            overrun_req.request_id,
        )
        self.assertEqual(row["provider_cost_micro_usd"], 10_000)
        self.assertEqual(row["billed_micro_usd"], 12_000)
        self.assertEqual(row["margin_micro_usd"], 2_000)
        self.assertEqual(row["uncollected_micro_usd"], 11_000)
        self.assertEqual(row["balance_after_micro_usd"], 0)

        # Verify zero PII/prompts in logs and database
        self.assertTrue(any("uncollected_micro_usd=11000" in m for m in log_handler.messages))
        for msg in log_handler.messages:
            self.assertNotIn(sentinel_prompt, msg)
            self.assertNotIn(sentinel_reply, msg)
        ledger_dump = str(
            await self.admin.fetch("SELECT * FROM nightingale.ai_credit_ledger")
        )
        self.assertNotIn(sentinel_prompt, ledger_dump)
        self.assertNotIn(sentinel_reply, ledger_dump)
        audit_dump = str(
            await self.admin.fetch("SELECT * FROM nightingale.audit_events")
        )
        self.assertNotIn(sentinel_prompt, audit_dump)
        self.assertNotIn(sentinel_reply, audit_dump)

        # Balance invariant: available + reserved == credited - collected
        bal_row = await self.admin.fetchrow(
            "SELECT * FROM nightingale.ai_credit_balances WHERE account_id = $1",
            ACCOUNT_ID,
        )
        self.assertEqual(bal_row["balance_micro_usd"], 0)
        self.assertEqual(bal_row["total_billed_micro_usd"], 1_000)

        # Account ledger hides internal cost/margin/slugs; operator ledger & summary reconcile exactly
        async with self.sessions() as db:
            acct_ledger = await list_account_ledger(
                db,
                self.owner_token,
                ACCOUNT_ID,
                entry_kind=None,
                status=None,
                page=1,
                shows=20,
            )
            op_ledger = await list_operator_account_ledger(
                db,
                self.metrics_token,
                ACCOUNT_ID,
                entry_kind=None,
                status=None,
                page=1,
                shows=20,
            )
            summary = await get_operator_ai_credits_summary(db, self.metrics_token)

        self.assertIsInstance(acct_ledger, Ok)
        self.assertIsInstance(op_ledger, Ok)
        self.assertIsInstance(summary, Ok)
        assert isinstance(acct_ledger, Ok)
        assert isinstance(op_ledger, Ok)
        assert isinstance(summary, Ok)
        self.assertEqual(acct_ledger.value.total, 2)
        self.assertEqual(op_ledger.value.total, 2)
        settled_op = next(i for i in op_ledger.value.items if i.status == "settled")
        self.assertEqual(settled_op.model_slug, "openai/gpt-6-luna")
        self.assertEqual(settled_op.openrouter_generation_id, "gen-overrun-1")
        self.assertEqual(settled_op.uncollected_micro_usd, 11_000)
        s = summary.value
        self.assertEqual(
            s.total_billed_micro_usd,
            s.total_provider_cost_micro_usd + s.total_margin_micro_usd,
        )
        self.assertEqual(
            s.total_liability_micro_usd,
            s.total_credited_micro_usd
            - (s.total_billed_micro_usd - s.total_uncollected_micro_usd),
        )
        self.assertEqual(len(s.usage_by_model), 1)
        self.assertEqual(s.usage_by_model[0].model_slug, "openai/gpt-6-luna")

    async def test_partial_overrun_fallback_pricing_cancelled_and_inactive_account(self):
        # Partial overrun covered by remaining available balance -> uncollected == 0
        await self._seed_balance(ACCOUNT_ID, 20_000)
        req_over = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="openai",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content="hi")],
            max_tokens=100,
        )

        async def mid_cost(**kwargs):
            return OpenRouterCompletionResult(
                generation_id="gen-partial-overrun",
                content="ok",
                finish_reason="stop",
                prompt_tokens=10,
                completion_tokens=10,
                provider_cost_usd=Decimal("0.005000"),  # 5,000 + 20% = 6,000 (> reserve)
            )

        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(
                openrouter_client, "create_chat_completion", side_effect=mid_cost
            ),
        ):
            async with self.sessions() as db:
                res_over = await complete_ai_request(
                    db, self.owner_token, ACCOUNT_ID, req_over
                )
        self.assertIsInstance(res_over, Ok)
        assert isinstance(res_over, Ok)
        self.assertEqual(res_over.value.billed_micro_usd, 6_000)
        self.assertEqual(res_over.value.balance_after_micro_usd, 14_000)
        row_over = await self.admin.fetchrow(
            "SELECT uncollected_micro_usd, margin_micro_usd FROM nightingale.ai_credit_ledger WHERE request_id = $1",
            req_over.request_id,
        )
        self.assertEqual(row_over["uncollected_micro_usd"], 0)
        self.assertEqual(row_over["margin_micro_usd"], 1_000)

        # Fallback deterministic pricing when provider_cost_usd is None
        req_fallback = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="google",
            task_kind="deep",
            messages=[AiProxyMessage(role="user", content="hello")],
            max_tokens=100,
        )

        async def no_cost(**kwargs):
            return OpenRouterCompletionResult(
                generation_id="gen-fallback",
                content="ok",
                finish_reason="stop",
                prompt_tokens=1000,
                completion_tokens=200,
                provider_cost_usd=None,  # 1500 + 1500 = 3000 -> +20% = 3600
            )

        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(
                openrouter_client, "create_chat_completion", side_effect=no_cost
            ),
        ):
            async with self.sessions() as db:
                res_fb = await complete_ai_request(
                    db, self.owner_token, ACCOUNT_ID, req_fallback
                )
        self.assertIsInstance(res_fb, Ok)
        assert isinstance(res_fb, Ok)
        self.assertEqual(res_fb.value.billed_micro_usd, 3_600)
        self.assertEqual(res_fb.value.balance_after_micro_usd, 10_400)

        # CancelledError during upstream call releases reservation cleanly
        req_cancel = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="openai",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content="cancel")],
            max_tokens=100,
        )

        async def raise_cancel(**kwargs):
            raise asyncio.CancelledError()

        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(
                openrouter_client, "create_chat_completion", side_effect=raise_cancel
            ),
        ):
            with self.assertRaises(asyncio.CancelledError):
                async with self.sessions() as db:
                    await complete_ai_request(
                        db, self.owner_token, ACCOUNT_ID, req_cancel
                    )

        async with self.sessions() as db:
            bal_after_cancel = await get_account_balance(
                db, self.owner_token, ACCOUNT_ID
            )
        assert isinstance(bal_after_cancel, Ok)
        self.assertEqual(bal_after_cancel.value.available_micro_usd, 10_400)
        self.assertEqual(bal_after_cancel.value.reserved_micro_usd, 0)

        # Inactive account blocks completions with AccessDenied
        await self.admin.execute(
            "UPDATE nightingale.accounts SET status = 'inactive' WHERE id = $1",
            ACCOUNT_ID,
        )
        with patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")):
            async with self.sessions() as db:
                inact = await complete_ai_request(
                    db,
                    self.owner_token,
                    ACCOUNT_ID,
                    req_cancel.model_copy(update={"request_id": uuid7()}),
                )
        self.assertIsInstance(inact, Err)
        assert isinstance(inact, Err)
        self.assertIsInstance(inact.error, AccessDenied)

    async def test_failed_and_cancelled_calls_release_reservation_and_subscription_gate(self):
        await self._seed_balance(ACCOUNT_ID, 5_000)
        req_fail = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="google",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content="test fail")],
            max_tokens=100,
        )
        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")),
            patch.object(
                openrouter_client,
                "create_chat_completion",
                side_effect=OpenRouterError("upstream_timeout"),
            ),
        ):
            async with self.sessions() as db:
                err_res = await complete_ai_request(
                    db, self.owner_token, ACCOUNT_ID, req_fail
                )
        self.assertIsInstance(err_res, Err)
        assert isinstance(err_res, Err)
        self.assertIsInstance(err_res.error, AiProviderError)
        self.assertEqual(err_res.error.code, "upstream_timeout")

        async with self.sessions() as db:
            bal = await get_account_balance(db, self.owner_token, ACCOUNT_ID)
        assert isinstance(bal, Ok)
        self.assertEqual(bal.value.available_micro_usd, 5_000)
        self.assertEqual(bal.value.reserved_micro_usd, 0)

        # Suspended subscription blocks completions with CommerciallySuspended
        await self.admin.execute(
            """
            INSERT INTO nightingale.subscription_plans (id, code, name, description)
            VALUES ($1, 'independent', 'Ind', 'Ind')
            """,
            PLAN_ID,
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.subscription_plan_versions
                (id, plan_id, version, seat_limit, price_30d_usd, price_year_usd)
            VALUES ($1, $2, 1, 2, 18.00, 100.00)
            """,
            PLAN_VERSION_ID,
            PLAN_ID,
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.account_subscriptions (id, account_id, plan_version_id, status)
            VALUES ($1, $2, $3, 'suspended')
            """,
            SUBSCRIPTION_ID,
            ACCOUNT_ID,
            PLAN_VERSION_ID,
        )
        pay_report_id = uuid7()
        await self.admin.execute(
            """
            INSERT INTO nightingale.payment_reports
                (id, account_id, subscription_id, plan_version_id, periodicity,
                 status, declared_paid_on, declared_amount, declared_currency,
                 declared_method, submitted_by)
            VALUES ($1, $2, $3, $4, 'days_30', 'approved', $5, 18.00, 'USD', 'zelle', $6)
            """,
            pay_report_id,
            ACCOUNT_ID,
            SUBSCRIPTION_ID,
            PLAN_VERSION_ID,
            self.today - timedelta(days=60),
            OWNER_ID,
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.subscription_reviews
                (id, report_id, operator_id, decision, verified_paid_on,
                 verified_amount, verified_currency)
            VALUES ($1, $2, $3, 'approved', $4, 18.00, 'USD')
            """,
            REVIEW_OP_ID,
            pay_report_id,
            REVIEWER_OP_ID,
            self.today - timedelta(days=60),
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.subscription_periods
                (id, subscription_id, plan_version_id, periodicity, starts_at,
                 ends_at, sequence, origin_review_id)
            VALUES ($1, $2, $3, 'days_30', $4, $5, 1, $6)
            """,
            uuid7(),
            SUBSCRIPTION_ID,
            PLAN_VERSION_ID,
            datetime.now(UTC) - timedelta(days=60),
            datetime.now(UTC) - timedelta(days=30),
            REVIEW_OP_ID,
        )
        with patch.object(api_settings, "openrouter_api_key", SecretStr("sk-or-test")):
            async with self.sessions() as db:
                susp = await complete_ai_request(
                    db,
                    self.owner_token,
                    ACCOUNT_ID,
                    req_fail.model_copy(update={"request_id": uuid7()}),
                )
        self.assertIsInstance(susp, Err)
        assert isinstance(susp, Err)
        self.assertIsInstance(susp.error, CommerciallySuspended)

    async def test_evidence_multipart_body_limits_headers_and_compensation(self):
        report_id = uuid7()
        async with self.sessions() as db:
            created = await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=report_id,
                    credit_usd=Decimal("10.00"),
                    payment_currency="USD",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("10.00"),
                    declared_method="zelle",
                ),
            )
            self.assertIsInstance(created, Ok)

        async def override_get_db():
            async with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        headers = {"Authorization": f"Bearer {self.owner_token}"}
        path = f"/v1/accounts/{ACCOUNT_ID}/ai-credits/topup-reports/{report_id}/evidence"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            # Non-UUID segment & trailing newline rejected at default 1 MiB limit -> 413
            big_dummy = PNG_HEADER + b"a" * (1_200_000)
            bad_path_res = await client.post(
                f"/v1/accounts/not-a-uuid/ai-credits/topup-reports/{report_id}/evidence",
                headers=headers,
                files={"file": ("cap.png", big_dummy, "image/png")},
            )
            self.assertEqual(bad_path_res.status_code, 413)

            # Test trailing newline (\Z anchor) directly at ASGI scope level
            from src.application import PathAwareBodyLimitMiddleware

            sent_messages: list[dict[str, object]] = []

            async def dummy_app(scope, receive, send):
                await receive()
                await send({"type": "http.response.start", "status": 200, "headers": []})
                await send({"type": "http.response.body", "body": b""})

            async def big_receive():
                return {"type": "http.request", "body": big_dummy, "more_body": False}

            async def capture_send(message):
                sent_messages.append(message)

            mw = PathAwareBodyLimitMiddleware(
                dummy_app,
                default_max_bytes=1024 * 1024,
                upload_max_bytes=MAX_EVIDENCE_BODY_BYTES,
            )
            await mw(
                {
                    "type": "http",
                    "method": "POST",
                    "path": path + "\n",
                    "headers": [(b"content-length", str(len(big_dummy)).encode())],
                },
                big_receive,
                capture_send,
            )
            self.assertEqual(sent_messages[0]["status"], 413)

            # Invalid signature -> 422
            bad_sig = await client.post(
                path,
                headers=headers,
                files={"file": ("bad.bin", b"not-a-valid-image", "image/png")},
            )
            self.assertEqual(bad_sig.status_code, 422)

            # > 5 MiB (5 MiB + 1 B) -> 413
            over_file = PNG_HEADER + b"x" * (EVIDENCE_MAX_BYTES + 1 - len(PNG_HEADER))
            over_res = await client.post(
                path,
                headers=headers,
                files={"file": ("big.png", over_file, "image/png")},
            )
            self.assertEqual(over_res.status_code, 413)
            self.assertEqual(over_res.json()["code"], "EVIDENCE_TOO_LARGE")

            # > 6 MiB body limit -> 413 REQUEST_TOO_LARGE
            over_body = PNG_HEADER + b"x" * (MAX_EVIDENCE_BODY_BYTES + 1024)
            over_body_res = await client.post(
                path,
                headers=headers,
                files={"file": ("huge.png", over_body, "image/png")},
            )
            self.assertEqual(over_body_res.status_code, 413)
            self.assertEqual(over_body_res.json()["code"], "REQUEST_TOO_LARGE")

            # > 1 MiB and <= 5 MiB accepted -> 201 with security headers
            valid_png = PNG_HEADER + b"z" * (2 * 1024 * 1024)
            ok_res = await client.post(
                path,
                headers=headers,
                files={"file": ("receipt.png", valid_png, "image/png")},
            )
            self.assertEqual(ok_res.status_code, 201)
            self.assertEqual(ok_res.headers.get("cache-control"), "no-store")
            self.assertEqual(ok_res.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(
                ok_res.json()["sha256"], hashlib.sha256(valid_png).hexdigest()
            )

            # Download headers
            dl_res = await client.get(path, headers=headers)
            self.assertEqual(dl_res.status_code, 200)
            self.assertEqual(dl_res.headers.get("cache-control"), "no-store")
            self.assertEqual(dl_res.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(dl_res.content, valid_png)

        # Compensation deletes orphan object outside transaction(db) when DB insert conflicts
        report_id_2 = uuid7()
        async with self.sessions() as db:
            await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=report_id_2,
                    credit_usd=Decimal("10.00"),
                    payment_currency="USD",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("10.00"),
                    declared_method="zelle",
                ),
            )
        deleted_keys: list[str] = []
        orig_delete = report_storage.delete

        async def track_delete(key: str) -> None:
            deleted_keys.append(key)
            await orig_delete(key)

        from src.api.ai_credits.repository.dao import dao_ai_credit_topup_evidences
        from src.core.db import DAOIntegrityError

        with (
            patch.object(report_storage, "delete", side_effect=track_delete),
            patch.object(
                dao_ai_credit_topup_evidences,
                "create",
                side_effect=DAOIntegrityError("dup"),
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                comp_res = await client.post(
                    f"/v1/accounts/{ACCOUNT_ID}/ai-credits/topup-reports/{report_id_2}/evidence",
                    headers=headers,
                    files={"file": ("dup.png", PNG_HEADER + b"1234", "image/png")},
                )
        self.assertEqual(comp_res.status_code, 409)
        self.assertEqual(comp_res.json()["code"], "EVIDENCE_ALREADY_PRESENT")
        self.assertEqual(len(deleted_keys), 1)
        self.assertFalse(Path(deleted_keys[0]).exists())

    async def test_http_routes_error_codes_headers_and_operator_flows(self):
        async def override_get_db():
            async with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        owner_headers = {"Authorization": f"Bearer {self.owner_token}"}
        op_rev_headers = {"Authorization": f"Bearer {self.reviewer_token}"}
        op_met_headers = {"Authorization": f"Bearer {self.metrics_token}"}
        base = f"/v1/accounts/{ACCOUNT_ID}/ai-credits"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            # Missing API key -> 503 AI_PROVIDER_NOT_CONFIGURED (and NO 0-balance row created)
            req_body = {
                "requestId": str(uuid7()),
                "providerPreference": "openai",
                "taskKind": "fast",
                "messages": [{"role": "user", "content": "  keep ws  "}],
                "maxTokens": 100,
            }
            with patch.object(api_settings, "openrouter_api_key", None):
                r_unconf = await client.post(
                    f"{base}/completions", headers=owner_headers, json=req_body
                )
            self.assertEqual(r_unconf.status_code, 503)
            self.assertEqual(
                r_unconf.json()["code"], "AI_PROVIDER_NOT_CONFIGURED"
            )
            self.assertEqual(
                await self.admin.fetchval(
                    "SELECT count(*) FROM nightingale.ai_credit_balances WHERE account_id = $1",
                    ACCOUNT_ID,
                ),
                0,
            )

            # 401 without auth
            r_401 = await client.post(f"{base}/completions", json=req_body)
            self.assertEqual(r_401.status_code, 401)

            # 402 INSUFFICIENT_AI_CREDITS (and NO 0-balance row created)
            with patch.object(api_settings, "openrouter_api_key", SecretStr("sk-test")):
                r_402 = await client.post(
                    f"{base}/completions", headers=owner_headers, json=req_body
                )
            self.assertEqual(r_402.status_code, 402)
            self.assertEqual(r_402.json()["code"], "INSUFFICIENT_AI_CREDITS")
            self.assertEqual(
                await self.admin.fetchval(
                    "SELECT count(*) FROM nightingale.ai_credit_balances WHERE account_id = $1",
                    ACCOUNT_ID,
                ),
                0,
            )

            # 404 cross-account
            r_404 = await client.get(
                f"/v1/accounts/{OTHER_ACCOUNT_ID}/ai-credits/balance",
                headers=owner_headers,
            )
            self.assertEqual(r_404.status_code, 404)

            # Seed balance and verify 200 + Cache-Control: no-store + upstream error code mappings
            await self._seed_balance(ACCOUNT_ID, 50_000)
            ok_reply = OpenRouterCompletionResult(
                generation_id="gen-http-1",
                content="  ok  ",
                finish_reason="stop",
                prompt_tokens=10,
                completion_tokens=10,
                provider_cost_usd=Decimal("0.000100"),
            )
            with (
                patch.object(api_settings, "openrouter_api_key", SecretStr("sk-test")),
                patch.object(
                    openrouter_client, "create_chat_completion", return_value=ok_reply
                ),
            ):
                r_ok = await client.post(
                    f"{base}/completions", headers=owner_headers, json=req_body
                )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.headers.get("cache-control"), "no-store")
            self.assertEqual(r_ok.json()["content"], "  ok  ")
            self.assertEqual(r_ok.json()["billedMicroUsd"], 120)

            for upstream_code, expected_status, expected_api_code in (
                ("upstream_rate_limited", 429, "AI_PROVIDER_RATE_LIMITED"),
                ("upstream_zdr_unavailable", 503, "AI_PROVIDER_ZDR_UNAVAILABLE"),
                ("upstream_timeout", 503, "AI_PROVIDER_TIMEOUT"),
                ("upstream_error", 502, "AI_PROVIDER_ERROR"),
            ):
                with (
                    patch.object(
                        api_settings, "openrouter_api_key", SecretStr("sk-test")
                    ),
                    patch.object(
                        openrouter_client,
                        "create_chat_completion",
                        side_effect=OpenRouterError(upstream_code),
                    ),
                ):
                    r_err = await client.post(
                        f"{base}/completions",
                        headers=owner_headers,
                        json={**req_body, "requestId": str(uuid7())},
                    )
                self.assertEqual(r_err.status_code, expected_status)
                self.assertEqual(r_err.json()["code"], expected_api_code)

            # RequestInFlight -> 409 REQUEST_IN_FLIGHT
            inflight_id = uuid7()
            past_exp = datetime.now(UTC) + timedelta(minutes=5)
            await self.admin.execute(
                """
                UPDATE nightingale.ai_credit_balances
                    SET balance_micro_usd = balance_micro_usd - 50,
                        reserved_micro_usd = reserved_micro_usd + 50
                    WHERE account_id = $1
                """,
                ACCOUNT_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.ai_credit_ledger
                    (id, account_id, entry_kind, status, request_id,
                     provider_preference, task_kind, model_slug,
                     reserved_micro_usd, markup_bps, balance_after_micro_usd,
                     actor_user_id, expires_at)
                VALUES ($1, $2, 'usage', 'pending', $3,
                        'openai', 'fast', 'openai/gpt-6-luna',
                        50, 2000, 49880, $4, $5)
                """,
                uuid7(),
                ACCOUNT_ID,
                inflight_id,
                OWNER_ID,
                past_exp,
            )
            with patch.object(api_settings, "openrouter_api_key", SecretStr("sk-test")):
                r_inf = await client.post(
                    f"{base}/completions",
                    headers=owner_headers,
                    json={**req_body, "requestId": str(inflight_id)},
                )
            self.assertEqual(r_inf.status_code, 409)
            self.assertEqual(r_inf.json()["code"], "REQUEST_IN_FLIGHT")

            # list_account_ledger reconciles expired pending reservation
            exp_id = uuid7()
            past = datetime.now(UTC) - timedelta(minutes=5)
            await self.admin.execute(
                """
                UPDATE nightingale.ai_credit_balances
                    SET balance_micro_usd = balance_micro_usd - 40,
                        reserved_micro_usd = reserved_micro_usd + 40
                    WHERE account_id = $1
                """,
                ACCOUNT_ID,
            )
            await self.admin.execute(
                """
                INSERT INTO nightingale.ai_credit_ledger
                    (id, account_id, entry_kind, status, request_id,
                     provider_preference, task_kind, model_slug,
                     reserved_micro_usd, markup_bps, balance_after_micro_usd,
                     actor_user_id, expires_at, created_at, updated_at)
                VALUES ($1, $2, 'usage', 'pending', $3,
                        'openai', 'fast', 'openai/gpt-6-luna',
                        40, 2000, 49880, $4, $5, $5, $5)
                """,
                exp_id,
                ACCOUNT_ID,
                uuid7(),
                OWNER_ID,
                past,
            )
            r_ledger = await client.get(f"{base}/ledger", headers=owner_headers)
            self.assertEqual(r_ledger.status_code, 200)
            statuses = {i["entryId"]: i["status"] for i in r_ledger.json()["items"]}
            self.assertEqual(statuses[str(exp_id)], "expired")

            # Quote + topup + operator endpoints
            r_quote = await client.get(
                f"{base}/quote?creditUsd=20.00&currency=VES", headers=owner_headers
            )
            self.assertEqual(r_quote.status_code, 200)
            self.assertEqual(r_quote.json()["amountVes"], "1200.00")

            rep_id = uuid7()
            r_sub = await client.post(
                f"{base}/topup-reports",
                headers=owner_headers,
                json={
                    "operationId": str(rep_id),
                    "creditUsd": "20.00",
                    "paymentCurrency": "VES",
                    "declaredPaidOn": self.today.isoformat(),
                    "declaredAmount": "1200.00",
                    "declaredMethod": "pago_movil",
                },
            )
            self.assertEqual(r_sub.status_code, 201)
            r_list = await client.get(f"{base}/topup-reports", headers=owner_headers)
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(r_list.json()["total"], 1)
            r_det = await client.get(
                f"{base}/topup-reports/{rep_id}", headers=owner_headers
            )
            self.assertEqual(r_det.status_code, 200)

            # Upload PDF and download via operator route verifying headers & D03 outside tx
            pdf_bytes = b"%PDF-1.4\nfixture-ai-credits"
            r_ev = await client.post(
                f"{base}/topup-reports/{rep_id}/evidence",
                headers=owner_headers,
                files={"file": ("proof.pdf", pdf_bytes, "application/pdf")},
            )
            self.assertEqual(r_ev.status_code, 201)
            r_op_list = await client.get(
                "/v1/operator/ai-credits/topup-reports", headers=op_rev_headers
            )
            self.assertEqual(r_op_list.status_code, 200)
            r_op_det = await client.get(
                f"/v1/operator/ai-credits/topup-reports/{rep_id}",
                headers=op_rev_headers,
            )
            self.assertEqual(r_op_det.status_code, 200)
            r_op_ev = await client.get(
                f"/v1/operator/ai-credits/topup-reports/{rep_id}/evidence",
                headers=op_rev_headers,
            )
            self.assertEqual(r_op_ev.status_code, 200)
            self.assertEqual(r_op_ev.headers.get("cache-control"), "no-store")
            self.assertEqual(r_op_ev.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(r_op_ev.content, pdf_bytes)
            r_op_sum = await client.get(
                "/v1/operator/ai-credits/summary", headers=op_met_headers
            )
            self.assertEqual(r_op_sum.status_code, 200)
            r_op_led = await client.get(
                f"/v1/operator/ai-credits/accounts/{ACCOUNT_ID}/ledger",
                headers=op_met_headers,
            )
            self.assertEqual(r_op_led.status_code, 200)

            # Balance GET 200
            r_bal = await client.get(f"{base}/balance", headers=owner_headers)
            self.assertEqual(r_bal.status_code, 200)
            self.assertIn("balanceMicroUsd", r_bal.json())

            # Operator approval HTTP route: 422 PAYMENT_MISMATCH, 409 VERSION_CONFLICT, 200, 409 REPORT_NOT_PENDING
            op_app_url = f"/v1/operator/ai-credits/topup-reports/{rep_id}/approval"
            r_mismatch = await client.post(
                op_app_url,
                headers=op_rev_headers,
                json={
                    "operationId": str(uuid7()),
                    "expectedVersion": 1,
                    "verifiedPaidOn": self.today.isoformat(),
                    "verifiedAmount": "1000.00",
                },
            )
            self.assertEqual(r_mismatch.status_code, 422)
            self.assertEqual(r_mismatch.json()["code"], "PAYMENT_MISMATCH")

            r_ver = await client.post(
                op_app_url,
                headers=op_rev_headers,
                json={
                    "operationId": str(uuid7()),
                    "expectedVersion": 9,
                    "verifiedPaidOn": self.today.isoformat(),
                    "verifiedAmount": "1200.00",
                },
            )
            self.assertEqual(r_ver.status_code, 409)
            self.assertEqual(r_ver.json()["code"], "VERSION_CONFLICT")

            r_app_ok = await client.post(
                op_app_url,
                headers=op_rev_headers,
                json={
                    "operationId": str(uuid7()),
                    "expectedVersion": 1,
                    "verifiedPaidOn": self.today.isoformat(),
                    "verifiedAmount": "1200.00",
                },
            )
            self.assertEqual(r_app_ok.status_code, 200)
            self.assertEqual(r_app_ok.json()["creditedMicroUsd"], 20_000_000)

            r_not_pend = await client.post(
                op_app_url,
                headers=op_rev_headers,
                json={
                    "operationId": str(uuid7()),
                    "expectedVersion": 1,
                    "verifiedPaidOn": self.today.isoformat(),
                    "verifiedAmount": "1200.00",
                },
            )
            self.assertEqual(r_not_pend.status_code, 409)
            self.assertEqual(r_not_pend.json()["code"], "REPORT_NOT_PENDING")

            # Operator rejection HTTP route: 200, 409 IDEMPOTENCY_CONFLICT, 409 REPORT_NOT_PENDING
            rej_id = uuid7()
            await client.post(
                f"{base}/topup-reports",
                headers=owner_headers,
                json={
                    "operationId": str(rej_id),
                    "creditUsd": "5.00",
                    "paymentCurrency": "USD",
                    "declaredPaidOn": self.today.isoformat(),
                    "declaredAmount": "5.00",
                    "declaredMethod": "zelle",
                },
            )
            rej_op_id = str(uuid7())
            op_rej_url = f"/v1/operator/ai-credits/topup-reports/{rej_id}/rejection"
            r_rej_ok = await client.post(
                op_rej_url,
                headers=op_rev_headers,
                json={
                    "operationId": rej_op_id,
                    "expectedVersion": 1,
                    "reason": "no funds",
                },
            )
            self.assertEqual(r_rej_ok.status_code, 200)
            self.assertEqual(r_rej_ok.json()["reason"], "no funds")

            r_rej_idem = await client.post(
                op_rej_url,
                headers=op_rev_headers,
                json={
                    "operationId": rej_op_id,
                    "expectedVersion": 1,
                    "reason": "different reason",
                },
            )
            self.assertEqual(r_rej_idem.status_code, 409)
            self.assertEqual(r_rej_idem.json()["code"], "IDEMPOTENCY_CONFLICT")

            r_rej_np = await client.post(
                op_rej_url,
                headers=op_rev_headers,
                json={
                    "operationId": str(uuid7()),
                    "expectedVersion": 1,
                    "reason": "again",
                },
            )
            self.assertEqual(r_rej_np.status_code, 409)
            self.assertEqual(r_rej_np.json()["code"], "REPORT_NOT_PENDING")

            # Absurd usage.cost (Decimal("1e22")) + max markup_bps=100_000 falls back cleanly without 500/503
            huge_cost_reply = OpenRouterCompletionResult(
                generation_id="gen-huge-cost",
                content="ok",
                finish_reason="stop",
                prompt_tokens=100,
                completion_tokens=100,
                provider_cost_usd=Decimal("1e22"),
            )
            with (
                patch.object(api_settings, "openrouter_api_key", SecretStr("sk-test")),
                patch.object(api_settings, "ai_credits_markup_bps", 100_000),
                patch.object(
                    openrouter_client,
                    "create_chat_completion",
                    return_value=huge_cost_reply,
                ),
            ):
                r_huge = await client.post(
                    f"{base}/completions",
                    headers=owner_headers,
                    json={**req_body, "requestId": str(uuid7())},
                )
            self.assertEqual(r_huge.status_code, 200)
            # Fallback openai/gpt-6-luna: (100*0.10 + 100*0.50)=60 * 11 = 660 micro-USD
            self.assertEqual(r_huge.json()["billedMicroUsd"], 660)

            # Stale BCV rate -> 503 RATE_UNAVAILABLE
            await self.admin.execute(
                "UPDATE nightingale.bcv_exchange_rates SET rate_date = $1 WHERE id = $2",
                self.today - timedelta(days=10),
                BCV_RATE_ID,
            )
            r_stale = await client.get(
                f"{base}/quote?creditUsd=20.00&currency=VES", headers=owner_headers
            )
            self.assertEqual(r_stale.status_code, 503)
            self.assertEqual(r_stale.json()["code"], "RATE_UNAVAILABLE")

    async def test_bcv_snapshot_frozen_triggers_and_balance_invariant(self):
        # Submit VES report at 50.00 BCV (+20% = 60.00 -> 1200.00 VES)
        rep_id = uuid7()
        async with self.sessions() as db:
            created = await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=rep_id,
                    credit_usd=Decimal("20.00"),
                    payment_currency="VES",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("1200.00"),
                    declared_method="pago_movil",
                ),
            )
        self.assertIsInstance(created, Ok)

        # Move original 50.00 rate to yesterday and insert 100.00 for today
        await self.admin.execute(
            "UPDATE nightingale.bcv_exchange_rates SET rate_date = $1 WHERE id = $2",
            self.today - timedelta(days=1),
            BCV_RATE_ID,
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.bcv_exchange_rates
                (id, rate_date, rate_ves_per_usd, source, registered_by)
            VALUES ($1, $2, 100.000000, 'bcv', $3)
            """,
            uuid7(),
            self.today,
            REVIEWER_OP_ID,
        )
        async with self.sessions() as db:
            fresh_quote = await get_topup_quote(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditsQuoteQuery(credit_usd=Decimal("20.00"), currency="VES"),
            )
            assert isinstance(fresh_quote, Ok)
            self.assertEqual(fresh_quote.value.bcv_rate_ves, Decimal("100.000000"))
            self.assertEqual(fresh_quote.value.amount_ves, Decimal("2400.00"))
            detail = await get_topup_report(db, self.owner_token, ACCOUNT_ID, rep_id)
            assert isinstance(detail, Ok)
            self.assertEqual(detail.value.bcv_rate_ves, Decimal("50.000000"))
            self.assertEqual(detail.value.effective_rate_ves, Decimal("60.000000"))
            self.assertEqual(detail.value.expected_amount, Decimal("1200.00"))
            approved = await approve_topup_report(
                db,
                self.reviewer_token,
                rep_id,
                AiCreditTopupApprovalRequest(
                    operation_id=uuid7(),
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=Decimal("1200.00"),
                ),
            )
            self.assertIsInstance(approved, Ok)

        # Trigger blocks modifying finalized topup report (SQLSTATE 22023)
        with self.assertRaises(asyncpg.PostgresError) as trg_err:
            await self.admin.execute(
                "UPDATE nightingale.ai_credit_topup_reports SET expected_amount = 1.00 WHERE id = $1",
                rep_id,
            )
        self.assertEqual(trg_err.exception.sqlstate, "22023")

        # DB invariant CHECK blocks corrupt balance update (SQLSTATE 23514)
        with self.assertRaises(asyncpg.PostgresError) as inv_err:
            await self.admin.execute(
                "UPDATE nightingale.ai_credit_balances SET balance_micro_usd = balance_micro_usd + 1 WHERE account_id = $1",
                ACCOUNT_ID,
            )
        self.assertEqual(inv_err.exception.sqlstate, "23514")

    async def test_late_recovery_after_midflight_ttl_expiry_and_concurrent_reconcile(self):
        await self._seed_balance(ACCOUNT_ID, 5_000)
        # Concurrent reconcile_expired_reservations releases exactly once
        exp_id = uuid7()
        past = datetime.now(UTC) - timedelta(minutes=5)
        await self.admin.execute(
            """
            UPDATE nightingale.ai_credit_balances
                SET balance_micro_usd = 4_000, reserved_micro_usd = 1_000
                WHERE account_id = $1
            """,
            ACCOUNT_ID,
        )
        await self.admin.execute(
            """
            INSERT INTO nightingale.ai_credit_ledger
                (id, account_id, entry_kind, status, request_id,
                 provider_preference, task_kind, model_slug,
                 reserved_micro_usd, markup_bps, balance_after_micro_usd,
                 actor_user_id, expires_at, created_at, updated_at)
            VALUES ($1, $2, 'usage', 'pending', $3,
                    'openai', 'fast', 'openai/gpt-6-luna',
                    1_000, 2000, 5_000, $4, $5, $5, $5)
            """,
            exp_id,
            ACCOUNT_ID,
            uuid7(),
            OWNER_ID,
            past,
        )

        async def _rec():
            async with self.sessions() as db:
                return await reconcile_expired_reservations(db, ACCOUNT_ID)

        c1, c2 = await asyncio.gather(_rec(), _rec())
        self.assertEqual(c1 + c2, 1)

        # Mid-flight TTL expiry -> late recovery (expired -> settled) records exact cost & agrees with response
        late_req = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="openai",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content="slow")],
            max_tokens=100,
        )

        async def expire_midflight(**kwargs):
            async with self.sessions() as rec_db:
                await reconcile_expired_reservations(
                    rec_db,
                    ACCOUNT_ID,
                    now=datetime.now(UTC) + timedelta(minutes=10),
                )
            return OpenRouterCompletionResult(
                generation_id="gen-late-1",
                content="recovered",
                finish_reason="stop",
                prompt_tokens=10,
                completion_tokens=10,
                provider_cost_usd=Decimal("0.001000"),  # 1000 + 20% = 1200
            )

        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-test")),
            patch.object(
                openrouter_client, "create_chat_completion", side_effect=expire_midflight
            ),
        ):
            async with self.sessions() as db:
                late_res = await complete_ai_request(
                    db, self.owner_token, ACCOUNT_ID, late_req
                )
        self.assertIsInstance(late_res, Ok)
        assert isinstance(late_res, Ok)
        self.assertEqual(late_res.value.billed_micro_usd, 1_200)
        self.assertEqual(late_res.value.balance_after_micro_usd, 3_800)
        ledger_row = await self.admin.fetchrow(
            "SELECT status, openrouter_generation_id, billed_micro_usd, margin_micro_usd "
            "FROM nightingale.ai_credit_ledger WHERE request_id = $1",
            late_req.request_id,
        )
        self.assertEqual(ledger_row["status"], "settled")
        self.assertEqual(ledger_row["openrouter_generation_id"], "gen-late-1")
        self.assertEqual(ledger_row["billed_micro_usd"], 1_200)
        self.assertEqual(ledger_row["margin_micro_usd"], 200)

    async def test_evidence_edge_cases_toctou_and_d03_download_isolation(self):
        rep_id = uuid7()
        async with self.sessions() as db:
            await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=rep_id,
                    credit_usd=Decimal("10.00"),
                    payment_currency="USD",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("10.00"),
                    declared_method="zelle",
                ),
            )

        # TOCTOU: account deactivated during upload -> Phase 3 denies and deletes orphan blob
        deleted_keys: list[str] = []
        orig_delete = report_storage.delete

        async def track_delete(key: str) -> None:
            deleted_keys.append(key)
            await orig_delete(key)

        async def deactivate_on_read() -> bytes:
            await self.admin.execute(
                "UPDATE nightingale.accounts SET status = 'inactive' WHERE id = $1",
                ACCOUNT_ID,
            )
            return PNG_HEADER + b"toctou-bytes"

        with patch.object(report_storage, "delete", side_effect=track_delete):
            async with self.sessions() as db:
                toctou_res = await upload_topup_evidence(
                    db, self.owner_token, ACCOUNT_ID, rep_id, deactivate_on_read
                )
        self.assertIsInstance(toctou_res, Err)
        assert isinstance(toctou_res, Err)
        self.assertIsInstance(toctou_res.error, AccessDenied)
        self.assertEqual(len(deleted_keys), 1)
        self.assertFalse(Path(deleted_keys[0]).exists())

        # Re-activate and verify exact 5 MiB JPEG upload + download outside DB tx
        await self.admin.execute(
            "UPDATE nightingale.accounts SET status = 'active' WHERE id = $1",
            ACCOUNT_ID,
        )
        exact_5m = b"\xff\xd8\xff\xe0" + b"j" * (EVIDENCE_MAX_BYTES - 4)

        async def read_5m() -> bytes:
            return exact_5m

        async with self.sessions() as db:
            up_res = await upload_topup_evidence(
                db, self.owner_token, ACCOUNT_ID, rep_id, read_5m
            )
        self.assertIsInstance(up_res, Ok)

        tx_during_fetch: list[bool] = []
        orig_fetch = report_storage.fetch

        async def fetch_with_tx_check(db_ref, key: str) -> bytes:
            tx_during_fetch.append(db_ref.in_transaction())
            return await orig_fetch(key)

        async with self.sessions() as db:
            async def _fetch_acc(key: str) -> bytes:
                return await fetch_with_tx_check(db, key)

            with patch.object(report_storage, "fetch", side_effect=_fetch_acc):
                dl_acc = await download_topup_evidence(
                    db, self.owner_token, ACCOUNT_ID, rep_id
                )
        async with self.sessions() as db:
            async def _fetch_op(key: str) -> bytes:
                return await fetch_with_tx_check(db, key)

            with patch.object(report_storage, "fetch", side_effect=_fetch_op):
                dl_op = await download_topup_evidence_for_operator(
                    db, self.reviewer_token, rep_id
                )
        self.assertIsInstance(dl_acc, Ok)
        self.assertIsInstance(dl_op, Ok)
        self.assertEqual(tx_during_fetch, [False, False])

    async def test_post_review_fixes_identity_map_503_sql_rounding_and_integrity_reraise(
        self,
    ):
        from src.api.ai_credits.application.topup_cases import RateUnavailable
        from src.api.ai_credits.repository.dao import (
            dao_ai_credit_ledger,
            dao_ai_credit_topup_reports,
        )
        from src.core.db import DAOIntegrityError

        # 1. Non-collision DAOIntegrityError (raced is Empty) re-raises instead of IdempotencyConflict
        with patch.object(
            dao_ai_credit_topup_reports,
            "insert_report",
            side_effect=DAOIntegrityError("fk violation"),
        ):
            with self.assertRaises(DAOIntegrityError):
                async with self.sessions() as db:
                    await submit_topup_report(
                        db,
                        self.owner_token,
                        ACCOUNT_ID,
                        AiCreditTopupReportCreateRequest(
                            operation_id=uuid7(),
                            credit_usd=Decimal("10.00"),
                            payment_currency="USD",
                            declared_paid_on=self.today,
                            declared_amount=Decimal("10.00"),
                            declared_method="zelle",
                        ),
                    )

        # 2. Tiny BCV rate rounding VES amount to 0.00 -> RateUnavailable on quote & submit
        await self.admin.execute(
            "UPDATE nightingale.bcv_exchange_rates SET rate_ves_per_usd = 0.001000 WHERE id = $1",
            BCV_RATE_ID,
        )
        async with self.sessions() as db:
            q_zero = await get_topup_quote(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditsQuoteQuery(credit_usd=Decimal("0.01"), currency="VES"),
            )
            s_zero = await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=uuid7(),
                    credit_usd=Decimal("0.01"),
                    payment_currency="VES",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("0.01"),
                    declared_method="pago_movil",
                ),
            )
        self.assertIsInstance(q_zero, Err)
        assert isinstance(q_zero, Err)
        self.assertIsInstance(q_zero.error, RateUnavailable)
        self.assertIsInstance(s_zero, Err)
        assert isinstance(s_zero, Err)
        self.assertIsInstance(s_zero.error, RateUnavailable)

        # 3. SQL ROUND(credit_usd * bcv_rate_ves, 2) parity with compute_bcv_base_ves on half-up value
        await self.admin.execute(
            "UPDATE nightingale.bcv_exchange_rates SET rate_ves_per_usd = 50.125000 WHERE id = $1",
            BCV_RATE_ID,
        )
        half_up_credit = Decimal("3.33")
        expected_base = compute_bcv_base_ves(half_up_credit, Decimal("50.125000"))
        eff_rate = compute_effective_ves_rate(Decimal("50.125000"), 2000)
        expected_ves = compute_ves_amount(half_up_credit, eff_rate)
        rep_id = uuid7()
        async with self.sessions() as db:
            sub = await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=rep_id,
                    credit_usd=half_up_credit,
                    payment_currency="VES",
                    declared_paid_on=self.today,
                    declared_amount=expected_ves,
                    declared_method="pago_movil",
                ),
            )
            self.assertIsInstance(sub, Ok)
            app_res = await approve_topup_report(
                db,
                self.reviewer_token,
                rep_id,
                AiCreditTopupApprovalRequest(
                    operation_id=uuid7(),
                    expected_version=1,
                    verified_paid_on=self.today,
                    verified_amount=expected_ves,
                ),
            )
            self.assertIsInstance(app_res, Ok)
            summary = await get_operator_ai_credits_summary(db, self.metrics_token)
        assert isinstance(summary, Ok)
        self.assertEqual(summary.value.total_collected_ves, expected_ves)
        self.assertEqual(summary.value.total_ves_bcv_equivalent_ves, expected_base)
        self.assertEqual(
            summary.value.total_ves_fx_spread_ves, expected_ves - expected_base
        )

        # 4. Upload evidence then verify 404 (StorageNotFoundError) vs 503 (StorageError) on account & operator GET
        async def read_tiny_png() -> bytes:
            return PNG_HEADER + b"tiny"

        ev_rep_id = uuid7()
        async with self.sessions() as db:
            await submit_topup_report(
                db,
                self.owner_token,
                ACCOUNT_ID,
                AiCreditTopupReportCreateRequest(
                    operation_id=ev_rep_id,
                    credit_usd=Decimal("10.00"),
                    payment_currency="USD",
                    declared_paid_on=self.today,
                    declared_amount=Decimal("10.00"),
                    declared_method="zelle",
                ),
            )
            ev_ok = await upload_topup_evidence(
                db, self.owner_token, ACCOUNT_ID, ev_rep_id, read_tiny_png
            )
            self.assertIsInstance(ev_ok, Ok)

        async def override_get_db():
            async with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        acct_ev_url = (
            f"/v1/accounts/{ACCOUNT_ID}/ai-credits/topup-reports/{ev_rep_id}/evidence"
        )
        op_ev_url = f"/v1/operator/ai-credits/topup-reports/{ev_rep_id}/evidence"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for exc_cls, exp_status, exp_code in (
                (report_storage.StorageNotFoundError, 404, "NOT_FOUND"),
                (report_storage.StorageError, 503, "STORAGE_UNAVAILABLE"),
            ):
                with patch.object(
                    report_storage, "fetch", side_effect=exc_cls("storage fault")
                ):
                    r_acct = await client.get(
                        acct_ev_url,
                        headers={"Authorization": f"Bearer {self.owner_token}"},
                    )
                    r_op = await client.get(
                        op_ev_url,
                        headers={"Authorization": f"Bearer {self.reviewer_token}"},
                    )
                self.assertEqual(r_acct.status_code, exp_status)
                self.assertEqual(r_acct.json()["code"], exp_code)
                self.assertEqual(r_op.status_code, exp_status)
                self.assertEqual(r_op.json()["code"], exp_code)

        # 5. Late recovery (expired -> settled) succeeds even when inserted ORM row stays pinned in identity_map
        await self._seed_balance(ACCOUNT_ID, 5_000)
        retained_orm_rows: list[object] = []
        orig_insert_entry = dao_ai_credit_ledger.insert_entry

        async def retain_insert_entry(db_arg, values):
            row = await orig_insert_entry(db_arg, values)
            retained_orm_rows.append(row)
            return row

        async def expire_midflight(**kwargs):
            async with self.sessions() as rec_db:
                await reconcile_expired_reservations(
                    rec_db,
                    ACCOUNT_ID,
                    now=datetime.now(UTC) + timedelta(minutes=10),
                )
            return OpenRouterCompletionResult(
                generation_id="gen-idmap-1",
                content="ok-after-expiry",
                finish_reason="stop",
                prompt_tokens=10,
                completion_tokens=10,
                provider_cost_usd=Decimal("0.001000"),
            )

        late_req = AiCompletionRequest(
            request_id=uuid7(),
            provider_preference="openai",
            task_kind="fast",
            messages=[AiProxyMessage(role="user", content="pin-identity-map")],
            max_tokens=100,
        )
        with (
            patch.object(api_settings, "openrouter_api_key", SecretStr("sk-test")),
            patch.object(
                dao_ai_credit_ledger,
                "insert_entry",
                side_effect=retain_insert_entry,
            ),
            patch.object(
                openrouter_client, "create_chat_completion", side_effect=expire_midflight
            ),
        ):
            async with self.sessions() as db:
                res = await complete_ai_request(
                    db, self.owner_token, ACCOUNT_ID, late_req
                )
        self.assertEqual(len(retained_orm_rows), 1)
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(res.value.billed_micro_usd, 1_200)
        self.assertEqual(res.value.balance_after_micro_usd, 3_800)
        ledger_status = await self.admin.fetchval(
            "SELECT status FROM nightingale.ai_credit_ledger WHERE request_id = $1",
            late_req.request_id,
        )
        self.assertEqual(ledger_status, "settled")
