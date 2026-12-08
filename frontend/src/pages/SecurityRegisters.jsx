import { useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Download, FolderOpen, Paperclip, Plus, Upload } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText } from '../services/errors'
import { saveBlob } from './SecurityControls'
import EmptyState from '../components/EmptyState'
import { FieldError } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps, todayISO } from '../services/validate'

/* Roadmap 35 B5: /security/registers. Vendors, risks, corrective actions and audits / reviews, the evidence an
 * ISO 27001 or SOC 2 auditor asks for. Group HR edits; the auditor HR role reads. */

const TABS = [
  { key: 'vendors', label: 'Vendors' },
  { key: 'risks', label: 'Risks' },
  { key: 'actions', label: 'Actions' },
  { key: 'reviews', label: 'Audits and Reviews' },
]
const REVIEW_KINDS = { internal_audit: 'Internal audit', management_review: 'Management review', pen_test: 'Penetration test', scan: 'Security scan', tabletop: 'Incident exercise' }
const SOURCES = { audit: 'Audit', incident: 'Incident', review: 'Review', scan: 'Scan', risk: 'Risk', other: 'Other' }
const LEVEL = { high: 'bg-red-50 text-red-700 ring-red-200', medium: 'bg-amber-50 text-amber-800 ring-amber-200', low: 'bg-emerald-50 text-emerald-700 ring-emerald-200' }

const FIELDS = {
  vendors: [
    { k: 'name', label: 'Vendor', req: 'Name the vendor', max: 150 }, { k: 'service', label: 'What they do for you', req: 'What do they do for you?', max: 200 },
    { k: 'data_shared', label: 'Data they get', max: 300 }, { k: 'risk', label: 'Risk', type: 'select', opts: { low: 'Low', medium: 'Medium', high: 'High' }, def: 'medium' },
    { k: 'dpa_signed_on', label: 'Data processing agreement signed', type: 'date' }, { k: 'certificates', label: 'Their certificates (ISO 27001, SOC 2...)', max: 200 },
    { k: 'cert_expires_on', label: 'Certificate valid until', type: 'date' }, { k: 'last_reviewed_on', label: 'Last reviewed', type: 'date' },
    { k: 'review_due', label: 'Review due', type: 'date' }, { k: 'notes', label: 'Notes', type: 'area', max: 4000 },
  ],
  risks: [
    { k: 'ref', label: 'Ref', max: 20 }, { k: 'title', label: 'Risk', req: 'Name the risk', max: 200 }, { k: 'asset', label: 'Asset', max: 150 },
    { k: 'likelihood', label: 'Likelihood (1-5)', type: 'num', def: 3, req: '1 to 5' }, { k: 'impact', label: 'Impact (1-5)', type: 'num', def: 3, req: '1 to 5' },
    { k: 'treatment', label: 'Treatment', type: 'select', opts: { reduce: 'Reduce', accept: 'Accept', transfer: 'Transfer', avoid: 'Avoid' }, def: 'reduce' },
    { k: 'residual_likelihood', label: 'Likelihood after controls', type: 'num' }, { k: 'residual_impact', label: 'Impact after controls', type: 'num' },
    { k: 'review_due', label: 'Review due', type: 'date' }, { k: 'status', label: 'Status', type: 'select', opts: { open: 'Open', closed: 'Closed' }, def: 'open' },
    { k: 'controls', label: 'Controls', type: 'area', max: 4000 }, { k: 'description', label: 'Notes', type: 'area', max: 4000 },
  ],
  actions: [
    { k: 'title', label: 'What must be done', req: 'What must be done?', max: 200 }, { k: 'source', label: 'From', type: 'select', opts: SOURCES, def: 'audit' },
    { k: 'source_ref', label: 'Reference (finding no., incident...)', max: 100 }, { k: 'due_on', label: 'Due', type: 'date' },
    { k: 'status', label: 'Status', type: 'select', opts: { open: 'Open', done: 'Done', cancelled: 'Cancelled' }, def: 'open' },
    { k: 'evidence', label: 'How it was done (needed to close)', type: 'area', max: 4000 },
  ],
  reviews: [
    { k: 'kind', label: 'Kind', type: 'select', opts: REVIEW_KINDS, def: 'internal_audit' }, { k: 'held_on', label: 'Held on', type: 'date', req: 'When was it held?' },
    { k: 'done_by', label: 'Done by', max: 150 }, { k: 'scope', label: 'Scope', max: 300 }, { k: 'findings_open', label: 'Findings still open', type: 'num', def: 0 },
    { k: 'summary', label: 'Summary', type: 'area', max: 8000 },
  ],
}

