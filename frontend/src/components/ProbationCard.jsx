/* Phase 12: probation and confirmation, the small cards.
 *
 *   <ProbationCard employeeId />   HR / manager, on the employee page: status, the next step, Start probation (HR)
 *   <MyProbation always? />        the employee's own status and letter (dashboard; `always` on /probation)
 *   <ProbationEndingCard />        HR / manager dashboards: probations ending in the next 30 days
 *   helpers shared with pages/Probation.jsx
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, BadgeCheck, CalendarClock, FileText, Loader2, Play } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { useAuth } from '../context/AuthContext'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { FormError } from './expenseCommon'
import { fmtDay, todayIso, addDays, daysBetween } from './journeyCommon'

/* ─────────────────────────────────────────────────────────────── shared bits */

export const OUTCOME_LABEL = { confirm: 'Confirm', extend: 'Extend', not_confirmed: 'Not confirmed' }
export const OUTCOME_DONE = { confirm: 'Confirmed', extend: 'Probation extended', not_confirmed: 'Not confirmed' }
export const STATUS_LABEL = { probation: 'On probation', confirmed: 'Confirmed', notice: 'On notice', exited: 'Left' }
const STATUS_TONE = {
  probation: 'bg-sky-50 text-sky-700', confirmed: 'bg-emerald-50 text-emerald-700',
  notice: 'bg-amber-50 text-amber-800', exited: 'bg-slate-100 text-slate-500',
}
const DECISION_TONE = {
  pending_hr: ['Waiting for HR', 'bg-amber-50 text-amber-800'],
  approved: ['Approved', 'bg-emerald-50 text-emerald-700'],
  sent_back: ['Sent back', 'bg-slate-100 text-slate-600'],
}
const REVIEW_TONE = {
  open: ['Open', 'bg-sky-50 text-sky-700'], overdue: ['Overdue', 'bg-red-100 text-red-700'],
  submitted: ['Done', 'bg-emerald-50 text-emerald-700'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}

export const pill = 'px-2 py-0.5 rounded-full text-[11px] font-medium whitespace-nowrap'

export function StatusChip({ status, testid }) {
  return <span className={`${pill} ${STATUS_TONE[status] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{STATUS_LABEL[status] || status}</span>
}
export function DecisionChip({ status, testid }) {
  const [label, tone] = DECISION_TONE[status] || [status, 'bg-slate-100 text-slate-600']
  return <span className={`${pill} ${tone}`} data-testid={testid}>{label}</span>
}
export function ReviewChip({ review, testid }) {
  const [label, tone] = REVIEW_TONE[review.overdue ? 'overdue' : review.status] || [review.status, 'bg-slate-100 text-slate-600']
  return <span className={`${pill} ${tone}`} data-testid={testid}>{label}</span>
}

// "in 12 days" / "today" / "3 days ago"
export function relDays(iso) {
  if (!iso) return ''
  const n = daysBetween(todayIso(), String(iso).slice(0, 10))
  if (n === 0) return 'today'
  if (n === 1) return 'tomorrow'
  if (n === -1) return 'yesterday'
  return n > 0 ? `in ${n} days` : `${-n} days ago`
}
export const reviewTitle = (r) => (r?.kind === 'checkin' ? `Check-in Day ${r.day_no}` : 'Decision')
export const isLate = (iso) => !!iso && String(iso).slice(0, 10) < todayIso()

// The next step as a link: "Check-in Day 30 due 12 Dec" (red when late)
export function NextStep({ next, testid }) {
  if (!next) return null
  const late = isLate(next.due_date)
  return (
    <Link to={`/probation/reviews/${next.id}`} data-testid={testid}
      className={`inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm font-medium hover:underline ${late ? 'text-red-700' : 'text-brand-700'}`}>
      <CalendarClock size={14} aria-hidden="true" />
      {reviewTitle(next)} due {fmtDay(next.due_date)}{late ? ` (${relDays(next.due_date).replace(' ago', ' late')})` : ''}
    </Link>
  )
}

export function invalidateProbation(qc) {
  for (const k of ['probation', 'probation-person', 'probation-review', 'probation-me', 'inbox', 'inbox-count']) {
    qc.invalidateQueries({ queryKey: [k] })
  }
}

export const neverOnProbation = (p) => p && p.status !== 'probation' && !p.probation_end && !p.reviews?.length && !p.decisions?.length

/* ─────────────────────────────────────────────────────────────── Start probation (HR) */

export function StartProbation({ employeeId, name, onDone }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [day, setDay] = useState('')
  const [errors, setErrors] = useState({})
  const latest = addDays(todayIso(), 60)
  const start = useMutation({
    mutationFn: () => api.post(`/api/probation/employees/${employeeId}/start`, day ? { start_date: day } : {}).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['probation-person', String(employeeId)], d)
      invalidateProbation(qc)
      toast.success(`${name ? `${name} is` : 'Now'} on probation until ${fmtDay(d.probation_end)}`)
      setOpen(false)
      setDay('')
      setErrors({})
      onDone?.(d)
    },
    onError: (e) => {
      const f = fieldErrors(e)
      const text = errorText(e, 'Could not start the probation')
      setErrors(f.start_date ? { start_date: f.start_date } : { form: text })
      toast.error(text)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    // routers/probation.py start: at most 60 days ahead
    const errs = checkForm({ start_date: day }, { start_date: { maxDate: latest, maxDateText: `At most 60 days ahead (by ${fmtDay(latest)}).` } })
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    start.mutate()
  }
  if (!open) {
    return (
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setErrors({}); setOpen(true) }}
        data-testid="prob-start">
        <Play size={15} aria-hidden="true" /> Start Probation
      </button>
    )
  }
  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid="prob-start-form">
      <div className="max-w-xs">
        <label htmlFor={`prob-start-day-${employeeId}`} className="label">Starts on <span className="font-normal text-slate-400">(optional)</span></label>
        <input id={`prob-start-day-${employeeId}`} type="date" className="input min-h-11 sm:min-h-0" max={latest} value={day}
          onChange={(e) => { setDay(e.target.value); setErrors({}) }} data-testid="prob-start-date"
          {...invalidProps(`prob-start-day-${employeeId}`, errors.start_date)} />
        {errors.start_date && <p id={`prob-start-day-${employeeId}-error`} className="field-error" role="alert">{errors.start_date}</p>}
      </div>
      <p className="text-xs text-slate-500">Leave it empty to count from the joining day. The check-ins and the decision are planned from the company&apos;s probation rules.</p>
      <FormError text={errors.form} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={start.isPending} data-testid="prob-start-confirm">
          {start.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {start.isPending ? 'Starting…' : 'Start Probation'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── one line of status */

export function StatusText({ p }) {
  if (!p) return null
  if (p.status === 'probation') {
    const left = p.probation_end ? daysBetween(todayIso(), p.probation_end) : null
    return (
      <span>
        On probation until <b>{fmtDay(p.probation_end)}</b>
        {left !== null && <span className={left < 0 ? 'text-red-700' : 'text-slate-500'}>
          {' · '}{left > 0 ? `${left} day${left === 1 ? '' : 's'} left` : left === 0 ? 'ends today' : `ended ${-left} day${left === -1 ? '' : 's'} ago`}
        </span>}
        {p.extended_days > 0 && <span className="text-slate-500"> · extended {p.extended_days} days</span>}
      </span>
    )
  }
  if (p.status === 'confirmed') return p.confirmed_on ? <span>Confirmed on <b>{fmtDay(p.confirmed_on)}</b></span> : <span>Not on probation</span>
  if (p.status === 'notice') return <span>Not confirmed · on notice</span>
  if (p.status === 'exited') return <span>Has left</span>
  return <span>{STATUS_LABEL[p.status] || p.status}</span>
}

/* ─────────────────────────────────────────────────────────────── employee page card */

export default function ProbationCard({ employeeId }) {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const q = useQuery({
    queryKey: ['probation-person', String(employeeId)],
    queryFn: () => api.get(`/api/probation/employees/${employeeId}`).then((r) => r.data),
    enabled: !!employeeId,
    retry: (n, e) => ![403, 404].includes(e?.response?.status) && n < 2,
  })
  if ([403, 404].includes(q.error?.response?.status)) return null
  const p = q.data
  const nextReview = (p?.reviews || []).filter((r) => r.status === 'open').sort((a, b) => a.due_date.localeCompare(b.due_date))[0]
  const fresh = neverOnProbation(p)

  return (
    <section className="card p-4 space-y-3" aria-labelledby="prob-card-title" data-testid="probation-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="prob-card-title" className="section-title mb-0 flex items-center gap-2">
          <BadgeCheck size={16} className="text-brand-600" aria-hidden="true" /> Probation
        </h2>
        {p && !fresh && (
          <Link to={`/probation/employees/${employeeId}`} className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline"
            data-testid="prob-card-open">Open</Link>
        )}
      </div>
      {q.isLoading && <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p>}
      {q.isError && <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the probation" testId="prob-card-error" />}
      {p && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700" data-testid="prob-card-status">
            {!fresh && <StatusChip status={p.status} />}
            <StatusText p={p} />
          </div>
          {p.pending && (
            <p className="text-sm text-amber-800 flex items-start gap-1.5 min-w-0 [overflow-wrap:anywhere]" data-testid="prob-card-pending">
              <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {p.pending.recommended_by || 'The manager'} recommends: {OUTCOME_LABEL[p.pending.outcome]}. Waiting for HR.
            </p>
          )}
          {!p.pending && nextReview && <NextStep next={nextReview} testid="prob-card-next" />}
          {isHR && fresh && <StartProbation employeeId={employeeId} name={p.name} />}
        </>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── my own (employee) */

export function MyProbation({ always = false }) {
  const q = useQuery({
    queryKey: ['probation-me'],
    queryFn: () => api.get('/api/probation/me').then((r) => r.data),
    retry: 1,
  })
  const p = q.data
  if (q.isLoading) return always ? <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p> : null
  if (q.isError) return always ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your probation" testId="my-prob-error" /> : null
  if (!p) return null
  const decisions = p.decisions || []
  if (!always && p.status === 'confirmed' && !decisions.length) return null
  const last = decisions[decisions.length - 1]
  const letter = [...decisions].reverse().find((d) => d.document_id)

  return (
    <section className="card p-4 space-y-2" aria-labelledby="my-prob-title" data-testid="my-probation">
      <h2 id="my-prob-title" className="section-title mb-0 flex items-center gap-2">
        <BadgeCheck size={16} className="text-brand-600" aria-hidden="true" /> My Probation
      </h2>
      <p className="text-sm text-slate-700" data-testid="my-prob-status">
        {p.status === 'confirmed' && !p.confirmed_on && !decisions.length ? 'You are not on probation.' : <StatusText p={p} />}
      </p>
      {last && (
        <p className="text-sm text-slate-600" data-testid="my-prob-outcome">
          Latest decision: <b>{OUTCOME_DONE[last.outcome] || last.outcome}</b>
          {last.outcome === 'extend' && last.new_end ? ` by ${last.extend_days} days, to ${fmtDay(last.new_end)}` : ''}
          {last.decided_at ? ` (${fmtDay(last.decided_at)})` : ''}.
        </p>
      )}
      {p.status === 'probation' && <p className="text-xs text-slate-500">Your manager checks in with you during the probation. HR confirms you at the end.</p>}
      {letter && (
        <Link to="/documents" className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="my-prob-letter">
          <FileText size={14} aria-hidden="true" /> Your letter is on Documents
        </Link>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── dashboards (HR / manager) */

export function ProbationEndingCard() {
  const { user } = useAuth()
  const allowed = user?.role === 'admin' || user?.role === 'manager'
  const q = useQuery({
    queryKey: ['probation', 'ending', 30],
    queryFn: () => api.get('/api/probation', { params: { view: 'ending', days: 30 } }).then((r) => r.data),
    enabled: allowed,
    retry: (n, e) => e?.response?.status !== 403 && n < 2,
  })
  if (!allowed || q.isLoading || q.error?.response?.status === 403) return null
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the probations" testId="prob-ending-error" />
  const items = q.data?.items || []
  const counts = q.data?.counts || {}
  if (!counts.all && !items.length) return null

  return (
    <section className="card p-4 space-y-3" aria-labelledby="prob-ending-title" data-testid="prob-ending-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="prob-ending-title" className="section-title mb-0 flex items-center gap-2">
          <BadgeCheck size={16} className="text-brand-600" aria-hidden="true" /> Probations Ending in 30 Days
        </h2>
        <Link to="/probation" className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="prob-ending-all">See All</Link>
      </div>
      {counts.overdue > 0 && (
        <Link to="/probation?tab=overdue" className="flex items-center gap-1.5 text-sm text-red-700 hover:underline" data-testid="prob-ending-overdue">
          <AlertTriangle size={14} aria-hidden="true" /> {counts.overdue} {counts.overdue === 1 ? 'person has' : 'people have'} a late check-in or decision
        </Link>
      )}
      {items.length === 0 ? (
        <EmptyState compact icon={CalendarClock} title="Nothing Ending Soon" text="No probation ends in the next 30 days." testid="prob-ending-empty" />
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.slice(0, 5).map((it) => (
            <li key={it.id} className="py-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 min-w-0" data-testid={`prob-ending-${it.id}`}>
              <Link to={`/probation/employees/${it.id}`} className="text-sm font-medium text-slate-900 hover:underline min-w-0 truncate" title={it.name}>{it.name}</Link>
              <span className={`text-xs ${isLate(it.probation_end) ? 'text-red-700' : 'text-slate-500'}`}>
                ends {fmtDay(it.probation_end)} · {relDays(it.probation_end)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {items.length > 5 && <p className="text-xs text-slate-500">and {items.length - 5} more</p>}
    </section>
  )
}
