# DXY AI Alert System

Real-time AI-powered dashboard that tracks the US Dollar Index (DXY), filters macro/geopolitical news by impact score (0–100), predicts Gold/BTC/NAS100 effects, and sends Telegram alerts.

## Live demo

Run locally (see below) or deploy to [Render](https://render.com) / [Railway](https://railway.app) using the included configs.

| Component | URL (local) |
|-----------|-------------|
| Dashboard | http://localhost:5173 |
| API       | http://localhost:8000/api/health |
| WebSocket | ws://localhost:8000/ws |

## Quick start

### 1. Backend

```bash
cd backend
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # then add API keys
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**

## Features (v1)

| Feature | Status |
|---------|--------|
| Real-time DXY + cross-asset prices | ✅ Yahoo Finance (1-min) |
| Economic calendar | ✅ Finnhub API + demo fallback |
| AI news scoring 0–100 | ✅ OpenAI + rule-based fallback |
| Gold / BTC / NAS impact tags | ✅ |
| WebSocket live updates | ✅ |
| Telegram alerts | ✅ (configure `.env`) |
| Mobile-friendly dashboard | ✅ |

## Environment variables

Copy `backend/.env.example` → `backend/.env`:

| Variable | Required | Purpose |
|----------|----------|---------|
| `OPENAI_API_KEY` | Optional | GPT-4o-mini scoring & deep analysis |
| `FINNHUB_API_KEY` | Optional | Live economic calendar + news |
| `TELEGRAM_BOT_TOKEN` | Optional | Alert bot token from @BotFather |
| `TELEGRAM_CHAT_ID` | Optional | Your Telegram chat ID |
| `ALERT_SCORE_THRESHOLD` | No | Default `75` — min score for alerts |

Works **without API keys** using Yahoo Finance prices, RSS news, and rule-based AI scoring.

## Architecture

```
┌─────────────┐     WebSocket      ┌──────────────────────────────────┐
│  React UI   │◄──────────────────►│  FastAPI Backend                 │
│  (Vite)     │     REST /api      │  ├─ price_service (Yahoo Finance)  │
└─────────────┘                    │  ├─ news_service (RSS + Finnhub) │
                                   │  ├─ calendar_service (Finnhub)   │
                                   │  ├─ ai_scorer (OpenAI / rules)   │
                                   │  ├─ impact_analyzer              │
                                   │  └─ telegram_service             │
                                   └──────────────────────────────────┘
```

**Data flow:** Scheduler refreshes prices & news every 60s → AI scores each headline → high-impact items trigger Telegram → WebSocket pushes updates to all connected clients.

## Recommended APIs (production)

| Use case | Provider | Why |
|----------|----------|-----|
| **Prices (primary)** | Yahoo Finance via `yfinance` | Free, 1-min bars, no key |
| **Prices (low-latency)** | Polygon.io or Twelve Data | Sub-second, paid tiers |
| **Economic calendar** | Finnhub / Trading Economics | Forecast vs actual, US events |
| **News** | Reuters RSS + Finnhub + FinancialJuice | Macro + geo coverage |
| **AI scoring** | OpenAI GPT-4o-mini | Fast, cheap, structured JSON |
| **Alerts** | Telegram Bot API | Free, instant, reliable |

## Project structure

```
dxy-ai-alert/
├── backend/
│   ├── main.py              # FastAPI + WebSocket
│   ├── config.py
│   ├── requirements.txt
│   └── services/
│       ├── price_service.py
│       ├── news_service.py
│       ├── calendar_service.py
│       ├── ai_scorer.py
│       ├── impact_analyzer.py
│       └── telegram_service.py
├── frontend/
│   └── src/App.jsx          # Dashboard UI
└── README.md
```

## Screen recording script

Use this outline when recording your walkthrough:

1. **Intro** — Problem: traders need filtered DXY news, not noise
2. **Dashboard** — Live DXY price, sparkline, cross-asset tickers
3. **AI insight** — Auto-generated movement explanation
4. **News feed** — Impact scores, filters (Macro/Fed/Geo/High)
5. **Calendar** — Today's events with forecast vs actual
6. **Alerts** — Telegram setup and sample high-impact alert
7. **Deep analysis** — Click "Deep analysis" for GPT explanation

## Deployment (Render)

1. Push repo to GitHub
2. Create **Web Service** → root: `backend`, build: `pip install -r requirements.txt`, start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
3. Create **Static Site** → root: `frontend`, build: `npm install && npm run build`, publish: `dist`
4. Set env vars on backend service

## License

MIT — built for trading education and macro research.
