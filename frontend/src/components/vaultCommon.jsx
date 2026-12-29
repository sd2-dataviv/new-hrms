import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Clock, CheckCircle2, XCircle, AlertTriangle, CalendarClock, CalendarCheck2, Eye, Loader2, X, Lock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useI18n, translate } from '../i18n'
import { FieldError, errProps, fmtDay } from './journeyCommon'
import { splitErrors, FormError, blobError, ReceiptViewer, receiptProblem, MAX_RECEIPT } from './expenseCommon'

/* Phase 14 D: what the document vault and policy screens share (pages/MyDocuments.jsx, PolicyRead.jsx,
 * DocumentsCheck.jsx, HRPolicies.jsx, the employee page's IdDocuments card, the dashboard, the Inbox).
 * In English the server's labels (GET /api/vault/meta) win over these, which only stop a slow meta call showing raw
 * keys; in Hindi / Arabic the labels by code in i18n/messages/documents.js win (roadmap 29 A). */

export const DEFAULT_CATEGORIES = {
  id: 'Identity', permit: 'Visa and work permit', licence: 'Licences', certificate: 'Certificates', medical: 'Medical', other: 'Other',
}
export const CATEGORY_ORDER = ['id', 'permit', 'licence', 'certificate', 'medical', 'other']
const DEFAULT_KINDS = [
  ['passport', 'Passport', 'id'], ['national_id', 'National ID (Aadhaar / PAN / voter ID)', 'id'],
  ['residence_id', 'Residence ID (Emirates ID / Iqama)', 'id'], ['visa', 'Visa', 'permit'], ['work_permit', 'Work permit', 'permit'],
  ['labour_card', 'Labour card', 'permit'], ['licence', 'Licence', 'licence'], ['driving_licence', 'Driving licence', 'licence'],
  ['forklift_licence', 'Forklift licence', 'licence'], ['crane_licence', 'Crane / hoist licence', 'licence'],
  ['degree', 'Degree / diploma', 'certificate'], ['trade_certificate', 'Trade certificate (ITI, ...)', 'certificate'],
  ['training_certificate', 'Training certificate', 'certificate'], ['medical_fitness', 'Medical fitness certificate', 'medical'],
  ['medical_insurance', 'Medical insurance', 'medical'], ['police_verification', 'Police verification', 'other'], ['other', 'Other', 'other'],
  // §79: Jamaica
  ['trn_card', 'TRN Card', 'id'], ['nis_card', 'NIS Card', 'id'], ['birth_certificate', 'Birth Certificate', 'id'],
  ['marriage_certificate', 'Marriage Certificate', 'other'], ['vehicle_documents', 'Motor Vehicle Documents', 'licence'],
  ['previous_p45', 'P45 From the Previous Employer', 'other'],
].map(([kind, label, category]) => ({ kind, label, category }))

// These need an expiry date (the server says so too; this only saves a round trip)
export const EXPIRY_NEEDED = ['passport', 'visa', 'residence_id', 'work_permit', 'labour_card', 'driving_licence']

export const vaultMetaQuery = {
  queryKey: ['vault-meta'],
  queryFn: () => api.get('/api/vault/meta').then((r) => r.data),
  staleTime: 600_000,
}

// { kinds, categories, groups: [{ id, label, kinds }], kindLabel(k), query }
export function useVaultMeta() {
  const q = useQuery(vaultMetaQuery)
  const { lang, t } = useI18n()
  const meta = useMemo(() => {
    const m = q.data || {}
    const tr = (key, en) => { if (lang === 'en') return en; const x = t(key); return x === key ? en : x }
    const kinds = (m.kinds?.length ? m.kinds : DEFAULT_KINDS).map((k) => ({ ...k, label: tr(`doc.kind.${k.kind}`, k.label) }))
    const categories = Object.fromEntries(Object.entries({ ...DEFAULT_CATEGORIES, ...(m.categories || {}) })
      .map(([c, l]) => [c, tr(`doc.cat.${c}`, l)]))
    const ids = [...CATEGORY_ORDER, ...Object.keys(categories).filter((c) => !CATEGORY_ORDER.includes(c))]
    const groups = ids.map((id) => ({ id, label: categories[id] || id, kinds: kinds.filter((k) => (k.category || 'other') === id) }))
      .filter((g) => g.kinds.length)
    const labels = Object.fromEntries(kinds.map((k) => [k.kind, k.label]))
    return { kinds, categories, groups, kindLabel: (k) => labels[k] || String(k || '').replace(/_/g, ' ') }
  }, [q.data, lang, t])
  return { ...meta, query: q }
}

