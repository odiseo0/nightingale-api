from __future__ import annotations

import asyncio
import logging
import re
import weakref
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import httpx

logger = logging.getLogger(__name__)

CARACAS_TZ = ZoneInfo("America/Caracas")
_QUANT_6 = Decimal("0.000001")
_MAX_RATE = Decimal("999999999999.999999")
_REAL_ASYNC_CLIENT = httpx.AsyncClient


class _KeepAliveTransport(httpx.AsyncHTTPTransport):
    async def aclose(self) -> None:
        return None


_SHARED_TRANSPORTS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, _KeepAliveTransport
] = weakref.WeakKeyDictionary()


async def close_transports() -> None:
    loop = asyncio.get_running_loop()
    transport = _SHARED_TRANSPORTS.pop(loop, None)
    if transport is not None:
        await httpx.AsyncHTTPTransport.aclose(transport)


def _shared_transport() -> _KeepAliveTransport:
    loop = asyncio.get_running_loop()
    transport = _SHARED_TRANSPORTS.get(loop)
    if transport is None:
        transport = _KeepAliveTransport(
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=8)
        )
        _SHARED_TRANSPORTS[loop] = transport
    return transport

_BCV_DOLAR_BLOCK_RE = re.compile(
    r'<div[^>]+id=["\']dolar["\'][^>]*>(?:(?!id=["\'](?:dolar|euro|yuan|lira|rublo)["\'])[\s\S])*?<strong[^>]*>\s*([0-9.,\s]+)\s*</strong>',
    re.IGNORECASE,
)
_BCV_EURO_BLOCK_RE = re.compile(
    r'<div[^>]+id=["\']euro["\'][^>]*>(?:(?!id=["\'](?:dolar|euro|yuan|lira|rublo)["\'])[\s\S])*?<strong[^>]*>\s*([0-9.,\s]+)\s*</strong>',
    re.IGNORECASE,
)
_BCV_DATE_CONTENT_RE = re.compile(
    r'<span[^>]+class=["\'][^"\']*date-display-single[^"\']*["\'][^>]*\bcontent=["\'](\d{4}-\d{2}-\d{2})',
    re.DOTALL | re.IGNORECASE,
)
_BCV_DATE_TEXT_RE = re.compile(
    r'<span[^>]+class=["\'][^"\']*date-display-single[^"\']*["\'][^>]*>\s*([^<]+?)\s*</span>',
    re.DOTALL | re.IGNORECASE,
)
_SPANISH_DATE_RE = re.compile(
    r"(\d{1,2})\s+([a-záéíóúñ]+)\s+(\d{4})",
    re.IGNORECASE,
)

_SPANISH_MONTHS: dict[str, int] = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


@dataclass(frozen=True, slots=True)
class FetchedBcvRate:
    rate_date: date
    rate_ves_per_usd: Decimal
    source: str
    rate_ves_per_eur: Decimal | None = None


def _quantize_rate(value: Decimal) -> Decimal:
    if not value.is_finite() or value <= 0 or value > _MAX_RATE:
        raise ValueError("BCV rate out of range")

    return value.quantize(_QUANT_6, rounding=ROUND_HALF_UP)


def _parse_venezuelan_decimal(raw: str) -> Decimal:
    cleaned = raw.strip().replace(" ", "")

    if not cleaned:
        raise ValueError("Empty BCV rate string")

    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")

    try:
        parsed = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid BCV rate decimal: {raw!r}") from exc

    return _quantize_rate(parsed)


def _extract_bcv_date(html: str, *, fallback_date: date) -> date:
    content_match = _BCV_DATE_CONTENT_RE.search(html)

    if content_match is not None:
        try:
            return date.fromisoformat(content_match.group(1))
        except ValueError:
            pass

    text_match = _BCV_DATE_TEXT_RE.search(html)

    if text_match is not None:
        sp_match = _SPANISH_DATE_RE.search(text_match.group(1))

        if sp_match is not None:
            day_num = int(sp_match.group(1))
            month_name = sp_match.group(2).lower()
            year_num = int(sp_match.group(3))
            month_num = _SPANISH_MONTHS.get(month_name)

            if month_num is not None:
                try:
                    return date(year_num, month_num, day_num)
                except ValueError:
                    pass

    return fallback_date


