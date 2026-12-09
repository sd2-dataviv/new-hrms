import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  ShieldAlert, Loader2, Check, X, Send, FileText, DoorOpen, CalendarClock, MessageSquare, Target, LifeBuoy, Undo2, CheckCircle2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, dueText } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import {
  BackLink, PipStatus, ChoicePicker, PIP_OUTCOME_LABEL, PIP_PROGRESS_LABEL, firstName, usePerfRefresh, focusFirst,
} from '../components/performanceCommon'

/* Phase 15 B: one performance improvement plan.
 *   the manager starts it, HR approves it; a check-in every 2 weeks (what was said, on track / at risk / off track);
 *   at the end the manager sets the outcome (successful / extended / not successful) and HR approves it.
 *   "Not successful" only OFFERS HR to open an exit case (the exit screens do the rest); nothing ends by itself. */

function Decide({ p, path, approveLabel, rejectLabel, testid }) {
  const refresh = usePerfRefresh()
  const [rejecting, setRejecting] = useState(false)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const act = useMutation({
    mutationFn: (yes) => api.post(`/api/performance/pips/${p.id}${path}/${yes ? 'approve' : 'reject'}`, { note: note.trim() || null }).then((r) => r.data),
    onSuccess: (_, yes) => { toast.success(yes ? 'Approved' : 'Sent back to the manager'); setRejecting(false); refresh() },
    onError: (e) => { const r = splitErrors(e, ['note'], 'Could not decide'); setErr(r.fields.note || r.text); toast.error(r.toast); focusFirst([`${testid}-note`]) },
  })
  return (
    <div className="space-y-2" data-testid={testid}>
      {rejecting && (
        <div>
          <label htmlFor={`${testid}-note`} className="label">Why Not? The Manager Sees This</label>
          <input id={`${testid}-note`} className="input min-h-11 sm:min-h-0" maxLength={500} value={note} autoFocus
            onChange={(e) => { setNote(e.target.value); setErr('') }} {...errProps(`${testid}-note`, err)} />
          <FieldError id={`${testid}-note-error`} text={err} />
        </div>
      )}
      {!rejecting && err && <FormError text={err} />}
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        {rejecting ? (
          <>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setRejecting(false)} disabled={act.isPending}>Back</button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" disabled={act.isPending} data-testid={`${testid}-reject-yes`}
              onClick={() => { if (note.trim().length < 3) { setErr('Say why, so the manager knows what to do'); focusFirst([`${testid}-note`]); return } act.mutate(false) }}>
              {act.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} {rejectLabel}
            </button>
          </>
        ) : (
          <>
            <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" onClick={() => setRejecting(true)} disabled={act.isPending} data-testid={`${testid}-reject`}>
              <X size={15} aria-hidden="true" /> {rejectLabel}
            </button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => act.mutate(true)} disabled={act.isPending} data-testid={`${testid}-approve`}>
              {act.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {approveLabel}
            </button>
          </>
        )}
      </div>
    </div>
  )
}

function Checkin({ p }) {
  const refresh = usePerfRefresh()
  const [note, setNote] = useState('')
  const [progress, setProgress] = useState(null)
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`/api/performance/pips/${p.id}/checkins`, { note: note.trim(), progress }).then((r) => r.data),
    onSuccess: () => { toast.success('Check-in saved'); setNote(''); setProgress(null); refresh() },
    onError: (e) => { const r = splitErrors(e, ['note', 'progress'], 'Could not save'); setErrors({ ...r.fields, _: r.text }); toast.error(r.toast); focusFirst([r.fields.note && 'ci-note', r.fields.progress && 'ci-progress-1']) },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (note.trim().length < 5) errs.note = 'What you talked about and how it is going'
    if (!progress) errs.progress = 'On track, at risk or off track'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirst([errs.note && 'ci-note', errs.progress && 'ci-progress-1']); return }
    save.mutate()
  }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="ci-form" aria-labelledby="ci-title">
      <h2 id="ci-title" className="section-title mb-0">Record a Check-in</h2>
      <div>
        <label htmlFor="ci-note" className="label">What You Talked About</label>
        <textarea id="ci-note" rows={3} className="input" maxLength={2000} value={note} disabled={save.isPending}
          onChange={(e) => { setNote(e.target.value); setErrors((x) => ({ ...x, note: undefined })) }} {...errProps('ci-note', errors.note)} />
        <FieldError id="ci-note-error" text={errors.note} />
      </div>
      <div>
        <p className="label">How It Is Going</p>
        <ChoicePicker id="ci-progress" name="Progress" value={progress} options={Object.entries(PIP_PROGRESS_LABEL)} error={errors.progress}
          onChange={(v) => { setProgress(v); setErrors((x) => ({ ...x, progress: undefined })) }} />
        <FieldError id="ci-progress-error" text={errors.progress} />
      </div>
      <FormError text={errors._} />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto" disabled={save.isPending} data-testid="ci-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <MessageSquare size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Check-in'}
        </button>
      </div>
    </form>
  )
}

