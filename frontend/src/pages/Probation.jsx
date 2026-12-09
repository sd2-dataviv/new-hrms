import { useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BadgeCheck, CalendarClock, AlertTriangle, Hourglass, CalendarPlus, Users, ArrowLeft, Loader2, CheckCircle2, Send, Undo2,
  FileText, Settings2, MessageSquare,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { CustomFieldInputs, customPayload, customValueText } from '../components/CustomFields'
import { fmtDay, fmtWhen, addDays, daysBetween, todayIso } from '../components/journeyCommon'
import {
  MyProbation, StartProbation, StatusChip, StatusText, DecisionChip, ReviewChip, NextStep, OUTCOME_LABEL, OUTCOME_DONE,
  relDays, reviewTitle, isLate, invalidateProbation, neverOnProbation, pill,
} from '../components/ProbationCard'

/* Phase 12: probation and confirmation.
 *   /probation                 HR: everyone on probation; a manager: their team (an employee: their own status)
 *   /probation/reviews/:id     a check-in (four ratings) or the decision (confirm / extend / not confirmed)
 *   /probation/employees/:id   one person: status, rules, the plan, decisions; HR approves or sends back
 * The server checks every rule again; these screens only help people get it right first time. */

const TABS = [
  ['ending', 'Ending Soon', CalendarClock],
  ['overdue', 'Overdue', AlertTriangle],
  ['decisions', 'Awaiting HR', Hourglass],
  ['extended', 'Extended', CalendarPlus],
  ['all', 'All', Users],
]
const EMPTY = {
  ending: ['Nothing Ending Soon', 'No probation ends in the next 30 days.'],
  overdue: ['Nothing Overdue', 'Nothing is late. Every check-in and decision is on time.'],
  decisions: ['Nothing Awaiting HR', 'No decision is waiting for HR.'],
  extended: ['No Extensions', 'No probation has been extended.'],
  all: ['No One on Probation', 'Nobody is on probation right now. New joiners show here once their probation starts.'],
}
const RATINGS = [['attendance', 'Attendance'], ['skill', 'Skill'], ['safety', 'Safety'], ['behaviour', 'Behaviour']]
const SCALE = [[1, 'Poor'], [2, 'Fair'], [3, 'Good'], [4, 'Very good'], [5, 'Excellent']]
const scaleWord = (n) => SCALE.find(([k]) => k === n)?.[1] || ''
const first = (name) => String(name || '').split(' ')[0] || 'them'

const lateText = (iso) => { const n = daysBetween(String(iso).slice(0, 10), todayIso()); return `${n} day${n === 1 ? '' : 's'} late` }

function BackLink({ to, children }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm text-slate-500 hover:text-slate-800">
      <ArrowLeft size={15} aria-hidden="true" /> {children}
    </Link>
  )
}

/* ─────────────────────────────────────────────────────────────── /probation */

