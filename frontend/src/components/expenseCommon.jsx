import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Download, ExternalLink, Loader2, ScanLine, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { money } from '../services/money'

/* Phase 14 A: what the expense screens share (pages/Expenses.jsx, ExpenseClaim.jsx, ExpenseTrip.jsx,
 * components/ExpensePolicy.jsx). The server's labels (GET /api/expenses/meta) win over these;
 * these only stop a slow meta call showing raw keys. */

export const DEFAULT_EXPENSE_META = {
  categories: {
    travel: 'Travel (Tickets)', local_conveyance: 'Local Conveyance', mileage: 'Own Vehicle (km)', food: 'Food', lodging: 'Lodging',
    mobile_internet: 'Mobile / Internet', medical: 'Medical', other: 'Other',
  },
  modes: { air: 'Air', train: 'Train', bus: 'Bus', car: 'Car / Taxi', own_vehicle: 'Own Vehicle', other: 'Other' },
  vehicles: { car: 'Car', two_wheeler: 'Two-Wheeler' },
  claim_statuses: {
    draft: 'Draft', submitted: 'With the manager', pending_hr: 'With HR / Finance', approved: 'Approved', paid: 'Paid',
    rejected: 'Sent back', cancelled: 'Cancelled',
  },
  trip_statuses: {
    submitted: 'With the manager', pending_hr: 'With HR / Finance', approved: 'Approved', closed: 'Closed',
    rejected: 'Not approved', cancelled: 'Cancelled',
  },
}
export const CATEGORY_KEYS = Object.keys(DEFAULT_EXPENSE_META.categories)

export function useExpenseMeta() {
  const q = useQuery({
    queryKey: ['expense-meta'],
    queryFn: () => api.get('/api/expenses/meta').then((r) => r.data),
    staleTime: 600_000,
  })
  return useMemo(() => {
    const m = q.data || {}
    return Object.fromEntries(Object.keys(DEFAULT_EXPENSE_META).map((k) => [k, { ...DEFAULT_EXPENSE_META[k], ...(m[k] || {}) }]))
  }, [q.data])
}

// The limits that apply to me (for the line form's hints and the mileage amount)
export function useMyPolicy(enabled = true) {
  return useQuery({
    queryKey: ['expense-my-policy'],
    queryFn: () => api.get('/api/expenses/my-policy').then((r) => r.data),
    staleTime: 300_000,
    enabled,
  })
}

// After a claim or trip changed: everything that shows one refreshed
export const EXPENSE_KEYS = [['expense-claims'], ['expense-claim'], ['trips'], ['trip'], ['inbox'], ['inbox-count']]
export function useExpenseRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of EXPENSE_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

/* ─────────────────────────────────────────────────────────────── statuses */

const CLAIM_TONE = {
  draft: 'bg-slate-100 text-slate-700', submitted: 'bg-sky-50 text-sky-700', pending_hr: 'bg-violet-50 text-violet-700',
  approved: 'bg-emerald-50 text-emerald-700', paid: 'bg-emerald-100 text-emerald-800', rejected: 'bg-red-50 text-red-700',
  cancelled: 'bg-slate-100 text-slate-500',
}
const TRIP_TONE = {
  submitted: 'bg-sky-50 text-sky-700', pending_hr: 'bg-violet-50 text-violet-700', approved: 'bg-emerald-50 text-emerald-700',
  closed: 'bg-slate-100 text-slate-700', rejected: 'bg-red-50 text-red-700', cancelled: 'bg-slate-100 text-slate-500',
}
const nice = (s) => String(s || '').replace(/_/g, ' ')

