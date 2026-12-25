import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Plus, Pencil, Copy, Trash2, Loader2, X, AlertTriangle, ArrowUp, ArrowDown, ListChecks, Eye, Milestone,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { confirmDiscard, focusFirstError } from '../services/validate'
import EmptyState from './EmptyState'
import { useCustomFields } from './CustomFields'
import {
  CHOICES, choiceLabel, letterLabel, FieldError, errProps, errAt, KindBadge, usePeople, personText, offsetText, dLabel,
  fmtDay, todayIso,
} from './journeyCommon'
import { useExitMeta } from './exitCommon'

/* Phase 11 A: Journeys > Templates (HR). A template is the list of steps a journey is made
 * from; its conditions say who it fits (the best fit, the most conditions, is picked when a
 * journey starts). Running journeys keep their own copy: editing only changes new ones. */

let seq = 0
const nextKey = () => { seq += 1; return `s${seq}` }
const asList = (v) => (v === null || v === undefined || v === '' ? [] : Array.isArray(v) ? v.map(String) : [String(v)])

const blankItem = () => ({ item: '', quantity: '1', size: '' })
const blankStep = () => ({
  _k: nextKey(), title: '', owner: 'hr', offset_days: '0', type: 'checklist', required: true, help: '',
  items: [blankItem()], message: '', text: '', url: '', fields: [], document_type: '', course_id: '', due_days: '7', exit_kinds: [],
})
const toStep = (s) => ({
  ...blankStep(), title: s.title || '', owner: s.owner || 'hr', offset_days: String(s.offset_days ?? 0), type: s.type || 'checklist',
  required: s.required !== false, help: s.help || '',
  items: s.config?.items?.length ? s.config.items.map((i) => ({ item: i.item || '', quantity: String(i.quantity ?? 1), size: i.size || '' })) : [blankItem()],
  message: s.config?.message || '', text: s.config?.text || '', url: s.config?.url || '',
  fields: s.config?.fields || [], document_type: s.config?.document_type || '',
  course_id: s.config?.course_id ? String(s.config.course_id) : '', due_days: String(s.config?.due_days ?? 7),
  exit_kinds: s.config?.exit_kinds || [],
})
const blankConditions = () => ({ entity_id: '', location_id: '', department: '', employment_type: [], pay_basis: [], country: [], site_type: '' })
const toConditions = (c = {}) => ({
  entity_id: asList(c.entity_id)[0] || '', location_id: asList(c.location_id)[0] || '',
  department: asList(c.department).join(', '),
  employment_type: asList(c.employment_type), pay_basis: asList(c.pay_basis), country: asList(c.country), site_type: asList(c.site_type)[0] || '',
})
const blankTemplate = (kind = 'onboarding') => ({ name: '', kind, description: '', is_active: true, conditions: blankConditions(), steps: [blankStep()] })
const toForm = (t) => ({
  name: t.name || '', kind: t.kind || 'onboarding', description: t.description || '', is_active: t.is_active !== false,
  conditions: toConditions(t.conditions), steps: (t.steps?.length ? t.steps : [{}]).map(toStep),
})

function stepConfig(s) {
  if (s.type === 'issue_ppe') {
    return {
      items: s.items.filter((i) => i.item.trim()).map((i) => ({
        item: i.item.trim(), quantity: Math.max(1, Math.min(99, parseInt(i.quantity, 10) || 1)), ...(i.size ? { size: i.size } : {}),
      })),
    }
  }
  if (s.type === 'whatsapp') return { message: s.message.trim() }
  if (s.type === 'acknowledge') return { text: s.text.trim() || 'I have read and accept this.', ...(s.url.trim() ? { url: s.url.trim() } : {}) }
  if (s.type === 'form') return { fields: s.fields }
  if (s.type === 'letter') return { document_type: s.document_type }
  if (s.type === 'assign_course') return { course_id: Number(s.course_id), due_days: Number(s.due_days) }   // 34 J
  return {}
}

function conditionsBody(c) {
  const out = {}
  if (c.entity_id) out.entity_id = Number(c.entity_id)
  if (c.location_id) out.location_id = Number(c.location_id)
  const deps = c.department.split(',').map((x) => x.trim()).filter(Boolean)
  if (deps.length) out.department = deps.length === 1 ? deps[0] : deps
  for (const k of ['employment_type', 'pay_basis', 'country']) if (c[k].length) out[k] = c[k]
  if (c.site_type) out.site_type = c.site_type
  return out
}

function toBody(form, isNew) {
  const body = {
    name: form.name.trim(),
    description: form.description.trim() || (isNew ? null : ''),
    conditions: conditionsBody(form.conditions),
    is_active: form.is_active,
    steps: form.steps.map((s) => ({
      title: s.title.trim(), owner: s.owner, offset_days: Number(s.offset_days), required: s.required, type: s.type,
      help: s.help.trim() || null,
      // 69: an exit step only for some kinds of exit (none ticked: every kind)
      config: { ...stepConfig(s), ...(form.kind === 'exit' && s.exit_kinds.length ? { exit_kinds: s.exit_kinds } : {}) },
    })),
  }
  if (isNew) body.kind = form.kind
  return body
}

