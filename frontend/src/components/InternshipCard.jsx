/* Internships and apprenticeships, the small cards and what the screens share.
 *
 *   <InternshipCard employeeId employmentType />   HR / manager, on the employee page: the internship, Start internship (HR)
 *   <MyInternship />                                 the intern's own dashboard: until when, the mentor, goals, the certificate
 *   <InternsEndingCard />                            HR dashboard: interns and apprentices ending in the next 30 days
 *   helpers shared with pages/Interns.jsx
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CalendarClock, ChevronDown, ChevronRight, FileText, GraduationCap, Loader2, Play } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useAuth } from '../context/AuthContext'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { fmtDay, todayIso, addDays, usePeople, personText } from './journeyCommon'
import { checkForm, focusFirstError } from '../services/validate'
import { splitErrors, FormError } from './expenseCommon'
import { pill, relDays } from './ProbationCard'

/* ─────────────────────────────────────────────────────────────── shared bits */

export const OPEN = ['planned', 'active']
export const isOpen = (it) => OPEN.includes(it?.status)
export const TRACK_LABEL = { intern: 'Intern', apprentice: 'Apprentice' }
const TRACK_TONE = { intern: 'bg-sky-50 text-sky-700', apprentice: 'bg-violet-50 text-violet-700' }
export const STATUS = {
  planned: ['Starts later', 'bg-slate-100 text-slate-600'],
  active: ['Active', 'bg-emerald-50 text-emerald-700'],
  completed: ['Completed', 'bg-brand-50 text-brand-700'],
  converted: ['Hired', 'bg-violet-50 text-violet-700'],
  ended_early: ['Ended early', 'bg-amber-50 text-amber-800'],
}
export const GOAL_OUTCOMES = [['achieved', 'Achieved'], ['partly', 'Partly'], ['not_achieved', 'Not achieved']]
const GOAL_TONE = { achieved: 'bg-emerald-50 text-emerald-700', partly: 'bg-amber-50 text-amber-800', not_achieved: 'bg-red-100 text-red-700' }
export const REVIEW_KIND = { mid: 'Mid review', monthly: 'Monthly review', final: 'Final review' }
export const reviewKind = (r) => REVIEW_KIND[r?.kind] || 'Review'
export const first = (name) => String(name || '').split(' ')[0] || 'them'

export const money = (n) => Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 })
export const stipendText = (s) => (s ? `${money(s)} a month` : 'Unpaid')
export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function TrackChip({ track, testid }) {
  return <span className={`${pill} ${TRACK_TONE[track] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{TRACK_LABEL[track] || track}</span>
}
export function InternStatusChip({ status, testid }) {
  const [label, tone] = STATUS[status] || [String(status || '').replace(/_/g, ' '), 'bg-slate-100 text-slate-600']
  return <span className={`${pill} ${tone}`} data-testid={testid}>{label}</span>
}
export function GoalChip({ outcome, testid }) {
  if (!outcome) return <span className={`${pill} bg-slate-100 text-slate-500`} data-testid={testid}>Not marked yet</span>
  const label = GOAL_OUTCOMES.find(([k]) => k === outcome)?.[1] || outcome
  return <span className={`${pill} ${GOAL_TONE[outcome] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{label}</span>
}

// "ends 30 Nov · in 16 days" / "no end date yet" (amber) / "ended 3 Oct"
export function EndLine({ it, testid, className = 'text-sm' }) {
  if (!isOpen(it)) {
    const day = it.actual_end || it.end_date
    return <p className={`${className} text-slate-600`} data-testid={testid}>{day ? <>Ended <b>{fmtDay(day)}</b></> : 'Ended'}</p>
  }
  if (!it.end_date) return <p className={`${className} text-amber-700`} data-testid={testid}>No end date yet</p>
  const late = it.end_date < todayIso()
  return (
    <p className={`${className} ${late ? 'text-red-700' : 'text-slate-700'}`} data-testid={testid}>
      {it.status === 'planned' && <>Starts {fmtDay(it.start_date)} · </>}
      Ends <b>{fmtDay(it.end_date)}</b> <span className={late ? '' : 'text-slate-500'}>· {relDays(it.end_date)}</span>
    </p>
  )
}

// The next open review as a link to fill it in (red when late)
export function NextReview({ it, review, testid }) {
  if (!review) return null
  return (
    <Link to={`/interns/${it.id}?review=${review.id}`} data-testid={testid}
      className={`inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm font-medium hover:underline ${review.overdue ? 'text-red-700' : 'text-brand-700'}`}>
      <CalendarClock size={14} aria-hidden="true" />
      {reviewKind(review)} due {fmtDay(review.due_date)}{review.overdue ? ` (${relDays(review.due_date).replace(' ago', ' late')})` : ''}
    </Link>
  )
}

export function invalidateInterns(qc) {
  for (const k of ['internships', 'internship', 'internship-me', 'inbox', 'inbox-count', 'employees']) {
    qc.invalidateQueries({ queryKey: [k] })
  }
}

// HR: everyone active, by name (GET /api/employees is HR only)
export function useActivePeople(enabled = true) {
  const q = usePeople(enabled)
  return { ...q, people: (q.data || []).filter((p) => p.is_active !== false) }
}

export function MentorSelect({ id, value, onChange, exclude, people, error, testid, loading }) {
  return (
    <>
      <select id={id} className="input min-h-11 sm:min-h-0" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testid}
        aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}>
        <option value="">{loading ? 'Loading…' : '— No mentor yet —'}</option>
        {people.filter((p) => String(p.id) !== String(exclude || '')).map((p) => <option key={p.id} value={p.id}>{personText(p)}</option>)}
      </select>
      {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}
    </>
  )
}

