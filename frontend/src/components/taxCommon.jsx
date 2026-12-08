import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, Clock, XCircle, Info, Star, Download, Loader2, FileCheck2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { blobError } from './expenseCommon'

/* Phase 14 E: what the income tax screens share (pages/MyTax.jsx, pages/TaxAdmin.jsx).
 * India only: for a Gulf company GET /api/tax/me answers { fy, applies: false }. */

// The person's declaration for a year ('' = the current one). Sidebar uses the same key to hide "My tax".
export const taxMeKey = (fy) => ['tax-me', fy || '']
export const taxMeQuery = (fy) => ({
  queryKey: taxMeKey(fy),
  queryFn: () => api.get('/api/tax/me', { params: { fy: fy || undefined } }).then((r) => r.data),
})

// The amounts the person declares (the old regime's deductions), in the order the form shows them
export const ITEMS_80C = ['80c_ppf', '80c_elss', '80c_lic', '80c_tuition', '80c_home_principal', '80c_nsc', '80c_other']
export const AMOUNT_ITEMS = [...ITEMS_80C, '80d_self', '80d_parents', '80ccd1b', '24b']
export const PROOF_ITEMS = [...AMOUNT_ITEMS, 'rent', 'prev_employer']

// The server's labels win (view.labels); these only stop a raw code showing
export const DEFAULT_LABELS = {
  '80c_ppf': 'PPF', '80c_elss': 'ELSS mutual funds', '80c_lic': 'Life insurance premium', '80c_tuition': "Children's tuition fees",
  '80c_home_principal': 'Home loan principal', '80c_nsc': 'NSC', '80c_other': 'Other 80C', '80d_self': 'Health insurance: self and family',
  '80d_parents': 'Health insurance: parents', '80ccd1b': 'NPS (own contribution)', '24b': 'Home loan interest',
  rent: 'Rent paid (HRA)', prev_employer: 'Previous employer (Form 12B)',
}
export const itemLabel = (labels, code) => labels?.[code] || DEFAULT_LABELS[code] || String(code || '').replace(/_/g, ' ')

// ₹1,50,000 (paise only when there are some)
export function rupees(n) {
  const x = Number(n) || 0
  try {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(x)
  } catch {
    return `₹${x}`
  }
}

