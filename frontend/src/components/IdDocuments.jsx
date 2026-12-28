import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  IdCard, Plus, Trash2, Loader2, Pencil, CheckCircle2, XCircle, Paperclip, Share2, History, ChevronRight, X, CalendarClock, AlertTriangle,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { usePeople, personText, fmtDay } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { useConfirm } from './hiringCommon'
import EmptyState from './EmptyState'
import LoadingSpinner from './LoadingSpinner'
import RevealField from './RevealField'
import { checkForm, focusFirstError, invalidProps, confirmDiscard, isoDaysFromToday } from '../services/validate'
import {
  useVaultMeta, useVaultRefresh, useVerify, RejectForm, ExpiryBadge, CheckBadge, FileButton, fileProblem, sourceText,
  RestrictedBadge, RestrictedNote,
} from './vaultCommon'
import RestrictToggle from './RestrictToggle'

export const EXPIRY_TONE = {
  expired: ['Expired', 'bg-red-100 text-red-700'],
  30: ['≤ 30 days', 'bg-orange-100 text-orange-700'],
  60: ['≤ 60 days', 'bg-amber-100 text-amber-700'],
  90: ['≤ 90 days', 'bg-yellow-100 text-yellow-700'],
  ok: ['Valid', 'bg-green-100 text-green-700'],
  no_expiry: ['No expiry', 'bg-slate-100 text-slate-500'],
}
const EMPTY = { kind: 'passport', number: '', issuing_country: '', issue_date: '', expiry_date: '', notes: '', review_date: '' }
const FORM_KEYS = Object.keys(EMPTY)
// 40 B: as DocIn in routers/org.py
const DOC_RULES = { number: { max: 60 }, issuing_country: { min: 2, max: 2 }, notes: { max: 300 } }
const DOC_FIELDS = ['kind', 'number', 'issuing_country', 'issue_date', 'expiry_date', 'notes', 'review_date']
// §77: DocIn.review_in_range, a year back to 10 years ahead
const REVIEW_TEXT = 'Between a year ago and 10 years from today'
const reviewRule = () => ({ minDate: isoDaysFromToday(-366), maxDate: isoDaysFromToday(3660), minDateText: REVIEW_TEXT, maxDateText: REVIEW_TEXT })
// The 90 / 60 / 30-day alert band ("≤ 30 days"), as HR's lists word it
const bucket = (d) => {
  const n = d.days_left
  if (n == null || n < 0) return ''
  return n <= 30 ? EXPIRY_TONE[30][0] : n <= 60 ? EXPIRY_TONE[60][0] : n <= 90 ? EXPIRY_TONE[90][0] : ''
}

/* Passport, visa, Emirates ID / Iqama, work permit, insurance, licences, certificates, with their expiry
 * (HR alerts at 90 / 60 / 30 days; an expired work authorisation is flagged on the Roster).
 * Phase 14 D: HR's check (Verify / Reject with a reason) of what the person added, the scan (view, or attach
 * one to a document HR typed in), sharing one with a manager, and the older (replaced) versions. */

// HR attaches a scan (photo or PDF) to a document they added
function AttachScan({ doc }) {
  const refresh = useVaultRefresh()
  const [err, setErr] = useState('')
  const up = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file, file.name || 'document')
      return api.post(`/api/vault/documents/${doc.id}/file`, fd).then((r) => r.data)
    },
    onSuccess: () => { setErr(''); toast.success('Scan attached'); refresh() },
    onError: (e) => { const t = splitErrors(e, [], 'Could not attach the scan').toast; setErr(t); toast.error(t) },
  })
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    const bad = fileProblem(f)
    if (bad) { setErr(bad); return }
    setErr('')
    up.mutate(f)
  }
  const id = `iddoc-attach-input-${doc.id}`
  return (
    <span className="inline-flex flex-col gap-1">
      <input id={id} type="file" accept="image/*,application/pdf" className="sr-only peer" onChange={pick} disabled={up.isPending}
        data-testid={`iddoc-attach-${doc.id}`} aria-label={`Attach a scan of the ${doc.label}`} />
      <label htmlFor={id}
        className={`btn-secondary text-xs min-h-11 sm:min-h-0 justify-center cursor-pointer peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500 ${up.isPending ? 'opacity-60 pointer-events-none' : ''}`}>
        {up.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Paperclip size={14} aria-hidden="true" />} {up.isPending ? 'Uploading…' : 'Attach a Scan'}
      </label>
      {err && <FormError text={err} testid={`iddoc-attach-error-${doc.id}`} />}
    </span>
  )
}

