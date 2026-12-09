import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Plane, Loader2, Check, Undo2, Ban, Wallet, Banknote, Receipt, Plus, CalendarDays, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, confirmDiscard, focusFirstError } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { money } from '../services/money'
import { FieldError, errProps, fmtDay, fmtWhen } from '../components/journeyCommon'
import { useExpenseMeta, useExpenseRefresh, TripStatusBadge, ClaimStatusBadge, splitErrors, FormError, paidDay } from '../components/expenseCommon'

/* Phase 14 A: one trip, /expenses/travel/:id.
 *   details and status; the advance (asked, paid, settled by claims, cash returned, open, recovered);
 *   the trip's claims; actions per `can`: the manager / HR approve or not (HR may lower the advance),
 *   HR / Finance: advance paid, cash returned, recover from salary now; cancel; the person: a claim for it */

function useApply(id) {
  const qc = useQueryClient()
  const refresh = useExpenseRefresh()
  return (trip) => {
    if (trip?.id) qc.setQueryData(['trip', String(id)], trip)
    refresh()
  }
}

function Decision({ t }) {
  const apply = useApply(t.id)
  const hr = !!t.can?.hr_decide
  const step = hr ? 'hr' : 'manager'
  const [note, setNote] = useState('')
  const [advance, setAdvance] = useState(String(t.advance_amount ?? ''))
  const [mode, setMode] = useState('idle')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const onErr = (fallback) => (e) => {
    const r = splitErrors(e, ['note', 'advance'], fallback)
    setErrors(r.fields)
    setError(r.text)
    toast.error(r.toast)
    focusFirstError()
  }
  const approve = useMutation({
    mutationFn: (body) => api.post(`/api/expenses/travel/${t.id}/${step}/approve`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(hr ? 'Trip approved' : 'Approved. HR / Finance check it next.') },
    onError: onErr('Could not approve the trip'),
  })
  const reject = useMutation({
    mutationFn: (body) => api.post(`/api/expenses/travel/${t.id}/${step}/reject`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success('Not approved; they have been told') },
    onError: onErr('Could not record the decision'),
  })
  const busy = approve.isPending || reject.isPending
  const doApprove = () => {
    setError('')
    const body = { note: note.trim() || null }
    const errs = checkForm({ note }, { note: { max: 500 } })
    if (hr && t.advance_amount > 0) {
      const a = Number(advance)
      if (checkForm({ advance }, { advance: { required: true, minNum: 0, maxNum: t.advance_amount + 0.004 } }).advance) {
        errs.advance = `0 to ${money(t.advance_amount, t.currency)} (what they asked for)`
      }
      body.advance = a
    }
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    setErrors({})
    approve.mutate(body)
  }
  const doReject = () => {
    setError('')
    if (note.trim().length < 3) { setErrors({ note: 'Say why, so they know' }); focusFirstError(); return }
    setErrors({})
    reject.mutate({ note: note.trim() })
  }
  return (
    <section className="card p-4 space-y-3 border-brand-200" data-testid="trip-decision" aria-labelledby="td-title">
      <div>
        <h2 id="td-title" className="section-title mb-0">{hr ? 'Approve (HR / Finance)' : 'Your Decision'}</h2>
        <p className="text-xs text-slate-500 mt-0.5">{hr ? 'You can approve a smaller advance than they asked for.' : `${t.employee?.name || 'They'} reports to you. HR / Finance check it after you.`}</p>
      </div>
      {hr && t.advance_amount > 0 && (
        <div className="max-w-xs">
          <label htmlFor="td-advance" className="label label-req">Advance to pay ({t.currency})</label>
          <input id="td-advance" type="number" inputMode="decimal" min={0} max={t.advance_amount} step="any" dir="ltr" className="input min-h-11 sm:min-h-0"
            value={advance} disabled={busy} onChange={(e) => { setAdvance(e.target.value); setErrors((er) => ({ ...er, advance: undefined })) }} {...errProps('td-advance', errors.advance)} />
          <FieldError id="td-advance-error" text={errors.advance} />
          <p className="text-xs text-slate-400 mt-1">They asked for {money(t.advance_amount, t.currency)}.</p>
        </div>
      )}
      <div>
        <label htmlFor="td-note" className="label">Note to {t.employee?.name || 'them'} <span className="font-normal text-slate-400">(needed when you don't approve)</span></label>
        <textarea id="td-note" rows={2} className="input" maxLength={500} value={note} disabled={busy}
          onChange={(e) => { setNote(e.target.value); setErrors((er) => ({ ...er, note: undefined })) }} {...errProps('td-note', errors.note)} />
        <FieldError id="td-note-error" text={errors.note} />
      </div>
      <FormError text={error} testid="td-error" />
      {mode === 'reject' ? (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 space-y-2" role="group" aria-label="Not approve the trip?">
          <p className="text-sm text-red-800">Not approve this trip? {t.employee?.name || 'They'} will be told why.</p>
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setMode('idle'); setErrors({}) }} disabled={busy}>Go Back</button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" onClick={doReject} disabled={busy} data-testid="trip-reject-yes">
              {reject.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} Yes, Don't Approve
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="trip-reject"
            onClick={() => { setMode('reject'); setError(''); setTimeout(() => document.getElementById('td-note')?.focus(), 0) }}>
            <Undo2 size={15} aria-hidden="true" /> Don't Approve…
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={doApprove} data-testid="trip-approve">
            {approve.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Approve
          </button>
        </div>
      )}
    </section>
  )
}

