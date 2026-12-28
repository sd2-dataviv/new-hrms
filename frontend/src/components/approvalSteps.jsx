import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Plus, Trash2, ArrowUp, ArrowDown, Check, X, Clock3, Circle } from 'lucide-react'
import api from '../services/api'
import { invalidProps } from '../services/validate'
import { FieldError } from './journeyCommon'
import { useI18n } from '../i18n'

/* §78 A: approval steps, shared by the Approval Routes designer, Manpower's levels and review template stages.
 * A step is { name, who, people: [employee ids] }; the people picker shows when who is "people" (or always). */

// Active managers and HR: the people a step can name (and who can stand in)
export function useApprovers(enabled = true) {
  return useQuery({
    queryKey: ['workflow-approvers'],
    queryFn: () => api.get('/api/workflow/approvers').then((r) => r.data),
    staleTime: 60_000, enabled,
  })
}

const errorsOf = (e) => (typeof e === 'string' ? { name: e } : e || {})

function PeoplePick({ id, label, value, onChange, options, error, disabled }) {
  const [q, setQ] = useState('')
  const chosen = useMemo(() => new Set((value || []).map(Number)), [value])
  const word = q.trim().toLowerCase()
  const shown = options.filter((p) => chosen.has(p.id) || !word || String(p.name || '').toLowerCase().includes(word)).slice(0, 200)
  const toggle = (pid, on) => onChange(on ? [...chosen, pid] : [...chosen].filter((x) => x !== pid))
  return (
    <fieldset className="min-w-0" disabled={disabled}>
      <legend className="label">{label}</legend>
      <input id={id} type="search" className="input text-sm" maxLength={60} placeholder="Search people" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label={`${label}: search`} {...invalidProps(id, error)} />
      <div className="mt-1 max-h-32 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-1" role="group" aria-label={label}>
        {shown.length === 0 ? <p className="px-1.5 py-1 text-xs text-slate-500">No one found</p> : shown.map((p) => (
          <label key={p.id} className="flex min-h-11 items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-slate-50 sm:min-h-9">
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={chosen.has(p.id)}
              onChange={(e) => toggle(p.id, e.target.checked)} />
            <span className="min-w-0 [overflow-wrap:anywhere]">{p.name}{p.role === 'admin' ? ' (HR)' : ''}</span>
          </label>
        ))}
      </div>
      {chosen.size > 0 && <p className="mt-1 text-xs text-slate-500">{chosen.size} chosen</p>}
      <FieldError id={`${id}-error`} text={error} />
    </fieldset>
  )
}

/* One step: its name, who approves and (named people) whom. `error`: the name's message, or {name, who, people}. */
export function StepRow({
  value, onChange, whoOptions, peopleOptions, peopleAlways = false, id, error, testid, onRemove, onMove,
  index = 0, count = 1, disabled = false, what = 'step',
}) {
  const v = value || { name: '', who: whoOptions?.[0]?.value || '', people: [] }
  const errs = errorsOf(error)
  const showPeople = peopleAlways || v.who === 'people'
  const tool = 'inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-800 disabled:opacity-30 sm:min-h-9 sm:min-w-9'
  return (
    <div className="grid items-start gap-2 sm:grid-cols-[1fr_1fr_1.5fr_auto]" data-testid={testid}>
      <div className="min-w-0">
        <label className="label label-req" htmlFor={`${id}-name`}>Name</label>
        <input id={`${id}-name`} className="input" value={v.name} maxLength={40} disabled={disabled}
          onChange={(e) => onChange({ ...v, name: e.target.value })} {...invalidProps(`${id}-name`, errs.name)} />
        <FieldError id={`${id}-name-error`} text={errs.name} />
      </div>
      <div className="min-w-0">
        <label className="label" htmlFor={`${id}-who`}>Who Approves</label>
        <select id={`${id}-who`} className="input" value={v.who} disabled={disabled} {...invalidProps(`${id}-who`, errs.who)}
          onChange={(e) => onChange({ ...v, who: e.target.value, people: peopleAlways || e.target.value === 'people' ? v.people || [] : [] })}>
          {(whoOptions || []).map((w) => <option key={w.value} value={w.value}>{w.label}</option>)}
        </select>
        <FieldError id={`${id}-who-error`} text={errs.who} />
      </div>
      {showPeople ? (
        <PeoplePick id={`${id}-people`} label={peopleAlways ? 'Also These People' : 'People'} value={v.people} disabled={disabled}
          onChange={(people) => onChange({ ...v, people })} options={peopleOptions || []} error={errs.people} />
      ) : <span className="hidden sm:block" aria-hidden="true" />}
      <div className="flex items-center gap-0.5 sm:pt-6">
        {onMove && <>
          <button type="button" className={tool} disabled={disabled || index === 0} onClick={() => onMove(index, -1)}
            aria-label={`Move ${what} ${index + 1} up`} title="Move up"><ArrowUp size={15} aria-hidden="true" /></button>
          <button type="button" className={tool} disabled={disabled || index === count - 1} onClick={() => onMove(index, 1)}
            aria-label={`Move ${what} ${index + 1} down`} title="Move down"><ArrowDown size={15} aria-hidden="true" /></button>
        </>}
        {onRemove && (
          <button type="button" className={`${tool} hover:text-red-700`} disabled={disabled} onClick={onRemove}
            aria-label={`Remove ${what} ${index + 1}`} title="Remove"><Trash2 size={15} aria-hidden="true" /></button>
        )}
      </div>
    </div>
  )
}