function blank(kind) {
  return Object.fromEntries(FIELDS[kind].map((f) => [f.k, f.def ?? '']))
}

// Mirrors services/sec_registers.py save()
function rulesFor(kind, f) {
  const r = {}
  for (const x of FIELDS[kind]) {
    if (x.type === 'num') {
      r[x.k] = x.k === 'findings_open' ? { integer: true, minNum: 0 } : { required: !!x.req, requiredText: x.req, integer: true, minNum: 1, maxNum: 5 }
    } else if (x.type === 'date') {
      r[x.k] = x.k === 'held_on' ? { required: true, requiredText: x.req, maxDate: todayISO(), maxDateText: 'Not in the future' } : {}
    } else if (x.type !== 'select') {
      r[x.k] = { required: !!x.req, requiredText: x.req, max: x.max }
    }
  }
  if (kind === 'actions' && f.status === 'done') r.evidence = { ...r.evidence, required: true, requiredText: 'Say how it was done before closing it' }
  return r
}

function Editor({ kind, row, onClose, onSaved }) {
  const [f, setF] = useState(() => (row ? Object.fromEntries(FIELDS[kind].map((x) => [x.k, row[x.k] ?? ''])) : blank(kind)))
  const [accept, setAccept] = useState(false)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const save = useMutation({
    mutationFn: () => {
      const body = {}
      for (const x of FIELDS[kind]) {
        const v = f[x.k]
        body[x.k] = x.type === 'num' ? (v === '' || v === null ? null : Number(v)) : (v === '' ? null : v)
      }
      if (accept) body.accept = true
      return row ? api.patch(`/api/security-controls/registers/${kind}/${row.id}`, body) : api.post(`/api/security-controls/registers/${kind}`, body)
    },
    onSuccess: () => { toast.success('Saved'); onSaved() },
    onError: (e) => {
      const x = splitErrors(e, FIELDS[kind].map((y) => y.k), 'Could not save')
      setErrors(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, rulesFor(kind, f))
    setErrors(errs)
    setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const cancel = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid={`reg-form-${kind}`}>
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS[kind].map((x) => {
          const id = `reg-${kind}-${x.k}`
          const set = (v) => { setF({ ...f, [x.k]: v }); setDirty(true); setErrors((o) => ({ ...o, [x.k]: '' })) }
          const err = errors[x.k]
          return (
            <div key={x.k} className={x.type === 'area' ? 'sm:col-span-2' : ''}>
              <label className={`label ${x.req ? 'label-req' : ''}`} htmlFor={id}>{x.label}</label>
              {x.type === 'select' ? (
                <select id={id} className="input" value={f[x.k]} onChange={(e) => set(e.target.value)} {...invalidProps(id, err)}>
                  {Object.entries(x.opts).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              ) : x.type === 'area' ? (
                <textarea id={id} className="input" rows={3} maxLength={x.max} value={f[x.k]} onChange={(e) => set(e.target.value)} {...invalidProps(id, err)} />
              ) : (
                <input id={id} className="input" type={x.type === 'date' ? 'date' : x.type === 'num' ? 'number' : 'text'}
                  min={x.type === 'num' ? (x.k === 'findings_open' ? 0 : 1) : undefined} max={x.type === 'num' && x.k !== 'findings_open' ? 5 : x.k === 'held_on' ? todayISO() : undefined}
                  step={x.type === 'num' ? 1 : undefined} inputMode={x.type === 'num' ? 'numeric' : undefined} maxLength={x.max}
                  value={f[x.k] ?? ''} onChange={(e) => set(e.target.value)} {...invalidProps(id, err)} />
              )}
              <FieldError id={`${id}-error`} text={err} />
            </div>
          )
        })}
      </div>
      {kind === 'risks' && (
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={accept} onChange={(e) => { setAccept(e.target.checked); setDirty(true) }} />
          Management accepts the risk that is left (your name and the time are kept)
        </label>
      )}
      <FormError text={formErr} testid="reg-error" />
      <div className="flex flex-wrap gap-2">
        <button className="btn-primary" disabled={save.isPending} data-testid="reg-save">{save.isPending ? 'Saving…' : 'Save'}</button>
        <button type="button" className="btn-secondary" onClick={cancel}>Cancel</button>
      </div>
    </form>
  )
}

function FileCell({ kind, row, canEdit, onDone }) {
  const ref = useRef(null)
  const up = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file); return api.post(`/api/security-controls/registers/${kind}/${row.id}/file`, fd) },
    onSuccess: () => { toast.success('File added'); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not add the file')),
  })
  return (
    <span className="inline-flex max-w-full flex-wrap items-center gap-2">
      {row.file && <button type="button" className="text-sky-700 hover:underline text-xs inline-flex min-w-0 max-w-full items-center gap-1" title={row.file}
        onClick={() => saveBlob(`/api/security-controls/registers/${kind}/${row.id}/file`, row.file)}><Download className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /><span className="truncate">{row.file}</span></button>}
      {canEdit && <>
        <input ref={ref} type="file" className="hidden" onChange={(e) => { const x = e.target.files?.[0]; if (x) up.mutate(x); e.target.value = '' }} />
        <button type="button" className="text-xs text-slate-600 hover:underline inline-flex items-center gap-1" onClick={() => ref.current?.click()} disabled={up.isPending}>
          <Paperclip className="w-3.5 h-3.5" aria-hidden="true" />{row.file ? 'Replace' : 'Attach'}</button>
      </>}
    </span>
  )
}