function PersonCard({ it }) {
  const late = isLate(it.probation_end)
  return (
    <li className="card p-4 space-y-2 min-w-0" data-testid={`prob-row-${it.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <Link to={`/probation/employees/${it.id}`} className="text-sm font-semibold text-slate-900 hover:underline break-words" data-testid={`prob-row-open-${it.id}`}>
            {it.name}
          </Link>
          {it.employee_code && <span className="ms-1.5 text-xs text-slate-400 font-mono" dir="ltr">#{it.employee_code}</span>}
          <p className="text-xs text-slate-500 break-words">{[it.designation, it.department].filter(Boolean).join(' · ') || '—'}</p>
        </div>
        <div className="flex flex-wrap gap-1">
          {it.overdue > 0 && <span className={`${pill} bg-red-100 text-red-700`} data-testid={`prob-row-overdue-${it.id}`}>{it.overdue} overdue</span>}
          {it.awaiting_hr && <span className={`${pill} bg-amber-50 text-amber-800`} data-testid={`prob-row-hr-${it.id}`}>Waiting for HR</span>}
          {it.extended_days > 0 && <span className={`${pill} bg-violet-50 text-violet-700`}>extended {it.extended_days} days</span>}
        </div>
      </div>
      <p className={`text-sm ${late ? 'text-red-700' : 'text-slate-700'}`}>
        {it.probation_end ? <>Ends <b>{fmtDay(it.probation_end)}</b> <span className={late ? '' : 'text-slate-500'}>· {relDays(it.probation_end)}</span></>
          : <span className="text-slate-500">No end date</span>}
      </p>
      {it.next ? <NextStep next={it.next} testid={`prob-row-next-${it.id}`} />
        : <p className="text-xs text-slate-500">{it.awaiting_hr ? 'The decision is with HR.' : 'No step open.'}</p>}
    </li>
  )
}

function EmployeeOwnProbation() {
  return (
    <div className="space-y-5 max-w-2xl">
      <div>
        <h1 className="page-title flex items-center gap-2"><BadgeCheck size={22} className="text-brand-600" /> Probation</h1>
        <p className="text-sm text-slate-500 mt-0.5">Your manager and HR handle the reviews. Here is your own status.</p>
      </div>
      <MyProbation always />
    </div>
  )
}

export default function Probation() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const isStaff = isHR || user?.role === 'manager'
  const [params, setParams] = useSearchParams()
  const asked = params.get('tab')
  const tab = TABS.some(([k]) => k === asked) ? asked : 'ending'
  const q = useQuery({
    queryKey: ['probation', tab, 30],
    queryFn: () => api.get('/api/probation', { params: { view: tab, days: 30 } }).then((r) => r.data),
    enabled: isStaff,
    placeholderData: (prev) => prev,
  })
  if (!isStaff || q.error?.response?.status === 403) return <EmployeeOwnProbation />
  const counts = q.data?.counts || {}
  const items = q.data?.items || []
  const stale = q.isPlaceholderData

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title flex items-center gap-2"><BadgeCheck size={22} className="text-brand-600" /> Probation</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {isHR ? 'Everyone on probation: check-ins, the decision at the end, and what waits for you.'
              : 'Your team on probation: the check-ins and the decision are yours to fill in.'}
          </p>
        </div>
        {isHR && (
          <Link to="/organisation?tab=probation" className="btn-secondary min-h-11 sm:min-h-0" data-testid="prob-rules">
            <Settings2 size={15} aria-hidden="true" /> Probation Rules
          </Link>
        )}
      </div>
      <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist" aria-label="Probation">
        {TABS.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`prob-tab-${key}`} onClick={() => setParams({ tab: key })}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
            {counts[key] > 0 && (
              <span className={`min-w-[1.25rem] rounded-full px-1.5 py-0.5 text-center text-[11px] font-semibold leading-none ${key === 'overdue' ? 'bg-red-600 text-white' : key === 'decisions' ? 'bg-amber-700 text-white' : 'bg-slate-100 text-slate-600'}`}
                data-testid={`prob-count-${key}`}>{counts[key]}</span>
            )}
          </button>
        ))}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the probations" testId="prob-list-error" />
      ) : items.length === 0 && !stale ? (
        <div className="card">
          <EmptyState icon={BadgeCheck} title={EMPTY[tab][0]} text={EMPTY[tab][1]} testid="prob-empty"
            action={tab !== 'all' && counts.all > 0 ? (
              <button type="button" className="text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setParams({ tab: 'all' })}>
                See All {counts.all} on Probation
              </button>
            ) : null} />
        </div>
      ) : (
        <ul className={`grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 ${stale ? 'opacity-60' : ''}`} data-testid="prob-list" aria-busy={stale || undefined}>
          {items.map((it) => <PersonCard key={it.id} it={it} />)}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /probation/reviews/:id */

function AttendanceTiles({ a, testid = 'pr-attendance' }) {
  if (!a) return null
  const tiles = [
    ['Present', a.present, 'text-emerald-700'], ['Late', a.late, 'text-amber-700'], ['Half day', a.half_day, 'text-orange-700'],
    ['Absent', a.absent, 'text-red-700'], ['Leave', a.leave, 'text-sky-700'], ['Avg hours', a.avg_hours ?? '—', 'text-slate-900'],
  ]
  return (
    <div className="space-y-1.5" data-testid={testid}>
      <p className="text-xs text-slate-500">Attendance {a.from ? `${fmtDay(a.from)} – ${fmtDay(a.to)}` : ''}</p>
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
        {tiles.map(([label, v, tone]) => (
          <div key={label} className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1.5 text-center">
            <p className={`text-base font-semibold ${tone}`}>{v ?? 0}</p>
            <p className="text-[11px] text-slate-500">{label}</p>
          </div>
        ))}
      </div>
    </div>
  )
}

function RatingRow({ k, label, value, onChange, error }) {
  const refs = useRef([])
  const pick = (n) => { onChange(n); refs.current[n - 1]?.focus() }
  const onKey = (e, n) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); pick(n === 5 ? 1 : n + 1) }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); pick(n === 1 ? 5 : n - 1) }
  }
  const id = `pr-rate-${k}`
  return (
    <div className="space-y-1.5">
      <p id={`${id}-label`} className="text-sm font-medium text-slate-800">{label}</p>
      <div role="radiogroup" aria-labelledby={`${id}-label`} aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined} className="grid grid-cols-5 gap-1.5" data-testid={id}>
        {SCALE.map(([n, word]) => {
          const on = value === n
          return (
            <button key={n} ref={(el) => { refs.current[n - 1] = el }} type="button" role="radio" aria-checked={on} aria-label={`${n} ${word}`}
              tabIndex={on || (!value && n === 1) ? 0 : -1} onClick={() => onChange(n)} onKeyDown={(e) => onKey(e, n)}
              data-testid={`${id}-${n}`}
              className={`min-h-12 sm:min-h-10 rounded-lg border px-1 text-sm font-medium flex flex-col sm:flex-row items-center justify-center sm:gap-1 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 ${on ? 'border-brand-600 bg-brand-600 text-white' : error ? 'border-red-300 bg-white text-slate-700 hover:bg-slate-50' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
              <span className="text-base sm:text-sm">{n}</span>
              <span className="hidden sm:inline text-xs">{word}</span>
            </button>
          )
        })}
      </div>
      {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}
    </div>
  )
}

