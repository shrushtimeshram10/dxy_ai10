"""AI-powered DXY impact scoring (Gemini / OpenAI + rule-based fallback)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from config import settings
from services.llm_service import LLMQuotaExceeded, generate_json, is_quota_blocked, llm_configured

HIGH_IMPACT_KEYWORDS = {
    "cpi": 35, "core cpi": 40, "inflation": 30, "ppi": 25, "pce": 30,
    "fomc": 45, "fed": 30, "powell": 35, "rate cut": 35, "rate hike": 40,
    "interest rate": 35, "nfp": 40, "non-farm": 40, "jobless claims": 20,
    "gdp": 25, "treasury yield": 30, "10-year": 25, "2-year": 20,
    "iran": 30, "israel": 28, "hormuz": 35, "ukraine": 25, "russia": 22,
    "china": 20, "taiwan": 28, "tariff": 25, "trade war": 30,
    "oil supply": 25, "opec": 20, "war": 25, "sanctions": 22,
}

NOISE_KEYWORDS = [
    "apple", "iphone", "celebrity", "entertainment", "sports", "movie",
    "album", "fashion", "restaurant", "gaming", "esports",
]

SCORE_PROMPT = """You are a macro trading analyst. Score this news for DXY (US Dollar Index) impact in the next 5-60 minutes.

Headline: {headline}
Summary: {summary}
Category: {category}

Score 0-100 where:
- 90+: CPI/NFP/FOMC surprise, major Fed speech, war escalation
- 70-89: Geopolitical headlines, Treasury moves, strong data beat/miss
- 40-69: Secondary macro (jobless claims, sentiment)
- 0-39: Noise with no DXY relevance (product launches, celebrity news)