function Outcome({ p }) {
  const refresh = usePerfRefresh()
  const [outcome, setOutcome] = useState(null)
  const [note, setNote] = useState('')
  const [days, setDays] = useState('30')
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`/api/performance/pips/${p.id}/outcome`, {
      outcome, note: note.trim(), extend_days: outcome === 'extended' ? Number(days) : null,
    }).then((r) => r.data),
    onSuccess: (x) => { toast.success(x.status === 'outcome_pending' ? 'Sent to HR to approve' : 'Saved'); refresh() },
    onError: (e) => {
      const r = splitErrors(e, ['outcome', 'note', 'extend_days'], 'Could not save')
      setErrors({ ...r.fields, _: r.text })
      toast.error(r.toast)
      focusFirst([r.fields.outcome && 'oc-outcome-1', r.fields.note && 'oc-note', r.fields.extend_days && 'oc-days'])
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!outcome) errs.outcome = 'Choose the outcome'
    if (note.trim().length < 10) errs.note = 'Say how it went: HR and the person read this'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirst([errs.outcome && 'oc-outcome-1', errs.note && 'oc-note']); return }
    save.mutate()
  }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="oc-form" aria-labelledby="oc-title">
      <h2 id="oc-title" className="section-title mb-0">The Outcome</h2>
      <p className="text-xs text-slate-500">HR approves it. "Not Successful" doesn't end anything by itself: HR decides what happens next.</p>
      <ChoicePicker id="oc-outcome" name="Outcome" value={outcome} options={Object.entries(PIP_OUTCOME_LABEL)} error={errors.outcome}
        onChange={(v) => { setOutcome(v); setErrors((x) => ({ ...x, outcome: undefined })) }} />
      <FieldError id="oc-outcome-error" text={errors.outcome} />
      {outcome === 'extended' && (
        <div>
          <label htmlFor="oc-days" className="label">How Many More Days</label>
          <input id="oc-days" type="number" inputMode="numeric" min={7} max={90} className="input min-h-11 sm:min-h-0 w-32" value={days}
            onChange={(e) => setDays(e.target.value)} {...errProps('oc-days', errors.extend_days)} />
          <FieldError id="oc-days-error" text={errors.extend_days} />
        </div>
      )}
      <div>
        <label htmlFor="oc-note" className="label">How It Went</label>
        <textarea id="oc-note" rows={3} className="input" maxLength={3000} value={note}
          onChange={(e) => { setNote(e.target.value); setErrors((x) => ({ ...x, note: undefined })) }} {...errProps('oc-note', errors.note)} />
        <FieldError id="oc-note-error" text={errors.note} />
      </div>
      <FormError text={errors._} />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto" disabled={save.isPending} data-testid="oc-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {save.isPending ? 'Sending…' : 'Send to HR'}
        </button>
      </div>
    </form>
  )
}

