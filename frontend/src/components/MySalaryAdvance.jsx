import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Wallet, Info, Send, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money, currencySymbol } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import { FieldError, errProps } from './journeyCommon'
import { FormError, splitErrors } from './expenseCommon'
import { dateText } from './taxCommon'
import { useI18n } from '../i18n'
import { focusFirstError } from '../services/validate'

/* Roadmap 28 I: the worker asks for part of this month's earned pay as an advance. */

export const ADVANCE = {
  requested: ['Waiting for approval', 'bg-amber-50 text-amber-800'], approved: ['Approved', 'bg-sky-50 text-sky-700'],
  paid: ['Paid', 'bg-emerald-100 text-emerald-800'], rejected: ['Rejected', 'bg-red-50 text-red-700'],
  cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}

export function AdvanceChip({ status, testid, t }) {
  const [english, tone] = ADVANCE[status] || [status, 'bg-slate-100 text-slate-600']
  const label = t && ADVANCE[status] ? t(`adv.st.${status}`) : english       // t: the worker's own language
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{label}</span>
}

export const amountText = (a) => {
  const cur = a.currency || 'INR'
  return a.approved_amount != null && Number(a.approved_amount) !== Number(a.amount)
    ? `${money(Number(a.approved_amount), cur)} of ${money(Number(a.amount) || 0, cur)}`
    : money(Number(a.amount) || 0, cur)
}

export const paidText = (a) => (a.paid_at
  ? `Paid on ${dateText(a.paid_at)}${a.payment_ref === 'outside' ? ' · Paid in cash/other' : a.payment_ref ? ` · ${a.payment_ref}` : ''}`
  : '')

export default function MySalaryAdvance() {
  const { t, fmtDate } = useI18n()
  const q = useQuery({ queryKey: ['my-advances'], queryFn: () => api.get('/api/advances/me').then((r) => r.data) })
  if (q.isLoading) return null
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('adv.load_error')} testId="my-advance-load-error" />
  const d = q.data || {}
  const s = d.settings || {}
  const reqs = d.requests || []
  if (!s.enabled && !reqs.length) return null
  const cur = d.currency || s.currency || 'INR'
  const fmt = (n) => money(Number(n) || 0, cur)
  const e = d.earned
  const w = d.working || {}
  return (
    <section className="card p-5 space-y-4" data-testid="my-advance" aria-labelledby="my-advance-title">
      <div>
        <h2 id="my-advance-title" className="font-semibold text-slate-900 flex items-center gap-2"><Wallet size={17} className="text-brand-600" aria-hidden="true" /> {t('adv.title')}</h2>
        <p className="text-xs text-slate-500">{t('adv.intro')}</p>
      </div>
      {s.enabled && e && (
        <div className="space-y-2" data-testid="my-advance-earned">
          <p className="text-sm text-slate-800">
            {t('adv.earned_pre')} <strong dir="ltr">{fmt(e.net)}</strong> {t('adv.earned_post')}
            {d.can_ask ? <>{t('adv.take_pre')} <strong dir="ltr" data-testid="my-advance-available">{fmt(d.available)}</strong> {t('adv.take_post')}</> : ''}.
          </p>
          <details className="text-sm">
            <summary className="cursor-pointer text-xs font-medium text-brand-700">{t('adv.how')}</summary>
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs text-slate-600 max-w-md">
              <dt>{t('adv.paid_days')}</dt><dd>{e.paid_days != null ? +Number(e.paid_days).toFixed(2) : '—'} {t('adv.of')} {e.days_in_month ?? '—'}</dd>
              <dt>{t('adv.gross')}</dt><dd dir="ltr">{fmt(e.gross)}</dd>
              <dt>{t('adv.deductions')}</dt><dd dir="ltr">{fmt(e.deductions)}</dd>
              <dt>{t('adv.net')}</dt><dd dir="ltr">{fmt(e.net)}</dd>
              <dt>{t('adv.share')}</dt><dd>{Number(w.share ?? s.share) || 0} %</dd>
              <dt>{t('adv.cap')}</dt><dd dir="ltr">{fmt(w.cap ?? s.cap)}</dd>
              <dt>{t('adv.taken')}</dt><dd dir="ltr">{fmt(w.taken)}</dd>
            </dl>
          </details>
          <p className="text-xs text-slate-500">{t('adv.note')}</p>
        </div>
      )}
      {!d.can_ask && d.why_not && (
        <p className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700" data-testid="my-advance-why-not">
          <Info size={15} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" /> {d.why_not}
        </p>
      )}
      {d.can_ask && <AskForm currency={cur} minimum={Number(s.minimum) || 0} available={Number(d.available) || 0} />}
      {reqs.length > 0 && <MyRequests rows={reqs} t={t} fmtDate={fmtDate} />}
    </section>
  )
}

