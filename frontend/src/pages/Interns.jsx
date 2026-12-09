import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  GraduationCap, CalendarClock, Hammer, Archive, Users, ArrowLeft, Loader2, CheckCircle2, Send, Plus, Pencil, Award,
  XCircle, Briefcase, FileText, AlertTriangle, MessageSquare, Settings2, History,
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
import { fmtDay, fmtWhen, todayIso, addDays } from '../components/journeyCommon'
import { ReviewChip, relDays } from '../components/ProbationCard'
import {
  OPEN, isOpen, TrackChip, InternStatusChip, GoalChip, GOAL_OUTCOMES, reviewKind, first, stipendText, money, EndLine, NextReview,
  invalidateInterns, StartInternship, useActivePeople, MentorSelect, parseStipend, useInternshipsAll, MyInternship,
  endDateRule, STIPEND_RULE, STIPEND_MAX,
} from '../components/InternshipCard'

/* Internships and apprenticeships.
 *   /interns        HR: everyone; a manager or mentor: theirs (an intern sees their own)
 *   /interns/:id    one internship: summary, goals, reviews (?review=ID opens one), HR actions, history
 * The server checks every rule again; these screens only help people get it right first time. */

const TABS = [
  ['open', 'Open', Users],
  ['ending', 'Ending Soon', CalendarClock],
  ['apprentices', 'Apprentices', Hammer],
  ['ended', 'Ended', Archive],
]
const TAB_PARAMS = {
  open: { status: 'open' },
  ending: { status: 'open', ending_days: 30 },
  apprentices: { status: 'open', track: 'apprentice' },
  ended: { status: 'ended' },
}
const EMPTY = {
  open: ['No Interns Yet', 'No internship or apprenticeship is running.'],
  ending: ['Nothing Ending Soon', 'No internship ends in the next 30 days.'],
  apprentices: ['No Apprentices', 'No apprentice right now.'],
  ended: ['Nothing Ended Yet', 'No internship has ended yet.'],
}
const RATINGS = [['learning', 'Learning'], ['quality', 'Quality of work'], ['attitude', 'Attitude'], ['attendance', 'Attendance']]
const SCALE = [[1, 'Poor'], [2, 'Fair'], [3, 'Good'], [4, 'Very good'], [5, 'Excellent']]
const scaleWord = (n) => SCALE.find(([k]) => k === n)?.[1] || ''
const EMPLOYMENT = [['full_time', 'Full time'], ['part_time', 'Part time'], ['contract', 'Contract']]

function BackLink({ to, children }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm text-slate-500 hover:text-slate-800">
      <ArrowLeft size={15} aria-hidden="true" /> {children}
    </Link>
  )
}

/* ─────────────────────────────────────────────────────────────── /interns */

