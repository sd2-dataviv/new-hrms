import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Building2, Network, Users, User, CheckCircle2, AlertTriangle, XCircle, Clock, FileEdit, Lock, ThumbsUp, Lightbulb,
  Search, X, Loader2, CalendarClock,
} from 'lucide-react'
import api from '../services/api'
import { ProgressBar, fmtDay } from './journeyCommon'

/* Phase 15 C: what the OKR, Feedback and 1:1 pages share. Every state has an icon and a word, not colour alone. */

const pill = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'

export const RANK = { company: 3, department: 2, team: 1, personal: 0 }
export const LEVELS = {
  company: [Building2, 'Company', 'bg-indigo-50 text-indigo-700'],
  department: [Network, 'Department', 'bg-sky-50 text-sky-700'],
  team: [Users, 'Team', 'bg-teal-50 text-teal-700'],
  personal: [User, 'Personal', 'bg-slate-100 text-slate-700'],
}
export function LevelBadge({ level, testid }) {
  const [Icon, text, tone] = LEVELS[level] || LEVELS.personal
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

export const CONFIDENCE = {
  on_track: [CheckCircle2, 'On track', 'bg-emerald-50 text-emerald-700', 'border-emerald-500 bg-emerald-50 text-emerald-800'],
  at_risk: [AlertTriangle, 'At risk', 'bg-amber-50 text-amber-800', 'border-amber-500 bg-amber-50 text-amber-900'],
  off_track: [XCircle, 'Off track', 'bg-red-50 text-red-700', 'border-red-500 bg-red-50 text-red-800'],
}
export const CONFIDENCE_ORDER = ['on_track', 'at_risk', 'off_track']
export function ConfidenceBadge({ value, testid }) {
  if (!value) return <span className={`${pill} bg-slate-100 text-slate-600`} data-testid={testid}><Clock size={12} aria-hidden="true" /> No check-in yet</span>
  const [Icon, text, tone] = CONFIDENCE[value] || CONFIDENCE.on_track
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

const STATUS = {
  draft: [FileEdit, 'Draft', 'bg-slate-100 text-slate-600'],
  active: [CheckCircle2, 'Active', 'bg-brand-50 text-brand-700'],
  closed: [Lock, 'Closed', 'bg-slate-200 text-slate-700'],
}
export function ObjectiveStatus({ status, testid }) {
  if (status === 'active') return null
  const [Icon, text, tone] = STATUS[status] || STATUS.active
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

export const FEEDBACK_KIND = {
  praise: [ThumbsUp, 'Praise', 'bg-emerald-50 text-emerald-700'],
  suggestion: [Lightbulb, 'Suggestion', 'bg-amber-50 text-amber-800'],
}
export function FeedbackKind({ kind, testid }) {
  const [Icon, text, tone] = FEEDBACK_KIND[kind] || FEEDBACK_KIND.praise
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

export const CADENCE_LABELS = { none: 'Just once', weekly: 'Every week', fortnightly: 'Every 2 weeks', monthly: 'Every month' }
export const O3_STATUS = {
  scheduled: [CalendarClock, 'Scheduled', 'bg-brand-50 text-brand-700'],
  completed: [CheckCircle2, 'Done', 'bg-emerald-50 text-emerald-700'],
  cancelled: [XCircle, 'Cancelled', 'bg-slate-100 text-slate-600'],
}
export function OneOnOneStatus({ status, testid }) {
  const [Icon, text, tone] = O3_STATUS[status] || O3_STATUS.scheduled
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

// A 1:1's slot is local wall time ("2026-11-20T10:00:00", no zone)
export function fmtSlot(iso) {
  if (!iso) return ''
  const d = new Date(String(iso).replace(/Z$/, ''))
  if (Number.isNaN(d.getTime())) return String(iso)
  const opts = { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
    ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) }
  return d.toLocaleString(undefined, opts)
}
export const fmtNum = (n) => (n === null || n === undefined || n === '' ? '' : Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 }))

export function useOkrMeta() {
  return useQuery({ queryKey: ['okr-meta'], queryFn: () => api.get('/api/okrs/meta').then((r) => r.data), staleTime: 60_000 })
}

const KEYS = {
  okr: [['okrs'], ['okr'], ['okr-tree'], ['inbox'], ['inbox-count'], ['my-goals'], ['goals']],
  feedback: [['feedback-feed'], ['feedback-received'], ['feedback-given'], ['feedback-requests'], ['inbox'], ['inbox-count']],
  o3: [['one-on-ones'], ['one-on-one'], ['inbox'], ['inbox-count']],
}
export function useRefresh(kind) {
  const qc = useQueryClient()
  return () => { for (const key of KEYS[kind] || []) qc.invalidateQueries({ queryKey: key }) }
}

// Focus the first field the server (or the form) complained about, in the form's order
export function focusFirst(errors, order, idOf) {
  const key = order.find((k) => errors[k]) || Object.keys(errors)[0]
  if (key) setTimeout(() => document.getElementById(idOf(key))?.focus(), 0)
}

/* Pick a colleague by name or code (GET /api/feedback/people). Big rows for a thumb. */
export function PersonPicker({ id, value, onChange, error, label = 'Who', placeholder = 'Type a name or code', testid = 'person', required = false }) {
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  const listId = useId()
  useEffect(() => { const t = setTimeout(() => setDebounced(q.trim()), 250); return () => clearTimeout(t) }, [q])
  const people = useQuery({
    queryKey: ['feedback-people', debounced],
    queryFn: () => api.get('/api/feedback/people', { params: { q: debounced } }).then((r) => r.data),
    enabled: !value && debounced.length >= 2,
    staleTime: 30_000,
  })
  if (value) {
    return (
      <div>
        <span className={`label${required ? ' label-req' : ''}`}>{label}</span>
        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 min-h-11" data-testid={`${testid}-chosen`}>
          <User size={15} className="text-slate-500 shrink-0" aria-hidden="true" />
          <span className="flex-1 min-w-0 truncate text-sm font-medium text-slate-900">{value.name}
            {value.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{value.employee_code}</span>}</span>
          <button type="button" className="inline-flex items-center gap-1 text-sm text-brand-700 min-h-11 px-2" id={id}
            onClick={() => { onChange(null); setQ('') }} data-testid={`${testid}-change`}>
            <X size={14} aria-hidden="true" /> Change
          </button>
        </div>
        {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}
      </div>
    )
  }
  const rows = people.data || []
  return (
    <div>
      <label htmlFor={id} className={`label${required ? ' label-req' : ''}`}>{label}</label>
      <div className="relative">
        <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
        <input id={id} className="input ps-9 min-h-11" value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder}
          autoComplete="off" aria-controls={listId} data-testid={`${testid}-q`}
          {...(error ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {})} />
      </div>
      {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}
      <ul id={listId} className="mt-1 divide-y divide-slate-100 rounded-lg border border-slate-100 empty:hidden" aria-label="People found">
        {people.isFetching && <li className="p-3 text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Looking…</li>}
        {!people.isFetching && debounced.length >= 2 && !rows.length && <li className="p-3 text-sm text-slate-500">Nobody found</li>}
        {rows.slice(0, 8).map((p) => (
          <li key={p.id}>
            <button type="button" className="w-full text-start px-3 py-2 min-h-11 hover:bg-slate-50 flex items-center gap-2"
              onClick={() => onChange(p)} data-testid={`${testid}-pick-${p.id}`}>
              <User size={15} className="text-slate-400 shrink-0" aria-hidden="true" />
              <span className="min-w-0">
                <span className="block text-sm font-medium text-slate-900 truncate">{p.name}
                  {p.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{p.employee_code}</span>}</span>
                {(p.designation || p.department) && <span className="block text-xs text-slate-500 truncate">{[p.designation, p.department].filter(Boolean).join(' · ')}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* One objective in a list: title, level, owner, progress, confidence, "check-in due" */
export function ObjectiveCard({ o, showOwner = true }) {
  return (
    <li className="card p-4 space-y-2" data-testid={`okr-card-${o.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <Link to={`/okrs/${o.id}`} className="font-semibold text-slate-900 hover:text-brand-700 break-words min-w-0 me-auto" dir="auto">{o.title}</Link>
        <LevelBadge level={o.level} />
        <ObjectiveStatus status={o.status} />
      </div>
      <p className="text-xs text-slate-500 break-words">
        {showOwner && o.owner?.name}{showOwner && o.owner?.name && (o.period || o.department) ? ' · ' : ''}
        {[o.department && o.level === 'department' ? o.department : null, o.period].filter(Boolean).join(' · ')}
        {o.parent && <> · aligned to <Link to={`/okrs/${o.parent.id}`} className="text-brand-700 hover:underline">{o.parent.title}</Link></>}
      </p>
      <ProgressBar value={o.progress} label={`Progress of ${o.title}`} testid={`okr-progress-${o.id}`} />
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
        <ConfidenceBadge value={o.confidence} />
        <span>{o.kr_count} key result{o.kr_count === 1 ? '' : 's'}</span>
        {o.last_checkin_at && <span>· checked in {fmtDay(o.last_checkin_at)}</span>}
        {o.checkin_due && o.can_edit && (
          <span className={`${pill} bg-amber-50 text-amber-800`} data-testid={`okr-due-${o.id}`}><Clock size={12} aria-hidden="true" /> Check-in due</span>
        )}
      </div>
    </li>
  )
}

// Objectives (from the tree) one may align a `level` objective to: a higher level, still open
export function alignOptions(roots, level, selfId) {
  const out = []
  const walk = (nodes, depth) => {
    for (const n of nodes || []) {
      if (n.id !== selfId && n.status !== 'closed' && RANK[n.level] > RANK[level]) out.push({ ...n, depth })
      if (n.id !== selfId) walk(n.children, depth + 1)
    }
  }
  walk(roots, 0)
  return out
}
