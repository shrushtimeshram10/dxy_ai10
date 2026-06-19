"""Telegram alert delivery."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from config import settings

_alert_history: list[dict] = []


async def send_telegram_alert(message: str) -> bool:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return False

    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    payload = {
        "chat_id": settings.telegram_chat_id,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, json=payload)
        return resp.status_code == 200


def format_high_impact_alert(news: dict) -> str:
    return (
        f"<b>🚨 HIGH IMPACT NEWS</b>\n\n"
        f"<b>{news.get('headline', '')}</b>\n\n"
        f"Impact Score: <b>{news.get('score', 0)}/100</b>\n\n"
        f"<b>Expected Impact:</b>\n"
        f"DXY {news.get('dxy', '—')}\n"
        f"Gold {news.get('gold', '—')}\n"
        f"BTC {news.get('btc', '—')}\n"
        f"NAS100 {news.get('nas', '—')}\n\n"
        f"Confidence: {news.get('confidence', news.get('score', 0))}%\n"
        f"Source: {news.get('source', 'Unknown')}"
    )


async def process_alerts(scored_news: list[dict], prices: dict) -> list[dict]:
    new_alerts = []

    for item in scored_news:
        score = item.get("score", 0)
        if score < settings.alert_score_threshold:
            continue

        alert_key = item.get("headline", "")[:80]
        if any(a.get("key") == alert_key for a in _alert_history):
            continue

        alert = {
            "key": alert_key,
            "title": f"High impact — score {score}/100",
            "time": item.get("published", datetime.now(timezone.utc).strftime("%H:%M UTC")),
            "body": item.get("reasoning", item.get("headline", "")),
            "dxy": item.get("dxy", "—"),
            "gold": item.get("gold", "—"),
            "btc": item.get("btc", "—"),
            "nas": item.get("nas", "—"),
            "confidence": item.get("confidence", score),
            "headline": item.get("headline", ""),
        }
        _alert_history.insert(0, alert)
        new_alerts.append(alert)

        await send_telegram_alert(format_high_impact_alert(item))

    dxy = prices.get("prices", {}).get("DXY", {})
    change_pct = dxy.get("change_pct", 0)
    if abs(change_pct) >= 0.25:
        key = f"dxy_move_{round(change_pct, 2)}"
        if not any(a.get("key") == key for a in _alert_history):
            alert = {
                "key": key,
                "title": f"DXY price alert {change_pct:+.2f}%",
                "time": datetime.now(timezone.utc).strftime("%H:%M UTC"),
                "body": f"Dollar moved {change_pct:+.2f}% — watch {dxy.get('price', 0):.2f} level.",
                "dxy": f"{dxy.get('price', 0):.2f}",
                "gold": prices.get("prices", {}).get("XAUUSD", {}).get("sentiment", "—"),
                "btc": prices.get("prices", {}).get("BTC", {}).get("sentiment", "—"),
                "nas": prices.get("prices", {}).get("NAS100", {}).get("sentiment", "—"),
                "confidence": 75,
            }
            _alert_history.insert(0, alert)
            new_alerts.append(alert)

    _alert_history[:] = _alert_history[:30]
    return new_alerts


def get_alert_history() -> list[dict]:
    if _alert_history:
        return [{k: v for k, v in a.items() if k != "key"} for a in _alert_history]

    return [
        {"title": "Core CPI shock — high impact", "time": "08:32 ET", "body": "Core CPI printed 3.4% vs 3.1% expected. Fed rate cut bets collapsed.", "dxy": "↑ +0.38%", "gold": "↓ Bearish", "btc": "↓ −1.18%", "nas": "↓ Bearish", "confidence": 94},
        {"title": "DXY price alert +0.30% in 15 min", "time": "08:45 ET", "body": "Dollar broke above 104.60 resistance. Watch 105.00.", "dxy": "104.73", "gold": "↓ −0.42%", "btc": "↓ −1.18%", "nas": "↓ −0.55%", "confidence": 81},
        {"title": "Geopolitical — Iran Hormuz threat", "time": "07:45 ET", "body": "Iranian officials threaten Strait of Hormuz closure. Safe-haven flows.", "dxy": "↑ Safe-haven", "gold": "↑ Bullish", "btc": "→ Neutral", "nas": "↓ Risk-off", "confidence": 78},
    ]
