import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  FolderLock, Plus, Loader2, Camera, Upload, X, Info, History, ScrollText, CheckCircle2, FileText, Users2, ChevronRight,
  AlertTriangle, RotateCcw, FileSignature, IdCard, Download, Send, Clock, XCircle, CalendarClock,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, todayIso, letterLabel } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { confirmDiscard } from '../services/validate'
import {
  useVaultMeta, useVaultRefresh, myPoliciesQuery, EXPIRY_NEEDED, ExpiryBadge, CheckBadge, DocFacts, FileButton, fileProblem,
  sourceText, useDay,
} from '../components/vaultCommon'
import MyToSign, { myToSignQuery } from '../components/MyToSign'
import { useI18n } from '../i18n'
import Tabs from '../components/Tabs'

/* Phase 14 D: my documents (everyone, phone first). My ID, permits, licences and certificates with their
 * expiry and HR's check; the policies I must read and accept; the letters and files HR has for me; and,
 * for a manager, the documents HR shared with them. Phase 5: the documents still owed from joining (to_send). */

const FIELDS = ['kind', 'number', 'issuing_country', 'issue_date', 'expiry_date', 'notes', 'file']
const IDS = { kind: 'dv-kind', number: 'dv-number', issuing_country: 'dv-country', issue_date: 'dv-issue', expiry_date: 'dv-expiry', notes: 'dv-notes', file: 'dv-file' }
const EMPTY = { kind: '', number: '', issuing_country: '', issue_date: '', expiry_date: '', notes: '' }
const mb = (n) => `${(Number(n || 0) / (1024 * 1024)).toFixed(1)} MB`

