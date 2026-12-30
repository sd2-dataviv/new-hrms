import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { AlertTriangle, KeyRound, Loader2 } from 'lucide-react'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { useI18n } from '../i18n'

/* Phase 11 B / C: what the candidate's link pages share (/offer/:token, /join/:token).
 * No sign-in there: every call passes `__public` (services/api.js), and when messaging is on
 * a 6-digit code to the phone opens a session kept in sessionStorage per link and sent as
 * the X-Link-Session header.
 *
 *   <LinkCodeStep base ns prefix info notice onVerified onGone />   the code step
 *     base    the link's API path, e.g. /api/public/offer/{token}  (POST base/otp, base/verify)
 *     ns      the i18n area for the words ('offer' -> offer.codeIntro, ...)
 *     prefix  the test ids / element ids ('offer' -> offer-code-step, #offer-code, ...)
 *   readSession(key) / writeSession(key, value), statusOf, isGone, sayError, useLongDate, <Problem /> */

export const PUBLIC = { __public: true }

export function readSession(key) {
  try { return sessionStorage.getItem(key) || '' } catch { return '' }
}
export function writeSession(key, value) {
  try {
    if (value) sessionStorage.setItem(key, value)
    else sessionStorage.removeItem(key)
  } catch { /* private mode: the session lives in memory only */ }
}

export const statusOf = (e) => e?.response?.status
export const isGone = (e) => statusOf(e) === 404 || statusOf(e) === 410
// The server's own sentence for a 429 here says when to try again ("...in 42 seconds")
export const sayError = (e, fallback) => (statusOf(e) === 429 && typeof e?.response?.data?.detail === 'string'
  ? e.response.data.detail : errorText(e, fallback))
export const retryAfter = (e) => {
  const n = Number(e?.response?.headers?.['retry-after'])
  return Number.isFinite(n) && n > 0 ? Math.ceil(n) : 0
}
// "We'll send a code to {phone}" with the number kept left to right inside Hindi / Arabic text
export function WithNumber({ text, value }) {
  const [before, after = ''] = String(text).split('{phone}')
  return <>{before}<bdi dir="ltr" className="whitespace-nowrap" style={{ unicodeBidi: 'isolate' }}>{value}</bdi>{after}</>
}

// 12: the pay in the page's language: {amount, currency, per: day|hour|month|piece}
export function usePayText() {
  const { t, fmtNumber, locale } = useI18n()
  return (p, fallback) => {
    if (!p) return fallback || ''
    if (p.per === 'piece') return t('pay.piece')
    if (p.per === 'unpaid') return t('pay.unpaid')
    // lakh grouping (2,05,000) for rupees only: JMD 205,000 in English
    const num = (v, o) => (p.currency && p.currency !== 'INR' && locale === 'en-IN' ? Number(v).toLocaleString('en', o) : fmtNumber(v, o))
    const money = `${p.currency || ''} ${num(p.amount || 0, { maximumFractionDigits: 2 })}`.trim()
    // 28 R: no salary structure in an Indian company, so the amount is Basic (gross = Basic + 40 % HRA)
    if (p.basic_only && p.gross_month) return t('pay.basicGross', { basic: money, gross: `${p.currency || ''} ${num(p.gross_month, { maximumFractionDigits: 2 })}`.trim() })
    const main = p.stipend ? t('pay.stipend', { money }) : t(`pay.per_${p.per}`, { money })
    return p.monthly_estimate ? `${main} ${t('pay.aboutMonth', { money: `${p.currency || ''} ${num(p.monthly_estimate, { maximumFractionDigits: 0 })}`.trim(), days: p.days_per_month })}` : main
  }
}
export const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

