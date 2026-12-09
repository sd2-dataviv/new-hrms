import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Receipt, Plus, Plane, Loader2, X, CheckCircle2, AlertTriangle, CalendarDays, Users, ListChecks, Wallet, BarChart3, Settings2, Paperclip,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError, confirmDiscard } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { FieldError, errProps, fmtDay, todayIso, addDays } from '../components/journeyCommon'
import {
  useExpenseMeta, useMyPolicy, useExpenseRefresh, ClaimStatusBadge, TripStatusBadge, splitErrors, FormError, fmtMoney, payText, howPaid,
  ScanBill,
} from '../components/expenseCommon'
import { ExpenseReports, ExpensePolicy } from '../components/ExpensePolicy'

/* Phase 14 A: expenses and travel.
 *   My claims / My trips            everyone: drafts, sent, approved, paid; "New claim", "Request travel"
 *   Team                            managers: their direct reports' claims and trips (the first step)
 *   All claims / To pay / Reports / Policy    HR / Finance
 * Lists are cards (phones first). The server checks every rule again. */

/* ─────────────────────────────────────────────────────────────── cards */

function Person({ e }) {
  if (!e) return null
  return (
    <p className="text-xs text-slate-500 mt-0.5 break-words">
      <span className="font-medium text-slate-700">{e.name}</span>
      {e.employee_code && <span className="ms-1.5 font-mono text-slate-400" dir="ltr">#{e.employee_code}</span>}
      {e.department && <span> · {e.department}</span>}
    </p>
  )
}

export function ClaimCard({ c, meta, showPerson, showPay }) {
  return (
    <li data-testid={`claim-${c.id}`}>
      <Link to={`/expenses/claims/${c.id}`} className="card block p-3 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 min-h-11">
        <div className="flex flex-wrap items-center gap-1.5">
          <p className="font-medium text-slate-900 me-auto min-w-0 break-words">{c.title}</p>
          <ClaimStatusBadge status={c.status} meta={meta} testid={`claim-status-${c.id}`} />
        </div>
        {showPerson && <Person e={c.employee} />}
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
          <span className="text-sm font-semibold text-slate-900 tabular-nums" dir="ltr" data-testid={`claim-amount-${c.id}`}>
            {fmtMoney(c.approved_total != null && (c.status === 'approved' || c.status === 'paid') ? c.approved_total : c.total, c.currency)}
          </span>
          <span>{c.lines_count} expense{c.lines_count === 1 ? '' : 's'}</span>
          {c.trip && <span className="inline-flex items-center gap-1"><Plane size={12} aria-hidden="true" /> {c.trip.to_place}</span>}
          {c.flags_count > 0 && (
            <span className="inline-flex items-center gap-1 font-medium text-amber-800" data-testid={`claim-flags-count-${c.id}`}>
              <AlertTriangle size={12} aria-hidden="true" /> {c.flags_count} flag{c.flags_count === 1 ? '' : 's'}
            </span>
          )}
          <span className="inline-flex items-center gap-1"><CalendarDays size={12} aria-hidden="true" /> {c.submitted_at ? `Sent ${fmtDay(c.submitted_at)}` : `Started ${fmtDay(c.created_at)}`}</span>
          {showPerson && howPaid(c) && (
            <span data-testid={`claim-how-paid-${c.id}`}>How paid: <b className={howPaid(c) === 'Now' ? 'text-brand-700' : 'text-slate-800'}>{howPaid(c)}</b></span>
          )}
        </div>
        {showPay && (
          <p className="mt-1.5 text-xs text-slate-700" data-testid={`claim-pay-${c.id}`}>
            To pay <b className="tabular-nums" dir="ltr">{fmtMoney(c.payable, c.currency)}</b> · {payText(c)}
          </p>
        )}
      </Link>
    </li>
  )
}

export function TripCard({ t, meta, showPerson }) {
  return (
    <li data-testid={`trip-${t.id}`}>
      <Link to={`/expenses/travel/${t.id}`} className="card block p-3 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 min-h-11">
        <div className="flex flex-wrap items-center gap-1.5">
          <p className="font-medium text-slate-900 me-auto min-w-0 break-words">{t.from_place} → {t.to_place}</p>
          <TripStatusBadge status={t.status} meta={meta} testid={`trip-status-${t.id}`} />
        </div>
        {showPerson && <Person e={t.employee} />}
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1"><CalendarDays size={12} aria-hidden="true" /> {fmtDay(t.start_date)}{t.end_date !== t.start_date ? ` to ${fmtDay(t.end_date)}` : ''}</span>
          <span>{meta.modes[t.mode] || t.mode}</span>
          {t.advance_amount > 0 && (
            <span>Advance <b className="tabular-nums" dir="ltr">{fmtMoney(t.advance_amount, t.currency)}</b>{t.advance_paid > 0 ? ' (paid)' : ''}</span>
          )}
          {t.advance_open > 0 && <span className="font-medium text-amber-800">Open {fmtMoney(t.advance_open, t.currency)}</span>}
        </div>
      </Link>
    </li>
  )
}

function Empty({ text, sub, testid, icon = CheckCircle2, action }) {
  return <div className="card"><EmptyState icon={icon} title={text} text={sub} action={action} testid={testid} /></div>
}

/* ─────────────────────────────────────────────────────────────── lists */

const withTotal = (r) => ({ rows: r.data, total: Number(r.headers?.['x-total-count']) || r.data.length })
function Showing({ shown, total }) {
  if (!(total > shown)) return null
  return <li className="text-xs text-slate-500 md:col-span-2" role="status" data-testid="exp-showing">Showing the latest {shown} of {total}. Pick a status to narrow it.</li>
}

function useClaims(scope, status) {
  return useQuery({
    queryKey: ['expense-claims', { scope, status }],
    queryFn: () => api.get('/api/expenses/claims', { params: { scope, status: status || undefined } }).then(withTotal),
    placeholderData: (prev) => prev,
  })
}
function useTrips(scope, status) {
  return useQuery({
    queryKey: ['trips', { scope, status }],
    queryFn: () => api.get('/api/expenses/travel', { params: { scope, status: status || undefined } }).then(withTotal),
    placeholderData: (prev) => prev,
  })
}

function ClaimList({ scope, status, meta, showPerson, showPay, empty, testid, action }) {
  const q = useClaims(scope, status)
  const rows = q.data?.rows || []
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the claims" testId={`${testid}-load-error`} />
  if (!rows.length) return <Empty text={empty[0]} sub={empty[1]} testid={`${testid}-empty`} icon={Receipt} action={action} />
  return (
    <ul className={`grid grid-cols-1 md:grid-cols-2 gap-2 ${q.isFetching ? 'opacity-70' : ''}`} data-testid={testid}>
      {rows.map((c) => <ClaimCard key={c.id} c={c} meta={meta} showPerson={showPerson} showPay={showPay} />)}
      <Showing shown={rows.length} total={q.data?.total} />
    </ul>
  )
}

function TripList({ scope, status, meta, showPerson, empty, testid, action }) {
  const q = useTrips(scope, status)
  const rows = q.data?.rows || []
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the trips" testId={`${testid}-load-error`} />
  if (!rows.length) return <Empty text={empty[0]} sub={empty[1]} testid={`${testid}-empty`} icon={Plane} action={action} />
  return (
    <ul className={`grid grid-cols-1 md:grid-cols-2 gap-2 ${q.isFetching ? 'opacity-70' : ''}`} data-testid={testid}>
      {rows.map((t) => <TripCard key={t.id} t={t} meta={meta} showPerson={showPerson} />)}
      <Showing shown={rows.length} total={q.data?.total} />
    </ul>
  )
}

/* ─────────────────────────────────────────────────────────────── new claim */

// The server: a name of 2 to 150 characters
const CLAIM_RULES = { title: { required: true, min: 2, max: 150, requiredText: 'Give the claim a name, e.g. Pune visit, November' } }

function NewClaimForm({ onClose, onDirty }) {
  const navigate = useNavigate()
  const refresh = useExpenseRefresh()
  const trips = useTrips('mine', 'approved,closed')
  const [title, setTitle] = useState('')
  const [trip, setTrip] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  useEffect(() => { onDirty?.(!!(title.trim() || trip)) }, [title, trip, onDirty])
  const create = useMutation({
    mutationFn: (body) => api.post('/api/expenses/claims', body).then((r) => r.data),
    onSuccess: (data) => { refresh(); toast.success('Claim started. Add your expenses.'); if (data?.id) navigate(`/expenses/claims/${data.id}`) },
    onError: (e) => {
      const r = splitErrors(e, ['title', 'trip_id'], 'Could not start the claim')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = checkForm({ title }, CLAIM_RULES)
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    setErrors({})
    create.mutate({ title: title.trim(), trip_id: trip ? Number(trip) : null })
  }
  const rows = trips.data?.rows || []
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="exp-claim-form" aria-labelledby="ec-form-title">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 id="ec-form-title" className="section-title mb-0">New Claim</h2>
          <p className="text-xs text-slate-500 mt-0.5">Give it a name, then add each expense with its bill.</p>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the new claim form" onClick={onClose}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="ec-title" className="label label-req">Name of the claim</label>
          <input id="ec-title" ref={firstRef} className="input min-h-11 sm:min-h-0" maxLength={150} value={title} disabled={create.isPending}
            placeholder="e.g. Pune visit, November" data-testid="exp-claim-title"
            onChange={(e) => { setTitle(e.target.value); setErrors((er) => ({ ...er, title: undefined })) }} {...errProps('ec-title', errors.title)} />
          <FieldError id="ec-title-error" text={errors.title} />
        </div>
        <div>
          <label htmlFor="ec-trip" className="label">For a trip <span className="font-normal text-slate-400">(optional)</span></label>
          <select id="ec-trip" className="input min-h-11 sm:min-h-0" value={trip} disabled={create.isPending || trips.isLoading}
            onChange={(e) => { setTrip(e.target.value); setErrors((er) => ({ ...er, trip_id: undefined })) }} {...errProps('ec-trip', errors.trip_id)}>
            <option value="">{trips.isLoading ? 'Loading your trips…' : 'Not for a trip'}</option>
            {rows.map((t) => <option key={t.id} value={String(t.id)}>{t.to_place}, {fmtDay(t.start_date)}</option>)}
          </select>
          <FieldError id="ec-trip-error" text={errors.trip_id} />
          {!trips.isLoading && !rows.length && <p className="text-xs text-slate-400 mt-1">Only an approved trip can have claims.</p>}
        </div>
      </div>
      <FormError text={error} testid="ec-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={create.isPending} data-testid="exp-claim-create">
          {create.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />} {create.isPending ? 'Saving…' : 'Start the Claim'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── request travel */

const TRIP_FIELDS = [
  ['from_place', 'tr-from'], ['to_place', 'tr-to'], ['start_date', 'tr-start'], ['end_date', 'tr-end'], ['purpose', 'tr-purpose'],
  ['mode', 'tr-mode'], ['estimated_cost', 'tr-estimate'], ['advance_amount', 'tr-advance'],
]
const idOf = Object.fromEntries(TRIP_FIELDS)

// The server's rules (services/expenses.py _trip_values)
const MAX_AMOUNT = 10_000_000
const tripRules = (f, today) => ({
  from_place: { required: true, min: 2, max: 120, requiredText: 'Where from?' },
  to_place: { required: true, min: 2, max: 120, requiredText: 'Where to?' },
  start_date: { required: true, requiredText: 'Pick the first day', minDate: addDays(today, -30), minDateText: 'More than 30 days ago: claim the expenses instead' },
  end_date: {
    required: true, requiredText: 'Pick the last day', minDate: f.start_date || undefined, minDateText: "The last day can't be before the first day",
    maxDate: f.start_date ? addDays(f.start_date, 180) : undefined, maxDateText: 'A trip of at most 180 days',
  },
  purpose: { required: true, min: 3, max: 500, requiredText: 'What is the trip for?' },
  estimated_cost: { required: true, requiredText: 'Enter the estimated cost (0 if none)', number: true, minNum: 0, maxNum: MAX_AMOUNT },
  advance_amount: { number: true, minNum: 0, maxNum: MAX_AMOUNT },
})

function TripForm({ meta, onClose, onDirty }) {
  const navigate = useNavigate()
  const refresh = useExpenseRefresh()
  const policy = useMyPolicy()
  const cur = policy.data?.currency || 'INR'
  const today = todayIso()
  const [start] = useState(() => ({ from_place: '', to_place: '', start_date: today, end_date: addDays(today, 1), purpose: '', mode: 'train', estimated_cost: '', advance_amount: '' }))
  const [f, setF] = useState(start)
  const dirty = JSON.stringify(f) !== JSON.stringify(start)
  useEffect(() => { onDirty?.(dirty) }, [dirty, onDirty])
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const create = useMutation({
    mutationFn: (body) => api.post('/api/expenses/travel', body).then((r) => r.data),
    onSuccess: (data) => { refresh(); toast.success('Travel request sent for approval'); if (data?.id) navigate(`/expenses/travel/${data.id}`) },
    onError: (e) => {
      const r = splitErrors(e, Object.keys(idOf), 'Could not send the travel request')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, tripRules(f, today))
    const est = Number(f.estimated_cost)
    const adv = f.advance_amount === '' ? 0 : Number(f.advance_amount)
    if (!errs.advance_amount && !errs.estimated_cost && adv > est + 0.004) errs.advance_amount = "The advance can't be more than the estimated cost"
    const place = (x) => x.trim().toLowerCase().split(/\s+/).join(' ')
    for (const k of ['from_place', 'to_place']) if (!errs[k] && !/\p{L}/u.test(f[k])) errs[k] = 'A place name, e.g. Pune'
    if (!errs.to_place && f.to_place.trim() && place(f.to_place) === place(f.from_place)) errs.to_place = "Where to? It's the same as where from"
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    create.mutate({
      from_place: f.from_place.trim(), to_place: f.to_place.trim(), start_date: f.start_date, end_date: f.end_date,
      purpose: f.purpose.trim(), mode: f.mode, estimated_cost: est, advance_amount: adv,
    })
  }
  const field = (k, label, props = {}, hint = null) => (
    <div className={props.wide ? 'sm:col-span-2' : ''}>
      <label htmlFor={idOf[k]} className={`label${props.req ? ' label-req' : ''}`}>{label}</label>
      <input id={idOf[k]} className="input min-h-11 sm:min-h-0" value={f[k]} onChange={set(k)} disabled={create.isPending}
        {...props.input} {...errProps(idOf[k], errors[k])} />
      <FieldError id={`${idOf[k]}-error`} text={errors[k]} />
      {hint}
    </div>
  )
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="exp-trip-form" aria-labelledby="tr-form-title">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 id="tr-form-title" className="section-title mb-0">Request Travel</h2>
          <p className="text-xs text-slate-500 mt-0.5">Your manager approves it, then HR / Finance. Ask for an advance if you need cash before you go.</p>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the travel form" onClick={onClose}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="tr-from" className="label label-req">From</label>
          <input id="tr-from" ref={firstRef} className="input min-h-11 sm:min-h-0" maxLength={120} value={f.from_place} onChange={set('from_place')}
            disabled={create.isPending} placeholder="e.g. Chennai" {...errProps('tr-from', errors.from_place)} />
          <FieldError id="tr-from-error" text={errors.from_place} />
        </div>
        {field('to_place', 'To', { req: true, input: { maxLength: 120, placeholder: 'e.g. Pune' } })}
        {field('start_date', 'First day', { req: true, input: { type: 'date', min: addDays(today, -30) } })}
        {field('end_date', 'Last day', { req: true, input: { type: 'date', min: f.start_date || undefined, max: f.start_date ? addDays(f.start_date, 180) : undefined } })}
        <div className="sm:col-span-2">
          <label htmlFor="tr-purpose" className="label label-req">What is it for</label>
          <textarea id="tr-purpose" rows={2} className="input" maxLength={500} value={f.purpose} onChange={set('purpose')} disabled={create.isPending}
            placeholder="e.g. Machine installation at the Pune plant" {...errProps('tr-purpose', errors.purpose)} />
          <FieldError id="tr-purpose-error" text={errors.purpose} />
        </div>
        <div>
          <label htmlFor="tr-mode" className="label">How you travel</label>
          <select id="tr-mode" className="input min-h-11 sm:min-h-0" value={f.mode} onChange={set('mode')} disabled={create.isPending} {...errProps('tr-mode', errors.mode)}>
            {Object.entries(meta.modes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <FieldError id="tr-mode-error" text={errors.mode} />
        </div>
        {field('estimated_cost', `Estimated cost (${cur})`, { req: true, input: { type: 'number', inputMode: 'decimal', min: 0, max: MAX_AMOUNT, step: 'any', dir: 'ltr' } })}
        {field('advance_amount', `Advance you need (${cur})`, { input: { type: 'number', inputMode: 'decimal', min: 0, max: MAX_AMOUNT, step: 'any', dir: 'ltr', placeholder: '0' } },
          <p className="text-xs text-slate-400 mt-1">Optional. At most the estimated cost. What your claims do not cover is taken from your salary.</p>)}
      </div>
      <FormError text={error} testid="tr-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={create.isPending} data-testid="tr-save">
          {create.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plane size={15} aria-hidden="true" />} {create.isPending ? 'Sending…' : 'Send the Request'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── tabs */

function Segmented({ value, onChange, options, label, testid }) {
  return (
    <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5" role="group" aria-label={label}>
      {options.map(([k, l]) => (
        <button key={k} type="button" aria-pressed={value === k} onClick={() => onChange(k)} data-testid={`${testid}-${k}`}
          className={`px-3 py-1.5 min-h-11 sm:min-h-0 rounded-md text-sm font-medium ${value === k ? 'bg-brand-600 text-white' : 'text-slate-600 hover:bg-slate-50'}`}>
          {l}
        </button>
      ))}
    </div>
  )
}

function StatusSelect({ id, value, onChange, options }) {
  return (
    <div>
      <label htmlFor={id} className="sr-only">Status</label>
      <select id={id} className="input min-h-11 sm:min-h-0 sm:w-56" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  )
}

const MINE_FILTERS = [['', 'All my claims'], ['draft', 'Drafts'], ['submitted,pending_hr', 'Waiting for approval'], ['rejected', 'Sent back'], ['approved', 'Approved, to be paid'], ['paid', 'Paid'], ['cancelled', 'Cancelled']]

function MyClaims({ meta, onNew }) {
  const [status, setStatus] = useState('')
  return (
    <div className="space-y-3">
      <StatusSelect id="exp-mine-status" value={status} onChange={setStatus} options={MINE_FILTERS} />
      <ClaimList scope="mine" status={status} meta={meta} testid="exp-mine-list"
        empty={status ? ['No Claims Match', 'Try another status.'] : ['No Claims Yet', 'Spent money for work? Start a claim and add the bills.']}
        action={!status && onNew ? <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={onNew}><Plus size={15} aria-hidden="true" /> New Claim</button> : null} />
    </div>
  )
}

function MyTrips({ meta, onNew }) {
  return (
    <TripList scope="mine" meta={meta} testid="exp-trips-list"
      empty={['No Trips Yet', 'Going somewhere for work? Request travel first, and an advance if you need one.']}
      action={onNew ? <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onNew}><Plane size={15} aria-hidden="true" /> Request Travel</button> : null} />
  )
}

function Decide({ scope, meta, waiting, testid }) {
  const [kind, setKind] = useState('claims')
  const [status, setStatus] = useState(waiting)
  const claimOpts = [[waiting, 'Waiting for you'], ['', 'Every status'], ['pending_hr', 'With HR / Finance'], ['approved', 'Approved'], ['paid', 'Paid'], ['rejected', 'Sent back']]
  const tripOpts = [[waiting, 'Waiting for you'], ['', 'Every status'], ['pending_hr', 'With HR / Finance'], ['approved', 'Approved'], ['closed', 'Closed'], ['rejected', 'Not approved']]
  return (
    <div className="space-y-3">
      <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2">
        <Segmented value={kind} onChange={(k) => { setKind(k); setStatus(waiting) }} label="Show" testid={`${testid}-kind`}
          options={[['claims', 'Claims'], ['trips', 'Trips']]} />
        <StatusSelect id={`${testid}-status`} value={status} onChange={setStatus}
          options={(kind === 'claims' ? claimOpts : tripOpts).filter(([v], i, a) => a.findIndex(([x]) => x === v) === i)} />
      </div>
      {kind === 'claims' ? (
        <ClaimList scope={scope} status={status} meta={meta} showPerson testid={`${testid}-claims`}
          empty={status === waiting ? ['Nothing Waiting for You', 'New claims show up here and in your Inbox.'] : ['No Claims Match', 'Try another status.']} />
      ) : (
        <TripList scope={scope} status={status} meta={meta} showPerson testid={`${testid}-trips`}
          empty={status === waiting ? ['Nothing Waiting for You', 'New travel requests show up here and in your Inbox.'] : ['No Trips Match', 'Try another status.']} />
      )}
    </div>
  )
}

function ToPay({ meta }) {
  const navigate = useNavigate()
  const q = useClaims('all', 'approved')
  const [now, setNow] = useState(false)
  const all = q.data?.rows || []
  const nowCount = all.filter((c) => c.pay_now).length
  const rows = now ? all.filter((c) => c.pay_now) : all
  const totals = rows.reduce((t, c) => ({ ...t, [c.currency]: (t[c.currency] || 0) + (Number(c.payable) || 0) }), {})
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">
        Approved claims are paid with the next payroll run, outside the taxable pay, unless marked "pay now". Once a month is finalised they show as paid.
      </p>
      <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 self-start" role="group" aria-label="Show">
          {[[false, 'All Approved'], [true, `To Pay Now (${nowCount})`]].map(([k, l]) => (
            <button key={String(k)} type="button" aria-pressed={now === k} onClick={() => setNow(k)} data-testid={`exp-topay-filter-${k ? 'now' : 'all'}`}
              className={`px-3 py-1.5 min-h-11 sm:min-h-0 rounded-md text-sm font-medium ${now === k ? 'bg-brand-600 text-white' : 'text-slate-600 hover:bg-slate-50'}`}>
              {l}
            </button>
          ))}
        </div>
        <span className="flex-1" />
        <div className="sm:text-end">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" data-testid="exp-pay-now-batch"
            aria-describedby="exp-pay-now-hint" onClick={() => navigate('/payroll?tab=payouts&new=claims')}>
            <Wallet size={15} aria-hidden="true" /> Pay Approved Claims Now
          </button>
          <p id="exp-pay-now-hint" className="text-xs text-slate-500 mt-1">Paid in a payment batch (bank file or RazorpayX), approved by a second person.</p>
        </div>
      </div>
      {rows.length > 0 && (
        <p className="text-sm text-slate-700" data-testid="exp-topay-total">
          {rows.length} claim{rows.length === 1 ? '' : 's'} to pay:{' '}
          {Object.entries(totals).map(([cur, n], i) => <span key={cur}>{i ? ' + ' : ''}<b className="tabular-nums" dir="ltr">{fmtMoney(n, cur)}</b></span>)}
        </p>
      )}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the claims to pay" testId="exp-topay-load-error" />
      ) : !rows.length ? (now ? <Empty text="Nothing to Pay Now" sub="Claims marked &quot;pay now&quot; show up here until a payment batch pays them." testid="exp-topay-empty" icon={Wallet} />
        : <Empty text="Nothing to Pay" sub="Approved claims show up here until their payroll month is finalised." testid="exp-topay-empty" icon={Wallet} />) : (
        <ul className="grid grid-cols-1 md:grid-cols-2 gap-2" data-testid="exp-topay-list">
          {rows.map((c) => <ClaimCard key={c.id} c={c} meta={meta} showPerson showPay />)}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function Expenses() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const isManager = user?.role === 'manager'
  const meta = useExpenseMeta()
  const navigate = useNavigate()
  const refresh = useExpenseRefresh()
  const [params, setParams] = useSearchParams()
  const [panel, setPanelRaw] = useState(params.get('new') === 'trip' ? 'trip' : params.get('new') === 'claim' ? 'claim' : null)
  const dirtyRef = useRef(false)
  const onDirty = useRef((d) => { dirtyRef.current = d }).current
  // 40 B: closing or switching a form with typed details asks first
  const setPanel = (next) => {
    const to = typeof next === 'function' ? next(panel) : next
    if (to === panel || !confirmDiscard(dirtyRef.current)) return
    dirtyRef.current = false
    setPanelRaw(to)
  }
  const tabs = [
    ['mine', 'My Claims', Receipt],
    ['trips', 'My Trips', Plane],
    ...(isManager ? [['team', 'Team', Users]] : []),
    ...(isHR ? [['all', 'All Claims', ListChecks], ['topay', 'To Pay', Wallet], ['reports', 'Reports', BarChart3], ['policy', 'Policy', Settings2]] : []),
  ]
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : 'mine'
  const setTab = (k) => setParams(k === 'mine' ? {} : { tab: k })

  return (
    <div className="space-y-4" data-testid="expenses-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Receipt size={22} className="text-brand-600" aria-hidden="true" /> Expenses</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Claim money you spent for work, with a photo of each bill. Approved claims come with your salary.
          </p>
        </div>
        <div className="grid grid-cols-2 sm:flex gap-2 w-full sm:w-auto">
          <ScanBill className="col-span-2 sm:col-span-1" onDone={(d) => { refresh(); if (d?.claim_id) navigate(`/expenses/claims/${d.claim_id}`) }} />
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" aria-expanded={panel === 'trip'}
            onClick={() => setPanel((p) => (p === 'trip' ? null : 'trip'))} data-testid="exp-new-trip">
            <Plane size={15} aria-hidden="true" /> Request Travel
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" aria-expanded={panel === 'claim'}
            onClick={() => setPanel((p) => (p === 'claim' ? null : 'claim'))} data-testid="exp-new-claim">
            <Plus size={15} aria-hidden="true" /> New Claim
          </button>
        </div>
      </div>

      {panel === 'claim' && <NewClaimForm onClose={() => setPanel(null)} onDirty={onDirty} />}
      {panel === 'trip' && <TripForm meta={meta} onClose={() => setPanel(null)} onDirty={onDirty} />}

      <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist" aria-label="Expenses">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`exp-tab-${key}`} onClick={() => setTab(key)}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
          </button>
        ))}
      </div>

      {tab === 'mine' && <MyClaims meta={meta} onNew={() => setPanel('claim')} />}
      {tab === 'trips' && <MyTrips meta={meta} onNew={() => setPanel('trip')} />}
      {tab === 'team' && isManager && <Decide scope="team" meta={meta} waiting="submitted" testid="exp-team" />}
      {tab === 'all' && isHR && <Decide scope="all" meta={meta} waiting="pending_hr" testid="exp-all" />}
      {tab === 'topay' && isHR && <ToPay meta={meta} />}
      {tab === 'reports' && isHR && <ExpenseReports meta={meta} />}
      {tab === 'policy' && isHR && <ExpensePolicy meta={meta} />}
      {tab === 'mine' && (
        <p className="text-xs text-slate-400 flex items-center gap-1.5"><Paperclip size={12} aria-hidden="true" /> Keep the bills until the claim is paid.</p>
      )}
    </div>
  )
}
