import { lazy, Suspense, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Scale, Timer, FileDown, Coins, Landmark, HandCoins, HardHat, Gift, LogOut, Check, X, Loader2, Plus, Trash2,
  Download, AlertTriangle, Upload, Receipt, Send,
  Eye,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { useAuth } from '../context/AuthContext'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import EmptyState from '../components/EmptyState'
import LoadError from '../components/LoadError'
import { checkForm, focusFirstError, invalidProps, isoDaysFromToday } from '../services/validate'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import StatutoryDues from '../components/StatutoryDues'
import StatutoryRates from '../components/StatutoryRates'
import EmployeePick from '../components/EmployeePick'
import Tabs from '../components/Tabs'
import { plural } from '../services/plural'
import { RouteSteps, useFlows } from '../components/approvalSteps'

const JamaicaReturns = lazy(() => import('../components/JamaicaReturns'))   // §79: only for a Jamaican company

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'long' }))
const GRADES = [['unskilled', 'Unskilled'], ['semi_skilled', 'Semi-skilled'], ['skilled', 'Skilled'], ['highly_skilled', 'Highly skilled']]
const DEDUCTIONS = [['canteen', 'Canteen'], ['uniform', 'Uniform'], ['fine', 'Fine'], ['damage', 'Damage or loss'], ['shortage', 'Cash shortage'], ['other', 'Other']]
const REASONS = [['resignation', 'Resignation'], ['termination', 'Termination'], ['redundancy', 'Redundancy'], ['retirement', 'Retirement'], ['death', 'Death'], ['end_of_contract', 'End of contract'], ['other', 'Other']]
const STATUS_TONE = { pending: 'bg-amber-100 text-amber-800', approved: 'bg-green-100 text-green-700', rejected: 'bg-red-100 text-red-700', cancelled: 'bg-slate-100 text-slate-500', active: 'bg-blue-100 text-blue-700', closed: 'bg-slate-100 text-slate-600', draft: 'bg-amber-100 text-amber-800' }

function keepFile(r) {
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || 'file'
  a.click()
  URL.revokeObjectURL(url)
}

async function saveBlob(path) {
  try {
    keepFile(await api.get(path, { responseType: 'blob' }))
    return true
  } catch (e) { toast.error(await blobError(e, 'Could not download the file')); return false }
}

/* 48 A3: the file for the portal waits until everyone has a UAN / IP number. HR can take a draft report, with a reason. */
function MissingPanel({ id, what, file, people, ym, entity, onClose }) {
  const qc = useQueryClient()
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const total = people.reduce((s, p) => s + (p.amount || 0), 0)
  const go = async (e) => {
    e.preventDefault()
    if (reason.trim().length < 10) { setError('Say why (10 letters or more).'); document.getElementById(`${id}-reason`)?.focus(); return }
    setBusy(true)
    try {
      keepFile(await api.post('/api/compliance/draft-report', { file, year: ym.year, month: ym.month, entity_id: entity, reason: reason.trim() }, { responseType: 'blob' }))
      qc.invalidateQueries({ queryKey: ['statutory-exceptions'] })
      onClose()
    } catch (err) { setError(await blobError(err, 'Could not make the draft report')) }
    setBusy(false)
  }
  return (
    <form onSubmit={go} noValidate className="basis-full rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-3 text-sm" data-testid={`${id}-panel`}>
      <p className="text-amber-900">This file is blocked: <strong>{people.length}</strong> {people.length === 1 ? 'person has' : 'people have'} no {what} ({money(total, 'INR')} deducted). Add it on their employee page, then download.</p>
      <ul className="relative max-h-48 overflow-y-auto divide-y divide-amber-100">
        {people.map((p) => (
          <li key={p.employee_id} className="flex justify-between gap-3 py-1">
            <Link to={`/employees/${p.employee_id}`} className="text-brand-700 hover:underline [overflow-wrap:anywhere]">{p.name}</Link>
            <span className="whitespace-nowrap">{money(p.amount, 'INR')}</span>
          </li>
        ))}
      </ul>
      <div>
        <label className="label label-req" htmlFor={`${id}-reason`}>Why You Need a Draft Report</label>
        <input id={`${id}-reason`} className="input" maxLength={300} value={reason} onChange={(e) => { setReason(e.target.value); setError('') }} {...invalidProps(`${id}-reason`, error)} />
        <FieldMsg id={`${id}-reason`} text={error} />
        <p className="text-xs text-amber-800 mt-1">A PDF to check, not for the portal. Your name, the reason and the people are kept.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary text-xs min-h-11 sm:min-h-0" disabled={busy}>{busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} Download Draft Report</button>
        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
      </div>
    </form>
  )
}

