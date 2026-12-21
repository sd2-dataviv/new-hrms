import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Download, Gauge, Loader2, Minus, Settings2, TriangleAlert } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { Modal } from '../components/salaryCommon'
import { downloadFile } from '../components/taxCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { useAuth } from '../context/AuthContext'

/* Roadmap 43 D: team efficiency. The measures side by side (no single score), each only where the team has the
 * data, against the period before and the company average. A team opens to its 6-month lines and its people.
 * HR sees every team and sets the targets; a manager sees their team and the teams under them. */

const GROUPS = ['Attendance', 'Time', 'Output', 'Goals', 'Work', 'People', 'Safety', 'Desktop']
const fmt = (v, unit) => (v == null ? '–' : `${Number.isInteger(v) ? v : (+v).toFixed(1)}${unit === '%' ? '%' : unit === 'h' ? ' h' : ''}`)
const heads = (n) => `${n ?? 0} ${n === 1 ? 'person' : 'people'}`
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

function periodsOf(period) {
  const out = []
  const now = new Date()
  if (period === 'week') {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7))
    for (let i = 0; i < 8; i++) {
      const s = new Date(d.getFullYear(), d.getMonth(), d.getDate() - 7 * i)
      out.push({ ref: iso(s), label: `Week of ${s.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}` })
    }
  } else if (period === 'quarter') {
    const q = Math.floor(now.getMonth() / 3)
    for (let i = 0; i < 4; i++) {
      const s = new Date(now.getFullYear(), (q - i) * 3, 1)
      out.push({ ref: iso(s), label: `Q${Math.floor(s.getMonth() / 3) + 1} ${s.getFullYear()}` })
    }
  } else {
    for (let i = 0; i < 12; i++) {
      const s = new Date(now.getFullYear(), now.getMonth() - i, 1)
      out.push({ ref: iso(s), label: s.toLocaleDateString(undefined, { month: 'long', year: 'numeric' }) })
    }
  }
  return out
}

// The change from the period before: an arrow and the words, coloured only when better / worse is known
function Change({ now, before, m, prevLabel }) {
  if (now == null || before == null) return null
  const d = +(now - before).toFixed(1)
  if (!d) return <span className="inline-flex items-center gap-0.5 text-xs text-slate-500"><Minus size={12} aria-hidden="true" /><span className="sr-only">no change from {prevLabel}</span></span>
  const good = m.better === 'up' ? d > 0 : m.better === 'down' ? d < 0 : null
  const tone = good == null ? 'text-slate-500' : good ? 'text-emerald-700' : 'text-red-700'
  const Icon = d > 0 ? ArrowUp : ArrowDown
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs ${tone}`} title={`${d > 0 ? '+' : ''}${d} from ${prevLabel}`}>
      <Icon size={12} aria-hidden="true" />{Math.abs(d)}
      <span className="sr-only">{d > 0 ? 'up' : 'down'} from {prevLabel}{good == null ? '' : good ? ', better' : ', worse'}</span>
    </span>
  )
}

// A 6-month line: one hue, 2px, a dot and the value on hover
function Spark({ months, values, m }) {
  const [hover, setHover] = useState(null)
  const W = 168, H = 44, P = 6
  const nums = values.filter((v) => v != null)
  if (!nums.length) return null
  const lo = Math.min(...nums, m.target ?? Infinity), hi = Math.max(...nums, m.target ?? -Infinity)
  const span = hi - lo || 1
  const x = (i) => P + (i * (W - 2 * P)) / Math.max(1, values.length - 1)
  const y = (v) => H - P - ((v - lo) / span) * (H - 2 * P)
  const segs = []
  let cur = []
  values.forEach((v, i) => { if (v == null) { if (cur.length) segs.push(cur); cur = [] } else cur.push([x(i), y(v)]) })
  if (cur.length) segs.push(cur)
  const label = (i) => new Date(`${months[i]}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    const i = Math.round(((e.clientX - r.left) / r.width * W - P) / ((W - 2 * P) / Math.max(1, values.length - 1)))
    setHover(values[i] != null ? Math.max(0, Math.min(values.length - 1, i)) : null)
  }
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-11" onMouseMove={move} onMouseLeave={() => setHover(null)} aria-hidden="true">
        {m.target != null && <line x1={P} x2={W - P} y1={y(m.target)} y2={y(m.target)} className="stroke-slate-400/60" strokeDasharray="3 3" strokeWidth="1" />}
        {segs.map((s, i) => (s.length > 1
          ? <polyline key={i} points={s.map((p) => p.join(',')).join(' ')} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="text-brand-600" />
          : <circle key={i} cx={s[0][0]} cy={s[0][1]} r="2.5" className="fill-brand-600" />))}
        {hover != null && <circle cx={x(hover)} cy={y(values[hover])} r="4" className="fill-brand-600 stroke-white" strokeWidth="2" />}
      </svg>
      {hover != null && (
        <div className="pointer-events-none absolute -top-7 rounded bg-slate-900 px-1.5 py-0.5 text-[11px] text-white whitespace-nowrap"
          style={{ insetInlineStart: `clamp(0px, calc(${(x(hover) / W) * 100}% - 40px), calc(100% - 90px))` }}>
          {label(hover)}: {fmt(values[hover], m.unit)}
        </div>
      )}
    </div>
  )
}

