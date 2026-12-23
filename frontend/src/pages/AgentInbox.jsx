import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Check, CheckCircle2, Clock, Inbox, Loader2, Play, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadError from '../components/LoadError'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'

/* 47 B: the AI agents (HR). Each agent looks at the data and leaves items here; a person decides.
   Level 0 suggests, 1 waits for Approve, 2 acts and reports (only for actions that allow it). */

const when = (t) => (t ? new Date(t).toLocaleString() : '—')
const pill = 'px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap'
const STATUS = {
  suggested: ['Suggestion', 'bg-slate-100 text-slate-700'], pending_approval: ['Waiting for You', 'bg-amber-100 text-amber-800'],
  approving: ['Working…', 'bg-slate-100 text-slate-700'], done: ['Done', 'bg-emerald-100 text-emerald-800'],
  dismissed: ['Dismissed', 'bg-slate-100 text-slate-500'], failed: ['Failed', 'bg-red-100 text-red-800'], expired: ['Expired', 'bg-slate-100 text-slate-500'],
}
const RUN = { running: 'bg-slate-100 text-slate-700', done: 'bg-emerald-100 text-emerald-800', failed: 'bg-red-100 text-red-800' }
const LEVELS = [[0, 'Suggest Only'], [1, 'Ask Me to Approve'], [2, 'Act and Report']]
const HOURS = Array.from({ length: 24 }, (_, h) => h)

function AgentCard({ a }) {
  const qc = useQueryClient()
  const refresh = () => { qc.invalidateQueries({ queryKey: ['agents'] }); qc.invalidateQueries({ queryKey: ['agent-items'] }); qc.invalidateQueries({ queryKey: ['agent-runs'] }) }
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/agents/${a.key}`, body),
    onSuccess: () => { refresh(); toast.success('Saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const run = useMutation({
    mutationFn: () => api.post(`/api/agents/${a.key}/run`).then((r) => r.data),
    onSuccess: (r) => { refresh(); r.status === 'failed' ? toast.error(r.error || 'The run failed') : toast.success(`${a.name}: ${r.summary || 'done'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not run it')),
  })
  const last = a.last_run
  return (
    <div className="card p-4 space-y-3" data-testid={`agent-${a.key}`}>
      <div className="flex flex-wrap items-start gap-2">
        <Bot size={18} className="text-brand-600 mt-0.5" aria-hidden="true" />
        <div className="flex-1 min-w-0">
          <h2 className="font-semibold text-slate-900">{a.name}</h2>
          <p className="text-sm text-slate-500">{a.description}</p>
        </div>
        <label className="inline-flex items-center gap-2 text-sm min-h-11">
          <input type="checkbox" checked={a.enabled} disabled={save.isPending} onChange={(e) => save.mutate({ enabled: e.target.checked })} data-testid={`agent-enabled-${a.key}`} />
          {a.enabled ? 'On' : 'Off'}
        </label>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor={`level-${a.key}`}>What It May Do</label>
          <select id={`level-${a.key}`} className="input" value={a.level} disabled={save.isPending} data-testid={`agent-level-${a.key}`}
            onChange={(e) => save.mutate({ level: Number(e.target.value) })}>
            {LEVELS.filter(([l]) => l <= a.max_level).map(([l, label]) => <option key={l} value={l}>{label}</option>)}
          </select>
        </div>
        {a.hour != null && (
          <div>
            <label className="label" htmlFor={`hour-${a.key}`}>Runs At</label>
            <select id={`hour-${a.key}`} className="input" value={a.hour} disabled={save.isPending} data-testid={`agent-hour-${a.key}`}
              aria-describedby={`schedule-${a.key}`} onChange={(e) => save.mutate({ hour: Number(e.target.value) })}>
              {HOURS.map((h) => <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>)}
            </select>
          </div>
        )}
        <button type="button" className="btn-secondary min-h-11" disabled={run.isPending} onClick={() => run.mutate()} data-testid={`agent-run-${a.key}`}>
          {run.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Play size={15} aria-hidden="true" />} {run.isPending ? 'Running…' : 'Run Now'}
        </button>
        <p id={`schedule-${a.key}`} className="text-xs text-slate-500 flex-1 min-w-[12rem]">
          <Clock size={12} className="inline -mt-0.5 me-1" aria-hidden="true" />{a.schedule}
          {last ? <> · Last run {when(last.started_at)} <span className={`${pill} ${RUN[last.status] || ''}`}>{last.status}</span> {last.summary || last.error || ''}</> : ' · Has not run yet'}
        </p>
      </div>
    </div>
  )
}

