import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Route as RouteIcon, ListChecks, Users, UserCog, Plus, Loader2, X, Play, AlertTriangle, ArrowLeft, Search, CheckCircle2,
  CalendarDays, Trash2, ExternalLink, Clock, MapPin, UserRound, Mail, LifeBuoy,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError } from '../services/validate'
import EmptyState from '../components/EmptyState'
import { useCustomFields } from '../components/CustomFields'
import JourneyTemplates from '../components/JourneyTemplates'
import { TaskActions, TaskEvidence } from '../components/JourneyTaskActions'
import {
  useJourneyMeta, usePeople, personText, FieldError, errProps, ProgressBar, KindBadge, JourneyStatusBadge, TaskStatusBadge,
  anchorText, anchorFieldLabel, fmtDay, todayIso, addDays, dueText, dLabel, assigneeText,
} from '../components/journeyCommon'
import Tabs from '../components/Tabs'
import { TicketStatusBadge } from '../components/helpCommon'
import { useI18n, fillParts } from '../i18n'

/* Phase 11 A: Journeys. Onboarding (and later pre-boarding, probation, exit) as a list of
 * dated tasks for HR, IT, Admin, Stores, the manager, the buddy and the person themselves.
 *   People      journeys of the people I look after; HR starts one here
 *   My tasks    what is mine to do (HR: also the shared HR queue)
 *   Templates   HR: the steps, who does them and when; who each template fits
 *   Owners      HR: who does the IT / Admin / Stores / Finance / Security / Facilities / Payroll steps, per site;
 *               an outside vendor is a contact (name, e-mail) who closes their step from an e-mailed link
 * The server checks every rule again; these screens only help people get it right first time. */

const STATUS_FILTERS = ['active', 'completed', 'cancelled', 'all']

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

/* ─────────────────────────────────────────────────────────────── Start a journey */

const START_FIELDS = ['employee_id', 'kind', 'template_id', 'anchor_date', 'buddy_id', 'note']

