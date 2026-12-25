import { Fragment, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Loader2, Save, Check, X, Ban, Pencil, Paperclip, Upload, Send, FileText, Link2, Trash2, AlertTriangle, Wallet, Building2, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { FieldError, errProps } from './journeyCommon'
import { FormError, splitErrors } from './expenseCommon'
import EmptyState from './EmptyState'
import RevealField from './RevealField'
import { checkForm, checkField, focusFirstError, confirmDiscard } from '../services/validate'
import { dateText, downloadFile, taxYearText } from './taxCommon'
import { AgreementsFor } from './esignCommon'   // 28 R
import { useAuth } from '../context/AuthContext'
import Tabs from './Tabs'

/* Roadmap 28 H: contractors and freelancers (Payroll → Contractors): payees, bills with TDS, the ledger, rates, certificates. */

const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const inr = (n) => money(Number(n) || 0, 'INR')
const pct = (n) => `${Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 3 })} %`
const pad = (n) => String(n).padStart(2, '0')
const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }
const taxYearNow = () => { const d = new Date(); return d.getMonth() < 3 ? d.getFullYear() - 1 : d.getFullYear() }
const certFormOf = (y) => (Number(y) >= 2026 ? '131' : '16A')
const lastQuarter = () => {
  const d = new Date()
  const m = d.getMonth() + 1
  const fy = m >= 4 ? d.getFullYear() : d.getFullYear() - 1
  const q = m >= 4 ? Math.floor((m - 4) / 3) + 1 : 4
  return q === 1 ? { year: fy - 1, quarter: 4 } : { year: fy, quarter: q - 1 }
}
const monthText = (y, m) => new Date(y, m - 1, 15).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })

