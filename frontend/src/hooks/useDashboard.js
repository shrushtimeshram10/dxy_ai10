import { useEffect, useRef, useState, useCallback } from 'react'
import { fetchDashboard, getWsUrl } from '../api'

const MAX_RETRIES = 8
const RETRY_MS = 2000

export function useDashboard() {
  const [data, setData] = useState(null)
  const [connected, setConnected] = useState(false)
  const [error, setError] = useState(null)
  const [retrying, setRetrying] = useState(false)
  const wsRef = useRef(null)

  const applyUpdate = useCallback((payload) => {
    if (payload?.data) {
      setData(payload.data)
      setError(null)
    }
  }, [])

  useEffect(() => {
    let cancelled = false

    async function loadWithRetry(attempt = 0) {
      if (cancelled) return
      if (attempt > 0) setRetrying(true)
      try {
        const dash = await fetchDashboard()
        if (!cancelled) {
          setData(dash)
          setError(null)
          setRetrying(false)
        }
      } catch (e) {
        if (cancelled) return
        if (attempt < MAX_RETRIES) {
          setError(`Backend starting… retry ${attempt + 1}/${MAX_RETRIES}`)
          setTimeout(() => loadWithRetry(attempt + 1), RETRY_MS)
        } else {
          setRetrying(false)
          setError(
            'Cannot reach backend on port 8000. Start it first:\n' +
            'cd backend → .\\venv\\Scripts\\activate → uvicorn main:app --host 127.0.0.1 --port 8000 --reload'
          )
        }
      }
    }

    loadWithRetry()

    const connect = () => {
      const ws = new WebSocket(getWsUrl())
      wsRef.current = ws
      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        setTimeout(connect, 3000)
      }
      ws.onerror = () => setConnected(false)
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          if (msg.type === 'update') applyUpdate(msg)
        } catch { /* ignore */ }
      }
    }
    connect()

    const ping = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send('ping')
      }
    }, 30000)

    return () => {
      cancelled = true
      clearInterval(ping)
      wsRef.current?.close()
    }
  }, [applyUpdate])

  return { data, connected, error, retrying }
}