function AskForm({ currency, minimum, available }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [f, setF] = useState({ amount: '', reason: '' })
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const fmt = (n) => money(n, currency)
  const ask = useMutation({
    mutationFn: (body) => api.post('/api/advances/me', body).then((r) => r.data),
    onSuccess: (a) => { setF({ amount: '', reason: '' }); qc.invalidateQueries({ queryKey: ['my-advances'] }); toast.success(t('adv.asked', { amount: fmt(Number(a.amount) || 0) })) },
    onError: (e) => { setErrs(splitErrors(e, ['amount', 'reason'], t('adv.send_failed'))); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const n = Number(f.amount)
    const bad = !(n > 0) ? t('adv.enter_amount') : n < minimum ? t('adv.at_least', { amount: fmt(minimum) })
      : n > available ? t('adv.up_to', { amount: fmt(available) }) : ''
    if (bad) { setErrs({ fields: { amount: bad }, text: '' }); focusFirstError(); return }
    setErrs({ fields: {}, text: '' })
    ask.mutate({ amount: n, reason: f.reason.trim() || null })
  }
  const fe = errs.fields
  const busy = ask.isPending
  return (
    <form className="space-y-3" onSubmit={submit} noValidate aria-label={t('adv.form')} data-testid="my-advance-form">
      <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
        <div>
          <label className="label label-req" htmlFor="ma-amount">{t('adv.amount')} ({currencySymbol(currency)})</label>
          <input id="ma-amount" className="input" type="number" min={minimum || undefined} max={available} step="1" inputMode="decimal"
            value={f.amount} onChange={(e) => set('amount', e.target.value)} disabled={busy} {...errProps('ma-amount', fe.amount)} />
          <FieldError id="ma-amount-error" text={fe.amount} />
        </div>
        <div>
          <label className="label" htmlFor="ma-reason">{t('adv.reason')} <span className="font-normal text-slate-400">{t('adv.optional')}</span></label>
          <input id="ma-reason" className="input" maxLength={300} value={f.reason} onChange={(e) => set('reason', e.target.value)} disabled={busy} {...errProps('ma-reason', fe.reason)} />
          <FieldError id="ma-reason-error" text={fe.reason} />
        </div>
      </div>
      <FormError text={errs.text} testid="my-advance-error" />
      <button type="submit" className="btn-primary" disabled={busy} data-testid="advance-ask">
        {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} aria-hidden="true" />} {t('adv.ask')}
      </button>
    </form>
  )
}

function MyRequests({ rows, t, fmtDate }) {
  const qc = useQueryClient()
  const day = (iso) => (iso ? fmtDate(String(iso).slice(0, 10), { day: 'numeric', month: 'short', year: 'numeric' }) : '')
  const cancel = useMutation({
    mutationFn: (id) => api.post(`/api/advances/me/${id}/cancel`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['my-advances'] }); toast.success(t('adv.cancelled')) },
    onError: (e) => toast.error(errorText(e, t('adv.cancel_failed'))),
  })
  return (
    <div>
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1">{t('adv.mine')}</h3>
      <ul className="divide-y divide-slate-100" data-testid="my-advance-requests">
        {rows.map((a) => (
          <li key={a.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2 text-sm" data-testid={`my-advance-${a.id}`}>
            <span className="text-slate-500 whitespace-nowrap">{day(a.created_at)}</span>
            <span className="font-medium text-slate-900" dir="ltr">{amountText(a)}</span>
            <AdvanceChip status={a.status} testid={`my-advance-status-${a.id}`} t={t} />
            <span className="flex-1 min-w-0 basis-40 text-xs text-slate-500 space-y-0.5">
              {a.reason && <span className="block [overflow-wrap:anywhere]">{a.reason}</span>}
              {a.status === 'rejected' && a.reject_reason && <span className="block text-red-700 break-words">{a.reject_reason}</span>}
              {a.paid_at && <span className="block text-emerald-700">{t('adv.paid_on', { date: day(a.paid_at) })}{a.payment_ref === 'outside' ? ` · ${t('adv.paid_outside')}` : a.payment_ref ? ` · ${a.payment_ref}` : ''}</span>}
            </span>
            {a.status === 'requested' && (
              <button type="button" className="btn-secondary text-xs" disabled={cancel.isPending} onClick={() => cancel.mutate(a.id)}
                aria-label={t('adv.cancel_label', { date: day(a.created_at) })} data-testid={`my-advance-cancel-${a.id}`}>
                {cancel.isPending && cancel.variables === a.id ? <Loader2 size={13} className="animate-spin" /> : <X size={13} />} {t('adv.cancel')}
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
