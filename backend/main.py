"""DXY AI Alert System — FastAPI application."""

from __future__ import annotations

import services.ssl_setup  # noqa: F401 — configure SSL before other network imports

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from config import settings
from services.llm_service import get_llm_status
from services.ai_scorer import score_news_batch
from services.calendar_service import fetch_calendar, get_cached_calendar
from services.impact_analyzer import build_market_insight, deep_analysis
from services.news_service import fetch_news, get_cached_news, get_demo_news
from services.price_service import fetch_prices, get_cached_prices
from services.telegram_service import get_alert_history, process_alerts

scheduler = AsyncIOScheduler()
_ws_clients: set[WebSocket] = set()
_state: dict[str, Any] = {
    "prices": {},
    "news": [],
    "calendar": {},
    "insight": {},
    "alerts": [],
}


async def refresh_all(*, ai_score: bool | None = None) -> dict[str, Any]:
    prices = await fetch_prices()
    raw_news = await fetch_news()
    if not raw_news:
        raw_news = get_demo_news()
    # Background refresh uses rule-based scoring by default (saves API quota)
    news = await score_news_batch(raw_news, use_ai=ai_score)
    calendar = await fetch_calendar()
    insight = build_market_insight(prices, news)
    alerts = await process_alerts(news, prices)

    _state.update({
        "prices": prices,
        "news": news,
        "calendar": calendar,
        "insight": insight,
        "alerts": get_alert_history(),
        "ai_status": get_llm_status(),
    })
    return _state


async def broadcast(data: dict) -> None:
    dead = set()
    payload = json.dumps(data, default=str)
    for ws in _ws_clients:
        try:
            await ws.send_text(payload)
        except Exception:
            dead.add(ws)
    _ws_clients -= dead


async def scheduled_refresh() -> None:
    try:
        data = await refresh_all()
        await broadcast({"type": "update", "data": data})
    except Exception as e:
        print(f"Refresh error: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load demo data immediately so API responds before slow price/news fetch
    _state.update({
        "news": get_demo_news(),
        "prices": get_cached_prices(),
        "calendar": get_cached_calendar(),
        "insight": build_market_insight(get_cached_prices(), get_demo_news()),
        "alerts": get_alert_history(),
        "ai_status": get_llm_status(),
        "ready": True,
    })
    scheduler.add_job(scheduled_refresh, "interval", seconds=settings.price_refresh_seconds, id="refresh")
    scheduler.start()
    asyncio.create_task(refresh_all())  # full refresh in background
    yield
    scheduler.shutdown()


app = FastAPI(
    title="DXY AI Alert System",
    description="Real-time DXY tracking, AI news filtering, and market impact alerts",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalysisRequest(BaseModel):
    question: str


@app.get("/api/health")
async def health():
    ai = get_llm_status()
    return {
        "status": "ok",
        "service": "dxy-ai-alert",
        "version": "1.0.0",
        "backend_port": 8000,
        "ai_provider": ai["provider"],
        "ai_configured": ai["configured"],
        "ai_quota_blocked": ai["quota_blocked"],
        "ai_retry_in_seconds": ai["quota_retry_in_seconds"],
        "ai_calls_last_hour": ai.get("calls_last_hour", 0),
        "ai_calls_hourly_limit": ai.get("calls_hourly_limit", 15),
    }


@app.get("/api/ready")
async def ready():
    """Lightweight check — use this to verify backend is up before starting frontend."""
    return {"ready": True, "port": 8000}


@app.get("/api/dashboard")
async def dashboard():
    if not _state.get("prices"):
        await refresh_all()
    return _state


@app.get("/api/prices")
async def prices():
    data = await fetch_prices()
    return data


@app.get("/api/news")
async def news(min_score: int = 0):
    items = _state.get("news") or get_cached_news()
    if min_score:
        items = [n for n in items if n.get("score", 0) >= min_score]
    return {"items": items, "count": len(items)}


@app.get("/api/calendar")
async def calendar():
    return _state.get("calendar") or get_cached_calendar()


@app.get("/api/alerts")
async def alerts():
    return {"items": get_alert_history()}


@app.get("/api/insight")
async def insight():
    prices = _state.get("prices") or get_cached_prices()
    news = _state.get("news") or get_cached_news()
    return build_market_insight(prices, news)


@app.post("/api/analyze")
async def analyze(req: AnalysisRequest):
    context = {
        "prices": _state.get("prices") or get_cached_prices(),
        "news": _state.get("news") or get_cached_news(),
        "insight": _state.get("insight") or {},
    }
    result = await deep_analysis(req.question, context)
    return {
        "analysis": result["text"],
        "provider": result["provider"],
        "degraded": result["degraded"],
        "retry_in_seconds": result["retry_in_seconds"],
        "cached": result.get("cached", False),
        "stale": result.get("stale", False),
        "revalidating": result.get("revalidating", False),
        "cache_age_seconds": result.get("cache_age_seconds", 0),
        "cache_ttl_remaining_seconds": result.get("cache_ttl_remaining_seconds", 0),
    }


@app.post("/api/refresh")
async def manual_refresh():
    data = await refresh_all()
    await broadcast({"type": "update", "data": data})
    return {"status": "refreshed", "updated_at": data.get("prices", {}).get("updated_at")}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    _ws_clients.add(ws)
    try:
        await ws.send_text(json.dumps({"type": "update", "data": _state}, default=str))
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
            elif msg == "refresh":
                data = await refresh_all()
                await ws.send_text(json.dumps({"type": "update", "data": data}, default=str))
    except WebSocketDisconnect:
        pass
    finally:
        _ws_clients.discard(ws)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
