import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, Download, Loader2, Check, X, Undo2, Info, UserCog, Clock, FileQuestion, Plus, Send } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { FieldError, errProps, fmtDay, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import { useConsentStatus } from '../components/ConsentGate'
import { errorCode, errorText } from '../services/errors'
import { checkField, confirmDiscard, focusFirstError } from '../services/validate'

/* Phase 17 C: my privacy (everyone, phone first). The notice I agreed to and when; withdraw an optional
 * choice (WhatsApp, the directory phone) or attendance by face and location (HR then offers a PIN or kiosk);
 * download everything held about me (a ZIP, a few times a day). Corrections go through My profile.
 * §77: my data requests to HR (see, correct, delete, stop a use), each with the day HR answers by. */

function PurposeRow({ p, record, version, onChanged }) {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const [error, setError] = useState('')
  const withdrawn = record?.withdrawn?.[p.key]
  const agreed = p.required ? !withdrawn : (record?.purposes || []).includes(p.key)
  const sameVersion = record?.version === version
  const done = () => { qc.invalidateQueries({ queryKey: ['privacy-me'] }); qc.invalidateQueries({ queryKey: ['profile-me'] }); onChanged?.() }
  const withdraw = useMutation({
    mutationFn: () => api.post('/api/privacy/me/withdraw', { purpose: p.key }).then((r) => r.data),
    onSuccess: () => { toast.success(p.key === 'attendance' ? 'Withdrawn. HR will offer you another way to punch.' : 'Withdrawn'); setConfirm(false); done() },
    onError: (e) => { const r = splitErrors(e, [], 'Could not withdraw it'); setError(r.toast); toast.error(r.toast) },
  })
  const agree = useMutation({
    mutationFn: () => api.post('/api/privacy/me/accept', {
      version, purposes: [...new Set([...(record?.purposes || []), ...(p.required ? [] : [p.key])])],
    }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); done() },
    onError: (e) => { const r = splitErrors(e, [], 'Could not save it'); setError(r.toast); toast.error(r.toast) },
  })
  const canWithdraw = agreed && p.withdrawable !== false && sameVersion
  return (
    <li className="p-4 space-y-2" data-testid={`pv-purpose-${p.key}`}>
      <div className="flex flex-wrap items-start gap-2">
        <span className="min-w-0 flex-1 text-sm text-slate-900 break-words" dir="auto">{p.label}</span>
        {agreed ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700" data-testid={`pv-state-${p.key}`}>
            <Check size={12} aria-hidden="true" /> {p.required ? 'In use' : 'Agreed'}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600" data-testid={`pv-state-${p.key}`}>
            <X size={12} aria-hidden="true" /> {withdrawn ? `Withdrawn ${fmtDay(withdrawn)}` : 'Not chosen'}
          </span>
        )}
      </div>
      <p className="text-xs text-slate-500">
        {p.required ? (p.withdrawable === false ? 'Needed while you work here (the law requires it).' : 'Needed for your work; you may withdraw it, and HR will offer another way.') : 'Optional: your choice.'}
      </p>
      {canWithdraw && !confirm && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => setConfirm(true)} data-testid={`pv-withdraw-${p.key}`}>
          <Undo2 size={14} aria-hidden="true" /> Withdraw
        </button>
      )}
      {confirm && (
        <div className="rounded-lg bg-amber-50 p-3 space-y-2" role="group" aria-label={`Withdraw: ${p.label}`}>
          <p className="text-sm text-amber-900">
            {p.key === 'attendance' ? 'HR will be told to offer you a PIN or kiosk punch instead of face and location.' : 'This stops from today. You can agree again later.'}
          </p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => withdraw.mutate()} disabled={withdraw.isPending}
              data-testid={`pv-withdraw-yes-${p.key}`}>
              {withdraw.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Undo2 size={14} aria-hidden="true" />} Yes, Withdraw
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirm(false)}>
              <X size={14} aria-hidden="true" /> Keep It
            </button>
          </div>
        </div>
      )}
      {!agreed && sameVersion && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => agree.mutate()} disabled={agree.isPending} data-testid={`pv-agree-${p.key}`}>
          {agree.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />} Agree to This
        </button>
      )}
      <FormError text={error} testid={`pv-error-${p.key}`} />
    </li>
  )
}

