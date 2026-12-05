import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Network, Plus, Pencil, Loader2, X, ShieldCheck, IdCard, Flag, ListPlus, BadgeCheck, GraduationCap } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { EXPIRY_TONE } from '../components/IdDocuments'
import GulfRules, { GULF_COUNTRIES, NATIONALS, gulfRulesBody } from '../components/GulfRules'
import { errorText } from '../services/errors'
import { useAuth } from '../context/AuthContext'
import CustomFieldsAdmin from '../components/CustomFieldsAdmin'
import CodeSeries from '../components/CodeSeries'
import ProbationPolicies from '../components/ProbationPolicies'
import InternshipRules from '../components/InternshipRules'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
// Phase 6 B: the Factories Act and statutory rules of an India entity (all data; confirm with your advisor)
const FACTORY_DEFAULTS = { factory: false, ot_multiplier_min: 2, max_daily_hours: 10, max_weekly_hours: 60,
  spread_over_hours: 10.5, quarter_ot_cap_hours: 75, ot_requires_approval: true, bonus_percent: 8.33 }
const RULE_FIELDS = [
  ['ot_multiplier_min', 'Overtime rate at least (×)', 0.25], ['max_daily_hours', 'Hours a day, with overtime', 0.5],
  ['max_weekly_hours', 'Hours a week, with overtime', 1], ['spread_over_hours', 'Spread-over (first in to last out), h', 0.5],
  ['quarter_ot_cap_hours', 'Overtime hours a quarter', 1], ['bonus_percent', 'Statutory bonus %', 0.01],
]