/* The steps in order, 1 to `max` (at least one). errors: {index: message | {name, who, people}}.
 * people: the people to pick from (left out: active managers and HR from the server). */
export function StepsEditor({
  value, onChange, whoOptions, max = 5, idPrefix = 'step', errors = {}, disabled = false,
  peopleOptions, peopleAlways = false, rowTestid = 'step-row', addLabel = 'Add a Step', newStep, reorder = true, what = 'step',
}) {
  const steps = value || []
  const fetched = useApprovers(!peopleOptions)
  const people = peopleOptions || fetched.data || []
  const set = (i, s) => onChange(steps.map((x, j) => (j === i ? s : x)))
  const move = (i, d) => {
    const j = i + d
    if (j < 0 || j >= steps.length) return
    const next = [...steps]
    ;[next[i], next[j]] = [next[j], next[i]]
    onChange(next)
  }
  const blank = () => (newStep ? newStep(steps.length) : { name: '', who: whoOptions?.[0]?.value || '', people: [] })
  return (
    <div className="space-y-3">
      {steps.map((s, i) => (
        <StepRow key={i} id={`${idPrefix}-${i}`} value={s} onChange={(x) => set(i, x)} whoOptions={whoOptions}
          peopleOptions={people} peopleAlways={peopleAlways} error={errors[i]} testid={rowTestid} index={i} count={steps.length}
          disabled={disabled} what={what} onMove={reorder && steps.length > 1 ? move : null}
          onRemove={steps.length > 1 ? () => onChange(steps.filter((_, j) => j !== i)) : null} />
      ))}
      {steps.length < max && !disabled && (
        <button type="button" className="btn-secondary text-sm" onClick={() => onChange([...steps, blank()])}
          data-testid={`${idPrefix}-add`}><Plus size={15} aria-hidden="true" /> {addLabel}</button>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────── a request's route (the people who decide it) */

// {request id: its steps} for the requests of one kind that are on a route (one call for a list)
export function useFlows(kind, ids, enabled = true) {
  const list = [...new Set((ids || []).filter(Boolean).map(Number))].sort((a, b) => a - b)
  const q = useQuery({
    queryKey: ['approval-flows', kind, list.join(',')],
    queryFn: () => api.get('/api/workflow/flows', { params: { kind, ids: list.join(',') } }).then((r) => r.data),
    enabled: enabled && list.length > 0, staleTime: 15_000,
  })
  return q.data || {}
}

// "Step 2 of 3: Department Head" (key: lv.step or exp.step), for the person's own request
export function stepText(t, key, flow) {
  return flow && flow.status === 'open' ? t(key, { n: flow.step, m: flow.steps_count, name: flow.current_name }) : ''
}

const TONE = {
  approved: ['bg-emerald-50 text-emerald-700', Check], rejected: ['bg-red-50 text-red-700', X],
  current: ['bg-amber-50 text-amber-800', Clock3], waiting: ['bg-slate-100 text-slate-600', Circle],
}

// The steps of a routed request for its approvers and HR: done (by whom), the current one (waiting for whom), the next
export function RouteSteps({ flow, testid }) {
  const { t } = useI18n()
  if (!flow?.steps?.length) return null
  const detail = (s) => {
    if (s.state === 'approved') return t(s.as === 'stepped_in' ? 'lv.route.stepped' : 'lv.route.by', { name: s.by?.name || '' })
    if (s.state === 'rejected') return t('lv.route.rejected', { name: s.by?.name || '' })
    if (s.state === 'current') {
      return s.fallback ? t('lv.route.to_hr') : t('lv.route.waiting', { names: (s.approvers || []).map((p) => p.name).join(', ') })
    }
    return ''
  }
  return (
    <ol className="mt-1 flex flex-wrap gap-1" aria-label={`${t('lv.route.label')}: ${flow.route_name}`} data-testid={testid}>
      {flow.steps.map((s) => {
        const [tone, Icon] = TONE[s.state] || TONE.waiting
        const text = detail(s)
        return (
          <li key={s.n} className={`chip max-w-full whitespace-normal [overflow-wrap:anywhere] ${tone}`}
            data-testid={testid ? `${testid}-${s.n}` : undefined} data-state={s.state}>
            <Icon size={11} className="shrink-0" aria-hidden="true" />
            <span>{s.n}. {s.name}{text ? <span className="font-normal"> · {text}</span>
              : flow.status === 'open' && <span className="sr-only"> · {t('lv.route.next')}</span>}</span>
          </li>
        )
      })}
    </ol>
  )
}