def parse_bcv_html(html: str, *, fallback_date: date) -> FetchedBcvRate:
    match = _BCV_DOLAR_BLOCK_RE.search(html)

    if match is None:
        raise ValueError("BCV HTML does not contain USD rate block")

    rate_value = _parse_venezuelan_decimal(match.group(1))
    rate_date = _extract_bcv_date(html, fallback_date=fallback_date)

    eur_value: Decimal | None = None
    eur_match = _BCV_EURO_BLOCK_RE.search(html)
    if eur_match is not None:
        try:
            eur_value = _parse_venezuelan_decimal(eur_match.group(1))
        except ValueError:
            eur_value = None

    return FetchedBcvRate(
        rate_date=rate_date,
        rate_ves_per_usd=rate_value,
        source="BCV",
        rate_ves_per_eur=eur_value,
    )


def _extract_dolarapi_date(
    payload: dict[object, object], *, fallback_date: date
) -> tuple[date, bool]:
    raw_updated = payload.get("fechaActualizacion")
    if isinstance(raw_updated, str) and raw_updated.strip():
        iso_str = raw_updated.strip()
        if iso_str.endswith("Z"):
            iso_str = iso_str[:-1] + "+00:00"
        try:
            parsed_dt = datetime.fromisoformat(iso_str)
            if parsed_dt.tzinfo is not None:
                return parsed_dt.astimezone(CARACAS_TZ).date(), True
            return parsed_dt.date(), True
        except ValueError:
            return fallback_date, False
    return fallback_date, False


def parse_dolarapi_eur_rate(
    payload: object, *, fallback_date: date | None = None
) -> tuple[Decimal, date | None] | None:
    if not isinstance(payload, dict):
        return None
    raw_avg = payload.get("promedio")
    if isinstance(raw_avg, bool) or not isinstance(
        raw_avg, int | float | str | Decimal
    ):
        return None
    try:
        rate_value = _quantize_rate(Decimal(str(raw_avg).strip()))
    except ValueError, InvalidOperation:
        return None
    if fallback_date is None:
        return rate_value, None
    parsed_date, has_explicit = _extract_dolarapi_date(
        payload, fallback_date=fallback_date
    )
    return rate_value, (parsed_date if has_explicit else None)


def parse_dolarapi_json(payload: object, *, fallback_date: date) -> FetchedBcvRate:
    if not isinstance(payload, dict):
        raise ValueError("DolarAPI payload must be a JSON object")  # noqa: TRY004

    raw_avg = payload.get("promedio")
    if isinstance(raw_avg, bool) or not isinstance(
        raw_avg, int | float | str | Decimal
    ):
        raise ValueError("DolarAPI payload missing numeric promedio")  # noqa: TRY004

    try:
        rate_value = _quantize_rate(Decimal(str(raw_avg).strip()))
    except InvalidOperation as exc:
        raise ValueError("Invalid promedio in DolarAPI payload") from exc

    rate_date, _ = _extract_dolarapi_date(payload, fallback_date=fallback_date)

    return FetchedBcvRate(
        rate_date=rate_date,
        rate_ves_per_usd=rate_value,
        source="BCV (dolarapi)",
    )


def parse_dolarapi_history_json(payload: object) -> list[FetchedBcvRate]:
    if not isinstance(payload, list):
        raise ValueError("DolarAPI history payload must be a JSON array")  # noqa: TRY004

    by_date: dict[date, FetchedBcvRate] = {}

    for entry in payload:
        if not isinstance(entry, dict):
            continue

        raw_date = entry.get("fecha")
        raw_avg = entry.get("promedio")

        if not isinstance(raw_date, str) or isinstance(raw_avg, bool):
            continue

        if not isinstance(raw_avg, int | float | str | Decimal):
            continue

        try:
            parsed_date = date.fromisoformat(raw_date.strip())
            rate_value = _quantize_rate(Decimal(str(raw_avg).strip()))
        except ValueError, InvalidOperation:
            continue

        by_date[parsed_date] = FetchedBcvRate(
            rate_date=parsed_date,
            rate_ves_per_usd=rate_value,
            source="BCV (dolarapi)",
        )

    return [by_date[d] for d in sorted(by_date)]


