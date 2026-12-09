import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, DoorOpen, Loader2, Send, Undo2, AlertTriangle, CheckCircle2, MessageSquare, FileText, Wallet, Pencil, ClipboardList, Package } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { FieldError, errProps, fmtDay, fmtWhen, todayIso, daysBetween } from '../components/journeyCommon'
import { FormError } from '../components/expenseCommon'
import { checkForm, focusFirstError } from '../services/validate'
import {
  useExitMeta, ExitStatusBadge, ExitTimeline, SettlementStatement, OPEN_STATUSES, RATING_KEYS, shortfallText,
} from '../components/exitCommon'

/* Phase 13: my exit (any signed-in employee), reached from a discreet "Leaving the company?" link.
 *   no open exit: the resignation form (the notice and the earliest last day first), then "Are you sure?"
 *   an open exit: where it is, the dates, the manager's note, withdraw (until HR approves), the exit interview
 * The server checks every rule again (one open resignation, no past last day, ...). */

function useSetMyExit() {
  const qc = useQueryClient()
  return (exit) => {
    qc.setQueryData(['my-exit'], (old) => (old ? { ...old, exit } : old))
    qc.invalidateQueries({ queryKey: ['my-exit'] })
    for (const key of [['exits'], ['inbox'], ['inbox-count']]) qc.invalidateQueries({ queryKey: key })
  }
}

/* ─────────────────────────────────────────────────────────────── resign */

