import unittest
from datetime import date
from decimal import Decimal

import httpx

from src.core.services.bcv_rates import (
    fetch_official_bcv_history,
    fetch_official_bcv_rate,
    parse_bcv_html,
    parse_dolarapi_history_json,
    parse_dolarapi_json,
)


class AutomaticBcvRateTests(unittest.IsolatedAsyncioTestCase):
    def test_parse_bcv_html_extracts_rate_and_iso_date(self) -> None:
        html = """
        <div id="dolar" class="col-sm-12">
          <div class="recuadrotsmc">
            <div class="col-sm-6 col-xs-6"><strong> 400,25340000 </strong></div>
          </div>
        </div>
        <div id="euro" class="col-sm-12">
          <div class="recuadrotsmc">
            <div class="col-sm-6 col-xs-6"><strong> 435,12340000 </strong></div>
          </div>
        </div>
        <span class="date-display-single" property="dc:date" content="2026-12-26T00:00:00-04:00">
          Sábado, 26 Diciembre 2026
        </span>
        """
        parsed = parse_bcv_html(html, fallback_date=date(2026, 12, 25))
        self.assertEqual(parsed.rate_date, date(2026, 12, 26))
        self.assertEqual(parsed.rate_ves_per_usd, Decimal("400.253400"))
        self.assertEqual(parsed.rate_ves_per_eur, Decimal("435.123400"))
        self.assertEqual(parsed.source, "BCV")

    def test_parse_bcv_html_parses_spanish_date_when_content_attr_absent(self) -> None:
        html = """
        <div id="dolar"><strong> 52,12345678 </strong></div>
        <span class="date-display-single">Viernes, 27 Noviembre 2026</span>
        """
        parsed = parse_bcv_html(html, fallback_date=date(2026, 12, 26))
        self.assertEqual(parsed.rate_date, date(2026, 11, 27))
        self.assertEqual(parsed.rate_ves_per_usd, Decimal("52.123457"))

    def test_parse_bcv_html_rejects_missing_block(self) -> None:
        with self.assertRaises(ValueError):
            parse_bcv_html(
                "<html><body>Sin tasa</body></html>", fallback_date=date(2026, 12, 26)
            )

    def test_parse_dolarapi_json_extracts_rate_and_caracas_date(self) -> None:
        payload = {
            "fuente": "oficial",
            "nombre": "Oficial",
            "promedio": 400.2534,
            "fechaActualizacion": "2026-12-27T02:30:00.000Z",
        }
        parsed = parse_dolarapi_json(payload, fallback_date=date(2026, 12, 25))
        # 2026-12-27T02:30:00Z is 2026-12-26T22:30:00-04:00 in America/Caracas
        self.assertEqual(parsed.rate_date, date(2026, 12, 26))
        self.assertEqual(parsed.rate_ves_per_usd, Decimal("400.253400"))
        self.assertEqual(parsed.source, "BCV (dolarapi)")

    def test_parse_dolarapi_json_rejects_invalid_payload(self) -> None:
        with self.assertRaises(ValueError):
            parse_dolarapi_json({"promedio": 0}, fallback_date=date(2026, 12, 26))
        with self.assertRaises(ValueError):
            parse_dolarapi_json(["invalid"], fallback_date=date(2026, 12, 26))

    async def test_fetch_official_bcv_rate_falls_back_to_dolarapi(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "bcv.org.ve" in url:
                return httpx.Response(503, text="unavailable")
            if "euros" in url:
                return httpx.Response(
                    200,
                    json={
                        "promedio": 438.25,
                        "fechaActualizacion": "2026-12-26T16:00:00-04:00",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "promedio": 401.5,
                    "fechaActualizacion": "2026-12-26T16:00:00-04:00",
                },
            )

        fetched = await fetch_official_bcv_rate(
            bcv_url="https://www.bcv.org.ve/",
            fallback_url="https://ve.dolarapi.com/v1/dolares/oficial",
            eur_fallback_url="https://ve.dolarapi.com/v1/euros/oficial",
            transport=httpx.MockTransport(handler),
        )
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.rate_ves_per_usd, Decimal("401.500000"))
        self.assertEqual(fetched.rate_ves_per_eur, Decimal("438.250000"))
        self.assertEqual(fetched.source, "BCV (dolarapi)")

    def test_parse_bcv_html_euro_regex_does_not_bleed_across_divs(self) -> None:
        html = """
        <div id="euro"><span>Sin tasa</span></div>
        <div id="dolar"><strong> 400,00000000 </strong></div>
        <span class="date-display-single" content="2026-12-26T00:00:00-04:00">26 Dic 2026</span>
        """
        parsed = parse_bcv_html(html, fallback_date=date(2026, 12, 25))
        self.assertEqual(parsed.rate_ves_per_usd, Decimal("400.000000"))
        self.assertIsNone(parsed.rate_ves_per_eur)

    async def test_fetch_official_bcv_rate_rejects_cross_date_eur_fallback(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "bcv.org.ve" in url:
                return httpx.Response(
                    200,
                    text=(
                        '<div id="dolar"><strong>405,00</strong></div>'
                        '<span class="date-display-single" content="2026-12-27T00:00:00-04:00">27</span>'
                    ),
                )
            return httpx.Response(
                200,
                json={
                    "promedio": 438.25,
                    "fechaActualizacion": "2026-12-26T16:00:00-04:00",
                },
            )

        fetched = await fetch_official_bcv_rate(
            bcv_url="https://www.bcv.org.ve/",
            fallback_url="https://ve.dolarapi.com/v1/dolares/oficial",
            eur_fallback_url="https://ve.dolarapi.com/v1/euros/oficial",
            transport=httpx.MockTransport(handler),
        )
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.rate_date, date(2026, 12, 27))
        self.assertEqual(fetched.rate_ves_per_usd, Decimal("405.000000"))
        self.assertIsNone(fetched.rate_ves_per_eur)

    async def test_fetch_official_bcv_rate_returns_none_when_both_fail(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="down")

        fetched = await fetch_official_bcv_rate(
            bcv_url="https://www.bcv.org.ve/",
            fallback_url="https://ve.dolarapi.com/v1/dolares/oficial",
            transport=httpx.MockTransport(handler),
        )
        self.assertIsNone(fetched)

    def test_parse_dolarapi_history_json_deduplicates_sorts_and_skips_invalid(
        self,
    ) -> None:
        payload = [
            {"fecha": "2026-12-23", "promedio": 948.9664},
            {"fecha": "bad-date", "promedio": 100.0},
            {"fecha": "2026-12-21", "promedio": 940.1},
            {"fecha": "2026-12-23", "promedio": 949.0},
            {"fecha": "2026-12-22", "promedio": 0},
        ]
        parsed = parse_dolarapi_history_json(payload)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].rate_date, date(2026, 12, 21))
        self.assertEqual(parsed[0].rate_ves_per_usd, Decimal("940.100000"))
        self.assertEqual(parsed[1].rate_date, date(2026, 12, 23))
        self.assertEqual(parsed[1].rate_ves_per_usd, Decimal("949.000000"))

    async def test_fetch_official_bcv_history_returns_empty_on_error(self) -> None:
        def ok_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=[
                    {"fecha": "2026-12-22", "promedio": 945.5},
                    {"fecha": "2026-12-23", "promedio": 948.9664},
                ],
            )

        items = await fetch_official_bcv_history(
            history_url="https://ve.dolarapi.com/v1/historicos/dolares/oficial",
            transport=httpx.MockTransport(ok_handler),
        )
        self.assertEqual(len(items), 2)

        def fail_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="down")

        empty = await fetch_official_bcv_history(
            history_url="https://ve.dolarapi.com/v1/historicos/dolares/oficial",
            transport=httpx.MockTransport(fail_handler),
        )
        self.assertEqual(empty, [])

    def test_application_does_not_run_bcv_sync_loop(self) -> None:
        from pathlib import Path

        source = (Path(__file__).resolve().parents[1] / "src" / "application.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("_bcv_sync_loop", source)
        self.assertNotIn("sync_official_bcv_rate_once", source)
        self.assertNotIn("bcv_task", source)

    async def test_sync_official_bcv_rate_locked_skips_when_busy(self) -> None:
        from contextlib import asynccontextmanager
        from unittest.mock import AsyncMock, patch

        from src.api.subscriptions.application import quote_cases

        @asynccontextmanager
        async def fake_session():
            yield AsyncMock()

        with (
            patch.object(
                quote_cases.dao_bcv_rates,
                "acquire_sync_lock",
                AsyncMock(return_value=None),
            ) as mock_acquire,
            patch.object(
                quote_cases.dao_bcv_rates,
                "release_sync_lock",
                AsyncMock(),
            ) as mock_release,
            patch.object(
                quote_cases,
                "sync_official_bcv_rate_once",
                AsyncMock(return_value=1),
            ) as mock_sync,
        ):
            result = await quote_cases.sync_official_bcv_rate_locked(
                fake_session,
                bcv_url="https://www.bcv.org.ve/",
                fallback_url="https://ve.dolarapi.com/v1/dolares/oficial",
            )
        self.assertIsNone(result)
        mock_acquire.assert_awaited_once()
        mock_sync.assert_not_awaited()
        mock_release.assert_not_awaited()

    async def test_sync_official_bcv_rate_locked_always_releases_lock_on_error(
        self,
    ) -> None:
        from contextlib import asynccontextmanager
        from unittest.mock import AsyncMock, patch

        from src.api.subscriptions.application import quote_cases

        fake_conn = object()

        @asynccontextmanager
        async def fake_session():
            yield AsyncMock()

        with (
            patch.object(
                quote_cases.dao_bcv_rates,
                "acquire_sync_lock",
                AsyncMock(return_value=fake_conn),
            ) as mock_acquire,
            patch.object(
                quote_cases.dao_bcv_rates,
                "release_sync_lock",
                AsyncMock(),
            ) as mock_release,
            patch.object(
                quote_cases,
                "sync_official_bcv_rate_once",
                AsyncMock(side_effect=RuntimeError("boom")),
            ) as mock_sync,
        ):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                await quote_cases.sync_official_bcv_rate_locked(
                    fake_session,
                    bcv_url="https://www.bcv.org.ve/",
                    fallback_url="https://ve.dolarapi.com/v1/dolares/oficial",
                )
        mock_acquire.assert_awaited_once()
        mock_sync.assert_awaited_once()
        mock_release.assert_awaited_once_with(fake_conn)

    async def test_bcv_rate_dao_lock_uses_autocommit_and_invalidates_on_failure(
        self,
    ) -> None:
        import asyncio
        from unittest.mock import AsyncMock

        from src.api.subscriptions.repository.dao import dao_bcv_rates

        conn = AsyncMock()
        conn.scalar = AsyncMock(return_value=True)
        conn.invalidate = AsyncMock()
        db = AsyncMock()
        db.connection = AsyncMock(return_value=conn)

        acquired = await dao_bcv_rates.acquire_sync_lock(db)
        self.assertIs(acquired, conn)
        db.connection.assert_awaited_once_with(
            execution_options={"isolation_level": "AUTOCOMMIT"}
        )

        conn.scalar = AsyncMock(return_value=False)
        await dao_bcv_rates.release_sync_lock(conn)
        conn.invalidate.assert_awaited_once()

        conn.invalidate.reset_mock()
        conn.scalar = AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await dao_bcv_rates.release_sync_lock(conn)
        conn.invalidate.assert_awaited_once()

    async def test_bcv_sync_worker_once_and_disabled_modes(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        import scripts.bcv_sync_worker as worker
        import src.core.db.session as db_session
        import src.core.services.bcv_rates as bcv_rates
        import src.settings.api_settings as api_settings_mod

        fake_engine = SimpleNamespace(dispose=AsyncMock())
        with (
            patch.object(worker, "_run_once", AsyncMock(return_value=1)) as mock_once,
            patch.object(bcv_rates, "close_transports", AsyncMock()) as mock_close,
            patch.object(db_session, "engine", fake_engine),
        ):
            code = await worker.run_worker(once=True)
        self.assertEqual(code, 0)
        mock_once.assert_awaited_once()
        mock_close.assert_awaited_once()
        fake_engine.dispose.assert_awaited_once()

        fake_engine.dispose.reset_mock()
        with (
            patch.object(worker, "_run_once", AsyncMock(side_effect=RuntimeError("boom"))),
            patch.object(bcv_rates, "close_transports", AsyncMock()) as mock_close,
            patch.object(db_session, "engine", fake_engine),
        ):
            code = await worker.run_worker(once=True)
        self.assertEqual(code, 1)
        mock_close.assert_awaited_once()
        fake_engine.dispose.assert_awaited_once()

        fake_engine.dispose.reset_mock()
        with (
            patch.object(api_settings_mod.api_settings, "bcv_sync_enabled", False),
            patch.object(worker, "_run_once", AsyncMock()) as mock_once,
            patch.object(bcv_rates, "close_transports", AsyncMock()) as mock_close,
            patch.object(db_session, "engine", fake_engine),
        ):
            code = await worker.run_worker(once=False)
        self.assertEqual(code, 0)
        mock_once.assert_not_awaited()
        mock_close.assert_awaited_once()
        fake_engine.dispose.assert_awaited_once()

    async def test_bcv_sync_worker_signal_restore_when_previous_is_none(self) -> None:
        import asyncio
        import signal
        from unittest.mock import patch

        import scripts.bcv_sync_worker as worker

        loop = asyncio.get_running_loop()
        installed: dict[int, object] = {}
        with (
            patch.object(loop, "add_signal_handler", side_effect=NotImplementedError()),
            patch.object(signal, "getsignal", return_value=None),
            patch.object(
                signal,
                "signal",
                side_effect=lambda sig, fn: installed.__setitem__(sig, fn),
            ),
        ):
            posix_sigs, prev = worker._install_stop_handlers(asyncio.Event())
            self.assertEqual(posix_sigs, [])
            self.assertEqual(
                prev,
                [(signal.SIGTERM, signal.SIG_DFL), (signal.SIGINT, signal.SIG_DFL)],
            )
            worker._restore_stop_handlers(posix_sigs, prev)
            self.assertEqual(installed[signal.SIGTERM], signal.SIG_DFL)
            self.assertEqual(installed[signal.SIGINT], signal.SIG_DFL)

    def test_bcv_sync_worker_help_runs_without_env_or_db_uri(self) -> None:
        import os
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        root = Path(__file__).resolve().parents[1]
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("API_", "DB_", "POOL_", "OIDC_"))
            and k.upper() != "SQLALCHEMY_DATABASE_URI"
        }
        env["PYTHONPATH"] = str(root)
        with TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(root / "scripts" / "bcv_sync_worker.py"), "--help"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--once", proc.stdout)

    async def test_bcv_sync_worker_cancels_inflight_iteration_on_stop_event(
        self,
    ) -> None:
        import asyncio
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        import scripts.bcv_sync_worker as worker
        import src.core.db.session as db_session
        import src.core.services.bcv_rates as bcv_rates
        import src.settings.api_settings as api_settings_mod

        started = asyncio.Event()
        cancelled = asyncio.Event()
        stop_event = asyncio.Event()

        async def slow_run_once() -> int:
            started.set()
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            return 1

        fake_engine = SimpleNamespace(dispose=AsyncMock())
        with (
            patch.object(api_settings_mod.api_settings, "bcv_sync_enabled", True),
            patch.object(worker, "_run_once", side_effect=slow_run_once),
            patch.object(bcv_rates, "close_transports", AsyncMock()) as mock_close,
            patch.object(db_session, "engine", fake_engine),
        ):
            worker_task = asyncio.create_task(
                worker.run_worker(once=False, stop_event=stop_event)
            )
            await asyncio.wait_for(started.wait(), timeout=2)
            stop_event.set()
            code = await asyncio.wait_for(worker_task, timeout=2)

        self.assertEqual(code, 0)
        self.assertTrue(cancelled.is_set())
        mock_close.assert_awaited_once()
        fake_engine.dispose.assert_awaited_once()

    def test_rate_and_quote_schemas_serialize_freshness_and_source(self) -> None:
        from datetime import UTC, datetime, timedelta, timezone
        from types import SimpleNamespace
        from uuid import uuid7

        from src.api.billing.domain.payments import BillingRateResponse
        from src.api.subscriptions.application.quote_cases import rate_response
        from src.api.subscriptions.domain.quotes import QuoteResponse

        caracas_ts = datetime(2026, 12, 29, 11, 30, tzinfo=timezone(timedelta(hours=-4)))
        row = SimpleNamespace(
            id=uuid7(),
            rate_date=date(2026, 12, 29),
            rate_ves_per_usd=Decimal("400.250000"),
            source="BCV",
            created_at=caracas_ts,
        )
        sub_rate = rate_response(row).model_dump(mode="json", by_alias=True)
        bill_rate = BillingRateResponse.from_row(row).model_dump(
            mode="json", by_alias=True
        )
        quote = QuoteResponse(
            quote_id=uuid7(),
            plan_code="independent",
            plan_version=1,
            periodicity="days_30",
            amount_usd=Decimal("18.00"),
            bcv_rate=Decimal("400.250000"),
            bcv_rate_date=date(2026, 12, 29),
            bcv_rate_source="BCV",
            bcv_rate_fetched_at=caracas_ts,
            amount_ves=Decimal("7204.50"),
            quoted_at=caracas_ts.astimezone(UTC),
        ).model_dump(mode="json", by_alias=True)

        self.assertEqual(sub_rate["source"], "BCV")
        self.assertEqual(sub_rate["fetchedAt"], "2026-12-29T15:30:00Z")
        self.assertEqual(sub_rate["fetchedAt"], sub_rate["registeredAt"])
        self.assertEqual(bill_rate["source"], "BCV")
        self.assertEqual(bill_rate["fetchedAt"], "2026-12-29T15:30:00Z")
        self.assertEqual(bill_rate["fetchedAt"], bill_rate["registeredAt"])
        self.assertEqual(quote["bcvRateSource"], "BCV")
        self.assertEqual(quote["bcvRateFetchedAt"], "2026-12-29T15:30:00Z")
        self.assertEqual(quote["quotedAt"], "2026-12-29T15:30:00Z")


if __name__ == "__main__":
    unittest.main()
