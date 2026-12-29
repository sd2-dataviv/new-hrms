import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, BadgeCheck, Ban, Check, CheckCircle2, ChevronRight, ClipboardList, Clock, Copy, Download, ExternalLink, Eye, FileSignature, FileText, Loader2,
  Mail, Megaphone, ScrollText, Send, Settings2, ShieldCheck, Undo2, X, XCircle,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { FieldError, errProps, fmtDay, fmtWhen } from './journeyCommon'
import { confirmDiscard, focusFirstError } from '../services/validate'
import SignaturePad from './SignaturePad'
import { Modal, useIndianEntities } from './salaryCommon'
import LetterSignatory from './LetterSignatory'
import EmployeePick from './EmployeePick'
import { ConfirmDialog, Switch } from './hiringCommon'
import { RestrictedBadge, RestrictedNote } from './vaultCommon'
import { dateText } from './taxCommon'
import { plural } from '../services/plural'
import { DOC_LABELS } from './docKinds'

/* Phase 11 C: pre-boarding, HR's side (the joiner fills it in at /join/:token).
 *   <PreboardingCard c />        on /joiners/:id: readiness (§77: and the policies accepted), the link, each part
 *                                (check / send back), files, the documents owed (Phase 5: due dates, waive), background check,
 *                                the appointment letter (48: the signatory signs, then it goes out)
 *   <WelcomeNotice c />          on /joiners/:id once ready to join: the all-staff welcome notice (Phase 5, once)
 *   <PreboardingSettings />      on /joiners: which parts are asked, documents per region, minimum age, policies on the link
 *   copyText, messageText        shared with the offer card (pages/Joiners.jsx)
 * Bank and ID numbers come masked from the server; files come through the api client as blobs. */

export const SECTION_LABELS = {
  personal: 'Personal details', bank: 'Bank account', ids: 'ID numbers', nominees: 'Nominees', documents: 'Documents',
  faces: 'Face photos', consent: 'Consent',
}
export { DOC_LABELS }
const REGIONS = [['IN', 'India'], ['GULF', 'Gulf (UAE, Saudi Arabia, Qatar, Kuwait, Oman, Bahrain)'], ['JM', 'Jamaica']]
const REGION_NAME = { IN: 'India', GULF: 'the Gulf', JM: 'Jamaica' }
const STATE = {
  empty: ['Not filled in', 'bg-slate-100 text-slate-600'],
  filled: ['Filled in, not sent yet', 'bg-amber-50 text-amber-800'],
  submitted: ['To check', 'bg-sky-50 text-sky-700'],
  verified: ['Checked', 'bg-emerald-50 text-emerald-700'],
  returned: ['Sent back', 'bg-red-50 text-red-700'],
}
const BGV = [['not_started', 'Not started'], ['in_progress', 'In progress'], ['clear', 'Clear'], ['discrepancy', 'Discrepancy found']]
const GENDER = { male: 'Male', female: 'Female', other: 'Other', prefer_not: 'Prefers not to say' }
const MARITAL = { single: 'Single', married: 'Married', other: 'Other' }
const NATIONAL_ID = { AE: 'Emirates ID', SA: 'Iqama', QA: 'QID' }
const OPEN_STATUSES = ['accepted', 'preboarding', 'ready']

const first = (c) => String(c?.name || '').split(' ')[0] || 'them'
const ltr = (v) => (v ? <span dir="ltr">{v}</span> : null)
const sizeText = (n) => (Number(n) >= 1024 * 1024 ? `${(Number(n) / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(Number(n || 0) / 1024))} KB`)

export async function copyText(text, input) {
  try {
    if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); return true }
  } catch { /* not allowed here: try the old way */ }
  try {
    input?.focus()
    input?.select()
    return document.execCommand('copy')
  } catch { return false }
}

// A link the server gave back as a path (no PUBLIC_APP_URL set): on this site
export const absLink = (l) => (l && l.startsWith('/') ? `${window.location.origin}${l}` : l)

export function messageText(m) {
  if (m === 'saved') return 'This is the link already sent. Copy it to share it again.'
  if (m === 'test') return 'Sent on WhatsApp/SMS (test mode)'
  if (m === 'off') return 'Messaging is off — share the link yourself; no code is needed'
  if (['queued', 'sent', 'delivered', 'read'].includes(m)) return 'Sent on WhatsApp/SMS'
  return 'The message could not be sent — share the link yourself'
}
const messageOk = (m) => ['saved', 'test', 'off', 'queued', 'sent', 'delivered', 'read'].includes(m)

// A blob answer that is an error is a Blob too: read it back as JSON so errorText can say why
async function blobError(e, fallback) {
  const body = e?.response?.data
  if (body && typeof Blob !== 'undefined' && body instanceof Blob) {
    try { e.response.data = JSON.parse(await body.text()) } catch { /* not JSON */ }
  }
  return errorText(e, fallback)
}

function InlineError({ text, testid }) {
  if (!text) return null
  return (
    <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid={testid}>
      <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{text}</span>
    </p>
  )
}

/* ─────────────────────────────────────────────────────────────── the link */