function RatingsReadOnly({ ratings, testid }) {
  if (!ratings) return null
  return (
    <dl className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid={testid}>
      {RATINGS.map(([k, label]) => (
        <div key={k} className="rounded-lg border border-slate-200 px-2 py-1.5">
          <dt className="text-[11px] text-slate-500">{label}</dt>
          <dd className="text-sm font-semibold text-slate-900">{ratings[k] ?? '—'}<span className="font-normal text-slate-500">{ratings[k] ? ` · ${scaleWord(ratings[k])}` : ''}</span></dd>
        </div>
      ))}
    </dl>
  )
}

function useQuestions() {
  return useQuery({
    queryKey: ['custom-fields', 'probation_review'],
    queryFn: () => api.get('/api/custom-fields', { params: { entity: 'probation_review' } }).then((r) => r.data),
    select: (rows) => [...(rows || [])].filter((f) => f.is_active !== false).sort((a, b) => (a.sort ?? 0) - (b.sort ?? 0) || a.id - b.id),
    staleTime: 60_000,
    retry: 1,
  })
}

function AnswersReadOnly({ answers }) {
  const qs = useQuestions()
  const entries = Object.entries(answers || {}).filter(([, v]) => v !== null && v !== '')
  if (!entries.length) return null
  const byKey = Object.fromEntries((qs.data || []).map((f) => [f.key, f]))
  return (
    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 text-sm">
      {entries.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs text-slate-500">{byKey[k]?.label || k.replace(/_/g, ' ')}</dt>
          <dd className="text-slate-800 break-words">{customValueText(byKey[k], v) ?? String(v)}</dd>
        </div>
      ))}
    </dl>
  )
}

