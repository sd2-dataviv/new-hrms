import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Award, Loader2, Medal, Pencil, Plus, Power, Send, Sparkles, Trophy } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { Modal } from './salaryCommon'
import { FieldError, errProps } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'

/* Roadmap 43 C: leaderboards. Everyone in a board sees the top N and their own place (with the parts of their
 * score); managers and HR see the full list. HR sets boards up, posts a closed period's top 3 to the feed, and
 * gives an award straight from a board. Leave never lowers a score; fewer than 10 working days is not ranked. */

const num = (n) => (Number.isInteger(n) ? n : +Number(n).toFixed(1))
const ord = (n) => `${n}${[, 'st', 'nd', 'rd'][(n % 100 >> 3) ^ 1 && n % 10] || 'th'}`

function Parts({ parts }) {
  if (!parts?.length) return null
  return (
    <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
      {parts.map((p, i) => (
        <span key={p.key}>{i > 0 && ' · '}{p.label} {num(p.value)}{p.unit} <span className="text-slate-500">({num(p.points)} pts{p.weight !== 1 ? ` ×${num(p.weight)}` : ''})</span></span>
      ))}
    </p>
  )
}

function ScoreBar({ score }) {
  return (
    <div className="flex items-center gap-2 min-w-[8rem]">
      <div className="h-2 flex-1 rounded-full bg-slate-100" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={score} aria-label={`Score ${num(score)} of 100`}>
        <div className="h-2 rounded-full bg-brand-600" style={{ width: `${Math.max(2, Math.min(100, score))}%` }} />
      </div>
      <span className="w-12 text-end text-sm font-semibold tabular-nums text-slate-900">{num(score)}</span>
    </div>
  )
}

function MyPlace({ me, total }) {
  if (!me) return null
  return (
    <div className="rounded-xl border border-brand-100 bg-brand-50 p-4 text-sm text-slate-700" data-testid="lb-me">
      <p className="font-semibold text-slate-900">You are {ord(me.rank)} of {total} · score {num(me.score)}</p>
      <p className="mt-0.5">
        {me.target_rank ? `${num(me.points_needed)} points to reach ${me.in_top ? ord(me.target_rank) : `the top ${me.top_n}`}.` : 'You are at the top.'}
        {me.focus && ` Most to gain: ${me.focus}.`}
      </p>
    </div>
  )
}

function AwardModal({ board, period, row, onClose }) {
  const [citation, setCitation] = useState('')
  const [error, setError] = useState('')
  const give = useMutation({
    mutationFn: () => api.post(`/api/leaderboards/${board.id}/award`, { employee_id: row.employee_id, period, citation: citation.trim() || null }).then((r) => r.data),
    onSuccess: () => { toast.success(`${row.name} has the award; it is in the feed`); onClose() },
    onError: (e) => setError(splitErrors(e, [], 'Could not give the award').toast),
  })
  return (
    <Modal title={`Give "${board.name}" to ${row.name}`} titleId="lb-award-title" onClose={onClose} testid="lb-award-modal">
      <div className="space-y-3">
        <p className="text-sm text-slate-600">An award named after the board, at their site, with a certificate and a feed post. Rank {row.rank}, score {num(row.score)}.</p>
        <label className="block">
          <span className="block text-xs font-medium text-slate-600 mb-1">Citation (Optional)</span>
          <textarea id="lb-citation" className="input w-full" rows={3} maxLength={1000} value={citation} onChange={(e) => setCitation(e.target.value)}
            placeholder={`Rank ${row.rank} on ${board.name}`} data-testid="lb-citation" />
        </label>
        <FormError text={error} testid="lb-award-error" />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={give.isPending}>Cancel</button>
          <button type="button" className="btn-primary inline-flex items-center gap-1.5" onClick={() => give.mutate()} disabled={give.isPending} data-testid="lb-award-save">
            {give.isPending ? <Loader2 size={14} className="animate-spin" /> : <Award size={14} />} Give Award
          </button>
        </div>
      </div>
    </Modal>
  )
}

const EMPTY = { name: '', description: '', kind: 'people', team_by: 'department', period: 'month', visibility: 'members', top_n: 10,
  post_to_feed: false, measures: [{ key: 'kpi', weight: 1 }], scope: {} }