function DownloadMyData({ left, nextAt }) {
  const qc = useQueryClient()
  const [error, setError] = useState('')
  const dl = useMutation({
    // no automatic retry: each request counts against the 3 in 24 hours
    mutationFn: () => api.get('/api/privacy/me/export', { responseType: 'blob', __noRetry: true }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['privacy-me'] }),
    onSuccess: (r) => {
      const cd = r.headers?.['content-disposition'] || ''
      const name = (cd.match(/filename="([^"]+)"/) || [])[1] || 'my-data.zip'
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
      toast.success('Your data is downloading')
      setError('')
    },
    onError: async (e) => { const t = await blobError(e, 'Could not prepare your data'); setError(t); toast.error(t) },
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="pv-dl-title" data-testid="pv-download">
      <h2 id="pv-dl-title" className="font-semibold text-slate-900 flex items-center gap-1.5"><Download size={16} aria-hidden="true" /> Download My Data</h2>
      <p className="text-sm text-slate-600">A ZIP of everything held about you: your record, attendance, leave, payslips, requests and your documents.</p>
      <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => dl.mutate()} disabled={dl.isPending || left === 0}
        data-testid="pv-download-btn">
        {dl.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />}
        {dl.isPending ? 'Preparing…' : 'Download (ZIP)'}
      </button>
      <p className="text-xs text-slate-500" data-testid="pv-left">
        <Clock size={12} className="inline me-1" aria-hidden="true" />
        {left === 0
          ? (nextAt ? `You have used your 3 downloads for 24 hours. The next one opens on ${fmtWhen(nextAt)}.` : 'You have used your 3 downloads for 24 hours.')
          : `${left ?? 3} of 3 left in 24 hours`}
      </p>
      <FormError text={error} testid="pv-download-error" />
    </section>
  )
}

// §77 [kind, label, one line]: the server's MyRequestIn kinds, in plain words
const REQUEST_KINDS = [
  ['access', 'See My Data', 'A copy of what the company holds about you and how it is used. Download My Data above gives most of it at once.'],
  ['correction', 'Correct My Data', 'Something held about you is wrong. Your contact and bank details are quicker in My Profile.'],
  ['deletion', 'Delete My Data', 'Remove data that is not needed any more. Pay and legal records are kept as long as the law asks.'],
  ['objection', 'Stop a Use of My Data', 'You do not want your data used for something, such as the staff directory.'],
  ['other', 'Something Else', 'Any other question about your personal data.'],
]
const KIND_LABEL = Object.fromEntries(REQUEST_KINDS.map(([k, label]) => [k, label]))
const REQUEST_STATUS = { open: ['Waiting for HR', 'bg-amber-50 text-amber-800'], in_progress: ['HR Is Working on It', 'bg-brand-50 text-brand-700'],
  done: ['Done', 'bg-emerald-50 text-emerald-700'], refused: ['Refused', 'bg-slate-100 text-slate-700'] }
const isOpenRequest = (r) => r.status === 'open' || r.status === 'in_progress'

