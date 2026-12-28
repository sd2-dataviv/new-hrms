import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Route, Plus, Pencil, Trash2, Loader2, X, FlaskConical, AlertTriangle, ArrowRight } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { confirmDiscard, focusFirstError, invalidProps } from '../services/validate'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import EmployeePick from './EmployeePick'
import { FieldError } from './journeyCommon'
import { Badge, Switch, useConfirm } from './hiringCommon'
import { StepsEditor, useApprovers } from './approvalSteps'

/* §78 A: HR designs who approves leave, overtime, attendance corrections and expense claims. A route: a company
 * (or every company), conditions on the request, 1-5 steps, a priority and an on / off switch. "Try a Request"
 * shows the route and the people at each step for an employee and the facts. The server checks everything again. */

const factOf = (kind, field) => (kind?.facts || []).find((f) => f.field === field)
const labelOf = (fact, v) => {
  const one = (x) => (fact?.options || []).find((o) => String(o.value) === String(x))?.label || String(x)
  return Array.isArray(v) ? v.map(one).join(', ') : one(v)
}
const opLabel = (meta, op) => (meta.ops || []).find((o) => o.value === op)?.label || op
const condText = (meta, kind, c) => { const f = factOf(kind, c.field); return `${f?.label || c.field} ${opLabel(meta, c.op)} ${labelOf(f, c.value)}` }
const whoLabel = (meta, who) => (meta.who || []).find((w) => w.value === who)?.label || who

function stepsText(meta, steps, people) {
  return (steps || []).map((s, i) => {
    const extra = s.who === 'people' ? (s.people || []).map((p) => people[String(p)] || `#${p}`).join(', ') : whoLabel(meta, s.who)
    return `${i + 1}. ${s.name}${extra && extra !== s.name ? ` (${extra})` : ''}`
  }).join(' → ')
}

const blankCond = (kind) => { const f = kind.facts[0]; return { field: f.field, op: f.ops[0], value: '' } }
const toForm = (r, kind, meta) => ({
  name: r?.name || '', entity_id: r ? (r.entity_id ? String(r.entity_id) : '') : (meta.group_hr ? '' : String(meta.entities[0]?.id || '')),
  priority: String(r?.priority ?? 100), active: r ? !!r.active : true,
  conditions: (r?.conditions || []).map((c) => ({ field: c.field, op: c.op, value: Array.isArray(c.value) ? c.value.map(String) : String(c.value ?? '') })),
  steps: (r?.steps?.length ? r.steps : [{ name: 'Reporting Manager', who: 'manager', people: [] }])
    .map((s) => ({ name: s.name || '', who: s.who, people: s.people || [] })),
})

function validate(f, kind) {
  const e = {}
  const name = f.name.trim()
  if (name.length < 2) e.name = 'Give the route a name (2 to 120 characters).'
  const p = Number(f.priority)
  if (!/^\d+$/.test(String(f.priority).trim()) || p < 1 || p > 999) e.priority = 'A whole number, 1 to 999.'
  f.conditions.forEach((c, i) => {
    const fact = factOf(kind, c.field)
    if (Array.isArray(c.value) ? !c.value.length : !String(c.value).trim()) e[`conditions.${i}.value`] = c.op === 'in' ? 'Choose at least one.' : 'Enter a value.'
    else if (fact?.type === 'number' && (Number.isNaN(Number(c.value)) || Number(c.value) < 0)) e[`conditions.${i}.value`] = 'Enter a number (0 or more).'
  })
  f.steps.forEach((s, i) => {
    const n = s.name.trim()
    if (n.length < 2 || n.length > 40) e[`steps.${i}.name`] = 'The step\'s name, 2 to 40 characters.'
    if (s.who === 'people' && !(s.people || []).length) e[`steps.${i}.people`] = 'Choose at least one person.'
  })
  return e
}

// {steps.0.name: '...'} -> {0: {name: '...'}} for the steps editor
const stepErrors = (errors) => {
  const out = {}
  for (const [k, v] of Object.entries(errors)) {
    const m = /^steps\.(\d+)\.(name|who|people)/.exec(k)
    if (m) out[m[1]] = { ...(out[m[1]] || {}), [m[2]]: v }
  }
  return out
}

