import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Loader2, ArrowLeft, ArrowUp, ArrowDown, Download, Send, Check, X, RotateCcw, KeyRound, Trash2, AlertTriangle, Copy, PlugZap, Save, Ban, Eye, Upload, ShieldCheck, CalendarDays, Settings2, Landmark } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { downloadFile, dateText } from './taxCommon'
import { FormError, splitErrors } from './expenseCommon'
import { fmtWhen } from './journeyCommon'
import EmptyState from './EmptyState'
import { checkForm, checkField, focusFirstError } from '../services/validate'
import Tabs from './Tabs'
import { plural } from '../services/plural'
import { Modal } from './salaryCommon'
import { ConfirmDialog } from './hiringCommon'
import BankStatements from './BankStatements'

/* Payroll → Payouts (26 A): pay salaries through an approved payment batch (a bank file or RazorpayX payouts). */

const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'long' }))
const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const inr = (n) => money(Number(n) || 0, 'INR')
const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return { year: String(d.getFullYear()), month: String(d.getMonth() + 1) } }
const when = fmtWhen                    // the server's times are UTC: shown in local time

const BATCH = {
  draft: ['Waiting for approval', 'bg-slate-100 text-slate-700'], approved: ['Approved', 'bg-sky-50 text-sky-700'],
  sending: ['Paying', 'bg-violet-50 text-violet-700'], sent: ['Sent to bank', 'bg-blue-100 text-blue-700'],
  done: ['Paid', 'bg-emerald-100 text-emerald-800'], failures: ['Some failed', 'bg-red-50 text-red-700'],
  rejected: ['Rejected by bank', 'bg-red-50 text-red-700'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}
const LINE = {
  ready: ['Ready', 'bg-slate-100 text-slate-700'], processing: ['Processing', 'bg-violet-50 text-violet-700'],
  paid: ['Paid', 'bg-emerald-100 text-emerald-800'], failed: ['Failed', 'bg-red-50 text-red-700'],
  reversed: ['Reversed', 'bg-red-50 text-red-700'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
  outside: ['Paid outside', 'bg-emerald-50 text-emerald-700'], moved: ['Paid in a new batch', 'bg-slate-100 text-slate-600'],
}
const FLAGS = {
  bank_changed: ['Bank changed', 'The bank account was changed in the last 45 days: check it is genuine'],
  over_limit: ['Over the limit', 'More than the per-person limit: approval is refused until the limit is changed'],
  same_account: ['Same account', 'The same bank account as another person in this batch'],
  not_verified: ['Not checked', 'The bank account has not been checked (penny drop) yet'],
}
const MODE = { file: 'Bank file', payout: 'RazorpayX' }
const SENT_HOW = { manual: 'marked by hand', response: "the bank's response file", statement: 'the bank statement' }
const COUNT = { bills: ['bill', 'bills'], advances: ['advance', 'advances'], claims: ['claim', 'claims'] }
const countText = (b) => { const [one, many] = COUNT[b.source] || ['person', 'people']; return `${b.count} ${b.count === 1 ? one : many}` }
const METHOD = { app: 'authenticator app', code: 'a code by email / phone' }

function Chip({ map, k, testid }) {
  const [label, tone] = map[k] || [k, 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{label}</span>
}
function ModeChip({ mode }) {
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${mode === 'payout' ? 'bg-brand-50 text-brand-700' : 'bg-slate-100 text-slate-700'}`}>{MODE[mode] || mode}</span>
}
function FieldMsg({ id, text }) {
  return text ? <p id={id} className="field-error" role="alert">{text}</p> : null
}
const errProps = (id, text) => ({ 'aria-invalid': text ? true : undefined, 'aria-describedby': text ? `${id}-error` : undefined })

const useEntities = () => useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
const indian = (list) => list.filter((x) => x.is_active && (x.payroll_pack || 'india') === 'india')
// Phase 7: salaries of Indian and Gulf companies go through batches (Gulf: the WPS or the bank's file, never RazorpayX)
const GULF = ['uae', 'ksa', 'qatar', 'kuwait', 'oman', 'bahrain']
const isGulf = (x) => !!x && GULF.includes(x.payroll_pack)
const isJamaica = (x) => !!x && x.payroll_pack === 'jamaica'          // §79: its bank's layout file, never RazorpayX
const payable = (list) => list.filter((x) => x.is_active && ((x.payroll_pack || 'india') === 'india' || isGulf(x) || isJamaica(x)))
const foreignCur = (x) => (x?.currency && x.currency !== 'INR' ? ` (${x.currency})` : '')
const cur = (b) => b?.currency || 'INR'
const short = (sha) => (sha ? `${sha.slice(0, 12)}…` : '')
const FORMAT = { sif: 'WPS salary file (SIF)', layout: "The bank's own layout", list: 'Bank salary list' }
const SOURCE_KEYS = ['month', 'offcycle', 'released', 'bills', 'advances', 'claims']
// advances and claims are paid in every country; bills are India only
const ANY_COUNTRY = ['advances', 'claims']
const sourceEntities = (source, list) => (ANY_COUNTRY.includes(source) ? list.filter((x) => x.is_active) : indian(list))
const PICKS_COMPANY = ['bills', 'advances', 'claims']

export default function Payouts() {
  const [params, setParams] = useSearchParams()
  const batchId = Number(params.get('batch')) || null
  const view = ['settings', 'statements'].includes(params.get('view')) ? params.get('view') : 'batches'
  const go = (p) => setParams({ tab: 'payouts', ...p })
  const { data: entities = [] } = useEntities()
  return (
    <div className="space-y-5" data-testid="payouts">
      {!batchId && (
        <Tabs label="Payouts" value={view} onChange={(k) => go(k === 'batches' ? {} : { view: k })}
          tabs={[['batches', 'Payment Batches'], ['statements', 'Bank Statements'], ['settings', 'Settings']].map(([k, l]) => ({ id: k, label: l, testid: `payouts-view-${k}` }))} />
      )}
      {batchId ? <BatchPage key={batchId} id={batchId} onBack={() => go({})} />
        : view === 'settings' ? <Settings />
          : view === 'statements' ? <BankStatements companies={payable(entities)} />
            : <><BatchList start={SOURCE_KEYS.includes(params.get('new')) ? params.get('new') : null} onOpen={(id) => go({ batch: String(id) })} /><Reconciliation /></>}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the batches */

function BatchList({ onOpen, start }) {
  const [status, setStatus] = useState('')
  const [adding, setAdding] = useState(!!start)
  const list = useQuery({
    queryKey: ['payout-batches', status],
    queryFn: () => api.get('/api/payouts/batches', { params: status ? { status } : {} }).then((r) => r.data),
  })
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="pb-status">Status</label>
          <select id="pb-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(BATCH).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <span className="flex-1" />
        {!adding && (
          <button type="button" className="btn-primary" onClick={() => setAdding(true)} data-testid="payout-new">
            <Plus size={15} aria-hidden="true" /> New Payment Batch
          </button>
        )}
      </div>
      {adding && <NewBatchForm source={start} onCancel={() => setAdding(false)} onCreated={(id) => { setAdding(false); onOpen(id) }} />}

      <div className="card overflow-x-auto">
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the payment batches" /></div>
        ) : !list.data?.length ? (
          <EmptyState icon={Send} title={status ? 'No Payment Batches With This Status' : 'No Payment Batches Yet'} testid="payout-empty"
            text={status ? 'Pick another status above.' : 'Prepare a batch to pay salaries, bills, advances or claims; another pay HR person approves it.'} />
        ) : (
          <table className="w-full text-sm min-w-[960px]" data-testid="payout-batches">
            <thead className="table-head"><tr>
              {['Batch', 'Mode', 'Status'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['People', 'Total', 'Paid'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              {['Prepared / Approved', 'Created'].map((h) => <th key={h} className={th}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((b) => (
                <tr key={b.id} className="cursor-pointer hover:bg-slate-50" onClick={() => onOpen(b.id)} data-testid={`payout-batch-${b.id}`}>
                  <td className={td}>
                    <button type="button" className="block max-w-[16rem] truncate font-medium text-brand-700 hover:underline text-start" title={b.label} onClick={(e) => { e.stopPropagation(); onOpen(b.id) }}>{b.label}</button>
                    <span className="block text-xs text-slate-400">#{b.id}</span>
                  </td>
                  <td className={td}><ModeChip mode={b.mode} /></td>
                  <td className={td}><Chip map={BATCH} k={b.status} /></td>
                  <td className={num}>{b.count}</td>
                  <td className={`${num} font-medium text-slate-900`}>{money(b.total, cur(b))}</td>
                  <td className={num}>{money(b.paid_total, cur(b))}</td>
                  <td className={`${td} text-xs text-slate-600`}>{b.created_by || '—'}<span className="block text-slate-400">{b.approved_by ? `Approved by ${b.approved_by}` : 'Not approved'}</span></td>
                  <td className={`${td} whitespace-nowrap text-xs text-slate-500`}>{when(b.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

const SOURCES = [
  ['month', "A month's salaries", 'The final payslips of a month.'],
  ['offcycle', 'An off-cycle run', 'A final bonus, arrears or correction run.'],
  ['released', 'Released salaries', 'Held salaries released between two dates.'],
  ['bills', 'Contractor and freelancer bills', 'Approved bills not paid yet (net of TDS).'],
  ['advances', 'Salary advances', 'Approved advances not paid yet, to the salary account.'],
  ['claims', 'Expense claims and travel advances', 'Approved claims marked "pay now", and travel advances not paid yet.'],
]
const BATCH_FIELDS = ['source', 'year', 'month', 'entity_id', 'location_id', 'offcycle_id', 'released_from', 'released_to', 'trips', 'mode', 'note', 'pay_date']

function NewBatchForm({ source, onCancel, onCreated }) {
  const qc = useQueryClient()
  const today = new Date()
  const [params] = useSearchParams()                     // Phase 7: opened from Compliance, Off-cycle or Holds
  const [form, setForm] = useState(() => {
    const ent = params.get('entity') || ''
    return {
      source: source || 'month', ...lastMonth(), ...(params.get('year') ? { year: params.get('year') } : {}),
      ...(params.get('month') ? { month: params.get('month') } : {}), scope: ent ? `e:${ent}` : '',
      offcycle_id: params.get('offcycle') || '', bill_entity: '', released_entity: ent, trips: true, mode: 'file', note: '', pay_date: '',
      released_from: params.get('from') || ymd(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 30)), released_to: params.get('to') || ymd(today),
    }
  })
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const { data: entities = [] } = useEntities()
  const { data: sites = [] } = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const runs = useQuery({ queryKey: ['offcycle-runs', ''], queryFn: () => api.get('/api/payroll/off-cycle', { params: {} }).then((r) => r.data),
    enabled: form.source === 'offcycle' })
  const finals = (runs.data || []).filter((r) => r.status === 'final')
  const only = payable(entities).length === 1 ? payable(entities)[0] : null      // "Everyone" in a one-company setup
  const chosen = (form.source === 'month' && form.scope.startsWith('e:') ? entities.find((x) => String(x.id) === form.scope.slice(2))
    : form.source === 'released' ? entities.find((x) => String(x.id) === form.released_entity)
      : form.source === 'offcycle' ? entities.find((x) => x.id === finals.find((r) => String(r.id) === form.offcycle_id)?.entity_id) : null) || only
  const gulf = isGulf(chosen)
  const fileOnly = gulf || isJamaica(chosen)
  useEffect(() => { if (fileOnly && form.mode !== 'file') setForm((f) => ({ ...f, mode: 'file' })) }, [fileOnly, form.mode])
  const create = useMutation({
    mutationFn: (b) => api.post('/api/payouts/batches', b).then((r) => r.data),
    onSuccess: (b) => {
      qc.invalidateQueries({ queryKey: ['payout-batches'] })
      qc.setQueryData(['payout-batch', b.id], b)
      toast.success(`Prepared ${b.label}: ${countText(b)}`)
      onCreated(b.id)
    },
    onError: (e) => { const s = splitErrors(e, BATCH_FIELDS, 'Could not prepare the batch'); setErrs({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    // services/payouts.py: the month 2000–2100, a final off-cycle run, both release dates; a note up to 300
    const f = checkForm(form, {
      ...(form.source === 'month' ? { year: { required: true, label: 'Year', number: true, integer: true, minNum: 2000, maxNum: 2100 } } : {}),
      ...(form.source === 'offcycle' ? { offcycle_id: { required: true, requiredText: 'Pick a final off-cycle run' } } : {}),
      ...(form.source === 'released' ? {
        released_from: { required: true, requiredText: 'The day releases start from' },
        released_to: { required: true, requiredText: 'The last day', minDate: form.released_from || undefined, minDateText: 'On or after the start date' },
      } : {}),
      note: { max: 300 },
      pay_date: { minDate: ymd(today), minDateText: 'Today or later' },
    })
    setErrs({ fields: f, text: '' })
    if (Object.keys(f).length) { focusFirstError(); return }
    const [kind, id] = form.scope.split(':')
    const b = { source: form.source, mode: form.mode, note: form.note.trim() || null, ...(form.pay_date ? { pay_date: form.pay_date } : {}) }
    if (form.source === 'month') {
      Object.assign(b, { year: Number(form.year), month: Number(form.month),
        entity_id: kind === 'e' ? Number(id) : null, location_id: kind === 's' ? Number(id) : null })
    } else if (form.source === 'offcycle') {
      b.offcycle_id = Number(form.offcycle_id)
    } else if (PICKS_COMPANY.includes(form.source)) {
      if (form.bill_entity) b.entity_id = Number(form.bill_entity)
      if (form.source === 'claims') b.trips = form.trips
    } else {
      Object.assign(b, { released_from: form.released_from, released_to: form.released_to,
        ...(form.released_entity ? { entity_id: Number(form.released_entity) } : {}) })
    }
    create.mutate(b)
  }
  const fe = errs.fields
  const busy = create.isPending
  return (
    <form className="card p-5 space-y-4" onSubmit={submit} noValidate data-testid="payout-form" aria-label="New payment batch">
      <div>
        <h3 className="font-semibold text-slate-900">New Payment Batch</h3>
        <p className="text-xs text-slate-500">You prepare it; another pay HR person approves it with their 2-step code before anything is paid.</p>
      </div>
      <fieldset>
        <legend className="label label-req">What it pays</legend>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="What it pays">
          {SOURCES.map(([k, l, help]) => (
            <label key={k} htmlFor={`pb-source-${k}`} className={`flex items-start gap-2 rounded-lg border p-3 text-sm cursor-pointer ${form.source === k ? 'border-brand-500 bg-brand-50/40' : 'border-slate-200'}`}>
              <input id={`pb-source-${k}`} type="radio" name="pb-source" value={k} className="mt-1" checked={form.source === k} onChange={() => set('source', k)} disabled={busy} />
              <span><span className="font-medium text-slate-900">{l}</span><span className="block text-xs text-slate-500">{help}</span></span>
            </label>
          ))}
        </div>
        <FieldMsg id="pb-source-error" text={fe.source} />
      </fieldset>

      {form.source === 'month' && (
        <div className="grid gap-3 sm:grid-cols-[1.2fr_0.8fr_2fr]">
          <div>
            <label className="label label-req" htmlFor="pb-month">Month</label>
            <select id="pb-month" className="input" value={form.month} onChange={(e) => set('month', e.target.value)} disabled={busy} {...errProps('pb-month', fe.month)}>
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
            <FieldMsg id="pb-month-error" text={fe.month} />
          </div>
          <div>
            <label className="label label-req" htmlFor="pb-year">Year</label>
            <input id="pb-year" type="number" inputMode="numeric" min={2000} max={2100} step={1} className="input" value={form.year}
              onChange={(e) => set('year', e.target.value)} disabled={busy} {...errProps('pb-year', fe.year)} />
            <FieldMsg id="pb-year-error" text={fe.year} />
          </div>
          <div>
            <label className="label" htmlFor="pb-scope">Who</label>
            <select id="pb-scope" className="input" value={form.scope} onChange={(e) => set('scope', e.target.value)} disabled={busy}
              {...errProps('pb-scope', fe.entity_id || fe.location_id)}>
              <option value="">Everyone</option>
              <optgroup label="A company">{payable(entities).map((x) => <option key={x.id} value={`e:${x.id}`}>{x.name}{foreignCur(x)}</option>)}</optgroup>
              <optgroup label="A site">{sites.filter((x) => x.is_active).map((x) => <option key={x.id} value={`s:${x.id}`}>{x.name}</option>)}</optgroup>
            </select>
            <FieldMsg id="pb-scope-error" text={fe.entity_id || fe.location_id} />
          </div>
        </div>
      )}
      {form.source === 'offcycle' && (
        <div>
          <label className="label label-req" htmlFor="pb-offcycle">Off-cycle run</label>
          {runs.isError ? <LoadError compact error={runs.error} onRetry={runs.refetch} retrying={runs.isFetching} fallback="Could not load the off-cycle runs" /> : (
            <select id="pb-offcycle" className="input" value={form.offcycle_id} onChange={(e) => set('offcycle_id', e.target.value)} disabled={busy || runs.isLoading}
              {...errProps('pb-offcycle', fe.offcycle_id)}>
              <option value="">{runs.isLoading ? 'Loading…' : finals.length ? 'Pick a final run…' : 'No final off-cycle runs'}</option>
              {finals.map((r) => <option key={r.id} value={r.id}>{r.label}{r.pay_date ? ` · ${dateText(r.pay_date)}` : ''}</option>)}
            </select>
          )}
          <FieldMsg id="pb-offcycle-error" text={fe.offcycle_id} />
        </div>
      )}
      {PICKS_COMPANY.includes(form.source) && sourceEntities(form.source, entities).length > 1 && (
        <div>
          <label className="label" htmlFor="pb-bill-entity">Company</label>
          <select id="pb-bill-entity" className="input" value={form.bill_entity} onChange={(e) => set('bill_entity', e.target.value)} disabled={busy}
            {...errProps('pb-bill-entity', fe.entity_id)}>
            <option value="">All companies</option>
            {sourceEntities(form.source, entities).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <FieldMsg id="pb-bill-entity-error" text={fe.entity_id} />
        </div>
      )}
      {form.source === 'claims' && (
        <div>
          <label className="flex items-center gap-2 text-sm text-slate-800" htmlFor="pb-trips">
            <input id="pb-trips" type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={form.trips}
              onChange={(e) => set('trips', e.target.checked)} disabled={busy} data-testid="pb-trips" {...errProps('pb-trips', fe.trips)} />
            Include travel advances
          </label>
          <FieldMsg id="pb-trips-error" text={fe.trips} />
        </div>
      )}
      {form.source === 'released' && (
        <div className="flex flex-wrap items-start gap-3">
          <div>
            <label className="label label-req" htmlFor="pb-from">Released from</label>
            <input id="pb-from" type="date" className="input" value={form.released_from} onChange={(e) => set('released_from', e.target.value)} disabled={busy}
              {...errProps('pb-from', fe.released_from)} />
            <FieldMsg id="pb-from-error" text={fe.released_from} />
          </div>
          <div>
            <label className="label label-req" htmlFor="pb-to">To</label>
            <input id="pb-to" type="date" className="input" value={form.released_to} min={form.released_from} onChange={(e) => set('released_to', e.target.value)} disabled={busy}
              {...errProps('pb-to', fe.released_to)} />
            <FieldMsg id="pb-to-error" text={fe.released_to} />
          </div>
          {payable(entities).length > 1 && (
            <div>
              <label className="label" htmlFor="pb-released-entity">Company</label>
              <select id="pb-released-entity" className="input" value={form.released_entity} onChange={(e) => set('released_entity', e.target.value)} disabled={busy}
                {...errProps('pb-released-entity', fe.entity_id)}>
                <option value="">Indian companies</option>
                {payable(entities).filter((x) => isGulf(x) || isJamaica(x)).map((x) => <option key={x.id} value={x.id}>{x.name}{foreignCur(x)}</option>)}
              </select>
              <FieldMsg id="pb-released-entity-error" text={fe.entity_id} />
            </div>
          )}
        </div>
      )}

      <div className="max-w-xs">
        <label className="label" htmlFor="pb-pay-date">Pay Date <span className="font-normal text-slate-400">(optional)</span></label>
        <input id="pb-pay-date" type="date" className="input" min={ymd(today)} value={form.pay_date} onChange={(e) => set('pay_date', e.target.value)} disabled={busy}
          data-testid="pb-pay-date" aria-describedby={fe.pay_date ? 'pb-pay-date-error' : 'pb-pay-date-hint'} aria-invalid={fe.pay_date ? true : undefined} />
        {fe.pay_date ? <FieldMsg id="pb-pay-date-error" text={fe.pay_date} />
          : <p id="pb-pay-date-hint" className="text-xs text-slate-400 mt-1">The bank file's value date. Blank: the usual pay day (Payroll Settings), never before today.</p>}
      </div>

      <fieldset>
        <legend className="label label-req">How it is paid</legend>
        {fileOnly && <p className="text-xs text-slate-500 mb-1">{gulf ? 'A Gulf company pays by its WPS or bank file.' : "A Jamaican company pays by its bank's file."}</p>}
        <div className="flex flex-wrap gap-4 text-sm">
          {[['file', 'Bank file (upload it on the bank portal)'], ...(fileOnly ? [] : [['payout', 'RazorpayX payouts (the app pays each person)']])].map(([k, l]) => (
            <label key={k} className="flex items-center gap-2" htmlFor={`pb-mode-${k}`}>
              <input id={`pb-mode-${k}`} type="radio" name="pb-mode" value={k} checked={form.mode === k} onChange={() => set('mode', k)} disabled={busy} /> {l}
            </label>
          ))}
        </div>
        <FieldMsg id="pb-mode-error" text={fe.mode} />
      </fieldset>
      <div>
        <label className="label" htmlFor="pb-note">Note <span className="font-normal text-slate-400">(optional)</span></label>
        <input id="pb-note" className="input" maxLength={300} value={form.note} onChange={(e) => set('note', e.target.value)} disabled={busy} {...errProps('pb-note', fe.note)} />
        <FieldMsg id="pb-note-error" text={fe.note} />
      </div>
      <FormError text={errs.text} testid="payout-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="payout-prepare">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} aria-hidden="true" />} {busy ? 'Preparing…' : 'Prepare Batch'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── one batch */

function BatchPage({ id, onBack }) {
  const qc = useQueryClient()
  const key = ['payout-batch', id]
  const q = useQuery({
    queryKey: key,
    queryFn: () => api.get(`/api/payouts/batches/${id}`).then((r) => r.data),
    refetchInterval: (x) => (x.state.data?.status === 'sending' ? 5000 : false),
  })
  const [confirm, setConfirm] = useState(false)
  const [confirmError, setConfirmError] = useState('')
  const changed = (v) => {
    if (v) qc.setQueryData(key, v)
    else qc.invalidateQueries({ queryKey: key })
    qc.invalidateQueries({ queryKey: ['payout-batches'] })
    qc.invalidateQueries({ queryKey: ['payout-recon'] })
  }
  const status = q.data?.status
  useEffect(() => { if (status) qc.invalidateQueries({ queryKey: ['payout-batches'] }) }, [status, qc])
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${id}/cancel`).then((r) => r.data),
    onSuccess: (v) => { setConfirm(false); changed(v); toast.success('Batch cancelled') },
    onError: (e) => setConfirmError(errorText(e, 'Could not cancel the batch')),
  })

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-3">
        <button type="button" className="btn-secondary" onClick={onBack}><ArrowLeft size={15} aria-hidden="true" /> All Payment Batches</button>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the payment batch" />
      </div>
    )
  }
  const b = q.data
  const lines = b.lines || []
  const canCancel = b.status === 'draft' || (b.mode === 'file' && b.status === 'approved')
  const flagsUsed = Object.keys(FLAGS).filter((f) => lines.some((l) => (l.flags || []).includes(f)))
  const counts = Object.entries(b.counts || {}).filter(([, n]) => n > 0)

  return (
    <div className="space-y-5" data-testid="payout-batch">
      <button type="button" className="text-sm text-brand-700 hover:underline inline-flex items-center gap-1" onClick={onBack}>
        <ArrowLeft size={14} aria-hidden="true" /> All Payment Batches
      </button>
      <div className="card p-5 space-y-3">
        <div className="flex flex-wrap items-start gap-3">
          <div className="flex-1 min-w-0 basis-64">
            <h2 className="text-lg font-semibold text-slate-900 break-words" data-testid="payout-batch-label">{b.label} <span className="text-sm font-normal text-slate-400">#{b.id}</span></h2>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
              <ModeChip mode={b.mode} />
              <Chip map={BATCH} k={b.status} testid="payout-batch-status" />
              <span>{countText(b)}</span>
              <span className="text-slate-400">·</span>
              <span>Total <strong className="text-slate-900">{money(b.total, cur(b))}</strong></span>
              <span className="text-slate-400">·</span>
              <span>Paid {money(b.paid_total, cur(b))}</span>
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-600" data-testid="payout-pay-date">
              <CalendarDays size={13} aria-hidden="true" /> Pay date {b.pay_date ? dateText(b.pay_date) : '—'}
              {b.region === 'gulf' && b.file_format && <span className="text-slate-400">· {FORMAT[b.file_format] || b.file_format}</span>}
              {b.can_edit && <PayDateEdit batch={b} onChanged={changed} />}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Prepared by {b.created_by || '—'}{b.created_at ? ` on ${when(b.created_at)}` : ''}
              {b.approved_by && <> · Approved by {b.approved_by}{b.approved_at ? ` on ${when(b.approved_at)}` : ''}{b.approved_method ? ` (${METHOD[b.approved_method] || b.approved_method})` : ''}</>}
              {b.sent_at && <> · Sent to the bank {when(b.sent_at)}{SENT_HOW[b.sent_how] && <span data-testid="payout-sent-how"> (by {SENT_HOW[b.sent_how]})</span>}</>}
            </p>
            {b.mode === 'file' && ['approved', 'sent', 'failures', 'done', 'rejected'].includes(b.status) && <StatementDebit batch={b} />}
            {b.note && <p className="mt-1 text-xs text-slate-500 break-words">{b.note}</p>}
          </div>
          {canCancel && !confirm && (
            <button type="button" className="btn-secondary text-red-700" onClick={() => { setConfirmError(''); setConfirm(true) }} aria-expanded={confirm} data-testid="payout-cancel">
              <Ban size={15} aria-hidden="true" /> Cancel Batch
            </button>
          )}
        </div>
        {counts.length > 0 && (
          <p className="flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid="payout-counts">
            {counts.map(([k, n]) => <span key={k} className="inline-flex items-center gap-1"><Chip map={LINE} k={k} /> {n}</span>)}
          </p>
        )}
        {b.status === 'sending' && (
          <p className="flex items-center gap-2 text-sm text-violet-700" data-testid="payout-sending">
            <Loader2 size={14} className="animate-spin" aria-hidden="true" /> Paying through RazorpayX: the statuses update by themselves.
          </p>
        )}
        {confirm && canCancel && (
          <div className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" role="group" aria-label="Cancel the batch">
            <p className="text-sm text-slate-700">Cancel {b.label}? Nothing in it is paid; its payslips can go into another batch.</p>
            <FormError text={confirmError} testid="payout-cancel-error" />
            <div className="flex flex-wrap gap-2 justify-end">
              <button type="button" className="btn-secondary text-xs" onClick={() => setConfirm(false)} disabled={cancel.isPending}>Keep It</button>
              <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 text-xs" disabled={cancel.isPending}
                onClick={() => { setConfirmError(''); cancel.mutate() }} data-testid="payout-cancel-yes">
                {cancel.isPending ? <Loader2 size={13} className="animate-spin" /> : <Ban size={13} />} {cancel.isPending ? 'Cancelling…' : 'Yes, Cancel'}</button>
            </div>
          </div>
        )}
      </div>

      {b.status === 'rejected' && (
        <p className="card p-4 text-sm text-red-800 bg-red-50/60 border-red-200 flex items-start gap-1.5" role="status" data-testid="payout-rejected">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Rejected by the bank{b.rejected_at ? ` on ${when(b.rejected_at)}` : ''}: {b.rejected_reason}. Its unpaid lines are paid again in a new batch.</span>
        </p>
      )}
      {b.register && <RegisterCheck batch={b} />}
      {b.can_approve && <ApprovePanel batch={b} onDone={changed} />}
      {!b.can_approve && b.approve_note && (
        <p className="card p-4 text-sm text-slate-700 flex items-center gap-1.5" data-testid="payout-approve-note">
          <AlertTriangle size={15} className="text-amber-600 shrink-0" aria-hidden="true" /> {b.approve_note}</p>
      )}
      {b.mode === 'file' && ['approved', 'sent', 'failures', 'done', 'rejected'].includes(b.status) && <FileSteps batch={b} onChanged={changed} />}

      {b.left_out?.length > 0 && (
        <div className="card overflow-x-auto" data-testid="payout-left-out">
          <p className="px-4 pt-3 font-semibold text-slate-900 flex items-center gap-1.5"><AlertTriangle size={15} className="text-amber-600" aria-hidden="true" /> Left Out ({b.left_out.length})</p>
          <table className="w-full text-sm min-w-[480px] mt-2">
            <thead className="table-head"><tr><th className={th}>Person</th><th className={th}>Why</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {b.left_out.map((x, i) => <tr key={`${x.employee_id ?? `p${x.payee_id}`}-${i}`}><td className={`${td} max-w-[14rem] truncate`} title={x.name}>{x.name}</td><td className={`${td} text-slate-600`}>{x.why}</td></tr>)}
            </tbody>
          </table>
        </div>
      )}

      <div className="card overflow-x-auto">
        <p className="px-4 pt-3 font-semibold text-slate-900">Payments ({lines.length})</p>
        {flagsUsed.length > 0 && (
          <ul className="px-4 pt-1 text-xs text-slate-500 space-y-0.5" data-testid="payout-flags-legend">
            {flagsUsed.map((f) => <li key={f}><span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 font-semibold">{FLAGS[f][0]}</span> {FLAGS[f][1]}</li>)}
          </ul>
        )}
        {!lines.length ? <EmptyState compact title="No Payments in This Batch" text="Everyone it could pay is listed under Left Out, with the reason." /> : (
          <table className="w-full text-sm min-w-[1000px] mt-2" data-testid="payout-lines">
            <thead className="table-head"><tr>
              {['Name', 'Account', b.region === 'gulf' || b.region === 'jamaica' ? 'Bank Code' : 'IFSC'].map((h) => <th key={h} className={th}>{h}</th>)}
              <th className={`${th} text-end`}>Amount</th>
              {['Mode', 'Flags', 'Status', 'UTR / Reason'].map((h) => <th key={h} className={th}>{h}</th>)}
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {lines.map((l) => <LineRow key={l.id} l={l} mode={b.mode} batchId={b.id} currency={cur(b)} onChanged={changed} />)}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function LineRow({ l, mode, batchId, currency, onChanged }) {
  const [open, setOpen] = useState(null)               // 'retry' | 'outside' | 'cancel'
  const [note, setNote] = useState('')
  const [err, setErr] = useState({ fields: {}, text: '' })
  const done = (v, msg) => { setOpen(null); setNote(''); onChanged(v); toast.success(msg) }
  const fail = (e, fb) => { const s = splitErrors(e, ['note'], fb); setErr({ fields: s.fields, text: s.text }); focusFirstError() }
  const outside = useMutation({
    mutationFn: () => api.post(`/api/payouts/lines/${l.id}/paid-outside`, { note: note.trim() }).then((r) => r.data),
    onSuccess: (v) => done(v, `${l.name}: marked paid outside the app`),
    onError: (e) => fail(e, 'Could not save it'),
  })
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/payouts/lines/${l.id}/cancel`).then((r) => r.data),
    onSuccess: (v) => done(v, `${l.name}: line cancelled`),
    onError: (e) => fail(e, 'Could not cancel the line'),
  })
  const failed = ['failed', 'reversed'].includes(l.status)
  const busy = outside.isPending || cancel.isPending
  const toggle = (m) => { setOpen(open === m ? null : m); setErr({ fields: {}, text: '' }) }
  return (
    <>
      <tr data-testid={`payout-line-${l.id}`}>
        <td className={td}><span className="block max-w-[14rem] truncate font-medium text-slate-900" title={l.name}>{l.name}</span>{l.attempt > 1 && <span className="block text-xs text-slate-400">Try {l.attempt}</span>}</td>
        <td className={`${td} font-mono text-xs`} dir="ltr">{l.account || '—'}</td>
        <td className={`${td} font-mono text-xs`} dir="ltr">{l.ifsc || l.bank_code || '—'}</td>
        <td className={`${num} font-medium text-slate-900`}>{money(l.amount, currency)}</td>
        <td className={`${td} text-xs`}>{l.pay_mode || '—'}</td>
        <td className={td}>
          <span className="flex flex-wrap gap-1">
            {(l.flags || []).map((f) => <span key={f} title={FLAGS[f]?.[1]} className="px-1.5 py-0.5 rounded text-[11px] font-semibold bg-amber-50 text-amber-800 whitespace-nowrap">{FLAGS[f]?.[0] || f}</span>)}
          </span>
        </td>
        <td className={td}><Chip map={LINE} k={l.status} testid="payout-line-status" /></td>
        <td className={`${td} text-xs`}>
          {l.utr && <span className="font-mono text-slate-700" dir="ltr">{l.utr}</span>}
          {l.failure_reason && <span className="block text-red-700">{l.failure_reason}</span>}
          {l.note && <span className="block text-slate-500">{l.note}</span>}
          {l.paid_at && <span className="block text-slate-400">{when(l.paid_at)}</span>}
        </td>
        <td className={`${td} text-end whitespace-nowrap`}>
          {failed && mode === 'payout' && (
            <button type="button" className="btn-secondary text-xs me-1" disabled={busy} aria-expanded={open === 'retry'} onClick={() => toggle('retry')} aria-label={`Retry ${l.name}`}>
              <RotateCcw size={13} /> Retry</button>
          )}
          {failed && (
            <>
              <button type="button" className="btn-secondary text-xs me-1" disabled={busy} aria-expanded={open === 'outside'} onClick={() => toggle('outside')} aria-label={`Paid outside: ${l.name}`}>
                <Check size={13} /> Paid Outside</button>
              <button type="button" className="btn-secondary text-xs" disabled={busy} aria-expanded={open === 'cancel'} onClick={() => toggle('cancel')} aria-label={`Cancel the line for ${l.name}`}>
                <X size={13} /> Cancel Line</button>
            </>
          )}
        </td>
      </tr>
      {open && failed && (
        <tr>
          <td colSpan={9} className="px-3 pb-3">
            {open === 'retry' ? (
              <CodeForm batchId={batchId} idp={`pr-${l.id}`} label={`Retry ${l.name}`} testid="payout-retry"
                title={`Pay ${l.name} Again`} note="Another pay HR person's 2-step code, like approving. The same bank account only."
                submit="Pay Again" pending="Sending…" fallback="Could not retry it"
                post={(body) => api.post(`/api/payouts/lines/${l.id}/retry`, body).then((r) => r.data)}
                onDone={(v) => done(v, `Paying ${l.name} again`)} onCancel={() => setOpen(null)} />
            ) : open === 'outside' ? (
              <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" aria-label={`Paid outside: ${l.name}`} noValidate
                onSubmit={(e) => {
                  e.preventDefault()
                  // services/payouts.py write_off: at least 3 characters
                  const m = checkField(note, { required: true, requiredText: 'How it was paid (e.g. Cash on 3 Dec)', min: 3, max: 300 })
                  setErr({ fields: m ? { note: m } : {}, text: '' })
                  if (m) { focusFirstError(); return }
                  outside.mutate()
                }}>
                <label className="label label-req" htmlFor={`pl-note-${l.id}`}>How it was paid</label>
                <input id={`pl-note-${l.id}`} className="input" maxLength={300} value={note} placeholder="e.g. Cash on 3 Dec"
                  onChange={(e) => { setNote(e.target.value); setErr({ fields: {}, text: '' }) }} disabled={busy} {...errProps(`pl-note-${l.id}`, err.fields.note)} />
                <FieldMsg id={`pl-note-${l.id}-error`} text={err.fields.note} />
                <FormError text={err.text} />
                <div className="flex flex-wrap gap-2 justify-end">
                  <button type="button" className="btn-secondary text-xs" onClick={() => setOpen(null)} disabled={busy}>Cancel</button>
                  <button type="submit" className="btn-primary text-xs" disabled={busy}>
                    {outside.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} {outside.isPending ? 'Saving…' : 'Mark Paid Outside'}</button>
                </div>
              </form>
            ) : (
              <div className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" role="group" aria-label={`Cancel the line for ${l.name}`}>
                <p className="text-sm text-slate-700">Give up this payment to {l.name} here? Their payslip can then go into another batch.</p>
                <FormError text={err.text} />
                <div className="flex flex-wrap gap-2 justify-end">
                  <button type="button" className="btn-secondary text-xs" onClick={() => setOpen(null)} disabled={busy}>Keep It</button>
                  <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 text-xs" disabled={busy} onClick={() => { setErr({ fields: {}, text: '' }); cancel.mutate() }}>
                    {cancel.isPending ? <Loader2 size={13} className="animate-spin" /> : <X size={13} />} {cancel.isPending ? 'Cancelling…' : 'Yes, Cancel the Line'}</button>
                </div>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  )
}

// A 2-step code for one money action (retrying a failed line)
function CodeForm({ batchId, idp, label, testid, title, note, submit, pending, fallback, post, onDone, onCancel }) {
  const me = useQuery({ queryKey: ['payout-me'], queryFn: () => api.get('/api/auth/me').then((r) => r.data), staleTime: 60_000 })
  const methods = me.data?.mfa_methods || []
  const [picked, setPicked] = useState(null)
  const method = picked || methods[0] || 'app'
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(null)
  const [err, setErr] = useState({ fields: {}, text: '' })
  const clear = () => setErr({ fields: {}, text: '' })
  const sendCode = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${batchId}/send-code`).then((r) => r.data),
    onSuccess: setSent,
    onError: (e) => setErr({ fields: {}, text: errorText(e, 'Could not send a code') }),
  })
  const run = useMutation({
    mutationFn: () => post({ code: code.trim(), method }),
    onSuccess: onDone,
    onError: (e) => { const s = splitErrors(e, ['code', 'method'], fallback); setErr({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  const busy = sendCode.isPending || run.isPending
  // not the form until the 2-step methods are known: it flipped to "set up 2-step" under a typed code
  if (me.isLoading) return <p className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-500" role="status" data-testid={`${testid}-loading`}><Loader2 size={14} className="inline me-1 animate-spin" aria-hidden="true" />Loading…</p>
  if (me.isSuccess && methods.length === 0) {
    return (
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2 text-sm" data-testid={`${testid}-needs-2step`}>
        <p className="text-slate-700">This needs a 2-step code. Set up 2-step sign-in first.</p>
        <Link to="/security" className="btn-secondary text-xs inline-flex">Open Sign-in Security</Link>
      </div>
    )
  }
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" aria-label={label} data-testid={testid} noValidate
      onSubmit={(e) => {
        e.preventDefault()
        if (!code.trim()) { setErr({ fields: { code: 'Your 2-step code' }, text: '' }); focusFirstError(); return }
        clear(); run.mutate()
      }}>
      <p className="font-semibold text-slate-900 text-sm flex items-center gap-1.5"><KeyRound size={14} aria-hidden="true" /> {title}</p>
      {note && <p className="text-xs text-slate-500">{note}</p>}
      {methods.length > 1 && (
        <div className="flex flex-wrap gap-4 text-sm" role="radiogroup" aria-label="Your code from">
          {[['app', 'Authenticator App'], ['code', 'Code by Email / Phone']].map(([k, t]) => (
            <label key={k} className="flex items-center gap-2" htmlFor={`${idp}-method-${k}`}>
              <input id={`${idp}-method-${k}`} type="radio" name={`${idp}-method`} value={k} checked={method === k} disabled={busy}
                onChange={() => { setPicked(k); clear() }} /> {t}
            </label>
          ))}
        </div>
      )}
      {method === 'code' && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => { clear(); sendCode.mutate() }} data-testid={`${testid}-send-code`}>
            {sendCode.isPending ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} aria-hidden="true" />} {sent ? 'Send It Again' : 'Send Me a Code'}
          </button>
          {sent && <span className="text-xs text-slate-600">Sent to {(sent.to || []).join(', ') || 'you'}</span>}
        </div>
      )}
      <div className="max-w-xs">
        <label className="label label-req" htmlFor={`${idp}-code`}>Code</label>
        <input id={`${idp}-code`} className="input tracking-widest" inputMode="numeric" autoComplete="one-time-code" maxLength={20} value={code}
          onChange={(e) => { setCode(e.target.value); clear() }} disabled={busy} {...errProps(`${idp}-code`, err.fields.code)} />
        <FieldMsg id={`${idp}-code-error`} text={err.fields.code} />
      </div>
      <FormError text={err.text} testid={`${testid}-error`} />
      <div className="flex flex-wrap gap-2 justify-end">
        <button type="button" className="btn-secondary text-xs" onClick={onCancel} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary text-xs" disabled={busy} data-testid={`${testid}-submit`}>
          {run.isPending ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />} {run.isPending ? pending : submit}</button>
      </div>
    </form>
  )
}

// §78 B: what the bank statements show debited for this batch, against the file it was sent
function StatementDebit({ batch }) {
  const s = batch.statement
  const c = cur(batch)
  const total = batch.file?.total ?? batch.total
  const diff = s ? Math.round((s.amount - total) * 1000) / 1000 : 0
  return (
    <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-600" data-testid="payout-statement-debited">
      <Landmark size={13} aria-hidden="true" /> Debited per statement{' '}
      {!s || !s.entries ? <span className="text-slate-500">none read yet</span> : (
        <>
          <strong className="text-slate-900">{money(s.amount, c)}</strong>
          <span className="text-slate-500">({plural(s.entries, 'entry', 'entries')}{s.last ? `, last ${dateText(s.last)}` : ''})</span>
          {diff === 0 ? <span className="text-emerald-700">· the file's total</span>
            : <span className="text-amber-800">· {money(Math.abs(diff), c)} {diff > 0 ? 'more' : 'less'} than the file's {money(total, c)}</span>}
        </>
      )}
      {s?.returns > 0 && <span className="text-red-700">· {plural(s.returns, 'possible return')}</span>}
      <Link to="/payroll?tab=payouts&view=statements" className="text-brand-700 hover:underline">Bank Statements</Link>
    </p>
  )
}

// Phase 7: the batch against the payroll register, before anyone approves
function RegisterCheck({ batch }) {
  const r = batch.register
  const c = cur(batch)
  if (r.ok) {
    return (
      <p className="card p-4 text-sm text-emerald-800 flex items-center gap-1.5" role="status" data-testid="payout-register-ok">
        <ShieldCheck size={15} className="shrink-0" aria-hidden="true" /> Matches the payroll register: {money(r.register_total, c)}
      </p>
    )
  }
  return (
    <div className="card p-4 space-y-2 border-red-200 bg-red-50/50" role="alert" data-testid="payout-register-bad">
      <p className="text-sm font-semibold text-red-800 flex items-center gap-1.5"><AlertTriangle size={15} aria-hidden="true" /> Does Not Match the Payroll Register</p>
      <p className="text-sm text-slate-700">Batch {money(r.lines_total, c)} · register {money(r.register_total, c)} · difference <strong>{money(r.difference, c)}</strong>. Approval is refused: cancel this batch and prepare a new one.</p>
      {r.lines?.length > 0 && (
        <ul className="text-xs text-slate-700 list-disc ps-5 space-y-0.5">
          {r.lines.map((x) => <li key={x.line_id}><bdi>{x.name}</bdi>: {money(x.amount, c)} in the batch · {x.why}</li>)}
        </ul>
      )}
    </div>
  )
}

function PayDateEdit({ batch, onChanged }) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState(batch.pay_date || '')
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put(`/api/payouts/batches/${batch.id}`, { pay_date: value }).then((r) => r.data),
    onSuccess: (v) => { setOpen(false); onChanged(v); toast.success('Pay date changed') },
    onError: (e) => setErr(errorText(e, 'Could not change the pay date')),
  })
  if (!open) return <button type="button" className="text-brand-700 hover:underline" onClick={() => { setErr(''); setOpen(true) }} data-testid="payout-pay-date-edit">Change</button>
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <label className="sr-only" htmlFor={`pd-${batch.id}`}>New pay date</label>
      <input id={`pd-${batch.id}`} type="date" className="input py-1 text-xs w-40" min={ymd(new Date())} value={value} onChange={(e) => { setValue(e.target.value); setErr('') }} disabled={save.isPending} />
      <button type="button" className="btn-primary text-xs" disabled={!value || save.isPending} onClick={() => save.mutate()}>{save.isPending ? 'Saving…' : 'Save'}</button>
      <button type="button" className="btn-secondary text-xs" onClick={() => setOpen(false)} disabled={save.isPending}>Cancel</button>
      {err && <span className="text-red-700" role="alert">{err}</span>}
    </span>
  )
}

