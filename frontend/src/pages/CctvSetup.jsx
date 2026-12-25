import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cctv, Plus, Pencil, Trash2, KeyRound, Copy, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { ConfirmDialog, Field } from '../components/hiringCommon'
import { usePick, useDebounced } from '../components/EmployeePick'

/* Roadmap 68: HR's CCTV setup (English, HR). /cctv/setup
 *   zones (cash counters, vaults) with their purpose, hours and picture keeping; cameras as the detection service
 *   names them; rules per zone and event type; detection sources (the secret shown once); CCTV staff per site.
 *   HR sets things up here and never sees the alerts or pictures (those are for CCTV staff only). */

const KIND_LABEL = { cash_counter: 'Cash Counter', vault: 'Vault', cash_room: 'Cash Room', other: 'Other' }
const SEV_LABEL = { low: 'Low', medium: 'Medium', high: 'High', critical: 'Critical' }
const WHEN_LABEL = { always: 'Always', in_hours: 'In Opening Hours', out_of_hours: 'Outside Opening Hours' }
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const STATE = { online: 'Online', offline: 'Offline', error: 'Error' }
const TABS = [['zones', 'Zones'], ['cameras', 'Cameras'], ['rules', 'Rules'], ['sources', 'Detection Sources'], ['staff', 'CCTV Staff']]

function useSave(path, onDone) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }) => (id ? api.put(`${path}/${id}`, body) : api.post(path, body)).then((r) => r.data),
    onSuccess: (data) => { qc.invalidateQueries({ queryKey: ['cctv-setup'] }); onDone(data) },
  })
}

