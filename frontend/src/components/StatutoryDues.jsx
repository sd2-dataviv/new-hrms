/* Roadmap 26 B: statutory dues and challans (pay HR). Compliance → Dues & challans, and the dashboard card. */
import { Fragment, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, CalendarDays, Check, Download, FileSpreadsheet, Info, ListChecks, Loader2, Paperclip, Plus, Receipt,
  Save, ShieldCheck, Trash2, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { money } from '../services/money'
import { useAuth } from '../context/AuthContext'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { FormError, blobError, splitErrors } from './expenseCommon'
import { dateText, downloadFile } from './taxCommon'
import Tabs from './Tabs'
import { plural } from '../services/plural'

const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'long' }))
const SHORT = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'short' }))
const KINDS = [['pf', 'PF'], ['esi', 'ESI'], ['tds', 'TDS on salary'], ['tds_ns', 'TDS on contractors / fees'], ['pt', 'Professional tax'], ['lwf', 'Labour welfare fund'],
  ['s01', 'S01 (Jamaica)']]
const KIND_LABEL = Object.fromEntries(KINDS)
const TDS_KINDS = ['tds', 'tds_ns']
const STATUSES = [['due', 'Due'], ['part', 'Part paid'], ['paid', 'Paid'], ['late', 'Paid late'], ['overdue', 'Overdue']]
const STATUS_LABEL = Object.fromEntries(STATUSES)
const STATUS_TONE = {
  overdue: 'bg-red-100 text-red-700', late: 'bg-amber-100 text-amber-800', part: 'bg-amber-100 text-amber-800',
  paid: 'bg-emerald-100 text-emerald-700', due: 'bg-slate-100 text-slate-600',
}
const REF_LABEL = { pf: 'TRRN', esi: 'Challan number' }
const QUARTERS = [[1, 'Q1 (Apr–Jun)'], [2, 'Q2 (Jul–Sep)'], [3, 'Q3 (Oct–Dec)'], [4, 'Q4 (Jan–Mar)']]
const RATES = [
  ['tds_interest_month', 'TDS interest (% a month or part)', '0.1'],
  ['tds_234e_day', 'TDS late statement fee (₹ a day)', '1'],
  ['pf_interest_year', 'PF interest (% a year)', '0.1'],
  ['pf_damages_year', 'PF damages (% a year)', '0.1'],
  ['esi_interest_year', 'ESI interest (% a year)', '0.1'],
]
const FILE_TYPES = /\.(pdf|jpe?g|png)$/i
const MAX_FILE = 5 * 1024 * 1024
const fieldMsg = (id, text) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
const pill = 'inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'

const pad = (n) => String(n).padStart(2, '0')
const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return { year: d.getFullYear(), month: d.getMonth() + 1 } }
const thisMonth = () => { const d = new Date(); return { year: d.getFullYear(), month: d.getMonth() + 1 } }
const inr = (n) => money(Number(n) || 0, 'INR')
// §79: a due in its company's currency (Jamaica's S01 is in JMD)
const curOf = (d) => d?.currency || (d?.kind === 's01' ? 'JMD' : 'INR')
const dueMoney = (d, n) => money(Number(n) || 0, curOf(d))
const monthOf = (d) => `${SHORT[d.month - 1]} ${d.year}`
const kindText = (d) => (d.kind_label && d.kind_label !== d.kind ? d.kind_label : KIND_LABEL[d.kind] || d.kind_label || d.kind)
const what = (d) => `${kindText(d)}${d.state ? ` · ${d.state}` : ''}`
const leftOf = (d) => d.short ?? Math.max(0, Math.round(((Number(d.amount) || 0) - (Number(d.paid) || 0)) * 100) / 100)
const refreshDues = (qc) => { qc.invalidateQueries({ queryKey: ['dues'] }); qc.invalidateQueries({ queryKey: ['due-soon'] }) }

