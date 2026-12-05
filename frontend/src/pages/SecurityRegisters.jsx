import { useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Download, Paperclip, Plus, Upload } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText } from '../services/errors'
import { saveBlob } from './SecurityControls'

/* Roadmap 35 B5: /security/registers. Vendors, risks, corrective actions and audits / reviews, the evidence an
 * ISO 27001 or SOC 2 auditor asks for. Group HR edits; the auditor HR role reads. */

const TABS = [
  { key: 'vendors', label: 'Vendors' },
  { key: 'risks', label: 'Risks' },
  { key: 'actions', label: 'Actions' },
  { key: 'reviews', label: 'Audits and reviews' },
]
const REVIEW_KINDS = { internal_audit: 'Internal audit', management_review: 'Management review', pen_test: 'Penetration test', scan: 'Security scan', tabletop: 'Incident exercise' }
const SOURCES = { audit: 'Audit', incident: 'Incident', review: 'Review', scan: 'Scan', risk: 'Risk', other: 'Other' }
const LEVEL = { high: 'bg-red-50 text-red-700 ring-red-200', medium: 'bg-amber-50 text-amber-800 ring-amber-200', low: 'bg-emerald-50 text-emerald-700 ring-emerald-200' }

const FIELDS = {
  vendors: [
    { k: 'name', label: 'Vendor', req: true }, { k: 'service', label: 'What they do for you', req: true },
    { k: 'data_shared', label: 'Data they get' }, { k: 'risk', label: 'Risk', type: 'select', opts: { low: 'Low', medium: 'Medium', high: 'High' }, def: 'medium' },
    { k: 'dpa_signed_on', label: 'Data processing agreement signed', type: 'date' }, { k: 'certificates', label: 'Their certificates (ISO 27001, SOC 2...)' },
    { k: 'cert_expires_on', label: 'Certificate valid until', type: 'date' }, { k: 'last_reviewed_on', label: 'Last reviewed', type: 'date' },
    { k: 'review_due', label: 'Review due', type: 'date' }, { k: 'notes', label: 'Notes', type: 'area' },
  ],
  risks: [
    { k: 'ref', label: 'Ref' }, { k: 'title', label: 'Risk', req: true }, { k: 'asset', label: 'Asset' },
    { k: 'likelihood', label: 'Likelihood (1-5)', type: 'num', def: 3 }, { k: 'impact', label: 'Impact (1-5)', type: 'num', def: 3 },
    { k: 'treatment', label: 'Treatment', type: 'select', opts: { reduce: 'Reduce', accept: 'Accept', transfer: 'Transfer', avoid: 'Avoid' }, def: 'reduce' },
    { k: 'residual_likelihood', label: 'Likelihood after controls', type: 'num' }, { k: 'residual_impact', label: 'Impact after controls', type: 'num' },
    { k: 'review_due', label: 'Review due', type: 'date' }, { k: 'status', label: 'Status', type: 'select', opts: { open: 'Open', closed: 'Closed' }, def: 'open' },
    { k: 'controls', label: 'Controls', type: 'area' }, { k: 'description', label: 'Notes', type: 'area' },
  ],
  actions: [
    { k: 'title', label: 'What must be done', req: true }, { k: 'source', label: 'From', type: 'select', opts: SOURCES, def: 'audit' },
    { k: 'source_ref', label: 'Reference (finding no., incident...)' }, { k: 'due_on', label: 'Due', type: 'date' },
    { k: 'status', label: 'Status', type: 'select', opts: { open: 'Open', done: 'Done', cancelled: 'Cancelled' }, def: 'open' },
    { k: 'evidence', label: 'How it was done (needed to close)', type: 'area' },
  ],
  reviews: [
    { k: 'kind', label: 'Kind', type: 'select', opts: REVIEW_KINDS, def: 'internal_audit' }, { k: 'held_on', label: 'Held on', type: 'date', req: true },
    { k: 'done_by', label: 'Done by' }, { k: 'scope', label: 'Scope' }, { k: 'findings_open', label: 'Findings still open', type: 'num', def: 0 },
    { k: 'summary', label: 'Summary', type: 'area' },
  ],
}

