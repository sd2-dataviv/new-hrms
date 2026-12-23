import { useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { CalendarClock, FileWarning, Loader2, LogOut, ReceiptText, Send, Sparkles } from 'lucide-react'
import api from '../services/api'
import { errorText } from '../services/errors'
import { focusFirstError, invalidProps } from '../services/validate'
import { FormError, splitErrors } from './expenseCommon'
import { FieldError } from './journeyCommon'
import { useAiPanel } from './ai/AiProvider'
import { useI18n } from '../i18n'

/* 61 (47 E): the assistant's cards on a person's Home (a missed check-out, a document, leave, a payslip). Nothing is
 * sent until the person chooses; "Not Now" hides a card. The cards' words come from the server. */

const KEY = ['my-cards']
const ICON = { checkout: LogOut, document: FileWarning, leave: CalendarClock, payslip: ReceiptText }
const QUIET = 'btn min-h-11 text-slate-600 hover:bg-slate-100 focus-visible:ring-slate-400/30 sm:min-h-0'

function NotNow({ onClick, busy }) {
  const { t } = useI18n()
  return (
    <button type="button" className={QUIET} onClick={onClick} disabled={busy} data-testid="my-card-not-now">
      {busy && <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />} {t('mc.not_now')}
    </button>
  )
}

// The drafted correction: the person checks the time and the reason, then sends it to their approver
function CorrectionForm({ action, notNow, onDone }) {
  const { t } = useI18n()
  const id = useId()
  const ref = useRef(null)
  const qc = useQueryClient()
  const [f, setF] = useState({ logout_time: action.logout_time || '', reason: action.reason || '' })
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const send = useMutation({
    mutationFn: (body) => api.post('/api/attendance/corrections', body).then((r) => r.data),
    onSuccess: () => {
      toast.success(t('mc.sent'))
      qc.invalidateQueries({ queryKey: ['corrections'] })
      onDone()
    },
    onError: (e) => {
      const r = splitErrors(e, ['logout_time', 'reason'], t('mc.send_failed'))
      setErrors(r.fields); setFormErr(r.text)
      if (e?.response?.status === 409) qc.invalidateQueries({ queryKey: KEY })
      focusFirstError(ref.current)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!/^\d{2}:\d{2}$/.test(f.logout_time)) errs.logout_time = t('mc.time_needed')
    if (f.reason.trim().length < 5) errs.reason = t('mc.reason_short')
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(ref.current); return }
    send.mutate({ date: action.date, logout_time: f.logout_time, reason: f.reason.trim() })
  }
  const time = `${id}-time`
  const reason = `${id}-reason`
  return (
    <form ref={ref} onSubmit={submit} noValidate className="mt-3 space-y-3">
      <div className="grid gap-3 sm:grid-cols-[9rem_minmax(0,1fr)]">
        <div className="min-w-0">
          <label className="label label-req" htmlFor={time}>{t('mc.checkout')}</label>
          <input id={time} type="time" dir="ltr" className="input min-h-11 sm:min-h-0" value={f.logout_time}
            onChange={(e) => set('logout_time', e.target.value)} data-testid="my-card-time" {...invalidProps(time, errors.logout_time)} />
          <FieldError id={`${time}-error`} text={errors.logout_time} />
        </div>
        <div className="min-w-0">
          <label className="label label-req" htmlFor={reason}>{t('mc.reason')}</label>
          <textarea id={reason} rows={2} maxLength={1000} className="input" value={f.reason}
            onChange={(e) => set('reason', e.target.value)} data-testid="my-card-reason" {...invalidProps(reason, errors.reason)} />
          <FieldError id={`${reason}-error`} text={errors.reason} />
        </div>
      </div>
      <p className="text-xs text-slate-500">{t('mc.approver_note')}</p>
      <FormError text={formErr} testid="my-card-error" />
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending} data-testid="my-card-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Send size={15} className="rtl:-scale-x-100" aria-hidden="true" />}
          {send.isPending ? t('mc.sending') : t('mc.send')}
        </button>
        {notNow}
      </div>
    </form>
  )
}

