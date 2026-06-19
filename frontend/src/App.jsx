import { useState, useEffect, useMemo } from 'react'
import { Line, Bar } from 'react-chartjs-2'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Tooltip,
  Filler,
} from 'chart.js'
import { useDashboard } from './hooks/useDashboard'
import { requestAnalysis } from './api'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Tooltip, Filler)

const TABS = [
  { id: 'dash', label: 'Dashboard' },
  { id: 'news', label: 'News feed' },
  { id: 'cal', label: 'Calendar' },
  { id: 'alerts', label: 'Alerts' },
]

const TICKER_KEYS = [
  { key: 'XAUUSD', label: 'Gold / XAUUSD', inverse: true },
  { key: 'BTC', label: 'Bitcoin', inverse: true },
  { key: 'NAS100', label: 'NAS100', inverse: true },
  { key: 'WTI', label: 'WTI Oil', inverse: false },
  { key: 'US10Y', label: '10Y Yield', inverse: false },
  { key: 'US2Y', label: '2Y Yield', inverse: false },
]

function scoreClass(s) {
  return s >= 75 ? 'sh' : s >= 50 ? 'sm' : 'sl'
}

function dirClass(v) {
  if (!v) return 'neu'
  return v.includes('↑') || v.includes('Bullish') ? 'up' : v.includes('↓') || v.includes('Bearish') ? 'down' : 'neu'
}