function ConditionValue({ id, fact, cond, onChange, error }) {
  const ep = invalidProps(id, error)
  if (fact?.type === 'number') {
    return <input id={id} type="number" min={0} step="any" inputMode="decimal" className="input" value={cond.value} placeholder="e.g. 3"
      onChange={(e) => onChange(e.target.value)} {...ep} />
  }
  if (cond.op === 'in') {
    const chosen = Array.isArray(cond.value) ? cond.value : []
    return (
      <fieldset id={id} className="max-h-32 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-1.5" aria-describedby={error ? `${id}-error` : undefined}>
        <legend className="sr-only">{fact?.label}: choose</legend>
        {(fact?.options || []).map((o) => (
          <label key={o.value} className="flex min-h-11 items-center gap-2 px-1 text-sm sm:min-h-9">
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={chosen.includes(String(o.value))}
              onChange={(e) => onChange(e.target.checked ? [...chosen, String(o.value)] : chosen.filter((x) => x !== String(o.value)))} />
            <span className="[overflow-wrap:anywhere]">{o.label}</span>
          </label>
        ))}
        {!(fact?.options || []).length && <p className="text-xs text-slate-500">Nothing to choose yet</p>}
      </fieldset>
    )
  }
  return (
    <select id={id} className="input" value={cond.value} onChange={(e) => onChange(e.target.value)} {...ep}>
      <option value="">Choose…</option>
      {(fact?.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  )
}

function RouteEditor({ meta, kind, route, approvers, onClose }) {
  const qc = useQueryClient()
  const isNew = !route
  const initial = useMemo(() => toForm(route, kind, meta), [route, kind, meta])
  const [form, setForm] = useState(initial)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(initial)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const ref = useRef(null)
  useEffect(() => { ref.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' }); document.getElementById('rt-name')?.focus({ preventScroll: true }) }, [])

  const save = useMutation({
    mutationFn: (body) => (isNew ? api.post('/api/workflow/routes', body) : api.put(`/api/workflow/routes/${route.id}`, body)).then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['approval-routes'] }); toast.success(`${r.name} saved`); onClose() },
    onError: (e) => {
      const fe = fieldErrors(e)
      setErrors(fe)
      const shown = Object.keys(fe).filter((k) => /^(name|entity_id|priority|steps|conditions)(\.|$)/.test(k))
      setFormError(shown.length && shown.length === Object.keys(fe).length ? '' : errorText(e, 'Could not save the route'))
      toast.error(errorText(e, 'Could not save the route'))
      focusFirstError()
    },
  })
  const set = (patch) => setForm((f) => ({ ...f, ...patch }))
  const clear = (key) => setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => k !== key && !k.startsWith(`${key}.`))))
  const setCond = (i, patch) => { clear(`conditions.${i}`); set({ conditions: form.conditions.map((c, j) => (j === i ? { ...c, ...patch } : c)) }) }
  const submit = (e) => {
    e.preventDefault()
    const errs = validate(form, kind)
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const body = {
      name: form.name.trim(), entity_id: form.entity_id ? Number(form.entity_id) : null, priority: Number(form.priority), active: form.active,
      conditions: form.conditions.map((c) => ({ field: c.field, op: c.op, value: factOf(kind, c.field)?.type === 'number' ? Number(c.value) : c.value })),
      steps: form.steps.map((s) => ({ name: s.name.trim(), who: s.who, people: s.who === 'people' ? s.people : [] })),
    }
    save.mutate(isNew ? { kind: kind.key, ...body } : body)
  }

  return (
    <form ref={ref} onSubmit={submit} className="card p-4 space-y-5 scroll-mt-4" data-testid="route-form" noValidate>
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2 min-w-0 [overflow-wrap:anywhere]">
          <Route size={16} className="text-brand-600 shrink-0" aria-hidden="true" /> {isNew ? `New ${kind.label} Route` : `Edit ${route.name}`}
        </h3>
        <button type="button" onClick={close} aria-label="Close" title="Close" className="btn-icon text-slate-500"><X size={18} aria-hidden="true" /></button>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[2fr_1.5fr_1fr]">
        <div className="min-w-0">
          <label className="label label-req" htmlFor="rt-name">Name</label>
          <input id="rt-name" className="input" maxLength={120} placeholder="e.g. Long Leave" value={form.name}
            onChange={(e) => { set({ name: e.target.value }); clear('name') }} data-testid="route-name" {...invalidProps('rt-name', errors.name)} />
          <FieldError id="rt-name-error" text={errors.name} />
        </div>
        <div className="min-w-0">
          <label className="label" htmlFor="rt-company">Company</label>
          <select id="rt-company" className="input" value={form.entity_id} data-testid="route-company"
            onChange={(e) => { set({ entity_id: e.target.value }); clear('entity_id') }} {...invalidProps('rt-company', errors.entity_id)}>
            {meta.group_hr && <option value="">Every Company</option>}
            {meta.entities.map((x) => <option key={x.id} value={String(x.id)}>{x.name}</option>)}
          </select>
          <FieldError id="rt-company-error" text={errors.entity_id} />
        </div>
        <div className="min-w-0">
          <label className="label label-req" htmlFor="rt-priority">Priority</label>
          <input id="rt-priority" type="number" inputMode="numeric" min={1} max={999} step={1} className="input" value={form.priority}
            onChange={(e) => { set({ priority: e.target.value }); clear('priority') }} data-testid="route-priority" aria-describedby="rt-priority-hint"
            {...(errors.priority ? { 'aria-invalid': true, 'aria-describedby': 'rt-priority-error rt-priority-hint' } : {})} />
          <p id="rt-priority-hint" className="mt-1 text-xs text-slate-500">Lower is tried first</p>
          <FieldError id="rt-priority-error" text={errors.priority} />
        </div>
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-800">When <span className="font-normal text-slate-500">(leave empty for every {kind.label.toLowerCase()} request)</span></legend>
        {form.conditions.length === 0 && <p className="text-xs text-slate-500">No conditions: every request of this kind takes this route.</p>}
        {form.conditions.map((c, i) => {
          const fact = factOf(kind, c.field)
          const vErr = errors[`conditions.${i}.value`]
          const fErr = errors[`conditions.${i}.field`] || errors[`conditions.${i}.op`]
          return (
            <div key={i} className="rounded-lg border border-slate-200 p-3" data-testid={`route-cond-${i}`}>
              <div className="grid grid-cols-1 items-start gap-2 sm:grid-cols-[1fr_auto_1.2fr_auto]">
                <div className="min-w-0">
                  <label className="sr-only" htmlFor={`rt-cond-field-${i}`}>Condition {i + 1}: detail</label>
                  <select id={`rt-cond-field-${i}`} className="input" value={c.field} {...invalidProps(`rt-cond-field-${i}`, fErr)}
                    onChange={(e) => { const f = factOf(kind, e.target.value); setCond(i, { field: e.target.value, op: f.ops[0], value: '' }) }}>
                    {kind.facts.map((f) => <option key={f.field} value={f.field}>{f.label}</option>)}
                  </select>
                  {fact?.hint && <p className="mt-1 text-xs text-slate-500">{fact.hint}</p>}
                  <FieldError id={`rt-cond-field-${i}-error`} text={fErr} />
                </div>
                <div>
                  <label className="sr-only" htmlFor={`rt-cond-op-${i}`}>Condition {i + 1}: how to compare</label>
                  <select id={`rt-cond-op-${i}`} className="input sm:w-40" value={c.op}
                    onChange={(e) => setCond(i, { op: e.target.value, value: e.target.value === 'in' ? [] : Array.isArray(c.value) ? '' : c.value })}>
                    {(fact?.ops || []).map((o) => <option key={o} value={o}>{opLabel(meta, o)}</option>)}
                  </select>
                </div>
                <div className="min-w-0">
                  <label className="sr-only" htmlFor={`rt-cond-value-${i}`}>Condition {i + 1}: value</label>
                  <ConditionValue id={`rt-cond-value-${i}`} fact={fact} cond={c} error={vErr} onChange={(value) => setCond(i, { value })} />
                  <FieldError id={`rt-cond-value-${i}-error`} text={vErr} />
                </div>
                <button type="button" className="btn-icon justify-self-end text-slate-500 hover:text-red-700" aria-label={`Remove condition ${i + 1}`}
                  title="Remove" onClick={() => { setErrors({}); set({ conditions: form.conditions.filter((_, j) => j !== i) }) }}>
                  <Trash2 size={15} aria-hidden="true" />
                </button>
              </div>
            </div>
          )
        })}
        <button type="button" className="btn-secondary px-3 py-1.5 text-xs" disabled={form.conditions.length >= (meta.max_conditions || 10)}
          onClick={() => set({ conditions: [...form.conditions, blankCond(kind)] })} data-testid="route-add-cond">
          <Plus size={14} aria-hidden="true" /> Add Condition
        </button>
        <FieldError id="rt-conditions-error" text={errors.conditions} />
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-800">Steps <span className="font-normal text-slate-500">(in order; a step that finds nobody goes to HR)</span></legend>
        <StepsEditor value={form.steps} onChange={(steps) => { setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !k.startsWith('steps')))); set({ steps }) }}
          whoOptions={meta.who} max={meta.max_steps || 5} idPrefix="rt-step" errors={stepErrors(errors)} peopleOptions={approvers}
          rowTestid="route-step" addLabel="Add a Step" newStep={() => ({ name: 'HR', who: 'hr', people: [] })} />
        <FieldError id="rt-steps-error" text={errors.steps} />
      </fieldset>

      <Switch id="rt-active" label="On" hint="Off: new requests skip this route (requests on their way keep their steps)." checked={form.active}
        onChange={(on) => set({ active: on })} testid="route-active" />

      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="route-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {formError}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="route-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Route'}
        </button>
      </div>
    </form>
  )
}

