import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ChevronDown, ChevronRight, Loader2, Trash2, RefreshCw, ArrowRightLeft, Plus, ShieldAlert, MessageSquare, Briefcase, PhoneCall, PhoneOutgoing, Hourglass, MailCheck, ClipboardCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import EmptyState from '../../components/EmptyState'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { Modal } from '../../components/salaryCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { fmtDay, fmtWhen, todayIso, usePeople } from '../../components/journeyCommon'
import {
  Badge, StatusBadge, ScreeningBadge, ConfirmDialog, Field, HR_REASON, CHANNELS, PRESCREEN, RANK_LABEL, money, reasonLabel, useReasonCodes, useVacancyList, useScrollTo,
} from '../../components/hiringCommon'
import { MoveDialog } from './PipelineBoard'
import { CLOSED_STAGES } from './interviewCommon'
import ApplicantFiles from './ApplicantFiles'
import ApplicantFields from './ApplicantFields'
import ApplicationInterviews from './InterviewPanel'
import { ALL_LANGS } from '../../i18n/langs'

const PAY = { ok: ['Within target', 'green'], discuss: ['Above target: discuss', 'amber'], above: ['Above the maximum', 'red'] }
const answerText = (x) => (x === true ? 'Yes' : x === false ? 'No' : x === null || x === undefined ? '—' : String(x))

