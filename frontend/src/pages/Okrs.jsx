import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Target, Plus, Trash2, Loader2, ChevronDown, ChevronRight, Network, CheckCircle2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, ProgressBar } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { checkForm, checkField, confirmDiscard } from '../services/validate'
import {
  useOkrMeta, useRefresh, ObjectiveCard, LevelBadge, ConfidenceBadge, ObjectiveStatus, alignOptions, focusFirst, LEVELS,
} from '../components/okrCommon'

/* Phase 15 C: objectives and key results. My objectives, my team's (managers), and the company tree:
 * company → department → team → personal, with progress and how sure each owner is. */

const NEW_KR = () => ({ title: '', target_value: '', unit: '', weight: '1', lower: false, start_value: '' })
const FIELD_ORDER = ['title', 'level', 'owner_id', 'department_id', 'parent_id', 'period']

function ObjectiveForm({ meta, period, onDone }) {
  const navigate = useNavigate()
  const refresh = useRefresh('okr')
  const levels = ['personal', ...(meta.can_team ? ['team'] : []), ...(meta.departments?.length ? ['department'] : []),
    ...(meta.can_company ? ['company'] : [])]
  const [f, setF] = useState({ title: '', description: '', level: 'personal', owner_id: '', department_id: '', parent_id: '',
    period: period || meta.current_period, draft: false })
  const [krs, setKrs] = useState([NEW_KR(), NEW_KR()])
  const dirty = !!(f.title.trim() || f.description.trim() || krs.some((r) => r.title.trim() || r.target_value !== '' || r.unit.trim() || r.lower))
  const close = () => { if (confirmDiscard(dirty)) onDone() }
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const tree = useQuery({
    queryKey: ['okr-tree', f.period],
    queryFn: () => api.get('/api/okrs/tree', { params: { period: f.period } }).then((r) => r.data),
  })
  const parents = useMemo(() => alignOptions(tree.data?.roots, f.level), [tree.data, f.level])
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })) }
  const setKr = (i, k, v) => { setKrs((x) => x.map((r, j) => (j === i ? { ...r, [k]: v } : r))); setErrors((e) => ({ ...e, [`key_results.${i}.${k}`]: undefined })) }
  const idOf = (k) => `okr-new-${k.replace(/\./g, '-')}`
  const krOrder = krs.flatMap((_, i) => ['title', 'start_value', 'target_value', 'weight'].map((k) => `key_results.${i}.${k}`))

  const save = useMutation({
    mutationFn: (body) => api.post('/api/okrs', body).then((r) => r.data),
    onSuccess: (o) => { toast.success('Objective saved'); refresh(); onDone(); navigate(`/okrs/${o.id}`) },
    onError: (e) => {
      const shown = (k) => FIELD_ORDER.includes(k) || k.startsWith('key_results.')
      const x = splitErrors(e, shown, 'Could not save the objective')
      setErrors(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(x.fields, [...FIELD_ORDER, ...krOrder], idOf)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      title: { required: true, min: 3, max: 200, requiredText: 'What do you want to achieve? (at least 3 letters)' },
      ...(f.level === 'department' ? { department_id: { required: true, requiredText: 'Choose the department' } } : {}),
    })
    const rows = krs.filter((r) => r.title.trim() || r.target_value !== '')
    rows.forEach((r) => {
      const i = krs.indexOf(r)
      const t = checkField(r.title, { required: true, min: 3, max: 200, requiredText: 'What will you measure?' })
      if (t) errs[`key_results.${i}.title`] = t
      if (r.lower) {
        if (r.target_value === '' || !(Number(r.target_value) >= 0)) errs[`key_results.${i}.target_value`] = 'The target: 0 or more'
        if (r.start_value === '' || !(Number(r.start_value) > Number(r.target_value || 0))) errs[`key_results.${i}.start_value`] = 'A number above the target'
      } else if (!(Number(r.target_value) > 0)) errs[`key_results.${i}.target_value`] = 'A number above 0'
      if (r.weight !== '' && !(Number(r.weight) > 0 && Number(r.weight) <= 10)) errs[`key_results.${i}.weight`] = 'Weight: more than 0, up to 10'
    })
    if (Object.keys(errs).length) { setErrors(errs); focusFirst(errs, [...FIELD_ORDER, ...krOrder], idOf); return }
    setFormErr('')
    save.mutate({
      title: f.title.trim(), description: f.description.trim() || null, level: f.level, period: f.period,
      owner_id: f.owner_id ? Number(f.owner_id) : null, department_id: f.department_id ? Number(f.department_id) : null,
      parent_id: f.parent_id ? Number(f.parent_id) : null, status: f.draft ? 'draft' : 'active',
      key_results: rows.map((r) => ({ title: r.title.trim(), target_value: Number(r.target_value), unit: r.unit.trim() || null,
        weight: Number(r.weight) || 1, lower_is_better: r.lower, ...(r.lower ? { start_value: Number(r.start_value) } : {}) })),
    })
  }
  const ownerChoice = (f.level === 'personal' || f.level === 'team') && (meta.owners || []).length > 1
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="okr-new-form">
      <div className="flex items-center gap-2">
        <h2 className="font-semibold text-slate-900 me-auto">New Objective</h2>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close} aria-label="Close the form">
          <X size={15} aria-hidden="true" /> Close
        </button>
      </div>
      <div>
        <label htmlFor={idOf('title')} className="label label-req">Objective: what do you want to achieve?</label>
        <input id={idOf('title')} className="input min-h-11" value={f.title} maxLength={200} dir="auto" data-testid="okr-new-title"
          onChange={(e) => set('title', e.target.value)} placeholder="e.g. Cut rejects on line 2" {...errProps(idOf('title'), errors.title)} />
        <FieldError id={`${idOf('title')}-error`} text={errors.title} />
      </div>
      <div>
        <label htmlFor={idOf('description')} className="label">Why it matters <span className="text-slate-400 font-normal">(optional)</span></label>
        <textarea id={idOf('description')} className="input" rows={2} value={f.description} maxLength={4000} dir="auto"
          onChange={(e) => set('description', e.target.value)} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={idOf('level')} className="label">Level</label>
          <select id={idOf('level')} className="input min-h-11" value={f.level} data-testid="okr-new-level"
            onChange={(e) => { set('level', e.target.value); set('parent_id', '') }} {...errProps(idOf('level'), errors.level)}>
            {levels.map((l) => <option key={l} value={l}>{LEVELS[l][1]}</option>)}
          </select>
          <FieldError id={`${idOf('level')}-error`} text={errors.level} />
        </div>
        <div>
          <label htmlFor={idOf('period')} className="label">Period</label>
          <select id={idOf('period')} className="input min-h-11" value={f.period} data-testid="okr-new-period"
            onChange={(e) => { set('period', e.target.value); set('parent_id', '') }} {...errProps(idOf('period'), errors.period)}>
            {(meta.periods || []).map((p) => <option key={p.label} value={p.label}>{p.label}{p.current ? ' (now)' : ''}</option>)}
          </select>
          <FieldError id={`${idOf('period')}-error`} text={errors.period} />
        </div>
        {f.level === 'department' && (
          <div>
            <label htmlFor={idOf('department_id')} className="label label-req">Department</label>
            <select id={idOf('department_id')} className="input min-h-11" value={f.department_id}
              onChange={(e) => set('department_id', e.target.value)} {...errProps(idOf('department_id'), errors.department_id)}>
              <option value="">Choose…</option>
              {meta.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
            <FieldError id={`${idOf('department_id')}-error`} text={errors.department_id} />
          </div>
        )}
        {ownerChoice && (
          <div>
            <label htmlFor={idOf('owner_id')} className="label">Whose objective</label>
            <select id={idOf('owner_id')} className="input min-h-11" value={f.owner_id} data-testid="okr-new-owner"
              onChange={(e) => set('owner_id', e.target.value)} {...errProps(idOf('owner_id'), errors.owner_id)}>
              <option value="">Mine</option>
              {meta.owners.slice(1).map((p) => <option key={p.id} value={p.id}>{p.name}{p.employee_code ? ` (#${p.employee_code})` : ''}</option>)}
            </select>
            <FieldError id={`${idOf('owner_id')}-error`} text={errors.owner_id} />
          </div>
        )}
        {f.level !== 'company' && (
          <div className="sm:col-span-2">
            <label htmlFor={idOf('parent_id')} className="label">Aligned to <span className="text-slate-400 font-normal">(the bigger goal it helps)</span></label>
            <select id={idOf('parent_id')} className="input min-h-11" value={f.parent_id} data-testid="okr-new-parent"
              onChange={(e) => set('parent_id', e.target.value)} {...errProps(idOf('parent_id'), errors.parent_id)}>
              <option value="">Not aligned</option>
              {parents.map((p) => <option key={p.id} value={p.id}>{'— '.repeat(p.depth)}{LEVELS[p.level][1]}: {p.title}</option>)}
            </select>
            <FieldError id={`${idOf('parent_id')}-error`} text={errors.parent_id} />
          </div>
        )}
      </div>
      <fieldset className="space-y-3">
        <legend className="label">Key results: how you will measure it</legend>
        {krs.map((r, i) => (
          <div key={i} className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`okr-new-kr-${i}`}>
            <div className="flex items-start gap-2">
              <div className="flex-1 min-w-0">
                <label htmlFor={idOf(`key_results.${i}.title`)} className="sr-only">Key result {i + 1}</label>
                <input id={idOf(`key_results.${i}.title`)} className="input min-h-11" value={r.title} maxLength={200} dir="auto"
                  placeholder={`Key result ${i + 1}, e.g. Rejects under 2%`} onChange={(e) => setKr(i, 'title', e.target.value)}
                  data-testid={`okr-new-kr-title-${i}`} {...errProps(idOf(`key_results.${i}.title`), errors[`key_results.${i}.title`])} />
                <FieldError id={`${idOf(`key_results.${i}.title`)}-error`} text={errors[`key_results.${i}.title`]} />
              </div>
              {krs.length > 1 && (
                <button type="button" className="btn-secondary min-h-11 min-w-11 justify-center text-red-700" aria-label={`Remove key result ${i + 1}`}
                  onClick={() => setKrs((x) => x.filter((_, j) => j !== i))}>
                  <Trash2 size={15} aria-hidden="true" />
                </button>
              )}
            </div>
            <label className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
              <input type="checkbox" checked={r.lower} data-testid={`okr-new-kr-lower-${i}`}
                onChange={(e) => { setKr(i, 'lower', e.target.checked); setErrors((x) => ({ ...x, [`key_results.${i}.start_value`]: undefined, [`key_results.${i}.target_value`]: undefined })) }} />
              Lower Is Better <span className="text-xs text-slate-500">(e.g. rejects down to 2%)</span>
            </label>
            <div className={`grid grid-cols-2 ${r.lower ? 'sm:grid-cols-4' : 'sm:grid-cols-3'} gap-2`}>
              {r.lower && (
                <div>
                  <label htmlFor={idOf(`key_results.${i}.start_value`)} className="text-xs text-slate-600">Start Value</label>
                  <input id={idOf(`key_results.${i}.start_value`)} className="input min-h-11" type="number" min={0} step="any" inputMode="decimal" dir="ltr" value={r.start_value}
                    onChange={(e) => setKr(i, 'start_value', e.target.value)} data-testid={`okr-new-kr-start-${i}`}
                    {...errProps(idOf(`key_results.${i}.start_value`), errors[`key_results.${i}.start_value`])} />
                  <FieldError id={`${idOf(`key_results.${i}.start_value`)}-error`} text={errors[`key_results.${i}.start_value`]} />
                </div>
              )}
              <div>
                <label htmlFor={idOf(`key_results.${i}.target_value`)} className="text-xs text-slate-600">Target</label>
                <input id={idOf(`key_results.${i}.target_value`)} className="input min-h-11" type="number" min={0} step="any" inputMode="decimal" dir="ltr" value={r.target_value}
                  onChange={(e) => setKr(i, 'target_value', e.target.value)} data-testid={`okr-new-kr-target-${i}`}
                  {...errProps(idOf(`key_results.${i}.target_value`), errors[`key_results.${i}.target_value`])} />
                <FieldError id={`${idOf(`key_results.${i}.target_value`)}-error`} text={errors[`key_results.${i}.target_value`]} />
              </div>
              <div>
                <label htmlFor={idOf(`key_results.${i}.unit`)} className="text-xs text-slate-600">Unit</label>
                <input id={idOf(`key_results.${i}.unit`)} className="input min-h-11" value={r.unit} maxLength={30} placeholder="%, pcs"
                  onChange={(e) => setKr(i, 'unit', e.target.value)} />
              </div>
              <div>
                <label htmlFor={idOf(`key_results.${i}.weight`)} className="text-xs text-slate-600">Weight</label>
                <input id={idOf(`key_results.${i}.weight`)} className="input min-h-11" type="number" min={0} max={10} step="any" inputMode="decimal" dir="ltr" value={r.weight}
                  onChange={(e) => setKr(i, 'weight', e.target.value)}
                  {...errProps(idOf(`key_results.${i}.weight`), errors[`key_results.${i}.weight`])} />
                <FieldError id={`${idOf(`key_results.${i}.weight`)}-error`} text={errors[`key_results.${i}.weight`]} />
              </div>
            </div>
          </div>
        ))}
        {krs.length < 10 && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setKrs((x) => [...x, NEW_KR()])} data-testid="okr-new-add-kr">
            <Plus size={15} aria-hidden="true" /> Another Key Result
          </button>
        )}
      </fieldset>
      <label className="flex items-center gap-2 text-sm text-slate-700 min-h-11">
        <input type="checkbox" className="h-5 w-5 rounded border-slate-300" checked={f.draft} onChange={(e) => set('draft', e.target.checked)} />
        Save as a draft (only you{meta.is_hr ? '' : ', your manager'} and HR see it)
      </label>
      <FormError text={formErr} testid="okr-new-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid="okr-new-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Objective'}
        </button>
      </div>
    </form>
  )
}