/* one form dialog for every kind; `fields`: [key, label, kind, options?, rules?] */
function FormModal({ title, path, row, fields, blank, onClose, onSaved, testid }) {
  const [f, setF] = useState(() => ({ ...blank, ...(row || {}) }))
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const save = useSave(path, (data) => { toast.success('Saved'); onSaved?.(data); onClose() })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const rules = Object.fromEntries(fields.filter(([, , , , r]) => r).map(([k, label, , , r]) => [k, { label, ...r }]))
    const errs = checkForm(f, rules)
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const body = {}
    for (const [k, , kind] of fields) {
      if (kind === 'readonly') continue
      const v = f[k]
      body[k] = kind === 'number' ? (v === '' || v == null ? null : Number(v)) : kind === 'select-id' ? (v ? Number(v) : null)
        : kind === 'list' ? String(v || '').split(',').map((x) => x.trim()).filter(Boolean) : v
    }
    save.mutate({ id: row?.id, body }, {
      onError: (err) => { const fe = fieldErrors(err); setErrors(fe); setFormErr(Object.keys(fe).length ? '' : errorText(err, 'Could not save it')); focusFirstError() },
    })
  }
  return (
    <Modal title={title} titleId={`${testid}-title`} onClose={onClose} testid={testid}>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {fields.map(([k, label, kind, options, r]) => {
            const id = `${testid}-${k}`
            const common = { id, ...invalidProps(id, errors[k]), 'data-testid': id }
            if (kind === 'readonly') return null
            if (kind === 'bool') {
              return <label key={k} className="flex items-center gap-2 text-sm sm:col-span-2 min-h-11 sm:min-h-0"><input type="checkbox" checked={!!f[k]} onChange={(e) => set(k, e.target.checked)} data-testid={id} /> {label}</label>
            }
            if (kind === 'hours') {
              const h = f[k] || {}
              const on = !!h.start
              return (
                <fieldset key={k} className="sm:col-span-2 rounded-lg border border-slate-200 p-3 space-y-2">
                  <legend className="text-sm font-medium text-slate-800 px-1">{label}</legend>
                  <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={on} onChange={(e) => set(k, e.target.checked ? { start: '09:00', end: '18:00', days: [0, 1, 2, 3, 4, 5] } : null)} data-testid={`${id}-on`} /> Set opening hours</label>
                  {on && (
                    <div className="flex flex-wrap items-end gap-3">
                      <div><label htmlFor={`${id}-start`} className="label">Opens</label><input id={`${id}-start`} type="time" className="input" value={h.start} onChange={(e) => set(k, { ...h, start: e.target.value })} /></div>
                      <div><label htmlFor={`${id}-end`} className="label">Closes</label><input id={`${id}-end`} type="time" className="input" value={h.end} onChange={(e) => set(k, { ...h, end: e.target.value })} /></div>
                      <div className="flex flex-wrap gap-2" role="group" aria-label="Days">
                        {DAYS.map((d, i) => (
                          <label key={d} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={(h.days || []).includes(i)}
                            onChange={(e) => set(k, { ...h, days: e.target.checked ? [...(h.days || []), i].sort() : (h.days || []).filter((x) => x !== i) })} /> {d}</label>
                        ))}
                      </div>
                    </div>
                  )}
                  {errors[k] && <p className="field-error" role="alert">{errors[k]}</p>}
                </fieldset>
              )
            }
            return (
              <div key={k} className={kind === 'textarea' ? 'sm:col-span-2' : ''}>
                <Field id={id} label={label} required={r?.required} error={errors[k]}>
                  {kind === 'textarea' ? <textarea className="input" rows={2} maxLength={300} value={f[k] || ''} onChange={(e) => set(k, e.target.value)} {...common} />
                    : kind === 'select' || kind === 'select-id' ? (
                      <select className="input min-h-11 sm:min-h-0" value={f[k] ?? ''} onChange={(e) => set(k, e.target.value)} {...common}>
                        <option value="">Choose…</option>
                        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </select>
                    ) : <input className="input min-h-11 sm:min-h-0" type={kind === 'number' ? 'number' : 'text'} step={kind === 'number' ? 'any' : undefined}
                      value={kind === 'list' && Array.isArray(f[k]) ? f[k].join(', ') : f[k] ?? ''} onChange={(e) => set(k, e.target.value)} {...common} />}
                </Field>
              </div>
            )
          })}
        </div>
        {formErr && <p className="field-error" role="alert">{formErr}</p>}
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid={`${testid}-save`}>
            {save.isPending ? <><Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> Saving…</> : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function SecretModal({ data, onClose }) {
  const copy = async () => { try { await navigator.clipboard.writeText(data.secret); toast.success('Copied') } catch { toast.error('Copy it by hand') } }
  return (
    <Modal title={`Secret for ${data.name}`} titleId="cctv-secret-title" onClose={onClose} testid="cctv-secret">
      <div className="space-y-3 text-sm">
        <p className="text-slate-700">Give the detection service its source id <b data-testid="cctv-secret-id">{data.id}</b> and this secret. It is shown only now; rotate it to make a new one.</p>
        <code className="block rounded-lg bg-slate-100 p-3 text-slate-900 [overflow-wrap:anywhere]" data-testid="cctv-secret-value">{data.secret}</code>
        <p className="text-slate-600">How to sign events: docs/integrations/cctv-event-api.md</p>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={copy}><Copy size={14} aria-hidden="true" /> Copy</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={onClose}>Done</button>
        </div>
      </div>
    </Modal>
  )
}

function StaffModal({ sites, onClose }) {
  const [q, setQ] = useState('')
  const [person, setPerson] = useState(null)
  const [site, setSite] = useState('')
  const [level, setLevel] = useState('operator')
  const [errors, setErrors] = useState({})
  const found = usePick({ q: useDebounced(q), enabled: q.trim().length >= 2 })
  const save = useSave('/api/cctv/setup/staff', () => { toast.success('Saved'); onClose() })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!person) errs.person = 'Choose a person'
    if (!site) errs.site = 'Choose a site'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate({ body: { employee_id: person.id, location_id: Number(site), level } }, { onError: (err) => setErrors({ form: errorText(err, 'Could not save it') }) })
  }
  return (
    <Modal title="Give a CCTV Role" titleId="cctv-staff-title" onClose={onClose} testid="cctv-staff-modal">
      <form onSubmit={submit} noValidate className="space-y-3">
        <Field id="cctv-staff-q" label="Person" required error={errors.person}>
          {person ? (
            <p className="flex items-center gap-2 text-sm"><span className="font-medium">{person.name}</span>
              <button type="button" className="text-brand-700 underline text-xs min-h-11 sm:min-h-0" onClick={() => setPerson(null)}>Change</button></p>
          ) : (
            <>
              <input id="cctv-staff-q" type="search" className="input min-h-11 sm:min-h-0" placeholder="Type a name or code" value={q} onChange={(e) => setQ(e.target.value)} {...invalidProps('cctv-staff-q', errors.person)} data-testid="cctv-staff-q" />
              {(found.data || []).length > 0 && q.trim().length >= 2 && (
                <ul className="mt-1 max-h-48 overflow-auto rounded border border-slate-200 divide-y divide-slate-100">
                  {found.data.map((p) => (
                    <li key={p.id}><button type="button" className="w-full text-start px-2 py-1.5 text-sm hover:bg-slate-50 min-h-11 sm:min-h-0" onClick={() => { setPerson(p); setQ('') }} data-testid={`cctv-staff-pick-${p.id}`}>
                      {p.name}{p.employee_code ? ` (${p.employee_code})` : ''}{p.department ? ` · ${p.department}` : ''}</button></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id="cctv-staff-site" label="Site" required error={errors.site}>
            <select id="cctv-staff-site" className="input min-h-11 sm:min-h-0" value={site} onChange={(e) => setSite(e.target.value)} {...invalidProps('cctv-staff-site', errors.site)} data-testid="cctv-staff-site">
              <option value="">Choose…</option>
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <Field id="cctv-staff-level" label="Role" required>
            <select id="cctv-staff-level" className="input min-h-11 sm:min-h-0" value={level} onChange={(e) => setLevel(e.target.value)} data-testid="cctv-staff-level">
              <option value="operator">Operator</option><option value="supervisor">Supervisor (also exports and holds)</option>
            </select>
          </Field>
        </div>
        {errors.form && <p className="field-error" role="alert">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="cctv-staff-save">{save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Table({ head, rows, empty, testid }) {
  if (!rows.length) return <div className="card"><EmptyState icon={Cctv} title={empty} compact testid={`${testid}-empty`} /></div>
  return (
    <div className="card overflow-x-auto scroll-thin">
      <table className="w-full min-w-[40rem] text-sm" data-testid={testid}>
        <thead className="table-head"><tr>{head.map((h) => <th key={h} className="text-start p-2 font-medium">{h}</th>)}<th className="p-2"><span className="sr-only">Actions</span></th></tr></thead>
        <tbody className="divide-y divide-slate-100">{rows}</tbody>
      </table>
    </div>
  )
}

function RowActions({ onEdit, onDelete, name, testid }) {
  return (
    <td className="p-2 whitespace-nowrap text-end">
      {onEdit && <button type="button" className="btn-icon" onClick={onEdit} aria-label={`Edit ${name}`} title="Edit" data-testid={`${testid}-edit`}><Pencil size={15} aria-hidden="true" /></button>}
      {onDelete && <button type="button" className="btn-icon text-red-700" onClick={onDelete} aria-label={`Remove ${name}`} title="Remove" data-testid={`${testid}-remove`}><Trash2 size={15} aria-hidden="true" /></button>}
    </td>
  )
}

export default function CctvSetup() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'zones'
  const [editing, setEditing] = useState(null)        // {kind, row}
  const [removing, setRemoving] = useState(null)      // {path, name}
  const [secret, setSecret] = useState(null)
  const q = useQuery({ queryKey: ['cctv-setup'], queryFn: () => api.get('/api/cctv/setup').then((r) => r.data) })
  const remove = useMutation({
    mutationFn: (path) => api.delete(path),
    onSuccess: () => { toast.success('Removed'); setRemoving(null); qc.invalidateQueries({ queryKey: ['cctv-setup'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not remove it')),
  })
  const rotate = useMutation({
    mutationFn: (id) => api.post(`/api/cctv/setup/sources/${id}/rotate`).then((r) => r.data),
    onSuccess: (data) => { setSecret(data); qc.invalidateQueries({ queryKey: ['cctv-setup'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not rotate the secret')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="cctv-setup-error" />
  const d = q.data
  const opt = (rows, label = (x) => x.name) => rows.map((x) => [String(x.id), label(x)])
  const FORMS = {
    zones: {
      path: '/api/cctv/setup/zones', title: 'Zone', blank: { location_id: '', code: '', name: '', kind: 'cash_counter', purpose: '', retention_days: 30, hours: null, is_active: true },
      fields: [
        ['location_id', 'Site', 'select-id', opt(d.sites), { required: true }],
        ['code', 'Code', 'text', null, { required: true, max: 30 }],
        ['name', 'Name', 'text', null, { required: true, max: 100 }],
        ['kind', 'Kind', 'select', Object.entries(KIND_LABEL), { required: true }],
        ['purpose', 'Why it is watched (purpose)', 'textarea', null, { required: true, min: 5, max: 300 }],
        ['retention_days', 'Keep pictures for (days)', 'number', null, { required: true, integer: true, minNum: 1, maxNum: 365 }],
        ['hours', 'Opening hours (for rules that depend on them)', 'hours'],
        ['is_active', 'Active', 'bool'],
      ],
    },
    cameras: {
      path: '/api/cctv/setup/cameras', title: 'Camera', blank: { source_id: '', source_ref: '', zone_id: '', name: '', vms_channel: '', is_active: true },
      fields: [
        ['source_id', 'Detection source', 'select-id', opt(d.sources), { required: true }],
        ['source_ref', "Camera's name on the detection source", 'text', null, { required: true, max: 100 }],
        ['zone_id', 'Zone', 'select-id', opt(d.zones, (z) => `${z.name} (${z.site})`), { required: true }],
        ['name', 'Name shown to staff', 'text', null, { required: true, max: 100 }],
        ['vms_channel', 'VMS channel', 'text', null, { max: 100 }],
        ['is_active', 'Active', 'bool'],
      ],
    },
    rules: {
      path: '/api/cctv/setup/rules', title: 'Rule', blank: { zone_id: '', event_type: '', label: '', min_confidence: 0.6, severity: 'high', when: 'always', dedupe_minutes: 10, is_active: true },
      fields: [
        ['zone_id', 'Zone', 'select-id', opt(d.zones, (z) => `${z.name} (${z.site})`), { required: true }],
        ['event_type', 'Event code (from the detection service)', 'text', null, { required: true, max: 40 }],
        ['label', 'Name shown to staff', 'text', null, { required: true, max: 100 }],
        ['severity', 'Severity', 'select', Object.entries(SEV_LABEL), { required: true }],
        ['min_confidence', 'Lowest confidence (0 to 1)', 'number', null, { required: true, minNum: 0, maxNum: 1 }],
        ['when', 'When', 'select', Object.entries(WHEN_LABEL), { required: true }],
        ['dedupe_minutes', 'Join repeats within (minutes)', 'number', null, { required: true, integer: true, minNum: 1, maxNum: 240 }],
        ['is_active', 'Active', 'bool'],
      ],
    },
    sources: {
      path: '/api/cctv/setup/sources', title: 'Detection Source', blank: { entity_id: '', name: '', approved_versions: [], is_active: true },
      fields: [
        ['entity_id', 'Company', 'select-id', opt(d.companies), { required: true }],
        ['name', 'Name', 'text', null, { required: true, max: 100 }],
        ['approved_versions', 'Approved model versions (comma between; empty: any)', 'list'],
        ['is_active', 'Active', 'bool'],
      ],
    },
  }
  const openForm = (kind, row = null) => setEditing({ kind, row })
  const ask = (path, name) => setRemoving({ path, name })
  const tabBody = {
    zones: (
      <Table testid="cctv-zones" empty="No zones yet" head={['Zone', 'Site', 'Kind', 'Keep Pictures', 'Hours']} rows={d.zones.map((z) => (
        <tr key={z.id} className={z.is_active ? '' : 'is-off'} data-testid={`cctv-zone-${z.id}`}>
          <td className="p-2"><span className="font-medium">{z.name}</span> <span className="text-xs text-slate-600">{z.code}</span><p className="text-xs text-slate-600 [overflow-wrap:anywhere]">{z.purpose}</p></td>
          <td className="p-2">{z.site}</td><td className="p-2">{KIND_LABEL[z.kind]}</td><td className="p-2">{z.retention_days} days</td>
          <td className="p-2">{z.hours ? `${z.hours.start}–${z.hours.end}` : '-'}</td>
          <RowActions name={z.name} testid={`cctv-zone-${z.id}`} onEdit={() => openForm('zones', z)} onDelete={() => ask(`/api/cctv/setup/zones/${z.id}`, z.name)} />
        </tr>
      ))} />
    ),
    cameras: (
      <Table testid="cctv-cameras" empty="No cameras yet" head={['Camera', 'Source', 'Zone', 'State']} rows={d.cameras.map((c) => (
        <tr key={c.id} className={c.is_active ? '' : 'is-off'} data-testid={`cctv-camera-${c.id}`}>
          <td className="p-2"><span className="font-medium">{c.name}</span><p className="text-xs text-slate-600">{c.source_ref}{c.vms_channel ? ` · VMS ${c.vms_channel}` : ''}</p></td>
          <td className="p-2">{c.source}</td><td className="p-2">{c.zone}</td>
          <td className="p-2">{STATE[c.state] || c.state || 'Not heard from'}{c.last_error && <p className="text-xs text-red-800">{c.last_error}</p>}</td>
          <RowActions name={c.name} testid={`cctv-camera-${c.id}`} onEdit={() => openForm('cameras', c)} onDelete={() => ask(`/api/cctv/setup/cameras/${c.id}`, c.name)} />
        </tr>
      ))} />
    ),
    rules: (
      <Table testid="cctv-rules" empty="No rules yet: events raise no alert without a rule" head={['Rule', 'Zone', 'Severity', 'Confidence', 'When', 'Join Repeats']} rows={d.rules.map((r) => (
        <tr key={r.id} className={r.is_active ? '' : 'is-off'} data-testid={`cctv-rule-${r.id}`}>
          <td className="p-2"><span className="font-medium">{r.label}</span><p className="text-xs text-slate-600">{r.event_type}</p></td>
          <td className="p-2">{r.zone}</td><td className="p-2">{SEV_LABEL[r.severity]}</td><td className="p-2">{Math.round(r.min_confidence * 100)}%</td>
          <td className="p-2">{WHEN_LABEL[r.when]}</td><td className="p-2">{r.dedupe_minutes} min</td>
          <RowActions name={r.label} testid={`cctv-rule-${r.id}`} onEdit={() => openForm('rules', r)} onDelete={() => ask(`/api/cctv/setup/rules/${r.id}`, r.label)} />
        </tr>
      ))} />
    ),
    sources: (
      <Table testid="cctv-sources" empty="No detection sources yet" head={['Source', 'Id', 'Model Versions', 'Last Seen', 'Refused']} rows={d.sources.map((s) => (
        <tr key={s.id} className={s.is_active ? '' : 'is-off'} data-testid={`cctv-source-${s.id}`}>
          <td className="p-2"><span className="font-medium">{s.name}</span>{s.last_error && <p className="text-xs text-red-800 [overflow-wrap:anywhere]">{s.last_error}</p>}</td>
          <td className="p-2">{s.id}</td><td className="p-2">{s.approved_versions.join(', ') || 'Any'}</td>
          <td className="p-2">{s.last_seen_at ? new Date(s.last_seen_at).toLocaleString() : 'Never'}</td><td className="p-2">{s.refused_count}</td>
          <td className="p-2 whitespace-nowrap text-end">
            <button type="button" className="btn-icon" onClick={() => rotate.mutate(s.id)} aria-label={`New secret for ${s.name}`} title="New Secret" disabled={rotate.isPending} data-testid={`cctv-source-${s.id}-rotate`}><KeyRound size={15} aria-hidden="true" /></button>
            <button type="button" className="btn-icon" onClick={() => openForm('sources', s)} aria-label={`Edit ${s.name}`} title="Edit"><Pencil size={15} aria-hidden="true" /></button>
            <button type="button" className="btn-icon text-red-700" onClick={() => ask(`/api/cctv/setup/sources/${s.id}`, s.name)} aria-label={`Remove ${s.name}`} title="Remove"><Trash2 size={15} aria-hidden="true" /></button>
          </td>
        </tr>
      ))} />
    ),
    staff: (
      <Table testid="cctv-staff" empty="Nobody has a CCTV role yet" head={['Person', 'Site', 'Role', 'Since']} rows={d.staff.map((s) => (
        <tr key={s.id} data-testid={`cctv-staff-${s.id}`}>
          <td className="p-2 font-medium">{s.name}</td><td className="p-2">{s.site}</td><td className="p-2">{s.level === 'supervisor' ? 'Supervisor' : 'Operator'}</td>
          <td className="p-2">{s.granted_at ? new Date(s.granted_at).toLocaleDateString() : ''}</td>
          <RowActions name={s.name} testid={`cctv-staff-${s.id}`} onDelete={() => ask(`/api/cctv/setup/staff/${s.id}`, `${s.name}'s role at ${s.site}`)} />
        </tr>
      ))} />
    ),
  }
  const addLabel = { zones: 'Add Zone', cameras: 'Add Camera', rules: 'Add Rule', sources: 'Add Detection Source', staff: 'Give a CCTV Role' }
  return (
    <div className="space-y-4 max-w-6xl" data-testid="cctv-setup">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[16rem]">
          <h1 className="page-title flex items-center gap-2"><Cctv size={22} className="text-brand-600" aria-hidden="true" /> CCTV Setup</h1>
          <p className="page-subtitle">Zones, cameras, rules and detection sources for CCTV alerts in cash and vault areas, and who reviews them. HR sets this up; the alerts and pictures are for CCTV staff only (<Link to="/cctv" className="text-brand-700 underline">CCTV Alerts</Link>).</p>
        </div>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => (tab === 'staff' ? setEditing({ kind: 'staff' }) : openForm(tab))} data-testid="cctv-add"><Plus size={15} aria-hidden="true" /> {addLabel[tab]}</button>
      </div>
      <Tabs label="CCTV Setup" value={tab} onChange={(k) => setParams(k === 'zones' ? {} : { tab: k })} tabs={TABS.map(([k, l]) => ({ id: k, label: l, testid: `cctv-setup-tab-${k}` }))} />
      {tabBody[tab]}
      {editing && editing.kind !== 'staff' && (
        <FormModal testid={`cctv-${editing.kind}-form`} title={`${editing.row ? 'Edit' : 'Add'} ${FORMS[editing.kind].title}`} path={FORMS[editing.kind].path}
          row={editing.row} fields={FORMS[editing.kind].fields} blank={FORMS[editing.kind].blank} onClose={() => setEditing(null)}
          onSaved={(data) => { if (data?.secret) setSecret(data) }} />
      )}
      {editing?.kind === 'staff' && <StaffModal sites={d.sites} onClose={() => setEditing(null)} />}
      {secret && <SecretModal data={secret} onClose={() => setSecret(null)} />}
      {removing && (
        <ConfirmDialog title={`Remove ${removing.name}?`} danger busy={remove.isPending} confirmLabel="Remove" testid="cctv-remove"
          onConfirm={() => remove.mutate(removing.path)} onClose={() => setRemoving(null)}>
          <p className="text-sm text-slate-700">Something already used (alerts, events) can't be removed: switch it off instead.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
