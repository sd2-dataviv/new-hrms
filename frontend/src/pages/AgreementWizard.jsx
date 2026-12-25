import { useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowDown, ArrowLeft, ArrowUp, Check, FileSignature, FileText, Loader2, Plus, Save, Send, Stamp, Trash2, Upload, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import LetterPages, { usePageImage } from '../components/LetterPages'
import { FieldError, errProps } from '../components/journeyCommon'
import { FormError, splitErrors } from '../components/expenseCommon'
import { ConfirmDialog } from '../components/hiringCommon'
import { focusFirstError } from '../services/validate'
import {
  LegalNotes, ROLE_LABEL, SignerFields, emptySigner, fieldLabel, nameOf, signerBody, signerProblems, signerRow, useEsignMeta, useSignerLookups,
} from '../components/esignCommon'

/* Roadmap 28 R: a new request, step by step (also a draft opened again at /agreements/:id).
 *   1 the document (a saved template, a starter or an uploaded PDF)   2 its fields (templates)
 *   3 who signs, in what order                                       4 signature boxes on the pages (PDFs)
 *   5 preview (an e-stamp certificate in front, if needed) and send */

const MAX_PDF = 20 * 1024 * 1024
const TONES = ['#2563eb', '#db2777', '#059669', '#d97706', '#7c3aed', '#0891b2', '#dc2626', '#4f46e5']
const PARAM = { employee: 'employee_id', candidate: 'candidate_id', payee: 'payee_id' }
const sel = 'input min-h-11 sm:min-h-0'
const r4 = (v) => Math.round(v * 10000) / 10000
const clamp01 = (v) => Math.min(1, Math.max(0, v))

const rowsFrom = (r, prefill) => {
  const rows = (r?.signers || []).filter((s) => s.status !== 'replaced').map(signerRow)
  return rows.length ? rows : [prefill || emptySigner()]
}

function pdfProblem(f) {
  if (!f) return 'Choose the PDF'
  if (!/\.pdf$/i.test(f.name || '') && f.type !== 'application/pdf') return 'A PDF file'
  if (f.size > MAX_PDF) return 'A PDF up to 20 MB'
  return ''
}

function boxFrom({ x0, y0, x1, y1 }, page) {
  let w = Math.abs(x1 - x0)
  let h = Math.abs(y1 - y0)
  let x = Math.min(x0, x1)
  let y = Math.min(y0, y1)
  if (w < 0.03 || h < 0.015) { w = 0.28; h = 0.07; x = x0 - w / 2; y = y0 - h / 2 }       // a click: a box of the usual size
  w = Math.max(0.02, Math.min(w, 1))
  h = Math.max(0.01, Math.min(h, 1))
  x = Math.min(Math.max(0, x), 1 - w)
  y = Math.min(Math.max(0, y), 1 - h)
  return { page, x: r4(x), y: r4(y), w: r4(w), h: r4(h) }
}

function DeleteDraft({ r }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [sure, setSure] = useState(false)
  const del = useMutation({
    mutationFn: () => api.delete(`/api/agreements/${r.id}`),
    onSuccess: () => {
      toast.success(`Draft ${r.number} deleted`)
      qc.removeQueries({ queryKey: ['agreement', String(r.id)] })
      qc.invalidateQueries({ queryKey: ['agreements'] })
      navigate('/agreements', { replace: true })
    },
    onError: (e) => { toast.error(errorText(e, 'Could not delete the draft')); setSure(false) },
  })
  return (
    <>
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" onClick={() => setSure(true)} data-testid="ag-delete">
        <Trash2 size={15} aria-hidden="true" /> Delete Draft
      </button>
      {sure && (
        <ConfirmDialog title="Delete Draft?" confirmLabel={del.isPending ? 'Deleting…' : 'Yes, Delete It'} cancelLabel="No, Keep It" danger
          busy={del.isPending} onConfirm={() => del.mutate()} onClose={() => { if (!del.isPending) setSure(false) }} testid="ag-delete-confirm">
          <p>{`Delete the draft ${r.number}? This can't be undone.`}</p>
        </ConfirmDialog>
      )}
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── 1 the document */

function NewDocument({ meta, onMade }) {
  const templates = useQuery({ queryKey: ['agreement-templates', 'active'], queryFn: () => api.get('/api/agreements/templates', { params: { active: true } }).then((r) => r.data) })
  const [src, setSrc] = useState('starter')
  const [starter, setStarter] = useState('')
  const [tid, setTid] = useState('')
  const [file, setFile] = useState(null)
  const [title, setTitle] = useState('')
  const [kind, setKind] = useState('')
  const [errs, setErrs] = useState({})
  const fileRef = useRef(null)
  const made = useMutation({
    mutationFn: () => {
      if (src === 'pdf') {
        const fd = new FormData()
        fd.append('file', file, file.name || 'document.pdf')
        if (title.trim()) fd.append('title', title.trim())
        fd.append('kind', kind || 'other')
        return api.post('/api/agreements/pdf', fd).then((r) => r.data)
      }
      return api.post('/api/agreements', {
        ...(src === 'starter' ? { starter } : { template_id: Number(tid) }), title: title.trim() || null, kind: kind || null,
      }).then((r) => r.data)
    },
    onSuccess: (d) => { toast.success(`Draft ${d.number} made`); onMade(d) },
    onError: (e) => {
      const x = splitErrors(e, ['title', 'file'], 'Could not make the draft')
      setErrs({ ...x.fields, form: x.text })
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    if (src === 'starter' && !starter) x.starter = 'Choose a starter template'
    if (src === 'template' && !tid) x.template = 'Choose a template'
    if (src === 'pdf') { const p = pdfProblem(file); if (p) x.file = p }
    setErrs(x)
    if (Object.keys(x).length) { focusFirstError(); return }
    made.mutate()
  }
  const busy = made.isPending
  const tpl = (templates.data || []).find((t) => String(t.id) === tid)
  const st = meta.starters.find((s) => s.key === starter)
  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate data-testid="ag-step-document">
      <fieldset className="space-y-2">
        <legend className="label">The document</legend>
        <div className="flex flex-wrap gap-3 text-sm">
          {[['starter', 'A starter template'], ['template', 'A saved template'], ['pdf', 'Upload a PDF']].map(([k, l]) => (
            <label key={k} className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0">
              <input type="radio" name="ag-src" value={k} checked={src === k} onChange={() => { setSrc(k); setErrs({}) }} disabled={busy} data-testid={`ag-src-${k}`} /> {l}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {src === 'starter' && (
          <div className="sm:col-span-2">
            <label className="label label-req" htmlFor="ag-starter">Starter template</label>
            <select id="ag-starter" className={sel} value={starter} onChange={(e) => { setStarter(e.target.value); setErrs({}) }} disabled={busy} {...errProps('ag-starter', errs.starter)} data-testid="ag-starter">
              <option value="">Choose…</option>
              {meta.starters.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
            </select>
            <p className="text-xs text-amber-800 mt-1">Starter text in English, to be reviewed by your lawyer before use.</p>
            {st && <p className="text-xs text-slate-500 mt-1">Fields: {st.fields.map((k) => fieldLabel(meta, k)).join(', ') || 'none'} · signature spots: {st.spots.join(', ') || 'none'}</p>}
            <FieldError id="ag-starter-error" text={errs.starter} />
          </div>
        )}
        {src === 'template' && (
          <div className="sm:col-span-2">
            <label className="label label-req" htmlFor="ag-template">Template</label>
            <select id="ag-template" className={sel} value={tid} onChange={(e) => { setTid(e.target.value); setErrs({}) }} disabled={busy || templates.isLoading} {...errProps('ag-template', errs.template)} data-testid="ag-template">
              <option value="">{templates.isLoading ? 'Loading…' : (templates.data || []).length ? 'Choose…' : 'No saved templates yet (make one in Templates)'}</option>
              {(templates.data || []).map((t) => <option key={t.id} value={String(t.id)}>{t.name} (version {t.version})</option>)}
            </select>
            {tpl && <p className="text-xs text-slate-500 mt-1">Fields: {tpl.fields.map((k) => fieldLabel(meta, k)).join(', ') || 'none'} · signature spots: {tpl.spots.join(', ') || 'none'}</p>}
            <FieldError id="ag-template-error" text={errs.template} />
          </div>
        )}
        {src === 'pdf' && (
          <div className="sm:col-span-2">
            <label className="label label-req" htmlFor="ag-file">PDF (up to 20 MB and 50 pages)</label>
            <input id="ag-file" ref={fileRef} type="file" accept="application/pdf,.pdf" className="block w-full text-sm min-h-11 sm:min-h-0" disabled={busy}
              onChange={(e) => { const f = e.target.files?.[0] || null; setFile(f); setErrs({ file: f ? pdfProblem(f) : '' }); if (f && !title) setTitle(f.name.replace(/\.pdf$/i, '')) }}
              {...errProps('ag-file', errs.file)} data-testid="ag-file" />
            <p className="text-xs text-slate-500 mt-1">E.g. a vendor's own contract. You place a signature box for each signer on its pages; without boxes the signatures go on the record page only.</p>
            <FieldError id="ag-file-error" text={errs.file} />
          </div>
        )}
        <div>
          <label className="label" htmlFor="ag-title">Title<span className="font-normal text-slate-400"> (optional)</span></label>
          <input id="ag-title" className={sel} maxLength={200} value={title} placeholder={tpl?.name || st?.name || ''} onChange={(e) => { setTitle(e.target.value); setErrs((x) => ({ ...x, title: '' })) }} disabled={busy} {...errProps('ag-title', errs.title)} data-testid="ag-title" />
          <FieldError id="ag-title-error" text={errs.title} />
        </div>
        <div>
          <label className="label" htmlFor="ag-kind-new">Kind</label>
          <select id="ag-kind-new" className={sel} value={kind} onChange={(e) => setKind(e.target.value)} disabled={busy} data-testid="ag-kind-new">
            <option value="">{src === 'pdf' ? 'Other' : "The template's own"}</option>
            {meta.kinds.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
      </div>
      <FormError text={errs.form} testid="ag-document-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="ag-document-next">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Making the draft…' : 'Continue'}
        </button>
      </div>
    </form>
  )
}

function DocumentSummary({ r, meta, onSaved, onNext }) {
  const [title, setTitle] = useState(r.title)
  const [kind, setKind] = useState(r.kind)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put(`/api/agreements/${r.id}`, { title: title.trim(), kind }).then((res) => res.data),
    onSuccess: (d) => { onSaved(d); onNext() },
    onError: (e) => setErr(errorText(e, 'Could not save')),
  })
  const changed = title.trim() !== r.title || kind !== r.kind
  return (
    <div className="card p-4 space-y-4" data-testid="ag-step-document">
      <p className="text-sm text-slate-700 flex items-start gap-2">
        <FileText size={16} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
        <span>{r.source === 'pdf' ? <>Uploaded PDF <b className="break-all">{r.original_name}</b>, {r.pages} {r.pages === 1 ? 'page' : 'pages'}</>
          : r.template_id ? <>From a saved template (version {r.template_version})</> : <>From the starter <b>{meta.starters.find((s) => s.key === r.starter)?.name || r.starter || 'text'}</b></>}.
          {' '}To use another document, delete this draft and start again.</span>
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="label label-req" htmlFor="ag-title">Title</label>
          <input id="ag-title" className={sel} maxLength={200} value={title} onChange={(e) => { setTitle(e.target.value); setErr('') }}
            {...errProps('ag-title', title.trim().length < 2 ? 'At least 2 characters' : '')} data-testid="ag-title" />
          <FieldError id="ag-title-error" text={title.trim().length < 2 ? 'At least 2 characters' : ''} />
        </div>
        <div>
          <label className="label" htmlFor="ag-kind-edit">Kind</label>
          <select id="ag-kind-edit" className={sel} value={kind} onChange={(e) => setKind(e.target.value)}>
            {meta.kinds.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
      </div>
      <FormError text={err} testid="ag-document-error" />
      <div className="flex flex-wrap justify-between gap-2">
        <DeleteDraft r={r} />
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending || title.trim().length < 2}
          onClick={() => (changed ? save.mutate() : onNext())} data-testid="ag-document-next">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Continue
        </button>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── 2 the fields */

function FieldsStep({ r, meta, onSaved, onNext }) {
  const names = r.field_names || []
  const [vals, setVals] = useState(() => ({ ...(r.fields || {}) }))
  const [errs, setErrs] = useState({})
  // Phase 5: the fields the signer fills in (as the request keeps them) are not typed here
  const asked = r.signer_fields || []
  const auto = names.filter((k) => meta.auto_fields[k])
  const typed = names.filter((k) => !meta.auto_fields[k] && !asked.some((s) => s.key === k))
  const save = useMutation({
    mutationFn: () => api.put(`/api/agreements/${r.id}`, { fields: Object.fromEntries(Object.entries(vals).filter(([, v]) => String(v).trim())) }).then((res) => res.data),
    onSuccess: (d) => { onSaved(d); onNext() },
    onError: (e) => { setErrs({ form: errorText(e, 'Could not save the fields') }) },
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    for (const k of typed) if (!String(vals[k] || '').trim()) x[k] = `Fill in ${fieldLabel(meta, k).toLowerCase()}`
    setErrs(x)
    if (typed.some((k) => x[k])) { focusFirstError(); return }
    save.mutate()
  }
  const input = (k, placeholder) => (
    <div key={k}>
      <label className={`label${meta.auto_fields[k] ? '' : ' label-req'}`} htmlFor={`ag-f-${k}`}>{fieldLabel(meta, k)}</label>
      <input id={`ag-f-${k}`} className={sel} maxLength={2000} value={vals[k] || ''} placeholder={placeholder}
        onChange={(e) => { setVals((v) => ({ ...v, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })) }} disabled={save.isPending}
        {...errProps(`ag-f-${k}`, errs[k])} data-testid={`ag-f-${k}`} />
      <FieldError id={`ag-f-${k}-error`} text={errs[k]} />
    </div>
  )
  if (r.template_id && tpls.isLoading) return <div className="card p-4"><LoadingSpinner /></div>
  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate data-testid="ag-step-fields">
      {!names.length && <p className="text-sm text-slate-500">This document has no fields to fill in.</p>}
      {asked.length > 0 && (
        <div className="space-y-1" data-testid="ag-signer-fields">
          <p className="text-sm font-semibold text-slate-900">Filled by the Signer</p>
          <p className="text-xs text-slate-500">{asked.map((s) => s.label || fieldLabel(meta, s.key)).join(', ')}: the signer fills these in before signing.</p>
        </div>
      )}
      {typed.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-slate-900">To Type In</legend>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">{typed.map((k) => input(k, ''))}</div>
        </fieldset>
      )}
      {auto.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-slate-900">Filled in Automatically</legend>
          <p className="text-xs text-slate-500">From the first signer, the company and today's date when the document is sent. Type here only to change one.</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">{auto.map((k) => input(k, 'Automatic'))}</div>
        </fieldset>
      )}
      <FormError text={errs.form} testid="ag-fields-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="ag-fields-next">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save and Continue'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── 3 who signs */

function SignersStep({ r, rows, setRows, lookups, onSaved, onNext }) {
  const [order, setOrder] = useState(r.order || 'sequential')
  const [days, setDays] = useState(String(r.expires_in_days || 14))
  const [message, setMessage] = useState(r.message || '')
  const [download, setDownload] = useState(r.signer_download !== false)
  const [errs, setErrs] = useState({})
  const spots = r.spots || []
  const change = (i, row) => { setRows((x) => x.map((y, j) => (j === i ? row : y))); setErrs((x) => ({ ...x, [i]: undefined, form: '' })) }
  const move = (i, d) => setRows((x) => { const n = [...x]; [n[i], n[i + d]] = [n[i + d], n[i]]; return n })
  const save = useMutation({
    mutationFn: () => api.put(`/api/agreements/${r.id}`, {
      signers: rows.map(signerBody), order, expires_in_days: Number(days), message: message.trim() || null, signer_download: download,
    }).then((res) => res.data),
    onSuccess: (d) => { onSaved(d, true); onNext() },
    onError: (e) => {
      const x = splitErrors(e, ['expires_in_days'], 'Could not save the signers')
      setErrs({ days: x.fields.expires_in_days, form: x.text })
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    rows.forEach((row, i) => { const p = signerProblems(row); if (Object.keys(p).length) x[i] = p })
    if (!rows.some((row) => row.role !== 'copy')) x.form = 'Add at least one person who signs'
    const bad = spots.filter((n) => !rows[n - 1] || rows[n - 1].role === 'copy')
    if (!x.form && bad.length) x.form = `The document has a signature spot for signer ${bad.join(', ')}: person ${bad.join(', ')} on the list must sign (not get a copy).`
    if (!(Number(days) >= 1 && Number(days) <= 90)) x.days = '1 to 90 days'
    setErrs(x)
    if (Object.keys(x).length) { focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <form className="space-y-4" onSubmit={submit} noValidate data-testid="ag-step-signers">
      {spots.length > 0 && (
        <p className="text-sm text-sky-900 rounded-lg bg-sky-50 border border-sky-200 px-3 py-2" data-testid="ag-spots">
          The document has signature spots for {spots.map((n) => `signer ${n}`).join(' and ')}: the people in those places on the list sign there
          {spots.includes(2) ? ' (in the starters, 1 is the other party and 2 signs for the company)' : ''}.
        </p>
      )}
      <ol className="space-y-3">
        {rows.map((row, i) => (
          <li key={i} className="card p-4 space-y-3" data-testid={`ag-signer-${i + 1}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-brand-600 text-white text-xs font-semibold" aria-hidden="true">{i + 1}</span>
              <p className="font-medium text-slate-900 me-auto min-w-0 break-words">{nameOf(lookups, row) || `Person ${i + 1}`}<span className="text-xs text-slate-500"> · {ROLE_LABEL[row.role]}</span></p>
              <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => move(i, -1)} disabled={busy || i === 0} aria-label={`Move person ${i + 1} up`}><ArrowUp size={13} /></button>
              <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => move(i, 1)} disabled={busy || i === rows.length - 1} aria-label={`Move person ${i + 1} down`}><ArrowDown size={13} /></button>
              <button type="button" className="btn-secondary text-xs text-red-700 min-h-11 sm:min-h-0" onClick={() => setRows((x) => x.filter((_, j) => j !== i))} disabled={busy || rows.length === 1}
                aria-label={`Remove person ${i + 1}`} data-testid={`ag-signer-${i + 1}-remove`}><Trash2 size={13} /></button>
            </div>
            <SignerFields row={row} onChange={(nr) => change(i, nr)} lookups={lookups} idp={`ag-s${i + 1}`} errors={errs[i] || {}} disabled={busy} />
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setRows((x) => [...x, emptySigner()])} disabled={busy || rows.length >= 20} data-testid="ag-add-signer">
          <Plus size={15} aria-hidden="true" /> Add a Person
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setRows((x) => [...x, emptySigner({ role: 'company' })])} disabled={busy || rows.length >= 20} data-testid="ag-add-company">
          <Plus size={15} aria-hidden="true" /> Add Who Signs for the Company
        </button>
      </div>
      <div className="card p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
        <fieldset className="space-y-1">
          <legend className="label">Order</legend>
          {[['sequential', 'One after another (the next is told when the previous signs)'], ['parallel', 'All at once']].map(([k, l]) => (
            <label key={k} className="flex items-start gap-2 text-sm min-h-11 sm:min-h-0">
              <input type="radio" name="ag-order" className="mt-0.5" checked={order === k} onChange={() => setOrder(k)} disabled={busy} data-testid={`ag-order-${k}`} /> {l}
            </label>
          ))}
        </fieldset>
        <div className="space-y-3">
          <div>
            <label className="label label-req" htmlFor="ag-days">Days to sign</label>
            <input id="ag-days" type="number" min={1} max={90} step={1} inputMode="numeric" dir="ltr" className={`${sel} w-32`} value={days} onChange={(e) => setDays(e.target.value)} disabled={busy} {...errProps('ag-days', errs.days)} data-testid="ag-days" />
            <FieldError id="ag-days-error" text={errs.days} />
          </div>
          <label className="flex items-start gap-2 text-sm min-h-11 sm:min-h-0" htmlFor="ag-download">
            <input id="ag-download" type="checkbox" className="mt-0.5" checked={download} onChange={(e) => setDownload(e.target.checked)} disabled={busy} data-testid="ag-download" />
            Signers may download the signed copy
          </label>
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="ag-message">Message to the signers<span className="font-normal text-slate-400"> (optional)</span></label>
          <textarea id="ag-message" rows={2} className="input" maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} disabled={busy} data-testid="ag-message" />
        </div>
      </div>
      <FormError text={errs.form} testid="ag-signers-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="ag-signers-next">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save and Continue'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── 4 signature boxes (an uploaded PDF) */

function PageBoxes({ rid, i, total, stampPages, bump, rows, active, names, busy, onAdd, onRemove }) {
  const { url, failed, retry } = usePageImage(`/api/agreements/${rid}/pages`, i, { auth: true, bump })
  const ref = useRef(null)
  const [drag, setDrag] = useState(null)
  const at = (e) => {
    const b = ref.current.getBoundingClientRect()
    return { x: clamp01((e.clientX - b.left) / (b.width || 1)), y: clamp01((e.clientY - b.top) / (b.height || 1)) }
  }
  const down = (e) => {
    if (active == null || busy || !url || (e.pointerType === 'mouse' && e.button !== 0) || e.target.closest('button')) return
    e.preventDefault()
    try { ref.current.setPointerCapture(e.pointerId) } catch { /* old browsers */ }
    const p = at(e)
    setDrag({ x0: p.x, y0: p.y, x1: p.x, y1: p.y })
  }
  const move = (e) => { if (drag) { const p = at(e); setDrag((d) => d && { ...d, x1: p.x, y1: p.y }) } }
  const up = () => { if (!drag) return; const d = drag; setDrag(null); onAdd(boxFrom(d, i)) }
  const caption = `Page ${i + 1} of ${total}${i < stampPages ? ' (e-stamp certificate)' : ''}`
  const live = drag && { x: Math.min(drag.x0, drag.x1), y: Math.min(drag.y0, drag.y1), w: Math.abs(drag.x1 - drag.x0), h: Math.abs(drag.y1 - drag.y0) }
  return (
    <figure className="space-y-1" data-testid={`ag-page-${i}`}>
      <figcaption className="text-xs text-slate-500">{caption}</figcaption>
      <div ref={ref} className={`relative select-none rounded-xl border border-slate-200 bg-white overflow-hidden ${active != null && url ? 'cursor-crosshair' : ''}`}
        style={{ touchAction: active != null ? 'none' : 'auto', ...(url ? {} : { aspectRatio: '1 / 1.414' }) }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)} data-testid={`ag-page-area-${i}`}>
        {url ? <img src={url} alt={caption} draggable={false} className="block w-full h-auto pointer-events-none" /> : (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">
            {failed ? <button type="button" className="btn-secondary" onClick={retry}>Could not open the page: try again</button>
              : <span className="flex items-center gap-2"><Loader2 size={15} className="animate-spin" aria-hidden="true" /> Opening page {i + 1}…</span>}
          </div>
        )}
        {rows.map((row, ri) => (row.role === 'copy' ? null : (row.boxes || []).map((b, bi) => (b.page !== i ? null : (
          <div key={`${ri}-${bi}`} className="absolute border-2 rounded-sm bg-white/40" data-testid={`ag-box-${ri + 1}-${bi}`}
            style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%`, borderColor: TONES[ri % TONES.length] }}>
            <span className="absolute -top-5 start-0 whitespace-nowrap rounded px-1 text-[10px] font-medium text-white" style={{ background: TONES[ri % TONES.length] }}>{names[ri]}</span>
            <button type="button" className="absolute -top-2.5 -end-2.5 h-6 w-6 rounded-full bg-white border border-slate-300 text-slate-600 inline-flex items-center justify-center shadow-sm"
              onClick={() => onRemove(ri, bi)} disabled={busy} aria-label={`Remove ${names[ri]}'s box on page ${i + 1}`} data-testid={`ag-box-${ri + 1}-${bi}-remove`}>
              <X size={12} />
            </button>
          </div>
        )))))}
        {live && <div className="absolute border-2 border-dashed rounded-sm" style={{ left: `${live.x * 100}%`, top: `${live.y * 100}%`, width: `${live.w * 100}%`, height: `${live.h * 100}%`, borderColor: TONES[(active || 0) % TONES.length] }} aria-hidden="true" />}
      </div>
      {active != null && (
        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={busy || !url} onClick={() => onAdd({ page: i, x: 0.55, y: 0.82, w: 0.3, h: 0.07 })} data-testid={`ag-page-${i}-add`}>
          <Plus size={13} aria-hidden="true" /> Add {names[active]}'s Box at the Bottom of Page {i + 1}
        </button>
      )}
    </figure>
  )
}

function BoxesStep({ r, rows, setRows, lookups, onSaved, onNext }) {
  const [bump, setBump] = useState(0)
  const pages = useQuery({ queryKey: ['agreement-pages', r.id, bump], queryFn: () => api.get(`/api/agreements/${r.id}/pages`).then((res) => res.data) })
  const signing = rows.map((row, i) => ({ row, i })).filter((x) => x.row.role !== 'copy')
  const [active, setActive] = useState(signing[0]?.i ?? null)
  const [err, setErr] = useState('')
  const names = rows.map((row, i) => nameOf(lookups, row) || `Person ${i + 1}`)
  const save = useMutation({
    mutationFn: (next) => api.put(`/api/agreements/${r.id}`, { signers: next.map(signerBody) }).then((res) => res.data),
    onSuccess: (d) => { onSaved(d, true); setBump((b) => b + 1); setErr('') },
    onError: (e) => setErr(errorText(e, 'Could not save the box')),
  })
  const update = (fn) => { const next = rows.map((row, i) => ({ ...row, boxes: fn(row, i) })); setRows(next); save.mutate(next) }
  const add = (box) => update((row, i) => (i === active ? [...(row.boxes || []), box] : row.boxes || []))
  const remove = (ri, bi) => update((row, i) => (i === ri ? (row.boxes || []).filter((_, j) => j !== bi) : row.boxes || []))
  const total = pages.data?.pages || 0
  return (
    <div className="space-y-4" data-testid="ag-step-boxes">
      <div className="card p-4 space-y-3">
        <p className="text-sm text-slate-700">Choose whose box to place, then click on a page (or drag to draw the box). Without boxes the signatures go on the record page only.</p>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Whose box">
          {signing.map(({ row, i }) => (
            <button key={i} type="button" role="radio" aria-checked={active === i} onClick={() => setActive(i)} data-testid={`ag-box-signer-${i + 1}`}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 min-h-11 sm:min-h-8 text-sm ${active === i ? 'bg-slate-900 text-white border-slate-900' : 'bg-white text-slate-700 border-slate-200'}`}>
              <span className="h-3 w-3 rounded-full" style={{ background: TONES[i % TONES.length] }} aria-hidden="true" />
              {names[i]} <span className="text-xs opacity-75">({(row.boxes || []).length})</span>
            </button>
          ))}
        </div>
        {save.isPending && <p className="text-xs text-slate-500 flex items-center gap-1.5" role="status"><Loader2 size={13} className="animate-spin" aria-hidden="true" /> Saving…</p>}
        <FormError text={err} testid="ag-boxes-error" />
      </div>
      {pages.isLoading && !pages.data ? <LoadingSpinner /> : pages.isError ? (
        <LoadError error={pages.error} onRetry={pages.refetch} retrying={pages.isFetching} fallback="Could not open the pages" testId="ag-pages-error" />
      ) : (
        <div className="space-y-4 max-w-3xl">
          {Array.from({ length: total }, (_, i) => (
            <PageBoxes key={i} rid={r.id} i={i} total={total} stampPages={pages.data?.estamp_pages || 0} bump={bump} rows={rows} active={active}
              names={names} busy={save.isPending} onAdd={add} onRemove={remove} />
          ))}
        </div>
      )}
      <div className="flex justify-end">
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={onNext} disabled={save.isPending} data-testid="ag-boxes-next">
          <Check size={15} aria-hidden="true" /> Continue
        </button>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── 5 preview and send */

function EStamp({ r, onSaved }) {
  const ref = useRef(null)
  const [err, setErr] = useState('')
  const up = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file, file.name || 'estamp.pdf'); return api.post(`/api/agreements/${r.id}/estamp`, fd).then((res) => res.data) },
    onSuccess: (d) => { setErr(''); onSaved(d, true); toast.success('E-stamp certificate added in front') },
    onError: (e) => setErr(errorText(e, 'Could not add the e-stamp certificate')),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/agreements/${r.id}/estamp`).then((res) => res.data),
    onSuccess: (d) => { setErr(''); onSaved(d, true); toast.success('E-stamp certificate removed') },
    onError: (e) => setErr(errorText(e, 'Could not remove it')),
  })
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    const p = pdfProblem(f)
    if (p) { setErr(p); return }
    up.mutate(f)
  }
  const busy = up.isPending || del.isPending
  return (
    <section className="card p-4 space-y-2" aria-labelledby="ag-estamp-title" data-testid="ag-estamp">
      <h2 id="ag-estamp-title" className="text-sm font-semibold text-slate-900 flex items-center gap-1.5"><Stamp size={15} className="text-brand-600" aria-hidden="true" /> E-stamp Certificate</h2>
      <p className="text-xs text-slate-500">E-signing does not pay stamp duty. Where the agreement needs it, add the e-stamp certificate (a PDF): it goes in front of the document{r.source === 'pdf' ? ', and the signature boxes move with their pages' : ''}.</p>
      <div className="flex flex-wrap items-center gap-2">
        <input id="ag-estamp-file" ref={ref} type="file" accept="application/pdf,.pdf" className="sr-only" onChange={pick} disabled={busy} data-testid="ag-estamp-file" />
        <label htmlFor="ag-estamp-file" className={`btn-secondary min-h-11 sm:min-h-0 cursor-pointer ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
          {up.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} {r.has_estamp ? 'Replace the E-stamp PDF' : 'Add an E-stamp PDF'}
        </label>
        {r.has_estamp && (
          <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" onClick={() => del.mutate()} disabled={busy} data-testid="ag-estamp-remove">
            {del.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Trash2 size={15} aria-hidden="true" />} Remove It
          </button>
        )}
        {r.has_estamp && <span className="text-xs text-emerald-700" data-testid="ag-estamp-on">In front of the document</span>}
      </div>
      <FormError text={err} testid="ag-estamp-error" />
    </section>
  )
}

function PreviewStep({ r, rows, lookups, meta, onSaved }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [bump, setBump] = useState(0)
  const [err, setErr] = useState('')
  const pages = useQuery({ queryKey: ['agreement-pages', r.id, 'preview', bump], queryFn: () => api.get(`/api/agreements/${r.id}/pages`).then((res) => res.data) })
  const send = useMutation({
    mutationFn: () => api.post(`/api/agreements/${r.id}/send`).then((res) => res.data),
    onSuccess: (d) => {
      toast.success(`${d.number} sent`)
      qc.setQueryData(['agreement', String(d.id)], d)
      qc.invalidateQueries({ queryKey: ['agreements'] })
      navigate(`/agreements/${d.id}`, { replace: true, state: null })
    },
    onError: (e) => setErr(errorText(e, 'Could not send')),
  })
  const signing = rows.filter((row) => row.role !== 'copy')
  return (
    <div className="space-y-4" data-testid="ag-step-preview">
      <EStamp r={r} onSaved={(d) => { onSaved(d, true); setBump((b) => b + 1) }} />
      <section className="card p-4 space-y-2" aria-labelledby="ag-who-title">
        <h2 id="ag-who-title" className="text-sm font-semibold text-slate-900">Who Gets It</h2>
        <ol className="text-sm space-y-1" data-testid="ag-preview-signers">
          {rows.map((row, i) => (
            <li key={i} className="[overflow-wrap:anywhere]"><span className="text-slate-500">{i + 1}.</span> <b>{nameOf(lookups, row)}</b> · {ROLE_LABEL[row.role]}{row.role !== 'copy' && (row.boxes || []).length ? ` · ${(row.boxes || []).length} ${(row.boxes || []).length === 1 ? 'box' : 'boxes'}` : ''}</li>
          ))}
        </ol>
        <p className="text-xs text-slate-500">
          {r.order === 'parallel' || signing.length < 2 ? 'Everyone is told at once.' : 'One after another, in this order.'} {r.expires_in_days || 14} days to sign.
          {r.signer_download ? ' Signers can download the signed copy.' : ' Only HR keeps the signed copy.'}
        </p>
      </section>
      <section className="space-y-2" aria-labelledby="ag-preview-title">
        <h2 id="ag-preview-title" className="text-sm font-semibold text-slate-900">Preview</h2>
        {pages.isLoading ? <LoadingSpinner /> : pages.isError ? (
          <LoadError error={pages.error} onRetry={pages.refetch} retrying={pages.isFetching} fallback="Could not make the preview" testId="ag-preview-error" />
        ) : (
          <div className="max-w-3xl">
            <LetterPages key={bump} auth src={`/api/agreements/${r.id}/pages`} pages={pages.data?.pages} testid="ag-preview-pages"
              note="A preview of what the signers will see. Fields still empty are marked in yellow; the dashed boxes are where each person signs." />
          </div>
        )}
      </section>
      <LegalNotes notes={meta.legal_notes} />
      <FormError text={err} testid="ag-send-error" />
      <div className="flex flex-wrap justify-between gap-2">
        <DeleteDraft r={r} />
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => { setErr(''); send.mutate() }} disabled={send.isPending} data-testid="ag-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Send to Sign'}
        </button>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the wizard */

export default function AgreementWizard({ initial = null }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const meta = useEsignMeta()
  const lookups = useSignerLookups()
  // "?party=employee&employee_id=5" (the shortcuts): that person is the first signer
  const prefill = useMemo(() => {
    const p = location.state?.prefill || Object.fromEntries(params)
    const key = PARAM[p.party]
    return key && /^\d+$/.test(String(p[key] || '')) ? emptySigner({ party: p.party, [key]: String(p[key]) }) : null
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const [r, setR] = useState(initial)
  const [rows, setRows] = useState(() => rowsFrom(initial, prefill))
  const steps = !r ? [['document', 'Document']]
    : r.source === 'pdf' ? [['document', 'Document'], ['signers', 'Signers'], ['boxes', 'Signature Boxes'], ['preview', 'Preview and Send']]
      : [['document', 'Document'], ['fields', 'Fields'], ['signers', 'Signers'], ['preview', 'Preview and Send']]
  const [step, setStep] = useState(() => location.state?.step || (initial ? (initial.source === 'pdf' ? 'signers' : 'fields') : 'document'))
  const at = Math.max(0, steps.findIndex(([k]) => k === step))
  const next = () => { setStep(steps[Math.min(at + 1, steps.length - 1)][0]); window.scrollTo?.({ top: 0, behavior: 'smooth' }) }
  const saved = (d, again = false) => {
    setR(d)
    if (again) setRows(rowsFrom(d))
    qc.setQueryData(['agreement', String(d.id)], d)
    qc.invalidateQueries({ queryKey: ['agreements'] })
  }
  const made = (d) => {
    qc.setQueryData(['agreement', String(d.id)], d)
    qc.invalidateQueries({ queryKey: ['agreements'] })
    navigate(`/agreements/${d.id}`, { replace: true, state: { step: d.source === 'pdf' ? 'signers' : 'fields', prefill: prefill ? Object.fromEntries(params) : null } })
  }
  return (
    <div className="space-y-4 max-w-5xl" data-testid="ag-wizard">
      <Link to="/agreements" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
        <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Agreements
      </Link>
      <div>
        <h1 className="page-title flex items-center gap-2 flex-wrap">
          <FileSignature size={20} className="text-brand-600" aria-hidden="true" />
          {r ? <><span className="font-mono text-base text-slate-500" dir="ltr">{r.number}</span> <span className="break-words min-w-0">{r.title}</span></> : 'New Request to Sign'}
        </h1>
        {r && <p className="text-sm text-slate-500">Draft · {r.kind_label}</p>}
      </div>
      {r && (
        <ol className="flex flex-wrap gap-2" aria-label="Steps" data-testid="ag-steps">
          {steps.map(([k, label], i) => (
            <li key={k}>
              <button type="button" disabled={i >= at} onClick={() => setStep(k)} aria-current={i === at ? 'step' : undefined} data-testid={`ag-stepnav-${k}`}
                className={`inline-flex items-center gap-1.5 rounded-full px-3 min-h-11 sm:min-h-8 text-sm border ${i === at ? 'bg-brand-600 text-white border-brand-600' : i < at ? 'bg-white text-brand-700 border-brand-200 hover:bg-brand-50' : 'bg-white text-slate-400 border-slate-200'}`}>
                <span className="font-semibold">{i + 1}</span> {label}
              </button>
            </li>
          ))}
        </ol>
      )}
      {meta.query.isLoading ? <LoadingSpinner />
        : !r ? <NewDocument meta={meta} onMade={made} />
        : step === 'document' ? <DocumentSummary r={r} meta={meta} onSaved={saved} onNext={next} />
          : step === 'fields' ? <FieldsStep key={r.id} r={r} meta={meta} onSaved={saved} onNext={next} />
            : step === 'signers' ? <SignersStep r={r} rows={rows} setRows={setRows} lookups={lookups} onSaved={saved} onNext={next} />
              : step === 'boxes' ? <BoxesStep r={r} rows={rows} setRows={setRows} lookups={lookups} onSaved={saved} onNext={next} />
                : <PreviewStep r={r} rows={rows} lookups={lookups} meta={meta} onSaved={saved} />}
    </div>
  )
}
