import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Clock3, Loader2, Target, TrendingUp } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { FieldError, errProps } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'

/* Roadmap 43 C: KPI updates. Your own goals and KPIs (update the value with a comment; key results on their
 * objective's check-in), then, for managers and HR, what is at risk, what has had no update in 14 days, and the
 * updates of the people they can see. */

const num = (n) => (n == null ? '' : Number.isInteger(n) ? n : +Number(n).toFixed(2))
const when = (iso) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const day = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
const KIND = { kpi: 'KPI', performance: 'Goal', key_result: 'Key Result', training: 'Training', development: 'Development' }

// Progress against the time gone: the bar is the progress, the tick the share of time gone
function Pace({ g }) {
  const label = `${num(g.progress)}% done${g.time_gone != null ? `, ${num(g.time_gone)}% of the time gone` : ''}`
  return (
    <div className="mt-1.5" title={label}>
      <div className="relative h-2 rounded-full bg-slate-100" role="meter" aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={g.progress} aria-label={label}>
        <div className="h-2 rounded-full bg-brand-600" style={{ width: `${Math.min(100, g.progress)}%` }} />
        {g.time_gone != null && (
          <span className="absolute -top-0.5 h-3 w-0.5 rounded bg-slate-700" style={{ insetInlineStart: `calc(${g.time_gone}% - 1px)` }} aria-hidden="true" />
        )}
      </div>
      <p className="mt-1 text-xs text-slate-500">{label}</p>
    </div>
  )
}

function UpdateForm({ g, onDone }) {
  const qc = useQueryClient()
  const [value, setValue] = useState(String(num(g.current)))
  const [comment, setComment] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const save = useMutation({
    mutationFn: () => api.patch(`/api/goals/${g.goal_id}/progress`, { current_value: Number(value), comment: comment.trim() || null }),
    onSuccess: () => {
      toast.success('Update saved')
      qc.invalidateQueries({ queryKey: ['kpi-health'] })
      qc.invalidateQueries({ queryKey: ['kpi-feed'] })
      onDone()
    },
    onError: (e) => {
      const s = splitErrors(e, ['current_value', 'comment'], 'Could not save the update')
      setErrors(s.fields)
      setFormError(s.text)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (value.trim() === '' || Number.isNaN(Number(value)) || Number(value) < 0) errs.current_value = 'A number: 0 or more'
    setErrors(errs)
    setFormError('')
    if (!Object.keys(errs).length) save.mutate()
  }
  const id = `kpi-v-${g.goal_id}`
  return (
    <form onSubmit={submit} noValidate className="mt-3 grid gap-3 sm:grid-cols-[10rem_1fr_auto] items-start" data-testid={`kpi-form-${g.goal_id}`}>
      <label className="block">
        <span className="block text-xs font-medium text-slate-600 mb-1">New Value{g.unit ? ` (${g.unit})` : ''}</span>
        <input id={id} className="input w-full" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)}
          disabled={save.isPending} {...errProps(id, errors.current_value)} data-testid="kpi-value" />
        <FieldError id={`${id}-error`} text={errors.current_value} />
      </label>
      <label className="block">
        <span className="block text-xs font-medium text-slate-600 mb-1">Comment (Optional)</span>
        <input id={`kpi-c-${g.goal_id}`} className="input w-full" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)}
          placeholder="What changed?" disabled={save.isPending} {...errProps(`kpi-c-${g.goal_id}`, errors.comment)} data-testid="kpi-comment" />
        <FieldError id={`kpi-c-${g.goal_id}-error`} text={errors.comment} />
      </label>
      <div className="flex gap-2 sm:pt-5">
        <button type="submit" className="btn-primary inline-flex items-center gap-1.5" disabled={save.isPending} data-testid="kpi-save">
          {save.isPending && <Loader2 size={14} className="animate-spin" />} Save
        </button>
        <button type="button" className="btn-secondary" onClick={onDone} disabled={save.isPending}>Cancel</button>
      </div>
      <div className="sm:col-span-3"><FormError text={formError} testid="kpi-form-error" /></div>
    </form>
  )
}