export function ClaimStatusBadge({ status, meta, testid }) {
  const label = meta?.claim_statuses?.[status] || DEFAULT_EXPENSE_META.claim_statuses[status] || nice(status)
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${CLAIM_TONE[status] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{label}</span>
}

export function TripStatusBadge({ status, meta, testid }) {
  const label = meta?.trip_statuses?.[status] || DEFAULT_EXPENSE_META.trip_statuses[status] || nice(status)
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${TRIP_TONE[status] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{label}</span>
}

export const categoryLabel = (meta, k) => meta?.categories?.[k] || DEFAULT_EXPENSE_META.categories[k] || nice(k)

// "2026-10" -> "Oct 2026"
export function monthText(ym) {
  const m = /^(\d{4})-(\d{1,2})/.exec(String(ym || ''))
  if (!m) return ''
  return new Date(Number(m[1]), Number(m[2]) - 1, 15).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
}

// a server timestamp -> "28 Nov 2026" (the viewer's day)
export function paidDay(iso) {
  if (!iso) return ''
  const s = String(iso)
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) || s.length <= 10 ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

// When the approved money reaches the person
export function payText(c) {
  if (!c) return ''
  if (c.status === 'paid') {
    if (c.paid_via === 'now' || c.paid_via === 'outside') {
      const ref = c.payment_ref && c.payment_ref !== 'outside' ? ` (ref ${c.payment_ref})` : ''
      return `Paid now on ${paidDay(c.paid_at)}${ref}`
    }
    if (c.paid_via === 'settlement') return 'Paid in the final settlement'
    if (c.paid_via === 'advance' || !(Number(c.payable) > 0)) return 'Covered by the travel advance: nothing more to pay'
    return c.payroll_month ? `Paid with the ${monthText(c.payroll_month)} salary` : 'Paid'
  }
  if (c.status === 'approved') {
    if (c.pay_now) return 'Will be paid to your bank account soon'
    return c.payroll_month ? `In the ${monthText(c.payroll_month)} salary` : 'Comes with your next salary'
  }
  return ''
}

// "How paid" on HR's lists: Now / Salary / Settlement / Advance
export function howPaid(c) {
  if (!c || (c.status !== 'approved' && c.status !== 'paid')) return ''
  if (c.status === 'approved') return c.pay_now ? 'Now' : 'Salary'
  return { now: 'Now', outside: 'Now', payroll: 'Salary', settlement: 'Settlement', advance: 'Advance' }[c.paid_via] || 'Salary'
}

export const fmtMoney = (n, cur) => money(Number(n) || 0, cur || 'INR')

/* ─────────────────────────────────────────────────────────────── errors */

// Field errors the form shows next to its inputs; the rest as one line (and a toast)
export function splitErrors(e, shown, fallback) {
  const fe = fieldErrors(e)
  const text = errorText(e, fallback)
  const hidden = Object.keys(fe).filter((k) => !(typeof shown === 'function' ? shown(k) : shown.includes(k)))
  return { fields: fe, text: Object.keys(fe).length && !hidden.length ? '' : text, toast: text }
}

// Every message of a problem answer (a claim refused for several policy rules lists them all)
export function problemMessages(e, fallback) {
  const list = e?.response?.data?.errors
  const msgs = Array.isArray(list) ? list.map((x) => String(x?.message || '').replace(/^value error,\s*/i, '').trim()).filter(Boolean) : []
  return msgs.length ? [...new Set(msgs)] : [errorText(e, fallback)]
}

export function FormError({ text, testid }) {
  if (!text) return null
  return (
    <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid={testid}>
      <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{text}</span>
    </p>
  )
}

// A file answer that failed is a Blob too: read it back as JSON so errorText can say why
export async function blobError(e, fallback) {
  const body = e?.response?.data
  if (body && typeof Blob !== 'undefined' && body instanceof Blob) {
    try { e.response.data = JSON.parse(await body.text()) } catch { /* not JSON */ }
  }
  return errorText(e, fallback)
}

/* ─────────────────────────────────────────────────────────────── receipts */

export const MAX_RECEIPT = 8 * 1024 * 1024
const RECEIPT_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf']
const mb = (n) => (n / (1024 * 1024)).toFixed(1)

// The same rules (and words) as the server: a photo or a PDF, at most 8 MB
export function receiptProblem(file) {
  if (!file) return 'Choose a photo or a PDF.'
  if (!file.size) return 'The file is empty.'
  if (file.size > MAX_RECEIPT) return `The file is over 8 MB (${mb(file.size)} MB). Take the photo again, or send a smaller PDF.`
  const type = String(file.type || '').toLowerCase()
  const byName = /\.(jpe?g|png|webp|pdf)$/i.test(file.name || '')
  if (type ? !RECEIPT_TYPES.includes(type) : !byName) return 'A photo (JPG, PNG, WebP) or a PDF, please.'
  return ''
}

// Opens a receipt through the api client (it needs the sign-in header): { url, type, name }
export async function fetchReceipt(line) {
  const { data, headers } = await api.get(line.receipt?.url || `/api/expenses/lines/${line.id}/receipt`, { responseType: 'blob' })
  return { url: URL.createObjectURL(data), type: data.type || headers?.['content-type'] || line.receipt?.type, name: line.receipt?.name || 'receipt' }
}

export function ReceiptViewer({ view, onClose }) {
  const closeRef = useRef(null)
  useEffect(() => {
    const before = document.activeElement
    closeRef.current?.focus()
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); before?.focus?.() }
  }, [onClose])
  useEffect(() => () => { if (view?.url) setTimeout(() => URL.revokeObjectURL(view.url), 30_000) }, [view?.url])
  const image = /^image\//.test(view.type || '')
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-3xl max-h-[90dvh] flex flex-col" role="dialog" aria-modal="true"
        aria-labelledby="receipt-title" data-testid="receipt-viewer">
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-slate-100">
          <h2 id="receipt-title" className="text-base font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{view.title}</h2>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Close the receipt" data-testid="receipt-close"
            className="p-2 -me-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center shrink-0">
            <X size={18} />
          </button>
        </div>
        <div className="p-3 flex-1 min-h-0 overflow-auto space-y-3">
          {image ? (
            <img src={view.url} alt={view.title} className="block max-h-[70vh] max-w-full mx-auto object-contain rounded-lg" data-testid="receipt-image" />
          ) : (
            <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">This is a PDF ({view.name}). Open it in a new tab or download it.</p>
          )}
          <div className="flex flex-col sm:flex-row gap-2">
            <a href={view.url} target="_blank" rel="noopener noreferrer" className="btn-secondary min-h-11 sm:min-h-0 justify-center">
              <ExternalLink size={15} aria-hidden="true" /> Open in a New Tab
            </a>
            <a href={view.url} download={view.name || 'receipt'} className="btn-secondary min-h-11 sm:min-h-0 justify-center">
              <Download size={15} aria-hidden="true" /> Download
            </a>
          </div>
        </div>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── 34 A: scan a bill */

// A photo or PDF of a bill: a new expense now, the AI fills it after (POST /api/expenses/scan-bill)
export function ScanBill({ claimId, onDone, className = '', testid = 'exp-scan-bill' }) {
  const [err, setErr] = useState('')
  const scan = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file, file.name || 'bill')
      if (claimId) fd.append('claim_id', String(claimId))
      return api.post('/api/expenses/scan-bill', fd).then((r) => r.data)
    },
    onSuccess: (data) => { setErr(''); toast.success('Bill added. Reading it…'); onDone?.(data) },
    onError: (e) => { const t = errorText(e, 'Could not add the bill'); setErr(t); toast.error(t) },
  })
  const pick = (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    const bad = receiptProblem(file)
    if (bad) { setErr(bad); toast.error(bad); return }
    setErr('')
    scan.mutate(file)
  }
  const id = `${testid}-input`
  return (
    <div className={className}>
      <input id={id} type="file" accept="image/*,application/pdf" className="sr-only peer/scan" onChange={pick} disabled={scan.isPending}
        data-testid={id} aria-label="Scan a bill: a photo or a PDF. The AI reads it and makes a new expense." />
      <label htmlFor={id} data-testid={testid}
        className={`btn-secondary w-full min-h-11 sm:min-h-0 justify-center cursor-pointer peer-focus-visible/scan:ring-2 peer-focus-visible/scan:ring-brand-500 ${scan.isPending ? 'opacity-60 pointer-events-none' : ''}`}>
        {scan.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ScanLine size={15} aria-hidden="true" />} Scan a Bill
      </label>
      {scan.isPending && <p className="text-xs text-slate-600 mt-1" role="status">Uploading…</p>}
      {err && <p className="text-xs text-red-700 mt-1" role="alert" data-testid={`${testid}-error`}>{err}</p>}
    </div>
  )
}