// "2027-02-15" -> "15 Feb 2027"
export function dateText(iso) {
  if (!iso) return ''
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

// "2026-27" -> "2025-26"
export function fyBefore(fy) {
  const y = Number(String(fy || '').slice(0, 4))
  if (!y) return null
  return `${y - 1}-${String(y % 100).padStart(2, '0')}`
}
export const fyText = (fy) => (fy ? `FY ${fy}` : '')

export const REGIME_NAMES = { new: 'New Regime', old: 'Old Regime' }

/* ─────────────────────────────────────────────────────────────── proofs */

export function ProofStatusChip({ p, testid }) {
  const base = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
  if (p.status === 'accepted') {
    const part = Number(p.accepted_amount) < Number(p.amount) - 0.004
    return (
      <span className={`${base} bg-emerald-50 text-emerald-800`} data-testid={testid}>
        <CheckCircle2 size={12} aria-hidden="true" /> {part ? 'Part accepted' : 'Accepted'} <span dir="ltr">{rupees(p.accepted_amount)}</span>
      </span>
    )
  }
  if (p.status === 'rejected') {
    return <span className={`${base} bg-red-50 text-red-700`} data-testid={testid}><XCircle size={12} aria-hidden="true" /> Not accepted</span>
  }
  return <span className={`${base} bg-amber-50 text-amber-800`} data-testid={testid}><Clock size={12} aria-hidden="true" /> Waiting for HR</span>
}

// Opens a proof through the api client (it needs the sign-in header): a view for <ReceiptViewer />
export async function fetchProof(p) {
  const { data, headers } = await api.get(p.url || `/api/tax/proofs/${p.id}/file`, { responseType: 'blob' })
  return { url: URL.createObjectURL(data), type: data.type || headers?.['content-type'] || p.type, name: p.name || 'proof', title: `Proof: ${p.label || p.item}` }
}

// A file from the API saved with an <a download> (never opened by itself). Returns an error text, or ''.
export async function downloadFile(url, params, fallbackName, failText = 'Could not download the file') {
  try {
    const r = await api.get(url, { params, responseType: 'blob' })
    const name = (r.headers?.['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
    const href = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = href
    a.download = name
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(href), 30_000)
    return ''
  } catch (e) {
    return blobError(e, failText)
  }
}

/* ─────────────────────────────────────────────────────────────── the figures */

// The two regimes side by side (stacked on phones). With onPick, each card is a radio.
export function RegimeCards({ comp, value, onPick, disabled, readOnly }) {
  if (!comp?.regimes) return null
  const pick = !readOnly && onPick
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2" role={pick ? 'radiogroup' : undefined} aria-label={pick ? 'Choose your regime' : undefined}>
      {['new', 'old'].map((r) => {
        const x = comp.regimes[r] || {}
        const better = comp.better === r && Number(comp.saving) > 0
        const chosen = value === r
        const body = (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {pick && (
                <input type="radio" name="tax-regime" id={`tx-regime-${r}`} value={r} checked={chosen} disabled={disabled}
                  onChange={() => onPick(r)} className="h-5 w-5 accent-brand-600 shrink-0" />
              )}
              <span className="font-semibold text-slate-900">{REGIME_NAMES[r]}</span>
              {chosen && <span className="text-[11px] font-semibold rounded-full bg-brand-50 text-brand-700 px-2 py-0.5">{readOnly ? 'Chosen' : 'Your choice'}</span>}
              {better && (
                <span className="inline-flex items-center gap-1 text-[11px] font-semibold rounded-full bg-emerald-50 text-emerald-800 px-2 py-0.5"
                  data-testid="tax-better">
                  <Star size={11} aria-hidden="true" /> Better for you · saves <span dir="ltr">{rupees(comp.saving)}</span>
                </span>
              )}
            </div>
            <dl className="mt-2 grid grid-cols-2 gap-2 text-sm">
              <div>
                <dt className="text-xs text-slate-500">Tax for the year</dt>
                <dd className="font-semibold tabular-nums text-slate-900" dir="ltr" data-testid={`tax-annual-${r}`}>{rupees(x.annual_tax)}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">TDS a month{x.months_left ? ` (${x.months_left} left)` : ''}</dt>
                <dd className="font-semibold tabular-nums text-slate-900" dir="ltr">{rupees(x.monthly_tds)}</dd>
              </div>
            </dl>
          </>
        )
        const cls = `card block p-3 ${chosen ? 'border-brand-500 ring-1 ring-brand-500' : ''} ${pick && !disabled ? 'cursor-pointer hover:border-brand-300' : ''} ${pick && disabled && !chosen ? 'opacity-70' : ''}`
        return pick ? (
          <label key={r} htmlFor={`tx-regime-${r}`} className={`${cls} min-h-11`} data-testid={`tax-regime-${r}`}>{body}</label>
        ) : (
          <div key={r} className={cls} data-testid={`tax-regime-${r}`}>{body}</div>
        )
      })}
      {Number(comp.saving) === 0 && (
        <p className="sm:col-span-2 text-xs text-slate-500">The tax is the same in both regimes with what is saved now.</p>
      )}
    </div>
  )
}

function Row({ label, value, sub, strong, minus, testid }) {
  return (
    <div className={`flex items-start justify-between gap-3 py-1.5 ${strong ? 'font-semibold text-slate-900' : 'text-slate-700'}`}>
      <dt className="min-w-0 break-words">{label}{sub && <span className="block text-xs font-normal text-slate-500">{sub}</span>}</dt>
      <dd className="tabular-nums whitespace-nowrap shrink-0" dir="ltr" data-testid={testid}>{minus ? '− ' : ''}{value}</dd>
    </div>
  )
}

// "Your tax this year" for one regime: income, deductions (declared vs counted), taxable, tax, TDS
export function Breakdown({ comp, regime }) {
  const x = comp?.regimes?.[regime]
  if (!x) return null
  const salary = Math.max(0, Number(x.annual_gross || 0) - Number(x.other_income || 0))
  return (
    <div data-testid="tax-breakdown">
      <p className="text-xs text-slate-500 mb-1">{REGIME_NAMES[regime]}, worked out in {monthLabel(comp.as_of)}. The rest of the year is estimated from your salary.</p>
      <dl className="divide-y divide-slate-100 text-sm">
        <Row label="Salary here (for the year)" value={rupees(salary)} />
        {Number(x.other_income) > 0 && <Row label="Previous employer's salary" value={rupees(x.other_income)} />}
        <Row label="Standard deduction" value={rupees(x.standard_deduction)} minus />
        {(x.lines || []).map((l) => (
          <Row key={l.code} label={l.label} minus value={rupees(l.counted)}
            sub={`Declared ${rupees(l.declared)}${l.limit != null ? ` · limit ${rupees(l.limit)}` : ''}${Number(l.counted) < Number(l.declared) - 0.004 ? ' · counted less' : ''}`} />
        ))}
        {regime === 'new' && <Row label="Investments and rent" value="Not counted" sub="Only the old regime counts them" />}
        <Row label="Taxable income" value={rupees(x.taxable)} strong testid="tax-taxable" />
        <Row label="Tax for the year (with cess)" value={rupees(x.annual_tax)} strong testid="tax-annual" />
        <Row label="TDS taken so far" value={rupees(x.tds_so_far)} minus />
        {Number(x.prior_tds) > 0 && <Row label="TDS at the previous employer" value={rupees(x.prior_tds)} minus />}
        <Row label="Months left (with this one)" value={String(x.months_left ?? '')} />
        <Row label="TDS a month from now" value={rupees(x.monthly_tds)} strong testid="tax-monthly-tds" />
      </dl>
      {(x.to_confirm || comp.proven_only) && (
        <ul className="mt-2 space-y-1 text-xs text-slate-600">
          {comp.proven_only && <li className="flex gap-1.5"><Info size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> Only the proofs HR accepted count now.</li>}
          {x.to_confirm && <li className="flex gap-1.5"><Info size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> This year's tax rates are not confirmed by an advisor yet: the figures may change a little.</li>}
        </ul>
      )}
    </div>
  )
}

// "2026-11" -> "Nov 2026"
export function monthLabel(ym) {
  const m = /^(\d{4})-(\d{1,2})/.exec(String(ym || ''))
  if (!m) return 'this month'
  return new Date(Number(m[1]), Number(m[2]) - 1, 15).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })
}

