import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, X, Loader2, Plus, Trash2, Pencil, AlertTriangle, ExternalLink, Search, MapPin } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import { errorText } from '../services/errors'
import EmptyState from './EmptyState'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const MON = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'short' }))
const KIND = { pt: 'PT', lwf: 'LWF' }
const PERIODS = [['monthly', 'Monthly'], ['half_yearly', 'Half-yearly'], ['yearly', 'Yearly']]
const EXEMPT = [['disability', 'Disability'], ['senior_citizen', 'Senior citizen'], ['armed_forces', 'Armed forces'], ['parent_of_disabled', 'Parent of a disabled child']]
const safeUrl = (u) => (typeof u === 'string' && /^https?:\/\//i.test(u.trim()) ? u.trim() : null)
const str = (v) => (v == null ? '' : String(v))
const num = (v) => (v === '' || v == null ? null : Number(v))

const refresh = (qc) => { qc.invalidateQueries({ queryKey: ['stat-rates'] }); qc.invalidateQueries({ queryKey: ['rate-states'] }) }

/* ─────────── form <-> data */
const slabRows = (slabs) => (slabs?.length ? slabs : [{ upto: 7500, amount: 0 }, { upto: null, amount: 200 }])
  .map((s) => ({ upto: str(s.upto), amount: str(s.amount), february: str(s.february), march: str(s.march) }))
const toSlabs = (rows) => rows.map((s, i) => ({
  upto: i === rows.length - 1 ? null : num(s.upto), amount: Number(s.amount || 0),
  ...(s.february !== '' ? { february: Number(s.february) } : {}), ...(s.march !== '' ? { march: Number(s.march) } : {}),
}))

function fromRate(kind, r) {
  const d = r?.data || {}
  const common = { none: !!d.none, due_day: str(d.due_day), source_url: r?.source_url || '', notes: r?.notes || '' }
  if (kind === 'pt') {
    const ex = Object.fromEntries(EXEMPT.map(([k]) => [k, false]))
    let age = '65'
    for (const x of d.exemptions || []) { const [k, a] = String(x).split(':'); ex[k] = true; if (k === 'senior_citizen' && a) age = a }
    return { ...common, period: d.period || 'monthly', months: d.months || [9, 3], each_month: !!d.each_month, slabs: slabRows(d.slabs),
      womenOn: !!d.women_slabs?.length, women: slabRows(d.women_slabs || d.slabs), ex, age }
  }
  const type = d.tiers?.length ? 'tiers' : d.percent != null ? 'percent' : 'fixed'
  return { ...common, months: d.months || [6, 12], type, employee: str(d.employee), employer: str(d.employer),
    tiers: (d.tiers?.length ? d.tiers : [{ wages_upto: 3000, employee: '', employer: '' }, { wages_upto: null, employee: '', employer: '' }])
      .map((t) => ({ wages_upto: str(t.wages_upto), employee: str(t.employee), employer: str(t.employer) })),
    percent: str(d.percent), employee_max: str(d.employee_max), erMode: d.percent != null && d.employer != null ? 'fixed' : 'multiple',
    employer_multiple: str(d.employer_multiple ?? 2), covered_wages_upto: str(d.covered_wages_upto) }
}

function toData(kind, f) {
  const extra = f.due_day !== '' ? { due_day: Number(f.due_day) } : {}
  if (f.none) return { none: true, ...extra }
  if (kind === 'pt') {
    const ex = EXEMPT.filter(([k]) => f.ex[k]).map(([k]) => (k === 'senior_citizen' && f.age ? `${k}:${Number(f.age)}` : k))
    return { slabs: toSlabs(f.slabs), ...(f.womenOn ? { women_slabs: toSlabs(f.women) } : {}),
      ...(f.period !== 'monthly' ? { period: f.period } : {}),
      ...(f.period === 'yearly' && f.each_month ? { each_month: true } : f.period !== 'monthly' ? { months: f.months } : {}),
      ...(ex.length ? { exemptions: ex } : {}), ...extra }
  }
  const out = { months: f.months, ...extra, ...(f.covered_wages_upto !== '' ? { covered_wages_upto: Number(f.covered_wages_upto) } : {}) }
  if (f.type === 'tiers') return { ...out, tiers: f.tiers.map((t, i) => ({ wages_upto: i === f.tiers.length - 1 ? null : num(t.wages_upto), employee: Number(t.employee || 0), employer: Number(t.employer || 0) })) }
  if (f.type === 'percent') return { ...out, percent: num(f.percent), employee_max: num(f.employee_max),
    ...(f.erMode === 'fixed' ? { employer: Number(f.employer || 0) } : { employer_multiple: Number(f.employer_multiple || 1) }) }
  return { ...out, employee: num(f.employee), employer: num(f.employer) }
}

/* ─────────── small parts */
function MonthBoxes({ value, onChange, label }) {
  return (
    <fieldset><legend className="label">{label}</legend>
      <div className="flex flex-wrap gap-x-3 gap-y-1">{MON.map((m, i) => (
        <label key={m} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={value.includes(i + 1)}
          onChange={(e) => onChange(e.target.checked ? [...value, i + 1].sort((a, b) => a - b) : value.filter((x) => x !== i + 1))} /> {m}</label>))}</div>
    </fieldset>
  )
}

function SlabRows({ rows, onChange, name }) {
  const set = (i, k, v) => onChange(rows.map((s, j) => (j === i ? { ...s, [k]: v } : s)))
  return (
    <div className="space-y-2">
      <div className="hidden sm:grid grid-cols-[1fr_1fr_1fr_1fr_auto] gap-2 text-xs text-slate-500"><span>Monthly gross up to</span><span>Tax a month</span><span>In February</span><span>In March</span><span className="w-6" /></div>
      {rows.map((s, i) => {
        const last = i === rows.length - 1
        return (
          <div key={i} className="grid grid-cols-2 sm:grid-cols-[1fr_1fr_1fr_1fr_auto] gap-2 items-center">
            {last ? <span className="input py-1 bg-slate-50 text-slate-500 text-sm">and above</span>
              : <input aria-label={`${name} slab ${i + 1} up to`} className="input py-1" type="number" min="0" value={s.upto} onChange={(e) => set(i, 'upto', e.target.value)} />}
            <input aria-label={`${name} slab ${i + 1} amount`} className="input py-1" type="number" min="0" value={s.amount} onChange={(e) => set(i, 'amount', e.target.value)} />
            <input aria-label={`${name} slab ${i + 1} February`} className="input py-1" type="number" min="0" placeholder="same" value={s.february} onChange={(e) => set(i, 'february', e.target.value)} />
            <input aria-label={`${name} slab ${i + 1} March`} className="input py-1" type="number" min="0" placeholder="same" value={s.march} onChange={(e) => set(i, 'march', e.target.value)} />
            <button type="button" className="p-1 text-slate-400 hover:text-red-600 disabled:opacity-30" aria-label={`Remove ${name} slab ${i + 1}`} disabled={rows.length <= 1}
              onClick={() => onChange(rows.filter((_, j) => j !== i))}><X size={14} /></button>
          </div>
        )
      })}
      <button type="button" className="btn-secondary text-xs" onClick={() => onChange([...rows.slice(0, -1), { upto: '', amount: '', february: '', march: '' }, rows[rows.length - 1]])}><Plus size={13} /> Slab</button>
    </div>
  )
}

const Field = ({ id, label, children, help, req, error }) => (
  <div><label className={`label${req ? ' label-req' : ''}`} htmlFor={id}>{label}</label>{children}{help && <p className="text-xs text-slate-400 mt-1">{help}</p>}
    {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}</div>
)
const DUE_RULE = { due_day: { integer: true, minNum: 1, maxNum: 28 } }

function PtFields({ f, set, errors = {} }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="re-period" label="Deducted">
          <select id="re-period" className="input" value={f.period} onChange={(e) => {
            const p = e.target.value
            set({ period: p, months: p === 'half_yearly' ? (f.months.length === 2 ? f.months : [9, 3]) : p === 'yearly' ? (f.months.length === 1 ? f.months : [3]) : f.months })
          }}>{PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </Field>
        <Field id="re-due" label="Paid by day (of the next month)" error={errors.due_day}>
          <input id="re-due" type="number" inputMode="numeric" min="1" max="28" step="1" className="input" value={f.due_day} onChange={(e) => set({ due_day: e.target.value })} {...invalidProps('re-due', errors.due_day)} />
        </Field>
      </div>
      {f.period === 'yearly' && (
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.each_month} onChange={(e) => set({ each_month: e.target.checked })} /> Deducted as a twelfth each month</label>
      )}
      {f.period !== 'monthly' && !(f.period === 'yearly' && f.each_month) && <MonthBoxes label="Deduction months" value={f.months} onChange={(months) => set({ months })} />}
      <div><p className="label">Slabs {f.period !== 'monthly' && <span className="font-normal text-slate-400">(on monthly gross)</span>}</p><SlabRows name="PT" rows={f.slabs} onChange={(slabs) => set({ slabs })} /></div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.womenOn} onChange={(e) => set({ womenOn: e.target.checked })} /> Different slabs for women</label>
      {f.womenOn && <div><p className="label">Women's slabs</p><SlabRows name="Women's" rows={f.women} onChange={(women) => set({ women })} /></div>}
      <fieldset><legend className="label">Exempt</legend>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {EXEMPT.map(([k, l]) => (
            <label key={k} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={!!f.ex[k]} onChange={(e) => set({ ex: { ...f.ex, [k]: e.target.checked } })} /> {l}
              {k === 'senior_citizen' && f.ex[k] && (<>, age <input aria-label="Senior citizen age" type="number" min="50" max="100" className="input w-20 py-0.5" value={f.age} onChange={(e) => set({ age: e.target.value })} /></>)}
            </label>
          ))}
        </div>
      </fieldset>
    </div>
  )
}