// "21 April" (this year) / "21 April 2027", in the page's language
export function useLongDate() {
  const { fmtDate } = useI18n()
  return (iso) => {
    if (!iso) return ''
    const s = String(iso)
    const d = new Date(s.length === 10 ? `${s}T12:00:00` : /[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
    if (Number.isNaN(d.getTime())) return s
    return fmtDate(d, { day: 'numeric', month: 'long', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) })
  }
}

export function Problem({ text, testid }) {
  if (!text) return null
  return (
    <p className="flex items-start gap-2 text-base text-red-700" role="alert" data-testid={testid}>
      <AlertTriangle size={18} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{text}</span>
    </p>
  )
}

/* ─────────────────────────────────────────────────────────────── the code to the phone */

export default function LinkCodeStep({ base, ns, prefix, info, notice, onVerified, onGone, verifyLabel, verifyingLabel }) {
  const { t } = useI18n()
  const k = (name) => t(`${ns}.${name}`)
  const [sentTo, setSentTo] = useState('')
  const [wait, setWait] = useState(0)
  const [code, setCode] = useState('')
  const [codeErr, setCodeErr] = useState('')
  const [err, setErr] = useState('')
  const [recent, setRecent] = useState(false)     // asked again within a minute: the code already sent still works
  const inputRef = useRef(null)

  useEffect(() => {
    if (wait <= 0) return undefined
    const h = setInterval(() => setWait((w) => (w > 1 ? w - 1 : 0)), 1000)
    return () => clearInterval(h)
  }, [wait > 0]) // eslint-disable-line react-hooks/exhaustive-deps

  const send = useMutation({
    mutationFn: () => api.post(`${base}/otp`, {}, PUBLIC).then((r) => r.data),
    onSuccess: (d) => {
      setErr('')
      setCodeErr('')
      if (d && d.otp_required === false) { onVerified(''); return }
      setRecent(false)
      setSentTo(d?.sent_to || info.phone || '')
      setWait(Number(d?.resend_in) || 60)
      setTimeout(() => inputRef.current?.focus(), 0)
    },
    onError: (e) => {
      if (isGone(e)) { onGone(errorText(e, k('errLoad'))); return }
      if (e?.response?.data?.code === 'otp_recently_sent') {         // not a problem: use the code from a moment ago
        setErr('')
        setRecent(true)
        setSentTo(info.phone || '')
        setWait(retryAfter(e))
        setTimeout(() => inputRef.current?.focus(), 0)
        return
      }
      setErr(sayError(e, k('errSend')))
      if (statusOf(e) === 429) setWait(retryAfter(e))
    },
  })

  const verify = useMutation({
    mutationFn: (c) => api.post(`${base}/verify`, { code: c }, PUBLIC).then((r) => r.data),
    onSuccess: (d) => { setErr(''); setCodeErr(''); onVerified(d?.session || '') },
    onError: (e) => {
      const s = statusOf(e)
      const detail = String(e?.response?.data?.detail || '')
      if (s === 410 && /code/i.test(detail)) { setCodeErr(k('codeExpired')); setWait(0); setCode(''); return }
      if (isGone(e)) { onGone(errorText(e, k('errLoad'))); return }
      if (s === 422) { setCodeErr(fieldErrors(e).code || errorText(e, k('errVerify'))); return }
      setErr(sayError(e, k('errVerify')))
      if (s === 429) setWait(retryAfter(e))
    },
  })

  const submit = (e) => {
    e.preventDefault()
    if (!/^\d{6}$/.test(code)) { setCodeErr(k('codeLength')); inputRef.current?.focus(); return }
    setCodeErr('')
    verify.mutate(code)
  }

  return (
    <section className="card p-5 space-y-4" aria-labelledby={`${prefix}-code-title`} data-testid={`${prefix}-code-step`}>
      <div>
        <h2 id={`${prefix}-code-title`} className="text-lg font-semibold flex items-center gap-2">
          <KeyRound size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
          <span><WithNumber text={k('codeIntro')} value={info.phone} /></span>
        </h2>
        <p className="text-sm text-slate-500 mt-1">{k('codeWhy')}</p>
      </div>
      {notice && <p className="text-base text-amber-800" role="status" data-testid={`${prefix}-session-ended`}>{notice}</p>}
      <button type="button" className="btn-primary w-full min-h-12 text-base justify-center" data-testid={`${prefix}-send-code`}
        disabled={send.isPending || wait > 0} onClick={() => send.mutate()}>
        {send.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
        {send.isPending ? k('sending') : sentTo ? k('sendNewCode') : k('sendCode')}
      </button>
      {sentTo && (
        <p className="text-base text-emerald-700" role="status" data-testid={`${prefix}-code-sent`}>
          <WithNumber text={recent ? k('useRecent') : k('codeSent')} value={sentTo} />
        </p>
      )}
      {wait > 0 && (
        <p className="text-sm text-slate-500" aria-live="off" data-testid={`${prefix}-resend-wait`}>{t(`${ns}.resendIn`, { time: clock(wait) })}</p>
      )}
      <Problem text={err} testid={`${prefix}-code-error`} />
      <form onSubmit={submit} className="space-y-2" noValidate>
        <label htmlFor={`${prefix}-code`} className="label text-base">{k('codeLabel')}</label>
        <input id={`${prefix}-code`} ref={inputRef} className="input min-h-12 text-2xl tracking-[0.4em] text-center font-mono" dir="ltr"
          inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]*" maxLength={6} value={code}
          onChange={(e) => { setCode(e.target.value.replace(/\D/g, '').slice(0, 6)); if (codeErr) setCodeErr('') }}
          aria-invalid={codeErr ? true : undefined} aria-describedby={codeErr ? `${prefix}-code-msg` : undefined} />
        {codeErr && <p id={`${prefix}-code-msg`} className="text-base text-red-700" role="alert" data-testid={`${prefix}-code-field-error`}>{codeErr}</p>}
        <button type="submit" className="btn-primary w-full min-h-12 text-base justify-center" data-testid={`${prefix}-verify`} disabled={verify.isPending}>
          {verify.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
          {verify.isPending ? t(verifyingLabel || `${ns}.opening`) : t(verifyLabel || `${ns}.openLetter`)}
        </button>
      </form>
    </section>
  )
}
