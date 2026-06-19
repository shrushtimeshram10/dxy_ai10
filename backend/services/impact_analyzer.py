"""DXY movement explanation and cross-asset impact engine."""

from __future__ import annotations

from typing import Any

from services.analysis_cache import (
    get_cached_analysis,
    is_revalidating,
    schedule_revalidation,
    set_cached_analysis,
)
from services.llm_service import LLMQuotaExceeded, generate_text, is_quota_blocked, llm_configured

CORRELATIONS = {
    "Gold": -0.82,
    "BTC": -0.61,
    "NAS100": -0.54,
    "EUR/USD": -0.91,
    "GBP/USD": -0.84,
    "Oil": 0.18,
}

QUOTA_USER_MESSAGE = (
    "Gemini API quota reached. Showing rule-based analysis instead. "
    "AI calls are cached and rate-limited — try again in a few minutes, "
    "or upgrade your quota at https://aistudio.google.com"
)


def _market_snapshot(context: dict) -> str:
    prices = context.get("prices", {}).get("prices", context.get("prices", {}))
    if isinstance(prices.get("prices"), dict):
        prices = prices["prices"]

    lines = []
    for key, label in [
        ("DXY", "DXY"),
        ("XAUUSD", "Gold"),
        ("BTC", "Bitcoin"),
        ("NAS100", "NAS100"),
        ("US10Y", "10Y Yield"),
        ("WTI", "WTI Oil"),
    ]:
        p = prices.get(key, {})
        if p:
            lines.append(
                f"- {label}: {p.get('display', p.get('price', 'N/A'))} "
                f"({p.get('change_pct', 0):+.2f}%) — {p.get('sentiment', 'Neutral')}"
            )

    news = context.get("news") or []
    if news:
        lines.append("\nTop headlines:")
        for n in news[:5]:
            lines.append(f"- [{n.get('score', '?')}/100] {n.get('headline', '')}")

    insight = context.get("insight", {})
    if insight.get("insight"):
        lines.append(f"\nCurrent insight: {insight['insight']}")

    return "\n".join(lines) if lines else "Limited market data available."


def build_market_insight(prices: dict, top_news: list[dict] | None = None) -> dict[str, Any]:
    dxy = prices.get("prices", {}).get("DXY", {})
    change_pct = dxy.get("change_pct", 0)
    price = dxy.get("price", 0)

    direction = "higher" if change_pct > 0 else "lower" if change_pct < 0 else "flat"
    top = (top_news or [{}])[0] if top_news else {}

    headline = top.get("headline", "No major catalyst in last hour")
    score = top.get("score", 0)

    gold = prices.get("prices", {}).get("XAUUSD", {})
    btc = prices.get("prices", {}).get("BTC", {})
    nas = prices.get("prices", {}).get("NAS100", {})

    if score >= 75:
        insight = (
            f"DXY pushing {direction} ({change_pct:+.2f}%) after high-impact news: {headline[:80]}. "
            f"Gold {gold.get('sentiment', 'Neutral').lower()}, BTC {btc.get('sentiment', 'neutral').lower()}, "
            f"NAS100 {nas.get('sentiment', 'neutral').lower()}. "
            f"Watch {price + 0.3:.2f} as next resistance." if change_pct > 0 else
            f"DXY drifting {direction} ({change_pct:+.2f}%). Key driver: {headline[:80]}. "
            f"Gold {gold.get('sentiment', 'neutral').lower()}, BTC {btc.get('sentiment', 'neutral').lower()}. "
            f"Risk assets may find support if dollar weakness persists."
        )
    else:
        insight = (
            f"DXY trading {direction} at {price:.2f} ({change_pct:+.2f}%). "
            f"No major macro catalyst detected. Gold at {gold.get('display', '—')}, "
            f"BTC at {btc.get('display', '—')}, NAS100 at {nas.get('display', '—')}. "
            f"Monitor Fed speakers and yields for direction."
        )

    impacts = {
        "gold": _impact_label(change_pct, inverse=True),
        "btc": _impact_label(change_pct, inverse=True),
        "nas": _impact_label(change_pct, inverse=True),
        "forex": "USD pairs follow DXY direction — EUR/USD and GBP/USD typically inverse.",
    }

    return {
        "insight": insight,
        "dxy_change_pct": change_pct,
        "top_event": {
            "headline": headline,
            "score": score,
            "reasoning": top.get("reasoning", ""),
            "source": top.get("source", ""),
            "published": top.get("published", ""),
        } if score >= 50 else None,
        "impacts": impacts,
        "correlations": CORRELATIONS,
    }