function InternRow({ it }) {
  const e = it.employee || {}
  return (
    <li className="card p-4 space-y-2 min-w-0" data-testid={`intern-row-${it.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <Link to={`/interns/${it.id}`} className="text-sm font-semibold text-slate-900 hover:underline break-words" data-testid={`intern-row-open-${it.id}`}>
            {e.name}
          </Link>
          {e.employee_code && <span className="ms-1.5 text-xs text-slate-400 font-mono" dir="ltr">#{e.employee_code}</span>}
          <p className="text-xs text-slate-500 break-words">{[e.designation, e.department].filter(Boolean).join(' · ') || '—'}</p>
        </div>
        <div className="flex flex-wrap gap-1">
          <TrackChip track={it.track} testid={`intern-row-track-${it.id}`} />
          {it.status !== 'active' && <InternStatusChip status={it.status} />}
        </div>
      </div>
      <EndLine it={it} testid={`intern-row-end-${it.id}`} />
      <p className="text-sm text-slate-600 break-words">
        Mentor: {it.mentor ? <span className="text-slate-800">{it.mentor.name}</span> : <span className="text-amber-700">none yet</span>}
        <span className="text-slate-400"> · </span>
        <span data-testid={`intern-row-stipend-${it.id}`}>{it.stipend ? stipendText(it.stipend) : 'Unpaid'}</span>
      </p>
      {isOpen(it) && (it.next_review ? <NextReview it={it} review={it.next_review} testid={`intern-row-next-${it.id}`} />
        : <p className="text-xs text-slate-500">No review open.</p>)}
      {it.warning && (
        <p className="text-xs text-amber-800 flex items-start gap-1.5" data-testid={`intern-row-warning-${it.id}`}>
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {it.warning}
        </p>
      )}
    </li>
  )
}

function OwnInternshipPage() {
  return (
    <div className="space-y-5 max-w-2xl">
      <div>
        <h1 className="page-title flex items-center gap-2"><GraduationCap size={22} className="text-brand-600" /> Internship</h1>
        <p className="text-sm text-slate-500 mt-0.5">Your mentor and HR handle the reviews. Here is your own internship.</p>
      </div>
      <MyInternship always />
    </div>
  )
}

function counted(rows) {
  const today = todayIso()
  const lim = addDays(today, 30)
  const open = rows.filter(isOpen)
  return {
    open: open.length,
    ending: open.filter((it) => it.end_date && it.end_date <= lim).length,
    apprentices: open.filter((it) => it.track === 'apprentice').length,
    ended: rows.length - open.length,
  }
}

export default function Interns() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const [starting, setStarting] = useState(false)
  const asked = params.get('tab')
  const tab = TABS.some(([k]) => k === asked) ? asked : 'open'
  // An employee sees the list only as a mentor: ask first instead of taking a 403
  const plain = user?.role === 'employee'
  const access = useQuery({
    queryKey: ['internships', 'can-list'],
    queryFn: () => api.get('/api/internships/me/can-list').then((r) => r.data),
    enabled: plain,
    staleTime: 60_000,
    retry: false,
  })
  const listOk = !plain || access.data?.list === true || access.isError
  const q = useQuery({
    queryKey: ['internships', 'list', tab],
    queryFn: () => api.get('/api/internships', { params: TAB_PARAMS[tab] }).then((r) => r.data),
    placeholderData: (prev) => prev,
    retry: (n, e) => e?.response?.status !== 403 && n < 2,
    enabled: listOk,
  })
  const all = useInternshipsAll(q.isSuccess)
  if (plain && access.isLoading) return <LoadingSpinner />
  if (access.data?.list === false || q.error?.response?.status === 403) return <OwnInternshipPage />
  const counts = all.data ? counted(all.data) : {}
  const items = q.data || []
  const stale = q.isPlaceholderData

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title flex items-center gap-2"><GraduationCap size={22} className="text-brand-600" /> Interns &amp; Apprentices</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {isHR ? 'Everyone on an internship or apprenticeship: dates, mentors, reviews and the certificate.'
              : 'The interns you mentor or manage: the reviews are yours to fill in.'}
          </p>
        </div>
        {isHR && (
          <div className="flex flex-wrap gap-2">
            <Link to="/organisation?tab=internships" className="btn-secondary min-h-11 sm:min-h-0" data-testid="intern-rules">
              <Settings2 size={15} aria-hidden="true" /> Rules
            </Link>
            {!starting && (
              <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setStarting(true)} data-testid="intern-start">
                <Plus size={15} aria-hidden="true" /> Start an Internship
              </button>
            )}
          </div>
        )}
      </div>
      {isHR && starting && <StartInternship idPrefix="is" onDone={() => setStarting(false)} onCancel={() => setStarting(false)} />}
      <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist" aria-label="Interns">
        {TABS.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`intern-tab-${key}`} onClick={() => setParams({ tab: key })}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
            {counts[key] > 0 && (
              <span className={`min-w-[1.25rem] rounded-full px-1.5 py-0.5 text-center text-[11px] font-semibold leading-none ${key === 'ending' ? 'bg-amber-700 text-white' : 'bg-slate-100 text-slate-600'}`}
                data-testid={`intern-count-${key}`}>{counts[key]}</span>
            )}
          </button>
        ))}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the internships" testId="intern-list-error" />
      ) : items.length === 0 && !stale ? (
        <div className="card">
          <EmptyState icon={GraduationCap} title={EMPTY[tab][0]} text={EMPTY[tab][1]} testid="intern-empty"
            action={isHR && tab === 'open' && !starting ? (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setStarting(true)}>
                <Plus size={15} aria-hidden="true" /> Start an Internship
              </button>
            ) : null} />
        </div>
      ) : (
        <ul className={`grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 ${stale ? 'opacity-60' : ''}`} data-testid="intern-list" aria-busy={stale || undefined}>
          {items.map((it) => <InternRow key={it.id} it={it} />)}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /interns/:id: the review */

function AttendanceTiles({ a, testid = 'ir-attendance' }) {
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

// A row of buttons that act as one radio group (arrow keys move the choice)
function ChoiceRow({ id, label, choices, value, onChange, error, cols = 'grid-cols-5', big = false }) {
  const refs = useRef([])
  const n = choices.length
  const pick = (i) => { onChange(choices[i][0]); refs.current[i]?.focus() }
  const onKey = (e, i) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); pick(i === n - 1 ? 0 : i + 1) }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); pick(i === 0 ? n - 1 : i - 1) }
  }
  return (
    <div className="space-y-1.5">
      <p id={`${id}-label`} className="text-sm font-medium text-slate-800 break-words">{label}</p>
      <div role="radiogroup" aria-labelledby={`${id}-label`} aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined} className={`grid ${cols} gap-1.5`} data-testid={id}>
        {choices.map(([k, word, short], i) => {
          const on = value === k
          return (
            <button key={k} ref={(el) => { refs.current[i] = el }} type="button" role="radio" aria-checked={on} aria-label={short != null ? `${short} ${word}` : word}
              tabIndex={on || (value == null && i === 0) ? 0 : -1} onClick={() => onChange(k)} onKeyDown={(e) => onKey(e, i)}
              data-testid={`${id}-${k}`}
              className={`${big ? 'min-h-12 sm:min-h-10' : 'min-h-11 sm:min-h-9'} rounded-lg border px-1 text-sm font-medium flex flex-col sm:flex-row items-center justify-center sm:gap-1 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 ${on ? 'border-brand-600 bg-brand-600 text-white' : error ? 'border-red-300 bg-white text-slate-700 hover:bg-slate-50' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
              {short != null ? (
                <>
                  <span className="text-base sm:text-sm">{short}</span>
                  <span className="hidden sm:inline text-xs">{word}</span>
                </>
              ) : <span className="text-xs sm:text-sm">{word}</span>}
            </button>
          )
        })}
      </div>
      {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}
    </div>
  )
}

const RATING_CHOICES = SCALE.map(([n, w]) => [n, w, n])

