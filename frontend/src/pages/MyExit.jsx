import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, DoorOpen, Loader2, Send, Undo2, AlertTriangle, CheckCircle2, MessageSquare, FileText, Wallet, Pencil, ClipboardList, Package, CalendarClock, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorCode, errorText, fieldErrors } from '../services/errors'
import { FieldError, errProps, fmtDay, fmtWhen, todayIso, daysBetween, letterLabel } from '../components/journeyCommon'
import { FormError } from '../components/expenseCommon'
import { FileButton, fileProblem } from '../components/vaultCommon'
import { Modal } from '../components/salaryCommon'
import { checkForm, focusFirstError } from '../services/validate'
import {
  useExitMeta, ExitStatusBadge, ExitTimeline, SettlementStatement, OPEN_STATUSES, RATING_KEYS, shortfallText, EXIT_LETTERS, meetingWhen,
  uploadResignationLetter, resignationLetterUrl, LetterPick,
} from '../components/exitCommon'
import { useI18n, fillParts } from '../i18n'
import { FormInterviewFields, MyCounselling, MyMeetings, MyChecklist } from '../components/exitDetails'

/* Phase 13: my exit (any signed-in employee), reached from a discreet "Leaving the company?" link.
 *   no open exit: the resignation form (the notice and the earliest last day first), then "Are you sure?"
 *   an open exit: where it is, the dates, the manager's note, withdraw (until HR approves), the exit interview
 *   §77: the signed resignation letter, sent after the resignation; added or replaced until HR approves
 *   §80: HR's interview form, the redundancy meetings, the separation checklist to sign, counselling information
 * The server checks every rule again (one open resignation, no past last day, ...). */

function useSetMyExit() {
  const qc = useQueryClient()
  return (exit) => {
    qc.setQueryData(['my-exit'], (old) => (old ? { ...old, exit } : old))
    qc.invalidateQueries({ queryKey: ['my-exit'] })
    for (const key of [['exits'], ['inbox'], ['inbox-count']]) qc.invalidateQueries({ queryKey: key })
  }
}

const letterErrorText = (e, t) => (errorCode(e) === 'letter_locked' ? t('myexit.letter_locked') : errorText(e, t('myexit.letter_fail')))

/* ─────────────────────────────────────────────────────────────── resign */

