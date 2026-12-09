import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Calculator, Plus, Pencil, Save, Loader2, ArrowUp, ArrowDown, Trash2, Eye, EyeOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorCode, errorText } from '../services/errors'
import { money } from '../services/money'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError, confirmDiscard } from '../services/validate'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import {
  CALC_LABELS, STATUTORY_CODES, useStructures, useIndianEntities, useSalaryRefresh, linesSummary, Modal, WarnBox, BreakupTable, TakeHome,
} from '../components/salaryCommon'
import { useOfferCheck, OfferMarket } from '../components/benchmarkCommon'

// The version the screen shows; the server says 412 if someone saved in between
const ifMatch = (s) => (s?.updated_at ? { headers: { 'If-Match': s.updated_at } } : undefined)

const TABS = [['structures', 'Structures'], ['calculator', 'CTC Calculator']]
const PCT = ['pct_ctc', 'pct_basic', 'pct_wages']

function useDebounced(value, ms = 400) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

function useCatalogue() {
  return useQuery({ queryKey: ['salary-catalogue'], queryFn: () => api.get('/api/salary/catalogue').then((r) => r.data), staleTime: 600_000 })
}

let seq = 0
const withKey = (c) => ({ ...c, _k: `l${++seq}`, value: c.value ?? 0 })
const isStat = (code) => STATUTORY_CODES.includes(code)
const CODE_RE = /^[a-z][a-z0-9_]{0,19}$/

// The calcs a line may take
function calcChoices(line) {
  if (isStat(line.code)) return ['statutory']
  const all = ['fixed', 'pct_ctc', 'pct_basic', 'pct_wages', 'balance']
  if (line.code === 'basic') return ['fixed', 'pct_ctc', 'balance']
  if (line.kind === 'employer') return all.filter((c) => c !== 'balance')
  return all
}

const toComponents = (lines) => lines.map(({ _k, ...c }) => {
  const employer = c.kind === 'employer'
  return {
    code: String(c.code || '').trim().toLowerCase(), label: String(c.label || '').trim(), kind: c.kind, calc: c.calc,
    value: ['balance', 'statutory'].includes(c.calc) ? 0 : Number(c.value) || 0,
    pf: employer ? false : !!c.pf, esi: employer ? false : !!c.esi, wage: employer ? false : !!c.wage, by_day: !!c.by_day,
  }
})

/* ─────────────────────────────────────────────────────────────── the line editor */

