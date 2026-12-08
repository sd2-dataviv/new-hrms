import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Workflow as WorkflowIcon, UserCheck, BellRing, Zap, Plus, Pencil, Trash2, Loader2, X, Play, History,
  AlertTriangle, Sparkles, CalendarRange,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import { timeAgo } from './Inbox'
import { confirmDiscard, focusFirstError } from '../services/validate'
import EmptyState from '../components/EmptyState'

/* Phase 10 C: Workflow.
 *   Stand-in            a manager (or HR for them) names who approves for the team while away
 *   Approval reminders  HR: hours before the approver is reminded, then the skip-level manager and HR are told
 *   Automations         HR: "when this happens (and these match), notify / make a task" rules
 * The server checks every rule again; this page only helps people get it right first time. */

function FieldError({ id, text }) {
  if (!text) return null
  return <p id={id} className="field-error" role="alert">{text}</p>
}

const errProps = (id, text) => (text ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {})
// errors['actions.0.title'] or a deeper one such as 'conditions.0.value.str'
const errAt = (errors, key) => errors[key] || Object.entries(errors).find(([k]) => k.startsWith(`${key}.`))?.[1]

const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const addDays = (iso, n) => { const d = new Date(`${iso}T00:00:00`); d.setDate(d.getDate() + n); return isoDay(d) }
const daysBetween = (a, b) => Math.round((new Date(`${b}T00:00:00`) - new Date(`${a}T00:00:00`)) / 86400000)
function fmtDay(iso) {
  if (!iso) return ''
  const d = new Date(`${iso}T00:00:00`)
  if (Number.isNaN(d.getTime())) return iso
  const opts = { day: 'numeric', month: 'short', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) }
  return d.toLocaleDateString(undefined, opts)
}

/* ─────────────────────────────────────────────────────────────── Stand-in */

const STATUS = {
  active: ['Active', 'bg-emerald-50 text-emerald-700'],
  upcoming: ['Upcoming', 'bg-sky-50 text-sky-700'],
  ended: ['Ended', 'bg-slate-100 text-slate-500'],
  revoked: ['Revoked', 'bg-red-50 text-red-700'],
}
const STATUS_RANK = { active: 0, upcoming: 1, ended: 2, revoked: 3 }
function standInStatus(d, today) {
  if (d.revoked) return 'revoked'
  if (d.active) return 'active'
  return d.start_date > today ? 'upcoming' : 'ended'
}

// Managers and HR who are still here: the people who can stand in
function useApprovers() {
  return useQuery({
    queryKey: ['workflow-approvers'],
    queryFn: () => api.get('/api/workflow/approvers').then((r) => r.data),
    staleTime: 60_000,
  })
}

const personLine = (p) => [p.name, p.designation, p.department].filter(Boolean).join(' · ')

function StandInForm({ user, isHR }) {
  const qc = useQueryClient()
  const today = isoDay(new Date())
  const blank = () => ({ delegate_id: '', delegator_id: '', start_date: today, end_date: addDays(today, 7), note: '' })
  const [form, setForm] = useState(blank)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const approvers = useApprovers()
  const people = approvers.data || []
  const forId = Number(form.delegator_id || user?.id)
  const delegateChoices = people.filter((p) => p.id !== forId)

  const add = useMutation({
    mutationFn: (body) => api.post('/api/workflow/delegations', body).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['delegations'] })
      toast.success('Stand-in set')
      setForm(blank())
      setErrors({})
      setFormError('')
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      setErrors(fe)
      const text = errorText(e, 'Could not set the stand-in')
      setFormError(['delegate_id', 'delegator_id', 'start_date', 'end_date', 'note'].some((k) => fe[k]) ? '' : text)
      toast.error(text)
      focusFirstError()
    },
  })

  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: '' })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!form.delegate_id) errs.delegate_id = 'Choose who will approve while you are away.'
    if (!form.start_date) errs.start_date = 'Pick the first day.'
    if (!form.end_date) errs.end_date = 'Pick the last day.'
    else if (form.start_date && form.end_date < form.start_date) errs.end_date = 'The last day is before the first day.'
    else if (form.end_date < today) errs.end_date = 'The last day is in the past.'
    else if (form.start_date && daysBetween(form.start_date, form.end_date) > 180) errs.end_date = 'At most 180 days at a time.'
    if (form.delegator_id && form.delegator_id === form.delegate_id) errs.delegate_id = 'Choose someone other than the manager who is away.'
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const body = { delegate_id: Number(form.delegate_id), start_date: form.start_date, end_date: form.end_date, note: form.note.trim() || null }
    if (isHR && form.delegator_id) body.delegator_id = Number(form.delegator_id)
    add.mutate(body)
  }
  const days = form.start_date && form.end_date && form.end_date >= form.start_date ? daysBetween(form.start_date, form.end_date) + 1 : 0

  return (
    <form onSubmit={submit} className="card p-4 space-y-3" data-testid="delegation-form" noValidate>
      <p className="text-sm font-semibold text-slate-900 flex items-center gap-2"><UserCheck size={16} className="text-brand-600" /> Set a Stand-in</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {isHR && (
          <div className="sm:col-span-2">
            <label className="label" htmlFor="dl-delegator">For manager <span className="font-normal text-slate-400">(optional: leave as yourself, or set one up for a manager)</span></label>
            <select id="dl-delegator" className="input" value={form.delegator_id} {...errProps('dl-delegator', errors.delegator_id)}
              onChange={(e) => setForm((f) => ({ ...f, delegator_id: e.target.value, delegate_id: f.delegate_id === e.target.value ? '' : f.delegate_id }))}>
              <option value="">Myself ({user?.name || 'me'})</option>
              {people.filter((p) => p.id !== user?.id).map((p) => <option key={p.id} value={String(p.id)}>{personLine(p)}</option>)}
            </select>
            <FieldError id="dl-delegator-error" text={errors.delegator_id} />
          </div>
        )}
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor="dl-delegate">Who approves instead</label>
          <select id="dl-delegate" className="input" value={form.delegate_id} onChange={set('delegate_id')} disabled={approvers.isLoading}
            {...errProps('dl-delegate', errors.delegate_id)}>
            <option value="">{approvers.isLoading ? 'Loading people…' : 'Choose a manager or HR'}</option>
            {delegateChoices.map((p) => <option key={p.id} value={String(p.id)}>{personLine(p)}</option>)}
          </select>
          <p className="text-xs text-slate-400 mt-1">Only a manager or someone in HR can stand in.</p>
          {approvers.isError && <p className="text-xs text-red-600 mt-1" role="alert">{errorText(approvers.error, 'Could not load the list of people')}</p>}
          <FieldError id="dl-delegate-error" text={errors.delegate_id} />
        </div>
        <div>
          <label className="label label-req" htmlFor="dl-start">From</label>
          <input id="dl-start" type="date" className="input" value={form.start_date} min={today} onChange={set('start_date')}
            {...errProps('dl-start', errors.start_date)} />
          <FieldError id="dl-start-error" text={errors.start_date} />
        </div>
        <div>
          <label className="label label-req" htmlFor="dl-end">To <span className="font-normal text-slate-400">(last day, included)</span></label>
          <input id="dl-end" type="date" className="input" value={form.end_date} min={form.start_date || today} onChange={set('end_date')}
            {...errProps('dl-end', errors.end_date)} />
          <FieldError id="dl-end-error" text={errors.end_date} />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="dl-note">Note <span className="font-normal text-slate-400">(optional, they see this)</span></label>
          <input id="dl-note" className="input" maxLength={200} placeholder="e.g. On leave; call me only for safety issues"
            value={form.note} onChange={set('note')} {...errProps('dl-note', errors.note)} />
          <FieldError id="dl-note-error" text={errors.note} />
        </div>
      </div>
      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="delegation-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {formError}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500">{days > 0 ? `${days} day${days === 1 ? '' : 's'}` : ''}</p>
        <button type="submit" className="btn-primary" disabled={add.isPending}>
          {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <UserCheck size={15} />} {add.isPending ? 'Saving…' : 'Set Stand-in'}
        </button>
      </div>
    </form>
  )
}