function ResignForm({ me, labels, reasons, onLetterError }) {
  const { t } = useI18n()
  const setExit = useSetMyExit()
  const earliest = me.earliest_last_day
  const today = me.today || todayIso()
  const [code, setCode] = useState('')
  const [reason, setReason] = useState('')
  const [day, setDay] = useState(earliest || '')
  const [file, setFile] = useState(null)
  const [step, setStep] = useState('form')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  // a past day gets its own error; the "days before your notice ends" hint would only confuse
  const early = day && earliest && day >= today && day < earliest ? daysBetween(day, earliest) : 0
  // the server takes at most 180 days after the notice ends
  const latest = earliest ? new Date(Date.parse(`${earliest}T00:00:00Z`) + 180 * 864e5).toISOString().slice(0, 10) : undefined
  const send = useMutation({
    // §77: the resignation first; a letter that fails to upload leaves it standing, to add again from the exit
    mutationFn: async (body) => {
      const exit = await api.post('/api/exits/resign', body).then((r) => r.data)
      if (!file) return { exit }
      try {
        return { exit: await uploadResignationLetter(exit.id, file) }
      } catch (e) {
        return { exit, letterError: letterErrorText(e, t) }
      }
    },
    onSuccess: ({ exit, letterError }) => {
      setExit(exit)
      onLetterError(letterError || '')
      toast.success(t('myexit.sent'))
      if (letterError) toast.error(t('myexit.letter_retry'))
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      const text = errorText(e, t('myexit.send_fail'))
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
      reason: { max: 2000, label: t('common.reason') },
      requested_last_day: { minDate: today, minDateText: t('myexit.past'),
        maxDate: latest, maxDateText: latest ? t('myexit.max_day', { date: fmtDay(latest) }) : undefined },
    })
    if (!code && reason.trim().length < 5) {
      if (reason.trim()) errs.reason = errs.reason || t('myexit.more')
      else errs.reason_code = t('myexit.pick')
    } else if (code === 'other' && reason.trim().length < 5) {
      errs.reason = errs.reason || t('myexit.other')
    }
    const bad = file ? fileProblem(file, t) : ''
    if (bad) errs.letter = bad
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    setStep('confirm')
  }
  const body = { reason_code: code || null, reason: reason.trim() || null, requested_last_day: day || null }

  return (
    <>
    <form className="card p-4 sm:p-5 space-y-4" onSubmit={next} noValidate data-testid="rs-form" aria-labelledby="rs-title">
      <div>
        <h2 id="rs-title" className="text-base font-semibold text-slate-900">{t('myexit.resign')}</h2>
        <p className="text-sm text-slate-700 mt-1 rounded-lg bg-sky-50 px-3 py-2" data-testid="rs-notice">
          {fillParts(t('myexit.notice'), { days: <b>{t('myexit.days', { n: me.notice_days })}</b>, date: <b>{fmtDay(earliest)}</b> })}
        </p>
      </div>
      <div>
        <label htmlFor="rs-reason-code" className="label">{t('myexit.main')} <span className="font-normal text-slate-400">{t('myexit.or_below')}</span></label>
        <select id="rs-reason-code" className="input min-h-11 sm:min-h-0" value={code} onChange={(e) => { setCode(e.target.value); setErrors((er) => ({ ...er, reason_code: undefined })) }}
          {...errProps('rs-reason-code', errors.reason_code)}>
          <option value="">{t('myexit.choose')}</option>
          {reasons.map((k) => <option key={k} value={k}>{labels.reasons[k] || k}</option>)}
        </select>
        <FieldError id="rs-reason-code-error" text={errors.reason_code} />
      </div>
      <div>
        <label htmlFor="rs-reason" className="label">{t('myexit.words')} <span className="font-normal text-slate-400">{t('myexit.words_note')}</span></label>
        <textarea id="rs-reason" rows={3} className="input" maxLength={2000} value={reason} onChange={(e) => { setReason(e.target.value); setErrors((er) => ({ ...er, reason: undefined })) }} {...errProps('rs-reason', errors.reason)} />
        <FieldError id="rs-reason-error" text={errors.reason} />
      </div>
      <div className="max-w-xs">
        <label htmlFor="rs-last-day" className="label">{t('myexit.day')} <span className="font-normal text-slate-400">{t('myexit.day_note')}</span></label>
        <input id="rs-last-day" type="date" className="input min-h-11 sm:min-h-0" min={today} max={latest} value={day}
          onChange={(e) => { setDay(e.target.value); setErrors((er) => ({ ...er, requested_last_day: undefined })) }} {...errProps('rs-last-day', errors.requested_last_day)} />
        <FieldError id="rs-last-day-error" text={errors.requested_last_day} />
      </div>
      {early > 0 && (
        <p className="text-sm text-amber-900 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 flex items-start gap-1.5" data-testid="rs-early">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{t(early === 1 ? 'myexit.early_one' : 'myexit.early_many', { n: early })}</span>
        </p>
      )}
      <fieldset className="space-y-2 min-w-0" data-testid="p11-rs-letter-box">
        <legend className="label">{t('myexit.letter')} <span className="font-normal text-slate-400">{t('myexit.optional')}</span></legend>
        <div className="flex flex-col sm:flex-row gap-2">
          <LetterPick id="p11-rs-letter" hint="p11-rs-letter-hint" label={file ? t('doc.f.choose_another') : t('doc.f.choose_file')} busy={send.isPending}
            error={errors.letter} onPick={(f, bad) => { setFile(f); setErrors((er) => ({ ...er, letter: bad || undefined })) }} />
        </div>
        {file && (
          <p className="text-sm text-slate-700 flex items-center gap-1.5 min-w-0" data-testid="p11-rs-letter-name">
            <FileText size={14} className="shrink-0 text-slate-400" aria-hidden="true" />
            <bdi className="truncate min-w-0" title={file.name}>{file.name}</bdi>
            <button type="button" disabled={send.isPending} data-testid="p11-rs-letter-remove"
              className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center shrink-0"
              onClick={() => { setFile(null); setErrors((er) => ({ ...er, letter: undefined })) }}
              aria-label={t('myexit.letter_remove', { name: file.name })} title={t('myexit.letter_remove', { name: file.name })}>
              <X size={14} aria-hidden="true" />
            </button>
          </p>
        )}
        <p id="p11-rs-letter-hint" className="text-xs text-slate-500">{t('myexit.letter_hint')}</p>
        <FieldError id="p11-rs-letter-error" text={errors.letter} />
      </fieldset>
      {step !== 'confirm' && <FormError text={error} testid="rs-form-error" />}
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <Link to="/dashboard" className="btn-secondary min-h-11 sm:min-h-0 justify-center">{t('common.cancel')}</Link>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" data-testid="rs-continue">{t('myexit.continue')}</button>
      </div>
    </form>
    {step === 'confirm' && (
      <Modal title={t('myexit.sure')} onClose={() => { if (!send.isPending) setStep('form') }} testid="rs-confirm" initialFocus='[data-testid="rs-send"]'
        footer={(
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStep('form')} disabled={send.isPending} data-testid="rs-back">
              <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> {t('myexit.go_back')}
            </button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={send.isPending}
              onClick={() => send.mutate(body)} data-testid="rs-send">
              {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? t('myexit.sending') : t('myexit.yes_send')}
            </button>
          </div>
        )}>
        <div className="space-y-3">
          <p className="text-sm text-slate-700">{t('myexit.told')}</p>
          <dl className="rounded-lg bg-slate-50 px-3 py-2 text-sm space-y-1">
            <div className="flex flex-wrap gap-x-2"><dt className="text-slate-500">{t('myexit.day_c')}</dt><dd className="font-medium text-slate-900">{fmtDay(day || earliest)}</dd></div>
            {code && <div className="flex flex-wrap gap-x-2"><dt className="text-slate-500">{t('myexit.reason_c')}</dt><dd className="text-slate-900">{labels.reasons[code] || code}</dd></div>}
            {file && (
              <div className="flex flex-wrap gap-x-2 min-w-0" data-testid="p11-rs-confirm-letter">
                <dt className="text-slate-500">{t('myexit.letter_c')}</dt><dd className="text-slate-900 min-w-0 [overflow-wrap:anywhere]"><bdi>{file.name}</bdi></dd>
              </div>
            )}
            {reason.trim() && <div><dt className="sr-only">{t('myexit.words_sr')}</dt><dd className="text-slate-700 whitespace-pre-line break-words">“{reason.trim()}”</dd></div>}
          </dl>
          <FormError text={error} testid="rs-error" />
        </div>
      </Modal>
    )}
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── my exit */

function Withdraw({ x }) {
  const { t } = useI18n()
  const setExit = useSetMyExit()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const withdraw = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/withdraw`, body).then((r) => r.data),
    onSuccess: (data) => { setExit(data); setOpen(false); toast.success(t('myexit.withdrawn')) },
    onError: (e) => { const text = errorText(e, t('myexit.withdraw_fail')); setError(fieldErrors(e).note || text); toast.error(text) },
  })
  return (
    <>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" data-testid="my-exit-withdraw" onClick={() => { setError(''); setOpen(true) }}>
        <Undo2 size={15} aria-hidden="true" /> {t('myexit.withdraw')}
      </button>
      {open && (
        <Modal title={t('myexit.withdraw_title')} onClose={() => { if (!withdraw.isPending) setOpen(false) }}>
          <form className="space-y-2" noValidate data-testid="my-exit-withdraw-confirm"
            onSubmit={(e) => { e.preventDefault(); setError(''); withdraw.mutate({ note: note.trim() || null }) }}>
            <p className="text-sm font-medium text-slate-900">{t('myexit.withdraw_q')}</p>
            <label htmlFor="my-withdraw-note" className="label">{t('myexit.why')} <span className="font-normal text-slate-400">{t('myexit.optional')}</span></label>
            <input id="my-withdraw-note" className="input min-h-11 sm:min-h-0" maxLength={300} value={note} disabled={withdraw.isPending}
              onChange={(e) => { setNote(e.target.value); setError('') }} {...errProps('my-withdraw-note', error)} />
            <FieldError id="my-withdraw-note-error" text={error} />
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>{t('myexit.keep')}</button>
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={withdraw.isPending} data-testid="my-exit-withdraw-yes">
                {withdraw.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} {t('myexit.yes_withdraw')}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}

/* §77: their signed letter: View any time; Add or Replace while it is with the manager (the server's rule) */
function ResignationLetter({ x, failed, onFailed }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const setExit = useSetMyExit()
  const [error, setError] = useState('')
  const f = x.resignation_file
  const open = x.status === 'requested' || x.status === 'acknowledged'
  const upload = useMutation({
    mutationFn: (file) => uploadResignationLetter(x.id, file),
    onSuccess: (data) => { setExit(data); setError(''); onFailed(''); toast.success(t('myexit.letter_saved')) },
    onError: (e) => {
      const text = letterErrorText(e, t)
      setError(text)
      toast.error(text)
      if (errorCode(e) === 'letter_locked') qc.invalidateQueries({ queryKey: ['my-exit'] })
    },
  })
  if (!f && !open) return null
  const pick = (file, bad) => { setError(bad); if (!bad) upload.mutate(file) }
  return (
    <div className="rounded-lg border border-slate-200 px-3 py-2.5 space-y-2" role="group" aria-labelledby="p11-my-letter-title" data-testid="p11-my-letter">
      <p id="p11-my-letter-title" className="text-sm font-medium text-slate-900 flex items-center gap-1.5">
        <FileText size={15} className="text-brand-600 shrink-0" aria-hidden="true" /> {t('myexit.letter')}
      </p>
      {f ? (
        <p className="text-sm text-slate-700 min-w-0 [overflow-wrap:anywhere]" data-testid="p11-my-letter-name">
          <bdi>{f.name}</bdi>{f.at && <span className="text-xs text-slate-500"> · {t('myexit.letter_added', { when: fmtWhen(f.at) })}</span>}
        </p>
      ) : (
        <p className="text-sm text-slate-500" data-testid="p11-my-letter-none">{t('myexit.letter_none')}</p>
      )}
      {failed && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900 space-y-0.5" role="alert" data-testid="p11-my-letter-failed">
          <p className="font-medium">{t('myexit.letter_retry')}</p>
          <p className="break-words">{failed}</p>
        </div>
      )}
      <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-start gap-2">
        {f && <FileButton url={resignationLetterUrl(x.id)} name={f.name} title={t('myexit.letter')} testid="p11-my-letter-view" />}
        {open && (
          <LetterPick id="p11-my-letter-file" hint="p11-my-letter-hint" busy={upload.isPending} error={error} onPick={pick}
            label={upload.isPending ? t('myexit.letter_uploading') : f ? t('myexit.letter_replace') : t('myexit.letter_add')} />
        )}
      </div>
      {open && <p id="p11-my-letter-hint" className="text-xs text-slate-500">{t('myexit.letter_hint')}</p>}
      <FieldError id="p11-my-letter-file-error" text={error} />
    </div>
  )
}

function StatusCard({ x, labels, letterError, onLetterError }) {
  const { t } = useI18n()
  const before = x.status === 'requested' || x.status === 'acknowledged'
  const resign = x.kind === 'resignation'
  const rows = [
    [t('myexit.r.asked'), resign && x.requested_last_day ? fmtDay(x.requested_last_day) : null, 'my-exit-requested'],
    [t('myexit.r.earliest'), resign && x.earliest_last_day ? t('myexit.earliest_val', { date: fmtDay(x.earliest_last_day), n: x.notice_days }) : null, 'my-exit-earliest'],
    [t('myexit.r.manager'), x.manager_last_day ? fmtDay(x.manager_last_day) : null, 'my-exit-manager-day'],
    [t('myexit.r.last'), x.last_day ? t('myexit.agreed', { date: fmtDay(x.last_day) }) : t('myexit.not_set'), 'my-exit-last-day'],
    [t('myexit.r.short'), resign && x.shortfall_days ? shortfallText(x) : null, 'my-exit-shortfall'],
  ].filter(([, v]) => v)
  return (
    <section className="card p-4 sm:p-5 space-y-3" data-testid="my-exit" aria-labelledby="my-exit-title">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="my-exit-title" className="text-base font-semibold text-slate-900 me-auto">{resign ? t('myexit.yours') : (KIND_KEYS.has(x.kind) ? t(`myexit.kind.${x.kind}`) : labels.kinds[x.kind] || t('myexit.your_exit'))}</h2>
        <ExitStatusBadge status={x.status} testid="my-exit-status" />
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {rows.map(([k, v, tid]) => (
          <div key={k} className="min-w-0"><dt className="text-xs text-slate-500">{k}</dt><dd className="text-slate-900 break-words" data-testid={tid}>{v}</dd></div>
        ))}
      </dl>
      {x.manager_note && (
        <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="my-exit-manager-note">
          <p className="text-xs text-slate-500">{fillParts(t('myexit.wrote'), { name: <bdi>{x.manager?.name || t('myexit.your_manager')}</bdi> })}</p>
          <p className="text-slate-800 whitespace-pre-line break-words">“{x.manager_note}”</p>
        </div>
      )}
      {resign && <ResignationLetter x={x} failed={letterError} onFailed={onLetterError} />}
      {x.clearance?.total > 0 && (
        <p className="text-sm text-slate-700 flex items-center gap-1.5" data-testid="my-exit-clearance">
          <ClipboardList size={14} aria-hidden="true" /> {t('myexit.clearance', { state: x.clearance.done ? t('myexit.all_done') : t('myexit.still_open', { open: x.clearance.open, total: x.clearance.total }) })}
        </p>
      )}
      {x.assets?.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 space-y-1.5" data-testid="my-exit-assets">
          <p className="text-sm font-medium text-slate-900 flex items-center gap-1.5"><Package size={15} className="text-amber-700" aria-hidden="true" /> {t('myexit.give_back')}</p>
          <ul className="text-sm text-slate-800 space-y-0.5">
            {x.assets.map((a) => (
              <li key={a.id} className="flex flex-wrap gap-x-2" data-testid={`my-exit-asset-${a.id}`}>
                <span className="font-mono" dir="ltr">{a.tag}</span> <span className="min-w-0 break-words">{a.name}</span>
                {a.status === 'lost' && <span className="text-xs font-semibold text-red-700">{t('myexit.lost')}</span>}
              </li>
            ))}
          </ul>
          <p className="text-xs text-slate-600">{t('myexit.not_returned')} <Link to="/my-assets" className="font-medium text-brand-700 underline">{t('nav.my-assets')}</Link></p>
        </div>
      )}
      {x.status === 'approved' && (
        <p className="text-sm text-slate-600 rounded-lg bg-sky-50 px-3 py-2" data-testid="my-exit-next">
          {t('myexit.next')}
        </p>
      )}
      {before ? <Withdraw x={x} /> : x.status === 'approved' && resign ? (
        <p className="text-xs text-slate-500">{t('myexit.approved')}</p>
      ) : null}
      <div className="pt-1">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-2">{t('myexit.steps')}</h3>
        <ExitTimeline x={x} testid="my-exit-timeline" fmtWhen={fmtWhen} />
      </div>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the exit interview */

function Rating({ k, label, value, onChange, error, disabled }) {
  const { t } = useI18n()
  const id = `iv-rate-${k}`
  return (
    <fieldset id={id} className="min-w-0" {...(error ? { 'aria-describedby': `${id}-error` } : {})}>
      <legend className="text-sm text-slate-800 mb-1">{label}</legend>
      <div className="flex flex-wrap items-center gap-1.5">
        {[1, 2, 3, 4, 5].map((n) => (
          <div key={n}>
            <input type="radio" id={`${id}-${n}`} name={id} value={n} checked={Number(value) === n} disabled={disabled}
              onChange={() => onChange(n)} className="peer sr-only" />
            <label htmlFor={`${id}-${n}`} aria-label={t('myexit.rate_aria', { label, n })}
              className="inline-flex items-center justify-center h-11 w-11 sm:h-9 sm:w-9 rounded-full border border-slate-200 bg-white text-sm font-medium text-slate-700 cursor-pointer hover:border-brand-400 peer-checked:bg-brand-600 peer-checked:border-brand-600 peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500">
              {n}
            </label>
          </div>
        ))}
        {value ? (
          <button type="button" className="ms-1 text-xs text-slate-500 hover:text-slate-800 underline min-h-11 sm:min-h-0" onClick={() => onChange(null)} disabled={disabled}
            aria-label={t('myexit.clear_aria', { label })}>{t('myexit.clear')}</button>
        ) : null}
      </div>
      <FieldError id={`${id}-error`} text={error} />
    </fieldset>
  )
}

function InterviewForm({ x, labels, reasons }) {
  const { t } = useI18n()
  const setExit = useSetMyExit()
  const iv = x.interview
  const [editing, setEditing] = useState(!iv)
  const [main, setMain] = useState(iv?.main_reason || x.reason_code || '')
  const [ratings, setRatings] = useState(() => ({ ...(iv?.ratings || {}) }))
  const [back, setBack] = useState(iv?.would_return === true ? 'yes' : iv?.would_return === false ? 'no' : '')
  const [comments, setComments] = useState(iv?.comments || '')
  const [anonymous, setAnonymous] = useState(!!iv?.anonymous)
  const [answers, setAnswers] = useState(() => ({ ...(iv?.answers || {}) }))      // §80: HR's form
  const form = x.interview_form
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const send = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/interview`, body).then((r) => r.data),
    onSuccess: (data) => { setExit(data); setEditing(false); setErrors({}); setError(''); toast.success(t('myexit.iv_thanks')) },
    onError: (e) => {
      const fe = fieldErrors(e)
      const text = errorText(e, t('myexit.iv_fail'))
      const shown = (k) => k === 'main_reason' || k === 'comments' || k.startsWith('ratings.') || k.startsWith('answers.')
      setErrors(fe)
      setError(Object.keys(fe).length && Object.keys(fe).every(shown) ? '' : text)
      toast.error(text)
      focusFirstError()
    },
  })
  if (!editing && iv) {
    return (
      <section className="card p-4 sm:p-5 space-y-2" data-testid="iv-thanks" aria-labelledby="iv-thanks-title">
        <h2 id="iv-thanks-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><CheckCircle2 size={18} className="text-emerald-600" aria-hidden="true" /> {t('myexit.thank_you')}</h2>
        <p className="text-sm text-slate-600">
          {iv.at ? t('myexit.iv_sent_at', { when: fmtWhen(iv.at) }) : t('myexit.iv_sent')} {iv.anonymous ? t('myexit.iv_anon') : t('myexit.iv_hr')}
        </p>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(true)} data-testid="iv-edit">
          <Pencil size={15} aria-hidden="true" /> {t('myexit.change')}
        </button>
      </section>
    )
  }
  const submit = (e) => {
    e.preventDefault()
    // InterviewIn: comments up to 2000
    const errs = checkForm({ comments }, { comments: { max: 2000, label: t('myexit.comments') } })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const r = Object.fromEntries(RATING_KEYS.filter((k) => ratings[k]).map((k) => [k, Number(ratings[k])]))
    send.mutate({
      main_reason: main || null, ratings: form ? {} : r, would_return: back === 'yes' ? true : back === 'no' ? false : null,
      comments: comments.trim() || null, anonymous, ...(form ? { answers } : {}),
    })
  }
  return (
    <form className="card p-4 sm:p-5 space-y-4" onSubmit={submit} noValidate data-testid="iv-form" aria-labelledby="iv-title">
      <div>
        <h2 id="iv-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><MessageSquare size={18} className="text-brand-600" aria-hidden="true" /> {t('myexit.iv_title')}</h2>
        <p className="text-sm text-slate-500 mt-0.5">{t('myexit.iv_intro')}</p>
      </div>
      <div>
        <label htmlFor="iv-main" className="label">{t('myexit.iv_main')}</label>
        <select id="iv-main" className="input min-h-11 sm:min-h-0" value={main} disabled={send.isPending}
          onChange={(e) => { setMain(e.target.value); setErrors((er) => ({ ...er, main_reason: undefined })) }} {...errProps('iv-main', errors.main_reason)}>
          <option value="">{t('myexit.choose')}</option>
          {reasons.map((k) => <option key={k} value={k}>{labels.reasons[k] || k}</option>)}
        </select>
        <FieldError id="iv-main-error" text={errors.main_reason} />
      </div>
      {form ? (
        <FormInterviewFields form={form} answers={answers} disabled={send.isPending} errors={errors}
          onChange={(a) => { setAnswers(a); setErrors((er) => Object.fromEntries(Object.entries(er).filter(([k]) => !k.startsWith('answers.')))) }} />
      ) : (
      <div className="space-y-3">
        <p className="text-xs text-slate-500">{t('myexit.how')}</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {RATING_KEYS.map((k) => (
            <Rating key={k} k={k} label={labels.ratings[k] || k} value={ratings[k]} disabled={send.isPending} error={errors[`ratings.${k}`]}
              onChange={(n) => { setRatings((r) => ({ ...r, [k]: n })); setErrors((er) => ({ ...er, [`ratings.${k}`]: undefined })) }} />
          ))}
        </div>
      </div>
      )}
      <div className="max-w-xs">
        <label htmlFor="iv-return" className="label">{t('myexit.come_back')}</label>
        <select id="iv-return" className="input min-h-11 sm:min-h-0" value={back} disabled={send.isPending} onChange={(e) => setBack(e.target.value)}>
          <option value="">{t('myexit.rather_not')}</option>
          <option value="yes">{t('common.yes')}</option>
          <option value="no">{t('common.no')}</option>
        </select>
      </div>
      <div>
        <label htmlFor="iv-comments" className="label">{t('myexit.anything')} <span className="font-normal text-slate-400">{t('myexit.optional')}</span></label>
        <textarea id="iv-comments" rows={3} className="input" maxLength={2000} value={comments} disabled={send.isPending}
          onChange={(e) => { setComments(e.target.value); setErrors((er) => ({ ...er, comments: undefined })) }} {...errProps('iv-comments', errors.comments)} />
        <FieldError id="iv-comments-error" text={errors.comments} />
      </div>
      <label htmlFor="iv-anonymous" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
        <input id="iv-anonymous" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={anonymous}
          disabled={send.isPending} onChange={(e) => setAnonymous(e.target.checked)} />
        <span>{t('myexit.anon_box')}</span>
      </label>
      <FormError text={error} testid="iv-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        {iv && <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setEditing(false)}>{t('common.cancel')}</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={send.isPending} data-testid="iv-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? t('myexit.sending') : t('common.send')}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── 69: the exit meeting, the letters */

