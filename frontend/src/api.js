const API = import.meta.env.VITE_API_URL || ''

export async function fetchDashboard() {
  const res = await fetch(`${API}/api/dashboard`)
  if (!res.ok) throw new Error('Failed to fetch dashboard')
  return res.json()
}

export async function requestAnalysis(question) {
  const res = await fetch(`${API}/api/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  })
  if (!res.ok) throw new Error('Analysis failed')
  return res.json()
}

export function getWsUrl() {
  const base = import.meta.env.VITE_WS_URL
  if (base) return base
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const host = window.location.hostname
  const port = import.meta.env.DEV ? '8000' : window.location.port
  return `${proto}://${host}${port ? ':' + port : ''}/ws`
}