function ResignForm({ me, labels, reasons }) {
  const setExit = useSetMyExit()
  const earliest = me.earliest_last_day
  const today = me.today || todayIso()
  const [code, setCode] = useState('')
  const [reason, setReason] = useState('')
  const [day, setDay] = useState(earliest || '')
  const [step, setStep] = useState('form')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  // a past day gets its own error; the "days before your notice ends" hint would only confuse
  const early = day && earliest && day >= today && day < earliest ? daysBetween(day, earliest) : 0
  // the server takes at most 180 days after the notice ends
  const latest = earliest ? new Date(Date.parse(`${earliest}T00:00:00Z`) + 180 * 864e5).toISOString().slice(0, 10) : undefined
  const send = useMutation({
    mutationFn: (body) => api.post('/api/exits/resign', body).then((r) => r.data),
    onSuccess: (data) => { setExit(data); toast.success('Resignation sent. Your manager and HR have been told.') },
    onError: (e) => {
      const fe = fieldErrors(e)
      const text = errorText(e, 'Could not send your resignation')
      const shown = ['reason_code', 'reason', 'requested_last_day']
      setErrors(fe)
      setError(Object.keys(fe).length && Object.keys(fe).every((k) => shown.includes(k)) ? '' : text)
      if (Object.keys(fe).length) { setStep('form'); focusFirstError() }
      toast.error(text)
    },
  })
  const next = (e) => {
    e.preventDefault()
    // ResignIn: reason up to 2000; the day not in the past (empty = the earliest by the notice)
    const errs = checkForm({ reason, requested_last_day: day }, {
      reason: { max: 2000, label: 'Reason' },
      requested_last_day: { minDate: today, minDateText: "The last day can't be in the past.",
        maxDate: latest, maxDateText: latest ? `At most 180 days after your notice ends (${fmtDay(latest)})` : undefined },
    })
    if (!code && reason.trim().length < 5) {
      if (reason.trim()) errs.reason = errs.reason || 'Write a little more (5+ characters).'
      else errs.reason_code = 'Choose a reason or write one.'
    } else if (code === 'other' && reason.trim().length < 5) {
      errs.reason = errs.reason || 'Say what the other reason is (5+ characters).'
    }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    setStep('confirm')
  }
  const body = { reason_code: code || null, reason: reason.trim() || null, requested_last_day: day || null }

  if (step === 'confirm') {
    return (
      <section className="card p-4 sm:p-5 space-y-3 border-amber-200" data-testid="rs-confirm" role="alertdialog" aria-labelledby="rs-confirm-title" aria-describedby="rs-confirm-text">
        <h2 id="rs-confirm-title" className="text-base font-semibold text-slate-900">Are you sure?</h2>
        <p id="rs-confirm-text" className="text-sm text-slate-700">Your manager and HR will be told. You can withdraw it until HR approves it.</p>
        <dl className="rounded-lg bg-slate-50 px-3 py-2 text-sm space-y-1">
          <div className="flex flex-wrap gap-x-2"><dt className="text-slate-500">Last day you would like:</dt><dd className="font-medium text-slate-900">{fmtDay(day || earliest)}</dd></div>
          {code && <div className="flex flex-wrap gap-x-2"><dt className="text-slate-500">Reason:</dt><dd className="text-slate-900">{labels.reasons[code] || code}</dd></div>}
          {reason.trim() && <div><dt className="sr-only">In your words</dt><dd className="text-slate-700 whitespace-pre-line break-words">“{reason.trim()}”</dd></div>}
        </dl>
        <FormError text={error} testid="rs-error" />
        <div className="flex flex-col-reverse sm:flex-row gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStep('form')} disabled={send.isPending} data-testid="rs-back">
            <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Go Back
          </button>
          <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={send.isPending}
            onClick={() => send.mutate(body)} data-testid="rs-send" autoFocus>
            {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Yes, Send My Resignation'}
          </button>
        </div>
      </section>
    )
  }

  return (
    <form className="card p-4 sm:p-5 space-y-4" onSubmit={next} noValidate data-testid="rs-form" aria-labelledby="rs-title">
      <div>
        <h2 id="rs-title" className="text-base font-semibold text-slate-900">Resign</h2>
        <p className="text-sm text-slate-700 mt-1 rounded-lg bg-sky-50 px-3 py-2" data-testid="rs-notice">
          Your notice period is <b>{me.notice_days} days</b>; the earliest last day is <b>{fmtDay(earliest)}</b>.
        </p>
      </div>
      <div>
        <label htmlFor="rs-reason-code" className="label">Main Reason <span className="font-normal text-slate-400">(or write one below)</span></label>
        <select id="rs-reason-code" className="input min-h-11 sm:min-h-0" value={code} onChange={(e) => { setCode(e.target.value); setErrors((er) => ({ ...er, reason_code: undefined })) }}
          {...errProps('rs-reason-code', errors.reason_code)}>
          <option value="">Choose a reason</option>
          {reasons.map((k) => <option key={k} value={k}>{labels.reasons[k] || k}</option>)}
        </select>
        <FieldError id="rs-reason-code-error" text={errors.reason_code} />
      </div>
      <div>
        <label htmlFor="rs-reason" className="label">In Your Words <span className="font-normal text-slate-400">(your manager does not see this)</span></label>
        <textarea id="rs-reason" rows={3} className="input" maxLength={2000} value={reason} onChange={(e) => { setReason(e.target.value); setErrors((er) => ({ ...er, reason: undefined })) }} {...errProps('rs-reason', errors.reason)} />
        <FieldError id="rs-reason-error" text={errors.reason} />
      </div>
      <div className="max-w-xs">
        <label htmlFor="rs-last-day" className="label">Last Day You Would Like <span className="font-normal text-slate-400">(empty = the earliest)</span></label>
        <input id="rs-last-day" type="date" className="input min-h-11 sm:min-h-0" min={today} max={latest} value={day}
          onChange={(e) => { setDay(e.target.value); setErrors((er) => ({ ...er, requested_last_day: undefined })) }} {...errProps('rs-last-day', errors.requested_last_day)} />
        <FieldError id="rs-last-day-error" text={errors.requested_last_day} />
      </div>
      {early > 0 && (
        <p className="text-sm text-amber-900 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 flex items-start gap-1.5" data-testid="rs-early">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>That is {early} day{early === 1 ? '' : 's'} before your notice ends. HR decides whether to waive them or recover them from your final pay.</span>
        </p>
      )}
      <FormError text={error} testid="rs-form-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <Link to="/dashboard" className="btn-secondary min-h-11 sm:min-h-0 justify-center">Cancel</Link>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" data-testid="rs-continue">Continue</button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── my exit */

function Withdraw({ x }) {
  const setExit = useSetMyExit()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const withdraw = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/withdraw`, body).then((r) => r.data),
    onSuccess: (data) => { setExit(data); setOpen(false); toast.success('Your resignation is withdrawn') },
    onError: (e) => { const text = errorText(e, 'Could not withdraw it'); setError(fieldErrors(e).note || text); toast.error(text) },
  })
  if (!open) {
    return (
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" data-testid="my-exit-withdraw" onClick={() => { setError(''); setOpen(true) }}>
        <Undo2 size={15} aria-hidden="true" /> Withdraw My Resignation
      </button>
    )
  }
  return (
    <form className="rounded-lg border border-slate-300 bg-slate-50 p-3 space-y-2" noValidate data-testid="my-exit-withdraw-confirm"
      onSubmit={(e) => { e.preventDefault(); setError(''); withdraw.mutate({ note: note.trim() || null }) }}>
      <p className="text-sm font-medium text-slate-900">Withdraw your resignation? You stay on as before; your manager and HR are told.</p>
      <label htmlFor="my-withdraw-note" className="label">Why <span className="font-normal text-slate-400">(optional)</span></label>
      <input id="my-withdraw-note" className="input min-h-11 sm:min-h-0" maxLength={300} autoFocus value={note} disabled={withdraw.isPending}
        onChange={(e) => { setNote(e.target.value); setError('') }} onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }} {...errProps('my-withdraw-note', error)} />
      <FieldError id="my-withdraw-note-error" text={error} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>Keep It</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={withdraw.isPending} data-testid="my-exit-withdraw-yes">
          {withdraw.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} Yes, Withdraw It
        </button>
      </div>
    </form>
  )
}

function StatusCard({ x, labels }) {
  const before = x.status === 'requested' || x.status === 'acknowledged'
  const resign = x.kind === 'resignation'
  const rows = [
    ['You asked for', resign && x.requested_last_day ? fmtDay(x.requested_last_day) : null, 'my-exit-requested'],
    ['Earliest by your notice', resign && x.earliest_last_day ? `${fmtDay(x.earliest_last_day)} (${x.notice_days} days)` : null, 'my-exit-earliest'],
    ['Your manager proposes', x.manager_last_day ? fmtDay(x.manager_last_day) : null, 'my-exit-manager-day'],
    ['Your last working day', x.last_day ? `${fmtDay(x.last_day)} (agreed by HR)` : 'HR has not set it yet', 'my-exit-last-day'],
    ['Notice short by', resign && x.shortfall_days ? shortfallText(x) : null, 'my-exit-shortfall'],
  ].filter(([, v]) => v)
  return (
    <section className="card p-4 sm:p-5 space-y-3" data-testid="my-exit" aria-labelledby="my-exit-title">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="my-exit-title" className="text-base font-semibold text-slate-900 me-auto">{resign ? 'Your Resignation' : labels.kinds[x.kind] || 'Your Exit'}</h2>
        <ExitStatusBadge status={x.status} testid="my-exit-status" />
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {rows.map(([k, v, tid]) => (
          <div key={k} className="min-w-0"><dt className="text-xs text-slate-500">{k}</dt><dd className="text-slate-900 break-words" data-testid={tid}>{v}</dd></div>
        ))}
      </dl>
      {x.manager_note && (
        <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="my-exit-manager-note">
          <p className="text-xs text-slate-500">{x.manager?.name || 'Your manager'} wrote</p>
          <p className="text-slate-800 whitespace-pre-line break-words">“{x.manager_note}”</p>
        </div>
      )}
      {x.clearance?.total > 0 && (
        <p className="text-sm text-slate-700 flex items-center gap-1.5" data-testid="my-exit-clearance">
          <ClipboardList size={14} aria-hidden="true" /> Clearance: {x.clearance.done ? 'all done' : `${x.clearance.open} of ${x.clearance.total} still open`}
        </p>
      )}
      {x.assets?.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 space-y-1.5" data-testid="my-exit-assets">
          <p className="text-sm font-medium text-slate-900 flex items-center gap-1.5"><Package size={15} className="text-amber-700" aria-hidden="true" /> Give these back before your last day</p>
          <ul className="text-sm text-slate-800 space-y-0.5">
            {x.assets.map((a) => (
              <li key={a.id} className="flex flex-wrap gap-x-2" data-testid={`my-exit-asset-${a.id}`}>
                <span className="font-mono" dir="ltr">{a.tag}</span> <span className="min-w-0 break-words">{a.name}</span>
                {a.status === 'lost' && <span className="text-xs font-semibold text-red-700">(reported lost)</span>}
              </li>
            ))}
          </ul>
          <p className="text-xs text-slate-600">Not returned: its value may be taken from your full & final. <Link to="/my-assets" className="font-medium text-brand-700 underline">My Assets</Link></p>
        </div>
      )}
      {x.status === 'approved' && (
        <p className="text-sm text-slate-600 rounded-lg bg-sky-50 px-3 py-2" data-testid="my-exit-next">
          Your sign-in works until the end of your last day. After that you can still download your payslips and letters for a while.
          Return your ID card, tools and PPE before you go.
        </p>
      )}
      {before ? <Withdraw x={x} /> : x.status === 'approved' && resign ? (
        <p className="text-xs text-slate-500">HR has approved it, so it can't be withdrawn here any more. Talk to HR if you want to stay.</p>
      ) : null}
      <div className="pt-1">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-2">Steps</h3>
        <ExitTimeline x={x} testid="my-exit-timeline" fmtWhen={fmtWhen} />
      </div>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the exit interview */

function Rating({ k, label, value, onChange, error, disabled }) {
  const id = `iv-rate-${k}`
  return (
    <fieldset id={id} className="min-w-0" {...(error ? { 'aria-describedby': `${id}-error` } : {})}>
      <legend className="text-sm text-slate-800 mb-1">{label}</legend>
      <div className="flex flex-wrap items-center gap-1.5">
        {[1, 2, 3, 4, 5].map((n) => (
          <div key={n}>
            <input type="radio" id={`${id}-${n}`} name={id} value={n} checked={Number(value) === n} disabled={disabled}
              onChange={() => onChange(n)} className="peer sr-only" />
            <label htmlFor={`${id}-${n}`} aria-label={`${label}: ${n} of 5`}
              className="inline-flex items-center justify-center h-11 w-11 sm:h-9 sm:w-9 rounded-full border border-slate-200 bg-white text-sm font-medium text-slate-700 cursor-pointer hover:border-brand-400 peer-checked:bg-brand-600 peer-checked:border-brand-600 peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500">
              {n}
            </label>
          </div>
        ))}
        {value ? (
          <button type="button" className="ms-1 text-xs text-slate-500 hover:text-slate-800 underline min-h-11 sm:min-h-0" onClick={() => onChange(null)} disabled={disabled}
            aria-label={`Clear the rating for ${label}`}>Clear</button>
        ) : null}
      </div>
      <FieldError id={`${id}-error`} text={error} />
    </fieldset>
  )
}

function InterviewForm({ x, labels, reasons }) {
  const setExit = useSetMyExit()
  const iv = x.interview
  const [editing, setEditing] = useState(!iv)
  const [main, setMain] = useState(iv?.main_reason || x.reason_code || '')
  const [ratings, setRatings] = useState(() => ({ ...(iv?.ratings || {}) }))
  const [back, setBack] = useState(iv?.would_return === true ? 'yes' : iv?.would_return === false ? 'no' : '')
  const [comments, setComments] = useState(iv?.comments || '')
  const [anonymous, setAnonymous] = useState(!!iv?.anonymous)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const send = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/interview`, body).then((r) => r.data),
    onSuccess: (data) => { setExit(data); setEditing(false); setErrors({}); setError(''); toast.success('Thank you for your answers') },
    onError: (e) => {
      const fe = fieldErrors(e)
      const text = errorText(e, 'Could not send your answers')
      const shown = (k) => k === 'main_reason' || k === 'comments' || k.startsWith('ratings.')
      setErrors(fe)
      setError(Object.keys(fe).length && Object.keys(fe).every(shown) ? '' : text)
      toast.error(text)
      focusFirstError()
    },
  })
  if (!editing && iv) {
    return (
      <section className="card p-4 sm:p-5 space-y-2" data-testid="iv-thanks" aria-labelledby="iv-thanks-title">
        <h2 id="iv-thanks-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><CheckCircle2 size={18} className="text-emerald-600" aria-hidden="true" /> Thank You</h2>
        <p className="text-sm text-slate-600">
          Your exit interview was sent{iv.at ? ` ${fmtWhen(iv.at)}` : ''}. {iv.anonymous ? 'It is anonymous: HR sees it only in totals.' : 'HR can read it; your manager can not.'}
        </p>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(true)} data-testid="iv-edit">
          <Pencil size={15} aria-hidden="true" /> Change My Answers
        </button>
      </section>
    )
  }
  const submit = (e) => {
    e.preventDefault()
    // InterviewIn: comments up to 2000
    const errs = checkForm({ comments }, { comments: { max: 2000, label: 'Comments' } })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const r = Object.fromEntries(RATING_KEYS.filter((k) => ratings[k]).map((k) => [k, Number(ratings[k])]))
    send.mutate({
      main_reason: main || null, ratings: r, would_return: back === 'yes' ? true : back === 'no' ? false : null,
      comments: comments.trim() || null, anonymous,
    })
  }
  return (
    <form className="card p-4 sm:p-5 space-y-4" onSubmit={submit} noValidate data-testid="iv-form" aria-labelledby="iv-title">
      <div>
        <h2 id="iv-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><MessageSquare size={18} className="text-brand-600" aria-hidden="true" /> Exit Interview</h2>
        <p className="text-sm text-slate-500 mt-0.5">Optional, a minute or two. It helps us keep good people. Your manager never sees your answers.</p>
      </div>
      <div>
        <label htmlFor="iv-main" className="label">The Main Reason You Are Leaving</label>
        <select id="iv-main" className="input min-h-11 sm:min-h-0" value={main} disabled={send.isPending}
          onChange={(e) => { setMain(e.target.value); setErrors((er) => ({ ...er, main_reason: undefined })) }} {...errProps('iv-main', errors.main_reason)}>
          <option value="">Choose a reason</option>
          {reasons.map((k) => <option key={k} value={k}>{labels.reasons[k] || k}</option>)}
        </select>
        <FieldError id="iv-main-error" text={errors.main_reason} />
      </div>
      <div className="space-y-3">
        <p className="text-xs text-slate-500">How was it? 1 = poor, 5 = very good. Skip any you like.</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {RATING_KEYS.map((k) => (
            <Rating key={k} k={k} label={labels.ratings[k] || k} value={ratings[k]} disabled={send.isPending} error={errors[`ratings.${k}`]}
              onChange={(n) => { setRatings((r) => ({ ...r, [k]: n })); setErrors((er) => ({ ...er, [`ratings.${k}`]: undefined })) }} />
          ))}
        </div>
      </div>
      <div className="max-w-xs">
        <label htmlFor="iv-return" className="label">Would You Come Back To Work Here?</label>
        <select id="iv-return" className="input min-h-11 sm:min-h-0" value={back} disabled={send.isPending} onChange={(e) => setBack(e.target.value)}>
          <option value="">Rather not say</option>
          <option value="yes">Yes</option>
          <option value="no">No</option>
        </select>
      </div>
      <div>
        <label htmlFor="iv-comments" className="label">Anything Else <span className="font-normal text-slate-400">(optional)</span></label>
        <textarea id="iv-comments" rows={3} className="input" maxLength={2000} value={comments} disabled={send.isPending}
          onChange={(e) => { setComments(e.target.value); setErrors((er) => ({ ...er, comments: undefined })) }} {...errProps('iv-comments', errors.comments)} />
        <FieldError id="iv-comments-error" text={errors.comments} />
      </div>
      <label htmlFor="iv-anonymous" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
        <input id="iv-anonymous" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={anonymous}
          disabled={send.isPending} onChange={(e) => setAnonymous(e.target.checked)} />
        <span>Keep my answers anonymous: HR sees them only in totals</span>
      </label>
      <FormError text={error} testid="iv-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        {iv && <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setEditing(false)}>Cancel</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={send.isPending} data-testid="iv-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Send'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function MyExit() {
  const { labels, reasons } = useExitMeta()
  const q = useQuery({ queryKey: ['my-exit'], queryFn: () => api.get('/api/exits/me').then((r) => r.data) })
  const me = q.data
  const x = me?.exit
  const open = x && OPEN_STATUSES.includes(x.status)
  return (
    <div className="space-y-4 max-w-3xl" data-testid="my-exit-page">
      <Link to="/dashboard" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
        <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Dashboard
      </Link>
      <div>
        <h1 className="page-title flex items-center gap-2"><DoorOpen size={22} className="text-brand-600" aria-hidden="true" /> Leaving the Company</h1>
        <p className="text-sm text-slate-500 mt-0.5">Your resignation, your notice and your last day, in one place.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your exit" testId="my-exit-load-error" />
      ) : open ? (
        <>
          <StatusCard x={x} labels={labels} />
          <InterviewForm key={x.id} x={x} labels={labels} reasons={reasons} />
          {(x.letters?.relieving || x.letters?.experience) && (
            <p className="text-sm text-slate-700 card p-4 flex items-center gap-2 min-w-0" data-testid="my-exit-letters">
              <FileText size={16} className="text-brand-600 shrink-0" aria-hidden="true" />
              <span>Your relieving and experience letters are ready under <Link to="/documents" className="font-medium text-brand-700 underline">Documents</Link>.</span>
            </p>
          )}
          {x.settlement && (
            <section className="card p-4 sm:p-5 space-y-2" aria-labelledby="my-fnf-title">
              <h2 id="my-fnf-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><Wallet size={18} className="text-brand-600" aria-hidden="true" /> Your Full & Final</h2>
              <SettlementStatement s={x.settlement} testid="my-exit-fnf" />
            </section>
          )}
        </>
      ) : x?.status === 'completed' ? (
        <div className="card p-5" data-testid="my-exit-done">
          <p className="font-medium text-slate-900">You left on {fmtDay(x.last_day)}.</p>
          <p className="text-sm text-slate-500">Your payslips and letters stay under Payroll and Documents.</p>
        </div>
      ) : (
        <>
          {x && (x.status === 'withdrawn' || x.status === 'rejected') && (
            <p className="text-sm text-slate-600 rounded-lg bg-slate-50 px-3 py-2" data-testid="my-exit-previous">
              Your earlier resignation{x.created_at ? ` (${fmtDay(x.created_at)})` : ''} was {x.status}{x.closed_note ? `: “${x.closed_note}”` : '.'}
            </p>
          )}
          <ResignForm me={me} labels={labels} reasons={reasons} />
        </>
      )}
    </div>
  )
}
