import { useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, X, Loader2, Lock, Unlock, Sparkles, ShieldAlert, Undo2, CheckCheck, ClipboardCheck, MapPin, Building2, AlertTriangle, Users } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { postEventStream } from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import LoadError from '../components/LoadError'
import { splitErrors } from '../components/expenseCommon'
import { checkForm, invalidProps } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { errorCode, errorText } from '../services/errors'
import { useDebounced } from '../components/EmployeePick'
import { useConfirm } from '../components/hiringCommon'
import Tabs from '../components/Tabs'
import { plural } from '../services/plural'

const local = (d) => d.toLocaleDateString('en-CA')
const prettyDay = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
const times = (o) => ['login_time', 'lunch_time', 'logout_time'].map((k) => o?.[k] || '—').join(' · ')
const title = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s)

const STATUS_TONE = {
  pending: 'bg-amber-100 text-amber-700', approved: 'bg-green-100 text-green-700',
  rejected: 'bg-red-100 text-red-700', cancelled: 'bg-slate-100 text-slate-500',
}
const SEVERITY_TONE = { high: 'bg-red-100 text-red-700', medium: 'bg-amber-100 text-amber-700', low: 'bg-slate-100 text-slate-600' }

function Badge({ tone, children, ...rest }) {
  return <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${tone}`} {...rest}>{children}</span>
}

// ── Corrections ─────────────────────────────────────────────────────────────

function CorrectionCard({ c }) {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const decide = useMutation({
    mutationFn: (action) => api.post(`/api/attendance/corrections/${c.id}/${action}`, { note: note || null }).then((r) => r.data),
    onSuccess: (d) => {
      toast.success(d.status === 'approved' ? `Approved: ${d.employee_name}'s ${prettyDay(d.date)} is updated` : 'Request rejected')
      qc.invalidateQueries({ queryKey: ['corrections'] })
      qc.invalidateQueries({ queryKey: ['timesheets'] })
      qc.invalidateQueries({ queryKey: ['daily-punches'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not save the decision')),
  })
  return (
    <div className="card p-4 space-y-2" data-testid={`correction-${c.id}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{c.employee_name} · {prettyDay(c.date)}</p>
        <Badge tone={STATUS_TONE[c.status]}>{title(c.status)}</Badge>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
        <div><span className="text-slate-500">Recorded: </span><span className="tabular-nums">{times(c.original)}</span></div>
        <div><span className="text-slate-500">Asked for: </span><span className="tabular-nums font-medium text-slate-900">{times(c)}</span></div>
      </div>
      <p className="text-sm text-slate-700 [overflow-wrap:anywhere]">“{c.reason}”</p>
      {c.status === 'pending' ? (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note to the employee (optional)" maxLength={1000}
            className="input flex-1 min-w-0 sm:min-w-[12rem]" aria-label={`Note for ${c.employee_name}`} />
          <button onClick={() => decide.mutate('approve')} disabled={decide.isPending} className="btn-primary">
            {decide.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Approve
          </button>
          <button onClick={() => decide.mutate('reject')} disabled={decide.isPending} className="btn-secondary">
            <X size={15} /> Reject
          </button>
        </div>
      ) : (
        <p className="text-xs text-slate-500">
          {c.decided_by ? `${title(c.status)} by ${c.decided_by}` : title(c.status)}{c.decision_note ? `: ${c.decision_note}` : ''}
        </p>
      )}
    </div>
  )
}

function Corrections() {
  const [status, setStatus] = useState('pending')
  const { data = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['corrections', 'team', status],
    queryFn: () => api.get(`/api/attendance/corrections?scope=team&status=${status}`).then((r) => r.data),
  })
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm text-slate-500" htmlFor="corr-status">Show</label>
        <select id="corr-status" value={status} onChange={(e) => setStatus(e.target.value)} className="input w-auto">
          <option value="pending">Waiting for a decision</option>
          <option value="all">All requests</option>
        </select>
      </div>
      {isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} testId="corrections-load-error" />
      ) : data.length === 0 ? (
        <div className="card"><EmptyState icon={ClipboardCheck} title={status === 'pending' ? 'No Correction Requests Waiting' : 'No Correction Requests Yet'}
          text="When someone asks to change the times of a day, the request shows here for a decision." /></div>
      ) : data.map((c) => <CorrectionCard key={c.id} c={c} />)}
    </div>
  )
}

// ── Sign-off ────────────────────────────────────────────────────────────────

function lastMonth() {
  const d = new Date()
  d.setDate(1)
  d.setMonth(d.getMonth() - 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

// Stage 4: above this many people HR starts on one site (all of them at once takes seconds)
const BIG_COMPANY = 500

function SignOff() {
  const qc = useQueryClient()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [ym, setYm] = useState(lastMonth())
  const [picked, setPicked] = useState({})
  const [siteChoice, setSiteChoice] = useState(null)        // null: not chosen yet (the default below)
  const [dept, setDept] = useState('')
  const [year, month] = ym.split('-').map(Number)
  const sitesQ = useQuery({ queryKey: ['locations'], enabled: isHR, staleTime: 300_000, retry: false,
    queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const deptsQ = useQuery({ queryKey: ['departments'], enabled: isHR, staleTime: 300_000, retry: false,
    queryFn: () => api.get('/api/departments').then((r) => r.data.departments) })
  const sites = (sitesQ.data || []).filter((s) => s.is_active)
  const headcount = sites.reduce((n, s) => n + (s.employee_count || 0), 0)
  const big = headcount > BIG_COMPANY
  const site = siteChoice ?? (isHR && big && sites.length > 1 ? String(sites[0].id) : '')
  const waitForSites = isHR && sitesQ.isLoading
  // 34 S: a page of people at a time (50 in a big company), found by name or code on the server
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const q = useDebounced(search.trim())
  const size = big ? 50 : 500
  useEffect(() => { setPage(1) }, [ym, site, dept, q])
  const [reason, setReason] = useState('')
  const [reasonErr, setReasonErr] = useState('')
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['timesheets', year, month, site, dept, { page, size, q }],
    queryFn: () => api.get('/api/timesheets', { params: { year, month, location_id: site || undefined, department: dept || undefined,
      page, size, q: q || undefined } })
      .then((r) => r.data),
    enabled: Boolean(year && month) && !waitForSites,
    placeholderData: keepPreviousData,
  })
  const rows = data?.rows || []
  const total = data?.total ?? rows.length
  const pages = Math.max(1, Math.ceil(total / size))
  const chosen = rows.filter((r) => picked[r.employee_id])
  const toSign = chosen.filter((r) => !r.signed && r.can_sign)
  const toReopen = chosen.filter((r) => r.signed)
  const open = toSign.reduce((n, r) => n + r.pending_corrections + r.open_exceptions, 0)

  const waiting = toSign.reduce((n, r) => n + r.pending_corrections, 0)

  const done = (msg) => { toast.success(msg); setPicked({}); qc.invalidateQueries({ queryKey: ['timesheets'] }) }
  const [ask, dialog] = useConfirm()
  const sign = useMutation({
    mutationFn: (confirmPending) => api.post('/api/timesheets/sign', { year, month, employee_ids: toSign.map((r) => r.employee_id),
      confirm_pending: Boolean(confirmPending) }).then((r) => r.data),
    onSuccess: (d) => {
      done(`Signed off ${d.signed} timesheet${d.signed === 1 ? '' : 's'}`)
      if (d.skipped?.length) toast.error(`Not signed: ${d.skipped.map((s) => `${s.name || 'Someone'} (${s.reason})`).join('; ')}`, { duration: 8000 })
    },
    onError: async (e) => {
      // corrections arrived since the list loaded: ask, then sign anyway
      if (errorCode(e) === 'pending_corrections' && await ask({ title: 'Sign Off Anyway?', text: errorText(e), confirmLabel: 'Sign Off Anyway' })) { sign.mutate(true); return }
      toast.error(errorText(e, 'Could not sign off the timesheets'))
    },
  })
  const signOff = async () => {
    if (waiting > 0 && !(await ask({
      title: 'Sign Off Anyway?', confirmLabel: 'Sign Off Anyway',
      text: `${plural(waiting, 'correction request')} ${waiting === 1 ? 'is' : 'are'} still waiting for the selected people. `
        + 'Sign off anyway? They can be approved only after the month is reopened.',
    }))) return
    sign.mutate(waiting > 0)
  }
  const reopen = useMutation({
    mutationFn: () => api.post('/api/timesheets/reopen', { year, month, employee_ids: toReopen.map((r) => r.employee_id),
      reason: reason.trim() }).then((r) => r.data),
    onSuccess: (d) => { setReason(''); done(`Reopened ${d.reopened} timesheet${d.reopened === 1 ? '' : 's'}`) },
    onError: (e) => {
      const r = splitErrors(e, ['reason'], 'Could not reopen the timesheets')
      if (r.fields.reason) { setReasonErr(r.fields.reason); return }
      toast.error(errorText(e, 'Could not reopen the timesheets'))
    },
  })
  const reopenNow = async () => {
    if (reason.trim().length < 5) {
      setReasonErr('Say briefly why the month is reopened')
      document.getElementById('ts-reason')?.focus()
      return
    }
    if (await ask({ title: 'Reopen the Timesheets?', confirmLabel: 'Reopen',
      text: `Reopen ${toReopen.length} timesheet${toReopen.length === 1 ? '' : 's'}? Their days can be changed again until signed off.` })) reopen.mutate()
  }
  const allSignable = rows.filter((r) => !r.signed && r.can_sign)

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm text-slate-500" htmlFor="ts-month">Month</label>
        <input id="ts-month" type="month" value={ym} onChange={(e) => { setYm(e.target.value); setPicked({}) }} className="input w-auto" />
        {isHR && sites.length > 1 && (
          <>
            <label className="text-sm text-slate-500 flex items-center gap-1" htmlFor="ts-site"><MapPin size={14} aria-hidden="true" /> Site</label>
            <select id="ts-site" data-testid="ts-site" value={site} onChange={(e) => { setSiteChoice(e.target.value); setPicked({}) }} className="input w-auto max-w-full">
              <option value="">All sites</option>
              {sites.map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
            </select>
          </>
        )}
        {isHR && (deptsQ.data || []).length > 0 && (
          <>
            <label className="text-sm text-slate-500 flex items-center gap-1" htmlFor="ts-dept"><Building2 size={14} aria-hidden="true" /> Department</label>
            <select id="ts-dept" data-testid="ts-dept" value={dept} onChange={(e) => { setDept(e.target.value); setPicked({}) }} className="input w-auto max-w-full">
              <option value="">All departments</option>
              {(deptsQ.data || []).map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
            </select>
          </>
        )}
        <input type="search" aria-label="Search people" placeholder="Name or code" value={search}
          onChange={(e) => { setSearch(e.target.value); setPicked({}) }} className="input w-auto min-w-[10rem]" data-testid="ts-search" />
        <div className="flex-1" />
        {data && !data.ended && <span className="text-xs text-amber-700">This month hasn't ended yet, so it can't be signed off.</span>}
        <button onClick={signOff} disabled={!data?.ended || toSign.length === 0 || sign.isPending} className="btn-primary">
          {sign.isPending ? <Loader2 size={15} className="animate-spin" /> : <Lock size={15} />} Sign Off {toSign.length || ''}
        </button>
        {data?.can_reopen && toReopen.length > 0 && (
          <div className="min-w-0">
            <label htmlFor="ts-reason" className="sr-only">Reason For Reopening</label>
            <input id="ts-reason" value={reason} maxLength={1000} placeholder="Reason For Reopening"
              onChange={(e) => { setReason(e.target.value); setReasonErr('') }} className="input w-auto min-w-[12rem]"
              {...invalidProps('ts-reason', reasonErr)} data-testid="ts-reason" />
            {reasonErr && <p id="ts-reason-error" className="field-error" role="alert">{reasonErr}</p>}
          </div>
        )}
        {data?.can_reopen && (
          <button onClick={reopenNow} disabled={toReopen.length === 0 || reopen.isPending} className="btn-secondary">
            <Unlock size={15} /> Reopen {toReopen.length || ''}
          </button>
        )}
      </div>
      {open > 0 && (
        <p className="text-sm text-amber-700">
          The selected people still have {open} pending {open === 1 ? 'correction or open exception' : 'corrections or open exceptions'} this month. Signing off locks the month as it is.
        </p>
      )}
      {isLoading || waitForSites ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} testId="timesheets-load-error" />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm">
            <thead className="table-head">
              <tr>
                <th className="px-3 py-2 text-start">
                  <input type="checkbox" aria-label="Select everyone not yet signed off"
                    checked={allSignable.length > 0 && allSignable.every((r) => picked[r.employee_id])}
                    onChange={(e) => setPicked(e.target.checked ? Object.fromEntries(allSignable.map((r) => [r.employee_id, true])) : {})} />
                </th>
                {['Employee', 'Present', 'Late', 'Half', 'Absent', 'Leave', 'Overtime', 'Corrections', 'Exceptions', 'Status'].map((h) => (
                  <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {rows.map((r) => (
                <tr key={r.employee_id} data-testid={`ts-row-${r.employee_id}`}>
                  <td className="px-3 py-2">
                    <input type="checkbox" aria-label={`Select ${r.name}`} disabled={!r.signed && !r.can_sign}
                      checked={!!picked[r.employee_id]} onChange={(e) => setPicked({ ...picked, [r.employee_id]: e.target.checked })} />
                  </td>
                  <td className="px-3 py-2">
                    <div className="font-medium text-slate-900 max-w-[14rem] truncate" title={r.name}>{r.name}</div>
                    <div className="text-xs text-slate-400 max-w-[14rem] truncate">{r.department || '—'}</div>
                  </td>
                  <td className="px-3 py-2 tabular-nums">{r.present}</td>
                  <td className="px-3 py-2 tabular-nums">{r.late}</td>
                  <td className="px-3 py-2 tabular-nums">{r.half_day}</td>
                  <td className="px-3 py-2 tabular-nums">{r.absent}</td>
                  <td className="px-3 py-2 tabular-nums">{r.leave}</td>
                  <td className="px-3 py-2 tabular-nums">{r.overtime_hours}h</td>
                  <td className="px-3 py-2">{r.pending_corrections ? <Badge tone="bg-amber-100 text-amber-700">{r.pending_corrections} Pending</Badge> : <span className="text-slate-400">—</span>}</td>
                  <td className="px-3 py-2">{r.open_exceptions ? <Badge tone="bg-red-100 text-red-700">{r.open_exceptions} Open</Badge> : <span className="text-slate-400">—</span>}</td>
                  <td className="px-3 py-2">
                    {r.signed
                      ? <Badge tone="bg-green-100 text-green-700" title={r.signed_at}>Signed by {r.signed_by}</Badge>
                      : <Badge tone="bg-slate-100 text-slate-500">Open</Badge>}
                  </td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={11}><EmptyState icon={Users} title="Nobody to Sign Off" text={q || site || dept ? 'Nobody matches the search or filter.' : 'People you can sign off for show here, a month at a time.'} /></td></tr>}
            </tbody>
          </table>
          {total > size && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-t border-slate-100 text-sm text-slate-600" data-testid="ts-pages">
              <span>{(page - 1) * size + 1}–{Math.min(page * size, total)} of {total.toLocaleString()}</span>
              <span className="flex gap-2">
                <button type="button" className="btn-secondary px-3 py-1" disabled={page <= 1} onClick={() => { setPage(page - 1); setPicked({}) }}>Previous</button>
                <button type="button" className="btn-secondary px-3 py-1" disabled={page >= pages} onClick={() => { setPage(page + 1); setPicked({}) }}>Next</button>
              </span>
            </div>
          )}
        </div>
      )}
      {dialog}
    </div>
  )
}

// ── Exceptions (TimeGuard) ──────────────────────────────────────────────────

function ExceptionRow({ e }) {
  const qc = useQueryClient()
  const review = useMutation({
    mutationFn: (status) => api.post('/api/timeguard/review', { key: e.key, employee_id: e.employee_id, status }),
    onSuccess: (_, status) => {
      toast.success(status === 'open' ? 'Marked open again' : status === 'ok' ? 'Marked OK' : 'Marked actioned')
      qc.invalidateQueries({ queryKey: ['timeguard'] })
      qc.invalidateQueries({ queryKey: ['timesheets'] })
    },
    onError: (err) => toast.error(errorText(err, 'Could not save the review')),
  })
  return (
    <li className="card p-3 flex flex-wrap items-start gap-3" data-testid={`exc-${e.key}`}>
      <Badge tone={SEVERITY_TONE[e.severity]}>{title(e.severity)}</Badge>
      <div className="flex-1 min-w-0 sm:min-w-[14rem] [overflow-wrap:anywhere]">
        <p className="text-sm font-medium text-slate-900">{e.title} · {e.employee_name} · {prettyDay(e.date)}</p>
        <p className="text-sm text-slate-600">{e.detail}</p>
        {e.review && <p className="text-xs text-slate-400 mt-0.5">Marked {e.review.status} by {e.review.by}</p>}
      </div>
      {e.review ? (
        <button onClick={() => review.mutate('open')} disabled={review.isPending} className="btn-secondary text-xs"><Undo2 size={14} /> Reopen</button>
      ) : (
        <div className="flex gap-2">
          <button onClick={() => review.mutate('ok')} disabled={review.isPending} className="btn-secondary text-xs"><Check size={14} /> OK</button>
          <button onClick={() => review.mutate('actioned')} disabled={review.isPending} className="btn-secondary text-xs"><CheckCheck size={14} /> Actioned</button>
        </div>
      )}
    </li>
  )
}

function Exceptions() {
  const today = new Date()
  const [start, setStart] = useState(local(new Date(today.getFullYear(), today.getMonth(), 1)))
  const [end, setEnd] = useState(local(today))
  const [status, setStatus] = useState('open')
  const [severity, setSeverity] = useState('all')
  const [summary, setSummary] = useState(null)
  // the server's limits: start on or before end, at most 93 days
  const errs = checkForm({ start, end }, {
    start: { required: true, label: 'From' },
    end: { required: true, label: 'To', minDate: start || undefined, minDateText: 'The end is before the start',
      maxDate: start ? local(new Date(new Date(`${start}T00:00:00`).getTime() + 93 * 86400000)) : undefined, maxDateText: 'Pick at most 93 days' },
  })
  const rangeOk = !Object.keys(errs).length
  const { data, isLoading } = useQuery({
    queryKey: ['timeguard', start, end, status],
    enabled: rangeOk,
    queryFn: () => api.get(`/api/timeguard/exceptions?start=${start}&end=${end}&status=${status}`).then((r) => r.data),
  })
  const items = useMemo(() => (data?.exceptions || []).filter((e) => severity === 'all' || e.severity === severity), [data, severity])
  // Streamed: the words show as the AI model writes them (a slow or cold model
  // can take a minute to start), else the rule-based summary.
  const summarise = useMutation({
    mutationFn: async () => {
      setSummary({ ai: true, count: null, summary: '', streaming: true })
      await postEventStream('/api/timeguard/summary/stream', { start, end }, (ev) => {
        if (ev.type === 'meta') setSummary((s) => ({ ...s, count: ev.count }))
        else if (ev.type === 'text') setSummary((s) => ({ ...s, summary: s.summary + ev.text }))
        else if (ev.type === 'fallback') setSummary((s) => ({ ...s, ai: false, summary: ev.summary }))
        else if (ev.type === 'done') setSummary((s) => ({ ...s, ai: ev.ai, streaming: false }))
      })
      setSummary((s) => ({ ...s, streaming: false }))
    },
    onError: (e) => { setSummary(null); toast.error(errorText(e, 'Could not summarise')) },
  })
  const counts = (data?.exceptions || []).reduce((m, e) => ({ ...m, [e.severity]: (m[e.severity] || 0) + 1 }), {})

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div><label className="label" htmlFor="tg-start">From</label>
          <input id="tg-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} className="input" {...invalidProps('tg-start', errs.start)} />
          {errs.start && <p id="tg-start-error" className="field-error" role="alert">{errs.start}</p>}</div>
        <div><label className="label" htmlFor="tg-end">To</label>
          <input id="tg-end" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} className="input" {...invalidProps('tg-end', errs.end)} />
          {errs.end && <p id="tg-end-error" className="field-error" role="alert">{errs.end}</p>}</div>
        <div><label className="label" htmlFor="tg-status">Show</label>
          <select id="tg-status" value={status} onChange={(e) => setStatus(e.target.value)} className="input">
            <option value="open">Open</option><option value="all">All, with reviews</option>
          </select></div>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Severity">
          {['all', 'high', 'medium', 'low'].map((s) => (
            <button key={s} onClick={() => setSeverity(s)} aria-pressed={severity === s}
              className={`px-3 py-2 rounded-lg text-sm border ${severity === s ? 'border-brand-600 bg-brand-50 text-brand-700' : 'border-slate-200 text-slate-600'}`}>
              {s === 'all' ? 'All' : `${s[0].toUpperCase()}${s.slice(1)}`}{s !== 'all' && counts[s] ? ` (${counts[s]})` : ''}
            </button>
          ))}
        </div>
        <div className="flex-1" />
        <button onClick={() => summarise.mutate()} disabled={summarise.isPending || !rangeOk} className="btn-primary">
          {summarise.isPending ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />} AI Summary
        </button>
      </div>

      {summary && (
        <div className="card p-4 border-brand-200 bg-brand-50/40" data-testid="tg-summary">
          <p className="text-xs font-semibold text-brand-700 mb-1 flex items-center gap-1.5">
            {summary.streaming && <Loader2 size={12} className="animate-spin" />}
            {summary.ai ? 'AI Summary' : 'Summary (rules; the AI is not configured or did not answer)'}
            {summary.count != null && ` · ${summary.count} open`}
          </p>
          <p className="text-sm text-slate-800 whitespace-pre-line" data-testid="tg-summary-text">
            {summary.summary || (summary.streaming ? 'The AI model is reading the exceptions… (a model that has to load first can take up to a minute)' : '')}
          </p>
        </div>
      )}

      {!rangeOk ? null : isLoading ? <LoadingSpinner /> : items.length === 0 ? (
        <div className="card"><EmptyState icon={ShieldAlert} title={status === 'open' ? 'No Open Exceptions' : 'No Exceptions'}
          text="Nothing in this period: missing check-outs, odd hours and other attendance problems show here." /></div>
      ) : (
        <ul className="space-y-2">{items.map((e) => <ExceptionRow key={e.key} e={e} />)}</ul>
      )}
    </div>
  )
}

const TABS = [
  ['corrections', 'Corrections', ClipboardCheck, Corrections],
  ['signoff', 'Sign-off', Lock, SignOff],
  ['exceptions', 'Exceptions', ShieldAlert, Exceptions],
]

/* Managers (their direct reports) and HR (everyone): decide correction
 * requests, sign off a month's timesheets, and review TimeGuard exceptions
 * before payroll. */
export default function Timesheets() {
  const { user } = useAuth()
  const [tab, setTab] = useState('corrections')
  const Body = TABS.find((t) => t[0] === tab)[3]
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title">Timesheets</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          {user?.role === 'admin' ? 'Everyone' : 'Your direct reports'}: correction requests, monthly sign-off and attendance exceptions.
        </p>
      </div>
      <Tabs label="Timesheets" value={tab} onChange={setTab} tabs={TABS.map(([key, label, Icon]) => ({ id: key, label, icon: Icon }))} />
      <Body />
    </div>
  )
}