function TeamDetail({ kind, team, period, refDate, measures, onClose }) {
  const trend = useQuery({ queryKey: ['te-trend', kind, team.key], queryFn: () => api.get('/api/team-efficiency/trend', { params: { kind, key: team.key } }).then((r) => r.data) })
  const ppl = useQuery({ queryKey: ['te-people', kind, team.key, period, refDate],
    queryFn: () => api.get('/api/team-efficiency/people', { params: { kind, key: team.key, period, ref: refDate } }).then((r) => r.data) })
  const meta = Object.fromEntries(measures.map((m) => [m.key, m]))
  const cols = ppl.data ? ppl.data.measures.filter((m) => ppl.data.rows.some((r) => r.values[m.key] != null)) : []
  return (
    <Modal title={team.name} titleId="te-detail-title" wide onClose={onClose} testid="te-detail">
      <div className="space-y-5">
        <section>
          <h3 className="text-sm font-semibold text-slate-700 mb-2">Last 6 Months</h3>
          {trend.isLoading ? <LoadingSpinner /> : trend.isError ? <LoadError error={trend.error} onRetry={trend.refetch} fallback="Could not load the trend" /> : (
            <>
              <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="te-trend">
                {Object.entries(trend.data.series).filter(([k]) => meta[k]).map(([k, vals]) => (
                  <li key={k} className="rounded-lg border border-slate-200 p-3">
                    <div className="flex items-baseline justify-between gap-2">
                      <p className="text-xs font-medium text-slate-600">{meta[k].label}</p>
                      <p className="text-sm font-semibold tabular-nums text-slate-900">{fmt(vals[vals.length - 1], meta[k].unit)}</p>
                    </div>
                    <Spark months={trend.data.months} values={vals} m={meta[k]} />
                    {meta[k].target != null && <p className="text-[11px] text-slate-500">Dashed line: target {fmt(meta[k].target, meta[k].unit)}</p>}
                  </li>
                ))}
              </ul>
              <table className="sr-only">
                <caption>{team.name}, last 6 months</caption>
                <thead><tr><th scope="col">Measure</th>{trend.data.months.map((mo) => <th key={mo} scope="col">{mo}</th>)}</tr></thead>
                <tbody>{Object.entries(trend.data.series).filter(([k]) => meta[k]).map(([k, vals]) => (
                  <tr key={k}><th scope="row">{meta[k].label}</th>{vals.map((v, i) => <td key={i}>{fmt(v, meta[k].unit)}</td>)}</tr>))}</tbody>
              </table>
            </>
          )}
        </section>
        <section>
          <h3 className="text-sm font-semibold text-slate-700 mb-2">People{ppl.data ? `, ${ppl.data.label}` : ''}</h3>
          {ppl.isLoading ? <LoadingSpinner /> : ppl.isError ? <LoadError error={ppl.error} onRetry={ppl.refetch} fallback="Could not load the people" /> : !ppl.data.rows.length ? (
            <EmptyState icon={Gauge} title="Nobody in this team" compact />
          ) : (
            <>
            <ul className="sm:hidden divide-y divide-slate-100" data-testid="te-people-cards">
              {ppl.data.rows.map((r) => (
                <li key={r.employee_id} className="py-3">
                  <p className="font-medium text-slate-900">{r.name}</p>
                  {r.designation && <p className="text-xs text-slate-500">{r.designation}</p>}
                  <dl className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                    {cols.map((m) => (
                      <div key={m.key} className="min-w-0"><dt className="text-xs text-slate-500">{m.label}</dt><dd className="tabular-nums text-slate-900">{fmt(r.values[m.key], m.unit)}</dd></div>
                    ))}
                  </dl>
                </li>
              ))}
            </ul>
            <div className="hidden sm:block overflow-x-auto">
              <table className="min-w-full text-sm" data-testid="te-people">
                <thead className="table-head">
                  <tr>
                    <th scope="col" className="px-3 py-2 text-start font-medium sticky start-0 bg-slate-50">Person</th>
                    {cols.map((m) => <th key={m.key} scope="col" className="px-3 py-2 text-end font-medium whitespace-nowrap">{m.label}</th>)}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ppl.data.rows.map((r) => (
                    <tr key={r.employee_id}>
                      <th scope="row" className="px-3 py-2 text-start font-medium text-slate-900 sticky start-0 bg-white">{r.name}
                        {r.designation && <span className="block text-xs font-normal text-slate-500">{r.designation}</span>}</th>
                      {cols.map((m) => <td key={m.key} className="px-3 py-2 text-end tabular-nums">{fmt(r.values[m.key], m.unit)}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </>
          )}
        </section>
      </div>
    </Modal>
  )
}

function Targets({ onClose }) {
  const q = useQuery({ queryKey: ['te-settings'], queryFn: () => api.get('/api/team-efficiency/settings').then((r) => r.data) })
  return (
    <Modal title="Targets" titleId="te-targets-title" onClose={onClose} testid="te-targets">
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the targets" />
        : <TargetsForm data={q.data} onClose={onClose} />}
    </Modal>
  )
}

function TargetsForm({ data, onClose }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({ targets: Object.fromEntries(Object.entries(data.targets).map(([k, v]) => [k, String(v)])), desktop: data.desktop }))
  const [error, setError] = useState('')
  const save = useMutation({
    mutationFn: (body) => api.put('/api/team-efficiency/settings', body).then((r) => r.data),
    onSuccess: () => { toast.success('Targets saved'); qc.invalidateQueries({ queryKey: ['te'] }); qc.invalidateQueries({ queryKey: ['te-settings'] }); onClose() },
    onError: (e) => setError(splitErrors(e, [], 'Could not save the targets').toast),
  })
  return (
        <form className="space-y-4" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate({ desktop: f.desktop, targets: Object.fromEntries(Object.entries(f.targets).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)])) }) }}>
          <p className="text-sm text-slate-600">A team worse than its target two months running goes to HR's and the manager's Inbox. Leave a box empty for no target.</p>
          <div className="relative grid gap-3 sm:grid-cols-2 max-h-[50dvh] overflow-y-auto pe-1">
            {data.measures.filter((m) => m.better).map((m) => (
              <label key={m.key} className="block">
                <span className="block text-xs font-medium text-slate-600 mb-1">{m.label}{m.unit ? ` (${m.unit})` : ''} · {m.better === 'up' ? 'at least' : 'at most'}</span>
                <input className="input w-full" inputMode="decimal" value={f.targets[m.key] ?? ''} data-testid={`te-t-${m.key}`}
                  onChange={(e) => setF((x) => ({ ...x, targets: { ...x.targets, [m.key]: e.target.value } }))} />
              </label>
            ))}
          </div>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input type="checkbox" className="mt-1" checked={f.desktop} onChange={(e) => setF((x) => ({ ...x, desktop: e.target.checked }))} data-testid="te-desktop" />
            <span>Show desktop activity (active against idle time), where the desktop agent is used. Off by default.</span>
          </label>
          <FormError text={error} testid="te-targets-error" />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
            <button type="submit" className="btn-primary inline-flex items-center gap-1.5" disabled={save.isPending} data-testid="te-targets-save">
              {save.isPending && <Loader2 size={14} className="animate-spin" />} Save
            </button>
          </div>
        </form>
  )
}