// HR shares a document with one or more managers (they see it under My documents, "Shared with me")
function ShareForm({ doc, onDone }) {
  const refresh = useVaultRefresh()
  const people = usePeople()
  const [chosen, setChosen] = useState((doc.shared_with || []).map(Number))
  const [find, setFind] = useState('')
  const [error, setError] = useState('')
  const managers = (people.data || []).filter((p) => p.is_active !== false && ['manager', 'admin'].includes(p.role) && p.id !== doc.employee_id)
  const shown = find.trim() ? managers.filter((p) => personText(p).toLowerCase().includes(find.trim().toLowerCase())) : managers
  const save = useMutation({
    mutationFn: () => api.put(`/api/vault/documents/${doc.id}/share`, { manager_ids: chosen }).then((r) => r.data),
    onSuccess: () => { toast.success(chosen.length ? `${doc.label} shared` : `${doc.label} no longer shared`); refresh(); onDone() },
    onError: (e) => { const r = splitErrors(e, [], 'Could not share it'); setError(r.toast); toast.error(r.toast) },
  })
  const fid = `iddoc-share-find-${doc.id}`
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50/60 p-3 space-y-2" onSubmit={(e) => { e.preventDefault(); save.mutate() }}
      aria-label={`Share the ${doc.label}`} data-testid={`iddoc-share-form-${doc.id}`}>
      <p className="text-sm font-medium text-slate-800">Share with a Manager</p>
      <p className="text-xs text-slate-500">They see it (the number partly hidden) under My documents. Untick to stop sharing.</p>
      <label htmlFor={fid} className="sr-only">Find a manager</label>
      <input id={fid} type="search" maxLength={100} className="input min-h-11 sm:min-h-0" placeholder="Find a manager…" value={find} onChange={(e) => setFind(e.target.value)} />
      {people.isLoading ? <LoadingSpinner size="sm" /> : (
        <div className="relative max-h-44 overflow-y-auto rounded-md border border-slate-200 bg-white divide-y divide-slate-100">
          {shown.map((p) => (
            <label key={p.id} className="flex items-center gap-2.5 px-3 py-2 min-h-11 sm:min-h-0 text-sm cursor-pointer hover:bg-slate-50">
              <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600 shrink-0" checked={chosen.includes(p.id)}
                onChange={(e) => setChosen((c) => (e.target.checked ? [...c, p.id] : c.filter((x) => x !== p.id)))}
                data-testid={`iddoc-share-pick-${doc.id}-${p.id}`} />
              <span className="min-w-0 break-words">{personText(p)}</span>
            </label>
          ))}
          {!shown.length && <p className="px-3 py-2 text-xs text-slate-500">No manager found.</p>}
        </div>
      )}
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone} disabled={save.isPending}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`iddoc-share-save-${doc.id}`}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Share2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

