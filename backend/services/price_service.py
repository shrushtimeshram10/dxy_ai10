"""Live market price tracking via Yahoo Finance Chart API."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import requests

import services.ssl_setup  # noqa: F401 — configure SSL before HTTPS

SYMBOLS = {
    "DXY": "DX-Y.NYB",
    "XAUUSD": "GC=F",
    "BTC": "BTC-USD",
    "NAS100": "^NDX",
    "SP500": "^GSPC",
    "WTI": "CL=F",
    "US10Y": "^TNX",
    "US2Y": "^IRX",
}

FALLBACK = {
    "DXY": {"price": 104.73, "change_pct": 0.30, "high": 105.12, "low": 104.41},
    "XAUUSD": {"price": 2321.0, "change_pct": -0.42, "high": 2335.0, "low": 2310.0},
    "BTC": {"price": 67284.0, "change_pct": -1.18, "high": 68500.0, "low": 66800.0},
    "NAS100": {"price": 19847.0, "change_pct": -0.55, "high": 19980.0, "low": 19720.0},
    "SP500": {"price": 5420.0, "change_pct": -0.40, "high": 5450.0, "low": 5390.0},
    "WTI": {"price": 78.42, "change_pct": 0.21, "high": 79.10, "low": 77.80},
    "US10Y": {"price": 4.47, "change_pct": 0.05, "high": 4.52, "low": 4.41},
    "US2Y": {"price": 4.83, "change_pct": 0.07, "high": 4.88, "low": 4.76},
}

_YAHOO_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}

_cache: dict[str, Any] = {"prices": {}, "history": {"DXY": []}, "updated_at": None, "source": "unknown"}
_session = requests.Session()
_session.headers.update(_YAHOO_HEADERS)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        f = float(val)
        return default if f != f else f
    except (TypeError, ValueError):
        return default


def _format_price(key: str, price: float) -> str:
    if key in ("US10Y", "US2Y"):
        return f"{price:.2f}%"
    if key == "BTC":
        return f"{price:,.0f}"
    if key in ("XAUUSD", "NAS100", "SP500"):
        return f"{price:,.0f}"
    return f"{price:.2f}"


def _sentiment(change_pct: float, inverse: bool = False) -> str:
    if abs(change_pct) < 0.05:
        return "Neutral"
    bullish = change_pct > 0
    if inverse:
        bullish = not bullish
    return "Bullish" if bullish else "Bearish"


def _make_price_entry(key: str, price: float, change_pct: float, high: float, low: float, source: str) -> dict[str, Any]:
    prev = price / (1 + change_pct / 100) if change_pct else price
    change = price - prev
    inverse = key in ("XAUUSD", "BTC", "NAS100", "SP500")
    return {
        "symbol": key,
        "price": round(price, 4),
        "display": _format_price(key, price),
        "change": round(change, 4),
        "change_pct": round(change_pct, 3),
        "high": round(high, 4),
        "low": round(low, 4),
        "sentiment": _sentiment(change_pct, inverse=inverse),
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def _fallback_entry(key: str) -> dict[str, Any]:
    fb = FALLBACK[key]
    return _make_price_entry(key, fb["price"], fb["change_pct"], fb["high"], fb["low"], "fallback")


def _fetch_yahoo_chart(symbol: str) -> dict[str, Any] | None:
    """Fetch live quote via Yahoo v8 chart API (works with truststore on Windows)."""
    encoded = quote(symbol, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}"
    resp = _session.get(url, params={"interval": "1m", "range": "1d"}, timeout=15)
    resp.raise_for_status()

    results = resp.json().get("chart", {}).get("result") or []
    if not results:
        return None

    result = results[0]
    meta = result.get("meta") or {}
    price = _safe_float(meta.get("regularMarketPrice") or meta.get("previousClose"))
    if not price:
        return None

    prev = _safe_float(meta.get("chartPreviousClose") or meta.get("previousClose"), price)
    change_pct = ((price - prev) / prev * 100) if prev else 0.0

    closes: list[float] = []
    quotes = (result.get("indicators") or {}).get("quote") or [{}]
    raw_closes = quotes[0].get("close") or []
    closes = [float(c) for c in raw_closes if c is not None]

    day_high = max(closes) if closes else _safe_float(meta.get("regularMarketDayHigh"), price)
    day_low = min(closes) if closes else _safe_float(meta.get("regularMarketDayLow"), price)

    return {
        "price": price,
        "change_pct": change_pct,
        "high": day_high,
        "low": day_low,
        "closes": closes[-80:],
    }


async def fetch_prices() -> dict[str, Any]:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _fetch_prices_sync)


def _fetch_prices_sync() -> dict[str, Any]:
    prices: dict[str, Any] = {}
    dxy_history: list[float] = list(_cache["history"].get("DXY", []))
    live_count = 0

    for key, symbol in SYMBOLS.items():
        try:
            chart = _fetch_yahoo_chart(symbol)
            if not chart:
                raise ValueError(f"empty chart for {symbol}")

            prices[key] = _make_price_entry(
                key, chart["price"], chart["change_pct"], chart["high"], chart["low"], "yahoo"
            )
            live_count += 1

            if key == "DXY" and chart.get("closes"):
                dxy_history = [round(c, 3) for c in chart["closes"]]
        except Exception:
            if key in _cache.get("prices", {}):
                prices[key] = {**_cache["prices"][key], "source": "cached"}
            else:
                prices[key] = _fallback_entry(key)

    if not dxy_history:
        dxy = prices.get("DXY", _fallback_entry("DXY"))
        base = dxy.get("price", 104.73)
        dxy_history = [round(base - 0.4 + i * 0.01, 3) for i in range(80)]

    source = "yahoo" if live_count >= 4 else ("mixed" if live_count else "fallback")
    result = {
        "prices": prices,
        "dxy_sparkline": dxy_history,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "live_symbols": live_count,
    }
    _cache.update(result)
    return result


def get_cached_prices() -> dict[str, Any]:
    if _cache.get("prices"):
        return _cache
    return _fetch_prices_sync()