function LwfFields({ f, set, errors = {} }) {
  const setTier = (i, k, v) => set({ tiers: f.tiers.map((t, j) => (j === i ? { ...t, [k]: v } : t)) })
  return (
    <div className="space-y-4">
      <MonthBoxes label="Deducted in" value={f.months} onChange={(months) => set({ months })} />
      <fieldset><legend className="label">Contribution</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          {[['fixed', 'Fixed'], ['tiers', 'By wage tiers'], ['percent', 'Share of wages']].map(([v, l]) => (
            <label key={v} className="flex items-center gap-1.5"><input type="radio" name="re-lwf-type" checked={f.type === v} onChange={() => set({ type: v })} /> {l}</label>))}
        </div>
      </fieldset>
      {f.type === 'fixed' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="re-ee" label="Employee"><input id="re-ee" type="number" min="0" step="0.01" className="input" value={f.employee} onChange={(e) => set({ employee: e.target.value })} /></Field>
          <Field id="re-er" label="Employer"><input id="re-er" type="number" min="0" step="0.01" className="input" value={f.employer} onChange={(e) => set({ employer: e.target.value })} /></Field>
        </div>
      )}
      {f.type === 'tiers' && (
        <div className="space-y-2">
          <div className="hidden sm:grid grid-cols-[1fr_1fr_1fr_auto] gap-2 text-xs text-slate-500"><span>Wages up to</span><span>Employee</span><span>Employer</span><span className="w-6" /></div>
          {f.tiers.map((t, i) => {
            const last = i === f.tiers.length - 1
            return (
              <div key={i} className="grid grid-cols-3 sm:grid-cols-[1fr_1fr_1fr_auto] gap-2 items-center">
                {last ? <span className="input py-1 bg-slate-50 text-slate-500 text-sm">and above</span>
                  : <input aria-label={`Tier ${i + 1} wages up to`} className="input py-1" type="number" min="0" value={t.wages_upto} onChange={(e) => setTier(i, 'wages_upto', e.target.value)} />}
                <input aria-label={`Tier ${i + 1} employee`} className="input py-1" type="number" min="0" step="0.01" value={t.employee} onChange={(e) => setTier(i, 'employee', e.target.value)} />
                <input aria-label={`Tier ${i + 1} employer`} className="input py-1" type="number" min="0" step="0.01" value={t.employer} onChange={(e) => setTier(i, 'employer', e.target.value)} />
                <button type="button" className="p-1 text-slate-400 hover:text-red-600 disabled:opacity-30" aria-label={`Remove tier ${i + 1}`} disabled={f.tiers.length <= 1}
                  onClick={() => set({ tiers: f.tiers.filter((_, j) => j !== i) })}><X size={14} /></button>
              </div>
            )
          })}
          <button type="button" className="btn-secondary text-xs" onClick={() => set({ tiers: [...f.tiers.slice(0, -1), { wages_upto: '', employee: '', employer: '' }, f.tiers[f.tiers.length - 1]] })}><Plus size={13} /> Tier</button>
        </div>
      )}
      {f.type === 'percent' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="re-pct" label="Employee share (% of wages)" error={errors.percent}><input id="re-pct" type="number" inputMode="decimal" min="0" max="10" step="0.01" className="input" value={f.percent} onChange={(e) => set({ percent: e.target.value })} {...invalidProps('re-pct', errors.percent)} /></Field>
          <Field id="re-eemax" label="Employee at most"><input id="re-eemax" type="number" min="0" step="0.01" className="input" value={f.employee_max} onChange={(e) => set({ employee_max: e.target.value })} /></Field>
          <Field id="re-ermode" label="Employer pays">
            <select id="re-ermode" className="input" value={f.erMode} onChange={(e) => set({ erMode: e.target.value })}>
              <option value="multiple">A multiple of the employee's share</option><option value="fixed">A fixed amount</option>
            </select>
          </Field>
          {f.erMode === 'fixed'
            ? <Field id="re-erfix" label="Employer amount"><input id="re-erfix" type="number" min="0" step="0.01" className="input" value={f.employer} onChange={(e) => set({ employer: e.target.value })} /></Field>
            : <Field id="re-ermul" label="Times the employee's share"><input id="re-ermul" type="number" min="0" step="0.1" className="input" value={f.employer_multiple} onChange={(e) => set({ employer_multiple: e.target.value })} /></Field>}
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="re-covered" label="Covers wages up to" help="Leave empty if everyone is covered."><input id="re-covered" type="number" min="0" className="input" value={f.covered_wages_upto} onChange={(e) => set({ covered_wages_upto: e.target.value })} /></Field>
        <Field id="re-due" label="Paid by day (of the next month)" error={errors.due_day}><input id="re-due" type="number" inputMode="numeric" min="1" max="28" step="1" className="input" value={f.due_day} onChange={(e) => set({ due_day: e.target.value })} {...invalidProps('re-due', errors.due_day)} /></Field>
      </div>
    </div>
  )
}