function RouteRow({ meta, kind, route, people, onEdit }) {
  const qc = useQueryClient()
  const [ask, dialog] = useConfirm()
  const mine = meta.group_hr || route.entity_id != null
  const toggle = useMutation({
    mutationFn: (on) => api.put(`/api/workflow/routes/${route.id}`, { active: on }).then((r) => r.data),
    onSuccess: (r) => toast.success(r.active ? `${r.name} is on` : `${r.name} is off`),
    onError: (e) => toast.error(errorText(e, 'Could not change the route')),
    onSettled: () => qc.invalidateQueries({ queryKey: ['approval-routes'] }),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/workflow/routes/${route.id}`),
    onSuccess: () => toast.success(`${route.name} deleted`),
    onError: (e) => toast.error(errorText(e, 'Could not delete the route')),
    onSettled: () => qc.invalidateQueries({ queryKey: ['approval-routes'] }),
  })
  const checked = toggle.isPending ? !!toggle.variables : !!route.active
  const conds = route.conditions.map((c) => condText(meta, kind, c))
  return (
    <li className={`px-4 py-3 ${route.active ? '' : 'is-off'}`} data-testid={`route-${route.id}`}>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{route.name}</p>
            <Badge tone="slate">{route.entity || 'Every Company'}</Badge>
            <Badge tone="slate" testid={`route-priority-${route.id}`}>Priority {route.priority}</Badge>
            {!route.active && <Badge tone="slate">Off</Badge>}
            {route.open_flows > 0 && <Badge tone="amber">{route.open_flows} on their way</Badge>}
          </div>
          <p className="text-xs text-slate-600 [overflow-wrap:anywhere]">{conds.length ? `When ${conds.join(' and ')}` : 'Every request'}</p>
          <p className="text-sm text-slate-800 [overflow-wrap:anywhere]" data-testid={`route-steps-${route.id}`}>{stepsText(meta, route.steps, people)}</p>
          {route.updated_by && <p className="text-xs text-slate-500">Changed by {route.updated_by}</p>}
        </div>
        {mine ? (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Switch id={`route-on-${route.id}`} label={<span className="sr-only">{route.name}: on</span>} checked={checked} disabled={toggle.isPending}
              onChange={(on) => toggle.mutate(on)} testid={`route-toggle-${route.id}`} />
            <button type="button" className="btn-secondary px-3 py-1.5 text-xs" onClick={() => onEdit(route)} aria-label={`Edit ${route.name}`} data-testid={`route-edit-${route.id}`}>
              <Pencil size={14} aria-hidden="true" /> Edit
            </button>
            <button type="button" className="btn-icon text-slate-500 hover:text-red-700" disabled={del.isPending} aria-label={`Delete ${route.name}`} title="Delete"
              data-testid={`route-delete-${route.id}`}
              onClick={async () => { if (await ask({ title: 'Delete the Route?', text: `Delete ${route.name}? Requests on their way keep their steps.`, confirmLabel: 'Delete', danger: true })) del.mutate() }}>
              {del.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Trash2 size={15} aria-hidden="true" />}
            </button>
          </div>
        ) : <p className="text-xs text-slate-500 shrink-0">Group HR changes this one</p>}
      </div>
      {dialog}
    </li>
  )
}

function TryRequest({ meta }) {
  const [kindKey, setKindKey] = useState(meta.kinds[0]?.key || 'leave')
  const [employee, setEmployee] = useState('')
  const [facts, setFacts] = useState({})
  const [err, setErr] = useState('')
  const kind = meta.kinds.find((k) => k.key === kindKey) || meta.kinds[0]
  const go = useMutation({
    mutationFn: (body) => api.post('/api/workflow/routes/preview', body).then((r) => r.data),
    onError: (e) => setErr(errorText(e, 'Could not try the request')),
  })
  const res = go.data
  const submit = (e) => {
    e.preventDefault()
    if (!employee) { setErr('Choose the employee.'); document.getElementById('try-employee')?.focus(); return }
    setErr('')
    const body = {}
    for (const f of kind.facts) if (facts[f.field] !== undefined && facts[f.field] !== '') body[f.field] = f.type === 'number' ? Number(facts[f.field]) : facts[f.field]
    go.mutate({ kind: kind.key, employee_id: Number(employee), facts: body })
  }
  return (
    <section className="card p-4 space-y-3" aria-labelledby="try-title" data-testid="route-try">
      <div>
        <h3 id="try-title" className="text-sm font-semibold text-slate-900 flex items-center gap-2"><FlaskConical size={16} className="text-brand-600" aria-hidden="true" /> Try a Request</h3>
        <p className="text-xs text-slate-500 mt-0.5">Pick an employee and what they would ask for: see the route it takes and who decides each step today. Nothing is saved.</p>
      </div>
      <form className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={submit} noValidate>
        <div className="min-w-0">
          <label className="label" htmlFor="try-kind">Request</label>
          <select id="try-kind" className="input" value={kindKey} onChange={(e) => { setKindKey(e.target.value); setFacts({}); go.reset() }} data-testid="try-kind">
            {meta.kinds.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
          </select>
        </div>
        <div className="min-w-0">
          <label className="label label-req" htmlFor="try-employee">Employee</label>
          <EmployeePick id="try-employee" value={employee} onChange={(e) => { setEmployee(e.target.value); setErr(''); go.reset() }}
            placeholder="Choose…" testid="try-employee" {...invalidProps('try-employee', err && !employee ? err : '')} />
        </div>
        {kind.facts.filter((f) => f.field !== 'department').map((f) => (
          <div key={f.field} className="min-w-0">
            <label className="label" htmlFor={`try-${f.field}`}>{f.label}</label>
            {f.type === 'number' ? (
              <input id={`try-${f.field}`} type="number" min={0} step="any" inputMode="decimal" className="input" value={facts[f.field] ?? ''}
                onChange={(e) => setFacts({ ...facts, [f.field]: e.target.value })} data-testid={`try-fact-${f.field}`} />
            ) : (
              <select id={`try-${f.field}`} className="input" value={facts[f.field] ?? ''} onChange={(e) => setFacts({ ...facts, [f.field]: e.target.value })}
                data-testid={`try-fact-${f.field}`}>
                <option value="">Any</option>
                {(f.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            )}
          </div>
        ))}
        <div className="sm:col-span-2 lg:col-span-4 flex flex-wrap items-center gap-3">
          <button type="submit" className="btn-primary" disabled={go.isPending} data-testid="try-go">
            {go.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ArrowRight size={15} className="rtl:rotate-180" aria-hidden="true" />} Try
          </button>
          {err && <p id="try-employee-error" className="text-sm text-red-700" role="alert">{err}</p>}
        </div>
      </form>
      <div role="status" aria-live="polite">
        {res && (
          <div className="rounded-lg bg-slate-50 p-3 text-sm" data-testid="try-result">
            {res.route ? (
              <>
                <p className="font-medium text-slate-900">Route: {res.route.name}</p>
                <ol className="mt-2 space-y-1">
                  {res.steps.map((s) => (
                    <li key={s.n} className="[overflow-wrap:anywhere]" data-testid={`try-step-${s.n}`}>
                      <span className="font-medium">{s.n}. {s.name}</span> <span className="text-slate-500">({s.who_label})</span>:{' '}
                      {s.fallback && <span className="text-amber-800">no one found, HR decides: </span>}
                      {s.people.map((p) => p.name).join(', ') || 'no one'}
                    </li>
                  ))}
                </ol>
              </>
            ) : <p className="text-slate-700">No route applies: the built-in steps are used ({res.builtin}).</p>}
          </div>
        )}
      </div>
    </section>
  )
}

export default function ApprovalRoutes() {
  const q = useQuery({ queryKey: ['approval-routes'], queryFn: () => api.get('/api/workflow/routes').then((r) => r.data) })
  const approvers = useApprovers()
  const [editor, setEditor] = useState(null)          // { kind, route?, seq }
  const open = (kind, route) => setEditor((e) => ({ kind, route, seq: (e?.seq || 0) + 1 }))
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the approval routes" testId="routes-load-error" />
  const { meta, routes = [], people = {} } = q.data
  const editKind = editor && meta.kinds.find((k) => k.key === editor.kind)
  return (
    <div className="space-y-4" data-testid="routes-page">
      <p className="text-sm text-slate-500">
        Choose who approves each kind of request. When someone sends one, the first matching route that is on is used: their
        company's own routes first, then those for every company, the lowest priority number first. With no match, the built-in
        steps apply. A request keeps the steps it started with, even if the route changes later; HR covering the person can step in on
        the current step.
      </p>
      <TryRequest meta={meta} />
      {editor && editKind && (
        <RouteEditor key={`${editor.kind}-${editor.route?.id || 'new'}-${editor.seq}`} meta={meta} kind={editKind} route={editor.route}
          approvers={approvers.data} onClose={() => setEditor(null)} />
      )}
      {meta.kinds.map((k) => {
        const rows = routes.filter((r) => r.kind === k.key)
        return (
          <section key={k.key} className="card overflow-hidden" aria-labelledby={`routes-${k.key}-title`} data-testid={`routes-kind-${k.key}`}>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
              <h3 id={`routes-${k.key}-title`} className="font-semibold text-slate-900">{k.label} <span className="text-sm font-normal text-slate-500">· {rows.length}</span></h3>
              <button type="button" className="btn-secondary px-3 py-1.5 text-xs" onClick={() => open(k.key)} data-testid={`route-new-${k.key}`}>
                <Plus size={14} aria-hidden="true" /> New Route
              </button>
            </div>
            {rows.length === 0 ? (
              <EmptyState icon={Route} compact title="No Routes" text={`The built-in steps apply: ${k.builtin}.`} testid={`routes-empty-${k.key}`} />
            ) : (
              <ul className="divide-y divide-slate-100">
                {rows.map((r) => <RouteRow key={r.id} meta={meta} kind={k} route={r} people={people} onEdit={(x) => open(k.key, x)} />)}
              </ul>
            )}
          </section>
        )
      })}
    </div>
  )
}
