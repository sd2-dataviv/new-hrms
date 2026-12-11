import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation } from 'react-router-dom'
import { Loader2, Mail, Smartphone, BadgeCheck, RotateCw, MailWarning, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { FormError } from './expenseCommon'
import { CodeInput } from './MfaStep'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'

/* Roadmap 18 D: "Verify my email / phone". A 6-digit code to the address (the one code that goes to an
 * address not verified yet), then the code: the address is marked verified. Used on Sign-in security,
 * My profile, and the banner after a sign-in with an email not verified yet (skippable: never blocks).
 *   <VerifyContact channel masked verified onVerified />   one row: the address, its badge, "Verify"
 *   <VerifyEmailBanner />                                   in the app shell, after such a sign-in
 * Phone first: 44 px targets, numeric keypad with one-time-code autofill, RTL-safe. */

const retryAfter = (err) => Number(err?.response?.headers?.['retry-after']) || 0

export function VerifiedBadge({ verified, testid }) {
  const { t } = useI18n()
  if (!verified) return null
  return (
    <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700"
      data-testid={testid}>
      <BadgeCheck size={12} aria-hidden="true" /> {t('login.mfaVerified')}
    </span>
  )
}

/* The send-then-confirm form. onVerified(data) after the right code. */
export function VerifyCodeForm({ channel, onVerified, onCancel, autoSend = true, testid }) {
  const { t } = useI18n()
  const [sentTo, setSentTo] = useState(null)
  const [left, setLeft] = useState(0)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [codeError, setCodeError] = useState('')
  const ref = useRef(null)
  useEffect(() => {
    if (left <= 0) return undefined
    const id = setTimeout(() => setLeft((n) => n - 1), 1000)
    return () => clearTimeout(id)
  }, [left])

  const send = async () => {
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post('/api/security/verify/send', { channel })
      setSentTo((data.to || []).join(', ') || '…')
      setLeft(Number(data.resend_after) || 60)
      setTimeout(() => ref.current?.focus(), 0)
    } catch (err) {
      if (err?.response?.status === 429 && retryAfter(err) && retryAfter(err) <= 60) {
        setLeft(retryAfter(err))
        setSentTo((v) => v || '…')
      } else setError(errorText(err, t('profile.code_send_failed')))
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => { if (autoSend) send() }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const confirm = async (e) => {
    e.preventDefault()
    setError('')
    if (code.length !== 6) { setCodeError(t('login.codeEnterError')); setTimeout(() => ref.current?.focus(), 0); return }
    setBusy(true)
    try {
      const { data } = await api.post('/api/security/verify/confirm', { channel, code })
      onVerified(data)
    } catch (err) {
      const fe = fieldErrors(err)
      if (fe.code) { setCodeError(fe.code); setCode('') } else setError(errorText(err, t('profile.code_check_failed')))
      setTimeout(() => ref.current?.focus(), 0)
    } finally {
      setBusy(false)
    }
  }

  const id = `${testid}-input`
  return (
    <form onSubmit={confirm} noValidate className="mt-2 space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3" data-testid={testid}>
      {sentTo ? (
        <p className="text-sm text-slate-700 break-words" role="status" data-testid={`${testid}-sent`}>
          {t('login.mfaCodeHint', { to: sentTo })}
        </p>
      ) : busy && <p className="flex items-center gap-2 text-sm text-slate-600"><Loader2 size={15} className="animate-spin" aria-hidden="true" /> {t('login.codeSending')}</p>}
      {sentTo && (
        <div>
          <label htmlFor={id} className="label">{t('login.codeEnter')}</label>
          <CodeInput id={id} value={code} onChange={(v) => { setCode(v); setCodeError('') }} error={codeError} inputRef={ref} testid={id} />
        </div>
      )}
      <FormError text={error} testid={`${testid}-error`} />
      <div className="flex flex-wrap items-center gap-2">
        {sentTo ? (
          <button type="submit" disabled={busy} className="btn-primary min-h-11 sm:min-h-0" data-testid={`${testid}-confirm`}>
            {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {t('login.verifyConfirm')}
          </button>
        ) : !busy && (
          <button type="button" onClick={send} className="btn-primary min-h-11 sm:min-h-0" data-testid={`${testid}-send`}>
            {t('login.verifySend')}
          </button>
        )}
        {sentTo && (
          <button type="button" onClick={send} disabled={left > 0 || busy} aria-live="polite"
            className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700 disabled:text-slate-400"
            data-testid={`${testid}-resend`}>
            <RotateCw size={15} aria-hidden="true" /> {left > 0 ? t('login.codeResendIn', { n: left }) : t('login.codeResend')}
          </button>
        )}
        {onCancel && (
          <button type="button" onClick={onCancel} className="btn-secondary min-h-11 sm:min-h-0">{t('login.verifyLater')}</button>
        )}
      </div>
    </form>
  )
}

/* One address: email or phone, masked, its verified badge, and "Verify" when it isn't. */
export function VerifyContact({ channel, masked, verified, onVerified }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const label = channel === 'email' ? t('login.mfaEmail') : t('login.mfaPhone')
  return (
    <li className="py-3" data-testid={`verify-${channel}`}>
      <div className="flex flex-wrap items-center gap-2">
        {channel === 'email' ? <Mail size={18} className="shrink-0 text-slate-400" aria-hidden="true" />
          : <Smartphone size={18} className="shrink-0 text-slate-400" aria-hidden="true" />}
        <div className="min-w-0 flex-1">
          <p className="text-xs text-slate-500">{label}</p>
          <p className="text-sm text-slate-900 break-all" dir="ltr">{masked || '—'}</p>
        </div>
        <VerifiedBadge verified={verified} testid={`verify-${channel}-badge`} />
        {masked && !verified && !open && (
          <button type="button" onClick={() => setOpen(true)} className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs"
            data-testid={`verify-${channel}-open`}>
            {t('login.verifySend')}
          </button>
        )}
      </div>
      {open && !verified && (
        <VerifyCodeForm channel={channel} testid={`verify-${channel}-form`} onCancel={() => setOpen(false)}
          onVerified={(data) => { setOpen(false); toast.success(t(channel === 'phone' ? 'login.verifyPhoneDone' : 'login.verifyDone')); onVerified?.(data) }} />
      )}
    </li>
  )
}

/* After a sign-in with an email not verified yet (the sign-in answer said verify_email): ask, once
 * per sign-in. "Later" hides it; the next sign-in asks again. Never blocks anything. */
export default function VerifyEmailBanner() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const { user, clearVerifyEmail } = useAuth()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const on = !!user?.verify_email && !user?.alumni
  const q = useQuery({
    queryKey: ['security-me'],
    queryFn: () => api.get('/api/security/me').then((r) => r.data),
    enabled: on,
    staleTime: 5 * 60_000,
    retry: false,
  })
  const contacts = q.data?.contacts
  if (!on || !contacts?.email || contacts.email_verified || pathname.startsWith('/security')) return null
  const done = () => {
    toast.success(t('login.verifyDone'))
    clearVerifyEmail()
    qc.invalidateQueries({ queryKey: ['security-me'] })
    qc.invalidateQueries({ queryKey: ['profile-me'] })
  }
  return (
    <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status"
      data-testid="verify-email-banner">
      <div className="flex flex-wrap items-start gap-2">
        <MailWarning size={16} className="mt-0.5 shrink-0 text-amber-600" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">{t('login.verifyTitle')}</p>
          <p className="mt-0.5 text-xs leading-relaxed break-words">
            {t('login.verifyText', { email: contacts.email })}
          </p>
        </div>
        {!open && (
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => setOpen(true)} className="btn-primary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs"
              data-testid="verify-email-banner-send">{t('login.verifySend')}</button>
            <button type="button" onClick={clearVerifyEmail} className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs"
              data-testid="verify-email-banner-later" aria-label={t('login.verifyLater')}>
              <X size={14} aria-hidden="true" /> {t('login.verifyLater')}
            </button>
          </div>
        )}
      </div>
      {open && <VerifyCodeForm channel="email" testid="verify-email-banner-form" onCancel={clearVerifyEmail} onVerified={done} />}
    </div>
  )
}
