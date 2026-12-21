import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, LayoutGrid, Table2, MessageSquare, ArrowRightLeft, Star, Users } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { confirmDiscard } from '../../services/validate'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { Modal } from '../../components/salaryCommon'
import { fmtWhen, fmtDay } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { STAGES, STAGE_LABEL, MOVE_STAGES, TELL_STAGES, HR_REASON, CHANNELS, ScreeningBadge, StatusBadge, Badge, Empty } from '../../components/hiringCommon'
import { BoardInterviewActions } from './interviewCommon'

/* Move an application to another stage (not "selected": the interview panel does that); optionally tell the candidate. */
export function MoveDialog({ app, onClose }) {
  const qc = useQueryClient()
  const choices = MOVE_STAGES.filter((s) => s !== app.stage)
  const [stage, setStage] = useState(choices[0])
  const [reason, setReason] = useState('')
  const [tell, setTell] = useState(false)
  const [err, setErr] = useState('')
  const canTell = TELL_STAGES.includes(stage)
  const move = useMutation({
    mutationFn: () => api.post(`/api/recruit/applications/${app.id}/move`, { stage, reason: reason.trim() || null, tell: canTell && tell }).then((r) => r.data),
    onSuccess: (out) => {
      qc.invalidateQueries({ queryKey: ['hiring'] })
      toast.success(`${app.name}: ${STAGE_LABEL[out.stage] || out.stage}${out.told ? ', and told' : ''}`)
      onClose()
    },
    onError: (e) => { const x = splitErrors(e, [], 'Could not move the application'); setErr(x.toast); toast.error(x.toast) },
  })
  const close = () => confirmDiscard(!!reason.trim() || tell) && onClose()
  return (
    <Modal title={`Move ${app.name}`} titleId="move-title" onClose={close} testid="move-dialog">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); move.mutate() }}>
        <p className="text-sm text-slate-600">Now: <StatusBadge status={app.stage} /></p>
        <fieldset>
          <legend className="label">Move to</legend>
          <div className="grid grid-cols-2 gap-1">
            {choices.map((s) => (
              <label key={s} className={`flex items-center gap-2 rounded-md border px-2.5 min-h-10 text-sm cursor-pointer ${stage === s ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                <input type="radio" name="move-stage" value={s} checked={stage === s} onChange={() => setStage(s)} data-testid={`move-to-${s}`} /> {STAGE_LABEL[s]}
              </label>
            ))}
          </div>
          <p className="text-xs text-slate-500 mt-1">Selecting someone is done from the interview panel: it makes the joiner's record.</p>
        </fieldset>
        <div>
          <label className="label" htmlFor="move-reason">Reason <span className="font-normal text-slate-400">(kept in the record; not sent)</span></label>
          <textarea id="move-reason" className="input" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} data-testid="move-reason" />
        </div>
        <label className={`flex items-start gap-2 text-sm ${canTell ? '' : 'text-slate-400'}`}>
          <input type="checkbox" className="mt-0.5" checked={canTell && tell} disabled={!canTell} onChange={(e) => setTell(e.target.checked)} data-testid="move-tell" />
          <span>Tell the candidate (WhatsApp / SMS in their language){canTell ? '' : ': there is no message for this stage'}</span>
        </label>
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={move.isPending || !stage} data-testid="move-save">{move.isPending && <Loader2 size={15} className="animate-spin" />} {move.isPending ? 'Moving…' : 'Move'}</button>
        </div>
      </form>
    </Modal>
  )
}

const appLink = (c) => `/hiring/applicants/${c.applicant_id}?application=${c.id}`

function Score({ value }) {
  if (value === null || value === undefined) return <span className="text-xs text-slate-400">no score</span>
  const n = Math.round(value)
  const tone = n >= 70 ? 'text-emerald-700' : n >= 40 ? 'text-amber-700' : 'text-slate-600'
  return <span className={`inline-flex items-center gap-0.5 text-xs font-semibold tabular-nums ${tone}`} title="Match score (0–100)"><Star size={11} aria-hidden="true" />{n}</span>
}

function Card({ c, hr, onMove, vacancyId }) {
  return (
    <li className="rounded-lg border border-slate-200 bg-white p-2.5 space-y-1.5 shadow-sm" data-testid="app-card">
      <div className="flex items-start gap-2">
        <Link to={appLink(c)} className="flex-1 min-w-0 text-sm font-medium text-slate-900 hover:text-brand-700 break-words">{c.name}</Link>
        <Score value={c.score} />
      </div>
      <div className="flex flex-wrap gap-1">
        <ScreeningBadge screening={c.screening} />
        {c.hr_reason && <Badge tone="amber">{HR_REASON[c.hr_reason] || c.hr_reason}</Badge>}
      </div>
      <p className="text-xs text-slate-500 truncate">
        {[CHANNELS[c.source] || c.source, c.city, c.experience_years !== null && c.experience_years !== undefined ? `${c.experience_years} yr` : null].filter(Boolean).join(' · ')}
      </p>
      {c.last_message && (
        <p className="text-xs text-slate-500 flex items-center gap-1 min-w-0" title={c.last_message.body}>
          <MessageSquare size={11} className="shrink-0" aria-hidden="true" />
          <span className="truncate">{fmtWhen(c.last_message.at)} · {c.last_message.body}</span>
        </p>
      )}
      {hr && (
        <button type="button" className="w-full inline-flex items-center justify-center gap-1 rounded-md border border-slate-200 text-xs text-slate-600 hover:bg-slate-50 min-h-8"
          onClick={() => onMove(c)} aria-label={`Move ${c.name}`} data-testid="app-card-move">
          <ArrowRightLeft size={12} aria-hidden="true" /> Move…
        </button>
      )}
      {hr && <div className="grid grid-cols-2 gap-1"><BoardInterviewActions c={c} vacancyId={vacancyId} /></div>}
    </li>
  )
}

export default function PipelineBoard({ vacancyId, hr }) {
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'table' ? 'table' : 'board'
  const [moving, setMoving] = useState(null)
  const q = useQuery({
    queryKey: ['hiring', 'pipeline', vacancyId],
    queryFn: () => api.get(`/api/recruit/vacancies/${vacancyId}/pipeline`).then((r) => r.data),
  })
  const setView = (x) => { const p = new URLSearchParams(params); if (x === 'table') p.set('view', 'table'); else p.delete('view'); setParams(p, { replace: true }) }
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const { stages, counts } = q.data
  const all = STAGES.flatMap((s) => stages[s] || [])
  const btn = (x) => `inline-flex items-center gap-1.5 px-3 min-h-9 text-sm ${view === x ? 'bg-brand-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}`
  return (
    <section className="space-y-3" aria-labelledby="pipeline-h">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="pipeline-h" className="text-sm font-semibold text-slate-900 me-auto">Pipeline <span className="font-normal text-slate-500">({all.length})</span></h3>
        <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden" role="group" aria-label="View">
          <button type="button" className={btn('board')} aria-pressed={view === 'board'} onClick={() => setView('board')} data-testid="pipeline-view-board"><LayoutGrid size={14} /> Board</button>
          <button type="button" className={btn('table')} aria-pressed={view === 'table'} onClick={() => setView('table')} data-testid="pipeline-view-table"><Table2 size={14} /> Table</button>
        </div>
      </div>
      {view === 'board' ? (
        <div className="overflow-x-auto scroll-thin pb-2" data-testid="pipeline-board" tabIndex={0} role="region" aria-labelledby="pipeline-h">
          <div className="flex gap-3 min-w-max items-start">
            {STAGES.map((s) => (
              <section key={s} className="w-60 shrink-0 rounded-xl bg-slate-100/70 p-2" data-testid={`pipeline-col-${s}`} aria-label={`${STAGE_LABEL[s]}: ${counts[s] || 0}`}>
                <h4 className="flex items-center justify-between px-1 pb-2 text-xs font-semibold uppercase tracking-wide text-slate-600">
                  {STAGE_LABEL[s]} <span className="rounded-full bg-white px-2 py-0.5 tabular-nums text-slate-700">{counts[s] || 0}</span>
                </h4>
                <ul className="relative space-y-2 max-h-[65vh] overflow-y-auto scroll-thin">
                  {(stages[s] || []).map((c) => <Card key={c.id} c={c} hr={hr} onMove={setMoving} vacancyId={vacancyId} />)}
                  {!(stages[s] || []).length && <li className="text-xs text-slate-400 px-1 py-3 text-center">None</li>}
                </ul>
              </section>
            ))}
          </div>
        </div>
      ) : all.length === 0 ? (
        <Empty icon={Users} title="No Applications Yet" text="Applications from the careers page, Meera, job portals and HR show here." />
      ) : (
        <div className="card overflow-x-auto" data-testid="pipeline-table">
          <table className="w-full text-sm min-w-[900px]">
            <thead className="table-head"><tr>
              {['Applicant', 'Stage', 'Score', 'Screening', 'Source', 'Applied', 'Last Message', ''].map((h, i) => <th key={i} scope="col" className="px-3 py-2.5 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {all.map((c) => (
                <tr key={c.id} data-testid="app-card">
                  <td className="px-3 py-2 max-w-[16rem]"><Link to={appLink(c)} className="font-medium text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]">{c.name}</Link>
                    {c.city && <div className="text-xs text-slate-500">{c.city}</div>}</td>
                  <td className="px-3 py-2"><StatusBadge status={c.stage} /></td>
                  <td className="px-3 py-2"><Score value={c.score} /></td>
                  <td className="px-3 py-2"><div className="flex flex-wrap gap-1"><ScreeningBadge screening={c.screening} />
                    {c.hr_reason && <Badge tone="amber">{HR_REASON[c.hr_reason] || c.hr_reason}</Badge>}</div></td>
                  <td className="px-3 py-2 text-slate-600">{CHANNELS[c.source] || c.source || '—'}</td>
                  <td className="px-3 py-2 text-slate-600 whitespace-nowrap">{fmtDay(c.applied_at)}</td>
                  <td className="px-3 py-2 text-xs text-slate-500 max-w-[16rem] truncate" title={c.last_message?.body || ''}>{c.last_message ? `${fmtWhen(c.last_message.at)} · ${c.last_message.body}` : '—'}</td>
                  <td className="px-3 py-2 text-end">{hr && <span className="inline-flex flex-wrap justify-end gap-1"><button type="button" className="btn-secondary text-xs py-1" onClick={() => setMoving(c)} aria-label={`Move ${c.name}`}>Move…</button><BoardInterviewActions c={c} vacancyId={vacancyId} /></span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {moving && <MoveDialog app={moving} onClose={() => setMoving(null)} />}
    </section>
  )
}