const Late = ({ on, children }) => (on ? <span className="text-xs font-medium text-red-700">{children}</span> : null)

function Rows({ kind, rows, canEdit, onEdit, onDone }) {
  if (!rows.length) return <EmptyState icon={FolderOpen} title="Nothing Here Yet" text="Add the first entry to this register." compact testid={`reg-empty-${kind}`} />
  return (
    <ul className="divide-y divide-slate-100" data-testid={`reg-list-${kind}`}>
      {rows.map((r) => (
        <li key={r.id} className="py-3 flex flex-wrap items-start gap-3" data-testid={`reg-row-${kind}-${r.id}`}>
          <div className="min-w-0 flex-1 space-y-0.5">
            {kind === 'vendors' && <>
              <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.name} <span className="text-slate-500 font-normal">· {r.service}</span>{!r.is_active && <span className="text-xs text-slate-400"> (no longer used)</span>}</p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3 [overflow-wrap:anywhere]">
                <span className={`rounded-full px-2 ring-1 ring-inset ${LEVEL[r.risk]}`}>{r.risk} risk</span>
                {r.data_shared && <span className="min-w-0">Data: {r.data_shared}</span>}
                <span>{r.dpa_signed_on ? `DPA ${r.dpa_signed_on}` : 'No DPA'}</span>
                {r.certificates && <span>{r.certificates}{r.cert_expires_on ? ` until ${r.cert_expires_on}` : ''}</span>}
                {r.review_due && <span>Review due {r.review_due}</span>}
              </p>
              <p className="flex flex-wrap gap-x-3"><Late on={r.no_dpa}>Shares data without a DPA</Late><Late on={r.cert_expired}>Certificate expired</Late><Late on={r.late}>Review late</Late></p>
            </>}
            {kind === 'risks' && <>
              <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.ref && <span className="text-slate-500">{r.ref} · </span>}{r.title}</p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3 items-center [overflow-wrap:anywhere]">
                <span className={`rounded-full px-2 ring-1 ring-inset ${LEVEL[r.inherent_level]}`}>Before {r.inherent}</span>
                <span className={`rounded-full px-2 ring-1 ring-inset ${LEVEL[r.residual_level]}`}>After controls {r.residual}</span>
                <span>{r.treatment}</span>{r.asset && <span>{r.asset}</span>}
                {r.accepted_by && <span>Accepted by {r.accepted_by} on {r.accepted_at?.slice(0, 10)}</span>}
                {r.status === 'closed' && <span>Closed</span>}
              </p>
              {r.controls && <p className="text-xs text-slate-600 [overflow-wrap:anywhere]">{r.controls}</p>}
              <Late on={r.late}>Review late</Late>
            </>}
            {kind === 'actions' && <>
              <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.title}</p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3 [overflow-wrap:anywhere]">
                <span>{SOURCES[r.source] || r.source}{r.source_ref ? ` ${r.source_ref}` : ''}</span>
                {r.due_on && <span>Due {r.due_on}</span>}
                <span className={r.status === 'open' ? 'text-amber-700' : 'text-emerald-700'}>{r.status === 'open' ? 'Open' : r.status === 'done' ? `Done by ${r.closed_by || '–'} on ${r.closed_at?.slice(0, 10)}` : 'Cancelled'}</span>
              </p>
              {r.evidence && <p className="text-xs text-slate-600 [overflow-wrap:anywhere]">{r.evidence}</p>}
              <Late on={r.late}>Late</Late>
            </>}
            {kind === 'reviews' && <>
              <p className="font-medium text-slate-900">{r.kind_label} <span className="text-slate-500 font-normal">· {r.held_on}</span></p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3 [overflow-wrap:anywhere]">
                {r.done_by && <span>By {r.done_by}</span>}{r.scope && <span>{r.scope}</span>}
                <span className={r.findings_open ? 'text-amber-700' : ''}>{r.findings_open} open finding{r.findings_open === 1 ? '' : 's'}</span>
              </p>
              {r.summary && <p className="text-xs text-slate-600 whitespace-pre-line [overflow-wrap:anywhere]">{r.summary}</p>}
            </>}
            {(kind === 'vendors' || kind === 'reviews') && <FileCell kind={kind} row={r} canEdit={canEdit} onDone={onDone} />}
          </div>
          {canEdit && <button type="button" className="btn-secondary text-xs" onClick={() => onEdit(r)} data-testid={`reg-edit-${kind}-${r.id}`}>Edit</button>}
        </li>
      ))}
    </ul>
  )
}