// §77: HR re-checks a document by its review date; shown when it is due within 30 days or overdue
function ReviewChip({ d, testid }) {
  if (!d.review_date || !['due', 'overdue'].includes(d.review_state)) return null
  const late = d.review_state === 'overdue'
  const Icon = late ? AlertTriangle : CalendarClock
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${late ? 'bg-red-50 text-red-700' : 'bg-amber-50 text-amber-800'}`}
      data-testid={testid}>
      <Icon size={12} aria-hidden="true" /> {late ? 'Review Overdue' : 'Review Due'} · {fmtDay(d.review_date)}
    </span>
  )
}

function DocRow({ d, isHR, onEdit, onRemove, removing, old = false, peopleById }) {
  const verify = useVerify()
  const [open, setOpen] = useState(null)        // null | 'reject' | 'share'
  const status = d.status && ['pending', 'verified', 'rejected'].includes(d.status) ? d.status : d.check
  const sharedNames = (d.shared_with || []).map((i) => peopleById[i]?.name || `#${i}`)
  // Phase 5: hidden = restricted and this person may not open it (listed, nothing more)
  const act = isHR && !old && !d.hidden
  const canView = !!d.file && !d.hidden
  const reviewBy = isHR && !old && d.review_date && d.review_state === 'ok'
  return (
    <li className="py-3 space-y-2 text-sm" data-testid={`id-doc-${d.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-medium text-slate-900 break-words">{d.label}</p>
          <p className="text-xs text-slate-600 break-words">
            {d.number && (d.number.includes('•')
              ? <RevealField value={d.number} canReveal={!!d.can_reveal} label={`${d.label} number`} testid={`iddoc-number-${d.id}`}
                onReveal={() => api.post(`/api/vault/documents/${d.id}/reveal`).then((r) => r.data.id_number)} />
              : <span className="font-mono" dir="ltr">{d.number}</span>)}
            {d.issuing_country && <span>{d.number ? ' · ' : ''}{d.issuing_country}</span>}
            {d.expiry_date && <span>{d.number || d.issuing_country ? ' · ' : ''}expires {d.expiry_date}{bucket(d) ? ` (${bucket(d)})` : ''}</span>}
            {reviewBy && <span>{d.number || d.issuing_country || d.expiry_date ? ' · ' : ''}review by {fmtDay(d.review_date)}</span>}
            {sourceText(d.source) && <span className="text-slate-500">{d.number || d.issuing_country || d.expiry_date || reviewBy ? ' · ' : ''}{sourceText(d.source)}</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {d.restricted && <RestrictedBadge testid={`iddoc-restricted-${d.id}`} />}
          {d.expiry_date ? <ExpiryBadge doc={d} /> : <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-600">No expiry</span>}
          {isHR && !old && <ReviewChip d={d} testid={`p11-iddoc-review-${d.id}`} />}
          {!old && status && <CheckBadge status={status} testid={`iddoc-status-${d.id}`} />}
        </div>
      </div>
      {d.hidden && <RestrictedNote testid={`iddoc-hidden-${d.id}`} />}
      {!old && !d.hidden && status === 'rejected' && d.reject_reason && (
        <p className="text-xs text-red-700 break-words" data-testid={`iddoc-reason-text-${d.id}`}>Not accepted: {d.reject_reason}</p>
      )}
      {!old && sharedNames.length > 0 && (
        <p className="text-xs text-slate-600 flex items-start gap-1.5"><Share2 size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> Shared with {sharedNames.join(', ')}</p>
      )}
      {(canView || act) && <div className="flex flex-wrap gap-2">
        {canView && <FileButton url={d.file.url} name={d.file.name} title={d.label} label="View File" testid={`iddoc-view-${d.id}`} className="text-xs" />}
        {act && !d.file && <AttachScan doc={d} />}
        {act && status === 'pending' && open !== 'reject' && (
          <>
            <button type="button" className="btn-primary text-xs min-h-11 sm:min-h-0 justify-center" disabled={verify.isPending}
              onClick={() => verify.mutate(d.id)} data-testid={`iddoc-verify-${d.id}`}>
              {verify.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={14} aria-hidden="true" />} Verify
            </button>
            <button type="button" className="btn-secondary text-xs text-red-700 min-h-11 sm:min-h-0 justify-center" disabled={verify.isPending}
              onClick={() => setOpen('reject')} data-testid={`iddoc-reject-${d.id}`}>
              <XCircle size={14} aria-hidden="true" /> Reject
            </button>
          </>
        )}
        {act && !d.restricted && open !== 'share' && (
          <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen('share')}
            data-testid={`iddoc-share-${d.id}`}>
            <Share2 size={14} aria-hidden="true" /> Share with a Manager
          </button>
        )}
        {act && <RestrictToggle doc={d} testid={`iddoc-restrict-${d.id}`} />}
        {act && (
          <span className="inline-flex gap-1 ms-auto">
            <button type="button" className="p-2 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center rounded text-slate-400 hover:text-brand-600"
              aria-label={`Edit ${d.label}`} onClick={onEdit}><Pencil size={14} /></button>
            <button type="button" className="p-2 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center rounded text-slate-400 hover:text-red-600"
              aria-label={`Remove ${d.label}`} onClick={onRemove} disabled={removing}><Trash2 size={14} /></button>
          </span>
        )}
      </div>}
      {open === 'reject' && (
        <RejectForm doc={d} reasonId={`iddoc-reason-${d.id}`} yesTestid={`iddoc-reject-yes-${d.id}`} onCancel={() => setOpen(null)} onDone={() => setOpen(null)} />
      )}
      {open === 'share' && !d.restricted && <ShareForm doc={d} onDone={() => setOpen(null)} />}
    </li>
  )
}

export default function IdDocuments({ employeeId }) {
  const qc = useQueryClient()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const meta = useVaultMeta()
  const refreshVault = useVaultRefresh()
  const [form, setFormRaw] = useState(null)              // null | {…EMPTY, id?}
  const [start, setStart] = useState(null)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const setForm = (f) => { setFormRaw(f); setStart(f); setErrors({}); setFormError('') }
  const closeForm = () => { if (confirmDiscard(JSON.stringify(form) !== JSON.stringify(start))) setForm(null) }
  // HR: the vault's view (HR's check, sharing, older versions); anyone else: the plain list
  const vault = useQuery({
    queryKey: ['vault-employee', employeeId],
    queryFn: () => api.get(`/api/vault/employees/${employeeId}`).then((r) => r.data),
    enabled: isHR,
  })
  const plain = useQuery({
    queryKey: ['id-docs', employeeId],
    queryFn: () => api.get(`/api/org/employees/${employeeId}/documents`).then((r) => r.data),
    enabled: !isHR,
  })
  const people = usePeople(isHR)
  const peopleById = Object.fromEntries((people.data || []).map((p) => [p.id, p]))
  const docs = isHR ? vault.data?.documents || [] : (plain.data || []).map((d) => ({ ...d, status: d.check }))
  const history = isHR ? vault.data?.history || [] : []
  const isLoading = isHR ? vault.isLoading : plain.isLoading
  const refresh = () => { qc.invalidateQueries({ queryKey: ['id-docs', employeeId] }); refreshVault() }
  const save = useMutation({
    mutationFn: (f) => {
      const body = { kind: f.kind, number: f.number || null, issuing_country: f.issuing_country || null,
        issue_date: f.issue_date || null, expiry_date: f.expiry_date || null, notes: f.notes || null, review_date: f.review_date || null }
      return (f.id ? api.put(`/api/org/documents/${f.id}`, body) : api.post(`/api/org/employees/${employeeId}/documents`, body)).then((r) => r.data)
    },
    onSuccess: (d) => { refresh(); setForm(null); toast.success(`${d.label} saved`) },
    onError: (e) => {
      const r = splitErrors(e, DOC_FIELDS, 'Could not save the document')
      setErrors(r.fields); setFormError(r.text); focusFirstError()
    },
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/org/documents/${id}`),
    onSuccess: () => { refresh(); toast.success('Document removed') },
    onError: (e) => toast.error(errorText(e, 'Could not remove the document')),
  })
  const set = (k) => (e) => { setFormRaw({ ...form, [k]: e.target.value }); setErrors(({ [k]: _drop, ...rest }) => rest); setFormError('') }
  const submit = (e) => {
    e.preventDefault()
    const kept = form.id && form.review_date && form.review_date === start?.review_date   // an overdue date left as it is
    const errs = checkForm(form, { ...DOC_RULES, ...(kept ? {} : { review_date: reviewRule() }) })
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate(form)
  }
  const err = (id, k) => errors[k] ? <p id={`${id}-error`} className="field-error" role="alert">{errors[k]}</p> : null
  const waiting = docs.filter((d) => d.status === 'pending' && !d.hidden).length
  const [ask, askDialog] = useConfirm()

  return (
    <div className="card p-4 sm:p-6 space-y-3" data-testid="id-documents">
      {askDialog}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="section-title flex items-center gap-2 mb-0"><IdCard size={16} aria-hidden="true" /> ID Documents &amp; Expiry</h2>
        {isHR && !form && <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => setForm(EMPTY)}><Plus size={14} /> Add</button>}
      </div>
      {isHR && waiting > 0 && (
        <p className="text-xs text-sky-900 rounded-md bg-sky-50 border border-sky-200 px-3 py-2" data-testid="iddoc-waiting">
          {waiting === 1 ? '1 document waits' : `${waiting} documents wait`} for your check: look at the file, then Verify or Reject.
        </p>
      )}
      {form && (
        <form className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 rounded-lg border border-slate-200 p-3" onSubmit={submit} noValidate>
          <div className="sm:col-span-1"><label className="label label-req" htmlFor="idd-kind">Document</label>
            <select id="idd-kind" className="input" value={form.kind} onChange={set('kind')}>
              {meta.groups.map((g) => (
                <optgroup key={g.id} label={g.label}>{g.kinds.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}</optgroup>
              ))}
            </select></div>
          <div><label className="label" htmlFor="idd-number">Number</label><input id="idd-number" className="input" maxLength={60} autoComplete="off" value={form.number} onChange={set('number')} {...invalidProps('idd-number', errors.number)} />{err('idd-number', 'number')}
            {String(form.number || '').includes('•') && <p className="text-xs text-slate-500 mt-1">Masked: leave it to keep the number, or type the new one.</p>}</div>
          <div><label className="label" htmlFor="idd-country">Issued by (country code)</label><input id="idd-country" className="input uppercase" maxLength={2} placeholder="AE" autoComplete="off" value={form.issuing_country} onChange={set('issuing_country')} {...invalidProps('idd-country', errors.issuing_country)} />{err('idd-country', 'issuing_country')}</div>
          <div><label className="label" htmlFor="idd-issue">Issued</label><input id="idd-issue" type="date" className="input" value={form.issue_date} onChange={set('issue_date')} {...invalidProps('idd-issue', errors.issue_date)} />{err('idd-issue', 'issue_date')}</div>
          <div><label className="label" htmlFor="idd-expiry">Expires</label><input id="idd-expiry" type="date" className="input" value={form.expiry_date} onChange={set('expiry_date')} {...invalidProps('idd-expiry', errors.expiry_date)} />{err('idd-expiry', 'expiry_date')}</div>
          <div>
            <label className="label" htmlFor="idd-review">Review By <span className="font-normal text-slate-500">(optional)</span></label>
            <input id="idd-review" type="date" className="input" min={isoDaysFromToday(-366)} max={isoDaysFromToday(3660)} value={form.review_date} onChange={set('review_date')}
              aria-invalid={errors.review_date ? true : undefined} aria-describedby={errors.review_date ? 'idd-review-hint idd-review-error' : 'idd-review-hint'}
              data-testid="p11-iddoc-review-date" />
            <p id="idd-review-hint" className="text-xs text-slate-500 mt-1">
              HR is reminded 30 days before and on the day.{form.id ? '' : " Left empty, the category's review interval applies, if one is set."}
            </p>
            {err('idd-review', 'review_date')}
          </div>
          <div className="sm:col-span-2 lg:col-span-3"><label className="label" htmlFor="idd-notes">Notes</label><input id="idd-notes" className="input" maxLength={300} value={form.notes} onChange={set('notes')} {...invalidProps('idd-notes', errors.notes)} />{err('idd-notes', 'notes')}</div>
          <p className="sm:col-span-2 lg:col-span-3 text-xs text-slate-500">Save it, then "Attach a Scan" to add the photo or PDF.</p>
          {formError && <div className="sm:col-span-2 lg:col-span-3"><FormError text={formError} /></div>}
          <div className="sm:col-span-2 lg:col-span-3 flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={closeForm}><X size={14} aria-hidden="true" /> Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}</button>
          </div>
        </form>
      )}
      {isLoading ? <LoadingSpinner size="sm" /> : docs.length === 0 ? (
        <EmptyState compact icon={IdCard} title="No ID Documents Yet"
          text={isHR ? 'Add their passport, visa or ID with its expiry, and HR is reminded before it runs out.' : 'Their passport, visa and IDs show here.'} />
      ) : (
        <ul className="divide-y divide-slate-100">
          {docs.map((d) => (
            <DocRow key={d.id} d={d} isHR={isHR} peopleById={peopleById} removing={remove.isPending}
              onEdit={() => setForm({ ...EMPTY, ...Object.fromEntries(FORM_KEYS.map((k) => [k, d[k] ?? ''])), id: d.id })}
              onRemove={async () => { if (await ask({ title: 'Remove Document?', text: `Remove the ${d.label}?`, confirmLabel: 'Remove', danger: true })) remove.mutate(d.id) }} />
          ))}
        </ul>
      )}
      {history.length > 0 && (
        <details className="group rounded-lg border border-slate-200 px-3" data-testid="iddoc-history">
          <summary className="cursor-pointer list-none flex items-center gap-2 min-h-11 text-sm font-medium text-slate-700">
            <History size={14} aria-hidden="true" /> Older Versions ({history.length})
            <ChevronRight size={14} className="ms-auto transition-transform group-open:rotate-90 rtl:rotate-180" aria-hidden="true" />
          </summary>
          <ul className="divide-y divide-slate-100 pb-2">
            {history.map((d) => <DocRow key={d.id} d={d} isHR={isHR} peopleById={peopleById} old />)}
          </ul>
        </details>
      )}
    </div>
  )
}