// "Advance paid" / "Cash returned": an amount, then a confirm
function AmountAction({ t, path, open, onOpen, onClose, label, icon: Icon, testid, inputId, initial, max, confirmText, done }) {
  const apply = useApply(t.id)
  const [amount, setAmount] = useState(String(initial ?? ''))
  const [err, setErr] = useState('')
  const [error, setError] = useState('')
  const run = useMutation({
    mutationFn: (body) => api.post(`/api/expenses/travel/${t.id}/${path}`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); onClose(); toast.success(done) },
    onError: (e) => { const r = splitErrors(e, ['amount'], 'Could not save it'); setErr(r.fields.amount || ''); setError(r.text); toast.error(r.toast) },
  })
  if (!open) {
    return (
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setAmount(String(initial ?? '')); setErr(''); setError(''); onOpen() }} data-testid={testid}>
        <Icon size={15} aria-hidden="true" /> {label}
      </button>
    )
  }
  const submit = (e) => {
    e.preventDefault()
    const a = Number(amount)
    if (checkForm({ amount }, { amount: { required: true, minNum: 0.01, maxNum: max + 0.004 } }).amount) {
      setErr(`More than 0, at most ${money(max, t.currency)}`); focusFirstError(); return
    }
    setErr('')
    setError('')
    run.mutate({ amount: a })
  }
  return (
    <form className="rounded-lg border border-slate-300 bg-slate-50 p-3 space-y-2 w-full" onSubmit={submit} noValidate data-testid={`${testid}-form`}>
      <p className="text-sm text-slate-800">{confirmText}</p>
      <div className="max-w-xs">
        <label htmlFor={inputId} className="label label-req">Amount ({t.currency})</label>
        <input id={inputId} type="number" inputMode="decimal" min={0.01} max={max} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" autoFocus
          value={amount} disabled={run.isPending} onChange={(e) => { setAmount(e.target.value); setErr('') }} {...errProps(inputId, err)} />
        <FieldError id={`${inputId}-error`} text={err} />
      </div>
      <FormError text={error} testid={`${testid}-error`} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={run.isPending}
          onClick={() => { if (confirmDiscard(String(amount) !== String(initial ?? ''))) onClose() }}>Go Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={run.isPending} data-testid={`${testid}-yes`}>
          {run.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {run.isPending ? 'Saving…' : `Yes, ${label}`}
        </button>
      </div>
    </form>
  )
}

