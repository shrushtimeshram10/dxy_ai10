"""Stale-while-revalidate cache for market analysis (question-keyed, not snapshot-keyed)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from config import settings


@dataclass
class AnalysisCacheEntry:
    text: str
    provider: str
    question: str
    created_at: float
    fresh_until: float
    stale_until: float

    @property
    def age_seconds(self) -> int:
        return int(time.time() - self.created_at)

    @property
    def is_fresh(self) -> bool:
        return time.time() < self.fresh_until

    @property
    def is_stale_servable(self) -> bool:
        now = time.time()
        return self.fresh_until <= now < self.stale_until

    @property
    def is_expired(self) -> bool:
        return time.time() >= self.stale_until

    @property
    def ttl_remaining_seconds(self) -> int:
        return max(0, int(self.fresh_until - time.time()))


# question_hash -> entry
_analysis_cache: dict[str, AnalysisCacheEntry] = {}
_revalidate_tasks: dict[str, asyncio.Task] = {}
_revalidate_lock = asyncio.Lock()


def normalize_question(question: str) -> str:
    """Collapse whitespace and lowercase for stable cache keys."""
    q = question.lower().strip()
    q = re.sub(r"\s+", " ", q)
    return q


def analysis_cache_key(question: str) -> str:
    normalized = normalize_question(question)
    return hashlib.sha256(normalized.encode()).hexdigest()[:24]


def _detect_assets(question: str) -> set[str]:
    q = question.lower()
    assets: set[str] = set()
    if any(w in q for w in ("dxy", "dollar", "usd index", "us dollar")):
        assets.add("dxy")
    if any(w in q for w in ("gold", "xau", "xauusd")):
        assets.add("gold")
    if any(w in q for w in ("btc", "bitcoin", "crypto")):
        assets.add("btc")
    if any(w in q for w in ("nas", "nas100", "nasdaq", "equities", "stocks")):
        assets.add("nas")
    if any(w in q for w in ("oil", "wti", "brent", "crude")):
        assets.add("oil")
    if any(w in q for w in ("forex", "eur", "gbp", "yen", "currency pair")):
        assets.add("forex")
    if any(w in q for w in ("cpi", "inflation", "fed", "fomc", "nfp", "gdp", "macro")):
        assets.add("macro")
    return assets or {"general"}


def fresh_and_stale_ttl(question: str) -> tuple[int, int]:
    """
    Return (fresh_ttl_seconds, stale_ttl_seconds) based on query type.
    Fresh window: serve cache with no API call.
    Stale window: serve cache + background revalidate.
    """
    q = question.lower()
    assets = _detect_assets(question)

    # Urgent / breaking queries — shorter cache
    if any(w in q for w in ("breaking", "just now", "right now", "immediate", "live")):
        fresh = 15 * 60   # 15 min
        stale = 30 * 60   # 30 min total
    # Multi-asset macro overview — longest cache (data moves slowly)
    elif len(assets) >= 3 or "macro" in assets:
        fresh = settings.ai_analysis_fresh_ttl_seconds  # default 30 min
        stale = settings.ai_analysis_stale_ttl_seconds  # default 60 min
    # Single-asset focused
    elif len(assets) == 1:
        fresh = max(15 * 60, settings.ai_analysis_fresh_ttl_seconds - 5 * 60)  # ~25 min
        stale = settings.ai_analysis_stale_ttl_seconds
    else:
        fresh = settings.ai_analysis_fresh_ttl_seconds
        stale = settings.ai_analysis_stale_ttl_seconds

    return fresh, stale


def get_cached_analysis(question: str) -> AnalysisCacheEntry | None:
    key = analysis_cache_key(question)
    entry = _analysis_cache.get(key)
    if not entry:
        return None
    if entry.is_expired:
        del _analysis_cache[key]
        return None
    return entry


def set_cached_analysis(
    question: str,
    text: str,
    provider: str,
    *,
    fresh_ttl: int | None = None,
    stale_ttl: int | None = None,
) -> AnalysisCacheEntry:
    fresh, stale = fresh_and_stale_ttl(question)
    if fresh_ttl is not None:
        fresh = fresh_ttl
    if stale_ttl is not None:
        stale = stale_ttl
    if stale < fresh:
        stale = fresh * 2

    now = time.time()
    key = analysis_cache_key(question)
    entry = AnalysisCacheEntry(
        text=text,
        provider=provider,
        question=normalize_question(question),
        created_at=now,
        fresh_until=now + fresh,
        stale_until=now + stale,
    )
    _analysis_cache[key] = entry

    # Evict oldest if over limit
    if len(_analysis_cache) > 100:
        oldest_key = min(_analysis_cache, key=lambda k: _analysis_cache[k].created_at)
        del _analysis_cache[oldest_key]

    return entry


def is_revalidating(question: str) -> bool:
    key = analysis_cache_key(question)
    task = _revalidate_tasks.get(key)
    return task is not None and not task.done()


async def schedule_revalidation(
    question: str,
    context: dict,
    fetch_fn: Callable[[str, dict], Awaitable[dict[str, Any]]],
) -> bool:
    """
    Background refresh for stale cache entry. Returns True if a new task was started.
    fetch_fn must return {text, provider} on success.
    """
    key = analysis_cache_key(question)

    async with _revalidate_lock:
        existing = _revalidate_tasks.get(key)
        if existing and not existing.done():
            return False

        async def _run() -> None:
            try:
                result = await fetch_fn(question, context)
                if result.get("text"):
                    set_cached_analysis(question, result["text"], result.get("provider", "gemini"))
            except Exception:
                pass  # Keep serving stale entry
            finally:
                _revalidate_tasks.pop(key, None)

        _revalidate_tasks[key] = asyncio.create_task(_run())
        return True


def get_cache_stats() -> dict[str, Any]:
    now = time.time()
    fresh = sum(1 for e in _analysis_cache.values() if e.is_fresh)
    stale = sum(1 for e in _analysis_cache.values() if e.is_stale_servable)
    return {
        "analysis_cache_entries": len(_analysis_cache),
        "fresh_entries": fresh,
        "stale_entries": stale,
        "revalidating": sum(1 for t in _revalidate_tasks.values() if not t.done()),
    }