/* 48 A3: everyone who was missing from a draft report, and whether the number was added since */
function Exceptions({ ym }) {
  const { data, error, refetch, isFetching } = useQuery({ queryKey: ['statutory-exceptions', ym],
    queryFn: () => api.get('/api/compliance/exceptions', { params: { year: ym.year, month: ym.month } }).then((r) => r.data) })
  if (error) return <LoadError compact error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the exceptions" />
  if (!data?.length) return null
  return (
    <div className="card p-4 space-y-2" data-testid="statutory-exceptions">
      <h3 className="font-semibold text-slate-800">Missing Numbers on Record</h3>
      <ul className="divide-y divide-slate-100 text-sm">
        {data.map((x) => (
          <li key={x.id} className="py-2 flex flex-wrap items-start gap-x-3 gap-y-1">
            <div className="flex-1 min-w-0 basis-60 [overflow-wrap:anywhere]">
              <Link to={`/employees/${x.employee_id}`} className="font-medium text-brand-700 hover:underline">{x.name}</Link>
              <span className="text-slate-500"> · {x.file === 'pf_ecr' ? 'PF, no UAN' : 'ESIC, no IP number'} · {money(x.amount, 'INR')}</span>
              <p className="text-xs text-slate-500">{x.reason} ({x.by || 'HR'}, {new Date(`${x.at}Z`).toLocaleString()})</p>
            </div>
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${x.resolved_at ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>{x.resolved_at ? 'Number Added' : 'Still Missing'}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* 48 A4: leave taken beyond what was earned: HR decides before the full & final can be approved */
const LEAVE_CHOICES = [['recover', 'Recover as Loss of Pay'], ['advance', 'Treat as Approved Advance Leave'], ['waive', 'Waive']]
function LeaveDecision({ s, line, onDone }) {
  const id = `leave-${s.id}`
  const [f, setF] = useState({ choice: s.leave_decision?.choice || '', reason: '', permitted: false })
  const [errs, setErrs] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`/api/compliance/settlements/${s.id}/leave-decision`, { ...f, reason: f.reason.trim() }).then((r) => r.data),
    onSuccess: () => { toast.success('Decision saved'); onDone() },
    onError: (e) => { const r = splitErrors(e, ['choice', 'reason', 'permitted'], 'Could not save the decision'); setErrs({ ...r.fields, form: r.text }); focusFirstError() },
  })
  const go = (e) => {
    e.preventDefault()
    const er = {}
    if (!f.choice) er.choice = 'Choose one'
    if (f.reason.trim().length < 5) er.reason = 'Say why (5 letters or more)'
    if (f.choice === 'recover' && !f.permitted) er.permitted = 'Confirm this before recovering'
    setErrs(er)
    if (Object.keys(er).length) { focusFirstError(); return }
    save.mutate()
  }
  const set = (k, v) => { setF({ ...f, [k]: v }); setErrs({ ...errs, [k]: undefined, form: undefined }) }
  return (
    <form onSubmit={go} noValidate className="basis-full rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-3 text-sm" data-testid={id}>
      <p className="text-amber-900"><strong>{plural(line.days, 'day')}</strong> of leave were taken beyond what was earned, worth {money(line.worth, s.currency)}. Decide what happens before approving.</p>
      <div>
        <label className="label label-req" htmlFor={`${id}-choice`}>What Happens</label>
        <select id={`${id}-choice`} className="input sm:w-auto" value={f.choice} onChange={(e) => set('choice', e.target.value)} {...invalidProps(`${id}-choice`, errs.choice)}>
          <option value="">Choose…</option>
          {LEAVE_CHOICES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <FieldMsg id={`${id}-choice`} text={errs.choice} />
      </div>
      {f.choice === 'recover' && (
        <div>
          <label className="flex items-start gap-2"><input id={`${id}-permitted`} type="checkbox" className="mt-1" checked={f.permitted} onChange={(e) => set('permitted', e.target.checked)} {...invalidProps(`${id}-permitted`, errs.permitted)} /> The law and their contract allow this recovery</label>
          <FieldMsg id={`${id}-permitted`} text={errs.permitted} />
        </div>
      )}
      <div>
        <label className="label label-req" htmlFor={`${id}-reason`}>Reason</label>
        <input id={`${id}-reason`} className="input" maxLength={300} value={f.reason} onChange={(e) => set('reason', e.target.value)} {...invalidProps(`${id}-reason`, errs.reason)} />
        <FieldMsg id={`${id}-reason`} text={errs.reason} />
      </div>
      <FormError text={errs.form} />
      <button className="btn-primary text-xs min-h-11 sm:min-h-0" disabled={save.isPending}>{save.isPending && <Loader2 size={14} className="animate-spin" />} Save Decision</button>
    </form>
  )
}

/* 69: after a death an open loan is not recovered by itself: HR recovers it from the F&F or waives it, with a reason */
const loanId = (line) => Number(String(line.code).split(':')[1])
function LoanDecision({ s, line, onDone }) {
  const lid = loanId(line)
  const id = `ff-loan-${lid}`
  const [reason, setReason] = useState('')
  const [errs, setErrs] = useState({})
  const save = useMutation({
    mutationFn: (choice) => api.post(`/api/compliance/settlements/${s.id}/loan-decision`, { loan_id: lid, choice, reason: reason.trim() }).then((r) => r.data),
    onSuccess: (_, choice) => { toast.success(choice === 'waive' ? 'Loan waived' : 'Loan recovered from this full & final'); onDone() },
    onError: (e) => { const r = splitErrors(e, ['reason'], 'Could not save the decision'); setErrs({ ...r.fields, form: r.text }); focusFirstError() },
  })
  const decide = (choice) => {
    // LoanDecisionIn: 5 to 300 characters
    if (reason.trim().length < 5) { setErrs({ reason: 'Say why (5 letters or more)' }); focusFirstError(); return }
    setErrs({})
    save.mutate(choice)
  }
  return (
    <div className="basis-full rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-3 text-sm" data-testid={id}>
      <p className="text-amber-900 [overflow-wrap:anywhere]"><strong>{line.label}</strong>: {money(line.worth, s.currency)} still open. Recover it from this full & final or waive it, before approving.</p>
      <div>
        <label className="label label-req" htmlFor={`${id}-reason`}>Reason</label>
        <input id={`${id}-reason`} className="input" maxLength={300} value={reason} disabled={save.isPending} data-testid={`ff-loan-reason-${lid}`}
          onChange={(e) => { setReason(e.target.value); setErrs({}) }} {...invalidProps(`${id}-reason`, errs.reason)} />
        <FieldMsg id={`${id}-reason`} text={errs.reason} />
      </div>
      <FormError text={errs.form} testid={`ff-loan-error-${lid}`} />
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={save.isPending} onClick={() => decide('recover')}
          aria-label={`Recover ${line.label}`} data-testid={`ff-loan-recover-${lid}`}>
          {save.isPending && save.variables === 'recover' && <Loader2 size={14} className="animate-spin" />} Recover
        </button>
        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={save.isPending} onClick={() => decide('waive')}
          aria-label={`Waive ${line.label}`} data-testid={`ff-loan-waive-${lid}`}>
          {save.isPending && save.variables === 'waive' && <Loader2 size={14} className="animate-spin" />} Waive
        </button>
      </div>
    </div>
  )
}

// The message under a field (its id ends in -error, for aria-describedby)
const FieldMsg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
// Rules + "more than 0" for the amounts the server takes only above 0
const checkAll = (values, rules, positive = []) => {
  const errs = checkForm(values, rules)
  for (const k of positive) if (!errs[k] && values[k] !== '' && values[k] != null && !(Number(values[k]) > 0)) errs[k] = 'More than 0'
  return errs
}
const drop = (k) => (er) => ({ ...er, [k]: undefined })

const Badge = ({ s }) => <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${STATUS_TONE[s] || 'bg-slate-100'}`}>{s}</span>


function MonthPicker({ value, onChange, id = 'cm' }) {
  return (
    <div className="flex gap-2">
      <select aria-label="Month" id={`${id}-month`} className="input w-36 py-1.5" value={value.month} onChange={(e) => onChange({ ...value, month: Number(e.target.value) })}>
        {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
      </select>
      <input aria-label="Year" id={`${id}-year`} type="number" inputMode="numeric" min="2000" max="2100" className="input w-24 py-1.5" value={value.year} onChange={(e) => onChange({ ...value, year: Number(e.target.value) })} />
    </div>
  )
}
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return { year: d.getFullYear(), month: d.getMonth() + 1 } }

/* ─────────────────────────────────────── Overtime: approved before it is worked */
function Overtime({ isHR }) {
  const qc = useQueryClient()
  const [status, setStatus] = useState('pending')
  const [form, setForm] = useState({ employee_id: '', date: iso(new Date()), hours: '2', reason: '' })
  const [ym, setYm] = useState(lastMonth)
  const [errs, setErrs] = useState({})
  const { data: rows = [], isLoading, error: rowsError, refetch, isFetching } = useQuery({ queryKey: ['ot-team', status], queryFn: () => api.get(`/api/overtime?scope=team&status=${status}`).then((r) => r.data) })
  const flows = useFlows('overtime', rows.filter((r) => r.status === 'pending').map((r) => r.id))     // §78 A: routed requests
  const limits = useQuery({ queryKey: ['factory-limits', ym], enabled: isHR, queryFn: () => api.get(`/api/compliance/factory-limits?year=${ym.year}&month=${ym.month}`).then((r) => r.data) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['ot-team'] }); qc.invalidateQueries({ queryKey: ['factory-limits'] }); qc.invalidateQueries({ queryKey: ['approval-flows'] }) }
  const add = useMutation({
    mutationFn: (b) => api.post('/api/overtime', b).then((r) => r.data),
    onSuccess: (r) => { refresh(); toast.success(`${r.hours} h overtime approved for ${r.employee_name}`); setForm({ ...form, reason: '' }) },
    onError: (e) => { const r = splitErrors(e, ['employee_id', 'date', 'hours', 'reason'], 'Could not approve the overtime'); setErrs(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const OT_RULES = {
    employee_id: { required: true, requiredText: 'Pick the employee' },
    date: { required: true, label: 'Date', maxDate: isoDaysFromToday(31), maxDateText: 'Overtime can be asked at most 31 days ahead' },
    hours: { required: true, label: 'Hours', maxNum: 12 }, reason: { required: true, label: 'Reason', min: 3, max: 300 },
  }
  const submitOt = (e) => {
    e.preventDefault()
    const er = checkAll(form, OT_RULES, ['hours'])
    setErrs(er)
    if (Object.keys(er).length) { focusFirstError(); return }
    add.mutate({ employee_id: Number(form.employee_id), date: form.date, hours: Number(form.hours), reason: form.reason || null })
  }
  const setOt = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrs(drop(k)) }
  const decide = useMutation({
    mutationFn: ({ id, ok }) => api.post(`/api/overtime/${id}/${ok ? 'approve' : 'reject'}`, {}).then((r) => r.data),
    onSuccess: (r) => { refresh(); toast.success(r.status === 'pending' ? `Approved: ${r.employee_name}'s overtime goes to the next step` : `Overtime ${r.status}: ${r.employee_name}`) },
    onError: (e) => toast.error(errorText(e, 'Could not decide')),
  })
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">In a factory entity with "overtime approved first", only approved overtime hours are paid. Staff ask on their Attendance page; you can also approve hours for them here.</p>
      <form className="card p-4 grid gap-3 md:grid-cols-[2fr_1fr_1fr_2fr_auto] items-start" data-testid="ot-form" noValidate onSubmit={submitOt}>
        <div><label className="label label-req" htmlFor="ot-emp">Employee</label>
          <EmployeePick id="ot-emp" value={form.employee_id} onChange={setOt('employee_id')}
            placeholder="Select…" optionLabel={(p) => p.name} {...invalidProps('ot-emp', errs.employee_id)} /><FieldMsg id="ot-emp" text={errs.employee_id} /></div>
        <div><label className="label label-req" htmlFor="ot-date">Date</label><input id="ot-date" type="date" className="input" max={isoDaysFromToday(31)} value={form.date} onChange={setOt('date')} {...invalidProps('ot-date', errs.date)} /><FieldMsg id="ot-date" text={errs.date} /></div>
        <div><label className="label label-req" htmlFor="ot-hours">Hours</label><input id="ot-hours" type="number" inputMode="decimal" step="0.5" min="0.5" max="12" className="input" value={form.hours} onChange={setOt('hours')} {...invalidProps('ot-hours', errs.hours)} /><FieldMsg id="ot-hours" text={errs.hours} /></div>
        <div><label className="label label-req" htmlFor="ot-reason">Reason</label><input id="ot-reason" className="input" maxLength={300} placeholder="e.g. urgent dispatch" value={form.reason} onChange={setOt('reason')} {...invalidProps('ot-reason', errs.reason)} /><FieldMsg id="ot-reason" text={errs.reason} /></div>
        <button type="submit" className="btn-primary md:mt-6" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Approve</button>
      </form>
      <div className="flex items-center gap-2 text-sm">
        <span className="text-slate-500">Show</span>
        <select aria-label="Status" className="input w-36 py-1" value={status} onChange={(e) => setStatus(e.target.value)}>
          {['pending', 'approved', 'rejected', 'cancelled', 'all'].map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      {isLoading ? <LoadingSpinner /> : rowsError ? <LoadError error={rowsError} onRetry={refetch} retrying={isFetching} fallback="Could not load the overtime requests" /> : rows.length === 0 ? <div className="card"><EmptyState icon={Timer} compact title="No Overtime Requests" text="Staff ask on their Attendance page; you can also approve hours for them above." /></div> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[640px]" data-testid="ot-table">
            <thead className="table-head"><tr>{['Employee', 'Date', 'Hours', 'Reason', 'Status', ''].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-3 font-medium max-w-[14rem] truncate" title={r.employee_name}>{r.employee_name}</td><td className="px-4 py-3 whitespace-nowrap">{r.date}</td><td className="px-4 py-3">{r.hours} h</td>
                  <td className="px-4 py-3 text-slate-600">{r.reason || '—'}{r.approved_after && <span className="ms-1 text-xs text-amber-700">(approved after the day)</span>}
                    <RouteSteps flow={flows[r.id]} testid={`ot-route-${r.id}`} /></td>
                  <td className="px-4 py-3"><Badge s={r.status} /></td>
                  <td className="px-4 py-3 text-end whitespace-nowrap">
                    {r.status === 'pending' && flows[r.id] && !flows[r.id].can_decide && <span className="text-xs text-slate-500">Another step decides it now</span>}
                    {r.status === 'pending' && !(flows[r.id] && !flows[r.id].can_decide) && (<>
                      <button className="btn-secondary text-xs me-1" aria-label={`Approve overtime of ${r.employee_name} on ${r.date}`} onClick={() => decide.mutate({ id: r.id, ok: true })}><Check size={13} /> Approve</button>
                      <button className="btn-secondary text-xs" aria-label={`Reject overtime of ${r.employee_name} on ${r.date}`} onClick={() => decide.mutate({ id: r.id, ok: false })}><X size={13} /> Reject</button>
                    </>)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {isHR && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold text-slate-800">Factories Act Limits</h3><MonthPicker id="fl" value={ym} onChange={setYm} /></div>
          {limits.isLoading ? <LoadingSpinner /> : limits.error ? <LoadError compact error={limits.error} onRetry={limits.refetch} retrying={limits.isFetching} fallback="Could not load the limits" /> : (limits.data?.rows || []).length === 0 ? <div className="card"><EmptyState icon={Check} compact title="Nothing to Flag" text="No limit broken, no unapproved overtime (factory entities only)." /></div> : (
            <div className="card divide-y divide-slate-100" data-testid="factory-limits">
              {limits.data.rows.map((r) => (
                <div key={r.employee_id} className="p-4 text-sm">
                  <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.name} <span className="text-xs text-slate-400">{r.entity}</span></p>
                  <ul className="mt-1 space-y-0.5 text-slate-600">
                    {r.breaches.map((b, i) => <li key={i} className="flex gap-1"><AlertTriangle size={13} className="mt-0.5 text-red-500 shrink-0" />{b.rule === 'daily_hours' || b.rule === 'spread_over' ? `${b.date}: ` : ''}{b.text}</li>)}
                    {r.unapproved_ot.map((u) => <li key={u.date} className="flex gap-1"><Timer size={13} className="mt-0.5 text-amber-600 shrink-0" />{u.date}: {u.hours} h overtime not approved (not paid)</li>)}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Monthly files and registers */
/* Monthly files: India's statutory files, and for a Jamaican company its TAJ returns (§79) on the same month */
function Files() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const [ym, setYm] = useState(lastMonth)
  const jmQ = useQuery({ queryKey: ['jamaica-entities'], queryFn: () => api.get('/api/jamaica/entities').then((r) => r.data),
    enabled: can('payroll.compute'), staleTime: 300_000, retry: false })
  const entQ = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), enabled: !!jmQ.data?.length })
  const jmEnts = Array.isArray(jmQ.data) ? jmQ.data : []
  const india = (entQ.data || []).some((e) => e.country === 'IN')
  const asked = params.get('view')
  const view = jmEnts.length && (asked === 'jamaica' || (!asked && entQ.isSuccess && !india)) ? 'jamaica' : 'india'
  return (
    <div className="space-y-4">
      {jmEnts.length > 0 && (
        <Tabs label="Monthly files" fit dense value={view} onChange={(v) => setParams({ tab: 'files', view: v })}
          tabs={[{ id: 'india', label: 'India Files', testid: 'files-view-india' }, { id: 'jamaica', label: 'Jamaica Returns', testid: 'jm-returns-tab' }]} />
      )}
      {view === 'jamaica'
        ? <Suspense fallback={<LoadingSpinner />}><JamaicaReturns entities={jmEnts} ym={ym} setYm={setYm} MonthPicker={MonthPicker} save={saveBlob} /></Suspense>
        : <IndiaFiles ym={ym} setYm={setYm} />}
    </div>
  )
}

function IndiaFiles({ ym, setYm }) {
  const [picked, setPicked] = useState(null)
  const [asking, setAsking] = useState(null)        // the file whose missing people are shown
  const base = `year=${ym.year}&month=${ym.month}`
  const all = useQuery({ queryKey: ['comp-files', ym, null], queryFn: () => api.get(`/api/compliance/files?${base}`).then((r) => r.data) })
  // Each company (PF establishment) files its own ECR and ESIC return
  const companies = all.data?.companies || []
  const ent = companies.length > 1 ? (companies.some((c) => c.id === picked) ? picked : companies[0].id) : null
  const q = ent ? `${base}&entity_id=${ent}` : base
  const scoped = useQuery({ queryKey: ['comp-files', ym, ent], queryFn: () => api.get(`/api/compliance/files?${q}`).then((r) => r.data), enabled: all.isSuccess })
  const data = scoped.data
  const isLoading = !data
  const failed = all.error || scoped.error
  const files = [
    ['PF ECR (EPFO upload)', `/api/compliance/pf-ecr.txt?${q}`, data && plural(data.pf.in_file, 'member'), { id: 'pf-left', what: 'UAN', file: 'pf_ecr', people: data?.pf.missing_uan || [] }],
    ['ESIC contribution', `/api/compliance/esic.xlsx?${q}`, data && `${data.esi.in_file} IP(s)`, { id: 'esi-left', what: 'ESIC IP number', file: 'esic', people: data?.esi.missing_ip || [] }],
    ['Cash register', `/api/compliance/cash-register.xlsx?${q}`, data && `${data.cash.count} · ${money(data.cash.amount, 'INR')}`],
    ['Registers: muster roll, overtime, wages, fines & deductions', `/api/compliance/registers.xlsx?${q}`, ''],
  ]
  // One line per issue, the first names shown and the rest folded (a plant may have hundreds)
  const missing = data ? [
    ['no UAN: the PF ECR needs it (add it on their employee page)', data.pf.missing_uan],
    ['no ESIC IP number: the ESIC file needs it', data.esi.missing_ip],
    ['paid below the state minimum wage', data.below_min_wage],
  ].filter(([, people]) => people.length) : []
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-500">From the month's final payroll (India entities). Run and finalise payroll first, then download.</p>
        <div className="flex flex-wrap items-center gap-2">
          {companies.length > 1 && (
            <select className="input w-auto" aria-label="Company" value={ent ?? ''} onChange={(e) => setPicked(Number(e.target.value))} data-testid="files-company">
              {companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          )}
          <MonthPicker id="files" value={ym} onChange={setYm} />
        </div>
      </div>
      {failed ? <LoadError error={failed} onRetry={() => { if (all.error) all.refetch(); if (scoped.error) scoped.refetch() }} retrying={all.isFetching || scoped.isFetching} fallback="Could not load the monthly files" testId="files-error" />
        : isLoading ? <LoadingSpinner /> : (<>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3" data-testid="files-totals">
          {[['Payroll records', data.payroll_records], ['PF (employee + employer)', money(data.totals.employee_pf + data.totals.employer_pf, 'INR')],
            ['ESI', money(data.totals.esi, 'INR')], ['Prof. tax + LWF', money(data.totals.professional_tax + data.totals.lwf_employee + data.totals.lwf_employer, 'INR')]]
            .map(([l, v]) => <div key={l} className="card p-3"><p className="text-xs text-slate-500">{l}</p><p className="text-lg font-semibold text-slate-900">{v}</p></div>)}
        </div>
        {data.drafts > 0 && (
          <p className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-800 flex gap-1" data-testid="files-drafts">
            <AlertTriangle size={14} className="mt-0.5 shrink-0" />{plural(data.drafts, 'payroll record')} for this month {data.drafts === 1 ? 'is still a draft and is' : 'are still drafts and are'} not in these files. Finalise them on Payroll → Run payroll.</p>
        )}
        {missing.length > 0 && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800 space-y-0.5" data-testid="files-missing">
            {missing.map(([what, people]) => (
              <details key={what}>
                <summary className="cursor-pointer flex gap-1 list-none"><AlertTriangle size={14} className="mt-0.5 shrink-0" />
                  <span><strong>{people.length}</strong> {people.length === 1 ? 'person' : 'people'} {what}: {people.slice(0, 3).map((p) => p.name).join(', ')}{people.length > 3 ? ` and ${people.length - 3} more (show all)` : ''}</span></summary>
                {people.length > 3 && <p className="ps-5 pt-1 text-xs">{people.map((p) => p.name).join(', ')}</p>}
              </details>
            ))}
          </div>
        )}
        <div className="card divide-y divide-slate-100">
          <div className="flex flex-wrap items-center gap-3 p-4 sm:flex-nowrap" data-testid="files-pay-batch">
            <Send size={18} className="text-brand-600 shrink-0" aria-hidden="true" />
            <div className="flex-1 min-w-0"><p className="font-medium text-slate-900">Salaries to the Bank</p>
              <p className="text-xs text-slate-500">{data.bank.in_file} · {money(data.bank.amount, 'INR')}: paid by a payment batch that another pay HR person approves (the bank file comes from it).</p></div>
            <Link className="btn-secondary text-xs" to={`/payroll?tab=payouts&new=month&year=${ym.year}&month=${ym.month}${ent ? `&entity=${ent}` : ''}`}
              data-testid="files-pay-batch-link"><Send size={14} aria-hidden="true" /> Pay by Payment Batch</Link>
          </div>
          {files.map(([label, path, note, left]) => (
            <div key={label} className={`flex flex-wrap items-center gap-3 p-4 ${asking === left?.id ? '' : 'sm:flex-nowrap'}`}>
              <FileDown size={18} className="text-brand-600 shrink-0" />
              <div className="flex-1 min-w-0"><p className="font-medium text-slate-900">{label}</p>{note && <p className="text-xs text-slate-500">{note}</p>}
</div>
              <button className="btn-secondary text-xs" aria-label={`Download ${label}`} onClick={() => (left?.people.length ? setAsking(left.id) : saveBlob(path))}><Download size={14} /> Download</button>
              {left && asking === left.id && left.people.length > 0 && <MissingPanel {...left} ym={ym} entity={ent} onClose={() => setAsking(null)} />}
            </div>
          ))}
        </div>
      </>)}
      <Exceptions ym={ym} />
      <GulfFiles ym={ym} />
    </div>
  )
}

const FILE_FORMAT = { sif: 'WPS salary file (SIF)', layout: "The bank's own layout", list: 'Bank salary list' }

/* ─────────────────────────────────────── Gulf: Mudad and GOSI (Saudi Arabia), contributions; salaries by payment batch */
function GulfFiles({ ym }) {
  const q = `year=${ym.year}&month=${ym.month}`
  const { data, isLoading, error, refetch, isFetching } = useQuery({ queryKey: ['gulf-files', ym], queryFn: () => api.get(`/api/gulf/files?${q}`).then((r) => r.data) })
  if (isLoading) return <LoadingSpinner />
  if (error) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the Gulf files" />
  if (!data?.entities?.length) return null
  return (
    <div className="space-y-3" data-testid="gulf-files">
      <h3 className="font-semibold text-slate-800">Gulf</h3>
      {data.entities.map((e) => {
        // Phase 6 D: the server lists each country's files (UAE SIF; Mudad, GOSI; Qatar / Oman SIF; bank file; contributions)
        const files = (e.files || []).map((f) => [f.path === 'wps-sif' ? 'WPS salary file (SIF)' : f.path === 'mudad.xlsx' ? 'Mudad payroll'
          : f.path === 'gosi.xlsx' ? 'GOSI contributions' : f.label, `/api/gulf/${f.path}?entity_id=${e.entity_id}&${q}`])
        return (
          <div key={e.entity_id} className="card p-4 space-y-2" data-testid={`gulf-entity-${e.entity_id}`}>
            <div className="flex flex-wrap items-center gap-3">
              <p className="flex-1 min-w-0 font-medium text-slate-900 [overflow-wrap:anywhere]">{e.entity} <span className="text-xs text-slate-400">{plural(e.payroll_records, 'payroll record')} · net {money(e.net, e.currency)}
                {e.social_employer ? ` · social insurance ${money(e.social_employee + e.social_employer, e.currency)}` : ''}</span></p>
              {files.map(([label, path]) => (
                <button key={label} className="btn-secondary text-xs" aria-label={`Download ${label} for ${e.entity}`} onClick={() => saveBlob(path)}><Download size={14} /> {label}</button>
              ))}
              <Link className="btn-secondary text-xs" to={`/payroll?tab=payouts&new=month&${q}&entity=${e.entity_id}`} aria-label={`Pay ${e.entity}'s salaries by payment batch`}
                data-testid={`gulf-pay-batch-${e.entity_id}`}><Send size={14} aria-hidden="true" /> Pay by Payment Batch</Link>
            </div>
            {e.drafts > 0 && <p className="text-xs text-blue-700">{e.drafts} still {e.drafts === 1 ? 'a draft' : 'drafts'}, not in the files: finalise them on Payroll → Run payroll.</p>}
            {e.setup_missing.length > 0 && <p className="text-xs text-red-600 flex gap-1"><AlertTriangle size={13} className="mt-0.5 shrink-0" />Set the {e.setup_missing.join(' and ')} on Organisation → {e.entity} → Country rules.</p>}
            {e.missing.length > 0 && <p className="text-xs text-amber-700 flex gap-1"><AlertTriangle size={13} className="mt-0.5 shrink-0" />
              {e.missing.length} left out (no ID no., IBAN{['uae', 'qatar', 'oman'].includes(e.pack) ? ' or bank code' : ''}): {e.missing.slice(0, 3).map((m) => m.name).join(', ')}{e.missing.length > 3 ? ` and ${e.missing.length - 3} more` : ''}</p>}
            <GulfBankFile entity={e} />
          </div>
        )
      })}
      <p className="text-xs text-slate-400">The WPS and bank salary files come from an approved payment batch (Payroll → Payouts). Built from the public WPS, Mudad and insurer formats: check them once with your bank, Mudad and the insurer before the first real upload.</p>
    </div>
  )
}

/* 34 G / Phase 7: the company's salary file settings (the file itself comes from an approved payment batch) */
function GulfBankFile({ entity }) {
  const qc = useQueryClient()
  const id = entity.entity_id
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(null)
  const [error, setError] = useState('')
  const s = useQuery({ queryKey: ['gulf-bank-settings', id], enabled: open,
    queryFn: () => api.get('/api/gulf/bank-file-settings', { params: { entity_id: id } }).then((r) => r.data) })
  const cur = form || (s.data ? { layout_id: s.data.layout_id ? String(s.data.layout_id) : '', debit_iban: s.data.debit_iban, bank_customer_id: s.data.bank_customer_id, mol_id: s.data.mol_id,
    file_format: s.data.file_format, per_person_limit: String(s.data.per_person_limit ?? ''), per_batch_limit: String(s.data.per_batch_limit ?? '') } : null)
  const set = (k, v) => { setForm({ ...cur, [k]: v }); setError('') }
  const save = useMutation({
    mutationFn: () => api.put('/api/gulf/bank-file-settings', { entity_id: id, ...cur, layout_id: cur.layout_id ? Number(cur.layout_id) : null,
      per_person_limit: cur.per_person_limit ? Number(cur.per_person_limit) : null, per_batch_limit: cur.per_batch_limit ? Number(cur.per_batch_limit) : null }).then((r) => r.data),
    onSuccess: () => { setForm(null); qc.invalidateQueries({ queryKey: ['gulf-bank-settings', id] }); qc.invalidateQueries({ queryKey: ['gulf-files'] }); toast.success('Bank file settings saved') },
    onError: (e) => setError(errorText(e, 'Could not save the bank file settings')),
  })
  // §66 phase 6, as India's account: the IBAN comes masked; Show fills it in (logged)
  const reveal = useMutation({
    mutationFn: () => api.post('/api/payouts/accounts/reveal', null, { params: { entity_id: id } }).then((r) => r.data),
    onSuccess: (r) => { if (r.account_number) setForm({ ...cur, debit_iban: r.account_number }) },
    onError: (e) => toast.error(errorText(e, 'Could not show the IBAN')),
  })
  const masked = !!cur && String(cur.debit_iban || '').includes('•')
  const left = entity.bank_file?.left_out || []
  const p = `gbf-${id}`
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`gulf-bank-file-${id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <p className="flex-1 min-w-0 text-sm text-slate-700">Salary File Settings{entity.bank_file?.file_format && <span className="text-xs text-slate-500"> · {FILE_FORMAT[entity.bank_file.file_format] || entity.bank_file.file_format}</span>}</p>
        <button type="button" className="btn-secondary text-xs" aria-expanded={open} onClick={() => setOpen((v) => !v)}>Settings</button>
      </div>
      {entity.bank_file?.file_format === 'layout' && !entity.bank_file?.layout_id && <p className="text-xs text-slate-500">Pick the bank's layout under Settings first.</p>}
      {left.length > 0 && <p className="text-xs text-amber-700 flex gap-1"><AlertTriangle size={13} className="mt-0.5 shrink-0" />
        {left.length} not in a payment batch: {left.slice(0, 3).map((m) => `${m.name} (${m.why})`).join(', ')}{left.length > 3 ? ` and ${left.length - 3} more` : ''}</p>}
      {open && (s.error ? <LoadError compact error={s.error} onRetry={s.refetch} retrying={s.isFetching} fallback="Could not load the bank settings" /> : s.isLoading || !cur ? <LoadingSpinner /> : (
        <form className="grid gap-3 sm:grid-cols-2" noValidate onSubmit={(ev) => { ev.preventDefault(); save.mutate() }}>
          <div><label className="label" htmlFor={`${p}-format`}>File format</label>
            <select id={`${p}-format`} className="input" value={cur.file_format} onChange={(ev) => set('file_format', ev.target.value)} disabled={save.isPending} data-testid={`${p}-format`}>
              {(s.data.formats || []).map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
            </select></div>
          <div><label className="label" htmlFor={`${p}-layout`}>Bank layout</label>
            <select id={`${p}-layout`} className="input" value={cur.layout_id} onChange={(ev) => set('layout_id', ev.target.value)} disabled={save.isPending}>
              <option value="">Not chosen</option>
              {(s.data.layouts || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select></div>
          <div><label className="label" htmlFor={`${p}-iban`}>IBAN paid from</label>
            <input id={`${p}-iban`} className="input font-mono" dir="ltr" maxLength={40} value={cur.debit_iban} onChange={(ev) => set('debit_iban', ev.target.value)} disabled={save.isPending}
              aria-describedby={masked ? `${p}-iban-note` : undefined} />
            {masked && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid={`${p}-iban-masked`}>
                <span id={`${p}-iban-note`}>The IBAN is masked: leave it to keep it, or type a new one.</span>
                {s.data.can_reveal && (
                  <button type="button" className="btn-secondary text-xs" onClick={() => reveal.mutate()} disabled={reveal.isPending || save.isPending} data-testid={`${p}-iban-show`}>
                    {reveal.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />} Show IBAN
                  </button>
                )}
              </div>
            )}</div>
          <div><label className="label" htmlFor={`${p}-cust`}>Company's ID at the bank</label>
            <input id={`${p}-cust`} className="input font-mono" dir="ltr" maxLength={20} value={cur.bank_customer_id} onChange={(ev) => set('bank_customer_id', ev.target.value)} disabled={save.isPending} /></div>
          <div><label className="label" htmlFor={`${p}-mol`}>MOL / establishment ID</label>
            <input id={`${p}-mol`} className="input font-mono" dir="ltr" maxLength={20} value={cur.mol_id} placeholder={s.data.mol_id_used || ''} onChange={(ev) => set('mol_id', ev.target.value)} disabled={save.isPending} />
            {!cur.mol_id && s.data.mol_id_used && <p className="text-xs text-slate-400 mt-1">Empty: {s.data.mol_id_used} from the country rules is used.</p>}</div>
          <div><label className="label" htmlFor={`${p}-person`}>Limit per person ({s.data.currency})</label>
            <input id={`${p}-person`} type="number" min={0} step="1" inputMode="decimal" className="input" value={cur.per_person_limit} onChange={(ev) => set('per_person_limit', ev.target.value)} disabled={save.isPending} /></div>
          <div><label className="label" htmlFor={`${p}-batch`}>Limit per batch ({s.data.currency})</label>
            <input id={`${p}-batch`} type="number" min={0} step="1" inputMode="decimal" className="input" value={cur.per_batch_limit} onChange={(ev) => set('per_batch_limit', ev.target.value)} disabled={save.isPending} /></div>
          <p className="sm:col-span-2 text-xs text-slate-500">{(s.data.layouts || []).find((l) => String(l.id) === cur.layout_id)?.note || 'The layouts are on Payroll → Payouts → Bank file layouts; copy one to change it.'}</p>
          <div className="sm:col-span-2 flex justify-end">
            <button className="btn-primary text-xs" disabled={save.isPending}>{save.isPending ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} {save.isPending ? 'Saving…' : 'Save'}</button>
          </div>
        </form>
      ))}
      {error && <p className="text-xs text-red-600" role="alert">{error}</p>}
    </div>
  )
}

/* ─────────────────────────────────────── Minimum wages */
function MinimumWages() {
  const qc = useQueryClient()
  const { data, isLoading, error, refetch, isFetching } = useQuery({ queryKey: ['min-wages'], queryFn: () => api.get('/api/compliance/minimum-wages').then((r) => r.data) })
  const [form, setForm] = useState({ state: '', skill_grade: 'unskilled', monthly: '', daily: '', effective_from: iso(new Date()), notes: '' })
  const [errs, setErrs] = useState({})
  const add = useMutation({
    mutationFn: (b) => api.post('/api/compliance/minimum-wages', b).then((r) => r.data),
    onSuccess: (m) => { qc.invalidateQueries({ queryKey: ['min-wages'] }); toast.success(`Minimum wage saved: ${m.state}, ${m.skill_grade}`) },
    onError: (e) => { const r = splitErrors(e, ['state', 'skill_grade', 'monthly', 'daily', 'effective_from'], 'Could not save the minimum wage'); setErrs(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/compliance/minimum-wages/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['min-wages'] }),
    onError: (e) => toast.error(errorText(e, 'Could not delete the minimum wage')),
  })
  const setMw = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrs((er) => ({ ...er, [k]: undefined, ...(k === 'daily' ? { monthly: undefined } : {}) })) }
  const submitMw = (e) => {
    e.preventDefault()
    const er = checkAll(form, {
      state: { required: true, label: 'State', min: 2, max: 40 },
      effective_from: { required: true, label: 'From', minDate: isoDaysFromToday(-3653), maxDate: isoDaysFromToday(366), minDateText: 'Within the last 10 years', maxDateText: 'Within the next year' },
      monthly: { minNum: 1000, maxNum: 1_000_000 }, daily: { minNum: 50, maxNum: 50_000 },
    }, ['monthly', 'daily'])
    if (!er.monthly && !er.daily && !form.monthly && !form.daily) er.monthly = 'Give the monthly or the daily minimum (basic + VDA)'
    if (!er.monthly && !er.daily && form.monthly && form.daily && Number(form.daily) > Number(form.monthly)) er.daily = 'The daily minimum is more than the monthly one: check them'
    setErrs(er)
    if (Object.keys(er).length) { focusFirstError(); return }
    add.mutate({ ...form, monthly: form.monthly ? Number(form.monthly) : null, daily: form.daily ? Number(form.daily) : null, notes: form.notes || null })
  }
  if (isLoading) return <LoadingSpinner />
  if (error) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the minimum wages" />
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">The state minimum (basic + VDA) for each skill grade, from a date. When VDA changes, add a new row from its date. Payroll flags anyone paid less (their site's state and their grade on the Employees page).</p>
      <form className="card p-4 grid gap-3 md:grid-cols-[1.4fr_1.2fr_1fr_1fr_1fr_auto] items-start" data-testid="mw-form" noValidate onSubmit={submitMw}>
        <div><label className="label label-req" htmlFor="mw-state">State</label><input id="mw-state" className="input" maxLength={40} placeholder="Maharashtra" value={form.state} onChange={setMw('state')} {...invalidProps('mw-state', errs.state)} /><FieldMsg id="mw-state" text={errs.state} /></div>
        <div><label className="label" htmlFor="mw-grade">Skill grade</label>
          <select id="mw-grade" className="input" value={form.skill_grade} onChange={setMw('skill_grade')}>{GRADES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        <div><label className="label" htmlFor="mw-monthly">A month</label><input id="mw-monthly" type="number" inputMode="decimal" min="0" step="0.01" className="input" value={form.monthly} onChange={setMw('monthly')} {...invalidProps('mw-monthly', errs.monthly)} /><FieldMsg id="mw-monthly" text={errs.monthly} /></div>
        <div><label className="label" htmlFor="mw-daily">A day</label><input id="mw-daily" type="number" inputMode="decimal" min="0" step="0.01" className="input" value={form.daily} onChange={setMw('daily')} {...invalidProps('mw-daily', errs.daily)} /><FieldMsg id="mw-daily" text={errs.daily} /></div>
        <div><label className="label label-req" htmlFor="mw-from">From</label><input id="mw-from" type="date" className="input" value={form.effective_from} onChange={setMw('effective_from')} {...invalidProps('mw-from', errs.effective_from)} /><FieldMsg id="mw-from" text={errs.effective_from} /></div>
        <button type="submit" className="btn-primary md:mt-6" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add</button>
      </form>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full text-sm sm:min-w-[560px]" data-testid="mw-table">
          <thead className="table-head"><tr>{['State', 'Grade', 'A Month', 'A Day', 'From', ''].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {data.rows.length === 0 && <tr><td colSpan={6}><EmptyState icon={Scale} compact title="No Minimum Wages Yet" text="None yet: add your states' notified rates above." /></td></tr>}
            {data.rows.map((m) => (
              <tr key={m.id}><td className="px-4 py-3">{m.state}</td><td className="px-4 py-3">{GRADES.find(([v]) => v === m.skill_grade)?.[1]}</td>
                <td className="px-4 py-3">{m.monthly ? money(m.monthly, 'INR') : '—'}</td><td className="px-4 py-3">{m.daily ? money(m.daily, 'INR') : '—'}</td>
                <td className="px-4 py-3">{m.effective_from}</td>
                <td className="px-4 py-3 text-end"><button className="p-1 text-slate-400 hover:text-red-600" aria-label={`Delete ${m.state} ${m.skill_grade}`} onClick={() => del.mutate(m.id)}><Trash2 size={14} /></button></td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────── Loans, advances and deductions */
function LoansDeductions() {
  const qc = useQueryClient()
  const [ym, setYm] = useState(() => { const d = new Date(); return { year: d.getFullYear(), month: d.getMonth() + 1 } })
  const loans = useQuery({ queryKey: ['loans'], queryFn: () => api.get('/api/compliance/loans').then((r) => r.data) })
  const deds = useQuery({ queryKey: ['deductions', ym], queryFn: () => api.get(`/api/compliance/deductions?year=${ym.year}&month=${ym.month}`).then((r) => r.data) })
  const [loan, setLoan] = useState({ employee_id: '', kind: 'advance', amount: '', instalment: '', reason: '' })
  const [ded, setDed] = useState({ employee_id: '', kind: 'canteen', amount: '', note: '' })
  const [dedErr, setDedErr] = useState('')
  const [loanErrs, setLoanErrs] = useState({})
  const [dedErrs, setDedErrs] = useState({})
  const addLoan = useMutation({
    mutationFn: (b) => api.post('/api/compliance/loans', b).then((r) => r.data),
    onSuccess: (l) => { qc.invalidateQueries({ queryKey: ['loans'] }); toast.success(`${l.kind === 'loan' ? 'Loan' : 'Advance'} added for ${l.employee_name}`); setLoan({ ...loan, amount: '', instalment: '', reason: '' }) },
    onError: (e) => { const r = splitErrors(e, ['employee_id', 'kind', 'amount', 'instalment', 'reason'], 'Could not add the advance or loan'); setLoanErrs(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const cancelLoan = useMutation({ mutationFn: (id) => api.post(`/api/compliance/loans/${id}/cancel`), onSuccess: () => qc.invalidateQueries({ queryKey: ['loans'] }),
    onError: (e) => toast.error(errorText(e, 'Could not stop the recovery')) })
  const addDed = useMutation({
    mutationFn: (b) => api.post('/api/compliance/deductions', b).then((r) => r.data),
    onSuccess: (d) => { setDedErr(''); qc.invalidateQueries({ queryKey: ['deductions'] }); qc.invalidateQueries({ queryKey: ['pay-inputs'] }); toast.success(`Deduction added for ${d.employee_name}`); setDed({ ...ded, amount: '', note: '' }) },
    onError: (e) => { const r = splitErrors(e, ['employee_id', 'kind', 'amount', 'note'], 'Could not add the deduction'); setDedErrs(r.fields); setDedErr(r.text); focusFirstError() },
  })
  const delDed = useMutation({
    mutationFn: (id) => api.delete(`/api/compliance/deductions/${id}`),
    onSuccess: () => { setDedErr(''); qc.invalidateQueries({ queryKey: ['deductions'] }); qc.invalidateQueries({ queryKey: ['pay-inputs'] }) },
    onError: (e) => setDedErr(errorText(e, 'Could not remove the deduction')),
  })
  const pick = (v, on, id, err) => (
    <EmployeePick id={id} value={v} onChange={(e) => on(e.target.value)} placeholder="Employee…" optionLabel={(p) => p.name} {...invalidProps(id, err)} />)
  const setL = (k, v) => { setLoan({ ...loan, [k]: v }); setLoanErrs(drop(k)) }
  const setD = (k, v) => { setDed({ ...ded, [k]: v }); setDedErrs(drop(k)); setDedErr('') }
  const submitLoan = (e) => {
    e.preventDefault()
    const er = checkAll(loan, { employee_id: { required: true, requiredText: 'Pick the employee' }, amount: { required: true, label: 'Amount' },
      instalment: { required: true, label: 'The monthly instalment' }, reason: { max: 300 } }, ['amount', 'instalment'])
    if (!er.amount && !er.instalment && Number(loan.instalment) > Number(loan.amount)) er.instalment = "The monthly instalment can't be more than the amount"
    setLoanErrs(er)
    if (Object.keys(er).length) { focusFirstError(); return }
    addLoan.mutate({ employee_id: Number(loan.employee_id), kind: loan.kind, amount: Number(loan.amount), instalment: Number(loan.instalment), start_year: ym.year, start_month: ym.month, reason: loan.reason || null })
  }
  const submitDed = (e) => {
    e.preventDefault()
    const er = checkAll(ded, { employee_id: { required: true, requiredText: 'Pick the employee' }, amount: { required: true, label: 'Amount' },
      note: { max: 300, required: ['fine', 'damage', 'shortage'].includes(ded.kind), requiredText: ded.kind === 'shortage' ? 'Say what the cash shortage is for (the register shows it)' : 'Say what the fine or damage is for (the register shows it)' } }, ['amount'])
    setDedErrs(er)
    setDedErr('')
    if (Object.keys(er).length) { focusFirstError(); return }
    addDed.mutate({ employee_id: Number(ded.employee_id), year: ym.year, month: ym.month, kind: ded.kind, amount: Number(ded.amount), note: ded.note || null })
  }
  return (
    <div className="space-y-6">
      <p className="text-sm text-slate-500">Payroll takes them automatically when it computes the month. In India all deductions together stay within 50% of wages and fines within 3% (Payment of Wages Act); what doesn't fit waits (a loan instalment) or is reported.</p>
      <section className="space-y-2">
        <h3 className="font-semibold text-slate-800 flex items-center gap-2"><HandCoins size={16} /> Advances and Loans</h3>
        <form className="card p-4 grid gap-3 md:grid-cols-[2fr_1fr_1fr_1fr_2fr_auto] items-start" data-testid="loan-form" noValidate onSubmit={submitLoan}>
          <div><label className="label label-req" htmlFor="ln-emp">Employee</label>{pick(loan.employee_id, (v) => setL('employee_id', v), 'ln-emp', loanErrs.employee_id)}<FieldMsg id="ln-emp" text={loanErrs.employee_id} /></div>
          <div><label className="label" htmlFor="ln-kind">Kind</label><select id="ln-kind" className="input" value={loan.kind} onChange={(e) => setL('kind', e.target.value)}><option value="advance">Advance</option><option value="loan">Loan</option></select></div>
          <div><label className="label label-req" htmlFor="ln-amount">Amount</label><input id="ln-amount" type="number" inputMode="decimal" min="0.01" step="0.01" className="input" value={loan.amount} onChange={(e) => setL('amount', e.target.value)} {...invalidProps('ln-amount', loanErrs.amount)} /><FieldMsg id="ln-amount" text={loanErrs.amount} /></div>
          <div><label className="label label-req" htmlFor="ln-inst">A month</label><input id="ln-inst" type="number" inputMode="decimal" min="0.01" step="0.01" className="input" value={loan.instalment} onChange={(e) => setL('instalment', e.target.value)} {...invalidProps('ln-inst', loanErrs.instalment)} /><FieldMsg id="ln-inst" text={loanErrs.instalment} /></div>
          <div><label className="label" htmlFor="ln-reason">Reason</label><input id="ln-reason" className="input" maxLength={300} value={loan.reason} onChange={(e) => setL('reason', e.target.value)} {...invalidProps('ln-reason', loanErrs.reason)} /><FieldMsg id="ln-reason" text={loanErrs.reason} /></div>
          <button type="submit" className="btn-primary md:mt-6" disabled={addLoan.isPending}>{addLoan.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add</button>
          <p className="md:col-span-6 text-xs text-slate-400">Recovered from {MONTHS[ym.month - 1]} {ym.year} (the month picked below).</p>
        </form>
        {loans.isLoading ? <LoadingSpinner /> : loans.error ? <LoadError compact error={loans.error} onRetry={loans.refetch} retrying={loans.isFetching} fallback="Could not load the loans" /> : (
          <div className="card overflow-x-auto">
            <table className="w-full min-w-full text-sm sm:min-w-[640px]" data-testid="loans-table">
              <thead className="table-head"><tr>{['Employee', 'Kind', 'Amount', 'A Month', 'Recovered', 'Balance', 'Status', ''].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {loans.data.length === 0 && <tr><td colSpan={8}><EmptyState icon={HandCoins} compact title="No Advances or Loans" text="Add one above; payroll recovers it month by month." /></td></tr>}
                {loans.data.map((l) => (
                  <tr key={l.id}><td className="px-4 py-3 font-medium max-w-[14rem] truncate" title={l.employee_name}>{l.employee_name}</td><td className="px-4 py-3">{l.kind}</td><td className="px-4 py-3">{money(l.amount, 'INR')}</td>
                    <td className="px-4 py-3">{money(l.instalment, 'INR')}</td><td className="px-4 py-3">{money(l.recovered, 'INR')}</td><td className="px-4 py-3 font-medium">{money(l.balance, 'INR')}</td>
                    <td className="px-4 py-3"><Badge s={l.status} /></td>
                    <td className="px-4 py-3 text-end">{l.status === 'active' && <button className="text-xs text-slate-500 hover:text-red-600" onClick={() => cancelLoan.mutate(l.id)}>Stop</button>}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold text-slate-800 flex items-center gap-2"><Coins size={16} /> Deductions for a Month</h3><MonthPicker id="ded" value={ym} onChange={setYm} /></div>
        <form className="card p-4 grid gap-3 md:grid-cols-[2fr_1fr_1fr_2fr_auto] items-start" data-testid="ded-form" noValidate onSubmit={submitDed}>
          <div><label className="label label-req" htmlFor="dd-emp">Employee</label>{pick(ded.employee_id, (v) => setD('employee_id', v), 'dd-emp', dedErrs.employee_id)}<FieldMsg id="dd-emp" text={dedErrs.employee_id} /></div>
          <div><label className="label" htmlFor="dd-kind">Kind</label><select id="dd-kind" className="input" value={ded.kind} onChange={(e) => setD('kind', e.target.value)}>{DEDUCTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          <div><label className="label label-req" htmlFor="dd-amount">Amount</label><input id="dd-amount" type="number" inputMode="decimal" min="0.01" step="0.01" className="input" value={ded.amount} onChange={(e) => setD('amount', e.target.value)} {...invalidProps('dd-amount', dedErrs.amount)} /><FieldMsg id="dd-amount" text={dedErrs.amount} /></div>
          <div><label className={`label${['fine', 'damage', 'shortage'].includes(ded.kind) ? ' label-req' : ''}`} htmlFor="dd-note">What for</label><input id="dd-note" className="input" maxLength={300} placeholder={ded.kind === 'fine' ? 'the act or omission (required)' : ''} value={ded.note} onChange={(e) => setD('note', e.target.value)} {...invalidProps('dd-note', dedErrs.note)} /><FieldMsg id="dd-note" text={dedErrs.note} /></div>
          <button type="submit" className="btn-primary md:mt-6" disabled={addDed.isPending}>{addDed.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add</button>
          {dedErr && <div className="md:col-span-5"><FormError text={dedErr} testid="ded-error" /></div>}
        </form>
        {deds.isLoading ? <LoadingSpinner /> : deds.error ? <LoadError compact error={deds.error} onRetry={deds.refetch} retrying={deds.isFetching} fallback="Could not load the deductions" /> : (
          <div className="card divide-y divide-slate-100" data-testid="ded-list">
            {deds.data.length === 0 && <EmptyState icon={Coins} compact title="No Deductions This Month" text="Add canteen, uniform, fine or other deductions above; payroll takes them." />}
            {deds.data.map((d) => (
              <div key={d.id} className="flex flex-wrap sm:flex-nowrap items-center gap-3 p-3 text-sm">
                <span className="flex-1 min-w-0 [overflow-wrap:anywhere]"><span className="font-medium">{d.employee_name}</span> · {DEDUCTIONS.find(([v]) => v === d.kind)?.[1]}{d.note ? `: ${d.note}` : ''}</span>
                {d.source === 'sheet' && <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-violet-50 text-violet-700 whitespace-nowrap" data-testid={`ded-sheet-${d.id}`}>from the sheet</span>}
                <span className="font-medium text-red-600 whitespace-nowrap">− {money(d.amount, 'INR')}</span>
                <button className="p-1 text-slate-400 hover:text-red-600" aria-label={`Delete deduction ${d.id}`} onClick={() => delDed.mutate(d.id)}><Trash2 size={14} /></button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────── Contractors: challans and licences */
function ChallanUpload({ row, kind, ym, onDone }) {
  const [busy, setBusy] = useState(false)
  const [challan_no, setNo] = useState('')
  const upload = async (file) => {
    if (!file) return
    const fd = new FormData()
    Object.entries({ agency_id: row.agency_id, year: ym.year, month: ym.month, kind, challan_no }).forEach(([k, v]) => fd.append(k, v))
    fd.append('file', file)
    setBusy(true)
    try { await api.post('/api/compliance/challans', fd); toast.success(`${kind.toUpperCase()} challan uploaded for ${row.agency}`); setNo(''); onDone() }
    catch (e) { toast.error(errorText(e, 'Could not upload')) } finally { setBusy(false) }
  }
  const c = row[kind]
  return (
    <div className="flex flex-wrap items-center gap-2">
      {c ? <button className="text-xs text-brand-700 underline max-w-[10rem] truncate" title={c.challan_no || c.file_name} onClick={() => saveBlob(`/api/compliance/challans/${c.id}/file`)}>{c.challan_no || c.file_name}</button>
        : <span className={`text-xs ${row.missing.includes(kind) ? 'text-red-600 font-medium' : 'text-slate-400'}`}>{row.missing.includes(kind) ? 'Missing' : '—'}</span>}
      <input aria-label={`${kind.toUpperCase()} challan no. for ${row.agency}`} className="input py-1 text-xs w-28" placeholder="Challan no." value={challan_no} onChange={(e) => setNo(e.target.value)} />
      <label className="btn-secondary text-xs cursor-pointer" aria-label={`Upload ${kind} challan for ${row.agency}`}>
        {busy ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
        <input type="file" accept=".pdf,.jpg,.jpeg,.png" className="hidden" data-testid={`challan-${kind}-${row.agency_id}`} onChange={(e) => upload(e.target.files?.[0])} />
      </label>
    </div>
  )
}

function Contractors() {
  const qc = useQueryClient()
  const [ym, setYm] = useState(lastMonth)
  const { data, isLoading, error, refetch, isFetching } = useQuery({ queryKey: ['challans', ym], queryFn: () => api.get(`/api/compliance/challans?year=${ym.year}&month=${ym.month}`).then((r) => r.data) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['challans'] })
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-500">Each agency's PF and ESI challans for the month, and its contract labour licence (Agencies page). Missing ones are flagged.</p>
        <MonthPicker id="ch" value={ym} onChange={setYm} />
      </div>
      {isLoading ? <LoadingSpinner /> : error ? <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the challans" /> : data.rows.length === 0 ? <div className="card"><EmptyState icon={HardHat} compact title="No Active Agencies" text="Add contractor agencies on the Agencies page; their challans show here." /></div> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[720px]" data-testid="challans-table">
            <thead className="table-head"><tr>{['Agency', 'Staff', 'Licence', 'PF Challan', 'ESI Challan'].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.rows.map((r) => (
                <tr key={r.agency_id} data-testid={`challan-row-${r.agency_id}`}>
                  <td className="px-4 py-3 font-medium max-w-[14rem] truncate" title={r.agency}>{r.agency}</td><td className="px-4 py-3">{r.staff}</td>
                  <td className="px-4 py-3">{r.licence === 'ok' ? <span className="text-xs text-green-700">{r.licence_no}{r.licence_expiry ? ` · until ${r.licence_expiry}` : ''}</span>
                    : <span className="text-xs font-medium text-red-600">{r.licence === 'expired' ? `Expired ${r.licence_expiry}` : 'No licence on file'}</span>}</td>
                  <td className="px-4 py-3"><ChallanUpload row={r} kind="pf" ym={ym} onDone={refresh} /></td>
                  <td className="px-4 py-3"><ChallanUpload row={r} kind="esi" ym={ym} onDone={refresh} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Statutory bonus */
function Bonus() {
  const now = new Date()
  const [fy, setFy] = useState(now.getMonth() >= 3 ? now.getFullYear() - 1 : now.getFullYear() - 2)
  const { data, isLoading, error, refetch, isFetching } = useQuery({ queryKey: ['bonus', fy], queryFn: () => api.get(`/api/compliance/bonus?fy=${fy}`).then((r) => r.data) })
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-500">Payment of Bonus Act, from the computed payroll: staff up to the eligibility salary who worked 30 days or more, on wages capped at the ceiling (or the minimum wage), at the entity's bonus %.</p>
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Financial year" className="input w-44 py-1.5" value={fy} onChange={(e) => setFy(Number(e.target.value))}>
            {Array.from({ length: 5 }, (_, i) => now.getFullYear() - i).map((y) => <option key={y} value={y}>FY {y}–{String(y + 1).slice(2)}</option>)}
          </select>
          <button className="btn-secondary text-xs" onClick={() => saveBlob(`/api/compliance/bonus.xlsx?fy=${fy}`)}><Download size={14} /> Excel</button>
        </div>
      </div>
      {isLoading ? <LoadingSpinner /> : error ? <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the bonus" /> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[640px]" data-testid="bonus-table">
            <thead className="table-head"><tr>{['Employee', 'Months', 'Paid Days', 'Bonus Wages', '%', 'Bonus'].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.rows.length === 0 && <tr><td colSpan={6}><EmptyState icon={Gift} compact title="No Bonus to Show" text={`No payroll computed in ${data.label}.`} /></td></tr>}
              {data.rows.map((r) => (
                <tr key={r.employee_id}><td className="px-4 py-3 font-medium">{r.name}</td><td className="px-4 py-3">{r.months}</td><td className="px-4 py-3">{r.paid_days}</td>
                  <td className="px-4 py-3">{money(r.bonus_wages, r.currency)}</td><td className="px-4 py-3">{r.percent}</td>
                  <td className="px-4 py-3">{r.eligible ? <span className="font-medium">{money(r.bonus, r.currency)}</span> : <span className="text-xs text-slate-400">Not eligible: {r.why_not}</span>}</td></tr>
              ))}
            </tbody>
            {data.rows.length > 0 && <tfoot><tr><td colSpan={5} className="px-4 py-3 text-end font-semibold">Total</td><td className="px-4 py-3 font-semibold">{money(data.total, 'INR')}</td></tr></tfoot>}
          </table>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Full & final settlement */
function Settlement() {
  const qc = useQueryClient()
  const [form, setForm] = useState({ employee_id: '', last_working_day: iso(new Date()), reason: 'resignation', notice_shortfall_days: '0', notice_pay_days: '',
    redundancy_amount: '', redundancy_reason: '', extras: [] })
  const [preview, setPreview] = useState(null)
  const [errs, setErrs] = useState({})
  const [error, setError] = useState('')
  const list = useQuery({ queryKey: ['settlements'], queryFn: () => api.get('/api/compliance/settlements').then((r) => r.data) })
  // 69: HR's own redundancy figure (with its reason) only for a redundancy
  const ownFigure = form.reason === 'redundancy' && form.redundancy_amount !== ''
  const body = () => ({ employee_id: Number(form.employee_id), last_working_day: form.last_working_day, reason: form.reason,
    notice_shortfall_days: Number(form.notice_shortfall_days || 0), notice_pay_days: form.notice_pay_days === '' ? null : Number(form.notice_pay_days),   // §79: blank = the law's notice (Jamaica)
    ...(ownFigure ? { redundancy_amount: Number(form.redundancy_amount), redundancy_reason: form.redundancy_reason.trim() } : {}),
    extra_items: form.extras.filter((x) => x.label && x.amount !== '').map((x) => ({ label: x.label, amount: Number(x.amount) })) })
  const FNF_FIELDS = ['employee_id', 'last_working_day', 'reason', 'notice_shortfall_days', 'notice_pay_days', 'redundancy_amount', 'redundancy_reason', 'notes']
  const fnfFail = (fallback) => (e) => { const r = splitErrors(e, (k) => FNF_FIELDS.includes(k) || k.startsWith('extra_items'), fallback); setErrs(r.fields); setError(r.text); focusFirstError() }
  const run = useMutation({ mutationFn: (b) => api.post('/api/compliance/settlements/preview', b).then((r) => r.data), onSuccess: (d) => { setError(''); setPreview(d) }, onError: fnfFail('Could not work out the full & final') })
  const save = useMutation({
    mutationFn: (b) => api.post('/api/compliance/settlements', b).then((r) => r.data),
    onSuccess: (s) => { setError(''); qc.invalidateQueries({ queryKey: ['settlements'] }); toast.success(`Full & final saved for ${s.employee_name} (draft)`) },
    onError: fnfFail('Could not save the full & final'),
  })
  const setF = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrs(drop(k)) }
  const submitFnf = (e) => {
    e.preventDefault()
    const er = checkForm(form, { employee_id: { required: true, requiredText: 'Pick the employee' }, last_working_day: { required: true, label: 'Last working day' },
      notice_shortfall_days: { minNum: 0, maxNum: 180 }, notice_pay_days: { integer: true, minNum: 0, maxNum: 365 },
      ...(ownFigure ? { redundancy_amount: { minNum: 0, maxNum: 100_000_000 } } : {}) })
    if (ownFigure && form.redundancy_reason.trim().length < 5) er.redundancy_reason = 'Say why the redundancy pay is changed (5 letters or more)'
    form.extras.forEach((x, i) => {
      if (!x.label && x.amount === '') return
      const m = x.label.trim().length < 2 ? 'A label of 2 to 120 characters' : x.amount === '' || !Number.isFinite(Number(x.amount)) ? 'Enter a number' : ''
      if (m) er[`extra_items.${i}`] = m
    })
    setErrs(er)
    setError('')
    if (Object.keys(er).length) { focusFirstError(); return }
    run.mutate(body())
  }
  const approve = useMutation({
    mutationFn: (id) => api.post(`/api/compliance/settlements/${id}/approve`).then((r) => r.data),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ['settlements'] }); qc.invalidateQueries({ queryKey: ['loans'] }); toast.success(`Full & final approved: ${s.employee_name}`) },
    onError: (e) => toast.error(errorText(e, 'Could not approve')),
  })
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">On exit: the last month's salary to the last working day, unused earned leave (under a site's days-worked rule, as in Karnataka: one day for every 20 worked), gratuity (5 years' service; 15/26 of the monthly basic a year), notice pay in lieu and redundancy pay, less notice not served and loan balances. Save as a draft, then approve.</p>
      <form className="card p-4 space-y-3" data-testid="fnf-form" noValidate onSubmit={submitFnf}>
        <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-5">
          <div><label className="label label-req" htmlFor="fnf-emp">Employee</label>
            <EmployeePick id="fnf-emp" value={form.employee_id} onChange={(e) => { setF('employee_id')(e); setPreview(null) }}
              placeholder="Select…" optionLabel={(p) => p.name} {...invalidProps('fnf-emp', errs.employee_id)} /><FieldMsg id="fnf-emp" text={errs.employee_id} /></div>
          <div><label className="label label-req" htmlFor="fnf-lwd">Last working day</label><input id="fnf-lwd" type="date" className="input" value={form.last_working_day} onChange={setF('last_working_day')} {...invalidProps('fnf-lwd', errs.last_working_day)} /><FieldMsg id="fnf-lwd" text={errs.last_working_day} /></div>
          <div><label className="label" htmlFor="fnf-reason">Reason</label><select id="fnf-reason" className="input" value={form.reason} onChange={setF('reason')}>{REASONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          <div><label className="label" htmlFor="fnf-notice">Notice days not served</label><input id="fnf-notice" type="number" inputMode="decimal" min="0" max="180" step="0.5" className="input" value={form.notice_shortfall_days} onChange={setF('notice_shortfall_days')} {...invalidProps('fnf-notice', errs.notice_shortfall_days)} /><FieldMsg id="fnf-notice" text={errs.notice_shortfall_days} /></div>
          <div>
            <label className="label" htmlFor="fnf-notice-pay">Notice Pay in Lieu (Days)</label>
            <input id="fnf-notice-pay" type="number" inputMode="numeric" min="0" max="365" step="1" className="input" value={form.notice_pay_days} onChange={setF('notice_pay_days')}
              placeholder="0 (Jamaica: blank = the law's notice)" data-testid="fnf-notice-pay" {...invalidProps('fnf-notice-pay', errs.notice_pay_days)} />
            <FieldMsg id="fnf-notice-pay" text={errs.notice_pay_days} />
          </div>
        </div>
        {form.reason === 'redundancy' && (
          <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="fnf-redundancy">
            <legend className="px-1 text-sm font-medium text-slate-800">Redundancy Pay</legend>
            <p className="text-xs text-slate-500">Worked out by law where it applies (India: 15 days' pay for each completed year). To pay another amount, enter it with the reason; leave it empty to keep the worked-out amount.</p>
            <div className="grid gap-3 sm:grid-cols-[14rem_1fr]">
              <div>
                <label className="label" htmlFor="fnf-red-amount">HR's Amount <span className="font-normal text-slate-400">(optional)</span></label>
                <input id="fnf-red-amount" type="number" inputMode="decimal" min="0" step="0.01" className="input" value={form.redundancy_amount}
                  onChange={(e) => { setForm({ ...form, redundancy_amount: e.target.value }); setErrs((er) => ({ ...er, redundancy_amount: undefined, redundancy_reason: undefined })) }}
                  data-testid="fnf-red-amount" {...invalidProps('fnf-red-amount', errs.redundancy_amount)} />
                <FieldMsg id="fnf-red-amount" text={errs.redundancy_amount} />
              </div>
              <div>
                <label className={ownFigure ? 'label label-req' : 'label'} htmlFor="fnf-red-reason">Why It Is Changed</label>
                <input id="fnf-red-reason" className="input" maxLength={300} value={form.redundancy_reason} onChange={setF('redundancy_reason')}
                  placeholder="e.g. As agreed in the settlement letter" data-testid="fnf-red-reason"
                  {...invalidProps('fnf-red-reason', errs.redundancy_reason)} />
                <FieldMsg id="fnf-red-reason" text={errs.redundancy_reason} />
              </div>
            </div>
          </fieldset>
        )}
        {form.extras.map((x, i) => {
          const xe = errs[`extra_items.${i}`] || Object.entries(errs).find(([k]) => k.startsWith(`extra_items.${i}.`))?.[1]
          const setX = (k) => (e) => { setForm({ ...form, extras: form.extras.map((y, j) => (j === i ? { ...y, [k]: e.target.value } : y)) }); setErrs(drop(`extra_items.${i}`)) }
          return (
            <div key={i}>
              <div className="grid grid-cols-[2fr_1fr_auto] gap-2">
                <input id={`fnf-x-${i}`} aria-label={`Extra item ${i + 1}`} className="input py-1" maxLength={120} placeholder="e.g. pending bonus / damage" value={x.label} onChange={setX('label')} {...invalidProps(`fnf-x-${i}`, xe)} />
                <input aria-label={`Extra amount ${i + 1}`} className="input py-1" type="number" inputMode="decimal" step="0.01" placeholder="+ pay / − recover" value={x.amount} onChange={setX('amount')} />
                <button type="button" className="p-1 text-slate-400" aria-label={`Remove extra item ${i + 1}`} onClick={() => setForm({ ...form, extras: form.extras.filter((_, j) => j !== i) })}><X size={14} /></button>
              </div>
              <FieldMsg id={`fnf-x-${i}`} text={xe} />
            </div>
          )
        })}
        <FormError text={error} testid="fnf-error" />
        <div className="flex flex-wrap gap-2 justify-end">
          <button type="button" className="btn-secondary text-xs" onClick={() => setForm({ ...form, extras: [...form.extras, { label: '', amount: '' }] })}><Plus size={13} /> Item</button>
          <button className="btn-secondary" disabled={run.isPending}>{run.isPending && <Loader2 size={15} className="animate-spin" />} Work It Out</button>
          <button type="button" className="btn-primary" disabled={!preview || save.isPending} onClick={() => save.mutate(body())}>{save.isPending ? 'Saving…' : 'Save Draft'}</button>
        </div>
      </form>
      {preview && (
        <div className="card p-4 space-y-2" data-testid="fnf-preview">
          <p className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{preview.employee_name}</p>
          {preview.warnings.map((w) => <p key={w} className="text-xs text-amber-700 flex gap-1"><AlertTriangle size={13} className="shrink-0 mt-0.5" />{w}</p>)}
          <table className="w-full text-sm"><tbody className="divide-y divide-slate-100">
            {preview.items.map((i, k) => (
              <tr key={k}><td className="py-2">{i.label}
                {i.changed && <span className="chip bg-amber-50 text-amber-800 ms-1.5" data-testid="fnf-line-changed">HR's Amount</span>}
                {i.pending_decision && String(i.code || '').startsWith('loan:') && <span className="chip bg-amber-50 text-amber-800 ms-1.5" data-testid="fnf-line-decide">Decide After Saving</span>}
                <span className="block text-xs text-slate-400">{i.detail}</span></td>
                <td className={`py-2 text-end font-medium ${i.amount < 0 ? 'text-red-600' : ''}`}>{money(i.amount, preview.currency)}</td></tr>
            ))}
            <tr><td className="py-2 font-semibold">{preview.total < 0 ? 'They owe the company' : 'Total payable'}</td><td className={`py-2 text-end text-lg font-bold ${preview.total < 0 ? 'text-red-700' : 'text-brand-700'}`} data-testid="fnf-total">{money(Math.abs(preview.total || 0), preview.currency)}</td></tr>
          </tbody></table>
        </div>
      )}
      {list.error && <LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the settlements" />}
      {list.data?.length > 0 && (
        <div className="card divide-y divide-slate-100" data-testid="fnf-list">
          {list.data.map((s) => {
            const over = s.status === 'draft' && (s.items || []).find((i) => i.code === 'leave_over')
            const waiting = over && !s.leave_decision
            // 69: loans after a death wait for HR (recover or waive); decided ones say what was chosen
            const loans = (s.items || []).filter((i) => String(i.code || '').startsWith('loan:'))
            const pending = s.status === 'draft' ? loans.filter((i) => i.pending_decision) : []
            const decided = loans.filter((i) => i.decision)
            const done = () => qc.invalidateQueries({ queryKey: ['settlements'] })
            return (
            <div key={s.id} className="flex flex-wrap items-center gap-3 p-3 text-sm" data-testid={`fnf-row-${s.id}`}>
              <span className="flex-1 min-w-0 [overflow-wrap:anywhere]"><span className="font-medium">{s.employee_name}</span> · last day {s.last_working_day} · {s.reason.replaceAll('_', ' ')}
                {s.payee?.name && (
                  <span className="block text-xs text-slate-600" data-testid={`ff-payee-${s.id}`}>
                    Paid To: <span className="font-medium text-slate-800">{s.payee.name}</span>{s.payee.relation ? ` (${s.payee.relation})` : ''}{s.payee.phone ? <> · <span dir="ltr">{s.payee.phone}</span></> : ''}
                  </span>
                )}
                {s.payee?.nominees?.length > 0 && (                /* §80: a death's F&F split among the nominees */
                  <span className="block text-xs text-slate-600" data-testid={`ff-nominees-${s.id}`}>
                    Split: {s.payee.nominees.map((n) => `${n.name} ${n.share}%${n.amount != null ? ` (${money(n.amount, s.currency)})` : ''}`).join(' · ')}
                  </span>
                )}
              </span>
              <span className="font-semibold">{money(s.total, s.currency)}</span><Badge s={s.status} />
              <button className="btn-secondary text-xs" onClick={() => saveBlob(`/api/compliance/settlements/${s.id}.xlsx`)}><Download size={13} /> Excel</button>
              {s.status === 'draft' && <button className="btn-primary text-xs" aria-label={`Approve full and final of ${s.employee_name}`} disabled={!!waiting || pending.length > 0 || approve.isPending} onClick={() => approve.mutate(s.id)}><Check size={13} /> Approve</button>}
              {waiting && <LeaveDecision s={s} line={over} onDone={done} />}
              {pending.map((line) => <LoanDecision key={line.code} s={s} line={line} onDone={done} />)}
              {decided.map((line) => <p key={line.code} className="basis-full text-xs text-slate-500 [overflow-wrap:anywhere]" data-testid={`ff-loan-note-${loanId(line)}`}>{line.label}: {line.detail}</p>)}
              {s.leave_decision && <p className="basis-full text-xs text-slate-500 [overflow-wrap:anywhere]">Extra leave of {plural(s.leave_decision.days, 'day')}: {LEAVE_CHOICES.find(([v]) => v === s.leave_decision.choice)?.[1]}. {s.leave_decision.reason} ({s.leave_decision.by_name})</p>}
            </div>
          )})}
        </div>
      )}
    </div>
  )
}

/* India factory compliance (Phase 6 B). Managers see the overtime tab (their team); HR sees everything. */
export default function Compliance() {
  const { user, can } = useAuth()
  const isHR = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const tabs = [['overtime', 'Overtime', Timer],
    ...(isHR ? [['files', 'Monthly Files', FileDown], ...(can('payroll.compute') ? [['dues', 'Dues & Challans', Receipt]] : []), ['wages', 'Minimum Wages', Scale], ['rates', 'PT & LWF', Landmark],
      ['deductions', 'Loans & Deductions', HandCoins], ['contractors', 'Contractors', HardHat], ['bonus', 'Bonus', Gift], ['fnf', 'Full & Final', LogOut]] : [])]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'overtime'
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><Scale size={22} className="text-brand-600" /> Compliance</h1>
        <p className="text-sm text-slate-500 mt-0.5">India factory compliance, Gulf payroll files and Jamaica's TAJ returns: overtime rules, statutory files and registers, wages, deductions and exits. Every rate is data, to confirm with your compliance advisor.</p>
      </div>
      <Tabs label="Compliance" value={tab} onChange={(key) => setParams({ tab: key })}
        tabs={tabs.map(([key, label, Icon]) => ({ id: key, label, icon: Icon }))} />
      {tab === 'overtime' && <Overtime isHR={isHR} />}
      {isHR && tab === 'files' && <Files />}
      {isHR && tab === 'dues' && <StatutoryDues />}
      {isHR && tab === 'wages' && <MinimumWages />}
      {isHR && tab === 'rates' && <StatutoryRates />}
      {isHR && tab === 'deductions' && <LoansDeductions />}
      {isHR && tab === 'contractors' && <Contractors />}
      {isHR && tab === 'bonus' && <Bonus />}
      {isHR && tab === 'fnf' && <Settlement />}
    </div>
  )
}