/* ─────────── the editor: one state, PT or LWF */
export function RateEditor({ state: initialState, rows = {}, kind: initialKind = 'pt', onDate, correct = false, onClose }) {
  const qc = useQueryClient()
  const [state, setState] = useState(initialState || '')
  const [kind, setKind] = useState(initialKind)
  const [forms, setForms] = useState(() => ({ pt: fromRate('pt', rows.pt), lwf: fromRate('lwf', rows.lwf) }))
  const [mode, setMode] = useState(() => Object.fromEntries(['pt', 'lwf'].map((k) => [k, rows[k] && correct ? 'correct' : 'new'])))
  const [from, setFrom] = useState(onDate || iso(new Date()))
  const [error, setError] = useState('')
  const [errors, setErrors] = useState({})
  const [start] = useState(() => JSON.stringify({ state: initialState || '', from: onDate || iso(new Date()), forms }))
  const dirty = JSON.stringify({ state, from, forms }) !== start
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const f = forms[kind]
  const row = rows[kind]
  const set = (patch) => { setForms((x) => ({ ...x, [kind]: { ...x[kind], ...patch } })); setError(''); setErrors((er) => { const n = { ...er }; Object.keys(patch).forEach((k) => delete n[k]); return n }) }
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = {
      ...checkForm(f, { ...DUE_RULE, notes: { max: 300 }, source_url: { max: 400 },
        ...(kind === 'lwf' && f.type === 'percent' && !f.none ? { percent: { maxNum: 10 } } : {}) }),
      ...(initialState ? {} : checkForm({ state }, { state: { required: true, label: 'State', min: 2, max: 40 } })),
      ...(row && mode[kind] === 'correct' ? {} : checkForm({ from }, { from: { required: true, label: 'From' } })),
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => {
      const base = { data: toData(kind, f), notes: f.notes.trim() || null, source_url: f.source_url.trim() || null }
      return row && mode[kind] === 'correct'
        ? api.put(`/api/compliance/rates/${row.id}`, base).then((r) => r.data)
        : api.post('/api/compliance/rates', { ...base, kind, state: state.trim(), effective_from: from }).then((r) => r.data)
    },
    onSuccess: (r) => { refresh(qc); toast.success(`${KIND[r.kind]} saved for ${r.state} from ${r.effective_from}`); onClose() },
    onError: (e) => { setError(errorText(e, `Could not save the ${kind === 'pt' ? 'professional tax' : 'LWF'} row`)); focusFirstError() },
  })
  const label = kind === 'pt' ? 'Professional Tax' : 'LWF'
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()} onKeyDown={(e) => e.key === 'Escape' && close()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[90dvh] flex flex-col" role="dialog" aria-modal="true" aria-labelledby="re-title" data-testid="rate-editor">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="re-title" className="text-base font-semibold text-slate-900 [overflow-wrap:anywhere]">{initialState ? `${initialState}: PT and LWF` : 'Add a PT or LWF Row'}</h2>
            {row && <p className="text-sm text-slate-500 mt-0.5">In force: from {row.effective_from}{row.confirmed ? ', confirmed' : ', not confirmed'}</p>}
          </div>
          <button type="button" onClick={close} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close"><X size={18} /></button>
        </div>
        <form id="rate-editor-form" className="overflow-y-auto scroll-thin px-6 py-5 space-y-4" noValidate onSubmit={submit}>
          <div className="flex gap-1 border-b border-slate-200 overflow-x-auto whitespace-nowrap" role="tablist">
            {['pt', 'lwf'].map((k) => (
              <button key={k} type="button" role="tab" aria-selected={kind === k} onClick={() => { setKind(k); setError('') }}
                className={`px-3 py-1.5 text-sm font-medium border-b-2 -mb-px ${kind === k ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
                {k === 'pt' ? 'Professional Tax' : 'Labour Welfare Fund'}</button>))}
          </div>
          {!initialState && <Field id="re-state" label="State" req error={errors.state}><input id="re-state" className="input" maxLength={40} value={state} onChange={(e) => { setState(e.target.value); setError(''); setErrors((er) => ({ ...er, state: undefined })) }} {...invalidProps('re-state', errors.state)} /></Field>}
          <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={f.none} onChange={(e) => set({ none: e.target.checked })} /> No {kind === 'pt' ? 'PT' : 'LWF'} in this state</label>
          {!f.none && (kind === 'pt' ? <PtFields f={f} set={set} errors={errors} /> : <LwfFields f={f} set={set} errors={errors} />)}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="re-src" label="Source (link to the notification)" error={errors.source_url}><input id="re-src" type="url" inputMode="url" className="input" maxLength={400} placeholder="https://" value={f.source_url} onChange={(e) => set({ source_url: e.target.value })} {...invalidProps('re-src', errors.source_url)} /></Field>
            <Field id="re-notes" label="Notes" error={errors.notes}><input id="re-notes" className="input" maxLength={300} value={f.notes} onChange={(e) => set({ notes: e.target.value })} {...invalidProps('re-notes', errors.notes)} /></Field>
          </div>
          {row ? (
            <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2"><legend className="px-1 text-sm font-medium text-slate-700">Save</legend>
              <label className="flex flex-wrap items-center gap-2 text-sm"><input type="radio" name="re-mode" checked={mode[kind] === 'new'} onChange={() => setMode({ ...mode, [kind]: 'new' })} />
                Save as a new row from <input aria-label="New row from" type="date" className="input w-auto py-1" value={from} onChange={(e) => { setFrom(e.target.value); setMode({ ...mode, [kind]: 'new' }); setError('') }} /></label>
              <label className="flex items-center gap-2 text-sm"><input type="radio" name="re-mode" checked={mode[kind] === 'correct'} onChange={() => setMode({ ...mode, [kind]: 'correct' })} />
                Correct this row (from {row.effective_from}){row.confirmed && <span className="text-xs text-amber-700">: it will need confirming again</span>}</label>
            </fieldset>
          ) : (
            <Field id="re-from" label="From" req error={errors.from}><input id="re-from" type="date" className="input w-auto" value={from} onChange={(e) => { setFrom(e.target.value); setError(''); setErrors((er) => ({ ...er, from: undefined })) }} {...invalidProps('re-from', errors.from)} /></Field>
          )}
          {error && <p className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 flex gap-1.5" role="alert" data-testid="rate-editor-error"><AlertTriangle size={15} className="mt-0.5 shrink-0" />{error}</p>}
        </form>
        <div className="px-6 py-4 border-t border-slate-100 bg-slate-50/60 rounded-b-2xl flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" form="rate-editor-form" className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} {save.isPending ? 'Saving…' : `Save ${label}`}</button>
        </div>
      </div>
    </div>
  )
}

/* ─────────── the rule, its source and its confirmation */
function useConfirm() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id) => api.post(`/api/compliance/rates/${id}/confirm`).then((r) => r.data),
    onSuccess: (r) => { refresh(qc); toast.success(`${KIND[r.kind]} for ${r.state} marked confirmed`) },
    onError: (e) => toast.error(errorText(e, 'Could not mark it confirmed')),
  })
}

function ConfirmChip({ r, confirm }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {r.confirmed
        ? <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-700" title={r.confirmed_at ? `Your advisor checked it (${r.confirmed_at.slice(0, 10)})` : undefined}>Confirmed</span>
        : <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800">Unconfirmed</span>}
      {!r.confirmed && (
        <button type="button" className="text-xs text-brand-700 hover:underline disabled:opacity-50" disabled={confirm.isPending}
          aria-label={`Mark ${KIND[r.kind]} for ${r.state} confirmed`} onClick={(e) => { e.stopPropagation(); confirm.mutate(r.id) }}>Mark Confirmed</button>
      )}
    </span>
  )
}

function RuleText({ r }) {
  const url = safeUrl(r.source_url)
  return (
    <div className="space-y-0.5">
      {r.data?.none ? <p className="text-slate-400">No {KIND[r.kind]}</p> : <p className="text-slate-700">{r.text}</p>}
      {(r.warnings || []).map((w, i) => <p key={i} className="text-xs text-red-600 flex gap-1"><AlertTriangle size={12} className="mt-0.5 shrink-0" />{w}</p>)}
      <p className="text-xs text-slate-400 [overflow-wrap:anywhere]">from {r.effective_from}
        {url && <> · <a href={url} target="_blank" rel="noopener noreferrer" className="text-brand-700 hover:underline inline-flex items-center gap-0.5" onClick={(e) => e.stopPropagation()}>source <ExternalLink size={11} /></a></>}
        {r.notes && <> · {r.notes}</>}</p>
    </div>
  )
}

function RateCell({ r, sites, kind, state, confirm, onEdit }) {
  return (
    <td className="px-4 py-3 align-top">
      <div className="flex items-start gap-2">
        <div className="flex-1 min-w-0">
          {!r ? <span className={`text-sm ${sites > 0 ? 'text-amber-700 font-medium' : 'text-slate-400'}`}>Not set</span>
            : <><RuleText r={r} /><div className="mt-1"><ConfirmChip r={r} confirm={confirm} /></div></>}
        </div>
        <button type="button" className="p-1 text-slate-400 hover:text-brand-700" aria-label={`Edit ${KIND[kind]} for ${state}`} onClick={(e) => { e.stopPropagation(); onEdit(kind) }}><Pencil size={14} /></button>
      </div>
    </td>
  )
}

/* ─────────── every state, the rows in force on a day */
function ByState() {
  const [on, setOn] = useState(() => iso(new Date()))
  const [mine, setMine] = useState(false)
  const [q, setQ] = useState('')
  const [edit, setEdit] = useState(null)
  const confirm = useConfirm()
  const { data: rows = [], isLoading, isError, error } = useQuery({
    queryKey: ['rate-states', on], enabled: !!on,
    queryFn: () => api.get(`/api/compliance/rates/states?on=${on}`).then((r) => r.data),
  })
  const shown = rows.filter((r) => (!mine || r.sites > 0) && r.state.toLowerCase().includes(q.trim().toLowerCase()))
  const open = (r, kind) => setEdit({ state: r.state, rows: { pt: r.pt, lwf: r.lwf }, kind })
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div><label className="label" htmlFor="rs-on">In force on</label><input id="rs-on" type="date" className="input w-auto py-1.5" value={on} onChange={(e) => setOn(e.target.value)} /></div>
        <div className="relative w-full sm:w-auto"><label className="sr-only" htmlFor="rs-q">Search states</label>
          <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
          <input id="rs-q" type="search" className="input pl-8 py-1.5 w-full sm:w-56" placeholder="Search states" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <label className="flex items-center gap-2 text-sm pb-2"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} data-testid="rs-mine" /> Only states with our sites</label>
      </div>
      {isLoading ? <LoadingSpinner /> : isError ? <p className="text-sm text-red-600" role="alert">{errorText(error, 'Could not load the states')}</p> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[760px]" data-testid="rate-states">
            <thead className="table-head"><tr>{['State', 'Professional tax', 'Labour welfare fund'].map((h) => <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {shown.length === 0 && <tr><td colSpan={3}><EmptyState icon={Search} compact title="No State Matches" text={q.trim() ? 'Try another name, or clear the search.' : 'No states to show for this day.'} /></td></tr>}
              {shown.map((r) => (
                <tr key={r.state} className="cursor-pointer hover:bg-slate-50" onClick={() => open(r, 'pt')} data-testid={`rate-state-${r.state}`}>
                  <td className="px-4 py-3 align-top font-medium text-slate-900 whitespace-nowrap">{r.state}
                    {r.sites > 0 && <span className="ml-2 inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full text-xs font-medium bg-blue-50 text-blue-700"><MapPin size={11} aria-hidden="true" />{r.sites} site{r.sites === 1 ? '' : 's'}</span>}</td>
                  <RateCell r={r.pt} sites={r.sites} kind="pt" state={r.state} confirm={confirm} onEdit={(k) => open(r, k)} />
                  <RateCell r={r.lwf} sites={r.sites} kind="lwf" state={r.state} confirm={confirm} onEdit={(k) => open(r, k)} />
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {edit && <RateEditor key={`${edit.state}-${edit.kind}`} state={edit.state} rows={edit.rows} kind={edit.kind} onDate={on} onClose={() => setEdit(null)} />}
    </div>
  )
}

/* ─────────── every row, past and future */
function AllRows() {
  const qc = useQueryClient()
  const confirm = useConfirm()
  const [edit, setEdit] = useState(null)
  const [sure, setSure] = useState(null)
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['stat-rates'], queryFn: () => api.get('/api/compliance/rates').then((r) => r.data) })
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/compliance/rates/${id}`),
    onSuccess: () => { refresh(qc); setSure(null); toast.success('Row deleted') },
    onError: (e) => toast.error(errorText(e, 'Could not delete')),
  })
  if (isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-3">
      <div className="flex justify-end"><button type="button" className="btn-secondary text-sm" onClick={() => setEdit({ rows: {}, kind: 'pt' })}><Plus size={14} /> Add a Row</button></div>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full text-sm sm:min-w-[720px]" data-testid="rates-table">
          <thead className="table-head"><tr>{['', 'State', 'Rule', 'Checked', ''].map((h, i) => <th key={i} className="px-4 py-3 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 && <tr><td colSpan={5}><EmptyState icon={Plus} compact title="No Rows Yet" text="Add a PT or LWF row with Add a Row." /></td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-3 align-top font-medium">{r.kind === 'pt' ? 'Prof. tax' : 'LWF'}</td>
                <td className="px-4 py-3 align-top">{r.state}</td>
                <td className="px-4 py-3 align-top"><RuleText r={r} /></td>
                <td className="px-4 py-3 align-top"><ConfirmChip r={r} confirm={confirm} /></td>
                <td className="px-4 py-3 align-top text-right whitespace-nowrap">
                  {sure === r.id ? (
                    <span className="inline-flex items-center gap-1 text-xs">Delete?
                      <button type="button" className="btn-secondary text-xs py-0.5" disabled={del.isPending} onClick={() => del.mutate(r.id)}>Yes</button>
                      <button type="button" className="btn-secondary text-xs py-0.5" onClick={() => setSure(null)}>No</button></span>
                  ) : (<>
                    <button type="button" className="p-1 text-slate-400 hover:text-brand-700" aria-label={`Edit ${r.kind} ${r.state} from ${r.effective_from}`} onClick={() => setEdit({ state: r.state, rows: { [r.kind]: r }, kind: r.kind, correct: true })}><Pencil size={14} /></button>
                    <button type="button" className="p-1 text-slate-400 hover:text-red-600" aria-label={`Delete ${r.kind} ${r.state} from ${r.effective_from}`} onClick={() => setSure(r.id)}><Trash2 size={14} /></button>
                  </>)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {edit && <RateEditor state={edit.state} rows={edit.rows} kind={edit.kind} correct={edit.correct} onClose={() => setEdit(null)} />}
    </div>
  )
}

/* Roadmap 28 J: PT and LWF for every state, each row with its source and the advisor's confirmation. */
export default function StatutoryRates() {
  const [view, setView] = useState('state')
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 max-w-2xl">Professional tax and labour welfare fund, by the site's state. Every row is data: have your compliance advisor check it against the notification, then mark it confirmed.</p>
        <div className="inline-flex rounded-lg border border-slate-200 p-0.5" role="group" aria-label="View">
          {[['state', 'By State'], ['all', 'All Rows']].map(([v, l]) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}
              className={`px-3 py-1 text-sm rounded-md ${view === v ? 'bg-brand-600 text-white' : 'text-slate-600'}`}>{l}</button>))}
        </div>
      </div>
      {view === 'state' ? <ByState /> : <AllRows />}
    </div>
  )
}