export function DueStatusChip({ status, testid }) {
  return <span className={`${pill} ${STATUS_TONE[status] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{STATUS_LABEL[status] || status}</span>
}

function MonthYear({ value, onChange, id }) {
  return (
    <div className="flex gap-2">
      <select id={`${id}-month`} aria-label="Month" className="input w-36 py-1.5" value={value.month} onChange={(e) => onChange({ ...value, month: Number(e.target.value) })}>
        {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
      </select>
      <input id={`${id}-year`} aria-label="Year" type="number" min="2000" max="2100" className="input w-24 py-1.5" value={value.year}
        onChange={(e) => onChange({ ...value, year: Number(e.target.value) })} />
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the rates check (April / October) */

function RatesReviewBanner() {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const q = useQuery({ queryKey: ['dues', 'review'], queryFn: () => api.get('/api/compliance/rates-review').then((r) => r.data) })
  const confirm = useMutation({
    mutationFn: () => api.post('/api/compliance/rates-review', { note: note.trim() || null }).then((r) => r.data),
    onSuccess: () => { toast.success('Statutory rates confirmed as checked'); setNote(''); qc.invalidateQueries({ queryKey: ['dues', 'review'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not confirm the rates check')),
  })
  if (!q.data) return null
  if (!q.data.due) {
    const l = q.data.last
    return l ? <p className="text-xs text-slate-500" data-testid="rates-review-last">Statutory rates last checked on {dateText(l.at)}{l.by ? ` by ${l.by}` : ''}{l.note ? `: ${l.note}` : ''}</p> : null
  }
  return (
    <form className="card p-4 border-amber-200 bg-amber-50/60 space-y-2" data-testid="rates-review-banner" noValidate
      onSubmit={(e) => { e.preventDefault(); confirm.mutate() }}>
      <p className="flex items-start gap-2 text-sm text-amber-900">
        <ShieldCheck size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
        <span><strong>April/October: check the statutory rates</strong> — the PF and ESI limits, PT slabs, LWF, minimum wages and tax slabs. Then confirm here.</span>
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex-1 min-w-[12rem]">
          <label className="label" htmlFor="rr-note">Note (optional)</label>
          <input id="rr-note" className="input" maxLength={300} placeholder="e.g. PT slabs for Maharashtra updated" value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <button className="btn-primary" disabled={confirm.isPending}>
          {confirm.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Confirm Checked
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── adding a challan */

function ChallanForm({ due, onDone, onCancel }) {
  const qc = useQueryClient()
  const tds = TDS_KINDS.includes(due.kind)
  const [start] = useState(() => ({ amount: String(leftOf(due) || ''), paid_on: todayIso(), reference: '', bsr_code: '', serial: '', note: '' }))
  const [f, setF] = useState(start)
  const [file, setFile] = useState(null)
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setErrs((x) => ({ ...x, fields: { ...x.fields, [k]: undefined } })) }
  const dirty = !!file || JSON.stringify(f) !== JSON.stringify(start)
  const bsr = f.bsr_code.replace(/\D/g, '')
  const serial = f.serial.replace(/\D/g, '')
  const cin = tds && bsr.length === 7 && serial && serial.length <= 5 && /^\d{4}-\d{2}-\d{2}$/.test(f.paid_on)
    ? `${bsr}${f.paid_on.slice(8, 10)}${f.paid_on.slice(5, 7)}${f.paid_on.slice(0, 4)}${serial.padStart(5, '0')}` : ''
  const shown = tds ? ['amount', 'paid_on', 'bsr_code', 'serial', 'note', 'file'] : ['amount', 'paid_on', 'reference', 'note', 'file']
  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      const body = { amount: f.amount, paid_on: f.paid_on, note: f.note.trim(), ...(tds ? { bsr_code: bsr, serial } : { reference: f.reference.trim() }) }
      Object.entries(body).forEach(([k, v]) => { if (v !== '') fd.append(k, v) })
      if (file) fd.append('file', file)
      return api.post(`/api/compliance/dues/${due.id}/challans`, fd).then((r) => r.data)
    },
    onSuccess: (r) => { toast.success(`Challan added: ${what(r)} ${monthOf(r)}`); refreshDues(qc); onDone() },
    onError: (e) => { setErrs(splitErrors(e, shown, 'Could not add the challan')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    // The server's checks (statutory_dues.clean_challan)
    const fields = checkForm(f, { amount: { required: true, requiredText: 'The amount paid' }, paid_on: { required: true, requiredText: 'The day it was paid', notFuture: true }, note: { max: 300 } })
    if (!fields.amount && !(Number(f.amount) > 0)) fields.amount = 'More than 0'
    if (tds) {
      if (bsr.length !== 7) fields.bsr_code = "The bank's 7-digit BSR code (on the challan)"
      if (serial.length < 1 || serial.length > 5) fields.serial = 'The challan serial number (up to 5 digits)'
    } else if (!/^[A-Za-z0-9/-]{4,40}$/.test(f.reference.replace(/\s/g, ''))) {
      fields.reference = { pf: 'The TRRN on the PF challan', esi: 'The ESI challan number' }[due.kind] || 'The receipt number'
    }
    if (file && (!FILE_TYPES.test(file.name || '') || file.size > MAX_FILE)) fields.file = 'A PDF, JPG or PNG of at most 5 MB'
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    save.mutate()
  }
  const id = (k) => `ch-${due.id}-${k}`
  const err = (k) => fieldMsg(id(k), errs.fields[k])
  const aria = (k) => invalidProps(id(k), errs.fields[k])
  return (
    <form className="space-y-3 p-3 rounded-lg border border-slate-200 bg-slate-50/60" onSubmit={submit} noValidate data-testid={`challan-form-${due.id}`}>
      <p className="text-sm font-medium text-slate-800 [overflow-wrap:anywhere]">Add a Challan: {what(due)}, {monthOf(due)}</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tds ? (<>
          <div>
            <label className="label label-req" htmlFor={id('bsr_code')}>BSR code</label>
            <input id={id('bsr_code')} className="input" inputMode="numeric" maxLength={7} placeholder="7 digits" value={f.bsr_code} onChange={set('bsr_code')} {...aria('bsr_code')} />
            {err('bsr_code')}
          </div>
          <div>
            <label className="label label-req" htmlFor={id('serial')}>Challan serial</label>
            <input id={id('serial')} className="input" inputMode="numeric" maxLength={5} placeholder="Up to 5 digits" value={f.serial} onChange={set('serial')} {...aria('serial')} />
            {err('serial')}
          </div>
        </>) : (
          <div>
            <label className="label label-req" htmlFor={id('reference')}>{REF_LABEL[due.kind] || 'Receipt number'}</label>
            <input id={id('reference')} className="input" maxLength={40} value={f.reference} onChange={set('reference')} {...aria('reference')} />
            {err('reference')}
          </div>
        )}
        <div>
          <label className="label label-req" htmlFor={id('paid_on')}>Date paid</label>
          <input id={id('paid_on')} type="date" className="input" max={todayIso()} value={f.paid_on} onChange={set('paid_on')} {...aria('paid_on')} />
          {err('paid_on')}
        </div>
        <div>
          <label className="label label-req" htmlFor={id('amount')}>Amount ({curOf(due) === 'INR' ? '₹' : curOf(due)})</label>
          <input id={id('amount')} type="number" inputMode="decimal" step="0.01" min="0.01" className="input" value={f.amount} onChange={set('amount')} {...aria('amount')} />
          {err('amount')}
        </div>
      </div>
      {tds && (
        <p className="text-xs text-slate-600" data-testid={`challan-cin-${due.id}`}>
          {cin ? <>CIN: <span className="font-mono" dir="ltr">{cin}</span></> : 'CIN = BSR code + date (ddmmyyyy) + challan serial'}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor={id('note')}>Note (optional)</label>
          <input id={id('note')} className="input" maxLength={300} value={f.note} onChange={set('note')} {...aria('note')} />
          {err('note')}
        </div>
        <div>
          <label className="label" htmlFor={id('file')}>Challan or receipt (optional: PDF, JPG, PNG, 5 MB)</label>
          <input id={id('file')} type="file" accept=".pdf,.jpg,.jpeg,.png" className="block w-full text-sm" onChange={(e) => { setFile(e.target.files?.[0] || null); setErrs((x) => ({ ...x, fields: { ...x.fields, file: undefined } })) }} {...aria('file')} />
          {err('file')}
        </div>
      </div>
      <FormError text={errs.text} testid={`challan-error-${due.id}`} />
      <div className="flex flex-wrap gap-2">
        <button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save Challan'}</button>
        <button type="button" className="btn-secondary" onClick={() => { if (confirmDiscard(dirty)) onCancel() }}><X size={15} /> Cancel</button>
      </div>
    </form>
  )
}

function ChallanList({ due }) {
  const qc = useQueryClient()
  const [asking, setAsking] = useState(null)
  const remove = useMutation({
    mutationFn: (cid) => api.delete(`/api/compliance/dues/challans/${cid}`).then((r) => r.data),
    onSuccess: () => { toast.success('Challan removed'); setAsking(null); refreshDues(qc) },
    onError: (e) => toast.error(errorText(e, 'Could not remove the challan')),
  })
  const open = async (c) => {
    const err = await downloadFile(`/api/compliance/dues/challans/${c.id}/file`, undefined, c.file_name || 'challan', 'Could not open the file')
    if (err) toast.error(err)
  }
  if (!due.challans?.length) return <span className="text-xs text-slate-400">None yet</span>
  return (
    <ul className="space-y-1.5">
      {due.challans.map((c) => (
        <li key={c.id} className="text-xs text-slate-700" data-testid={`challan-${c.id}`}>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="font-mono break-all" dir="ltr">{c.reference}</span>
            <span>{dueMoney(due, c.amount)}</span>
            <span className="text-slate-500">{dateText(c.paid_on)}</span>
            {c.late && <span className={`${pill} bg-amber-100 text-amber-800`}>late</span>}
            {c.has_file && (
              <button type="button" className="inline-flex items-center gap-0.5 text-brand-700 underline" onClick={() => open(c)} aria-label={`Open the file of challan ${c.reference}`}>
                <Paperclip size={12} aria-hidden="true" /> {c.file_name || 'file'}
              </button>
            )}
            {asking === c.id ? (
              <span className="inline-flex items-center gap-1">
                <span className="text-red-700">Remove?</span>
                <button type="button" className="text-red-700 underline font-medium" disabled={remove.isPending} onClick={() => remove.mutate(c.id)}>
                  {remove.isPending ? <Loader2 size={12} className="animate-spin" /> : 'Yes'}
                </button>
                <button type="button" className="text-slate-600 underline" onClick={() => setAsking(null)}>No</button>
              </span>
            ) : (
              <button type="button" className="text-slate-400 hover:text-red-600" onClick={() => setAsking(c.id)} aria-label={`Remove challan ${c.reference}`}>
                <Trash2 size={13} />
              </button>
            )}
          </div>
          {(c.note || c.by) && <p className="text-slate-500">{[c.note, c.by && `by ${c.by}`].filter(Boolean).join(' · ')}</p>}
        </li>
      ))}
    </ul>
  )
}

/* ─────────────────────────────────────────────────────────────── the register */

function Register() {
  const [ym, setYm] = useState(lastMonth)
  const [kind, setKind] = useState('')
  const [status, setStatus] = useState('')
  const [adding, setAdding] = useState(null)
  const [busyPt, setBusyPt] = useState(false)
  const q = useQuery({
    queryKey: ['dues', 'register', ym.year, ym.month, kind, status],
    queryFn: () => api.get('/api/compliance/dues', { params: { year: ym.year, month: ym.month, kind: kind || undefined, status: status || undefined } }).then((r) => r.data),
    enabled: ym.year >= 2000 && ym.year <= 2100,
  })
  const ptSummary = async () => {
    setBusyPt(true)
    const err = await downloadFile('/api/compliance/pt-summary.xlsx', { year: ym.year, month: ym.month }, `PT_summary_${ym.year}_${pad(ym.month)}.xlsx`, 'Could not download the PT summary')
    setBusyPt(false)
    if (err) toast.error(err)
  }
  const rows = q.data || []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3" data-testid="dues-filters">
        <div><span className="label">Month</span><MonthYear id="dues" value={ym} onChange={(v) => { setYm(v); setAdding(null) }} /></div>
        <div>
          <label className="label" htmlFor="dues-kind">Kind</label>
          <select id="dues-kind" className="input py-1.5" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All</option>{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="dues-status">Status</label>
          <select id="dues-status" className="input py-1.5" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>{STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <button type="button" className="btn-secondary sm:ms-auto" onClick={ptSummary} disabled={busyPt}>
          {busyPt ? <Loader2 size={15} className="animate-spin" /> : <FileSpreadsheet size={15} />} PT Summary (Excel)
        </button>
      </div>
      <div data-testid="dues-register">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the dues" compact />
        ) : rows.length === 0 ? (
          <div className="card"><EmptyState icon={Receipt} testid="dues-empty" title="No Dues for This Month" text={`No dues for ${MONTHS[ym.month - 1]} ${ym.year}${kind || status ? ' with these filters' : ''}. They are worked out from the month's final payslips.`} /></div>
        ) : (
          <div className="card overflow-x-auto">
            <table className="w-full min-w-full text-sm sm:min-w-[980px]" data-testid="dues-table">
              <thead className="table-head">
                <tr>
                  {['Kind', 'Month', 'Amount', 'People', 'Due Date', 'Status', 'Paid'].map((h) => <th key={h} className="px-3 py-3 text-start font-medium">{h}</th>)}
                  <th className="px-3 py-3 text-start font-medium">
                    <span className="inline-flex items-center gap-1" title="An estimate of interest and damages: an advisor confirms">
                      Late cost <Info size={13} aria-hidden="true" />
                    </span>
                  </th>
                  <th className="px-3 py-3 text-start font-medium">Challans</th>
                  <th className="px-3 py-3"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((d) => {
                  const split = d.detail && (d.detail.employee != null || d.detail.employer != null)
                  return (
                    <Fragment key={d.id}>
                    <tr className="align-top" data-testid={`due-${d.id}`}>
                      <td className="px-3 py-3 font-medium text-slate-900">{kindText(d)}{d.state && <span className="block text-xs font-normal text-slate-500">{d.state}</span>}
                        {d.kind === 's01' && <Link to="/compliance?tab=files&view=jamaica" className="block text-xs font-normal text-brand-700 hover:underline" data-testid={`due-s01-open-${d.id}`}>Open the S01</Link>}</td>
                      <td className="px-3 py-3 whitespace-nowrap">{monthOf(d)}</td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        {dueMoney(d, d.amount)}
                        {split && <span className="block text-xs text-slate-500">Employee {dueMoney(d, d.detail.employee)} · Employer {dueMoney(d, d.detail.employer)}</span>}
                      </td>
                      <td className="px-3 py-3">{d.people}</td>
                      <td className="px-3 py-3 whitespace-nowrap">{dateText(d.due_date)}</td>
                      <td className="px-3 py-3"><DueStatusChip status={d.status} testid={`due-status-${d.id}`} /></td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        {dueMoney(d, d.paid)}
                        {d.status === 'part' && d.short != null && <span className="block text-xs text-amber-800">{dueMoney(d, d.short)} still to pay</span>}
                      </td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        {d.late_cost == null ? <span className="text-xs text-slate-400" title="Per state: not estimated">—</span>
                          : Number(d.late_cost) > 0 ? <span className="text-red-700" title="An estimate: an advisor confirms">~{dueMoney(d, d.late_cost)}</span>
                            : <span className="text-slate-400">None</span>}
                      </td>
                      <td className="px-3 py-3 min-w-[16rem]"><ChallanList due={d} /></td>
                      <td className="px-3 py-3 text-end">
                        {adding !== d.id && (
                          <button type="button" className="btn-secondary text-xs whitespace-nowrap" onClick={() => setAdding(d.id)} aria-label={`Add a challan for ${what(d)} ${monthOf(d)}`}>
                            <Plus size={13} /> Add Challan
                          </button>
                        )}
                      </td>
                    </tr>
                    {adding === d.id && (
                      <tr>
                        <td colSpan={10} className="px-3 pb-3"><ChallanForm due={d} onDone={() => setAdding(null)} onCancel={() => setAdding(null)} /></td>
                      </tr>
                    )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-2 text-xs text-slate-500">Pay and file on the government portals (EPFO, ESIC, TIN 2.0, the state PT / LWF sites; TAJ e-Services for Jamaica), then record the challan here. Late cost is an estimate — an advisor confirms.</p>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the calendar */

function Calendar() {
  const [ym, setYm] = useState(thisMonth)
  const q = useQuery({
    queryKey: ['dues', 'calendar', ym.year, ym.month],
    queryFn: () => api.get('/api/compliance/calendar', { params: { year: ym.year, month: ym.month } }).then((r) => r.data),
    enabled: ym.year >= 2000 && ym.year <= 2100,
  })
  const items = q.data ? [
    ...q.data.dues.map((d) => ({ key: `d${d.id}`, date: d.due_date, label: `${what(d)} for ${monthOf(d)}`, sub: Number(leftOf(d)) > 0 && !['paid', 'late'].includes(d.status) ? `${dueMoney(d, leftOf(d))} to pay` : dueMoney(d, d.amount), chip: <DueStatusChip status={d.status} /> })),
    ...q.data.returns.map((r, i) => ({ key: `r${i}`, date: r.due_date, label: r.label, sub: /Jamaica/.test(r.label) ? 'File on TAJ e-Services' : 'File on the TIN / TRACES portal', chip: <span className={`${pill} bg-sky-50 text-sky-700`}>{r.kind === 'certificate' ? 'Certificate' : 'Return'}</span> })),
    ...(q.data.licences || []).map((l) => ({ key: `l${l.agency_id}`, date: l.date, label: `${l.agency}: contract labour licence ends`, sub: l.licence_no ? `Licence ${l.licence_no}` : 'Renew it before this day', chip: <span className={`${pill} bg-amber-50 text-amber-700`}>Licence</span> })),
  ].sort((a, b) => a.date.localeCompare(b.date)) : []
  return (
    <div className="space-y-3" data-testid="dues-calendar">
      <div className="flex flex-wrap items-end gap-3"><div><span className="label">Month</span><MonthYear id="cal" value={ym} onChange={setYm} /></div></div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the calendar" compact />
      ) : items.length === 0 ? (
        <div className="card"><EmptyState icon={CalendarDays} compact title="Nothing Falls Due" text={`Nothing falls due in ${MONTHS[ym.month - 1]} ${ym.year}.`} /></div>
      ) : (
        <ul className="card divide-y divide-slate-100">
          {items.map((it) => (
            <li key={it.key} className="p-3 flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className="w-28 shrink-0 text-sm font-medium text-slate-900">{dateText(it.date)}</span>
              <span className="flex-1 min-w-[12rem] text-sm text-slate-800">{it.label}<span className="block text-xs text-slate-500">{it.sub}</span></span>
              {it.chip}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── cross-checks and the quarter */

const DEDUCTOR_KEYS = [
  'address1', 'address2', 'address3', 'address4', 'address5', 'state', 'pin', 'email', 'phone', 'deductor_type', 'gstin',
  'person_name', 'person_designation', 'person_pan', 'person_address1', 'person_state', 'person_pin', 'person_email', 'person_phone',
]
const MAXLEN = {
  address1: 25, address2: 25, address3: 25, address4: 25, address5: 25, person_address1: 25, person_designation: 20,
  person_name: 75, email: 75, person_email: 75, pin: 6, person_pin: 6, phone: 15, person_phone: 15, person_pan: 10, gstin: 15,
}
// The server's checks (form138.clean_deductor)
function deductorProblems(f) {
  const out = checkForm(f, Object.fromEntries(Object.entries(MAXLEN).map(([k, max]) => [k, { max }])))
  const v = (k) => String(f[k] || '').trim()
  for (const k of ['pin', 'person_pin']) if (!out[k] && v(k) && !/^[1-9]\d{5}$/.test(v(k))) out[k] = 'A 6-digit PIN code'
  for (const k of ['phone', 'person_phone']) if (!out[k] && v(k) && v(k).replace(/\D/g, '').length < 10) out[k] = '10 digits, without +91'
  for (const k of ['email', 'person_email']) if (!out[k] && v(k) && !/^[^@\s^]+@[^@\s^]+\.[^@\s^]+$/.test(v(k))) out[k] = 'An email address'
  if (!out.person_pan && v('person_pan') && !/^[A-Z]{5}\d{4}[A-Z]$/.test(v('person_pan').toUpperCase())) out.person_pan = 'A PAN such as ABCDE1234F'
  if (!out.gstin && v('gstin') && !/^\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]$/.test(v('gstin').toUpperCase())) out.gstin = 'A 15-character GSTIN'
  return out
}
const pickDeductor = (d) => Object.fromEntries(DEDUCTOR_KEYS.map((k) => [k, d?.[k] ?? (k === 'deductor_type' ? 'K' : '')]))

function DeductorForm({ view, onSaved }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => pickDeductor(view))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const save = useMutation({
    mutationFn: () => api.put('/api/compliance/tds-deductor', {
      entity_id: view.entity_id, ...Object.fromEntries(DEDUCTOR_KEYS.map((k) => [k, String(f[k] || '').trim() || null])),
    }).then((r) => r.data),
    onSuccess: (r) => {
      toast.success('TDS deductor details saved')
      setErrs({ fields: {}, text: '' })
      setF(pickDeductor(r))
      qc.setQueryData(['dues', 'deductor'], r)
      onSaved()
    },
    onError: (e) => { setErrs(splitErrors(e, DEDUCTOR_KEYS, 'Could not save the deductor details')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const fields = deductorProblems(f)
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    save.mutate()
  }
  const label = (k) => view.labels?.[k] || k.replace(/_/g, ' ')
  const field = (k) => {
    const id = `td-${k}`
    const err = errs.fields[k]
    const common = { id, className: 'input', value: f[k], onChange: (e) => { setF({ ...f, [k]: e.target.value }); setErrs((x) => ({ ...x, fields: { ...x.fields, [k]: undefined } })) }, ...invalidProps(id, err) }
    let input
    if (k === 'state' || k === 'person_state') {
      input = <select {...common}><option value="">Select…</option>{(view.states || []).map((s) => <option key={s} value={s}>{s}</option>)}</select>
    } else if (k === 'deductor_type') {
      input = <select {...common}>{Object.entries(view.types || { K: 'Company' }).map(([c, l]) => <option key={c} value={c}>{l}</option>)}</select>
    } else {
      const numeric = ['pin', 'person_pin', 'phone', 'person_phone'].includes(k)
      input = <input {...common} maxLength={MAXLEN[k]} inputMode={numeric ? 'numeric' : k.endsWith('email') ? 'email' : undefined} type={k.endsWith('email') ? 'email' : 'text'} />
    }
    return (
      <div key={k} className="min-w-0">
        <label className="label" htmlFor={id}>{label(k)}</label>
        {input}
        {fieldMsg(id, err)}
      </div>
    )
  }
  const company = DEDUCTOR_KEYS.filter((k) => !k.startsWith('person_'))
  const person = DEDUCTOR_KEYS.filter((k) => k.startsWith('person_'))
  return (
    <form className="space-y-3" onSubmit={submit} noValidate data-testid="deductor-form">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">The company</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{company.map(field)}</div>
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">The person responsible for deducting TDS</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{person.map(field)}</div>
      <FormError text={errs.text} />
      <button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save Deductor Details'}</button>
    </form>
  )
}

function DeductorCard({ openSignal, notice, onSaved }) {
  const ref = useRef(null)
  const [open, setOpen] = useState(false)
  const q = useQuery({
    queryKey: ['dues', 'deductor'],
    queryFn: () => api.get('/api/compliance/tds-deductor').then((r) => r.data),
    retry: (n, e) => e?.response?.status !== 409 && n < 2,
  })
  useEffect(() => {
    if (!openSignal) return
    setOpen(true)
    ref.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }, [openSignal])
  const d = q.data
  return (
    <section ref={ref} className="card p-4 space-y-3" aria-labelledby="deductor-title" data-testid="deductor-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="deductor-title" className="font-semibold text-slate-800 flex items-center gap-2"><ShieldCheck size={16} className="text-brand-600" aria-hidden="true" /> TDS Deductor Details</h3>
        {d && (
          <button type="button" className="btn-secondary text-sm" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? <><X size={14} /> Close</> : 'Edit Details'}
          </button>
        )}
      </div>
      <p className="text-xs text-slate-500">Needed for the Form 138 file. TAN, PAN and name come from Organisation → company registration.</p>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        q.error?.response?.status === 409 ? <FormError text={errorText(q.error)} />
          : <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the deductor details" compact />
      ) : d && (<>
        <dl className="grid gap-2 sm:grid-cols-3 text-sm">
          {[['TAN', d.tan], ['PAN', d.pan], ['Name', d.name]].map(([k, v]) => (
            <div key={k} className="min-w-0"><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium text-slate-900 [overflow-wrap:anywhere]">{v || <span className="text-amber-700">Not set</span>}</dd></div>
          ))}
        </dl>
        {notice && <FormError text={notice} testid="deductor-notice" />}
        {!notice && d.missing?.length > 0 && (
          <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2" data-testid="deductor-missing">
            Still to fill in: {d.missing.join(', ')}
          </p>
        )}
        {open && <DeductorForm key={d.entity_id} view={d} onSaved={onSaved} />}
      </>)}
    </section>
  )
}

function NsChecks({ c }) {
  const off = Math.abs(Number(c.difference) || 0) > 0.5
  const issues = c.issues || []
  return (
    <div className="text-xs text-slate-600" data-testid="form140-checks">
      <p className={off ? 'text-red-700' : ''}>
        Contractors and fees: TDS deducted {inr(c.tds_deducted)} · deposited {inr(c.tds_deposited)} · difference <strong>{inr(c.difference)}</strong>
      </p>
      {issues.length > 0 && (
        <ul className="mt-0.5 space-y-0.5">
          {issues.map((it, i) => (
            <li key={`${it.kind}-${it.bill_id ?? i}`} className="flex items-start gap-1"><AlertTriangle size={12} className="mt-0.5 shrink-0 text-amber-600" aria-hidden="true" /> {it.text}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function quarterOf({ year, month }) {
  return month >= 4 ? { fy: year, quarter: Math.floor((month - 4) / 3) + 1 } : { fy: year - 1, quarter: 4 }
}

async function saveFile(path, params, fallbackName) {
  const r = await api.get(path, { params, responseType: 'blob' })
  const href = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = href
  a.download = (r.headers?.['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 30_000)
}

function Quarter() {
  const [sel, setSel] = useState(() => quarterOf(lastMonth()))
  const [need, setNeed] = useState(null)
  const [note, setNote] = useState('')
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState('')
  const [fileErr, setFileErr] = useState({ text: '', token: '' })
  const [err140, setErr140] = useState('')
  const [deductorNotice, setDeductorNotice] = useState('')
  const [openSignal, setOpenSignal] = useState(0)
  const q = useQuery({
    queryKey: ['dues', 'quarter', sel.fy, sel.quarter],
    queryFn: () => api.get('/api/compliance/tds-return', { params: { fy_start: sel.fy, quarter: sel.quarter } }).then((r) => r.data),
  })
  const ns = useQuery({
    queryKey: ['dues', 'quarter-ns', sel.fy, sel.quarter],
    queryFn: () => api.get('/api/compliance/cross-checks-ns', { params: { fy_start: sel.fy, quarter: sel.quarter } }).then((r) => r.data),
  })
  const pick = (v) => { setSel(v); setNeed(null); setNote(''); setFileErr({ text: '', token: '' }); setErr140('') }
  const download = async (kind, withNote) => {
    setBusy(kind)
    setFileErr({ text: '', token: '' })
    setErr140('')
    const params = { fy_start: sel.fy, quarter: sel.quarter, note: withNote || undefined }
    const previous = { previous_token: token.trim() || undefined }
    try {
      if (kind === 'txt') await saveFile('/api/compliance/form138.txt', { ...params, ...previous }, `Form138_Q${sel.quarter}.txt`)
      else if (kind === 'txt140') await saveFile('/api/compliance/form140.txt', { ...params, ...previous }, `Form140_Q${sel.quarter}.txt`)
      else if (kind === 'cleartax') await saveFile('/api/compliance/cleartax-24q.xlsx', params, `ClearTax_24Q_Q${sel.quarter}.xlsx`)
      else await saveFile('/api/compliance/tds-return.xlsx', params, `Salary_TDS_Q${sel.quarter}.xlsx`)
      setNeed(null)
    } catch (e) {
      const text = await blobError(e, kind === 'txt' ? 'Could not make the Form 138 file' : kind === 'txt140' ? 'Could not make the Form 140 file' : 'Could not download the quarter data')
      const status = e?.response?.status
      const tokenErr = status === 422 ? fieldErrors(e).previous_token : ''
      if (status === 409 && /^TDS deducted/.test(text)) setNeed({ kind, text })
      else if (status === 409 && /deductor details/i.test(text)) { setNeed(null); setDeductorNotice(text); setOpenSignal((n) => n + 1) }
      else if (tokenErr) { setNeed(null); setFileErr({ text: '', token: tokenErr }) }
      else if (kind === 'txt140') { setNeed(null); setErr140(text) }
      else { setNeed(null); setFileErr({ text, token: '' }) }
    } finally { setBusy('') }
  }
  const years = Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - 4 + i)
  const c = q.data?.checks
  const off = c && Math.abs(Number(c.difference) || 0) > 0.5
  const spin = (k) => (busy === k ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />)
  return (
    <div className="space-y-3" data-testid="dues-quarter">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="dq-fy">Financial year</label>
          <select id="dq-fy" className="input py-1.5" value={sel.fy} onChange={(e) => pick({ ...sel, fy: Number(e.target.value) })}>
            {years.map((y) => <option key={y} value={y}>{y}-{String(y + 1).slice(-2)}</option>)}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="dq-q">Quarter</label>
          <select id="dq-q" className="input py-1.5" value={sel.quarter} onChange={(e) => pick({ ...sel, quarter: Number(e.target.value) })}>
            {QUARTERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <div className="w-full sm:w-auto sm:min-w-[15rem]">
          <label className="label" htmlFor="dq-token">Token number of the previous regular statement (15 digits)</label>
          <input id="dq-token" className="input py-1.5" inputMode="numeric" maxLength={15} placeholder="Optional" value={token}
            onChange={(e) => setToken(e.target.value.replace(/\D/g, ''))} {...invalidProps('dq-token', fileErr.token)} />
          {fieldMsg('dq-token', fileErr.token)}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary" onClick={() => download('txt', '')} disabled={!!busy}>
          {spin('txt')} Download Form 138 File (FVU-ready, Q1–Q3)
        </button>
        <button type="button" className="btn-secondary" onClick={() => download('xlsx', '')} disabled={!!busy}>
          {spin('xlsx')} Download Quarter Data (Excel)
        </button>
        <button type="button" className="btn-secondary" onClick={() => download('cleartax', '')} disabled={!!busy} data-testid="cleartax-24q">
          {spin('cleartax')} ClearTax TDS Import (24Q, Excel)
        </button>
      </div>
      <FormError text={fileErr.text} testid="form138-error" />
      <p className="text-xs text-slate-600 flex items-start gap-1.5" data-testid="form138-note">
        <Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
        <span>Form 138 (earlier 24Q) from tax year 2026-27, in Protean's file format v1.1 (Q1–Q3). Validate the file with Protean's FVU, then upload it on the e-filing / TRACES portal. Q4: Protean's format is not out yet — use the Excel data in its RPU.</span>
      </p>
      <p className="text-xs text-slate-600 flex items-start gap-1.5" data-testid="cleartax-note">
        <Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
        <span>ClearTax has no API: the ClearTax file has the deductor, challans and deductees with the official Form 138 (24Q) fields, as ClearTax's own template is not public. Map the columns on ClearTax's import screen and check the first import.</span>
      </p>
      <div className="space-y-1.5" data-testid="form140">
        <button type="button" className="btn-secondary" onClick={() => download('txt140', '')} disabled={!!busy} data-testid="form140-download">
          {spin('txt140')} Download Form 140 File (contractors and fees, FVU-ready)
        </button>
        {ns.data && <NsChecks c={ns.data} />}
        <FormError text={err140} testid="form140-error" />
        <p className="text-xs text-slate-600 flex items-start gap-1.5" data-testid="form140-note">
          <Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Form 140 (earlier 26Q) from tax year 2026-27, Protean format v1.1.</span>
        </p>
      </div>
      {need && (
        <form className="card p-4 border-amber-200 bg-amber-50/60 space-y-2" data-testid="tds-note-box" noValidate
          onSubmit={(e) => { e.preventDefault(); if (note.trim().length >= 5) download(need.kind, note.trim()) }}>
          <FormError text={need.text} />
          <label className="label" htmlFor="dq-note">Why are they different?</label>
          <textarea id="dq-note" className="input" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="e.g. the March challan is paid in April" aria-describedby="dq-note-hint" />
          <p id="dq-note-hint" className="text-xs text-slate-500">At least 5 characters. The note is kept with the download in the audit log.</p>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={!!busy || note.trim().length < 5}>{spin(need.kind)} Download with This Note</button>
            <button type="button" className="btn-secondary" onClick={() => setNeed(null)}><X size={15} /> Cancel</button>
          </div>
        </form>
      )}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the cross-checks" compact />
      ) : c && (<>
        <div className="grid gap-3 sm:grid-cols-3" data-testid="tds-totals">
          <div className="card p-4"><p className="text-xs text-slate-500">TDS deducted (payslips)</p><p className="text-lg font-semibold">{inr(c.tds_deducted)}</p></div>
          <div className="card p-4"><p className="text-xs text-slate-500">TDS deposited (challans)</p><p className="text-lg font-semibold">{inr(c.tds_deposited)}</p></div>
          <div className={`card p-4 ${off ? 'border-red-200 bg-red-50/60' : ''}`}>
            <p className="text-xs text-slate-500">Difference</p>
            <p className={`text-lg font-semibold ${off ? 'text-red-700' : 'text-emerald-700'}`} data-testid="tds-difference">{inr(c.difference)}</p>
          </div>
        </div>
        <div className="card p-4 space-y-2" data-testid="cross-check-issues">
          <h3 className="font-semibold text-slate-800 flex items-center gap-2"><ListChecks size={16} className="text-brand-600" aria-hidden="true" /> Cross-checks: FY {c.fy} Q{c.quarter}</h3>
          {c.issues.length === 0 ? <p className="text-sm text-emerald-700 flex items-center gap-1"><Check size={14} /> Nothing to fix.</p> : (
            <ul className="space-y-1 text-sm text-slate-700">
              {c.issues.map((it, i) => (
                <li key={i} className="flex items-start gap-1.5">
                  <AlertTriangle size={14} className={`mt-0.5 shrink-0 ${['overdue', 'pan'].includes(it.kind) ? 'text-red-500' : 'text-amber-600'}`} aria-hidden="true" />
                  <span>{it.name ? <><Link to={`/employees/${it.employee_id}`} className="font-medium hover:underline">{it.name}</Link>: </> : ''}{it.text}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[560px]" data-testid="tds-challans">
            <thead className="table-head"><tr>{['Month', 'CIN', 'Date Paid', 'Amount'].map((h) => <th key={h} className="px-3 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.challans.length === 0 ? <tr><td colSpan={4}><EmptyState icon={Receipt} compact title="No TDS Challans" text="No TDS challans in this quarter. Record them on the Register." /></td></tr>
                : q.data.challans.map((x, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2">{x.month}</td><td className="px-3 py-2 font-mono whitespace-nowrap" dir="ltr">{x.cin}</td>
                    <td className="px-3 py-2">{dateText(x.paid_on)}</td><td className="px-3 py-2">{inr(x.amount)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          <p className="px-3 py-2 text-xs text-slate-500 border-t border-slate-100">{plural(q.data.people.length, 'payslip line')} with TDS {inr(q.data.tds_people)} · challans {inr(q.data.tds_challans)}</p>
        </div>
      </>)}
      <DeductorCard openSignal={openSignal} notice={deductorNotice} onSaved={() => setDeductorNotice('')} />
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── late-cost rates */

function RatesForm({ initial }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => Object.fromEntries(RATES.map(([k]) => [k, initial?.[k] ?? ''])))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const MAX = { tds_interest_month: 10, tds_234e_day: 10000, pf_interest_year: 100, pf_damages_year: 100, esi_interest_year: 100 }
  const submit = (e) => {
    e.preventDefault()
    const fields = checkForm(f, Object.fromEntries(RATES.map(([k]) => [k, { minNum: 0, maxNum: MAX[k] }])))
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.put('/api/compliance/dues/settings', Object.fromEntries(RATES.filter(([k]) => f[k] !== '').map(([k]) => [k, Number(f[k])]))).then((r) => r.data),
    onSuccess: (r) => { toast.success('Late-cost rates saved'); setErrs({ fields: {}, text: '' }); qc.setQueryData(['dues', 'settings'], r); qc.invalidateQueries({ queryKey: ['dues', 'register'] }) },
    onError: (e) => { setErrs(splitErrors(e, RATES.map(([k]) => k), 'Could not save the rates')); focusFirstError() },
  })
  return (
    <form className="card p-4 space-y-3" data-testid="dues-rates" onSubmit={submit} noValidate>
      <p className="text-sm text-slate-600 flex items-start gap-1.5"><Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> Estimates only — confirm with your advisor.</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {RATES.map(([k, label, step]) => (
          <div key={k}>
            <label className="label" htmlFor={`dr-${k}`}>{label}</label>
            <input id={`dr-${k}`} type="number" inputMode="decimal" min="0" max={MAX[k]} step={step} className="input" value={f[k]}
              onChange={(e) => { setF({ ...f, [k]: e.target.value }); setErrs((x) => ({ ...x, fields: { ...x.fields, [k]: undefined } })) }}
              {...invalidProps(`dr-${k}`, errs.fields[k])} />
            {fieldMsg(`dr-${k}`, errs.fields[k])}
          </div>
        ))}
      </div>
      <FormError text={errs.text} />
      <button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save Rates'}</button>
    </form>
  )
}

function Rates() {
  const q = useQuery({ queryKey: ['dues', 'settings'], queryFn: () => api.get('/api/compliance/dues/settings').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the rates" compact />
  return <RatesForm initial={q.data} />
}

/* ─────────────────────────────────────────────────────────────── the tab */

const VIEWS = [['register', 'Register', Receipt], ['calendar', 'Calendar', CalendarDays], ['quarter', 'Cross-checks & Quarter', ListChecks], ['rates', 'Late-cost Rates', Info]]

export default function StatutoryDues() {
  const [view, setView] = useState('register')
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">PF, ESI, TDS on salary, professional tax and labour welfare fund, worked out from each month's final payslips. Pay and file on the government portals; record the challans here to track what is paid and what is late.</p>
      <RatesReviewBanner />
      <Tabs label="Dues Views" value={view} onChange={setView}
        tabs={VIEWS.map(([k, label, Icon]) => ({ id: k, label, icon: Icon, testid: `dues-view-${k}` }))} />
      {view === 'register' && <Register />}
      {view === 'calendar' && <Calendar />}
      {view === 'quarter' && <Quarter />}
      {view === 'rates' && <Rates />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── dashboard card */

export function DueSoonCard() {
  const { can } = useAuth()
  const allowed = can('payroll.compute')
  const q = useQuery({
    queryKey: ['due-soon', 7],
    queryFn: () => api.get('/api/compliance/due-soon', { params: { days: 7 } }).then((r) => r.data),
    enabled: allowed,
    retry: (n, e) => e?.response?.status !== 403 && n < 2,
  })
  if (!allowed || q.isLoading || q.isError) return null
  const items = q.data || []
  if (!items.length) return null
  return (
    <section className="card p-4 space-y-3" aria-labelledby="due-soon-title" data-testid="due-soon-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="due-soon-title" className="section-title mb-0 flex items-center gap-2">
          <Receipt size={16} className="text-brand-600" aria-hidden="true" /> Due This Week
        </h2>
        <Link to="/compliance?tab=dues" className="inline-flex items-center min-h-11 sm:min-h-0 text-sm font-medium text-brand-700 hover:underline" data-testid="due-soon-all">Open Dues</Link>
      </div>
      <ul className="divide-y divide-slate-100">
        {items.slice(0, 6).map((d) => (
          <li key={d.id} className="py-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1" data-testid={`due-soon-${d.id}`}>
            <span className="text-sm text-slate-900 min-w-0">{what(d)} <span className="text-slate-500">· {monthOf(d)}</span></span>
            <span className="flex items-center gap-2 text-xs text-slate-600">
              <span className="font-medium text-slate-900">{dueMoney(d, leftOf(d))}</span>
              <span>due {dateText(d.due_date)}</span>
              <DueStatusChip status={d.status} />
            </span>
          </li>
        ))}
      </ul>
      {items.length > 6 && <p className="text-xs text-slate-500">and {items.length - 6} more</p>}
    </section>
  )
}
