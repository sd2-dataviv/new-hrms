import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Award, ClipboardList, Users, CalendarClock, Plus, Loader2, X, ChevronRight, MessageSquare, LifeBuoy, CheckCircle2, EyeOff,
  TrendingUp, Trophy,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, dueText, addDays, todayIso } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { FormStatus, CycleStatus, PipStatus, RatingBadge, usePerfRefresh } from '../components/performanceCommon'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError, confirmDiscard } from '../services/validate'
import KpiUpdates from '../components/KpiUpdates'          // 43 C
import Leaderboards from '../components/Leaderboards'      // 43 C
import { showInStrip } from '../components/PageScroll'

/* Phase 15 B: performance.
 *   Mine    my reviews (the rating only after the release), feedback colleagues asked me for, my improvement plan
 *   Team    my team's reviews (the manager's manager can read them too) and their plans
 *   Cycles  HR: the review cycles; a new one starts as a draft (who is in it and the launch are on its page)
 * The server decides what each person sees; this page only lists it. */

function Empty(props) {
  return <div className="card"><EmptyState {...props} /></div>
}

function RowLink({ to, children, testid, label }) {
  return (
    <li>
      <Link to={to} aria-label={label} data-testid={testid}
        className="card p-3.5 flex items-center gap-3 min-h-11 hover:border-brand-300 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/20">
        <div className="min-w-0 flex-1">{children}</div>
        <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
      </Link>
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── mine */

function Mine({ data }) {
  const toAnswer = data.peer_requests.filter((p) => p.status === 'approved')
  const answered = data.peer_requests.filter((p) => p.status === 'answered')
  return (
    <div className="space-y-5">
      {toAnswer.length > 0 && (
        <section aria-labelledby="perf-peer-title" className="space-y-2">
          <h2 id="perf-peer-title" className="section-title mb-0 flex items-center gap-1.5"><MessageSquare size={15} className="text-brand-600" aria-hidden="true" /> Feedback Colleagues Asked You For</h2>
          <p className="text-xs text-slate-500 flex items-center gap-1"><EyeOff size={12} aria-hidden="true" /> They never see your name: answers are shown only grouped, once 3 or more colleagues answered.</p>
          <ul className="space-y-2">
            {toAnswer.map((p) => (
              <RowLink key={p.id} to={`/performance/forms/${p.form_id}`} testid={`perf-peer-${p.id}`} label={`Give feedback to ${p.employee.name}`}>
                <p className="font-medium text-slate-900 truncate">{p.employee.name}</p>
                <p className="text-xs text-slate-500 truncate">{p.cycle.name}{p.due ? ` · ${dueText(p.due)}` : ''}</p>
              </RowLink>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="perf-mine-title" className="space-y-2">
        <h2 id="perf-mine-title" className="section-title mb-0 flex items-center gap-1.5"><ClipboardList size={15} className="text-brand-600" aria-hidden="true" /> My Reviews</h2>
        {!data.forms.length ? (
          <Empty icon={ClipboardList} title="No Reviews Yet" text="When HR opens a review cycle, your self review shows up here and in your Inbox." testid="perf-mine-empty" />
        ) : (
          <ul className="space-y-2" data-testid="perf-mine">
            {data.forms.map((f) => (
              <RowLink key={f.id} to={`/performance/forms/${f.id}`} testid={`perf-mine-${f.id}`} label={`Open ${f.cycle?.name}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-medium text-slate-900 me-auto truncate">{f.cycle?.name}</p>
                  <FormStatus status={f.status} />
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  {f.status === 'self' ? <>Your self review is {dueText(f.cycle?.self_due) || 'open'}</>
                    : f.final_rating != null ? <RatingBadge value={f.final_rating} testid={`perf-mine-rating-${f.id}`} />
                      : 'Your manager is reviewing. You see your rating once HR releases it.'}
                </div>
              </RowLink>
            ))}
          </ul>
        )}
      </section>
      {answered.length > 0 && (
        <p className="text-xs text-slate-500 flex items-center gap-1.5"><CheckCircle2 size={13} className="text-emerald-600" aria-hidden="true" />
          You gave feedback to {answered.map((p) => p.employee.name).join(', ')}.</p>
      )}
      {data.pips.length > 0 && (
        <section aria-labelledby="perf-mypip-title" className="space-y-2">
          <h2 id="perf-mypip-title" className="section-title mb-0">My Improvement Plan</h2>
          <ul className="space-y-2">
            {data.pips.map((p) => (
              <RowLink key={p.id} to={`/performance/pips/${p.id}`} testid={`perf-mypip-${p.id}`} label="Open my improvement plan">
                <div className="flex flex-wrap items-center gap-2"><p className="font-medium me-auto">{p.length_days}-day plan</p><PipStatus status={p.status} outcome={p.outcome} /></div>
                <p className="text-xs text-slate-500">{fmtDay(p.start_date)} – {fmtDay(p.end_date)}{p.next_checkin ? ` · next check-in ${fmtDay(p.next_checkin)}` : ''}</p>
              </RowLink>
            ))}
          </ul>
        </section>
      )}
      <p className="text-xs text-slate-500 flex items-center gap-1.5"><LifeBuoy size={13} aria-hidden="true" /> Questions about a review? <Link to="/help" className="text-brand-700 hover:underline">Ask HR</Link></p>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── team */

function Team({ data }) {
  const [filter, setFilter] = useState('todo')
  const rows = data.team.filter((f) => (filter === 'todo' ? f.can_edit : true))
  return (
    <div className="space-y-5">
      <section aria-labelledby="perf-team-title" className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="perf-team-title" className="section-title mb-0 me-auto flex items-center gap-1.5"><Users size={15} className="text-brand-600" aria-hidden="true" /> My Team's Reviews</h2>
          <div className="flex rounded-lg border border-slate-300 overflow-hidden" role="group" aria-label="Show">
            {[['todo', 'To Write'], ['all', 'All']].map(([k, label]) => (
              <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)} data-testid={`perf-team-filter-${k}`}
                className={`px-3 min-h-11 sm:min-h-9 text-sm ${filter === k ? 'bg-brand-600 text-white' : 'bg-white text-slate-700'}`}>{label}</button>
            ))}
          </div>
        </div>
        {!rows.length ? (
          <Empty icon={CheckCircle2} title={filter === 'todo' ? 'Nothing to Write' : 'No Reviews for Your Team'} testid="perf-team-empty"
            text={filter === 'todo' ? 'Every review of your team is in. HR calibrates and releases them.' : ''} />
        ) : (
          <ul className="space-y-2" data-testid="perf-team">
            {rows.map((f) => (
              <RowLink key={f.id} to={`/performance/forms/${f.id}`} testid={`perf-team-${f.id}`} label={`Open the review of ${f.employee?.name}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-medium text-slate-900 me-auto truncate">{f.employee?.name}
                    {!f.direct && <span className="ms-1.5 text-xs font-normal text-slate-500">(read only)</span>}</p>
                  <FormStatus status={f.status} />
                </div>
                <p className="text-xs text-slate-500 truncate">
                  {f.cycle?.name}{f.worker ? ' · shop floor' : ''}{f.status === 'self' ? ' · self review not in yet' : f.status === 'manager' ? ` · your review ${dueText(f.cycle?.manager_due)}` : ''}
                  {f.final_rating != null ? ` · final ${f.final_rating}` : f.proposed_rating != null ? ` · proposed ${f.proposed_rating}` : ''}
                </p>
              </RowLink>
            ))}
          </ul>
        )}
      </section>
      {data.team_pips.length > 0 && (
        <section aria-labelledby="perf-teampip-title" className="space-y-2">
          <h2 id="perf-teampip-title" className="section-title mb-0">Improvement Plans</h2>
          <ul className="space-y-2">
            {data.team_pips.map((p) => (
              <RowLink key={p.id} to={`/performance/pips/${p.id}`} testid={`perf-teampip-${p.id}`} label={`Open the plan of ${p.employee?.name}`}>
                <div className="flex flex-wrap items-center gap-2"><p className="font-medium me-auto truncate">{p.employee?.name}</p><PipStatus status={p.status} outcome={p.outcome} /></div>
                <p className="text-xs text-slate-500">{p.length_days} days{p.start_date ? ` · ${fmtDay(p.start_date)} – ${fmtDay(p.end_date)}` : ''}{p.next_checkin ? ` · check-in ${dueText(p.next_checkin)}` : ''}</p>
              </RowLink>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: cycles */

const FIELDS = ['name', 'period_start', 'period_end', 'template_id', 'worker_template_id', 'min_tenure_days', 'self_due', 'peer_due', 'manager_due', 'calibration_due', 'release_due']

function NewCycle({ onCancel }) {
  const navigate = useNavigate()
  const refresh = usePerfRefresh()
  const templates = useQuery({ queryKey: ['perf-templates'], queryFn: () => api.get('/api/performance/templates').then((r) => r.data) })
  const t0 = todayIso()
  const [start] = useState(() => ({
    name: '', period_start: `${new Date().getFullYear()}-01-01`, period_end: `${new Date().getFullYear()}-12-31`,
    template_id: '', worker_template_id: '', self_review: true, min_tenure_days: '90',
    self_due: addDays(t0, 14), peer_due: addDays(t0, 14), manager_due: addDays(t0, 28), calibration_due: addDays(t0, 35), release_due: addDays(t0, 42),
  }))
  const [f, setF] = useState(start)
  const dirty = JSON.stringify(f) !== JSON.stringify(start)
  const cancel = () => { if (confirmDiscard(dirty)) onCancel() }
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const staff = (templates.data || []).filter((t) => t.kind === 'staff' && t.is_active)
  const workers = (templates.data || []).filter((t) => t.kind === 'worker' && t.is_active)
  const tplId = f.template_id || staff[0]?.id || ''
  const wtplId = f.worker_template_id === 'none' ? '' : (f.worker_template_id || workers[0]?.id || '')
  const set = (k) => (e) => { const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (body) => api.post('/api/performance/cycles', body).then((r) => r.data),
    onSuccess: (c) => { toast.success('Draft saved. Choose who is in it, then launch.'); refresh(); navigate(`/performance/cycles/${c.id}`) },
    onError: (e) => {
      const r = splitErrors(e, FIELDS, 'Could not save the cycle')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      name: { required: true, min: 3, max: 120, requiredText: 'A name, e.g. Annual review 2026' },
      period_start: { required: true, requiredText: 'When the period reviewed starts' },
      period_end: { required: true, requiredText: 'When the period reviewed ends', minDate: f.period_start || undefined, minDateText: 'The period ends after it starts' },
      min_tenure_days: { integer: true, minNum: 0, maxNum: 3650 },
      manager_due: { required: true, requiredText: 'When the manager reviews are due' },
      ...(f.self_review ? { self_due: { required: true, requiredText: 'When the self reviews are due', maxDate: f.manager_due || undefined, maxDateText: 'Self reviews are due before the manager reviews' } } : {}),
      peer_due: { maxDate: f.manager_due || undefined, maxDateText: 'Peer feedback is due before the manager reviews' },
      calibration_due: { minDate: f.manager_due || undefined, minDateText: 'Calibration comes after the manager reviews' },
      release_due: { minDate: f.calibration_due || f.manager_due || undefined, minDateText: 'The release comes after calibration' },
    })
    for (const k of ['self_due', 'peer_due', 'manager_due', 'calibration_due', 'release_due']) {
      if (errs[k] || !f[k] || (k === 'self_due' && !f.self_review)) continue
      if (f.period_start && f[k] < f.period_start) errs[k] = `A due date on or after the period start (${fmtDay(f.period_start)})`
      else if (f[k] < t0) errs[k] = 'A due date today or later'
    }
    if (!tplId) errs.template_id = 'Choose a template'
    const tenure = Number(f.min_tenure_days === '' ? 90 : f.min_tenure_days)
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({
      name: f.name.trim(), period_start: f.period_start || null, period_end: f.period_end || null,
      template_id: Number(tplId) || null, worker_template_id: Number(wtplId) || null, self_review: f.self_review,
      min_tenure_days: tenure, self_due: f.self_review ? f.self_due || null : null, peer_due: f.peer_due || null, manager_due: f.manager_due || null,
      calibration_due: f.calibration_due || null, release_due: f.release_due || null,
    })
  }
  const date = (k, label, req) => (
    <div>
      <label htmlFor={`pc-${k}`} className={`label${req ? ' label-req' : ''}`}>{label}</label>
      <input id={`pc-${k}`} type="date" className="input min-h-11 sm:min-h-0" value={f[k]} onChange={set(k)} disabled={save.isPending} {...errProps(`pc-${k}`, errors[k])} />
      <FieldError id={`pc-${k}-error`} text={errors[k]} />
    </div>
  )
  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate data-testid="perf-new-cycle" aria-labelledby="perf-new-title">
      <div className="flex items-start gap-2">
        <div className="me-auto">
          <h2 id="perf-new-title" className="section-title mb-0">New Review Cycle</h2>
          <p className="text-xs text-slate-500">Saved as a draft. On its page you choose who is in it, see the list, then launch.</p>
        </div>
        <button type="button" className="btn-secondary px-2 min-h-11 sm:min-h-0" onClick={cancel} aria-label="Close"><X size={16} aria-hidden="true" /></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-3">
          <label htmlFor="pc-name" className="label label-req">Name</label>
          <input id="pc-name" className="input min-h-11 sm:min-h-0" maxLength={120} value={f.name} onChange={set('name')} placeholder="Annual review 2026" disabled={save.isPending} {...errProps('pc-name', errors.name)} />
          <FieldError id="pc-name-error" text={errors.name} />
        </div>
        {date('period_start', 'Period from', true)}
        {date('period_end', 'Period to', true)}
        <div>
          <label htmlFor="pc-template_id" className="label label-req">Staff form</label>
          <select id="pc-template_id" className="input min-h-11 sm:min-h-0" value={tplId} onChange={set('template_id')} disabled={save.isPending} {...errProps('pc-template_id', errors.template_id)}>
            {staff.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.goals_weight}% goals)</option>)}
          </select>
          <FieldError id="pc-template_id-error" text={errors.template_id} />
        </div>
        <div>
          <label htmlFor="pc-worker_template_id" className="label">Shop-floor form</label>
          <select id="pc-worker_template_id" className="input min-h-11 sm:min-h-0" value={f.worker_template_id === 'none' ? 'none' : wtplId} onChange={set('worker_template_id')} disabled={save.isPending}>
            {workers.map((t) => <option key={t.id} value={t.id}>{t.name} (simpler, competencies only)</option>)}
            <option value="none">The staff form for everyone</option>
          </select>
        </div>
        <div>
          <label htmlFor="pc-min_tenure_days" className="label">Minimum tenure (days)</label>
          <input id="pc-min_tenure_days" type="number" min={0} max={3650} step={1} inputMode="numeric" className="input min-h-11 sm:min-h-0"
            value={f.min_tenure_days} onChange={set('min_tenure_days')} disabled={save.isPending} {...errProps('pc-min_tenure_days', errors.min_tenure_days)} />
          <p className="text-[11px] text-slate-500 mt-1">Joined at least this long before the period ends.</p>
          <FieldError id="pc-min_tenure_days-error" text={errors.min_tenure_days} />
        </div>
        <label className="flex items-center gap-2 text-sm min-h-11 sm:col-span-2">
          <input type="checkbox" className="h-5 w-5" checked={f.self_review} onChange={set('self_review')} disabled={save.isPending} data-testid="pc-self-review" />
          Everyone writes a self review first
        </label>
        {f.self_review && date('self_due', 'Self reviews due', true)}
        {date('peer_due', 'Peer feedback due')}
        {date('manager_due', 'Manager reviews due', true)}
        {date('calibration_due', 'Calibration by')}
        {date('release_due', 'Release by')}
      </div>
      <FormError text={error} testid="perf-new-error" />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={cancel} disabled={save.isPending}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending || templates.isLoading} data-testid="perf-new-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Draft'}
        </button>
      </div>
    </form>
  )
}

function Cycles({ isHr }) {
  const [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['perf-cycles'], queryFn: () => api.get('/api/performance/cycles').then((r) => r.data) })
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="section-title mb-0 me-auto flex items-center gap-1.5"><CalendarClock size={15} className="text-brand-600" aria-hidden="true" /> Review Cycles</h2>
        {isHr && !adding && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto" onClick={() => setAdding(true)} data-testid="perf-new-open">
            <Plus size={15} aria-hidden="true" /> New Cycle
          </button>
        )}
      </div>
      {adding && <NewCycle onCancel={() => setAdding(false)} />}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the cycles" testId="perf-cycles-error" />
      ) : !q.data.length ? (
        <Empty icon={CalendarClock} title="No Review Cycles Yet" text="Start one: a name, the period and the due dates." testid="perf-cycles-empty"
          action={isHr && !adding ? <button type="button" className="btn-primary" onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> New Cycle</button> : null} />
      ) : (
        <ul className="space-y-2" data-testid="perf-cycles">
          {q.data.map((c) => (
            <RowLink key={c.id} to={`/performance/cycles/${c.id}${isHr ? '' : '?tab=calibration'}`} testid={`perf-cycle-${c.id}`} label={`Open ${c.name}`}>
              <div className="flex flex-wrap items-center gap-2"><p className="font-medium text-slate-900 me-auto truncate">{c.name}</p><CycleStatus status={c.status} /></div>
              <p className="text-xs text-slate-500">
                {fmtDay(c.period_start)} – {fmtDay(c.period_end)}
                {c.total ? ` · ${c.total} people · ${(c.counts.ready || 0) + (c.counts.released || 0) + (c.counts.acknowledged || 0)} reviewed` : ''}
                {c.status === 'open' ? ` · manager reviews ${dueText(c.manager_due)}` : ''}
              </p>
            </RowLink>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function Performance() {
  const [params, setParams] = useSearchParams()
  const q = useQuery({ queryKey: ['perf-me'], queryFn: () => api.get('/api/performance/me').then((r) => r.data) })
  const meta = useQuery({ queryKey: ['perf-meta'], queryFn: () => api.get('/api/performance/meta').then((r) => r.data), staleTime: 600_000 })
  const isHr = !!meta.data?.is_hr
  const tabs = [['mine', 'Mine', ClipboardList]]
  if (q.data && (q.data.is_manager || q.data.team.length || q.data.team_pips.length)) tabs.push(['team', 'My Team', Users])
  if (isHr || meta.data?.heads_departments) tabs.push(['cycles', 'Cycles', CalendarClock])
  tabs.push(['kpi', 'KPI Updates', TrendingUp], ['boards', 'Leaderboards', Trophy])
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : 'mine'
  const todo = q.data ? q.data.team.filter((f) => f.can_edit).length : 0
  const strip = useRef(null)
  useEffect(() => { showInStrip(strip.current, strip.current?.querySelector('[aria-selected="true"]')) }, [tab, tabs.length])
  return (
    <div className="space-y-4 max-w-4xl" data-testid="performance-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Award size={22} className="text-brand-600" aria-hidden="true" /> Performance</h1>
        <p className="page-subtitle">Reviews, feedback and improvement plans. Ratings are shown to the person only after HR releases them.</p>
      </div>
      {tabs.length > 1 && (
        <div ref={strip} className="flex border-b border-slate-200 overflow-x-auto scroll-thin" role="tablist" aria-label="Performance">
          {tabs.map(([key, label, Icon]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`perf-tab-${key}`}
              onClick={() => setParams(key === 'mine' ? {} : { tab: key }, { replace: true })}
              className={`px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap flex items-center gap-1.5 ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
              <Icon size={14} aria-hidden="true" /> {label}
              {key === 'team' && todo > 0 && <span className="ms-1 rounded-full bg-brand-600 text-white text-[10px] px-1.5" aria-label={`${todo} to write`}>{todo}</span>}
            </button>
          ))}
        </div>
      )}
      {tab === 'kpi' ? <KpiUpdates /> : tab === 'boards' ? <Leaderboards isHr={isHr} /> : tab === 'cycles' ? <Cycles isHr={isHr} /> : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your reviews" testId="perf-load-error" />
      ) : tab === 'team' ? <Team data={q.data} /> : <Mine data={q.data} />}
    </div>
  )
}
