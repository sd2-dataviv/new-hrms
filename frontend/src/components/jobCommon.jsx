import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowRight, CheckCircle2, Clock, XCircle, Ban, CalendarClock } from 'lucide-react'
import api from '../services/api'
import { money } from '../services/money'

/* Phase 15 D: what the job change, pay grade and pay revision screens share
 * (pages/JobChanges.jsx, PayGrades.jsx, PayRevisions.jsx, PayRevision.jsx, components/JobHistory.jsx).
 * The server's labels (GET /api/job-changes/options) win over these. */

export const KIND_LABELS = {
  promotion: 'Promotion', transfer: 'Transfer', role_change: 'Role change', pay_change: 'Pay change',
  grade_change: 'Grade change', manager_change: 'New manager', edit: 'Edited by HR', hire: 'Joined',
}
export const KIND_ORDER = ['promotion', 'pay_change', 'transfer', 'role_change', 'grade_change', 'manager_change']
export const FIELD_LABELS = {
  designation: 'Designation', department: 'Department', location_id: 'Site', division_id: 'Division',
  reporting_manager_id: 'Reports to', grade_id: 'Pay grade', pay_basis: 'Pay basis', monthly_salary: 'Monthly salary', pay_rate: 'Pay rate',
}
// the fields each kind of change shows in the form (the server checks at least one of its first ones changes)
export const KIND_FIELDS = {
  promotion: ['designation', 'grade_id', 'pay'],
  transfer: ['department', 'location_id', 'division_id'],
  role_change: ['designation', 'department'],
  pay_change: ['pay'],
  grade_change: ['grade_id', 'pay'],
  manager_change: ['reporting_manager_id'],
}
export const BASIS_UNIT = { monthly: 'a month', daily: 'a day', hourly: 'an hour', stipend: 'a month' }
export const payField = (basis) => (!basis || basis === 'monthly' || basis === 'stipend' ? 'monthly_salary' : 'pay_rate')

const pill = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
const KIND_TONE = {
  promotion: 'bg-violet-50 text-violet-700', pay_change: 'bg-emerald-50 text-emerald-700', transfer: 'bg-sky-50 text-sky-700',
  role_change: 'bg-indigo-50 text-indigo-700', grade_change: 'bg-amber-50 text-amber-800', manager_change: 'bg-cyan-50 text-cyan-800',
  edit: 'bg-slate-100 text-slate-600', hire: 'bg-brand-50 text-brand-700',
}
export function KindChip({ kind, label, testid }) {
  return <span className={`${pill} ${KIND_TONE[kind] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{label || KIND_LABELS[kind] || kind}</span>
}

const STATUS = {
  pending: [Clock, 'Waiting for HR', 'bg-amber-50 text-amber-800'],
  approved: [CalendarClock, 'Approved: from its date', 'bg-sky-50 text-sky-700'],
  applied: [CheckCircle2, 'In effect', 'bg-emerald-50 text-emerald-700'],
  rejected: [XCircle, 'Not approved', 'bg-red-50 text-red-700'],
  cancelled: [Ban, 'Cancelled', 'bg-slate-100 text-slate-600'],
}
export function ChangeStatus({ status, testid }) {
  const [Icon, text, tone] = STATUS[status] || STATUS.pending
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

const REV_STATUS = {
  draft: ['Draft', 'bg-slate-100 text-slate-700'], open: ['Managers proposing', 'bg-sky-50 text-sky-700'],
  review: ['HR review', 'bg-violet-50 text-violet-700'], approved: ['Approved', 'bg-emerald-50 text-emerald-700'],
  applied: ['Applied', 'bg-emerald-100 text-emerald-800'],
}
export function RevisionStatus({ status, testid }) {
  const [text, tone] = REV_STATUS[status] || [status, 'bg-slate-100 text-slate-600']
  return <span className={`${pill} ${tone}`} data-testid={testid}>{text}</span>
}

export const fmtPay = (n, cur) => (n == null || n === '' ? '—' : money(Number(n) || 0, cur || 'INR'))
export const fmtPct = (n) => (n == null || n === '' ? '—' : `${Number(n) > 0 ? '+' : ''}${Number(n).toFixed(Number.isInteger(Number(n)) ? 0 : 1)} %`)
export const fmtCompa = (n) => (n == null ? '—' : Number(n).toFixed(2))

// One change, before → after
export function ChangeLines({ changes, testid }) {
  if (!changes?.length) return null
  return (
    <ul className="space-y-1.5 text-sm" data-testid={testid}>
      {changes.map((c) => (
        <li key={c.field} className="grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-2 items-baseline">
          <span className="text-xs text-slate-500">{c.label || FIELD_LABELS[c.field] || c.field}</span>
          <span className="flex flex-wrap items-center gap-1.5 min-w-0 break-words">
            <span className="text-slate-500 line-through decoration-slate-300" dir="auto">{c.before_text || '—'}</span>
            <ArrowRight size={13} className="text-slate-400 rtl:rotate-180 shrink-0" aria-label="to" />
            <span className="font-medium text-slate-900" dir="auto">{c.after_text || '—'}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

export function Warnings({ items, testid }) {
  const list = (items || []).map((w) => (typeof w === 'string' ? w : w.text)).filter(Boolean)
  if (!list.length) return null
  return (
    <ul className="space-y-1" data-testid={testid}>
      {list.map((w) => (
        <li key={w} className="flex items-start gap-1.5 text-xs text-amber-800">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{w}</span>
        </li>
      ))}
    </ul>
  )
}

export function useJobOptions(enabled = true) {
  return useQuery({
    queryKey: ['job-options'],
    queryFn: () => api.get('/api/job-changes/options').then((r) => r.data),
    staleTime: 60_000,
    enabled,
  })
}

export const JOB_KEYS = [['job-changes'], ['job-change'], ['job-timeline'], ['job-options'], ['pay-grades'], ['pay-revisions'],
  ['pay-revision'], ['inbox'], ['inbox-count'], ['employee'], ['employees'], ['documents']]
export function useJobRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of JOB_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

// Focus the first field the server named (after the error has rendered)
export function focusFirst(fields, idOf) {
  const first = Object.keys(fields || {})[0]
  if (first) setTimeout(() => document.getElementById(idOf(first))?.focus(), 0)
}

// "2026-11" -> "Nov 2026"
export function monthLabel(ym) {
  const m = /^(\d{4})-(\d{1,2})/.exec(String(ym || ''))
  if (!m) return ''
  return new Date(Number(m[1]), Number(m[2]) - 1, 15).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
}
export const thisMonth = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
