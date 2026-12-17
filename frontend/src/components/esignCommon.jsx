import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { FileSignature, Info, Plus } from 'lucide-react'
import api from '../services/api'
import { blobError } from './expenseCommon'
import { say } from '../services/errors'
import { checkField } from '../services/validate'
import { FieldError, errProps, fmtDay, personText, usePeople } from './journeyCommon'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { LANGS, langLabel } from '../i18n/langs'

/* Roadmap 28 R: what the agreement (e-sign) screens share: pages/Agreements.jsx, AgreementWizard.jsx,
 * AgreementRequest.jsx, the "To sign" tab of My documents, and the shortcuts on joiners, payees and employees. */

export const STATUS = {
  draft: ['Draft', 'bg-slate-100 text-slate-700'],
  sent: ['Sent', 'bg-sky-50 text-sky-700'],
  partly_signed: ['Partly signed', 'bg-violet-50 text-violet-700'],
  completed: ['Completed', 'bg-emerald-100 text-emerald-800'],
  declined: ['Declined', 'bg-red-50 text-red-700'],
  expired: ['Expired', 'bg-amber-50 text-amber-800'],
  cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}
export const STATUS_ORDER = ['draft', 'sent', 'partly_signed', 'completed', 'declined', 'expired', 'cancelled']
export const SIGNER_STATUS = {
  pending: ['Not yet', 'bg-slate-100 text-slate-600'],
  waiting: ['Waiting to sign', 'bg-sky-50 text-sky-700'],
  signed: ['Signed', 'bg-emerald-100 text-emerald-800'],
  declined: ['Declined', 'bg-red-50 text-red-700'],
  replaced: ['Replaced', 'bg-slate-100 text-slate-500'],
  copy_later: ['Copy After Signing', 'bg-slate-100 text-slate-600'],   // 48 B10
  copy_sent: ['Copy Sent', 'bg-emerald-100 text-emerald-800'],
  copy_kept: ['Copy Not Sent', 'bg-amber-50 text-amber-800'],
}
export const ROLES = [['signer', 'Signs'], ['company', 'Signs for the company'], ['copy', 'Gets a copy']]
export const ROLE_LABEL = Object.fromEntries(ROLES)
export const PARTIES = [['employee', 'Employee'], ['candidate', 'Joiner'], ['payee', 'Payee (contractor / vendor)'], ['outside', 'Someone outside']]
export const PARTY_LABEL = Object.fromEntries(PARTIES)
export const LANGUAGES = LANGS.map((l) => [l.code, langLabel(l.code)])
export const VERIFIED = { sign_in: 'Signed in to the app', code_phone: 'Code to the phone', code_email: 'Code to the email' }
export const EVENT_LABEL = {
  created: 'Draft made', sent: 'Sent', notified: 'Told to sign', opened: 'Link opened', code_sent: 'Code sent',
  code_verified: 'Code entered', signed: 'Signed', declined: 'Declined', reminded: 'Reminded', replaced: 'Signer replaced',
  cancelled: 'Cancelled', completed: 'Signed by everyone', expired: 'Expired',
}
export const DEFAULT_KINDS = [['nda', 'NDA'], ['contract', 'Employment contract'], ['service_agreement', 'Service agreement'],
  ['consultant_agreement', 'Consultant agreement'], ['addendum', 'Addendum / amendment'], ['other', 'Other']]
export const PLACEHOLDER = /\{\{\s*([a-z0-9_]+)(?::(\d+))?\s*\}\}/g

// The fields ({{name}}) and signature spots ({{signature:1}}) in a template's text, as the server reads them
export function fieldsIn(html) {
  const fields = []
  const spots = new Set()
  for (const m of String(html || '').matchAll(PLACEHOLDER)) {
    if (m[1] === 'signature') { if (m[2]) spots.add(Number(m[2])) } else if (!fields.includes(m[1])) fields.push(m[1])
  }
  return { fields, spots: [...spots].sort((a, b) => a - b) }
}
export const fieldLabel = (meta, k) => meta?.auto_fields?.[k] || String(k).replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