function MeetingCard({ m }) {
  const { t, locale } = useI18n()
  return (
    <section className="card p-4 sm:p-5 space-y-3" data-testid="myexit-meeting" aria-labelledby="my-meeting-title">
      <div>
        <h2 id="my-meeting-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><CalendarClock size={18} className="text-brand-600" aria-hidden="true" /> {t('myexit.meeting_title')}</h2>
        <p className="text-sm text-slate-500 mt-0.5">{t('myexit.meeting_intro')}</p>
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <div className="min-w-0">
          <dt className="text-xs text-slate-500">{t('myexit.meeting_when')}</dt>
          <dd className="text-slate-900 break-words" data-testid="myexit-meeting-when">{meetingWhen(m.at, locale)} · {t('myexit.meeting_mins', { n: m.minutes })}</dd>
        </div>
        {m.place && (
          <div className="min-w-0">
            <dt className="text-xs text-slate-500">{t('myexit.meeting_place')}</dt>
            <dd className="text-slate-900 break-words" data-testid="myexit-meeting-place">{m.place}</dd>
          </div>
        )}
      </dl>
      {m.note && (
        <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="myexit-meeting-note">
          <p className="text-xs text-slate-500">{t('myexit.meeting_note')}</p>
          <p className="text-slate-800 whitespace-pre-line break-words">{m.note}</p>
        </div>
      )}
    </section>
  )
}