function ImportRisks({ onDone }) {
  const ref = useRef(null)
  const up = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file); return api.post('/api/security-controls/registers/risks/import', fd).then((r) => r.data) },
    onSuccess: (d) => { toast.success(`Added ${d.added}, changed ${d.changed}${d.errors.length ? `, ${d.errors.length} lines skipped` : ''}`); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not import the risks')),
  })
  return <>
    <input ref={ref} type="file" accept=".csv" className="hidden" onChange={(e) => { const x = e.target.files?.[0]; if (x) up.mutate(x); e.target.value = '' }} />
    <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => ref.current?.click()} disabled={up.isPending}>
      <Upload className="w-4 h-4" aria-hidden="true" />{up.isPending ? 'Importing…' : 'Import CSV'}</button>
  </>
}

export default function SecurityRegisters() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some((t) => t.key === params.get('tab')) ? params.get('tab') : 'vendors'
  const [editing, setEditing] = useState(null)       // null, 'new' or a row
  const q = useQuery({ queryKey: ['sec-register', tab], queryFn: () => api.get(`/api/security-controls/registers/${tab}`).then((r) => r.data) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['sec-register'] }); qc.invalidateQueries({ queryKey: ['security-controls'] }) }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex-1 min-w-[16rem]">
          <h1 className="text-2xl font-semibold text-slate-900">Security Registers</h1>
          <p className="text-sm text-slate-500">What an ISO 27001 or SOC 2 auditor asks for. Every change is in the audit log. <Link to="/security/controls" className="text-sky-700 hover:underline">Back to the controls</Link></p>
        </div>
      </div>
      <div role="tablist" aria-label="Registers" className="flex gap-1 overflow-x-auto whitespace-nowrap border-b border-slate-200">
        {TABS.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} data-testid={`reg-tab-${t.key}`}
            className={`shrink-0 px-3 py-2 text-sm -mb-px border-b-2 ${tab === t.key ? 'border-sky-600 text-sky-700 font-medium' : 'border-transparent text-slate-600 hover:text-slate-900'}`}
            onClick={() => { setEditing(null); setParams({ tab: t.key }, { replace: true }) }}>{t.label}</button>
        ))}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : <>
        {q.data.can_edit && !editing && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary inline-flex items-center gap-1.5" onClick={() => setEditing('new')} data-testid="reg-add">
              <Plus className="w-4 h-4" aria-hidden="true" />Add</button>
            {tab === 'risks' && <ImportRisks onDone={refresh} />}
          </div>
        )}
        {editing && <Editor key={editing === 'new' ? 'new' : editing.id} kind={tab} row={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh() }} />}
        <div className="card px-4">
          <Rows kind={tab} rows={q.data.rows} canEdit={q.data.can_edit} onEdit={setEditing} onDone={refresh} />
        </div>
      </>}
    </div>
  )
}