const CATEGORIES = [
  ['contractor', 'Contract work / labour supply'],
  ['professional', 'Fees for professional services'],
  ['technical', 'Fees for technical services'],
]
const CATEGORY = Object.fromEntries(CATEGORIES)
const PAYEE_TYPES = [['individual', 'Individual'], ['huf', 'HUF'], ['firm', 'Firm'], ['company', 'Company'], ['other', 'Other']]
const PAYEE_TYPE = { ...Object.fromEntries(PAYEE_TYPES), any: 'Any' }
const BILL = {
  draft: ['Draft', 'bg-slate-100 text-slate-700'], approved: ['Approved', 'bg-sky-50 text-sky-700'],
  paid: ['Paid', 'bg-emerald-100 text-emerald-800'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}
const BILL_TYPES = /\.(pdf|png|jpe?g)$/i
const MAX_BILL = 10 * 1024 * 1024
const LONG = { timeout: 15 * 60_000 }

// Income-tax Act 2025 section codes and the 1961 Act's sections they replace
const OLD_SECTION = { 1023: '194C', 1024: '194C', 1026: '194J', 1027: '194J' }

function Chip({ map, k, testid }) {
  const [label, tone] = map[k] || [k, 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{label}</span>
}

function TextField({ id, label, value, onChange, error, disabled, optional, wide, req, ...rest }) {
  return (
    <div className={wide ? 'sm:col-span-2' : undefined}>
      <label className={`label${req ? ' label-req' : ''}`} htmlFor={id}>{label}{optional && <span className="font-normal text-slate-400"> (optional)</span>}</label>
      <input id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled} {...errProps(id, error)} {...rest} />
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

function useDebounced(value, ms) {
  const key = JSON.stringify(value ?? null)
  const [v, setV] = useState(key)
  useEffect(() => { const t = setTimeout(() => setV(key), ms); return () => clearTimeout(t) }, [key, ms])
  return [JSON.parse(v), v === key]
}

const usePayees = (active = '') => useQuery({
  queryKey: ['payees', active],
  queryFn: () => api.get('/api/payees', { params: active === '' ? {} : { active } }).then((r) => r.data),
})
const refreshAll = (qc) => { for (const k of [['payees'], ['payee-bills'], ['payee-ledger']]) qc.invalidateQueries({ queryKey: k }) }

const VIEWS = [['bills', 'Bills'], ['payees', 'Payees'], ['ledger', 'Ledger'], ['rates', 'TDS Rates'], ['certs', 'Certificates']]
// "More than 0" / "0 or more" as the server's _money
const moneyProblem = (v, allowZero) => {
  if (v === '' || v == null) return ''
  const n = Number(v)
  if (!Number.isFinite(n)) return 'An amount'
  return n < 0 || (n === 0 && !allowZero) || n > 1_000_000_000 ? (allowZero ? '0 or more' : 'An amount more than 0') : ''
}

export default function Payees() {
  const [params, setParams] = useSearchParams()
  const v = params.get('view')
  const view = VIEWS.some(([k]) => k === v) ? v : 'bills'
  const go = (k) => setParams(k === 'bills' ? { tab: 'payees' } : { tab: 'payees', view: k })
  return (
    <div className="space-y-5" data-testid="payees">
      <Tabs label="Contractors and Freelancers" value={view} onChange={(k) => go(k)}
        tabs={VIEWS.map(([k, l]) => ({ id: k, label: l, testid: `payees-view-${k}` }))} />
      {view === 'bills' && <Bills onPay={() => setParams({ tab: 'payouts' })} />}
      {view === 'payees' && <PayeeList />}
      {view === 'ledger' && <Ledger />}
      {view === 'rates' && <Rates />}
      {view === 'certs' && <Certificates />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── bills */

function Bills({ onPay }) {
  const [status, setStatus] = useState('')
  const [editing, setEditing] = useState(null)
  const list = useQuery({
    queryKey: ['payee-bills', status],
    queryFn: () => api.get('/api/payees/bills', { params: status ? { status } : {} }).then((r) => r.data),
  })
  const payees = usePayees('')
  const byId = Object.fromEntries((payees.data || []).map((p) => [p.id, p]))
  return (
    <div className="space-y-5" data-testid="payee-bills-tab">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Bill status">
          {[['', 'All'], ...Object.entries(BILL).map(([k, [l]]) => [k, l])].map(([k, l]) => (
            <button key={k || 'all'} type="button" aria-pressed={status === k} onClick={() => setStatus(k)} data-testid={`payee-bills-status-${k || 'all'}`}
              className={`px-3 py-1 rounded-full text-xs font-medium border ${status === k ? 'bg-brand-50 border-brand-200 text-brand-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>{l}</button>
          ))}
        </div>
        <span className="flex-1" />
        <div className="text-end">
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={onPay} data-testid="payee-pay" aria-describedby="payee-pay-hint">
              <Wallet size={15} aria-hidden="true" /> Pay Approved Bills
            </button>
            {!editing && (
              <button type="button" className="btn-primary" onClick={() => setEditing({})} data-testid="payee-bill-new">
                <Plus size={15} aria-hidden="true" /> New Bill
              </button>
            )}
          </div>
          <p id="payee-pay-hint" className="mt-1 text-xs text-slate-500 max-w-sm ms-auto">Payments are made in a payment batch (bank file or RazorpayX), approved by a second person.</p>
        </div>
      </div>
      {editing && (
        payees.isError ? <LoadError compact error={payees.error} onRetry={payees.refetch} retrying={payees.isFetching} fallback="Could not load the payees" />
          : payees.isLoading ? <LoadingSpinner />
            : <BillForm key={editing.id || 'new'} bill={editing.id ? editing : null} payees={payees.data || []} onClose={() => setEditing(null)} />
      )}

      <div className="card overflow-x-auto">
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the bills" /></div>
        ) : !list.data?.length ? (
          <EmptyState icon={FileText} testid="payee-bills-empty" title="No Bills Yet" text={`No bills${status ? ' with this status' : ''} yet. Enter a contractor's or freelancer's bill with New Bill.`} />
        ) : (
          <table className="w-full min-w-full text-sm sm:min-w-[1080px]" data-testid="payee-bills">
            <thead className="table-head"><tr>
              {['Date', 'Payee', 'Number'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Amount', 'GST', 'TDS', 'Net'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              <th className={th}>Status</th>
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((b) => <BillRow key={b.id} b={b} payee={byId[b.payee_id]} onEdit={() => setEditing(b)} />)}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function BillRow({ b, payee, onEdit }) {
  const qc = useQueryClient()
  const fileRef = useRef(null)
  const [cancelling, setCancelling] = useState(false)
  const [reason, setReason] = useState('')
  const [cancelError, setCancelError] = useState('')
  const [opening, setOpening] = useState(false)
  const [overriding, setOverriding] = useState(false)
  const [why, setWhy] = useState('')
  const [whyError, setWhyError] = useState('')
  const cp = b.compliance
  const lacking = !!cp && cp.missing.length > 0 && !b.compliance_override
  const approve = useMutation({
    mutationFn: (reason) => api.post(`/api/payees/bills/${b.id}/approve`, reason ? { compliance_reason: reason } : undefined).then((r) => r.data),
    onSuccess: () => { setOverriding(false); setWhy(''); refreshAll(qc); toast.success(`Bill ${b.number} approved`) },
    onError: (e) => {
      const r = splitErrors(e, ['compliance_reason'], 'Could not approve the bill')
      if (overriding) setWhyError(r.fields.compliance_reason || r.toast)
      else toast.error(e?.response?.status === 403 ? errorText(e, 'Another person approves a bill') : r.toast)
    },
  })
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/payees/bills/${b.id}/cancel`, { reason: reason.trim() || null }).then((r) => r.data),
    onSuccess: () => { setCancelling(false); setReason(''); refreshAll(qc); toast.success(`Bill ${b.number} cancelled`) },
    onError: (e) => setCancelError(errorText(e, 'Could not cancel the bill')),
  })
  const upload = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file); return api.post(`/api/payees/bills/${b.id}/file`, fd).then((r) => r.data) },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['payee-bills'] }); toast.success('File attached') },
    onError: (e) => toast.error(errorText(e, 'Could not attach the file')),
  })
  const pickFile = (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    if (!BILL_TYPES.test(file.name || '') || file.size > MAX_BILL) { toast.error('A PDF, PNG or JPG of at most 10 MB'); return }   // the server's limit
    upload.mutate(file)
  }
  const open = async () => {
    setOpening(true)
    const err = await downloadFile(`/api/payees/bills/${b.id}/file`, undefined, b.file_name || `bill_${b.id}`, 'Could not open the file')
    setOpening(false)
    if (err) toast.error(err)
  }
  const w = b.tds_working || {}
  const ac = b.agency_check
  const busy = approve.isPending || cancel.isPending || upload.isPending
  const live = ['draft', 'approved'].includes(b.status)
  return (
    <>
      <tr data-testid={`payee-bill-${b.id}`}>
        <td className={`${td} whitespace-nowrap`}>{dateText(b.bill_date)}</td>
        <td className={td}>
          <span className="font-medium text-slate-900 [overflow-wrap:anywhere]">{b.payee}</span>
          {payee?.kind === 'agency' && <span className="ms-1 text-[11px] font-semibold rounded-full bg-violet-50 text-violet-700 px-1.5 py-0.5">Agency</span>}
          <span className="block text-xs text-slate-500">{CATEGORY[b.category] || b.category}{b.pan ? <> · <span className="font-mono" dir="ltr">{b.pan}</span></> : ' · no PAN'}</span>
        </td>
        <td className={td}>
          <span className="font-mono text-xs" dir="ltr">{b.number}</span>
          {b.has_file && (
            <button type="button" className="mt-0.5 flex items-center gap-1 text-xs text-brand-700 hover:underline break-all text-start" onClick={open} disabled={opening}
              aria-label={`Open the file of bill ${b.number}`} data-testid={`payee-bill-file-${b.id}`}>
              {opening ? <Loader2 size={12} className="animate-spin shrink-0" /> : <Paperclip size={12} className="shrink-0" aria-hidden="true" />} {b.file_name || 'file'}
            </button>
          )}
        </td>
        <td className={num}>{inr(b.amount)}</td>
        <td className={num}>{inr(b.gst)}</td>
        <td className={num} title={w.text || undefined}>
          {inr(b.tds)}<span className="block text-xs text-slate-500">({pct(b.tds_rate)})</span>
          {b.override_reason && <span className="block text-[11px] font-semibold text-amber-700">Set by hand</span>}
        </td>
        <td className={`${num} font-medium text-slate-900`}>{inr(b.net)}</td>
        <td className={td}>
          <Chip map={BILL} k={b.status} testid={`payee-bill-status-${b.id}`} />
          {b.paid_at && <span className="block text-xs text-slate-500">{dateText(b.paid_at)}{b.payment_ref ? <> · <span className="font-mono" dir="ltr">{b.payment_ref}</span></> : ''}</span>}
        </td>
        <td className={`${td} text-end whitespace-nowrap`}>
          {b.can_approve && (
            <button type="button" className="btn-primary text-xs me-1" disabled={busy || overriding} aria-label={`Approve bill ${b.number}`} data-testid={`payee-bill-approve-${b.id}`}
              onClick={() => { if (lacking) { setWhyError(''); setOverriding(true) } else approve.mutate() }} aria-expanded={lacking ? overriding : undefined}>
              {approve.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Approve</button>
          )}
          {b.status === 'draft' && (
            <button type="button" className="btn-secondary text-xs me-1" disabled={busy} onClick={onEdit} aria-label={`Edit bill ${b.number}`} data-testid={`payee-bill-edit-${b.id}`}>
              <Pencil size={13} /> Edit</button>
          )}
          {b.status !== 'cancelled' && (
            <>
              <input ref={fileRef} type="file" className="hidden" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" onChange={pickFile} tabIndex={-1} aria-hidden="true" />
              <button type="button" className="btn-secondary text-xs me-1" disabled={busy} onClick={() => fileRef.current?.click()} aria-label={`Attach a file to bill ${b.number}`}>
                {upload.isPending ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />} {b.has_file ? 'Replace File' : 'Attach File'}</button>
            </>
          )}
          {live && !cancelling && (
            <button type="button" className="btn-secondary text-xs text-red-700" disabled={busy} aria-expanded={cancelling}
              onClick={() => { setCancelError(''); setCancelling(true) }} aria-label={`Cancel bill ${b.number}`}><Ban size={13} /> Cancel</button>
          )}
        </td>
      </tr>
      {(w.text || ac || b.note || (cp && cp.missing.length > 0) || b.compliance_override) && (
        <tr className="!border-t-0">
          <td colSpan={9} className="px-3 pb-2 pt-0 text-xs text-slate-500 space-y-0.5">
            {w.text && <p className="break-words">TDS: {w.text}{w.section_code ? ` · section code ${w.section_code}${OLD_SECTION[w.section_code] ? ` (was ${OLD_SECTION[w.section_code]})` : ''}` : ''}</p>}
            {ac && (
              <p className={ac.flag ? 'text-red-700 font-medium' : ''} data-testid={`payee-bill-check-${b.id}`}>
                {ac.flag && <AlertTriangle size={12} className="inline me-1 -mt-0.5" aria-hidden="true" />}
                Our attendance ({monthText(ac.year, ac.month)}): {ac.expected != null
                  ? <>wages {inr(ac.wages)} + employer PF {inr(ac.employer_pf)} + ESI {inr(ac.employer_esi)}{ac.service_charge_pct ? ` + service charge ${ac.service_charge_pct} % ${inr(ac.service_charge)}` : ''} = {inr(ac.expected)}</>
                  : inr(ac.ours)} · difference {inr(ac.difference)}{ac.percent != null ? ` (${ac.percent} %)` : ''}
                {ac.expected != null && !ac.service_charge_pct && ac.flag && <span className="block font-normal text-slate-500">No service charge is set for this agency (Agencies → edit).</span>}
              </p>
            )}
            {cp && cp.missing.length > 0 && (
              <p className={b.compliance_override ? 'text-amber-800' : 'text-red-700 font-medium'} data-testid={`payee-bill-compliance-${b.id}`}>
                <AlertTriangle size={12} className="inline me-1 -mt-0.5" aria-hidden="true" />
                Compliance ({cp.label}): missing {cp.missing.join(', ')}. Check them under Contract Labour → Wages and Compliance → Challans.
              </p>
            )}
            {b.compliance_override && (
              <p className="text-amber-800" data-testid={`payee-bill-override-${b.id}`}>Approved anyway by {b.compliance_override.by_name}: {b.compliance_override.reason}</p>
            )}
            {b.note && <p className="break-words">{b.note}</p>}
          </td>
        </tr>
      )}
      {overriding && lacking && b.can_approve && (
        <tr>
          <td colSpan={9} className="px-3 pb-3">
            <form className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 space-y-2" aria-label={`Approve bill ${b.number} with compliance missing`} noValidate
              onSubmit={(e) => { e.preventDefault(); if (why.trim().length < 5) { setWhyError('Say why it is approved anyway (5 characters or more)'); return } setWhyError(''); approve.mutate(why.trim()) }}>
              <p className="text-sm text-amber-900">Compliance for {cp.label} is missing ({cp.missing.join(', ')}). Only the HR Head (Full HR) can approve this bill anyway; the reason is kept in the log.</p>
              <label className="label" htmlFor={`pb-why-${b.id}`}>Why approve it anyway?</label>
              <input id={`pb-why-${b.id}`} className="input" maxLength={300} value={why} disabled={approve.isPending} aria-invalid={whyError ? true : undefined}
                aria-describedby={whyError ? `pb-why-${b.id}-error` : undefined} onChange={(e) => { setWhy(e.target.value); setWhyError('') }} data-testid={`payee-bill-why-${b.id}`} />
              {whyError && <p id={`pb-why-${b.id}-error`} className="field-error" role="alert">{whyError}</p>}
              <div className="flex flex-wrap gap-2 justify-end">
                <button type="button" className="btn-secondary text-xs" onClick={() => setOverriding(false)} disabled={approve.isPending}>Back</button>
                <button type="submit" className="btn-primary text-xs" disabled={approve.isPending} data-testid={`payee-bill-approve-anyway-${b.id}`}>
                  {approve.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Approve Anyway</button>
              </div>
            </form>
          </td>
        </tr>
      )}
      {cancelling && live && (
        <tr>
          <td colSpan={9} className="px-3 pb-3">
            <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" aria-label={`Cancel bill ${b.number}`} noValidate
              onSubmit={(e) => { e.preventDefault(); setCancelError(''); cancel.mutate() }}>
              <label className="label" htmlFor={`pb-reason-${b.id}`}>Why cancel bill {b.number}? <span className="font-normal text-slate-400">(kept in the log)</span></label>
              <input id={`pb-reason-${b.id}`} className="input" maxLength={300} value={reason} disabled={cancel.isPending}
                onChange={(e) => { setReason(e.target.value); setCancelError('') }} />
              <FormError text={cancelError} testid={`payee-bill-cancel-error-${b.id}`} />
              <div className="flex flex-wrap gap-2 justify-end">
                <button type="button" className="btn-secondary text-xs" onClick={() => setCancelling(false)} disabled={cancel.isPending}>Keep It</button>
                <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 text-xs" disabled={cancel.isPending} data-testid={`payee-bill-cancel-yes-${b.id}`}>
                  {cancel.isPending ? <Loader2 size={13} className="animate-spin" /> : <Ban size={13} />} Yes, Cancel the Bill</button>
              </div>
            </form>
          </td>
        </tr>
      )}
    </>
  )
}

const BILL_FIELDS = ['payee_id', 'number', 'bill_date', 'category', 'amount', 'gst', 'tds_override', 'override_reason', 'department', 'note', 'check_month']

function BillForm({ bill, payees, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => (bill ? {
    payee_id: String(bill.payee_id), number: bill.number || '', bill_date: bill.bill_date || todayIso(), category: bill.category || '',
    amount: String(bill.amount ?? ''), gst: String(bill.gst ?? ''), byHand: !!bill.override_reason,
    tds_override: bill.override_reason ? String(bill.tds ?? '') : '', override_reason: bill.override_reason || '',
    department: bill.department || '', note: bill.note || '',
    check_month: bill.agency_check ? `${bill.agency_check.year}-${pad(bill.agency_check.month)}` : '',
  } : {
    payee_id: '', number: '', bill_date: todayIso(), category: '', amount: '', gst: '', byHand: false,
    tds_override: '', override_reason: '', department: '', note: '', check_month: '',
  }))
  const [f, setF] = useState(start)
  const dirty = JSON.stringify(f) !== JSON.stringify(start)
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const choices = payees.filter((p) => p.is_active || String(p.id) === f.payee_id)
  const payee = payees.find((p) => String(p.id) === f.payee_id)
  const cat = f.category || payee?.category || ''
  const pickPayee = (id) => {
    const p = payees.find((x) => String(x.id) === id)
    setF((x) => ({ ...x, payee_id: id, category: p?.category || x.category }))
    setErrs((x) => ({ fields: { ...x.fields, payee_id: undefined }, text: '' }))
  }
  const amount = Number(f.amount)
  const gst = Number(f.gst) || 0
  const ready = !!f.payee_id && amount > 0 && /^\d{4}-\d{2}-\d{2}$/.test(f.bill_date)
  const args = ready ? { payee_id: Number(f.payee_id), amount, bill_date: f.bill_date, category: cat || undefined, ...(bill ? { bill_id: bill.id } : {}) } : null
  const [asked, fresh] = useDebounced(args, 400)
  const preview = useQuery({
    queryKey: ['payee-tds-preview', asked],
    queryFn: () => api.get('/api/payees/tds-preview', { params: asked }).then((r) => r.data),
    enabled: !!asked, retry: false, staleTime: 30_000,
  })
  const p = fresh && args ? preview.data : null
  const handTds = f.byHand && f.tds_override !== '' ? Number(f.tds_override) || 0 : null
  const tds = handTds ?? p?.tds
  const showCheck = payee?.kind === 'agency' && cat === 'contractor'
  const save = useMutation({
    mutationFn: (body) => (bill ? api.put(`/api/payees/bills/${bill.id}`, body) : api.post('/api/payees/bills', body)).then((r) => r.data),
    onSuccess: (b) => {
      refreshAll(qc)
      toast.success(`${bill ? 'Saved' : 'Entered'} bill ${b.number}: TDS ${inr(b.tds)}, net ${inr(b.net)}`)
      onClose()
    },
    onError: (e) => { setErrs(splitErrors(e, BILL_FIELDS, 'Could not save the bill')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    // The server's checks (payee_tds.save_bill)
    const fields = checkForm({ ...f, category: cat }, {
      payee_id: { required: true, requiredText: 'The payee' }, number: { required: true, requiredText: 'The bill / invoice number', max: 40 },
      bill_date: { required: true, requiredText: "The bill's date", notFuture: true }, category: { required: true, requiredText: 'Contract work, professional or technical fees' },
      amount: { required: true, requiredText: 'An amount more than 0' }, department: { max: 100 }, note: { max: 300 },
    })
    for (const [k, zero] of [['amount', false], ['gst', true], ...(f.byHand ? [['tds_override', true]] : [])]) if (!fields[k] && moneyProblem(f[k], zero)) fields[k] = moneyProblem(f[k], zero)
    if (f.byHand && f.override_reason.trim().length < 5) fields.override_reason = 'Why the TDS differs (at least 5 characters)'
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    const body = {
      payee_id: f.payee_id ? Number(f.payee_id) : null, number: f.number.trim() || null, bill_date: f.bill_date || null,
      category: cat || null, amount: f.amount === '' ? null : Number(f.amount), gst: f.gst === '' ? 0 : Number(f.gst),
      department: f.department.trim() || null, note: f.note.trim() || null,
    }
    if (f.byHand) Object.assign(body, { tds_override: f.tds_override === '' ? null : Number(f.tds_override), override_reason: f.override_reason.trim() })
    if (showCheck && f.check_month) body.check_month = f.check_month
    save.mutate(body)
  }
  const fe = errs.fields
  const busy = save.isPending
  return (
    <form className="card p-5 space-y-4" onSubmit={submit} noValidate data-testid="payee-bill-form" aria-label={bill ? `Edit bill ${bill.number}` : 'New bill'}>
      <div>
        <h3 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{bill ? `Edit Bill ${bill.number}` : 'New Bill'}</h3>
        <p className="text-xs text-slate-500">A contractor's or freelancer's bill. TDS is worked out on the amount before GST; another pay HR person approves it.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor="pb-payee_id">Payee</label>
          <select id="pb-payee_id" className="input" value={f.payee_id} onChange={(e) => pickPayee(e.target.value)} disabled={busy} {...errProps('pb-payee_id', fe.payee_id)}>
            <option value="">{choices.length ? 'Pick a payee…' : 'No payees yet: add one on the Payees tab'}</option>
            {choices.map((x) => <option key={x.id} value={x.id}>{x.name}{x.pan ? ` (${x.pan})` : ' (no PAN)'}{x.kind === 'agency' ? ' · agency' : ''}</option>)}
          </select>
          <FieldError id="pb-payee_id-error" text={fe.payee_id} />
        </div>
        <TextField id="pb-number" req label="Bill / invoice number" value={f.number} onChange={(v) => set('number', v)} error={fe.number} disabled={busy} maxLength={40} />
        <TextField id="pb-bill_date" req label="Bill date" type="date" max={todayIso()} value={f.bill_date} onChange={(v) => set('bill_date', v)} error={fe.bill_date} disabled={busy} />
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor="pb-category">What it is for</label>
          <select id="pb-category" className="input" value={cat} onChange={(e) => set('category', e.target.value)} disabled={busy} {...errProps('pb-category', fe.category)}>
            {!cat && <option value="">Pick…</option>}
            {CATEGORIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <FieldError id="pb-category-error" text={fe.category} />
        </div>
        <TextField id="pb-amount" req label="Amount before GST (₹)" type="number" inputMode="decimal" min="0.01" max="1000000000" step="0.01" value={f.amount} onChange={(v) => set('amount', v)} error={fe.amount} disabled={busy} />
        <TextField id="pb-gst" label="GST (₹)" type="number" inputMode="decimal" min="0" max="1000000000" step="0.01" value={f.gst} onChange={(v) => set('gst', v)} error={fe.gst} disabled={busy} optional />
      </div>

      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1 text-sm" aria-live="polite" data-testid="payee-tds-preview">
        {!args ? <p className="text-slate-500">Pick the payee, the amount and the date to see the TDS.</p>
          : !fresh || (preview.isFetching && !preview.data) ? <p className="text-slate-500 flex items-center gap-1.5"><Loader2 size={13} className="animate-spin" aria-hidden="true" /> Working out the TDS…</p>
            : preview.isError ? <p className="text-red-700">{errorText(preview.error, 'Could not work out the TDS')}</p>
              : p && <p className="text-slate-800">TDS <strong>{inr(p.tds)}</strong> at {pct(p.rate)} — {p.text}</p>}
        {args && tds != null && (
          <p className="text-slate-700" data-testid="payee-bill-net">
            Net {inr(amount)} + GST {inr(gst)} − TDS {inr(tds)}{handTds != null ? ' (set by hand)' : ''} = <strong className="text-slate-900">{inr(Math.round((amount + gst - tds) * 100) / 100)}</strong>
          </p>
        )}
      </div>

      <label className="flex items-center gap-2 text-sm" htmlFor="pb-byhand">
        <input id="pb-byhand" type="checkbox" checked={f.byHand} onChange={(e) => set('byHand', e.target.checked)} disabled={busy} /> Set TDS by hand
      </label>
      {f.byHand && (
        <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
          <TextField id="pb-tds_override" label="TDS (₹)" type="number" inputMode="decimal" min="0" step="0.01" value={f.tds_override} onChange={(v) => set('tds_override', v)} error={fe.tds_override} disabled={busy} />
          <TextField id="pb-override_reason" req label="Why it differs (kept in the log)" value={f.override_reason} onChange={(v) => set('override_reason', v)} error={fe.override_reason} disabled={busy} maxLength={300} />
        </div>
      )}
      {showCheck && (
        <div className="max-w-xs">
          <TextField id="pb-check_month" label="Check against attendance for month" type="month" value={f.check_month} onChange={(v) => set('check_month', v)} error={fe.check_month} disabled={busy} optional />
          <p className="text-xs text-slate-500 mt-1">Prices the agency's staff that month from our attendance and compares it with the bill.</p>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="pb-department" label="Department" value={f.department} onChange={(v) => set('department', v)} error={fe.department} disabled={busy} maxLength={100} optional />
        <TextField id="pb-note" label="Note" value={f.note} onChange={(v) => set('note', v)} error={fe.note} disabled={busy} maxLength={300} optional />
      </div>
      <FormError text={errs.text} testid="payee-bill-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={() => { if (confirmDiscard(dirty)) onClose() }} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="payee-bill-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : bill ? 'Save Bill' : 'Save as Draft'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── payees */

function PayeeList() {
  const [active, setActive] = useState('true')
  const [editing, setEditing] = useState(null)
  const [certsOf, setCertsOf] = useState(null)
  const [agreementsOf, setAgreementsOf] = useState(null)
  const { can } = useAuth()
  const list = usePayees(active)
  return (
    <div className="space-y-5" data-testid="payee-list-tab">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="pp-active">Show</label>
          <select id="pp-active" className="input" value={active} onChange={(e) => setActive(e.target.value)}>
            <option value="true">Active</option><option value="false">Not active</option><option value="">All</option>
          </select>
        </div>
        <span className="flex-1" />
        <FromAgency />
        {!editing && (
          <button type="button" className="btn-primary" onClick={() => setEditing({})} data-testid="payee-new">
            <Plus size={15} aria-hidden="true" /> New Freelancer
          </button>
        )}
      </div>
      {editing && <PayeeForm key={editing.id || 'new'} payee={editing.id ? editing : null} onClose={() => setEditing(null)} />}

      <div className="card overflow-x-auto">
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the payees" /></div>
        ) : !list.data?.length ? (
          <EmptyState icon={Building2} testid="payee-empty" title="No Payees Yet" text="No payees here yet. Add a freelancer, or a contractor agency with Add from an Agency." />
        ) : (
          <table className="w-full min-w-full text-sm sm:min-w-[980px]" data-testid="payee-table">
            <thead className="table-head"><tr>
              {['Payee', 'PAN', 'Type', 'Category', 'Contact', 'Bank', 'Certificates'].map((h) => <th key={h} className={th}>{h}</th>)}
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((p) => (
                <Fragment key={p.id}>
                  <tr className={p.is_active ? '' : 'is-off'} data-testid={`payee-${p.id}`}>
                    <td className={td}>
                      <span className="font-medium text-slate-900 break-words">{p.name}</span>
                      <span className={`ms-1 text-[11px] font-semibold rounded-full px-1.5 py-0.5 ${p.kind === 'agency' ? 'bg-violet-50 text-violet-700' : 'bg-slate-100 text-slate-700'}`}>{p.kind === 'agency' ? 'Agency' : 'Freelancer'}</span>
                      {!p.is_active && <span className="block text-xs text-slate-400">Not active</span>}
                    </td>
                    <td className={`${td} font-mono text-xs`} dir="ltr">{p.pan
                      ? <RevealField value={p.pan} canReveal={!!p.can_reveal} label={`PAN of ${p.name}`} testid={`payee-pan-${p.id}`}
                        onReveal={() => api.post(`/api/payees/${p.id}/reveal`).then((r) => r.data.pan)} />
                      : <span className="font-sans text-amber-700">None</span>}</td>
                    <td className={td}>{PAYEE_TYPE[p.payee_type] || p.payee_type}</td>
                    <td className={`${td} text-xs`}>{CATEGORY[p.category] || p.category}</td>
                    <td className={`${td} text-xs text-slate-600 max-w-[14rem] [overflow-wrap:anywhere]`}>{[p.email, p.phone].filter(Boolean).join(' · ') || '—'}{p.gstin && <span className="block font-mono" dir="ltr">GSTIN {p.gstin}</span>}</td>
                    <td className={`${td} text-xs`}>{p.bank_account ? <><span className="font-mono" dir="ltr">{p.bank_account}</span><span className="block font-mono text-slate-500" dir="ltr">{p.bank_ifsc}</span></> : <span className="text-amber-700">Not set</span>}</td>
                    <td className={td}>
                      {(p.certificates || []).filter((c) => c.current).map((c) => <span key={c.id} className="block text-xs"><span className="font-mono" dir="ltr">{c.number}</span> · {pct(c.rate)}</span>)}
                      {!(p.certificates || []).some((c) => c.current) && <span className="text-xs text-slate-400">None in force</span>}
                    </td>
                    <td className={`${td} text-end whitespace-nowrap`}>
                      <button type="button" className="btn-secondary text-xs me-1" onClick={() => setEditing(p)} aria-label={`Edit ${p.name}`} data-testid={`payee-edit-${p.id}`}><Pencil size={13} /> Edit</button>
                      <button type="button" className="btn-secondary text-xs" aria-expanded={certsOf === p.id} onClick={() => setCertsOf(certsOf === p.id ? null : p.id)}
                        aria-label={`Lower-deduction certificates of ${p.name}`}>Certificates</button>
                      {can('document.manage') && (
                        <button type="button" className="btn-secondary text-xs ms-1" aria-expanded={agreementsOf === p.id} onClick={() => setAgreementsOf(agreementsOf === p.id ? null : p.id)}
                          aria-label={`Agreements with ${p.name}`} data-testid={`payee-agreements-${p.id}`}>Agreements</button>
                      )}
                    </td>
                  </tr>
                  {p.warnings?.length > 0 && (
                    <tr className="!border-t-0"><td colSpan={8} className="px-3 pb-2 pt-0">
                      <ul className="space-y-0.5" data-testid={`payee-warnings-${p.id}`}>
                        {p.warnings.map((w) => <li key={w} className="flex items-start gap-1.5 text-xs text-amber-800"><AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> {w}</li>)}
                      </ul>
                    </td></tr>
                  )}
                  {certsOf === p.id && <tr><td colSpan={8} className="px-3 pb-3"><CertificatesOf payee={p} /></td></tr>}
                  {agreementsOf === p.id && <tr><td colSpan={8} className="px-3 pb-3"><AgreementsFor party="payee" id={p.id} title={`Agreements with ${p.name}`} newLabel="Send an agreement" testid={`payee-ag-${p.id}`} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function FromAgency() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [agency, setAgency] = useState('')
  const [error, setError] = useState('')
  const agencies = useQuery({ queryKey: ['agencies'], queryFn: () => api.get('/api/agencies').then((r) => r.data), enabled: open })
  const add = useMutation({
    mutationFn: () => api.post(`/api/payees/from-agency/${agency}`).then((r) => r.data),
    onSuccess: (p) => { refreshAll(qc); setOpen(false); setAgency(''); toast.success(`${p.name} added as a payee`) },
    onError: (e) => setError(errorText(e, 'Could not add the agency')),
  })
  if (!open) {
    return <button type="button" className="btn-secondary" onClick={() => { setError(''); setOpen(true) }} data-testid="payee-from-agency"><Building2 size={15} aria-hidden="true" /> Add from an Agency</button>
  }
  const list = (agencies.data || []).filter((a) => a.is_active !== false)
  return (
    <div className="space-y-1" role="group" aria-label="Add from an agency">
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="pp-agency">Agency</label>
          {agencies.isError ? <LoadError compact error={agencies.error} onRetry={agencies.refetch} retrying={agencies.isFetching} fallback="Could not load the agencies" /> : (
            <select id="pp-agency" className="input" value={agency} onChange={(e) => { setAgency(e.target.value); setError('') }} disabled={agencies.isLoading || add.isPending}>
              <option value="">{agencies.isLoading ? 'Loading…' : list.length ? 'Pick an agency…' : 'No agencies'}</option>
              {list.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          )}
        </div>
        <button type="button" className="btn-primary" disabled={!agency || add.isPending} onClick={() => { setError(''); add.mutate() }} data-testid="payee-from-agency-add">
          {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} aria-hidden="true" />} Add
        </button>
        <button type="button" className="btn-secondary" onClick={() => setOpen(false)} disabled={add.isPending}><X size={15} aria-hidden="true" /> Close</button>
      </div>
      <FormError text={error} testid="payee-from-agency-error" />
    </div>
  )
}

const PAYEE_FIELDS = ['name', 'pan', 'payee_type', 'category', 'email', 'phone', 'gstin', 'bank_name', 'bank_account', 'bank_ifsc', 'entity_id', 'is_active', 'notes']

function PayeeForm({ payee, onClose }) {
  const qc = useQueryClient()
  const { data: entities = [] } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const companies = entities.filter((x) => x.is_active && (x.payroll_pack || 'india') === 'india')
  const panMasked = String(payee?.pan || '').includes('•')          // §66 phase 6: blank keeps it
  const [start] = useState(() => ({
    name: payee?.name || '', pan: panMasked ? '' : payee?.pan || '', payee_type: payee?.payee_type || '', category: payee?.category || 'contractor',
    email: payee?.email || '', phone: payee?.phone || '', gstin: payee?.gstin || '', bank_name: payee?.bank_name || '',
    bank_account: '', bank_ifsc: payee?.bank_ifsc || '', entity_id: payee?.entity_id ? String(payee.entity_id) : '',
    is_active: payee ? !!payee.is_active : true, notes: payee?.notes || '',
  }))
  const [f, setF] = useState(start)
  const dirty = JSON.stringify(f) !== JSON.stringify(start)
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: f.name.trim(), payee_type: f.payee_type || null, category: f.category,
        email: f.email.trim() || null, phone: f.phone.trim() || null, gstin: f.gstin.trim().toUpperCase() || null,
        bank_name: f.bank_name.trim() || null, bank_ifsc: f.bank_ifsc.trim().toUpperCase() || null, notes: f.notes.trim() || null,
        entity_id: f.entity_id ? Number(f.entity_id) : null,
      }
      if (f.bank_account.trim() || !payee) body.bank_account = f.bank_account.replace(/\s/g, '') || null
      if (f.pan.trim() || !panMasked) body.pan = f.pan.replace(/\s/g, '').toUpperCase() || null
      if (payee) body.is_active = f.is_active
      return (payee ? api.put(`/api/payees/${payee.id}`, body) : api.post('/api/payees', body)).then((r) => r.data)
    },
    onSuccess: (p) => { refreshAll(qc); toast.success(`${p.name} saved`); onClose() },
    onError: (e) => { setErrs(splitErrors(e, PAYEE_FIELDS, 'Could not save the payee')); focusFirstError() },
  })
  // The server's checks (payee_tds.save_payee), on the values as it cleans them
  const submit = (e) => {
    e.preventDefault()
    const fields = checkForm(f, { name: { required: true, requiredText: "The payee's name (as on their PAN)", min: 2, max: 120 },
      email: { max: 120, pattern: 'email' }, phone: { max: 30, pattern: 'phone' }, bank_name: { max: 100 }, notes: { max: 300 } })
    const pan = f.pan.replace(/\s/g, '')
    if (pan && checkField(pan, { pattern: 'pan' })) fields.pan = 'A PAN such as ABCPS1234K (or blank: TDS is then 20 %)'
    if (f.gstin.trim() && checkField(f.gstin.trim(), { pattern: 'gstin' })) fields.gstin = 'GSTIN must be 15 characters, e.g. 27AAPFU0939F1ZV'
    const acct = f.bank_account.replace(/\s/g, '')
    if (acct && !/^[A-Za-z0-9]{5,35}$/.test(acct)) fields.bank_account = '5 to 35 letters or digits'
    if (f.bank_ifsc.trim() && checkField(f.bank_ifsc.trim(), { pattern: 'ifsc' })) fields.bank_ifsc = 'An IFSC such as HDFC0001234'
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    save.mutate()
  }
  const fe = errs.fields
  const busy = save.isPending
  return (
    <form className="card p-5 space-y-4" noValidate data-testid="payee-form" aria-label={payee ? `Edit ${payee.name}` : 'New freelancer'}
      onSubmit={submit}>
      <div>
        <h3 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{payee ? `Edit ${payee.name}` : 'New Freelancer'}</h3>
        <p className="text-xs text-slate-500">Name as on the PAN. Without a PAN, TDS is 20 %.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <TextField id="pp-name" req label="Name" value={f.name} onChange={(v) => set('name', v)} error={fe.name} disabled={busy} maxLength={120} />
        <TextField id="pp-pan" label="PAN" value={f.pan} onChange={(v) => set('pan', v.toUpperCase())} error={fe.pan} disabled={busy} maxLength={12}
          placeholder={panMasked ? `${payee.pan} (unchanged)` : 'ABCPS1234K'} className="input font-mono" autoComplete="off" optional />
        <div>
          <label className="label" htmlFor="pp-payee_type">Payee type</label>
          <select id="pp-payee_type" className="input" value={f.payee_type} onChange={(e) => set('payee_type', e.target.value)} disabled={busy} {...errProps('pp-payee_type', fe.payee_type)}>
            <option value="">From the PAN</option>
            {PAYEE_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <FieldError id="pp-payee_type-error" text={fe.payee_type} />
        </div>
        <div className="sm:col-span-2 lg:col-span-3">
          <label className="label" htmlFor="pp-category">Category</label>
          <select id="pp-category" className="input" value={f.category} onChange={(e) => set('category', e.target.value)} disabled={busy} {...errProps('pp-category', fe.category)}>
            {CATEGORIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <FieldError id="pp-category-error" text={fe.category} />
        </div>
        <TextField id="pp-email" label="Email" type="email" inputMode="email" value={f.email} onChange={(v) => set('email', v)} error={fe.email} disabled={busy} maxLength={120} optional />
        <TextField id="pp-phone" label="Phone" type="tel" inputMode="tel" value={f.phone} onChange={(v) => set('phone', v)} error={fe.phone} disabled={busy} maxLength={30} optional />
        <TextField id="pp-gstin" label="GSTIN" value={f.gstin} onChange={(v) => set('gstin', v.toUpperCase())} className="input font-mono" placeholder="27AAPFU0939F1ZV" error={fe.gstin} disabled={busy} maxLength={15} optional />
        <TextField id="pp-bank_name" label="Bank name" value={f.bank_name} onChange={(v) => set('bank_name', v)} error={fe.bank_name} disabled={busy} maxLength={100} optional />
        <TextField id="pp-bank_account" label="Bank account number" value={f.bank_account} onChange={(v) => set('bank_account', v)} error={fe.bank_account} disabled={busy}
          maxLength={40} autoComplete="off" placeholder={payee?.bank_account ? `${payee.bank_account} — leave blank to keep` : ''} optional />
        <TextField id="pp-bank_ifsc" label="IFSC" value={f.bank_ifsc} onChange={(v) => set('bank_ifsc', v.toUpperCase())} error={fe.bank_ifsc} disabled={busy} maxLength={11} placeholder="HDFC0001234" optional />
        {companies.length > 1 && (
          <div>
            <label className="label" htmlFor="pp-entity_id">Company</label>
            <select id="pp-entity_id" className="input" value={f.entity_id} onChange={(e) => set('entity_id', e.target.value)} disabled={busy} {...errProps('pp-entity_id', fe.entity_id)}>
              <option value="">Any</option>
              {companies.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <FieldError id="pp-entity_id-error" text={fe.entity_id} />
          </div>
        )}
        <TextField id="pp-notes" label="Notes" value={f.notes} onChange={(v) => set('notes', v)} error={fe.notes} disabled={busy} maxLength={300} optional wide />
      </div>
      {payee && (
        <label className="flex items-center gap-2 text-sm" htmlFor="pp-is_active">
          <input id="pp-is_active" type="checkbox" checked={f.is_active} onChange={(e) => set('is_active', e.target.checked)} disabled={busy} /> Active (new bills can be entered)
        </label>
      )}
      <FormError text={errs.text} testid="payee-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={() => { if (confirmDiscard(dirty)) onClose() }} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="payee-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function CertificatesOf({ payee }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ number: '', rate: '', limit: '', valid_from: '', valid_to: '' })
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const [asking, setAsking] = useState(null)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const add = useMutation({
    mutationFn: () => api.post(`/api/payees/${payee.id}/certificates`, {
      number: f.number.trim().toUpperCase(), rate: f.rate === '' ? null : Number(f.rate), limit: f.limit === '' ? null : Number(f.limit),
      valid_from: f.valid_from || null, valid_to: f.valid_to || null,
    }).then((r) => r.data),
    onSuccess: () => { refreshAll(qc); setF({ number: '', rate: '', limit: '', valid_from: '', valid_to: '' }); toast.success('Certificate added') },
    onError: (e) => { setErrs(splitErrors(e, ['number', 'rate', 'limit', 'valid_from', 'valid_to'], 'Could not add the certificate')); focusFirstError() },
  })
  // The server's checks (payee_tds.add_certificate)
  const submit = (e) => {
    e.preventDefault()
    const fields = checkForm(f, { number: { required: true, requiredText: "The certificate's 10 or 15 character number" },
      rate: { required: true, label: 'The rate', minNum: 0, maxNum: 30 }, limit: { required: true, label: 'The amount it covers' },
      valid_from: { required: true, label: 'Valid from' }, valid_to: { required: true, label: 'Valid to', minDate: f.valid_from || undefined, minDateText: 'On or after the start' } })
    if (!fields.number && !/^([A-Z0-9]{10}|[A-Z0-9]{15})$/.test(f.number.trim().toUpperCase())) fields.number = "The certificate's 10 or 15 character number"
    if (!fields.limit && !(Number(f.limit) > 0)) fields.limit = 'An amount over 0'
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    add.mutate()
  }
  const remove = useMutation({
    mutationFn: (cid) => api.delete(`/api/payees/certificates/${cid}`).then((r) => r.data),
    onSuccess: () => { setAsking(null); refreshAll(qc); toast.success('Certificate removed') },
    onError: (e) => { setAsking(null); toast.error(errorText(e, 'Could not remove the certificate')) },
  })
  const fe = errs.fields
  const busy = add.isPending
  const certs = payee.certificates || []
  const id = (k) => `pc-${payee.id}-${k}`
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid={`payee-certs-${payee.id}`}>
      <p className="text-sm font-medium text-slate-800 [overflow-wrap:anywhere]">Lower-deduction Certificate (Section 395): {payee.name}</p>
      {certs.length === 0 ? <p className="text-xs text-slate-500">None yet: add one below.</p> : (
        <ul className="space-y-1">
          {certs.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <span className="font-mono" dir="ltr">{c.number}</span>
              <span>{pct(c.rate)} up to {inr(c.limit)}</span>
              <span className="text-xs text-slate-500">{dateText(c.valid_from)} – {dateText(c.valid_to)}</span>
              {c.current && <span className="text-[11px] font-semibold rounded-full bg-emerald-50 text-emerald-800 px-2 py-0.5">In force</span>}
              {asking === c.id ? (
                <span className="inline-flex items-center gap-1 text-xs">
                  <span className="text-red-700">Remove?</span>
                  <button type="button" className="text-red-700 underline font-medium" disabled={remove.isPending} onClick={() => remove.mutate(c.id)}>
                    {remove.isPending ? <Loader2 size={12} className="animate-spin" /> : 'Yes'}</button>
                  <button type="button" className="text-slate-600 underline" onClick={() => setAsking(null)}>No</button>
                </span>
              ) : (
                <button type="button" className="text-slate-400 hover:text-red-600" onClick={() => setAsking(c.id)} aria-label={`Remove certificate ${c.number}`}><Trash2 size={13} /></button>
              )}
            </li>
          ))}
        </ul>
      )}
      <form className="space-y-2" noValidate aria-label="Add a certificate" onSubmit={submit}>
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <TextField id={id('number')} req label="Certificate number" value={f.number} onChange={(v) => set('number', v.toUpperCase())} error={fe.number} disabled={busy}
            maxLength={15} className="input font-mono" placeholder="10 or 15 characters" />
          <TextField id={id('rate')} req label="Rate (%)" type="number" inputMode="decimal" min="0" max="30" step="0.01" value={f.rate} onChange={(v) => set('rate', v)} error={fe.rate} disabled={busy} />
          <TextField id={id('limit')} req label="Up to amount (₹)" type="number" inputMode="decimal" min="1" step="1" value={f.limit} onChange={(v) => set('limit', v)} error={fe.limit} disabled={busy} />
          <TextField id={id('valid_from')} req label="Valid from" type="date" value={f.valid_from} onChange={(v) => set('valid_from', v)} error={fe.valid_from} disabled={busy} />
          <TextField id={id('valid_to')} req label="Valid to" type="date" min={f.valid_from || undefined} value={f.valid_to} onChange={(v) => set('valid_to', v)} error={fe.valid_to} disabled={busy} />
        </div>
        <FormError text={errs.text} />
        <button type="submit" className="btn-secondary text-sm" disabled={busy}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} aria-hidden="true" />} {busy ? 'Saving…' : 'Add Certificate'}
        </button>
      </form>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── ledger */

function YearSelect({ id, value, onChange }) {
  const now = taxYearNow()
  const years = [now, now - 1, now - 2, now - 3]
  return (
    <div>
      <label className="label" htmlFor={id}>Tax year</label>
      <select id={id} className="input" value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {years.map((y) => <option key={y} value={y}>{taxYearText(y)}</option>)}
      </select>
    </div>
  )
}

function Ledger() {
  const [year, setYear] = useState(taxYearNow)
  const q = useQuery({ queryKey: ['payee-ledger', year], queryFn: () => api.get('/api/payees/ledger', { params: { tax_year: year } }).then((r) => r.data) })
  const rows = q.data?.rows || []
  const sum = (k) => rows.reduce((s, r) => s + (Number(r[k]) || 0), 0)
  return (
    <div className="space-y-4" data-testid="payee-ledger">
      <div className="flex flex-wrap items-end gap-3">
        <YearSelect id="pl-year" value={year} onChange={setYear} />
        <p className="text-xs text-slate-500 pb-2">Each payee's bills in the year (not cancelled): amount, GST, TDS and what is paid.</p>
      </div>
      <div className="card overflow-x-auto">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <div className="p-4"><LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the ledger" /></div>
        ) : !rows.length ? <EmptyState icon={FileText} compact title="No Bills This Year" text={`No bills in ${taxYearText(year)}.`} /> : (
          <table className="w-full min-w-full text-sm sm:min-w-[760px]" data-testid="payee-ledger-table">
            <thead className="table-head"><tr>
              {['Payee', 'PAN'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Bills', 'Amount', 'GST', 'TDS', 'Paid'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.payee_id}>
                  <td className={`${td} font-medium text-slate-900 max-w-[16rem] truncate`} title={r.payee}>{r.payee}</td>
                  <td className={`${td} font-mono text-xs`} dir="ltr">{r.pan || '—'}</td>
                  <td className={num}>{r.bills}</td>
                  <td className={num}>{inr(r.amount)}</td>
                  <td className={num}>{inr(r.gst)}</td>
                  <td className={num}>{inr(r.tds)}</td>
                  <td className={num}>{inr(r.paid)}</td>
                </tr>
              ))}
              <tr className="font-semibold text-slate-900 bg-slate-50">
                <td className={td} colSpan={2}>Total</td>
                <td className={num}>{sum('bills')}</td>
                <td className={num}>{inr(sum('amount'))}</td>
                <td className={num}>{inr(sum('gst'))}</td>
                <td className={num}>{inr(sum('tds'))}</td>
                <td className={num}>{inr(sum('paid'))}</td>
              </tr>
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── TDS rates */

function Rates() {
  const [year, setYear] = useState(taxYearNow)
  const q = useQuery({ queryKey: ['payee-rates', year], queryFn: () => api.get('/api/payees/tds-rates', { params: { tax_year: year } }).then((r) => r.data) })
  return (
    <div className="space-y-4" data-testid="payee-rates">
      <div className="flex flex-wrap items-end gap-3">
        <YearSelect id="pr-year" value={year} onChange={setYear} />
        <p className="flex items-start gap-1.5 text-xs text-slate-600 pb-2"><Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> Rates are data: your tax advisor confirms them each year.</p>
      </div>
      <div className="card overflow-x-auto">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <div className="p-4"><LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the rates" /></div>
        ) : (
          <table className="w-full min-w-full text-sm sm:min-w-[1080px]" data-testid="payee-rates-table">
            <thead className="table-head"><tr>
              {['Category', 'Payee Type', 'Section Code', 'Rate (%)', 'One Bill Over (₹)', 'Year Over (₹)', 'No PAN (%)', 'Note', ''].map((h, i) => <th key={i} className={th}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {(q.data?.rates || []).map((r) => <RateRow key={r.id} r={r} year={year} />)}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

const RATE_FIELDS = ['rate', 'single_limit', 'yearly_limit', 'no_pan_rate', 'note']

function RateRow({ r, year }) {
  const qc = useQueryClient()
  const init = () => Object.fromEntries(RATE_FIELDS.map((k) => [k, r[k] == null ? '' : String(r[k])]))
  const [f, setF] = useState(init)
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const changed = RATE_FIELDS.some((k) => f[k] !== (r[k] == null ? '' : String(r[k])))
  const save = useMutation({
    mutationFn: () => api.put(`/api/payees/tds-rates/${r.id}`, Object.fromEntries(RATE_FIELDS.filter((k) => f[k] !== (r[k] == null ? '' : String(r[k])))
      .map((k) => [k, k === 'note' ? f[k].trim() || null : f[k] === '' ? null : Number(f[k])]))).then((x) => x.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['payee-rates', year] }); toast.success(`Saved: ${CATEGORY[r.category] || r.category}`) },
    onError: (e) => { setErrs(splitErrors(e, RATE_FIELDS, 'Could not save the rate')); focusFirstError() },
  })
  const RULES = { rate: { minNum: 0, maxNum: 50 }, single_limit: { minNum: 0 }, yearly_limit: { minNum: 0 }, no_pan_rate: { minNum: 0, maxNum: 50 }, note: { max: 200 } }
  const submit = () => {
    const fields = checkForm(f, RULES)
    setErrs({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    save.mutate()
  }
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const id = (k) => `rate-${r.id}-${k}`
  const cell = (k, label, extra = {}) => (
    <td className={td}>
      <input id={id(k)} className={`input py-1.5 text-sm ${extra.w || 'w-24'}`} value={f[k]} onChange={(e) => set(k, e.target.value)} disabled={save.isPending}
        aria-label={`${label}: ${CATEGORY[r.category] || r.category}, ${PAYEE_TYPE[r.payee_type] || r.payee_type}`}
        {...(k === 'note' ? { maxLength: 200 } : { type: 'number', inputMode: 'decimal', min: 0, ...(k.endsWith('rate') ? { max: 50 } : {}), step: k.endsWith('rate') ? '0.01' : '1' })} {...errProps(id(k), errs.fields[k])} />
      <FieldError id={`${id(k)}-error`} text={errs.fields[k]} />
    </td>
  )
  return (
    <>
      <tr data-testid={`payee-rate-${r.id}`}>
        <td className={`${td} text-xs`}>{CATEGORY[r.category] || r.category}</td>
        <td className={td}>{PAYEE_TYPE[r.payee_type] || r.payee_type}</td>
        <td className={`${td} font-mono text-xs`}>{r.section_code || '—'}</td>
        {cell('rate', 'Rate')}
        {cell('single_limit', 'One bill over', { w: 'w-28' })}
        {cell('yearly_limit', 'Year over', { w: 'w-28' })}
        {cell('no_pan_rate', 'No PAN rate')}
        {cell('note', 'Note', { w: 'w-48' })}
        <td className={`${td} text-end`}>
          <button type="button" className="btn-secondary text-xs" disabled={!changed || save.isPending} onClick={submit}
            aria-label={`Save the rate for ${CATEGORY[r.category] || r.category}, ${PAYEE_TYPE[r.payee_type] || r.payee_type}`}>
            {save.isPending ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </td>
      </tr>
      {errs.text && <tr><td colSpan={9} className="px-3 pb-2"><FormError text={errs.text} /></td></tr>}
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── certificates (Form 131 / 16A) */

const sendable = (c) => !!c.payee_id && ['uploaded', 'unpublished'].includes(c.status)

function CertStatus({ c, testid }) {
  const base = 'inline-flex px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
  if (c.status === 'published') return <span className={`${base} bg-emerald-50 text-emerald-800`} data-testid={testid}>Sent</span>
  if (c.status === 'unpublished') return <span className={`${base} bg-red-50 text-red-700`} data-testid={testid}>Unpublished</span>
  return <span className={`${base} bg-sky-50 text-sky-700`} data-testid={testid}>To send</span>
}

function CertMatcher({ c, payees, refresh }) {
  const [who, setWho] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const id = `pcert-match-${c.id}`
  const match = useMutation({
    mutationFn: () => api.post(`/api/payees/tds-certificates/${c.id}/match`, { payee_id: Number(who) }).then((r) => r.data),
    onSuccess: (v) => { setErrors({}); setError(''); refresh(); toast.success(`Matched to ${v.name || 'the payee'}`) },
    onError: (e) => { const r = splitErrors(e, ['payee_id'], 'Could not match it'); setErrors(r.fields); setError(r.text) },
  })
  return (
    <div className="mt-1 space-y-1">
      <label htmlFor={id} className="sr-only">Match {c.file_name} to</label>
      <div className="flex flex-wrap gap-1.5">
        <select id={id} className="input w-auto max-w-[14rem] text-sm" value={who} onChange={(e) => { setWho(e.target.value); setErrors({}); setError('') }}
          {...errProps(id, errors.payee_id)} data-testid={`pcert-match-select-${c.id}`}>
          <option value="">Match to…</option>
          {payees.map((p) => <option key={p.id} value={p.id}>{p.name}{p.pan ? ` (${p.pan})` : ''}</option>)}
        </select>
        <button type="button" className="btn-secondary text-sm" disabled={!who || match.isPending} onClick={() => match.mutate()} data-testid={`pcert-match-${c.id}`}>
          {match.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Link2 size={14} aria-hidden="true" />} Match
        </button>
      </div>
      <FieldError id={`${id}-error`} text={errors.payee_id} />
      <FormError text={error} />
    </div>
  )
}

function CertRow({ c, payees, refresh, selected, onSelect, onSend, sending }) {
  const [opening, setOpening] = useState(false)
  const open = async () => {
    setOpening(true)
    const err = await downloadFile(`/api/payees/tds-certificates/${c.id}/file`, undefined, c.file_name || 'certificate.pdf', 'Could not open the file')
    setOpening(false)
    if (err) toast.error(err)
  }
  return (
    <tr className="align-top" data-testid={`pcert-row-${c.id}`}>
      <td className="px-3 py-2">
        {sendable(c) && <input type="checkbox" className="h-5 w-5 accent-brand-600" checked={selected} onChange={(e) => onSelect(e.target.checked)} aria-label={`Select ${c.name}`} />}
      </td>
      <td className="px-3 py-2 min-w-[12rem]">
        {c.payee_id ? (
          <>
            <span className="block font-medium text-slate-900 break-words">{c.name}</span>
            <span className={`block text-xs ${c.email ? 'text-slate-500' : 'text-amber-700'}`}>{c.email || 'No email'}</span>
          </>
        ) : (
          <>
            <span className="block font-medium text-amber-800" data-testid={`pcert-unmatched-${c.id}`}>Not matched</span>
            <span className="block text-xs text-slate-500">{c.pan_in_name ? <>PAN in the name <span className="font-mono" dir="ltr">{c.pan_in_name}</span></> : 'No PAN in the name'}</span>
            <CertMatcher c={c} payees={payees} refresh={refresh} />
          </>
        )}
      </td>
      <td className="px-3 py-2">
        <button type="button" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline break-all text-start" onClick={open} disabled={opening} data-testid={`pcert-file-${c.id}`}>
          {opening ? <Loader2 size={14} className="animate-spin shrink-0" aria-hidden="true" /> : <FileText size={14} className="shrink-0" aria-hidden="true" />} {c.file_name}
        </button>
        {c.downloads > 0 && <span className="block text-xs text-slate-500">Downloaded {c.downloads}×</span>}
      </td>
      <td className="px-3 py-2 text-xs">{c.signed ? <span className="text-emerald-700 font-semibold">Signed</span> : <span className="text-amber-700">Not signed</span>}</td>
      <td className="px-3 py-2 tabular-nums">{c.version}</td>
      <td className="px-3 py-2">
        <CertStatus c={c} testid={`pcert-status-${c.id}`} />
        {c.published_at && c.status === 'published' && <span className="block text-xs text-slate-500">{dateText(c.published_at)}</span>}
      </td>
      <td className="px-3 py-2 text-end">
        {c.payee_id && ['uploaded', 'unpublished', 'published'].includes(c.status) && (
          <button type="button" className="btn-secondary text-sm" onClick={onSend} disabled={sending} data-testid={`pcert-send-${c.id}`}>
            <Send size={14} aria-hidden="true" /> {c.status === 'published' ? 'Send Again' : 'Send'}
          </button>
        )}
      </td>
    </tr>
  )
}

function Certificates() {
  const qc = useQueryClient()
  const [sel, setSel] = useState(lastQuarter)
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [result, setResult] = useState(null)
  const [uploadError, setUploadError] = useState('')
  const [picked, setPicked] = useState([])
  const key = ['payee-certs', sel.year, sel.quarter]
  const list = useQuery({ queryKey: key, queryFn: () => api.get('/api/payees/tds-certificates', { params: { tax_year: sel.year, quarter: sel.quarter } }).then((r) => r.data) })
  const payees = usePayees('')
  const refresh = () => { qc.invalidateQueries({ queryKey: ['payee-certs'] }) }
  const pick = (v) => { setSel(v); setResult(null); setUploadError(''); setPicked([]) }
  const upload = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post('/api/payees/tds-certificates/upload', fd, { params: { tax_year: sel.year, quarter: sel.quarter }, ...LONG }).then((r) => r.data)
    },
    onSuccess: (r) => { setResult(r); setUploadError(''); setFile(null); setFileKey((k) => k + 1); refresh(); toast.success('Uploaded') },
    onError: (e) => { setResult(null); setUploadError(errorText(e, 'Could not upload the certificates')) },
  })
  const send = useMutation({
    mutationFn: (ids) => api.post('/api/payees/tds-certificates/send', { tax_year: sel.year, quarter: sel.quarter, ids }).then((r) => r.data),
    onSuccess: (r) => {
      setPicked([]); refresh()
      const missing = r.no_email || []
      toast.success(`Emailed ${r.sent}${missing.length ? `; no email for: ${missing.join(', ')}` : ''}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not send the certificates')),
  })
  const now = taxYearNow()
  const years = [now, now - 1, now - 2]
  const d = list.data
  const rows = d?.certificates || []
  const toSend = rows.filter(sendable).map((c) => c.id)
  const counts = d?.counts || {}
  const form = d?.form || certFormOf(sel.year)
  return (
    <div className="space-y-4" data-testid="payee-certs">
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="pcert-year" className="label">Tax year</label>
            <select id="pcert-year" className="input" value={sel.year} onChange={(e) => pick({ ...sel, year: Number(e.target.value) })} data-testid="pcert-year">
              {years.map((y) => <option key={y} value={y}>{taxYearText(y)} · Form {certFormOf(y)}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="pcert-quarter" className="label">Quarter</label>
            <select id="pcert-quarter" className="input" value={sel.quarter} onChange={(e) => pick({ ...sel, quarter: Number(e.target.value) })} data-testid="pcert-quarter">
              {[1, 2, 3, 4].map((q) => <option key={q} value={q}>Q{q}</option>)}
            </select>
          </div>
          <p className="text-sm font-semibold text-slate-900 pb-2" data-testid="pcert-form">Form {form} · {taxYearText(sel.year)} Q{sel.quarter}</p>
        </div>
        <p className="text-sm text-slate-600">
          Contractors' and freelancers' quarterly TDS certificates (Form 131 from 2026-27, Form 16A before). Download them from TRACES after filing Form 140, then upload the zip here: they are matched by PAN.
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-3 items-end">
          <div className="min-w-0">
            <label htmlFor="pcert-file" className="label">TRACES zip (or one PDF)</label>
            <input key={fileKey} id="pcert-file" type="file" accept=".zip,.pdf,application/zip,application/pdf" className="input text-sm"
              onChange={(e) => { setFile(e.target.files?.[0] || null); setUploadError(''); setResult(null) }} data-testid="pcert-file" />
          </div>
          <button type="button" className="btn-primary justify-center" disabled={!file || upload.isPending} onClick={() => upload.mutate()} data-testid="pcert-upload">
            {upload.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} Upload
          </button>
        </div>
        <FormError text={uploadError} testid="pcert-upload-error" />
        {result && (
          <p className="text-sm text-slate-700" role="status" data-testid="pcert-upload-result">
            Form {result.form}: {result.matched} matched · {result.unmatched} not matched · {(result.skipped_same_file || []).length} already uploaded · {result.unsigned} not signed
            {(result.skipped_same_file || []).length > 0 && <span className="block text-xs text-slate-500 break-words">Already here: {result.skipped_same_file.join(', ')}</span>}
          </p>
        )}
      </div>

      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the certificates" />
      ) : (
        <>
          <dl className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="pcert-counts">
            {[['sent', 'Sent'], ['to_send', 'To send'], ['unmatched', 'Not matched'], ['missing', 'Still missing']].map(([k, label]) => (
              <div key={k} className="card p-3">
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="text-lg font-semibold text-slate-900 tabular-nums" data-testid={`pcert-count-${k}`}>{counts[k] ?? 0}</dd>
              </div>
            ))}
          </dl>

          <section className="card p-4 space-y-3" aria-labelledby="pcert-list-title">
            <div className="flex flex-wrap items-center gap-2">
              <h2 id="pcert-list-title" className="section-title mb-0 me-auto">Certificates</h2>
              <button type="button" className="btn-secondary text-sm" disabled={!picked.length || send.isPending} onClick={() => send.mutate(picked)} data-testid="pcert-send-selected">
                <Send size={14} aria-hidden="true" /> Send Selected{picked.length ? ` (${picked.length})` : ''}
              </button>
              <button type="button" className="btn-primary text-sm" disabled={!toSend.length || send.isPending} onClick={() => send.mutate(toSend)} data-testid="pcert-send-all">
                {send.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Send size={14} aria-hidden="true" />} Send All to Send{toSend.length ? ` (${toSend.length})` : ''}
              </button>
            </div>
            <p className="text-xs text-slate-500">Each payee gets an email with a download link that works for 30 days.</p>
            {rows.length === 0 ? (
              <EmptyState icon={FileText} compact testid="pcert-empty" title="No Certificates Yet" text={`No certificates uploaded for ${taxYearText(sel.year)} Q${sel.quarter} yet. Upload the TRACES zip above.`} />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-full text-sm sm:min-w-[860px]" data-testid="pcert-table">
                  <thead className="table-head"><tr>
                    <th className="px-3 py-2 text-start font-medium">
                      {toSend.length > 0 && <input type="checkbox" className="h-5 w-5 accent-brand-600" aria-label="Select all to send"
                        checked={toSend.every((id) => picked.includes(id))} onChange={(e) => setPicked(e.target.checked ? toSend : [])} />}
                    </th>
                    {['Payee', 'File', 'Signed', 'Version', 'Status', ''].map((x, i) => <th key={i} className="px-3 py-2 text-start font-medium">{x}</th>)}
                  </tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {rows.map((c) => (
                      <CertRow key={c.id} c={c} payees={payees.data || []} refresh={refresh} sending={send.isPending}
                        selected={picked.includes(c.id)} onSelect={(on) => setPicked((p) => (on ? [...p, c.id] : p.filter((x) => x !== c.id)))}
                        onSend={() => send.mutate([c.id])} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {payees.isError && <LoadError compact error={payees.error} onRetry={payees.refetch} fallback="Could not load the payees to match" />}
          </section>

          <section className="card p-4 space-y-2" aria-labelledby="pcert-missing-title" data-testid="pcert-missing">
            <h2 id="pcert-missing-title" className="section-title mb-0">Still Missing</h2>
            <p className="text-xs text-slate-500">Payees with TDS in {taxYearText(sel.year)} Q{sel.quarter} and no certificate here yet.</p>
            {(d.missing || []).length === 0 ? <p className="text-sm text-slate-500">No one.</p> : (
              <ul className="divide-y divide-slate-100">
                {d.missing.map((m) => (
                  <li key={m.payee_id} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    <span className="font-medium text-slate-900 break-words">{m.name}</span>
                    <span className="ms-auto tabular-nums text-slate-700" dir="ltr">TDS {inr(m.tds)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}