function StartJourneyForm({ meta, prefillId, onStarted }) {
  const qc = useQueryClient()
  const { labels, kinds } = meta
  const people = usePeople(true)
  const blank = () => ({ employee_id: prefillId ? String(prefillId) : '', kind: 'onboarding', template_id: '', anchor_date: todayIso(), buddy_id: '', note: '' })
  const [form, setForm] = useState(blank)
  const [dateTouched, setDateTouched] = useState(false)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [started, setStarted] = useState(null)
  const ref = useRef(null)
  const list = people.data || []
  const person = list.find((p) => String(p.id) === form.employee_id)

  const templates = useQuery({
    queryKey: ['journey-templates', form.kind],
    queryFn: () => api.get('/api/journeys/templates', { params: { kind: form.kind } }).then((r) => r.data),
  })
  const activeTemplates = (templates.data || []).filter((t) => t.is_active)

  // The joining day: the person's own, unless HR typed one
  const joinOf = (p) => (p?.join_date ? String(p.join_date).slice(0, 10) : '')
  useEffect(() => {
    if (!prefillId) return
    setForm((f) => ({ ...f, employee_id: String(prefillId) }))
    ref.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
    document.getElementById('sj-employee')?.focus({ preventScroll: true })
  }, [prefillId])
  useEffect(() => {
    if (!dateTouched && person && joinOf(person) && (form.kind === 'onboarding' || form.kind === 'preboarding')) {
      setForm((f) => ({ ...f, anchor_date: joinOf(person) }))
    }
  }, [person?.id, form.kind]) // eslint-disable-line react-hooks/exhaustive-deps

  const start = useMutation({
    mutationFn: (body) => api.post('/api/journeys', body).then((r) => r.data),
    onSuccess: (j) => {
      qc.invalidateQueries({ queryKey: ['journeys'] })
      qc.invalidateQueries({ queryKey: ['journey-templates'] })
      qc.invalidateQueries({ queryKey: ['employee-journeys'] })
      qc.invalidateQueries({ queryKey: ['inbox'] })
      qc.invalidateQueries({ queryKey: ['inbox-count'] })
      toast.success('Journey started')
      setStarted(j)
      setForm({ ...blank(), employee_id: '' })
      setDateTouched(false)
      setErrors({})
      setFormError('')
      onStarted?.(j)
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      setErrors(fe)
      const text = errorText(e, 'Could not start the journey')
      setFormError(Object.keys(fe).length && Object.keys(fe).every((k) => START_FIELDS.includes(k)) ? '' : text)
      toast.error(text)
      focusFirstError()
    },
  })

  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: '' })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!form.employee_id) errs.employee_id = 'Choose the person.'
    if (!form.anchor_date) errs.anchor_date = 'Pick the day.'
    if (form.buddy_id && form.buddy_id === form.employee_id) errs.buddy_id = 'Choose someone else as the buddy.'
    setErrors(errs)
    setFormError('')
    setStarted(null)
    if (Object.keys(errs).length) { focusFirstError(); return }
    start.mutate({
      employee_id: Number(form.employee_id), kind: form.kind, template_id: form.template_id ? Number(form.template_id) : null,
      anchor_date: form.anchor_date, buddy_id: form.buddy_id ? Number(form.buddy_id) : null, note: form.note.trim() || null,
    })
  }

  return (
    <form ref={ref} onSubmit={submit} className="card p-4 space-y-3 scroll-mt-4" data-testid="start-journey-form" noValidate>
      <p className="text-sm font-semibold text-slate-900 flex items-center gap-2"><Plus size={16} className="text-brand-600" /> Start a Journey</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div className="sm:col-span-2 lg:col-span-1">
          <label className="label label-req" htmlFor="sj-employee">Person</label>
          <select id="sj-employee" className="input min-h-11 sm:min-h-0" value={form.employee_id} disabled={people.isLoading}
            onChange={set('employee_id')} {...errProps('sj-employee', errors.employee_id)}>
            <option value="">{people.isLoading ? 'Loading people…' : 'Choose the person'}</option>
            {list.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
            {form.employee_id && !people.isLoading && !person && <option value={form.employee_id}>Employee {form.employee_id}</option>}
          </select>
          {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the list of people" testId="sj-people-error" />}
          <FieldError id="sj-employee-error" text={errors.employee_id} />
        </div>
        <div>
          <label className="label" htmlFor="sj-kind">Journey</label>
          <select id="sj-kind" className="input min-h-11 sm:min-h-0" value={form.kind}
            onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value, template_id: '' }))} {...errProps('sj-kind', errors.kind)}>
            {kinds.map((k) => <option key={k} value={k}>{labels.kinds[k] || k}</option>)}
          </select>
          <FieldError id="sj-kind-error" text={errors.kind} />
        </div>
        <div>
          <label className="label" htmlFor="sj-template">Template</label>
          <select id="sj-template" className="input min-h-11 sm:min-h-0" value={form.template_id} onChange={set('template_id')}
            {...errProps('sj-template', errors.template_id)}>
            <option value="">Best fit (automatic)</option>
            {activeTemplates.map((t) => <option key={t.id} value={String(t.id)}>{t.name} ({t.steps?.length || 0} steps)</option>)}
          </select>
          {templates.isError && <LoadError compact error={templates.error} onRetry={templates.refetch} retrying={templates.isFetching} fallback="Could not load the templates" testId="sj-templates-error" />}
          {!templates.isLoading && !templates.isError && activeTemplates.length === 0 && (
            <p className="text-xs text-amber-700 mt-1">No {labels.kinds[form.kind]?.toLowerCase() || form.kind} template is on. Add one under Templates.</p>
          )}
          <FieldError id="sj-template-error" text={errors.template_id} />
        </div>
        <div>
          <label className="label label-req" htmlFor="sj-date">{anchorFieldLabel(form.kind)}</label>
          <input id="sj-date" type="date" className="input min-h-11 sm:min-h-0" value={form.anchor_date}
            onChange={(e) => { setDateTouched(true); set('anchor_date')(e) }} {...errProps('sj-date', errors.anchor_date)} />
          <p className="text-xs text-slate-400 mt-1">Each step is due some days before or after this day.</p>
          <FieldError id="sj-date-error" text={errors.anchor_date} />
        </div>
        <div>
          <label className="label" htmlFor="sj-buddy">Buddy <span className="font-normal text-slate-400">(optional)</span></label>
          <select id="sj-buddy" className="input min-h-11 sm:min-h-0" value={form.buddy_id} onChange={set('buddy_id')} {...errProps('sj-buddy', errors.buddy_id)}>
            <option value="">No buddy (their manager does buddy steps)</option>
            {list.filter((p) => String(p.id) !== form.employee_id).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
          </select>
          <FieldError id="sj-buddy-error" text={errors.buddy_id} />
        </div>
        <div className="sm:col-span-2 lg:col-span-1">
          <label className="label" htmlFor="sj-note">Note <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="sj-note" className="input min-h-11 sm:min-h-0" maxLength={300} placeholder="e.g. Comes from the Pune agency"
            value={form.note} onChange={set('note')} {...errProps('sj-note', errors.note)} />
          <FieldError id="sj-note-error" text={errors.note} />
        </div>
      </div>
      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="start-journey-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {formError}
        </p>
      )}
      {started && (
        <p className="text-sm text-emerald-700 flex flex-wrap items-center gap-1.5" role="status" data-testid="start-journey-done">
          <CheckCircle2 size={15} /> Started {started.template} for {started.employee?.name}.
          <Link to={`/journeys/${started.id}`} className="font-medium underline">Open the journey</Link>
        </p>
      )}
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={start.isPending} data-testid="sj-submit">
          {start.isPending ? <Loader2 size={15} className="animate-spin" /> : <RouteIcon size={15} />} {start.isPending ? 'Starting…' : 'Start Journey'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── People */

function JourneyRow({ j, labels }) {
  const { t: tr } = useI18n()
  const name = j.employee?.name || tr('journey.someone')
  return (
    <li className="px-4 py-3" data-testid={`journey-${j.id}`}>
      <div className="flex flex-col md:flex-row md:items-center gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/journeys/${j.id}`} className="font-medium text-slate-900 hover:underline min-w-0 [overflow-wrap:anywhere]">{name}</Link>
            {j.employee?.employee_code && <span className="font-mono text-xs text-slate-400" dir="ltr">#{j.employee.employee_code}</span>}
            <KindBadge kind={j.kind} labels={labels} />
            {j.status !== 'active' && <JourneyStatusBadge status={j.status} testid={`journey-status-${j.id}`} />}
          </div>
          <p className="text-xs text-slate-500 mt-0.5 [overflow-wrap:anywhere]">
            {j.template}
            {' · '}<span data-testid={`journey-anchor-${j.id}`}>{anchorText(j.kind, j.anchor_date)}</span>
            {j.buddy?.name && <> · {tr('journey.buddy', { name: j.buddy.name })}</>}
          </p>
        </div>
        <div className="md:w-60 shrink-0">
          <ProgressBar value={j.progress} label={tr('journey.progress', { name })} testid={`journey-progress-${j.id}`} />
          <p className="text-xs text-slate-500 mt-1">
            <span data-testid={`journey-open-${j.id}`}>{tr('journey.open', { n: j.open })}</span>
            {j.overdue > 0 && <> · <span className="font-medium text-red-600" data-testid={`journey-overdue-${j.id}`}>{tr('journey.overdue', { n: j.overdue })}</span></>}
          </p>
        </div>
        <Link to={`/journeys/${j.id}`} className="btn-secondary px-3 py-1.5 text-xs min-h-11 md:min-h-0 self-start md:self-auto" aria-label={tr('journey.open_aria', { name })}>
          <ExternalLink size={14} /> {tr('journey.open_btn')}
        </Link>
      </div>
    </li>
  )
}

function People({ meta, isHR }) {
  const { t: tr } = useI18n()
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('active')
  const [kind, setKind] = useState('')
  const term = useDebounced(q.trim())
  const prefill = params.get('start')
  const list = useQuery({
    queryKey: ['journeys', { status, kind, q: term }],
    queryFn: () => api.get('/api/journeys', { params: { status, kind: kind || undefined, q: term || undefined } }).then((r) => r.data),
    placeholderData: (prev) => prev,
  })
  const rows = list.data || []
  const clearPrefill = () => {
    if (!params.get('start')) return
    const n = new URLSearchParams(params)
    n.delete('start')
    setParams(n, { replace: true })
  }
  const filtered = !!(term || kind || status !== 'active')
  return (
    <div className="space-y-4">
      {isHR && <StartJourneyForm meta={meta} prefillId={prefill && /^\d+$/.test(prefill) ? Number(prefill) : null} onStarted={clearPrefill} />}

      <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_auto] gap-2" role="search">
        <div className="relative">
          <label htmlFor="jr-search" className="sr-only">{tr('journey.search')}</label>
          <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
          <input id="jr-search" type="search" className="input ps-9 min-h-11 sm:min-h-0" placeholder={tr('journey.search')} maxLength={60}
            value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div>
          <label htmlFor="jr-status" className="sr-only">{tr('common.status')}</label>
          <select id="jr-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUS_FILTERS.map((v) => <option key={v} value={v}>{tr(`journey.f.${v}`)}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="jr-kind" className="sr-only">{tr('journey.kind')}</label>
          <select id="jr-kind" className="input min-h-11 sm:min-h-0" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">{tr('journey.every')}</option>
            {meta.kinds.map((k) => <option key={k} value={k}>{meta.labels.kinds[k] || k}</option>)}
          </select>
        </div>
      </div>

      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback={tr('journey.err_list')} testId="journeys-load-error" />
      ) : rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={RouteIcon} testid="journeys-empty" title={filtered ? tr('journey.none_match') : tr('journey.none')}
            text={filtered ? tr('journey.try') : isHR ? tr('journey.start_above') : tr('journey.team_text')} />
        </div>
      ) : (
        <ul className={`card divide-y divide-slate-100 ${list.isFetching ? 'opacity-70' : ''}`} data-testid="journeys">
          {rows.map((j) => <JourneyRow key={j.id} j={j} labels={meta.labels} />)}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── My tasks */

const GROUPS = [['overdue', 'journey.g.overdue'], ['today', 'common.today'], ['week', 'journey.g.week'], ['later', 'journey.g.later']]
const OWN_KINDS = ['preboarding', 'onboarding', 'probation', 'confirmation', 'exit']
function groupOf(t, today, week) {
  if (t.overdue || t.due_date < today) return 'overdue'
  if (t.due_date === today) return 'today'
  if (t.due_date <= week) return 'week'
  return 'later'
}

/* Phase 5: what a meeting, a HelpDesk step or an outside vendor's step needs said (the meeting in the viewer's language) */
function TaskFacts({ t, isHR }) {
  const { t: tr } = useI18n()
  const { user } = useAuth()
  const c = t.config || {}
  const open = t.status === 'open' || t.status === 'blocked'
  if (t.type === 'meeting') {
    return (
      <p className="mt-1 text-xs text-slate-700 flex flex-wrap items-center gap-x-3 gap-y-0.5" data-testid={`jt-meeting-${t.id}`}>
        {c.time && <span className="inline-flex items-center gap-1"><Clock size={12} aria-hidden="true" /> <span dir="ltr">{c.time}</span> · {tr('journey.meet.minutes', { n: c.minutes || 30 })}</span>}
        {c.place && <span className="inline-flex items-center gap-1 min-w-0 [overflow-wrap:anywhere]"><MapPin size={12} className="shrink-0" aria-hidden="true" /> {tr('journey.meet.where', { place: c.place })}</span>}
      </p>
    )
  }
  if (t.type === 'helpdesk') {
    const ev = t.evidence || {}
    const asks = [c.systems?.length ? `Systems: ${c.systems.join(', ')}` : '', c.devices?.length ? `Devices: ${c.devices.join(', ')}` : ''].filter(Boolean).join(' · ')
    // Evidence is only sent to HR and the task's own people: others are not told a ticket is still to come
    const sees = isHR || (!!user && t.assignee?.id === user.id)
    return (
      <div className="mt-1 space-y-0.5 text-xs">
        {asks && <p className="text-slate-600 [overflow-wrap:anywhere]">{asks}</p>}
        {ev.ticket_id ? (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <Link to={`/help/tickets/${ev.ticket_id}`} className="inline-flex items-center gap-1 font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0"
              data-testid={`jt-ticket-${t.id}`}>
              <LifeBuoy size={12} aria-hidden="true" /> Ticket <span dir="ltr" className="font-mono">{ev.ticket_number}</span>
            </Link>
            {ev.ticket_status && <TicketStatusBadge t={{ status: ev.ticket_status }} team testid={`jt-ticket-status-${t.id}`} />}
          </p>
        ) : open && sees ? (
          <p className="text-slate-500" data-testid={`jt-ticket-wait-${t.id}`}>The ticket opens within the hour.</p>
        ) : null}
      </div>
    )
  }
  if (t.owner === 'vendor' && open) {
    const who = c.contact?.email ? c.contact : null
    return (
      <p className="mt-1 text-xs text-slate-600 flex items-start gap-1 [overflow-wrap:anywhere]" data-testid={`jt-vendor-${t.id}`}>
        <Mail size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
        {who ? <span>Their link goes to {who.name ? <>{who.name} </> : null}<span dir="ltr">({who.email})</span>; they mark it done there.</span>
          : <span>Their link goes by e-mail to the Outside Vendor contact under Owners; they mark it done there.</span>}
      </p>
    )
  }
  return null
}

function TaskCard({ t, labels, isHR }) {
  const { t: tr } = useI18n()
  const { user } = useAuth()
  const own = !!user && t.person?.id === user.id       // a step of their own onboarding: "Your onboarding", not "For <their name>"
  const kind = (labels.kinds?.[t.journey?.kind] || t.journey?.kind || 'journey').toLowerCase()
  const forText = tr('journey.for').split('{name}')
  return (
    <li className="px-4 py-3" data-testid={`jtask-${t.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <TaskStatusBadge task={t} testid={`jtask-status-${t.id}`} />
        <p className="text-sm font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{t.title}</p>
        {!t.required && <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-500">{tr('journey.optional')}</span>}
      </div>
      <p className="text-xs text-slate-500 mt-0.5">
        {own ? (
          <Link to={`/journeys/${t.journey_id}`} className="font-medium text-brand-700 hover:underline">{OWN_KINDS.includes(t.journey?.kind) ? tr(`journey.your.${t.journey.kind}`) : tr('journey.your', { kind })}</Link>
        ) : (
          <>{forText[0]}<Link to={`/journeys/${t.journey_id}`} className="font-medium text-brand-700 hover:underline">{t.person?.name || tr('journey.a_joiner')}</Link>{forText[1]}
            {' · '}{t.journey?.template}</>
        )}
        {' · '}<span className={t.overdue ? 'font-medium text-red-600' : ''}>{fmtDay(t.due_date)} ({dueText(t.due_date, t.status)})</span>
        {!own && <>{' · '}{labels.owners[t.owner] || t.owner}{isHR && !t.assignee ? (t.owner === 'vendor' ? ' (by e-mail link)' : ' (HR queue)') : ''}</>}
      </p>
      {t.help && <p className="text-xs text-slate-600 mt-1">{t.help}</p>}
      <TaskFacts t={t} isHR={isHR} />
      <TaskActions task={t} isHR={isHR} canAct />
    </li>
  )
}

function MyTasks({ meta, isHR }) {
  const { t: tr } = useI18n()
  const tasks = useQuery({
    queryKey: ['journey-tasks', 'mine'],
    queryFn: () => api.get('/api/journeys/tasks/mine').then((r) => r.data),
    refetchInterval: 120_000,
  })
  const today = todayIso()
  const week = addDays(today, 7)
  const grouped = useMemo(() => {
    const g = Object.fromEntries(GROUPS.map(([k]) => [k, []]))
    for (const t of tasks.data || []) g[groupOf(t, today, week)].push(t)
    return g
  }, [tasks.data, today, week])
  const total = (tasks.data || []).length
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">
        {isHR ? tr('journey.tasks.hr') : tr('journey.tasks.me')}
      </p>
      {tasks.isLoading ? <LoadingSpinner /> : tasks.isError ? (
        <LoadError error={tasks.error} onRetry={tasks.refetch} retrying={tasks.isFetching} fallback={tr('journey.tasks.err')} testId="jtasks-load-error" />
      ) : total === 0 ? (
        <div className="card">
          <EmptyState icon={CheckCircle2} testid="jtasks-empty" title={tr('journey.tasks.none')}
            text={tr('journey.tasks.none_text')} />
        </div>
      ) : GROUPS.filter(([k]) => grouped[k].length).map(([k, label]) => (
        <section key={k} className="space-y-2" data-testid={`jtasks-${k}`} aria-labelledby={`jtasks-${k}-title`}>
          <h2 id={`jtasks-${k}-title`} className={`text-sm font-semibold ${k === 'overdue' ? 'text-red-700' : 'text-slate-900'}`}>
            {tr(label)} <span className="font-normal text-slate-400">({grouped[k].length})</span>
          </h2>
          <ul className="card divide-y divide-slate-100">
            {grouped[k].map((t) => <TaskCard key={t.id} t={t} labels={meta.labels} isHR={isHR} />)}
          </ul>
        </section>
      ))}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── Owners */

// Phase 5: an outside vendor is a contact (name, e-mail), not a person
const VENDOR = 'vendor'
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const titleCase = (s) => String(s || '').replace(/\b\p{L}/gu, (c) => c.toUpperCase())
const toOwnersForm = (rows, roleOwners) => Object.fromEntries(roleOwners.map((o) => {
  const mine = (rows || []).filter((r) => r.owner === o)
  const all = mine.find((r) => r.location_id == null)
  return [o, {
    all: String(all?.person?.id || ''), allName: all?.contact?.name || '', allEmail: all?.contact?.email || '',
    sites: mine.filter((r) => r.location_id != null).map((r) => ({
      site: String(r.location_id), person: String(r.person?.id || ''), name: r.contact?.name || '', email: r.contact?.email || '',
    })),
  }]
}))

function OwnersForm({ initial, meta, people, sites }) {
  const qc = useQueryClient()
  const { roleOwners, labels } = meta
  const [form, setForm] = useState(() => toOwnersForm(initial, roleOwners))
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(toOwnersForm(initial, roleOwners))
  const save = useMutation({
    mutationFn: (body) => api.put('/api/journeys/owners', body).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['journey-owners'], data)
      qc.invalidateQueries({ queryKey: ['journey'] })
      qc.invalidateQueries({ queryKey: ['journey-tasks'] })
      setForm(toOwnersForm(data, roleOwners))
      setErrors({})
      setFormError('')
      toast.success('Owners saved')
    },
    onError: (e) => {
      const text = errorText(e, 'Could not save the owners')
      setFormError(text)
      toast.error(text)
    },
  })
  const setOwner = (o, patch) => setForm((f) => ({ ...f, [o]: { ...f[o], ...patch } }))
  const setSite = (o, n, patch) => setOwner(o, { sites: form[o].sites.map((s, i) => (i === n ? { ...s, ...patch } : s)) })
  const contactRow = (location, name, email) => ({ owner: VENDOR, location_id: location, contact_name: name.trim() || null, contact_email: email.trim() })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    const body = []
    for (const o of roleOwners) {
      const f = form[o]
      const seen = new Set()
      if (o === VENDOR) {
        if (f.allEmail.trim() && !EMAIL.test(f.allEmail.trim())) errs[`${o}.all`] = 'Check the e-mail address (e.g. name@example.com).'
        else if (!f.allEmail.trim() && f.allName.trim()) errs[`${o}.all`] = 'Add their e-mail, or clear the name.'
        else if (f.allEmail.trim()) body.push(contactRow(null, f.allName, f.allEmail))
        f.sites.forEach((s, n) => {
          if (!s.site && !s.name.trim() && !s.email.trim()) return
          if (!s.site || !s.email.trim()) { errs[`${o}.${n}`] = 'Choose the site and type the e-mail, or remove this row.'; return }
          if (!EMAIL.test(s.email.trim())) { errs[`${o}.${n}`] = 'Check the e-mail address (e.g. name@example.com).'; return }
          if (seen.has(s.site)) { errs[`${o}.${n}`] = 'This site is listed twice.'; return }
          seen.add(s.site)
          body.push(contactRow(Number(s.site), s.name, s.email))
        })
        continue
      }
      if (f.all) body.push({ owner: o, location_id: null, person_id: Number(f.all) })
      f.sites.forEach((s, n) => {
        if (!s.site && !s.person) return
        if (!s.site || !s.person) { errs[`${o}.${n}`] = 'Choose the site and the person, or remove this row.'; return }
        if (seen.has(s.site)) { errs[`${o}.${n}`] = 'This site is listed twice.'; return }
        seen.add(s.site)
        body.push({ owner: o, location_id: Number(s.site), person_id: Number(s.person) })
      })
    }
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate(body)
  }
  const personOptions = (people || []).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)
  const siteOptions = sites.map((x) => <option key={x.id} value={String(x.id)}>{x.name}</option>)
  return (
    <form onSubmit={submit} className="space-y-4" data-testid="owners-form" noValidate>
      <div className="space-y-3" data-testid="owners">
        {roleOwners.map((o) => {
          const label = labels.owners[o] || o
          const f = form[o]
          if (o === VENDOR) {
            return <VendorOwner key={o} f={f} label={label} siteOptions={siteOptions} hasSites={sites.length > 0} errors={errors} setOwner={setOwner} setSite={setSite} />
          }
          return (
            <section key={o} className="card p-4 space-y-3" data-testid={`owner-${o}`} aria-labelledby={`ow-${o}-title`}>
              <h3 id={`ow-${o}-title`} className="text-sm font-semibold text-slate-900">{label} Steps</h3>
              <div className="grid grid-cols-1 sm:grid-cols-[9rem_1fr] gap-2 sm:items-center">
                <label htmlFor={`ow-${o}-all`} className="text-sm text-slate-600">Everywhere</label>
                <select id={`ow-${o}-all`} className="input min-h-11 sm:min-h-0" value={f.all} onChange={(e) => setOwner(o, { all: e.target.value })}>
                  <option value="">No one set: HR's shared queue</option>
                  {personOptions}
                </select>
              </div>
              {f.sites.map((s, n) => (
                <div key={n} className="rounded-lg border border-slate-200 p-2 sm:p-0 sm:border-0" data-testid={`ow-${o}-row-${n}`}>
                  <div className="grid grid-cols-1 sm:grid-cols-[9rem_1fr_1fr_auto] gap-2 sm:items-center">
                    <span className="text-sm text-slate-600 hidden sm:block">At a site</span>
                    <div>
                      <label htmlFor={`ow-${o}-site-${n}`} className="sr-only">{label}: site {n + 1}</label>
                      <select id={`ow-${o}-site-${n}`} className="input min-h-11 sm:min-h-0" value={s.site} onChange={(e) => setSite(o, n, { site: e.target.value })}
                        {...errProps(`ow-${o}-site-${n}`, errors[`${o}.${n}`])}>
                        <option value="">Choose a site</option>
                        {sites.map((x) => <option key={x.id} value={String(x.id)}>{x.name}</option>)}
                      </select>
                    </div>
                    <div>
                      <label htmlFor={`ow-${o}-person-${n}`} className="sr-only">{label}: person at site {n + 1}</label>
                      <select id={`ow-${o}-person-${n}`} className="input min-h-11 sm:min-h-0" value={s.person} onChange={(e) => setSite(o, n, { person: e.target.value })}>
                        <option value="">Choose a person</option>
                        {personOptions}
                      </select>
                    </div>
                    <button type="button" className="p-2.5 text-slate-400 hover:text-red-600 justify-self-end" aria-label={`Remove site ${n + 1} for ${label}`}
                      onClick={() => setOwner(o, { sites: f.sites.filter((_, i) => i !== n) })}>
                      <Trash2 size={15} />
                    </button>
                  </div>
                  <FieldError id={`ow-${o}-site-${n}-error`} text={errors[`${o}.${n}`]} />
                </div>
              ))}
              <button type="button" className="btn-secondary px-3 py-1.5 text-xs min-h-11 sm:min-h-0" data-testid={`ow-${o}-add`} disabled={!sites.length}
                onClick={() => setOwner(o, { sites: [...f.sites, { site: '', person: '' }] })}>
                <Plus size={14} /> Add a Site
              </button>
            </section>
          )
        })}
      </div>
      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="owners-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {formError}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="owners-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
        {dirty && !save.isPending && <span className="text-xs text-amber-700">Unsaved changes</span>}
      </div>
    </form>
  )
}

// Phase 5: the outside vendor's contact for everywhere, and per site (name and e-mail; they get a link, no login)
function VendorOwner({ f, label, siteOptions, hasSites, errors, setOwner, setSite }) {
  const o = VENDOR
  const allErr = errors[`${o}.all`]
  const grid = 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[9rem_1fr_1fr_1fr_2.75rem] gap-2'
  return (
    <section className="card p-4 space-y-3" data-testid={`owner-${o}`} aria-labelledby={`ow-${o}-title`}>
      <div>
        <h3 id={`ow-${o}-title`} className="text-sm font-semibold text-slate-900">{titleCase(label)} Steps</h3>
        <p className="text-xs text-slate-500 mt-0.5">
          A contact outside the company, such as the landlord or a card printer. They get their step by e-mail with a secure link and
          mark it done there; no login. No contact set: the step waits in HR's shared queue.
        </p>
      </div>
      <div className={`${grid} lg:items-end`}>
        <span className="text-sm text-slate-600 sm:col-span-2 lg:pb-2">Everywhere</span>
        <div>
          <label htmlFor={`ow-${o}-all-name`} className="text-xs text-slate-500">Contact Name</label>
          <input id={`ow-${o}-all-name`} className="input min-h-11 sm:min-h-0" maxLength={120} value={f.allName} data-testid={`ow-${o}-all-name`}
            onChange={(e) => setOwner(o, { allName: e.target.value })} />
        </div>
        <div>
          <label htmlFor={`ow-${o}-all-email`} className="text-xs text-slate-500">E-mail</label>
          <input id={`ow-${o}-all-email`} type="email" dir="ltr" className="input min-h-11 sm:min-h-0 text-start" maxLength={120} value={f.allEmail}
            data-testid={`ow-${o}-all-email`} onChange={(e) => setOwner(o, { allEmail: e.target.value })} {...errProps(`ow-${o}-all-email`, allErr)} />
        </div>
      </div>
      <FieldError id={`ow-${o}-all-email-error`} text={allErr} />
      {f.sites.map((s, n) => (
        <div key={n} className="rounded-lg border border-slate-200 p-2 lg:p-0 lg:border-0" data-testid={`ow-${o}-row-${n}`}>
          <div className={`${grid} lg:items-center`}>
            <span className="text-sm text-slate-600 hidden lg:block">At a site</span>
            <div>
              <label htmlFor={`ow-${o}-site-${n}`} className="sr-only">{label}: site {n + 1}</label>
              <select id={`ow-${o}-site-${n}`} className="input min-h-11 sm:min-h-0" value={s.site} onChange={(e) => setSite(o, n, { site: e.target.value })}
                {...errProps(`ow-${o}-site-${n}`, errors[`${o}.${n}`])}>
                <option value="">Choose a site</option>
                {siteOptions}
              </select>
            </div>
            <div>
              <label htmlFor={`ow-${o}-name-${n}`} className="sr-only">{label}: contact name at site {n + 1}</label>
              <input id={`ow-${o}-name-${n}`} className="input min-h-11 sm:min-h-0" maxLength={120} placeholder="Contact name" value={s.name}
                data-testid={`ow-${o}-name-${n}`} onChange={(e) => setSite(o, n, { name: e.target.value })} />
            </div>
            <div>
              <label htmlFor={`ow-${o}-email-${n}`} className="sr-only">{label}: e-mail at site {n + 1}</label>
              <input id={`ow-${o}-email-${n}`} type="email" dir="ltr" className="input min-h-11 sm:min-h-0 text-start" maxLength={120} placeholder="E-mail" value={s.email}
                data-testid={`ow-${o}-email-${n}`} onChange={(e) => setSite(o, n, { email: e.target.value })} />
            </div>
            <button type="button" className="p-2.5 text-slate-400 hover:text-red-600 justify-self-end" aria-label={`Remove site ${n + 1} for ${label}`}
              title={`Remove site ${n + 1}`} onClick={() => setOwner(o, { sites: f.sites.filter((_, i) => i !== n) })}>
              <Trash2 size={15} />
            </button>
          </div>
          <FieldError id={`ow-${o}-site-${n}-error`} text={errors[`${o}.${n}`]} />
        </div>
      ))}
      <button type="button" className="btn-secondary px-3 py-1.5 text-xs min-h-11 sm:min-h-0" data-testid={`ow-${o}-add`} disabled={!hasSites}
        onClick={() => setOwner(o, { sites: [...f.sites, { site: '', person: '', name: '', email: '' }] })}>
        <Plus size={14} /> Add a Site
      </button>
    </section>
  )
}

function Owners({ meta }) {
  const owners = useQuery({ queryKey: ['journey-owners'], queryFn: () => api.get('/api/journeys/owners').then((r) => r.data) })
  const people = usePeople(true)
  const sites = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const failed = [owners, people, sites].find((x) => x.isError)
  const names = meta.roleOwners.filter((o) => o !== VENDOR).map((o) => meta.labels.owners[o] || o)
  const who = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0]
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">
        Who does the {who} steps. Set one person for everywhere, and a different one for a site if needed.
        No one set: the step goes to HR's shared queue. Open tasks move to the new person when you save.
      </p>
      {owners.isLoading || people.isLoading || sites.isLoading ? <LoadingSpinner /> : failed ? (
        <LoadError error={failed.error} onRetry={failed.refetch} retrying={failed.isFetching} fallback="Could not load the owners" testId="owners-load-error" />
      ) : <OwnersForm key={JSON.stringify(owners.data)} initial={owners.data} meta={meta} people={people.data} sites={sites.data || []} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── Run now */

function RunNow() {
  const qc = useQueryClient()
  const [result, setResult] = useState(null)
  const run = useMutation({
    mutationFn: () => api.post('/api/journeys/run').then((r) => r.data),
    onSuccess: (r) => {
      const text = `${r?.auto ?? 0} automatic, ${r?.reminders ?? 0} reminders, ${r?.escalations ?? 0} escalations`
      setResult(text)
      toast.success(text)
      for (const key of [['journey'], ['journeys'], ['journey-tasks'], ['inbox'], ['inbox-count']]) qc.invalidateQueries({ queryKey: key })
    },
    onError: (e) => toast.error(errorText(e, 'Could not run the reminders')),
  })
  return (
    <div className="flex flex-wrap items-center gap-3">
      {result && <span className="text-sm text-slate-600" role="status" data-testid="jr-run-result">{result}</span>}
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={run.isPending} onClick={() => run.mutate()} data-testid="jr-run"
        title="Automatic steps due today run, and reminders and escalations are sent. This also happens by itself every day.">
        {run.isPending ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} Run Reminders Now
      </button>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── page */

export default function Journeys() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const isMgr = user?.role === 'manager'
  const meta = useJourneyMeta()
  const { t: tr } = useI18n()
  const [params, setParams] = useSearchParams()
  const tabs = [
    ...(isHR || isMgr ? [['people', tr('journey.tab.people'), Users]] : []),
    ['tasks', tr('journey.tab.tasks'), ListChecks],
    ...(isHR ? [['templates', tr('journey.tab.templates'), RouteIcon], ['owners', tr('journey.tab.owners'), UserCog]] : []),
  ]
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : tabs[0][0]
  const setTab = (key) => setParams({ tab: key })
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><RouteIcon size={22} className="text-brand-600" /> {tr('journey.title')}</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {isHR ? tr('journey.sub.hr') : isMgr ? tr('journey.sub.mgr') : tr('journey.sub.me')}
          </p>
        </div>
        {isHR && <RunNow />}
      </div>
      <Tabs label={tr('journey.title')} value={tab} onChange={(key) => setTab(key)}
        tabs={tabs.map(([key, label, Icon]) => ({ id: key, label, icon: Icon, testid: `jr-tab-${key}` }))} />
      {tab === 'people' && <People meta={meta} isHR={isHR} />}
      {tab === 'tasks' && <MyTasks meta={meta} isHR={isHR} />}
      {tab === 'templates' && isHR && <JourneyTemplates meta={meta} />}
      {tab === 'owners' && isHR && <Owners meta={meta} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /journeys/:id */

function BuddyPicker({ j, isHR, user }) {
  const { t: tr } = useI18n()
  const qc = useQueryClient()
  const [buddy, setBuddy] = useState(String(j.buddy?.id || ''))
  const [err, setErr] = useState('')
  useEffect(() => { setBuddy(String(j.buddy?.id || '')) }, [j.buddy?.id])
  const people = usePeople(isHR)
  const team = useQuery({
    queryKey: ['team-members'],
    queryFn: () => api.get('/api/team/members').then((r) => r.data?.members || []),
    enabled: !isHR,
  })
  const choices = useMemo(() => {
    const base = isHR ? people.data || [] : [{ id: user?.id, name: tr('journey.me', { name: user?.name || tr('journey.me_word') }) }, ...(team.data || []).filter((p) => p.is_active !== false)]
    const list = base.filter((p) => p.id && p.id !== j.employee?.id)
    if (j.buddy && !list.some((p) => p.id === j.buddy.id)) list.push(j.buddy)
    return list
  }, [isHR, people.data, team.data, user, j.employee?.id, j.buddy, tr])
  const save = useMutation({
    mutationFn: (id) => api.put(`/api/journeys/${j.id}`, { buddy_id: id }).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['journey', String(j.id)], data)
      qc.invalidateQueries({ queryKey: ['journeys'] })
      setErr('')
      toast.success(data?.buddy ? tr('journey.buddy', { name: data.buddy.name }) : tr('journey.buddy_removed'))
    },
    onError: (e) => { const text = errorText(e, tr('journey.buddy_err')); setErr(fieldErrors(e).buddy_id || text); toast.error(text) },
  })
  const loading = isHR ? people.isLoading : team.isLoading
  // A manager only changes the buddy of their own team (the server says so too)
  if (!isHR && team.isSuccess && !(team.data || []).some((p) => p.id === j.employee?.id)) return null
  const changed = buddy !== String(j.buddy?.id || '')
  return (
    <form className="space-y-1" onSubmit={(e) => { e.preventDefault(); save.mutate(buddy ? Number(buddy) : null) }} noValidate>
      <label htmlFor="jd-buddy" className="label">{tr('journey.buddy_label')}</label>
      <div className="flex flex-wrap gap-2">
        <select id="jd-buddy" className="input flex-1 min-w-0 basis-48 min-h-11 sm:min-h-0" value={buddy} disabled={loading} onChange={(e) => { setBuddy(e.target.value); setErr('') }}
          {...errProps('jd-buddy', err)}>
          <option value="">{loading ? tr('journey.loading_people') : tr('journey.no_buddy')}</option>
          {choices.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
        </select>
        <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={!changed || save.isPending} data-testid="jd-buddy-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? tr('journey.saving') : tr('journey.save_buddy')}
        </button>
      </div>
      <p className="text-xs text-slate-400">{tr('journey.buddy_hint')}</p>
      <FieldError id="jd-buddy-error" text={err} />
    </form>
  )
}

function MoveDate({ j }) {
  const qc = useQueryClient()
  const [day, setDay] = useState(j.anchor_date)
  const [err, setErr] = useState('')
  useEffect(() => { setDay(j.anchor_date) }, [j.anchor_date])
  const save = useMutation({
    mutationFn: (d) => api.put(`/api/journeys/${j.id}`, { anchor_date: d }).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['journey', String(j.id)], data)
      for (const key of [['journeys'], ['journey-tasks'], ['inbox'], ['inbox-count'], ['employee-journeys']]) qc.invalidateQueries({ queryKey: key })
      setErr('')
      toast.success(`Moved to ${fmtDay(data?.anchor_date || day)}`)
    },
    onError: (e) => { const text = errorText(e, 'Could not move the date'); setErr(fieldErrors(e).anchor_date || text); toast.error(text) },
  })
  return (
    <form className="space-y-1" onSubmit={(e) => { e.preventDefault(); if (!day) { setErr('Pick the day.'); focusFirstError(); return } save.mutate(day) }} noValidate>
      <label htmlFor="jd-date" className="label label-req">{anchorFieldLabel(j.kind)}</label>
      <div className="flex flex-wrap gap-2">
        <input id="jd-date" type="date" className="input flex-1 min-w-0 basis-40 min-h-11 sm:min-h-0" value={day || ''} onChange={(e) => { setDay(e.target.value); setErr('') }}
          {...errProps('jd-date', err)} />
        <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={day === j.anchor_date || save.isPending} data-testid="jd-date-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <CalendarDays size={15} />} Move Date
        </button>
      </div>
      <p className="text-xs text-slate-400">Open tasks move with it; done tasks keep their dates.</p>
      <FieldError id="jd-date-error" text={err} />
    </form>
  )
}

function CancelJourney({ j }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const cancel = useMutation({
    mutationFn: (why) => api.post(`/api/journeys/${j.id}/cancel`, { note: why }).then((r) => r.data),
    onSuccess: () => {
      for (const key of [['journey'], ['journeys'], ['journey-tasks'], ['inbox'], ['inbox-count'], ['employee-journeys']]) qc.invalidateQueries({ queryKey: key })
      toast.success('Journey cancelled')
      setOpen(false)
    },
    onError: (e) => { const text = errorText(e, 'Could not cancel the journey'); setErr(fieldErrors(e).note || text); toast.error(text) },
  })
  if (!open) {
    return (
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" data-testid="jd-cancel-open" onClick={() => { setErr(''); setOpen(true) }}>
        <X size={15} /> Cancel This Journey…
      </button>
    )
  }
  return (
    <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" data-testid="jd-cancel-form" noValidate
      onSubmit={(e) => { e.preventDefault(); if (!note.trim()) { setErr('Say why it is cancelled.'); focusFirstError(); return } setErr(''); cancel.mutate(note.trim()) }}>
      <label htmlFor="jd-cancel-note" className="label label-req">Why is it cancelled?</label>
      <input id="jd-cancel-note" className="input min-h-11 sm:min-h-0" maxLength={300} autoFocus value={note} placeholder="e.g. Did not join"
        onChange={(e) => { setNote(e.target.value); setErr('') }} onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }} {...errProps('jd-cancel-note', err)} />
      <FieldError id="jd-cancel-note-error" text={err} />
      <p className="text-xs text-slate-500">Open tasks stop and no more reminders are sent. This can't be undone; start a new journey if needed.</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen(false)}>Keep It</button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" disabled={cancel.isPending} data-testid="jd-cancel-confirm">
          {cancel.isPending && <Loader2 size={15} className="animate-spin" />} Cancel Journey
        </button>
      </div>
    </form>
  )
}

function TimelineTask({ t, labels, isHR, journeyActive, journeyStatus, fieldLabels, journeyKind }) {
  const { t: tr } = useI18n()
  const state = t.overdue ? 'overdue' : t.status
  const dot = state === 'done' ? 'bg-emerald-500' : state === 'skipped' ? 'bg-slate-300' : state === 'overdue' ? 'bg-red-500' : 'bg-sky-500'
  const byLink = t.owner === 'vendor' && !t.assignee            // Phase 5: an outside vendor closes it from an e-mailed link
  return (
    <li className="relative ps-7 pb-5" data-testid={`jd-task-${t.id}`}>
      <span className={`absolute -start-2 top-1 h-3.5 w-3.5 rounded-full ring-4 ring-white ${dot}`} aria-hidden="true" />
      <p className="text-xs text-slate-500">
        <time dateTime={t.due_date} className={state === 'overdue' ? 'font-medium text-red-600' : ''}>{fmtDay(t.due_date)}</time>
        <span className="font-mono text-slate-400" dir="ltr"> · {dLabel(t.offset_days)}</span>
        {(t.status === 'open' || t.status === 'blocked') && <> · {dueText(t.due_date, t.status)}</>}
      </p>
      <div className="mt-0.5 flex flex-wrap items-center gap-2">
        <p className={`text-sm font-medium min-w-0 [overflow-wrap:anywhere] ${t.status === 'skipped' ? 'text-slate-500 line-through' : 'text-slate-900'}`}>{t.title}</p>
        <TaskStatusBadge task={t} testid={`jd-task-status-${t.id}`} />
        {!t.required && <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-500">{tr('journey.optional')}</span>}
      </div>
      <p className="text-xs text-slate-500 mt-0.5">
        {labels.owners[t.owner] || t.owner}
        {' · '}<span data-testid={`jd-task-assignee-${t.id}`} className={!t.assignee && !byLink ? 'text-amber-700' : ''}>
          {byLink ? 'By e-mail link' : assigneeText(t) || tr('journey.no_one')}
        </span>
        {' · '}{labels.types[t.type] || t.type}
      </p>
      {t.help && <p className="text-xs text-slate-600 mt-1">{t.help}</p>}
      <TaskFacts t={t} isHR={isHR} />
      <TaskEvidence task={t} fieldLabels={fieldLabels} />
      <TaskActions task={t} isHR={isHR} canAct={!!t.can_act} journeyActive={journeyActive} journeyStatus={journeyStatus} journeyKind={journeyKind} />
    </li>
  )
}

/* Phase 5: the employee's own meetings in their first days (who, where, when), in their language */
const byDayAndTime = (a, b) => (a.due_date === b.due_date ? String(a.config?.time || '').localeCompare(String(b.config?.time || '')) : a.due_date < b.due_date ? -1 : 1)

function MyMeetings({ meetings }) {
  const { t: tr, fmtDate } = useI18n()
  const today = todayIso()
  const tomorrow = addDays(today, 1)
  const chip = 'px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
  return (
    <section aria-labelledby="jd-meetings-title" className="card p-4 space-y-2" data-testid="jd-meetings">
      <div>
        <h2 id="jd-meetings-title" className="section-title mb-0 flex items-center gap-2">
          <CalendarDays size={16} className="text-brand-600" aria-hidden="true" /> {tr('journey.meet.title')}
        </h2>
        <p className="text-sm text-slate-500 mt-0.5">{tr('journey.meet.sub')}</p>
      </div>
      <ul className="divide-y divide-slate-100">
        {meetings.map((m) => {
          const c = m.config || {}
          const isDone = m.status === 'done'
          const when = m.due_date === today ? tr('journey.meet.today') : m.due_date === tomorrow ? tr('journey.meet.tomorrow') : ''
          return (
            <li key={m.id} className="py-3 space-y-1" data-testid={`jd-meeting-${m.id}`}>
              <div className="flex flex-wrap items-center gap-2">
                <p className={`text-sm font-semibold min-w-0 [overflow-wrap:anywhere] ${isDone ? 'text-slate-600' : 'text-slate-900'}`}>{m.title}</p>
                {isDone ? <span className={`${chip} bg-emerald-50 text-emerald-700`}>{tr('journey.meet.done')}</span>
                  : when && <span className={`${chip} bg-brand-50 text-brand-700`}>{when}</span>}
              </div>
              <p className="text-sm text-slate-700 flex flex-wrap items-center gap-x-3 gap-y-0.5">
                <span className="inline-flex items-center gap-1.5">
                  <CalendarDays size={14} className="text-slate-400" aria-hidden="true" />
                  <time dateTime={m.due_date}>{fmtDate(m.due_date, { weekday: 'short', day: 'numeric', month: 'short' })}</time>
                </span>
                {c.time && (
                  <span className="inline-flex items-center gap-1.5">
                    <Clock size={14} className="text-slate-400" aria-hidden="true" /> <span dir="ltr">{c.time}</span> ({tr('journey.meet.minutes', { n: c.minutes || 30 })})
                  </span>
                )}
              </p>
              {c.place && (
                <p className="text-sm text-slate-700 flex items-start gap-1.5 [overflow-wrap:anywhere]">
                  <MapPin size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" /> {tr('journey.meet.where', { place: c.place })}
                </p>
              )}
              <p className="text-sm text-slate-700 flex items-start gap-1.5">
                <UserRound size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" />
                {m.assignee?.name ? <span>{fillParts(tr('journey.meet.with'), { name: <bdi>{m.assignee.name}</bdi> })}</span> : tr('journey.meet.no_host')}
              </p>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function JourneyDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const isMgr = user?.role === 'manager'
  const meta = useJourneyMeta()
  const { t: tr } = useI18n()
  const q = useQuery({ queryKey: ['journey', String(id)], queryFn: () => api.get(`/api/journeys/${id}`).then((r) => r.data) })
  const j = q.data
  const hasValues = (j?.tasks || []).some((t) => t.evidence?.values)
  const fields = useCustomFields({ includeInactive: true, enabled: hasValues })
  const fieldLabels = Object.fromEntries((fields.data || []).map((f) => [f.key, f.label]))
  // Phase 5: the person's own view lists their meetings apart (who, where, when), the rest on the timeline
  const own = !isHR && !!user && !!j?.employee?.id && j.employee.id === user.id
  const meetings = useMemo(() => (own ? (j?.tasks || []).filter((t) => t.type === 'meeting' && t.status !== 'skipped').sort(byDayAndTime) : []), [own, j?.tasks])
  const tasks = useMemo(() => [...(j?.tasks || [])].filter((t) => !own || t.type !== 'meeting')
    .sort((a, b) => (a.due_date < b.due_date ? -1 : a.due_date > b.due_date ? 1 : 0)), [own, j?.tasks])
  // ...and its counts are of the steps they see (internal steps stay with HR)
  const counts = useMemo(() => {
    if (!own || !j) return j
    const seen = j.tasks || []
    const req = seen.filter((t) => t.required)
    return {
      open: seen.filter((t) => t.status === 'open').length, overdue: seen.filter((t) => t.overdue).length,
      progress: req.length ? Math.round((100 * req.filter((t) => t.status === 'done' || t.status === 'skipped').length) / req.length) : 100,
    }
  }, [own, j])
  const today = todayIso()
  const todayAt = tasks.findIndex((t) => t.due_date >= today)

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !j) {
    return (
      <div className="space-y-4">
        <Link to="/journeys" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11"><ArrowLeft size={16} className="rtl:rotate-180" /> {tr('journey.title')}</Link>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={tr('journey.err')} testId="journey-load-error" />
      </div>
    )
  }
  const active = j.status === 'active'
  const name = j.employee?.name || tr('journey.someone')
  const mayEdit = active && (isHR || isMgr)
  return (
    <div className="space-y-5" data-testid="journey-detail">
      <Link to={isHR || isMgr ? '/journeys' : '/journeys?tab=tasks'} className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
        <ArrowLeft size={16} className="rtl:rotate-180" /> {tr('journey.title')}
      </Link>
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="page-title min-w-0 [overflow-wrap:anywhere]" data-testid="jd-person">
            {isHR && j.employee?.id ? <Link to={`/employees/${j.employee.id}`} className="hover:underline">{name}</Link> : name}
          </h1>
          {j.employee?.employee_code && <span className="font-mono text-sm text-slate-400" dir="ltr">#{j.employee.employee_code}</span>}
          <KindBadge kind={j.kind} labels={meta.labels} />
          <JourneyStatusBadge status={j.status} testid="jd-status" />
        </div>
        <p className="text-sm text-slate-600">
          {j.template}
          {' · '}<span data-testid="jd-anchor">{anchorText(j.kind, j.anchor_date)}</span>
          {j.buddy?.name && <> · {tr('journey.buddy', { name: j.buddy.name })}</>}
        </p>
        <div className="max-w-md">
          <ProgressBar value={counts.progress} label={tr('journey.progress', { name })} testid="jd-progress" />
          <p className="text-xs text-slate-500 mt-1">
            {tr('journey.open', { n: counts.open })}
            {counts.overdue > 0 && <> · <span className="font-medium text-red-600" data-testid="jd-overdue">{tr('journey.overdue', { n: counts.overdue })}</span></>}
            {j.completed_at && <> · {tr('journey.completed', { day: fmtDay(String(j.completed_at).slice(0, 10)) })}</>}
          </p>
        </div>
        {j.note && <p className="text-sm text-slate-600 rounded-lg bg-slate-50 px-3 py-2" data-testid="jd-note">{j.status === 'cancelled' ? `${tr('journey.f.cancelled')}: ` : ''}{j.note}</p>}
        {mayEdit && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-slate-100">
            <BuddyPicker j={j} isHR={isHR} user={user} />
            {isHR && <MoveDate j={j} />}
          </div>
        )}
        {active && isHR && <CancelJourney j={j} />}
      </div>

      {meetings.length > 0 && <MyMeetings meetings={meetings} />}

      {(tasks.length > 0 || meetings.length === 0) && (
        <section aria-labelledby="jd-timeline-title" className="card p-4">
          <h2 id="jd-timeline-title" className="section-title">{tr('journey.steps')}</h2>
          {tasks.length === 0 ? <EmptyState compact icon={ListChecks} title={tr('journey.no_steps')} text={tr('journey.no_steps_text')} /> : (
            <ol className="relative border-s-2 border-slate-100 ms-2" data-testid="jd-timeline">
              {tasks.map((t, i) => (
                <TodayAware key={t.id} show={active && i === todayAt}>
                  <TimelineTask t={t} labels={meta.labels} isHR={isHR} journeyActive={active} journeyStatus={j.status} fieldLabels={fieldLabels} journeyKind={j.kind} />
                </TodayAware>
              ))}
              {active && todayAt === -1 && <TodayMarker />}
            </ol>
          )}
        </section>
      )}
    </div>
  )
}

function TodayMarker() {
  const { t: tr } = useI18n()
  return (
    <li className="relative ps-7 pb-4" aria-label={tr('common.today')} data-testid="jd-today">
      <span className="absolute -start-2 top-1.5 h-0.5 w-6 bg-brand-500" aria-hidden="true" />
      <span className="text-[11px] font-semibold uppercase tracking-wider text-brand-700">{tr('common.today')}</span>
    </li>
  )
}
function TodayAware({ show, children }) {
  return <>{show && <TodayMarker />}{children}</>
}