// "Not successful": HR is OFFERED to open an exit case (POST /api/exits, the same as the Exits screen)
function ExitOffer({ p }) {
  const navigate = useNavigate()
  const offer = p.exit_offer
  const [open, setOpen] = useState(false)
  const [lastDay, setLastDay] = useState(offer?.suggested_last_day || '')
  const [reason, setReason] = useState(offer?.reason || '')
  const [errors, setErrors] = useState({})
  const start = useMutation({
    mutationFn: () => api.post('/api/exits', { employee_id: offer.employee_id, kind: offer.kind, last_day: lastDay, reason: reason.trim() || null }).then((r) => r.data),
    onSuccess: (x) => { toast.success('Exit case opened'); navigate(`/exits/${x.id}`) },
    onError: (e) => { const r = splitErrors(e, ['last_day', 'reason'], 'Could not open the exit case'); setErrors({ ...r.fields, _: r.text }); toast.error(r.toast); focusFirst([r.fields.last_day && 'xo-last', r.fields.reason && 'xo-reason']) },
  })
  if (!offer) return null
  if (offer.open_exit_id) {
    return <Link to={`/exits/${offer.open_exit_id}`} className="card p-3 text-sm text-brand-700 flex items-center gap-2 min-h-11" data-testid="xo-open-link"><DoorOpen size={15} aria-hidden="true" /> An exit case is open: see it</Link>
  }
  return (
    <section className="card p-4 space-y-3 border-amber-200" aria-labelledby="xo-title" data-testid="xo">
      <h2 id="xo-title" className="section-title mb-0 flex items-center gap-1.5"><DoorOpen size={15} className="text-amber-700" aria-hidden="true" /> Open an Exit Case?</h2>
      <p className="text-sm text-slate-700">The plan was not successful. Nothing has changed for {firstName(p.employee?.name)}: they are still employed. If you decide they should leave, open the exit case here (it starts the notice, the clearance and the settlement).</p>
      {!open ? (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto" onClick={() => setOpen(true)} data-testid="xo-start">Open an Exit Case…</button>
      ) : (
        <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (!lastDay) { setErrors({ last_day: 'Pick their last working day' }); focusFirst(['xo-last']); return } start.mutate() }}>
          <div>
            <label htmlFor="xo-last" className="label">Last Working Day (With the Notice: {fmtDay(offer.suggested_last_day)})</label>
            <input id="xo-last" type="date" className="input min-h-11 sm:min-h-0" value={lastDay} onChange={(e) => { setLastDay(e.target.value); setErrors({}) }} {...errProps('xo-last', errors.last_day)} />
            <FieldError id="xo-last-error" text={errors.last_day} />
          </div>
          <div>
            <label htmlFor="xo-reason" className="label">Reason</label>
            <textarea id="xo-reason" rows={2} className="input" maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} {...errProps('xo-reason', errors.reason)} />
            <FieldError id="xo-reason-error" text={errors.reason} />
          </div>
          <FormError text={errors._} />
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen(false)} disabled={start.isPending}>Not Now</button>
            <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" disabled={start.isPending} data-testid="xo-yes">
              {start.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <DoorOpen size={15} aria-hidden="true" />} Open the Exit
            </button>
          </div>
        </form>
      )}
    </section>
  )
}