function LinkBox({ result, c }) {
  const inputRef = useRef(null)
  const [copied, setCopied] = useState(false)
  const failed = !messageOk(result.message)
  const copy = async () => {
    const ok = await copyText(result.link, inputRef.current)
    if (ok) { setCopied(true); setTimeout(() => setCopied(false), 2000); toast.success('Link copied') } else toast.error('Could not copy: select the link and copy it')
  }
  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50/60 p-3 space-y-2" data-testid="pb-link">
      <p className={`text-sm font-medium flex items-start gap-1.5 ${failed ? 'text-amber-800' : 'text-sky-900'}`} role="status" data-testid="pb-message-status">
        {failed ? <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> : <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" />}
        {messageText(result.message)}
      </p>
      {result.email && (
        <p className={`text-sm flex items-start gap-1.5 ${['test', 'sent'].includes(result.email) ? 'text-sky-900' : 'text-amber-800'}`} data-testid="p14-onb-pb-email-status">
          <Mail size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 [overflow-wrap:anywhere]">{['test', 'sent'].includes(result.email)
            ? `Also e-mailed to ${c.email || first(c)}${result.email === 'test' ? ' (test mode)' : ''}, with the joining date and the documents to send`
            : 'The e-mail could not be sent: check the e-mail settings, or share the link yourself'}</span>
        </p>
      )}
      <label htmlFor="pb-link-url" className="label">{first(c)}'s pre-boarding link</label>
      <div className="flex flex-col sm:flex-row gap-2">
        <input id="pb-link-url" ref={inputRef} readOnly dir="ltr" className="input flex-1 min-w-0 font-mono text-xs min-h-11 sm:min-h-0 text-start" value={result.link}
          onFocus={(e) => e.target.select()} />
        <div className="flex gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 flex-1 justify-center" onClick={copy} data-testid="pb-copy" aria-label="Copy the pre-boarding link">
            {copied ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />} {copied ? 'Copied' : 'Copy Link'}
          </button>
          <a href={result.link} target="_blank" rel="noopener noreferrer" className="btn-secondary min-h-11 sm:min-h-0 flex-1 justify-center" data-testid="pb-open-link"
            aria-label="Open the pre-boarding link in a new tab">
            <ExternalLink size={15} aria-hidden="true" /> Open
          </a>
        </div>
      </div>
      <p className="text-xs text-slate-500">
        The link works until 30 days after the joining day. A link sent earlier stops working. Share it only with {first(c)}.
      </p>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── files */

function FilePreview({ view, onClose }) {
  const image = /^image\//.test(view.type || view.file.content_type || '')
  return (
    <Modal title={view.title} titleId="pb-file-title" size="3xl" testid="pb-file-preview" onClose={onClose}
      footer={(
        <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
          <a href={view.url} target="_blank" rel="noopener noreferrer" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="pb-file-open">
            <ExternalLink size={15} aria-hidden="true" /> Open in a New Tab
          </a>
          <a href={view.url} download={view.file.name || 'file'} className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="pb-file-download">
            <Download size={15} aria-hidden="true" /> Download
          </a>
        </div>
      )}>
      {image ? (
        <img src={view.url} alt={view.title} className="block max-h-[70vh] max-w-full mx-auto object-contain rounded-lg" data-testid="pb-file-image" />
      ) : (
        <p className="text-sm text-slate-600">This is a PDF ({view.file.name}). Open it in a new tab or download it.</p>
      )}
    </Modal>
  )
}

// url: another place of the file (a document sent after Day 1 is in the vault)
function ViewButton({ c, file, title, onView, url, testid }) {
  const [busy, setBusy] = useState(false)
  const open = async () => {
    setBusy(true)
    try {
      const { data, headers } = await api.get(url || `/api/candidates/${c.id}/files/${file.id}`, { responseType: 'blob' })
      onView({ file, title, url: URL.createObjectURL(data), type: data.type || headers?.['content-type'] || file.content_type })
    } catch (e) {
      toast.error(await blobError(e, 'Could not open the file'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <button type="button" className="btn-secondary px-2.5 py-1 text-xs min-h-11 sm:min-h-0" onClick={open} disabled={busy}
      data-testid={testid || `pb-view-${file.id}`} aria-label={`View ${title}`}>
      {busy ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />} View
    </button>
  )
}

function FaceResult({ check }) {
  const ch = check || {}
  const extra = [
    ch.score !== null && ch.score !== undefined ? `score ${Number(ch.score).toFixed(2)}` : null,
    ch.liveness !== null && ch.liveness !== undefined ? `liveness ${Number(ch.liveness).toFixed(2)}` : null,
    ch.matches ? `matches ${ch.matches}` : null,
  ].filter(Boolean).join(' · ')
  if (ch.ok === true) return <span className="text-emerald-700">Good photo{extra ? <span className="text-slate-500"> ({extra})</span> : null}</span>
  if (ch.ok === false) return <span className="text-red-700">{ch.reason || 'Not usable'}{extra ? <span className="text-slate-500"> ({extra})</span> : null}</span>
  return <span className="text-amber-800">Not checked by the face model (it was not available): look at the photo yourself</span>
}

function Files({ c, k, form, onView }) {
  const files = form.files || []
  if (k === 'faces') {
    return (
      <ul className="space-y-1.5 text-sm" data-testid="pb-faces">
        {[1, 2, 3].map((slot) => {
          const f = files.find((x) => x.kind === 'face' && Number(x.slot) === slot)
          return (
            <li key={slot} className="flex flex-wrap items-center gap-2" data-testid={`pb-face-${slot}`}>
              <span className="font-medium text-slate-700 w-16 shrink-0">Photo {slot}</span>
              {f ? <span className="flex-1 min-w-0 break-words"><FaceResult check={f.check} /></span> : <span className="flex-1 text-slate-400">Not taken yet</span>}
              {f && !f.hidden && <ViewButton c={c} file={f} title={`Face photo ${slot}`} onView={onView} />}
            </li>
          )
        })}
      </ul>
    )
  }
  const docs = files.filter((x) => x.kind !== 'face')
  const required = form.required_documents || []
  const missing = required.filter((kind) => !docs.some((d) => d.kind === kind))
  // Phase 5: a template's own documents have their own keys; their names come with the owed list
  const docLabel = (kind) => DOC_LABELS[kind] || (form.documents || []).find((x) => x.key === kind)?.label || kind
  return (
    <div className="space-y-2 text-sm">
      {required.length > 0 && (
        <p className="text-xs text-slate-500">
          {(form.documents || []).length ? 'Needed by Day 1' : `Needed for ${REGION_NAME[form.region] || 'India'}`}: {required.map(docLabel).join(', ')}
        </p>
      )}
      {missing.length > 0 && <p className="text-amber-800" data-testid="pb-docs-missing">Missing: {missing.map(docLabel).join(', ')}</p>}
      {docs.length === 0 ? <p className="text-slate-400">No documents yet</p> : (
        <ul className="space-y-1.5">
          {docs.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-2" data-testid={`pb-doc-${d.kind}`}>
              <span className="font-medium text-slate-700">{docLabel(d.kind)}</span>
              {d.restricted && <RestrictedBadge testid={`pb-doc-restricted-${d.kind}`} />}
              <span className="flex-1 min-w-0 text-slate-500 break-all">{d.name} · {sizeText(d.size)}</span>
              {d.hidden ? <span className="basis-full"><RestrictedNote testid={`pb-doc-hidden-${d.kind}`} /></span>
                : <ViewButton c={c} file={d} title={`${docLabel(d.kind)}: ${d.name}`} onView={onView} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the documents owed (Phase 5) */

const OWED_STATUS = {
  missing: ['Missing', 'bg-slate-100 text-slate-700'],
  uploaded: ['Sent', 'bg-sky-50 text-sky-700'],
  verified: ['Checked', 'bg-emerald-50 text-emerald-700'],
  returned: ['Returned', 'bg-red-50 text-red-700'],
  waived: ['Not Needed', 'bg-slate-100 text-slate-600'],
}
const chip = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'

// HR says why an owed document is not needed for this joiner (kept on the record)
function WaiveDialog({ c, row, onClose, onDone }) {
  const [reason, setReason] = useState('')
  const [reasonErr, setReasonErr] = useState('')
  const [err, setErr] = useState('')
  const id = `pb-waive-reason-${row.key}`
  const waive = useMutation({
    mutationFn: (text) => api.post(`/api/candidates/${c.id}/documents/${encodeURIComponent(row.key)}/waive`, { reason: text }).then((r) => r.data),
    onSuccess: () => { toast.success(`${row.label}: not needed for ${first(c)}`); onDone() },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.reason) { setReasonErr(fe.reason); document.getElementById(id)?.focus() } else setErr(errorText(e, 'Could not waive it'))
    },
  })
  const confirm = () => {
    const text = reason.trim()
    if (text.length < 3) { setReasonErr(text ? 'At least 3 characters' : 'Say why it is not needed.'); document.getElementById(id)?.focus(); return }
    setReasonErr('')
    setErr('')
    waive.mutate(text)
  }
  return (
    <ConfirmDialog title={`Waive the ${row.label}?`} confirmLabel={waive.isPending ? 'Waiving…' : 'Waive'} busy={waive.isPending}
      onConfirm={confirm} onClose={() => { if (!waive.isPending && confirmDiscard(!!reason.trim())) onClose() }} testid="pb-waive-dialog">
      <p>{first(c)} no longer owes it{row.required && c.status !== 'hired' ? ', and it no longer holds up Ready to Join' : ''}.</p>
      <div>
        <label htmlFor={id} className="label label-req">Why is it not needed? <span className="font-normal text-slate-400">(kept on the record)</span></label>
        <textarea id={id} className="input min-h-[4rem]" rows={2} maxLength={300} value={reason} disabled={waive.isPending}
          placeholder="e.g. A fresher: there is no relieving letter"
          onChange={(e) => { setReason(e.target.value); if (reasonErr) setReasonErr('') }} {...errProps(id, reasonErr)} data-testid="pb-waive-reason" />
        <FieldError id={`${id}-error`} text={reasonErr} />
      </div>
      <InlineError text={err} testid="pb-waive-error" />
    </ConfirmDialog>
  )
}

function OwedRow({ c, r, file, canWaive, onView, onWaive }) {
  const [label, tone] = r.form && r.status === 'verified' ? ['Signed', OWED_STATUS.verified[1]]
    : OWED_STATUS[r.status] || [r.status, 'bg-slate-100 text-slate-700']
  const fileUrl = r.vault_document_id && !r.candidate_file_id ? `/api/vault/documents/${r.vault_document_id}/file` : null
  const showFile = !r.hidden && (r.candidate_file_id || r.vault_document_id)
  const showForm = !r.hidden && r.form && r.sign_request_id
  const showWaive = canWaive && !['verified', 'waived'].includes(r.status)
  return (
    <li className="py-2.5 space-y-1.5" data-testid={`pb-owed-${r.key}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="text-sm font-medium text-slate-900 break-words">{r.label}</p>
          <p className="text-xs text-slate-600">
            {r.required ? 'Required' : 'Optional'} · Due {dateText(r.due_date)}{r.after_joining ? ' · After Joining' : ''}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <span className={`${chip} ${tone}`} data-testid={`pb-owed-status-${r.key}`}>{label}</span>
          {r.overdue && <span className={`${chip} bg-red-50 text-red-700`} data-testid={`pb-owed-overdue-${r.key}`}><AlertTriangle size={12} aria-hidden="true" /> Overdue</span>}
          {r.restricted && <RestrictedBadge testid={`pb-owed-restricted-${r.key}`} />}
        </div>
      </div>
      {r.status === 'waived' && r.waive_reason && (
        <p className="text-xs text-slate-600 break-words" data-testid={`pb-owed-waived-${r.key}`}>
          Not needed: “{r.waive_reason}”{r.waived_at ? ` (${dateText(r.waived_at)})` : ''}
        </p>
      )}
      {r.status !== 'waived' && r.note && (
        <p className="text-xs text-red-700 break-words" data-testid={`pb-owed-note-${r.key}`}>{r.status === 'returned' ? 'Sent back' : 'Note'}: “{r.note}”</p>
      )}
      {r.hidden && <RestrictedNote testid={`pb-owed-hidden-${r.key}`} />}
      {(showFile || showForm || showWaive) && (
        <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
          {showFile && (
            <ViewButton c={c} file={file || { id: r.candidate_file_id || r.vault_document_id, name: r.label, content_type: '' }} url={fileUrl}
              title={r.label} onView={onView} testid={`pb-owed-view-${r.key}`} />
          )}
          {showForm && (
            <Link to={`/agreements/${r.sign_request_id}`} className="btn-secondary px-2.5 py-1 text-xs min-h-11 sm:min-h-0 justify-center" data-testid={`pb-owed-form-${r.key}`}
              aria-label={`Open the form: ${r.label}`}>
              <FileSignature size={13} aria-hidden="true" /> Open Form
            </Link>
          )}
          {showWaive && (
            <button type="button" className="btn-secondary px-2.5 py-1 text-xs min-h-11 sm:min-h-0 justify-center" onClick={() => onWaive(r)}
              data-testid={`pb-owed-waive-${r.key}`} aria-label={`Waive the ${r.label}`}>
              <Ban size={13} aria-hidden="true" /> Waive
            </button>
          )}
        </div>
      )}
    </li>
  )
}

// Each document the joiner owes, with its due date: sent, checked, overdue, or waived by HR
function DocumentsOwed({ c, d, canWaive, onView, refresh }) {
  const [waiving, setWaiving] = useState(null)
  const rows = d.documents || []
  if (!rows.length) return null
  const overdue = rows.filter((r) => r.overdue).length
  const files = d.files || []
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-1" role="group" aria-labelledby="pb-owed-title" data-testid="pb-owed">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="pb-owed-title" className="text-sm font-semibold text-slate-900 me-auto flex items-center gap-1.5">
          <FileText size={15} className="text-brand-600" aria-hidden="true" /> Documents Owed
        </h3>
        {overdue > 0 && <span className={`${chip} bg-red-50 text-red-700`} data-testid="pb-owed-overdue-count"><AlertTriangle size={12} aria-hidden="true" /> {overdue} overdue</span>}
      </div>
      <p className="text-xs text-slate-500">Each with its due date. After joining, {first(c)} sends the rest from My Documents.</p>
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => (
          <OwedRow key={r.key} c={c} r={r} file={files.find((f) => f.id === r.candidate_file_id)} canWaive={canWaive} onView={onView} onWaive={setWaiving} />
        ))}
      </ul>
      {waiving && <WaiveDialog c={c} row={waiving} onClose={() => setWaiving(null)} onDone={() => { setWaiving(null); refresh() }} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── policies accepted on the link (§77) */

// Beside the readiness: never holds up Ready to Join; nothing when no policy is asked
function PoliciesAccepted({ c, policies }) {
  const rows = policies || []
  if (!rows.length) return null
  const done = rows.filter((p) => p.acknowledged_at).length
  const all = done === rows.length
  return (
    <details className={`group rounded-lg border px-3 ${all ? 'border-emerald-200 bg-emerald-50/60' : 'border-slate-200'}`} data-testid="p11-pb-policies">
      <summary className="cursor-pointer list-none flex items-center gap-2 min-h-11 text-sm font-medium text-slate-800" data-testid="p11-pb-policies-toggle">
        <ScrollText size={15} className={`shrink-0 ${all ? 'text-emerald-700' : 'text-brand-600'}`} aria-hidden="true" />
        <span className="min-w-0" data-testid="p11-pb-policies-count">Policies: {done} of {rows.length} Accepted</span>
        <ChevronRight size={14} className="ms-auto shrink-0 transition-transform motion-reduce:transition-none group-open:rotate-90 rtl:rotate-180" aria-hidden="true" />
      </summary>
      <div className="pb-3 space-y-2">
        <p className="text-xs text-slate-500">
          {first(c)} accepts these on the pre-boarding link before Day 1. They do not hold up Ready to Join; on Day 1 each acceptance becomes their acknowledgement.
        </p>
        <ul className="space-y-1.5 text-sm">
          {rows.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-x-2 gap-y-0.5" data-testid={`p11-pb-policy-${p.id}`}>
              {p.acknowledged_at
                ? <CheckCircle2 size={14} className="shrink-0 text-emerald-700" aria-hidden="true" />
                : <Clock size={14} className="shrink-0 text-slate-500" aria-hidden="true" />}
              <span className="min-w-0 font-medium text-slate-900 break-words">{p.name}</span>
              <span className="text-xs text-slate-500">Version {p.version}</span>
              <span className={`text-xs ${p.acknowledged_at ? 'text-emerald-700' : 'text-slate-600'}`}>
                {p.acknowledged_at ? `Accepted ${fmtWhen(p.acknowledged_at)}` : 'Not accepted yet'}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </details>
  )
}

/* ─────────────────────────────────────────────────────────────── a part's values */

function valueRows(k, v, form) {
  if (!v) return []
  if (k === 'personal') {
    return [
      ['Name as on the ID', v.name_as_id], ['Date of birth', fmtDay(v.dob)], ['Gender', GENDER[v.gender] || v.gender],
      ['Marital status', MARITAL[v.marital] || v.marital], ["Father's / spouse's name", v.father_or_spouse],
      ['Address', [v.address, v.city, v.state, v.postal_code].filter(Boolean).join(', ')],
      ['Emergency contact', v.emergency_name ? <>{v.emergency_name}{v.emergency_relation ? ` (${v.emergency_relation})` : ''} · {ltr(v.emergency_phone)}</> : null],
    ]
  }
  if (k === 'bank') {
    return [
      ['Account holder', v.holder], ['Account number', ltr(v.account_number)], ['IFSC', ltr(v.ifsc)], ['IBAN', ltr(v.iban)], ['Bank', v.bank_name],
      ['Bank and branch code', ltr(v.branch_code)],
    ]
  }
  if (k === 'ids') {
    return [
      ['PAN', ltr(v.pan)], ['Aadhaar', v.aadhaar_last4 ? ltr(`•••• •••• ${v.aadhaar_last4}`) : null], ['UAN', ltr(v.uan)],
      ['TRN', ltr(v.trn)], ['NIS number', ltr(v.nis_number)],
      ['Passport', ltr(v.passport_no)], ['Passport valid until', fmtDay(v.passport_expiry)], ['Passport country', v.passport_country],
      [NATIONAL_ID[form.country] || 'National ID', ltr(v.national_id)], ['Visa', ltr(v.visa_no)], ['Visa valid until', fmtDay(v.visa_expiry)],
    ]
  }
  if (k === 'nominees') {
    return (v.nominees || []).map((n, i) => [
      `Nominee ${i + 1}`, `${n.name}${n.relation ? ` (${n.relation})` : ''} · ${n.share} %${n.dob ? ` · born ${fmtDay(n.dob)}` : ''}`,
    ])
  }
  if (k === 'consent') {
    return [
      ['Agreed', v.accepted ? `Yes${v.at ? `, ${fmtWhen(v.at)}` : ''}` : 'No'], ['WhatsApp messages', v.whatsapp_opt_in ? 'Yes' : 'No'],
      ['Text version', v.text_version],
    ]
  }
  return []
}

function SectionPanel({ c, k, sec, form, readOnly, apply, onView }) {
  const [returning, setReturning] = useState(false)
  const [note, setNote] = useState('')
  const [noteErr, setNoteErr] = useState('')
  const [err, setErr] = useState('')
  const st = sec?.status || 'empty'
  const [label, tone] = STATE[st] || [st, 'bg-slate-100 text-slate-600']
  const verify = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/preboarding/sections/${k}/verify`).then((r) => r.data),
    onSuccess: (d) => { apply(d); setErr(''); toast.success(`${SECTION_LABELS[k] || k}: checked`) },
    onError: (e) => setErr(errorText(e, 'Could not mark this as checked')),
  })
  const sendBack = useMutation({
    mutationFn: (text) => api.post(`/api/candidates/${c.id}/preboarding/sections/${k}/return`, { note: text }).then((r) => r.data),
    onSuccess: (d) => { apply(d); setErr(''); setReturning(false); setNote(''); toast.success(`Sent back to ${first(c)}`) },
    onError: (e) => { const fe = fieldErrors(e); if (fe.note) { setNoteErr(fe.note); focusFirstError() } else setErr(errorText(e, 'Could not send this back')) },
  })
  const rows = valueRows(k, form.data?.[k], form).filter(([, v]) => v !== null && v !== undefined && v !== '')
  const canVerify = st === 'submitted' || st === 'filled'
  const canReturn = st !== 'empty' && st !== 'returned'
  const noteId = `pb-note-${k}`
  const submitReturn = (e) => {
    e.preventDefault()
    if (!note.trim()) { setNoteErr(`Say what ${first(c)} should fix.`); document.getElementById(noteId)?.focus(); return }
    setNoteErr('')
    sendBack.mutate(note.trim())
  }
  return (
    <li className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`pb-section-${k}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-slate-900 me-auto">{sec?.label || SECTION_LABELS[k] || k}</h3>
        <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${tone}`} data-testid={`pb-state-${k}`}>{label}</span>
      </div>
      {st === 'returned' && sec?.note && <p className="text-xs text-red-700 break-words" data-testid={`pb-returned-note-${k}`}>Sent back: “{sec.note}”</p>}
      {rows.length > 0 && (
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-sm" data-testid={`pb-values-${k}`}>
          {rows.map(([dt, dd]) => (
            <div key={dt} className="min-w-0">
              <dt className="text-xs text-slate-500">{dt}</dt>
              <dd className="text-slate-900 break-words">{dd}</dd>
            </div>
          ))}
        </dl>
      )}
      {(k === 'documents' || k === 'faces') && <Files c={c} k={k} form={form} onView={onView} />}
      {rows.length === 0 && k !== 'documents' && k !== 'faces' && <p className="text-sm text-slate-400">Nothing filled in yet</p>}
      <InlineError text={err} testid={`pb-error-${k}`} />
      {!readOnly && (canVerify || canReturn) && !returning && (
        <div className="flex flex-col sm:flex-row gap-2">
          {canVerify && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => { setErr(''); verify.mutate() }} disabled={verify.isPending}
              data-testid={`pb-verify-${k}`}>
              {verify.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <BadgeCheck size={15} aria-hidden="true" />} Mark as Checked
            </button>
          )}
          {canReturn && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-red-700" data-testid={`pb-return-${k}`}
              onClick={() => { setErr(''); setNoteErr(''); setReturning(true) }}>
              <Undo2 size={15} aria-hidden="true" /> Send Back
            </button>
          )}
        </div>
      )}
      {returning && (
        <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" onSubmit={submitReturn} noValidate data-testid={`pb-return-form-${k}`}>
          <label htmlFor={noteId} className="label label-req">What should {first(c)} fix? <span className="font-normal text-slate-400">(they see this)</span></label>
          <textarea id={noteId} className="input min-h-[4rem]" rows={2} maxLength={300} autoFocus value={note}
            placeholder="e.g. The IFSC does not match the passbook photo"
            onChange={(e) => { setNote(e.target.value); if (noteErr) setNoteErr('') }}
            onKeyDown={(e) => { if (e.key === 'Escape') setReturning(false) }} {...errProps(noteId, noteErr)} />
          <FieldError id={`${noteId}-error`} text={noteErr} />
          <p className="text-xs text-slate-500">{first(c)} gets a WhatsApp / SMS message with this note, and can change this part again.</p>
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setReturning(false)}>Cancel</button>
            <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={sendBack.isPending}
              data-testid={`pb-return-confirm-${k}`}>
              {sendBack.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {sendBack.isPending ? 'Sending…' : `Send Back to ${first(c)}`}
            </button>
          </div>
        </form>
      )}
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── background check */

function BgvBox({ c, bgv, readOnly, apply }) {
  const [status, setStatus] = useState(bgv?.status || 'not_started')
  const [note, setNote] = useState(bgv?.note || '')
  const [override, setOverride] = useState(bgv?.override || '')
  const [owner, setOwner] = useState(bgv?.override_info?.risk_owner_id || '')
  const [support, setSupport] = useState(bgv?.override_info?.note || '')
  const [file, setFile] = useState(null)
  const [errors, setErrors] = useState({})
  const [err, setErr] = useState('')
  useEffect(() => {
    setOwner(bgv?.override_info?.risk_owner_id || '')
    setSupport(bgv?.override_info?.note || '')
    setFile(null)
    setStatus(bgv?.status || 'not_started')
    setNote(bgv?.note || '')
    setOverride(bgv?.override || '')
  }, [bgv?.at]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: async (body) => {
      if (file && body.override) {                       // the document first: the override needs it or a note
        const fd = new FormData()
        fd.append('file', file)
        await api.post(`/api/candidates/${c.id}/bgv/file`, fd)
      }
      return (await api.put(`/api/candidates/${c.id}/bgv`, body)).data
    },
    onSuccess: (d) => { apply(d); setErrors({}); setErr(''); toast.success('Background check saved') },
    onError: (e) => {
      const fe = fieldErrors(e)
      const shown = { note: fe.note, override: fe.override, status: fe.status, risk_owner_id: fe.risk_owner_id, support_note: fe.support_note }
      setErrors(shown)
      focusFirstError()
      setErr(Object.values(shown).some(Boolean) ? '' : errorText(e, 'Could not save the background check'))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (status === 'discrepancy' && !note.trim()) {
      setErrors({ note: 'Say what the discrepancy is.' })
      document.getElementById('pb-bgv-note')?.focus()
      return
    }
    const why = status === 'clear' ? null : override.trim() || null
    const er = {}
    if (why && why.length < 5) er.override = 'Say why (5 letters or more)'
    if (why && !owner) er.risk_owner_id = 'Choose the person who owns this risk'
    if (why && !support.trim() && !file && !bgv?.has_file) er.support_note = 'Add a supporting note, or a document'
    setErrors(er)
    setErr('')
    if (Object.keys(er).length) { focusFirstError(); return }
    save.mutate({ status, note: note.trim() || null, override: why, ...(why ? { risk_owner_id: Number(owner), support_note: support.trim() || null } : {}) })
  }
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" onSubmit={submit} noValidate data-testid="pb-bgv" aria-labelledby="pb-bgv-title">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="pb-bgv-title" className="text-sm font-semibold text-slate-900 me-auto flex items-center gap-1.5"><ShieldCheck size={15} className="text-brand-600" aria-hidden="true" /> Background Check</h3>
        {bgv?.at && <span className="text-xs text-slate-500">Updated {fmtWhen(bgv.at)}</span>}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="pb-bgv-status" className="label">Status</label>
          <select id="pb-bgv-status" className="input min-h-11 sm:min-h-0" value={status} disabled={readOnly}
            onChange={(e) => { setStatus(e.target.value); setErrors({}) }} {...errProps('pb-bgv-status', errors.status)}>
            {BGV.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <FieldError id="pb-bgv-status-error" text={errors.status} />
        </div>
        <div>
          <label htmlFor="pb-bgv-note" className={`label ${status === 'discrepancy' ? 'label-req' : ''}`}>
            Note {status === 'discrepancy' ? null : <span className="font-normal text-slate-400">(optional)</span>}
          </label>
          <input id="pb-bgv-note" className="input min-h-11 sm:min-h-0" maxLength={500} value={note} disabled={readOnly}
            placeholder={status === 'discrepancy' ? 'e.g. The previous employer has no record of them' : 'e.g. Agency report received'}
            onChange={(e) => { setNote(e.target.value); if (errors.note) setErrors((x) => ({ ...x, note: undefined })) }} {...errProps('pb-bgv-note', errors.note)} />
          <FieldError id="pb-bgv-note-error" text={errors.note} />
        </div>
        {status !== 'clear' && (
          <div className="sm:col-span-2">
            <label htmlFor="pb-bgv-override" className="label">Go Ahead Without a Clear Check Because… <span className="font-normal text-slate-400">(HR Admin only)</span></label>
            <input id="pb-bgv-override" className="input min-h-11 sm:min-h-0" maxLength={300} value={override} disabled={readOnly}
              placeholder="e.g. Urgent start approved by the plant head; check to follow"
              onChange={(e) => { setOverride(e.target.value); if (errors.override) setErrors((x) => ({ ...x, override: undefined })) }}
              aria-describedby="pb-bgv-override-hint" {...errProps('pb-bgv-override', errors.override)} />
            <p id="pb-bgv-override-hint" className="text-xs text-slate-500 mt-1">The appointment letter waits for a clear check. An override is kept with who and when, and the signatory is told before signing.</p>
            <FieldError id="pb-bgv-override-error" text={errors.override} />
          </div>
        )}
        {status !== 'clear' && override.trim() && (
          <>
            <div>
              <label htmlFor="pb-bgv-owner" className="label label-req">Risk Owner</label>
              <EmployeePick id="pb-bgv-owner" value={owner} disabled={readOnly} placeholder="Who answers for this risk…"
                onChange={(e) => { setOwner(e.target.value); setErrors((x) => ({ ...x, risk_owner_id: undefined })) }} {...errProps('pb-bgv-owner', errors.risk_owner_id)} />
              <FieldError id="pb-bgv-owner-error" text={errors.risk_owner_id} />
            </div>
            <div>
              <label htmlFor="pb-bgv-support" className="label">Supporting Note</label>
              <input id="pb-bgv-support" className="input min-h-11 sm:min-h-0" maxLength={500} value={support} disabled={readOnly} placeholder="e.g. Agency's mail of 12 Dec: report due on the 20th"
                onChange={(e) => { setSupport(e.target.value); setErrors((x) => ({ ...x, support_note: undefined })) }} {...errProps('pb-bgv-support', errors.support_note)} />
              <FieldError id="pb-bgv-support-error" text={errors.support_note} />
            </div>
            {!readOnly && (
              <div className="sm:col-span-2">
                <label htmlFor="pb-bgv-file" className="label">Supporting Document <span className="font-normal text-slate-400">{bgv?.has_file ? '(one is saved; choosing another replaces it)' : '(a note or a document is needed)'}</span></label>
                <input id="pb-bgv-file" type="file" accept="application/pdf,image/jpeg,image/png" className="input" onChange={(e) => { setFile(e.target.files?.[0] || null); setErrors((x) => ({ ...x, support_note: undefined })) }} />
              </div>
            )}
          </>
        )}
        {bgv?.override_info && <p className="sm:col-span-2 text-xs text-slate-500" data-testid="pb-bgv-by">Allowed by {bgv.override_info.by_name} on {fmtWhen(bgv.override_info.at)}. Risk owner: {bgv.override_info.risk_owner}.</p>}
      </div>
      <InlineError text={err} testid="pb-bgv-error" />
      {!readOnly && (
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid="pb-bgv-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Background Check'}
        </button>
      )}
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── appointment letter */

function AppointmentBox({ c, a, draft, bgvOk, readOnly, apply, refresh }) {
  const [again, setAgain] = useState(false)
  const [err, setErr] = useState('')
  const [downloading, setDownloading] = useState(false)
  const [signOpen, setSignOpen] = useState(false)
  const [hrDrawing, setHrDrawing] = useState('')
  const [drawErr, setDrawErr] = useState('')
  const send = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/appointment/send`).then((r) => r.data),
    onSuccess: (d) => {
      setErr('')
      setAgain(false)
      refresh()
      const m = d?.terms?.link_sent
      if (m && !messageOk(m)) toast.error('Letter ready, but the message could not be sent: use "Send the Link Again" to get a link to share')
      else toast.success(`Appointment letter sent to ${first(c)}`)
    },
    onError: (e) => setErr(errorText(e, 'Could not send the appointment letter')),
  })
  const countersign = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/appointment/countersign`, hrDrawing ? { drawing: hrDrawing } : {}).then((r) => r.data),
    onSuccess: (d) => { apply(d); setErr(''); setDrawErr(''); setSignOpen(false); toast.success('Countersigned') },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.drawing) { setDrawErr(fe.drawing); setErr(''); return }
      setErr(errorText(e, 'Could not countersign'))
    },
  })
  const download = async () => {
    setDownloading(true)
    try {
      const { data } = await api.get(`/api/offers/${a.id}/pdf`, { responseType: 'blob' })
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = `appointment-${String(c.name || 'joiner').replace(/\s+/g, '-')}-v${a.version}-signed.pdf`
      document.body.appendChild(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 30_000)
      setErr('')
    } catch (e) {
      const text = await blobError(e, 'Could not download the signed letter')
      setErr(text)
      toast.error(text)
    } finally {
      setDownloading(false)
    }
  }
  const signed = a?.status === 'accepted'
  let status
  if (!a) status = <>Not sent yet. The company's signatory signs it, then {first(c)} reads and signs it in their pre-boarding link, with the same code, a drawn signature and their typed name.</>
  else if (a.status === 'sent') {
    status = (
      <>
        Version {a.version} sent {fmtWhen(a.sent_at)}: waiting for {first(c)} to sign.
        {a.terms?.link_sent && <span className={`block text-xs mt-0.5 ${messageOk(a.terms.link_sent) ? 'text-slate-500' : 'text-amber-800'}`} data-testid="pb-appointment-message">{messageText(a.terms.link_sent)}</span>}
      </>
    )
  } else if (signed) {
    status = (
      <span data-testid="pb-appointment-signed">
        Signed by <b>{a.signed_name || c.name}</b> on {fmtWhen(a.decided_at)}.
        {a.countersigned
          ? <span className="ms-1 inline-flex items-center gap-1 font-medium text-emerald-700" data-testid="pb-countersigned"><CheckCircle2 size={14} aria-hidden="true" /> Countersigned</span>
          : <span className="ms-1 text-amber-800">Waiting for HR to countersign.</span>}
      </span>
    )
  } else status = <>The letter is {a.status}.</>
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-2" role="group" data-testid="pb-appointment" aria-labelledby="pb-appointment-title">
      <h3 id="pb-appointment-title" className="text-sm font-semibold text-slate-900 flex items-center gap-1.5"><FileSignature size={15} className="text-brand-600" aria-hidden="true" /> Appointment Letter</h3>
      <p className="text-sm text-slate-700" data-testid="pb-appointment-status">{status}</p>
      {!readOnly && !signed && !bgvOk && <p className="text-sm text-amber-800" data-testid="pb-appointment-blocked">The background check comes first: mark it clear, or an HR Admin records an override above.</p>}
      {!readOnly && !signed && bgvOk && (draft || !a || again) && (
        <LetterSignatory c={c} letter={again ? null : draft} id="pb-signatory" action={draft && !again ? 'Ask to Sign' : 'Make the Letter'}
          choose={(sid) => (draft && !again ? api.post(`/api/offers/${draft.id}/signatory`, { signatory_id: sid })
            : api.post(`/api/candidates/${c.id}/appointment`, { signatory_id: sid }))}
          onChanged={() => { setErr(''); setAgain(false); refresh() }} />
      )}
      <InlineError text={err} testid="pb-appointment-error" />
      <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
        {!readOnly && !signed && draft?.sign?.status === 'signed' && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => send.mutate()} disabled={send.isPending}
            data-testid="pb-appointment-send">
            {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send Appointment Letter
          </button>
        )}
        {!readOnly && !signed && (a || draft) && !again && bgvOk && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setAgain(true)} data-testid="pb-appointment-again">Make the Letter Again…</button>
        )}
        {signed && a.signed_pdf && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={download} disabled={downloading} data-testid="pb-appointment-pdf">
            {downloading ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Download Signed PDF
          </button>
        )}
        {!readOnly && signed && !a.countersigned && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => { setSignOpen((o) => !o); setErr(''); setDrawErr('') }}
            aria-expanded={signOpen} aria-controls="pb-countersign-panel" data-testid="pb-countersign">
            <FileSignature size={15} aria-hidden="true" /> Countersign
          </button>
        )}
      </div>
      {!readOnly && signed && !a.countersigned && signOpen && (
        <div id="pb-countersign-panel" className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid="pb-countersign-panel">
          <div>
            <SignaturePad id="pb-countersign-signature" label="Draw your signature (optional)" error={drawErr} disabled={countersign.isPending}
              describedBy={drawErr ? 'pb-countersign-signature-error' : undefined}
              onChange={(d) => { setHrDrawing(d); if (drawErr) setDrawErr('') }} />
            <FieldError id="pb-countersign-signature-error" text={drawErr} />
          </div>
          <p className="text-xs text-slate-500">Your name goes on the letter either way; the countersigned letter is sealed again.</p>
          <div className="flex flex-col sm:flex-row gap-2">
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => countersign.mutate()} disabled={countersign.isPending}
              data-testid="pb-countersign-confirm">
              {countersign.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileSignature size={15} aria-hidden="true" />} Countersign the Letter
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setSignOpen(false)} disabled={countersign.isPending}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {!readOnly && a?.status === 'sent' && <p className="text-xs text-slate-500">Sending again makes a new letter and a new link; the old ones stop working.</p>}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the card */