export function useEsignMeta() {
  const q = useQuery({ queryKey: ['agreements-meta'], queryFn: () => api.get('/api/agreements/meta').then((r) => r.data), staleTime: 600_000 })
  const m = q.data || {}
  return {
    query: q,
    kinds: m.kinds?.length ? m.kinds.map((k) => [k.kind, k.label]) : DEFAULT_KINDS,
    starters: m.starters || [],
    auto_fields: m.auto_fields || {},
    legal_notes: m.legal_notes || [],
    max_many: m.max_many || 500,
  }
}

export function LegalNotes({ notes, testid = 'ag-legal' }) {
  if (!notes?.length) return null
  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900 space-y-1" role="note" data-testid={testid}>
      <p className="font-medium flex items-center gap-1.5"><Info size={15} aria-hidden="true" /> What this signature is, and what it is not for</p>
      <ul className="list-disc ps-5 space-y-0.5 text-xs">{notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </div>
  )
}

export function StatusBadge({ status, testid }) {
  const [label, tone] = STATUS[status] || [String(status || '').replace(/_/g, ' '), 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{label}</span>
}
export function SignerBadge({ status, testid }) {
  const [label, tone] = SIGNER_STATUS[status] || [status, 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{label}</span>
}
export const signedText = (r) => `${r.signed || 0} of ${r.to_sign || 0} signed`

// A PDF from an authorised route, saved as a file
export async function downloadPdf(url, name, config = {}) {
  try {
    const res = await api.get(url, { responseType: 'blob', ...config })
    const cd = String(res.headers?.['content-disposition'] || '')
    const file = cd.match(/filename="?([^";]+)"?/)?.[1] || name || 'document.pdf'
    const href = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
    const a = document.createElement('a')
    a.href = href
    a.download = file
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
    return ''
  } catch (e) {
    return blobError(e, say('err.download', 'Could not download the PDF'))
  }
}

/* ─────────────────────────────────────────────────────────────── a signer row (the wizard, replace a signer) */

export const emptySigner = (over = {}) => ({ party: 'employee', role: 'signer', employee_id: '', candidate_id: '', payee_id: '', name: '', phone: '', email: '', language: 'en', boxes: [], ...over })

export const signerRow = (s) => emptySigner({
  party: s.party || 'outside', role: s.role || 'signer', employee_id: s.employee_id ? String(s.employee_id) : '',
  candidate_id: s.candidate_id ? String(s.candidate_id) : '', payee_id: s.payee_id ? String(s.payee_id) : '',
  name: s.party === 'outside' ? s.name || '' : '', phone: s.party === 'outside' ? s.phone || '' : '', email: s.party === 'outside' ? s.email || '' : '',
  language: s.language || 'en', boxes: s.boxes || [], shownName: s.name,
})

export function signerBody(r) {
  const party = r.role === 'company' ? 'employee' : r.party
  const out = { party, role: r.role, boxes: r.role === 'copy' ? [] : (r.boxes || []) }
  if (party === 'employee') out.employee_id = Number(r.employee_id) || null
  if (party === 'candidate') out.candidate_id = Number(r.candidate_id) || null
  if (party === 'payee') { out.payee_id = Number(r.payee_id) || null; out.language = r.language || 'en' }
  if (party === 'outside') Object.assign(out, { name: r.name.trim(), phone: r.phone.trim() || null, email: r.email.trim() || null, language: r.language || 'en' })
  return out
}

// What is missing on a row before it can be saved ({} when fine)
export function signerProblems(r) {
  const party = r.role === 'company' ? 'employee' : r.party
  const e = {}
  if (party === 'employee' && !r.employee_id) e.who = r.role === 'company' ? 'Choose who signs for the company' : 'Choose the employee'
  if (party === 'candidate' && !r.candidate_id) e.who = 'Choose the joiner'
  if (party === 'payee' && !r.payee_id) e.who = 'Choose the payee'
  if (party === 'outside') {
    if (r.name.trim().length < 2) e.name = 'Their full name'
    if (r.email.trim() && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(r.email.trim())) e.email = "The email doesn't look right"
    if (r.role !== 'copy' && !r.phone.trim() && !r.email.trim()) e.phone = 'A phone or an email, for the link and the code'
    else if (checkField(r.phone, { pattern: 'phone' })) e.phone = checkField(r.phone, { pattern: 'phone' })
  }
  return e
}

export function useSignerLookups(enabled = true) {
  const people = usePeople(enabled)
  const joiners = useQuery({
    queryKey: ['candidates', 'esign-open'],
    queryFn: () => api.get('/api/candidates', { params: { status: 'all' } }).then((r) => r.data?.items || []),
    enabled, staleTime: 60_000,
  })
  const payees = useQuery({ queryKey: ['payees', 'true'], queryFn: () => api.get('/api/payees', { params: { active: true } }).then((r) => r.data), enabled, staleTime: 60_000 })
  return { people, joiners, payees }
}

export function nameOf(lookups, r) {
  const party = r.role === 'company' ? 'employee' : r.party
  if (party === 'employee') return (lookups.people.data || []).find((p) => String(p.id) === String(r.employee_id))?.name || r.shownName || ''
  if (party === 'candidate') return (lookups.joiners.data || []).find((p) => String(p.id) === String(r.candidate_id))?.name || r.shownName || ''
  if (party === 'payee') return (lookups.payees.data || []).find((p) => String(p.id) === String(r.payee_id))?.name || r.shownName || ''
  return r.name || r.shownName || ''
}

/* The inputs of one signer: role, kind of person and who. errors: {who, name, phone, email} */
export function SignerFields({ row, onChange, lookups, idp, errors = {}, disabled, fixedRole = false }) {
  const set = (k) => (e) => onChange({ ...row, [k]: e.target.value })
  const party = row.role === 'company' ? 'employee' : row.party
  const sel = 'input min-h-11 sm:min-h-0'
  const pick = (list, key, label, testid, loading) => (
    <div className="min-w-0">
      <label className="label label-req" htmlFor={`${idp}-who`}>{label}</label>
      <select id={`${idp}-who`} className={sel} value={row[key]} onChange={set(key)} disabled={disabled || loading} {...errProps(`${idp}-who`, errors.who)} data-testid={testid}>
        <option value="">{loading ? 'Loading…' : 'Choose…'}</option>
        {list.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}{p.designation ? ` · ${p.designation}` : ''}</option>)}
        {row[key] && !loading && !list.some((p) => String(p.id) === String(row[key])) && <option value={row[key]}>{row.shownName || `#${row[key]}`}</option>}
      </select>
      <FieldError id={`${idp}-who-error`} text={errors.who} />
    </div>
  )
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
      {!fixedRole && (
        <div>
          <label className="label" htmlFor={`${idp}-role`}>Role</label>
          <select id={`${idp}-role`} className={sel} value={row.role} disabled={disabled} data-testid={`${idp}-role`}
            onChange={(e) => onChange({ ...row, role: e.target.value, party: e.target.value === 'company' ? 'employee' : row.party })}>
            {ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
      )}
      <div>
        <label className="label" htmlFor={`${idp}-party`}>Who is it</label>
        <select id={`${idp}-party`} className={sel} value={party} onChange={set('party')} disabled={disabled || row.role === 'company'} data-testid={`${idp}-party`}
          aria-describedby={row.role === 'company' ? `${idp}-party-hint` : undefined}>
          {PARTIES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        {row.role === 'company' && <p id={`${idp}-party-hint`} className="text-xs text-slate-500 mt-1">The company signs through an employee (a director or HR).</p>}
      </div>
      {party === 'employee' && pick(lookups.people.data || [], 'employee_id', row.role === 'company' ? 'Signs for the company' : 'Employee', `${idp}-employee`, lookups.people.isLoading)}
      {party === 'candidate' && pick(lookups.joiners.data || [], 'candidate_id', 'Joiner', `${idp}-candidate`, lookups.joiners.isLoading)}
      {party === 'payee' && pick(lookups.payees.data || [], 'payee_id', 'Payee', `${idp}-payee`, lookups.payees.isLoading)}
      {party === 'outside' && (
        <>
          <div className="min-w-0">
            <label className="label label-req" htmlFor={`${idp}-name`}>Full name</label>
            <input id={`${idp}-name`} className={sel} maxLength={120} autoComplete="off" value={row.name} onChange={set('name')} disabled={disabled}
              {...errProps(`${idp}-name`, errors.name)} data-testid={`${idp}-name`} />
            <FieldError id={`${idp}-name-error`} text={errors.name} />
          </div>
          <div className="min-w-0">
            <label className="label" htmlFor={`${idp}-phone`}>Mobile number</label>
            <input id={`${idp}-phone`} type="tel" inputMode="tel" dir="ltr" className={`${sel} text-start`} maxLength={20} placeholder="+91 98765 43210" value={row.phone}
              onChange={set('phone')} disabled={disabled} {...errProps(`${idp}-phone`, errors.phone)} data-testid={`${idp}-phone`} />
            <FieldError id={`${idp}-phone-error`} text={errors.phone} />
          </div>
          <div className="min-w-0">
            <label className="label" htmlFor={`${idp}-email`}>Email<span className="font-normal text-slate-400"> (optional with a phone)</span></label>
            <input id={`${idp}-email`} type="email" dir="ltr" className={`${sel} text-start`} maxLength={120} value={row.email} onChange={set('email')} disabled={disabled}
              {...errProps(`${idp}-email`, errors.email)} data-testid={`${idp}-email`} />
            <FieldError id={`${idp}-email-error`} text={errors.email} />
          </div>
        </>
      )}
      {(party === 'outside' || party === 'payee') && (
        <div>
          <label className="label" htmlFor={`${idp}-language`}>Messages and the page in</label>
          <select id={`${idp}-language`} className={sel} value={row.language} onChange={set('language')} disabled={disabled}>
            {LANGUAGES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── shortcuts: one person's requests */

const PARAM = { employee: 'employee_id', candidate: 'candidate_id', payee: 'payee_id' }

export function AgreementsFor({ party, id, title = 'Documents to Sign', newLabel = 'Send a Document to Sign', testid = 'agreements-for' }) {
  const key = PARAM[party]
  const q = useQuery({
    queryKey: ['agreements', 'for', party, String(id)],
    queryFn: () => api.get('/api/agreements', { params: { [key]: id, limit: 50 } }).then((r) => r.data?.items || []),
    enabled: !!id,
  })
  const rows = q.data || []
  return (
    <section className="card p-4 space-y-3" aria-labelledby={`${testid}-title`} data-testid={testid}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={`${testid}-title`} className="section-title mb-0 flex items-center gap-2"><FileSignature size={16} className="text-brand-600" aria-hidden="true" /> {title}</h2>
        <Link to={`/agreements/new?party=${party}&${key}=${id}`} className="btn-secondary min-h-11 sm:min-h-0" data-testid={`${testid}-new`}>
          <Plus size={15} aria-hidden="true" /> {newLabel}
        </Link>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the documents to sign" testId={`${testid}-error`} />
      ) : !rows.length ? <EmptyState compact icon={FileSignature} title="Nothing Sent to Sign Yet" text="Documents sent to sign show here." testid={`${testid}-empty`} /> : (
        <ul className="divide-y divide-slate-100">
          {rows.map((r) => (
            <li key={r.id} className="py-2 flex flex-wrap items-center gap-2" data-testid={`${testid}-row-${r.id}`}>
              <Link to={`/agreements/${r.id}`} className="min-w-0 me-auto text-sm font-medium text-brand-700 underline-offset-2 hover:underline break-words">
                <span className="font-mono text-xs text-slate-500 me-1.5" dir="ltr">{r.number}</span>{r.title}
              </Link>
              <span className="text-xs text-slate-500">{r.kind_label} · {signedText(r)}{r.sent_at ? ` · sent ${fmtDay(r.sent_at)}` : ''}</span>
              <StatusBadge status={r.status} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
