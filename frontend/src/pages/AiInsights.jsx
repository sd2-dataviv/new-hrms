import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import { Activity, Bot, ClipboardCheck, Loader2, Lock, ThumbsDown, ThumbsUp, Trash2, Wrench, X, MessageSquare, Plug } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadError from '../components/LoadError'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'

/* AI-4: how the AI Assistant is doing (HR). Each question's steps; a 👎 can become a check for the evaluation. */

const sec = (ms) => `${((ms || 0) / 1000).toFixed(1)} s`
const when = (t) => (t ? new Date(t.endsWith?.('Z') ? t : `${t}Z`).toLocaleString() : '—')
const OUTCOME = { answered: 'bg-emerald-100 text-emerald-800', approval: 'bg-amber-100 text-amber-800', error: 'bg-red-100 text-red-800',
  timeout: 'bg-red-100 text-red-800', cancelled: 'bg-slate-100 text-slate-600', refused: 'bg-amber-100 text-amber-800' }
const pill = 'px-2 py-0.5 rounded-full text-xs'

function Stat({ label, value, hint, testid }) {
  return (
    <div className="card p-4" data-testid={testid}>
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-2xl font-semibold text-slate-900 tabular-nums">{value}</p>
      {hint && <p className="text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

function TraceView({ id, onClose }) {
  const qc = useQueryClient()
  const [words, setWords] = useState('')
  const q = useQuery({ queryKey: ['ai-trace', id], queryFn: () => api.get(`/api/ai/traces/${id}`).then((r) => r.data) })
  const make = useMutation({
    mutationFn: () => api.post(`/api/ai/traces/${id}/eval-case`, { must_include: words.split(',').map((w) => w.trim()).filter(Boolean) }),
    onSuccess: () => { toast.success('Added to the checks'); qc.invalidateQueries({ queryKey: ['ai-trace', id] }); qc.invalidateQueries({ queryKey: ['ai-eval-cases'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not add it')),
  })
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  const t = q.data
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" role="dialog" aria-modal="true" aria-label="Trace" onClick={onClose}>
      <div className="h-full w-full max-w-2xl overflow-y-auto bg-white p-5 space-y-4 shadow-xl" onClick={(e) => e.stopPropagation()} data-testid="ai-trace">
        <div className="flex items-start gap-2">
          <h2 className="font-semibold text-slate-900 flex-1">Question</h2>
          <button type="button" className="btn-secondary !py-1" onClick={onClose} aria-label="Close"><X size={15} aria-hidden="true" /></button>
        </div>
        {q.isLoading && <LoadingSpinner size="sm" />}
        {q.isError && <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load this trace" />}
        {t && (
          <>
            <p className="text-sm text-slate-500 [overflow-wrap:anywhere]">{t.employee.name || '—'} · {when(t.started_at)} · {sec(t.ms)} · {t.model || 'no model'}
              {' '}· tokens {t.input_tokens} in / {t.output_tokens} out <span className={`${pill} ${OUTCOME[t.outcome] || ''}`}>{t.outcome}</span></p>
            <p className="rounded bg-slate-50 p-3 text-sm whitespace-pre-wrap break-words" dir="auto" data-testid="ai-trace-question">{t.question}</p>
            {t.answer && <p className="rounded border border-slate-200 p-3 text-sm whitespace-pre-wrap break-words" dir="auto" data-testid="ai-trace-answer">{t.answer}</p>}
            {t.error && <p className="text-sm text-red-700">{t.error}</p>}
            {t.rating && <p className="text-sm flex items-center gap-1.5">{t.rating > 0 ? <ThumbsUp size={14} /> : <ThumbsDown size={14} className="text-red-600" />} {t.rating_note || ''}</p>}
            {Object.keys(t.routing || {}).length > 0 && (
              <p className="text-xs text-slate-500">Best matches: {Object.entries(t.routing).map(([k, v]) => `${k} ${v}`).join(' · ')}</p>
            )}
            <ol className="space-y-2" data-testid="ai-trace-steps">
              {t.steps.map((s, i) => (
                <li key={i} className={`rounded border p-2 text-sm ${s.ok ? 'border-slate-200' : 'border-red-200 bg-red-50'}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="tabular-nums text-xs text-slate-500 w-14">+{sec(s.at)}</span>
                    {s.kind === 'model' ? <Bot size={14} aria-hidden="true" /> : <Wrench size={14} aria-hidden="true" />}
                    <span className="font-medium min-w-0 [overflow-wrap:anywhere]">{s.kind === 'model' ? `model${s.calls?.length ? ` → ${s.calls.join(', ')}` : ''}` : `${s.kind === 'approval' ? 'Approve card: ' : ''}${s.name}`}</span>
                    <span className="text-xs text-slate-500">{sec(s.ms)}</span>
                    {s.kind === 'model' && s['gen_ai.usage.input_tokens'] != null && <span className="text-xs text-slate-500">{s['gen_ai.usage.input_tokens']} / {s['gen_ai.usage.output_tokens']} tokens</span>}
                  </div>
                  {s.args && Object.keys(s.args).length > 0 && <code className="block mt-1 text-xs break-all text-slate-600">{JSON.stringify(s.args)}</code>}
                  {(s.error || s.message) && <p className="mt-1 text-xs text-red-700">{s.error || s.message}</p>}
                </li>
              ))}
            </ol>
            {t.kind === 'ask' && (t.eval_case ? (
              <p className="text-sm text-emerald-700 flex items-center gap-1.5" data-testid="ai-trace-is-check"><ClipboardCheck size={15} /> In the checks (#{t.eval_case})</p>
            ) : (
              <form className="card p-3 space-y-2" noValidate onSubmit={(e) => { e.preventDefault(); make.mutate() }}>
                <p className="text-sm font-medium text-slate-900">Check the Assistant on This Question</p>
                <p className="text-xs text-slate-500">Every evaluation run asks it again and wants the same tools{words ? ' and these words' : ''}.</p>
                <input className="input text-sm" value={words} onChange={(e) => setWords(e.target.value)} placeholder="Words the answer must have, comma-separated (optional)"
                  aria-label="Words the answer must have" data-testid="ai-trace-words" />
                <button type="submit" className="btn-primary" disabled={make.isPending} data-testid="ai-trace-make-check">{make.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ClipboardCheck size={15} aria-hidden="true" />} {make.isPending ? 'Adding…' : 'Add to the Checks'}</button>
              </form>
            ))}
          </>
        )}
      </div>
    </div>
  )
}

function Checks() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['ai-eval-cases'], queryFn: () => api.get('/api/ai/eval-cases').then((r) => r.data) })
  const drop = useMutation({ mutationFn: (id) => api.delete(`/api/ai/eval-cases/${id}`), onSuccess: () => qc.invalidateQueries({ queryKey: ['ai-eval-cases'] }),
    onError: (e) => toast.error(errorText(e, 'Could not remove the check')) })
  if (!q.data?.length) return null
  return (
    <div className="card p-4 space-y-2" data-testid="ai-checks">
      <h2 className="font-medium text-slate-900">Checks Added by HR ({q.data.length})</h2>
      <p className="text-xs text-slate-500">Run with the built-in ones: <code>python -m app.ai.eval_answers</code> on the test stack.</p>
      <ul className="divide-y divide-slate-100">
        {q.data.map((c) => (
          <li key={c.id} className="py-2 flex flex-wrap items-center gap-2 text-sm">
            <span className="break-words min-w-0 flex-1" dir="auto">{c.question}</span>
            <span className="text-xs text-slate-500 min-w-0 [overflow-wrap:anywhere]">{c.expect_tools.join(', ') || 'any tool'}{c.must_include.length ? ` · says ${c.must_include.join(', ')}` : ''}</span>
            <button type="button" className="btn-secondary !py-1" aria-label="Remove this check" disabled={drop.isPending} onClick={() => drop.mutate(c.id)}><Trash2 size={14} aria-hidden="true" /></button>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function AiInsights() {
  const [days, setDays] = useState(7)
  const [only, setOnly] = useState('')
  const [open, setOpen] = useState(null)
  const s = useQuery({ queryKey: ['ai-insights', days], queryFn: () => api.get(`/api/ai/insights?days=${days}`).then((r) => r.data) })
  const list = useQuery({ queryKey: ['ai-traces', days, only], queryFn: () => api.get(`/api/ai/traces?days=${days}${only ? `&only=${only}` : ''}`).then((r) => r.data),
    enabled: s.error?.response?.status !== 403 })
  if (s.isLoading) return <LoadingSpinner />
  // 60 A: only HR with AI Insights access (full HR, or a role with its switch)
  if (s.error?.response?.status === 403) {
    return (
      <div className="card" data-testid="ai-insights-denied">
        <EmptyState icon={Lock} title="No Access to AI Insights" text={errorText(s.error, 'Only HR with AI Insights access can see this. Ask your HR Head.')} />
      </div>
    )
  }
  if (s.isError) return <LoadError error={s.error} onRetry={s.refetch} retrying={s.isFetching} fallback="Could not load AI Insights" testId="ai-insights-error" />
  const d = s.data
  const asked = d.questions || 0
  const appr = d.approvals || {}
  return (
    <div className="space-y-5" data-testid="ai-insights">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-0">
          <h1 className="page-title flex items-center gap-2"><Activity size={22} className="text-brand-600" aria-hidden="true" /> AI Insights</h1>
          <p className="text-sm text-slate-500 mt-0.5">How the AI Assistant answers: time, errors, tools, approvals and people's 👍 / 👎. Questions are kept 30 days (AI_TRACE_DAYS); only HR sees them.</p>
        </div>
        <label className="text-sm flex items-center gap-2">Last
          <select className="input !w-auto" value={days} onChange={(e) => setDays(Number(e.target.value))} data-testid="ai-days">
            {[1, 7, 30].map((n) => <option key={n} value={n}>{n === 1 ? '24 hours' : `${n} days`}</option>)}
          </select>
        </label>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <Stat label="Questions" value={asked} hint={`${d.people} people`} testid="ai-stat-questions" />
        <Stat label="Typical Answer" value={sec(d.p50_ms)} hint={`95% within ${sec(d.p95_ms)}`} testid="ai-stat-time" />
        <Stat label="Turns Errored / Timed Out" value={`${Math.round((d.error_rate || 0) * 100)}%`} hint={`${(d.outcomes.error || 0) + (d.outcomes.timeout || 0)} of ${asked}`} testid="ai-stat-errors" />
        <Stat label="Tool Calls Failed" value={`${Math.round((d.tool_error_rate || 0) * 100)}%`}
          hint={`${d.tool_failed || 0} of ${d.tool_calls || 0} · in ${d.turns_with_tool_error || 0} turns`} testid="ai-stat-tool-errors" />
        <Stat label="Changes Proposed" value={(appr.approved || 0) + (appr.declined || 0) + (appr.pending || 0) + (appr.expired || 0)}
          hint={`${appr.approved || 0} approved · ${appr.declined || 0} declined`} testid="ai-stat-approvals" />
        <Stat label="Feedback" value={`👍 ${d.feedback.up} · 👎 ${d.feedback.down}`} hint={`${d.tokens.input + d.tokens.output} tokens`} testid="ai-stat-feedback" />
      </div>
      {d.per_day.length > 0 && (
        <div className="card p-4">
          <h2 className="font-medium text-slate-900 mb-2">Questions a Day</h2>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={d.per_day}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="day" tick={{ fontSize: 11 }} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="answered" stackId="a" fill="#10b981" name="answered" />
              <Bar dataKey="approval" stackId="a" fill="#f59e0b" name="approval card" />
              <Bar dataKey="error" stackId="a" fill="#ef4444" name="error" />
              <Bar dataKey="timeout" stackId="a" fill="#b91c1c" name="timeout" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
      <div className="grid lg:grid-cols-2 gap-4">
        <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="AI Tools Used">
          <table className="min-w-full w-full text-sm" data-testid="ai-tools-table">
            <thead className="table-head"><tr>{['Tool', 'Calls', 'Failed', 'Typical'].map((h) => <th key={h} className="px-4 py-2 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {d.tools.length === 0 && <tr><td colSpan={4}><EmptyState compact icon={Wrench} title="No Tool Was Used" text="Tools the assistant calls show here." /></td></tr>}
              {d.tools.map((t) => <tr key={t.name}><td className="px-4 py-2 max-w-[14rem] truncate" title={t.name}>{t.name}</td><td className="px-4 py-2 tabular-nums">{t.calls}</td><td className="px-4 py-2 tabular-nums">{t.failed}</td><td className="px-4 py-2">{sec(t.p50_ms)}</td></tr>)}
            </tbody>
          </table>
        </div>
        <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Outside Apps">
          <table className="min-w-full w-full text-sm" data-testid="ai-apps-table">
            <thead className="table-head"><tr>{['Outside App', 'Calls', 'Refused', 'People'].map((h) => <th key={h} className="px-4 py-2 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {d.apps.length === 0 && <tr><td colSpan={4}><EmptyState compact icon={Plug} title="No Outside AI App Yet" text="No outside AI app used the HRMS in this period." /></td></tr>}
              {d.apps.map((a) => <tr key={a.client_id}><td className="px-4 py-2 max-w-[14rem] truncate" title={a.name}>{a.name}</td><td className="px-4 py-2 tabular-nums">{a.calls}</td><td className="px-4 py-2 tabular-nums">{a.refused}</td><td className="px-4 py-2 tabular-nums">{a.people}</td></tr>)}
            </tbody>
          </table>
        </div>
      </div>
      <div className="card">
        <Tabs label="Filter the Questions" className="px-2" value={only} onChange={setOnly}
          tabs={[['', 'All Questions'], ['down', '👎', 'Thumbs Down'], ['problems', 'Errors and Timeouts'], ['apps', 'Outside Apps']].map(([k, label, title]) => ({ id: k, label, title, testid: `ai-filter-${k || 'all'}` }))} />
        <ul className="divide-y divide-slate-100" data-testid="ai-traces">
          {list.isLoading && <li className="p-4"><LoadingSpinner size="sm" /></li>}
          {list.isError && <li className="p-4"><LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the questions" compact /></li>}
          {list.data?.length === 0 && <li><EmptyState compact icon={MessageSquare} title="Nothing Here" text={only ? 'No questions match this filter in this period.' : 'Questions people ask the AI Assistant show here.'} /></li>}
          {(list.data || []).map((r) => (
            <li key={r.id}>
              <button type="button" className="w-full text-start px-4 py-2 hover:bg-slate-50 flex flex-wrap items-center gap-2 text-sm min-h-11" onClick={() => setOpen(r.id)} data-testid={`ai-trace-${r.id}`}>
                <span className={`${pill} ${OUTCOME[r.outcome] || ''}`}>{r.outcome}</span>
                <span className="flex-1 min-w-0 truncate" dir="auto">{r.question || '—'}</span>
                {r.rating === -1 && <ThumbsDown size={14} className="text-red-600" aria-label="thumbs down" />}
                {r.rating === 1 && <ThumbsUp size={14} className="text-emerald-600" aria-label="thumbs up" />}
                <span className="text-xs text-slate-500 min-w-0 [overflow-wrap:anywhere]">{r.employee.name || ''} · {sec(r.ms)} · {when(r.started_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <Checks />
      {open && <TraceView id={open} onClose={() => setOpen(null)} />}
    </div>
  )
}