function ApprovePanel({ batch, onDone }) {
  const me = useQuery({ queryKey: ['payout-me'], queryFn: () => api.get('/api/auth/me').then((r) => r.data), staleTime: 60_000 })
  const methods = me.data?.mfa_methods || []
  const [picked, setPicked] = useState(null)
  const method = picked || methods[0] || 'app'
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(null)
  const [againAt, setAgainAt] = useState(0)
  const [, tick] = useState(0)
  const [err, setErr] = useState({ fields: {}, text: '' })
  useEffect(() => {
    const ms = againAt - Date.now()
    if (ms <= 0) return undefined
    const t = setTimeout(() => tick((n) => n + 1), ms + 50)
    return () => clearTimeout(t)
  }, [againAt])
  const clear = () => setErr({ fields: {}, text: '' })
  const sendCode = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${batch.id}/send-code`).then((r) => r.data),
    onSuccess: (r) => { setSent(r); setAgainAt(Date.now() + (Number(r.resend_after) || 0) * 1000) },
    onError: (e) => setErr({ fields: {}, text: errorText(e, 'Could not send a code') }),
  })
  const approve = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${batch.id}/approve`, { code: code.trim(), method }).then((r) => r.data),
    onSuccess: (v) => { toast.success(v.mode === 'payout' ? 'Approved: paying through RazorpayX' : 'Approved: download the bank file'); onDone(v) },
    onError: (e) => { const s = splitErrors(e, ['code', 'method'], 'Could not approve the batch'); setErr({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  const busy = sendCode.isPending || approve.isPending
  const wait = Math.max(0, Math.ceil((againAt - Date.now()) / 1000))
  if (me.isSuccess && methods.length === 0) {
    return (
      <div className="card p-5 space-y-2 border-brand-200" data-testid="payout-needs-2step">
        <h3 className="font-semibold text-slate-900 flex items-center gap-1.5"><KeyRound size={16} aria-hidden="true" /> 2-step Sign-in Needed</h3>
        <p className="text-sm text-slate-700">Approving a payment needs a 2-step code. Set up 2-step sign-in first, then come back to approve.</p>
        <Link to="/security" className="btn-secondary text-sm inline-flex">Open Sign-in Security</Link>
      </div>
    )
  }
  return (
    <form className="card p-5 space-y-3 border-brand-200" data-testid="payout-approve" aria-label="Approve the batch" noValidate
      onSubmit={(e) => { e.preventDefault(); clear(); approve.mutate() }}>
      <h3 className="font-semibold text-slate-900 flex items-center gap-1.5"><KeyRound size={16} aria-hidden="true" /> Approve with Your 2-step Code</h3>
      <p className="text-xs text-slate-500">{countText(batch)}, {money(batch.total, cur(batch))}{batch.mode === 'payout' ? ': RazorpayX starts paying as soon as you approve.' : ': then the bank file can be downloaded.'}</p>
      {batch.approve_note && <p className="text-xs text-amber-800 flex items-center gap-1.5" data-testid="payout-own-held"><AlertTriangle size={13} aria-hidden="true" /> {batch.approve_note}</p>}
      {methods.length > 1 && <fieldset>
        <legend className="label">Your code from</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          {[['app', 'Authenticator app'], ['code', 'Code by email / phone']].map(([k, l]) => (
            <label key={k} className="flex items-center gap-2" htmlFor={`pa-method-${k}`}>
              <input id={`pa-method-${k}`} type="radio" name="pa-method" value={k} checked={method === k} disabled={busy}
                onChange={() => { setPicked(k); clear() }} /> {l}
            </label>
          ))}
        </div>
        <FieldMsg id="pa-method-error" text={err.fields.method} />
      </fieldset>}
      {method === 'code' && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary text-sm" disabled={busy || wait > 0} onClick={() => { clear(); sendCode.mutate() }} data-testid="payout-send-code">
            {sendCode.isPending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} aria-hidden="true" />} {sent ? 'Send It Again' : 'Send Me a Code'}{wait > 0 ? ` (${wait} s)` : ''}
          </button>
          {sent && <span className="text-xs text-slate-600" data-testid="payout-code-sent">Sent to {(sent.to || []).join(', ') || 'you'}{sent.expires_in ? ` · valid ${Math.round(sent.expires_in / 60)} min` : ''}</span>}
        </div>
      )}
      <div className="max-w-xs">
        <label className="label label-req" htmlFor="pa-code">Code</label>
        <input id="pa-code" className="input tracking-widest" inputMode="numeric" autoComplete="one-time-code" maxLength={20} value={code}
          onChange={(e) => { setCode(e.target.value); clear() }} disabled={busy} {...errProps('pa-code', err.fields.code)} />
        <FieldMsg id="pa-code-error" text={err.fields.code} />
      </div>
      <FormError text={err.text} testid="payout-approve-error" />
      <button type="submit" className="btn-primary" disabled={busy || !code.trim()} data-testid="payout-approve-submit">
        {approve.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} aria-hidden="true" />} {approve.isPending ? 'Approving…' : 'Approve'}
      </button>
    </form>
  )
}