function blank(kind) {
  return Object.fromEntries(FIELDS[kind].map((f) => [f.k, f.def ?? '']))
}

function Editor({ kind, row, onClose, onSaved }) {
  const [f, setF] = useState(() => (row ? Object.fromEntries(FIELDS[kind].map((x) => [x.k, row[x.k] ?? ''])) : blank(kind)))
  const [accept, setAccept] = useState(false)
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
    onError: (e) => toast.error(errorText(e)),
  })
  return (
    <form className="card p-4 space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }} data-testid={`reg-form-${kind}`}>
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS[kind].map((x) => {
          const id = `reg-${kind}-${x.k}`
          const set = (v) => setF({ ...f, [x.k]: v })
          return (
            <div key={x.k} className={x.type === 'area' ? 'sm:col-span-2' : ''}>
              <label className="label" htmlFor={id}>{x.label}{x.req ? ' *' : ''}</label>
              {x.type === 'select' ? (
                <select id={id} className="input" value={f[x.k]} onChange={(e) => set(e.target.value)}>
                  {Object.entries(x.opts).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              ) : x.type === 'area' ? (
                <textarea id={id} className="input" rows={3} value={f[x.k]} onChange={(e) => set(e.target.value)} />
              ) : (
                <input id={id} className="input" required={x.req} type={x.type === 'date' ? 'date' : x.type === 'num' ? 'number' : 'text'}
                  min={x.type === 'num' ? (x.k === 'findings_open' ? 0 : 1) : undefined} max={x.type === 'num' && x.k !== 'findings_open' ? 5 : undefined}
                  value={f[x.k] ?? ''} onChange={(e) => set(e.target.value)} />
              )}
            </div>
          )
        })}
      </div>
      {kind === 'risks' && (
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
          Management accepts the risk that is left (your name and the time are kept)
        </label>
      )}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={save.isPending} data-testid="reg-save">Save</button>
        <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
      </div>
    </form>
  )
}