// item: a document owed from joining (sent with its item_key; its name goes in the notes for HR)
function AddDocumentForm({ meta, docs, preset, item, onClose }) {
  const { t } = useI18n()
  const refresh = useVaultRefresh()
  const [start] = useState(() => ({ ...EMPTY, kind: preset || '', notes: item?.label || '' }))
  const [form, setForm] = useState(start)
  const [file, setFile] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const refs = useRef({})
  const titleRef = useRef(null)
  const reg = (k) => (el) => { refs.current[k] = el }
  const focusFirst = (errs) => {
    const k = FIELDS.find((f) => errs[f])
    if (k) refs.current[k]?.focus()
  }
  // Opened from Documents to Send: brought into view, its title read out
  useEffect(() => {
    if (!item) return
    titleRef.current?.closest('form')?.scrollIntoView?.({ block: 'start' })
    titleRef.current?.focus({ preventScroll: true })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      for (const k of FIELDS.slice(0, -1)) fd.append(k, k === 'issuing_country' ? form[k].trim().toUpperCase() : form[k].trim())
      if (item) fd.append('item_key', item.key)
      fd.append('file', file, file.name || 'document')
      return api.post('/api/vault/me/documents', fd).then((r) => r.data)
    },
    onSuccess: (d) => {
      toast.success(t('doc.added', { label: item?.label || meta.kindLabel(d.kind) || d.label }))
      refresh()
      onClose()
    },
    onError: (e) => {
      const status = e?.response?.status
      const r = splitErrors(e, FIELDS, t('doc.add_failed'))
      if (item && r.fields.item_key) { toast.error(t('doc.send.gone')); refresh(); onClose(); return }   // no longer owed
      const fields = { ...r.fields }
      if ((status === 413 || status === 415) && !fields.file) fields.file = r.toast
      setErrors(fields)
      setError(status === 413 || status === 415 ? '' : r.text)
      toast.error(r.toast)
      setTimeout(() => focusFirst(fields), 0)              // the fields are disabled while saving
    },
  })

  const check = () => {
    const errs = {}
    const label = meta.kindLabel(form.kind)
    if (!form.kind) errs.kind = t('doc.err.kind')
    const cc = form.issuing_country.trim()
    if (cc && !/^[A-Za-z]{2}$/.test(cc)) errs.issuing_country = t('doc.err.country')
    if (form.issue_date && form.issue_date > todayIso()) errs.issue_date = t('doc.err.future')
    if (EXPIRY_NEEDED.includes(form.kind) && !form.expiry_date) errs.expiry_date = t('doc.err.expiry_needed', { label: label.toLowerCase() })
    else if (form.issue_date && form.expiry_date && form.expiry_date < form.issue_date) errs.expiry_date = t('doc.err.expiry_before')
    else if (form.expiry_date && form.expiry_date < todayIso()) errs.expiry_date = t('doc.err.expired')
    const bad = fileProblem(file, t)
    if (bad) errs.file = file ? bad : t('doc.err.no_file')
    return errs
  }

  const submit = (e) => {
    e.preventDefault()
    const errs = check()
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirst(errs); return }
    save.mutate()
  }

  const set = (k) => (e) => {
    setForm((f) => ({ ...f, [k]: e.target.value }))
    setErrors((x) => { const n = { ...x }; delete n[k]; return n })
  }
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    setFile(f)
    const bad = fileProblem(f, t)
    setErrors((x) => { const n = { ...x }; if (bad) n.file = bad; else delete n.file; return n })
  }
  const busy = save.isPending
  const dirty = !!file || Object.keys(start).some((k) => form[k] !== start[k])
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const same = form.kind && form.kind !== 'other' ? docs.find((d) => d.kind === form.kind) : null   // 42: "Other" never replaces

  const field = (k, label, input, hint, req = false) => (
    <div className="min-w-0">
      <label htmlFor={IDS[k]} className={`label${req ? ' label-req' : ''}`}>{label}</label>
      {input}
      {hint && !errors[k] && <p className="text-xs text-slate-500 mt-1">{hint}</p>}
      <FieldError id={`${IDS[k]}-error`} text={errors[k]} />
    </div>
  )

  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate aria-labelledby="dv-title" data-testid="dv-form">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id="dv-title" ref={titleRef} tabIndex={-1} className="section-title mb-0 [overflow-wrap:anywhere]">
            {item ? t('doc.send.form_title', { label: item.label }) : t('doc.add')}
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">{item ? t('doc.send.form_hint') : t('doc.add_hint')}</p>
        </div>
        <button type="button" onClick={close} aria-label={t('doc.close_form')} disabled={busy}
          className="p-2 -me-2 -mt-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center shrink-0">
          <X size={18} aria-hidden="true" />
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="sm:col-span-2">
          {field('kind', t('doc.f.kind'), (
            <select id="dv-kind" ref={reg('kind')} className="input min-h-11 sm:min-h-0" value={form.kind} onChange={set('kind')} disabled={busy}
              {...errProps('dv-kind', errors.kind)}>
              <option value="">{t('doc.choose')}</option>
              {meta.groups.map((g) => (
                <optgroup key={g.id} label={g.label}>
                  {g.kinds.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
                </optgroup>
              ))}
            </select>
          ), '', true)}
          {same && (
            <p className="text-xs text-sky-800 mt-1 flex items-start gap-1.5" data-testid="dv-replaces">
              <History size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>{t('doc.replaces', { label: (meta.kindLabel(same.kind) || same.label).toLowerCase() })}</span>
            </p>
          )}
        </div>
        {field('number', t('doc.f.number'), (
          <input id="dv-number" ref={reg('number')} className="input min-h-11 sm:min-h-0 font-mono" dir="ltr" maxLength={60} autoComplete="off"
            value={form.number} onChange={set('number')} disabled={busy} {...errProps('dv-number', errors.number)} />
        ))}
        {field('issuing_country', t('doc.f.country'), (
          <input id="dv-country" ref={reg('issuing_country')} className="input min-h-11 sm:min-h-0 uppercase" dir="ltr" maxLength={2} autoComplete="off"
            placeholder="IN" value={form.issuing_country} onChange={set('issuing_country')} disabled={busy} {...errProps('dv-country', errors.issuing_country)} />
        ), t('doc.f.country_hint'))}
        {field('issue_date', t('doc.f.issued'), (
          <input id="dv-issue" ref={reg('issue_date')} type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={form.issue_date}
            onChange={set('issue_date')} disabled={busy} {...errProps('dv-issue', errors.issue_date)} />
        ))}
        {field('expiry_date', EXPIRY_NEEDED.includes(form.kind) ? t('doc.f.expires_needed') : t('doc.f.expires'), (
          <input id="dv-expiry" ref={reg('expiry_date')} type="date" className="input min-h-11 sm:min-h-0" min={todayIso()}
            value={form.expiry_date} onChange={set('expiry_date')} disabled={busy} {...errProps('dv-expiry', errors.expiry_date)} />
        ), EXPIRY_NEEDED.includes(form.kind) ? '' : t('doc.f.expires_hint'), EXPIRY_NEEDED.includes(form.kind))}
        <div className="sm:col-span-2">
          {field('notes', t('doc.f.notes'), (
            <textarea id="dv-notes" ref={reg('notes')} rows={2} className="input" maxLength={300} value={form.notes}
              onChange={set('notes')} disabled={busy} {...errProps('dv-notes', errors.notes)} />
          ))}
        </div>
      </div>

      <fieldset className="space-y-2">
        <legend className="label label-req">{t('doc.f.file')}</legend>
        <div className="flex flex-col sm:flex-row gap-2">
          <input id="dv-camera" type="file" accept="image/*" capture="environment" className="sr-only peer/cam" onChange={pick} disabled={busy}
            data-testid="dv-camera" aria-label={t('doc.f.camera_label')} />
          <label htmlFor="dv-camera"
            className={`btn-secondary sm:hidden min-h-11 justify-center cursor-pointer peer-focus-visible/cam:ring-2 peer-focus-visible/cam:ring-brand-500 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
            <Camera size={15} aria-hidden="true" /> {t('doc.f.take_photo')}
          </label>
          <input id="dv-file" ref={reg('file')} type="file" accept="image/*,application/pdf" className="sr-only peer/file" onChange={pick} disabled={busy}
            data-testid="dv-file" aria-label={t('doc.f.file_label')} {...errProps('dv-file', errors.file)} />
          <label htmlFor="dv-file"
            className={`btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer peer-focus-visible/file:ring-2 peer-focus-visible/file:ring-brand-500 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
            <Upload size={15} aria-hidden="true" /> {file ? t('doc.f.choose_another') : t('doc.f.choose_file')}
          </label>
        </div>
        {file && (
          <p className="text-sm text-slate-700 flex items-center gap-1.5 min-w-0" data-testid="dv-file-name">
            <FileText size={14} className="shrink-0 text-slate-400" aria-hidden="true" />
            <span className="truncate min-w-0" title={file.name}>{file.name}</span>
            <span className="text-xs text-slate-500 shrink-0" dir="ltr">({mb(file.size)})</span>
          </p>
        )}
        <p className="text-xs text-slate-500">{t('doc.f.photo_hint')}</p>
        <FieldError id="dv-file-error" text={errors.file} />
      </fieldset>

      <FormError text={error} testid="dv-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>{t('doc.cancel')}</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="dv-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : item ? <Send size={15} aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />}
          {busy ? t('doc.saving') : item ? t('doc.send.send') : t('doc.save')}
        </button>
      </div>
    </form>
  )
}