export default function TeamEfficiency() {
  const { user } = useAuth()
  const isHr = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const kind = isHr ? (params.get('kind') || 'department') : 'manager'
  const period = params.get('period') || 'month'
  const choices = useMemo(() => periodsOf(period), [period])
  const refDate = params.get('ref') || choices[0].ref
  const [group, setGroup] = useState('Attendance')
  const [open, setOpen] = useState(null)
  const [targets, setTargets] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = (k, v) => { const n = new URLSearchParams(params); n.set(k, v); if (k === 'period') n.delete('ref'); setParams(n, { replace: true }) }
  const q = useQuery({
    queryKey: ['te', kind, period, refDate],
    queryFn: () => api.get('/api/team-efficiency', { params: { kind, period, ref: refDate } }).then((r) => r.data),
    placeholderData: (prev) => prev,
  })
  const d = q.data
  const asked = params.get('team')
  const wanted = d && asked && !open ? d.teams.find((t) => t.key === asked) : null
  const shownTeam = open || wanted
  const cols = d ? d.measures.filter((m) => m.group === group && (d.teams.some((t) => t.values[m.key] != null) || d.company?.[m.key] != null)) : []
  const groups = d ? GROUPS.filter((g) => d.measures.some((m) => m.group === g && d.teams.some((t) => t.values[m.key] != null))) : []
  const download = async () => {
    setBusy(true)
    const err = await downloadFile('/api/team-efficiency.xlsx', { kind, period, ref: refDate }, `team_efficiency_${kind}_${refDate}.xlsx`, 'Could not download it')
    setBusy(false)
    if (err) toast.error(err)
  }
  const sel = (id, label, value, onChange, options) => (
    <label className="block min-w-0">
      <span className="block text-xs font-medium text-slate-600 mb-1">{label}</span>
      <select id={id} className="input w-full" value={value} onChange={onChange} data-testid={id}>{options}</select>
    </label>
  )
  return (
    <div className="space-y-5" data-testid="team-efficiency">
      <div>
        <h1 className="page-title flex items-center gap-2"><Gauge size={24} className="text-brand-600" aria-hidden="true" /> Team Efficiency</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          {isHr ? 'Every team, measure by measure, against the period before and the company.' : 'Your team and the teams under you, against the period before.'}
          {' '}Leave never counts against a team.
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        {isHr && sel('te-kind', 'Team Is a', kind, (e) => set('kind', e.target.value),
          [['department', 'Department'], ['site', 'Site'], ['line', 'Production Line'], ['manager', "Manager's Team"]].map(([k, l]) => <option key={k} value={k}>{l}</option>))}
        {sel('te-period', 'Period', period, (e) => set('period', e.target.value), [['week', 'Week'], ['month', 'Month'], ['quarter', 'Quarter']].map(([k, l]) => <option key={k} value={k}>{l}</option>))}
        {sel('te-ref', 'Which', refDate, (e) => set('ref', e.target.value), choices.map((c) => <option key={c.ref} value={c.ref}>{c.label}</option>))}
        <div className="flex gap-2 ms-auto">
          {isHr && <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => setTargets(true)} data-testid="te-targets-open"><Settings2 size={16} /> Targets</button>}
          <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={download} disabled={busy || !d?.teams?.length} data-testid="te-download">
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />} Download Excel
          </button>
        </div>
      </div>

      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the teams" testId="te-error" />
      ) : !d.teams.length ? (
        <div className="card"><EmptyState icon={Gauge} title="No teams to show" text={isHr ? 'Nobody is in a team of this kind yet.' : 'Nobody reports to you yet.'} testid="te-empty" /></div>
      ) : (
        <>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Measures">
            {groups.map((g) => (
              <button key={g} type="button" aria-pressed={group === g} onClick={() => setGroup(g)} data-testid={`te-group-${g}`}
                className={`rounded-full border px-3 py-1.5 text-sm min-h-11 sm:min-h-0 ${group === g ? 'border-brand-600 bg-brand-50 text-brand-700 font-medium' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'}`}>{g}</button>
            ))}
          </div>
          <p className="text-sm text-slate-500" aria-live="polite">{d.kind_label}s · {d.label}{d.closed ? '' : ' so far'} · arrows: change from {d.previous_label}</p>
          {!cols.length ? <div className="card"><EmptyState icon={Gauge} title={`No ${group.toLowerCase()} data for these teams in this period`} compact /></div> : (
            <>
            <ul className="sm:hidden space-y-3" data-testid="te-cards">
              {d.teams.map((t) => (
                <li key={t.key} className="card p-4" data-testid={`te-card-${t.key}`}>
                  <button type="button" className="font-medium text-brand-700 hover:underline text-start min-h-11" onClick={() => setOpen(t)}>{t.name}</button>
                  <p className="text-xs text-slate-500">{heads(t.values.headcount)}</p>
                  <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-3">
                    {cols.map((m) => {
                      const v = t.values[m.key]
                      const below = t.below.includes(m.key)
                      return (
                        <div key={m.key} className="min-w-0">
                          <dt className="text-xs text-slate-500">{m.label}{m.target != null && <span className="block text-[11px]">target {m.better === 'up' ? '≥' : '≤'} {fmt(m.target, m.unit)}</span>}</dt>
                          <dd className="tabular-nums">
                            <span className={`font-semibold ${below ? 'text-red-700' : 'text-slate-900'}`}>{fmt(v, m.unit)}</span>
                            {below && <TriangleAlert size={13} className="inline ms-1 text-red-700" aria-label="worse than the target" />}
                            <span className="ms-2"><Change now={v} before={t.before[m.key]} m={m} prevLabel={d.previous_label} /></span>
                          </dd>
                        </div>
                      )
                    })}
                  </dl>
                </li>
              ))}
              {d.company && (
                <li className="card p-4 bg-slate-50" data-testid="te-card-company">
                  <p className="font-semibold text-slate-900">Company</p>
                  <p className="text-xs text-slate-500">{heads(d.company.headcount)}</p>
                  <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-3">
                    {cols.map((m) => <div key={m.key} className="min-w-0"><dt className="text-xs text-slate-500">{m.label}</dt><dd className="tabular-nums font-medium text-slate-700">{fmt(d.company[m.key], m.unit)}</dd></div>)}
                  </dl>
                </li>
              )}
            </ul>
            <div className="card overflow-x-auto hidden sm:block">
              <table className="min-w-full text-sm" data-testid="te-table">
                <thead className="table-head">
                  <tr>
                    <th scope="col" className="px-4 py-3 text-start font-medium sticky start-0 bg-slate-50">Team</th>
                    {cols.map((m) => (
                      <th key={m.key} scope="col" className="px-4 py-3 text-end font-medium whitespace-nowrap">
                        {m.label}{m.target != null && <span className="block text-[11px] font-normal normal-case text-slate-500">target {m.better === 'up' ? '≥' : '≤'} {fmt(m.target, m.unit)}</span>}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {d.teams.map((t) => (
                    <tr key={t.key} className="group hover:bg-slate-50" data-testid={`te-row-${t.key}`}>
                      <th scope="row" className="px-4 py-3 text-start sticky start-0 bg-white group-hover:bg-slate-50">
                        <button type="button" className="font-medium text-brand-700 hover:underline text-start [overflow-wrap:anywhere] min-h-11 sm:min-h-0" onClick={() => setOpen(t)} data-testid={`te-open-${t.key}`}>{t.name}</button>
                        <span className="block text-xs font-normal text-slate-500">{heads(t.values.headcount)}</span>
                      </th>
                      {cols.map((m) => {
                        const v = t.values[m.key]
                        const below = t.below.includes(m.key)
                        return (
                          <td key={m.key} className="px-4 py-3 text-end tabular-nums whitespace-nowrap">
                            <span className={`font-semibold ${below ? 'text-red-700' : 'text-slate-900'}`}>{fmt(v, m.unit)}</span>
                            {below && <TriangleAlert size={13} className="inline ms-1 text-red-700" aria-label="worse than the target" />}
                            <span className="block"><Change now={v} before={t.before[m.key]} m={m} prevLabel={d.previous_label} /></span>
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
                {d.company && (
                  <tfoot className="border-t-2 border-slate-200 bg-slate-50">
                    <tr>
                      <th scope="row" className="px-4 py-3 text-start font-semibold sticky start-0 bg-slate-50">Company<span className="block text-xs font-normal text-slate-500">{heads(d.company.headcount)}</span></th>
                      {cols.map((m) => <td key={m.key} className="px-4 py-3 text-end tabular-nums font-medium text-slate-700">{fmt(d.company[m.key], m.unit)}</td>)}
                    </tr>
                  </tfoot>
                )}
              </table>
            </div>
            </>
          )}
        </>
      )}
      {shownTeam && d && <TeamDetail kind={kind} team={shownTeam} period={period} refDate={refDate} measures={d.measures}
        onClose={() => { setOpen(null); if (asked) { const n = new URLSearchParams(params); n.delete('team'); setParams(n, { replace: true }) } }} />}
      {targets && <Targets onClose={() => setTargets(false)} />}
    </div>
  )
}