export default function PipPage() {
  const { id } = useParams()
  const refresh = usePerfRefresh()
  const q = useQuery({ queryKey: ['perf-pip', id], queryFn: () => api.get(`/api/performance/pips/${id}`).then((r) => r.data) })
  const letter = useMutation({
    mutationFn: () => api.post(`/api/performance/pips/${id}/letter`).then((r) => r.data),
    onSuccess: () => { toast.success('The letter is made, signed and in their documents'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not make the letter').toast),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <div className="max-w-3xl space-y-3"><BackLink to="/performance">Performance</BackLink><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the plan" testId="pip-load-error" /></div>
  const p = q.data
  const self = p.role === 'self'
  return (
    <div className="space-y-4 max-w-3xl" data-testid="pip-page">
      <BackLink to={self ? '/performance' : '/performance?tab=team'}>Performance</BackLink>
      <div className="flex flex-wrap items-start gap-2">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2 break-words"><ShieldAlert size={22} className="text-brand-600 shrink-0" aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{self ? 'My Improvement Plan' : `Improvement Plan: ${p.employee?.name}`}</span></h1>
          <p className="page-subtitle">{p.length_days} days{p.extended_days ? ` + ${p.extended_days} extended` : ''}{p.start_date ? ` · ${fmtDay(p.start_date)} – ${fmtDay(p.end_date)}` : ' · starts when HR approves'}{p.manager ? ` · ${p.manager.name}` : ''}</p>
        </div>
        <PipStatus status={p.status} outcome={p.outcome} testid="pip-status" />
      </div>
      <section className="card p-4 space-y-3" aria-label="The plan">
        <div><p className="text-xs font-semibold text-slate-500">Why</p><p className="text-sm whitespace-pre-wrap break-words" dir="auto">{p.reason}</p></div>
        <div>
          <p className="text-xs font-semibold text-slate-500 flex items-center gap-1"><Target size={12} aria-hidden="true" /> Goals to reach</p>
          <ul className="list-disc ps-5 text-sm space-y-0.5">{p.goals.map((g, i) => <li key={i} className="break-words" dir="auto">{g.text}</li>)}</ul>
        </div>
        {p.support && <div><p className="text-xs font-semibold text-slate-500 flex items-center gap-1"><LifeBuoy size={12} aria-hidden="true" /> Support</p><p className="text-sm break-words" dir="auto">{p.support}</p></div>}
        {p.next_checkin && <p className="text-sm flex items-center gap-1.5" data-testid="pip-next"><CalendarClock size={14} className="text-brand-600" aria-hidden="true" /> Next check-in {fmtDay(p.next_checkin)} ({dueText(p.next_checkin)})</p>}
        {p.hr_note && <p className="text-xs text-slate-600">HR: {p.hr_note}</p>}
        {p.status === 'outcome_pending' && <p className="text-sm text-violet-800">Proposed outcome: <strong>{PIP_OUTCOME_LABEL[p.outcome]}</strong>{p.outcome_extend_days ? ` (+${p.outcome_extend_days} days)` : ''}. {p.outcome_note}</p>}
        {p.status === 'closed' && <p className="text-sm" data-testid="pip-outcome"><CheckCircle2 size={14} className="inline -mt-0.5 me-1 text-slate-600" aria-hidden="true" />Outcome: <strong>{PIP_OUTCOME_LABEL[p.outcome]}</strong>. {p.outcome_note}</p>}
        {p.form_id && !self && <Link to={`/performance/forms/${p.form_id}`} className="text-sm text-brand-700 hover:underline inline-flex min-h-11 sm:min-h-0 items-center">The Review It Came From</Link>}
      </section>
      {p.can.approve && <section className="card p-4" aria-label="HR's decision"><p className="text-sm mb-2">Approve the plan? It starts today and runs {p.length_days} days.</p><Decide p={p} path="" approveLabel="Approve" rejectLabel="Not Approved" testid="pip-decide" /></section>}
      {p.can.decide_outcome && <section className="card p-4" aria-label="HR's decision on the outcome"><p className="text-sm mb-2">Approve the outcome?</p><Decide p={p} path="/outcome" approveLabel="Approve Outcome" rejectLabel="Send Back" testid="pip-outcome-decide" /></section>}
      <ExitOffer p={p} />
      {(p.checkins || []).length > 0 && (
        <section className="card p-4" aria-labelledby="pip-ci-title">
          <h2 id="pip-ci-title" className="section-title">Check-ins</h2>
          <ol className="space-y-2" data-testid="pip-checkins">
            {p.checkins.map((c, i) => (
              <li key={i} className="text-sm border-s-2 border-slate-200 ps-3">
                <p className="text-xs text-slate-500">{fmtDay(c.on)} · {c.by_name}
                  {c.kind === 'checkin' && c.progress && <span className="ms-1 font-semibold text-slate-700">· {PIP_PROGRESS_LABEL[c.progress]}</span>}
                  {c.kind === 'extended' && <span className="ms-1 font-semibold text-slate-700">· extended by {c.days} days</span>}
                  {c.kind === 'sent_back' && <span className="ms-1 font-semibold text-slate-700">· HR sent the outcome back</span>}</p>
                {c.note && <p className="break-words whitespace-pre-wrap" dir="auto">{c.note}</p>}
              </li>
            ))}
          </ol>
        </section>
      )}
      {p.can.checkin && <Checkin p={p} />}
      {p.can.outcome && <Outcome p={p} />}
      {p.can.letter && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto" onClick={() => letter.mutate()} disabled={letter.isPending} data-testid="pip-letter">
          {letter.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />} {p.letter_document_id ? 'Make the Letter Again' : 'Make the PIP Letter'}
        </button>
      )}
    </div>
  )
}
