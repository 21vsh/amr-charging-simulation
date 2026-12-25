import { useCallback, useEffect, useRef, useState } from 'react'

// Connects to the Python simulation. The browser only draws what the server sends.
export function useSim() {
  const [hello, setHello] = useState(null)   // config + layout, sent on start and after every restart
  const [state, setState] = useState(null)   // live state, about 10 times per second
  const [status, setStatus] = useState('connecting')
  const ws = useRef(null)

  useEffect(() => {
    let alive = true
    let timer
    const open = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const s = new WebSocket(`${proto}://${location.host}/ws`)
      ws.current = s
      s.onopen = () => setStatus('live')
      s.onmessage = (e) => {
        const m = JSON.parse(e.data)
        if (m.type === 'hello') setHello(m)
        else setState(m)
      }
      s.onclose = () => {
        setStatus('offline')
        if (alive) timer = setTimeout(open, 1500)
      }
    }
    open()
    return () => {
      alive = false
      clearTimeout(timer)
      ws.current?.close()
    }
  }, [])

  const send = useCallback((m) => {
    if (ws.current?.readyState === 1) ws.current.send(JSON.stringify(m))
  }, [])

  return { hello, state, status, send }
}

export const STATE_COLOR = {
  charging: '#EF9F27',
  'waiting for charger': '#BA7517',
  'to charger': '#D4912A',
  'ran empty': '#E24B4A',
  idle: '#888780',
  'to parking': '#888780',
}
export const stateColor = (s) => STATE_COLOR[s] || '#378ADD'

export function clock(t) {
  const s = Math.floor(t)
  const p = (n) => String(n).padStart(2, '0')
  return `${p(Math.floor(s / 3600))}:${p(Math.floor((s % 3600) / 60))}:${p(s % 60)}`
}

export function mmss(t) {
  if (t == null) return '–'
  const s = Math.max(0, Math.round(t))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