async def _fetch_eur_fallback(
    eur_fallback_url: str | None,
    *,
    expected_date: date,
    fallback_date: date,
    timeout_seconds: float,
    headers: dict[str, str],
    shared: _KeepAliveTransport | None,
    transport: httpx.AsyncBaseTransport | None,
    use_shared: bool,
) -> Decimal | None:
    if not eur_fallback_url:
        return None
    async with httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=True,
        headers=headers,
        transport=shared if use_shared else transport,
    ) as client:
        try:
            resp = await client.get(eur_fallback_url)
            resp.raise_for_status()
            parsed_eur = parse_dolarapi_eur_rate(
                resp.json(), fallback_date=fallback_date
            )
            if parsed_eur is None:
                return None
            eur_rate, eur_date = parsed_eur
            if eur_date is not None and eur_date != expected_date:
                logger.warning(
                    "Skipping BCV EUR fallback (%s): date %s != USD date %s",
                    eur_fallback_url,
                    eur_date,
                    expected_date,
                )
                return None
            return eur_rate
        except (httpx.HTTPError, ValueError, OSError) as exc:
            logger.warning("Fallback BCV EUR fetch failed (%s): %s", eur_fallback_url, exc)
            return None


async def fetch_official_bcv_rate(
    *,
    bcv_url: str,
    fallback_url: str,
    eur_fallback_url: str | None = None,
    ca_bundle: str | None = None,
    timeout_seconds: float = 10.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FetchedBcvRate | None:
    fallback_date = datetime.now(CARACAS_TZ).date()
    headers = {"User-Agent": "NightingaleAPI/0.1 (+bcv-rate-sync)"}

    use_shared = (
        transport is None and not ca_bundle and httpx.AsyncClient is _REAL_ASYNC_CLIENT
    )
    shared = _shared_transport() if use_shared else None
    eur_use_shared = transport is None and httpx.AsyncClient is _REAL_ASYNC_CLIENT
    eur_shared = _shared_transport() if eur_use_shared else None

    primary_parsed: FetchedBcvRate | None = None
    async with httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=True,
        headers=headers,
        verify=True if use_shared else (ca_bundle if ca_bundle else True),
        transport=shared if use_shared else transport,
    ) as primary_client:
        try:
            resp = await primary_client.get(bcv_url)
            resp.raise_for_status()
            primary_parsed = parse_bcv_html(resp.text, fallback_date=fallback_date)
        except (httpx.HTTPError, ValueError, OSError) as exc:
            logger.warning("Primary BCV fetch failed (%s): %s", bcv_url, exc)

    if primary_parsed is not None:
        if primary_parsed.rate_ves_per_eur is None and eur_fallback_url:
            eur_rate = await _fetch_eur_fallback(
                eur_fallback_url,
                expected_date=primary_parsed.rate_date,
                fallback_date=fallback_date,
                timeout_seconds=timeout_seconds,
                headers=headers,
                shared=eur_shared,
                transport=transport,
                use_shared=eur_use_shared,
            )
            if eur_rate is not None:
                primary_parsed = replace(primary_parsed, rate_ves_per_eur=eur_rate)
        return primary_parsed

    async with httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=True,
        headers=headers,
        transport=eur_shared if eur_use_shared else transport,
    ) as fallback_client:
        try:
            resp = await fallback_client.get(fallback_url)
            resp.raise_for_status()

            parsed = parse_dolarapi_json(resp.json(), fallback_date=fallback_date)
            if eur_fallback_url:
                eur_rate = await _fetch_eur_fallback(
                    eur_fallback_url,
                    expected_date=parsed.rate_date,
                    fallback_date=fallback_date,
                    timeout_seconds=timeout_seconds,
                    headers=headers,
                    shared=eur_shared,
                    transport=transport,
                    use_shared=eur_use_shared,
                )
                if eur_rate is not None:
                    parsed = replace(parsed, rate_ves_per_eur=eur_rate)
            return parsed
        except (httpx.HTTPError, ValueError, OSError) as exc:
            logger.warning("Fallback BCV fetch failed (%s): %s", fallback_url, exc)

    return None


async def fetch_official_bcv_history(
    *,
    history_url: str,
    timeout_seconds: float = 15.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[FetchedBcvRate]:
    headers = {"User-Agent": "NightingaleAPI/0.1 (+bcv-rate-sync)"}
    use_shared = transport is None and httpx.AsyncClient is _REAL_ASYNC_CLIENT
    async with httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=True,
        headers=headers,
        transport=_shared_transport() if use_shared else transport,
    ) as client:
        try:
            resp = await client.get(history_url)
            resp.raise_for_status()

            return parse_dolarapi_history_json(resp.json())
        except (httpx.HTTPError, ValueError, OSError) as exc:
            logger.warning("Historical BCV fetch failed (%s): %s", history_url, exc)

            return []
