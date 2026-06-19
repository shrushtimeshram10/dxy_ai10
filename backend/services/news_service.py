"""News aggregation from RSS feeds with deduplication."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timezone
from typing import Any

import feedparser
import httpx

from config import settings

FEEDS = [
    ("Reuters Markets", "https://feeds.reuters.com/reuters/businessNews"),
    ("Reuters World", "https://feeds.reuters.com/Reuters/worldNews"),
]

FINNHUB_CATEGORIES = ["general", "forex", "crypto"]

_cache: dict[str, Any] = {"items": [], "updated_at": None}
_seen_hashes: set[str] = set()


def _hash_item(title: str, link: str) -> str:
    return hashlib.md5(f"{title}|{link}".encode()).hexdigest()


def _categorize(title: str, summary: str = "") -> str:
    text = f"{title} {summary}".lower()
    if any(w in text for w in ("fed", "powell", "fomc", "rate cut", "rate hike", "treasury yield")):
        return "fed"
    if any(w in text for w in ("iran", "israel", "ukraine", "russia", "china", "taiwan", "war", "tariff", "hormuz", "geopolit")):
        return "geo"
    if any(w in text for w in ("cpi", "inflation", "nfp", "gdp", "jobless", "ppi", "employment", "macro")):
        return "macro"
    if any(w in text for w in ("apple", "celebrity", "iphone", "entertainment")):
        return "other"
    return "macro"


async def fetch_news() -> list[dict[str, Any]]:
    loop = asyncio.get_event_loop()
    items = await loop.run_in_executor(None, _fetch_rss_sync)

    if settings.finnhub_api_key:
        finnhub_items = await _fetch_finnhub_news()
        items.extend(finnhub_items)

    unique: dict[str, dict] = {}
    for item in items:
        h = _hash_item(item["headline"], item.get("url", ""))
        if h not in unique:
            unique[h] = item

    sorted_items = sorted(unique.values(), key=lambda x: x.get("published_ts", 0), reverse=True)
    _cache["items"] = sorted_items[:50]
    _cache["updated_at"] = datetime.now(timezone.utc).isoformat()
    return _cache["items"]


def _fetch_rss_sync() -> list[dict]:
    items = []
    for source, url in FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:15]:
                title = entry.get("title", "")
                summary = entry.get("summary", "")[:300]
                h = _hash_item(title, entry.get("link", ""))
                if h in _seen_hashes:
                    continue
                published = entry.get("published_parsed")
                ts = datetime(*published[:6], tzinfo=timezone.utc).timestamp() if published else 0
                items.append({
                    "headline": title,
                    "summary": summary,
                    "source": source,
                    "url": entry.get("link", ""),
                    "category": _categorize(title, summary),
                    "published": entry.get("published", ""),
                    "published_ts": ts,
                })
        except Exception:
            continue
    return items


async def _fetch_finnhub_news() -> list[dict]:
    items = []
    async with httpx.AsyncClient(timeout=15) as client:
        for cat in FINNHUB_CATEGORIES:
            url = f"https://finnhub.io/api/v1/news?category={cat}&token={settings.finnhub_api_key}"
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                for article in resp.json()[:10]:
                    title = article.get("headline", "")
                    summary = article.get("summary", "")[:300]
                    items.append({
                        "headline": title,
                        "summary": summary,
                        "source": article.get("source", "Finnhub"),
                        "url": article.get("url", ""),
                        "category": _categorize(title, summary),
                        "published": datetime.fromtimestamp(article.get("datetime", 0), tz=timezone.utc).strftime("%H:%M UTC"),
                        "published_ts": article.get("datetime", 0),
                    })
            except Exception:
                continue
    return items


def get_demo_news() -> list[dict]:
    return [
        {"headline": "Core CPI 3.4% vs 3.1% expected — inflation hotter than forecast", "summary": "US core inflation beat expectations.", "source": "BLS", "category": "macro", "published": "08:32 ET", "published_ts": 0, "score": 94, "dxy": "↑ Bullish", "gold": "↓ Bearish", "btc": "↓ Bearish", "nas": "↓ Bearish", "reasoning": "Core inflation above consensus wipes out June cut probability."},
        {"headline": "Powell: 'Not yet confident inflation on sustained path to 2%'", "summary": "Fed chair hawkish commentary.", "source": "Reuters", "category": "fed", "published": "09:15 ET", "published_ts": 0, "score": 88, "dxy": "↑ Bullish", "gold": "↓ Bearish", "btc": "↓ Bearish", "nas": "↓ Bearish", "reasoning": "Hawkish Fed language reinforces dollar strength."},
        {"headline": "Iran threatens Strait of Hormuz closure amid escalating tensions", "summary": "Geopolitical escalation in Middle East.", "source": "FinancialJuice", "category": "geo", "published": "07:45 ET", "published_ts": 0, "score": 82, "dxy": "↑ Safe-haven", "gold": "↑ Bullish", "btc": "↑ Slight", "nas": "↓ Bearish", "reasoning": "Geopolitical risk spikes safe-haven demand for USD and gold."},
        {"headline": "China retaliates with 25% tariff on US agricultural goods", "summary": "Trade war escalation.", "source": "Reuters", "category": "geo", "published": "22:10 ET", "published_ts": 0, "score": 77, "dxy": "↑ Bullish", "gold": "↑ Slight", "btc": "↓ Bearish", "nas": "↓ Bearish", "reasoning": "Trade war escalation drives risk-off flows into USD."},
        {"headline": "US 10Y Treasury auction — strong demand, bid-to-cover 2.64x", "summary": "Treasury auction results.", "source": "Treasury", "category": "macro", "published": "13:00 ET", "published_ts": 0, "score": 71, "dxy": "↑ Slight", "gold": "↓ Slight", "btc": "→ Neutral", "nas": "→ Neutral", "reasoning": "Strong auction supports yields and USD."},
        {"headline": "Weekly Jobless Claims 215K vs 220K expected", "summary": "Labor market remains tight.", "source": "DOL", "category": "macro", "published": "08:30 ET", "published_ts": 0, "score": 63, "dxy": "↑ Slight", "gold": "↓ Slight", "btc": "→ Neutral", "nas": "→ Neutral", "reasoning": "Tight labor reinforces Fed patience."},
        {"headline": "Apple announces new iPhone SE model", "summary": "Product launch.", "source": "Apple", "category": "other", "published": "10:00 ET", "published_ts": 0, "score": 4, "dxy": "→", "gold": "→", "btc": "→", "nas": "→", "reasoning": "AI filtered: zero macro implications."},
    ]


def get_cached_news() -> list[dict]:
    return _cache.get("items") or get_demo_news()