def _impact_label(dxy_change: float, inverse: bool = False) -> str:
    if abs(dxy_change) < 0.05:
        return "Neutral"
    bullish_dxy = dxy_change > 0
    if inverse:
        return "Bearish" if bullish_dxy else "Bullish"
    return "Bullish" if bullish_dxy else "Bearish"


def _build_prompt(question: str, context: dict) -> str:
    snapshot = _market_snapshot(context)
    return f"""You are an expert macro trading analyst specializing in DXY (US Dollar Index) and cross-asset impacts.

Trader question:
{question}

Live market snapshot:
{snapshot}

Instructions:
- Answer THIS specific question directly — do not give a generic template response.
- Explain the DXY transmission mechanism (rates, Fed expectations, safe-haven flows).
- Cover expected impact on Gold (XAUUSD), Bitcoin, NAS100, and major forex pairs.
- Use simple, actionable language for active traders.
- Keep under 250 words."""


async def _fetch_gemini_analysis(question: str, context: dict) -> dict[str, Any]:
    """Call Gemini API (no SWR logic — used for fresh fetch and background revalidation)."""
    prompt = _build_prompt(question, context)
    text = await generate_text(
        prompt,
        temperature=0.6,
        max_tokens=600,
        cache_prefix="analysis_prompt",  # secondary prompt cache; SWR cache is question-keyed
        cache_ttl=0,  # disable prompt-level TTL; analysis_cache handles retention
    )
    provider = "gemini" if llm_configured() else "openai"
    return {"text": text, "provider": provider}


def _result_from_cache(entry, *, stale: bool, revalidating: bool) -> dict[str, Any]:
    return {
        "text": entry.text,
        "provider": entry.provider,
        "degraded": False,
        "retry_in_seconds": 0,
        "cached": True,
        "stale": stale,
        "revalidating": revalidating,
        "cache_age_seconds": entry.age_seconds,
        "cache_ttl_remaining_seconds": entry.ttl_remaining_seconds,
    }


async def deep_analysis(question: str, context: dict) -> dict[str, Any]:
    """
    Stale-while-revalidate flow:
    1. Fresh cache hit  → return immediately (no API call)
    2. Stale cache hit  → return immediately + background revalidate
    3. Miss / expired   → fetch from API, store in cache
    """
    cached = get_cached_analysis(question)

    # Fresh hit — zero API calls
    if cached and cached.is_fresh:
        return _result_from_cache(cached, stale=False, revalidating=False)

    # Stale hit — serve now, refresh in background
    if cached and cached.is_stale_servable:
        rev = False
        if llm_configured() and not is_quota_blocked():
            rev = await schedule_revalidation(question, context, _fetch_gemini_analysis)
        return _result_from_cache(cached, stale=True, revalidating=rev or is_revalidating(question))

    # Cache miss or fully expired — try live fetch
    if llm_configured() and not is_quota_blocked():
        try:
            result = await _fetch_gemini_analysis(question, context)
            entry = set_cached_analysis(question, result["text"], result["provider"])
            return {
                "text": result["text"],
                "provider": result["provider"],
                "degraded": False,
                "retry_in_seconds": 0,
                "cached": False,
                "stale": False,
                "revalidating": False,
                "cache_age_seconds": 0,
                "cache_ttl_remaining_seconds": entry.ttl_remaining_seconds,
            }
        except LLMQuotaExceeded as e:
            # If we have expired-but-readable stale, prefer it over fallback
            if cached:
                return _result_from_cache(cached, stale=True, revalidating=False)
            fallback = _fallback_analysis(question, context, quota=True, retry_in=e.retry_after)
            return {
                "text": fallback,
                "provider": "rules",
                "degraded": True,
                "retry_in_seconds": e.retry_after,
                "cached": False,
                "stale": False,
                "revalidating": False,
                "cache_age_seconds": 0,
                "cache_ttl_remaining_seconds": 0,
            }
        except Exception as e:
            if cached:
                return _result_from_cache(cached, stale=True, revalidating=False)
            fallback = _fallback_analysis(question, context, error=str(e))
            return {
                "text": fallback,
                "provider": "rules",
                "degraded": True,
                "retry_in_seconds": 0,
                "cached": False,
                "stale": False,
                "revalidating": False,
                "cache_age_seconds": 0,
                "cache_ttl_remaining_seconds": 0,
            }

    if is_quota_blocked():
        from services.llm_service import get_llm_status
        retry_in = get_llm_status().get("quota_retry_in_seconds", 300)
        if cached:
            return _result_from_cache(cached, stale=True, revalidating=False)
        fallback = _fallback_analysis(question, context, quota=True, retry_in=retry_in)
        return {
            "text": fallback,
            "provider": "rules",
            "degraded": True,
            "retry_in_seconds": retry_in,
            "cached": False,
            "stale": False,
            "revalidating": False,
            "cache_age_seconds": 0,
            "cache_ttl_remaining_seconds": 0,
        }

    return {
        "text": _fallback_analysis(question, context),
        "provider": "rules",
        "degraded": False,
        "retry_in_seconds": 0,
        "cached": False,
        "stale": False,
        "revalidating": False,
        "cache_age_seconds": 0,
        "cache_ttl_remaining_seconds": 0,
    }