function BoardForm({ board, setup, onClose, onSaved }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => (board ? { ...EMPTY, ...board, team_by: board.team_by || 'department' } : EMPTY))
  const [designations, setDesignations] = useState((board?.scope?.designations || []).join(', '))
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const opts = useQuery({ queryKey: ['kpi-opts-hr'], queryFn: () => api.get('/api/kpi-updates', { params: { size: 1 } }).then((r) => r.data.options) })
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
  const scope = (k, v) => setF((x) => ({ ...x, scope: { ...x.scope, [k]: v } }))
  const measure = (i, k, v) => setF((x) => ({ ...x, measures: x.measures.map((m, j) => (j === i ? { ...m, [k]: v } : m)) }))
  const save = useMutation({
    mutationFn: (body) => (board ? api.put(`/api/leaderboards/${board.id}`, body) : api.post('/api/leaderboards', body)).then((r) => r.data),
    onSuccess: (b) => {
      toast.success(board ? 'Board saved' : 'Board added')
      qc.invalidateQueries({ queryKey: ['leaderboards'] })
      qc.invalidateQueries({ queryKey: ['leaderboard'] })
      onSaved(b)
    },
    onError: (e) => {
      const s = splitErrors(e, ['name', 'description', 'measures', 'top_n', 'scope', 'team_by'], 'Could not save the board')
      setErrors(s.fields)
      setFormError(s.text)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (f.name.trim().length < 3) errs.name = 'Name the board (3 to 100 characters)'
    if (!f.measures.length) errs.measures = 'Choose at least one measure'
    else if (new Set(f.measures.map((m) => m.key)).size !== f.measures.length) errs.measures = 'A measure is in twice'
    else if (f.measures.some((m) => !(Number(m.weight) > 0 && Number(m.weight) <= 10))) errs.measures = 'Weights from 1 to 10'
    if (!(Number(f.top_n) >= 3 && Number(f.top_n) <= 50)) errs.top_n = 'Between 3 and 50'
    setErrors(errs)
    setFormError('')
    if (Object.keys(errs).length) return
    const sc = { ...f.scope, designations: designations.split(',').map((x) => x.trim()).filter(Boolean) }
    Object.keys(sc).forEach((k) => { if (!sc[k] || (Array.isArray(sc[k]) && !sc[k].length)) delete sc[k] })
    save.mutate({ name: f.name.trim(), description: f.description?.trim() || null, kind: f.kind, team_by: f.kind === 'teams' ? f.team_by : null,
      period: f.period, visibility: f.visibility, top_n: Number(f.top_n), post_to_feed: !!f.post_to_feed,
      measures: f.measures.map((m) => ({ key: m.key, weight: Number(m.weight) })), scope: sc })
  }
  const o = opts.data
  const multi = (k, list, label, getId = (x) => x, getName = (x) => x) => (
    <label className="block min-w-0">
      <span className="block text-xs font-medium text-slate-600 mb-1">{label}</span>
      <select multiple className="input w-full h-24" value={(f.scope[k] || []).map(String)} data-testid={`lb-f-${k}`}
        onChange={(e) => scope(k, [...e.target.selectedOptions].map((x) => (k === 'location_ids' ? Number(x.value) : x.value)))}>
        {(list || []).map((x) => <option key={getId(x)} value={getId(x)}>{getName(x)}</option>)}
      </select>
    </label>
  )
  return (
    <Modal title={board ? `Edit ${board.name}` : 'New Leaderboard'} titleId="lb-form-title" wide onClose={onClose} testid="lb-form">
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Name</span>
            <input id="lb-name" className="input w-full" maxLength={100} value={f.name} onChange={set('name')} {...errProps('lb-name', errors.name)} data-testid="lb-name" />
            <FieldError id="lb-name-error" text={errors.name} />
          </label>
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Description (Optional)</span>
            <input id="lb-desc" className="input w-full" maxLength={500} value={f.description || ''} onChange={set('description')} />
          </label>
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Ranks</span>
            <select id="lb-kind" className="input w-full" value={f.kind} onChange={set('kind')} data-testid="lb-kind">
              <option value="people">People</option><option value="teams">Teams (per head)</option>
            </select>
          </label>
          {f.kind === 'teams' ? (
            <label className="block">
              <span className="block text-xs font-medium text-slate-600 mb-1">Team Is a</span>
              <select id="lb-teamby" className="input w-full" value={f.team_by} onChange={set('team_by')}>
                <option value="department">Department</option><option value="site">Site</option><option value="line">Production Line</option>
              </select>
            </label>
          ) : <div className="hidden sm:block" />}
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Period</span>
            <select id="lb-period" className="input w-full" value={f.period} onChange={set('period')}>
              <option value="month">Month</option><option value="quarter">Quarter</option>
            </select>
          </label>
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Who Sees It</span>
            <select id="lb-vis" className="input w-full" value={f.visibility} onChange={set('visibility')}>
              <option value="members">Everyone in it (top N and their own place)</option><option value="managers">Managers and HR only</option>
            </select>
          </label>
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Top N Shown</span>
            <input id="lb-topn" type="number" min={3} max={50} className="input w-full" value={f.top_n} onChange={set('top_n')} {...errProps('lb-topn', errors.top_n)} />
            <FieldError id="lb-topn-error" text={errors.top_n} />
          </label>
          <label className="flex items-center gap-2 sm:pt-6 text-sm text-slate-700">
            <input type="checkbox" checked={!!f.post_to_feed} onChange={set('post_to_feed')} data-testid="lb-post" /> Post the top 3 to the feed when a period ends
          </label>
        </div>

        <fieldset className="space-y-2">
          <legend className="text-sm font-medium text-slate-700">Measures and Weights</legend>
          {f.measures.map((m, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <select aria-label={`Measure ${i + 1}`} className="input flex-1 min-w-[12rem]" value={m.key} onChange={(e) => measure(i, 'key', e.target.value)} data-testid={`lb-m-${i}`}>
                {(setup?.measures || []).map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
              </select>
              <input aria-label={`Weight of measure ${i + 1}`} type="number" min={1} max={10} step="0.5" className="input w-24" value={m.weight} onChange={(e) => measure(i, 'weight', e.target.value)} />
              <button type="button" className="btn-secondary text-sm" disabled={f.measures.length < 2}
                onClick={() => setF((x) => ({ ...x, measures: x.measures.filter((_, j) => j !== i) }))}>Remove</button>
              <p className="basis-full text-xs text-slate-500">{setup?.measures.find((x) => x.key === m.key)?.help}</p>
            </div>
          ))}
          {f.measures.length < 9 && (
            <button type="button" className="btn-secondary text-sm inline-flex items-center gap-1" data-testid="lb-add-measure"
              onClick={() => setF((x) => ({ ...x, measures: [...x.measures, { key: (setup?.measures || []).find((s) => !x.measures.some((m) => m.key === s.key))?.key || 'present', weight: 1 }] }))}>
              <Plus size={14} /> Add a Measure
            </button>
          )}
          <FieldError id="lb-measures-error" text={errors.measures} />
        </fieldset>

        <fieldset className="space-y-2">
          <legend className="text-sm font-medium text-slate-700">Who Is In It (Empty: Everyone)</legend>
          <div className="grid gap-3 sm:grid-cols-3">
            {multi('location_ids', o?.sites, 'Sites', (x) => String(x.id), (x) => x.name)}
            {multi('departments', o?.departments, 'Departments')}
            <div className="space-y-3">
              <label className="block">
                <span className="block text-xs font-medium text-slate-600 mb-1">Team Of</span>
                <select className="input w-full" value={f.scope.manager_id || ''} onChange={(e) => scope('manager_id', e.target.value ? Number(e.target.value) : null)}>
                  <option value="">Any Manager</option>
                  {(o?.managers || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
              </label>
              <label className="block">
                <span className="block text-xs font-medium text-slate-600 mb-1">Designations (Comma Separated)</span>
                <input className="input w-full" value={designations} onChange={(e) => setDesignations(e.target.value)} placeholder="Operator, Fitter" />
              </label>
            </div>
          </div>
          <FieldError id="lb-scope-error" text={errors.scope} />
          <p className="text-xs text-slate-500">On attendance and output boards, people with fewer than {setup?.min_days || 10} working days in a period are not ranked; leave never lowers a score. No pay data is used.</p>
        </fieldset>

        <FormError text={formError} testid="lb-form-error" />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
          <button type="submit" className="btn-primary inline-flex items-center gap-1.5" disabled={save.isPending} data-testid="lb-save">
            {save.isPending && <Loader2 size={14} className="animate-spin" />} {board ? 'Save' : 'Add Board'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function BoardView({ id, isHr, setup, onEdit }) {
  const qc = useQueryClient()
  const [period, setPeriod] = useState('')
  const [awardRow, setAwardRow] = useState(null)
  const q = useQuery({
    queryKey: ['leaderboard', id, period],
    queryFn: () => api.get(`/api/leaderboards/${id}`, { params: period ? { period } : {} }).then((r) => r.data),
    placeholderData: (prev) => (prev?.board?.id === id ? prev : undefined),
  })
  const post = useMutation({
    mutationFn: () => api.post(`/api/leaderboards/${id}/post`, null, { params: { period: q.data.period } }).then((r) => r.data),
    onSuccess: () => { toast.success('The top 3 are in the feed'); qc.invalidateQueries({ queryKey: ['leaderboard', id] }) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not post it').toast),
  })
  const power = useMutation({
    mutationFn: (on) => api.put(`/api/leaderboards/${id}`, { is_active: on }).then((r) => r.data),
    onSuccess: (b) => { toast.success(b.is_active ? 'Board switched on' : 'Board switched off'); qc.invalidateQueries({ queryKey: ['leaderboards'] }); qc.invalidateQueries({ queryKey: ['leaderboard', id] }) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the board" testId="lb-error" />
  const d = q.data
  const b = d.board
  const label = (k) => setup?.measures?.find((m) => m.key === k)?.label || k
  const prev = d.periods[d.periods.findIndex((p) => p.key === d.period) + 1]
  return (
    <section className="card p-5 space-y-4" data-testid="lb-board">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-semibold text-slate-900 flex items-center gap-2"><Trophy size={18} className="text-brand-600" aria-hidden="true" /> {b.name}
            {!b.is_active && <span className="rounded bg-slate-100 px-1.5 text-xs text-slate-600">Off</span>}</h2>
          {b.description && <p className="text-sm text-slate-500 [overflow-wrap:anywhere]">{b.description}</p>}
          <p className="text-xs text-slate-500 mt-1">
            {b.measures.map((m) => `${label(m.key)}${m.weight !== 1 ? ` ×${num(m.weight)}` : ''}`).join(' · ')}
            {b.kind === 'teams' ? ` · teams by ${b.team_by}, per head` : ''} · {b.visibility === 'members' ? `everyone in it sees the top ${b.top_n}` : 'managers and HR only'}
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="block">
            <span className="block text-xs font-medium text-slate-600 mb-1">Period</span>
            <select className="input" value={d.period} onChange={(e) => setPeriod(e.target.value)} data-testid="lb-period">
              {d.periods.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
            </select>
          </label>
          {isHr && <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => onEdit(b)} data-testid="lb-edit"><Pencil size={14} /> Edit</button>}
          {isHr && (
            <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => power.mutate(!b.is_active)} disabled={power.isPending} data-testid="lb-power">
              <Power size={14} /> {b.is_active ? 'Switch Off' : 'Switch On'}
            </button>
          )}
        </div>
      </div>

      {!d.full && <MyPlace me={d.me} total={d.total} />}

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
        <p data-testid="lb-count">
          {d.total} ranked{d.left_out ? ` · ${d.left_out} not ranked (fewer than ${setup?.min_days || 10} working days, or no data)` : ''}
          {d.closed ? ' · final' : ' · this period so far'}
        </p>
        {isHr && d.closed && b.kind === 'people' && b.visibility === 'members' && (
          d.post_id ? <Link to={`/feed?post=${d.post_id}`} className="text-brand-700 hover:underline">Posted in the feed</Link> : (
            <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => post.mutate()} disabled={post.isPending || !d.total} data-testid="lb-post-feed">
              {post.isPending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} Post Top 3 to the Feed
            </button>
          )
        )}
      </div>

      {!d.rows.length ? (
        <EmptyState icon={Medal} title="Nobody is ranked yet" text={d.closed ? 'Scores need data in the period: goals, attendance, output, courses and so on.' : `Scores need data in the period; attendance and output boards rank people after ${setup?.min_days || 10} working days.`} compact testid="lb-empty"
          action={!d.closed && prev ? <button type="button" className="btn-secondary" onClick={() => setPeriod(prev.key)} data-testid="lb-prev">See {prev.label}</button> : null} />
      ) : (
        <ol className="divide-y divide-slate-100" data-testid="lb-rows">
          {d.rows.map((r, i) => (
            <li key={r.employee_id ?? r.team ?? `${r.name}-${i}`} className={`py-3 grid gap-2 sm:grid-cols-[3rem_1fr_14rem_auto] items-center ${r.me ? 'bg-brand-50/60 -mx-2 px-2 rounded-lg' : ''}`}
              data-testid={r.me ? 'lb-row-me' : `lb-row-${i}`}>
              <span className={`inline-flex h-8 w-8 items-center justify-center rounded-full text-sm font-semibold ${r.rank <= 3 ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-700'}`}
                aria-label={`Rank ${r.rank}`}>{r.rank}</span>
              <div className="min-w-0">
                <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.name}{r.me && <span className="ms-2 rounded bg-brand-100 px-1.5 text-xs text-brand-700">You</span>}</p>
                <p className="text-xs text-slate-500">{r.people != null ? `${r.people} ${r.people === 1 ? 'person' : 'people'}` : [r.department, r.site].filter(Boolean).join(' · ')}</p>
                <Parts parts={r.parts} />
              </div>
              <ScoreBar score={r.score} />
              <div className="sm:text-end">
                {isHr && b.kind === 'people' && r.employee_id && (
                  <button type="button" className="text-sm text-brand-700 hover:underline inline-flex items-center gap-1 min-h-11 sm:min-h-0" onClick={() => setAwardRow(r)} data-testid={`lb-award-${r.employee_id}`}>
                    <Award size={14} /> Give Award
                  </button>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
      {awardRow && <AwardModal board={b} period={d.period} row={awardRow} onClose={() => setAwardRow(null)} />}
    </section>
  )
}

export default function Leaderboards({ isHr }) {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [form, setForm] = useState(null)       // null, 'new' or a board
  const list = useQuery({ queryKey: ['leaderboards'], queryFn: () => api.get('/api/leaderboards').then((r) => r.data) })
  const setup = useQuery({ queryKey: ['leaderboard-setup'], enabled: !!isHr, staleTime: 600_000,
    queryFn: () => api.get('/api/leaderboards/setup').then((r) => r.data) })
  const starters = useMutation({
    mutationFn: () => api.post('/api/leaderboards/starters').then((r) => r.data),
    onSuccess: (made) => { toast.success(made.length ? `${made.length} starter boards added` : 'The starter boards are already here'); qc.invalidateQueries({ queryKey: ['leaderboards'] }); qc.invalidateQueries({ queryKey: ['leaderboard-setup'] }) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not add them').toast),
  })
  if (list.isLoading) return <LoadingSpinner />
  if (list.isError) return <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the leaderboards" testId="lb-list-error" />
  const boards = list.data
  const asked = Number(params.get('board'))
  const current = boards.find((b) => b.id === asked) || boards.find((b) => b.is_active) || boards[0]
  const pick = (id) => { const n = new URLSearchParams(params); n.set('board', String(id)); setParams(n, { replace: true }) }
  const missing = setup.data?.starters?.some((s) => !s.made)
  const fallback = { measures: [], min_days: 10 }
  return (
    <div className="space-y-4" data-testid="leaderboards">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Leaderboards">
          {boards.map((b) => (
            <button key={b.id} type="button" aria-pressed={current?.id === b.id} onClick={() => pick(b.id)} data-testid={`lb-pick-${b.id}`}
              className={`rounded-full border px-3 py-1.5 text-sm min-h-11 sm:min-h-0 ${current?.id === b.id ? 'border-brand-600 bg-brand-50 text-brand-700 font-medium' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'} ${b.is_active ? '' : 'opacity-60'}`}>
              {b.name}
            </button>
          ))}
        </div>
        {isHr && (
          <div className="flex flex-wrap gap-2">
            {missing && (
              <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => starters.mutate()} disabled={starters.isPending} data-testid="lb-starters">
                {starters.isPending ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} Add Starter Boards
              </button>
            )}
            <button type="button" className="btn-primary inline-flex items-center gap-1.5" onClick={() => setForm('new')} data-testid="lb-new"><Plus size={14} /> New Board</button>
          </div>
        )}
      </div>
      {!boards.length ? (
        <div className="card"><EmptyState icon={Trophy} title="No leaderboards yet"
          text={isHr ? 'Add the starter boards (Production Stars, Goal Achievers, Always On Time, Learning Champions) or a board of your own.' : 'HR has not set up a leaderboard you are on.'} testid="lb-none" /></div>
      ) : current && <BoardView key={current.id} id={current.id} isHr={isHr} setup={setup.data || fallback} onEdit={(b) => setForm(b)} />}
      {form && <BoardForm board={form === 'new' ? null : form} setup={setup.data || fallback} onClose={() => setForm(null)}
        onSaved={(b) => { setForm(null); pick(b.id) }} />}
    </div>
  )
}