function Mine({ goals }) {
  const [open, setOpen] = useState(null)
  if (!goals.length) return null
  return (
    <section className="card p-5 space-y-3" data-testid="kpi-mine">
      <h2 className="font-semibold text-slate-900 flex items-center gap-2"><Target size={16} className="text-brand-600" aria-hidden="true" /> My Goals and KPIs</h2>
      <ul className="divide-y divide-slate-100">
        {goals.map((g) => (
          <li key={g.goal_id} className="py-3" data-testid={`kpi-mine-${g.goal_id}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{g.title}</p>
                <p className="text-xs text-slate-500">
                  {KIND[g.category] || g.category} · {num(g.current)} of {num(g.target)}{g.unit ? ` ${g.unit}` : ''}
                  {g.lower_is_better ? ' (lower is better)' : ''}{g.due_date ? ` · due ${day(g.due_date)}` : ''}
                </p>
              </div>
              {g.objective_id ? (
                <Link to={`/okrs/${g.objective_id}`} className="btn-secondary text-sm">Check In</Link>
              ) : open !== g.goal_id && (
                <button type="button" className="btn-secondary text-sm" onClick={() => setOpen(g.goal_id)} data-testid={`kpi-update-${g.goal_id}`}>Update</button>
              )}
            </div>
            <Pace g={g} />
            {open === g.goal_id && <UpdateForm g={g} onDone={() => setOpen(null)} />}
          </li>
        ))}
      </ul>
    </section>
  )
}

function GoalList({ title, icon: Icon, items, count, testid, note }) {
  if (!count) return null
  return (
    <section className="card p-5 space-y-2" data-testid={testid}>
      <h2 className="font-semibold text-slate-900 flex items-center gap-2"><Icon size={16} className="text-amber-600" aria-hidden="true" /> {title} ({count})</h2>
      <p className="text-xs text-slate-500">{note}</p>
      <ul className="divide-y divide-slate-100">
        {items.map((g) => (
          <li key={g.goal_id} className="py-2.5">
            <p className="text-sm [overflow-wrap:anywhere]"><span className="font-medium text-slate-900">{g.name}</span> · {g.title}</p>
            <Pace g={g} />
            {g.last_update && <p className="text-xs text-slate-500">Last update {when(g.last_update)}</p>}
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function KpiUpdates() {
  const [f, setF] = useState({ department: '', location_id: '', manager_id: '', employee_id: '', days: '30' })
  const params = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ''))
  const { employee_id: _e, days: _d, ...healthParams } = params
  const health = useQuery({
    queryKey: ['kpi-health', healthParams], placeholderData: (prev) => prev,
    queryFn: () => api.get('/api/kpi-updates/health', { params: healthParams }).then((r) => r.data),
  })
  const feed = useInfiniteQuery({
    queryKey: ['kpi-feed', params],
    queryFn: ({ pageParam = 1 }) => api.get('/api/kpi-updates', { params: { ...params, page: pageParam } }).then((r) => r.data),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page * last.size < last.total ? last.page + 1 : undefined),
    placeholderData: (prev) => prev,
  })
  const opts = feed.data?.pages?.[0]?.options
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }))
  const items = feed.data?.pages.flatMap((p) => p.items) || []
  const h = health.data
  const many = (opts?.people?.length || 0) > 1

  const sel = (id, label, value, onChange, options, all) => (
    <label className="block min-w-0">
      <span className="block text-xs font-medium text-slate-600 mb-1">{label}</span>
      <select id={id} className="input w-full" value={value} onChange={onChange} data-testid={id}>
        {all && <option value="">{all}</option>}
        {options}
      </select>
    </label>
  )

  return (
    <div className="space-y-4" data-testid="kpi-updates">
      {many && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 items-end">
          {sel('kpi-dept', 'Department', f.department, set('department'), opts.departments.map((d) => <option key={d} value={d}>{d}</option>), 'All Departments')}
          {sel('kpi-site', 'Site', f.location_id, set('location_id'), opts.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>), 'All Sites')}
          {sel('kpi-mgr', 'Team Of', f.manager_id, set('manager_id'), opts.managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>), 'Any Manager')}
          {sel('kpi-person', 'Person', f.employee_id, set('employee_id'), opts.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>), 'Everyone')}
          {sel('kpi-days', 'Updates From', f.days, set('days'), [['7', 'Last 7 Days'], ['30', 'Last 30 Days'], ['90', 'Last 90 Days']].map(([k, l]) => <option key={k} value={k}>{l}</option>))}
        </div>
      )}

      {health.isLoading ? <LoadingSpinner /> : health.isError ? (
        <LoadError error={health.error} onRetry={health.refetch} retrying={health.isFetching} fallback="Could not load the goals" testId="kpi-health-error" />
      ) : (
        <>
          <Mine goals={h.mine} />
          {h.team && (
            <p className="text-sm text-slate-600" data-testid="kpi-summary">
              {h.open} open {h.open === 1 ? 'goal or KPI' : 'goals and KPIs'} · {h.at_risk_count} at risk · {h.stale_count} with no update in {h.stale_days} days
            </p>
          )}
          {h.team && (
            <div className="grid gap-4 lg:grid-cols-2">
              <GoalList title="At Risk" icon={AlertTriangle} items={h.at_risk} count={h.at_risk_count} testid="kpi-at-risk"
                note={`Progress more than ${h.behind} points behind the share of time gone (the tick on the bar).`} />
              <GoalList title={`No Update in ${h.stale_days} Days`} icon={Clock3} items={h.stale} count={h.stale_count} testid="kpi-stale"
                note="Their owners get a reminder on Mondays." />
            </div>
          )}
        </>
      )}

      <section className="card p-5 space-y-3" data-testid="kpi-feed">
        <h2 className="font-semibold text-slate-900 flex items-center gap-2"><TrendingUp size={16} className="text-brand-600" aria-hidden="true" /> Updates</h2>
        {feed.isLoading ? <LoadingSpinner /> : feed.isError ? (
          <LoadError error={feed.error} onRetry={feed.refetch} retrying={feed.isFetching} fallback="Could not load the updates" testId="kpi-feed-error" />
        ) : !items.length ? (
          <EmptyState icon={TrendingUp} title="No updates in this period" compact testid="kpi-feed-empty" />
        ) : (
          <>
            <ul className="divide-y divide-slate-100">
              {items.map((u) => (
                <li key={u.id} className="py-3" data-testid={`kpi-item-${u.id}`}>
                  <p className="text-sm [overflow-wrap:anywhere]">
                    <span className="font-medium text-slate-900">{u.name}</span>
                    <span className="text-slate-500"> · {KIND[u.category] || u.category}: </span>{u.title}
                  </p>
                  <p className="text-sm text-slate-700 tabular-nums">
                    {num(u.from)} → <span className="font-semibold">{num(u.to)}</span>{u.unit ? ` ${u.unit}` : ''}
                    <span className="text-slate-500"> of {num(u.target)} · {num(u.progress)}% done now</span>
                  </p>
                  {u.comment && <p className="text-sm text-slate-600 italic [overflow-wrap:anywhere]">“{u.comment}”</p>}
                  <p className="text-xs text-slate-500">
                    {when(u.at)}{u.by && !u.by_self ? ` · by ${u.by}` : ''}{u.source === 'checkin' ? ' · check-in' : ''}
                  </p>
                </li>
              ))}
            </ul>
            {feed.hasNextPage && (
              <button type="button" className="btn-secondary" onClick={() => feed.fetchNextPage()} disabled={feed.isFetchingNextPage} data-testid="kpi-more">
                {feed.isFetchingNextPage ? 'Loading…' : 'Show More'}
              </button>
            )}
          </>
        )}
      </section>
    </div>
  )
}
