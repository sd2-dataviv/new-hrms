import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Factory, ClipboardList, Settings2, Users, GraduationCap, UtensilsCrossed, ShieldAlert, Save, Plus, Check, X,
  Loader2, AlertTriangle, CheckCircle2, Search, HardHat,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import LoadError from '../components/LoadError'
import { splitErrors } from '../components/expenseCommon'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { money } from '../services/money'
import { errorText } from '../services/errors'

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const nowLocal = () => { const d = new Date(); return `${iso(d)}T${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }
const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'long' }))
const MEALS = [['breakfast', 'Breakfast'], ['lunch', 'Lunch'], ['dinner', 'Dinner'], ['snack', 'Snack']]
const KINDS = [['near_miss', 'Near miss'], ['first_aid', 'First aid'], ['medical', 'Medical treatment'], ['lost_time', 'Lost-time injury'], ['property', 'Property damage']]
const PPE_ITEMS = ['Helmet', 'Safety shoes', 'Gloves', 'Goggles', 'Ear plugs', 'Mask', 'Reflective vest']
const num = (v) => (v === '' || v == null ? 0 : Number(v))
const shown = (v) => (v == null ? '' : String(v))

const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
// a server 422 lands under its field; anything else is a toast
const serverErrors = (e, fields, fallback, setErrors) => {
  const r = splitErrors(e, fields, fallback)
  setErrors(r.fields); toast.error(r.toast); focusFirstError()
}
// routers/shopfloor.py
const RATE_RULES = {
  code: { required: true, label: 'Code', max: 30 }, name: { required: true, label: 'Operation', min: 2, max: 120 }, unit: { max: 20 },
  rate: { required: true, label: 'Rate', minNum: 0 }, target: { minNum: 0 }, incentive: { minNum: 0 },
}
const LINE_RULES = { name: { required: true, label: 'Line name', min: 2, max: 100 }, headcount: { integer: true, minNum: 0, maxNum: 1000 } }
const SKILL_RULES = { name: { required: true, label: 'Skill', min: 2, max: 100 }, category: { max: 60 } }
const INCIDENT_RULES = {
  occurred_at: { required: true, label: 'When' }, description: { required: true, label: 'What happened', min: 5, max: 4000 },
  actions: { max: 4000 }, days_lost: { minNum: 0, maxNum: 3650 },
}
const PPE_RULES = {
  employee_id: { required: true, label: 'Employee', requiredText: 'Choose the employee' }, item: { required: true, label: 'Item', min: 2, max: 60 },
  size: { max: 20 }, quantity: { integer: true, minNum: 1, maxNum: 100 }, issued_on: { required: true, label: 'Issued on' },
}

const Badge = ({ tone, children }) => <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`}>{children}</span>

/* Shared lookups */
const useLines = () => useQuery({ queryKey: ['sf-lines'], queryFn: () => api.get('/api/shopfloor/lines').then((r) => r.data) })
const useSkills = () => useQuery({ queryKey: ['sf-skills'], queryFn: () => api.get('/api/shopfloor/skills').then((r) => r.data) })
const useLocations = (isHR) => useQuery({ queryKey: ['locations'], enabled: isHR, queryFn: () => api.get('/api/locations').then((r) => r.data) })
// HR picks from everyone (34 S: the light list); a manager from their own people (the production list gives them)
function usePeople(isHR) {
  return useQuery({
    queryKey: ['sf-people', isHR],
    queryFn: async () => (isHR ? (await api.get('/api/employees/pick', { params: { all: true } })).data
      : (await api.get(`/api/shopfloor/production?date=${iso(new Date())}`)).data.people),
  })
}