function StandIn({ user, isHR }) {
  const qc = useQueryClient()
  const today = isoDay(new Date())
  const list = useQuery({ queryKey: ['delegations'], queryFn: () => api.get('/api/workflow/delegations').then((r) => r.data) })
  const end = useMutation({
    mutationFn: (d) => api.delete(`/api/workflow/delegations/${d.id}`),
    onSuccess: () => toast.success('Stand-in ended'),
    onError: (e) => toast.error(errorText(e, 'Could not end the stand-in')),
    onSettled: () => qc.invalidateQueries({ queryKey: ['delegations'] }),
  })
  const rows = useMemo(() => (list.data || [])
    .map((d) => ({ ...d, status: standInStatus(d, today) }))
    .sort((a, b) => STATUS_RANK[a.status] - STATUS_RANK[b.status]), [list.data, today])
  const who = (p) => (p?.id === user?.id ? 'You' : p?.name || 'Someone')

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">While you are away, someone else approves for your team. Leave, overtime and correction requests from your team show in their Inbox for those days.</p>
      <StandInForm user={user} isHR={isHR} />
      <div className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-900">{isHR ? 'All Stand-ins' : 'Your Stand-ins'}</h2>
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the stand-ins" testId="delegations-load-error" />
        ) : rows.length === 0 ? (
          <div className="card">
            <EmptyState icon={CalendarRange} testid="delegations-empty" title="No Stand-ins Yet"
              text="Going on leave? Set one above so your team's requests don't wait." />
          </div>
        ) : (
          <ul className="card divide-y divide-slate-100" data-testid="delegations">
            {rows.map((d) => {
              const [label, tone] = STATUS[d.status]
              const mayEnd = (isHR || d.delegator?.id === user?.id) && ['active', 'upcoming'].includes(d.status)
              const ending = end.isPending && end.variables?.id === d.id
              const delegateName = d.delegate?.name || 'Someone'
              return (
                <li key={d.id} className={`flex flex-col sm:flex-row sm:items-center gap-3 px-4 py-3 ${['ended', 'revoked'].includes(d.status) ? 'opacity-70' : ''}`}
                  data-testid={`delegation-${d.id}`}>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${tone}`} data-testid={`delegation-status-${d.id}`}>{label}</span>
                      <p className="text-sm text-slate-900 min-w-0 [overflow-wrap:anywhere]">
                        <span className="font-medium">{who(d.delegate)}</span>
                        {d.delegate?.id === user?.id ? ' stand in for ' : ' stands in for '}
                        <span className="font-medium">{d.delegator?.id === user?.id ? 'you' : d.delegator?.name || 'someone'}</span>
                      </p>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5 [overflow-wrap:anywhere]">
                      {fmtDay(d.start_date)} – {fmtDay(d.end_date)}
                      {d.note && <> · <span className="italic">{d.note}</span></>}
                    </p>
                  </div>
                  {mayEnd && (
                    <button type="button" className="btn-secondary px-3 py-1.5 text-xs self-start sm:self-auto" disabled={ending}
                      aria-label={`End stand-in ${delegateName}`} onClick={() => end.mutate(d)}>
                      {ending ? <Loader2 size={14} className="animate-spin" /> : <X size={14} />} {d.status === 'upcoming' ? 'Cancel' : 'End Now'}
                    </button>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── Approval reminders */

const KINDS = [['leave', 'Leave'], ['overtime', 'Overtime'], ['correction', 'Corrections'],
  ['expense', 'Expense claims (manager)'], ['expense_hr', 'Expense claims (HR / Finance)'],
  ['travel', 'Travel (manager)'], ['travel_hr', 'Travel (HR / Finance)'], ['headcount_plan', 'Headcount plans']]
const toSlaForm = (data) => Object.fromEntries(KINDS.map(([k]) => [k, {
  remind: String(data?.[k]?.remind_hours ?? ''), escalate: String(data?.[k]?.escalate_hours ?? ''),
}]))
const hoursOk = (v) => /^\d+$/.test(String(v).trim()) && Number(v) >= 1 && Number(v) <= 720

function SlaForm({ initial }) {
  const qc = useQueryClient()
  const [form, setForm] = useState(() => toSlaForm(initial))
  const [errors, setErrors] = useState({})          // kind -> { remind, escalate, row }
  const [formError, setFormError] = useState('')
  const [lastRun, setLastRun] = useState(null)
  const dirty = JSON.stringify(form) !== JSON.stringify(toSlaForm(initial))

  const save = useMutation({
    mutationFn: (body) => api.put('/api/workflow/sla', body).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['workflow-sla'], data)
      setForm(toSlaForm(data))
      setErrors({})
      setFormError('')
      toast.success('Reminder times saved')
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      const byKind = {}
      for (const [k] of KINDS) {
        const msg = errAt(fe, k)
        if (msg) byKind[k] = { row: msg }
      }
      setErrors(byKind)
      const text = errorText(e, 'Could not save the reminder times')
      setFormError(Object.keys(byKind).length ? '' : text)
      toast.error(text)
    },
  })
  const run = useMutation({
    mutationFn: () => api.post('/api/workflow/sla/run').then((r) => r.data),
    onSuccess: (r) => {
      const text = `${r?.reminders ?? 0} reminder(s), ${r?.escalations ?? 0} escalation(s) sent`
      setLastRun(text)
      toast.success(text)
      qc.invalidateQueries({ queryKey: ['inbox'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not send the reminders')),
  })

  const setCell = (kind, key, value) => {
    setForm((f) => ({ ...f, [kind]: { ...f[kind], [key]: value } }))
    setErrors((x) => (x[kind] ? { ...x, [kind]: { ...x[kind], [key]: '', row: '' } } : x))
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const [k] of KINDS) {
      const { remind, escalate } = form[k]
      const row = {}
      if (!hoursOk(remind)) row.remind = 'Whole hours, 1 to 720.'
      if (!hoursOk(escalate)) row.escalate = 'Whole hours, 1 to 720.'
      if (!row.remind && !row.escalate && Number(escalate) <= Number(remind)) row.escalate = 'Must be more hours than the reminder.'
      if (Object.keys(row).length) errs[k] = row
    }
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate(Object.fromEntries(KINDS.map(([k]) => [k, { remind_hours: Number(form[k].remind), escalate_hours: Number(form[k].escalate) }])))
  }

  return (
    <form onSubmit={submit} className="space-y-4" data-testid="sla-form" noValidate>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full sm:min-w-[560px] text-sm">
          <thead className="table-head">
            <tr>
              <th className="px-4 py-3 text-start font-medium">Request</th>
              <th className="px-4 py-3 text-start font-medium">Remind the Approver After (Hours)</th>
              <th className="px-4 py-3 text-start font-medium">Tell the Skip-level Manager and HR After (Hours)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {KINDS.map(([k, label]) => {
              const err = errors[k] || {}
              const r = form[k].remind || '…'
              const x = form[k].escalate || '…'
              return (
                <tr key={k} data-testid={`sla-${k}`} className={err.row || err.remind || err.escalate ? 'bg-red-50/40' : ''}>
                  <td className="px-4 py-3 align-top">
                    <p className="font-medium text-slate-900">{label}</p>
                    <p className="text-xs text-slate-500 mt-0.5 max-w-xs" data-testid={`sla-${k}-explain`}>
                      After {r} hours the approver is reminded; after {x} hours the skip-level manager and HR are told.
                    </p>
                    {err.row && <p className="text-xs text-red-600 mt-1" role="alert">{err.row}</p>}
                  </td>
                  <td className="px-4 py-3 align-top">
                    <label htmlFor={`sla-${k}-remind`} className="sr-only">{label}: remind the approver after (hours)</label>
                    <input id={`sla-${k}-remind`} type="number" inputMode="numeric" min={1} max={720} step={1} className="input w-28"
                      value={form[k].remind} onChange={(e) => setCell(k, 'remind', e.target.value)} {...errProps(`sla-${k}-remind`, err.remind)} />
                    <FieldError id={`sla-${k}-remind-error`} text={err.remind} />
                  </td>
                  <td className="px-4 py-3 align-top">
                    <label htmlFor={`sla-${k}-escalate`} className="sr-only">{label}: tell the skip-level manager and HR after (hours)</label>
                    <input id={`sla-${k}-escalate`} type="number" inputMode="numeric" min={1} max={720} step={1} className="input w-28"
                      value={form[k].escalate} onChange={(e) => setCell(k, 'escalate', e.target.value)} {...errProps(`sla-${k}-escalate`, err.escalate)} />
                    <FieldError id={`sla-${k}-escalate-error`} text={err.escalate} />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="sla-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {formError}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn-primary" disabled={save.isPending}>
          {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
        {dirty && !save.isPending && <span className="text-xs text-amber-700">Unsaved changes</span>}
        <div className="ms-auto flex flex-wrap items-center gap-3">
          {lastRun && <span className="text-sm text-slate-600" data-testid="sla-run-result" role="status">{lastRun}</span>}
          <button type="button" className="btn-secondary" disabled={run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} Run Now
          </button>
        </div>
      </div>
    </form>
  )
}

function Reminders() {
  const sla = useQuery({ queryKey: ['workflow-sla'], queryFn: () => api.get('/api/workflow/sla').then((r) => r.data) })
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">
        When a request waits too long, the approver gets a reminder. If it still waits, the approver's own manager and HR are told.
        Each request gets each message once. This is checked automatically every 30 minutes; <span className="font-medium">Run Now</span> checks straight away.
      </p>
      {sla.isLoading ? <LoadingSpinner /> : sla.isError ? (
        <LoadError error={sla.error} onRetry={sla.refetch} retrying={sla.isFetching} fallback="Could not load the reminder times" testId="sla-load-error" />
      ) : <SlaForm initial={sla.data} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── Automations */

const OPS = [['eq', 'is'], ['ne', 'is not'], ['in', 'is one of'], ['contains', 'contains'],
  ['gte', 'is at least'], ['lte', 'is at most'], ['gt', 'is more than'], ['lt', 'is less than']]
const OP_LABEL = Object.fromEntries(OPS)
const NUMERIC_OPS = ['gte', 'lte', 'gt', 'lt']
const RECIPIENTS = [['employee', 'The employee'], ['manager', 'Their manager'], ['hr', 'HR']]
const TO_PHRASE = { employee: 'the employee', manager: 'their manager', hr: 'HR' }
const PRIORITIES = [['low', 'Low'], ['medium', 'Medium'], ['high', 'High']]
const EVENT_PHRASE = {
  'punch.created': 'someone punches in or out',
  'punch.flagged': 'a punch is flagged',
  'leave.requested': 'someone asks for leave',
  'leave.decided': 'a leave request is approved or rejected',
  'correction.decided': 'a correction is approved or rejected',
  'overtime.decided': 'overtime is approved or rejected',
  'timesheet.signed': "a month's timesheets are signed off",
  'payroll.finalised': 'payroll is finalised',
  'employee.created': 'a new employee is added',
  'employee.updated': "an employee's details change",
  'employee.deactivated': 'an employee leaves',
  'device.offline': 'a camera or machine goes offline',
  'device.online': 'a camera or machine is back online',
  'safety.reported': 'a safety incident is reported',
}
const fieldLabel = (f) => String(f || '').replace(/_/g, ' ')
const eventPhrase = (event, events) => EVENT_PHRASE[event]
  || (events.find((e) => e.event === event)?.label || event || 'something happens').replace(/^./, (c) => c.toLowerCase())

const blankCond = () => ({ field: '', op: 'eq', value: '', custom: false })
const blankAction = (type = 'notify') => ({ type, to: 'hr', title: '', message: '', due_in_days: '', priority: 'medium', link: '' })
const blankRule = () => ({ name: '', event: '', conditions: [], actions: [blankAction()], is_active: true })

const TEMPLATES = [
  {
    key: 'new-joiner', label: 'New joiner: task for HR to issue ID card',
    rule: {
      name: 'New joiner: issue ID card', event: 'employee.created', conditions: [],
      actions: [{ type: 'task', to: 'hr', title: 'Issue ID card to {name}', priority: 'medium', due_in_days: '2',
        message: '{name} ({employee_code}) joined {department} as {designation}. Issue the ID card and safety kit.' }],
    },
  },
  {
    key: 'long-leave', label: 'Long leave (3+ days): tell HR',
    rule: {
      name: 'Long leave: tell HR', event: 'leave.requested', conditions: [{ field: 'days', op: 'gte', value: '3' }],
      actions: [{ type: 'notify', to: 'hr', title: 'Long leave asked: {days} days', link: '/leaves',
        message: 'Employee {employee_code} asked for {days} days of {leave_type} leave, {start_date} to {end_date}.' }],
    },
  },
  {
    key: 'safety', label: 'Safety incident: notify HR',
    rule: {
      name: 'Safety incident: notify HR', event: 'safety.reported', conditions: [],
      actions: [{ type: 'notify', to: 'hr', title: 'Safety incident: {kind_label}', message: 'At {location}: {description}', link: '/shop-floor?tab=safety' }],
    },
  },
]

const toForm = (r) => ({
  name: r.name || '', event: r.event || '', is_active: r.is_active !== false,
  conditions: (r.conditions || []).map((c) => ({
    ...blankCond(), field: c.field || '', op: c.op || 'eq',
    value: Array.isArray(c.value) ? c.value.join(', ') : String(c.value ?? ''),
  })),
  actions: (r.actions?.length ? r.actions : [blankAction()]).map((a) => ({
    ...blankAction(a.type || 'notify'), ...a,
    message: a.message || '', link: a.link || '', priority: a.priority || 'medium',
    due_in_days: a.due_in_days === null || a.due_in_days === undefined ? '' : String(a.due_in_days),
  })),
})

function toBody(form) {
  return {
    name: form.name.trim(),
    conditions: form.conditions.map((c) => ({
      field: c.field.trim(), op: c.op,
      value: c.op === 'in' ? c.value.split(',').map((s) => s.trim()).filter(Boolean) : c.value.trim(),
    })),
    actions: form.actions.map((a) => {
      const out = { type: a.type, to: a.to, title: a.title.trim() }
      if (a.message.trim()) out.message = a.message.trim()
      if (a.type === 'task') {
        if (String(a.due_in_days).trim() !== '') out.due_in_days = Number(a.due_in_days)
        out.priority = a.priority || 'medium'
      } else if (a.link.trim()) out.link = a.link.trim()
      return out
    }),
    is_active: form.is_active,
  }
}

function validateRule(form, isNew) {
  const e = {}
  if (form.name.trim().length < 2) e.name = 'Give it a name (at least 2 letters).'
  if (isNew && !form.event) e.event = 'Choose what starts it.'
  form.conditions.forEach((c, i) => {
    if (!c.field.trim()) e[`conditions.${i}.field`] = 'Choose a detail, or remove this condition.'
    if (!c.value.trim()) e[`conditions.${i}.value`] = 'Enter a value.'
    else if (NUMERIC_OPS.includes(c.op) && Number.isNaN(Number(c.value.trim()))) e[`conditions.${i}.value`] = 'Enter a number.'
  })
  if (!form.actions.length) e.actions = 'Add at least one action.'
  form.actions.forEach((a, i) => {
    if (a.title.trim().length < 2) e[`actions.${i}.title`] = 'Enter a title (at least 2 letters).'
    if (a.type === 'task' && String(a.due_in_days).trim() !== '') {
      const n = Number(a.due_in_days)
      if (!Number.isInteger(n) || n < 0 || n > 365) e[`actions.${i}.due_in_days`] = 'Whole days, 0 to 365.'
    }
    if (a.type === 'notify' && a.link.trim() && !a.link.trim().startsWith('/')) e[`actions.${i}.link`] = 'Start with / (a page in this app, e.g. /leaves).'
  })
  return e
}

const valueText = (c) => (Array.isArray(c.value) ? c.value.join(', ') : String(c.value ?? ''))
function previewText(form, events) {
  const conds = form.conditions.filter((c) => c.field.trim())
    .map((c) => `${fieldLabel(c.field.trim())} ${OP_LABEL[c.op] || c.op} ${valueText(c).trim() || '…'}`)
  const acts = form.actions.map((a) => (a.type === 'task' ? `create a task for ${TO_PHRASE[a.to]}` : `notify ${TO_PHRASE[a.to]}`))
  return `When ${form.event ? eventPhrase(form.event, events) : '…'}${conds.length ? ` and ${conds.join(' and ')}` : ''}: ${acts.join(', ') || '…'}`
}

// Which server error keys this form shows next to an input
const SHOWN = /^(name|event|actions|conditions)$|^conditions\.\d+\.(field|op|value)(\.|$)|^actions\.\d+\.(type|to|title|message|due_in_days|priority|link)(\.|$)/

function Builder({ mode, ruleId, initial, events, onClose }) {
  const qc = useQueryClient()
  const isNew = mode === 'new'
  const [form, setForm] = useState(initial)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(initial)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const lastText = useRef({ i: 0, key: 'title' })
  const ref = useRef(null)
  useEffect(() => { ref.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' }); document.getElementById('au-name')?.focus({ preventScroll: true }) }, [])

  const ev = events.find((e) => e.event === form.event)
  const fields = ev?.fields || []
  const aboutOne = fields.includes('employee_id')

  const save = useMutation({
    mutationFn: (body) => (isNew ? api.post('/api/workflow/automations', body) : api.put(`/api/workflow/automations/${ruleId}`, body)).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['automations'] })
      toast.success('Automation saved')
      onClose()
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      setErrors(fe)
      const text = errorText(e, 'Could not save the automation')
      const hidden = Object.keys(fe).filter((k) => !SHOWN.test(k))
      setFormError(Object.keys(fe).length && !hidden.length ? '' : hidden.length ? hidden.map((k) => `${fieldLabel(k)}: ${fe[k]}`).join('; ') : text)
      toast.error(text)
      focusFirstError()
    },
  })

  const setCond = (i, patch) => setForm((f) => ({ ...f, conditions: f.conditions.map((c, j) => (j === i ? { ...c, ...patch } : c)) }))
  const setAction = (i, patch) => setForm((f) => ({ ...f, actions: f.actions.map((a, j) => (j === i ? { ...a, ...patch } : a)) }))
  const removeAt = (key, i) => setForm((f) => ({ ...f, [key]: f[key].filter((_, j) => j !== i) }))

  // Put {field} where the cursor was in the last title / message typed in
  const insert = (field) => {
    const { i, key } = lastText.current
    const a = form.actions[i] || form.actions[0]
    if (!a) return
    const idx = form.actions[i] ? i : 0
    const el = document.getElementById(`au-act-${key}-${idx}`)
    const cur = a[key] || ''
    const token = `{${field}}`
    const start = el && typeof el.selectionStart === 'number' ? el.selectionStart : cur.length
    const end = el && typeof el.selectionEnd === 'number' ? el.selectionEnd : cur.length
    const next = (cur.slice(0, start) + token + cur.slice(end)).slice(0, key === 'title' ? 200 : 500)
    setAction(idx, { [key]: next })
    requestAnimationFrame(() => {
      if (!el) return
      el.focus()
      const p = Math.min(start + token.length, next.length)
      try { el.setSelectionRange(p, p) } catch { /* not a text input */ }
    })
  }
  const remember = (i, key) => () => { lastText.current = { i, key } }

  const submit = (e) => {
    e.preventDefault()
    const errs = validateRule(form, isNew)
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const body = toBody(form)
    if (isNew) body.event = form.event
    save.mutate(body)
  }

  return (
    <form ref={ref} onSubmit={submit} className="card p-4 space-y-5 scroll-mt-4" data-testid="automation-form" noValidate>
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-semibold text-slate-900 flex items-center gap-2 min-w-0 [overflow-wrap:anywhere]">
          <Zap size={16} className="text-brand-600 shrink-0" /> {isNew ? 'New Automation' : `Edit ${initial.name}`}
        </p>
        <button type="button" onClick={close} aria-label="Close" className="p-1 text-slate-400 hover:text-slate-600"><X size={18} /></button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="label label-req" htmlFor="au-name">Name</label>
          <input id="au-name" className="input" maxLength={120} placeholder="e.g. Long leave: tell HR"
            value={form.name} onChange={(e) => { setForm({ ...form, name: e.target.value }); setErrors((x) => ({ ...x, name: undefined })) }} {...errProps('au-name', errors.name)} />
          <FieldError id="au-name-error" text={errors.name} />
        </div>
        <div>
          <label className={`label ${isNew ? 'label-req' : ''}`} htmlFor="au-event">When this happens</label>
          <select id="au-event" className="input" value={form.event} disabled={!isNew}
            onChange={(e) => { setForm({ ...form, event: e.target.value }); setErrors((x) => ({ ...x, event: undefined })) }} {...errProps('au-event', errors.event)}>
            <option value="">Choose an event</option>
            {events.map((x) => <option key={x.event} value={x.event}>{x.label}</option>)}
          </select>
          {!isNew && <p className="text-xs text-slate-400 mt-1">The event can't be changed. To react to something else, make a new automation.</p>}
          <FieldError id="au-event-error" text={errors.event} />
        </div>
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-800">Only if <span className="font-normal text-slate-400">(optional: leave empty to run every time)</span></legend>
        {form.conditions.length === 0 && <p className="text-xs text-slate-400">No conditions: it runs every time the event happens.</p>}
        {form.conditions.map((c, i) => {
          const asText = c.custom || fields.length === 0 || (c.field && !fields.includes(c.field))
          const fErr = errAt(errors, `conditions.${i}.field`)
          const oErr = errAt(errors, `conditions.${i}.op`)
          const vErr = errAt(errors, `conditions.${i}.value`)
          return (
            <div key={i} className="rounded-lg border border-slate-200 p-3" data-testid={`au-cond-${i}`}>
              <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr_auto] gap-2 items-start">
                <div>
                  <label className="sr-only" htmlFor={`au-cond-field-${i}`}>Condition {i + 1}: detail</label>
                  {asText ? (
                    <input id={`au-cond-field-${i}`} className="input" maxLength={60} placeholder="Detail, e.g. department" dir="ltr"
                      value={c.field} onChange={(e) => setCond(i, { field: e.target.value })} {...errProps(`au-cond-field-${i}`, fErr)} />
                  ) : (
                    <select id={`au-cond-field-${i}`} className="input" value={c.field} {...errProps(`au-cond-field-${i}`, fErr)}
                      onChange={(e) => (e.target.value === '__other' ? setCond(i, { custom: true, field: '' }) : setCond(i, { field: e.target.value, custom: false }))}>
                      <option value="">Choose a detail</option>
                      {fields.map((f) => <option key={f} value={f}>{fieldLabel(f)}</option>)}
                      <option value="__other">Other (type it)</option>
                    </select>
                  )}
                  {asText && fields.length > 0 && (
                    <button type="button" className="text-xs text-brand-700 hover:underline mt-1" onClick={() => setCond(i, { custom: false, field: '' })}>
                      Choose from the List
                    </button>
                  )}
                  <FieldError id={`au-cond-field-${i}-error`} text={fErr} />
                </div>
                <div>
                  <label className="sr-only" htmlFor={`au-cond-op-${i}`}>Condition {i + 1}: how to compare</label>
                  <select id={`au-cond-op-${i}`} className="input sm:w-36" value={c.op} onChange={(e) => setCond(i, { op: e.target.value })}
                    {...errProps(`au-cond-op-${i}`, oErr)}>
                    {OPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                  <FieldError id={`au-cond-op-${i}-error`} text={oErr} />
                </div>
                <div>
                  <label className="sr-only" htmlFor={`au-cond-value-${i}`}>Condition {i + 1}: value</label>
                  <input id={`au-cond-value-${i}`} className="input" maxLength={200}
                    inputMode={NUMERIC_OPS.includes(c.op) ? 'decimal' : undefined}
                    placeholder={c.op === 'in' ? 'e.g. Paint, Welding (comma between)' : NUMERIC_OPS.includes(c.op) ? 'A number, e.g. 3' : 'e.g. Paint'}
                    value={c.value} onChange={(e) => setCond(i, { value: e.target.value })} {...errProps(`au-cond-value-${i}`, vErr)} />
                  <FieldError id={`au-cond-value-${i}-error`} text={vErr} />
                </div>
                <button type="button" className="p-2 text-slate-400 hover:text-red-600 justify-self-end" aria-label={`Remove condition ${i + 1}`}
                  onClick={() => removeAt('conditions', i)}>
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
          )
        })}
        <button type="button" className="btn-secondary px-3 py-1.5 text-xs" disabled={form.conditions.length >= 10}
          onClick={() => setForm((f) => ({ ...f, conditions: [...f.conditions, blankCond()] }))}>
          <Plus size={14} /> Add Condition
        </button>
        {errors.conditions && <p className="text-xs text-red-600">{errors.conditions}</p>}
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-800">Then</legend>
        {fields.length > 0 && (
          <div className="rounded-lg bg-slate-50 px-3 py-2" data-testid="au-fields">
            <p className="text-xs text-slate-500">Details from the event you can use in a title or message. Click one to add it where you were typing:</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {fields.map((f) => (
                <button key={f} type="button" dir="ltr" data-testid={`au-chip-${f}`} aria-label={`Insert ${f}`}
                  className="rounded-full border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-slate-700 hover:border-brand-400 hover:text-brand-700"
                  onMouseDown={(e) => e.preventDefault()} onClick={() => insert(f)}>
                  {`{${f}}`}
                </button>
              ))}
            </div>
          </div>
        )}
        {form.actions.map((a, i) => {
          const err = (k) => errAt(errors, `actions.${i}.${k}`)
          return (
            <div key={i} className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid={`au-act-${i}`}>
              <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-2 items-start">
                <div>
                  <label className="label" htmlFor={`au-act-type-${i}`}>Do this</label>
                  <select id={`au-act-type-${i}`} className="input" value={a.type} onChange={(e) => setAction(i, { type: e.target.value })}
                    {...errProps(`au-act-type-${i}`, err('type'))}>
                    <option value="notify">Send a notification</option>
                    <option value="task">Create a task</option>
                  </select>
                  <FieldError id={`au-act-type-${i}-error`} text={err('type')} />
                </div>
                <div>
                  <label className="label" htmlFor={`au-act-to-${i}`}>{a.type === 'task' ? 'Task for' : 'Send to'}</label>
                  <select id={`au-act-to-${i}`} className="input" value={a.to} onChange={(e) => setAction(i, { to: e.target.value })}
                    {...errProps(`au-act-to-${i}`, err('to'))}>
                    {RECIPIENTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                  {form.event && !aboutOne && a.to === 'employee' && (
                    <p className="text-xs text-amber-700 mt-1">This event isn't about one employee, so no one would get this. Choose HR.</p>
                  )}
                  {a.to === 'manager' && <p className="text-xs text-slate-400 mt-1">No manager? HR gets it.</p>}
                  <FieldError id={`au-act-to-${i}-error`} text={err('to')} />
                </div>
                <button type="button" className="p-2 text-slate-400 hover:text-red-600 disabled:opacity-30 justify-self-end sm:mt-6"
                  aria-label={`Remove action ${i + 1}`} disabled={form.actions.length <= 1} onClick={() => removeAt('actions', i)}>
                  <Trash2 size={15} />
                </button>
              </div>
              <div>
                <label className="label label-req" htmlFor={`au-act-title-${i}`}>Title</label>
                <input id={`au-act-title-${i}`} className="input" maxLength={200}
                  placeholder={a.type === 'task' ? 'e.g. Issue ID card to {name}' : 'e.g. Long leave asked: {days} days'}
                  value={a.title} onFocus={remember(i, 'title')} onChange={(e) => setAction(i, { title: e.target.value })}
                  {...errProps(`au-act-title-${i}`, err('title'))} />
                <FieldError id={`au-act-title-${i}-error`} text={err('title')} />
              </div>
              <div>
                <label className="label" htmlFor={`au-act-message-${i}`}>Message <span className="font-normal text-slate-400">(optional)</span></label>
                <textarea id={`au-act-message-${i}`} className="input" rows={2} maxLength={500}
                  value={a.message} onFocus={remember(i, 'message')} onChange={(e) => setAction(i, { message: e.target.value })}
                  {...errProps(`au-act-message-${i}`, err('message'))} />
                <FieldError id={`au-act-message-${i}-error`} text={err('message')} />
              </div>
              {a.type === 'task' ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="label" htmlFor={`au-act-due-${i}`}>Due in (days) <span className="font-normal text-slate-400">(optional)</span></label>
                    <input id={`au-act-due-${i}`} type="number" inputMode="numeric" min={0} max={365} step={1} className="input"
                      placeholder="No due date" value={a.due_in_days} onChange={(e) => setAction(i, { due_in_days: e.target.value })}
                      {...errProps(`au-act-due-${i}`, err('due_in_days'))} />
                    <FieldError id={`au-act-due-${i}-error`} text={err('due_in_days')} />
                  </div>
                  <div>
                    <label className="label" htmlFor={`au-act-priority-${i}`}>Priority</label>
                    <select id={`au-act-priority-${i}`} className="input" value={a.priority} onChange={(e) => setAction(i, { priority: e.target.value })}
                      {...errProps(`au-act-priority-${i}`, err('priority'))}>
                      {PRIORITIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                    <FieldError id={`au-act-priority-${i}-error`} text={err('priority')} />
                  </div>
                </div>
              ) : (
                <div>
                  <label className="label" htmlFor={`au-act-link-${i}`}>Open this page when tapped <span className="font-normal text-slate-400">(optional)</span></label>
                  <input id={`au-act-link-${i}`} className="input" maxLength={200} dir="ltr" placeholder="/leaves"
                    value={a.link} onChange={(e) => setAction(i, { link: e.target.value })} {...errProps(`au-act-link-${i}`, err('link'))} />
                  <FieldError id={`au-act-link-${i}-error`} text={err('link')} />
                </div>
              )}
            </div>
          )
        })}
        <button type="button" className="btn-secondary px-3 py-1.5 text-xs" disabled={form.actions.length >= 10}
          onClick={() => setForm((f) => ({ ...f, actions: [...f.actions, blankAction()] }))}>
          <Plus size={14} /> Add Action
        </button>
        {errors.actions && <p className="text-xs text-red-600">{errors.actions}</p>}
      </fieldset>

      <label className="flex items-center gap-2 text-sm" htmlFor="au-active">
        <input id="au-active" type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
        On (runs as soon as it is saved)
      </label>

      <p className="rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-900" data-testid="au-preview">{previewText(form, events)}</p>

      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="automation-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {formError}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={save.isPending}>
          {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save Automation'}
        </button>
      </div>
    </form>
  )
}

function Runs({ rule }) {
  const runs = useQuery({
    queryKey: ['automation-runs', rule.id],
    queryFn: () => api.get(`/api/workflow/automations/${rule.id}/runs`).then((r) => r.data),
  })
  return (
    <div className="mt-3 rounded-lg bg-slate-50 p-3" data-testid={`automation-runs-${rule.id}`}>
      <p className="text-xs font-medium text-slate-600 mb-1.5">Last runs</p>
      {runs.isLoading ? <Loader2 size={16} className="animate-spin text-slate-400" /> : runs.isError ? (
        <LoadError compact error={runs.error} onRetry={runs.refetch} retrying={runs.isFetching} fallback="Could not load the runs" testId="runs-load-error" />
      ) : !(runs.data || []).length ? (
        <p className="text-xs text-slate-500">Not run yet. It runs the next time {eventPhrase(rule.event, [])}{rule.conditions?.length ? ' and its conditions match' : ''}.</p>
      ) : (
        <ul className="space-y-1">
          {runs.data.slice(0, 10).map((x) => (
            <li key={x.id} className="flex flex-wrap items-center gap-2 text-xs" data-testid={`automation-run-${x.id}`}>
              <span className={`px-1.5 py-0.5 rounded-full font-medium ${x.ok ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`}>{x.ok ? 'OK' : 'Failed'}</span>
              <span className="text-slate-700 min-w-0 [overflow-wrap:anywhere]">{x.detail || '—'}</span>
              <span className="text-slate-400">{timeAgo(x.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function RuleRow({ rule, events, onEdit, onDeleted }) {
  const qc = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const [showRuns, setShowRuns] = useState(false)
  const toggle = useMutation({
    mutationFn: (on) => api.put(`/api/workflow/automations/${rule.id}`, { is_active: on }).then((r) => r.data),
    onSuccess: (r) => toast.success(r?.is_active ? `${rule.name} is on` : `${rule.name} is off`),
    onError: (e) => toast.error(errorText(e, 'Could not change the automation')),
    onSettled: () => qc.invalidateQueries({ queryKey: ['automations'] }),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/workflow/automations/${rule.id}`),
    onSuccess: () => { toast.success('Automation deleted'); onDeleted(rule.id) },
    onError: (e) => { toast.error(errorText(e, 'Could not delete the automation')); setConfirming(false) },
    onSettled: () => qc.invalidateQueries({ queryKey: ['automations'] }),
  })
  const label = events.find((e) => e.event === rule.event)?.label || rule.event
  const n = rule.run_count || 0
  const checked = toggle.isPending ? !!toggle.variables : !!rule.is_active
  return (
    <li className={`px-4 py-3 ${rule.is_active ? '' : 'bg-slate-50/60'}`} data-testid={`automation-${rule.id}`}>
      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{rule.name}</p>
            {!rule.is_active && <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-500">Off</span>}
          </div>
          <p className="text-xs text-slate-500 mt-0.5">{label}</p>
          <p className="text-xs text-slate-600 mt-0.5">{previewText(toForm(rule), events)}</p>
          <p className="text-xs text-slate-400 mt-0.5" data-testid={`automation-count-${rule.id}`}>
            {n} run{n === 1 ? '' : 's'}{rule.last_run_at ? `, last ${timeAgo(rule.last_run_at)}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <label className="flex items-center gap-2 text-sm text-slate-600 me-1" htmlFor={`au-row-active-${rule.id}`}>
            <input id={`au-row-active-${rule.id}`} type="checkbox" checked={checked} disabled={toggle.isPending}
              aria-label={`Active ${rule.name}`} onChange={(e) => toggle.mutate(e.target.checked)} />
            Active
          </label>
          <button type="button" className="btn-secondary px-3 py-1.5 text-xs" aria-label={`Runs ${rule.name}`} aria-expanded={showRuns}
            onClick={() => setShowRuns((v) => !v)}>
            <History size={14} /> Runs
          </button>
          <button type="button" className="btn-secondary px-3 py-1.5 text-xs" aria-label={`Edit ${rule.name}`} onClick={() => onEdit(rule)}>
            <Pencil size={14} /> Edit
          </button>
          {confirming ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-slate-700" data-testid={`automation-confirm-${rule.id}`}>
              Delete?
              <button type="button" className="btn-primary px-2.5 py-1 text-xs bg-red-600 hover:bg-red-700" disabled={del.isPending}
                aria-label={`Yes, delete ${rule.name}`} onClick={() => del.mutate()}>
                {del.isPending && <Loader2 size={13} className="animate-spin" />} Yes
              </button>
              <button type="button" className="btn-secondary px-2.5 py-1 text-xs" disabled={del.isPending}
                aria-label={`No, keep ${rule.name}`} onClick={() => setConfirming(false)}>No</button>
            </span>
          ) : (
            <button type="button" className="p-1.5 text-slate-400 hover:text-red-600" aria-label={`Delete ${rule.name}`} onClick={() => setConfirming(true)}>
              <Trash2 size={15} />
            </button>
          )}
        </div>
      </div>
      {showRuns && <Runs rule={rule} />}
    </li>
  )
}

function Automations() {
  const [builder, setBuilder] = useState(null)        // { mode: 'new' | 'edit', id?, initial, seq }
  const events = useQuery({ queryKey: ['workflow-events'], queryFn: () => api.get('/api/workflow/events').then((r) => r.data), staleTime: 300_000 })
  const rules = useQuery({ queryKey: ['automations'], queryFn: () => api.get('/api/workflow/automations').then((r) => r.data) })
  const evs = events.data || []
  const list = rules.data || []
  const open = (mode, initial, id) => setBuilder((b) => ({ mode, id, initial, seq: (b?.seq || 0) + 1 }))
  const fromTemplate = (t) => open('new', { ...blankRule(), ...toForm(t.rule) })

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">
        Let the system do the follow-ups: when something happens (a new joiner, a long leave, a safety incident), send a notification or create a task.
        Titles and messages can use details from the event, such as {'{name}'} or {'{days}'}.
      </p>

      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm font-semibold text-slate-900 flex items-center gap-2"><Sparkles size={16} className="text-brand-600" /> Start from a Template</p>
          <button type="button" className="btn-primary" data-testid="au-new" disabled={events.isLoading} onClick={() => open('new', blankRule())}>
            <Plus size={15} /> New Automation
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          {TEMPLATES.map((t) => (
            <button key={t.key} type="button" data-testid={`au-template-${t.key}`} disabled={events.isLoading}
              className="rounded-full border border-slate-200 bg-white px-3 py-1 text-sm text-slate-700 hover:border-brand-400 hover:text-brand-700 disabled:opacity-60"
              onClick={() => fromTemplate(t)}>
              {t.label}
            </button>
          ))}
        </div>
        {events.isError && <p className="text-xs text-red-700" role="alert">{errorText(events.error, 'Could not load the list of events')}</p>}
      </div>

      {builder && (
        <Builder key={`${builder.mode}-${builder.id || ''}-${builder.seq}`} mode={builder.mode} ruleId={builder.id}
          initial={builder.initial} events={evs} onClose={() => setBuilder(null)} />
      )}

      {rules.isLoading ? <LoadingSpinner /> : rules.isError ? (
        <LoadError error={rules.error} onRetry={rules.refetch} retrying={rules.isFetching} fallback="Could not load the automations" testId="automations-load-error" />
      ) : list.length === 0 ? (
        <div className="card">
          <EmptyState icon={Zap} testid="automations-empty" title="No Automations Yet"
            text="Pick a template above, or make your own with New Automation." />
        </div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="automations">
          {list.map((r) => (
            <RuleRow key={r.id} rule={r} events={evs}
              onEdit={(rule) => open('edit', toForm(rule), rule.id)}
              onDeleted={(id) => setBuilder((b) => (b?.mode === 'edit' && b.id === id ? null : b))} />
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── page */

export default function Workflow() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const tabs = [['stand-in', 'Stand-in', UserCheck],
    ...(isHR ? [['reminders', 'Approval Reminders', BellRing], ['automations', 'Automations', Zap]] : [])]
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : 'stand-in'
  const setTab = (key) => setParams({ tab: key })
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><WorkflowIcon size={22} className="text-brand-600" /> Workflow</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          {isHR ? 'Stand-ins, reminders for requests that wait too long, and automatic follow-ups.' : 'Choose who approves for your team while you are away.'}
        </p>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`workflow-tab-${key}`} onClick={() => setTab(key)}
            className={`flex items-center gap-1.5 px-4 py-2 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>
      {tab === 'stand-in' && <StandIn user={user} isHR={isHR} />}
      {tab === 'reminders' && isHR && <Reminders />}
      {tab === 'automations' && isHR && <Automations />}
    </div>
  )
}
