import { useEffect, useRef, useState } from 'react'
import toast from 'react-hot-toast'
import { LogIn, LogOut, Radio } from 'lucide-react'
import api from '../services/api'

/* 2026-11-24: "Sahil Gupta checked in · Check In · 09:40" as it happens. The app asks the HRMS every
 * POLL_SECONDS while the tab is open (/api/attendance/live): it works through any proxy and on phones.
 * HR sees their scope, a manager their team, anyone else themselves. On / off per browser (header). */

const POLL_SECONDS = 10
const KEY = 'live-punch-alerts'
const EVENT = 'live-punch-alerts-changed'
const MAX_TOASTS = 4

function readOn() {
  try { return localStorage.getItem(KEY) !== 'off' } catch { return true }
}

function setOn(on) {
  try { localStorage.setItem(KEY, on ? 'on' : 'off') } catch { /* private window: this tab only */ }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: on }))
}

function useOn() {
  const [on, set] = useState(readOn)
  useEffect(() => {
    const f = (e) => set(typeof e.detail === 'boolean' ? e.detail : readOn())
    window.addEventListener(EVENT, f)
    return () => window.removeEventListener(EVENT, f)
  }, [])
  return on
}

function PunchToast({ p, id }) {
  const isIn = p.outcome === 'check_in'
  const Icon = isIn ? LogIn : LogOut
  return (
    <button type="button" onClick={() => toast.dismiss(id)} data-testid="live-punch-toast"
      className="flex items-start gap-3 rounded-xl bg-white shadow-lg ring-1 ring-slate-200 px-4 py-3 text-start max-w-sm">
      <span className={`mt-0.5 rounded-full p-1.5 ${isIn ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>
        <Icon size={16} aria-hidden="true" />
      </span>
      <span className="text-sm leading-snug">
        <span className="block text-slate-900"><b>{p.mine ? 'You' : p.name}</b> {p.label}</span>
        <span className="block text-xs text-slate-500">
          {p.device?.name} · {p.time}{p.flagged ? ' · flagged' : ''}
        </span>
      </span>
    </button>
  )
}

/* Invisible: mounted once in the app shell. */
export default function LivePunchAlerts() {
  const on = useOn()
  const last = useRef(null)
  useEffect(() => {
    if (!on) { last.current = null; return undefined }
    let stopped = false
    let polledAt = 0
    const tick = async () => {
      if (document.hidden) return
      polledAt = Date.now()
      try {
        const params = last.current == null ? {} : { after: last.current }
        const { data } = await api.get('/api/attendance/live', { params })
        if (stopped) return
        const fresh = last.current != null
        last.current = data.last_id
        if (!fresh) return
        const items = data.punches || []
        items.slice(-MAX_TOASTS).forEach((p) => {
          toast.custom((t) => <PunchToast p={p} id={t.id} />, { id: `punch-${p.id}`, duration: 6000, position: 'top-right' })
        })
        if (items.length > MAX_TOASTS) {
          toast(`${items.length - MAX_TOASTS} more check-ins / check-outs: see the Camera log`, { position: 'top-right' })
        }
      } catch { /* offline or signed out: try again next time */ }
    }
    tick()
    const timer = setInterval(tick, POLL_SECONDS * 1000)
    // a tab wake polls only when the last poll is at least POLL_SECONDS old
    const wake = () => { if (!document.hidden && Date.now() - polledAt >= POLL_SECONDS * 1000) tick() }
    document.addEventListener('visibilitychange', wake)
    return () => { stopped = true; clearInterval(timer); document.removeEventListener('visibilitychange', wake) }
  }, [on])
  return null
}

/* The header switch. */
export function LivePunchToggle() {
  const on = useOn()
  return (
    <button type="button" onClick={() => setOn(!on)} aria-pressed={on} data-testid="live-punch-toggle"
      title={on ? 'Live check-in / check-out alerts: on (click to turn off)' : 'Live check-in / check-out alerts: off (click to turn on)'}
      aria-label="Live check-in and check-out alerts"
      className={`inline-flex items-center justify-center rounded-lg min-h-11 min-w-11 ${on ? 'text-emerald-600 hover:bg-emerald-50' : 'text-slate-400 hover:bg-slate-100'}`}>
      <Radio size={18} aria-hidden="true" />
    </button>
  )
}