// "Recover from salary now" / "Cancel": a confirm, no input
function ConfirmAction({ t, path, open, onOpen, onClose, label, icon: Icon, testid, text, done, danger }) {
  const apply = useApply(t.id)
  const run = useMutation({
    mutationFn: () => api.post(`/api/expenses/travel/${t.id}/${path}`).then((r) => r.data),
    onSuccess: (data) => { apply(data); onClose(); toast.success(done) },
    onError: (e) => toast.error(errorText(e, 'Could not do that')),
  })
  if (!open) {
    return (
      <button type="button" className={`btn-secondary min-h-11 sm:min-h-0 justify-center ${danger ? 'text-red-700' : ''}`} onClick={onOpen} data-testid={testid}>
        <Icon size={15} aria-hidden="true" /> {label}
      </button>
    )
  }
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-2 w-full" role="group" aria-label={label}>
      <p className="text-sm text-amber-900">{text}</p>
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose} disabled={run.isPending}>Go Back</button>
        <button type="button" className={`btn-primary min-h-11 sm:min-h-0 justify-center ${danger ? 'bg-red-600 hover:bg-red-700' : ''}`} onClick={() => run.mutate()}
          disabled={run.isPending} data-testid={`${testid}-yes`} autoFocus>
          {run.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Yes, {label}
        </button>
      </div>
    </div>
  )
}

function NewClaimButton({ t }) {
  const navigate = useNavigate()
  const refresh = useExpenseRefresh()
  const create = useMutation({
    mutationFn: () => api.post('/api/expenses/claims', { title: `Trip to ${t.to_place}`.slice(0, 150), trip_id: t.id }).then((r) => r.data),
    onSuccess: (data) => { refresh(); toast.success('Claim started for this trip'); if (data?.id) navigate(`/expenses/claims/${data.id}`) },
    onError: (e) => toast.error(errorText(e, 'Could not start the claim')),
  })
  return (
    <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => create.mutate()} disabled={create.isPending} data-testid="trip-new-claim">
      {create.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />} New Claim for This Trip
    </button>
  )
}

function Advance({ t }) {
  if (!(t.advance_amount > 0) && !(t.advance_paid > 0)) {
    return <p className="text-sm text-slate-500" data-testid="trip-no-advance">No advance asked for.</p>
  }
  const cur = t.currency
  const rows = [
    ['Asked for / approved', money(t.advance_amount, cur), 'trip-advance-asked'],
    ['Paid', t.advance_paid > 0 ? `${money(t.advance_paid, cur)}${t.advance_paid_at ? ` on ${fmtDay(t.advance_paid_at)}` : ''}` : 'Not paid yet', 'trip-advance-paid'],
    ...(t.advance_paid > 0 ? [['Settled', money(t.advance_settled, cur), 'trip-advance-settled']] : []),
    ...(t.advance_returned > 0 ? [['Cash given back', money(t.advance_returned, cur), 'trip-advance-returned']] : []),
    ...(t.advance_paid > 0 ? [['Still open', money(t.advance_open, cur), 'trip-advance-open']] : []),
    ...(t.recovered_in_payroll > 0 ? [['Taken from the salary', money(t.recovered_in_payroll, cur), 'trip-advance-recovered']] : []),
  ]
  return (
    <div className="space-y-2">
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {rows.map(([k, v, tid]) => (
          <div key={k} className="min-w-0"><dt className="text-xs text-slate-500">{k}</dt><dd className="text-slate-900 break-words tabular-nums" dir="ltr" data-testid={tid}>{v}</dd></div>
        ))}
      </dl>
      {t.advance_paid > 0 && t.advance_payment_ref && (
        <p className="text-sm text-slate-700 flex items-center gap-1.5" data-testid="trip-advance-bank">
          <Banknote size={15} className="text-emerald-600 shrink-0" aria-hidden="true" />
          <span>Paid to the bank account on {paidDay(t.advance_paid_at)}{t.advance_payment_ref !== 'batch' ? ` (ref ${t.advance_payment_ref})` : ''}</span>
        </p>
      )}
      {t.advance_open > 0 && (
        <p className="text-sm text-amber-900 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 flex items-start gap-1.5" data-testid="trip-recover-after">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Claim the trip's expenses, or give the cash back. What is still open after {fmtDay(t.recover_after)} is taken from the next salary.</span>
        </p>
      )}
    </div>
  )
}

