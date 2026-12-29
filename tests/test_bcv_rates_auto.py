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
        <span class="date-display-single" property="dc:date" content="2026-12-26T00:00:00-04:00">
          Sábado, 26 Diciembre 2026
        </span>
        """
        parsed = parse_bcv_html(html, fallback_date=date(2026, 12, 25))
        self.assertEqual(parsed.rate_date, date(2026, 12, 26))
        self.assertEqual(parsed.rate_ves_per_usd, Decimal("400.253400"))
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
            if "bcv.org.ve" in str(request.url):
                return httpx.Response(503, text="unavailable")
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
            transport=httpx.MockTransport(handler),
        )
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.rate_ves_per_usd, Decimal("401.500000"))
        self.assertEqual(fetched.source, "BCV (dolarapi)")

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


if __name__ == "__main__":
    unittest.main()
