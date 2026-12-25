/* Roadmap 29 E: an application's interviews, the panel's scores side by side, and the decision (applicant page). */
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarPlus, Send, UserCheck, UserX, ExternalLink, ClipboardCheck, CheckCircle2, CalendarClock, XCircle, Loader2, Copy, Signature, Medal, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { Badge, RANK_LABEL } from '../../components/hiringCommon'
import { IvStatusBadge, RecBadge, RECS, ModeText, CLOSED_STAGES, ScheduleDialog, RescheduleDialog, StatusDialog, SelectDialog, RejectDialog, PanelStatus, sheetText, useAppInterviews, nameList } from './interviewCommon'

const small = 'inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 min-h-8 text-xs text-slate-700 hover:bg-slate-50'
const tap = small.replace('min-h-8', 'min-h-11 sm:min-h-8')

// every round's scorecards and joint sheets, the ranked choice (HR, the hiring manager)
function usePanel(appId) {
  return useQuery({
    queryKey: ['hiring', 'panel', appId],
    queryFn: () => api.get(`/api/recruit/interviews/applications/${appId}/panel`).then((r) => r.data),
    retry: false,
  })
}

/* §70 (REC-09): the 2nd / 3rd choice, offered the job when the 1st declines or lets the offer lapse */
function RankedChoice({ appId, panel }) {
  const qc = useQueryClient()
  const a = panel.application
  const rank = a.reserve_rank
  const set = useMutation({
    mutationFn: (r) => api.post(`/api/recruit/interviews/applications/${appId}/reserve`, { rank: r }).then((x) => x.data),
    onSuccess: (data, r) => { qc.setQueryData(['hiring', 'panel', appId], data); qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(r ? `Marked as the ${RANK_LABEL[r].toLowerCase()}` : 'Choice cleared') },
    onError: (e) => toast.error(errorText(e, 'Could not mark the choice')),
  })
  const busy = (r) => set.isPending && set.variables === r
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 space-y-2" data-testid="ranked-choice">
      <div className="flex flex-wrap items-center gap-2">
        <Medal size={15} className="text-brand-600" aria-hidden="true" />
        <span className="text-sm font-medium text-slate-800 me-auto">Ranked Choice: {rank ? <Badge tone="brand" testid="ranked-choice-now">{RANK_LABEL[rank]}</Badge> : <span className="font-normal text-slate-500">none</span>}</span>
        {rank !== 2 && <button type="button" className={tap} onClick={() => set.mutate(2)} disabled={set.isPending} data-testid="reserve-2">{busy(2) && <Loader2 size={12} className="animate-spin" aria-hidden="true" />} Mark as 2nd Choice</button>}
        {rank !== 3 && <button type="button" className={tap} onClick={() => set.mutate(3)} disabled={set.isPending} data-testid="reserve-3">{busy(3) && <Loader2 size={12} className="animate-spin" aria-hidden="true" />} Mark as 3rd Choice</button>}
        {rank && <button type="button" className={tap} onClick={() => set.mutate(null)} disabled={set.isPending} data-testid="reserve-clear">{busy(null) && <Loader2 size={12} className="animate-spin" aria-hidden="true" />} Clear Choice</button>}
      </div>
      <p className="text-xs text-slate-500">If the selected person declines the offer or lets it lapse, HR can offer the job to the 2nd choice, then the 3rd, with the same terms.</p>
      {!a.has_phone && (
        <p className="text-xs text-amber-800 flex items-start gap-1" data-testid="ranked-choice-no-phone"><AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> Add a phone number first (in their details): a joiner needs one to get the offer.</p>
      )}
    </div>
  )
}

