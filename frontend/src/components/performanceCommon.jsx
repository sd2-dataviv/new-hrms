import { Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft, Star, CheckCircle2, Clock, Hourglass, Send, Lock, XCircle, CalendarClock, Target, Factory, HardHat, Wrench,
  TrendingUp, AlertTriangle, Stamp,
} from 'lucide-react'
import api from '../services/api'
import { fmtDay } from './journeyCommon'
import { FeedbackKind } from './okrCommon'

/* Phase 15 B: what the performance screens share (pages/Performance.jsx, ReviewCycle.jsx, ReviewForm.jsx, PipPage.jsx,
 * components/PastRatings.jsx). The server decides who sees what; these only show it. */

export const DEFAULT_SCALE = [
  { value: 1, label: 'Needs improvement' }, { value: 2, label: 'Below expectations' }, { value: 3, label: 'Meets expectations' },
  { value: 4, label: 'Exceeds expectations' }, { value: 5, label: 'Outstanding' },
]
export const POTENTIAL_LABEL = { low: 'Low', medium: 'Medium', high: 'High' }
export const PIP_OUTCOME_LABEL = { successful: 'Successful', extended: 'Extended', not_successful: 'Not Successful' }
export const PIP_PROGRESS_LABEL = { on_track: 'On Track', at_risk: 'At Risk', off_track: 'Off Track' }
export const CYCLE_STATUS_LABEL = { draft: 'Draft', open: 'Open', calibration: 'Calibration', released: 'Released', closed: 'Closed' }
export const PIP_STATUS_LABEL = {
  pending_hr: 'Waiting for HR', active: 'Running', outcome_pending: 'Outcome with HR', closed: 'Closed', rejected: 'Not approved',
}
export const labelOf = (scale, v) => (scale || DEFAULT_SCALE).find((s) => Number(s.value) === Number(v))?.label || (v == null ? '' : String(v))
export const firstName = (name) => String(name || '').split(' ')[0] || 'them'

// After anything changed: every list and page that shows a review or a plan refreshed
export const PERF_KEYS = [['perf-me'], ['perf-form'], ['perf-cycles'], ['perf-cycle'], ['perf-calibration'], ['perf-pip'],
  ['perf-ratings'], ['inbox'], ['inbox-count']]
PERF_KEYS.push(['perf-versions'], ['perf-templates'])   // §78
export function usePerfRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of PERF_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

// Focus the first field the server (or the form) complained about, after React has drawn the message
export function focusFirst(ids) {
  setTimeout(() => {
    for (const id of ids) {
      const el = id && document.getElementById(id)
      if (el) { el.focus(); el.scrollIntoView?.({ block: 'center', behavior: 'smooth' }); return }
    }
  }, 0)
}

export async function downloadFile(path, fallbackName) {
  const r = await api.get(path, { responseType: 'blob' })
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function BackLink({ to, children }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm text-slate-500 hover:text-slate-800">
      <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> {children}
    </Link>
  )
}

/* ─────────────────────────────────────────────────────────────── statuses (an icon and words, never colour alone) */

const FORM_STATUS = {
  self: ['Self review', 'bg-sky-50 text-sky-800', Clock],
  manager: ['Manager review', 'bg-violet-50 text-violet-800', Hourglass],
  approval: ['In approval', 'bg-brand-50 text-brand-800', Stamp],   // §78: the template's approval stages
  ready: ['Ready for calibration', 'bg-amber-50 text-amber-800', Send],
  released: ['Released', 'bg-emerald-50 text-emerald-800', CheckCircle2],
  acknowledged: ['Acknowledged', 'bg-emerald-100 text-emerald-900', CheckCircle2],
  cancelled: ['Left out', 'bg-slate-100 text-slate-600', XCircle],
}
export function FormStatus({ status, testid }) {
  const [label, tone, Icon] = FORM_STATUS[status] || [status, 'bg-slate-100 text-slate-700', Clock]
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>
      <Icon size={11} aria-hidden="true" /> {label}
    </span>
  )
}

const CYCLE_TONE = { draft: 'bg-slate-100 text-slate-700', open: 'bg-sky-50 text-sky-800', calibration: 'bg-amber-50 text-amber-800',
  released: 'bg-emerald-50 text-emerald-800', closed: 'bg-slate-100 text-slate-600' }
