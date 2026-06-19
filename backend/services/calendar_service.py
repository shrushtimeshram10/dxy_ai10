"""Economic calendar — Finnhub API with curated fallback data."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from config import settings

_cache: dict[str, Any] = {"today": [], "upcoming": [], "updated_at": None}

HIGH_IMPACT_EVENTS = {
    "cpi", "core cpi", "ppi", "fomc", "fed", "interest rate", "nfp",
    "non-farm", "jobless claims", "gdp", "pce", "inflation", "employment",
    "retail sales", "ism", "powell", "treasury",
}


def _impact_level(event: str) -> str:
    lower = event.lower()
    if any(k in lower for k in HIGH_IMPACT_EVENTS):
        return "high"
    return "medium"


def _demo_today() -> list[dict]:
    return [
        {"time": "08:30", "name": "Core CPI (MoM)", "previous": "0.3%", "forecast": "0.3%", "actual": "0.4%", "impact": "high", "beat": True},
        {"time": "08:30", "name": "Initial Jobless Claims", "previous": "218K", "forecast": "220K", "actual": "215K", "impact": "high", "beat": True},
        {"time": "10:00", "name": "Michigan Consumer Sentiment", "previous": "77.2", "forecast": "76.5", "actual": None, "impact": "medium"},
        {"time": "13:00", "name": "30Y Treasury Auction", "previous": "4.60%", "forecast": "4.65%", "actual": None, "impact": "medium"},
        {"time": "15:30", "name": "Fed's Williams speech", "previous": "—", "forecast": "—", "actual": None, "impact": "high"},
    ]


def _demo_upcoming() -> list[dict]:
    base = datetime.now()
    return [
        {"date": (base + timedelta(days=1)).strftime("%b %d"), "name": "FOMC Meeting Minutes", "impact": "high"},
        {"date": (base + timedelta(days=3)).strftime("%b %d"), "name": "NFP (Non-Farm Payroll)", "impact": "high"},
        {"date": (base + timedelta(days=7)).strftime("%b %d"), "name": "Core PCE Price Index", "impact": "high"},
        {"date": (base + timedelta(days=9)).strftime("%b %d"), "name": "GDP Final Q1", "impact": "medium"},
        {"date": (base + timedelta(days=22)).strftime("%b %d"), "name": "CPI (YoY)", "impact": "high"},
        {"date": (base + timedelta(days=43)).strftime("%b %d"), "name": "Fed Rate Decision", "impact": "high"},
    ]


async def fetch_calendar() -> dict[str, Any]:
    if settings.finnhub_api_key:
        try:
            data = await _fetch_finnhub()
            if data["today"] or data["upcoming"]:
                _cache.update({**data, "updated_at": datetime.now(timezone.utc).isoformat()})
                return _cache
        except Exception:
            pass

    result = {
        "today": _demo_today(),
        "upcoming": _demo_upcoming(),
        "date_label": datetime.now().strftime("%B %d, %Y"),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": "demo",
    }
    _cache.update(result)
    return result


async def _fetch_finnhub() -> dict[str, Any]:
    today = datetime.now().strftime("%Y-%m-%d")
    end = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")
    url = "https://finnhub.io/api/v1/calendar/economic"
    params = {"from": today, "to": end, "token": settings.finnhub_api_key}

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        events = resp.json().get("economicCalendar", [])

    today_events = []
    upcoming = []
    now_date = datetime.now().strftime("%Y-%m-%d")

    for ev in events:
        item = {
            "time": ev.get("time", "—")[:5] if ev.get("time") else "—",
            "name": ev.get("event", "Unknown"),
            "previous": str(ev.get("prev", "—")),
            "forecast": str(ev.get("estimate", "—")),
            "actual": str(ev.get("actual")) if ev.get("actual") is not None else None,
            "impact": _impact_level(ev.get("event", "")),
            "country": ev.get("country", "US"),
        }
        if ev.get("date") == now_date and ev.get("country") == "US":
            if item["actual"] and item["forecast"] not in ("—", "None", None):
                try:
                    item["beat"] = float(item["actual"]) > float(item["forecast"])
                except ValueError:
                    item["beat"] = None
            today_events.append(item)
        elif ev.get("country") == "US" and item["impact"] == "high":
            upcoming.append({
                "date": datetime.strptime(ev["date"], "%Y-%m-%d").strftime("%b %d"),
                "name": item["name"],
                "impact": item["impact"],
            })

    return {
        "today": today_events[:20] or _demo_today(),
        "upcoming": upcoming[:15] or _demo_upcoming(),
        "date_label": datetime.now().strftime("%B %d, %Y"),
        "source": "finnhub",
    }


def get_cached_calendar() -> dict[str, Any]:
    if _cache.get("today"):
        return _cache
    return {
        "today": _demo_today(),
        "upcoming": _demo_upcoming(),
        "date_label": datetime.now().strftime("%B %d, %Y"),
        "source": "demo",
    }