function ItemCard({ it }) {
  const qc = useQueryClient()
  const done = () => { qc.invalidateQueries({ queryKey: ['agent-items'] }); qc.invalidateQueries({ queryKey: ['agents'] }) }
  const approve = useMutation({
    mutationFn: () => api.post(`/api/agents/items/${it.id}/approve`).then((r) => r.data),
    onSuccess: (r) => { done(); r.status === 'failed' ? toast.error(r.result || 'It did not work') : toast.success(r.result || 'Done') },
    onError: (e) => { done(); toast.error(errorText(e, 'Could not approve')) },
  })
  const dismiss = useMutation({
    mutationFn: () => api.post(`/api/agents/items/${it.id}/dismiss`),
    onSuccess: done, onError: (e) => { done(); toast.error(errorText(e, 'Could not dismiss')) },
  })
  const [label, cls] = STATUS[it.status] || [it.status, 'bg-slate-100 text-slate-700']
  const busy = approve.isPending || dismiss.isPending
  return (
    <li className="p-4 space-y-2" data-testid={`agent-item-${it.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`${pill} ${cls}`}>{label}</span>
        <p className="font-medium text-slate-900 flex-1 min-w-0 [overflow-wrap:anywhere]">{it.title}</p>
        <span className="text-xs text-slate-500">{it.agent_name} · {when(it.created_at)}</span>
      </div>
      {it.detail && <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{it.detail}</p>}
      {it.evidence?.length > 0 && (
        <dl className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500">
          {it.evidence.map((e, i) => <div key={i}><dt className="inline">{e.label}: </dt><dd className="inline font-medium text-slate-700 [overflow-wrap:anywhere]">{e.value}</dd></div>)}
        </dl>
      )}
      {it.result && <p className="text-sm text-slate-700" data-testid={`agent-result-${it.id}`}>{it.result}</p>}
      {(it.status === 'pending_approval' || it.status === 'suggested') && (
        <div className="flex flex-wrap gap-2 pt-1">
          {it.status === 'pending_approval' && (
            <button type="button" className="btn-primary min-h-11" disabled={busy} onClick={() => approve.mutate()} data-testid={`agent-approve-${it.id}`}>
              {approve.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Approve: {it.action_label || 'Do It'}
            </button>
          )}
          <button type="button" className="btn-secondary min-h-11" disabled={busy} onClick={() => dismiss.mutate()} data-testid={`agent-dismiss-${it.id}`}>
            {dismiss.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <X size={15} aria-hidden="true" />} {it.status === 'suggested' ? 'Mark Seen' : 'Dismiss'}
          </button>
        </div>
      )}
    </li>
  )
}

function Items({ state, agent }) {
  const q = useQuery({ queryKey: ['agent-items', state, agent], queryFn: () => api.get('/api/agents/items', { params: { state, agent: agent || undefined } }).then((r) => r.data) })
  if (q.isLoading) return <div className="p-4"><LoadingSpinner size="sm" /></div>
  if (q.isError) return <div className="p-4"><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the Agent Inbox" compact /></div>
  if (!q.data.length) {
    return <EmptyState compact icon={state === 'open' ? CheckCircle2 : Inbox} testid="agent-empty"
      title={state === 'open' ? 'Nothing Waiting' : 'No Items Yet'} text={state === 'open' ? 'When an agent finds something for you, it shows here.' : 'Everything the agents have left will be listed here.'} />
  }
  return <ul className="divide-y divide-slate-100" data-testid="agent-items">{q.data.map((it) => <ItemCard key={it.id} it={it} />)}</ul>
}

function Activity() {
  const q = useQuery({ queryKey: ['agent-runs'], queryFn: () => api.get('/api/agents/runs', { params: { limit: 50 } }).then((r) => r.data) })
  if (q.isLoading) return <div className="p-4"><LoadingSpinner size="sm" /></div>
  if (q.isError) return <div className="p-4"><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the activity" compact /></div>
  if (!q.data.length) return <EmptyState compact icon={Clock} title="No Runs Yet" text="Runs show here, with how each one ended." />
  return (
    <ul className="divide-y divide-slate-100" data-testid="agent-runs">
      {q.data.map((r) => (
        <li key={r.id} className="px-4 py-2 flex flex-wrap items-center gap-2 text-sm">
          <span className={`${pill} ${RUN[r.status] || ''}`}>{r.status}</span>
          <span className="font-medium">{r.agent.replace(/_/g, ' ')}</span>
          <span className="text-xs text-slate-500">{r.trigger}</span>
          <span className="flex-1 min-w-0 text-slate-600 [overflow-wrap:anywhere]">{r.summary || ''} {r.error && <span className="text-red-700">{r.error}</span>}</span>
          <span className="text-xs text-slate-500">{when(r.started_at)}</span>
        </li>
      ))}
    </ul>
  )
}

export default function AgentInbox() {
  const [tab, setTab] = useState('open')
  const [agent, setAgent] = useState('')
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get('/api/agents').then((r) => r.data) })
  const waiting = (agents.data || []).reduce((n, a) => n + a.waiting, 0)
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">AI Agents</h1>
        <p className="text-sm text-slate-500">Agents look at your data and leave suggestions here. Nothing changes until you approve it, unless you let an agent act on its own.</p>
      </div>
      {agents.isLoading && <LoadingSpinner />}
      {agents.isError && <LoadError error={agents.error} onRetry={agents.refetch} retrying={agents.isFetching} fallback="Could not load the agents" />}
      <div className="grid gap-4 lg:grid-cols-2">{(agents.data || []).map((a) => <AgentCard key={a.key} a={a} />)}</div>
      <div className="card">
        <Tabs label="Agent Inbox" value={tab} onChange={setTab} className="px-2"
          tabs={[['open', `Inbox${waiting ? ` (${waiting})` : ''}`], ['all', 'All Items'], ['runs', 'Activity']]
            .map(([id, label]) => ({ id, label, testid: `agent-tab-${id}` }))} />
        {tab !== 'runs' && (agents.data || []).length > 1 && (
          <div className="px-4 pt-3 flex flex-wrap items-center gap-2">
            <label className="text-sm text-slate-600" htmlFor="agent-filter">Show</label>
            <select id="agent-filter" className="input w-auto min-w-[12rem]" value={agent} onChange={(e) => setAgent(e.target.value)} data-testid="agent-filter">
              <option value="">All Agents</option>
              {agents.data.map((a) => <option key={a.key} value={a.key}>{a.name}</option>)}
            </select>
          </div>
        )}
        {tab === 'runs' ? <Activity /> : <Items state={tab} agent={agent} />}
      </div>
    </div>
  )
}