const CHECK_NAMES = { amount: 'amount', merchant: 'shop', date: 'date', category: 'category', description: 'what it was for' }

// The approvers' badges: computed by the server, nothing is blocked
export function BillChecks({ ln }) {
  if (!ln.bill_checks?.length) return null
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Checks on the bill" data-testid={`line-bill-checks-${ln.id}`}>
      {ln.bill_checks.map((b) => (
        <li key={b.code} className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-900"
          title={b.detail} data-testid={`line-check-${b.code}-${ln.id}`}>
          <AlertTriangle size={11} aria-hidden="true" /> {b.label}<span className="sr-only">: {b.detail}</span>
        </li>
      ))}
    </ul>
  )
}

// What the AI read on the bill: "Reading the bill…", "Could not read", or the fields to check and the text
export function BillRead({ ln, currency }) {
  const o = ln.ocr
  if (!o) return null
  if (o.status === 'pending') {
    return (
      <p className="text-xs text-sky-800 inline-flex items-center gap-1.5" role="status" data-testid={`line-ocr-pending-${ln.id}`}>
        <Loader2 size={12} className="animate-spin" aria-hidden="true" /> Reading the bill…{o.note ? ` ${o.note}` : ''}
      </p>
    )
  }
  if (o.status === 'failed') {
    return <p className="text-xs text-red-700" data-testid={`line-ocr-failed-${ln.id}`}>{o.note || 'Could not read: fill it by hand'}</p>
  }
  const r = o.read || {}
  const bits = [
    r.total != null ? money(r.total, r.currency || currency) : null, r.date ? fmtIsoDay(r.date) : null,
    r.tax_id ? `Tax no. ${r.tax_id}` : null, r.tax_amount != null ? `tax ${money(r.tax_amount, r.currency || currency)}` : null,
  ].filter(Boolean)
  return (
    <div className="space-y-1 text-xs" data-testid={`line-ocr-${ln.id}`}>
      {o.check?.length > 0 && (
        <p className="text-amber-800 font-medium" data-testid={`line-ocr-check-${ln.id}`}>
          Read from a photo: check it ({o.check.map((k) => CHECK_NAMES[k] || k).join(', ')})
        </p>
      )}
      {o.note && <p className="text-slate-700">{o.note}</p>}
      {bits.length > 0 && <p className="text-slate-500"><span dir="ltr">On the bill: {bits.join(' · ')}</span></p>}
      {o.text && (
        <details>
          <summary className="cursor-pointer text-brand-700 min-h-11 sm:min-h-0 inline-flex items-center">The text read from the bill</summary>
          <pre className="relative mt-1 whitespace-pre-wrap break-words rounded bg-slate-50 p-2 text-[11px] text-slate-700 max-h-60 overflow-auto"
            data-testid={`line-ocr-text-${ln.id}`}>{o.text}</pre>
        </details>
      )}
    </div>
  )
}

const fmtIsoDay = (iso) => {
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
}
