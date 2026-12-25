import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileSignature, Plus, Search, Send, Loader2, Pencil, Save, X, Users, ArrowLeft } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { confirmDiscard, focusFirstError } from '../services/validate'
import { FieldError, errProps, fmtDay, personText, usePeople } from '../components/journeyCommon'
import { FormError, splitErrors } from '../components/expenseCommon'
import { Modal } from '../components/salaryCommon'
import { LegalNotes, STATUS, STATUS_ORDER, StatusBadge, fieldsIn, fieldLabel, signedText, useEsignMeta } from '../components/esignCommon'
import AgreementWizard from './AgreementWizard'
import AgreementRequest from './AgreementRequest'
import Tabs from '../components/Tabs'

/* Roadmap 28 R: Agreements (HR). Any document signed electronically: an NDA, a contract, a service agreement.
 *   /agreements           requests (filters, "New request", "Send to many") and templates
 *   /agreements/new       the wizard; /agreements/:id the wizard for a draft, else the request page */

const TABS = [['requests', 'Requests'], ['templates', 'Templates']]
// Phase 5: what the signer fills in before signing (services/esign.py SIGNER_KINDS)
const SIGNER_KINDS = [['text', 'Text'], ['long', 'Long Text'], ['yes_no', 'Yes / No'], ['date', 'Date']]
const askedKeys = (t) => new Set((t?.signer_fields || []).map((s) => s.key))
const CHIPS = [['', 'All'], ['open', 'Open'], ...STATUS_ORDER.map((s) => [s, STATUS[s][0]])]
const get = (url, params) => api.get(url, { params }).then((r) => r.data)
const th = 'text-start font-medium px-3 py-2 whitespace-nowrap'
const td = 'px-3 py-2 align-top'

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

/* ─────────────────────────────────────────────────────────────── requests */