function PanelMatrix({ appId }) {
  const q = usePanel(appId)
  if (q.isLoading) return null
  if (q.isError) return q.error?.response?.status === 403 ? null : <LoadError error={q.error} onRetry={q.refetch} compact />
  const p = q.data
  if (!p.columns.length) {
    return p.rounds.some((r) => !r.sheet) ? <p className="text-sm text-slate-500" data-testid="panel-empty">No scorecards yet.</p> : null
  }
  const recs = Object.entries(p.recommendations || {}).filter(([, n]) => n)
  const when = Object.fromEntries(p.rounds.map((r) => [r.interview_id, r.label]))
  return (
    <div className="space-y-2" data-testid="interview-panel">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold text-slate-700">Panel</span>
        {p.overall_average !== null && <Badge tone="brand" testid="panel-overall">Overall average {p.overall_average}/5</Badge>}
        {recs.map(([k, n]) => <Badge key={k} tone={RECS[k]?.[1]}>{RECS[k]?.[0] || k}: {n}</Badge>)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full min-w-full text-sm" data-testid="panel-table">
          <caption className="sr-only">Scores by criterion, one column for each interviewer's scorecard</caption>
          <thead className="table-head"><tr>
            <th scope="col" className="px-3 py-2 text-start font-medium">Criterion</th>
            {p.columns.map((c) => (
              <th key={c.key} scope="col" className="px-3 py-2 text-center font-medium">
                <span className="block text-xs text-slate-500 font-normal">{c.round_name}{when[c.interview_id] ? ` · ${when[c.interview_id]}` : ''}</span>{c.interviewer || '—'}{!c.submitted && <span className="block text-[11px] text-amber-700 font-normal">draft</span>}
              </th>
            ))}
            <th scope="col" className="px-3 py-2 text-center font-medium">Average</th>
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {p.matrix.map((m) => (
              <tr key={m.criterion}>
                <th scope="row" className="px-3 py-1.5 text-start font-normal text-slate-700">{m.criterion}</th>
                {p.columns.map((c) => <td key={c.key} className="px-3 py-1.5 text-center tabular-nums">{m.scores[c.key] ?? <span className="text-slate-400">—</span>}</td>)}
                <td className="px-3 py-1.5 text-center tabular-nums font-semibold">{m.average ?? '—'}</td>
              </tr>
            ))}
            <tr className="bg-slate-50">
              <th scope="row" className="px-3 py-1.5 text-start font-medium">Overall</th>
              {p.columns.map((c) => <td key={c.key} className="px-3 py-1.5 text-center tabular-nums font-medium">{c.overall ?? '—'}</td>)}
              <td className="px-3 py-1.5 text-center tabular-nums font-semibold">{p.overall_average ?? '—'}</td>
            </tr>
            <tr className="bg-slate-50">
              <th scope="row" className="px-3 py-1.5 text-start font-medium">Recommendation</th>
              {p.columns.map((c) => <td key={c.key} className="px-3 py-1.5 text-center"><RecBadge value={c.recommendation} /></td>)}
              <td />
            </tr>
          </tbody>
        </table>
      </div>
      {p.missing.length > 0 && (
        <p className="text-xs text-amber-800" data-testid="panel-missing">Scorecards not submitted: {p.missing.map((x) => x.interviewer || `#${x.interviewer_id}`).join(', ')}</p>
      )}
    </div>
  )
}

export default function ApplicationInterviews({ app, applicantName, hr }) {
  const [params, setParams] = useSearchParams()
  const closed = CLOSED_STAGES.includes(app.stage)
  const asked = params.get('act') === 'select' && Number(params.get('application')) === app.id
  const [dialog, setDialog] = useState(asked && hr && !closed && !app.candidate_id ? 'select' : null)
  const [act, setAct] = useState(null)
  const [link, setLink] = useState(null)
  const ivs = useAppInterviews(app.id)
  const panel = usePanel(app.id)
  const sheets = Object.fromEntries((panel.data?.rounds || []).map((r) => [r.interview_id, r.sheet]))
  const ref = { id: app.id, name: applicantName, vacancy_id: app.vacancy.id }
  const close = () => {
    setDialog(null)
    if (params.get('act')) { const p = new URLSearchParams(params); p.delete('act'); setParams(p, { replace: true }) }
  }
  const invite = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/applications/${app.id}/invite`).then((r) => r.data),
    onSuccess: (d) => { setLink(d.link); toast.success(`Booking link sent for round ${d.round_no} (${d.open_slots} open times)`) },
    onError: (e) => toast.error(errorText(e, 'Could not send the booking link')),
  })
  const copy = () => navigator.clipboard?.writeText(link).then(() => toast.success('Copied'), () => toast.error('Could not copy'))
  const rows = ivs.data || []
  return (
    <section className="space-y-2" aria-labelledby={`ivs-h-${app.id}`} data-testid="application-interviews">
      <div className="flex flex-wrap items-center gap-1.5">
        <h4 id={`ivs-h-${app.id}`} className="text-xs font-semibold text-slate-500 me-auto">Interviews</h4>
        {app.candidate_id && <Link to={`/joiners/${app.candidate_id}`} className="btn-secondary text-xs py-1" data-testid="application-joiner"><ExternalLink size={13} /> Open the Joiner</Link>}
        {hr && !closed && (
          <>
            <button type="button" className="btn-secondary text-xs py-1" onClick={() => setDialog('schedule')} data-testid="application-schedule"><CalendarPlus size={13} /> Schedule Interview…</button>
            <button type="button" className="btn-secondary text-xs py-1" onClick={() => invite.mutate()} disabled={invite.isPending} data-testid="application-invite">
              {invite.isPending ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />} Send Booking Link
            </button>
            <button type="button" className="btn-secondary text-xs py-1 text-emerald-700" onClick={() => setDialog('select')} data-testid="application-select"><UserCheck size={13} /> Select…</button>
            <button type="button" className="btn-secondary text-xs py-1 text-red-700" onClick={() => setDialog('reject')} data-testid="application-reject"><UserX size={13} /> Reject…</button>
          </>
        )}
      </div>
      {link && (
        <p className="text-xs text-slate-600 flex flex-wrap items-center gap-2" data-testid="application-invite-link">
          Link sent: <span className="font-mono break-all" dir="ltr">{link}</span>
          <button type="button" className={small} onClick={copy}><Copy size={12} aria-hidden="true" /> Copy</button>
        </p>
      )}
      {ivs.isError ? <LoadError error={ivs.error} onRetry={ivs.refetch} compact /> : rows.length === 0 ? (
        !ivs.isLoading && <EmptyState compact icon={CalendarPlus} title="No Interviews Yet" text={hr && !closed ? 'Schedule one, or send a booking link so the candidate picks a time.' : 'Interviews for this application show here.'} />
      ) : (
        <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white text-sm">
          {rows.map((iv) => (
            <li key={iv.id} className="px-3 py-2 flex flex-wrap items-center gap-x-3 gap-y-1.5" data-testid="application-interview">
              <span className="font-medium text-slate-800">{iv.round_no}. {iv.round_name}</span>
              <span className="text-slate-600 [overflow-wrap:anywhere]">{iv.label} <span className="text-xs text-slate-500">({iv.timezone})</span></span>
              <span className="text-xs"><ModeText mode={iv.mode} place={iv.place} /></span>
              {iv.status !== 'scheduled' && iv.interviewers.length > 0 && <span className="text-xs text-slate-500">{nameList(iv.interviewers)}</span>}
              <IvStatusBadge status={iv.status} result={iv.result} />
              {sheets[iv.id] && (
                <Link to={`/hiring/interviews/${iv.id}/sheet`} className="text-xs font-medium text-brand-700 underline underline-offset-2 [overflow-wrap:anywhere]" data-testid="application-interview-sheet">
                  Joint sheet: {sheetText(sheets[iv.id])}
                </Link>
              )}
              <span className="flex flex-wrap gap-1 ms-auto">
                {sheets[iv.id]
                  ? <Link to={`/hiring/interviews/${iv.id}/sheet`} className={small}><Signature size={12} aria-hidden="true" /> Rating Sheet</Link>
                  : <Link to={`/hiring/interviews/${iv.id}`} className={small}><ClipboardCheck size={12} aria-hidden="true" /> Scorecard</Link>}
                {sheets[iv.id] && <Link to={`/hiring/interviews/${iv.id}`} className={small}><ClipboardCheck size={12} aria-hidden="true" /> Pack</Link>}
                {hr && iv.status === 'scheduled' && (
                  <>
                    {new Date(iv.starts_at) <= new Date() && (
                      <>
                        <button type="button" className={small} onClick={() => setAct({ iv, a: 'done' })}><CheckCircle2 size={12} aria-hidden="true" /> Done…</button>
                        <button type="button" className={small} onClick={() => setAct({ iv, a: 'no_show' })}>No-show</button>
                      </>
                    )}
                    <button type="button" className={small} onClick={() => setAct({ iv, a: 'move' })}><CalendarClock size={12} aria-hidden="true" /> Reschedule…</button>
                    <button type="button" className={`${small} text-red-700`} onClick={() => setAct({ iv, a: 'cancelled' })}><XCircle size={12} aria-hidden="true" /> Cancel…</button>
                  </>
                )}
                {hr && iv.status === 'done' && <button type="button" className={small} onClick={() => setAct({ iv, a: 'done' })}>Result…</button>}
              </span>
              {iv.status === 'scheduled' && <div className="basis-full"><PanelStatus iv={iv} /></div>}
            </li>
          ))}
        </ul>
      )}
      {hr && !closed && !app.candidate_id && panel.data && <RankedChoice appId={app.id} panel={panel.data} />}
      <PanelMatrix appId={app.id} />
      {dialog === 'schedule' && <ScheduleDialog app={ref} onClose={close} />}
      {dialog === 'select' && <SelectDialog app={ref} onClose={close} />}
      {dialog === 'reject' && <RejectDialog app={ref} onClose={close} />}
      {act?.a === 'move' && <RescheduleDialog iv={act.iv} onClose={() => setAct(null)} />}
      {act && act.a !== 'move' && <StatusDialog iv={act.iv} status={act.a} onClose={() => setAct(null)} />}
    </section>
  )
}