function LineSelect({ id, value, onChange, lines, allLabel = 'All my people', label = 'Line' }) {
  return (
    <div><label className="label" htmlFor={id}>{label}</label>
      <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{allLabel}</option>
        {lines.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
      </select></div>
  )
}

/* ─────────────────────────────────────── Production: the day's pieces, per person and operation */
function Production() {
  const qc = useQueryClient()
  const { data: lines = [] } = useLines()
  const [day, setDay] = useState(iso(new Date()))
  const [lineId, setLineId] = useState('')
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['sf-production', day, lineId], refetchOnWindowFocus: false,
    queryFn: () => api.get(`/api/shopfloor/production?date=${day}${lineId ? `&line_id=${lineId}` : ''}`).then((r) => r.data),
  })
  const [cells, setCells] = useState({})
  const [saved, setSaved] = useState({})        // what the server has, to send only the cells that changed
  useEffect(() => {
    if (!data) return
    const m = {}
    data.entries.forEach((e) => { m[`${e.employee_id}-${e.piece_rate_id}`] = { q: shown(e.quantity), r: shown(e.rejected) } })
    setCells(m)
    setSaved(m)
  }, [data])
  const setCell = (k, f, v) => setCells((c) => ({ ...c, [k]: { q: '', r: '', ...c[k], [f]: v } }))
  const save = useMutation({
    mutationFn: (b) => api.put('/api/shopfloor/production', b).then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['sf-production'] }); toast.success(`Production saved: ${r.saved}${r.removed ? `, ${r.removed} cleared` : ''}`) },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const rates = data?.rates || []
  const people = data?.people || []
  const submit = () => {
    const entries = []
    for (const p of people) {
      for (const r of rates) {
        const k = `${p.id}-${r.id}`
        const c = cells[k] || {}
        const was = saved[k] || {}
        if (num(c.q) < 0 || num(c.r) < 0 || Number.isNaN(num(c.q)) || Number.isNaN(num(c.r))) {
          toast.error(`${p.name}, ${r.code}: pieces are 0 or more`)
          return
        }
        if (num(c.q) !== num(was.q) || num(c.r) !== num(was.r)) {
          entries.push({ employee_id: p.id, piece_rate_id: r.id, quantity: num(c.q), rejected: num(c.r) })
        }
      }
    }
    if (!entries.length) { toast('Nothing changed'); return }
    if (entries.length > 2000) { toast.error('Save at most 2,000 changed cells at a time: pick a line'); return }
    save.mutate({ date: day, line_id: lineId ? Number(lineId) : null, entries })
  }
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">Piece-rate workers (pay basis "piece") are paid per good piece; everyone else gets the incentive for each good piece above the day's target. Rejected pieces are not paid. Clear a cell (0 good, 0 rejected) to remove it.</p>
      <div className="card p-4 grid gap-3 md:grid-cols-[1fr_2fr_auto] items-end">
        <div><label className="label" htmlFor="pr-date">Date</label><input id="pr-date" type="date" className="input" min="2000-01-01" max={iso(new Date())} value={day} onChange={(e) => setDay(e.target.value)} /></div>
        <LineSelect id="pr-line" value={lineId} onChange={setLineId} lines={lines} />
        <button className="btn-primary" disabled={save.isPending || !people.length || !rates.length} onClick={submit}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save'}</button>
      </div>
      {isLoading ? <LoadingSpinner /> : isError ? <LoadError error={error} onRetry={refetch} retrying={isFetching} testId="production-load-error" />
        : !rates.length ? <div className="card"><EmptyState icon={Settings2} title="No Active Operations" text="HR adds them on the Operations tab." compact /></div>
        : !people.length ? <div className="card"><EmptyState icon={Users} title="No One Here" text="Choose another line." compact /></div> : (
          <div className="card overflow-x-auto">
            <table className="w-full text-sm" data-testid="production-grid">
              <thead className="table-head">
                <tr>
                  <th className="px-4 py-2 text-start font-medium" rowSpan={2}>Person</th>
                  {rates.map((r) => <th key={r.id} colSpan={2} className="px-2 py-2 text-center font-medium whitespace-nowrap">{r.code} <span className="font-normal text-slate-400">{r.name}</span></th>)}
                </tr>
                <tr>{rates.map((r) => [<th key={`g${r.id}`} className="px-2 pb-2 text-start text-xs font-normal">Good</th>, <th key={`x${r.id}`} className="px-2 pb-2 text-start text-xs font-normal">Rejected</th>])}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {people.map((p) => (
                  <tr key={p.id} data-testid={`production-row-${p.id}`}>
                    <td className="px-4 py-2 font-medium whitespace-nowrap">{p.name}
                      {p.pay_basis === 'piece' && <span className="ms-2"><Badge tone="bg-blue-100 text-blue-700">Piece</Badge></span>}</td>
                    {rates.map((r) => {
                      const k = `${p.id}-${r.id}`
                      const c = cells[k] || { q: '', r: '' }
                      return [
                        <td key={`g${k}`} className="px-2 py-2"><input type="number" min="0" step="any" className="input py-1 w-20" aria-label={`Good ${r.code} for ${p.name}`} value={c.q} onChange={(e) => setCell(k, 'q', e.target.value)} /></td>,
                        <td key={`x${k}`} className="px-2 py-2"><input type="number" min="0" step="any" className="input py-1 w-20" aria-label={`Rejected ${r.code} for ${p.name}`} value={c.r} onChange={(e) => setCell(k, 'r', e.target.value)} /></td>,
                      ]
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </div>
  )
}

/* ─────────────────────────────────────── Operations (piece rates) */
function Operations() {
  const qc = useQueryClient()
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['sf-rates'], queryFn: () => api.get('/api/shopfloor/piece-rates').then((r) => r.data) })
  const blank = { code: '', name: '', unit: 'piece', rate: '', target: '', incentive: '' }
  const [form, setForm] = useState(blank)
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const refresh = () => { qc.invalidateQueries({ queryKey: ['sf-rates'] }); qc.invalidateQueries({ queryKey: ['sf-production'] }) }
  const add = useMutation({
    mutationFn: (b) => api.post('/api/shopfloor/piece-rates', b).then((r) => r.data),
    onSuccess: (r) => { refresh(); toast.success(`Operation ${r.code} added`); setForm(blank); setErrors({}) },
    onError: (e) => serverErrors(e, ['code', 'name', 'unit', 'rate'], 'Could not add the operation', setErrors),
  })
  const toggle = useMutation({
    mutationFn: ({ id, is_active }) => api.put(`/api/shopfloor/piece-rates/${id}`, { is_active }).then((r) => r.data),
    onSuccess: refresh,
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">Each operation's rate a good piece (piece-rate workers), the day's target, and the incentive a good piece above the target (everyone else).</p>
      <form className="card p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_2fr_1fr_1fr_1fr_1fr_auto] items-start" data-testid="rate-form" noValidate
        onSubmit={(e) => {
          e.preventDefault()
          const errs = checkForm({ ...form, code: form.code.trim(), name: form.name.trim() }, RATE_RULES)
          if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
          add.mutate({ code: form.code, name: form.name, unit: form.unit || 'piece', rate: num(form.rate),
            target_per_day: form.target === '' ? null : Number(form.target), incentive_rate: form.incentive === '' ? null : Number(form.incentive) })
        }}>
        <div className="min-w-0"><label className="label label-req" htmlFor="op-code">Code</label><input id="op-code" className="input" maxLength={30} placeholder="WLD-01" value={form.code} onChange={set('code')} {...invalidProps('op-code', errors.code)} /><Msg id="op-code" text={errors.code} /></div>
        <div className="min-w-0"><label className="label label-req" htmlFor="op-name">Operation</label><input id="op-name" className="input" maxLength={120} placeholder="e.g. Frame welding" value={form.name} onChange={set('name')} {...invalidProps('op-name', errors.name)} /><Msg id="op-name" text={errors.name} /></div>
        <div className="min-w-0"><label className="label" htmlFor="op-unit">Unit</label><input id="op-unit" className="input" maxLength={20} value={form.unit} onChange={set('unit')} {...invalidProps('op-unit', errors.unit)} /><Msg id="op-unit" text={errors.unit} /></div>
        <div className="min-w-0"><label className="label label-req" htmlFor="op-rate">Rate</label><input id="op-rate" type="number" min="0" step="0.01" inputMode="decimal" className="input" value={form.rate} onChange={set('rate')} {...invalidProps('op-rate', errors.rate)} /><Msg id="op-rate" text={errors.rate} /></div>
        <div className="min-w-0"><label className="label" htmlFor="op-target">Target a Day</label><input id="op-target" type="number" min="0" step="any" inputMode="decimal" className="input" value={form.target} onChange={set('target')} {...invalidProps('op-target', errors.target)} /><Msg id="op-target" text={errors.target} /></div>
        <div className="min-w-0"><label className="label" htmlFor="op-incentive">Incentive a Piece</label><input id="op-incentive" type="number" min="0" step="0.01" inputMode="decimal" className="input" value={form.incentive} onChange={set('incentive')} {...invalidProps('op-incentive', errors.incentive)} /><Msg id="op-incentive" text={errors.incentive} /></div>
        <button className="btn-primary lg:mt-6 justify-center" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add</button>
      </form>
      {isLoading ? <LoadingSpinner /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[720px]" data-testid="rates-table">
            <thead className="table-head"><tr>{['Code', 'Operation', 'Unit', 'Rate', 'Target a Day', 'Incentive Above Target', 'Active'].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.length === 0 && <tr><td colSpan={7}><EmptyState icon={Settings2} title="No Operations Yet" text="Add one above." compact /></td></tr>}
              {rows.map((r) => (
                <tr key={r.id} className={r.is_active ? '' : 'text-slate-400'}>
                  <td className="px-4 py-3 font-medium">{r.code}</td><td className="px-4 py-3">{r.name}</td><td className="px-4 py-3">{r.unit}</td>
                  <td className="px-4 py-3">{money(r.rate, 'INR')}</td>
                  <td className="px-4 py-3">{r.target_per_day ?? '—'}</td>
                  <td className="px-4 py-3">{r.incentive_rate != null ? money(r.incentive_rate, 'INR') : '—'}</td>
                  <td className="px-4 py-3"><input type="checkbox" aria-label={`Active ${r.code}`} checked={r.is_active} onChange={(e) => toggle.mutate({ id: r.id, is_active: e.target.checked })} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Lines and staffing */
function Staffing({ isHR }) {
  const { data: locations = [] } = useLocations(isHR)
  const [day, setDay] = useState(iso(new Date()))
  const [site, setSite] = useState('')
  const { data, isLoading } = useQuery({
    queryKey: ['sf-staffing', day, site],
    queryFn: () => api.get(`/api/shopfloor/staffing?date=${day}${site ? `&location_id=${site}` : ''}`).then((r) => r.data),
  })
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <h3 className="font-semibold text-slate-800 flex-1">Staffing</h3>
        <div><label className="label" htmlFor="st-date">Date</label><input id="st-date" type="date" className="input py-1.5" value={day} onChange={(e) => setDay(e.target.value)} /></div>
        {isHR && (
          <div><label className="label" htmlFor="st-site">Site</label>
            <select id="st-site" className="input py-1.5" value={site} onChange={(e) => setSite(e.target.value)}>
              <option value="">All sites</option>{locations.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select></div>
        )}
      </div>
      {isLoading ? <LoadingSpinner /> : !data?.lines?.length ? <p className="text-sm text-slate-400">No active lines.</p> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data.lines.map((l) => (
            <div key={l.line_id} className="card p-4 space-y-2 text-sm" data-testid={`staffing-${l.line_id}`}>
              <div className="flex items-center gap-2">
                <p className="flex-1 font-semibold text-slate-900">{l.line}</p>
                <span className="text-lg font-semibold tabular-nums">{l.present} / {l.headcount || l.members}</span>
              </div>
              {l.ok ? <p className="flex items-center gap-1 text-green-700 font-medium"><CheckCircle2 size={14} /> Fully staffed</p> : (
                <ul className="space-y-0.5 text-red-600">
                  {l.gaps.map((g) => <li key={g} className="flex gap-1"><AlertTriangle size={13} className="mt-0.5 shrink-0" />{g}</li>)}
                </ul>
              )}
              {l.requirements.length > 0 && (
                <ul className="space-y-0.5 text-slate-600">
                  {l.requirements.map((r) => (
                    <li key={`${r.skill_id}-${r.min_level}`} className={r.have < r.need ? 'text-red-600' : ''}>{r.skill} level {r.min_level}+: {r.have} of {r.need}</li>
                  ))}
                </ul>
              )}
              <p className="text-xs text-slate-500"><span className="font-medium text-slate-700">Present:</span> {l.present_names.join(', ') || '—'}</p>
              <p className="text-xs text-slate-500"><span className="font-medium text-slate-700">Absent:</span> {l.absent_names.join(', ') || '—'}</p>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

function LinesAdmin() {
  const qc = useQueryClient()
  const { data: lines = [], isLoading } = useLines()
  const { data: locations = [] } = useLocations(true)
  const { data: sk } = useSkills()
  const skills = (sk?.skills || []).filter((s) => s.is_active)
  const skillName = (id) => sk?.skills?.find((s) => s.id === id)?.name || '?'
  const blank = { name: '', location_id: '', headcount: '0', requirements: [] }
  const [form, setForm] = useState(blank)
  const [errors, setErrors] = useState({})
  const setReq = (i, k, v) => setForm({ ...form, requirements: form.requirements.map((r, j) => (j === i ? { ...r, [k]: v } : r)) })
  const add = useMutation({
    mutationFn: (b) => api.post('/api/shopfloor/lines', b).then((r) => r.data),
    onSuccess: (l) => { qc.invalidateQueries({ queryKey: ['sf-lines'] }); qc.invalidateQueries({ queryKey: ['sf-staffing'] }); toast.success(`Line ${l.name} added`); setForm(blank); setErrors({}) },
    onError: (e) => serverErrors(e, ['name', 'location_id', 'headcount'], 'Could not add the line', setErrors),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ ...form, name: form.name.trim() }, LINE_RULES)
    form.requirements.forEach((r, i) => {
      if (!r.skill_id) errs[`req-${i}-skill`] = 'Choose a skill'
      const c = Number(r.count)
      if (r.count === '' || !Number.isInteger(c) || c < 1 || c > 200) errs[`req-${i}-count`] = '1 to 200'
    })
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    add.mutate({ name: form.name, location_id: form.location_id ? Number(form.location_id) : null, headcount: num(form.headcount),
      requirements: form.requirements.filter((r) => r.skill_id).map((r) => ({ skill_id: Number(r.skill_id), min_level: Number(r.min_level), count: Number(r.count || 1) })) })
  }
  return (
    <section className="space-y-3">
      <h3 className="font-semibold text-slate-800">Lines</h3>
      {isLoading ? <LoadingSpinner /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[640px]" data-testid="lines-table">
            <thead className="table-head"><tr>{['Line', 'Site', 'Headcount', 'Members', 'Needs', 'Active'].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {lines.length === 0 && <tr><td colSpan={6}><EmptyState icon={Users} title="No Lines Yet" text="Add a production line below." compact /></td></tr>}
              {lines.map((l) => (
                <tr key={l.id} className={l.is_active ? '' : 'text-slate-400'}>
                  <td className="px-4 py-3 font-medium">{l.name}</td><td className="px-4 py-3">{l.location || '—'}</td>
                  <td className="px-4 py-3">{l.headcount}</td><td className="px-4 py-3">{l.members}</td>
                  <td className="px-4 py-3 text-slate-600">{l.requirements.map((r) => `${skillName(r.skill_id)} level ${r.min_level}+ × ${r.count}`).join(' · ') || '—'}</td>
                  <td className="px-4 py-3">{l.is_active ? 'Yes' : 'No'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="line-form">
        <div className="grid gap-3 md:grid-cols-3">
          <div className="min-w-0"><label className="label label-req" htmlFor="ln-name">Line Name</label><input id="ln-name" className="input" maxLength={100} placeholder="e.g. Assembly A" value={form.name}
            onChange={(e) => { setForm({ ...form, name: e.target.value }); setErrors((er) => ({ ...er, name: undefined })) }} {...invalidProps('ln-name', errors.name)} /><Msg id="ln-name" text={errors.name} /></div>
          <div><label className="label" htmlFor="ln-site">Site</label>
            <select id="ln-site" className="input" value={form.location_id} onChange={(e) => setForm({ ...form, location_id: e.target.value })}>
              <option value="">—</option>{locations.filter((l) => l.is_active !== false).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select></div>
          <div className="min-w-0"><label className="label" htmlFor="ln-headcount">Headcount</label><input id="ln-headcount" type="number" min="0" max="1000" step="1" inputMode="numeric" className="input" value={form.headcount}
            onChange={(e) => { setForm({ ...form, headcount: e.target.value }); setErrors((er) => ({ ...er, headcount: undefined })) }} {...invalidProps('ln-headcount', errors.headcount)} /><Msg id="ln-headcount" text={errors.headcount} /></div>
        </div>
        {form.requirements.map((r, i) => (
          <div key={i} className="grid grid-cols-[2fr_1fr_1fr_auto] gap-2 items-start">
            <div className="min-w-0"><select id={`req-${i}-skill`} aria-label={`Requirement ${i + 1} skill`} className="input py-1" value={r.skill_id} onChange={(e) => { setReq(i, 'skill_id', e.target.value); setErrors((er) => ({ ...er, [`req-${i}-skill`]: undefined })) }} {...invalidProps(`req-${i}-skill`, errors[`req-${i}-skill`])}>
              <option value="">Skill…</option>{skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select><Msg id={`req-${i}-skill`} text={errors[`req-${i}-skill`]} /></div>
            <select aria-label={`Requirement ${i + 1} min level`} className="input py-1" value={r.min_level} onChange={(e) => setReq(i, 'min_level', e.target.value)}>
              {[1, 2, 3, 4].map((n) => <option key={n} value={n}>Level {n}+</option>)}
            </select>
            <div className="min-w-0"><input id={`req-${i}-count`} aria-label={`Requirement ${i + 1} count`} type="number" min="1" max="200" step="1" inputMode="numeric" className="input py-1" value={r.count}
              onChange={(e) => { setReq(i, 'count', e.target.value); setErrors((er) => ({ ...er, [`req-${i}-count`]: undefined })) }} {...invalidProps(`req-${i}-count`, errors[`req-${i}-count`])} /><Msg id={`req-${i}-count`} text={errors[`req-${i}-count`]} /></div>
            <button type="button" className="p-1 text-slate-400 hover:text-red-600" aria-label={`Remove requirement ${i + 1}`} onClick={() => setForm({ ...form, requirements: form.requirements.filter((_, j) => j !== i) })}><X size={14} /></button>
          </div>
        ))}
        <div className="flex flex-wrap gap-2 justify-end">
          <button type="button" className="btn-secondary text-xs" onClick={() => setForm({ ...form, requirements: [...form.requirements, { skill_id: '', min_level: '2', count: '1' }] })}><Plus size={13} /> Add Requirement</button>
          <button className="btn-primary" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add Line</button>
        </div>
      </form>
    </section>
  )
}

function LinesStaffing({ isHR }) {
  return (
    <div className="space-y-6">
      <p className="text-sm text-slate-500">Who is in today on each line (a check-in counts), against its headcount and the skills it needs. A skill whose certificate has lapsed does not count.</p>
      <Staffing isHR={isHR} />
      {isHR && <LinesAdmin />}
    </div>
  )
}

/* ─────────────────────────────────────── Skills matrix */
function SkillCell({ person, skill, cell, levels, onSave }) {
  const [level, setLevel] = useState(String(cell?.level || 0))
  const [until, setUntil] = useState(cell?.certified_until || '')
  useEffect(() => { setLevel(String(cell?.level || 0)); setUntil(cell?.certified_until || '') }, [cell?.level, cell?.certified_until])
  return (
    <div className="flex items-center gap-1">
      <select className="input py-1 w-20 text-xs" aria-label={`${skill.name} level of ${person.name}`} value={level}
        onChange={(e) => { setLevel(e.target.value); onSave({ level: Number(e.target.value), certified_until: until || null }) }}>
        <option value="0">—</option>
        {Object.entries(levels).map(([k, v]) => <option key={k} value={k} title={v}>{k} · {v}</option>)}
      </select>
      {skill.needs_certificate && (
        <input type="date" className="input py-1 w-36 text-xs" aria-label={`${skill.name} valid until for ${person.name}`} value={until}
          onChange={(e) => { const v = e.target.value; setUntil(v); if (Number(level) > 0 && /^\d{4}-\d{2}-\d{2}$/.test(v)) onSave({ level: Number(level), certified_until: v }) }} />
      )}
    </div>
  )
}

function Skills({ isHR }) {
  const qc = useQueryClient()
  const { data: lines = [] } = useLines()
  const { data: sk, isLoading: skLoading } = useSkills()
  const [lineId, setLineId] = useState('')
  const matrix = useQuery({
    queryKey: ['sf-matrix', lineId], refetchOnWindowFocus: false,
    queryFn: () => api.get(`/api/shopfloor/skills/matrix${lineId ? `?line_id=${lineId}` : ''}`).then((r) => r.data),
  })
  const expiring = useQuery({ queryKey: ['sf-expiring'], queryFn: () => api.get('/api/shopfloor/skills/expiring').then((r) => r.data) })
  const [form, setForm] = useState({ name: '', category: '', needs_certificate: false })
  const [errors, setErrors] = useState({})
  const addSkill = useMutation({
    mutationFn: (b) => api.post('/api/shopfloor/skills', b).then((r) => r.data),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ['sf-skills'] }); toast.success(`Skill ${s.name} added`); setForm({ name: '', category: '', needs_certificate: false }); setErrors({}) },
    onError: (e) => serverErrors(e, ['name', 'category'], 'Could not add the skill', setErrors),
  })
  const setCell = useMutation({
    mutationFn: (b) => api.put('/api/shopfloor/skills/matrix', b).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sf-matrix'] }); qc.invalidateQueries({ queryKey: ['sf-expiring'] }); qc.invalidateQueries({ queryKey: ['sf-staffing'] }); toast.success('Skill saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const skills = (sk?.skills || []).filter((s) => s.is_active)
  const levels = sk?.levels || {}
  const cells = useMemo(() => {
    const m = {}
    ;(matrix.data?.cells || []).forEach((c) => { m[`${c.employee_id}-${c.skill_id}`] = c })
    return m
  }, [matrix.data])
  return (
    <div className="space-y-6">
      <p className="text-sm text-slate-500">Levels: {Object.entries(levels).map(([k, v]) => `${k} ${v}`).join(' · ')}. A skill that needs a certificate also needs its valid-until date; once it lapses the skill no longer counts for staffing.</p>
      {isHR && (
        <form className="card p-4 grid gap-3 md:grid-cols-[2fr_2fr_auto_auto] items-start" data-testid="skill-form" noValidate
          onSubmit={(e) => {
            e.preventDefault()
            const errs = checkForm({ ...form, name: form.name.trim() }, SKILL_RULES)
            if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
            addSkill.mutate({ name: form.name, category: form.category || null, needs_certificate: form.needs_certificate }) }}>
          <div className="min-w-0"><label className="label label-req" htmlFor="sk-name">Skill</label><input id="sk-name" className="input" maxLength={100} placeholder="e.g. Welding" value={form.name}
            onChange={(e) => { setForm({ ...form, name: e.target.value }); setErrors((er) => ({ ...er, name: undefined })) }} {...invalidProps('sk-name', errors.name)} /><Msg id="sk-name" text={errors.name} /></div>
          <div className="min-w-0"><label className="label" htmlFor="sk-category">Category</label><input id="sk-category" className="input" maxLength={60} placeholder="e.g. Fabrication" value={form.category}
            onChange={(e) => { setForm({ ...form, category: e.target.value }); setErrors((er) => ({ ...er, category: undefined })) }} {...invalidProps('sk-category', errors.category)} /><Msg id="sk-category" text={errors.category} /></div>
          <label className="flex items-center gap-2 text-sm md:mt-7" htmlFor="sk-cert">
            <input id="sk-cert" type="checkbox" checked={form.needs_certificate} onChange={(e) => setForm({ ...form, needs_certificate: e.target.checked })} /> Needs a certificate</label>
          <button className="btn-primary" disabled={addSkill.isPending}>{addSkill.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add Skill</button>
        </form>
      )}
      <section className="space-y-2">
        <div className="flex flex-wrap items-end gap-3">
          <h3 className="font-semibold text-slate-800 flex-1">Skills Matrix</h3>
          <LineSelect id="sk-line" value={lineId} onChange={setLineId} lines={lines} />
        </div>
        {skLoading || matrix.isLoading ? <LoadingSpinner /> : !skills.length ? <div className="card"><EmptyState icon={GraduationCap} title="No Skills Yet" text={isHR ? 'Add one above.' : 'HR adds the skills.'} compact /></div>
          : !matrix.data?.people?.length ? <div className="card"><EmptyState icon={Users} title="No One Here" text="Choose another line." compact /></div> : (
            <div className="card overflow-x-auto">
              <table className="w-full text-sm" data-testid="skills-matrix">
                <thead className="table-head"><tr>
                  <th className="px-4 py-3 text-start font-medium">Person</th>
                  {skills.map((s) => <th key={s.id} className="px-2 py-3 text-start font-medium whitespace-nowrap">{s.name}{s.needs_certificate && <span className="ms-1 text-xs font-normal text-amber-700">(cert.)</span>}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {matrix.data.people.map((p) => (
                    <tr key={p.id}>
                      <td className="px-4 py-2 font-medium whitespace-nowrap">{p.name}</td>
                      {skills.map((s) => (
                        <td key={s.id} className="px-2 py-2">
                          <SkillCell person={p} skill={s} cell={cells[`${p.id}-${s.id}`]} levels={levels}
                            onSave={(v) => setCell.mutate({ employee_id: p.id, skill_id: s.id, ...v })} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </section>
      <section className="space-y-2">
        <h3 className="font-semibold text-slate-800">Certificates Expiring in 30 Days</h3>
        {expiring.isLoading ? <LoadingSpinner /> : !expiring.data?.length ? <p className="text-sm text-slate-400">None.</p> : (
          <div className="card divide-y divide-slate-100" data-testid="expiring-list">
            {expiring.data.map((x) => (
              <div key={`${x.employee_id}-${x.skill}`} className="flex flex-wrap items-center gap-3 p-3 text-sm">
                <span className="flex-1"><span className="font-medium">{x.name}</span> · {x.skill}</span>
                <span className="text-slate-600">{x.certified_until}</span>
                {x.days_left < 0 ? <Badge tone="bg-red-100 text-red-700">expired {-x.days_left} day(s) ago</Badge>
                  : <Badge tone="bg-amber-100 text-amber-800">{x.days_left} day(s) left</Badge>}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────── Canteen */
function Canteen() {
  const qc = useQueryClient()
  const { data: people = [], isLoading: peopleLoading } = usePeople(true)
  const [day, setDay] = useState(iso(new Date()))
  const [meal, setMeal] = useState('lunch')
  const [price, setPrice] = useState('')
  const [ticked, setTicked] = useState(new Set())
  const [search, setSearch] = useState('')
  const [ym, setYm] = useState(() => { const d = new Date(); return { year: d.getFullYear(), month: d.getMonth() + 1 } })
  const [priceErr, setPriceErr] = useState('')
  const [yearText, setYearText] = useState(() => String(new Date().getFullYear()))
  const yearOk = /^\d{4}$/.test(yearText) && Number(yearText) >= 2000 && Number(yearText) <= 2100
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['sf-canteen', day, meal], refetchOnWindowFocus: false,
    queryFn: () => api.get(`/api/shopfloor/canteen?date=${day}&meal=${meal}`).then((r) => r.data),
  })
  useEffect(() => {
    if (!data) return
    setTicked(new Set(data.employee_ids))
    if (data.price != null) setPrice(String(data.price))
  }, [data])
  const month = useQuery({ queryKey: ['sf-canteen-month', ym], enabled: yearOk,
    queryFn: () => api.get(`/api/shopfloor/canteen/month?year=${ym.year}&month=${ym.month}`).then((r) => r.data) })
  const saveDay = () => {
    const p = price.trim()
    if (p === '' || Number.isNaN(Number(p)) || Number(p) < 0 || Number(p) > 100000) {
      setPriceErr(p === '' ? 'Price a Meal is required' : 'A price from 0 to 100,000')
      document.getElementById('canteen-price')?.focus()
      return
    }
    const removing = (data?.employee_ids || []).filter((id) => !ticked.has(id)).length
    if (removing && !window.confirm(`${removing} ${removing === 1 ? 'person is' : 'people are'} taken off this meal's list for ${day}. Save?`)) return
    save.mutate({ date: day, meal, price: Number(p), employee_ids: [...ticked] })
  }
  const save = useMutation({
    mutationFn: (b) => api.put('/api/shopfloor/canteen', b).then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['sf-canteen'] }); qc.invalidateQueries({ queryKey: ['sf-canteen-month'] }); toast.success(`Canteen saved: ${r.count} meals`) },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const shownPeople = people.filter((p) => !search || (p.name || '').toLowerCase().includes(search.toLowerCase()))
  const allTicked = shownPeople.length > 0 && shownPeople.every((p) => ticked.has(p.id))
  const toggle = (id) => setTicked((t) => { const n = new Set(t); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const selectAll = () => setTicked((t) => { const n = new Set(t); shownPeople.forEach((p) => (allTicked ? n.delete(p.id) : n.add(p.id))); return n })
  return (
    <div className="space-y-6">
      <p className="text-sm text-slate-500">Tick everyone who had the meal; saving replaces that day's list for the meal. The meals are deducted with that month's payroll.</p>
      <div className="card p-4 grid gap-3 md:grid-cols-[1fr_1fr_1fr_auto] items-end">
        <div><label className="label" htmlFor="canteen-date">Date</label><input id="canteen-date" type="date" className="input" value={day} onChange={(e) => setDay(e.target.value)} /></div>
        <div><label className="label" htmlFor="canteen-meal">Meal</label>
          <select id="canteen-meal" className="input" value={meal} onChange={(e) => setMeal(e.target.value)}>{MEALS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        <div><label className="label label-req" htmlFor="canteen-price">Price a Meal</label><input id="canteen-price" type="number" min="0" max="100000" step="0.01" inputMode="decimal" className="input" required value={price}
          onChange={(e) => { setPrice(e.target.value); setPriceErr('') }} {...invalidProps('canteen-price', priceErr)} /><Msg id="canteen-price" text={priceErr} /></div>
        <button className="btn-primary" disabled={save.isPending || isLoading || isError} onClick={saveDay}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save'}</button>
      </div>
      <section className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-0 sm:min-w-[200px]">
            <Search size={14} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input aria-label="Search employees" className="input ps-8 py-1.5" placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <button type="button" className="btn-secondary text-xs" onClick={selectAll}>{allTicked ? <X size={13} /> : <Check size={13} />} {allTicked ? 'Clear All' : 'Select All'}</button>
          <span className="text-sm text-slate-500" data-testid="canteen-count">{ticked.size} ticked</span>
        </div>
        {peopleLoading || isLoading ? <LoadingSpinner /> : isError ? <LoadError error={error} onRetry={refetch} retrying={isFetching} compact testId="canteen-load-error" /> : (
          <div className="relative card p-2 grid gap-1 sm:grid-cols-2 lg:grid-cols-3 max-h-96 overflow-y-auto" data-testid="canteen-list">
            {shownPeople.length === 0 && <p className="p-2 text-sm text-slate-400">No one found.</p>}
            {shownPeople.map((p) => (
              <label key={p.id} className="flex items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-slate-50 cursor-pointer">
                <input type="checkbox" checked={ticked.has(p.id)} onChange={() => toggle(p.id)} /> {p.name}
              </label>
            ))}
          </div>
        )}
      </section>
      <section className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold text-slate-800">Month Summary</h3>
          <div className="flex gap-2">
            <select aria-label="Month" className="input w-36 py-1.5" value={ym.month} onChange={(e) => setYm({ ...ym, month: Number(e.target.value) })}>
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
            <input aria-label="Year" type="number" min="2000" max="2100" className="input w-24 py-1.5" value={yearText}
              onChange={(e) => { const v = e.target.value; setYearText(v); if (/^\d{4}$/.test(v) && Number(v) >= 2000 && Number(v) <= 2100) setYm({ ...ym, year: Number(v) }) }}
              {...invalidProps('canteen-year', yearOk ? '' : 'x')} id="canteen-year" />
          </div>
        </div>
        {!yearOk && <p id="canteen-year-error" className="field-error" role="alert">Pick a year from 2000 to 2100</p>}
        <p className="text-xs text-slate-500">Deducted with that month's payroll.</p>
        {month.isLoading ? <LoadingSpinner /> : month.isError ? <LoadError error={month.error} onRetry={month.refetch} compact testId="canteen-month-error" /> : !month.data ? null : (
          <div className="card overflow-x-auto">
            <table className="w-full text-sm" data-testid="canteen-month">
              <thead className="table-head"><tr>{['Employee', 'Meals', 'Amount'].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {month.data.rows.length === 0 && <tr><td colSpan={3} className="px-4 py-3 text-slate-400">No meals this month.</td></tr>}
                {month.data.rows.map((r) => (
                  <tr key={r.employee_id}><td className="px-4 py-3 font-medium">{r.name}</td><td className="px-4 py-3">{r.meals}</td><td className="px-4 py-3">{money(r.amount, r.currency || 'INR')}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────── Safety: incidents and PPE */
function SafetySummary({ data }) {
  const kinds = KINDS.filter(([k]) => data.this_month?.[k])
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3" data-testid="safety-summary">
      <div className="card p-3">
        <p className="text-xs text-slate-500">Days since the last lost-time injury</p>
        {data.days_since_lost_time == null ? <p className="text-sm font-semibold text-green-700">No lost-time injury recorded</p>
          : <p className="text-2xl font-semibold text-slate-900" data-testid="days-since-lti">{data.days_since_lost_time}</p>}
      </div>
      <div className="card p-3">
        <p className="text-xs text-slate-500">Incidents this month</p>
        {kinds.length === 0 ? <p className="text-sm text-slate-400">None</p> : (
          <ul className="text-sm text-slate-700">{kinds.map(([k, l]) => <li key={k}>{l}: <span className="font-semibold">{data.this_month[k]}</span></li>)}</ul>
        )}
      </div>
      <div className="card p-3"><p className="text-xs text-slate-500">Open incidents</p><p className="text-2xl font-semibold text-slate-900">{data.open}</p></div>
      <div className="card p-3"><p className="text-xs text-slate-500">Days lost this month</p><p className="text-2xl font-semibold text-slate-900">{data.days_lost_this_month}</p></div>
    </div>
  )
}

function IncidentForm({ isHR, people, lines }) {
  const qc = useQueryClient()
  const { data: locations = [] } = useLocations(isHR)
  const blank = { occurred_at: nowLocal(), kind: 'near_miss', location_id: '', line_id: '', description: '', actions: '', people: [], days_lost: '0' }
  const [form, setForm] = useState(blank)
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const report = useMutation({
    mutationFn: (b) => api.post('/api/shopfloor/incidents', b).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sf-incidents'] }); qc.invalidateQueries({ queryKey: ['sf-safety'] }); toast.success('Incident reported'); setForm({ ...blank, occurred_at: nowLocal() }); setErrors({}) },
    onError: (e) => serverErrors(e, ['occurred_at', 'description', 'actions', 'days_lost'], 'Could not report the incident', setErrors),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ ...form, description: form.description.trim() }, INCIDENT_RULES)
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    report.mutate({ occurred_at: form.occurred_at, kind: form.kind, location_id: form.location_id ? Number(form.location_id) : null,
      line_id: form.line_id ? Number(form.line_id) : null, description: form.description, actions: form.actions || null,
      people: form.people.map(Number), days_lost: num(form.days_lost) })
  }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="incident-form">
      <h3 className="font-semibold text-slate-800 flex items-center gap-2"><ShieldAlert size={16} /> Report an Incident</h3>
      <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
        <div className="min-w-0"><label className="label label-req" htmlFor="inc-when">When</label><input id="inc-when" type="datetime-local" className="input" value={form.occurred_at} onChange={set('occurred_at')} {...invalidProps('inc-when', errors.occurred_at)} /><Msg id="inc-when" text={errors.occurred_at} /></div>
        <div><label className="label" htmlFor="inc-kind">Kind</label>
          <select id="inc-kind" className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        {isHR && (
          <div><label className="label" htmlFor="inc-site">Site</label>
            <select id="inc-site" className="input" value={form.location_id} onChange={(e) => setForm({ ...form, location_id: e.target.value })}>
              <option value="">Reporter's site</option>{locations.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select></div>
        )}
        <div><label className="label" htmlFor="inc-line">Line</label>
          <select id="inc-line" className="input" value={form.line_id} onChange={(e) => setForm({ ...form, line_id: e.target.value })}>
            <option value="">—</option>{lines.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select></div>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <div className="min-w-0"><label className="label label-req" htmlFor="inc-desc">What Happened</label><textarea id="inc-desc" className="input" rows={3} maxLength={4000} value={form.description} onChange={set('description')} {...invalidProps('inc-desc', errors.description)} /><Msg id="inc-desc" text={errors.description} /></div>
        <div className="min-w-0"><label className="label" htmlFor="inc-actions">Actions Taken</label><textarea id="inc-actions" className="input" rows={3} maxLength={4000} value={form.actions} onChange={set('actions')} {...invalidProps('inc-actions', errors.actions)} /><Msg id="inc-actions" text={errors.actions} /></div>
      </div>
      <div className="grid gap-3 md:grid-cols-[3fr_1fr] items-start">
        <div><label className="label" htmlFor="inc-people">People Involved</label>
          <select id="inc-people" multiple className="input h-28" value={form.people} onChange={(e) => setForm({ ...form, people: [...e.target.selectedOptions].map((o) => o.value) })}>
            {people.map((p) => <option key={p.id} value={String(p.id)}>{p.name}</option>)}
          </select></div>
        <div className="min-w-0"><label className="label" htmlFor="inc-days">Days Lost</label><input id="inc-days" type="number" min="0" max="3650" step="0.5" inputMode="decimal" className="input" value={form.days_lost} onChange={set('days_lost')} {...invalidProps('inc-days', errors.days_lost)} /><Msg id="inc-days" text={errors.days_lost} /></div>
      </div>
      <div className="flex justify-end"><button className="btn-primary" disabled={report.isPending}>{report.isPending ? <Loader2 size={15} className="animate-spin" /> : <ShieldAlert size={15} />} Report</button></div>
    </form>
  )
}

function PPEForm({ people }) {
  const qc = useQueryClient()
  const blank = { employee_id: '', item: '', size: '', quantity: '1', issued_on: iso(new Date()), replace_by: '' }
  const [form, setForm] = useState(blank)
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const issue = useMutation({
    mutationFn: (b) => api.post('/api/shopfloor/ppe', b).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sf-safety'] }); qc.invalidateQueries({ queryKey: ['sf-ppe'] }); toast.success('PPE issued'); setForm({ ...blank, employee_id: form.employee_id }); setErrors({}) },
    onError: (e) => serverErrors(e, ['employee_id', 'item', 'size', 'quantity', 'issued_on', 'replace_by'], 'Could not issue the PPE', setErrors),
  })
  return (
    <form className="card p-4 space-y-3" data-testid="ppe-form" noValidate
      onSubmit={(e) => {
        e.preventDefault()
        const errs = checkForm({ ...form, item: form.item.trim() }, PPE_RULES)
        if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
        issue.mutate({ employee_id: Number(form.employee_id), item: form.item, size: form.size || null, quantity: Number(form.quantity || 1), issued_on: form.issued_on, replace_by: form.replace_by || null }) }}>
      <h3 className="font-semibold text-slate-800 flex items-center gap-2"><HardHat size={16} /> Issue PPE</h3>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_2fr_1fr_1fr_1.3fr_1.3fr_auto] items-start">
        <div className="min-w-0"><label className="label label-req" htmlFor="ppe-emp">Employee</label>
          <select id="ppe-emp" className="input" value={form.employee_id} onChange={set('employee_id')} {...invalidProps('ppe-emp', errors.employee_id)}>
            <option value="">Select…</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select><Msg id="ppe-emp" text={errors.employee_id} /></div>
        <div className="min-w-0"><label className="label label-req" htmlFor="ppe-item">Item</label>
          <input id="ppe-item" className="input" list="ppe-items" maxLength={60} value={form.item} onChange={set('item')} {...invalidProps('ppe-item', errors.item)} />
          <datalist id="ppe-items">{PPE_ITEMS.map((i) => <option key={i} value={i} />)}</datalist><Msg id="ppe-item" text={errors.item} /></div>
        <div className="min-w-0"><label className="label" htmlFor="ppe-size">Size</label><input id="ppe-size" className="input" maxLength={20} value={form.size} onChange={set('size')} {...invalidProps('ppe-size', errors.size)} /><Msg id="ppe-size" text={errors.size} /></div>
        <div className="min-w-0"><label className="label" htmlFor="ppe-qty">Quantity</label><input id="ppe-qty" type="number" min="1" max="100" step="1" inputMode="numeric" className="input" value={form.quantity} onChange={set('quantity')} {...invalidProps('ppe-qty', errors.quantity)} /><Msg id="ppe-qty" text={errors.quantity} /></div>
        <div className="min-w-0"><label className="label label-req" htmlFor="ppe-issued">Issued On</label><input id="ppe-issued" type="date" className="input" value={form.issued_on} onChange={set('issued_on')} {...invalidProps('ppe-issued', errors.issued_on)} /><Msg id="ppe-issued" text={errors.issued_on} /></div>
        <div className="min-w-0"><label className="label" htmlFor="ppe-replace">Replace By</label><input id="ppe-replace" type="date" className="input" min={form.issued_on || undefined} value={form.replace_by} onChange={set('replace_by')} {...invalidProps('ppe-replace', errors.replace_by)} /><Msg id="ppe-replace" text={errors.replace_by} /></div>
        <button className="btn-primary lg:mt-6 justify-center" disabled={issue.isPending}>{issue.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Issue</button>
      </div>
    </form>
  )
}

function Safety({ isHR }) {
  const qc = useQueryClient()
  const { data: people = [] } = usePeople(isHR)
  const { data: lines = [] } = useLines()
  const summary = useQuery({ queryKey: ['sf-safety'], queryFn: () => api.get('/api/shopfloor/safety').then((r) => r.data) })
  const incidents = useQuery({ queryKey: ['sf-incidents'], queryFn: () => api.get('/api/shopfloor/incidents').then((r) => r.data) })
  const close = useMutation({
    mutationFn: (id) => api.put(`/api/shopfloor/incidents/${id}`, { status: 'closed' }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sf-incidents'] }); qc.invalidateQueries({ queryKey: ['sf-safety'] }); toast.success('Incident closed') },
    onError: (e) => toast.error(errorText(e, 'Could not close')),
  })
  return (
    <div className="space-y-6">
      {summary.isLoading ? <LoadingSpinner /> : !summary.data ? null : (<>
        <SafetySummary data={summary.data} />
        <section className="space-y-2">
          <h3 className="font-semibold text-slate-800">PPE Due for Replacement (Next 14 Days)</h3>
          {!summary.data.ppe_due.length ? <p className="text-sm text-slate-400">Nothing due.</p> : (
            <div className="card divide-y divide-slate-100" data-testid="ppe-due">
              {summary.data.ppe_due.map((p) => (
                <div key={p.id} className="flex flex-wrap items-center gap-3 p-3 text-sm">
                  <span className="flex-1 min-w-0 [overflow-wrap:anywhere]"><span className="font-medium">{p.name}</span> · {p.item}</span>
                  <span className="text-slate-600">{p.replace_by}</span>
                  {p.overdue ? <Badge tone="bg-red-100 text-red-700">overdue</Badge> : <Badge tone="bg-amber-100 text-amber-800">due</Badge>}
                </div>
              ))}
            </div>
          )}
        </section>
      </>)}
      <IncidentForm isHR={isHR} people={people} lines={lines} />
      <section className="space-y-2">
        <h3 className="font-semibold text-slate-800">Incidents</h3>
        {incidents.isLoading ? <LoadingSpinner /> : !incidents.data?.length ? <div className="card"><EmptyState icon={ShieldAlert} title="No Incidents Reported" text="Report one with the form above." compact /></div> : (
          <div className="card divide-y divide-slate-100" data-testid="incidents-list">
            {incidents.data.map((i) => (
              <div key={i.id} className="p-3 text-sm space-y-1" data-testid={`incident-${i.id}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-slate-900">{i.kind_label}</span>
                  <span className="text-slate-500">{i.occurred_at.replace('T', ' ').slice(0, 16)}{i.location ? ` · ${i.location}` : ''}{i.days_lost ? ` · ${i.days_lost} day(s) lost` : ''}</span>
                  <span className="flex-1" />
                  <Badge tone={i.status === 'open' ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-600'}>{i.status}</Badge>
                  {isHR && i.status === 'open' && (
                    <button className="btn-secondary text-xs" aria-label={`Close incident ${i.id}`} disabled={close.isPending} onClick={() => close.mutate(i.id)}><Check size={13} /> Close</button>
                  )}
                </div>
                <p className="text-slate-700 [overflow-wrap:anywhere] whitespace-pre-line">{i.description}</p>
                {i.actions && <p className="text-xs text-slate-500">Actions: {i.actions}</p>}
                {i.people.length > 0 && <p className="text-xs text-slate-500">People: {i.people.map((p) => p.name).join(', ')}</p>}
              </div>
            ))}
          </div>
        )}
      </section>
      <PPEForm people={people} />
    </div>
  )
}

/* Shop floor (Phase 7 D). Managers (supervisors) see production, staffing, skills and safety for their people; HR sees everything. */
export default function ShopFloor() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const tabs = [
    ['production', 'Production', ClipboardList],
    ...(isHR ? [['operations', 'Operations', Settings2]] : []),
    ['lines', isHR ? 'Lines & Staffing' : 'Staffing', Users],
    ['skills', 'Skills', GraduationCap],
    ...(isHR ? [['canteen', 'Canteen', UtensilsCrossed]] : []),
    ['safety', 'Safety', ShieldAlert],
  ]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'production'
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><Factory size={22} className="text-brand-600" aria-hidden="true" /> Shop Floor</h1>
        <p className="text-sm text-slate-500 mt-0.5">Daily production and piece-rate pay, line staffing against skills, the skills matrix, canteen meals and safety.</p>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist" aria-label="Shop floor">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setParams({ tab: key })}
            className={`flex shrink-0 items-center gap-1.5 px-3 py-2 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>
      {tab === 'production' && <Production />}
      {isHR && tab === 'operations' && <Operations />}
      {tab === 'lines' && <LinesStaffing isHR={isHR} />}
      {tab === 'skills' && <Skills isHR={isHR} />}
      {isHR && tab === 'canteen' && <Canteen />}
      {tab === 'safety' && <Safety isHR={isHR} />}
    </div>
  )
}