function TreeNode({ n, depth = 0 }) {
  const [open, setOpen] = useState(depth < 2)
  const kids = n.children || []
  return (
    <li data-testid={`okr-node-${n.id}`}>
      <div className="flex items-start gap-2 py-2">
        {kids.length ? (
          <button type="button" className="min-h-11 min-w-11 -my-2 -ms-2 inline-flex items-center justify-center text-slate-500"
            onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label={`${open ? 'Hide' : 'Show'} the ${kids.length} aligned to ${n.title}`}>
            {open ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} className="rtl:rotate-180" aria-hidden="true" />}
          </button>
        ) : <span className="w-7 shrink-0" aria-hidden="true" />}
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <Link to={`/okrs/${n.id}`} className="font-medium text-slate-900 hover:text-brand-700 break-words min-w-0" dir="auto">{n.title}</Link>
            <LevelBadge level={n.level} />
            <ObjectiveStatus status={n.status} />
          </div>
          <p className="text-xs text-slate-500 break-words">{[n.level === 'department' ? n.department : null, n.owner?.name].filter(Boolean).join(' · ')}</p>
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-40 max-w-full"><ProgressBar value={n.progress} label={`Progress of ${n.title}`} /></div>
            <ConfidenceBadge value={n.confidence} />
          </div>
        </div>
      </div>
      {open && kids.length > 0 && (
        <ul className="ms-3 ps-3 border-s-2 border-slate-100">
          {kids.map((c) => <TreeNode key={c.id} n={c} depth={depth + 1} />)}
        </ul>
      )}
    </li>
  )
}