// The person's choices, read-only (HR's declaration page)
export function ChoicesSummary({ d }) {
  const items = d.items || {}
  const rent = d.rent
  const prev = d.prev_employer
  const codes = AMOUNT_ITEMS.filter((k) => Number(items[k]) > 0)
  return (
    <div className="space-y-3 text-sm" data-testid="taxdecl-choices">
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Declared</h3>
        {codes.length ? (
          <dl className="divide-y divide-slate-100">
            {codes.map((k) => <Row key={k} label={itemLabel(d.labels, k)} value={rupees(items[k])} />)}
          </dl>
        ) : <p className="text-slate-500 py-1">No investments declared.</p>}
        {(d.senior_self || d.senior_parents) && (
          <p className="text-xs text-slate-600 mt-1">60 or over: {[d.senior_self && 'self', d.senior_parents && 'parents'].filter(Boolean).join(', ')}</p>
        )}
      </div>
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Rent</h3>
        {rent ? (
          <p className="text-slate-700 break-words">
            <span dir="ltr">{rupees(rent.monthly)}</span> a month × {rent.months} months{rent.metro ? ' · metro city' : ''} · landlord {rent.landlord_name}
            {rent.landlord_pan && <> · PAN <span className="font-mono" dir="ltr">{rent.landlord_pan}</span></>}
            {rent.address && <span className="block text-xs text-slate-500">{rent.address}</span>}
          </p>
        ) : <p className="text-slate-500">No rent declared.</p>}
      </div>
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Previous Employer This Year</h3>
        {prev ? (
          <p className="text-slate-700 break-words">
            {prev.name}{prev.tan && <> · TAN <span className="font-mono" dir="ltr">{prev.tan}</span></>} · salary <span dir="ltr">{rupees(prev.income)}</span> · TDS <span dir="ltr">{rupees(prev.tds)}</span>
            {Number(prev.pf) > 0 && <> · PF <span dir="ltr">{rupees(prev.pf)}</span></>}{Number(prev.pt) > 0 && <> · PT <span dir="ltr">{rupees(prev.pt)}</span></>}
          </p>
        ) : <p className="text-slate-500">None.</p>}
      </div>
    </div>
  )
}