export function CycleStatus({ status, testid }) {
  const Icon = status === 'released' || status === 'closed' ? CheckCircle2 : status === 'draft' ? Lock : CalendarClock
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${CYCLE_TONE[status] || CYCLE_TONE.draft}`} data-testid={testid}>
      <Icon size={11} aria-hidden="true" /> {CYCLE_STATUS_LABEL[status] || status}
    </span>
  )
}

const PIP_TONE = { pending_hr: 'bg-amber-50 text-amber-800', active: 'bg-sky-50 text-sky-800', outcome_pending: 'bg-violet-50 text-violet-800',
  closed: 'bg-slate-100 text-slate-700', rejected: 'bg-slate-100 text-slate-500' }
export function PipStatus({ status, outcome, testid }) {
  const text = status === 'closed' && outcome ? `Closed: ${PIP_OUTCOME_LABEL[outcome] || outcome}` : PIP_STATUS_LABEL[status] || status
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${PIP_TONE[status] || PIP_TONE.closed}`} data-testid={testid}>
      {status === 'closed' ? <CheckCircle2 size={11} aria-hidden="true" /> : <Hourglass size={11} aria-hidden="true" />} {text}
    </span>
  )
}

// "4 · Exceeds expectations" with stars (words first; the stars are decoration)
export function RatingBadge({ value, scale, testid, size = 'sm' }) {
  if (value == null) return <span className="text-xs text-slate-400">—</span>
  const n = (scale || DEFAULT_SCALE).length
  return (
    <span className={`inline-flex flex-wrap items-center gap-1.5 ${size === 'lg' ? 'text-base' : 'text-sm'}`} data-testid={testid}>
      <span className="font-semibold text-slate-900 tabular-nums">{value}</span>
      <span className="text-slate-700">{labelOf(scale, value)}</span>
      <span className="inline-flex" aria-hidden="true">
        {Array.from({ length: n }, (_, i) => (
          <Star key={i} size={size === 'lg' ? 16 : 12} className={i < value ? 'fill-amber-400 text-amber-400' : 'text-slate-300'} aria-hidden="true" />
        ))}
      </span>
    </span>
  )
}

/* ─────────────────────────────────────────────────────────────── the rating picker (big buttons for phones) */

export function RatingPicker({ id, name, value, onChange, scale, disabled, error, describedBy }) {
  const s = scale || DEFAULT_SCALE
  return (
    <div role="radiogroup" aria-label={name} aria-invalid={error ? true : undefined}
      aria-describedby={error ? `${id}-error` : describedBy} className="grid grid-cols-5 gap-1.5" data-testid={id}>
      {s.map((o, i) => {
        const on = Number(value) === Number(o.value)
        return (
          <button key={o.value} type="button" role="radio" aria-checked={on} disabled={disabled}
            id={i === 0 ? id + '-1' : undefined} title={o.label} aria-label={`${o.value}: ${o.label}`}
            onClick={() => onChange(Number(o.value))} data-testid={`${id}-${o.value}`}
            className={`min-h-11 rounded-lg border px-1 py-1.5 text-center leading-tight transition focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 ${
              on ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'} disabled:opacity-60`}>
            <span className="block text-sm font-semibold tabular-nums">{o.value}</span>
            <span className="block text-[10px] sm:text-[11px] break-words">{o.label}</span>
          </button>
        )
      })}
    </div>
  )
}