function DocCard({ d, meta, onAgain, old = false }) {
  const { t } = useI18n()
  const day = useDay()
  const label = meta.kindLabel(d.kind) || d.label
  return (
    <li className={`card p-4 space-y-3 ${d.status === 'rejected' && !old ? 'border-red-200' : ''}`} data-testid={`mydoc-${d.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 break-words">{label}</p>
          {sourceText(d.source, t) && <p className="text-xs text-slate-500">{d.source === 'employee' ? t('doc.src.you') : sourceText(d.source, t)}</p>}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {d.expiry_date ? <ExpiryBadge doc={d} testid={`mydoc-expiry-${d.id}`} />
            : <span className="text-[11px] text-slate-500 self-center" data-testid={`mydoc-expiry-${d.id}`}>{t('doc.no_expiry')}</span>}
          {!old && <CheckBadge status={d.status} testid={`mydoc-status-${d.id}`} />}
        </div>
      </div>
      <DocFacts doc={d} />
      {d.notes && <p className="text-xs text-slate-600 break-words">{d.notes}</p>}
      {!old && d.status === 'rejected' && (
        <div className="rounded-lg bg-red-50 border border-red-200 p-3 space-y-2" data-testid={`mydoc-rejected-${d.id}`}>
          <p className="text-sm text-red-800 break-words"><span className="font-semibold">{t('doc.not_accepted')}</span> {d.reject_reason || t('doc.no_reason')}</p>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => onAgain(d.kind)}
            data-testid={`mydoc-again-${d.id}`}>
            <RotateCcw size={15} aria-hidden="true" /> {t('doc.add_again')}
          </button>
        </div>
      )}
      {!old && d.status === 'verified' && d.verified_at && (
        <p className="text-xs text-emerald-800 flex items-center gap-1.5"><CheckCircle2 size={13} aria-hidden="true" /> {t('doc.checked_on', { date: day(d.verified_at) })}</p>
      )}
      {!old && d.expiry_state === 'expired' && (
        <p className="text-xs text-red-700 flex items-start gap-1.5"><AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {t('doc.renew')}</p>
      )}
      {d.file ? (
        <div className="flex flex-col sm:flex-row gap-2">
          <FileButton url={d.file.url} name={d.file.name} title={label} label={t('doc.view_file')} testid={`mydoc-view-${d.id}`} />
        </div>
      ) : <p className="text-xs text-slate-500">{t('doc.no_file')}</p>}
    </li>
  )
}

/* Phase 5: what HR asked for at joining and is still to come, each with its due date; a form is signed from its link */
const SEND_ST = {
  missing: ['doc.send.st.missing', 'bg-slate-100 text-slate-700', Clock],
  uploaded: ['doc.send.st.uploaded', 'bg-sky-50 text-sky-800', Clock],
  returned: ['doc.send.st.returned', 'bg-red-50 text-red-700', XCircle],
}
const pill = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold'

function ToSend({ items, onSend }) {
  const { t } = useI18n()
  const day = useDay()
  return (
    <section className="card p-4 space-y-3 border-amber-300" aria-labelledby="md-send-title" data-testid="md-to-send">
      <div>
        <h2 id="md-send-title" className="section-title mb-0 flex items-center gap-2">
          <Send size={16} className="text-brand-600 shrink-0" aria-hidden="true" /> {t('doc.send.title', { n: items.length })}
        </h2>
        <p className="text-xs text-slate-500 mt-0.5">{t('doc.send.hint')}</p>
      </div>
      <ul className="divide-y divide-slate-100">
        {items.map((x) => {
          const [stKey, tone, Icon] = SEND_ST[x.status] || SEND_ST.missing
          const nameId = `md-send-name-${x.key}`
          return (
            <li key={x.key} className="py-3 first:pt-0 last:pb-0 flex flex-col sm:flex-row sm:items-center gap-3" data-testid={`md-send-${x.key}`}>
              <div className="min-w-0 flex-1 space-y-1.5">
                <p id={nameId} className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{x.label}</p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className={`${pill} ${tone}`} data-testid={`md-send-status-${x.key}`}><Icon size={12} aria-hidden="true" /> {t(stKey)}</span>
                  <span className={`${pill} ${x.required ? 'bg-brand-50 text-brand-700' : 'bg-slate-100 text-slate-600'}`} data-testid={`md-send-req-${x.key}`}>
                    {t(x.required ? 'doc.send.required' : 'doc.send.optional')}
                  </span>
                  {x.due_date && (
                    <span className="inline-flex items-center gap-1 text-xs text-slate-600 whitespace-nowrap" data-testid={`md-send-due-${x.key}`}>
                      <CalendarClock size={12} aria-hidden="true" /> {t('doc.send.due', { date: day(x.due_date) })}
                    </span>
                  )}
                  {x.overdue && (
                    <span className={`${pill} bg-red-50 text-red-700`} data-testid={`md-send-overdue-${x.key}`}>
                      <AlertTriangle size={12} aria-hidden="true" /> {t('doc.send.overdue')}
                    </span>
                  )}
                </div>
                {x.status === 'returned' && x.note && (
                  <p className="text-sm text-red-800 break-words whitespace-pre-line" dir="auto" data-testid={`md-send-note-${x.key}`}>{t('doc.send.hr_says', { note: x.note })}</p>
                )}
                {x.form && (
                  <p className="text-xs text-slate-600 flex items-start gap-1.5" data-testid={`md-send-form-${x.key}`}>
                    <FileSignature size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {t('doc.send.form')}
                  </p>
                )}
              </div>
              {!x.form && x.status !== 'uploaded' && (
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center shrink-0" onClick={() => onSend(x)} aria-describedby={nameId}
                  data-testid={`md-send-open-${x.key}`}>
                  {x.status === 'returned' ? <RotateCcw size={15} aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />}
                  {t(x.status === 'returned' ? 'doc.send.again' : 'doc.send.send')}
                </button>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function DocsTab({ data, meta }) {
  const { t } = useI18n()
  const [adding, setAdding] = useState(null)        // null | '' | a kind (adding it again) | an owed item (sending it)
  const item = adding && typeof adding === 'object' ? adding : null
  const toSend = data.to_send || []
  const docs = data.documents || []
  const history = data.history || []
  const byCat = meta.groups.map((g) => ({ ...g, docs: docs.filter((d) => (d.category || 'other') === g.id) })).filter((g) => g.docs.length)
  const known = new Set(byCat.map((g) => g.id))
  const stray = docs.filter((d) => !known.has(d.category || 'other'))
  const groups = stray.length ? [...byCat, { id: 'x', label: meta.categories.other || t('doc.cat.other'), docs: stray }] : byCat
  const again = (kind) => { setAdding(kind); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  const soon = docs.filter((d) => d.expiry_state === 'expired' || d.expiry_state === 'soon').length
  return (
    <div className="space-y-4">
      {toSend.length > 0 && <ToSend items={toSend} onSend={(x) => setAdding(x)} />}
      {adding === null ? (
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => setAdding('')} data-testid="md-add">
          <Plus size={15} aria-hidden="true" /> {t('doc.add')}
        </button>
      ) : (
        <AddDocumentForm key={item ? `send-${item.key}` : adding} meta={meta} docs={docs} preset={item ? item.vault_kind : adding} item={item}
          onClose={() => setAdding(null)} />
      )}
      {soon > 0 && (
        <p className="text-sm text-amber-900 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 flex items-start gap-1.5" role="status" data-testid="md-expiring">
          <Info size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{soon === 1 ? t('doc.expiring_one') : t('doc.expiring_many', { n: soon })} {t('doc.expiring_do')}</span>
        </p>
      )}
      {!docs.length ? (
        <div className="card">
          <EmptyState icon={FolderLock} testid="md-empty" title={t('doc.empty')} text={t('doc.empty_hint')} />
        </div>
      ) : groups.map((g) => (
        <section key={g.id} className="space-y-2" aria-labelledby={`md-cat-${g.id}`}>
          <h2 id={`md-cat-${g.id}`} className="section-title mb-0">{g.label}</h2>
          <ul className="space-y-3">{g.docs.map((d) => <DocCard key={d.id} d={d} meta={meta} onAgain={again} />)}</ul>
        </section>
      ))}
      {history.length > 0 && (
        <details className="card p-4 group" data-testid="md-history">
          <summary className="cursor-pointer min-h-11 sm:min-h-0 flex items-center gap-2 text-sm font-medium text-slate-700 list-none">
            <History size={15} aria-hidden="true" /> {t('doc.older', { n: history.length })}
            <ChevronRight size={15} className="ms-auto transition-transform group-open:rotate-90 rtl:rotate-180" aria-hidden="true" />
          </summary>
          <p className="text-xs text-slate-500 mt-2">{t('doc.older_hint')}</p>
          <ul className="space-y-3 mt-3">{history.map((d) => <DocCard key={d.id} d={d} meta={meta} old />)}</ul>
        </details>
      )}
    </div>
  )
}

function PoliciesTab() {
  const { t } = useI18n()
  const day = useDay()
  const q = useQuery(myPoliciesQuery)
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('doc.pol.load_error')} testId="md-policies-error" />
  const toRead = q.data?.to_read || []
  const read = q.data?.read || []
  if (!toRead.length && !read.length) {
    return (
      <div className="card">
        <EmptyState icon={ScrollText} testid="md-policies-empty" title={t('doc.pol.empty')} text={t('doc.pol.empty_hint')} />
      </div>
    )
  }
  return (
    <div className="space-y-5">
      <section className="space-y-2" aria-labelledby="md-pol-toread">
        <h2 id="md-pol-toread" className="section-title mb-0">{t('doc.pol.to_read', { n: toRead.length })}</h2>
        {!toRead.length ? <p className="text-sm text-slate-500">{t('doc.pol.nothing')}</p> : (
          <ul className="space-y-2">
            {toRead.map((p) => (
              <li key={p.id} className="card p-4 flex flex-col sm:flex-row sm:items-center gap-3 border-amber-300" data-testid={`md-policy-${p.id}`}>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-slate-900 break-words">{p.policy_name}</p>
                  <p className="text-xs text-slate-500">
                    {[t('doc.pol.version', { v: p.version }), p.published_at && t('doc.pol.published', { date: day(p.published_at) }),
                      p.effective_date && t('doc.pol.from', { date: day(p.effective_date) })].filter(Boolean).join(' · ')}
                  </p>
                </div>
                <Link to={`/policies/${p.id}`} className="btn-primary min-h-11 sm:min-h-0 justify-center" data-testid={`md-policy-open-${p.id}`}>
                  <ScrollText size={15} aria-hidden="true" /> {t('doc.pol.open')}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
      {read.length > 0 && (
        <section className="space-y-2" aria-labelledby="md-pol-read">
          <h2 id="md-pol-read" className="section-title mb-0">{t('doc.pol.read')}</h2>
          <ul className="card divide-y divide-slate-100">
            {read.map((p) => (
              <li key={p.id} data-testid={`md-policy-${p.id}`}>
                <Link to={`/policies/${p.id}`} className="flex items-center gap-3 px-4 py-3 min-h-11 hover:bg-slate-50">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium text-slate-900 break-words">{p.policy_name}</p>
                    <p className="text-xs text-emerald-800 flex items-center gap-1">
                      <CheckCircle2 size={12} aria-hidden="true" />
                      {p.acknowledged_at ? t('doc.pol.accepted_on', { date: day(p.acknowledged_at) }) : t('doc.pol.read')} · {t('doc.pol.version_small', { v: p.version })}
                    </p>
                  </div>
                  <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function FromHrTab({ data }) {
  const { t } = useI18n()
  const day = useDay()
  const name = (area, code) => { const k = `doc.${area}.${code}`; const x = t(k); return x === k ? letterLabel(code) : x }
  const letters = data.letters || []
  const pre = data.preboarding || []
  if (!letters.length && !pre.length) {
    return (
      <div className="card">
        <EmptyState icon={FileText} testid="md-hr-empty" title={t('doc.hr.empty')} text={t('doc.hr.empty_hint')} />
      </div>
    )
  }
  const row = (key, title, sub, url, name, testid) => (
    <li key={key} className="flex flex-col sm:flex-row sm:items-center gap-2 px-4 py-3" data-testid={testid}>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-slate-900 break-words">{title}</p>
        {sub && <p className="text-xs text-slate-500 break-words" dir="ltr">{sub}</p>}
      </div>
      <FileButton url={url} name={name} title={title} label={t('doc.hr.open')} testid={`${testid}-open`} />
    </li>
  )
  return (
    <div className="space-y-5">
      {letters.length > 0 && (
        <section className="space-y-2" aria-labelledby="md-letters">
          <h2 id="md-letters" className="section-title mb-0">{t('doc.hr.letters')}</h2>
          <ul className="card divide-y divide-slate-100">
            {letters.map((l) => row(`l${l.id}`, l.published_at ? t('doc.hr.letter_on', { kind: name('letter', l.type), date: day(l.published_at, true) })
              : name('letter', l.type), '', l.url, l.name, `md-letter-${l.id}`))}
          </ul>
        </section>
      )}
      {pre.length > 0 && (
        <section className="space-y-2" aria-labelledby="md-pre">
          <h2 id="md-pre" className="section-title mb-0">{t('doc.hr.pre')}</h2>
          <ul className="card divide-y divide-slate-100">
            {pre.map((f) => row(`p${f.id}`, name('pre', f.kind), f.name, f.url, f.name, `md-pre-${f.id}`))}
          </ul>
        </section>
      )}
    </div>
  )
}

function SharedTab({ rows, meta }) {
  const { t } = useI18n()
  const people = []
  for (const d of rows) {
    const key = d.employee?.id ?? d.employee_id
    let p = people.find((x) => x.key === key)
    if (!p) { p = { key, employee: d.employee, docs: [] }; people.push(p) }
    p.docs.push(d)
  }
  return (
    <div className="space-y-4" data-testid="md-shared">
      <p className="text-xs text-slate-500">{t('doc.shared.note')}</p>
      {people.map((p) => (
        <section key={p.key} className="space-y-2" aria-label={p.employee?.name || t('doc.shared.employee')}>
          <h2 className="section-title mb-0 [overflow-wrap:anywhere]">
            {p.employee?.name || t('doc.shared.employee')}{p.employee?.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{p.employee.employee_code}</span>}
          </h2>
          <ul className="space-y-3">
            {p.docs.map((d) => (
              <li key={d.id} className="card p-4 space-y-3" data-testid={`md-shared-${d.id}`}>
                <div className="flex flex-wrap items-start gap-2">
                  <p className="font-semibold text-slate-900 break-words me-auto min-w-0">{meta.kindLabel(d.kind) || d.label}</p>
                  <ExpiryBadge doc={d} />
                  <CheckBadge status={d.status} />
                </div>
                <DocFacts doc={d} />
                {d.file && <FileButton url={d.file.url} name={d.file.name} title={`${meta.kindLabel(d.kind) || d.label}: ${p.employee?.name || ''}`} testid={`md-shared-view-${d.id}`} />}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

function MyCard() {
  const { t, lang } = useI18n()
  const me = useQuery({ queryKey: ['contract-me'], queryFn: () => api.get('/api/contract-labour/me').then((r) => r.data), staleTime: 300_000 })
  const [busy, setBusy] = useState(false)
  if (!me.data?.contract_worker) return null
  const get = async () => {
    setBusy(true)
    try {
      const r = await api.get('/api/contract-labour/me/card.pdf', { params: { lang: lang === 'hi' ? 'hi' : 'en' }, responseType: 'blob' })
      const href = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = href
      a.download = 'employment-card.pdf'
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(href), 30_000)
    } catch (e) {
      toast.error(await blobError(e, t('doc.load_error')))
    } finally { setBusy(false) }
  }
  return (
    <div className="card p-4 flex flex-wrap items-center gap-3" data-testid="my-contract-card">
      <IdCard size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
      <div className="flex-1 min-w-0">
        <p className="text-sm font-semibold text-slate-900">{t('doc.card_title')}</p>
        <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{t('doc.card_hint', { agency: me.data.agency || '' })}</p>
      </div>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={get} disabled={busy}>
        {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} {t('doc.card_get')}
      </button>
    </div>
  )
}

export default function MyDocuments() {
  const { t } = useI18n()
  const meta = useVaultMeta()
  const [params, setParams] = useSearchParams()
  const q = useQuery({ queryKey: ['vault-me'], queryFn: () => api.get('/api/vault/me').then((r) => r.data) })
  const pol = useQuery(myPoliciesQuery)
  const shared = useQuery({
    queryKey: ['vault-shared'],
    queryFn: () => api.get('/api/vault/shared').then((r) => r.data).catch(() => []),
    staleTime: 60_000,
  })
  const sharedRows = shared.data || []
  const toRead = pol.data?.to_read?.length || 0
  const signQ = useQuery(myToSignQuery)
  const toSign = signQ.data?.to_sign?.length || 0
  const toSend = q.data?.to_send?.length || 0
  const tabs = [
    ['docs', t('doc.tab.docs'), FolderLock, toSend],
    ['policies', t('doc.tab.policies'), ScrollText, toRead],
    ['sign', t('doc.tab.sign'), FileSignature, toSign],
    ['hr', t('doc.tab.hr'), FileText],
    ...(sharedRows.length ? [['shared', t('doc.tab.shared'), Users2]] : []),
  ]
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : 'docs'
  const setTab = (k) => setParams(k === 'docs' ? {} : { tab: k }, { replace: true })
  const needsMe = tab === 'docs' || tab === 'hr'

  return (
    <div className="space-y-4 max-w-3xl" data-testid="mydocs-page">
      <div className="min-w-0">
        <h1 className="page-title flex items-center gap-2"><FolderLock size={22} className="text-brand-600" aria-hidden="true" /> {t('doc.title')}</h1>
        <p className="text-sm text-slate-500 mt-0.5">{t('doc.intro')}</p>
      </div>

      <Tabs label={t('doc.title')} value={tab} onChange={setTab}
        tabs={tabs.map(([key, label, Icon, n]) => ({
          id: key, label, icon: Icon, testid: `md-tab-${key}`,
          badge: n > 0 && <span className="rounded-full bg-amber-100 text-amber-900 px-1.5 text-[11px] font-semibold"
            aria-label={t(key === 'sign' ? 'doc.n_to_sign' : key === 'docs' ? 'doc.n_to_send' : 'doc.n_to_read', { n })}>{n}</span>,
        }))} />

      {needsMe && (q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('doc.load_error')} testId="mydocs-load-error" />
      ) : tab === 'docs' ? <DocsTab data={q.data || {}} meta={meta} /> : <FromHrTab data={q.data || {}} />)}
      {tab === 'policies' && <PoliciesTab />}
      {tab === 'sign' && <MyToSign />}
      {tab === 'shared' && <SharedTab rows={sharedRows} meta={meta} />}
      {tab === 'docs' && <MyCard />}
      {tab === 'docs' && q.data && (
        <p className="text-xs text-slate-500">{t('doc.private')}</p>
      )}
    </div>
  )
}

