import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Check, Loader2, SkipForward, RotateCcw, UserCog, Download, ExternalLink, HardHat, Laptop, MessageCircle,
  Webhook, ShieldCheck, FileText, AlertTriangle, Paperclip, Play, X, CalendarClock, Send,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError } from '../services/validate'
import { CustomFieldInputs, useCustomFields } from './CustomFields'
import LoadError from './LoadError'
import { timeAgo } from '../pages/Inbox'
import {
  FieldError, errProps, usePeople, personText, letterLabel, downloadTaskFile, safeUrl, fmtWhen, fmtDay, todayIso,
} from './journeyCommon'
import { assetMetaQuery } from './assetCommon'
import { plural } from '../services/plural'

/* Phase 11 A: what someone can do with one journey task, by its type, and what it left
 * behind once done. The server checks every rule again (who may act, required fields,
 * "only HR can skip a required step"); this only helps people get it right first time.
 * Phase 5: a meeting is marked Attended / Not Attended or moved; a HelpDesk step closes with its ticket;
 * HR sends an outside vendor's link again. */

const FILE_EXT = ['.pdf', '.jpg', '.jpeg', '.png', '.webp']
const MAX_FILE = 10 * 1024 * 1024
const DONE_LABEL = {
  checklist: 'Mark Done', acknowledge: 'I Accept', issue_ppe: 'Issue PPE', issue_asset: 'Issue', upload: 'Mark Done',
  form: 'Save and Mark Done', letter: 'Mark Done', webhook: 'Run Now', whatsapp: 'Run Now', assign_course: 'Run Now',
  meeting: 'Attended',
}
const SENT_TEXT = {
  sent: 'A new link was e-mailed to the vendor. The earlier link no longer works.',
  test: 'A new link was made (test mode: no real e-mail goes out). The earlier link no longer works.',
  failed: 'The e-mail could not be sent. Check the contact\'s e-mail address and the e-mail settings.',
}
const firstName = (n) => String(n || '').trim().split(/\s+/)[0] || 'there'

export function useTaskRefresh() {
  const qc = useQueryClient()
  return () => {
    for (const key of [['journey'], ['journeys'], ['journey-tasks'], ['employee-journeys'], ['inbox'], ['inbox-count']]) {
      qc.invalidateQueries({ queryKey: key })
    }
  }
}

// The custom fields a form step asks for, in its order (a field switched off since: a plain text box)
function formFields(task, defs) {
  const byKey = Object.fromEntries((defs || []).map((f) => [f.key, f]))
  return (task.config?.fields || []).map((k) => byKey[k] || { key: k, label: k.replace(/_/g, ' '), type: 'text', required: true })
}

function formValues(fields, values) {
  const out = {}
  for (const f of fields) {
    const v = values[f.key]
    if (f.type === 'boolean') out[f.key] = v === true
    else if (v === undefined || v === null || String(v).trim() === '') out[f.key] = null
    else if (f.type === 'number') out[f.key] = Number.isFinite(Number(v)) ? Number(v) : String(v).trim()
    else out[f.key] = String(v).trim()
  }
  return out
}

