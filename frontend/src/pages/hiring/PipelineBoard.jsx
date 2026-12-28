import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, LayoutGrid, Table2, MessageSquare, ArrowRightLeft, Star, Users, Send, X, Hourglass, UserCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { errorCode } from '../../services/errors'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { Modal } from '../../components/salaryCommon'
import { fmtWhen, fmtDay } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import {
  STAGES, STAGE_LABEL, MOVE_STAGES, TELL_STAGES, HR_REASON, CHANNELS, RANK_LABEL, ScreeningBadge, StatusBadge, Badge, Empty, Field, ReasonField, useReasonCodes,
} from '../../components/hiringCommon'
import { BoardInterviewActions, rejectErrs, req } from './interviewCommon'
import { plural } from '../../services/plural'

// §70: "Screened" applicants wait in HR review until a person shortlists them
const COLUMN_LABEL = { ...STAGE_LABEL, hr_review: 'Screened / HR Review' }
// what HR may send to the hiring manager (recruit_shortlist.SENDABLE)
const SENDABLE = ['applied', 'screening', 'hr_review', 'on_hold']

/* Move an application to another stage (not "selected": the interview panel does that); optionally tell the candidate.
   Rejecting needs a coded reason and offers the regret letter (§70). */
export function MoveDialog({ app, onClose }) {
  const qc = useQueryClient()
  const choices = MOVE_STAGES.filter((s) => s !== app.stage)
  const [stage, setStage] = useState(choices[0])
  const [code, setCode] = useState('')
  const [reason, setReason] = useState('')
  const [tellPick, setTellPick] = useState(null)              // null: the stage's default (on for the regret letter)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const rejecting = stage === 'rejected'
  const codes = useReasonCodes()
  const canTell = TELL_STAGES.includes(stage)
  const tell = canTell && (tellPick ?? rejecting)
  const move = useMutation({
    mutationFn: () => api.post(`/api/recruit/applications/${app.id}/move`, {
      stage, reason: reason.trim() || null, tell, ...(rejecting ? { reason_code: code } : {}),
    }).then((r) => r.data),
    onSuccess: (out) => {
      qc.invalidateQueries({ queryKey: ['hiring'] })
      toast.success(`${app.name}: ${STAGE_LABEL[out.stage] || out.stage}${out.told ? (out.stage === 'rejected' ? ', regret letter sent' : ', and told') : ''}`)
      onClose()
    },
    onError: (e) => { const x = splitErrors(e, ['reason', 'reason_code'], 'Could not move the application'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const close = () => confirmDiscard(!!reason.trim() || !!code || tellPick !== null) && onClose()
  const pick = (s) => { setStage(s); setTellPick(null); setErrs({}); setErr('') }
  const submit = (e) => {
    e.preventDefault()
    const es = rejecting ? rejectErrs(code, reason) : checkForm({ reason }, { reason: { max: 300 } })
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    move.mutate()
  }
  return (
    <Modal title={`Move ${app.name}`} titleId="move-title" onClose={close} testid="move-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">Now: <StatusBadge status={app.stage} /></p>
        <fieldset>
          <legend className="label">Move to</legend>
          <div className="grid grid-cols-2 gap-1">
            {choices.map((s) => (
              <label key={s} className={`flex items-center gap-2 rounded-md border px-2.5 min-h-11 sm:min-h-10 text-sm cursor-pointer ${stage === s ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                <input type="radio" name="move-stage" value={s} checked={stage === s} onChange={() => pick(s)} data-testid={`move-to-${s}`} /> {STAGE_LABEL[s]}
              </label>
            ))}
          </div>
          <p className="text-xs text-slate-500 mt-1">Selecting someone is done from the interview panel: it makes the joiner's record.</p>
        </fieldset>
        {rejecting && (
          <ReasonField id="move-code" value={code} codes={codes.data || []} error={errs.reason_code} testid="move-code"
            onChange={(c) => { setCode(c); setErrs((x) => ({ ...x, reason_code: '', reason: '' })) }} />
        )}
        <Field id="move-reason" label={rejecting && code === 'other' ? req('Why') : rejecting ? 'Note' : 'Reason'}
          hint={rejecting && code !== 'other' ? 'optional; kept in the record, never sent' : 'kept in the record; not sent'} error={errs.reason}>
          <textarea id="move-reason" className="input" rows={2} maxLength={300} value={reason} onChange={(e) => { setReason(e.target.value); setErrs((x) => ({ ...x, reason: '' })) }}
            data-testid="move-reason" {...invalidProps('move-reason', errs.reason)} />
        </Field>
        <label className={`flex items-start gap-2 text-sm ${canTell ? '' : 'text-slate-500'}`}>
          <input type="checkbox" className="mt-0.5" checked={tell} disabled={!canTell} onChange={(e) => setTellPick(e.target.checked)} data-testid="move-tell" />
          {rejecting
            ? <span>Send the Regret Letter <span className="text-slate-500">(e-mail with the letter, or a polite WhatsApp / SMS)</span></span>
            : <span>Tell the candidate (WhatsApp / SMS in their language){canTell ? '' : ': there is no message for this stage'}</span>}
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

/* §70: HR sends the chosen applicants to the hiring manager, who shortlists them (due in working days) */
function SendToManager({ vacancyId, apps: chosen, managerName, onClose, onSent }) {
  const qc = useQueryClient()
  const [apps] = useState(chosen)                             // kept: the board clears its choice once sent
  const [note, setNote] = useState('')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const [done, setDone] = useState(null)
  const who = managerName || 'the hiring manager'
  const send = useMutation({
    mutationFn: () => api.post(`/api/recruit/vacancies/${vacancyId}/send-to-manager`, { application_ids: apps.map((a) => a.id), note: note.trim() || null }).then((r) => r.data),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['hiring'] })
      onSent()
      if (r.sent) toast.success(`${plural(r.sent, 'applicant')} sent to ${who}, due ${fmtDay(r.due_on)}`)
      if (r.skipped?.length) setDone(r)
      else onClose()
    },
    onError: (e) => {
      const x = splitErrors(e, ['note'], 'Could not send the applicants')
      setErrs(x.fields)
      setErr(errorCode(e) === 'no_hiring_manager' ? `${x.text} (Edit the vacancy to choose one.)` : x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const names = Object.fromEntries(apps.map((a) => [a.id, a.name]))
  const close = () => (done || confirmDiscard(!!note.trim())) && onClose()
  return (
    <Modal title={`Send to ${who}`} titleId="send-mgr-title" onClose={close} testid="send-to-manager-dialog">
      {done ? (
        <div className="space-y-3" data-testid="send-to-manager-result">
          <p className="text-sm text-slate-700">{done.sent ? `${plural(done.sent, 'applicant')} sent, due ${fmtDay(done.due_on)}.` : 'Nobody was sent.'}</p>
          <div>
            <p className="text-sm font-medium text-slate-800">Not sent ({done.skipped.length})</p>
            <ul className="mt-1 space-y-0.5 text-sm text-slate-600 list-disc ps-5">
              {done.skipped.map((s) => <li key={s.id} className="[overflow-wrap:anywhere]">{names[s.id] || `#${s.id}`}: {s.why}</li>)}
            </ul>
          </div>
          <div className="flex justify-end"><button type="button" className="btn-primary" onClick={onClose}>Done</button></div>
        </div>
      ) : (
        <form className="space-y-3" noValidate onSubmit={(e) => {
          e.preventDefault()
          const es = checkForm({ note }, { note: { max: 500 } })
          if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
          send.mutate()
        }}>
          <p className="text-sm text-slate-700">{who} decides on {plural(apps.length, 'applicant')}: Shortlist or Not Suitable. They are reminded if they do not decide in time, then HR is told.</p>
          <ul className="flex flex-wrap gap-1.5" aria-label="Chosen applicants">
            {apps.slice(0, 20).map((a) => <li key={a.id}><Badge className="whitespace-normal [overflow-wrap:anywhere]">{a.name}</Badge></li>)}
            {apps.length > 20 && <li className="text-xs text-slate-500 self-center">and {apps.length - 20} more</li>}
          </ul>
          <Field id="stm-note" label="Note for the manager" hint="optional" error={errs.note}>
            <textarea id="stm-note" className="input" rows={2} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErrs({}); setErr('') }}
              placeholder="e.g. The first three have CNC experience" data-testid="send-to-manager-note" {...invalidProps('stm-note', errs.note)} />
          </Field>
          <FormError text={err} testid="send-to-manager-error" />
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={send.isPending} data-testid="send-to-manager-ok">
              {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Send'}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

const appLink = (c) => `/hiring/applicants/${c.applicant_id}?application=${c.id}`

function Score({ value }) {
  if (value === null || value === undefined) return <span className="text-xs text-slate-500">no score</span>
  const n = Math.round(value)
  const tone = n >= 70 ? 'text-emerald-700' : n >= 40 ? 'text-amber-700' : 'text-slate-600'
  return <span className={`inline-flex items-center gap-0.5 text-xs font-semibold tabular-nums ${tone}`} title="Match score (0–100)"><Star size={11} aria-hidden="true" />{n}</span>
}

// The card's screening and §70 badges: Screened, with the manager (due / overdue), shortlisted by, ranked choice; §77 Internal Applicant
function Badges({ c }) {
  const wm = c.with_manager
  return (
    <div className="flex flex-wrap gap-1">
      {c.source === 'internal' && <Badge tone="brand" testid={`pipe-internal-${c.id}`}>Internal Applicant</Badge>}
      {c.stage === 'hr_review' && c.screening === 'passed' ? <Badge tone="green" testid="app-card-screened">Screened</Badge> : <ScreeningBadge screening={c.screening} />}
      {c.hr_reason && <Badge tone="amber">{HR_REASON[c.hr_reason] || c.hr_reason}</Badge>}
      {wm && (
        <Badge tone={wm.overdue ? 'amber' : 'blue'} testid="app-card-with-manager" className="whitespace-normal [overflow-wrap:anywhere]">
          <Hourglass size={11} aria-hidden="true" /> With {wm.name || 'the manager'}, due {fmtDay(wm.due_on)}{wm.overdue ? ' · Overdue' : ''}
        </Badge>
      )}
      {c.shortlisted_by && <Badge tone="green" testid="app-card-shortlisted-by" className="whitespace-normal [overflow-wrap:anywhere]"><UserCheck size={11} aria-hidden="true" /> Shortlisted by {c.shortlisted_by}</Badge>}
      {RANK_LABEL[c.reserve_rank] && <Badge tone="brand" testid="app-card-rank">{RANK_LABEL[c.reserve_rank]}</Badge>}
    </div>
  )
}

function Pick({ c, picked, onPick }) {
  return (
    <label className="inline-flex items-center justify-center shrink-0 min-h-11 min-w-11 -m-2.5 sm:min-h-0 sm:min-w-0 sm:m-0 sm:pt-0.5 cursor-pointer">
      <input type="checkbox" className="h-4 w-4" checked={picked} onChange={() => onPick(c.id)} aria-label={`Choose ${c.name} to send to the manager`} data-testid="app-card-pick" />
    </label>
  )
}

function Card({ c, hr, onMove, vacancyId, picked, onPick }) {
  const canPick = hr && SENDABLE.includes(c.stage) && !c.with_manager
  return (
    <li className={`rounded-lg border bg-white p-2.5 space-y-1.5 shadow-sm ${picked ? 'border-brand-500 ring-1 ring-brand-500' : 'border-slate-200'}`} data-testid="app-card">
      <div className="flex items-start gap-2">
        {canPick && <Pick c={c} picked={picked} onPick={onPick} />}
        <Link to={appLink(c)} className="flex-1 min-w-0 text-sm font-medium text-slate-900 hover:text-brand-700 break-words">{c.name}</Link>
        <Score value={c.score} />
      </div>
      <Badges c={c} />
      <p className="text-xs text-slate-500 truncate">
        {[c.source === 'internal' ? null : CHANNELS[c.source] || c.source, c.city, c.experience_years !== null && c.experience_years !== undefined ? `${c.experience_years} yr` : null].filter(Boolean).join(' · ')}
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

export default function PipelineBoard({ vacancyId, hr, managerName }) {
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'table' ? 'table' : 'board'
  const [moving, setMoving] = useState(null)
  const [picked, setPicked] = useState(() => new Set())
  const [sending, setSending] = useState(false)
  const q = useQuery({
    queryKey: ['hiring', 'pipeline', vacancyId],
    queryFn: () => api.get(`/api/recruit/vacancies/${vacancyId}/pipeline`).then((r) => r.data),
  })
  const setView = (x) => { const p = new URLSearchParams(params); if (x === 'table') p.set('view', 'table'); else p.delete('view'); setParams(p, { replace: true }) }
  const onPick = (id) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const { stages, counts } = q.data
  const all = STAGES.flatMap((s) => stages[s] || [])
  const chosen = all.filter((c) => picked.has(c.id) && SENDABLE.includes(c.stage) && !c.with_manager)
  const btn = (x) => `inline-flex items-center gap-1.5 px-3 min-h-11 sm:min-h-9 text-sm ${view === x ? 'bg-brand-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}`
  return (
    <section className="space-y-3" aria-labelledby="pipeline-h">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="pipeline-h" className="text-sm font-semibold text-slate-900 me-auto">Pipeline <span className="font-normal text-slate-500">({all.length})</span></h3>
        <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden" role="group" aria-label="View">
          <button type="button" className={btn('board')} aria-pressed={view === 'board'} onClick={() => setView('board')} data-testid="pipeline-view-board"><LayoutGrid size={14} /> Board</button>
          <button type="button" className={btn('table')} aria-pressed={view === 'table'} onClick={() => setView('table')} data-testid="pipeline-view-table"><Table2 size={14} /> Table</button>
        </div>
      </div>
      {hr && (chosen.length > 0 ? (
        <div className="card px-3 py-2 flex flex-wrap items-center gap-2 border-brand-200 bg-brand-50/50" role="status" data-testid="pipeline-picked">
          <span className="text-sm text-slate-800 me-auto">{plural(chosen.length, 'applicant')} chosen</span>
          <button type="button" className="btn-secondary text-sm min-h-11 sm:min-h-9 py-1" onClick={() => setPicked(new Set())} data-testid="pipeline-pick-clear"><X size={14} aria-hidden="true" /> Clear</button>
          <button type="button" className="btn-primary text-sm min-h-11 sm:min-h-9 py-1" onClick={() => setSending(true)} data-testid="send-to-manager"><Send size={14} aria-hidden="true" /> Send to Manager</button>
        </div>
      ) : (stages.hr_review || []).length > 0 && (
        <p className="text-xs text-slate-500">Tick the applicants who passed screening (or any in Applied, Screening, HR review or On hold), then send them to {managerName || 'the hiring manager'} to shortlist.</p>
      ))}
      {view === 'board' ? (
        <div className="overflow-x-auto scroll-thin pb-2" data-testid="pipeline-board" tabIndex={0} role="region" aria-labelledby="pipeline-h">
          <div className="flex gap-3 min-w-max items-start">
            {STAGES.map((s) => (
              <section key={s} className="w-60 shrink-0 rounded-xl bg-slate-100/70 p-2" data-testid={`pipeline-col-${s}`} aria-label={`${COLUMN_LABEL[s]}: ${counts[s] || 0}`}>
                <h4 className="flex items-center justify-between gap-2 px-1 pb-2 text-xs font-semibold uppercase tracking-wide text-slate-600">
                  <span className="min-w-0">{COLUMN_LABEL[s]}</span> <span className="rounded-full bg-white px-2 py-0.5 tabular-nums text-slate-700 shrink-0">{counts[s] || 0}</span>
                </h4>
                <ul className="relative space-y-2 max-h-[65vh] overflow-y-auto scroll-thin">
                  {(stages[s] || []).map((c) => <Card key={c.id} c={c} hr={hr} onMove={setMoving} vacancyId={vacancyId} picked={picked.has(c.id)} onPick={onPick} />)}
                  {!(stages[s] || []).length && <li className="text-xs text-slate-500 px-1 py-3 text-center">None</li>}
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
              {hr && <th scope="col" className="ps-3 py-2.5 w-10"><span className="sr-only">Choose</span></th>}
              {['Applicant', 'Stage', 'Score', 'Screening', 'Source', 'Applied', 'Last Message', ''].map((h, i) => <th key={i} scope="col" className="px-3 py-2.5 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {all.map((c) => (
                <tr key={c.id} data-testid="app-card" className={picked.has(c.id) ? 'bg-brand-50/50' : ''}>
                  {hr && <td className="ps-3 py-2 align-top">{SENDABLE.includes(c.stage) && !c.with_manager && <Pick c={c} picked={picked.has(c.id)} onPick={onPick} />}</td>}
                  <td className="px-3 py-2 max-w-[16rem]"><Link to={appLink(c)} className="font-medium text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]">{c.name}</Link>
                    {c.city && <div className="text-xs text-slate-500">{c.city}</div>}</td>
                  <td className="px-3 py-2"><StatusBadge status={c.stage} /></td>
                  <td className="px-3 py-2"><Score value={c.score} /></td>
                  <td className="px-3 py-2 max-w-[16rem]"><Badges c={c} /></td>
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
      {sending && <SendToManager vacancyId={vacancyId} apps={chosen} managerName={managerName} onClose={() => setSending(false)} onSent={() => setPicked(new Set())} />}
    </section>
  )
}