def _fallback_analysis(
    question: str,
    context: dict,
    error: str = "",
    quota: bool = False,
    retry_in: int = 0,
) -> str:
    prices = context.get("prices", {}).get("prices", context.get("prices", {}))
    if isinstance(prices.get("prices"), dict):
        prices = prices["prices"]

    dxy = prices.get("DXY", {})
    gold = prices.get("XAUUSD", {})
    btc = prices.get("BTC", {})
    nas = prices.get("NAS100", {})

    q = question.lower()
    parts = []

    if quota:
        parts.append(QUOTA_USER_MESSAGE)
        if retry_in > 0:
            parts.append(f"Retry available in ~{retry_in // 60 or 1} minute(s).\n")

    parts.append(f"Re: {question[:120]}\n")

    if any(w in q for w in ("cpi", "inflation", "pce", "ppi")):
        parts.append(
            "Hot inflation reduces Fed cut odds → higher real yields → DXY bullish. "
            "Gold and BTC typically fall (inverse USD correlation). NAS100 weak on tighter financial conditions."
        )
    elif any(w in q for w in ("fed", "powell", "fomc", "rate cut", "rate hike")):
        parts.append(
            "Fed hawkishness supports DXY via yield advantage. "
            "Gold/BTC bearish on stronger dollar. NAS100 pressured by higher discount rates."
        )
    elif any(w in q for w in ("iran", "war", "ukraine", "geopolit", "hormuz", "tariff")):
        parts.append(
            "Geopolitical escalation → safe-haven USD AND gold bid simultaneously. "
            "Oil spikes add inflation risk. NAS100 and BTC usually risk-off."
        )
    elif any(w in q for w in ("gold", "xau", "btc", "bitcoin", "nas")):
        parts.append(
            f"DXY at {dxy.get('price', 'N/A')} ({dxy.get('change_pct', 0):+.2f}%) drives cross-assets. "
            f"Gold {gold.get('display', '—')} ({gold.get('change_pct', 0):+.2f}%), "
            f"BTC {btc.get('display', '—')} ({btc.get('change_pct', 0):+.2f}%), "
            f"NAS100 {nas.get('display', '—')} ({nas.get('change_pct', 0):+.2f}%). "
            "Negative DXY correlation dominates for Gold/BTC on macro USD moves."
        )
    else:
        parts.append(
            f"DXY: {dxy.get('price', 'N/A')} ({dxy.get('change_pct', 0):+.2f}%). "
            f"Gold {gold.get('display', '—')}, BTC {btc.get('display', '—')}, NAS {nas.get('display', '—')}. "
            "Stronger dollar pressures commodities and crypto; equities sensitive to rate path."
        )

    if error and not quota:
        parts.append("\n(AI analysis temporarily unavailable. "
        "Showing market-engine analysis instead.)")

    return "\n".join(parts)