export function TaskActions({ task, isHR, canAct, journeyActive = true, journeyKind, journeyStatus }) {
  const t = task
  const id = t.id
  const { user } = useAuth()
  const refresh = useTaskRefresh()
  const isOpen = t.status === 'open' || t.status === 'blocked'
  const isMeeting = t.type === 'meeting'
  const isTicket = t.type === 'helpdesk'                // done by itself when its ticket is solved
  const items = t.config?.items || []
  const [panel, setPanel] = useState(null)              // 'skip' | 'assign' | 'move'
  const [moveDay, setMoveDay] = useState('')
  const [sentText, setSentText] = useState('')
  const [note, setNote] = useState('')
  const [skipNote, setSkipNote] = useState('')
  const [assignee, setAssignee] = useState('')
  const [asset, setAsset] = useState('')
  const [assetId, setAssetId] = useState('')            // Phase 14 C: an asset from the register
  const [assetFind, setAssetFind] = useState('')
  const [sizes, setSizes] = useState(() => items.map((i) => i.size || ''))
  const [docId, setDocId] = useState('')
  const [values, setValues] = useState({})
  // Phase 13: an exit (clearance) step can record a charge, e.g. a laptop not returned; it goes into the F&F
  const isExit = (t.journey?.kind || journeyKind) === 'exit'
  const [charge, setCharge] = useState('')
  const [chargeLabel, setChargeLabel] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [file, setFile] = useState(t.evidence?.file || null)
  const fileRef = useRef(null)
  useEffect(() => { setFile(t.evidence?.file || null) }, [t.evidence?.file?.stored])  // eslint-disable-line react-hooks/exhaustive-deps

  const mayDo = canAct && isOpen && journeyActive
  // Phase 14 C: someone who manages assets picks an in-stock one from the register (it is handed to the person)
  const qc = useQueryClient()
  const assetStep = t.type === 'issue_asset' && mayDo
  const assetMeta = useQuery({ ...assetMetaQuery, enabled: assetStep })
  const stockOpen = assetStep && !!assetMeta.data
  const stock = useQuery({
    queryKey: ['assets', { status: 'in_stock', for: 'journey' }],
    queryFn: () => api.get('/api/assets/to-hand-over').then((r) => r.data),
    enabled: stockOpen,
    staleTime: 30_000,
  })
  const inRegister = stockOpen && (!!assetMeta.data.manager || (stock.data || []).length > 0)
  const assetNeedle = assetFind.trim().toLowerCase()
  const stockShown = (stock.data || []).filter((a) => String(a.id) === assetId
    || !assetNeedle || `${a.tag} ${a.name} ${a.serial || ''} ${a.category?.name || ''}`.toLowerCase().includes(assetNeedle)).slice(0, 300)
  const people = usePeople(isHR && panel === 'assign')
  const defs = useCustomFields({ enabled: t.type === 'form' && mayDo })
  const fields = t.type === 'form' ? formFields(t, defs.data) : []
  const fieldKeys = fields.map((f) => f.key)
  const onlyPerson = t.type === 'acknowledge' && t.owner === 'employee' && t.person?.id && t.person.id !== user?.id

  const fail = (fallback, shownKeys = []) => (e) => {
    const fe = fieldErrors(e)
    const mapped = {}
    for (const [k, v] of Object.entries(fe)) {
      const m = /^(values|custom)\.(.+)$/.exec(k)
      if (m && fieldKeys.includes(m[2])) mapped[`custom.${m[2]}`] = v
      else mapped[k] = v
    }
    setErrors(mapped)
    const shown = (k) => shownKeys.includes(k) || (k.startsWith('custom.') && fieldKeys.includes(k.slice(7)))
    const hidden = Object.keys(mapped).filter((k) => !shown(k))
    const text = errorText(e, fallback)
    setError(Object.keys(mapped).length && !hidden.length ? '' : text)
    toast.error(text)
    focusFirstError()
  }
  const clear = () => { setErrors({}); setError('') }

  const done = useMutation({
    mutationFn: (body) => api.post(`/api/journeys/tasks/${id}/done`, body).then((r) => r.data),
    onSuccess: (_, body) => {
      toast.success(isMeeting ? `${body?.values?.attended ? 'Attended' : 'Not Attended'}: ${t.title}` : `Done: ${t.title}`)
      clear(); setNote(''); setCharge(''); setChargeLabel(''); refresh()
      if (t.type === 'issue_asset') { setAssetId(''); for (const key of [['assets'], ['asset'], ['my-assets'], ['employee-assets']]) qc.invalidateQueries({ queryKey: key }) }
    },
    onError: fail('Could not mark this task done', ['note', 'values.asset_tag', 'values.asset_id', 'values.document_id', 'values.charge', 'values.charge_label']),
  })
  const skip = useMutation({
    mutationFn: (why) => api.post(`/api/journeys/tasks/${id}/skip`, { note: why }).then((r) => r.data),
    onSuccess: () => { toast.success(`Skipped: ${t.title}`); clear(); setPanel(null); setSkipNote(''); refresh() },
    onError: fail('Could not skip this task', ['note']),
  })
  const reopen = useMutation({
    mutationFn: () => api.post(`/api/journeys/tasks/${id}/reopen`).then((r) => r.data),
    onSuccess: () => { toast.success(`Reopened: ${t.title}`); clear(); refresh() },
    onError: fail('Could not reopen this task'),
  })
  const reassign = useMutation({
    mutationFn: (pid) => api.post(`/api/journeys/tasks/${id}/reassign`, { assignee_id: pid }).then((r) => r.data),
    onSuccess: (r) => { toast.success(`Reassigned: ${t.title}${r?.assignee?.name ? ` to ${r.assignee.name}` : ''}`); clear(); setPanel(null); setAssignee(''); refresh() },
    onError: fail('Could not reassign this task', ['assignee_id']),
  })
  const upload = useMutation({
    mutationFn: (f) => {
      const fd = new FormData()
      fd.append('file', f)
      return api.post(`/api/journeys/tasks/${id}/file`, fd, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data)
    },
    onSuccess: (r, f) => { setFile(r?.evidence?.file || { name: f.name }); clear(); toast.success('File uploaded'); refresh() },
    onError: (e) => { const text = errorText(e, 'Could not upload the file'); setErrors({ file: text }); setError(''); toast.error(text) },
    onSettled: () => { if (fileRef.current) fileRef.current.value = '' },
  })
  // Phase 11 D: a Day-1 follow-up (e.g. face enrolment failed) can be retried here
  const retry = useMutation({
    mutationFn: () => api.post(`/api/hiring/tasks/${id}/retry`).then((r) => r.data),
    onSuccess: () => { toast.success(`Done: ${t.title}`); clear(); refresh() },
    onError: fail('The retry did not work'),
  })
  const canRetry = isHR && isOpen && t.config?.followup && t.config?.action === 'retry_face'
  // Phase 5: a meeting to another day (it opens again if it was marked)
  const move = useMutation({
    mutationFn: (day) => api.post(`/api/journeys/tasks/${id}/move`, { due_date: day }).then((r) => r.data),
    onSuccess: (r, day) => { toast.success(`Moved to ${fmtDay(r?.due_date || day)}: ${t.title}`); clear(); setPanel(null); setMoveDay(''); refresh() },
    onError: fail('Could not move the meeting', ['due_date']),
  })
  // Phase 5: an outside vendor's link again (HR); the earlier one stops
  const vendorLink = useMutation({
    mutationFn: () => api.post(`/api/journeys/tasks/${id}/vendor-link`).then((r) => r.data),
    onSuccess: (r) => {
      const text = SENT_TEXT[r?.sent] || SENT_TEXT.failed
      clear()
      setSentText(text)
      if (r?.sent === 'failed') toast.error(text); else toast.success(text)
    },
    onError: fail('Could not send the link'),
  })
  const busy = done.isPending || skip.isPending || reopen.isPending || reassign.isPending || upload.isPending || retry.isPending
    || move.isPending || vendorLink.isPending

  const pick = (f) => {
    if (!f) return
    const ext = `.${(f.name.split('.').pop() || '').toLowerCase()}`
    if (!FILE_EXT.includes(ext)) {
      setErrors({ file: 'Choose a PDF, JPG, PNG or WebP file.' })
      if (fileRef.current) fileRef.current.value = ''
      return
    }
    if (f.size > MAX_FILE) {
      setErrors({ file: `This file is ${(f.size / 1048576).toFixed(1)} MB; the most is 10 MB. Take a smaller photo or scan it again.` })
      if (fileRef.current) fileRef.current.value = ''
      return
    }
    clear()
    upload.mutate(f)
  }

  const markMeeting = (attended) => { clear(); done.mutate({ note: note.trim() || null, values: { attended } }) }
  const submitDone = (e) => {
    e.preventDefault()
    if (isMeeting) { markMeeting(true); return }
    const errs = {}
    let vals = {}
    if (t.type === 'issue_asset') {
      if (assetId) vals = { asset_id: Number(assetId) }
      else if (!asset.trim()) {
        if (inRegister) errs['values.asset_id'] = 'Choose an asset from the register, or type its tag below.'
        else errs['values.asset_tag'] = 'Enter the asset tag or serial number.'
      } else vals = { asset_tag: asset.trim() }
    } else if (t.type === 'issue_ppe') {
      const s = {}
      items.forEach((it, k) => { if (String(sizes[k] || '').trim()) s[it.item] = String(sizes[k]).trim() })
      vals = Object.keys(s).length ? { sizes: s } : {}
    } else if (t.type === 'form') {
      vals = formValues(fields, values)
      for (const f of fields) if (f.type !== 'boolean' && vals[f.key] === null) errs[`custom.${f.key}`] = 'Fill this in.'
    } else if (t.type === 'letter' && docId.trim()) {
      if (!/^\d+$/.test(docId.trim()) || Number(docId) < 1) errs['values.document_id'] = 'A document number, e.g. 42 (or leave it empty).'
      else vals = { document_id: Number(docId) }
    } else if (t.type === 'upload' && !file) {
      errs.file = 'Upload the file first.'
    }
    if (isExit && charge.trim()) {
      const amount = Number(charge.trim().replace(/,/g, ''))
      if (!Number.isFinite(amount) || amount < 0 || amount > 10_000_000) errs['values.charge'] = 'An amount, e.g. 1500 (or leave it empty).'
      else if (amount > 0) vals = { ...vals, charge: amount, charge_label: chargeLabel.trim() || null }
    } else if (isExit && chargeLabel.trim()) {
      errs['values.charge'] = 'Enter the amount to charge (or clear "For").'
    }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    done.mutate({ note: note.trim() || null, values: vals })
  }
  const submitSkip = (e) => {
    e.preventDefault()
    if (!skipNote.trim()) { setErrors({ skip: 'Say why it is skipped.' }); focusFirstError(); return }
    clear()
    skip.mutate(skipNote.trim())
  }
  const submitAssign = (e) => {
    e.preventDefault()
    if (!assignee) { setErrors({ assignee_id: 'Choose who should do it.' }); focusFirstError(); return }
    clear()
    reassign.mutate(Number(assignee))
  }
  const submitMove = (e) => {
    e.preventDefault()
    if (!moveDay) { setErrors({ due_date: 'Pick the new day.' }); focusFirstError(); return }
    if (moveDay < todayIso()) { setErrors({ due_date: 'Today or a later day.' }); focusFirstError(); return }
    clear()
    move.mutate(moveDay)
  }

  // A meeting moves while its journey runs, or after it finished (it opens again): the host or HR
  const canMove = isMeeting && (journeyActive || journeyStatus === 'completed')
    && (t.status === 'open' || (t.status === 'done' && t.evidence?.attended === false))   // an attended one is reopened first
    && (isHR || canAct || (!!user && t.assignee?.id === user.id))
  if (!journeyActive && !canMove) return null
  const canSkip = mayDo && (!t.required || isHR)
  const hrReopen = journeyActive && isHR && (t.status === 'done' || t.status === 'skipped')
  const hrAssign = journeyActive && isHR && isOpen
  const canSend = mayDo && isHR && t.owner === 'vendor'
  const showForm = mayDo && !isTicket
  if (!mayDo && !hrReopen && !hrAssign && !canMove) return null
  const doneLabel = DONE_LABEL[t.type] || 'Mark Done'
  const skipErr = errors.skip || (panel === 'skip' ? errors.note : '')
  const noteErr = panel === 'skip' ? '' : errors.note
  const toggle = (p) => { clear(); setPanel((x) => (x === p ? null : p)) }

  const skipBtn = canSkip && (
    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" aria-expanded={panel === 'skip'} disabled={busy}
      aria-label={`Skip ${t.title}`} onClick={() => toggle('skip')}>
      <SkipForward size={15} /> Skip
    </button>
  )
  const assignBtn = hrAssign && (
    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" aria-expanded={panel === 'assign'} disabled={busy}
      aria-label={`Reassign ${t.title}`} onClick={() => toggle('assign')}>
      <UserCog size={15} /> Reassign
    </button>
  )
  const moveBtn = canMove && (
    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" aria-expanded={panel === 'move'} disabled={busy} data-testid={`jt-move-${id}`}
      aria-label={`Move ${t.title} to another day`} onClick={() => { setMoveDay(t.due_date >= todayIso() ? t.due_date : todayIso()); toggle('move') }}>
      <CalendarClock size={15} /> Move
    </button>
  )

  return (
    <div className="mt-3 space-y-3" data-testid={`jt-actions-${id}`}>
      {mayDo && isTicket && (
        <p className="text-xs text-slate-500" data-testid={`jt-ticket-hint-${id}`}>Done by itself when IT solves the ticket.</p>
      )}
      {showForm && (
        <form onSubmit={submitDone} className="space-y-3" noValidate data-testid={`jt-form-${id}`}>
          {t.type === 'acknowledge' && (
            <div className="space-y-2">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-800 whitespace-pre-line flex gap-2" data-testid={`jt-ack-text-${id}`}>
                <ShieldCheck size={16} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
                <span>{t.config?.text || 'I have read and accept this.'}</span>
              </div>
              {safeUrl(t.config?.url) && (
                <a href={safeUrl(t.config.url)} target="_blank" rel="noopener noreferrer" data-testid={`jt-ack-link-${id}`}
                  className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11">
                  <ExternalLink size={14} aria-hidden="true" /> Read or watch it first
                </a>
              )}
              {onlyPerson && (
                <p className="text-xs text-amber-700" data-testid={`jt-ack-only-${id}`}>
                  Only {t.person?.name || 'the employee'} can accept this, signed in on their own phone.
                </p>
              )}
            </div>
          )}

          {t.type === 'issue_ppe' && (
            <fieldset className="space-y-2">
              <legend className="text-xs font-medium text-slate-600 mb-1 flex items-center gap-1.5"><HardHat size={14} aria-hidden="true" /> PPE to issue (sizes optional)</legend>
              {items.length === 0 && <p className="text-xs text-slate-500">No items listed on this step.</p>}
              <ul className="space-y-2">
                {items.map((it, k) => (
                  <li key={`${it.item}-${k}`} className="flex flex-wrap items-center gap-2">
                    <span className="text-sm text-slate-800 min-w-0 basis-36 flex-1 [overflow-wrap:anywhere]">{it.item}{Number(it.quantity) > 1 ? ` × ${it.quantity}` : ''}</span>
                    <label htmlFor={`jt-size-${id}-${k}`} className="sr-only">Size for {it.item}</label>
                    <input id={`jt-size-${id}-${k}`} className="input w-32 min-h-11 sm:min-h-0" maxLength={20} placeholder="Size" value={sizes[k] || ''}
                      onChange={(e) => setSizes((s) => { const n = [...s]; n[k] = e.target.value; return n })} />
                  </li>
                ))}
              </ul>
            </fieldset>
          )}

          {t.type === 'issue_asset' && (
            <div className="space-y-3">
              {inRegister && (
                <div className="space-y-2" data-testid={`jt-asset-register-${id}`}>
                  <div>
                    <label htmlFor={`jt-asset-find-${id}`} className="label flex items-center gap-1.5"><Laptop size={13} aria-hidden="true" /> Find an asset in stock</label>
                    <input id={`jt-asset-find-${id}`} type="search" className="input min-h-11 sm:min-h-0" value={assetFind} onChange={(e) => setAssetFind(e.target.value)}
                      placeholder="Tag, model or serial" disabled={busy} />
                  </div>
                  <div>
                    <label htmlFor={`jt-asset-id-${id}`} className="label">Asset to hand over</label>
                    <select id={`jt-asset-id-${id}`} className="input min-h-11 sm:min-h-0" value={assetId} disabled={busy || stock.isLoading}
                      data-testid={`jt-asset-id-${id}`}
                      onChange={(e) => { setAssetId(e.target.value); setErrors((er) => ({ ...er, 'values.asset_id': undefined, 'values.asset_tag': undefined })) }}
                      {...errProps(`jt-asset-id-${id}`, errors['values.asset_id'])}>
                      <option value="">{stock.isLoading ? 'Loading the stock…' : stockShown.length ? 'Choose…' : 'Nothing in stock matches'}</option>
                      {stockShown.map((a) => <option key={a.id} value={String(a.id)}>{a.tag} · {a.name}{a.serial ? ` · ${a.serial}` : ''}</option>)}
                    </select>
                    <FieldError id={`jt-asset-id-${id}-error`} text={errors['values.asset_id']} />
                    {stock.isError && <p className="text-xs text-red-600 mt-1">{errorText(stock.error, 'Could not load the stock')}</p>}
                    {!errors['values.asset_id'] && <p className="text-xs text-slate-400 mt-1">It is handed over in the register; they confirm on their phone.</p>}
                  </div>
                </div>
              )}
              {!assetId && (
                <div>
                  <label htmlFor={`jt-asset-${id}`} className="label flex items-center gap-1.5">
                    {!inRegister && <Laptop size={13} aria-hidden="true" />} {inRegister ? 'Not in the register? Type the tag' : 'Asset tag or serial number'}
                  </label>
                  <input id={`jt-asset-${id}`} className="input min-h-11 sm:min-h-0" maxLength={60} dir="ltr" placeholder="e.g. LAP-0142"
                    value={asset} onChange={(e) => { setAsset(e.target.value); setErrors((er) => ({ ...er, 'values.asset_tag': undefined, 'values.asset_id': undefined })) }} {...errProps(`jt-asset-${id}`, errors['values.asset_tag'])} />
                  <FieldError id={`jt-asset-${id}-error`} text={errors['values.asset_tag']} />
                </div>
              )}
            </div>
          )}

          {t.type === 'upload' && (
            <div className="space-y-2">
              <label htmlFor={`jt-file-${id}`} className="label flex items-center gap-1.5"><Paperclip size={13} aria-hidden="true" /> {file ? 'Replace the file' : 'Choose the file'} <span className="font-normal text-slate-400">(PDF or a photo, up to 10 MB)</span></label>
              <input ref={fileRef} id={`jt-file-${id}`} type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" disabled={busy}
                className="block w-full text-sm text-slate-700 file:me-3 file:rounded-lg file:border-0 file:bg-brand-50 file:px-4 file:py-2.5 file:text-sm file:font-medium file:text-brand-700 hover:file:bg-brand-100"
                onChange={(e) => pick(e.target.files?.[0])} {...errProps(`jt-file-${id}`, errors.file)} />
              {upload.isPending && <p className="text-xs text-slate-500 flex items-center gap-1.5" role="status"><Loader2 size={13} className="animate-spin" /> Uploading…</p>}
              {file && !upload.isPending && (
                <p className="text-xs text-emerald-700 flex items-center gap-1.5" data-testid={`jt-file-name-${id}`}>
                  <Check size={13} aria-hidden="true" /> {file.name} uploaded. Now mark the task done.
                </p>
              )}
              <FieldError id={`jt-file-${id}-error`} text={errors.file} />
            </div>
          )}

          {t.type === 'form' && (
            defs.isLoading ? <p className="text-xs text-slate-500 flex items-center gap-1.5"><Loader2 size={13} className="animate-spin" /> Loading the form…</p>
              : defs.isError ? <LoadError compact error={defs.error} onRetry={defs.refetch} retrying={defs.isFetching} fallback="Could not load the form" testId={`jt-form-load-error-${id}`} />
              : fields.length === 0 ? <p className="text-xs text-slate-500">This step has no fields.</p>
                : <CustomFieldInputs fields={fields} values={values} onChange={setValues} errors={errors} disabled={busy} idPrefix={`jt-cf-${id}`} />
          )}

          {t.type === 'letter' && (
            <div className="space-y-1">
              <p className="text-sm text-slate-700 flex items-center gap-1.5"><FileText size={14} aria-hidden="true" /> {letterLabel(t.config?.document_type) || 'A letter'}</p>
              <p className="text-xs text-slate-500">Make the letter under <Link to="/documents" className="text-brand-700 hover:underline">Documents</Link>, then (optionally) enter its number here.</p>
              <label htmlFor={`jt-doc-${id}`} className="label mt-2">Document number <span className="font-normal text-slate-400">(optional)</span></label>
              <input id={`jt-doc-${id}`} className="input w-40 min-h-11 sm:min-h-0" inputMode="numeric" dir="ltr" value={docId}
                onChange={(e) => { setDocId(e.target.value); setErrors((er) => ({ ...er, 'values.document_id': undefined })) }} {...errProps(`jt-doc-${id}`, errors['values.document_id'])} />
              <FieldError id={`jt-doc-${id}-error`} text={errors['values.document_id']} />
            </div>
          )}

          {t.type === 'whatsapp' && (
            <div className="rounded-lg border border-emerald-100 bg-emerald-50/60 p-3 text-sm text-slate-800" data-testid={`jt-wa-${id}`}>
              <p className="text-xs font-medium text-emerald-800 flex items-center gap-1.5 mb-1"><MessageCircle size={13} aria-hidden="true" /> WhatsApp to {t.person?.name || 'the joiner'}</p>
              <p className="whitespace-pre-line">Hello {firstName(t.person?.name)}, {t.config?.message || ''}</p>
              <p className="text-xs text-slate-500 mt-1">It is sent by itself on its day (only if they agreed to WhatsApp). Run now sends it straight away.</p>
            </div>
          )}

          {t.type === 'webhook' && (
            <p className="text-xs text-slate-500 flex items-start gap-1.5" data-testid={`jt-webhook-${id}`}>
              <Webhook size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
              Sends {t.person?.name ? `${t.person.name}'s` : 'the joiner\'s'} details to the company's IT systems (Integrations → Webhooks). It runs by itself on its day; Run now sends it straight away.
            </p>
          )}

          {isExit && (
            <fieldset className="rounded-lg border border-slate-200 p-3" data-testid={`jt-charge-box-${id}`}>
              <legend className="px-1 text-xs font-medium text-slate-600">Charge for something not returned <span className="font-normal text-slate-400">(optional; recovered in the F&amp;F)</span></legend>
              <div className="grid grid-cols-1 sm:grid-cols-[9rem_1fr] gap-2">
                <div>
                  <label htmlFor={`jt-charge-${id}`} className="label">Amount</label>
                  <input id={`jt-charge-${id}`} className="input min-h-11 sm:min-h-0" inputMode="decimal" dir="ltr" maxLength={12} placeholder="e.g. 1500"
                    value={charge} disabled={busy} onChange={(e) => { setCharge(e.target.value); setErrors((er) => ({ ...er, 'values.charge': undefined })) }}
                    {...errProps(`jt-charge-${id}`, errors['values.charge'])} />
                </div>
                <div>
                  <label htmlFor={`jt-charge-label-${id}`} className="label">For</label>
                  <input id={`jt-charge-label-${id}`} className="input min-h-11 sm:min-h-0" maxLength={120} placeholder="e.g. Laptop charger not returned"
                    value={chargeLabel} disabled={busy} onChange={(e) => { setChargeLabel(e.target.value); setErrors((er) => ({ ...er, 'values.charge_label': undefined })) }}
                    {...errProps(`jt-charge-label-${id}`, errors['values.charge_label'])} />
                </div>
              </div>
              <FieldError id={`jt-charge-${id}-error`} text={errors['values.charge']} />
              <FieldError id={`jt-charge-label-${id}-error`} text={errors['values.charge_label']} />
            </fieldset>
          )}

          <div>
            <label htmlFor={`jt-note-${id}`} className="label">Note <span className="font-normal text-slate-400">(optional)</span></label>
            <input id={`jt-note-${id}`} className="input min-h-11 sm:min-h-0" maxLength={1000} value={note} onChange={(e) => { setNote(e.target.value); setErrors((er) => ({ ...er, note: undefined })) }}
              placeholder={t.type === 'checklist' ? 'e.g. Card number 1042' : isMeeting ? 'e.g. Came 10 minutes late' : ''} {...errProps(`jt-note-${id}`, noteErr)} />
            <FieldError id={`jt-note-${id}-error`} text={noteErr} />
          </div>

          <div className="flex flex-wrap gap-2">
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0" data-testid={isMeeting ? `jt-attended-${id}` : `jt-done-${id}`}
              disabled={busy || onlyPerson || (t.type === 'upload' && !file)} aria-label={`${doneLabel} ${t.title}`}>
              {done.isPending && (!isMeeting || done.variables?.values?.attended) ? <Loader2 size={15} className="animate-spin" />
                : t.type === 'webhook' || t.type === 'whatsapp' || t.type === 'assign_course' ? <Play size={15} /> : <Check size={15} />}
              {doneLabel}
            </button>
            {isMeeting && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={busy} data-testid={`jt-missed-${id}`}
                aria-label={`Not Attended ${t.title}`} onClick={() => markMeeting(false)}>
                {done.isPending && done.variables?.values?.attended === false ? <Loader2 size={15} className="animate-spin" /> : <X size={15} />} Not Attended
              </button>
            )}
            {moveBtn}
            {canRetry && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={busy} data-testid={`jt-retry-${id}`}
                aria-label={`Retry ${t.title}`} onClick={() => { clear(); retry.mutate() }}>
                {retry.isPending ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} Retry Now
              </button>
            )}
            {canSend && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={busy} data-testid={`jt-vendor-send-${id}`}
                aria-label={`Send the link again for ${t.title}`} onClick={() => { clear(); setSentText(''); vendorLink.mutate() }}>
                {vendorLink.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} Send Link Again
              </button>
            )}
            {skipBtn}
            {assignBtn}
          </div>
          {sentText && <p className="text-xs text-slate-600" role="status" data-testid={`jt-vendor-sent-${id}`}>{sentText}</p>}
        </form>
      )}

      {!showForm && (skipBtn || assignBtn || hrReopen || moveBtn) && (
        <div className="flex flex-wrap gap-2">
          {moveBtn}
          {skipBtn}
          {assignBtn}
          {hrReopen && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={busy} data-testid={`jt-reopen-${id}`}
              aria-label={`Reopen ${t.title}`} onClick={() => reopen.mutate()}>
              {reopen.isPending ? <Loader2 size={15} className="animate-spin" /> : <RotateCcw size={15} />} Reopen
            </button>
          )}
        </div>
      )}

      {panel === 'skip' && canSkip && (
        <form onSubmit={submitSkip} className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" noValidate data-testid={`jt-skip-form-${id}`}>
          <label htmlFor={`jt-skip-${id}`} className="label label-req">
            Why skip it?{t.required && <span className="font-normal text-slate-400"> (this is a required step)</span>}
          </label>
          <input id={`jt-skip-${id}`} className="input min-h-11 sm:min-h-0" maxLength={1000} autoFocus value={skipNote}
            placeholder="e.g. Already has safety shoes from the agency"
            onChange={(e) => { setSkipNote(e.target.value); setErrors((er) => ({ ...er, skip: undefined, note: undefined })) }} onKeyDown={(e) => { if (e.key === 'Escape') setPanel(null) }}
            {...errProps(`jt-skip-${id}`, skipErr)} />
          <FieldError id={`jt-skip-${id}-error`} text={skipErr} />
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setPanel(null)}>Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} aria-label={`Confirm skip ${t.title}`}>
              {skip.isPending ? <Loader2 size={15} className="animate-spin" /> : <SkipForward size={15} />} Skip Step
            </button>
          </div>
        </form>
      )}

      {panel === 'move' && canMove && (
        <form onSubmit={submitMove} className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" noValidate data-testid={`jt-move-form-${id}`}>
          <label htmlFor={`jt-move-day-${id}`} className="label label-req">New Day</label>
          <input id={`jt-move-day-${id}`} type="date" className="input sm:w-48 min-h-11 sm:min-h-0" min={todayIso()} autoFocus value={moveDay}
            data-testid={`jt-move-day-${id}`} onKeyDown={(e) => { if (e.key === 'Escape') setPanel(null) }}
            onChange={(e) => { setMoveDay(e.target.value); setErrors((er) => ({ ...er, due_date: undefined })) }} {...errProps(`jt-move-day-${id}`, errors.due_date)} />
          <FieldError id={`jt-move-day-${id}-error`} text={errors.due_date} />
          <p className="text-xs text-slate-500">
            {t.status === 'done' ? 'It opens again on the new day, to be marked once more.' : 'Same time and place; the host and the joiner see the new day.'}
          </p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setPanel(null)}>Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid={`jt-move-save-${id}`} aria-label={`Confirm move ${t.title}`}>
              {move.isPending ? <Loader2 size={15} className="animate-spin" /> : <CalendarClock size={15} />} Move Meeting
            </button>
          </div>
        </form>
      )}

      {panel === 'assign' && hrAssign && (
        <form onSubmit={submitAssign} className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" noValidate data-testid={`jt-assign-form-${id}`}>
          <label htmlFor={`jt-assign-${id}`} className="label label-req">Who should do it</label>
          <select id={`jt-assign-${id}`} className="input min-h-11 sm:min-h-0" value={assignee} disabled={people.isLoading}
            onChange={(e) => { setAssignee(e.target.value); setErrors((er) => ({ ...er, assignee_id: undefined })) }} {...errProps(`jt-assign-${id}`, errors.assignee_id)}>
            <option value="">{people.isLoading ? 'Loading people…' : 'Choose a person'}</option>
            {(people.data || []).filter((p) => p.id !== t.assignee?.id).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
          </select>
          {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the list of people" testId={`jt-assign-load-error-${id}`} />}
          <FieldError id={`jt-assign-${id}-error`} text={errors.assignee_id} />
          <p className="text-xs text-slate-400">They get a notification. Changing the owners or the buddy later moves open tasks again.</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setPanel(null)}>Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} aria-label={`Confirm reassign ${t.title}`}>
              {reassign.isPending ? <Loader2 size={15} className="animate-spin" /> : <UserCog size={15} />} Assign
            </button>
          </div>
        </form>
      )}

      {error && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid={`jt-error-${id}`}>
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> <span className="min-w-0 break-words">{error}</span>
        </p>
      )}
    </div>
  )
}