function Requests({ params, setParam, onSendMany }) {
  const meta = useEsignMeta()
  const status = params.get('status') || ''
  const kind = params.get('kind') || ''
  const batch = params.get('batch') || ''
  const [text, setText] = useState(params.get('q') || '')
  const q = useDebounced(text.trim(), 300)
  const list = useQuery({
    queryKey: ['agreements', 'list', status, kind, q, batch],
    queryFn: () => get('/api/agreements', { status: status || undefined, kind: kind || undefined, q: q || undefined, batch: batch || undefined }),
    placeholderData: (prev) => prev,
  })
  const counts = list.data?.counts || {}
  const countOf = (k) => (k === '' ? Object.values(counts).reduce((a, b) => a + b, 0) : k === 'open' ? (counts.sent || 0) + (counts.partly_signed || 0) : counts[k] || 0)
  const items = list.data?.items || []
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Link to="/agreements/new" className="btn-primary min-h-11 sm:min-h-0" data-testid="ag-new"><Plus size={15} aria-hidden="true" /> New Request</Link>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onSendMany} data-testid="ag-send-many"><Users size={15} aria-hidden="true" /> Send to Many</button>
      </div>
      <div className="flex gap-1 overflow-x-auto whitespace-nowrap -mx-1 px-1" role="group" aria-label="Status">
        {CHIPS.map(([k, label]) => (
          <button key={k || 'all'} type="button" aria-pressed={status === k} onClick={() => setParam('status', k)} data-testid={`ag-chip-${k || 'all'}`}
            className={`shrink-0 rounded-full px-3 min-h-11 sm:min-h-0 sm:py-1 text-sm ${status === k ? 'bg-brand-600 text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'}`}>
            {label}{list.data && <span className="ms-1 text-xs opacity-90">{countOf(k)}</span>}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="ag-kind">Kind</label>
          <select id="ag-kind" className="input min-h-11 sm:min-h-0" value={kind} onChange={(e) => setParam('kind', e.target.value)} data-testid="ag-kind">
            <option value="">Any kind</option>
            {meta.kinds.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <div className="flex-1 min-w-[12rem]">
          <label className="label" htmlFor="ag-q">Search</label>
          <div className="relative">
            <Search size={15} className="absolute start-2.5 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input id="ag-q" type="search" className="input ps-8 min-h-11 sm:min-h-0" placeholder="Title or a signer's name" maxLength={60} value={text}
              onChange={(e) => setText(e.target.value)} data-testid="ag-search" />
          </div>
        </div>
        {batch && (
          <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 text-violet-800 px-3 py-1 text-sm" data-testid="ag-batch">
            Sent together: <span className="font-mono" dir="ltr">{batch}</span>
            <button type="button" className="p-1 rounded hover:bg-violet-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
              onClick={() => setParam('batch', '')} aria-label="Show every request"><X size={13} /></button>
          </span>
        )}
      </div>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the requests" testId="ag-list-error" />
      ) : !items.length ? (
        <div className="card">
          <EmptyState icon={FileSignature} testid="ag-empty" title={status || kind || q || batch ? 'No Requests Match' : 'No Requests Yet'}
            text="Send an NDA, a contract or a service agreement to sign, from a template or a PDF."
            action={<Link to="/agreements/new" className="btn-primary min-h-11 sm:min-h-0"><Plus size={15} aria-hidden="true" /> New Request</Link>} />
        </div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[52rem]" data-testid="ag-table">
            <thead className="table-head"><tr>
              {['Number', 'Title', 'Kind', 'Signers', 'Status', 'Dates'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((r) => (
                <tr key={r.id} data-testid={`ag-row-${r.id}`}>
                  <td className={`${td} font-mono text-xs whitespace-nowrap`} dir="ltr">{r.number}</td>
                  <td className={td}>
                    <Link to={`/agreements/${r.id}`} className="font-medium text-brand-700 hover:underline break-words" data-testid={`ag-open-${r.id}`}>{r.title}</Link>
                    <span className="block text-xs text-slate-500 break-words">{r.signers.filter((s) => s.role !== 'copy').map((s) => s.name).join(', ')}</span>
                  </td>
                  <td className={td}>{r.kind_label}</td>
                  <td className={`${td} whitespace-nowrap`}>{signedText(r)}</td>
                  <td className={td}><StatusBadge status={r.status} testid={`ag-status-${r.id}`} /></td>
                  <td className={`${td} text-xs text-slate-600 whitespace-nowrap`}>
                    {r.completed_at ? `Done ${fmtDay(r.completed_at)}` : r.sent_at ? `Sent ${fmtDay(r.sent_at)}` : `Made ${fmtDay(r.created_at)}`}
                    {r.expires_at && ['sent', 'partly_signed'].includes(r.status) && <span className="block">Until {fmtDay(r.expires_at)}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── templates */

function TemplateForm({ t, meta, onClose }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ name: t?.name || '', kind: t?.kind || 'nda', html: t?.html || '', is_active: t ? !!t.is_active : true })
  const [starter, setStarter] = useState('')
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  // Phase 5: { key: { on, label, kind, required } } for the placeholders the signer fills in
  const [signer, setSigner] = useState(() => Object.fromEntries((t?.signer_fields || []).map((s) => [s.key,
    { on: true, label: s.label || '', kind: s.kind || 'text', required: s.required !== false }])))
  const found = useMemo(() => fieldsIn(f.html), [f.html])
  const candidates = found.fields.filter((k) => !meta.auto_fields?.[k])
  const typed = meta.query?.data ? found.fields.filter((k) => !meta.auto_fields?.[k] && !signer[k]?.on) : []
  const signerFields = candidates.filter((k) => signer[k]?.on).map((k) => ({
    key: k, label: (signer[k].label || '').trim() || fieldLabel(meta, k), kind: signer[k].kind || 'text', required: !!signer[k].required }))
  const setSignerOf = (k, patch) => {
    setSigner((x) => ({ ...x, [k]: { on: false, label: '', kind: 'text', required: true, ...x[k], ...patch } }))
    setErrs((x) => ({ ...x, signer_fields: '' }))
    setFormErr('')
  }
  const set = (k) => (e) => { const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const load = useMutation({
    mutationFn: (key) => get(`/api/agreements/starters/${encodeURIComponent(key)}`),
    onSuccess: (d) => setF((x) => ({ ...x, html: d.html, name: x.name || d.name, kind: d.kind || x.kind })),
    onError: (e) => toast.error(errorText(e, 'Could not load the starter')),
  })
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name.trim(), kind: f.kind, html: f.html, signer_fields: signerFields, ...(t ? { is_active: f.is_active } : { starter: starter || null }) }
      return (t ? api.put(`/api/agreements/templates/${t.id}`, body) : api.post('/api/agreements/templates', body)).then((r) => r.data)
    },
    onSuccess: (d) => { toast.success(`${d.name} saved (version ${d.version})`); qc.invalidateQueries({ queryKey: ['agreement-templates'] }); onClose() },
    onError: (e) => { const x = splitErrors(e, ['name', 'kind', 'html', 'signer_fields'], 'Could not save the template'); setErrs(x.fields); setFormErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = {}
    if (f.name.trim().length < 2) local.name = 'Give the template a name'
    if (!f.html.trim()) local.html = 'The text of the document'
    if (Object.keys(local).length) { setErrs(local); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  const byKey = (list) => JSON.stringify([...(list || [])].sort((a, b) => a.key.localeCompare(b.key)))
  const dirty = f.name !== (t?.name || '') || f.html !== (t?.html || '') || f.kind !== (t?.kind || 'nda')
    || byKey(signerFields) !== byKey((t?.signer_fields || []).filter((s) => candidates.includes(s.key)))
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate aria-labelledby="tp-title" data-testid="tp-form">
      <div className="flex items-start justify-between gap-2">
        <h2 id="tp-title" className="section-title mb-0">{t ? `Edit ${t.name}` : 'New Template'}</h2>
        <button type="button" onClick={close} aria-label="Close the form" className="p-2 -me-2 -mt-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center"><X size={18} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor="tp-name">Name</label>
          <input id="tp-name" className="input min-h-11 sm:min-h-0" maxLength={150} value={f.name} onChange={set('name')} disabled={busy} {...errProps('tp-name', errs.name)} data-testid="tp-name" />
          <FieldError id="tp-name-error" text={errs.name} />
        </div>
        <div>
          <label className="label" htmlFor="tp-kind">Kind</label>
          <select id="tp-kind" className="input min-h-11 sm:min-h-0" value={f.kind} onChange={set('kind')} disabled={busy}>
            {meta.kinds.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="tp-starter">Start from a starter</label>
          <select id="tp-starter" className="input min-h-11 sm:min-h-0" value={starter} onChange={(e) => setStarter(e.target.value)} disabled={busy} data-testid="tp-starter">
            <option value="">Choose…</option>
            {meta.starters.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
          </select>
        </div>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={!starter || load.isPending || busy} onClick={() => load.mutate(starter)} data-testid="tp-load-starter"
          aria-describedby="tp-starter-hint">
          {load.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Use Its Text
        </button>
        <p id="tp-starter-hint" className="text-xs text-slate-500 basis-full">Replaces the text below. Starter templates are a starting point: have your lawyer review them.</p>
      </div>
      <div>
        <label className="label label-req" htmlFor="tp-html">Text (HTML)</label>
        <textarea id="tp-html" rows={14} className="input font-mono text-xs" dir="ltr" maxLength={200000} value={f.html} onChange={set('html')} disabled={busy}
          aria-describedby={`tp-html-hint${errs.html ? ' tp-html-error' : ''}`} aria-invalid={errs.html ? true : undefined} data-testid="tp-html" />
        <p id="tp-html-hint" className="text-xs text-slate-500 mt-1">Fields as <code dir="ltr">{'{{field}}'}</code> (e.g. <code dir="ltr">{'{{name}}'}</code>, <code dir="ltr">{'{{fee}}'}</code>); where signer 1, 2 … signs as <code dir="ltr">{'{{signature:1}}'}</code>. No scripts.</p>
        <FieldError id="tp-html-error" text={errs.html} />
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm" data-testid="tp-found">
        <div>
          <dt className="text-xs text-slate-500">Fields found</dt>
          <dd className="flex flex-wrap gap-1 mt-0.5">
            {found.fields.length ? found.fields.map((k) => {
              const bySigner = !meta.auto_fields[k] && signer[k]?.on
              return (
                <span key={k} className={`px-1.5 py-0.5 rounded text-xs ${meta.auto_fields[k] ? 'bg-emerald-50 text-emerald-800' : bySigner ? 'bg-sky-50 text-sky-800' : 'bg-amber-50 text-amber-900'}`}
                  title={meta.auto_fields[k] ? 'Filled automatically' : bySigner ? 'Filled by the signer' : 'Typed in for each request'}>
                  {fieldLabel(meta, k)}{meta.auto_fields[k] ? ' (auto)' : bySigner ? ' (signer)' : ''}
                </span>
              )
            }) : <span className="text-slate-500">None</span>}
          </dd>
          {typed.length > 0 && (
            <p className="text-xs text-amber-900 mt-1" data-testid="tp-typed-note">
              Typed in for each request: {typed.map((k) => `{{${k}}}`).join(', ')}. Check the spelling if one should come from the person's record.
            </p>
          )}
        </div>
        <div>
          <dt className="text-xs text-slate-500">Signature spots</dt>
          <dd className="mt-0.5">{found.spots.length ? found.spots.map((n) => `Signer ${n}`).join(', ') : 'None: the signatures go on the record page only'}</dd>
        </div>
      </dl>
      {candidates.length > 0 && (
        <fieldset className="space-y-2" aria-describedby="tp-signer-hint" data-testid="tp-signer-fields">
          <legend className="text-sm font-semibold text-slate-900">Filled by the Signer</legend>
          <p id="tp-signer-hint" className="text-xs text-slate-500">
            The signer fills these in before signing, e.g. a related-party disclosure. A joiner's form can only use fields from the person's record or filled by the signer.
          </p>
          <ul className="space-y-2">
            {candidates.map((k) => {
              const s = signer[k] || { on: false, label: '', kind: 'text', required: true }
              const id = (x) => `tp-signer-${x}-${k}`
              return (
                <li key={k} className="rounded-lg border border-slate-200 px-3 py-2 space-y-2" data-testid={`tp-signer-row-${k}`}>
                  <label className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm min-h-11 sm:min-h-0 cursor-pointer">
                    <input type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={s.on} disabled={busy}
                      onChange={(e) => setSignerOf(k, { on: e.target.checked })} data-testid={id('on')} />
                    <span className="font-medium text-slate-900">{fieldLabel(meta, k)}</span>
                    <code className="text-xs text-slate-500" dir="ltr">{`{{${k}}}`}</code>
                    <span className="text-slate-600">· Filled by the Signer</span>
                  </label>
                  {s.on && (
                    <div className="grid grid-cols-1 sm:grid-cols-[1fr_10rem_auto] gap-2 sm:items-end sm:ps-6">
                      <div className="min-w-0">
                        <label className="label" htmlFor={id('label')}>Label</label>
                        <input id={id('label')} className="input min-h-11 sm:min-h-0" maxLength={120} value={s.label} placeholder={fieldLabel(meta, k)} disabled={busy}
                          onChange={(e) => setSignerOf(k, { label: e.target.value })} data-testid={id('label')} />
                      </div>
                      <div>
                        <label className="label" htmlFor={id('kind')}>Kind</label>
                        <select id={id('kind')} className="input min-h-11 sm:min-h-0" value={s.kind} disabled={busy}
                          onChange={(e) => setSignerOf(k, { kind: e.target.value })} data-testid={id('kind')}>
                          {SIGNER_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                        </select>
                      </div>
                      <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-10 cursor-pointer" htmlFor={id('required')}>
                        <input id={id('required')} type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={s.required} disabled={busy}
                          onChange={(e) => setSignerOf(k, { required: e.target.checked })} data-testid={id('required')} /> Required
                      </label>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
          <FieldError id="tp-signer-error" text={errs.signer_fields} />
        </fieldset>
      )}
      {t && (
        <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0" htmlFor="tp-active">
          <input id="tp-active" type="checkbox" checked={f.is_active} onChange={set('is_active')} disabled={busy} /> Active (can be chosen for new requests)
        </label>
      )}
      <FormError text={formErr} testid="tp-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="tp-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function Templates() {
  const meta = useEsignMeta()
  const [editing, setEditing] = useState(null)        // null | {} | a template
  const list = useQuery({ queryKey: ['agreement-templates'], queryFn: () => get('/api/agreements/templates') })
  return (
    <div className="space-y-4">
      <LegalNotes notes={meta.legal_notes} />
      {editing ? <TemplateForm key={editing.id || 'new'} t={editing.id ? editing : null} meta={meta} onClose={() => setEditing(null)} /> : (
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing({})} data-testid="tp-new"><Plus size={15} aria-hidden="true" /> New Template</button>
      )}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the templates" testId="tp-list-error" />
      ) : !list.data.length ? (
        <div className="card"><EmptyState compact icon={FileSignature} testid="tp-empty" title="No Templates Yet" text="Make one from a starter (NDA, contract, service agreement …) or write your own." /></div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="tp-list">
          {list.data.map((t) => (
            <li key={t.id} className={`flex flex-wrap items-center gap-3 px-4 py-3 ${t.is_active ? '' : 'is-off'}`} data-testid={`tp-${t.id}`}>
              <div className="min-w-0 me-auto">
                <p className="font-medium text-slate-900 break-words">{t.name}</p>
                <p className="text-xs text-slate-500">
                  {meta.kinds.find(([k]) => k === t.kind)?.[1] || t.kind} · version {t.version}{t.is_active ? '' : ' · not active'}
                  {t.fields.length ? ` · fields: ${t.fields.map((k) => fieldLabel(meta, k)).join(', ')}` : ''}
                  {t.signer_fields?.length ? ` · filled by the signer: ${t.signer_fields.map((s) => s.label || fieldLabel(meta, s.key)).join(', ')}` : ''}
                  {t.spots.length ? ` · signature spots: ${t.spots.join(', ')}` : ''}
                </p>
              </div>
              <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => setEditing(t)} aria-label={`Edit ${t.name}`} data-testid={`tp-edit-${t.id}`}>
                <Pencil size={13} aria-hidden="true" /> Edit
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── send to many */

function SendMany({ onClose }) {
  const meta = useEsignMeta()
  const people = usePeople(true)
  const templates = useQuery({ queryKey: ['agreement-templates', 'active'], queryFn: () => get('/api/agreements/templates', { active: true }) })
  const sites = useQuery({ queryKey: ['locations'], queryFn: () => get('/api/locations'), staleTime: 300_000 })
  const [src, setSrc] = useState('')                  // 's:<starter>' | 't:<id>'
  const [title, setTitle] = useState('')
  const [fields, setFields] = useState({})
  const [mode, setMode] = useState('people')
  const [chosen, setChosen] = useState([])
  const [filter, setFilter] = useState('')
  const [department, setDepartment] = useState('')
  const [site, setSite] = useState('')
  const [company, setCompany] = useState('')
  const [days, setDays] = useState('14')
  const [message, setMessage] = useState('')
  const [errs, setErrs] = useState({})
  const [result, setResult] = useState(null)
  const list = people.data || []
  const departments = useMemo(() => [...new Set(list.map((p) => p.department).filter(Boolean))].sort(), [list])
  const siteList = Array.isArray(sites.data) ? sites.data : sites.data?.locations || []
  const picked = src.startsWith('s:') ? meta.starters.find((s) => s.key === src.slice(2)) : (templates.data || []).find((t) => `t:${t.id}` === src)
  const asked = askedKeys(picked)                       // Phase 5: the signer fills these, not HR
  const typed = (picked?.fields || []).filter((k) => !meta.auto_fields[k] && !asked.has(k))
  const spots = picked?.spots || []
  const shown = list.filter((p) => !filter.trim() || `${p.name} ${p.employee_code || ''} ${p.department || ''}`.toLowerCase().includes(filter.trim().toLowerCase()))

  const send = useMutation({
    mutationFn: () => api.post('/api/agreements/send-many', {
      ...(src.startsWith('s:') ? { starter: src.slice(2) } : { template_id: Number(src.slice(2)) }),
      title: title.trim() || null, kind: picked?.kind || null,
      fields: Object.fromEntries(Object.entries(fields).filter(([, v]) => String(v).trim())),
      ...(mode === 'people' ? { employee_ids: chosen.map(Number) } : mode === 'department' ? { department } : { location_id: Number(site) }),
      company_signer_id: company ? Number(company) : null, expires_in_days: Number(days) || 14, message: message.trim() || null,
    }).then((r) => r.data),
    onSuccess: (d) => { setResult(d); if (d.sent) toast.success(`${d.sent} sent`) },
    onError: (e) => {
      const x = splitErrors(e, [], 'Could not send')
      setErrs({ form: x.text })
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    if (!src) x.src = 'Choose the document'
    for (const k of typed) if (!String(fields[k] || '').trim()) x[`f_${k}`] = `Fill in ${fieldLabel(meta, k).toLowerCase()}`
    if (mode === 'people' && !chosen.length) x.people = 'Choose at least one person'
    if (mode === 'people' && chosen.length > meta.max_many) x.people = `Up to ${meta.max_many} people at a time`
    if (mode === 'department' && !department) x.department = 'Choose the department'
    if (mode === 'site' && !site) x.site = 'Choose the site'
    if (spots.includes(2) && !company) x.company = 'The document has a signature spot for signer 2 (the company): choose who signs for it'
    if (!(Number(days) >= 1 && Number(days) <= 90)) x.days = '1 to 90 days'
    setErrs(x)
    if (Object.keys(x).length) { focusFirstError(); return }
    send.mutate()
  }
  const busy = send.isPending
  const sel = 'input min-h-11 sm:min-h-0'
  const dirty = !!(src || title.trim() || chosen.length || department || site || company || message.trim() || days !== '14' || Object.values(fields).some((v) => String(v).trim()))
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  if (result) {
    return (
      <Modal title="Sent to Many" titleId="sm-title" onClose={onClose} testid="ag-many">
        <div className="space-y-3" role="status" data-testid="sm-result">
          <p className="text-sm"><b data-testid="sm-sent">{result.sent}</b> {result.sent === 1 ? 'request was' : 'requests were'} sent, each person their own.</p>
          {result.failed?.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" data-testid="sm-failed">
              <p className="font-medium">Not Sent ({result.failed.length})</p>
              <ul className="list-disc ps-5 text-xs [overflow-wrap:anywhere]">{result.failed.map((f) => <li key={`${f.employee_id}-${f.name}`}>{f.name}: {f.error}</li>)}</ul>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <Link to={`/agreements?batch=${encodeURIComponent(result.batch)}`} className="btn-primary min-h-11 sm:min-h-0" onClick={onClose} data-testid="sm-open-batch">Show These Requests</Link>
          </div>
        </div>
      </Modal>
    )
  }
  return (
    <Modal title="Send to Many" titleId="sm-title" onClose={close} wide testid="ag-many">
      <form className="space-y-4" onSubmit={submit} noValidate>
        <p className="text-sm text-slate-600">One template to many employees: each gets their own request with their own name and details filled in.</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="label label-req" htmlFor="sm-src">Document</label>
            <select id="sm-src" className={sel} value={src} onChange={(e) => { setSrc(e.target.value); setFields({}); setErrs({}) }} disabled={busy} {...errProps('sm-src', errs.src)} data-testid="sm-src">
              <option value="">Choose…</option>
              {(templates.data || []).length > 0 && <optgroup label="Saved templates">{templates.data.map((t) => <option key={t.id} value={`t:${t.id}`}>{t.name}</option>)}</optgroup>}
              <optgroup label="Starter templates (have your lawyer review them)">{meta.starters.map((s) => <option key={s.key} value={`s:${s.key}`}>{s.name}</option>)}</optgroup>
            </select>
            <FieldError id="sm-src-error" text={errs.src} />
          </div>
          <div>
            <label className="label" htmlFor="sm-title-in">Title<span className="font-normal text-slate-400"> (each person's name is added)</span></label>
            <input id="sm-title-in" className={sel} maxLength={200} value={title} placeholder={picked?.name || ''} onChange={(e) => setTitle(e.target.value)} disabled={busy} data-testid="sm-title" />
          </div>
          {typed.map((k) => (
            <div key={k}>
              <label className="label label-req" htmlFor={`sm-f-${k}`}>{fieldLabel(meta, k)}</label>
              <input id={`sm-f-${k}`} className={sel} maxLength={2000} value={fields[k] || ''} onChange={(e) => setFields((x) => ({ ...x, [k]: e.target.value }))} disabled={busy}
                {...errProps(`sm-f-${k}`, errs[`f_${k}`])} data-testid={`sm-f-${k}`} />
              <FieldError id={`sm-f-${k}-error`} text={errs[`f_${k}`]} />
            </div>
          ))}
        </div>
        <fieldset className="space-y-2">
          <legend className="label">Who</legend>
          <div className="flex flex-wrap gap-3 text-sm">
            {[['people', 'Chosen people'], ['department', 'A department'], ['site', 'A site']].map(([k, l]) => (
              <label key={k} className="inline-flex items-center gap-1.5 min-h-11 sm:min-h-0"><input type="radio" name="sm-mode" checked={mode === k} onChange={() => setMode(k)} disabled={busy} /> {l}</label>
            ))}
          </div>
          {mode === 'people' && (
            <div className="space-y-2">
              <label className="sr-only" htmlFor="sm-filter">Find people</label>
              <input id="sm-filter" type="search" className={sel} placeholder="Find by name, code or department" value={filter} onChange={(e) => setFilter(e.target.value)} />
              <div className="relative max-h-56 overflow-auto rounded-lg border border-slate-200 divide-y divide-slate-100" role="group" aria-label="People" {...errProps('sm-people', errs.people)} data-testid="sm-people">
                {people.isLoading ? <p className="p-3 text-sm text-slate-500">Loading people…</p> : shown.map((p) => (
                  <label key={p.id} className="flex items-center gap-2 px-3 py-2 text-sm min-h-11 sm:min-h-0">
                    <input type="checkbox" checked={chosen.includes(String(p.id))} disabled={busy} data-testid={`sm-person-${p.id}`}
                      onChange={(e) => setChosen((c) => (e.target.checked ? [...c, String(p.id)] : c.filter((x) => x !== String(p.id))))} />
                    <span className="min-w-0 break-words">{personText(p)}{p.department ? <span className="text-xs text-slate-500"> · {p.department}</span> : null}</span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-slate-500">{chosen.length} chosen</p>
              <FieldError id="sm-people-error" text={errs.people} />
            </div>
          )}
          {mode === 'department' && (
            <div className="max-w-sm">
              <label className="label" htmlFor="sm-dept">Department</label>
              <select id="sm-dept" className={sel} value={department} onChange={(e) => setDepartment(e.target.value)} disabled={busy} {...errProps('sm-dept', errs.department)}>
                <option value="">Choose…</option>
                {departments.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
              <FieldError id="sm-dept-error" text={errs.department} />
            </div>
          )}
          {mode === 'site' && (
            <div className="max-w-sm">
              <label className="label" htmlFor="sm-site">Site</label>
              <select id="sm-site" className={sel} value={site} onChange={(e) => setSite(e.target.value)} disabled={busy} {...errProps('sm-site', errs.site)}>
                <option value="">Choose…</option>
                {siteList.map((l) => <option key={l.id} value={String(l.id)}>{l.name}</option>)}
              </select>
              <FieldError id="sm-site-error" text={errs.site} />
            </div>
          )}
        </fieldset>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="sm:col-span-2">
            <label className="label" htmlFor="sm-company">Signs for the company<span className="font-normal text-slate-400"> (optional)</span></label>
            <select id="sm-company" className={sel} value={company} onChange={(e) => setCompany(e.target.value)} disabled={busy} {...errProps('sm-company', errs.company)} data-testid="sm-company">
              <option value="">Nobody: the employee only</option>
              {list.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}{p.designation ? ` · ${p.designation}` : ''}</option>)}
            </select>
            <FieldError id="sm-company-error" text={errs.company} />
          </div>
          <div>
            <label className="label label-req" htmlFor="sm-days">Days to sign</label>
            <input id="sm-days" type="number" min={1} max={90} step={1} inputMode="numeric" dir="ltr" className={sel} value={days} onChange={(e) => setDays(e.target.value)} disabled={busy} {...errProps('sm-days', errs.days)} />
            <FieldError id="sm-days-error" text={errs.days} />
          </div>
          <div className="sm:col-span-3">
            <label className="label" htmlFor="sm-message">Message<span className="font-normal text-slate-400"> (optional)</span></label>
            <textarea id="sm-message" rows={2} className="input" maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} disabled={busy} />
          </div>
        </div>
        <FormError text={errs.form} testid="sm-error" />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="sm-send">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy ? 'Sending…' : 'Send'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── pages */

export default function Agreements() {
  const [params, setParams] = useSearchParams()
  const [many, setMany] = useState(false)
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'requests'
  const setParam = (k, v) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v); else next.delete(k)
    setParams(next, { replace: true })
  }
  const go = (k) => setParams(k === 'requests' ? {} : { tab: k }, { replace: true })
  return (
    <div className="space-y-4 max-w-7xl" data-testid="agreements-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><FileSignature size={20} className="text-brand-600" aria-hidden="true" /> Agreements</h1>
        <p className="text-sm text-slate-600">Get any document signed electronically: an NDA, a contract, a service agreement. Employees sign in the app; anyone else by a link and a code.</p>
      </div>
      <Tabs label="Agreements" idBase="ag" value={tab} onChange={go}
        tabs={TABS.map(([k, label]) => ({ id: k, label, testid: `ag-tab-${k}` }))} />
      <div id={`ag-panel-${tab}`} role="tabpanel" aria-labelledby={`ag-tab-${tab}`}>
        {tab === 'requests' ? <Requests params={params} setParam={setParam} onSendMany={() => setMany(true)} /> : <Templates />}
      </div>
      {many && <SendMany onClose={() => setMany(false)} />}
    </div>
  )
}

// /agreements/:id: the wizard for a draft, else the request page
export function AgreementPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['agreement', String(id)], queryFn: () => get(`/api/agreements/${id}`) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !q.data) {
    return (
      <div className="space-y-4">
        <button type="button" onClick={() => navigate('/agreements')} className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
          <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Agreements
        </button>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this request" testId="ag-load-error" />
      </div>
    )
  }
  return q.data.status === 'draft' ? <AgreementWizard key={q.data.id} initial={q.data} /> : <AgreementRequest r={q.data} />
}