function FileCell({ kind, row, canEdit, onDone }) {
  const ref = useRef(null)
  const up = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file); return api.post(`/api/security-controls/registers/${kind}/${row.id}/file`, fd) },
    onSuccess: () => { toast.success('File added'); onDone() },
    onError: (e) => toast.error(errorText(e)),
  })
  return (
    <span className="inline-flex items-center gap-2">
      {row.file && <button type="button" className="text-sky-700 hover:underline text-xs inline-flex items-center gap-1"
        onClick={() => saveBlob(`/api/security-controls/registers/${kind}/${row.id}/file`, row.file)}><Download className="w-3.5 h-3.5" aria-hidden="true" />{row.file}</button>}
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
  if (!rows.length) return <p className="py-6 text-center text-slate-500">Nothing here yet.</p>
  return (
    <ul className="divide-y divide-slate-100" data-testid={`reg-list-${kind}`}>
      {rows.map((r) => (
        <li key={r.id} className="py-3 flex flex-wrap items-start gap-3" data-testid={`reg-row-${kind}-${r.id}`}>
          <div className="min-w-0 flex-1 space-y-0.5">
            {kind === 'vendors' && <>
              <p className="font-medium text-slate-900">{r.name} <span className="text-slate-500 font-normal">· {r.service}</span>{!r.is_active && <span className="text-xs text-slate-400"> (no longer used)</span>}</p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3">
                <span className={`rounded-full px-2 ring-1 ring-inset ${LEVEL[r.risk]}`}>{r.risk} risk</span>
                {r.data_shared && <span>Data: {r.data_shared}</span>}
                <span>{r.dpa_signed_on ? `DPA ${r.dpa_signed_on}` : 'No DPA'}</span>
                {r.certificates && <span>{r.certificates}{r.cert_expires_on ? ` until ${r.cert_expires_on}` : ''}</span>}
                {r.review_due && <span>Review due {r.review_due}</span>}
              </p>
              <p className="flex gap-3"><Late on={r.no_dpa}>Shares data without a DPA</Late><Late on={r.cert_expired}>Certificate expired</Late><Late on={r.late}>Review late</Late></p>
            </>}
            {kind === 'risks' && <>
              <p className="font-medium text-slate-900">{r.ref && <span className="text-slate-500">{r.ref} · </span>}{r.title}</p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3 items-center">
                <span className={`rounded-full px-2 ring-1 ring-inset ${LEVEL[r.inherent_level]}`}>Before {r.inherent}</span>
                <span className={`rounded-full px-2 ring-1 ring-inset ${LEVEL[r.residual_level]}`}>After controls {r.residual}</span>
                <span>{r.treatment}</span>{r.asset && <span>{r.asset}</span>}
                {r.accepted_by && <span>Accepted by {r.accepted_by} on {r.accepted_at?.slice(0, 10)}</span>}
                {r.status === 'closed' && <span>Closed</span>}
              </p>
              {r.controls && <p className="text-xs text-slate-600 break-words">{r.controls}</p>}
              <Late on={r.late}>Review late</Late>
            </>}
            {kind === 'actions' && <>
              <p className="font-medium text-slate-900">{r.title}</p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3">
                <span>{SOURCES[r.source] || r.source}{r.source_ref ? ` ${r.source_ref}` : ''}</span>
                {r.due_on && <span>Due {r.due_on}</span>}
                <span className={r.status === 'open' ? 'text-amber-700' : 'text-emerald-700'}>{r.status === 'open' ? 'Open' : r.status === 'done' ? `Done by ${r.closed_by || '–'} on ${r.closed_at?.slice(0, 10)}` : 'Cancelled'}</span>
              </p>
              {r.evidence && <p className="text-xs text-slate-600 break-words">{r.evidence}</p>}
              <Late on={r.late}>Late</Late>
            </>}
            {kind === 'reviews' && <>
              <p className="font-medium text-slate-900">{r.kind_label} <span className="text-slate-500 font-normal">· {r.held_on}</span></p>
              <p className="text-xs text-slate-500 flex flex-wrap gap-x-3">
                {r.done_by && <span>By {r.done_by}</span>}{r.scope && <span>{r.scope}</span>}
                <span className={r.findings_open ? 'text-amber-700' : ''}>{r.findings_open} open finding{r.findings_open === 1 ? '' : 's'}</span>
              </p>
              {r.summary && <p className="text-xs text-slate-600 whitespace-pre-line break-words">{r.summary}</p>}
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
    onError: (e) => toast.error(errorText(e)),
  })
  return <>
    <input ref={ref} type="file" accept=".csv" className="hidden" onChange={(e) => { const x = e.target.files?.[0]; if (x) up.mutate(x); e.target.value = '' }} />
    <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => ref.current?.click()} disabled={up.isPending}>
      <Upload className="w-4 h-4" aria-hidden="true" />Import CSV</button>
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
          <h1 className="text-2xl font-semibold text-slate-900">Security registers</h1>
          <p className="text-sm text-slate-500">What an ISO 27001 or SOC 2 auditor asks for. Every change is in the audit log. <Link to="/security/controls" className="text-sky-700 hover:underline">Back to the controls</Link></p>
        </div>
      </div>
      <div role="tablist" aria-label="Registers" className="flex flex-wrap gap-1 border-b border-slate-200">
        {TABS.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} data-testid={`reg-tab-${t.key}`}
            className={`px-3 py-2 text-sm -mb-px border-b-2 ${tab === t.key ? 'border-sky-600 text-sky-700 font-medium' : 'border-transparent text-slate-600 hover:text-slate-900'}`}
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