function RequestRow({ r }) {
  const [all, setAll] = useState(false)
  const [label, tone] = REQUEST_STATUS[r.status] || [r.status, 'bg-slate-100 text-slate-700']
  const long = (r.details || '').length > 160
  return (
    <li className="p-4 space-y-1.5" data-testid={`p11-pv-request-${r.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 font-medium text-slate-900 break-words">{KIND_LABEL[r.kind] || r.kind}</span>
        <span className={`chip ${tone}`} data-testid={`p11-pv-request-status-${r.id}`}>{label}</span>
        {r.overdue && <span className="chip bg-red-50 text-red-700">Overdue</span>}
      </div>
      <p className="text-xs text-slate-500">
        Sent {fmtDay(r.received_at)} · {isOpenRequest(r)
          ? `HR answers by ${fmtDay(r.due_on)}${r.extended_to ? ' (moved later)' : ''}`
          : `Closed ${fmtDay(r.closed_at)}`}
      </p>
      <p className={`text-sm text-slate-700 whitespace-pre-line break-words ${long && !all ? 'line-clamp-3' : ''}`} dir="auto">{r.details}</p>
      {long && (
        <button type="button" className="min-h-11 text-xs font-medium text-brand-700 hover:underline sm:min-h-0" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? 'Show Less' : 'Show All'}
        </button>
      )}
      {r.outcome && (
        <div className="rounded-lg bg-slate-50 p-3" data-testid={`p11-pv-request-outcome-${r.id}`}>
          <p className="text-xs font-semibold text-slate-600">HR's Answer</p>
          <p className="mt-0.5 text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">{r.outcome}</p>
        </div>
      )}
    </li>
  )
}

function MyRequests() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['privacy-my-requests'], queryFn: () => api.get('/api/privacy/me/requests').then((r) => r.data) })
  const [writing, setWriting] = useState(false)
  const [kind, setKind] = useState('')
  const [details, setDetails] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const newRef = useRef(null)
  const formRef = useRef(null)
  const wasWriting = useRef(false)
  const rows = q.data || []
  const openOf = (k) => rows.find((r) => r.kind === k && isOpenRequest(r))
  // the form takes the focus when it opens; "New Request" gets it back when it closes
  useEffect(() => {
    if (writing) formRef.current?.querySelector('input')?.focus()
    else if (wasWriting.current) newRef.current?.focus()
    wasWriting.current = writing
  }, [writing])
  const close = () => { setWriting(false); setKind(''); setDetails(''); setErrors({}); setError('') }
  const send = useMutation({
    mutationFn: () => api.post('/api/privacy/me/requests', { kind, details: details.trim() }).then((r) => r.data),
    onSuccess: (r) => {
      toast.success(`Sent to HR. They answer by ${fmtDay(r.due_on)}.`)
      qc.invalidateQueries({ queryKey: ['privacy-my-requests'] })
      close()
    },
    onError: (e) => {
      if (errorCode(e) === 'request_open') {          // one open request of a kind at a time
        setErrors({ kind: errorText(e, 'You already have an open request of this kind') })
        qc.invalidateQueries({ queryKey: ['privacy-my-requests'] })
      } else {
        const r = splitErrors(e, ['kind', 'details'], 'Could not send the request')
        setErrors(r.fields)
        setError(r.text)
      }
      focusFirstError()
    },
  })
  // the server's checks (MyRequestIn, privacy_requests.file_mine)
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = {}
    const busy = kind && openOf(kind)
    if (!kind) errs.kind = 'Choose what you want'
    else if (busy) errs.kind = `You already have an open request of this kind. HR answers by ${fmtDay(busy.due_on)}.`
    const m = checkField(details, { required: true, requiredText: 'Tell HR what you want, in a few words', min: 5, max: 4000 })
    if (m) errs.details = m.startsWith('At least') ? 'Say a little more (5 characters or more)' : m
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    send.mutate()
  }
  return (
    <section className="card" aria-labelledby="pv-rq-title" data-testid="p11-pv-requests">
      <div className="p-4 border-b border-slate-100 flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 id="pv-rq-title" className="font-semibold text-slate-900 flex items-center gap-1.5"><FileQuestion size={16} aria-hidden="true" /> My Requests</h2>
          <p className="text-sm text-slate-600">Ask HR to show, correct or delete your data, or to stop a use of it. HR answers by a due day.</p>
        </div>
        {!writing && (
          <button type="button" ref={newRef} className="btn-secondary min-h-11 w-full sm:min-h-0 sm:w-auto" onClick={() => setWriting(true)}
            data-testid="p11-pv-request-new">
            <Plus size={15} aria-hidden="true" /> New Request
          </button>
        )}
      </div>
      {writing && (
        <form ref={formRef} className="p-4 space-y-4 border-b border-slate-100" noValidate onSubmit={submit} data-testid="p11-pv-request-form">
          <fieldset>
            <legend className="label label-req">What Do You Want?</legend>
            <div className="space-y-2">
              {REQUEST_KINDS.map(([k, label, hint]) => {
                const busy = openOf(k)
                return (
                  <label key={k} className={`flex min-h-11 cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 ${kind === k ? 'border-brand-400 bg-brand-50' : 'border-slate-200 hover:bg-slate-50'}`}>
                    <input type="radio" name="pv-rq-kind" value={k} checked={kind === k} className="mt-0.5 h-5 w-5 shrink-0"
                      onChange={() => { setKind(k); setErrors((x) => ({ ...x, kind: '' })) }} data-testid={`p11-pv-kind-${k}`}
                      {...(errors.kind ? { 'aria-invalid': true, 'aria-describedby': 'pv-rq-kind-error' } : {})} />
                    <span className="min-w-0">
                      <span className="block text-sm font-medium text-slate-900">{label}</span>
                      <span className="block text-xs text-slate-600">{hint}</span>
                      {busy && <span className="mt-0.5 block text-xs text-amber-800">You have one open: HR answers by {fmtDay(busy.due_on)}.</span>}
                    </span>
                  </label>
                )
              })}
            </div>
            <FieldError id="pv-rq-kind-error" text={errors.kind} />
          </fieldset>
          <div>
            <label htmlFor="pv-rq-details" className="label label-req">Tell HR What You Want</label>
            <textarea id="pv-rq-details" rows={4} maxLength={4000} className="input" value={details} dir="auto"
              placeholder="For example: please delete my old home address."
              onChange={(e) => { setDetails(e.target.value); setErrors((x) => ({ ...x, details: '' })) }}
              data-testid="p11-pv-request-details" {...errProps('pv-rq-details', errors.details)} />
            <FieldError id="pv-rq-details-error" text={errors.details} />
            {!errors.details && <p className="mt-1 text-xs text-slate-500">HR's answer comes under the bell at the top and shows here.</p>}
          </div>
          <FormError text={error} testid="p11-pv-request-error" />
          <div className="flex flex-wrap gap-2">
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending} data-testid="p11-pv-request-send">
              {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
              {send.isPending ? 'Sending…' : 'Send Request'}
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { if (confirmDiscard(!!details.trim())) close() }}
              data-testid="p11-pv-request-cancel">
              <X size={15} aria-hidden="true" /> Cancel
            </button>
          </div>
        </form>
      )}
      {q.isLoading ? <div className="p-4"><LoadingSpinner size="sm" /></div> : q.isError ? (
        <div className="p-4"><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load your requests" /></div>
      ) : rows.length === 0 ? (
        <EmptyState compact icon={FileQuestion} title="No Requests Yet" testid="p11-pv-requests-empty"
          text="Your requests to HR about your data show here, with the day HR answers by." />
      ) : (
        <ul className="divide-y divide-slate-100" data-testid="p11-pv-request-list">{rows.map((r) => <RequestRow key={r.id} r={r} />)}</ul>
      )}
    </section>
  )
}

export default function Privacy() {
  const q = useConsentStatus()
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your privacy settings" testId="pv-load-error" />
  const d = q.data
  const n = d.notice
  const rec = d.record
  return (
    <div className="space-y-4 max-w-3xl" data-testid="privacy-page">
      <h1 className="page-title flex items-center gap-2"><ShieldCheck size={22} className="text-brand-600" aria-hidden="true" /> Privacy</h1>
      <section className="card" aria-labelledby="pv-consent-title" data-testid="pv-consent">
        <div className="p-4 border-b border-slate-100">
          <h2 id="pv-consent-title" className="font-semibold text-slate-900">What You Agreed To</h2>
          {n ? (
            <p className="text-sm text-slate-600" data-testid="pv-consent-summary">
              {rec?.version === n.version
                ? `Version ${n.version}, agreed on ${fmtDay(rec.accepted_at)}.`
                : `Version ${n.version} is waiting for your answer.`}
            </p>
          ) : (
            <p className="text-sm text-slate-600" data-testid="pv-no-notice">
              <Info size={14} className="inline me-1 text-brand-600" aria-hidden="true" />
              No privacy notice is in force yet.{rec ? ` You agreed to version ${rec.version} on ${fmtDay(rec.accepted_at)}.` : ''}
            </p>
          )}
        </div>
        {n && (
          <>
            <details className="px-4 py-3 border-b border-slate-100">
              <summary className="cursor-pointer text-sm font-medium text-slate-800 min-h-11 sm:min-h-0 flex items-center">Read the notice: {n.title}</summary>
              <p className="mt-2 text-sm text-slate-700 whitespace-pre-line break-words" dir="auto">{n.body}</p>
            </details>
            <ul className="divide-y divide-slate-100">
              {n.purposes.map((p) => <PurposeRow key={p.key} p={p} record={rec} version={n.version} />)}
            </ul>
          </>
        )}
      </section>
      <DownloadMyData left={d.exports_left_today} nextAt={d.next_export_at} />
      <MyRequests />
      <p className="text-sm text-slate-600 flex flex-wrap items-center gap-2">
        Something wrong in your details?
        <Link to="/my-profile" className="btn-secondary min-h-11 sm:min-h-0"><UserCog size={15} aria-hidden="true" /> Ask to Change It in My Profile</Link>
      </p>
    </div>
  )
}