Return JSON with these exact fields:
{{
  "score": <integer 0-100>,
  "dxy": "↑ Bullish|↓ Bearish|→ Neutral|↑ Safe-haven",
  "gold": "↑ Bullish|↓ Bearish|→ Neutral|↑ Slight",
  "btc": "↑ Bullish|↓ Bearish|→ Neutral|↑ Slight",
  "nas": "↑ Bullish|↓ Bearish|→ Neutral|↓ Risk-off",
  "reasoning": "<2-3 sentences specific to THIS headline>",
  "confidence": <integer 0-100>
}}"""

# Persistent score cache across refreshes (headline hash → score data)
_score_cache: dict[str, dict[str, Any]] = {}


def _headline_key(headline: str, summary: str = "") -> str:
    return hashlib.sha256(f"{headline}|{summary}".encode()).hexdigest()[:20]


def _rule_score(headline: str, summary: str = "", category: str = "") -> dict[str, Any]:
    text = f"{headline} {summary}".lower()
    score = 15

    for kw, pts in HIGH_IMPACT_KEYWORDS.items():
        if kw in text:
            score += pts

    if category == "geo":
        score += 10
    elif category == "fed":
        score += 15
    elif category == "macro":
        score += 10
    elif category == "other":
        score = min(score, 8)

    for noise in NOISE_KEYWORDS:
        if noise in text:
            score = min(score, 5)
            break

    beat_match = re.search(r"(\d+\.?\d*%?)\s*vs\s*(\d+\.?\d*%?)\s*expected", text)
    if beat_match:
        score += 20

    score = max(0, min(100, score))

    if score >= 75:
        dxy, gold, btc, nas = "↑ Bullish", "↓ Bearish", "↓ Bearish", "↓ Bearish"
        if any(w in text for w in ("iran", "war", "hormuz", "escalat")):
            gold, btc = "↑ Bullish", "↑ Slight"
        if "rate cut" in text and "reduced" not in text:
            dxy, gold = "↓ Bearish", "↑ Bullish"
    elif score >= 50:
        dxy, gold, btc, nas = "↑ Slight", "↓ Slight", "→ Neutral", "→ Neutral"
    elif score >= 20:
        dxy, gold, btc, nas = "→ Neutral", "→ Neutral", "→ Neutral", "→ Neutral"
    else:
        dxy, gold, btc, nas = "→", "→", "→", "→"

    reasoning = _build_reasoning(headline, score, text)
    return {
        "score": score,
        "dxy": dxy,
        "gold": gold,
        "btc": btc,
        "nas": nas,
        "reasoning": reasoning,
        "confidence": min(95, score + 5),
        "scored_by": "rules",
    }


def _build_reasoning(headline: str, score: int, text: str) -> str:
    if score < 15:
        return f"AI filtered '{headline[:60]}…' — low macro relevance for DXY in the next hour."
    if "cpi" in text or "inflation" in text:
        return f"'{headline[:50]}…' — inflation data shifts Fed cut odds, directly impacting USD demand and yields."
    if any(w in text for w in ("fed", "powell", "fomc", "rate")):
        return f"'{headline[:50]}…' — Fed communication reprices rate expectations, a primary DXY driver."
    if any(w in text for w in ("iran", "war", "ukraine", "tariff", "china")):
        return f"'{headline[:50]}…' — geopolitical risk triggers safe-haven USD flows; gold may rise alongside."
    if "jobless" in text or "nfp" in text or "employment" in text:
        return f"'{headline[:50]}…' — labor data reinforces or weakens the higher-for-longer Fed narrative."
    if "treasury" in text or "yield" in text or "auction" in text:
        return f"'{headline[:50]}…' — Treasury market moves transmit to USD via yield differentials."
    return f"'{headline[:50]}…' — assessed {score}/100 macro relevance to USD fundamentals."


async def score_news_item(headline: str, summary: str = "", category: str = "", *, use_ai: bool = True) -> dict[str, Any]:
    key = _headline_key(headline, summary)
    if key in _score_cache:
        return _score_cache[key]

    if use_ai and llm_configured() and not is_quota_blocked():
        try:
            prompt = SCORE_PROMPT.format(headline=headline, summary=summary or "N/A", category=category or "macro")
            data = await generate_json(prompt, temperature=0.2, max_tokens=350, cache_prefix="score")
            data["score"] = max(0, min(100, int(data.get("score", 50))))
            data["confidence"] = max(0, min(100, int(data.get("confidence", data["score"]))))
            data["scored_by"] = "ai"
            _score_cache[key] = data
            return data
        except LLMQuotaExceeded:
            pass
        except Exception:
            pass

    result = _rule_score(headline, summary, category)
    _score_cache[key] = result
    return result


async def score_news_batch(items: list[dict], *, use_ai: bool | None = None) -> list[dict]:
    """
    Score news items. By default, background refresh uses rule-based scoring only
    (use_ai=False via settings.ai_score_on_refresh) to conserve API quota.
  AI is used on-demand or for a limited number of new headlines per refresh.
    """
    if use_ai is None:
        use_ai = settings.ai_score_on_refresh

    ai_calls = 0
    max_ai = settings.ai_max_scores_per_refresh
    scored = []

    for item in items:
        headline = item.get("headline", "")
        summary = item.get("summary", "")
        key = _headline_key(headline, summary)

        # Reuse cached or existing scores — never re-call AI for same headline
        if key in _score_cache:
            scored.append({**item, **_score_cache[key]})
            continue
        if item.get("score") is not None and item.get("scored_by") == "ai":
            scored.append(item)
            _score_cache[key] = {k: item[k] for k in ("score", "dxy", "gold", "btc", "nas", "reasoning", "confidence", "scored_by") if k in item}
            continue

        allow_ai = use_ai and ai_calls < max_ai and not is_quota_blocked()
        result = await score_news_item(
            headline, summary, item.get("category", ""),
            use_ai=allow_ai,
        )
        if result.get("scored_by") == "ai":
            ai_calls += 1

        scored.append({**item, **result})

    return sorted(scored, key=lambda x: x.get("score", 0), reverse=True)
