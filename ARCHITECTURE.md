# DXY AI Alert — Architecture & API Recommendations

## 1. Similar systems / references

| System | What it does | Relevance |
|--------|--------------|-----------|
| **FinancialJuice** | Real-time macro headlines for traders | News speed benchmark |
| **Forex Factory Calendar** | Economic event schedule + actuals | Calendar UX reference |
| **TradingView DXY** | Live DXY chart & alerts | Price display reference |
| **Bloomberg Terminal** | Cross-asset macro analysis | Gold standard for impact analysis |
| **Koyfin / Finviz** | Multi-asset dashboards | UI layout inspiration |

This project combines: **live prices + filtered news scoring + cross-asset impact** in one lightweight dashboard.

---

## 2. Recommended architecture (production scale)

```
                    ┌─────────────────┐
                    │  CloudFront/CDN │
                    └────────┬────────┘
                             │
              ┌──────────────┴──────────────┐
              │                             │
       ┌──────▼──────┐              ┌───────▼───────┐
       │ React SPA   │   WSS/REST   │  FastAPI      │
       │ (S3/Render) │◄────────────►│  (ECS/Render) │
       └─────────────┘              └───────┬───────┘
                                            │
         ┌──────────────────────────────────┼──────────────────────────┐
         │                                  │                          │
  ┌──────▼──────┐                   ┌───────▼──────┐           ┌───────▼──────┐
  │ Redis       │                   │ PostgreSQL   │           │ APScheduler  │
  │ (pub/sub)   │                   │ alerts, news │           │ cron jobs    │
  └─────────────┘                   └──────────────┘           └──────────────┘

External:
  Polygon.io / Twelve Data  →  prices
  Finnhub / FRED            →  calendar
  Reuters RSS / X API       →  news ingest
  OpenAI                    →  impact scoring
  Telegram                  →  push alerts
```

### Phase 1 (current MVP)
- Single FastAPI process + in-memory cache
- Yahoo Finance prices, RSS news, rule-based + OpenAI scoring
- WebSocket broadcast to clients

### Phase 2 (scale)
- PostgreSQL for alert history, news archive, backtesting
- Redis pub/sub for multi-instance WebSocket
- Dedicated news ingestion worker (Celery / ARQ)
- FCM for mobile push notifications

### Phase 3 (advanced)
- Historical impact backtesting ("CPI beat → DXY moved X% in 30 min")
- ML correlation model trained on your stored events
- Custom TradingView widget embed

---

## 3. API / data provider recommendations

### Prices (real-time, 1-minute)

| Provider | Latency | Cost | Notes |
|----------|---------|------|-------|
| **Yahoo Finance** (`yfinance`) | ~1 min | Free | ✅ Used in MVP — good for v1 |
| **Twelve Data** | Real-time | Free tier 800/day | Good upgrade path |
| **Polygon.io** | Sub-second | Paid | Best for production traders |
| **Alpha Vantage** | 1–5 min | Free tier | Rate limits strict |

**Recommendation:** Start with Yahoo Finance; move DXY + yields to **Polygon.io** when you need sub-minute latency.

### Economic calendar

| Provider | Coverage | Notes |
|----------|----------|-------|
| **Finnhub** | US + global | ✅ Integrated — free tier |
| **Trading Economics** | Comprehensive | Paid, best forecast/actual data |
| **FRED** | US macro series | Free, no calendar UI — good for CPI/GDP history |
| **Forex Factory** | Scrape only | No official API |

**Recommendation:** Finnhub for MVP → Trading Economics API for production.

### News

| Source | Type | Notes |
|--------|------|-------|
| **Reuters RSS** | Macro + geo | ✅ Integrated |
| **Finnhub news** | Market headlines | ✅ Optional with API key |
| **FinancialJuice** | Trader-focused | Paid feed — excellent for speed |
| **Twitter/X API** | Breaking geo | Expensive but fastest for wars/tariffs |

### AI scoring

| Option | Pros | Cons |
|--------|------|------|
| **OpenAI GPT-4o-mini** | Fast, cheap, accurate | Needs API key |
| **Rule-based keywords** | Free, instant | Less nuanced |
| **Fine-tuned classifier** | Custom, no per-call cost | Needs training data |

**Recommendation:** GPT-4o-mini for scoring + rules as fallback (implemented).

### Alerts

| Channel | Setup | Notes |
|---------|-------|-------|
| **Telegram** | @BotFather | ✅ Implemented — free, reliable |
| **Firebase FCM** | Mobile app required | Phase 2 |
| **Discord webhook** | Easy alternative | 5-minute add |

---

## 4. DXY impact scoring logic

News is scored **0–100** for likelihood of moving DXY in the **next 5–60 minutes**:

- **90–100:** CPI/NFP/FOMC surprise, major Fed speech, war escalation
- **70–89:** Geopolitical headlines, Treasury auction, strong data beat
- **40–69:** Secondary macro (jobless claims, sentiment)
- **0–39:** Noise filtered out (product launches, celebrity news)

Cross-asset predictions use inverse correlation for Gold/BTC/NAS when DXY moves on rate/inflation news.

---

## 5. Cost estimate (monthly, small scale)

| Service | Cost |
|---------|------|
| Render (backend + static) | $0–14 |
| OpenAI GPT-4o-mini | ~$5–20 |
| Finnhub free tier | $0 |
| Polygon.io starter | $29+ (optional) |
| Telegram | $0 |

**Total MVP:** ~$0–35/month without Polygon.
