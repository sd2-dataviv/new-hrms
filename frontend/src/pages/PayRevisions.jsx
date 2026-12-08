import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { TrendingUp, Plus, Loader2, X, Save, ChevronRight } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError, confirmDiscard, isoDaysFromToday } from '../services/validate'
import { FieldError, errProps, fmtDay, ProgressBar } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { RevisionStatus, fmtPay, useJobOptions, useJobRefresh } from '../components/jobCommon'

/* Phase 15 D: pay revision cycles. HR sets who is in one, the budget and the review cycle whose ratings
 * guide the merit matrix; managers propose for their team; HR reviews and approves. */

const rid = (f) => `pr-${f}`

function NewRevision({ onDone }) {
  const refresh = useJobRefresh()
  const navigate = useNavigate()
  const options = useJobOptions()
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const cycles = useQuery({ queryKey: ['review-cycles-released'], queryFn: () => api.get('/api/pay-revisions/review-cycles').then((r) => r.data), retry: false })
  const year = new Date().getFullYear() + 1
  const [v, setV] = useState({
    name: `Annual increment ${year}`, entity_id: '', effective_date: `${year}-04-01`, budget_kind: 'percent', budget_value: '6',
    review_cycle_id: '', joined_before: '', exclude_notice: true, departments: [], location_ids: [], grade_ids: [],
  })
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const close = () => { if (confirmDiscard(dirty)) onDone() }
  const minDay = isoDaysFromToday(-366)
  const maxDay = isoDaysFromToday(366)
  const set = (f) => (e) => { setDirty(true); const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [f]: val })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const toggle = (f, item) => { setDirty(true); setV((x) => ({ ...x, [f]: x[f].includes(item) ? x[f].filter((i) => i !== item) : [...x[f], item] })) }
  const save = useMutation({
    mutationFn: () => api.post('/api/pay-revisions', {
      name: v.name.trim(), entity_id: v.entity_id ? Number(v.entity_id) : null, effective_date: v.effective_date,
      budget_kind: v.budget_kind, budget_value: Number(v.budget_value || 0), exclude_notice: v.exclude_notice,
      review_cycle_id: v.review_cycle_id ? Number(v.review_cycle_id) : null,
      filters: { departments: v.departments, location_ids: v.location_ids, grade_ids: v.grade_ids, joined_before: v.joined_before || null },
    }).then((r) => r.data),
    onSuccess: (r) => { toast.success(`${r.name}: ${r.summary.people} people in it`); refresh(); onDone(); navigate(`/pay-revisions/${r.id}`) },
    onError: (e) => {
      const shown = ['name', 'entity_id', 'effective_date', 'budget_kind', 'budget_value', 'review_cycle_id', 'filters.joined_before']
      const x = splitErrors(e, shown, 'Could not create it')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, {
      name: { required: true, requiredText: 'A name, e.g. Annual increment 2027', min: 3, max: 120 },
      effective_date: { required: true, requiredText: 'From which day the new pay applies', minDate: minDay, maxDate: maxDay,
        minDateText: 'Within a year of today', maxDateText: 'Within a year of today' },
      budget_value: { number: true, minNum: 0, ...(v.budget_kind === 'percent' ? { maxNum: 100 } : {}) },
    })
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  const opt = options.data || {}
  const chips = (f, items, label) => (
    <fieldset>
      <legend className="label">{label} <span className="font-normal text-slate-400">(none chosen = all)</span></legend>
      <div className="flex flex-wrap gap-2">
        {items.map(([id, name]) => (
          <button key={id} type="button" aria-pressed={v[f].includes(id)} onClick={() => toggle(f, id)} disabled={busy}
            className={`px-3 min-h-11 sm:min-h-8 rounded-full border text-sm ${v[f].includes(id) ? 'border-brand-600 bg-brand-50 text-brand-700' : 'border-slate-200 text-slate-600'}`}>
            {name}
          </button>
        ))}
        {!items.length && <span className="text-xs text-slate-400">None set up</span>}
      </div>
    </fieldset>
  )
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="pr-form">
      <div className="flex items-center gap-2">
        <h2 className="font-semibold text-slate-900 me-auto">New Pay Revision</h2>
        <button type="button" onClick={close} className="p-2 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label="Close the form">
          <X size={18} />
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label htmlFor={rid('name')} className="label label-req">Name</label>
          <input id={rid('name')} className="input min-h-11 sm:min-h-0" maxLength={120} value={v.name} onChange={set('name')} disabled={busy} data-testid="pr-name" {...errProps(rid('name'), errs.name)} />
          <FieldError id={`${rid('name')}-error`} text={errs.name} />
        </div>
        <div>
          <label htmlFor={rid('entity_id')} className="label">Company (its currency)</label>
          <select id={rid('entity_id')} className="input min-h-11 sm:min-h-0" value={v.entity_id} onChange={set('entity_id')} disabled={busy} {...errProps(rid('entity_id'), errs.entity_id)}>
            <option value="">The main company</option>
            {(entities.data || []).map((e) => <option key={e.id} value={e.id}>{e.name} ({e.currency})</option>)}
          </select>
          <FieldError id={`${rid('entity_id')}-error`} text={errs.entity_id} />
        </div>
        <div>
          <label htmlFor={rid('effective_date')} className="label label-req">New pay from</label>
          <input id={rid('effective_date')} type="date" min={minDay} max={maxDay} className="input min-h-11 sm:min-h-0" value={v.effective_date} onChange={set('effective_date')} disabled={busy}
            data-testid="pr-date" {...errProps(rid('effective_date'), errs.effective_date)} />
          <FieldError id={`${rid('effective_date')}-error`} text={errs.effective_date} />
        </div>
        <div>
          <label htmlFor={rid('budget_kind')} className="label">Budget</label>
          <select id={rid('budget_kind')} className="input min-h-11 sm:min-h-0" value={v.budget_kind} onChange={set('budget_kind')} disabled={busy}>
            <option value="percent">A % of their pay now</option>
            <option value="amount">An amount a month</option>
          </select>
        </div>
        <div>
          <label htmlFor={rid('budget_value')} className="label">{v.budget_kind === 'percent' ? 'Budget %' : 'Budget a month'}</label>
          <input id={rid('budget_value')} type="number" inputMode="decimal" min={0} max={v.budget_kind === 'percent' ? 100 : undefined} step="0.1" dir="ltr" className="input min-h-11 sm:min-h-0" value={v.budget_value}
            onChange={set('budget_value')} disabled={busy} data-testid="pr-budget" {...errProps(rid('budget_value'), errs.budget_value)} />
          <FieldError id={`${rid('budget_value')}-error`} text={errs.budget_value} />
        </div>
        <div>
          <label htmlFor={rid('review_cycle_id')} className="label">Ratings from</label>
          <select id={rid('review_cycle_id')} className="input min-h-11 sm:min-h-0" value={v.review_cycle_id} onChange={set('review_cycle_id')} disabled={busy}>
            <option value="">No review cycle (no guideline %)</option>
            {(cycles.data || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={rid('joined_before')} className="label">Joined before <span className="font-normal text-slate-400">(optional)</span></label>
          <input id={rid('joined_before')} type="date" className="input min-h-11 sm:min-h-0" value={v.joined_before} onChange={set('joined_before')} disabled={busy}
            {...errProps(rid('joined_before'), errs['filters.joined_before'])} />
          <FieldError id={`${rid('joined_before')}-error`} text={errs['filters.joined_before']} />
        </div>
      </div>
      {chips('departments', (opt.departments || []).map((d) => [d, d]), 'Departments')}
      {chips('location_ids', (opt.locations || []).map((l) => [l.id, l.name]), 'Sites')}
      {chips('grade_ids', (opt.grades || []).map((g) => [g.id, g.name]), 'Pay grades')}
      <label className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
        <input type="checkbox" checked={v.exclude_notice} onChange={set('exclude_notice')} disabled={busy} /> Leave out people serving notice
      </label>
      <p className="text-xs text-slate-500">Piece-rate workers, interns and agency staff are not in pay revisions. The merit matrix (rating × position in the band) can be changed on the next screen.</p>
      <FormError text={formErr} testid="pr-form-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="pr-create">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Creating…' : 'Create the Draft'}
        </button>
      </div>
    </form>
  )
}

export default function PayRevisions() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [creating, setCreating] = useState(false)
  const q = useQuery({ queryKey: ['pay-revisions'], queryFn: () => api.get('/api/pay-revisions').then((r) => r.data) })
  return (
    <div className="space-y-4 max-w-4xl" data-testid="payrevisions-page">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2"><TrendingUp size={22} className="text-brand-600" aria-hidden="true" /> Pay Revisions</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {hr ? 'The yearly increment: a budget, a merit matrix from the review ratings, managers propose, you approve.'
              : 'Propose the new pay for your team while a revision is open. HR approves.'}
          </p>
        </div>
        {hr && !creating && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setCreating(true)} data-testid="pr-new">
            <Plus size={16} aria-hidden="true" /> New Revision
          </button>
        )}
      </div>
      {creating && <NewRevision onDone={() => setCreating(false)} />}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the pay revisions" testId="pr-load-error" />
      ) : !q.data.length ? (
        <div className="card">
          <EmptyState icon={TrendingUp} testid="pr-empty" title={hr ? 'No Pay Revisions Yet' : 'No Pay Revisions for Your Team'}
            text={hr ? 'Set up the pay grades first, then start one.' : 'When HR opens a revision with your team in it, it shows here.'}
            action={hr && !creating ? <button type="button" className="btn-primary" onClick={() => setCreating(true)}><Plus size={16} aria-hidden="true" /> New Revision</button> : null} />
        </div>
      ) : (
        <ul className="space-y-3" data-testid="pr-list">
          {q.data.map((r) => (
            <li key={r.id}>
              <Link to={`/pay-revisions/${r.id}`} className="card p-4 flex items-center gap-3 hover:bg-slate-50" data-testid={`pr-row-${r.id}`}>
                <div className="min-w-0 flex-1 space-y-1.5">
                  <p className="font-semibold text-slate-900 flex flex-wrap items-center gap-2 break-words">{r.name} <RevisionStatus status={r.status} /></p>
                  <p className="text-xs text-slate-500">
                    from {fmtDay(r.effective_date)} · {r.summary.people} {r.summary.people === 1 ? 'person' : 'people'}{hr ? '' : ' in your team'} · {r.summary.proposed} proposed
                  </p>
                  <div className="text-xs text-slate-600">
                    <ProgressBar value={r.summary.used_pct || 0} label="Budget used" />
                    <span className="[overflow-wrap:anywhere]">{fmtPay(r.summary.used, r.currency)} of {fmtPay(r.summary.budget, r.currency)} a month</span>
                    {r.summary.over_budget && <span className="ms-1 font-semibold text-red-700">· over budget</span>}
                  </div>
                </div>
                <ChevronRight size={18} className="text-slate-400 rtl:rotate-180 shrink-0" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