function ListTab({ scope, period, empty, action }) {
  const q = useQuery({
    queryKey: ['okrs', scope, period],
    queryFn: () => api.get('/api/okrs', { params: { scope, period } }).then((r) => r.data),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the objectives" testId="okr-load-error" />
  if (!q.data.length) return <div className="card"><EmptyState icon={Target} title={empty[0]} text={empty[1]} action={action} testid={`okr-empty-${scope}`} /></div>
  if (scope !== 'team') return <ul className="space-y-3" data-testid={`okr-list-${scope}`}>{q.data.map((o) => <ObjectiveCard key={o.id} o={o} showOwner={scope !== 'mine'} />)}</ul>
  const byOwner = {}
  for (const o of q.data) (byOwner[o.owner?.id] ||= { owner: o.owner, rows: [] }).rows.push(o)
  return (
    <div className="space-y-5" data-testid="okr-list-team">
      {Object.values(byOwner).map((g) => (
        <section key={g.owner?.id} aria-label={g.owner?.name}>
          <h3 className="text-sm font-semibold text-slate-700 mb-2">{g.owner?.name}</h3>
          <ul className="space-y-3">{g.rows.map((o) => <ObjectiveCard key={o.id} o={o} showOwner={false} />)}</ul>
        </section>
      ))}
    </div>
  )
}

function TreeTab({ period }) {
  const q = useQuery({
    queryKey: ['okr-tree', period],
    queryFn: () => api.get('/api/okrs/tree', { params: { period } }).then((r) => r.data),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the objectives" testId="okr-tree-error" />
  if (!q.data.roots.length) return <div className="card"><EmptyState icon={Network} title="No Objectives Yet" text={`No objectives for ${period} yet.`} testid="okr-tree-empty" /></div>
  return (
    <div className="card p-4 overflow-hidden">
      <p className="text-xs text-slate-500 mb-2">{q.data.count} objective{q.data.count === 1 ? '' : 's'} you can see · company → department → team → personal</p>
      <ul className="divide-y divide-slate-50" data-testid="okr-tree">{q.data.roots.map((n) => <TreeNode key={n.id} n={n} />)}</ul>
    </div>
  )
}

export default function Okrs() {
  const meta = useOkrMeta()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(params.get('new') === '1')
  const tabs = [['mine', 'My Objectives'], ...(meta.data?.is_manager || meta.data?.is_hr ? [['team', 'My Team']] : []), ['company', 'Company Tree']]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'mine'
  const period = params.get('period') || meta.data?.current_period
  const setParam = (k, v) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); setParams(p, { replace: true }) }
  if (meta.isLoading) return <LoadingSpinner />
  if (meta.isError) return <LoadError error={meta.error} onRetry={meta.refetch} retrying={meta.isFetching} fallback="Could not load OKRs" />
  return (
    <div className="space-y-4 max-w-4xl" data-testid="okrs-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2"><Target size={22} className="text-brand-600" aria-hidden="true" /> OKRs</h1>
          <p className="text-sm text-slate-500 mt-0.5">Objectives and the key results that measure them. Check in every week.</p>
        </div>
        {!adding && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setAdding(true)} data-testid="okr-new">
            <Plus size={15} aria-hidden="true" /> New Objective
          </button>
        )}
      </div>
      {adding && <ObjectiveForm meta={meta.data} period={period} onDone={() => { setAdding(false); setParam('new', null) }} />}
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex border-b border-slate-200 overflow-x-auto whitespace-nowrap max-w-full me-auto" role="tablist" aria-label="OKRs">
          {tabs.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`okr-tab-${key}`}
              onClick={() => setParam('tab', key === 'mine' ? null : key)}
              className={`px-4 py-2.5 min-h-11 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
              {label}
            </button>
          ))}
        </div>
        <div>
          <label htmlFor="okr-period" className="sr-only">Period</label>
          <select id="okr-period" className="input min-h-11 sm:min-h-0" value={period} onChange={(e) => setParam('period', e.target.value)} data-testid="okr-period">
            {meta.data.periods.map((p) => <option key={p.label} value={p.label}>{p.label}{p.current ? ' (now)' : ''}</option>)}
            <option value="all">All periods</option>
          </select>
        </div>
      </div>
      {tab === 'mine' && <ListTab scope="mine" period={period} empty={['No Objectives Yet', 'Start with one: what do you want to get done this quarter?']}
        action={!adding ? <button type="button" className="btn-primary" onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> New Objective</button> : null} />}
      {tab === 'team' && <ListTab scope="team" period={period} empty={['No Team Objectives Yet', 'Your team has no objectives for this period yet.']} />}
      {tab === 'company' && <TreeTab period={period} />}
    </div>
  )
}