/* What a done (or skipped) task left behind */
export function TaskEvidence({ task, fieldLabels = {} }) {
  const t = task
  const ev = t.evidence || {}
  const [dlError, setDlError] = useState('')
  const [downloading, setDownloading] = useState(false)
  const items = t.config?.items || []
  const rows = []
  if (ev.asset_tag) rows.push(['Asset', <span dir="ltr" className="font-mono">{ev.asset_tag}</span>])
  if (ev.ppe_issue_ids) rows.push(['PPE issued', items.map((i) => `${i.item}${Number(i.quantity) > 1 ? ` × ${i.quantity}` : ''}`).join(', ') || plural(ev.ppe_issue_ids.length, 'item')])
  if (ev.accepted) {
    rows.push(['Accepted', (
      <span>
        “{ev.accepted.text || 'Accepted'}”
        {ev.accepted.at && <span className="text-slate-400"> · <time dateTime={ev.accepted.at} title={fmtWhen(ev.accepted.at)}>{fmtWhen(ev.accepted.at)}</time></span>}
      </span>
    )])
  }
  if (ev.values && typeof ev.values === 'object') {
    for (const [k, v] of Object.entries(ev.values)) rows.push([fieldLabels[k] || k.replace(/_/g, ' '), v === true ? 'Yes' : v === false ? 'No' : String(v ?? '—')])
  }
  if (ev.document_id) rows.push(['Document', `#${ev.document_id}`])
  if (typeof ev.attended === 'boolean') {             // Phase 5: a meeting
    rows.push(['Meeting', <span data-testid={`jt-attended-shown-${t.id}`}>{ev.attended ? 'Attended' : 'Not Attended'}</span>])
  }
  if (ev.by_vendor) {                                 // Phase 5: closed from the vendor's e-mailed link
    rows.push(['Done by', <span data-testid={`jt-by-vendor-${t.id}`}><span dir="ltr">{ev.by_vendor}</span> (outside vendor)</span>])
  }
  if (ev.charge) {                                    // Phase 13: recovered in the F&F
    rows.push(['Charge', (
      <span data-testid={`jt-charge-shown-${t.id}`}>
        <span dir="ltr" className="font-medium text-red-700">{Number(ev.charge.amount || 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}</span>
        {ev.charge.label ? ` · ${ev.charge.label}` : ''}
      </span>
    )])
  }
  if (ev.auto) rows.push(['Result', ev.auto])
  if (t.note) rows.push([t.status === 'skipped' ? 'Why skipped' : 'Note', t.note])
  const showFile = !!ev.file
  if (!rows.length && !showFile && !t.done_at) return null

  const download = async () => {
    setDownloading(true)
    setDlError('')
    const err = await downloadTaskFile(t)
    setDownloading(false)
    if (err) { setDlError(err); toast.error(err) }
  }

  return (
    <div className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700 space-y-1" data-testid={`jt-evidence-${t.id}`}>
      {t.done_at && (t.status === 'done' || t.status === 'skipped') && (
        <p className="text-slate-500">{t.status === 'done' ? 'Done' : 'Skipped'} <time dateTime={t.done_at} title={fmtWhen(t.done_at)}>{timeAgo(t.done_at)}</time></p>
      )}
      {rows.length > 0 && (
        <dl className="space-y-0.5">
          {rows.map(([k, v], i) => (
            <div key={i} className="flex flex-wrap gap-x-2">
              <dt className="text-slate-500">{k}:</dt>
              <dd className="text-slate-800 break-words min-w-0">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {showFile && (
        <div>
          <button type="button" onClick={download} disabled={downloading} aria-label={`Download ${ev.file.name}`} data-testid={`jt-file-link-${t.id}`}
            className="inline-flex items-center gap-1.5 font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0 disabled:opacity-60">
            {downloading ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />} <span className="min-w-0 [overflow-wrap:anywhere]">{ev.file.name}</span>
          </button>
          {dlError && <p className="text-red-700" role="alert">{dlError}</p>}
        </div>
      )}
    </div>
  )
}