function CheckinForm({ r }) {
  const qc = useQueryClient()
  const qs = useQuestions()
  const questions = qs.data || []
  const [ratings, setRatings] = useState({})
  const [comment, setComment] = useState('')
  const [answers, setAnswers] = useState({})
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.post(`/api/probation/reviews/${r.id}/submit`, body).then((x) => x.data),
    onSuccess: (d) => {
      qc.setQueryData(['probation-review', String(r.id)], d)
      invalidateProbation(qc)
      toast.success(`${reviewTitle(r)} saved`)
    },
    onError: (e) => {
      const r = splitErrors(e, (k) => k === 'comment' || k === 'ratings' || k.startsWith('ratings.') || k.startsWith('custom.'), 'Could not save the check-in')
      setErrors({ ...r.fields, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    // CheckinIn: comment up to 1000; every rating 1 to 5
    const errs = checkForm({ comment }, { comment: { max: 1000, label: 'Comment' } })
    for (const [k, label] of RATINGS) if (!ratings[k]) errs[`ratings.${k}`] = `Rate ${label.toLowerCase()} from 1 to 5`
    for (const f of questions) {
      const v = answers[f.key]
      if (f.required && (v === undefined || v === null || v === '')) errs[`custom.${f.key}`] = `${f.label} is required`
    }
    setErrors(errs)
    if (Object.keys(errs).length) {
      const firstKey = RATINGS.find(([k]) => errs[`ratings.${k}`])?.[0]
      if (firstKey) document.querySelector(`[data-testid="pr-rate-${firstKey}"] [tabindex="0"]`)?.focus()
      else focusFirstError()
      return
    }
    save.mutate({ ratings, comment: comment.trim() || null, ...(questions.length ? { answers: customPayload(questions, answers) } : {}) })
  }
  const setRating = (k) => (n) => { setRatings((x) => ({ ...x, [k]: n })); setErrors((x) => ({ ...x, [`ratings.${k}`]: undefined, form: undefined })) }

  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="pr-checkin-form">
      <h2 className="section-title mb-0">How is {first(r.employee?.name)} doing?</h2>
      <p className="text-xs text-slate-500">1 Poor · 2 Fair · 3 Good · 4 Very good · 5 Excellent</p>
      {RATINGS.map(([k, label]) => (
        <RatingRow key={k} k={k} label={label} value={ratings[k]} onChange={setRating(k)} error={errors[`ratings.${k}`] || (k === 'attendance' && errors.ratings)} />
      ))}
      {questions.length > 0 && (
        <CustomFieldInputs fields={questions} values={answers} idPrefix="pr-q" errors={errors}
          onChange={(v) => { setAnswers(v); setErrors((x) => ({ ...x, form: undefined })) }} />
      )}
      <div>
        <label htmlFor="pr-comment" className="label">Comment <span className="font-normal text-slate-400">(optional)</span></label>
        <textarea id="pr-comment" rows={3} maxLength={1000} className="input" value={comment} data-testid="pr-comment"
          placeholder="What went well, what to work on"
          onChange={(e) => { setComment(e.target.value); setErrors((x) => ({ ...x, comment: undefined, form: undefined })) }}
          aria-invalid={errors.comment ? true : undefined} aria-describedby={errors.comment ? 'pr-comment-error' : 'pr-comment-count'} />
        <p id="pr-comment-count" className="text-[11px] text-slate-400 text-end">{comment.length}/1000</p>
        {errors.comment && <p id="pr-comment-error" className="field-error" role="alert">{errors.comment}</p>}
      </div>
      <FormError text={errors.form} testid="pr-form-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="pr-submit">
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Submit the Check-in'}
        </button>
      </div>
    </form>
  )
}

function CheckinSummary({ c, compact = false }) {
  return (
    <div className={compact ? 'rounded-lg border border-slate-200 p-3 space-y-2' : 'card p-4 space-y-3'} data-testid={`pr-checkin-${c.id}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-slate-900">{reviewTitle(c)}</p>
        <span className="text-xs text-slate-500">{c.submitted_at ? `Done ${fmtWhen(c.submitted_at)}` : `Due ${fmtDay(c.due_date)}`}</span>
      </div>
      <RatingsReadOnly ratings={c.ratings} testid={`pr-ratings-${c.id}`} />
      <AnswersReadOnly answers={c.answers} />
      {c.comment ? <p className="text-sm text-slate-700 whitespace-pre-line break-words flex gap-1.5"><MessageSquare size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" />{c.comment}</p>
        : <p className="text-xs text-slate-400">No comment.</p>}
      {compact && c.attendance && (
        <p className="text-xs text-slate-500">
          Attendance: {c.attendance.present ?? 0} present · {c.attendance.late ?? 0} late · {c.attendance.half_day ?? 0} half · {c.attendance.absent ?? 0} absent · {c.attendance.leave ?? 0} leave{c.attendance.avg_hours != null ? ` · ${c.attendance.avg_hours} h a day` : ''}
        </p>
      )}
      {!compact && <AttendanceTiles a={c.attendance} />}
    </div>
  )
}

function RecommendForm({ r, isHR, onDone }) {
  const qc = useQueryClient()
  const left = Number(r.extension_left || 0)
  const [outcome, setOutcome] = useState('')
  const [days, setDays] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.post(`/api/probation/reviews/${r.id}/recommend`, body).then((x) => x.data),
    onSuccess: (d) => {
      invalidateProbation(qc)
      toast.success(d.status === 'approved' ? `${OUTCOME_DONE[d.outcome]}: done` : 'Sent to HR')
      onDone(d)
    },
    onError: (e) => {
      const r = splitErrors(e, ['outcome', 'extend_days', 'reason'], 'Could not send the decision')
      setErrors({ ...r.fields, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const clear = (k) => setErrors((x) => ({ ...x, [k]: undefined, form: undefined }))
  const n = Number(days)
  const end = r.employee?.probation_end
  const submit = (e) => {
    e.preventDefault()
    // services/probation.py recommend: extend 1..room days; a reason of 5+ for extend / not confirmed; up to 1000
    const why = outcome === 'extend' || outcome === 'not_confirmed'
    const errs = checkForm({ outcome, extend_days: days, reason }, {
      outcome: { required: true, requiredText: 'Choose confirm, extend or not confirmed.' },
      ...(outcome === 'extend' ? { extend_days: { required: true, requiredText: `A whole number of days, 1 to ${left}.`, number: true, integer: true, minNum: 1, maxNum: left } } : {}),
      reason: { required: why, requiredText: 'Say why (at least a few words).', min: why ? 5 : undefined, max: 1000 },
    })
    if (errs.extend_days) errs.extend_days = `A whole number of days, 1 to ${left}.`
    if (errs.reason && why && reason.trim().length < 5) errs.reason = 'Say why (at least a few words).'
    setErrors(errs)
    if (Object.keys(errs).length) {
      if (errs.outcome) document.getElementById('pr-outcome-confirm')?.focus()
      else focusFirstError()
      return
    }
    save.mutate({ outcome, reason: reason.trim() || null, ...(outcome === 'extend' ? { extend_days: n } : {}) })
  }
  const choices = [
    ['confirm', 'Confirm', `${first(r.employee?.name)} becomes a confirmed employee.`],
    ['extend', 'Extend', left > 0 ? `More time to improve, up to ${left} days.` : 'Not possible: the longest extension in the rules is used up.'],
    ['not_confirmed', 'Not confirmed', 'The probation ends and the notice period starts.'],
  ]
  const what = outcome === 'confirm' ? `${r.employee?.name} is confirmed.`
    : outcome === 'extend' ? (Number.isInteger(n) && n >= 1 && end ? `The probation is extended by ${n} days, to ${fmtDay(addDays(end, n))}.` : 'The probation is extended.')
      : outcome === 'not_confirmed' ? `${r.employee?.name} is not confirmed and the notice period starts.` : ''

  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="pr-recommend-form">
      <h2 className="section-title mb-0">{isHR ? 'Your Decision' : 'Your Recommendation'}</h2>
      <fieldset aria-describedby={errors.outcome ? 'pr-outcome-error' : undefined}>
        <legend className="label label-req">Outcome</legend>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {choices.map(([k, label, help]) => {
            const disabled = k === 'extend' && left <= 0
            const on = outcome === k
            return (
              <label key={k} htmlFor={`pr-outcome-${k}`}
                className={`rounded-lg border p-3 flex items-start gap-2 min-h-11 ${disabled ? 'opacity-60 cursor-not-allowed bg-slate-50' : 'cursor-pointer hover:bg-slate-50'} ${on ? 'border-brand-600 ring-1 ring-brand-600 bg-brand-50/50' : errors.outcome ? 'border-red-300' : 'border-slate-300'}`}>
                <input id={`pr-outcome-${k}`} type="radio" name="pr-outcome" value={k} checked={on} disabled={disabled} className="mt-0.5"
                  onChange={() => { setOutcome(k); clear('outcome') }} data-testid={`pr-outcome-${k}`} />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-slate-900">{label}</span>
                  <span className="block text-xs text-slate-500">{help}</span>
                </span>
              </label>
            )
          })}
        </div>
        {errors.outcome && <p id="pr-outcome-error" className="field-error" role="alert">{errors.outcome}</p>}
      </fieldset>
      {outcome === 'extend' && (
        <div className="max-w-xs">
          <label htmlFor="pr-extend-days" className="label label-req">Extend by (days)</label>
          <input id="pr-extend-days" type="number" inputMode="numeric" min={1} max={left} step={1} className="input min-h-11 sm:min-h-0" value={days}
            onChange={(e) => { setDays(e.target.value); clear('extend_days') }} data-testid="pr-extend-days"
            aria-invalid={errors.extend_days ? true : undefined} aria-describedby={errors.extend_days ? 'pr-extend-days-error' : 'pr-extend-days-hint'} />
          <p id="pr-extend-days-hint" className="text-xs text-slate-500 mt-1">Up to {left} days.</p>
          {errors.extend_days && <p id="pr-extend-days-error" className="field-error" role="alert">{errors.extend_days}</p>}
        </div>
      )}
      <div>
        <label htmlFor="pr-reason" className={`label ${outcome === 'extend' || outcome === 'not_confirmed' ? 'label-req' : ''}`}>
          Why? {outcome === 'confirm' || !outcome ? <span className="font-normal text-slate-400">(optional for confirm)</span> : null}
        </label>
        <textarea id="pr-reason" rows={3} maxLength={1000} className="input" value={reason} data-testid="pr-reason"
          placeholder={outcome === 'extend' ? 'e.g. Safety training not finished yet' : outcome === 'not_confirmed' ? 'e.g. Late on most days despite two warnings' : ''}
          onChange={(e) => { setReason(e.target.value); clear('reason') }}
          aria-invalid={errors.reason ? true : undefined} aria-describedby={errors.reason ? 'pr-reason-error' : undefined} />
        {errors.reason && <p id="pr-reason-error" className="field-error" role="alert">{errors.reason}</p>}
      </div>
      {outcome && (
        <p className="rounded-lg border border-brand-200 bg-brand-50 px-3 py-2 text-sm text-brand-900" data-testid="pr-what-happens">
          {what} {isHR ? 'This takes effect now.' : 'HR approves it next.'}
        </p>
      )}
      <FormError text={errors.form} testid="pr-form-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="pr-recommend-submit">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
          {save.isPending ? 'Sending…' : isHR ? 'Decide' : 'Send to HR'}
        </button>
      </div>
    </form>
  )
}

function DecisionLine({ d }) {
  return (
    <span>
      <b>{d.status === 'approved' ? OUTCOME_DONE[d.outcome] : OUTCOME_LABEL[d.outcome]}</b>
      {d.outcome === 'extend' && d.extend_days ? ` by ${d.extend_days} days${d.new_end ? `, to ${fmtDay(d.new_end)}` : ''}` : ''}
    </span>
  )
}

function DecisionDone({ r, sent }) {
  const person = useQuery({
    queryKey: ['probation-person', String(r.employee.id)],
    queryFn: () => api.get(`/api/probation/employees/${r.employee.id}`).then((x) => x.data),
  })
  const list = person.data?.decisions || []
  const d = sent || [...list].reverse().find((x) => x.status !== 'sent_back')
  return (
    <div className="card p-4 space-y-2" data-testid="pr-decision-done">
      <h2 className="section-title mb-0 flex items-center gap-2"><CheckCircle2 size={16} className="text-emerald-600" aria-hidden="true" />
        {d?.status === 'pending_hr' ? 'Sent to HR' : 'Decided'}
      </h2>
      {person.isLoading && !d && <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p>}
      {d ? (
        <>
          <p className="text-sm text-slate-700 flex flex-wrap items-center gap-2" data-testid="pr-decision-outcome">
            <DecisionLine d={d} /> <DecisionChip status={d.status} />
          </p>
          {d.reason && <p className="text-sm text-slate-600 break-words">Why: {d.reason}</p>}
          {d.status === 'pending_hr' && <p className="text-xs text-slate-500">HR approves it or sends it back to you with a note.</p>}
          {d.status === 'approved' && d.document_id && (
            <Link to="/documents" className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline">
              <FileText size={14} aria-hidden="true" /> The letter is on Documents
            </Link>
          )}
        </>
      ) : !person.isLoading && <p className="text-sm text-slate-500">This decision has been made.</p>}
      <Link to={`/probation/employees/${r.employee.id}`} className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline">
        Open {first(r.employee.name)}&apos;s Probation
      </Link>
    </div>
  )
}

export function ProbationReview() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [sent, setSent] = useState(null)
  const q = useQuery({
    queryKey: ['probation-review', String(id)],
    queryFn: () => api.get(`/api/probation/reviews/${id}`).then((r) => r.data),
    retry: (n, e) => ![403, 404].includes(e?.response?.status) && n < 2,
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-4">
        <BackLink to="/probation">Probation</BackLink>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching}
          fallback={[403, 404].includes(q.error?.response?.status) ? 'This review was not found, or it is not yours to see.' : 'Could not load the review'} testId="pr-error" />
      </div>
    )
  }
  const r = q.data
  const e = r.employee || {}
  const open = r.status === 'open' && !sent
  const checkins = r.checkins || []

  return (
    <div className="space-y-5 max-w-3xl">
      <BackLink to={e.id ? `/probation/employees/${e.id}` : '/probation'}>{e.name ? `${first(e.name)}'s probation` : 'Probation'}</BackLink>
      <div>
        <h1 className="page-title" data-testid="pr-title">{r.kind === 'checkin' ? `Check-in Day ${r.day_no}` : 'Probation Decision'}</h1>
        <p className="text-sm text-slate-700 mt-0.5 break-words">
          <b>{e.name}</b>{e.employee_code && <span className="ms-1 text-slate-400 font-mono" dir="ltr">#{e.employee_code}</span>}
          {e.designation && <span className="text-slate-500"> · {e.designation}</span>}
        </p>
        <p className="text-sm mt-1 flex flex-wrap gap-x-3 gap-y-0.5">
          <span className={r.overdue ? 'text-red-700 font-medium' : 'text-slate-600'} data-testid="pr-due">
            Due {fmtDay(r.due_date)}{r.overdue ? ` · ${lateText(r.due_date)}` : r.status === 'open' ? ` · ${relDays(r.due_date)}` : ''}
          </span>
          {e.probation_end && <span className="text-slate-500">Probation ends {fmtDay(e.probation_end)}</span>}
          <ReviewChip review={r} testid="pr-status" />
        </p>
      </div>
      {r.note && open && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900 flex gap-2" role="note" data-testid="pr-sent-back">
          <Undo2 size={16} className="shrink-0 mt-0.5" aria-hidden="true" /> <span className="break-words">HR sent this back: {r.note}</span>
        </div>
      )}
      {r.status === 'cancelled' && <p className="card p-4 text-sm text-slate-600">This step was cancelled. Nothing to fill in.</p>}

      {r.kind === 'checkin' ? (
        r.status === 'open' ? (
          <>
            <div className="card p-4"><AttendanceTiles a={r.attendance} /></div>
            <CheckinForm r={r} />
          </>
        ) : r.status === 'submitted' && <CheckinSummary c={r} />
      ) : (
        <>
          <section className="card p-4 space-y-3" aria-labelledby="pr-checkins-title" data-testid="pr-checkins">
            <h2 id="pr-checkins-title" className="section-title mb-0">Check-ins So Far</h2>
            {checkins.length ? checkins.map((c) => <CheckinSummary key={c.id} c={c} compact />)
              : <EmptyState compact icon={MessageSquare} title="No Check-ins" text="No check-in was filled in." testid="pr-no-checkins" />}
            {r.attendance && <AttendanceTiles a={r.attendance} testid="pr-decision-attendance" />}
          </section>
          {open && <RecommendForm r={r} isHR={isHR} onDone={setSent} />}
          {(r.status === 'submitted' || sent) && <DecisionDone r={r} sent={sent} />}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /probation/employees/:id */

function PendingBox({ d, isHR }) {
  const qc = useQueryClient()
  const [mode, setMode] = useState(null)   // 'approve' | 'back'
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const act = useMutation({
    mutationFn: ({ path, body }) => api.post(`/api/probation/decisions/${d.id}/${path}`, body).then((r) => r.data),
    onSuccess: (x, v) => {
      invalidateProbation(qc)
      toast.success(v.path === 'approve' ? `${OUTCOME_DONE[x.outcome]}: done` : 'Sent back to the manager')
      setMode(null); setNote(''); setErr('')
    },
    onError: (e) => {
      const text = errorText(e, mode === 'approve' ? 'Could not approve the decision' : 'Could not send it back')
      setErr(fieldErrors(e).note || text)
      toast.error(text)
      focusFirstError()
    },
  })
  const go = (e) => {
    e.preventDefault()
    // NoteIn: up to 500; sending back needs 3+ characters
    const back = mode === 'back'
    const m = checkForm({ note }, { note: { required: back, requiredText: 'Say what to change (a few words).', min: back ? 3 : undefined, max: 500 } }).note
    if (m) { setErr(back && note.trim().length < 3 ? 'Say what to change (a few words).' : m); focusFirstError(); return }
    act.mutate({ path: mode === 'approve' ? 'approve' : 'reject', body: { note: note.trim() || null } })
  }
  return (
    <section className="card p-4 space-y-3 border-amber-200" aria-labelledby="pp-pending-title" data-testid="pp-pending">
      <h2 id="pp-pending-title" className="section-title mb-0 flex items-center gap-2"><Hourglass size={16} className="text-amber-600" aria-hidden="true" /> Waiting for HR</h2>
      <p className="text-sm text-slate-700"><DecisionLine d={d} /> · recommended by {d.recommended_by || 'the manager'}{d.recommended_at ? ` on ${fmtDay(d.recommended_at)}` : ''}</p>
      {d.reason && <p className="text-sm text-slate-600 break-words">Why: {d.reason}</p>}
      {!isHR ? <p className="text-xs text-slate-500">HR approves it or sends it back to you with a note.</p> : mode ? (
        <form onSubmit={go} noValidate className={`rounded-lg border p-3 space-y-2 ${mode === 'approve' ? 'border-brand-200 bg-brand-50' : 'border-slate-200 bg-slate-50'}`}
          data-testid={mode === 'approve' ? 'pp-approve-form' : 'pp-sendback-form'}>
          <label htmlFor="pp-note" className={`label ${mode === 'back' ? 'label-req' : ''}`}>
            {mode === 'approve' ? <>Note <span className="font-normal text-slate-400">(optional)</span></> : 'What should the manager change?'}
          </label>
          <textarea id="pp-note" rows={2} maxLength={500} className="input" value={note} data-testid="pp-note"
            onChange={(e) => { setNote(e.target.value); setErr('') }}
            {...invalidProps('pp-note', err)} />
          {err && <p id="pp-note-error" className="field-error" role="alert">{err}</p>}
          <p className="text-xs text-slate-600">
            {mode === 'approve' ? 'This takes effect now and the letter is made.' : 'The decision opens again for the manager, with your note.'}
          </p>
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setMode(null); setErr('') }}>Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={act.isPending}
              data-testid={mode === 'approve' ? 'pp-approve-confirm' : 'pp-sendback-confirm'}>
              {act.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {act.isPending ? 'Saving…' : mode === 'approve' ? 'Yes, Approve' : 'Send Back'}
            </button>
          </div>
        </form>
      ) : (
        <div className="flex flex-col sm:flex-row gap-2">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => { setNote(''); setErr(''); setMode('approve') }} data-testid="pp-approve">
            <CheckCircle2 size={15} aria-hidden="true" /> Approve
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setNote(''); setErr(''); setMode('back') }} data-testid="pp-sendback">
            <Undo2 size={15} aria-hidden="true" /> Send Back
          </button>
        </div>
      )}
    </section>
  )
}

const yesNo = (v) => (v ? 'Yes' : 'No')

function PolicyNumbers({ p }) {
  if (!p) return null
  const rows = [
    ['Length', `${p.length_days} days`],
    ['Check-ins', p.checkin_days?.length ? `day ${p.checkin_days.join(', ')}` : 'none'],
    ['Longest extension', `${p.max_extension_days} days`],
    ['Notice if not confirmed', `${p.notice_days} days`],
    ['Decision due', `${p.decision_lead_days} days before the end`],
    ['Earned leave only after confirmation', yesNo(p.leave_after_confirmation)],
    ['Loans only after confirmation', yesNo(p.loans_after_confirmation)],
  ]
  return (
    <section className="card p-4 space-y-3" aria-labelledby="pp-policy-title" data-testid="pp-policy">
      <h2 id="pp-policy-title" className="section-title mb-0">Probation Rules</h2>
      <p className="text-xs text-slate-500 -mt-2">From the company&apos;s rules (Organisation → Probation).</p>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3 border-b border-slate-50 pb-1">
            <dt className="text-slate-500 min-w-0">{k}</dt><dd className="font-medium text-slate-900 text-end">{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Timeline({ reviews }) {
  return (
    <section className="card p-4 space-y-3" aria-labelledby="pp-plan-title" data-testid="pp-timeline">
      <h2 id="pp-plan-title" className="section-title mb-0">The Plan</h2>
      {!reviews?.length ? <EmptyState compact icon={CalendarClock} title="Nothing Planned" text="No check-ins or decision planned." /> : (
        <ol className="relative border-s border-slate-200 ms-2 space-y-3">
          {reviews.map((r) => (
            <li key={r.id} className="ps-4 relative" data-testid={`pp-review-${r.id}`}>
              <span className={`absolute -start-[5px] top-1.5 h-2.5 w-2.5 rounded-full ${r.status === 'submitted' ? 'bg-emerald-500' : r.overdue ? 'bg-red-500' : r.status === 'cancelled' ? 'bg-slate-300' : 'bg-sky-500'}`} aria-hidden="true" />
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-sm font-medium text-slate-900">{reviewTitle(r)}</span>
                <ReviewChip review={r} />
                <span className={`text-xs ${r.overdue ? 'text-red-700' : 'text-slate-500'}`}>
                  {r.submitted_at ? `done ${fmtWhen(r.submitted_at)}` : `due ${fmtDay(r.due_date)}${r.overdue ? ` · ${lateText(r.due_date)}` : ''}`}
                </span>
                {r.status !== 'cancelled' && (
                  <Link to={`/probation/reviews/${r.id}`} className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline"
                    data-testid={`pp-review-open-${r.id}`}>{r.status === 'open' ? 'Fill In' : 'View'}</Link>
                )}
              </div>
              {r.note && r.status === 'open' && <p className="text-xs text-amber-800 break-words">HR sent this back: {r.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function DecisionHistory({ decisions }) {
  return (
    <section className="card p-4 space-y-3" aria-labelledby="pp-dec-title" data-testid="pp-decisions">
      <h2 id="pp-dec-title" className="section-title mb-0">Decisions</h2>
      {!decisions?.length ? <EmptyState compact icon={Hourglass} title="No Decision Yet" text="The decision shows here once it is made." /> : (
        <ul className="divide-y divide-slate-100">
          {[...decisions].reverse().map((d) => (
            <li key={d.id} className="py-2.5 space-y-1 text-sm" data-testid={`pp-decision-${d.id}`}>
              <p className="flex flex-wrap items-center gap-2 text-slate-800"><DecisionLine d={d} /> <DecisionChip status={d.status} /></p>
              <p className="text-xs text-slate-500">
                {d.recommended_by ? `Recommended by ${d.recommended_by}${d.recommended_at ? ` on ${fmtDay(d.recommended_at)}` : ''}` : ''}
                {d.decided_by ? `${d.recommended_by ? ' · ' : ''}${d.status === 'sent_back' ? 'sent back' : 'decided'} by ${d.decided_by}${d.decided_at ? ` on ${fmtDay(d.decided_at)}` : ''}` : ''}
              </p>
              {d.reason && <p className="text-slate-600 break-words">Why: {d.reason}</p>}
              {d.hr_note && <p className="text-slate-600 break-words">HR note: {d.hr_note}</p>}
              {d.document_id && (
                <Link to="/documents" className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid={`pp-letter-${d.id}`}>
                  <FileText size={14} aria-hidden="true" /> Letter on Documents
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function ProbationPerson() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const q = useQuery({
    queryKey: ['probation-person', String(id)],
    queryFn: () => api.get(`/api/probation/employees/${id}`).then((r) => r.data),
    retry: (n, e) => ![403, 404].includes(e?.response?.status) && n < 2,
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-4">
        <BackLink to="/probation">Probation</BackLink>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching}
          fallback={q.error?.response?.status === 404 ? 'This person was not found, or is not in your team.' : 'Could not load the probation'} testId="pp-error" />
      </div>
    )
  }
  const p = q.data
  if (!p.policy) return <EmployeeOwnProbation />          // the person themselves: outcomes only
  const nextReview = (p.reviews || []).filter((r) => r.status === 'open').sort((a, b) => a.due_date.localeCompare(b.due_date))[0]

  return (
    <div className="space-y-5 max-w-4xl">
      <BackLink to="/probation">Probation</BackLink>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title break-words" data-testid="pp-name">{p.name}</h1>
          <p className="text-sm text-slate-500 mt-0.5">{p.joined ? `Joined ${fmtDay(p.joined)}` : ''}</p>
        </div>
        <Link to={`/employees/${p.employee_id}`} className="btn-secondary min-h-11 sm:min-h-0" data-testid="pp-employee">Employee Page</Link>
      </div>
      <section className="card p-4 space-y-3" data-testid="pp-status">
        <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
          {!neverOnProbation(p) && <StatusChip status={p.status} testid="pp-status-chip" />}
          <StatusText p={p} />
        </div>
        {!p.pending && nextReview && <NextStep next={nextReview} testid="pp-next" />}
        {isHR && neverOnProbation(p) && <StartProbation employeeId={p.employee_id} name={p.name} />}
      </section>
      {p.pending && <PendingBox d={p.pending} isHR={isHR} />}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Timeline reviews={p.reviews} />
        <DecisionHistory decisions={p.decisions} />
      </div>
      <PolicyNumbers p={p.policy} />
    </div>
  )
}