export function DeclStatusChip({ status, testid }) {
  const sent = status === 'submitted'
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${sent ? 'bg-sky-50 text-sky-700' : 'bg-slate-100 text-slate-700'}`}
      data-testid={testid}>
      {sent ? <CheckCircle2 size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />} {sent ? 'Sent to HR' : 'Draft'}
    </span>
  )
}

/* ─────────────────────────────────────────────────────────────── TDS certificates */

// Tax year 2026 -> "2026-27"; Form 130 from 2026-27 (Income-tax Act 2025), Form 16 before
export const taxYearText = (y) => `${y}-${String((Number(y) + 1) % 100).padStart(2, '0')}`
export const certForm = (y) => (Number(y) >= 2026 ? '130' : '16')

export function SignedChip({ signed, testid }) {
  return signed ? (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap bg-emerald-50 text-emerald-800" data-testid={testid}>
      <CheckCircle2 size={12} aria-hidden="true" /> Signed
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800" data-testid={testid}>
      Not signed — signing is optional
    </span>
  )
}

// The person's published certificates (My Tax, and alumni)
export function MyCertificates() {
  const q = useQuery({ queryKey: ['tax-my-certs'], queryFn: () => api.get('/api/tax/me/certificates').then((r) => r.data) })
  const [busy, setBusy] = useState(null)
  const download = async (c) => {
    setBusy(c.id)
    const err = await downloadFile(`/api/tax/me/certificates/${c.id}/file`, undefined, `Form${c.form}_${c.year}.pdf`, 'Could not download the certificate')
    setBusy(null)
    if (err) toast.error(err)
  }
  const rows = q.data || []
  return (
    <section className="card p-4 sm:p-5 space-y-2" aria-labelledby="my-certs-title" data-testid="my-certs">
      <h2 id="my-certs-title" className="text-base font-semibold text-slate-900 flex items-center gap-2">
        <FileCheck2 size={18} className="text-brand-600" aria-hidden="true" /> Your TDS Certificates
      </h2>
      {q.isLoading ? <p className="text-sm text-slate-500 flex items-center gap-2" role="status"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your certificates" testId="my-certs-load-error" />
      ) : !rows.length ? (
        <EmptyState compact icon={FileCheck2} title="No Certificates Yet" text="Your employer publishes it here after filing (due 15 June)." testid="my-certs-empty" />
      ) : (
        <ul className="divide-y divide-slate-100">
          {rows.map((c) => (
            <li key={c.id} className="py-2 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`my-cert-${c.id}`}>
              <div className="min-w-0 flex-1 flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium text-slate-900">Form {c.form} · {c.year}</span>
                {c.signed && <SignedChip signed />}
                {c.published_at && <span className="text-xs text-slate-500">{dateText(c.published_at)}</span>}
              </div>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" disabled={busy === c.id}
                onClick={() => download(c)} aria-label={`Download Form ${c.form} for ${c.year}`} data-testid={`my-cert-download-${c.id}`}>
                {busy === c.id ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />} Download
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