/* §70 (REC-05): HR's phone call before sending the applicant to the hiring manager */
function PrescreenDialog({ app, name, onClose }) {
  const qc = useQueryClient()
  const [outcome, setOutcome] = useState(app.prescreen?.outcome || '')
  const [notes, setNotes] = useState(app.prescreen?.notes || '')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const dirty = outcome !== (app.prescreen?.outcome || '') || notes !== (app.prescreen?.notes || '')
  const save = useMutation({
    mutationFn: () => api.post(`/api/recruit/applications/${app.id}/prescreen`, { outcome, notes: notes.trim() || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`Pre-screen saved: ${PRESCREEN[outcome][0]}`); onClose() },
    onError: (e) => { const x = splitErrors(e, ['outcome', 'notes'], 'Could not save the pre-screen'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm({ outcome, notes }, { outcome: { required: true, requiredText: 'Choose how the call went' }, notes: { max: 2000 } })
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  return (
    <Modal title={`Phone Pre-screen: ${name}`} titleId="prescreen-title" onClose={() => confirmDiscard(dirty) && onClose()} testid="prescreen-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">Your short call before the hiring manager sees them: is the person interested, available and as their answers say?</p>
        <fieldset id="ps-outcome" tabIndex={-1} {...invalidProps('ps-outcome', errs.outcome)}>
          <legend className="label label-req">Outcome</legend>
          <div className="flex flex-wrap gap-2">
            {Object.entries(PRESCREEN).map(([k, [l]]) => (
              <label key={k} className={`flex items-center gap-2 rounded-md border px-3 min-h-11 sm:min-h-10 text-sm cursor-pointer ${outcome === k ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                <input type="radio" name="ps-outcome" value={k} checked={outcome === k} onChange={() => { setOutcome(k); setErrs((x) => ({ ...x, outcome: '' })) }} data-testid={`prescreen-${k}`} /> {l}
              </label>
            ))}
          </div>
          {errs.outcome && <p id="ps-outcome-error" className="field-error" role="alert">{errs.outcome}</p>}
        </fieldset>
        <Field id="ps-notes" label="Notes" hint="optional; HR and the hiring manager see them" error={errs.notes}>
          <textarea id="ps-notes" className="input" rows={4} maxLength={2000} value={notes} onChange={(e) => { setNotes(e.target.value); setErrs((x) => ({ ...x, notes: '' })) }}
            placeholder="e.g. Can join in 15 days; fine with night shifts; asked about transport" data-testid="prescreen-notes" {...invalidProps('ps-notes', errs.notes)} />
        </Field>
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => confirmDiscard(dirty) && onClose()}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="prescreen-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

/* §80 D5: HR's call to the selected applicant before the offer: the day, who called, the feedback given */
function SelectionCallDialog({ app, name, onClose }) {
  const qc = useQueryClient()
  const { user } = useAuth()
  const people = usePeople()
  const was = app.selection_call
  const [start] = useState(() => ({ called_on: was?.on || todayIso(), called_by: String(was?.by || user?.id || ''), feedback: was?.feedback || '' }))
  const [v, setV] = useState(start)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const dirty = JSON.stringify(v) !== JSON.stringify(start)
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const save = useMutation({
    mutationFn: () => api.post(`/api/recruit/applications/${app.id}/selection-call`, { called_on: v.called_on, called_by: Number(v.called_by), feedback: v.feedback.trim() }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Call recorded'); onClose() },
    onError: (e) => { const x = splitErrors(e, ['called_on', 'called_by', 'feedback'], 'Could not record the call'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm(v, {
      called_on: { required: true, requiredText: 'The day of the call', maxDate: todayIso(), maxDateText: 'Not a day in the future' },
      called_by: { required: true, requiredText: 'Choose who called' },
      feedback: { required: true, requiredText: 'Say what feedback was given', min: 3, max: 1000 },
    })
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const list = (people.data || []).filter((p) => p.is_active !== false)
  return (
    <Modal title={`Record the Call: ${name}`} titleId="selcall-title" onClose={() => confirmDiscard(dirty) && onClose()} testid="p14-rec-call-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">The call that tells them they are selected, before the offer goes out.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="sc-on" label="Day of the Call" required error={errs.called_on}>
            <input id="sc-on" type="date" className="input" max={todayIso()} value={v.called_on} onChange={set('called_on')} data-testid="p14-rec-call-on" {...invalidProps('sc-on', errs.called_on)} />
          </Field>
          <Field id="sc-by" label="Who Called" required error={errs.called_by}>
            <select id="sc-by" className="input" value={v.called_by} onChange={set('called_by')} disabled={people.isLoading} data-testid="p14-rec-call-by" {...invalidProps('sc-by', errs.called_by)}>
              <option value="">Choose…</option>
              {v.called_by && !list.some((p) => String(p.id) === v.called_by) && <option value={v.called_by}>{was?.by_name || user?.name || `#${v.called_by}`}</option>}
              {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
        </div>
        <Field id="sc-feedback" label="Feedback Given" required error={errs.feedback}>
          <textarea id="sc-feedback" className="input" rows={4} maxLength={1000} value={v.feedback} onChange={set('feedback')}
            placeholder="e.g. Told them the panel liked their machine setup; joining date and pay to follow in the offer" data-testid="p14-rec-call-feedback" {...invalidProps('sc-feedback', errs.feedback)} />
        </Field>
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => confirmDiscard(dirty) && onClose()}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="p14-rec-call-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

const DECIDED = { shortlist: 'Shortlisted', reject: 'Not suitable', hr: 'Moved on by HR before the manager decided', closed: 'Closed' }

// §70: the pre-screen, the hiring manager's decision, the coded reason, the regret letter and the application form
function StepLines({ d, codes, hr }) {
  const p = d.prescreen
  const s = d.shortlist
  const lines = []
  if (p) {
    lines.push(
      <li key="ps" data-testid="application-prescreen"><PhoneCall size={13} className="inline me-1 text-slate-500" aria-hidden="true" />
        Phone pre-screen: <Badge tone={PRESCREEN[p.outcome]?.[1]}>{PRESCREEN[p.outcome]?.[0] || p.outcome}</Badge> by {p.by_name || 'HR'}{p.at ? `, ${fmtWhen(p.at)}` : ''}
        {p.notes && <span className="block whitespace-pre-wrap text-slate-600 ps-5 [overflow-wrap:anywhere]">{p.notes}</span>}</li>,
    )
  }
  if (s) {
    lines.push(
      <li key="sl" data-testid="application-manager-decision"><Hourglass size={13} className="inline me-1 text-slate-500" aria-hidden="true" />
        {s.open ? <>With {s.manager_name || 'the hiring manager'} to shortlist, due {fmtDay(s.due_on)}{s.overdue && <Badge tone="amber" className="ms-1">Overdue</Badge>}{!hr && <> · <Link to="/hiring/shortlist" className="text-brand-700 underline" data-testid="application-decide-link">Decide in To Shortlist</Link></>}</>
          : <>{s.decision === 'shortlist' ? `Shortlisted by ${s.decided_by_name || s.manager_name || 'the manager'}`
            : s.decision === 'reject' ? `Not suitable${s.reason_code ? ` (${reasonLabel(codes, s.reason_code)})` : ''}, said ${s.decided_by_name || s.manager_name || 'the manager'}`
              : DECIDED[s.decision] || s.decision}{s.decided_at ? ` on ${fmtDay(s.decided_at)}` : ''}</>}</li>,
    )
  }
  if (d.reason_code) lines.push(<li key="rc" data-testid="application-reason">Reason: <b className="font-medium">{reasonLabel(codes, d.reason_code)}</b>{d.outcome_reason ? ` · ${d.outcome_reason}` : ''}</li>)
  if (d.regret_sent_at) lines.push(<li key="rg" data-testid="application-regret"><MailCheck size={13} className="inline me-1 text-slate-500" aria-hidden="true" />Regret letter sent {fmtDay(d.regret_sent_at)} <span className="text-slate-500">(in Resume and Files)</span></li>)
  else if (d.regret_due_at) lines.push(<li key="rg" data-testid="application-regret-queued"><MailCheck size={13} className="inline me-1 text-slate-500" aria-hidden="true" />Regret letter queued: it goes within minutes</li>)
  if (d.form_submitted_at) lines.push(<li key="fm" data-testid="application-form-filled"><ClipboardCheck size={13} className="inline me-1 text-slate-500" aria-hidden="true" />Application form filled {fmtDay(d.form_submitted_at)}</li>)
  const c = d.selection_call
  if (c) {
    lines.push(
      <li key="sc" data-testid="p14-rec-call-line"><PhoneOutgoing size={13} className="inline me-1 text-slate-500" aria-hidden="true" />
        Selection call on {fmtDay(c.on)} by {c.by_name || 'HR'}{d.candidate_id ? ', before the offer' : ''}
        <span className="block whitespace-pre-wrap text-slate-600 ps-5 [overflow-wrap:anywhere]">{c.feedback}</span></li>,
    )
  }
  if (!lines.length) return null
  return <ul className="space-y-1 text-sm text-slate-700 [overflow-wrap:anywhere]">{lines}</ul>
}

function ApplicationDetail({ appId, applicantName, hr }) {
  const qc = useQueryClient()
  const [moving, setMoving] = useState(false)
  const [prescreening, setPrescreening] = useState(false)
  const [calling, setCalling] = useState(false)
  const codes = useReasonCodes()
  const q = useQuery({ queryKey: ['hiring', 'application', appId], queryFn: () => api.get(`/api/recruit/applications/${appId}`).then((r) => r.data) })
  const rescore = useMutation({
    mutationFn: () => api.post(`/api/recruit/applications/${appId}/evaluate`).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`Score ${d.score ?? '—'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not score the application')),
  })
  if (q.isLoading) return <p className="p-3 text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} compact />
  const d = q.data
  const sd = d.score_detail || {}
  const [pl, pt] = PAY[d.pay_decision] || []
  return (
    <div className="p-3 space-y-3 bg-slate-50/60 border-t border-slate-100" data-testid={`application-detail-${appId}`}>
      <div className="flex flex-wrap gap-2 items-center text-sm">
        {pl && <Badge tone={pt}>Pay: {pl}</Badge>}
        {(d.expected_pay || d.applicant?.expected_pay) && <span className="text-slate-600">Expects {money(d.expected_pay, d.vacancy.currency)}</span>}
        {d.knockout_failed && <Badge tone="red">Knock-out: {d.answers.find((x) => x.id === d.knockout_failed)?.question || d.knockout_failed}</Badge>}
        {d.owner_name && <span className="text-slate-600">Owner: {d.owner_name}</span>}
        {d.meera_active && <Badge tone="blue">Meera is talking</Badge>}
        {d.outcome_reason && !d.reason_code && <span className="text-slate-600">Reason: {d.outcome_reason}</span>}
        {RANK_LABEL[d.reserve_rank] && <Badge tone="brand" testid="application-rank">{RANK_LABEL[d.reserve_rank]}</Badge>}
        <span className="me-auto" />
        {hr && <button type="button" className="btn-secondary text-xs py-1" onClick={() => rescore.mutate()} disabled={rescore.isPending}>{rescore.isPending ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Score Again</button>}
        {hr && !CLOSED_STAGES.includes(d.stage) && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setPrescreening(true)} data-testid="application-prescreen-open"><PhoneCall size={13} /> Phone Pre-screen…</button>}
        {hr && d.stage === 'selected' && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setCalling(true)} data-testid="p14-rec-call-open"><PhoneOutgoing size={13} /> {d.selection_call ? 'Change the Call…' : 'Record the Call…'}</button>}
        {hr && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setMoving(true)} data-testid="application-move"><ArrowRightLeft size={13} /> Move…</button>}
      </div>
      <StepLines d={d} codes={codes.data} hr={hr} />
      {d.summary && <p className="text-sm text-slate-700">{d.summary}</p>}
      {(sd.skills || []).length > 0 && (
        <div>
          <p className="text-xs font-semibold text-slate-500 mb-1">Skills Matched</p>
          <ul className="flex flex-wrap gap-1">
            {sd.skills.map((s) => <li key={s.skill}><Badge tone={s.hit ? 'green' : 'slate'}>{s.hit ? '✓' : '✗'} {s.skill} ({s.weight})</Badge></li>)}
            {sd.experience_ok !== null && sd.experience_ok !== undefined && <li><Badge tone={sd.experience_ok ? 'green' : 'slate'}>{sd.experience_ok ? '✓' : '✗'} experience</Badge></li>}
          </ul>
        </div>
      )}
      <div>
        <p className="text-xs font-semibold text-slate-500 mb-1">Answers</p>
        {d.answers.length === 0 ? <p className="text-sm text-slate-500">None yet{(sd.missing || []).length ? ` (${sd.missing.length} required still to ask)` : ''}.</p> : (
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[1fr_auto]">
            {d.answers.map((x) => (
              <div key={x.id} className="contents">
                <dt className="text-slate-600">{x.question || x.id}{x.knockout && <span className="ms-1 text-xs text-amber-700">(knock-out)</span>}</dt>
                <dd className={`font-medium ${d.knockout_failed === x.id ? 'text-red-700' : 'text-slate-900'}`}>{answerText(x.answer)}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
      <ApplicationInterviews app={d} applicantName={applicantName} hr={hr} />
      {d.messages.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-slate-500 mb-1 flex items-center gap-1"><MessageSquare size={12} aria-hidden="true" /> Conversation (latest {d.messages.length})</p>
          <ol className="relative space-y-1 max-h-64 overflow-y-auto scroll-thin text-sm" tabIndex={0} aria-label="Conversation">
            {d.messages.map((m) => (
              <li key={m.id} className={`rounded-md px-2.5 py-1.5 ${m.author === 'candidate' ? 'bg-white border border-slate-200' : m.channel === 'note' ? 'bg-amber-50' : 'bg-brand-50'}`}>
                <span className="text-xs text-slate-500">{m.author}{m.channel ? ` · ${m.channel}` : ''} · {fmtWhen(m.created_at)}</span>
                {['failed', 'no_contact'].includes(m.delivery) && <span className="text-xs text-red-700" data-testid="message-not-sent"> · {m.delivery === 'no_contact' ? 'not sent: no phone or e-mail' : 'not sent'}</span>}
                <p className="whitespace-pre-wrap break-words">{m.body}</p>
              </li>
            ))}
          </ol>
        </div>
      )}
      {moving && <MoveDialog app={{ id: d.id, name: applicantName, stage: d.stage }} onClose={() => setMoving(false)} />}
      {prescreening && <PrescreenDialog app={d} name={applicantName} onClose={() => setPrescreening(false)} />}
      {calling && <SelectionCallDialog app={d} name={applicantName} onClose={() => setCalling(false)} />}
    </div>
  )
}

function AddToVacancy({ applicant, onMade }) {
  const qc = useQueryClient()
  const [vid, setVid] = useState('')
  const list = useVacancyList({})
  const taken = new Set((applicant.applications || []).map((x) => x.vacancy_id))
  const open = (list.data || []).filter((x) => !['closed', 'filled'].includes(x.status) && !taken.has(x.id))
  const make = useMutation({
    mutationFn: () => api.post('/api/recruit/applications', { applicant_id: applicant.id, vacancy_id: Number(vid) }).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(d.made ? 'Added to the vacancy' : 'Already applied there'); setVid(''); onMade(d.id) },
    onError: (e) => toast.error(errorText(e, 'Could not add to the vacancy')),
  })
  return (
    <form className="flex flex-wrap items-end gap-2" noValidate onSubmit={(e) => { e.preventDefault(); if (vid) make.mutate() }}>
      <div className="flex-1 min-w-[14rem]">
        <label className="label" htmlFor="ap-add-vac">Add to a vacancy</label>
        <select id="ap-add-vac" className="input" value={vid} onChange={(e) => setVid(e.target.value)} data-testid="applicant-add-vacancy">
          <option value="">Choose…</option>
          {open.map((x) => <option key={x.id} value={x.id}>{x.code} · {x.title}{x.location ? ` · ${x.location}` : ''}</option>)}
        </select>
      </div>
      <button type="submit" className="btn-secondary" disabled={!vid || make.isPending}>{make.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {make.isPending ? 'Adding…' : 'Add'}</button>
    </form>
  )
}

function Notes({ applicant }) {
  const qc = useQueryClient()
  const [text, setText] = useState(applicant.notes || '')
  const save = useMutation({
    mutationFn: () => api.put(`/api/recruit/applicants/${applicant.id}`, { notes: text.trim() || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Notes saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save the notes')),
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="ap-notes-h">
      <h3 id="ap-notes-h" className="text-sm font-semibold text-slate-900">HR Notes <span className="font-normal text-slate-400">(never shown to the candidate or managers)</span></h3>
      <label className="sr-only" htmlFor="ap-notes">Notes</label>
      <textarea id="ap-notes" className="input" rows={3} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} disabled={applicant.erased} data-testid="applicant-notes" />
      {!applicant.erased && (
        <div className="flex justify-end">
          <button type="button" className="btn-secondary text-sm" onClick={() => save.mutate()} disabled={save.isPending || text === (applicant.notes || '')}>
            {save.isPending && <Loader2 size={14} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save Notes'}
          </button>
        </div>
      )}
    </section>
  )
}

export default function ApplicantPage() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const qc = useQueryClient()
  const focus = Number(params.get('application')) || null
  const [open, setOpen] = useState(() => new Set(focus ? [focus] : []))
  const [erasing, setErasing] = useState(false)
  const [why, setWhy] = useState('')
  const q = useQuery({
    queryKey: ['hiring', 'applicant', Number(id)], queryFn: () => api.get(`/api/recruit/applicants/${id}`).then((r) => r.data),
    refetchInterval: (query) => (query.state.data?.parsed?.ocr_wait ? 10000 : false),
  })
  useScrollTo(focus ? `app-${focus}` : null, !!q.data)
  const erase = useMutation({
    mutationFn: () => api.post(`/api/recruit/applicants/${id}/erase`, { reason: why.trim() || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Their data was deleted'); setErasing(false) },
    onError: (e) => { toast.error(errorText(e, 'Could not delete their data')); setErasing(false) },
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const a = q.data
  const toggle = (appId) => setOpen((s) => { const n = new Set(s); if (n.has(appId)) n.delete(appId); else n.add(appId); return n })
  const showApp = (appId) => { setOpen((s) => new Set([...s, appId])); const p = new URLSearchParams(params); p.set('application', appId); setParams(p, { replace: true }) }
  return (
    <div className="space-y-4" data-testid="applicant-page">
      <div className="card p-4 flex flex-wrap items-start gap-3">
        <Link to="/hiring/vacancies" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10 inline-flex items-center justify-center" aria-label="Back to vacancies"><ArrowLeft size={18} /></Link>
        <div className="flex-1 min-w-0">
          <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere]">{a.name}</h2>
          <p className="text-sm text-slate-500 [overflow-wrap:anywhere]" dir="auto">{[a.phone, a.email, a.city].filter(Boolean).join(' · ') || '—'}</p>
          <div className="flex flex-wrap gap-1.5 mt-1.5">
            {a.internal && <Badge tone="brand" testid="p11-applicant-internal">Internal Applicant</Badge>}
            {a.pool_consent ? <Badge tone="green" testid="applicant-consent">Talent pool: agreed</Badge> : <Badge testid="applicant-consent">Talent pool: not agreed</Badge>}
            {a.former_employee_id && <Badge tone="amber">Worked here before</Badge>}
            {a.source && !(a.internal && a.source === 'internal') && <Badge>{CHANNELS[a.source] || a.source}</Badge>}
            {a.language && a.language !== 'en' && <Badge>{ALL_LANGS.find((l) => l.code === a.language)?.english || a.language}</Badge>}
            {a.phone_verified_at && <Badge tone="green">Phone verified</Badge>}
            {(a.tags || []).map((t) => <Badge key={t} tone="brand">{t}</Badge>)}
          </div>
          {a.internal && (
            <p className="text-sm text-slate-600 mt-1.5 [overflow-wrap:anywhere]" data-testid="p11-applicant-internal-job">
              Works here now: {[a.internal.designation, a.internal.department].filter(Boolean).join(', ') || 'no job title on record'}
              {' · '}Manager: {a.internal.manager || 'none on record'}{a.internal.active ? '' : ' · no longer active'}
              {' · '}<Link to={`/employees/${a.internal.employee_id}`} className="text-brand-700 underline" data-testid="p11-applicant-internal-profile">Open Profile</Link>
            </p>
          )}
          {hr && (a.delete_after || a.consent_at) && (
            <p className="text-xs text-slate-500 mt-1.5">
              {a.consent_at && `Consent ${fmtDay(a.consent_at)}${a.consent_version ? ` (v${a.consent_version})` : ''}. `}
              {a.delete_after && `Data deleted after ${fmtDay(a.delete_after)} unless they apply again or keep it.`}
            </p>
          )}
        </div>
        {hr && !a.erased && (
          <button type="button" className="btn-secondary text-sm text-red-700 border-red-200 hover:bg-red-50" onClick={() => setErasing(true)} data-testid="applicant-erase">
            <Trash2 size={15} /> Delete Their Data
          </button>
        )}
      </div>
      {a.erased && (
        <div className="card p-4 border-red-200 bg-red-50/60 text-sm text-red-800 flex items-start gap-2" role="status" data-testid="applicant-erased">
          <ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> This person's data was deleted on {fmtDay(a.erased_at)}. Only the record that they applied is kept.
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2 items-start">
        <ApplicantFiles applicant={a} hr={hr} />
        <ApplicantFields key={`${a.updated_at}-${a.parse_status}`} applicant={a} hr={hr} />
      </div>
      <section className="card overflow-hidden" aria-labelledby="ap-apps-h" data-testid="applicant-applications">
        <h3 id="ap-apps-h" className="px-4 pt-4 pb-2 text-sm font-semibold text-slate-900">Applications ({a.applications.length})</h3>
        {a.applications.length === 0 ? (
          <EmptyState compact icon={Briefcase} title="No Applications Yet" text={hr && !a.erased ? 'Add them to a vacancy below.' : 'Not applied to any vacancy yet.'} />
        ) : (
          <ul className="divide-y divide-slate-100 border-t border-slate-100">
            {a.applications.map((x) => {
              const isOpen = open.has(x.id)
              return (
                <li key={x.id} id={`app-${x.id}`} className={focus === x.id ? 'ring-2 ring-brand-300 ring-inset' : ''} data-testid="applicant-application">
                  <div className="flex flex-wrap items-center gap-2 px-4 py-2.5">
                    <button type="button" className="p-1 rounded text-slate-500 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" aria-expanded={isOpen}
                      aria-controls={`app-${x.id}-detail`} aria-label={`${isOpen ? 'Hide' : 'Show'} the application for ${x.vacancy_title}`} onClick={() => toggle(x.id)}>
                      {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                    </button>
                    <Link to={`/hiring/vacancies/${x.vacancy_id}`} className="font-medium text-slate-900 hover:text-brand-700 me-auto min-w-0 [overflow-wrap:anywhere]">
                      {x.vacancy_title} <span className="font-mono text-xs text-slate-500" dir="ltr">{x.vacancy_code}</span>
                    </Link>
                    <StatusBadge status={x.stage} />
                    <span className="text-xs tabular-nums text-slate-600" title="Match score">{x.score ?? '—'}</span>
                    <ScreeningBadge screening={x.screening} />
                    {x.hr_reason && <Badge tone="amber">{HR_REASON[x.hr_reason] || x.hr_reason}</Badge>}
                    {x.shortlist?.open && <Badge tone={x.shortlist.overdue ? 'amber' : 'blue'}>With {x.shortlist.manager_name || 'the manager'}{x.shortlist.overdue ? ' · Overdue' : ''}</Badge>}
                    {RANK_LABEL[x.reserve_rank] && <Badge tone="brand">{RANK_LABEL[x.reserve_rank]}</Badge>}
                    {x.regret_sent_at && <Badge>Regret letter sent</Badge>}
                    <span className="text-xs text-slate-500">{fmtDay(x.applied_at)}</span>
                  </div>
                  {isOpen && <div id={`app-${x.id}-detail`}><ApplicationDetail appId={x.id} applicantName={a.name} hr={hr} /></div>}
                </li>
              )
            })}
          </ul>
        )}
        {hr && !a.erased && <div className="p-4 border-t border-slate-100"><AddToVacancy applicant={a} onMade={showApp} /></div>}
      </section>
      {hr && <Notes key={a.updated_at} applicant={a} />}
      {erasing && (
        <ConfirmDialog title={`Delete ${a.name}'s data?`} confirmLabel={erase.isPending ? 'Deleting…' : 'Delete for Good'} danger busy={erase.isPending}
          onConfirm={() => erase.mutate()} onClose={() => { if (confirmDiscard(!!why.trim())) { setErasing(false); setWhy('') } }} testid="applicant-erase-confirm">
          <p>Their name, phone, e-mail, resume and files, parsed details, answers and messages are deleted. <b>This can't be undone.</b></p>
          <p>Their open applications are withdrawn. Only a bare record stays (that someone applied, and when), for the hiring reports and the audit log.</p>
          <div>
            <label className="label" htmlFor="ap-erase-why">Why <span className="font-normal text-slate-400">(for the audit log)</span></label>
            <input id="ap-erase-why" className="input" maxLength={300} value={why} onChange={(e) => setWhy(e.target.value)} placeholder="They asked us to delete it" />
          </div>
        </ConfirmDialog>
      )}
    </div>
  )
}