function validate(form) {
  const e = {}
  if (form.name.trim().length < 2) e.name = 'Give it a name (at least 2 letters).'
  if (!form.steps.length) e.steps = 'Add at least one step.'
  form.steps.forEach((s, i) => {
    if (s.title.trim().length < 2) e[`steps.${i}.title`] = 'What is the step? (at least 2 letters)'
    const n = Number(s.offset_days)
    if (String(s.offset_days).trim() === '' || !Number.isInteger(n) || n < -365 || n > 365) e[`steps.${i}.offset_days`] = 'Whole days, -365 to 365 (minus is before the day).'
    if (s.type === 'issue_ppe') {
      const named = s.items.filter((x) => x.item.trim())
      if (!named.length) e[`steps.${i}.config`] = 'List at least one item.'
      s.items.forEach((x, k) => {
        const q = Number(x.quantity)
        if (x.item.trim() && (!Number.isInteger(q) || q < 1 || q > 99)) e[`steps.${i}.config.items.${k}.quantity`] = '1 to 99.'
      })
    }
    if (s.type === 'whatsapp' && (s.message.trim().length < 2 || s.message.trim().length > 500)) e[`steps.${i}.config`] = 'Write the message (2 to 500 characters).'
    if (s.type === 'form' && !s.fields.length) e[`steps.${i}.config`] = 'Pick at least one custom field.'
    if (s.type === 'letter' && !s.document_type) e[`steps.${i}.config`] = 'Choose the letter.'
    if (s.type === 'assign_course' && !s.course_id) e[`steps.${i}.config`] = 'Choose the course.'
    if (s.type === 'assign_course' && !(Number.isInteger(Number(s.due_days)) && Number(s.due_days) >= 0 && Number(s.due_days) <= 365)) e[`steps.${i}.config`] = 'Due within 0 to 365 days.'
    if (s.type === 'acknowledge' && s.url.trim() && !/^https?:\/\//i.test(s.url.trim())) e[`steps.${i}.config`] = 'The link starts with https://'
  })
  return e
}

// 34 J: the course a joiner is given on the step's day (Learning)
function AssignCourseStep({ s, i, set }) {
  const courses = useQuery({ queryKey: ['learning-courses'], queryFn: () => api.get('/api/learning/courses').then((r) => r.data), staleTime: 60_000 })
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <div>
        <label className="label" htmlFor={`st-course-${i}`}>Course</label>
        <select id={`st-course-${i}`} className="input min-h-11 sm:min-h-0" value={s.course_id} onChange={(e) => set({ course_id: e.target.value })} data-testid={`st-course-${i}`}>
          <option value="">Choose a course</option>
          {(courses.data || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </select>
      </div>
      <div>
        <label className="label" htmlFor={`st-due-${i}`}>Due within (days)</label>
        <input id={`st-due-${i}`} type="number" inputMode="numeric" min={0} max={365} className="input w-24 min-h-11 sm:min-h-0" dir="ltr"
          value={s.due_days} onChange={(e) => set({ due_days: e.target.value })} />
      </div>
      <p className="text-xs text-slate-400 sm:col-span-2">Runs by itself on its day once the person has joined: the course is added to their Learning list. Courses are made under <Link to="/learning/admin" className="underline">Learning admin</Link>.</p>
    </div>
  )
}

// Which server error keys show next to an input; the rest go in the box at the bottom
const SHOWN = /^(name|kind|description|is_active|steps)$|^conditions(\.|$)|^steps\.\d+(\.|$)/

export function conditionChips(conditions, { labels, sites = [], entities = [] }) {
  return Object.entries(conditions || {}).filter(([, v]) => !(v === null || v === '' || (Array.isArray(v) && !v.length))).map(([k, v]) => {
    const vals = asList(v)
    const text = k === 'location_id' ? vals.map((x) => sites.find((s) => String(s.id) === x)?.name || `Site ${x}`)
      : k === 'entity_id' ? vals.map((x) => entities.find((s) => String(s.id) === x)?.name || `Company ${x}`)
        : k === 'department' ? vals : k === 'site_type' ? vals.map((x) => (x === 'office' ? 'Office' : 'Factory')) : vals.map((x) => choiceLabel(k, x))
    return [k, `${labels.conditions[k] || k}: ${text.join(', ')}`]
  })
}

/* ─────────────────────────────────────────────────────────────── timeline */

function StepTimeline({ steps, labels }) {
  const groups = useMemo(() => {
    const m = new Map()
    steps.forEach((s) => {
      const d = Number(s.offset_days)
      if (!Number.isInteger(d)) return
      if (!m.has(d)) m.set(d, [])
      m.get(d).push(s)
    })
    return [...m.entries()].sort((a, b) => a[0] - b[0])
  }, [steps])
  const offs = groups.map(([d]) => d)
  const min = Math.min(0, ...offs)
  const max = Math.max(0, ...offs)
  const span = max - min || 1
  const pos = (d) => `${((d - min) / span) * 100}%`
  return (
    <div className="rounded-lg bg-slate-50 p-3" data-testid="tpl-timeline">
      <p className="text-xs font-medium text-slate-600 flex items-center gap-1.5"><Milestone size={13} aria-hidden="true" /> Timeline</p>
      <div className="relative mx-5 mt-7 mb-2 h-1 rounded bg-slate-200" aria-hidden="true">
        {groups.map(([d, list]) => (
          <span key={d} title={`${dLabel(d)}: ${list.map((s) => s.title || 'Untitled').join(', ')}`}
            className={`absolute top-1/2 -mt-1.5 -ms-1.5 h-3 w-3 rounded-full ring-2 ring-white ${d === 0 ? 'bg-brand-600' : d < 0 ? 'bg-sky-500' : 'bg-emerald-500'}`}
            style={{ insetInlineStart: pos(d) }} />
        ))}
        {[...new Set([min, 0, max])].map((d) => (
          <span key={`l${d}`} dir="ltr" className={`absolute -top-6 -ms-6 w-12 text-center text-[11px] font-mono ${d === 0 ? 'font-semibold text-brand-700' : 'text-slate-500'}`}
            style={{ insetInlineStart: pos(d) }}>
            {dLabel(d)}
          </span>
        ))}
      </div>
      <ol className="mt-4 space-y-1.5">
        {groups.map(([d, list]) => (
          <li key={d} className="flex gap-2 text-xs" data-testid={`tpl-timeline-${d}`}>
            <span dir="ltr" className={`w-12 shrink-0 font-mono font-semibold ${d === 0 ? 'text-brand-700' : 'text-slate-600'}`}>{dLabel(d)}</span>
            <span className="text-slate-700 min-w-0 break-words">
              {list.map((s) => `${s.title || 'Untitled'} (${labels.owners[s.owner] || s.owner})`).join(' · ')}
            </span>
          </li>
        ))}
        {!groups.length && <li className="text-xs text-slate-400">Add steps to see them on the timeline.</li>}
      </ol>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── preview for a person */

function PersonPreview({ templateId }) {
  const people = usePeople(true)
  const [pid, setPid] = useState('')
  const [day, setDay] = useState(todayIso())
  const q = useQuery({
    queryKey: ['journey-template-preview', templateId, pid, day],
    queryFn: () => api.get(`/api/journeys/templates/${templateId}/preview`, { params: { employee_id: pid, anchor_date: day || undefined } }).then((r) => r.data),
    enabled: !!pid,
  })
  const person = (people.data || []).find((p) => String(p.id) === pid)
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid="tpl-preview-box">
      <p className="text-sm font-medium text-slate-800 flex items-center gap-1.5"><Eye size={15} className="text-brand-600" aria-hidden="true" /> Preview for a Person</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="tpl-preview-person" className="label">Person</label>
          <select id="tpl-preview-person" className="input min-h-11 sm:min-h-0" value={pid} disabled={people.isLoading} onChange={(e) => setPid(e.target.value)}>
            <option value="">{people.isLoading ? 'Loading people…' : 'Choose someone'}</option>
            {(people.data || []).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="tpl-preview-date" className="label">Starting on</label>
          <input id="tpl-preview-date" type="date" className="input min-h-11 sm:min-h-0" value={day} onChange={(e) => setDay(e.target.value)} />
        </div>
      </div>
      <p className="text-xs text-slate-400">Shows the saved version of this template. Save your changes first to see them here.</p>
      {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the list of people" testId="tpl-preview-people-error" />}
      {pid && (q.isLoading ? <Loader2 size={16} className="animate-spin text-slate-400" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not make the preview" testId="tpl-preview-error" />
      ) : q.data ? (
        <div className="space-y-2" data-testid="tpl-preview">
          <p className={`text-sm rounded-lg px-3 py-2 ${q.data.fits ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-800'}`} data-testid="tpl-preview-fits">
            {q.data.fits ? `Fits ${person?.name || 'this person'}.` : `Does not fit ${person?.name || 'this person'}: the automatic choice would pick another template. You can still choose this one by hand.`}
          </p>
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-100">
            {(q.data.steps || []).map((s, i) => (
              <li key={s.id || i} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-3 py-2 text-sm" data-testid={`tpl-preview-step-${i}`}>
                <span className="w-20 shrink-0 text-xs font-medium text-slate-500">{fmtDay(s.due_date)}</span>
                <span className="flex-1 min-w-0 basis-40 text-slate-800 [overflow-wrap:anywhere]">{s.title}</span>
                <span className={`text-xs ${s.assignee ? 'text-slate-600' : 'text-amber-700'}`}>{s.assignee?.name || 'HR queue'}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null)}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── editor */

function ChipChoices({ id, label, options, value, onChange, note = '(any, if none ticked)', testid }) {
  return (
    <fieldset data-testid={testid}>
      <legend className="label">{label} <span className="font-normal text-slate-400">{note}</span></legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([v, l]) => {
          const on = value.includes(v)
          return (
            <label key={v} htmlFor={`${id}-${v}`}
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm cursor-pointer select-none min-h-11 sm:min-h-0 ${on ? 'border-brand-600 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-600'}`}>
              <input id={`${id}-${v}`} type="checkbox" className="rounded border-slate-300 text-brand-600" checked={on}
                onChange={(e) => onChange(e.target.checked ? [...value, v] : value.filter((x) => x !== v))} />
              {l}
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}

function StepCard({ step: s, i, count, labels, owners, roleOwners, types, letters, exitKinds, customFields, errors, onChange, onMove, onRemove }) {
  const set = (patch) => onChange(i, patch)
  const err = (k) => errAt(errors, `steps.${i}.${k}`)
  // The step's own errors (e.g. "Issue PPE: list at least one item") and its config's, except a quantity (shown at the item)
  const configErr = errors[`steps.${i}`] || errors[`steps.${i}.config`]
    || Object.entries(errors).find(([k]) => k.startsWith(`steps.${i}.`) && !/^steps\.\d+\.(title|owner|offset_days|type|help|required)(\.|$)/.test(k)
      && !/\.items\.\d+\.quantity$/.test(k))?.[1]
  const setItem = (k, patch) => set({ items: s.items.map((x, j) => (j === k ? { ...x, ...patch } : x)) })
  const activeFields = customFields.filter((f) => f.is_active !== false)
  return (
    <li className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid={`tpl-step-${i}`}>
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Step {i + 1}</p>
        <div className="flex items-center gap-1">
          <button type="button" className="p-2.5 sm:p-1.5 rounded text-slate-500 hover:text-slate-800 hover:bg-slate-100 disabled:opacity-30" disabled={i === 0}
            aria-label={`Move step ${i + 1} up`} onClick={() => onMove(i, -1)}><ArrowUp size={15} /></button>
          <button type="button" className="p-2.5 sm:p-1.5 rounded text-slate-500 hover:text-slate-800 hover:bg-slate-100 disabled:opacity-30" disabled={i === count - 1}
            aria-label={`Move step ${i + 1} down`} onClick={() => onMove(i, 1)}><ArrowDown size={15} /></button>
          <button type="button" className="p-2.5 sm:p-1.5 rounded text-slate-500 hover:text-red-600 hover:bg-red-50 disabled:opacity-30" disabled={count <= 1}
            aria-label={`Remove step ${i + 1}`} onClick={() => onRemove(i)}><Trash2 size={15} /></button>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor={`st-title-${i}`}>What to do</label>
          <input id={`st-title-${i}`} className="input min-h-11 sm:min-h-0" maxLength={200} placeholder="e.g. ID card and locker"
            value={s.title} onChange={(e) => set({ title: e.target.value })} {...errProps(`st-title-${i}`, err('title'))} />
          <FieldError id={`st-title-${i}-error`} text={err('title')} />
        </div>
        <div>
          <label className="label" htmlFor={`st-owner-${i}`}>Who does it</label>
          <select id={`st-owner-${i}`} className="input min-h-11 sm:min-h-0" value={s.owner} onChange={(e) => set({ owner: e.target.value })}
            {...errProps(`st-owner-${i}`, err('owner'))}>
            {owners.map((o) => <option key={o} value={o}>{labels.owners[o] || o}</option>)}
          </select>
          {roleOwners.includes(s.owner) && <p className="text-xs text-slate-400 mt-1">The person set under Owners (per site). No one set: HR's shared queue.</p>}
          {s.owner === 'buddy' && <p className="text-xs text-slate-400 mt-1">No buddy chosen: their manager.</p>}
          <FieldError id={`st-owner-${i}-error`} text={err('owner')} />
        </div>
        <div>
          <label className="label label-req" htmlFor={`st-offset-${i}`}>When (days from the start day)</label>
          <div className="flex items-center gap-2">
            <input id={`st-offset-${i}`} type="number" inputMode="numeric" min={-365} max={365} step={1} className="input w-24 min-h-11 sm:min-h-0" dir="ltr"
              value={s.offset_days} onChange={(e) => set({ offset_days: e.target.value })}
              aria-describedby={`st-offset-${i}-text${err('offset_days') ? ` st-offset-${i}-error` : ''}`} aria-invalid={err('offset_days') ? true : undefined} />
            <span id={`st-offset-${i}-text`} className="text-sm text-slate-600" data-testid={`st-offset-text-${i}`}>{offsetText(s.offset_days)}</span>
          </div>
          <p className="text-xs text-slate-400 mt-1">Minus for before, e.g. -7 is a week before.</p>
          <FieldError id={`st-offset-${i}-error`} text={err('offset_days')} />
        </div>
        <div>
          <label className="label" htmlFor={`st-type-${i}`}>Kind of step</label>
          <select id={`st-type-${i}`} className="input min-h-11 sm:min-h-0" value={s.type} onChange={(e) => set({ type: e.target.value })}
            {...errProps(`st-type-${i}`, err('type'))}>
            {types.map((x) => <option key={x} value={x}>{labels.types[x] || x}</option>)}
          </select>
          <FieldError id={`st-type-${i}-error`} text={err('type')} />
        </div>
        <div className="flex items-end">
          <label htmlFor={`st-required-${i}`} className="flex items-center gap-2 text-sm text-slate-700 min-h-11">
            <input id={`st-required-${i}`} type="checkbox" checked={s.required} onChange={(e) => set({ required: e.target.checked })} />
            Required <span className="text-xs text-slate-400">(only HR can skip it)</span>
          </label>
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor={`st-help-${i}`}>Help for the person doing it <span className="font-normal text-slate-400">(optional)</span></label>
          <input id={`st-help-${i}`} className="input min-h-11 sm:min-h-0" maxLength={500} value={s.help} onChange={(e) => set({ help: e.target.value })}
            {...errProps(`st-help-${i}`, err('help'))} />
          <FieldError id={`st-help-${i}-error`} text={err('help')} />
        </div>
      </div>

      {exitKinds && (
        <ChipChoices id={`st-exit-kinds-${i}`} testid={`st-exit-kinds-${i}`} label="Only For Exit Kinds" note="(every kind, if none ticked)"
          options={exitKinds} value={s.exit_kinds} onChange={(v) => set({ exit_kinds: v })} />
      )}

      {s.type === 'issue_ppe' && (
        <fieldset className="space-y-2">
          <legend className="label">Items to issue</legend>
          {s.items.map((x, k) => {
            const qErr = errors[`steps.${i}.config.items.${k}.quantity`]
            return (
              <div key={k} className="flex flex-wrap items-start gap-2">
                <div className="flex-1 min-w-0 basis-40">
                  <label htmlFor={`st-ppe-item-${i}-${k}`} className="sr-only">Step {i + 1}: item {k + 1}</label>
                  <input id={`st-ppe-item-${i}-${k}`} className="input min-h-11 sm:min-h-0" maxLength={60} placeholder="e.g. Safety shoes"
                    value={x.item} onChange={(e) => setItem(k, { item: e.target.value })} />
                </div>
                <div>
                  <label htmlFor={`st-ppe-qty-${i}-${k}`} className="sr-only">Step {i + 1}: how many of item {k + 1}</label>
                  <input id={`st-ppe-qty-${i}-${k}`} type="number" inputMode="numeric" min={1} max={99} className="input w-20 min-h-11 sm:min-h-0" dir="ltr"
                    value={x.quantity} onChange={(e) => setItem(k, { quantity: e.target.value })} {...errProps(`st-ppe-qty-${i}-${k}`, qErr)} />
                  <FieldError id={`st-ppe-qty-${i}-${k}-error`} text={qErr} />
                </div>
                <button type="button" className="p-2.5 rounded text-slate-400 hover:text-red-600 disabled:opacity-30" disabled={s.items.length <= 1}
                  aria-label={`Remove item ${k + 1} of step ${i + 1}`} onClick={() => set({ items: s.items.filter((_, j) => j !== k) })}>
                  <X size={15} />
                </button>
              </div>
            )
          })}
          <button type="button" className="btn-secondary px-3 py-1.5 text-xs min-h-11 sm:min-h-0" disabled={s.items.length >= 30}
            data-testid={`st-ppe-add-${i}`} onClick={() => set({ items: [...s.items, blankItem()] })}>
            <Plus size={14} /> Add Item
          </button>
          <p className="text-xs text-slate-400">Sizes are entered when the kit is handed over.</p>
        </fieldset>
      )}

      {s.type === 'whatsapp' && (
        <div>
          <label className="label" htmlFor={`st-message-${i}`}>Message</label>
          <textarea id={`st-message-${i}`} className="input" rows={3} maxLength={500} value={s.message} onChange={(e) => set({ message: e.target.value })}
            placeholder="welcome to the team! Please come to the main gate 30 minutes before your shift."
            aria-describedby={`st-message-${i}-hint`} />
          <p id={`st-message-${i}-hint`} className="text-xs text-slate-400 mt-1">Starts with 'Hello {'{name}'},' by itself. Sent on its day to people who agreed to WhatsApp.</p>
          {!['hr', 'manager'].includes(s.owner) && <p className="text-xs text-amber-700 mt-1">WhatsApp steps belong to HR or the manager; this one is saved as HR's.</p>}
        </div>
      )}

      {s.type === 'acknowledge' && (
        <div className="grid grid-cols-1 gap-3">
          <div>
            <label className="label" htmlFor={`st-text-${i}`}>What they accept</label>
            <textarea id={`st-text-${i}`} className="input" rows={3} maxLength={1000} value={s.text} onChange={(e) => set({ text: e.target.value })}
              placeholder="I have read and accept this." />
          </div>
          <div>
            <label className="label" htmlFor={`st-url-${i}`}>Link to read or watch first <span className="font-normal text-slate-400">(optional)</span></label>
            <input id={`st-url-${i}`} type="url" className="input min-h-11 sm:min-h-0" maxLength={300} dir="ltr" placeholder="https://"
              value={s.url} onChange={(e) => set({ url: e.target.value })} />
          </div>
        </div>
      )}

      {s.type === 'form' && (
        <div>
          <label className="label" htmlFor={`st-fields-${i}`}>Fields to fill <span className="font-normal text-slate-400">(hold Ctrl or ⌘ to pick several)</span></label>
          {activeFields.length === 0 ? (
            <p className="text-xs text-amber-700">No custom fields yet. Add them under <Link to="/organisation" className="underline">Organisation → Custom fields</Link>.</p>
          ) : (
            <select id={`st-fields-${i}`} multiple className="input min-h-[7rem]" value={s.fields}
              onChange={(e) => set({ fields: [...e.target.selectedOptions].map((o) => o.value) })}>
              {activeFields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
              {s.fields.filter((k) => !activeFields.some((f) => f.key === k)).map((k) => <option key={k} value={k}>{k} (switched off)</option>)}
            </select>
          )}
          {s.fields.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5" data-testid={`st-fields-chosen-${i}`}>
              {s.fields.map((k) => (
                <span key={k} className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-0.5 text-xs text-brand-800">
                  {activeFields.find((f) => f.key === k)?.label || k}
                  <button type="button" className="p-0.5 text-brand-700 hover:text-red-600" aria-label={`Remove field ${activeFields.find((f) => f.key === k)?.label || k} from step ${i + 1}`}
                    onClick={() => set({ fields: s.fields.filter((x) => x !== k) })}><X size={12} /></button>
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {s.type === 'letter' && (
        <div>
          <label className="label" htmlFor={`st-letter-${i}`}>Which letter</label>
          <select id={`st-letter-${i}`} className="input min-h-11 sm:min-h-0" value={s.document_type} onChange={(e) => set({ document_type: e.target.value })}>
            <option value="">Choose a letter</option>
            {letters.map((l) => <option key={l} value={l}>{letterLabel(l)}</option>)}
          </select>
        </div>
      )}

      {s.type === 'assign_course' && <AssignCourseStep s={s} i={i} set={set} />}
      {s.type === 'checklist' && <p className="text-xs text-slate-400">The person ticks it when done (with an optional note).</p>}
      {s.type === 'upload' && <p className="text-xs text-slate-400">They upload a PDF or photo (up to 10 MB), then mark it done.</p>}
      {s.type === 'issue_asset' && <p className="text-xs text-slate-400">They enter the asset tag or serial number when handing it over.</p>}
      {s.type === 'webhook' && <p className="text-xs text-slate-400">Runs by itself on its day: sends the person's details to your IT systems (Integrations → Webhooks, event journey.step).</p>}

      {configErr && (
        <p className="text-xs text-red-600 flex items-start gap-1" role="alert" data-testid={`st-config-error-${i}`}>
          <AlertTriangle size={12} className="mt-0.5 shrink-0" /> {configErr}
        </p>
      )}
    </li>
  )
}

function TemplateEditor({ mode, template, meta, sites, entities, departments, onClose }) {
  const qc = useQueryClient()
  const isNew = mode === 'new'
  const { labels, kinds, owners, roleOwners, types, letters } = meta
  const [form, setForm] = useState(() => (isNew ? blankTemplate() : toForm(template)))
  const exitMeta = useExitMeta(form.kind === 'exit')
  const exitKinds = form.kind === 'exit' ? exitMeta.kinds.map((k) => [k, exitMeta.labels.kinds[k] || k]) : null
  const [startForm] = useState(form)
  const dirty = JSON.stringify(form) !== JSON.stringify(startForm)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const customFields = useCustomFields()
  const ref = useRef(null)
  useEffect(() => {
    ref.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
    document.getElementById('tpl-name')?.focus({ preventScroll: true })
  }, [])

  const save = useMutation({
    mutationFn: (body) => (isNew ? api.post('/api/journeys/templates', body) : api.put(`/api/journeys/templates/${template.id}`, body, ifMatch(template.version))).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['journey-templates'] })
      qc.invalidateQueries({ queryKey: ['journey-template-preview'] })
      toast.success('Template saved')
      onClose()
    },
    onError: (e) => {
      if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['journey-templates'] })
      const fe = fieldErrors(e)
      setErrors(fe)
      const text = errorText(e, 'Could not save the template')
      const hidden = Object.keys(fe).filter((k) => !SHOWN.test(k))
      setFormError(Object.keys(fe).length && !hidden.length ? '' : hidden.length ? hidden.map((k) => `${k.replace(/[._]/g, ' ')}: ${fe[k]}`).join('; ') : text)
      toast.error(text)
      focusFirstError()
    },
  })

  const setCond = (patch) => setForm((f) => ({ ...f, conditions: { ...f.conditions, ...patch } }))
  const setStep = (i, patch) => setForm((f) => ({ ...f, steps: f.steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) }))
  const moveStep = (i, by) => setForm((f) => {
    const j = i + by
    if (j < 0 || j >= f.steps.length) return f
    const steps = [...f.steps];
    [steps[i], steps[j]] = [steps[j], steps[i]]
    return { ...f, steps }
  })
  const removeStep = (i) => setForm((f) => ({ ...f, steps: f.steps.filter((_, j) => j !== i) }))
  const addStep = () => {
    setForm((f) => ({ ...f, steps: [...f.steps, blankStep()] }))
    const n = form.steps.length
    requestAnimationFrame(() => document.getElementById(`st-title-${n}`)?.focus())
  }

  const submit = (e) => {
    e.preventDefault()
    const errs = validate(form)
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) {
      const first = Object.keys(errs)[0]
      const m = /^steps\.(\d+)\.(\w+)/.exec(first)
      const target = first === 'name' ? 'tpl-name' : m ? (m[2] === 'offset_days' ? `st-offset-${m[1]}` : `st-${m[2]}-${m[1]}`) : null
      document.getElementById(target || '')?.focus?.()
      return
    }
    save.mutate(toBody(form, isNew))
  }

  const condErr = errAt(errors, 'conditions')
  const c = form.conditions
  return (
    <form ref={ref} onSubmit={submit} className="card p-4 space-y-5 scroll-mt-4" data-testid="template-form" noValidate>
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-semibold text-slate-900 flex items-center gap-2 min-w-0 [overflow-wrap:anywhere]">
          <ListChecks size={16} className="text-brand-600 shrink-0" /> {isNew ? 'New Template' : `Edit ${template.name}`}
        </p>
        <button type="button" onClick={close} aria-label="Close the template editor" className="p-2 text-slate-400 hover:text-slate-600"><X size={18} /></button>
      </div>
      {!isNew && template.active_journeys > 0 && (
        <p className="text-xs rounded-lg bg-sky-50 px-3 py-2 text-sky-800">
          {template.active_journeys} running journey{template.active_journeys === 1 ? '' : 's'} keep their own steps; changes apply to journeys started from now on.
        </p>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="label label-req" htmlFor="tpl-name">Name</label>
          <input id="tpl-name" className="input min-h-11 sm:min-h-0" maxLength={120} placeholder="e.g. India factory worker"
            value={form.name} onChange={(e) => { setForm({ ...form, name: e.target.value }); setErrors((x) => ({ ...x, name: undefined })) }} {...errProps('tpl-name', errors.name)} />
          <FieldError id="tpl-name-error" text={errors.name} />
        </div>
        <div>
          <label className="label" htmlFor="tpl-kind">Journey</label>
          <select id="tpl-kind" className="input min-h-11 sm:min-h-0" value={form.kind} disabled={!isNew}
            onChange={(e) => setForm({ ...form, kind: e.target.value })} {...errProps('tpl-kind', errors.kind)}>
            {kinds.map((k) => <option key={k} value={k}>{labels.kinds[k] || k}</option>)}
          </select>
          {!isNew && <p className="text-xs text-slate-400 mt-1">The journey can't be changed once saved. For another journey, make a new template.</p>}
          <FieldError id="tpl-kind-error" text={errors.kind} />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="tpl-description">Description <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="tpl-description" className="input min-h-11 sm:min-h-0" maxLength={500} placeholder="Who this is for"
            value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} {...errProps('tpl-description', errors.description)} />
          <FieldError id="tpl-description-error" text={errors.description} />
        </div>
      </div>

      <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3" data-testid="tpl-conditions">
        <legend className="px-1 text-sm font-medium text-slate-800">Who It Fits</legend>
        <p className="text-xs text-slate-500">Leave everything empty and it fits everyone. When several templates fit a person, the one with the most conditions is picked.</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {meta.conditions.includes('entity_id') && (
            <div>
              <label className="label" htmlFor="tpl-cond-entity_id">{labels.conditions.entity_id}</label>
              <select id="tpl-cond-entity_id" className="input min-h-11 sm:min-h-0" value={c.entity_id} onChange={(e) => setCond({ entity_id: e.target.value })}>
                <option value="">Any company</option>
                {entities.map((x) => <option key={x.id} value={String(x.id)}>{x.name}{x.country ? ` (${x.country})` : ''}</option>)}
                {c.entity_id && !entities.some((x) => String(x.id) === c.entity_id) && <option value={c.entity_id}>Company {c.entity_id}</option>}
              </select>
            </div>
          )}
          {meta.conditions.includes('location_id') && (
            <div>
              <label className="label" htmlFor="tpl-cond-location_id">{labels.conditions.location_id}</label>
              <select id="tpl-cond-location_id" className="input min-h-11 sm:min-h-0" value={c.location_id} onChange={(e) => setCond({ location_id: e.target.value })}>
                <option value="">Any site</option>
                {sites.map((x) => <option key={x.id} value={String(x.id)}>{x.name}</option>)}
                {c.location_id && !sites.some((x) => String(x.id) === c.location_id) && <option value={c.location_id}>Site {c.location_id}</option>}
              </select>
            </div>
          )}
          {meta.conditions.includes('department') && (
            <div>
              <label className="label" htmlFor="tpl-cond-department">{labels.conditions.department}</label>
              <input id="tpl-cond-department" className="input min-h-11 sm:min-h-0" list="tpl-departments" maxLength={200} placeholder="Any (or e.g. Paint, Welding)"
                value={c.department} onChange={(e) => setCond({ department: e.target.value })} />
              <datalist id="tpl-departments">{departments.map((d) => <option key={d} value={d} />)}</datalist>
            </div>
          )}
        </div>
        {meta.conditions.includes('site_type') && (
          <div>
            <label className="label" htmlFor="tpl-cond-site_type">{labels.conditions.site_type}</label>
            <select id="tpl-cond-site_type" className="input min-h-11 sm:min-h-0 sm:w-auto" value={c.site_type} onChange={(e) => setCond({ site_type: e.target.value })}>
              <option value="">Any</option><option value="office">Office</option><option value="factory">Factory</option>
            </select>
            <p className="text-xs text-slate-500 mt-1">An office is a site with button punching or fixed monthly pay that is not marked as factory premises.</p>
          </div>
        )}
        {['employment_type', 'pay_basis', 'country'].filter((k) => meta.conditions.includes(k)).map((k) => (
          <ChipChoices key={k} id={`tpl-cond-${k}`} label={labels.conditions[k]} options={CHOICES[k]} value={c[k]} onChange={(v) => setCond({ [k]: v })} />
        ))}
        {condErr && <p className="text-xs text-red-600" role="alert" data-testid="tpl-cond-error">{condErr}</p>}
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="text-sm font-medium text-slate-800">Steps <span className="font-normal text-slate-400">({form.steps.length})</span></legend>
        <ol className="space-y-3">
          {form.steps.map((s, i) => (
            <StepCard key={s._k} step={s} i={i} count={form.steps.length} labels={labels} owners={owners} roleOwners={roleOwners} types={types} letters={letters}
              exitKinds={exitKinds} customFields={customFields.data || []} errors={errors} onChange={setStep} onMove={moveStep} onRemove={removeStep} />
          ))}
        </ol>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" data-testid="tpl-add-step" disabled={form.steps.length >= 60} onClick={addStep}>
          <Plus size={15} /> Add Step
        </button>
        {errors.steps && <p className="text-xs text-red-600" role="alert">{errors.steps}</p>}
      </fieldset>

      <StepTimeline steps={form.steps} labels={labels} />

      {!isNew ? <PersonPreview templateId={template.id} /> : (
        <p className="text-xs text-slate-400">Save the template to preview it for a person.</p>
      )}

      <label className="flex items-center gap-2 text-sm min-h-11" htmlFor="tpl-active">
        <input id="tpl-active" type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
        On (can be picked for new journeys)
      </label>

      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="template-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {formError}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="tpl-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save Template'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── list */

function TemplateRow({ t, labels, sites, entities, onEdit, onDeleted }) {
  const qc = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const [rowError, setRowError] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['journey-templates'] })
  const toggle = useMutation({
    mutationFn: (on) => api.put(`/api/journeys/templates/${t.id}`, { is_active: on }).then((r) => r.data),
    onSuccess: (r) => { setRowError(''); toast.success(r?.is_active ? `${t.name} is on` : `${t.name} is off`) },
    onError: (e) => { const text = errorText(e, 'Could not change the template'); setRowError(text); toast.error(text) },
    onSettled: refresh,
  })
  const copy = useMutation({
    mutationFn: () => api.post(`/api/journeys/templates/${t.id}/copy`).then((r) => r.data),
    onSuccess: () => { setRowError(''); toast.success('Template copied') },
    onError: (e) => { const text = errorText(e, 'Could not copy the template'); setRowError(text); toast.error(text) },
    onSettled: refresh,
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/journeys/templates/${t.id}`),
    onSuccess: () => { toast.success('Template deleted'); onDeleted(t.id) },
    onError: (e) => { const text = errorText(e, 'Could not delete the template'); setRowError(text); setConfirming(false); toast.error(text) },
    onSettled: refresh,
  })
  const chips = conditionChips(t.conditions, { labels, sites, entities })
  const n = t.steps?.length || 0
  const used = t.active_journeys || 0
  const checked = toggle.isPending ? !!toggle.variables : !!t.is_active
  return (
    <li className={`px-4 py-3 ${t.is_active ? '' : 'bg-slate-50/60'}`} data-testid={`template-${t.id}`}>
      <div className="flex flex-col lg:flex-row lg:items-center gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <KindBadge kind={t.kind} labels={labels} />
            <p className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{t.name}</p>
            {!t.is_active && <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-500">Off</span>}
          </div>
          {t.description && <p className="text-xs text-slate-500 mt-0.5 [overflow-wrap:anywhere]">{t.description}</p>}
          <div className="mt-1.5 flex flex-wrap gap-1.5" data-testid={`template-conditions-${t.id}`}>
            {chips.length ? chips.map(([k, text]) => (
              <span key={k} className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-700">{text}</span>
            )) : <span className="rounded-full border border-dashed border-slate-300 px-2 py-0.5 text-[11px] text-slate-500">Fits everyone</span>}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            <span data-testid={`template-steps-${t.id}`}>{n} step{n === 1 ? '' : 's'}</span>
            {' · '}
            <span data-testid={`template-used-${t.id}`}>{used} active journey{used === 1 ? '' : 's'}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <label className="flex items-center gap-2 text-sm text-slate-600 me-1 min-h-11 sm:min-h-0" htmlFor={`tpl-row-active-${t.id}`}>
            <input id={`tpl-row-active-${t.id}`} type="checkbox" checked={checked} disabled={toggle.isPending}
              aria-label={`Active ${t.name}`} onChange={(e) => toggle.mutate(e.target.checked)} />
            Active
          </label>
          <button type="button" className="btn-secondary px-3 py-1.5 text-xs min-h-11 sm:min-h-0" aria-label={`Edit ${t.name}`} onClick={() => onEdit(t)}>
            <Pencil size={14} /> Edit
          </button>
          <button type="button" className="btn-secondary px-3 py-1.5 text-xs min-h-11 sm:min-h-0" aria-label={`Copy ${t.name}`} disabled={copy.isPending}
            onClick={() => copy.mutate()}>
            {copy.isPending ? <Loader2 size={14} className="animate-spin" /> : <Copy size={14} />} Copy
          </button>
          {confirming ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-slate-700" data-testid={`template-confirm-${t.id}`}>
              Delete?
              <button type="button" className="btn-primary px-2.5 py-1 text-xs bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" disabled={del.isPending}
                aria-label={`Yes, delete ${t.name}`} onClick={() => del.mutate()}>
                {del.isPending && <Loader2 size={13} className="animate-spin" />} Yes
              </button>
              <button type="button" className="btn-secondary px-2.5 py-1 text-xs min-h-11 sm:min-h-0" disabled={del.isPending}
                aria-label={`No, keep ${t.name}`} onClick={() => setConfirming(false)}>No</button>
            </span>
          ) : (
            <button type="button" className="p-2.5 sm:p-1.5 text-slate-400 hover:text-red-600" aria-label={`Delete ${t.name}`}
              onClick={() => { setRowError(''); setConfirming(true) }}>
              <Trash2 size={15} />
            </button>
          )}
        </div>
      </div>
      {rowError && (
        <p className="mt-2 flex items-start gap-1.5 text-xs text-red-700" role="alert" data-testid={`template-row-error-${t.id}`}>
          <AlertTriangle size={13} className="mt-px shrink-0" /> {rowError}
        </p>
      )}
    </li>
  )
}

export default function JourneyTemplates({ meta }) {
  const [editor, setEditor] = useState(null)        // { mode, template, seq }
  const [kind, setKind] = useState('')
  const list = useQuery({ queryKey: ['journey-templates', 'all'], queryFn: () => api.get('/api/journeys/templates').then((r) => r.data) })
  const sites = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), retry: false })
  const people = usePeople(!!editor)
  const departments = useMemo(() => [...new Set((people.data || []).map((p) => p.department).filter(Boolean))].sort(), [people.data])
  const rows = (list.data || []).filter((t) => !kind || t.kind === kind)
  const open = (mode, template) => setEditor((b) => ({ mode, template, seq: (b?.seq || 0) + 1 }))
  const kindsPresent = [...new Set((list.data || []).map((t) => t.kind))]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 max-w-2xl">
          The steps of each journey, who does each one and when. Running journeys keep their own copy, so editing a template only changes journeys started after.
        </p>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" data-testid="tpl-new" onClick={() => open('new', null)}>
          <Plus size={15} /> New Template
        </button>
      </div>

      {editor && (
        <TemplateEditor key={`${editor.mode}-${editor.template?.id || ''}-${editor.seq}`} mode={editor.mode} template={editor.template}
          meta={meta} sites={sites.data || []} entities={entities.data || []} departments={departments} onClose={() => setEditor(null)} />
      )}

      {kindsPresent.length > 1 && (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Show templates for">
          {['', ...kindsPresent].map((k) => (
            <button key={k || 'all'} type="button" aria-pressed={kind === k} data-testid={`tpl-filter-${k || 'all'}`} onClick={() => setKind(k)}
              className={`rounded-full border px-3 py-1 text-sm min-h-11 sm:min-h-0 ${kind === k ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300'}`}>
              {k ? meta.labels.kinds[k] || k : 'All'}
            </button>
          ))}
        </div>
      )}

      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the templates" testId="templates-load-error" />
      ) : rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={ListChecks} testid="templates-empty" title="No Templates Yet"
            text="Make one with New Template: the steps of a journey, who does each one and when." />
        </div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="templates">
          {rows.map((t) => (
            <TemplateRow key={t.id} t={t} labels={meta.labels} sites={sites.data || []} entities={entities.data || []}
              onEdit={(x) => open('edit', x)}
              onDeleted={(id) => setEditor((b) => (b?.mode === 'edit' && b.template?.id === id ? null : b))} />
          ))}
        </ul>
      )}
    </div>
  )
}