function ReviewForm({ d, r, onClose }) {
  const qc = useQueryClient()
  const goals = d.goals || []
  const final = r.kind === 'final'
  const [ratings, setRatings] = useState({})
  const [marks, setMarks] = useState(() => Object.fromEntries(goals.filter((g) => g.outcome).map((g) => [String(g.id), g.outcome])))
  const [comment, setComment] = useState('')
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.post(`/api/internships/reviews/${r.id}`, body).then((x) => x.data),
    onSuccess: () => {
      invalidateInterns(qc)
      toast.success(`${reviewKind(r)} saved`)
      onClose(true)
    },
    onError: (e) => {
      const shown = (k) => k === 'comment' || k === 'ratings' || k === 'goals' || k.startsWith('ratings.') || k.startsWith('goals.')
      const r = splitErrors(e, shown, 'Could not save the review')
      setErrors({ ...r.fields, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const clear = (k) => setErrors((x) => ({ ...x, [k]: undefined, form: undefined }))
  const submit = (e) => {
    e.preventDefault()
    // ReviewIn: comment up to 1000; services/internship.py: every rating, and every goal on the final
    const errs = checkForm({ comment }, { comment: { max: 1000, label: 'Comment' } })
    for (const [k, label] of RATINGS) if (!ratings[k]) errs[`ratings.${k}`] = `Rate ${label.toLowerCase()} from 1 to 5`
    if (final) for (const g of goals) if (!marks[String(g.id)]) errs[`goals.${g.id}`] = 'Mark this goal (the final review needs every goal)'
    setErrors(errs)
    if (Object.keys(errs).length) {
      const firstRating = RATINGS.find(([k]) => errs[`ratings.${k}`])?.[0]
      const firstGoal = goals.find((g) => errs[`goals.${g.id}`])
      const sel = firstRating ? `[data-testid="ir-rate-${firstRating}"] [tabindex="0"]` : firstGoal ? `[data-testid="ir-goal-${firstGoal.id}"] [tabindex="0"]` : null
      if (sel) document.querySelector(sel)?.focus()
      else focusFirstError()
      return
    }
    save.mutate({ ratings, goals: marks, comment: comment.trim() || null })
  }

  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-brand-200 bg-white p-3 sm:p-4 space-y-4" data-testid="ir-review-form">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">{reviewKind(r)}: how is {first(d.employee?.name)} doing?</h3>
        <p className="text-xs text-slate-500">1 Poor · 2 Fair · 3 Good · 4 Very good · 5 Excellent</p>
      </div>
      {RATINGS.map(([k, label]) => (
        <ChoiceRow key={k} id={`ir-rate-${k}`} label={label} choices={RATING_CHOICES} value={ratings[k]} big
          onChange={(n) => { setRatings((x) => ({ ...x, [k]: n })); clear(`ratings.${k}`); clear('ratings') }}
          error={errors[`ratings.${k}`] || (k === 'learning' && errors.ratings)} />
      ))}
      {goals.length > 0 ? (
        <fieldset className="space-y-3">
          <legend className="text-sm font-semibold text-slate-900">Learning goals {final ? <span className="font-normal text-slate-500">(mark every goal)</span> : <span className="font-normal text-slate-400">(optional)</span>}</legend>
          {goals.map((g) => (
            <ChoiceRow key={g.id} id={`ir-goal-${g.id}`} label={g.title} choices={GOAL_OUTCOMES} value={marks[String(g.id)]} cols="grid-cols-3"
              onChange={(v) => { setMarks((x) => ({ ...x, [String(g.id)]: v })); clear(`goals.${g.id}`); clear('goals') }}
              error={errors[`goals.${g.id}`]} />
          ))}
          {errors.goals && <p className="field-error" role="alert">{errors.goals}</p>}
        </fieldset>
      ) : (
        <p className="text-xs text-slate-500" data-testid="ir-no-goals">No learning goals set. Add them in the Goals card to mark them here.</p>
      )}
      <div>
        <label htmlFor="ir-comment" className="label">Comment <span className="font-normal text-slate-400">(optional)</span></label>
        <textarea id="ir-comment" rows={3} maxLength={1000} className="input" value={comment} data-testid="ir-comment"
          placeholder="What went well, what to work on"
          onChange={(e) => { setComment(e.target.value); clear('comment') }}
          aria-invalid={errors.comment ? true : undefined} aria-describedby={errors.comment ? 'ir-comment-error' : 'ir-comment-count'} />
        <p id="ir-comment-count" className="text-[11px] text-slate-400 text-end">{comment.length}/1000</p>
        {errors.comment && <p id="ir-comment-error" className="field-error" role="alert">{errors.comment}</p>}
      </div>
      <p className="text-xs text-slate-500">The attendance from the start to the due day is added when you submit.</p>
      <FormError text={errors.form} testid="ir-form-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => onClose(false)} data-testid="ir-review-cancel">Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="ir-review-submit">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Submit the Review'}
        </button>
      </div>
    </form>
  )
}

function ReviewReadOnly({ d, r }) {
  const goals = d.goals || []
  const marks = r.goals || {}
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid={`ir-review-done-${r.id}`}>
      {r.ratings && (
        <dl className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid={`ir-ratings-${r.id}`}>
          {RATINGS.map(([k, label]) => (
            <div key={k} className="rounded-lg border border-slate-200 px-2 py-1.5">
              <dt className="text-[11px] text-slate-500">{label}</dt>
              <dd className="text-sm font-semibold text-slate-900">{r.ratings[k] ?? '—'}<span className="font-normal text-slate-500">{r.ratings[k] ? ` · ${scaleWord(r.ratings[k])}` : ''}</span></dd>
            </div>
          ))}
        </dl>
      )}
      {Object.keys(marks).length > 0 && (
        <ul className="space-y-1">
          {goals.filter((g) => marks[String(g.id)]).map((g) => (
            <li key={g.id} className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-sm text-slate-700 min-w-0">
              <span className="break-words min-w-0">{g.title}</span> <GoalChip outcome={marks[String(g.id)]} />
            </li>
          ))}
        </ul>
      )}
      {r.comment ? <p className="text-sm text-slate-700 whitespace-pre-line break-words flex gap-1.5"><MessageSquare size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" />{r.comment}</p>
        : <p className="text-xs text-slate-400">No comment.</p>}
      <AttendanceTiles a={r.attendance} testid={`ir-attendance-${r.id}`} />
    </div>
  )
}

function ReviewsCard({ d, own }) {
  const [params, setParams] = useSearchParams()
  const wanted = params.get('review')
  const [shown, setShown] = useState(() => (wanted ? { [wanted]: true } : {}))
  const reviews = d.reviews || []
  const anchor = useRef(null)
  const setReviewParam = (rid) => {
    const next = new URLSearchParams(params)
    if (rid) next.set('review', String(rid)); else next.delete('review')
    setParams(next, { replace: true })
  }
  useEffect(() => {
    if (wanted && anchor.current) anchor.current.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [wanted])
  const wantedReview = wanted && reviews.find((r) => String(r.id) === wanted)

  return (
    <section className="card p-4 space-y-3" aria-labelledby="ir-reviews-title" data-testid="ir-reviews">
      <h2 id="ir-reviews-title" className="section-title mb-0">Reviews</h2>
      {wanted && !wantedReview && <p className="text-sm text-amber-800" role="note" data-testid="ir-review-missing">That review is not on this internship.</p>}
      {wantedReview && wantedReview.status === 'open' && !own && !d.can_review && (
        <p className="text-sm text-slate-600" role="note">Only the mentor or HR fills in this review.</p>
      )}
      {!reviews.length ? <EmptyState compact icon={CalendarClock} title="No Reviews Planned Yet" text="Reviews are planned once the end date is set." testid="ir-no-reviews" /> : (
        <ol className="relative border-s border-slate-200 ms-2 space-y-3">
          {reviews.map((r) => {
            const filling = !own && d.can_review && r.status === 'open' && String(r.id) === wanted
            const viewing = !own && r.status === 'submitted' && shown[String(r.id)]
            return (
              <li key={r.id} className="ps-4 relative scroll-mt-20" data-testid={`ir-review-${r.id}`} ref={String(r.id) === wanted ? anchor : undefined}>
                <span className={`absolute -start-[5px] top-1.5 h-2.5 w-2.5 rounded-full ${r.status === 'submitted' ? 'bg-emerald-500' : r.overdue ? 'bg-red-500' : r.status === 'cancelled' ? 'bg-slate-300' : 'bg-sky-500'}`} aria-hidden="true" />
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-sm font-medium text-slate-900">{reviewKind(r)}</span>
                  <ReviewChip review={r} testid={`ir-review-status-${r.id}`} />
                  <span className={`text-xs ${r.overdue ? 'text-red-700' : 'text-slate-500'}`}>
                    {r.submitted_at ? `done ${fmtWhen(r.submitted_at)}` : `due ${fmtDay(r.due_date)}${r.status === 'open' ? ` · ${relDays(r.due_date).replace(' ago', ' late')}` : ''}`}
                  </span>
                  {!own && d.can_review && r.status === 'open' && !filling && (
                    <button type="button" className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline"
                      onClick={() => setReviewParam(r.id)} data-testid={`ir-review-fill-${r.id}`}>Fill In</button>
                  )}
                  {!own && r.status === 'submitted' && (
                    <button type="button" className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline"
                      aria-expanded={!!viewing} onClick={() => setShown((x) => ({ ...x, [String(r.id)]: !x[String(r.id)] }))} data-testid={`ir-review-view-${r.id}`}>
                      {viewing ? 'Hide' : 'View'}
                    </button>
                  )}
                </div>
                {filling && <div className="mt-2"><ReviewForm d={d} r={r} onClose={() => setReviewParam(null)} /></div>}
                {viewing && <div className="mt-2"><ReviewReadOnly d={d} r={r} /></div>}
              </li>
            )
          })}
        </ol>
      )}
      {own && <p className="text-xs text-slate-500">Your mentor fills these in. HR shares the outcome with you.</p>}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── goals */

function GoalsCard({ d, own }) {
  const qc = useQueryClient()
  const goals = d.goals || []
  const canEdit = !own && d.can_review && isOpen(d)
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const save = useMutation({
    mutationFn: (list) => api.put(`/api/internships/${d.id}/goals`, { goals: list }).then((r) => r.data),
    onSuccess: (x) => {
      qc.setQueryData(['internship', String(d.id)], x)
      invalidateInterns(qc)
      toast.success('Goals saved')
      setEditing(false)
    },
    onError: (e) => {
      const f = fieldErrors(e)
      const text = errorText(e, 'Could not save the goals')
      setError(f.goals || Object.values(f)[0] || text)
      toast.error(text)
      focusFirstError()
    },
  })
  const startEdit = () => { setText(goals.map((g) => g.title).join('\n')); setError(''); setEditing(true) }
  const submit = (e) => {
    e.preventDefault()
    // services/internship.py set_goals: 1 to 8, each once (the server cuts each to 200)
    const bad = (m) => { setError(m); focusFirstError() }
    const list = text.split('\n').map((s) => s.trim()).filter(Boolean)
    if (list.length < 1) return bad('Write at least one goal, one a line.')
    if (list.length > 8) return bad(`At most 8 goals (you wrote ${list.length}).`)
    if (list.some((s) => s.length > 200)) return bad('Each goal at most 200 characters.')
    const seen = new Set()
    for (const s of list) {
      if (seen.has(s.toLowerCase())) return bad(`"${s}" is written twice. Each goal once.`)
      seen.add(s.toLowerCase())
    }
    setError('')
    save.mutate(list)
  }
  const lines = text.split('\n').map((s) => s.trim()).filter(Boolean).length

  return (
    <section className="card p-4 space-y-3" aria-labelledby="ir-goals-title" data-testid="ir-goals">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="ir-goals-title" className="section-title mb-0">Learning Goals</h2>
        {canEdit && !editing && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs" onClick={startEdit} data-testid="ir-goals-edit">
            <Pencil size={13} aria-hidden="true" /> {goals.length ? 'Edit Goals' : 'Add Goals'}
          </button>
        )}
      </div>
      {editing ? (
        <form onSubmit={submit} noValidate className="space-y-2" data-testid="ir-goals-form">
          <label htmlFor="ir-goals-text" className="label label-req">One goal a line (1 to 8)</label>
          <textarea id="ir-goals-text" rows={6} className="input" value={text} data-testid="ir-goals-text"
            placeholder={'e.g. Run the lathe safely on their own\nRead a drawing and measure parts'}
            onChange={(e) => { setText(e.target.value); setError('') }}
            aria-invalid={error ? true : undefined} aria-describedby={error ? 'ir-goals-error' : 'ir-goals-count'} />
          <p id="ir-goals-count" className={`text-[11px] text-end ${lines > 8 ? 'text-red-600' : 'text-slate-400'}`}>{lines}/8</p>
          {error && <p id="ir-goals-error" className="field-error" role="alert">{error}</p>}
          <p className="text-xs text-slate-500">A goal kept with the same words keeps its mark.</p>
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setEditing(false)}>Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="ir-goals-save">
              {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Goals'}
            </button>
          </div>
        </form>
      ) : !goals.length ? (
        <EmptyState compact icon={Award} title="No Goals Yet" testid="ir-goals-empty"
          text={canEdit ? 'Add 1 to 8 things to learn; the final review marks each one.' : 'The mentor or HR sets the learning goals.'} />
      ) : (
        <ul className="space-y-1.5">
          {goals.map((g) => (
            <li key={g.id} className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-sm text-slate-800 min-w-0" data-testid={`ir-goal-row-${g.id}`}>
              <span className="break-words min-w-0">{g.title}</span> <GoalChip outcome={g.outcome} testid={`ir-goal-outcome-${g.id}`} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── summary */

function Row({ k, children, testid }) {
  return (
    <div className="flex justify-between gap-3 border-b border-slate-50 pb-1 min-w-0" data-testid={testid}>
      <dt className="text-slate-500 shrink-0">{k}</dt><dd className="font-medium text-slate-900 text-end break-words min-w-0">{children}</dd>
    </div>
  )
}

function Summary({ d, own, isHR }) {
  const c = d.college || null
  return (
    <section className="card p-4 space-y-3" data-testid="ir-summary">
      <div className="flex flex-wrap items-center gap-2">
        <InternStatusChip status={d.status} testid="ir-status" />
        <TrackChip track={d.track} testid="ir-track" />
        {isOpen(d) && d.days_left != null && (
          <span className={`text-sm ${d.days_left < 0 ? 'text-red-700' : 'text-slate-600'}`} data-testid="ir-days-left">
            {d.days_left > 0 ? `${d.days_left} day${d.days_left === 1 ? '' : 's'} left` : d.days_left === 0 ? 'Ends today' : `Ended ${-d.days_left} days ago`}
          </span>
        )}
      </div>
      <EndLine it={d} testid="ir-end" />
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
        <Row k="Started">{fmtDay(d.start_date)}</Row>
        <Row k="Ends">{d.end_date ? fmtDay(d.end_date) : <span className="text-amber-700">no end date yet</span>}</Row>
        {d.actual_end && <Row k="Ended on">{fmtDay(d.actual_end)}</Row>}
        <Row k="Mentor" testid="ir-mentor">{d.mentor?.name || <span className="text-amber-700">none yet</span>}</Row>
        {!own && <Row k="Stipend" testid="ir-stipend">{d.stipend ? stipendText(d.stipend) : 'Unpaid'}</Row>}
        {d.trade && <Row k="Trade">{d.trade}</Row>}
        {!own && d.track === 'apprentice' && <Row k="Contract no.">{d.contract_no || <span className="text-slate-400">—</span>}</Row>}
        {!own && d.track === 'apprentice' && <Row k="Contract registered">{d.contract_registered_on ? fmtDay(d.contract_registered_on) : <span className="text-amber-700">not yet</span>}</Row>}
        {c?.name && <Row k="College">{[c.name, c.course].filter(Boolean).join(' · ')}</Row>}
        {c?.coordinator_name && <Row k="Coordinator">{c.coordinator_name}</Row>}
        {c?.coordinator_email && <Row k="Coordinator email"><span dir="ltr" className="break-all">{c.coordinator_email}</span></Row>}
        {!own && c && <Row k="Monthly report to college">{d.college_reports ? 'Yes' : 'No'}</Row>}
      </dl>
      {d.end_reason && <p className="text-sm text-slate-600 break-words">Why it ended: {d.end_reason}</p>}
      {!own && d.note && <p className="text-sm text-slate-600 break-words">Note: {d.note}</p>}
      {d.warning && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900 flex gap-2" role="note" data-testid="ir-warning">
          <AlertTriangle size={16} className="shrink-0 mt-0.5" aria-hidden="true" /> <span className="break-words">{d.warning}</span>
        </p>
      )}
      <div className="flex flex-wrap gap-x-4">
        {d.certificate_id && (
          <Link to="/documents" className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="ir-certificate">
            <FileText size={14} aria-hidden="true" /> {own ? 'Your certificate is on Documents' : 'The certificate is on Documents'}
          </Link>
        )}
        {isHR && d.converted_candidate_id && (
          <Link to={`/joiners/${d.converted_candidate_id}`} className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="ir-joiner">
            <Briefcase size={14} aria-hidden="true" /> The job offer is on Joiners
          </Link>
        )}
      </div>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── HR actions */

function useHrAction(d, path, method = 'post') {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body) => api[method](`/api/internships/${d.id}${path}`, body).then((r) => r.data),
    onSuccess: (x) => {
      if (x && x.id === d.id) qc.setQueryData(['internship', String(d.id)], x)
      invalidateInterns(qc)
    },
  })
}

function EditPanel({ d, onDone }) {
  const people = useActivePeople()
  const save = useHrAction(d, '', 'put')
  const apprentice = d.track === 'apprentice'
  const [form, setForm] = useState(() => ({
    end_date: d.end_date || '', reason: '', mentor_id: d.mentor ? String(d.mentor.id) : '', stipend: d.stipend ? String(d.stipend) : '',
    trade: d.trade || '', contract_no: d.contract_no || '', contract_registered_on: d.contract_registered_on || '',
  }))
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => {
    const v = e?.target ? e.target.value : e
    setForm((x) => ({ ...x, [k]: v }))
    setErrors((x) => ({ ...x, [k]: undefined, form: undefined }))
  }
  const extending = !!(d.end_date && form.end_date && form.end_date > d.end_date)
  const submit = (e) => {
    e.preventDefault()
    // UpdateIn + services/internship.py update: end today or later, after the start, at most 3 years; extending needs a reason
    const changedEnd = (form.end_date || null) !== (d.end_date || null)
    const errs = checkForm(form, {
      ...(changedEnd ? { end_date: endDateRule(d.start_date, { minDate: todayIso(), minDateText: 'Today or later. To stop now, use Complete or End early.' }) } : {}),
      ...(changedEnd && extending ? { reason: { required: true, requiredText: 'Say why it is extended (a few words).', min: 3, max: 300 } } : {}),
      stipend: STIPEND_RULE,
      ...(apprentice ? { trade: { max: 80, label: 'Trade' }, contract_no: { max: 60, label: 'Contract no.' } } : {}),
    })
    if (errs.reason && form.reason.trim().length < 3) errs.reason = 'Say why it is extended (a few words).'
    if (errs.stipend && !String(errs.stipend).includes('or less')) errs.stipend = 'A number, 0 or more. Leave it empty for unpaid.'
    const body = {}
    if (changedEnd) {
      body.end_date = form.end_date || null
      if (extending) body.reason = form.reason.trim()
    }
    if ((form.mentor_id || '') !== (d.mentor ? String(d.mentor.id) : '')) body.mentor_id = form.mentor_id ? Number(form.mentor_id) : null
    const stipend = parseStipend(form.stipend)
    if (!errs.stipend && (stipend || null) !== (d.stipend || null)) body.stipend = stipend || null
    if (apprentice) {
      if (form.trade.trim() !== (d.trade || '')) body.trade = form.trade.trim() || null
      if (form.contract_no.trim() !== (d.contract_no || '')) body.contract_no = form.contract_no.trim() || null
      if ((form.contract_registered_on || null) !== (d.contract_registered_on || null)) body.contract_registered_on = form.contract_registered_on || null
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    if (!Object.keys(body).length) { setErrors({ form: 'Nothing changed.' }); return }
    save.mutate(body, {
      onSuccess: () => { toast.success('Saved'); onDone() },
      onError: (er) => {
        const r = splitErrors(er, ['end_date', 'reason', 'mentor_id', 'stipend', 'trade', 'contract_no', 'contract_registered_on'], 'Could not save the changes')
        setErrors({ ...r.fields, form: r.text })
        toast.error(r.toast)
        focusFirstError()
      },
    })
  }
  const ep = (k) => invalidProps(`ir-edit-${k}`, errors[k])
  const msg = (k) => errors[k] && <p id={`ir-edit-${k}-error`} className="field-error" role="alert">{errors[k]}</p>

  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid="ir-edit-form">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="ir-edit-end_date" className="label">Ends</label>
          <input id="ir-edit-end_date" type="date" className="input min-h-11 sm:min-h-0" min={todayIso()} max={addDays(d.start_date, 3 * 365 + 1)} value={form.end_date}
            onChange={set('end_date')} data-testid="ir-edit-end" {...ep('end_date')} />
          {msg('end_date')}
        </div>
        <div>
          <label htmlFor="ir-edit-mentor_id" className="label">Mentor</label>
          <MentorSelect id="ir-edit-mentor_id" value={form.mentor_id} onChange={set('mentor_id')} exclude={d.employee?.id} loading={people.isLoading}
            people={people.people.length ? people.people : (d.mentor ? [d.mentor] : [])} error={errors.mentor_id} testid="ir-edit-mentor" />
        </div>
        {extending && (
          <div className="sm:col-span-2">
            <label htmlFor="ir-edit-reason" className="label label-req">Why is it extended?</label>
            <input id="ir-edit-reason" className="input min-h-11 sm:min-h-0" maxLength={300} value={form.reason} placeholder="e.g. The college asked for 4 more weeks"
              onChange={set('reason')} data-testid="ir-edit-reason" {...ep('reason')} />
            {msg('reason')}
          </div>
        )}
        <div>
          <label htmlFor="ir-edit-stipend" className="label">Stipend a month</label>
          <input id="ir-edit-stipend" type="number" inputMode="decimal" min={0} max={STIPEND_MAX} step="any" className="input min-h-11 sm:min-h-0" value={form.stipend}
            placeholder="Unpaid" onChange={set('stipend')} data-testid="ir-edit-stipend"
            aria-invalid={errors.stipend ? true : undefined} aria-describedby={errors.stipend ? 'ir-edit-stipend-error' : 'ir-edit-stipend-hint'} />
          {!errors.stipend && !parseStipend(form.stipend) && <p id="ir-edit-stipend-hint" className="text-xs text-amber-700 mt-1">Unpaid: no payslip is made.</p>}
          {msg('stipend')}
        </div>
        {apprentice && (
          <>
            <div>
              <label htmlFor="ir-edit-trade" className="label">Trade</label>
              <input id="ir-edit-trade" className="input min-h-11 sm:min-h-0" maxLength={80} value={form.trade} onChange={set('trade')} data-testid="ir-edit-trade" {...ep('trade')} />
              {msg('trade')}
            </div>
            <div>
              <label htmlFor="ir-edit-contract_no" className="label">Contract no.</label>
              <input id="ir-edit-contract_no" className="input min-h-11 sm:min-h-0" maxLength={60} value={form.contract_no} onChange={set('contract_no')}
                data-testid="ir-edit-contract" {...ep('contract_no')} />
              {msg('contract_no')}
            </div>
            <div>
              <label htmlFor="ir-edit-contract_registered_on" className="label">Contract registered on</label>
              <input id="ir-edit-contract_registered_on" type="date" className="input min-h-11 sm:min-h-0" value={form.contract_registered_on}
                onChange={set('contract_registered_on')} data-testid="ir-edit-registered" {...ep('contract_registered_on')} />
              {msg('contract_registered_on')}
            </div>
          </>
        )}
      </div>
      {form.end_date !== (d.end_date || '') && <p className="text-xs text-slate-500">The reviews still to come are planned again from the new end date.</p>}
      <FormError text={errors.form} testid="ir-edit-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="ir-edit-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Changes'}
        </button>
      </div>
    </form>
  )
}

function CompletePanel({ d, onDone }) {
  const act = useHrAction(d, '/complete')
  const [err, setErr] = useState('')
  const go = () => act.mutate(undefined, {
    onSuccess: () => { toast.success(`${d.track === 'apprentice' ? 'Apprenticeship' : 'Internship'} completed: the certificate is on Documents`); onDone() },
    onError: (e) => { const t = errorText(e, 'Could not complete it'); setErr(t); toast.error(t) },
  })
  return (
    <div className="rounded-lg border border-brand-200 bg-brand-50 p-3 space-y-2" data-testid="ir-complete-box">
      <p className="text-sm text-brand-900">
        Mark it completed{d.end_date && d.end_date > todayIso() ? ` today (it was to end on ${fmtDay(d.end_date)})` : ''}? The certificate is made and released to {first(d.employee?.name)}.
      </p>
      {d.final_done === false && (
        <p className="text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded px-2 py-1.5" role="note" data-testid="ir-complete-no-final">
          The final review isn&apos;t filled in yet, so the certificate won&apos;t list the goals achieved or the mentor&apos;s remarks.
          {d.mentor ? ` You may want ${first(d.mentor.name)} to do it first.` : ''}
        </p>
      )}
      <FormError text={err} testid="ir-complete-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Not Yet</button>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={act.isPending} onClick={go} data-testid="ir-complete-confirm">
          {act.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Award size={15} aria-hidden="true" />} Yes, Complete
        </button>
      </div>
    </div>
  )
}

function EndPanel({ d, onDone }) {
  const act = useHrAction(d, '/end')
  const [reason, setReason] = useState('')
  const [certificate, setCertificate] = useState(false)
  const [errors, setErrors] = useState({})
  const submit = (e) => {
    e.preventDefault()
    // EndIn: reason 5 to 500 characters
    const m = checkForm({ reason }, { reason: { required: true, min: 5, max: 500 } }).reason
    if (m) { setErrors({ reason: reason.trim().length < 5 ? 'Say why it ends early (at least a few words).' : m }); focusFirstError(); return }
    act.mutate({ reason: reason.trim(), certificate }, {
      onSuccess: () => { toast.success(certificate ? 'Ended early: the certificate is on Documents' : 'Ended early'); onDone() },
      onError: (er) => {
        const r = splitErrors(er, ['reason'], 'Could not end it')
        setErrors({ ...r.fields, form: r.text })
        toast.error(r.toast)
        focusFirstError()
      },
    })
  }
  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-red-200 bg-red-50/60 p-3 space-y-3" data-testid="ir-end-form">
      <div>
        <label htmlFor="ir-end-reason" className="label label-req">Why does it end early?</label>
        <textarea id="ir-end-reason" rows={2} maxLength={500} className="input" value={reason} data-testid="ir-end-reason"
          placeholder="e.g. Left to go back to college" onChange={(e) => { setReason(e.target.value); setErrors({}) }}
          {...invalidProps('ir-end-reason', errors.reason)} />
        {errors.reason && <p id="ir-end-reason-error" className="field-error" role="alert">{errors.reason}</p>}
      </div>
      <label htmlFor="ir-end-certificate" className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
        <input id="ir-end-certificate" type="checkbox" checked={certificate} onChange={(e) => setCertificate(e.target.checked)} data-testid="ir-end-certificate" />
        Give a certificate (for the time done)
      </label>
      <p className="text-xs text-slate-600">It ends today. {first(d.employee?.name)}&apos;s open reviews are cancelled.</p>
      <FormError text={errors.form} testid="ir-end-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Cancel</button>
        <button type="submit" className="btn min-h-11 sm:min-h-0 justify-center bg-red-600 text-white shadow-sm hover:bg-red-700 focus-visible:ring-red-500/30"
          disabled={act.isPending} data-testid="ir-end-confirm">
          {act.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <XCircle size={15} aria-hidden="true" />} End It Now
        </button>
      </div>
    </form>
  )
}

function ConvertPanel({ d, onDone, onConverted }) {
  const act = useHrAction(d, '/convert')
  const [form, setForm] = useState({ joining_date: addDays(todayIso(), 1), designation: d.employee?.designation || '', department: d.employee?.department || '', employment_type: 'full_time' })
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setForm((x) => ({ ...x, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: undefined, form: undefined })) }
  const mustType = (d.employee?.designation || '').trim().length < 2
  const submit = (e) => {
    e.preventDefault()
    // ConvertIn + services/internship.py convert: joining today or later; a job title (theirs if left empty)
    const errs = checkForm(form, {
      joining_date: { required: true, requiredText: 'Choose the joining day.', minDate: todayIso(), minDateText: 'Today or later.' },
      designation: { required: mustType, requiredText: 'Type the job they are offered.', min: 2, max: 100, label: 'Designation' },
      department: { max: 100, label: 'Department' },
    })
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    act.mutate({ joining_date: form.joining_date, designation: form.designation.trim() || null, department: form.department.trim() || null, employment_type: form.employment_type }, {
      onSuccess: (x) => { toast.success('Joiner created'); onConverted(x) },
      onError: (er) => {
        const r = splitErrors(er, ['joining_date', 'employment_type', 'designation', 'department'], 'Could not start the job offer')
        setErrors({ ...r.fields, form: r.text })
        toast.error(r.toast)
        focusFirstError()
      },
    })
  }
  const ep = (k) => invalidProps(`ir-convert-${k}`, errors[k])
  const msg = (k) => errors[k] && <p id={`ir-convert-${k}-error`} className="field-error" role="alert">{errors[k]}</p>
  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid="ir-convert-form">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="ir-convert-joining_date" className="label label-req">Joining day</label>
          <input id="ir-convert-joining_date" type="date" className="input min-h-11 sm:min-h-0" min={todayIso()} value={form.joining_date}
            onChange={set('joining_date')} data-testid="ir-convert-date" {...ep('joining_date')} />
          {msg('joining_date')}
        </div>
        <div>
          <label htmlFor="ir-convert-employment_type" className="label">Employment type</label>
          <select id="ir-convert-employment_type" className="input min-h-11 sm:min-h-0" value={form.employment_type} onChange={set('employment_type')}
            data-testid="ir-convert-type" {...ep('employment_type')}>
            {EMPLOYMENT.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
          {msg('employment_type')}
        </div>
        <div>
          <label htmlFor="ir-convert-designation" className={`label ${mustType ? 'label-req' : ''}`}>Designation {!mustType && <span className="font-normal text-slate-400">(optional)</span>}</label>
          <input id="ir-convert-designation" className="input min-h-11 sm:min-h-0" maxLength={100} value={form.designation} onChange={set('designation')}
            data-testid="ir-convert-designation" {...ep('designation')} />
          {msg('designation')}
        </div>
        <div>
          <label htmlFor="ir-convert-department" className="label">Department <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="ir-convert-department" className="input min-h-11 sm:min-h-0" maxLength={100} value={form.department} onChange={set('department')}
            data-testid="ir-convert-department" {...ep('department')} />
          {msg('department')}
        </div>
      </div>
      <p className="text-xs text-slate-500">This makes {first(d.employee?.name)} a joiner. You then make and send the offer on the Joiners page.</p>
      <FormError text={errors.form} testid="ir-convert-error" />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={act.isPending} data-testid="ir-convert-confirm">
          {act.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Briefcase size={15} aria-hidden="true" />} Create the Joiner
        </button>
      </div>
    </form>
  )
}

function HrActions({ d }) {
  const [mode, setMode] = useState(null)   // 'edit' | 'complete' | 'end' | 'convert'
  const [converted, setConverted] = useState(null)
  const done = () => setMode(null)
  const opensOn = d.end_date ? addDays(d.end_date, -7) : null
  const canComplete = !d.end_date || todayIso() >= opensOn
  const open = isOpen(d)

  return (
    <section className="card p-4 space-y-3" aria-labelledby="ir-actions-title" data-testid="ir-actions">
      <h2 id="ir-actions-title" className="section-title mb-0">HR</h2>
      {converted && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900 space-y-1" role="status" data-testid="ir-convert-done">
          <p className="flex items-center gap-1.5 font-medium"><CheckCircle2 size={16} aria-hidden="true" /> Joiner created</p>
          <p>
            <Link to={converted.link || `/joiners/${converted.candidate_id}`} className="inline-flex items-center min-h-11 sm:min-h-0 font-medium text-brand-700 hover:underline" data-testid="ir-convert-link">
              Open the joiner
            </Link> and make the offer there.
          </p>
        </div>
      )}
      {!open ? <p className="text-sm text-slate-500" data-testid="ir-actions-closed">This {d.track === 'apprentice' ? 'apprenticeship' : 'internship'} is {(d.status || '').replace(/_/g, ' ')}. Nothing more to do here.</p>
        : mode === 'edit' ? <EditPanel d={d} onDone={done} />
          : mode === 'complete' ? <CompletePanel d={d} onDone={done} />
            : mode === 'end' ? <EndPanel d={d} onDone={done} />
              : mode === 'convert' ? <ConvertPanel d={d} onDone={done} onConverted={(x) => { setConverted(x); setMode(null) }} />
                : (
                  <div className="space-y-2">
                    <div className="grid grid-cols-1 sm:flex sm:flex-wrap gap-2">
                      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setMode('edit')} data-testid="ir-edit">
                        <Pencil size={15} aria-hidden="true" /> Edit
                      </button>
                      <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={!canComplete} onClick={() => setMode('complete')}
                        data-testid="ir-complete" aria-describedby={!canComplete ? 'ir-complete-why' : undefined}>
                        <Award size={15} aria-hidden="true" /> Complete
                      </button>
                      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setMode('end')} data-testid="ir-end">
                        <XCircle size={15} aria-hidden="true" /> End Early
                      </button>
                      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setMode('convert')} data-testid="ir-convert">
                        <Briefcase size={15} aria-hidden="true" /> Offer a Job
                      </button>
                    </div>
                    {!canComplete && (
                      <p id="ir-complete-why" className="text-xs text-slate-500" data-testid="ir-complete-hint">
                        Complete opens in the last 7 days, from {fmtDay(opensOn)}. To stop before that, use End early.
                      </p>
                    )}
                  </div>
                )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── history */

function historyText(h) {
  const day = (v) => (v ? fmtDay(v) : 'none')
  const pay = (v) => (v ? money(v) : 'unpaid')
  switch (h.what) {
    case 'extended': return `Extended from ${day(h.from)} to ${day(h.to)}`
    case 'end date': return `End date ${h.from ? `moved from ${day(h.from)} ` : 'set '}to ${day(h.to)}`
    case 'mentor': return h.to ? 'Mentor changed' : 'Mentor removed'
    case 'stipend': return `Stipend from ${pay(h.from)} to ${pay(h.to)}`
    case 'completed': return `Completed on ${day(h.to)}`
    case 'ended_early': return `Ended early on ${day(h.to)}`
    case 'job offer started': return `Job offer started, joining ${day(h.to)}`
    case 'converted': return `Hired, joined ${day(h.to)}`
    default: return `${String(h.what || '').replace(/_/g, ' ')}${h.to ? `: ${h.to}` : ''}`
  }
}

function HistoryCard({ history }) {
  return (
    <section className="card p-4 space-y-3" aria-labelledby="ir-history-title" data-testid="ir-history">
      <h2 id="ir-history-title" className="section-title mb-0 flex items-center gap-2"><History size={16} className="text-slate-400" aria-hidden="true" /> History</h2>
      {!history?.length ? <EmptyState compact icon={History} title="No Changes Yet" text="No change since it started." /> : (
        <ul className="divide-y divide-slate-100">
          {[...history].reverse().map((h, n) => (
            <li key={`${h.at}-${n}`} className="py-2 space-y-0.5 text-sm" data-testid={`ir-history-${n}`}>
              <p className="text-slate-800">{historyText(h)}</p>
              <p className="text-xs text-slate-500">{[h.by, fmtWhen(h.at)].filter(Boolean).join(' · ')}</p>
              {h.reason && <p className="text-slate-600 break-words">Why: {h.reason}</p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── /interns/:id */

export function InternDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const q = useQuery({
    queryKey: ['internship', String(id)],
    queryFn: () => api.get(`/api/internships/${id}`).then((r) => r.data),
    retry: (n, e) => ![403, 404].includes(e?.response?.status) && n < 2,
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-4">
        <BackLink to="/interns">Interns</BackLink>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching}
          fallback={[403, 404].includes(q.error?.response?.status) ? 'This internship was not found, or it is not yours to see.' : 'Could not load the internship'} testId="ir-error" />
      </div>
    )
  }
  const d = q.data
  const e = d.employee || {}
  // The intern's own view has no can_review / history (no ratings, comments or notes)
  const own = !Object.prototype.hasOwnProperty.call(d, 'can_review')
  const word = d.track === 'apprentice' ? 'Apprenticeship' : 'Internship'

  return (
    <div className="space-y-5 max-w-4xl">
      {own ? <BackLink to="/">Dashboard</BackLink> : <BackLink to="/interns">Interns</BackLink>}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title break-words" data-testid="ir-name">{own ? `My ${word}` : e.name}</h1>
          <p className="text-sm text-slate-500 mt-0.5 break-words">
            {!own && e.employee_code && <span className="font-mono text-slate-400 me-1" dir="ltr">#{e.employee_code}</span>}
            {[word, e.designation, e.department].filter(Boolean).join(' · ')}
          </p>
        </div>
        {!own && (isHR || user?.role === 'manager') && (
          <Link to={`/employees/${e.id}`} className="btn-secondary min-h-11 sm:min-h-0" data-testid="ir-employee">Employee Page</Link>
        )}
      </div>
      <Summary d={d} own={own} isHR={isHR} />
      {!own && isHR && <HrActions d={d} />}
      <GoalsCard d={d} own={own} />
      <ReviewsCard d={d} own={own} />
      {!own && <HistoryCard history={d.history} />}
      {!own && !OPEN.includes(d.status) && !d.certificate_id && (
        <p className="text-xs text-slate-500" data-testid="ir-no-certificate">No certificate was given.</p>
      )}
    </div>
  )
}