function LineRow({ line, i, last, errs, calcs, onChange, onMove, onRemove, busy }) {
  const err = (f) => errs[`components.${i}.${f}`]
  const id = (f) => `ss-line-${i}-${f}`
  const set = (f) => (e) => onChange(i, { [f]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const choices = calcChoices(line)
  const showValue = !['balance', 'statutory'].includes(line.calc)
  const employer = line.kind === 'employer'
  const cell = 'px-1.5 py-1.5 align-top'
  const name = line.label || line.code || `line ${i + 1}`
  return (
    <tr className="border-b border-slate-100" data-testid={`ss-line-${i}`}>
      <td className={cell}>
        <label htmlFor={id('code')} className="sr-only">Code of {name}</label>
        <input id={id('code')} className="input font-mono text-xs min-w-[6.5rem]" dir="ltr" maxLength={20} value={line.code} onChange={set('code')} disabled={busy}
          {...errProps(id('code'), err('code'))} />
        <FieldError id={`${id('code')}-error`} text={err('code') || errs[`components.${i}`]} />
      </td>
      <td className={cell}>
        <label htmlFor={id('label')} className="sr-only">Label of {name}</label>
        <input id={id('label')} className="input min-w-[10rem]" maxLength={60} value={line.label} onChange={set('label')} disabled={busy} {...errProps(id('label'), err('label'))} />
        <FieldError id={`${id('label')}-error`} text={err('label')} />
      </td>
      <td className={cell}>
        <label htmlFor={id('kind')} className="sr-only">Kind of {name}</label>
        <select id={id('kind')} className="input min-w-[7.5rem]" value={line.kind} onChange={set('kind')} disabled={busy || isStat(line.code) || line.code === 'basic'} {...errProps(id('kind'), err('kind'))}>
          <option value="earning">Earning (in gross)</option>
          <option value="employer">Employer (in CTC)</option>
        </select>
        <FieldError id={`${id('kind')}-error`} text={err('kind')} />
      </td>
      <td className={cell}>
        <label htmlFor={id('calc')} className="sr-only">How {name} is worked out</label>
        <select id={id('calc')} className="input min-w-[11rem]" value={line.calc} onChange={set('calc')} disabled={busy} {...errProps(id('calc'), err('calc'))}>
          {!choices.includes(line.calc) && <option value={line.calc}>{calcs[line.calc] || line.calc}</option>}
          {choices.map((c) => <option key={c} value={c}>{calcs[c] || c}</option>)}
        </select>
        <FieldError id={`${id('calc')}-error`} text={err('calc')} />
      </td>
      <td className={cell}>
        {showValue ? (
          <>
            <label htmlFor={id('value')} className="sr-only">{PCT.includes(line.calc) ? 'Percent' : 'Amount a month'} for {name}</label>
            <div className="flex items-center gap-1">
              <input id={id('value')} type="number" inputMode="decimal" min="0" step="any" dir="ltr" className="input w-24" value={line.value}
                onChange={set('value')} disabled={busy} {...errProps(id('value'), err('value'))} />
              <span className="text-xs text-slate-500 whitespace-nowrap">{PCT.includes(line.calc) ? '%' : 'a month'}</span>
            </div>
            <FieldError id={`${id('value')}-error`} text={err('value')} />
          </>
        ) : <span className="text-xs text-slate-400">—</span>}
      </td>
      <td className={cell}>
        {employer ? <span className="text-xs text-slate-400">—</span> : (
          <fieldset className="flex flex-wrap gap-x-2 gap-y-1 text-xs text-slate-700 min-w-[9rem]">
            <legend className="sr-only">Flags for {name}</legend>
            {[['pf', 'PF'], ['esi', 'ESI'], ['wage', 'Wage'], ['by_day', 'By day']].map(([f, l]) => (
              <label key={f} className="inline-flex items-center gap-1 min-h-8">
                <input type="checkbox" checked={!!line[f]} onChange={set(f)} disabled={busy || (f === 'wage' && line.code === 'basic')} /> {l}
              </label>
            ))}
          </fieldset>
        )}
        {(err('pf') || err('esi') || err('wage') || err('by_day')) && <FieldError id={`${id('flags')}-error`} text={err('pf') || err('esi') || err('wage') || err('by_day')} />}
      </td>
      <td className={`${cell} whitespace-nowrap`}>
        <button type="button" className="p-1.5 rounded text-slate-500 hover:bg-slate-100 disabled:opacity-40" onClick={() => onMove(i, -1)} disabled={busy || i === 0} aria-label={`Move ${name} up`}>
          <ArrowUp size={15} />
        </button>
        <button type="button" className="p-1.5 rounded text-slate-500 hover:bg-slate-100 disabled:opacity-40" onClick={() => onMove(i, 1)} disabled={busy || last} aria-label={`Move ${name} down`}>
          <ArrowDown size={15} />
        </button>
        <button type="button" className="p-1.5 rounded text-red-600 hover:bg-red-50 disabled:opacity-40" onClick={() => onRemove(i)} disabled={busy} aria-label={`Remove ${name}`}>
          <Trash2 size={15} />
        </button>
      </td>
    </tr>
  )
}

function Preview({ lines, entityId }) {
  const [ctc, setCtc] = useState('600000')
  const body = useMemo(() => JSON.stringify({ components: toComponents(lines), ctc_annual: Number(ctc) || null, entity_id: entityId ? Number(entityId) : null }),
    [lines, ctc, entityId])
  const asked = useDebounced(body, 500)
  const q = useQuery({
    queryKey: ['salary-preview', asked],
    queryFn: () => api.post('/api/salary/calculator', JSON.parse(asked)).then((r) => r.data),
    enabled: Number(ctc) > 0 && lines.length > 0, retry: false, staleTime: 30_000,
  })
  const d = q.data
  return (
    <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 space-y-2" data-testid="ss-preview">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor="ss-preview-ctc" className="text-slate-700">At a CTC of</label>
        <input id="ss-preview-ctc" type="number" inputMode="decimal" min="0" step="any" dir="ltr" className="input w-36" value={ctc} onChange={(e) => setCtc(e.target.value)} />
        <span className="text-slate-500">a year</span>
        {q.isFetching && <Loader2 size={14} className="animate-spin text-slate-400" aria-label="Working it out" />}
      </div>
      <div role="status" aria-live="polite">
        {q.isError ? (
          <p className="text-sm text-red-700" data-testid="ss-preview-error">{errorText(q.error, 'Could not work it out')}</p>
        ) : d ? (
          <div className="space-y-2">
            <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-700">
              <span>Gross <b dir="ltr">{money(d.gross, d.currency)}</b> a month</span>
              <span>CTC <b dir="ltr">{money(d.ctc_annual, d.currency)}</b> a year</span>
              <span>Take-home about <b dir="ltr">{money(d.take_home?.take_home, d.currency)}</b> a month</span>
            </p>
            <WarnBox items={d.warnings} testid="ss-preview-warnings" />
          </div>
        ) : null}
      </div>
    </div>
  )
}

function StructureEditor({ structure, onClose }) {
  const refresh = useSalaryRefresh()
  const cat = useCatalogue()
  const ents = useIndianEntities()
  const calcs = { ...CALC_LABELS, ...(cat.data?.calcs || {}) }
  const editing = !!structure
  const [v, setV] = useState(() => ({
    name: structure?.name || '', entity_id: structure?.entity_id ? String(structure.entity_id) : '', description: structure?.description || '',
  }))
  const [lines, setLines] = useState(() => (structure?.components || []).map(withKey))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [adding, setAdding] = useState('')
  const [touched, setTouched] = useState(false)
  const close = () => { if (confirmDiscard(touched)) onClose() }

  // A new structure starts from Basic + Special
  useEffect(() => {
    if (editing || lines.length || !cat.data) return
    const by = Object.fromEntries(cat.data.lines.map((l) => [l.code, l]))
    setLines(['basic', 'hra', 'special', 'employer_pf', 'employer_esi'].filter((c) => by[c]).map((c) => withKey({ by_day: true, ...by[c] })))
  }, [cat.data]) // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: () => {
      const body = { name: v.name.trim(), entity_id: v.entity_id ? Number(v.entity_id) : null, description: v.description.trim() || null, components: toComponents(lines) }
      return (editing ? api.put(`/api/salary/structures/${structure.id}`, body, ifMatch(structure)) : api.post('/api/salary/structures', body)).then((r) => r.data)
    },
    onSuccess: (s) => { toast.success(`${s.name} saved`); refresh(); onClose() },
    onError: (e) => {
      // Someone saved it after this form opened: reload theirs
      if (errorCode(e) === 'edit_conflict') { refresh(); toast.error(errorText(e), { duration: 8000 }); onClose(); return }
      const x = splitErrors(e, (k) => ['name', 'entity_id', 'description'].includes(k) || k.startsWith('components'), 'Could not save the structure')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })

  const clearLineErrs = () => setErrs((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !k.startsWith('components'))))
  const change = (i, patch) => {
    setTouched(true)
    setLines((ls) => ls.map((l, j) => {
      if (j !== i) return l
      const n = { ...l, ...patch }
      if (patch.code !== undefined && isStat(n.code.trim())) Object.assign(n, { kind: 'employer', calc: 'statutory' })
      if (patch.code !== undefined && n.code.trim() === 'basic') Object.assign(n, { kind: 'earning', wage: true, calc: ['fixed', 'pct_ctc', 'balance'].includes(n.calc) ? n.calc : 'pct_ctc' })
      if (patch.kind === 'employer' && n.calc === 'balance') n.calc = 'fixed'
      return n
    }))
    setErrs((x) => {
      const keep = { ...x }
      for (const f of Object.keys(patch)) delete keep[`components.${i}.${f}`]
      delete keep[`components.${i}`]
      delete keep.components
      return keep
    })
    setFormErr('')
  }
  const move = (i, d) => { setTouched(true); setLines((ls) => { const n = [...ls]; [n[i], n[i + d]] = [n[i + d], n[i]]; return n }); clearLineErrs() }
  const remove = (i) => { setTouched(true); setLines((ls) => ls.filter((_, j) => j !== i)); clearLineErrs() }
  const used = new Set(lines.map((l) => l.code))
  const addable = (cat.data?.lines || []).filter((l) => !used.has(l.code))
  const add = () => {
    if (!adding) return
    const base = adding === '__custom' ? { code: '', label: '', kind: 'earning', calc: 'fixed', value: 0, pf: false, esi: true, wage: false }
      : addable.find((l) => l.code === adding)
    if (!base) return
    setTouched(true)
    setLines((ls) => [...ls, withKey({ by_day: true, ...base })])
    setAdding('')
    clearLineErrs()
    setTimeout(() => document.getElementById(`ss-line-${lines.length}-${adding === '__custom' ? 'code' : 'label'}`)?.focus(), 0)
  }
  const set = (f) => (e) => { setTouched(true); setV((x) => ({ ...x, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, {
      name: { required: true, requiredText: 'A name, e.g. Factory worker', min: 2, max: 80 },
      description: { max: 300 },
    })
    // the same line checks as the server (salary_structure.clean_components)
    if (!lines.length) local.components = 'Add the lines of the structure (Basic first)'
    lines.forEach((l, i) => {
      const code = String(l.code || '').trim().toLowerCase()
      if (!CODE_RE.test(code)) local[`components.${i}.code`] = 'Small letters, digits and _ (up to 20), starting with a letter'
      if (String(l.label || '').trim().length < 2) local[`components.${i}.label`] = 'The name shown on the payslip'
      if (!['balance', 'statutory'].includes(l.calc)) {
        const n = Number(l.value)
        const top = PCT.includes(l.calc) ? 100 : 100_000_000
        if (l.value === '' || !Number.isFinite(n) || n < 0 || n > top) local[`components.${i}.value`] = PCT.includes(l.calc) ? '0 to 100 (%)' : '0 or more'
      }
    })
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  const titleId = 'ss-editor-title'
  return (
    <Modal title={editing ? `Edit ${structure.name}` : 'New Salary Structure'} titleId={titleId} onClose={close} wide testid="ss-editor">
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="ss-name" className="label label-req">Name</label>
            <input id="ss-name" className="input" maxLength={80} value={v.name} onChange={set('name')} disabled={busy} {...errProps('ss-name', errs.name)} />
            <FieldError id="ss-name-error" text={errs.name} />
          </div>
          <div>
            <label htmlFor="ss-entity_id" className="label">Company</label>
            <select id="ss-entity_id" className="input" value={v.entity_id} onChange={set('entity_id')} disabled={busy} {...errProps('ss-entity_id', errs.entity_id)}>
              <option value="">All Indian companies</option>
              {ents.india.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </select>
            <FieldError id="ss-entity_id-error" text={errs.entity_id} />
          </div>
          <div className="sm:col-span-2">
            <label htmlFor="ss-description" className="label">Description <span className="font-normal text-slate-400">(optional)</span></label>
            <textarea id="ss-description" className="input min-h-[3.5rem]" rows={2} maxLength={300} value={v.description} onChange={set('description')} disabled={busy}
              {...errProps('ss-description', errs.description)} />
            <FieldError id="ss-description-error" text={errs.description} />
          </div>
        </div>

        <div className="space-y-2">
          <p className="text-sm font-semibold text-slate-900">Lines</p>
          <p className="text-xs text-slate-500">One Basic line and one earning that takes the balance of the gross. Employer lines are part of the CTC, not the gross.</p>
          <div className="overflow-x-auto border border-slate-200 rounded-lg">
            <table className="w-full min-w-full text-sm" data-testid="ss-lines">
              <thead className="table-head">
                <tr>{['Code', 'Label', 'Kind', 'Worked Out as', 'Value', 'Flags', 'Order'].map((h) => <th key={h} scope="col" className="px-1.5 py-2 text-start">{h}</th>)}</tr>
              </thead>
              <tbody>
                {lines.map((l, i) => (
                  <LineRow key={l._k} line={l} i={i} last={i === lines.length - 1} errs={errs} calcs={calcs} onChange={change} onMove={move} onRemove={remove} busy={busy} />
                ))}
                {!lines.length && <tr><td colSpan={7} className="px-3 py-4 text-slate-500">{cat.isLoading ? 'Loading…' : 'No lines yet. Add Basic first.'}</td></tr>}
              </tbody>
            </table>
          </div>
          <FieldError id="ss-components-error" text={errs.components} />
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label htmlFor="ss-add" className="label">Add a line</label>
              <select id="ss-add" className="input min-w-[14rem]" value={adding} onChange={(e) => setAdding(e.target.value)} disabled={busy}>
                <option value="">Choose a line</option>
                {addable.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
                <option value="__custom">A custom line</option>
              </select>
            </div>
            <button type="button" className="btn-secondary" onClick={add} disabled={busy || !adding} data-testid="ss-add-line">
              <Plus size={15} aria-hidden="true" /> Add
            </button>
          </div>
          {cat.isError && <LoadError compact error={cat.error} onRetry={cat.refetch} fallback="Could not load the list of lines" />}
        </div>

        <Preview lines={lines} entityId={v.entity_id} />
        <FormError text={formErr} testid="ss-form-error" />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="ss-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── the tabs */

function Structures() {
  const q = useStructures(true)
  const ents = useIndianEntities()
  const refresh = useSalaryRefresh()
  const [editing, setEditing] = useState(null)        // 'new' | structure
  const toggle = useMutation({
    mutationFn: (s) => api.put(`/api/salary/structures/${s.id}`, { is_active: !s.is_active }, ifMatch(s)).then((r) => r.data),
    onSuccess: (s) => { toast.success(s.is_active ? `${s.name} is active` : `${s.name} is inactive`); refresh() },
    onError: (e) => { if (errorCode(e) === 'edit_conflict') refresh(); toast.error(errorText(e, 'Could not change it')) },
  })
  const entName = (id) => (ents.data || []).find((e) => e.id === id)?.name
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-slate-600 me-auto min-w-0">Templates of pay lines. For someone on a structure, the monthly salary is the gross and the CTC is worked out from it.</p>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing('new')} data-testid="ss-new">
          <Plus size={16} aria-hidden="true" /> New Structure
        </button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the salary structures" testId="ss-load-error" />
      ) : !q.data.length ? (
        <EmptyState icon={Calculator} title="No Salary Structures Yet" text="Add a structure: its lines give the CTC and take-home from a gross."
          action={<button type="button" className="btn-primary" onClick={() => setEditing('new')}><Plus size={16} aria-hidden="true" /> New Structure</button>} testid="ss-empty" />
      ) : (
        <ul className="grid gap-3 md:grid-cols-2" data-testid="ss-list">
          {q.data.map((s) => (
            <li key={s.id} className={`card p-4 space-y-2 ${s.is_active ? '' : 'is-off'}`} data-testid={`ss-card-${s.id}`}>
              <div className="flex items-start gap-2">
                <div className="min-w-0 me-auto">
                  <p className="font-semibold text-slate-900 break-words">{s.name}</p>
                  <p className="text-xs text-slate-500">
                    {s.entity_id ? entName(s.entity_id) || `Company ${s.entity_id}` : 'All Indian companies'} · {s.used ?? 0} {s.used === 1 ? 'person' : 'people'} on it
                    {!s.is_active && <span className="ms-1.5 px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">Inactive</span>}
                  </p>
                </div>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(s)} aria-label={`Edit ${s.name}`} data-testid={`ss-edit-${s.id}`}>
                  <Pencil size={14} aria-hidden="true" /> Edit
                </button>
              </div>
              {s.description && <p className="text-sm text-slate-600 break-words">{s.description}</p>}
              <p className="text-xs text-slate-500 break-words">{linesSummary(s.components)}</p>
              <button type="button" className="text-xs text-slate-600 hover:text-slate-900 inline-flex items-center gap-1.5 min-h-11 sm:min-h-0"
                onClick={() => toggle.mutate(s)} disabled={toggle.isPending} aria-pressed={s.is_active} data-testid={`ss-toggle-${s.id}`}>
                {s.is_active ? <EyeOff size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />} {s.is_active ? 'Active: make it inactive' : 'Inactive: make it active'}
              </button>
            </li>
          ))}
        </ul>
      )}
      {editing && <StructureEditor structure={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </div>
  )
}

function CtcCalculator() {
  const q = useStructures(false)
  const ents = useIndianEntities()
  const [v, setV] = useState({ structure_id: '', basis: 'ctc', amount: '', entity_id: '', state: '', regime: 'new', designation: '' })
  const [errs, setErrs] = useState({})
  const run = useMutation({
    mutationFn: () => api.post('/api/salary/calculator', {
      structure_id: Number(v.structure_id), ...(v.basis === 'ctc' ? { ctc_annual: Number(v.amount) } : { gross: Number(v.amount) }),
      entity_id: v.entity_id ? Number(v.entity_id) : null, state: v.state.trim() || null, regime: v.regime,
    }).then((r) => r.data),
    onError: (e) => {
      const x = splitErrors(e, ['structure_id', 'ctc_annual', 'gross', 'entity_id', 'state', 'regime'], 'Could not work it out')
      setErrs({ ...x.fields, amount: x.fields.ctc_annual || x.fields.gross, form: x.text })
      focusFirstError()
    },
  })
  useEffect(() => { if (!v.structure_id && q.data?.length) setV((x) => ({ ...x, structure_id: String(q.data[0].id) })) }, [q.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const set = (f) => (e) => { setV((x) => ({ ...x, [f]: e.target.value })); setErrs({}) }
  const submit = (e) => {
    e.preventDefault()
    const local = {}
    if (!v.structure_id) local.structure_id = 'Choose a structure'
    if (!(Number(v.amount) > 0)) local.amount = v.basis === 'ctc' ? 'The CTC a year' : 'The monthly gross'
    if (Object.keys(local).length) { setErrs(local); focusFirstError(); return }
    run.mutate({ basis: v.basis, amount: v.amount })
  }
  const d = run.data
  // 28 Q: the market for the role, if one is typed
  const same = d && run.variables?.basis === v.basis && run.variables?.amount === v.amount
  const market = useOfferCheck({
    designation: v.designation,
    monthly: v.basis === 'gross' ? v.amount : same ? d.gross : null,
    ctc_year: v.basis === 'ctc' ? v.amount : same ? d.ctc_annual : null,
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the salary structures" />
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,22rem)_1fr]">
      <form onSubmit={submit} noValidate className="card p-4 space-y-3 self-start" data-testid="calc-form">
        <div>
          <label htmlFor="calc-structure" className="label label-req">Structure</label>
          <select id="calc-structure" className="input" value={v.structure_id} onChange={set('structure_id')} {...errProps('calc-structure', errs.structure_id)}>
            <option value="">Choose a structure</option>
            {q.data.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <FieldError id="calc-structure-error" text={errs.structure_id} />
        </div>
        <fieldset>
          <legend className="label">Start from</legend>
          <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden text-sm">
            {[['ctc', 'CTC a year'], ['gross', 'Monthly gross']].map(([k, l]) => (
              <label key={k} className={`px-3 py-1.5 cursor-pointer ${v.basis === k ? 'bg-brand-600 text-white' : 'bg-white text-slate-700'}`}>
                <input type="radio" name="calc-basis" value={k} checked={v.basis === k} onChange={set('basis')} className="sr-only" /> {l}
              </label>
            ))}
          </div>
        </fieldset>
        <div>
          <label htmlFor="calc-amount" className="label label-req">{v.basis === 'ctc' ? 'CTC a year' : 'Gross a month'}</label>
          <input id="calc-amount" type="number" inputMode="decimal" min="0" step="any" dir="ltr" className="input" value={v.amount} onChange={set('amount')}
            placeholder={v.basis === 'ctc' ? 'e.g. 600000' : 'e.g. 25000'} {...errProps('calc-amount', errs.amount)} data-testid="calc-amount" />
          <FieldError id="calc-amount-error" text={errs.amount} />
        </div>
        <div>
          <label htmlFor="calc-designation" className="label">Designation <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="calc-designation" className="input" maxLength={100} value={v.designation} onChange={set('designation')} placeholder="e.g. Welder"
            aria-describedby="calc-designation-hint" data-testid="calc-designation" />
          <p id="calc-designation-hint" className="text-xs text-slate-400 mt-1">To compare the pay with the market.</p>
        </div>
        <OfferMarket check={market} className="empty:hidden" testid="calc-market" />
        <div>
          <label htmlFor="calc-entity" className="label">Company</label>
          <select id="calc-entity" className="input" value={v.entity_id} onChange={set('entity_id')} {...errProps('calc-entity', errs.entity_id)}>
            <option value="">The main company</option>
            {ents.india.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
          <FieldError id="calc-entity-error" text={errs.entity_id} />
        </div>
        <div>
          <label htmlFor="calc-state" className="label">State <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="calc-state" className="input" maxLength={60} value={v.state} onChange={set('state')} placeholder="e.g. Maharashtra" {...errProps('calc-state', errs.state)} />
          <p className="text-xs text-slate-400 mt-1">Blank: no professional tax or LWF.</p>
          <FieldError id="calc-state-error" text={errs.state} />
        </div>
        <fieldset>
          <legend className="label">Tax regime</legend>
          <div className="flex gap-4 text-sm text-slate-700">
            {[['new', 'New'], ['old', 'Old']].map(([k, l]) => (
              <label key={k} className="inline-flex items-center gap-1.5 min-h-8">
                <input type="radio" name="calc-regime" value={k} checked={v.regime === k} onChange={set('regime')} /> {l}
              </label>
            ))}
          </div>
        </fieldset>
        <FormError text={errs.form} testid="calc-error" />
        <button type="submit" className="btn-primary w-full min-h-11 sm:min-h-0" disabled={run.isPending} data-testid="calc-run">
          {run.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Calculator size={15} aria-hidden="true" />} {run.isPending ? 'Working…' : 'Work It Out'}
        </button>
      </form>
      <div className="card p-4 space-y-4" aria-live="polite" data-testid="calc-result">
        {!d ? (
          <p className="text-sm text-slate-500">Choose a structure and an amount, then Work It Out.</p>
        ) : (
          <>
            <BreakupTable b={d} currency={d.currency} />
            {/* 39 SAL-11/12: the state and PF ceiling the figures used */}
            <p className="text-xs text-slate-500" data-testid="calc-basis">
              {d.state ? <>State: <span className="font-medium text-slate-700">{d.state}</span> · </> : 'No state: no professional tax or LWF · '}
              {d.pf_ceiling ? <>PF on wages up to <span className="font-medium text-slate-700" dir="ltr">{money(d.pf_ceiling, d.currency)}</span> a month</> : 'PF on the full basic'}
            </p>
            <WarnBox items={d.warnings} testid="calc-warnings" />
            <TakeHome th={d.take_home} currency={d.currency} />
          </>
        )}
      </div>
    </div>
  )
}

export default function SalaryStructures() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'structures'
  return (
    <div className="space-y-4 max-w-6xl" data-testid="salary-structures-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Calculator size={20} className="text-brand-600" aria-hidden="true" /> Salary Structures</h1>
        <p className="text-sm text-slate-600">Basic, DA, HRA, allowances and the company's PF, ESI and gratuity: the CTC and take-home from a gross or a CTC (India).</p>
      </div>
      <div className="flex gap-1 overflow-x-auto whitespace-nowrap -mx-1 px-1" role="tablist" aria-label="Salary structures">
        {TABS.map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k}
            className={`shrink-0 rounded-full px-3 min-h-11 sm:min-h-0 sm:py-1.5 text-sm font-medium ${tab === k ? 'bg-brand-600 text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'}`}
            onClick={() => setParams(k === 'structures' ? {} : { tab: k }, { replace: true })} data-testid={`ss-tab-${k}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'structures' ? <Structures /> : <CtcCalculator />}
    </div>
  )
}