function EntityModal({ entity, countries, onClose }) {
  const qc = useQueryClient()
  const [form, setForm] = useState(() => entity ? {
    name: entity.name, legal_name: entity.legal_name || '', country: entity.country, currency: entity.currency,
    timezone: entity.timezone, weekend_days: entity.weekend_days, address: entity.address || '',
    registration: Object.entries(entity.registration || {}).map(([k, v]) => `${k}: ${v}`).join('\n'),
    rules: { ...FACTORY_DEFAULTS, ...(entity.rules || {}) },
  } : { name: '', legal_name: '', country: 'AE', currency: '', timezone: '', weekend_days: null, address: '', registration: '', rules: null })
  const setRule = (k, v) => setForm({ ...form, rules: { ...rules, [k]: v } })
  const pack = countries.find((c) => c.code === form.country)
  const rules = form.rules ?? { ...FACTORY_DEFAULTS, ...(pack?.rules || {}) }     // a new entity: its country's defaults
  const weekend = form.weekend_days ?? pack?.weekend ?? []
  const save = useMutation({
    mutationFn: (body) => (entity ? api.put(`/api/org/entities/${entity.id}`, body) : api.post('/api/org/entities', body)).then((r) => r.data),
    onSuccess: (e) => { qc.invalidateQueries({ queryKey: ['entities'] }); qc.invalidateQueries({ queryKey: ['shifts'] }); toast.success(`${e.name} saved`); onClose() },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const submit = (e) => {
    e.preventDefault()
    const registration = Object.fromEntries(form.registration.split('\n').map((l) => l.split(':')).filter((p) => p.length >= 2)
      .map(([k, ...v]) => [k.trim(), v.join(':').trim()]).filter(([k]) => k))
    const body = { name: form.name.trim(), legal_name: form.legal_name || null, address: form.address || null, registration,
      currency: form.currency || undefined, timezone: form.timezone || undefined, weekend_days: weekend }
    if (form.country === 'IN') {
      body.rules = Object.fromEntries(Object.keys(FACTORY_DEFAULTS).map((k) =>
        [k, typeof FACTORY_DEFAULTS[k] === 'boolean' ? !!rules[k] : Number(rules[k])]))
    } else if (GULF_COUNTRIES.includes(form.country)) {
      body.rules = gulfRulesBody(rules, form.country)
    }
    save.mutate(entity ? body : { ...body, country: form.country })
  }
  const toggleDay = (d) => setForm({ ...form, weekend_days: weekend.includes(d) ? weekend.filter((x) => x !== d) : [...weekend, d].sort() })
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form onSubmit={submit} className="bg-white rounded-2xl shadow-pop w-full max-w-lg p-6 space-y-3 max-h-[92vh] overflow-y-auto" data-testid="entity-modal">
        <div className="flex justify-between items-center">
          <h2 className="text-base font-semibold">{entity ? `Edit ${entity.name}` : 'New entity'}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1 text-slate-400"><X size={18} /></button>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div><label className="label" htmlFor="en-name">Name</label>
            <input id="en-name" className="input" required minLength={2} placeholder="ABC FZE" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <div><label className="label" htmlFor="en-country">Country</label>
            <select id="en-country" className="input" disabled={!!entity} value={form.country}
              onChange={(e) => setForm({ ...form, country: e.target.value, currency: '', timezone: '', weekend_days: null, rules: entity ? form.rules : null })}>
              {countries.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </select></div>
          <div className="col-span-2"><label className="label" htmlFor="en-legal">Legal name</label>
            <input id="en-legal" className="input" placeholder="ABC Industries FZE" value={form.legal_name} onChange={(e) => setForm({ ...form, legal_name: e.target.value })} /></div>
          <div><label className="label" htmlFor="en-currency">Currency</label>
            <input id="en-currency" className="input uppercase" maxLength={3} placeholder={pack?.currency} value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })} /></div>
          <div><label className="label" htmlFor="en-tz">Timezone</label>
            <input id="en-tz" className="input" placeholder={pack?.timezone} value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} /></div>
        </div>
        <div>
          <span className="label">Weekend</span>
          <div className="flex gap-1" role="group" aria-label="Weekend days">
            {DAYS.map((d, i) => (
              <button type="button" key={d} aria-pressed={weekend.includes(i)} onClick={() => toggleDay(i)}
                className={`px-2.5 py-1 rounded-md text-xs border ${weekend.includes(i) ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 text-slate-600'}`}>{d}</button>
            ))}
          </div>
          <p className="text-xs text-slate-400 mt-1">The entity's default shift takes these as its weekly offs.</p>
        </div>
        {form.country === 'IN' && (
          <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="factory-rules">
            <legend className="px-1 text-xs font-semibold text-slate-600">Factory rules (Factories Act)</legend>
            <label className="flex items-center gap-2 text-sm"><input id="en-factory" type="checkbox" checked={!!rules.factory} onChange={(e) => setRule('factory', e.target.checked)} /> This entity is a factory</label>
            {rules.factory && <p className="text-xs text-slate-500">The rules apply to people at sites ticked "Factory" (Sites); offices are left out.</p>}
            {rules.factory && (<>
              <label className="flex items-center gap-2 text-sm"><input id="en-ot-approval" type="checkbox" checked={!!rules.ot_requires_approval} onChange={(e) => setRule('ot_requires_approval', e.target.checked)} /> Overtime is paid only when approved before it is worked</label>
              <div className="grid grid-cols-2 gap-2">
                {RULE_FIELDS.map(([k, label, step]) => (
                  <div key={k}><label className="label text-xs" htmlFor={`en-${k}`}>{label}</label>
                    <input id={`en-${k}`} type="number" min="0" step={step} className="input py-1" value={rules[k]} onChange={(e) => setRule(k, e.target.value)} /></div>
                ))}
              </div>
            </>)}
            <p className="text-xs text-slate-400">The figures are data: check them with your compliance advisor for your state.</p>
          </fieldset>
        )}
        {GULF_COUNTRIES.includes(form.country) && <GulfRules country={form.country} rules={rules} set={setRule} />}
        <div><label className="label" htmlFor="en-reg">Registration numbers <span className="font-normal text-slate-400">(one per line, e.g. "Trade licence: 123456")</span></label>
          <textarea id="en-reg" className="input font-mono text-xs" rows={3} value={form.registration} onChange={(e) => setForm({ ...form, registration: e.target.value })} /></div>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} Save</button>
        </div>
      </form>
    </div>
  )
}