// After a document or a policy changed: everything that shows one refreshed
export const VAULT_KEYS = [['vault-me'], ['vault-queue'], ['vault-employee'], ['vault-shared'], ['id-docs'], ['expiring'],
  ['policies-mine'], ['policy'], ['policy-status'], ['hr-policies'], ['inbox'], ['inbox-count']]
export function useVaultRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of VAULT_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

export const myPoliciesQuery = {
  queryKey: ['policies-mine'],
  queryFn: () => api.get('/api/vault/policies/mine').then((r) => r.data),
}

/* ─────────────────────────────────────────────────────────────── badges (an icon and the words: never colour alone) */

const pill = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'

const enT = (k, v) => translate('en', k, v)

// fmtDay in the screen's language (English as before); full: always with the year
export function useDay() {
  const { lang, locale } = useI18n()
  return (iso, full = false) => {
    if (!iso) return ''
    if (lang === 'en' && !full) return fmtDay(iso)
    const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`)
    if (Number.isNaN(d.getTime())) return String(iso)
    const year = full || d.getFullYear() !== new Date().getFullYear()
    return d.toLocaleDateString(lang === 'en' ? undefined : locale, { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}) })
  }
}

// "Expired 3 days ago" / "Expires in 12 days" / "Valid until 4 Mar 2028" / nothing (no expiry)
export function expiryText(d, t = enT, day = fmtDay) {
  if (!d?.expiry_date) return ''
  const n = Number(d.days_left)
  if (d.expiry_state === 'expired' || n < 0) return n === -1 ? t('doc.exp.yesterday') : t('doc.exp.days_ago', { n: Math.abs(n) })
  if (n === 0) return t('doc.exp.today')
  if (d.expiry_state === 'soon') return n === 1 ? t('doc.exp.tomorrow') : t('doc.exp.in_days', { n })
  return t('doc.exp.valid_until', { date: day(d.expiry_date) })
}

export function ExpiryBadge({ doc, testid }) {
  const { t } = useI18n()
  const day = useDay()
  const text = expiryText(doc, t, day)
  if (!text) return null
  const state = doc.expiry_state === 'expired' || Number(doc.days_left) < 0 ? 'expired' : doc.expiry_state
  const [tone, Icon] = state === 'expired' ? ['bg-red-50 text-red-700', AlertTriangle]
    : state === 'soon' ? ['bg-amber-50 text-amber-800', CalendarClock] : ['bg-emerald-50 text-emerald-800', CalendarCheck2]
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {text}</span>
}

export const CHECK_LABEL = { pending: 'Waiting for HR', verified: 'Verified', rejected: 'Not accepted' }
export function CheckBadge({ status, testid }) {
  const { t } = useI18n()
  const [tone, Icon] = status === 'verified' ? ['bg-emerald-50 text-emerald-800', CheckCircle2]
    : status === 'rejected' ? ['bg-red-50 text-red-700', XCircle] : ['bg-sky-50 text-sky-800', Clock]
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {t(`doc.st.${CHECK_LABEL[status] ? status : 'pending'}`)}</span>
}

export const sourceText = (s, t = enT) => (['employee', 'preboarding', 'hr'].includes(s) ? t(`doc.src.${s}`) : '')

/* ─────────────────────────────────────────────────────────────── the facts of one document */

export function DocFacts({ doc, cols = 'sm:grid-cols-4' }) {
  const { t } = useI18n()
  const day = useDay()
  const rows = [
    [t('doc.fact.number'), doc.number, true],
    [t('doc.fact.country'), doc.issuing_country, true],
    [t('doc.fact.issued'), doc.issue_date ? day(doc.issue_date) : ''],
    [t('doc.fact.expires'), doc.expiry_date ? day(doc.expiry_date) : t('doc.no_expiry')],
  ].filter(([, v]) => v)
  return (
    <dl className={`grid grid-cols-2 ${cols} gap-x-4 gap-y-1.5 text-sm`}>
      {rows.map(([k, v, mono]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs text-slate-500">{k}</dt>
          <dd className={`text-slate-900 break-all ${mono ? 'font-mono' : ''}`} dir={mono ? 'ltr' : undefined}>{v}</dd>
        </div>
      ))}
    </dl>
  )
}

/* ─────────────────────────────────────────────────────────────── files (they need the sign-in header) */

// A photo or a PDF, at most 8 MB (the server's words); with t, in the screen's language
export function fileProblem(file, t) {
  const p = receiptProblem(file)
  if (!p || !t) return p
  if (!file) return t('doc.file.choose')
  if (!file.size) return t('doc.file.empty')
  if (file.size > MAX_RECEIPT) return t('doc.file.big', { size: (file.size / (1024 * 1024)).toFixed(1) })
  return t('doc.file.type')
}
export const isPdf = (f) => /pdf$/i.test(f?.type || '') || /\.pdf$/i.test(f?.name || '')

// Fetches a file through the api client: a view for <ReceiptViewer />
export async function fetchFile(url, name, title) {
  const { data, headers } = await api.get(url, { responseType: 'blob' })
  return { url: URL.createObjectURL(data), type: data.type || headers?.['content-type'], name: name || 'file', title: title || name || 'File' }
}

/* A button that opens a file (photo shown, PDF opened / downloaded) in the viewer.
 * The error (no file, no right to see it) is shown under the button. */
export function FileButton({ url, name, title, label: given, testid, className = '' }) {
  const { t } = useI18n()
  const label = given || t('doc.view_file')
  const [view, setView] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const open = async () => {
    setBusy(true)
    setError('')
    try {
      setView(await fetchFile(url, name, title))
    } catch (e) {
      setError(await blobError(e, t('doc.open_failed')))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button type="button" className={`btn-secondary min-h-11 sm:min-h-0 justify-center ${className}`} onClick={open} disabled={busy}
        data-testid={testid} aria-label={`${label}: ${title || name || ''}`}>
        {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />} {label}
      </button>
      {error && <FormError text={error} />}
      {view && <ReceiptViewer view={view} onClose={() => setView(null)} />}
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: verify / reject */

export function useVerify() {
  const refresh = useVaultRefresh()
  return useMutation({
    mutationFn: (id) => api.post(`/api/vault/documents/${id}/verify`).then((r) => r.data),
    onSuccess: (d) => { toast.success(`${d?.label || 'Document'} verified`); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not verify it').toast),
  })
}

// "Reject" needs a reason (the person sees it and adds the document again)
export function RejectForm({ doc, reasonId, yesTestid, onDone, onCancel }) {
  const refresh = useVaultRefresh()
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const ref = useRef(null)
  useEffect(() => { ref.current?.focus() }, [])
  const reject = useMutation({
    mutationFn: (body) => api.post(`/api/vault/documents/${doc.id}/reject`, body).then((r) => r.data),
    onSuccess: () => { toast.success(`${doc.label} not accepted: the person is told why`); refresh(); onDone?.() },
    onError: (e) => {
      const r = splitErrors(e, ['reason'], 'Could not reject it')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      if (r.fields.reason) setTimeout(() => ref.current?.focus(), 0)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (reason.trim().length < 3) {
      setErrors({ reason: reason.trim() ? 'At least 3 characters' : 'Say what is wrong, so they can fix it.' })
      ref.current?.focus()
      return
    }
    setErrors({})
    setError('')
    reject.mutate({ reason: reason.trim() })
  }
  return (
    <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" onSubmit={submit} noValidate aria-label={`Reject ${doc.label}`}>
      <label htmlFor={reasonId} className="label label-req">What is wrong? The person sees this.</label>
      <textarea id={reasonId} ref={ref} rows={2} className="input" maxLength={300} value={reason} disabled={reject.isPending}
        placeholder="e.g. The photo is blurred: take it again in good light"
        onChange={(e) => { setReason(e.target.value); setErrors({}) }} {...errProps(reasonId, errors.reason)} />
      <FieldError id={`${reasonId}-error`} text={errors.reason} />
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onCancel} disabled={reject.isPending}>
          <X size={15} aria-hidden="true" /> Cancel
        </button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={reject.isPending} data-testid={yesTestid}>
          {reject.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <XCircle size={15} aria-hidden="true" />} {reject.isPending ? 'Rejecting…' : 'Reject'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: restricted documents (Phase 5, English: HR views) */

export const RESTRICTED_NOTE = 'Only HR who see restricted documents can open it'

export function RestrictedBadge({ testid }) {
  return <span className={`${pill} bg-slate-100 text-slate-700`} data-testid={testid}><Lock size={12} aria-hidden="true" /> Restricted</span>
}

// A hidden row says why there is no number, file or action (Mark / Remove Restricted: components/RestrictToggle.jsx)
export function RestrictedNote({ testid }) {
  return <p className="text-xs text-slate-600 flex items-start gap-1.5" data-testid={testid}><Lock size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> {RESTRICTED_NOTE}</p>
}

/* ─────────────────────────────────────────────────────────────── policies */

export function PolicyVersion({ p, testid }) {
  if (!p?.published_at) return <span className={`${pill} bg-slate-100 text-slate-600`} data-testid={testid}>Not published</span>
  return <span className={`${pill} bg-sky-50 text-sky-800`} data-testid={testid}>Version {p.version}</span>
}
