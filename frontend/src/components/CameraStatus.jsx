import { useEffect, useState } from 'react'
import { AlertTriangle, Copy, Loader2, RefreshCw, Wrench } from 'lucide-react'

/* Roadmap 25: a camera's state in plain words, shared by Face Attendance and Devices.
 * `status` comes from the backend (services/camera_status.py): code, label, tone, text, todo. */

const TONE = {
  ok: 'bg-emerald-50 text-emerald-700',
  warn: 'bg-amber-50 text-amber-800',
  bad: 'bg-rose-50 text-rose-700',
  off: 'bg-slate-100 text-slate-600',
}

// Times from the model carry their offset; the HRMS's own are UTC without one.
const asDate = (iso) => (iso ? new Date(/(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}Z`) : null)

function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(t) }, [ms])
  return now
}

const span = (s) => (s < 60 ? `${Math.ceil(s)} s` : `${Math.ceil(s / 60)} min`)

export function CameraBadge({ status, fallback }) {
  const s = status || { label: fallback || 'Waiting', tone: 'off' }
  return <span className={`text-xs rounded-full px-2 py-0.5 whitespace-nowrap ${TONE[s.tone] || TONE.off}`} data-testid="camera-badge">{s.label}</span>
}

function NextTry({ at }) {
  const now = useNow()
  const when = asDate(at)
  if (!when) return null
  const s = (when.getTime() - now) / 1000
  return <span data-testid="camera-next-try">{s > 1 ? `next try in ${span(s)}` : 'trying now…'}</span>
}

/* What is wrong, what to do, when it was last seen and tried again, Retry now; the same camera twice. */
export function CameraProblem({ status, lastFrameAt, nextTryAt, canRetry, onRetry, retrying, sameAs = [] }) {
  const problem = status && status.tone !== 'ok' && !['connecting', 'starting', 'stopped'].includes(status.code)
  if (!problem && !sameAs.length) return null
  const last = asDate(lastFrameAt)
  return (
    <div className="space-y-1.5" data-testid="camera-problem">
      {problem && (
        <div className={`rounded-lg px-3 py-2 text-xs space-y-1 ${status.tone === 'warn' ? 'bg-amber-50 text-amber-900' : 'bg-rose-50 text-rose-800'}`}>
          {status.text && <p className="flex gap-1.5"><AlertTriangle size={14} className="shrink-0 mt-px" /><span className="min-w-0 [overflow-wrap:anywhere]">{status.text}</span></p>}
          {status.todo && <p className="flex gap-1.5 text-slate-700"><Wrench size={14} className="shrink-0 mt-px" /><span className="min-w-0 [overflow-wrap:anywhere]"><b>What to do:</b> {status.todo}</span></p>}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-500">
            <span>{last ? `Last video ${last.toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}` : 'No video yet'}</span>
            <NextTry at={nextTryAt} />
            {canRetry && onRetry && (
              <button type="button" className="btn-secondary text-xs py-1" disabled={retrying} onClick={onRetry}>
                {retrying ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Retry Now
              </button>
            )}
          </div>
        </div>
      )}
      {sameAs.length > 0 && (
        <p className="flex gap-1.5 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900" data-testid="camera-same-as">
          <Copy size={14} className="shrink-0 mt-px" />
          <span className="min-w-0 [overflow-wrap:anywhere]">The same camera as <b>{sameAs.join(', ')}</b> (only the letter case or user name differs). It is read twice; remove one.</span>
        </p>
      )}
    </div>
  )
}