export function ChoicePicker({ id, name, value, onChange, options, disabled, error }) {
  return (
    <div role="radiogroup" aria-label={name} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
      className="flex flex-wrap gap-1.5" data-testid={id}>
      {options.map(([k, label], i) => {
        const on = value === k
        return (
          <button key={k} type="button" role="radio" aria-checked={on} disabled={disabled} id={i === 0 ? id + '-1' : undefined}
            onClick={() => onChange(k)} data-testid={`${id}-${k}`}
            className={`min-h-11 sm:min-h-9 rounded-lg border px-3 text-sm font-medium transition focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 ${
              on ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
            {on && <CheckCircle2 size={13} className="inline -mt-0.5 me-1" aria-hidden="true" />}{label}
          </button>
        )
      })}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the score (the server's formula, for a live preview) */

export function scoreOf(template, ratings, goalsPct) {
  const n = (template?.scale || DEFAULT_SCALE).length
  const keys = (template?.competencies || []).map((c) => c.key)
  const vals = keys.map((k) => ratings?.[k]).filter((v) => v != null && v !== '').map(Number)
  const comp = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null
  const g = goalsPct == null ? null : 1 + (n - 1) * goalsPct / 100
  const gw = g == null ? 0 : (template?.goals_weight || 0)
  const cw = comp == null ? 0 : 100 - (template?.goals_weight || 0)
  const overall = gw + cw === 0 ? (comp ?? g) : ((g || 0) * gw + (comp || 0) * cw) / (gw + cw)
  return {
    comp: comp == null ? null : Math.round(comp * 100) / 100,
    goals: g == null ? null : Math.round(g * 100) / 100,
    overall: overall == null ? null : Math.round(overall * 100) / 100,
    suggested: overall == null ? null : Math.max(1, Math.min(n, Math.floor(overall + 0.5))),
    gw, cw,
  }
}

/* ─────────────────────────────────────────────────────────────── the data panel: the facts of the period */

function Fact({ label, value, testid }) {
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 min-w-0">
      <p className="text-[11px] font-semibold uppercase text-slate-500">{label}</p>
      <p className="text-sm font-medium text-slate-900 tabular-nums break-words" data-testid={testid}>{value}</p>
    </div>
  )
}

export function DataPanel({ data, worker, title = 'The Facts of the Period' }) {
  if (!data) return null
  const a = data.attendance
  return (
    <section className="card p-4 space-y-3" aria-labelledby="perf-data-title" data-testid="perf-data">
      <div>
        <h2 id="perf-data-title" className="section-title mb-0 flex items-center gap-1.5"><TrendingUp size={15} className="text-brand-600" aria-hidden="true" /> {title}</h2>
        <p className="text-xs text-slate-500">{fmtDay(data.from)} – {fmtDay(data.to)}, from the attendance, goals and shop-floor records.</p>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {a ? (
          <>
            <Fact label="Days present" value={a.present} testid="perf-data-present" />
            <Fact label="Late" value={a.late} testid="perf-data-late" />
            <Fact label="Absent" value={a.absent} testid="perf-data-absent" />
            <Fact label="Overtime" value={`${data.overtime_hours ?? 0} h`} testid="perf-data-ot" />
          </>
        ) : <p className="col-span-full text-xs text-slate-500">Attendance for the period could not be worked out.</p>}
      </div>
      {(data.goals || []).length > 0 && (
        <div>
          <p className="text-xs font-semibold text-slate-600 flex flex-wrap items-center gap-1"><Target size={13} aria-hidden="true" /> Goals due in the period
            {data.goals_pct != null && <span className="ms-auto font-normal text-slate-500">weighted progress {data.goals_pct}%</span>}</p>
          <ul className="mt-1 space-y-1">
            {data.goals.map((g) => (
              <li key={g.id} className="flex items-center gap-2 text-sm min-w-0">
                <span className="truncate flex-1 min-w-0 text-slate-800" dir="auto" title={g.title}>{g.title}</span>
                <span className="text-xs text-slate-500 shrink-0">×{g.weight}</span>
                <span className="text-xs font-semibold tabular-nums shrink-0 w-12 text-end">{g.progress}%</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(worker || data.production) && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {data.production ? (
            <>
              <Fact label="Good pieces" value={data.production.good} />
              <Fact label="Rejected" value={`${data.production.rejected}${data.production.reject_pct != null ? ` (${data.production.reject_pct}%)` : ''}`} />
              <Fact label="Against target" value={data.production.target_pct != null ? `${data.production.target_pct}%` : '—'} testid="perf-data-target" />
              <Fact label="Days on the line" value={data.production.days} />
            </>
          ) : <p className="col-span-full text-xs text-slate-500 flex items-center gap-1"><Factory size={13} aria-hidden="true" /> No production entries in the period.</p>}
        </div>
      )}
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <span className="flex items-center gap-1.5">
          {data.safety?.incidents ? <AlertTriangle size={14} className="text-amber-600" aria-hidden="true" /> : <HardHat size={14} className="text-emerald-600" aria-hidden="true" />}
          {data.safety?.incidents ? `${data.safety.incidents} safety incident${data.safety.incidents === 1 ? '' : 's'}` : 'No safety incidents'}
        </span>
        {(data.skills || []).length > 0 && (
          <span className="flex items-center gap-1.5 min-w-0"><Wrench size={14} className="text-slate-500" aria-hidden="true" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{data.skills.map((s) => `${s.name} (${s.level_label})`).join(', ')}</span></span>
        )}
        {data.feedback && (data.feedback.praise > 0 || data.feedback.suggestions > 0) && (
          <span className="flex items-center gap-1.5" data-testid="perf-panel-feedback">
            {`${data.feedback.praise} praise · ${data.feedback.suggestions} suggestion${data.feedback.suggestions === 1 ? '' : 's'}`}
          </span>
        )}
      </div>
      {(data.feedback?.items || []).length > 0 && (
        <details className="rounded-lg border border-slate-200" data-testid="perf-panel-feedback-list">
          <summary className="cursor-pointer px-3 min-h-11 flex items-center text-sm font-medium text-slate-800">
            Read the Feedback ({data.feedback.items.length}{data.feedback.items.length >= 100 ? ', the latest' : ''})
          </summary>
          <ul className="divide-y divide-slate-100 border-t border-slate-100">
            {data.feedback.items.map((f) => (
              <li key={f.id} className="px-3 py-2 space-y-0.5" data-testid={`perf-feedback-${f.id}`}>
                <p className="text-xs text-slate-500 flex flex-wrap items-center gap-x-2">
                  <FeedbackKind kind={f.kind} />
                  <span className="font-medium text-slate-700">{f.from?.name || 'Someone who left'}</span>
                  {f.value_tag && <span>· {f.value_tag}</span>}
                  <span>· {fmtDay(f.at)}</span>
                </p>
                <p className="text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">{f.text}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