// "", "1200", "0" -> null / 1200 / null (0 = unpaid); NaN when not a number
export const parseStipend = (s) => {
  const t = String(s ?? '').trim()
  if (t === '') return null
  const n = Number(t)
  if (!Number.isFinite(n)) return NaN
  return n
}

/* ─────────────────────────────────────────────────────────────── Start an internship (HR) */

// Server: services/internship.py _check_dates (end after start, at most 3 years); StartIn stipend 0 to 1 crore
export const STIPEND_MAX = 10_000_000
export const endDateRule = (start, extra = {}) => ({
  ...(start ? { after: [start, 'The end is after the start.'], maxDate: addDays(start, 3 * 365 + 1), maxDateText: 'At most 3 years from the start.' } : {}),
  ...extra,
})
export const STIPEND_RULE = { number: true, minNum: 0, maxNum: STIPEND_MAX }
const STIPEND_TEXT = 'A number, 0 or more (0 = unpaid).'

const EMPTY_START = {
  employee_id: '', track: 'intern', start_date: '', end_date: '', mentor_id: '', stipend: '',
  college_name: '', college_course: '', coordinator_name: '', coordinator_email: '', college_reports: false,
  trade: '', contract_no: '',
}

/* Full form on /interns; with `employeeId` (the employee page) only the end date, mentor and stipend. */
export function StartInternship({ employeeId, name, idPrefix = 'is', onDone, onCancel }) {
  const qc = useQueryClient()
  const fixed = !!employeeId
  const people = useActivePeople()
  const [form, setForm] = useState(() => ({ ...EMPTY_START, employee_id: fixed ? String(employeeId) : '' }))
  const [collegeOpen, setCollegeOpen] = useState(false)
  const [errors, setErrors] = useState({})
  const start = useMutation({
    mutationFn: (body) => api.post('/api/internships', body).then((r) => r.data),
    onSuccess: (d) => {
      invalidateInterns(qc)
      qc.setQueryData(['internship', String(d.id)], d)
      toast.success(`${d.employee?.name || name || 'The'} ${d.track === 'apprentice' ? 'apprenticeship' : 'internship'} started${d.end_date ? `, until ${fmtDay(d.end_date)}` : ''}`)
      setForm({ ...EMPTY_START, employee_id: fixed ? String(employeeId) : '' })
      setErrors({})
      onDone?.(d)
    },
    onError: (e) => {
      const shown = ['employee_id', 'track', 'start_date', 'end_date', 'mentor_id', 'stipend', 'trade', 'contract_no', 'college.coordinator_email']
      const r = splitErrors(e, shown, 'Could not start the internship')
      const f = { ...r.fields }
      if (f['college.coordinator_email']) { f.coordinator_email = f['college.coordinator_email']; setCollegeOpen(true) }
      setErrors({ ...f, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => {
    const v = e?.target ? (e.target.type === 'checkbox' ? e.target.checked : e.target.value) : e
    setForm((x) => ({ ...x, [k]: v }))
    setErrors((x) => ({ ...x, [k]: undefined, form: undefined }))
  }
  const submit = (e) => {
    e.preventDefault()
    // an empty start counts from the joining day, which only the server knows
    const errs = checkForm(form, {
      employee_id: { required: true, requiredText: 'Choose the employee.' },
      end_date: endDateRule(form.start_date, { required: true, requiredText: 'Choose the day it ends.' }),
      stipend: STIPEND_RULE,
      coordinator_email: { pattern: 'email', max: 120 },
      college_name: { max: 120, label: 'College' }, college_course: { max: 120, label: 'Course' }, coordinator_name: { max: 120, label: 'Coordinator name' },
      ...(form.track === 'apprentice' ? { trade: { max: 80, label: 'Trade' }, contract_no: { max: 60, label: 'Contract no.' } } : {}),
    })
    if (fixed) delete errs.employee_id
    if (errs.stipend && !String(errs.stipend).includes('or less')) errs.stipend = STIPEND_TEXT
    const stipend = parseStipend(form.stipend)
    setErrors(errs)
    if (errs.coordinator_email || errs.college_name || errs.college_course || errs.coordinator_name) setCollegeOpen(true)
    if (Object.keys(errs).length) { focusFirstError(); return }
    const college = {
      name: form.college_name.trim() || null, course: form.college_course.trim() || null,
      coordinator_name: form.coordinator_name.trim() || null, coordinator_email: form.coordinator_email.trim() || null,
    }
    const body = {
      employee_id: Number(form.employee_id), track: form.track,
      ...(form.start_date ? { start_date: form.start_date } : {}),
      ...(form.end_date ? { end_date: form.end_date } : {}),
      ...(form.mentor_id ? { mentor_id: Number(form.mentor_id) } : {}),
      // empty keeps any pay they have now; 0 is unpaid
      stipend: String(form.stipend ?? '').trim() === '' ? null : (stipend || 0),
      ...(Object.values(college).some(Boolean) ? { college } : {}),
      college_reports: !!form.college_reports,
      ...(form.track === 'apprentice' ? { trade: form.trade.trim() || null, contract_no: form.contract_no.trim() || null } : {}),
    }
    start.mutate(body)
  }
  const p = idPrefix
  const ep = (k) => (errors[k] ? { 'aria-invalid': true, 'aria-describedby': `${p}-${k}-error` } : {})
  const msg = (k) => errors[k] && <p id={`${p}-${k}-error`} className="field-error" role="alert">{errors[k]}</p>
  const unpaid = !parseStipend(form.stipend)

  return (
    <form onSubmit={submit} noValidate className={fixed ? 'rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3' : 'card p-4 space-y-3'}
      data-testid={`${p}-form`}>
      {!fixed && <h2 className="section-title mb-0">Start an Internship</h2>}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {!fixed && (
          <div className="sm:col-span-2 lg:col-span-1">
            <label htmlFor={`${p}-employee_id`} className="label label-req">Employee</label>
            <select id={`${p}-employee_id`} className="input min-h-11 sm:min-h-0" value={form.employee_id} onChange={set('employee_id')}
              data-testid={`${p}-employee`} {...ep('employee_id')}>
              <option value="">{people.isLoading ? 'Loading…' : 'Choose an employee'}</option>
              {people.people.map((x) => <option key={x.id} value={x.id}>{personText(x)}</option>)}
            </select>
            {msg('employee_id')}
            {people.isError && <p className="text-xs text-red-600 mt-1">{errorText(people.error, 'Could not load the employees')}</p>}
          </div>
        )}
        {!fixed && (
          <fieldset>
            <legend className="label">Track</legend>
            <div className="grid grid-cols-2 gap-1.5" role="radiogroup" aria-label="Track">
              {[['intern', 'Intern'], ['apprentice', 'Apprentice']].map(([k, label]) => (
                <label key={k} htmlFor={`${p}-track-${k}`}
                  className={`rounded-lg border px-3 min-h-11 sm:min-h-[38px] flex items-center gap-2 text-sm cursor-pointer ${form.track === k ? 'border-brand-600 ring-1 ring-brand-600 bg-brand-50/50' : 'border-slate-300 bg-white'}`}>
                  <input id={`${p}-track-${k}`} type="radio" name={`${p}-track`} value={k} checked={form.track === k} onChange={() => set('track')(k)}
                    data-testid={`${p}-track-${k}`} /> {label}
                </label>
              ))}
            </div>
            {msg('track')}
          </fieldset>
        )}
        {!fixed && (
          <div>
            <label htmlFor={`${p}-start_date`} className="label">Starts <span className="font-normal text-slate-400">(optional)</span></label>
            <input id={`${p}-start_date`} type="date" className="input min-h-11 sm:min-h-0" value={form.start_date} onChange={set('start_date')}
              data-testid={`${p}-start`} aria-describedby={errors.start_date ? `${p}-start_date-error` : `${p}-start_date-hint`} aria-invalid={errors.start_date ? true : undefined} />
            <p id={`${p}-start_date-hint`} className="text-xs text-slate-500 mt-1">Empty: from the joining day.</p>
            {msg('start_date')}
          </div>
        )}
        <div>
          <label htmlFor={`${p}-end_date`} className="label label-req">Ends</label>
          <input id={`${p}-end_date`} type="date" className="input min-h-11 sm:min-h-0" value={form.end_date} min={form.start_date || undefined}
            max={form.start_date ? addDays(form.start_date, 3 * 365 + 1) : undefined}
            onChange={set('end_date')} data-testid={`${p}-end`} {...ep('end_date')} />
          {msg('end_date')}
        </div>
        <div>
          <label htmlFor={`${p}-mentor_id`} className="label">Mentor <span className="font-normal text-slate-400">(optional)</span></label>
          <MentorSelect id={`${p}-mentor_id`} value={form.mentor_id} onChange={set('mentor_id')} exclude={form.employee_id} people={people.people}
            loading={people.isLoading} error={errors.mentor_id} testid={`${p}-mentor`} />
        </div>
        <div>
          <label htmlFor={`${p}-stipend`} className="label">Stipend a month <span className="font-normal text-slate-400">(optional)</span></label>
          <input id={`${p}-stipend`} type="number" inputMode="decimal" min={0} max={STIPEND_MAX} step="any" className="input min-h-11 sm:min-h-0" value={form.stipend}
            placeholder="Unpaid" onChange={set('stipend')} data-testid={`${p}-stipend`}
            aria-invalid={errors.stipend ? true : undefined} aria-describedby={errors.stipend ? `${p}-stipend-error` : `${p}-stipend-hint`} />
          {!errors.stipend && unpaid && <p id={`${p}-stipend-hint`} className="text-xs text-amber-700 mt-1" data-testid={`${p}-unpaid-hint`}>
            {String(form.stipend ?? '').trim() === '' ? 'Empty: no stipend; any pay they have now stays. Enter 0 for unpaid.' : 'Unpaid: no payslip is made.'}</p>}
          {msg('stipend')}
        </div>
        {!fixed && form.track === 'apprentice' && (
          <>
            <div>
              <label htmlFor={`${p}-trade`} className="label">Trade <span className="font-normal text-slate-400">(optional)</span></label>
              <input id={`${p}-trade`} className="input min-h-11 sm:min-h-0" maxLength={80} value={form.trade} placeholder="e.g. Fitter"
                onChange={set('trade')} data-testid={`${p}-trade`} {...ep('trade')} />
              {msg('trade')}
            </div>
            <div>
              <label htmlFor={`${p}-contract_no`} className="label">Contract no. <span className="font-normal text-slate-400">(optional)</span></label>
              <input id={`${p}-contract_no`} className="input min-h-11 sm:min-h-0" maxLength={60} value={form.contract_no}
                onChange={set('contract_no')} data-testid={`${p}-contract`} {...ep('contract_no')} />
              {msg('contract_no')}
            </div>
          </>
        )}
      </div>
      {!fixed && (
        <div className="rounded-lg border border-slate-200">
          <button type="button" className="w-full flex items-center gap-1.5 px-3 py-2 min-h-11 sm:min-h-0 text-sm font-medium text-slate-700 text-start"
            aria-expanded={collegeOpen} aria-controls={`${p}-college`} onClick={() => setCollegeOpen((x) => !x)} data-testid={`${p}-college-toggle`}>
            {collegeOpen ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />} College <span className="font-normal text-slate-400">(optional)</span>
          </button>
          {collegeOpen && (
            <div id={`${p}-college`} className="px-3 pb-3 space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {[['college_name', 'College', 'college-name'], ['college_course', 'Course', 'college-course'], ['coordinator_name', 'Coordinator name', 'coord-name']].map(([k, label, t]) => (
                  <div key={k}>
                    <label htmlFor={`${p}-${k}`} className="label">{label}</label>
                    <input id={`${p}-${k}`} className="input min-h-11 sm:min-h-0" maxLength={120} value={form[k]} onChange={set(k)} data-testid={`${p}-${t}`} {...ep(k)} />
                    {msg(k)}
                  </div>
                ))}
                <div>
                  <label htmlFor={`${p}-coordinator_email`} className="label">Coordinator email</label>
                  <input id={`${p}-coordinator_email`} type="email" inputMode="email" className="input min-h-11 sm:min-h-0" maxLength={120} dir="ltr"
                    value={form.coordinator_email} onChange={set('coordinator_email')} data-testid={`${p}-coord-email`} {...ep('coordinator_email')} />
                  {msg('coordinator_email')}
                </div>
              </div>
              <label htmlFor={`${p}-college_reports`} className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
                <input id={`${p}-college_reports`} type="checkbox" checked={form.college_reports} onChange={set('college_reports')} data-testid={`${p}-college-reports`} />
                Email the coordinator a report each month
              </label>
            </div>
          )}
        </div>
      )}
      {fixed && <p className="text-xs text-slate-500">Counts from the joining day. The reviews are planned from the dates; HR can add the college on the internship page.</p>}
      <FormError text={errors.form} testid={`${p}-error`} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        {onCancel && <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onCancel} data-testid={`${p}-cancel`}>Cancel</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={start.isPending} data-testid={`${p}-submit`}>
          {start.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}
          {start.isPending ? 'Starting…' : form.track === 'apprentice' ? 'Start the Apprenticeship' : 'Start the Internship'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── employee page card */

// HR sees all; a manager / mentor theirs; anyone else gets 403 (the card then hides)
export function useInternshipsAll(enabled = true) {
  return useQuery({
    queryKey: ['internships', 'list', 'all'],
    queryFn: () => api.get('/api/internships', { params: { status: 'all' } }).then((r) => r.data),
    enabled,
    retry: (n, e) => e?.response?.status !== 403 && n < 2,
  })
}

export default function InternshipCard({ employeeId, employmentType }) {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [starting, setStarting] = useState(false)
  const q = useInternshipsAll(!!employeeId)
  if (q.error?.response?.status === 403) return null
  const mine = (q.data || []).filter((it) => it.employee?.id === employeeId)
    .sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)) || String(b.start_date).localeCompare(String(a.start_date)))
  const it = mine[0]
  const canStart = isHR && employmentType === 'intern' && !mine.some(isOpen)
  if (q.isSuccess && !it && !canStart) return null

  return (
    <section className="card p-4 space-y-3" aria-labelledby="ic-title" data-testid="internship-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="ic-title" className="section-title mb-0 flex items-center gap-2">
          <GraduationCap size={16} className="text-brand-600" aria-hidden="true" /> {it?.track === 'apprentice' ? 'Apprenticeship' : 'Internship'}
        </h2>
        {it && (
          <Link to={`/interns/${it.id}`} className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="ic-open">Open</Link>
        )}
      </div>
      {q.isLoading && <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p>}
      {q.isError && <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the internship" testId="ic-error" />}
      {it && (
        <div className="space-y-1.5" data-testid="ic-status">
          <div className="flex flex-wrap items-center gap-2">
            <InternStatusChip status={it.status} testid="ic-status-chip" />
            <TrackChip track={it.track} />
          </div>
          <EndLine it={it} testid="ic-end" />
          <p className="text-sm text-slate-600">
            Mentor: {it.mentor ? <b className="font-medium text-slate-800">{it.mentor.name}</b> : <span className="text-amber-700">none yet</span>}
            <span className="text-slate-400"> · </span>{it.stipend ? `Stipend ${stipendText(it.stipend)}` : 'Unpaid'}
          </p>
          {isOpen(it) && <NextReview it={it} review={it.next_review} testid="ic-next" />}
          {it.warning && (
            <p className="text-sm text-amber-800 flex items-start gap-1.5 min-w-0 [overflow-wrap:anywhere]" data-testid="ic-warning"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {it.warning}</p>
          )}
        </div>
      )}
      {q.isSuccess && !it && <EmptyState compact icon={GraduationCap} title="No Internship Yet" text="An intern without an internship yet: start one to plan the reviews and the certificate." testid="ic-none" />}
      {canStart && (starting
        ? <StartInternship employeeId={employeeId} idPrefix="ic-start" onDone={() => setStarting(false)} onCancel={() => setStarting(false)} />
        : (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStarting(true)} data-testid="ic-start">
            <Play size={15} aria-hidden="true" /> Start Internship
          </button>
        ))}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── my own (the intern) */

export function useMyInternship() {
  return useQuery({
    queryKey: ['internship-me'],
    queryFn: () => api.get('/api/internships/me').then((r) => r.data),
    retry: 1,
  })
}

export function MyInternship({ always = false }) {
  const q = useMyInternship()
  const it = q.data
  if (q.isLoading) return always ? <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p> : null
  if (q.isError) return always ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your internship" testId="my-intern-error" /> : null
  if (!it) {
    return always ? <div className="card"><EmptyState icon={GraduationCap} title="No Internship" text="You have no internship. HR starts one when you join as an intern or apprentice." testid="my-intern-none" /></div> : null
  }
  const word = it.track === 'apprentice' ? 'Apprenticeship' : 'Internship'
  const goals = it.goals || []
  return (
    <section className="card p-4 space-y-2" aria-labelledby="my-intern-title" data-testid="my-internship">
      <h2 id="my-intern-title" className="section-title mb-0 flex items-center gap-2">
        <GraduationCap size={16} className="text-brand-600" aria-hidden="true" /> My {word}
      </h2>
      <p className="text-sm text-slate-700" data-testid="my-intern-status">
        {isOpen(it)
          ? <>{word} {it.end_date ? <>until <b>{fmtDay(it.end_date)}</b></> : <span className="text-amber-700">(no end date yet)</span>}</>
          : <>{word} {STATUS[it.status]?.[0]?.toLowerCase() || it.status}{(it.actual_end || it.end_date) ? <> on <b>{fmtDay(it.actual_end || it.end_date)}</b></> : ''}</>}
        {it.mentor && <> · mentor <b>{it.mentor.name}</b></>}
      </p>
      {goals.length > 0 && (
        <div>
          <p className="text-xs text-slate-500">Your learning goals</p>
          <ul className="mt-1 space-y-1" data-testid="my-intern-goals">
            {goals.map((g) => (
              <li key={g.id} className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-sm text-slate-800 min-w-0">
                <span className="break-words min-w-0">{g.title}</span> <GoalChip outcome={g.outcome} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {isOpen(it) && <p className="text-xs text-slate-500">Your mentor reviews your progress. HR gives the certificate at the end.</p>}
      {it.certificate_id && (
        <Link to="/documents" className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="my-intern-certificate">
          <FileText size={14} aria-hidden="true" /> Your certificate is on Documents
        </Link>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── HR dashboard */

export function InternsEndingCard() {
  const { user } = useAuth()
  const allowed = user?.role === 'admin' || user?.role === 'manager'
  const q = useQuery({
    queryKey: ['internships', 'list', 'ending'],
    queryFn: () => api.get('/api/internships', { params: { status: 'open', ending_days: 30 } }).then((r) => r.data),
    enabled: allowed,
    retry: (n, e) => e?.response?.status !== 403 && n < 2,
  })
  if (!allowed || q.isLoading || q.isError) return null
  const items = q.data || []
  if (!items.length) return null

  return (
    <section className="card p-4 space-y-3" aria-labelledby="intern-ending-title" data-testid="intern-ending-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="intern-ending-title" className="section-title mb-0 flex items-center gap-2">
          <GraduationCap size={16} className="text-brand-600" aria-hidden="true" /> Interns Ending in 30 Days
        </h2>
        <Link to="/interns?tab=ending" className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="intern-ending-all">See All</Link>
      </div>
      <ul className="divide-y divide-slate-100">
        {items.slice(0, 5).map((it) => (
          <li key={it.id} className="py-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 min-w-0" data-testid={`intern-ending-${it.id}`}>
            <span className="min-w-0 flex items-center gap-1.5">
              <Link to={`/interns/${it.id}`} className="text-sm font-medium text-slate-900 hover:underline truncate" title={it.employee?.name}>{it.employee?.name}</Link>
              {it.track === 'apprentice' && <TrackChip track={it.track} />}
            </span>
            <span className={`text-xs ${it.end_date < todayIso() ? 'text-red-700' : 'text-slate-500'}`}>
              ends {fmtDay(it.end_date)} · {relDays(it.end_date)}
            </span>
          </li>
        ))}
      </ul>
      {items.length > 5 && <p className="text-xs text-slate-500">and {items.length - 5} more</p>}
    </section>
  )
}