function Actions({ action, notNow }) {
  const panel = useAiPanel()
  const ask = action.type === 'ask' && !!panel?.canAsk
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      {action.type === 'link' && <Link to={action.to} className="btn-primary min-h-11 sm:min-h-0" data-testid="my-card-link">{action.label}</Link>}
      {ask && (
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => panel.ask(action.question)} data-testid="my-card-ask">
          <Sparkles size={15} aria-hidden="true" /> {action.label}
        </button>
      )}
      {action.type === 'ask' && action.link && (
        <Link to={action.link} className={`${ask ? 'btn-secondary' : 'btn-primary'} min-h-11 sm:min-h-0`} data-testid="my-card-link">{action.link_label}</Link>
      )}
      {notNow}
    </div>
  )
}

function Card({ card, hiding, onHide, onDone }) {
  const Icon = ICON[card.kind] || Sparkles
  const warn = card.tone === 'warning'
  const a = card.action || {}
  const notNow = <NotNow busy={hiding} onClick={() => onHide(card.key)} />
  return (
    <article className={`card p-4 ${warn ? 'border-amber-200 bg-amber-50/50' : ''}`} data-testid={`my-card-${card.kind}`} data-key={card.key}>
      <div className="flex items-start gap-3">
        <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${warn ? 'bg-amber-100 text-amber-800' : 'bg-brand-50 text-brand-700'}`}>
          <Icon size={18} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-slate-900 [overflow-wrap:anywhere]">{card.title}</h3>
          {card.text && <p className="mt-0.5 text-sm text-slate-600 [overflow-wrap:anywhere]">{card.text}</p>}
        </div>
      </div>
      {a.type === 'correction'
        ? <CorrectionForm action={a} notNow={notNow} onDone={() => onDone(card.key)} />
        : <Actions action={a} notNow={notNow} />}
    </article>
  )
}

// One section for every Home that has the person's own things; nothing at all while it loads or when it is empty
export default function MyCards() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const head = useRef(null)
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get('/api/my-cards').then((r) => r.data?.cards || []) })
  // gone from the list at once (then fetched again); the focus goes to the heading, not the page's top
  const gone = (key) => {
    qc.setQueryData(KEY, (old) => (old || []).filter((c) => c.key !== key))
    qc.invalidateQueries({ queryKey: KEY })
    head.current?.focus({ preventScroll: true })
  }
  const hide = useMutation({
    mutationFn: (key) => api.post('/api/my-cards/dismiss', { key }),
    onSuccess: (_, key) => gone(key),
    onError: (e) => toast.error(errorText(e, t('mc.not_now_failed'))),
  })
  if (q.isError) {
    if ([403, 404].includes(q.error?.response?.status)) return null
    return (
      <p className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500" data-testid="my-cards-error">
        {t('mc.load_failed')}
        <button type="button" className="min-h-11 font-medium text-brand-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:min-h-0"
          onClick={() => q.refetch()} disabled={q.isFetching}>{t('mc.retry')}</button>
      </p>
    )
  }
  const cards = q.data || []
  if (!cards.length) return null
  return (
    <section aria-labelledby="my-cards-h" className="space-y-3" data-testid="my-cards">
      <div>
        <h2 id="my-cards-h" ref={head} tabIndex={-1} className="flex items-center gap-2 text-sm font-semibold text-slate-900 focus:outline-none">
          <Sparkles size={16} className="text-brand-600" aria-hidden="true" /> {t('mc.title')}
        </h2>
        <p className="text-xs text-slate-500">{t('mc.subtitle')}</p>
      </div>
      <ul className="grid grid-cols-1 items-start gap-3 lg:grid-cols-2">
        {cards.map((c) => (
          <li key={c.key} className="min-w-0">
            <Card card={c} hiding={hide.isPending && hide.variables === c.key} onHide={(k) => hide.mutate(k)} onDone={gone} />
          </li>
        ))}
      </ul>
    </section>
  )
}