function FileSteps({ batch, onChanged }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [marking, setMarking] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [result, setResult] = useState(null)
  const [failed, setFailed] = useState({})              // line id -> reason
  const c = cur(batch)
  const processing = (batch.lines || []).filter((l) => l.status === 'processing')
  const download = async () => {
    setBusy(true)
    setError('')
    const e = await downloadFile(`/api/payouts/batches/${batch.id}/file`, undefined, batch.file_name || `Payments_${batch.id}.csv`, 'Could not download the bank file')
    setBusy(false)
    if (e) setError(e)
    else onChanged(null)
  }
  const sent = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${batch.id}/sent`).then((r) => r.data),
    onSuccess: (v) => { onChanged(v); toast.success('Marked sent to the bank') },
    onError: (e) => setError(errorText(e, 'Could not mark it sent')),
  })
  const paid = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${batch.id}/paid`, {
      failed: Object.entries(failed).map(([id, why]) => ({ line_id: Number(id), reason: why.trim() || 'Failed at the bank' })),
    }).then((r) => r.data),
    onSuccess: (v) => { setMarking(false); setFailed({}); onChanged(v); toast.success('Marked paid') },
    onError: (e) => setError(errorText(e, 'Could not mark it paid')),
  })
  // Phase 7: the bank's response file, and a whole file rejected by the bank
  const upload = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file); return api.post(`/api/payouts/batches/${batch.id}/response`, fd).then((r) => r.data) },
    onSuccess: (r) => { setResult(r.response); onChanged(r.batch); qc.invalidateQueries({ queryKey: ['payout-responses', batch.id] }); toast.success(`Bank response read: ${r.response.paid} paid, ${r.response.failed} failed`) },
    onError: (e) => setError(errorText(e, 'Could not read the bank response')),
  })
  const reject = useMutation({
    mutationFn: () => api.post(`/api/payouts/batches/${batch.id}/rejected`, { reason: reason.trim() }).then((r) => r.data),
    onSuccess: (v) => { setRejecting(false); setReason(''); onChanged(v); toast.success('Marked rejected by the bank') },
    onError: (e) => setError(errorText(e, 'Could not mark it rejected')),
  })
  const toggle = (id) => setFailed((f) => { const n = { ...f }; if (id in n) delete n[id]; else n[id] = ''; return n })
  const pending = busy || sent.isPending || paid.isPending || upload.isPending || reject.isPending
  const nFailed = Object.keys(failed).length
  const canAnswer = ['sent', 'failures', 'done'].includes(batch.status) || (batch.status === 'approved' && !!batch.file)
  const canReject = batch.file && ['approved', 'sent', 'failures'].includes(batch.status)
  return (
    <div className="card p-5 space-y-3" data-testid="payout-file-steps">
      <h3 className="font-semibold text-slate-900">Bank File</h3>
      <ol className="text-sm text-slate-600 list-decimal ms-5 space-y-0.5">
        <li>Download the bank file and upload it on the bank portal.</li>
        <li>Mark it sent to the bank once uploaded (the bank's response file or its statement marks it sent too).</li>
        <li>Upload the bank's response file, or mark it paid by hand (tick any line the bank did not pay).</li>
      </ol>
      {batch.file && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 space-y-1" data-testid="payout-file-evidence">
          <p className="font-medium text-slate-800 flex items-center gap-1.5"><ShieldCheck size={14} aria-hidden="true" /> The File Sent</p>
          <p className="flex flex-wrap items-center gap-2">SHA-256 <span className="font-mono text-slate-800 [overflow-wrap:anywhere]" dir="ltr" title={batch.file.sha256}>{short(batch.file.sha256)}</span>
            <button type="button" className="text-brand-700 hover:underline inline-flex items-center gap-1" onClick={() => navigator.clipboard?.writeText(batch.file.sha256).then(() => toast.success('Copied'), () => {})}
              aria-label="Copy the file's SHA-256"><Copy size={12} aria-hidden="true" /> Copy</button></p>
          <p>{batch.file_name && <span className="font-mono [overflow-wrap:anywhere]">{batch.file_name}</span>} · {Number(batch.file.size || 0).toLocaleString()} bytes · {plural(batch.file.rows, 'row')} · {money(batch.file.total, c)}</p>
          <p>Made {when(batch.file.generated_at)}{batch.file.generated_by ? ` by ${batch.file.generated_by}` : ''}. Every download gives this same file.</p>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary" onClick={download} disabled={pending} data-testid="payout-download">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} aria-hidden="true" />} Download Bank File
        </button>
        {batch.status === 'approved' && batch.file && (
          <button type="button" className="btn-primary" onClick={() => { setError(''); sent.mutate() }} disabled={pending} data-testid="payout-mark-sent">
            {sent.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} aria-hidden="true" />} Mark Sent to Bank
          </button>
        )}
        {batch.status === 'approved' && !batch.file && (
          <p className="w-full text-xs text-slate-500" data-testid="payout-sent-needs-file">Download the bank file first: the batch is marked sent with the file made here.</p>
        )}
        {canAnswer && (
          <label className={`btn-secondary cursor-pointer ${pending ? 'opacity-60 pointer-events-none' : ''}`} data-testid="payout-response-upload">
            {upload.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} aria-hidden="true" />} Upload Bank Response
            <input type="file" className="sr-only" accept=".csv,.xlsx,.xlsm" disabled={pending}
              onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) { setError(''); setResult(null); upload.mutate(f) } }} />
          </label>
        )}
        {['sent', 'failures'].includes(batch.status) && processing.length > 0 && !marking && (
          <button type="button" className="btn-secondary" onClick={() => { setError(''); setMarking(true) }} disabled={pending} data-testid="payout-mark-paid">
            <Check size={15} aria-hidden="true" /> Mark Paid by Hand
          </button>
        )}
        {canReject && (
          <button type="button" className="btn-secondary text-red-700" onClick={() => { setError(''); setRejecting(true) }} disabled={pending} data-testid="payout-reject">
            <Ban size={15} aria-hidden="true" /> Rejected by Bank
          </button>
        )}
      </div>
      {result && (
        <div className="rounded-lg border border-slate-200 p-3 text-sm space-y-1" role="status" data-testid="payout-response-result">
          <p className="text-slate-800">{result.paid} paid · {result.failed} failed · {result.settled} already settled · {result.unmatched.length} not matched</p>
          {result.unmatched.length > 0 && <ResponseUnmatched rows={result.unmatched} currency={c} />}
        </div>
      )}
      {batch.responses > 0 && <ResponseList batchId={batch.id} currency={c} />}
      {marking && processing.length > 0 && (
        <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" aria-label="Mark paid" noValidate
          onSubmit={(e) => { e.preventDefault(); setError(''); paid.mutate() }}>
          <p className="text-sm text-slate-700">Tick the lines the bank did <strong>not</strong> pay; every other line is marked paid.</p>
          <div className="relative max-h-72 overflow-y-auto divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white" role="group" aria-label="Failed lines">
            {processing.map((l) => (
              <div key={l.id} className="flex flex-wrap items-center gap-2 px-3 py-1.5 text-sm">
                <label className="flex items-center gap-2 min-w-0 sm:min-w-[14rem] flex-1">
                  <input type="checkbox" checked={l.id in failed} onChange={() => toggle(l.id)} disabled={pending} aria-label={`${l.name} failed`} />
                  <span className="min-w-0 [overflow-wrap:anywhere]">{l.name} <span className="text-xs text-slate-500">· {money(l.amount, c)} · <span dir="ltr">{l.account}</span></span></span>
                </label>
                {l.id in failed && (
                  <input className="input py-1 text-sm flex-1 min-w-0 sm:min-w-[12rem]" maxLength={300} placeholder="Reason (e.g. Account closed)" aria-label={`Reason for ${l.name}`}
                    value={failed[l.id]} onChange={(e) => setFailed((f) => ({ ...f, [l.id]: e.target.value }))} disabled={pending} />
                )}
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2 justify-end">
            <button type="button" className="btn-secondary text-xs" onClick={() => setMarking(false)} disabled={pending}>Cancel</button>
            <button type="submit" className="btn-primary text-xs" disabled={pending} data-testid="payout-mark-paid-yes">
              {paid.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} {paid.isPending ? 'Saving…' : `Mark ${processing.length - nFailed} Paid${nFailed ? `, ${nFailed} Failed` : ''}`}</button>
          </div>
        </form>
      )}
      {rejecting && (
        <ConfirmDialog title="Rejected by the Bank" danger confirmLabel={reject.isPending ? 'Saving…' : 'Mark Rejected'} busy={reject.isPending || reason.trim().length < 3}
          onClose={() => setRejecting(false)} onConfirm={() => reject.mutate()} testid="payout-reject-dialog">
          <p>The bank refused the whole file of {batch.label}. Every line not paid yet is marked failed with this reason, and can be paid again in a new batch.</p>
          <label className="label label-req" htmlFor="pr-reason">The bank's reason</label>
          <input id="pr-reason" className="input" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Wrong debit account" />
          {error && <FormError text={error} />}
        </ConfirmDialog>
      )}
      <FormError text={error} testid="payout-file-error" />
    </div>
  )
}

function ResponseUnmatched({ rows, currency }) {
  return (
    <details>
      <summary className="cursor-pointer text-xs text-amber-800">Rows not matched ({rows.length})</summary>
      <ul className="mt-1 text-xs text-slate-600 list-disc ps-5 space-y-0.5">
        {rows.map((r, i) => <li key={`${r.row}-${i}`}>Row {r.row}: <span className="font-mono" dir="ltr">{r.ref || '—'}</span>{r.amount != null ? ` · ${money(r.amount, currency)}` : ''} · {r.why}</li>)}
      </ul>
    </details>
  )
}

function ResponseList({ batchId, currency }) {
  const q = useQuery({ queryKey: ['payout-responses', batchId], queryFn: () => api.get(`/api/payouts/batches/${batchId}/responses`).then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the bank responses" />
  return (
    <div className="overflow-x-auto" data-testid="payout-responses">
      <p className="text-sm font-medium text-slate-800">Bank Responses</p>
      <table className="w-full text-sm min-w-[640px] mt-1">
        <thead className="table-head"><tr>{['File', 'Uploaded', 'Paid', 'Failed', 'Settled', 'Not Matched', 'SHA-256'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {q.data.map((r) => (
            <tr key={r.id}>
              <td className={`${td} max-w-[12rem] truncate`} title={r.file_name}>{r.file_name || '—'}</td>
              <td className={`${td} text-xs text-slate-600`}>{when(r.uploaded_at)}{r.uploaded_by ? ` · ${r.uploaded_by}` : ''}</td>
              <td className={num}>{r.paid}</td><td className={num}>{r.failed}</td><td className={num}>{r.settled}</td>
              <td className={td}>{r.unmatched.length ? <ResponseUnmatched rows={r.unmatched} currency={currency} /> : '0'}</td>
              <td className={`${td} font-mono text-xs`} dir="ltr" title={r.sha256}>{short(r.sha256)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── reconciliation */

function Reconciliation() {
  const [form, setForm] = useState(() => ({ ...lastMonth(), entity_id: '' }))
  const { data: entities = [] } = useEntities()
  const q = useQuery({
    queryKey: ['payout-recon', form.year, form.month, form.entity_id],
    enabled: Number(form.year) >= 2000,
    queryFn: () => api.get('/api/payouts/reconciliation', { params: { year: Number(form.year), month: Number(form.month),
      ...(form.entity_id ? { entity_id: Number(form.entity_id) } : {}) } }).then((r) => r.data),
  })
  const rows = [['computed', 'Computed (final)'], ['paid', 'Paid'], ['processing', 'Processing'], ['failed', 'Failed'], ['held', 'Held'], ['not_in_batch', 'Not in a batch']]
  return (
    <div className="card p-5 space-y-3" data-testid="payout-recon">
      <div>
        <h3 className="font-semibold text-slate-900">Reconciliation</h3>
        <p className="text-xs text-slate-500">A month's final pay (regular and off-cycle, India and the Gulf) against what the payment batches paid, per currency; each batch's file total against what the bank statements show debited.</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div><label className="label" htmlFor="pr-month">Month</label>
          <select id="pr-month" className="input" value={form.month} onChange={(e) => setForm({ ...form, month: e.target.value })}>
            {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></div>
        <div><label className="label" htmlFor="pr-year">Year</label>
          <input id="pr-year" type="number" inputMode="numeric" min={2000} max={2100} step={1} className="input w-28" value={form.year} onChange={(e) => setForm({ ...form, year: e.target.value })} /></div>
        <div><label className="label" htmlFor="pr-entity">Company</label>
          <select id="pr-entity" className="input" value={form.entity_id} onChange={(e) => setForm({ ...form, entity_id: e.target.value })}>
            <option value="">All companies</option>
            {payable(entities).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the reconciliation" />
      ) : q.data && (
        <div className="space-y-4">
          {(q.data.currencies?.length ? q.data.currencies : [{ currency: 'INR', ...q.data }]).map((x, ci) => (
            <div key={x.currency} className="space-y-2" data-testid={`payout-recon-${x.currency}`}>
              {(q.data.currencies?.length || 0) > 1 && <p className="text-sm font-medium text-slate-800">{x.currency}</p>}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                {rows.map(([k, l]) => (
                  <div key={k} className={`rounded-lg p-3 ${k === 'failed' && x[k]?.count ? 'bg-red-50' : k === 'not_in_batch' && x[k]?.count ? 'bg-amber-50' : 'bg-slate-50'}`}
                    data-testid={ci === 0 ? `payout-recon-${k}` : undefined}>
                    <p className="text-xs text-slate-500">{l}</p>
                    <p className="text-lg font-bold text-slate-900">{x[k]?.count ?? 0}</p>
                    <p className="text-xs text-slate-600 tabular-nums">{money(x[k]?.amount || 0, x.currency)}</p>
                  </div>
                ))}
              </div>
            </div>
          ))}
          {q.data.batches?.length > 0 && (
            <div className="overflow-x-auto" data-testid="payout-recon-batches">
              <p className="text-sm font-medium text-slate-800">The Month's Batches</p>
              <table className="w-full text-sm min-w-[880px] mt-1">
                <thead className="table-head"><tr>{['Batch', 'Status', 'Total', 'File Total', 'Debited per Statement', 'File SHA-256', 'Bank Responses'].map((h) => <th key={h} className={['Total', 'File Total', 'Debited per Statement'].includes(h) ? `${th} text-end` : th}>{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {q.data.batches.map((x) => (
                    <tr key={x.id}>
                      <td className={`${td} max-w-[16rem] truncate`} title={x.label}>#{x.id} · {x.label}</td>
                      <td className={td}><Chip map={BATCH} k={x.status} /></td>
                      <td className={num}>{money(x.total, x.currency)}</td>
                      <td className={num}>{x.file_total == null ? '—' : money(x.file_total, x.currency)}</td>
                      <td className={`${num} ${x.debited != null && x.file_total != null && Math.abs(x.debited - x.file_total) > 0.0005 ? 'font-medium text-amber-800' : ''}`} data-testid={`payout-recon-debited-${x.id}`}>
                        {x.debited == null ? '—' : money(x.debited, x.currency)}</td>
                      <td className={`${td} font-mono text-xs`} dir="ltr" title={x.file_sha256 || ''}>{x.file_sha256 ? short(x.file_sha256) : '—'}</td>
                      <td className={`${td} text-xs ${x.unmatched ? 'text-amber-800' : 'text-slate-600'}`}>{x.responses ? `${x.responses} · ${x.unmatched} not matched` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── settings */

const useLayouts = () => useQuery({ queryKey: ['payout-layouts'], queryFn: () => api.get('/api/payouts/layouts').then((r) => r.data) })

function Settings() {
  const { data: entities = [], isLoading } = useEntities()
  const list = entities.filter((x) => x.is_active && ((x.payroll_pack || 'india') === 'india' || isJamaica(x)))   // Gulf: Compliance → Gulf
  const [picked, setPicked] = useState('')
  const entityId = picked || (list[0] ? String(list[0].id) : '')
  const company = list.find((x) => String(x.id) === entityId)
  const acct = useQuery({
    queryKey: ['payout-account', entityId],
    enabled: !isLoading,
    queryFn: () => api.get('/api/payouts/accounts', { params: entityId ? { entity_id: Number(entityId) } : {} }).then((r) => r.data),
  })
  return (
    <div className="space-y-5" data-testid="payout-settings">
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-0">
            <h3 className="font-semibold text-slate-900">Paying Salaries</h3>
            <p className="text-xs text-slate-500">The company's bank account, its bank file layout and RazorpayX. A Gulf company's IBAN, file format and limits: Compliance → Gulf → Bank File Settings.</p>
          </div>
          {list.length > 1 && (
            <div><label className="label" htmlFor="ps-entity">Company</label>
              <select id="ps-entity" className="input" value={entityId} onChange={(e) => setPicked(e.target.value)}>
                {list.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
          )}
        </div>
        {acct.isLoading || isLoading ? <LoadingSpinner /> : acct.isError ? (
          <LoadError compact error={acct.error} onRetry={acct.refetch} retrying={acct.isFetching} fallback="Could not load the settings" />
        ) : <AccountForm key={entityId || 'default'} entityId={entityId} company={company} initial={acct.data} />}
      </div>
      <Layouts />
    </div>
  )
}

const ACCOUNT_FIELDS = ['account_number', 'ifsc', 'bank_name', 'layout_id', 'provider', 'rzp_mode', 'rzp_key_id', 'rzp_key_secret',
  'rzp_webhook_secret', 'rzp_account_number', 'per_person_limit', 'per_batch_limit', 'verify_accounts']

function AccountForm({ entityId, company, initial }) {
  const qc = useQueryClient()
  const layouts = useLayouts()
  const [form, setForm] = useState(() => ({
    account_number: initial.account_number || '', ifsc: initial.ifsc || '', bank_name: initial.bank_name || '',
    layout_id: initial.layout_id ? String(initial.layout_id) : '', provider: initial.provider || 'none', rzp_mode: initial.rzp_mode || 'test',
    rzp_key_id: initial.rzp_key_id || '', rzp_key_secret: '', rzp_webhook_secret: '', rzp_account_number: initial.rzp_account_number || '',
    per_person_limit: initial.per_person_limit ?? '', per_batch_limit: initial.per_batch_limit ?? '', verify_accounts: !!initial.verify_accounts,
  }))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const [test, setTest] = useState(null)
  const jm = isJamaica(company)                                // §79: bank and branch code, bank file only
  const unit = !company || company.currency === 'INR' ? '₹' : company.currency
  // services/payouts.py save_account: account 5–35 letters or digits, an IFSC, limits more than 0
  const validate = () => {
    const rzpOn = form.provider === 'razorpayx'
    const f = checkForm(form, {
      ifsc: jm ? { max: 11 } : { pattern: 'ifsc' }, bank_name: { max: 100 },
      per_person_limit: { label: 'Limit', number: true, minNum: 0.01 }, per_batch_limit: { label: 'Limit', number: true, minNum: 0.01 },
      ...(rzpOn ? {
        rzp_key_id: { required: true, requiredText: 'RazorpayX needs the key id', max: 60 },
        rzp_account_number: { required: true, requiredText: 'The RazorpayX account number to pay from', max: 40 },
        ...(initial.has_key_secret ? {} : { rzp_key_secret: { required: true, requiredText: 'RazorpayX needs the key secret', max: 200 } }),
      } : {}),
    })
    const acct = String(form.account_number || '').replace(/\s/g, '')
    if (acct && !acct.includes('•') && !/^[A-Za-z0-9]{5,35}$/.test(acct)) f.account_number = '5 to 35 letters or digits'
    for (const k of ['per_person_limit', 'per_batch_limit']) if (f[k] === '0.01 or more') f[k] = 'More than 0'
    return f
  }
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const save = useMutation({
    mutationFn: () => {
      const body = { entity_id: entityId ? Number(entityId) : null, ...form,
        layout_id: form.layout_id ? Number(form.layout_id) : null,
        per_person_limit: form.per_person_limit === '' ? null : Number(form.per_person_limit),
        per_batch_limit: form.per_batch_limit === '' ? null : Number(form.per_batch_limit) }
      for (const k of ['rzp_key_secret', 'rzp_webhook_secret']) if (!body[k]) delete body[k]
      return api.put('/api/payouts/accounts', body).then((r) => r.data)
    },
    onSuccess: (v) => {
      qc.setQueryData(['payout-account', entityId], { ...initial, ...v })
      setForm((f) => ({ ...f, rzp_key_secret: '', rzp_webhook_secret: '', account_number: v.account_number || '', rzp_account_number: v.rzp_account_number || '' }))
      toast.success('Saved')
    },
    onError: (e) => { const s = splitErrors(e, ACCOUNT_FIELDS, 'Could not save the settings'); setErrs({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  // §66 phase 6: the account numbers come masked; Show fills them in (logged)
  const reveal = useMutation({
    mutationFn: () => api.post('/api/payouts/accounts/reveal', null, { params: entityId ? { entity_id: Number(entityId) } : {} }).then((r) => r.data),
    onSuccess: (r) => setForm((f) => ({ ...f, ...Object.fromEntries(Object.entries(r).filter(([k]) => ['account_number', 'rzp_account_number'].includes(k))) })),
    onError: (e) => toast.error(errorText(e, 'Could not show the account numbers')),
  })
  const anyMasked = [form.account_number, form.rzp_account_number].some((v) => String(v || '').includes('•'))
  const check = useMutation({
    mutationFn: () => api.post('/api/payouts/accounts/test', null, { params: entityId ? { entity_id: Number(entityId) } : {} }).then((r) => r.data),
    onSuccess: (r) => setTest(r.ok ? { ok: true, text: `Connected. Balance ${r.balance == null ? 'not shown' : inr(r.balance)}` } : { ok: false, text: r.error || 'Could not connect' }),
    onError: (e) => setTest({ ok: false, text: errorText(e, 'Could not connect') }),
  })
  const fe = errs.fields
  const busy = save.isPending
  const rzp = !jm && form.provider === 'razorpayx'
  const layout = (layouts.data?.layouts || []).find((x) => String(x.id) === form.layout_id)
  const webhook = `${window.location.origin}/api/payouts/razorpayx/webhook`
  const input = (k, label, extra = {}) => (
    <div className={extra.wide ? 'sm:col-span-2' : undefined}>
      <label className={extra.req ? 'label label-req' : 'label'} htmlFor={`ps-${k}`}>{label}</label>
      <input id={`ps-${k}`} className="input" value={form[k]} onChange={(e) => set(k, e.target.value)} disabled={busy}
        type={extra.type || 'text'} placeholder={extra.placeholder} autoComplete={extra.type === 'password' ? 'new-password' : 'off'}
        maxLength={extra.max} {...(extra.type === 'number' ? { min: 0, step: '1', inputMode: 'decimal' } : {})} {...errProps(`ps-${k}`, fe[k])} />
      <FieldMsg id={`ps-${k}-error`} text={fe[k]} />
    </div>
  )
  return (
    <form className="space-y-4" noValidate aria-label="Paying salaries settings" onSubmit={(e) => { e.preventDefault(); const f = validate(); setErrs({ fields: f, text: '' }); if (Object.keys(f).length) { focusFirstError(); return } save.mutate() }}>
      {anyMasked && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid="payout-account-masked">
          <span>Account numbers are masked: leave them to keep them, or type new ones.</span>
          {initial.can_reveal && (
            <button type="button" className="btn-secondary text-xs" onClick={() => reveal.mutate()} disabled={reveal.isPending} data-testid="payout-account-reveal">
              {reveal.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />} Show Numbers
            </button>
          )}
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        {input('account_number', 'Our bank account number', { max: 40 })}
        {jm ? input('ifsc', 'Bank and branch code', { placeholder: '077035', max: 11 }) : input('ifsc', 'IFSC', { placeholder: 'HDFC0001234', max: 11 })}
        {input('bank_name', 'Bank name', { max: 100 })}
        <div className="sm:col-span-3">
          <label className="label" htmlFor="ps-layout_id">Bank file layout</label>
          <select id="ps-layout_id" className="input" value={form.layout_id} onChange={(e) => set('layout_id', e.target.value)} disabled={busy || layouts.isLoading}
            {...errProps('ps-layout_id', fe.layout_id)}>
            <option value="">{jm ? 'Generic (CSV)' : 'Generic NEFT (CSV)'}</option>
            {(layouts.data?.layouts || []).filter((x) => (x.is_active && x.region !== 'gulf') || String(x.id) === form.layout_id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <FieldMsg id="ps-layout_id-error" text={fe.layout_id} />
          {layout?.note && <p className="text-xs text-amber-700 mt-1">{layout.note}</p>}
        </div>
      </div>

      {jm ? <p className="text-sm text-slate-600" data-testid="payout-file-only">A Jamaican company pays salaries by its bank's file (RazorpayX is for India).</p> : (
      <fieldset>
        <legend className="label">How salaries are paid</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          {[['none', 'Bank files only'], ['razorpayx', 'RazorpayX payouts too']].map(([k, l]) => (
            <label key={k} className="flex items-center gap-2" htmlFor={`ps-provider-${k}`}>
              <input id={`ps-provider-${k}`} type="radio" name="ps-provider" checked={form.provider === k} onChange={() => set('provider', k)} disabled={busy} /> {l}
            </label>
          ))}
        </div>
        <FieldMsg id="ps-provider-error" text={fe.provider} />
      </fieldset>
      )}

      {rzp && (
        <div className="rounded-lg border border-slate-200 p-4 space-y-3" data-testid="payout-rzp">
          <fieldset>
            <legend className="label">RazorpayX mode</legend>
            <div className="flex flex-wrap gap-4 text-sm">
              {[['test', 'Test'], ['live', 'Live']].map(([k, l]) => (
                <label key={k} className="flex items-center gap-2" htmlFor={`ps-mode-${k}`}>
                  <input id={`ps-mode-${k}`} type="radio" name="ps-mode" checked={form.rzp_mode === k} onChange={() => set('rzp_mode', k)} disabled={busy} /> {l}
                </label>
              ))}
            </div>
            <FieldMsg id="ps-rzp_mode-error" text={fe.rzp_mode} />
          </fieldset>
          {form.rzp_mode === 'live' && (
            <p className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800" data-testid="payout-live-warning">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> Live mode pays real money from your RazorpayX account.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {input('rzp_key_id', 'Key id', { max: 60, req: true })}
            {input('rzp_account_number', 'RazorpayX account number', { max: 40, req: true })}
            {input('rzp_key_secret', 'Key secret', { type: 'password', max: 200, req: !initial.has_key_secret, placeholder: initial.has_key_secret ? 'saved — leave blank to keep' : '' })}
            {input('rzp_webhook_secret', 'Webhook secret', { type: 'password', max: 200, placeholder: initial.has_webhook_secret ? 'saved — leave blank to keep' : '' })}
            <div className="sm:col-span-2">
              <label className="label" htmlFor="ps-webhook">Webhook URL (paste it into RazorpayX)</label>
              <div className="flex gap-2 min-w-0">
                <input id="ps-webhook" className="input font-mono text-xs min-w-0" readOnly value={webhook} dir="ltr" onFocus={(e) => e.target.select()} />
                <button type="button" className="btn-secondary text-xs shrink-0" aria-label="Copy the webhook URL"
                  onClick={() => navigator.clipboard?.writeText(webhook).then(() => toast.success('Copied'), () => {})}><Copy size={13} /> Copy</button>
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-secondary text-sm" disabled={check.isPending || busy} onClick={() => { setTest(null); check.mutate() }} data-testid="payout-test">
              {check.isPending ? <Loader2 size={14} className="animate-spin" /> : <PlugZap size={14} aria-hidden="true" />} Test Connection
            </button>
            {test ? <span className={`text-sm ${test.ok ? 'text-green-700' : 'text-red-700'}`} role="status" data-testid="payout-test-result">{test.text}</span>
              : <span className="text-xs text-slate-400">Uses the saved settings: save first.</span>}
          </div>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        {input('per_person_limit', `Limit per person (${unit})`, { type: 'number' })}
        {input('per_batch_limit', `Limit per batch (${unit})`, { type: 'number' })}
      </div>
      {!jm && (
      <label className="flex items-start gap-2 text-sm" htmlFor="ps-verify">
        <input id="ps-verify" type="checkbox" className="mt-1" checked={form.verify_accounts} onChange={(e) => set('verify_accounts', e.target.checked)} disabled={busy} />
        <span>Check new bank accounts <span className="text-slate-500">(penny drop, charged per check)</span></span>
      </label>
      )}
      <FormError text={errs.text} testid="payout-settings-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary" disabled={busy} data-testid="payout-settings-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function Layouts() {
  const qc = useQueryClient()
  const q = useLayouts()
  const [adding, setAdding] = useState(false)
  const [answer, setAnswer] = useState(null)              // Phase 7: the layout whose response columns are edited
  const toggle = useMutation({
    mutationFn: (l) => api.put(`/api/payouts/layouts/${l.id}`, { is_active: !l.is_active }).then((r) => r.data),
    onSuccess: (l) => { qc.invalidateQueries({ queryKey: ['payout-layouts'] }); toast.success(`${l.name}: ${l.is_active ? 'in use' : 'hidden'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not change the layout')),
  })
  return (
    <div className="card p-5 space-y-3" data-testid="payout-layouts">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-slate-900">Bank File Layouts</h3>
          <p className="text-xs text-slate-500">Presets for HDFC, ICICI, SBI, Axis and Kotak, or your own copy. Check the layout with your bank before the first real file.</p>
        </div>
        {!adding && q.data && (
          <button type="button" className="btn-secondary" onClick={() => setAdding(true)} data-testid="payout-layout-new"><Plus size={15} aria-hidden="true" /> New Layout</button>
        )}
      </div>
      {adding && q.data && <LayoutForm data={q.data} onClose={() => setAdding(false)} />}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the layouts" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm min-w-[720px]" data-testid="payout-layouts-table">
            <thead className="table-head"><tr>{['Layout', 'Kind', 'File', 'Columns', 'Note', ''].map((h, i) => <th key={i} className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.layouts.map((l) => (
                <tr key={l.id} className={l.is_active ? '' : 'is-off'}>
                  <td className={`${td} font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]`}>{l.name}{l.region === 'gulf' && <span className="ms-1.5 px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 text-[11px] font-semibold">Gulf{l.country ? ` · ${l.country}` : ''}</span>}</td>
                  <td className={td}><span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${l.preset ? 'bg-blue-50 text-blue-700' : 'bg-violet-50 text-violet-700'}`}>{l.preset ? 'Preset' : 'Custom'}</span></td>
                  <td className={`${td} uppercase text-xs`}>{l.file_type}{l.header_row ? '' : <span className="normal-case text-slate-400"> · no header</span>}</td>
                  <td className={td}>{l.columns.length}</td>
                  <td className={`${td} text-xs text-slate-500 max-w-xs`}>{l.note || '—'}</td>
                  <td className={`${td} text-end whitespace-nowrap`}>
                    <button type="button" className="btn-secondary text-xs me-1" onClick={() => setAnswer(l)} aria-label={`Response columns of ${l.name}`}
                      data-testid={`payout-layout-response-${l.id}`}><Settings2 size={13} aria-hidden="true" /> Response</button>
                    <button type="button" className="btn-secondary text-xs" disabled={toggle.isPending} onClick={() => toggle.mutate(l)}
                      aria-label={`${l.is_active ? 'Hide' : 'Use'} ${l.name}`}>{l.is_active ? 'Hide' : 'Use'}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {answer && <ResponseForm layout={answer} onClose={() => setAnswer(null)} />}
    </div>
  )
}

const MATCH = [['ref', 'Our reference (HRMS + line number)'], ['code', 'The employee code'], ['national_id', 'The WPS person ID']]
const RESPONSE_COLS = [['match', 'Reference column'], ['status', 'Status column'], ['utr', 'UTR column'], ['reason', 'Reason column'], ['amount', 'Amount column']]

// Phase 7: how the bank's response file for this layout reads
function ResponseForm({ layout, onClose }) {
  const qc = useQueryClient()
  const r = layout.response || {}
  const [form, setForm] = useState(() => ({ match: r.match || 'code', ...Object.fromEntries(RESPONSE_COLS.map(([k]) => [k, r.columns?.[k] || ''])),
    paid: (r.paid || []).join(', '), failed: (r.failed || []).join(', ') }))
  const [err, setErr] = useState('')
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErr('') }
  const words = (t) => t.split(',').map((w) => w.trim()).filter(Boolean)
  const save = useMutation({
    mutationFn: () => api.put(`/api/payouts/layouts/${layout.id}`, { response: { match: form.match,
      columns: Object.fromEntries(RESPONSE_COLS.map(([k]) => [k, form[k].trim()]).filter(([, v]) => v)), paid: words(form.paid), failed: words(form.failed) } }).then((x) => x.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['payout-layouts'] }); toast.success(`${layout.name}: response columns saved`); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not save the response columns')),
  })
  return (
    <Modal title={`Bank Response: ${layout.name}`} onClose={onClose} testid="payout-response-form">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <p className="text-xs text-slate-500">How the bank's answer to this layout's files reads. Each row is matched on the field below and the amount.</p>
        <div><label className="label" htmlFor="rf-match">Rows carry</label>
          <select id="rf-match" className="input" value={form.match} onChange={(e) => set('match', e.target.value)}>
            {MATCH.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div className="grid gap-3 sm:grid-cols-2">
          {RESPONSE_COLS.map(([k, l]) => (
            <div key={k}><label className="label" htmlFor={`rf-${k}`}>{l}</label>
              <input id={`rf-${k}`} className="input" maxLength={60} value={form[k]} onChange={(e) => set(k, e.target.value)} placeholder="The header in the bank's file" /></div>
          ))}
        </div>
        <div><label className="label" htmlFor="rf-paid">Words that mean paid</label>
          <input id="rf-paid" className="input" value={form.paid} onChange={(e) => set('paid', e.target.value)} placeholder="paid, success, credited" /></div>
        <div><label className="label" htmlFor="rf-failed">Words that mean failed</label>
          <input id="rf-failed" className="input" value={form.failed} onChange={(e) => set('failed', e.target.value)} placeholder="failed, rejected, returned" /></div>
        <FormError text={err} testid="payout-response-form-error" />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="payout-response-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

const SEPARATORS = [[',', 'Comma (,)'], ['|', 'Pipe (|)'], [';', 'Semicolon (;)'], ['\t', 'Tab'], ['^', 'Caret (^)'], ['~', 'Tilde (~)']]
const CODES = [['same_bank', 'Same bank'], ['neft', 'NEFT'], ['rtgs', 'RTGS'], ['imps', 'IMPS']]
const GULF_CODES = [['same_bank', 'Same bank'], ['local', 'Other local bank']]
const copyOf = (l) => ({
  name: `${l.name} (our copy)`.slice(0, 80), columns: (l.columns || []).map((c) => ({ field: c.field, header: c.header || '', fixed: c.fixed || '', ...(c.pad ? { pad: c.pad } : {}) })),
  separator: l.separator || ',', header_row: !!l.header_row, total_row: !!l.total_row, date_format: l.date_format || '%d/%m/%Y',
  file_type: l.file_type || 'csv', codes: { same_bank: '', neft: '', rtgs: '', imps: '', ...(l.codes || {}) }, note: l.note || '',
})

function LayoutForm({ data, onClose }) {
  const qc = useQueryClient()
  const [from, setFrom] = useState(String(data.layouts[0]?.id || ''))
  const [form, setForm] = useState(() => copyOf(data.layouts[0] || {}))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrs({ fields: {}, text: '' }) }
  const setCol = (i, patch) => set('columns', form.columns.map((c, j) => (j === i ? { ...c, ...patch } : c)))
  const move = (i, d) => { const c = [...form.columns]; [c[i], c[i + d]] = [c[i + d], c[i]]; set('columns', c) }
  const pick = (id) => { setFrom(id); const l = data.layouts.find((x) => String(x.id) === id); if (l) { setForm(copyOf(l)); setErrs({ fields: {}, text: '' }) } }
  const create = useMutation({
    mutationFn: () => api.post('/api/payouts/layouts', {
      ...form, note: form.note.trim() || null,
      columns: form.columns.map((c) => ({ field: c.field, header: c.header.trim(), ...(c.field === 'fixed' ? { fixed: c.fixed } : {}), ...(c.pad ? { pad: c.pad } : {}) })),
    }).then((r) => r.data),
    onSuccess: (l) => { qc.invalidateQueries({ queryKey: ['payout-layouts'] }); toast.success(`Added ${l.name}`); onClose() },
    onError: (e) => {
      const s = splitErrors(e, (k) => ['name', 'separator', 'date_format', 'file_type'].includes(k) || k.startsWith('columns'), 'Could not save the layout')
      setErrs({ fields: s.fields, text: s.text })
      focusFirstError()
    },
  })
  const fe = errs.fields
  const colErr = (i) => fe[`columns.${i}.field`] || fe[`columns.${i}`]
  const busy = create.isPending
  const fields = Object.entries(data.fields || {})
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-4" noValidate aria-label="New layout" data-testid="payout-layout-form"
      onSubmit={(e) => {
        e.preventDefault()
        // services/bank_files.py: a name of 2+ characters, 1 to 60 columns
        const f = checkForm(form, { name: { required: true, label: 'Name', min: 2, max: 80, plain: true }, note: { max: 300 } })
        if (!form.columns.length) f.columns = 'Between 1 and 60 columns'
        setErrs({ fields: f, text: '' })
        if (Object.keys(f).length) { focusFirstError(); return }
        create.mutate()
      }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="pl-from">Start from</label>
          <select id="pl-from" className="input" value={from} onChange={(e) => pick(e.target.value)} disabled={busy}>
            {data.layouts.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        </div>
        <div>
          <label className="label label-req" htmlFor="pl-name">Name</label>
          <input id="pl-name" className="input" maxLength={80} value={form.name} onChange={(e) => set('name', e.target.value)} disabled={busy} {...errProps('pl-name', fe.name)} />
          <FieldMsg id="pl-name-error" text={fe.name} />
        </div>
      </div>

      <div>
        <p className="label">Columns (in file order)</p>
        <div className="space-y-1.5" role="group" aria-label="Columns">
          {form.columns.map((c, i) => (
            <div key={i} className="flex flex-wrap items-start gap-2">
              <span className="w-6 pt-2 text-xs text-slate-400 text-end">{i + 1}</span>
              <div className="min-w-0 flex-1 sm:flex-none">
                <select className="input py-1.5 text-sm w-full sm:w-52" value={c.field} onChange={(e) => setCol(i, { field: e.target.value })} disabled={busy}
                  aria-label={`Column ${i + 1} field`} {...errProps(`pl-col-${i}`, colErr(i))}>
                  {fields.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
                <FieldMsg id={`pl-col-${i}-error`} text={colErr(i)} />
              </div>
              <input className="input py-1.5 text-sm flex-1 min-w-0 sm:min-w-[10rem]" maxLength={60} value={c.header} placeholder="Header text" disabled={busy}
                aria-label={`Column ${i + 1} header`} onChange={(e) => setCol(i, { header: e.target.value })} />
              {c.field === 'fixed' && (
                <input className="input py-1.5 text-sm w-full sm:w-40" maxLength={60} value={c.fixed} placeholder="Fixed text" disabled={busy}
                  aria-label={`Column ${i + 1} fixed text`} onChange={(e) => setCol(i, { fixed: e.target.value })} />
              )}
              <span className="flex gap-1">
                <button type="button" className="btn-secondary text-xs px-2" disabled={busy || i === 0} onClick={() => move(i, -1)} aria-label={`Move column ${i + 1} up`}><ArrowUp size={13} /></button>
                <button type="button" className="btn-secondary text-xs px-2" disabled={busy || i === form.columns.length - 1} onClick={() => move(i, 1)} aria-label={`Move column ${i + 1} down`}><ArrowDown size={13} /></button>
                <button type="button" className="btn-secondary text-xs px-2" disabled={busy} onClick={() => set('columns', form.columns.filter((_, j) => j !== i))} aria-label={`Remove column ${i + 1}`}><Trash2 size={13} /></button>
              </span>
            </div>
          ))}
        </div>
        <button type="button" className="mt-2 text-sm text-brand-700 hover:underline inline-flex items-center gap-1" disabled={busy || form.columns.length >= 60}
          onClick={() => set('columns', [...form.columns, { field: 'blank', header: '', fixed: '' }])}><Plus size={13} aria-hidden="true" /> Add Column</button>
        <FieldMsg id="pl-columns-error" text={fe.columns} />
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className="label" htmlFor="pl-sep">Separator</label>
          <select id="pl-sep" className="input" value={form.separator} onChange={(e) => set('separator', e.target.value)} disabled={busy} {...errProps('pl-sep', fe.separator)}>
            {SEPARATORS.map(([k, l]) => <option key={l} value={k}>{l}</option>)}
          </select>
          <FieldMsg id="pl-sep-error" text={fe.separator} />
        </div>
        <div>
          <label className="label" htmlFor="pl-date">Date format</label>
          <input id="pl-date" className="input font-mono" maxLength={20} value={form.date_format} onChange={(e) => set('date_format', e.target.value)} disabled={busy}
            aria-invalid={fe.date_format ? true : undefined} aria-describedby={fe.date_format ? 'pl-date-error' : 'pl-date-hint'} />
          {fe.date_format ? <FieldMsg id="pl-date-error" text={fe.date_format} /> : <p id="pl-date-hint" className="text-xs text-slate-400 mt-1">e.g. %d/%m/%Y = 31/01/2026</p>}
        </div>
        <div>
          <label className="label" htmlFor="pl-type">File type</label>
          <select id="pl-type" className="input" value={form.file_type} onChange={(e) => set('file_type', e.target.value)} disabled={busy} {...errProps('pl-type', fe.file_type)}>
            {['csv', 'txt', 'xlsx'].map((k) => <option key={k} value={k}>{k.toUpperCase()}</option>)}
          </select>
          <FieldMsg id="pl-type-error" text={fe.file_type} />
        </div>
      </div>
      <div className="flex flex-wrap gap-4 text-sm">
        <label className="flex items-center gap-2" htmlFor="pl-header"><input id="pl-header" type="checkbox" checked={form.header_row} onChange={(e) => set('header_row', e.target.checked)} disabled={busy} /> Header row</label>
        <label className="flex items-center gap-2" htmlFor="pl-total"><input id="pl-total" type="checkbox" checked={form.total_row} onChange={(e) => set('total_row', e.target.checked)} disabled={busy} /> Total row</label>
      </div>
      <fieldset>
        <legend className="label">Payment type codes</legend>
        <div className="grid gap-3 grid-cols-2 sm:grid-cols-4">
          {(form.codes?.region === 'gulf' ? GULF_CODES : CODES).map(([k, l]) => (
            <div key={k}>
              <label className="text-xs text-slate-500" htmlFor={`pl-code-${k}`}>{l}</label>
              <input id={`pl-code-${k}`} className="input py-1.5" maxLength={10} value={form.codes[k] || ''} disabled={busy}
                onChange={(e) => set('codes', { ...form.codes, [k]: e.target.value })} />
            </div>
          ))}
        </div>
      </fieldset>
      <div>
        <label className="label" htmlFor="pl-note">Note <span className="font-normal text-slate-400">(optional)</span></label>
        <input id="pl-note" className="input" maxLength={300} value={form.note} onChange={(e) => set('note', e.target.value)} disabled={busy} {...errProps('pl-note', fe.note)} />
        <FieldMsg id="pl-note-error" text={fe.note} />
      </div>
      <FormError text={errs.text} testid="payout-layout-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="payout-layout-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save Layout'}
        </button>
      </div>
    </form>
  )
}