function LettersCard({ letters }) {
  const { t } = useI18n()
  const ready = EXIT_LETTERS.filter(([k, , , draft]) => !draft && letters?.[k])     // §77: HR's drafts are not theirs
  if (!ready.length) return null
  const name = (type) => { const k = `doc.letter.${type}`; const v = t(k); return v === k ? letterLabel(type) : v }
  return (
    <section className="card p-4 space-y-2" data-testid="my-exit-letters" aria-label={t('nav.documents')}>
      <p className="text-sm text-slate-700 flex items-center gap-2 min-w-0">
        <FileText size={16} className="text-brand-600 shrink-0" aria-hidden="true" />
        <span>{fillParts(t('myexit.letters'), { link: <Link to="/documents" className="font-medium text-brand-700 underline">{t('nav.documents')}</Link> })}</span>
      </p>
      <ul className="list-disc ps-10 text-sm text-slate-800 space-y-0.5">
        {ready.map(([k, type]) => <li key={k} data-testid={`my-exit-letter-${k}`}>{name(type)}</li>)}
      </ul>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

// §81: the exit's kind in the person's language (the API's names are English)
const KIND_KEYS = new Set(['resignation', 'termination', 'end_of_contract', 'absconding', 'retirement', 'death', 'not_confirmed', 'other', 'redundancy'])

export default function MyExit() {
  const { t } = useI18n()
  const { labels, reasons } = useExitMeta()
  const q = useQuery({ queryKey: ['my-exit'], queryFn: () => api.get('/api/exits/me').then((r) => r.data) })
  const [letterError, setLetterError] = useState('')        // §77: sent, but the letter did not upload
  const me = q.data
  const x = me?.exit
  const open = x && OPEN_STATUSES.includes(x.status)
  return (
    <div className="space-y-4 max-w-3xl" data-testid="my-exit-page">
      <Link to="/dashboard" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
        <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('nav.dashboard')}
      </Link>
      <div>
        <h1 className="page-title flex items-center gap-2"><DoorOpen size={22} className="text-brand-600" aria-hidden="true" /> {t('nav.leaving_item')}</h1>
        <p className="text-sm text-slate-500 mt-0.5">{t('myexit.subtitle')}</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('myexit.load_error')} testId="my-exit-load-error" />
      ) : open ? (
        <>
          <StatusCard x={x} labels={labels} letterError={letterError} onLetterError={setLetterError} />
          {x.meeting?.at && <MeetingCard m={x.meeting} />}
          <MyMeetings meetings={x.meetings} />
          <MyChecklist ch={x.checklist} />
          <MyCounselling c={x.counselling} />
          <InterviewForm key={x.id} x={x} labels={labels} reasons={reasons} />
          <LettersCard letters={x.letters} />
          {x.settlement && (
            <section className="card p-4 sm:p-5 space-y-2" aria-labelledby="my-fnf-title">
              <h2 id="my-fnf-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><Wallet size={18} className="text-brand-600" aria-hidden="true" /> {t('myexit.fnf')}</h2>
              <SettlementStatement s={x.settlement} testid="my-exit-fnf" />
            </section>
          )}
        </>
      ) : x?.status === 'completed' ? (
        <div className="card p-5" data-testid="my-exit-done">
          <p className="font-medium text-slate-900">{t('myexit.left_on', { date: fmtDay(x.last_day) })}</p>
          <p className="text-sm text-slate-500">{t('myexit.stay')}</p>
        </div>
      ) : (
        <>
          {x && (x.status === 'withdrawn' || x.status === 'rejected') && (
            <p className="text-sm text-slate-600 rounded-lg bg-slate-50 px-3 py-2" data-testid="my-exit-previous">
              {x.created_at ? t(`myexit.prev_${x.status}_on`, { date: fmtDay(x.created_at) }) : t(`myexit.prev_${x.status}`)}{x.closed_note ? `: “${x.closed_note}”` : '.'}
            </p>
          )}
          <ResignForm me={me} labels={labels} reasons={reasons} onLetterError={setLetterError} />
        </>
      )}
    </div>
  )
}