export function PreboardingCard({ c }) {
  const qc = useQueryClient()
  const key = ['preboarding', String(c.id)]
  const readOnly = !OPEN_STATUSES.includes(c.status)
  const [linkResult, setLinkResult] = useState(null)
  const [linkErr, setLinkErr] = useState('')
  const [view, setView] = useState(null)
  const q = useQuery({ queryKey: key, queryFn: () => api.get(`/api/candidates/${c.id}/preboarding`).then((r) => r.data) })
  const apply = (d) => {
    if (!d) return
    qc.setQueryData(key, d)
    qc.invalidateQueries({ queryKey: ['hire-check', c.id] })   // the Day 1 card's "still to do" list
    if (d.status && d.status !== c.status) {
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
    }
  }
  const refresh = () => {
    qc.invalidateQueries({ queryKey: key })
    qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
    qc.invalidateQueries({ queryKey: ['hire-check', c.id] })
  }
  const sendLink = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/preboarding/link`).then((r) => r.data),
    onSuccess: (d) => { setLinkResult(d); setLinkErr(''); toast.success(messageOk(d?.message) ? `Link sent to ${first(c)}` : 'Link ready: share it yourself') },
    onError: (e) => setLinkErr(errorText(e, 'Could not send the link')),
  })
  const closeView = () => {
    setView((v) => { if (v?.url) setTimeout(() => URL.revokeObjectURL(v.url), 1000); return null })
  }

  let body
  if (q.isLoading) body = <LoadingSpinner />
  else if (q.isError) body = <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load pre-boarding" testId="pb-load-error" />
  else {
    const d = q.data || {}
    const r = d.readiness || {}
    const keys = Object.keys(d.sections || {})
    body = (
      <>
        <p className="text-sm text-slate-600" data-testid="pb-submitted">
          {d.submitted_at ? <>{first(c)} sent their details on {fmtWhen(d.submitted_at)}.</> : <>{first(c)} has not sent their details yet.</>}
        </p>
        <div className={`rounded-lg p-3 space-y-1.5 ${r.ready ? 'bg-emerald-50 border border-emerald-200' : 'bg-slate-50 border border-slate-200'}`} data-testid="pb-readiness">
          {r.ready ? (
            <p className="flex items-center gap-1.5 text-sm font-semibold text-emerald-800" data-testid="pb-ready">
              <CheckCircle2 size={16} aria-hidden="true" /> Ready to join on {fmtDay(c.joining_date)}
            </p>
          ) : (
            <>
              <p className="text-sm font-medium text-slate-800">Before {first(c)} is ready to join:</p>
              <ul className="space-y-1 text-sm">
                {[['sections', 'Every part checked'], ['bgv', 'Background check'], ['appointment', 'Appointment letter signed both ways'],
                  ...(r.documents_due !== undefined ? [['documents_due', 'No document overdue, every form signed']] : [])].map(([k, l]) => (
                  <li key={k} className={`flex items-center gap-1.5 ${r[k] ? 'text-emerald-700' : 'text-slate-500'}`} data-testid={`pb-ready-${k}`}>
                    {r[k] ? <CheckCircle2 size={14} aria-hidden="true" /> : <XCircle size={14} aria-hidden="true" />} {l}
                  </li>
                ))}
              </ul>
              {(r.todo || []).length > 0 && (
                <ul className="list-disc ps-5 text-sm text-slate-700 space-y-0.5" aria-label="Still to do">
                  {r.todo.map((x, i) => <li key={x} data-testid={`pb-todo-${i}`}>{x}</li>)}
                </ul>
              )}
            </>
          )}
        </div>
        <PoliciesAccepted c={c} policies={d.policies} />

        {!readOnly && (
          <div className="space-y-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" onClick={() => sendLink.mutate()} disabled={sendLink.isPending}
              data-testid="pb-send-link">
              {sendLink.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send the Link Again
            </button>
            <InlineError text={linkErr} testid="pb-link-error" />
            {(linkResult || q.data?.link) && <LinkBox result={linkResult || { link: absLink(q.data.link), message: 'saved' }} c={c} />}
          </div>
        )}

        {/* waived after Day 1 too: documents due after joining are still owed */}
        <DocumentsOwed c={c} d={d} canWaive={!readOnly || c.status === 'hired'} onView={setView} refresh={refresh} />

        <ul className="space-y-2" aria-label="Parts">
          {keys.map((k) => (
            <SectionPanel key={k} c={c} k={k} sec={d.sections[k]} form={d} readOnly={readOnly} apply={apply} onView={setView} />
          ))}
        </ul>

        <BgvBox c={c} bgv={d.bgv} readOnly={readOnly} apply={apply} />
        <AppointmentBox c={c} a={d.appointment} draft={d.appointment_draft} bgvOk={!!d.readiness?.bgv} readOnly={readOnly} apply={apply} refresh={refresh} />
      </>
    )
  }
  return (
    <section className="card p-4 space-y-3" aria-labelledby="pb-card-title" data-testid="preboarding-card">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="pb-card-title" className="section-title mb-0 flex items-center gap-2"><ClipboardList size={16} className="text-brand-600" aria-hidden="true" /> Pre-boarding</h2>
        {readOnly && <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-600" data-testid="pb-read-only">Read only</span>}
      </div>
      {body}
      {view && <FilePreview view={view} onClose={closeView} />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the welcome notice (Phase 5) */

// onClose also refreshes the draft: after a send, or a 409 (sent already, or not ready)
function WelcomeDialog({ c, draft, onClose }) {
  const ents = useIndianEntities()
  const [title, setTitle] = useState(draft?.title || '')
  const [text, setText] = useState(draft?.text || '')
  const [email, setEmail] = useState(true)
  const [whatsapp, setWhatsapp] = useState(false)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const ids = draft?.audience?.entity_ids || []
  const names = ids.map((id) => (ents.data || []).find((e) => e.id === id)?.name).filter(Boolean)
  const who = !draft?.audience ? 'everyone' : names.length ? `everyone in ${names.join(', ')}` : "everyone in the joiner's company"
  const send = useMutation({
    mutationFn: (body) => api.post(`/api/candidates/${c.id}/welcome`, body).then((r) => r.data),
    onSuccess: (d) => {
      const by = [email ? `${d.emailed ?? 0} by e-mail` : '', whatsapp ? `${d.whatsapp_sent ?? 0} on WhatsApp` : ''].filter(Boolean).join(', ')
      toast.success(`Sent to ${plural(d.reached, 'person', 'people')}${by ? ` (${by})` : ''}`)
      onClose()
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.title || fe.text) { setErrs({ title: fe.title, text: fe.text }); focusFirstError(); return }
      setErr(errorText(e, 'Could not send the welcome notice'))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    if (!title.trim()) x.title = 'Give the notice a title'
    if (text.trim().length < 3) x.text = text.trim() ? 'At least 3 characters' : 'Write the notice'
    setErrs(x)
    setErr('')
    if (Object.keys(x).length) { focusFirstError(); return }
    send.mutate({ title: title.trim(), text: text.trim(), email, whatsapp })
  }
  const dirty = title !== (draft?.title || '') || text !== (draft?.text || '')
  const close = () => { if (!send.isPending && confirmDiscard(dirty)) onClose() }
  const busy = send.isPending
  return (
    <Modal title="Send Welcome Notice" titleId="jn-welcome-title-head" onClose={close} testid="jn-welcome-dialog"
      footer={(
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" form="jn-welcome-form" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="jn-welcome-send">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Megaphone size={15} aria-hidden="true" />} {busy ? 'Sending…' : 'Send'}
          </button>
        </div>
      )}>
      <form id="jn-welcome-form" className="space-y-3" onSubmit={submit} noValidate>
        <p className="text-sm text-slate-600" data-testid="jn-welcome-audience">Goes to {who} in the feed, with an in-app notice.</p>
        <div>
          <label htmlFor="jn-welcome-title" className="label label-req">Title</label>
          <input id="jn-welcome-title" className="input min-h-11 sm:min-h-0" maxLength={160} value={title} disabled={busy}
            onChange={(e) => { setTitle(e.target.value); setErrs((x) => ({ ...x, title: undefined })) }} {...errProps('jn-welcome-title', errs.title)} data-testid="jn-welcome-title" />
          <FieldError id="jn-welcome-title-error" text={errs.title} />
        </div>
        <div>
          <label htmlFor="jn-welcome-text" className="label label-req">Text</label>
          <textarea id="jn-welcome-text" className="input" rows={5} maxLength={4000} value={text} disabled={busy}
            onChange={(e) => { setText(e.target.value); setErrs((x) => ({ ...x, text: undefined })) }} {...errProps('jn-welcome-text', errs.text)} data-testid="jn-welcome-text" />
          <FieldError id="jn-welcome-text-error" text={errs.text} />
        </div>
        <fieldset className="space-y-1">
          <legend className="sr-only">Also send it</legend>
          <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0 cursor-pointer">
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={email} disabled={busy} onChange={(e) => setEmail(e.target.checked)} data-testid="jn-welcome-email" /> Also by E-mail
          </label>
          <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0 cursor-pointer">
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={whatsapp} disabled={busy} onChange={(e) => setWhatsapp(e.target.checked)} data-testid="jn-welcome-whatsapp" /> Also by WhatsApp
          </label>
        </fieldset>
        <p className="text-xs text-slate-500">It goes once: it cannot be sent again for {first(c)}.</p>
        <InlineError text={err} testid="jn-welcome-error" />
      </form>
    </Modal>
  )
}

// Once a joiner is ready to join (or hired): the all-staff welcome notice, sent once
export function WelcomeNotice({ c }) {
  const qc = useQueryClient()
  const key = ['joiner-welcome', String(c.id)]
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: key, queryFn: () => api.get(`/api/candidates/${c.id}/welcome`).then((r) => r.data) })
  if (q.isLoading) return null
  if (q.data?.sent) {
    return (
      <p className="flex items-center gap-1.5 text-sm font-medium text-emerald-700" data-testid="jn-welcome-sent">
        <CheckCircle2 size={15} aria-hidden="true" /> Welcome Notice Sent
      </p>
    )
  }
  return (
    <div className="space-y-2">
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen(true)} disabled={q.isError} data-testid="jn-welcome">
        <Megaphone size={15} aria-hidden="true" /> Send Welcome Notice
      </button>
      {q.isError && <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the welcome notice" testId="jn-welcome-load-error" />}
      {open && q.data && <WelcomeDialog c={c} draft={q.data} onClose={() => { setOpen(false); qc.invalidateQueries({ queryKey: key }) }} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── settings */

export function PreboardingSettings({ onClose }) {
  const qc = useQueryClient()
  const key = ['preboarding-settings']
  const q = useQuery({ queryKey: key, queryFn: () => api.get('/api/preboarding/settings').then((r) => r.data) })
  const [form, setForm] = useState(null)
  const [ageErr, setAgeErr] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!q.data || form) return
    setForm({
      sections: { ...(q.data.sections || {}), consent: true },
      documents: { IN: [...(q.data.documents?.IN || [])], GULF: [...(q.data.documents?.GULF || [])] },
      min_age: String(q.data.min_age ?? 18),
      policies: q.data.policies !== false,
    })
  }, [q.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: (body) => api.put('/api/preboarding/settings', body).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(key, (old) => ({ ...(old || {}), ...d }))
      qc.invalidateQueries({ queryKey: ['preboarding'] })
      setErr('')
      toast.success('Pre-boarding settings saved')
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.min_age) { setAgeErr(fe.min_age); focusFirstError(); return }
      setErr(errorText(e, 'Could not save the settings'))
    },
  })
  const allSections = q.data?.all_sections || Object.keys(SECTION_LABELS)
  const kinds = q.data?.doc_kinds || Object.keys(DOC_LABELS)
  const toggleDoc = (region, kind) => setForm((f) => {
    const have = f.documents[region] || []
    return { ...f, documents: { ...f.documents, [region]: have.includes(kind) ? have.filter((x) => x !== kind) : [...have, kind] } }
  })
  const submit = (e) => {
    e.preventDefault()
    const age = Number(form.min_age)
    if (!Number.isInteger(age) || age < 14 || age > 21) { setAgeErr('A whole number from 14 to 21.'); document.getElementById('pb-set-min-age')?.focus(); return }
    setAgeErr('')
    setErr('')
    save.mutate({ sections: { ...form.sections, consent: true }, documents: form.documents, min_age: age, policies: !!form.policies })
  }
  return (
    <section className="card p-4 space-y-4" id="pb-settings" data-testid="pb-settings" aria-labelledby="pb-settings-title">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="pb-settings-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><Settings2 size={16} className="text-brand-600" aria-hidden="true" /> Pre-boarding Settings</h2>
          <p className="text-xs text-slate-500 mt-0.5">What joiners fill in on their pre-boarding link. Changes apply to every open link at once.</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close the pre-boarding settings" data-testid="pb-settings-close"
          className="p-2 -m-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center shrink-0">
          <X size={18} />
        </button>
      </div>
      {q.isLoading || (!form && !q.isError) ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the pre-boarding settings" testId="pb-settings-error" />
      ) : (
        <form onSubmit={submit} noValidate className="space-y-4">
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">Parts to Ask For</legend>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
              {allSections.map((k) => (
                <label key={k} htmlFor={`pb-set-section-${k}`} className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0 cursor-pointer">
                  <input id={`pb-set-section-${k}`} type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={k === 'consent' || !!form.sections[k]}
                    disabled={k === 'consent'} onChange={(e) => setForm((f) => ({ ...f, sections: { ...f.sections, [k]: e.target.checked } }))} />
                  <span>{SECTION_LABELS[k] || k}{k === 'consent' && <span className="text-slate-400"> (always on)</span>}</span>
                </label>
              ))}
            </div>
          </fieldset>
          {REGIONS.map(([region, label]) => (
            <fieldset key={region} className="space-y-2" disabled={!form.sections.documents}>
              <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">Documents needed: {label}</legend>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
                {kinds.map((kind) => (
                  <label key={kind} htmlFor={`pb-set-doc-${region}-${kind}`} className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0 cursor-pointer">
                    <input id={`pb-set-doc-${region}-${kind}`} type="checkbox" className="h-4 w-4 rounded border-slate-300"
                      checked={(form.documents[region] || []).includes(kind)} onChange={() => toggleDoc(region, kind)} />
                    <span>{DOC_LABELS[kind] || kind}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          {!form.sections.documents && <p className="text-xs text-slate-500">Documents are switched off, so no document is asked for.</p>}
          <fieldset className="space-y-2 max-w-xl">
            <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">Company Policies</legend>
            <Switch id="pb-set-policies" label="Policies on the Join Link" checked={!!form.policies} testid="p11-pb-set-policies"
              hint={'Joiners read and accept the published policies marked "Everyone must accept it" for their company, site or department, before Day 1. This never holds up Ready to Join.'}
              onChange={(v) => setForm((f) => ({ ...f, policies: v }))} />
          </fieldset>
          <div className="max-w-[12rem]">
            <label htmlFor="pb-set-min-age" className="label label-req">Minimum age</label>
            <input id="pb-set-min-age" type="number" inputMode="numeric" min={14} max={21} step={1} dir="ltr" className="input min-h-11 sm:min-h-0 text-start"
              value={form.min_age} onChange={(e) => { setForm((f) => ({ ...f, min_age: e.target.value })); if (ageErr) setAgeErr('') }}
              aria-describedby="pb-set-min-age-hint" {...errProps('pb-set-min-age', ageErr)} />
            <p id="pb-set-min-age-hint" className="text-xs text-slate-500 mt-1">14 to 21. The date of birth is checked against it.</p>
            <FieldError id="pb-set-min-age-error" text={ageErr} />
          </div>
          <InlineError text={err} testid="pb-settings-save-error" />
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose}>Close</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="pb-settings-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Settings'}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