export default function ExpenseTrip() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const meta = useExpenseMeta()
  const q = useQuery({ queryKey: ['trip', String(id)], queryFn: () => api.get(`/api/expenses/travel/${id}`).then((r) => r.data) })
  const t = q.data
  const [panel, setPanel] = useState(null)
  const mine = t?.employee?.id === user?.id
  const back = (
    <Link to={mine || !t ? '/expenses?tab=trips' : isHR ? '/expenses?tab=all' : '/expenses?tab=team'}
      className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Expenses
    </Link>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !t) {
    return <div className="space-y-4">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this trip" testId="trip-load-error" /></div>
  }
  const can = t.can || {}
  const close = () => setPanel(null)
  const rows = [
    ['Dates', `${fmtDay(t.start_date)}${t.end_date !== t.start_date ? ` to ${fmtDay(t.end_date)}` : ''}`, 'trip-dates'],
    ['Travel by', meta.modes[t.mode] || t.mode, 'trip-mode'],
    ['Estimated cost', money(t.estimated_cost, t.currency), 'trip-estimate'],
  ]
  const steps = [
    { k: 'asked', when: t.created_at, text: 'Asked for' },
    ...(t.manager_by ? [{ k: 'manager', when: t.manager_at, note: t.manager_note, text: `${t.status === 'rejected' && !t.hr_by ? 'Not approved' : 'Approved'} by ${t.manager_by.name} (manager)` }] : []),
    ...(t.hr_by ? [{ k: 'hr', when: t.hr_at, note: t.hr_note, text: `${t.status === 'rejected' ? 'Not approved' : 'Approved'} by ${t.hr_by.name} (HR / Finance)` }] : []),
    ...(t.advance_paid_at ? [{ k: 'paid', when: t.advance_paid_at, text: `Advance of ${money(t.advance_paid, t.currency)} paid${t.advance_payment_ref ? ' to the bank account' : ''}` }] : []),
  ]
  const waiting = t.status === 'submitted' ? `Waiting for ${t.manager?.name || 'the manager'}` : t.status === 'pending_hr' ? 'Waiting for HR / Finance' : ''
  const hrActions = can.pay_advance || can.settle
  return (
    <div className="space-y-4 max-w-4xl" data-testid="trip-detail">
      {back}
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="page-title break-words min-w-0 flex items-center gap-2"><Plane size={20} className="text-brand-600 shrink-0" aria-hidden="true" /> {t.from_place} → {t.to_place}</h1>
          <TripStatusBadge status={t.status} meta={meta} testid="trip-status" />
        </div>
        {!mine && t.employee && (
          <p className="text-sm text-slate-600">
            <span className="font-medium text-slate-900">{t.employee.name}</span>
            {t.employee.employee_code && <span className="ms-1.5 font-mono text-slate-400" dir="ltr">#{t.employee.employee_code}</span>}
            {t.employee.department && <span> · {t.employee.department}</span>}
          </p>
        )}
        <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-2 text-sm">
          {rows.map(([k, v, tid]) => (
            <div key={k} className="min-w-0"><dt className="text-xs text-slate-500">{k}</dt><dd className="text-slate-900 break-words" data-testid={tid}>{v}</dd></div>
          ))}
        </dl>
        <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm"><p className="text-xs text-slate-500">What it is for</p><p className="text-slate-800 whitespace-pre-line break-words" data-testid="trip-purpose">{t.purpose}</p></div>
        {t.status === 'rejected' && (t.hr_note || t.manager_note) && (
          <p className="text-sm text-red-800 rounded-lg bg-red-50 border border-red-200 px-3 py-2 break-words" data-testid="trip-rejected-note">
            Not approved: “{t.hr_by ? t.hr_note : t.manager_note}”
          </p>
        )}
      </div>

      {(can.manager_decide || can.hr_decide) && <Decision t={t} />}

      <section className="card p-4 space-y-3" aria-labelledby="trip-adv-title" data-testid="trip-advance">
        <h2 id="trip-adv-title" className="section-title mb-0 flex items-center gap-2"><Wallet size={16} className="text-brand-600" aria-hidden="true" /> Travel Advance</h2>
        <Advance t={t} />
        {hrActions && (
          <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
            {can.pay_advance && (
              <AmountAction t={t} path="advance-paid" open={panel === 'pay'} onOpen={() => setPanel('pay')} onClose={close} label="Advance Paid" icon={Banknote}
                testid="trip-pay-advance" inputId="tr-pay-amount" initial={t.advance_amount} max={t.advance_amount}
                confirmText={`Record that ${t.employee?.name || 'they'} got the advance in cash or by bank transfer.`} done="Advance marked as paid" />
            )}
            {can.settle && (
              <>
                <AmountAction t={t} path="advance-returned" open={panel === 'returned'} onOpen={() => setPanel('returned')} onClose={close} label="Cash Returned" icon={Undo2}
                  testid="trip-returned" inputId="tr-returned-amount" initial={t.advance_open} max={t.advance_open}
                  confirmText="Record cash given back from the advance." done="Cash returned recorded" />
                <ConfirmAction t={t} path="recover" open={panel === 'recover'} onOpen={() => setPanel('recover')} onClose={close} label="Recover from Salary Now" icon={Wallet}
                  testid="trip-recover" done="It will be taken from the next salary"
                  text={`${money(t.advance_open, t.currency)} of the advance is not covered by claims. Take it from ${t.employee?.name ? `${t.employee.name}'s` : 'their'} next salary now? The trip is then closed.`} />
              </>
            )}
          </div>
        )}
      </section>

      <section className="card p-4 space-y-2" aria-labelledby="trip-claims-title">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="trip-claims-title" className="section-title mb-0 flex items-center gap-2"><Receipt size={16} className="text-brand-600" aria-hidden="true" /> Claims for This Trip</h2>
          {can.claim && <NewClaimButton t={t} />}
        </div>
        {!(t.claims || []).length ? (
          <EmptyState icon={Receipt} compact title="No Claims Yet" testid="trip-claims-empty"
            text={can.claim ? 'After the trip, claim the tickets, hotel and food with their bills.' : 'Claims for this trip show here.'} />
        ) : (
          <ul className="divide-y divide-slate-100" data-testid="trip-claims">
            {t.claims.map((c) => (
              <li key={c.id} className="py-2" data-testid={`trip-claim-${c.id}`}>
                <Link to={`/expenses/claims/${c.id}`} className="flex flex-wrap items-center gap-2 min-h-11 hover:underline">
                  <span className="font-medium text-slate-900 me-auto min-w-0 break-words">{c.title}</span>
                  <ClaimStatusBadge status={c.status} meta={meta} />
                  <span className="text-sm tabular-nums text-slate-900" dir="ltr">{money(c.approved_total ?? c.total, t.currency)}</span>
                </Link>
                {c.advance_offset > 0 && <p className="text-xs text-slate-500">{money(c.advance_offset, t.currency)} set against the advance</p>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {can.cancel && (
        <section className="card p-4" aria-label="Cancel the trip">
          <ConfirmAction t={t} path="cancel" open={panel === 'cancel'} onOpen={() => setPanel('cancel')} onClose={close} label="Cancel the Trip" icon={Ban}
            testid="trip-cancel" done="Trip cancelled" danger text="Cancel this trip? The approvers are not asked any more." />
        </section>
      )}

      <section className="card p-4" aria-labelledby="trip-history-title" data-testid="trip-history">
        <h2 id="trip-history-title" className="section-title">What Happened</h2>
        <ol className="relative border-s-2 border-slate-100 ms-2">
          {steps.map((s) => (
            <li key={s.k} className="relative ps-6 pb-4 last:pb-0">
              <span className="absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white bg-emerald-500" aria-hidden="true" />
              {s.when && <p className="text-xs text-slate-500"><time dateTime={s.when}>{fmtWhen(s.when)}</time></p>}
              <p className="text-sm text-slate-900 break-words">{s.text}</p>
              {s.note && <p className="text-sm text-slate-600 whitespace-pre-line break-words">“{s.note}”</p>}
            </li>
          ))}
          {waiting && (
            <li className="relative ps-6">
              <span className="absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white bg-slate-200" aria-hidden="true" />
              <p className="text-sm text-slate-500 flex items-center gap-1.5"><CalendarDays size={13} aria-hidden="true" /> {waiting}</p>
            </li>
          )}
        </ol>
      </section>
    </div>
  )
}