function Entities({ groupHR }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const [division, setDivision] = useState({})          // entity id -> new division name
  const { data: entities = [], isLoading } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const { data: countries = [] } = useQuery({ queryKey: ['countries'], queryFn: () => api.get('/api/org/countries').then((r) => r.data) })
  const addDivision = useMutation({
    mutationFn: ({ id, name }) => api.post(`/api/org/entities/${id}/divisions`, { name }).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['entities'] }); setDivision({}); toast.success(`Division ${d.name} added`) },
    onError: (e) => toast.error(errorText(e, 'Could not add the division')),
  })
  if (isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-3">
      <div className="flex justify-between items-center">
        <p className="text-sm text-slate-500">One entity per company and country. Sites belong to an entity (Locations), and staff to an entity through their site. Divisions are business units inside an entity.</p>
        {groupHR && <button className="btn-primary shrink-0" onClick={() => setEditing({})}><Plus size={16} /> New entity</button>}
      </div>
      {entities.map((e) => (
        <div key={e.id} className={`card p-4 space-y-2 ${e.is_active ? '' : 'border-dashed bg-slate-50'}`} data-testid={`entity-${e.id}`}>
          <div className="flex flex-wrap items-center gap-3">
            <p className="font-semibold text-slate-900 flex-1">{e.name}{e.is_default && <span className="ml-2 text-xs text-brand-600">default</span>}
              {!e.is_active && <span className="ml-2 px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-500">inactive</span>}
              <span className="block text-xs font-normal text-slate-500">{e.legal_name || ''} · {e.country_name} · {e.currency} · {e.timezone} · weekend {e.weekend_days.map((d) => DAYS[d]).join('–') || 'none'}</span>
              {e.factory && <span className="mt-1 inline-block px-2 py-0.5 rounded-full bg-orange-100 text-orange-800 text-xs font-medium" data-testid={`factory-${e.id}`}>
                Factory · overtime ≥ {e.rules.ot_multiplier_min}× · {e.rules.max_daily_hours} h a day, {e.rules.max_weekly_hours} h a week{e.rules.ot_requires_approval ? ' · overtime approved first' : ''}</span>}</p>
            {groupHR && <button className="p-1.5 text-slate-400 hover:text-brand-600" aria-label={`Edit ${e.name}`} onClick={() => setEditing(e)}><Pencil size={15} /></button>}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-xs text-slate-500">Divisions:</span>
            {e.divisions.length === 0 && <span className="text-xs text-slate-400">none</span>}
            {e.divisions.map((d) => <span key={d.id} className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs">{d.name}</span>)}
            {groupHR && (
              <form className="flex gap-1" onSubmit={(ev) => { ev.preventDefault(); addDivision.mutate({ id: e.id, name: division[e.id] }) }}>
                <input aria-label={`New division of ${e.name}`} className="input py-1 text-xs w-40" placeholder="New division" minLength={2} required
                  value={division[e.id] || ''} onChange={(ev) => setDivision({ ...division, [e.id]: ev.target.value })} />
                <button type="submit" className="btn-secondary text-xs">Add</button>
              </form>
            )}
          </div>
          <CodeSeries entity={e} canEdit={groupHR} />
        </div>
      ))}
      {editing && <EntityModal entity={editing.id ? editing : null} countries={countries} onClose={() => setEditing(null)} />}
    </div>
  )
}

function HRAccess() {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)        // {employee_id, name, picks: Set("e:1" / "d:3")}
  const { data: heads = [], isLoading } = useQuery({ queryKey: ['hr-access'], queryFn: () => api.get('/api/org/hr-access').then((r) => r.data) })
  const { data: entities = [] } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const save = useMutation({
    mutationFn: ({ id, scopes }) => api.put(`/api/org/hr-access/${id}`, { scopes }).then((r) => r.data),
    onSuccess: (v) => { qc.invalidateQueries({ queryKey: ['hr-access'] }); setEditing(null); toast.success(v.group_hr ? `${v.name}: Group HR (all entities)` : `${v.name}: access saved`) },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const toggle = (key) => setEditing((ed) => { const p = new Set(ed.picks); p.has(key) ? p.delete(key) : p.add(key); return { ...ed, picks: p } })
  const submit = () => {
    const scopes = []
    for (const e of entities) {
      if (editing.picks.has(`e:${e.id}`)) scopes.push({ entity_id: e.id })
      else for (const d of e.divisions) if (editing.picks.has(`d:${d.id}`)) scopes.push({ entity_id: e.id, division_id: d.id })
    }
    save.mutate({ id: editing.employee_id, scopes })
  }
  if (isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">An HR Head sees everything (Group HR) unless limited here to some entities or divisions; then every screen, report, export and AI answer shows only their people.</p>
      <div className="card divide-y divide-slate-100">
        {heads.map((h) => (
          <div key={h.employee_id} className="flex flex-wrap items-center gap-3 p-4" data-testid={`hr-${h.employee_id}`}>
            <div className="flex-1"><p className="font-medium text-slate-900">{h.name}</p><p className="text-xs text-slate-500">{h.email}</p></div>
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${h.group_hr ? 'bg-brand-50 text-brand-700' : 'bg-amber-100 text-amber-800'}`}>
              {h.group_hr ? 'Group HR (all entities)' : h.scopes.map((s) => s.division ? `${s.entity} › ${s.division}` : s.entity).join(', ')}
            </span>
            <button className="btn-secondary text-xs" aria-label={`Change access of ${h.name}`}
              onClick={() => setEditing({ employee_id: h.employee_id, name: h.name, picks: new Set(h.scopes.map((s) => (s.division_id ? `d:${s.division_id}` : `e:${s.entity_id}`))) })}>
              <ShieldCheck size={14} /> Access
            </button>
          </div>
        ))}
      </div>
      {editing && (
        <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
          <div className="bg-white rounded-2xl shadow-pop w-full max-w-md p-6 space-y-3 max-h-[92vh] overflow-y-auto" data-testid="hr-access-modal">
            <h2 className="text-base font-semibold">What {editing.name} sees</h2>
            <p className="text-xs text-slate-500">Nothing ticked = Group HR, every entity.</p>
            {entities.filter((e) => e.is_active || editing.picks.has(`e:${e.id}`)).map((e) => (
              <div key={e.id} className="space-y-1">
                <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={editing.picks.has(`e:${e.id}`)} onChange={() => toggle(`e:${e.id}`)} /> {e.name} (all)</label>
                {e.divisions.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-sm pl-6 text-slate-600">
                    <input type="checkbox" disabled={editing.picks.has(`e:${e.id}`)} checked={editing.picks.has(`d:${d.id}`)} onChange={() => toggle(`d:${d.id}`)} /> {d.name} only
                  </label>
                ))}
              </div>
            ))}
            <div className="flex justify-end gap-2">
              <button className="btn-secondary" onClick={() => setEditing(null)}>Cancel</button>
              <button className="btn-primary" onClick={submit} disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} Save</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function Nationals() {
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['nationals'], queryFn: () => api.get('/api/org/nationals').then((r) => r.data) })
  if (isLoading) return <LoadingSpinner />
  if (!rows.length) return <p className="text-sm text-slate-400">No UAE or Saudi entity yet.</p>
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">Emiratisation (UAE) and Saudization (Nitaqat) per entity, from each person's nationality. The target and the bands are the entity's rules; set them for your sector and size.</p>
      <div className="grid gap-3 md:grid-cols-2">
        {rows.map((r) => (
          <div key={r.entity_id} className="card p-4 space-y-2" data-testid={`nationals-${r.entity_id}`}>
            <div className="flex items-center justify-between">
              <p className="font-semibold text-slate-900">{r.entity} <span className="text-xs font-normal text-slate-400">{r.country}</span></p>
              <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${r.ok ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                {r.band ? r.band : r.ok ? 'On target' : 'Below target'}</span>
            </div>
            <p className="text-3xl font-bold text-slate-900">{r.percent}%</p>
            <p className="text-sm text-slate-600">{r.nationals} of {r.staff} {r.scope === 'skilled' ? 'skilled staff' : 'staff'} are {NATIONALS[r.country] || r.country}
              {r.target != null && <> · target {r.target}%{r.needed ? ` · ${r.needed} more needed` : ''}</>}
              {r.next && <> · {r.next.band} from {r.next.min}%</>}</p>
            <div className="h-2 rounded-full bg-slate-100 overflow-hidden"><div className={`h-full ${r.ok ? 'bg-green-500' : 'bg-red-500'}`} style={{ width: `${Math.min(100, r.percent)}%` }} /></div>
            {r.no_nationality > 0 && <p className="text-xs text-amber-700">{r.no_nationality} person(s) have no nationality recorded (Employees page).</p>}
          </div>
        ))}
      </div>
    </div>
  )
}

function Expiring() {
  const [days, setDays] = useState(90)
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['expiring', days], queryFn: () => api.get(`/api/org/expiring?days=${days}`).then((r) => r.data) })
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-slate-500">Expired, or expiring within</span>
        <select aria-label="Days" className="input w-28 py-1" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 60, 90, 180].map((d) => <option key={d} value={d}>{d} days</option>)}
        </select>
      </div>
      {isLoading ? <LoadingSpinner /> : rows.length === 0 ? <p className="text-sm text-slate-400">Nothing expiring.</p> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[640px]" data-testid="expiring-table">
            <thead className="table-head"><tr>{['Employee', 'Document', 'Number', 'Expires', ''].map((h) => <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((d) => {
                const [label, tone] = EXPIRY_TONE[d.status] || ['', '']
                return (
                  <tr key={d.id}>
                    <td className="px-4 py-3 font-medium text-slate-900">{d.employee_name}</td>
                    <td className="px-4 py-3">{d.label}{d.work_authorisation && <span className="ml-1 text-xs text-red-600">(work)</span>}</td>
                    <td className="px-4 py-3 font-mono text-xs">{d.number || '—'}</td>
                    <td className="px-4 py-3">{d.expiry_date} {d.days_left >= 0 ? `(${d.days_left} days)` : ''}</td>
                    <td className="px-4 py-3"><span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`}>{label}</span></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* The organisation: entities (company per country) and divisions, who in HR
 * sees what, and staff documents about to expire. */
export default function Organisation() {
  const { data: scope } = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data) })
  const groupHR = !!scope?.group_hr
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const tabs = [['entities', 'Entities & divisions', Network], ...(groupHR ? [['access', 'HR access', ShieldCheck]] : []), ['expiring', 'Expiring documents', IdCard], ['nationals', 'Nationals', Flag],
    ...(isHR ? [['custom-fields', 'Custom fields', ListPlus], ['probation', 'Probation', BadgeCheck], ['internships', 'Internships', GraduationCap]] : [])]   // Phase 10 B, Phase 12, internships
  const asked = params.get('tab')
  // "access" waits for the scope to load before it is known to be allowed
  const tab = tabs.some(([k]) => k === asked) || (asked === 'access' && !scope) ? asked : 'entities'
  const setTab = (key) => setParams({ tab: key })
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><Network size={22} className="text-brand-600" /> Organisation</h1>
        <p className="text-sm text-slate-500 mt-0.5">{groupHR ? 'Group HR: all entities.' : `You see: ${scope?.label || '…'}`}</p>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`flex items-center gap-1.5 px-4 py-2 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>
      {tab === 'entities' && <Entities groupHR={groupHR} />}
      {tab === 'access' && groupHR && <HRAccess />}
      {tab === 'expiring' && <Expiring />}
      {tab === 'nationals' && <Nationals />}
      {tab === 'custom-fields' && isHR && <CustomFieldsAdmin />}
      {tab === 'probation' && isHR && <ProbationPolicies />}
      {tab === 'internships' && isHR && <InternshipRules />}
    </div>
  )
}