export default function App() {
  const { data, connected, error } = useDashboard()
  const [tab, setTab] = useState('dash')
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [expanded, setExpanded] = useState(null)
  const [clock, setClock] = useState('')
  const [modal, setModal] = useState(null)
  const [analyzing, setAnalyzing] = useState(false)

  useEffect(() => {
    const t = setInterval(() => {
      setClock(new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit' }))
    }, 1000)
    return () => clearInterval(t)
  }, [])

  const prices = data?.prices?.prices || {}
  const dxy = prices.DXY || {}
  const spark = data?.prices?.dxy_sparkline || []
  const news = data?.news || []
  const calendar = data?.calendar || {}
  const insight = data?.insight || {}
  const alerts = data?.alerts || []
  const correlations = insight.correlations || {}

  const filteredNews = useMemo(() => {
    let items = [...news].sort((a, b) => (b.score || 0) - (a.score || 0))
    if (filter === 'high') items = items.filter((n) => (n.score || 0) >= 75)
    else if (filter !== 'all') items = items.filter((n) => n.category === filter)
    if (search) items = items.filter((n) => n.headline?.toLowerCase().includes(search.toLowerCase()))
    return items
  }, [news, filter, search])

  const sparkData = {
    labels: spark.map((_, i) => i),
    datasets: [{
      data: spark,
      borderColor: '#5b7fe8',
      borderWidth: 1.5,
      pointRadius: 0,
      fill: false,
      tension: 0.4,
    }],
  }

  const corrLabels = Object.keys(correlations)
  const corrValues = Object.values(correlations)
  const corrData = {
    labels: corrLabels.length ? corrLabels : ['Gold', 'BTC', 'NAS100', 'EUR/USD', 'GBP/USD', 'Oil'],
    datasets: [{
      data: corrValues.length ? corrValues : [-0.82, -0.61, -0.54, -0.91, -0.84, 0.18],
      backgroundColor: (ctx) => {
        const v = ctx.raw
        return v < -0.6 ? '#fde8e8' : v < 0 ? '#fdf5e8' : '#eaf6f3'
      },
      borderColor: (ctx) => {
        const v = ctx.raw
        return v < -0.6 ? '#e05c5c' : v < 0 ? '#d4882a' : '#16a085'
      },
      borderWidth: 1.5,
    }],
  }

  const chartOpts = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    plugins: { legend: { display: false } },
    scales: { x: { display: false }, y: { display: false } },
  }

  const barOpts = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
      x: { ticks: { color: '#a8a5b5', font: { size: 10 } }, grid: { color: '#e4e2dd' } },
      y: { min: -1, max: 1, ticks: { color: '#a8a5b5', font: { size: 10 }, callback: (v) => v.toFixed(1) }, grid: { color: '#e4e2dd' } },
    },
  }

  async function runAnalysis(question) {
    setAnalyzing(true)
    try {
      const res = await requestAnalysis(question)
      let title = res.degraded
        ? `Analysis temporarily unavailable`
        : `AI Analysis (${res.provider || 'AI'})`
      if (res.cached) {
        const mins = Math.floor((res.cache_age_seconds || 0) / 60)
        title = res.stale
          ? `Cached analysis (${mins}m old, refreshing…)`
          : `Cached analysis (${mins}m old, fresh)`
      }
      setModal({ title, text: res.analysis })
    } catch {
      setModal({ title: 'Analysis', text: 'Could not reach AI service. Ensure backend is running on port 8000.' })
    } finally {
      setAnalyzing(false)
    }
  }

  if (!data && error) {
    return (
      <div className="loading" style={{ padding: 24, maxWidth: 520, margin: '40px auto', lineHeight: 1.7 }}>
        <strong>Backend not connected</strong>
        <p style={{ marginTop: 12, whiteSpace: 'pre-wrap', color: 'var(--text2)' }}>{error}</p>
        <p style={{ marginTop: 12, fontSize: 12, color: 'var(--text3)' }}>
          1. Open a <strong>separate</strong> terminal<br />
          2. Run backend on port <strong>8000</strong> (must match vite.config.js proxy)<br />
          3. Then refresh this page — test: <a href="http://127.0.0.1:8000/api/ready">http://127.0.0.1:8000/api/ready</a>
        </p>
      </div>
    )
  }

  if (!data && !error) {
    return <div className="loading">Loading DXY AI Alert System…</div>
  }

  const chg = dxy.change ?? 0
  const chgPct = dxy.change_pct ?? 0

  return (
    <div className="wrap">
      <div className="topbar">
        <div className="brand">
          <div className="brand-icon">📈</div>
          <div>
            <div className="brand-name">DXY AI Alert</div>
            <div className="brand-sub">Market Intelligence System</div>
          </div>
        </div>
        <div className="topbar-right">
          <div className={`live-pill ${connected ? '' : 'off'}`}>
            <span className="live-dot" />
            {connected ? 'Live' : 'Reconnecting'}
          </div>
          <span className="clk">{clock}</span>
        </div>
      </div>

      <div className="nav">
        {TABS.map((t) => (
          <button key={t.id} className={`nb ${tab === t.id ? 'on' : ''}`} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>

      <div className="body">
        {tab === 'dash' && (
          <div className="page on">
            <div className="grid2">
              <div className="card">
                <div className="card-label">DXY — US Dollar Index</div>
                <div className="dxy-row">
                  <span className="dxy-big">{(dxy.price ?? 104.73).toFixed(2)}</span>
                  <span className={`dxy-chg ${chg >= 0 ? 'up' : 'down'}`}>
                    {chg >= 0 ? '+' : ''}{chg.toFixed(2)} ({chgPct >= 0 ? '+' : ''}{chgPct.toFixed(2)}%)
                  </span>
                </div>
                <div className="spark-wrap">
                  {spark.length > 0 && <Line data={sparkData} options={chartOpts} />}
                </div>
                <div className="dxy-meta">
                  <span>H <b>{(dxy.high ?? 0).toFixed(2)}</b></span>
                  <span>L <b>{(dxy.low ?? 0).toFixed(2)}</b></span>
                  <span>Updated <b>{connected ? 'live' : 'cached'}</b></span>
                </div>
              </div>
              <div className="card ai-card">
                <div className="card-label">AI insight</div>
                <div className="ai-body">{insight.insight || 'Analyzing market conditions…'}</div>
                <div className="ai-footer">
                  <button
                    className="btn-blue"
                    disabled={analyzing}
                    onClick={() => runAnalysis('Give me a deep AI analysis of DXY movement today — key levels, catalysts, and expected impact on Gold, BTC and NAS100')}
                  >
                    {analyzing ? 'Analyzing…' : 'Deep analysis ↗'}
                  </button>
                </div>
              </div>
            </div>

            <div className="tickers">
              {TICKER_KEYS.map(({ key, label }) => {
                const t = prices[key] || {}
                const pct = t.change_pct ?? 0
                return (
                  <div key={key} className="tick">
                    <div className="tick-lbl">{label}</div>
                    <div className="tick-val">{t.display || '—'}</div>
                    <div className={`tick-chg ${pct >= 0 ? 'up' : 'down'}`}>
                      {pct >= 0 ? '+' : ''}{pct.toFixed(2)}% · {t.sentiment || '—'}
                    </div>
                  </div>
                )
              })}
            </div>

            <div className="chart-wrap">
              <div className="ch-hdr">
                <span className="ch-t">30-day correlation vs DXY</span>
                <span className="ch-s">Negative = inverse relationship</span>
              </div>
              <div className="chart-h">
                <Bar data={corrData} options={barOpts} />
              </div>
            </div>

            {insight.top_event && (
              <div className="top-ev">
                <div className="ev-tag">Top event · Score {insight.top_event.score}/100</div>
                <div className="ev-hl">{insight.top_event.headline}</div>
                <div className="ev-meta">{insight.top_event.published} · {insight.top_event.source}</div>
                <div className="ev-body">{insight.top_event.reasoning}</div>
                <div style={{ marginTop: 10 }}>
                  <button
                    className="btn-red"
                    onClick={() => runAnalysis(`Explain how this event impacts DXY, Gold, Bitcoin and NAS100: ${insight.top_event.headline}`)}
                  >
                    Analyze this event ↗
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {tab === 'news' && (
          <div className="page on">
            <div className="panel">
              <div className="sbar">
                <input placeholder="Search news…" value={search} onChange={(e) => setSearch(e.target.value)} />
              </div>
              <div className="chips">
                {[['all', 'All'], ['macro', 'Macro'], ['fed', 'Fed'], ['geo', 'Geopolitical'], ['high', 'High impact']].map(([id, label]) => (
                  <button key={id} className={`chip ${filter === id ? 'on' : ''}`} onClick={() => setFilter(id)}>{label}</button>
                ))}
              </div>
              {filteredNews.map((n, i) => (
                <div
                  key={i}
                  className={`news-item ${expanded === i ? 'expanded' : ''}`}
                  onClick={() => setExpanded(expanded === i ? null : i)}
                >
                  <div className="news-top">
                    <div className="news-hl">{n.headline}</div>
                    <span className={`score ${scoreClass(n.score || 0)}`}>{n.score || 0}/100</span>
                  </div>
                  <div className="news-meta">
                    <span>{n.published}</span>
                    <span>{n.source}</span>
                    <span style={{ textTransform: 'capitalize' }}>{n.category}</span>
                  </div>
                  <div className="itags">
                    <span className="itag" style={{ color: n.dxy?.includes('↑') ? 'var(--green-text)' : n.dxy?.includes('↓') ? 'var(--red-text)' : undefined }}>DXY {n.dxy || '—'}</span>
                    <span className="itag">Gold {n.gold || '—'}</span>
                    <span className="itag">BTC {n.btc || '—'}</span>
                    <span className="itag">NAS {n.nas || '—'}</span>
                  </div>
                  {expanded === i && (
                    <div className="reasoning">
                      {n.reasoning}
                      <br /><br />
                      <button className="btn-blue" onClick={(e) => { e.stopPropagation(); runAnalysis(`Analyze: ${n.headline}`) }}>Ask AI ↗</button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'cal' && (
          <div className="page on">
            <div className="panel">
              <div className="ph"><span className="pt">Today — {calendar.date_label || 'Today'}</span></div>
              {(calendar.today || []).map((e, i) => (
                <div key={i} className="cal-row">
                  <span className="cal-t">{e.time}</span>
                  <span className="cal-dot" style={{ background: e.impact === 'high' ? 'var(--red)' : 'var(--amber)' }} />
                  <span className="cal-n">{e.name}</span>
                  <div className="cal-v">
                    <span style={{ color: 'var(--text3)' }}>P {e.previous}</span>
                    <span style={{ color: 'var(--text3)' }}>E {e.forecast}</span>
                    <span style={{ color: e.actual ? (e.beat ? 'var(--green)' : 'var(--red)') : 'var(--text3)', fontWeight: e.actual ? 500 : 400 }}>
                      {e.actual || '—'}
                    </span>
                  </div>
                </div>
              ))}
            </div>
            <div className="panel">
              <div className="ph"><span className="pt">Upcoming high-impact events</span></div>
              {(calendar.upcoming || []).map((e, i) => (
                <div key={i} className="cal-row">
                  <span className="cal-t">{e.date}</span>
                  <span className="cal-dot" style={{ background: e.impact === 'high' ? 'var(--red)' : 'var(--amber)' }} />
                  <span className="cal-n">{e.name}</span>
                  <span className={`imp-badge ${e.impact === 'high' ? 'imp-h' : 'imp-m'}`}>{e.impact}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'alerts' && (
          <div className="page on">
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
              <span className="card-label" style={{ margin: 0 }}>Recent alerts</span>
              <button className="btn-green" onClick={() => setModal({
                title: 'Telegram Setup',
                text: '1. Message @BotFather on Telegram → /newbot\n2. Copy bot token → TELEGRAM_BOT_TOKEN in .env\n3. Get chat ID from @userinfobot → TELEGRAM_CHAT_ID\n4. Restart backend — alerts auto-send for scores ≥ 75',
              })}>Setup Telegram ↗</button>
            </div>
            <div className="panel">
              {alerts.map((a, i) => (
                <div key={i} className="al-item">
                  <div className="al-top">
                    <div className="al-ttl"><span style={{ width: 7, height: 7, borderRadius: '50%', background: 'var(--red)', display: 'inline-block' }} />{a.title}</div>
                    <span className="al-time">{a.time}</span>
                  </div>
                  <div className="al-body">{a.body}</div>
                  <div className="mkt-grid">
                    {['dxy', 'gold', 'btc', 'nas'].map((k) => (
                      <div key={k} className="mkt">
                        <div className="mkt-n">{k.toUpperCase()}</div>
                        <div className={`mkt-v ${dirClass(a[k])}`}>{a[k]}</div>
                      </div>
                    ))}
                  </div>
                  <div className="conf-row">
                    <span className="conf-lbl">Confidence</span>
                    <div className="conf-tr"><div className="conf-fi" style={{ width: `${a.confidence}%` }} /></div>
                    <span className="conf-pct">{a.confidence}%</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {modal && (
        <div className="modal-overlay" onClick={() => setModal(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>{modal.title}</h3>
            <p>{modal.text}</p>
            <button className="btn-blue modal-close" onClick={() => setModal(null)}>Close</button>
          </div>
        </div>
      )}
    </div>
  )
}
