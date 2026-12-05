import { useEffect, useRef, useState } from 'react'
import { Loader2, ShieldCheck, KeyRound, Smartphone, ArrowLeft, Copy, Check, Download, QrCode, Mail, RotateCw } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { FormError } from './expenseCommon'
import { FieldError, errProps } from './journeyCommon'
import { useI18n } from '../i18n'

/* Phase 17 A: the second step of signing in (on the login page), and the pieces the
 * Sign-in security page reuses:
 *   <MfaStep challenge loginId onDone onCancel />  the code (or a recovery code) after the password;
 *                                                  or, for HR past the grace period, the set-up
 *   <AuthenticatorSetup start confirm onDone />    QR code -> first code -> recovery codes
 *   <RecoveryCodes codes onContinue />             the 10 codes, shown once
 * Roadmap 18 A: the second step is the authenticator OR a code sent to the verified email and phone
 * ("Use another way" switches); HR's set-up during sign-in offers both (unless HR must use the app).
 * Phone first: 44 px targets, a numeric keypad with one-time-code autofill, no sideways scroll. */

const digitsOnly = (v) => String(v || '').replace(/\D/g, '').slice(0, 6)

export function CodeInput({ id, value, onChange, error, inputRef, autoFocus = false, testid }) {
  return (
    <>
      <input
        id={id}
        ref={inputRef}
        type="text"
        inputMode="numeric"
        pattern="[0-9]*"
        autoComplete="one-time-code"
        maxLength={7}
        dir="ltr"
        autoFocus={autoFocus}
        value={value}
        onChange={(e) => onChange(digitsOnly(e.target.value))}
        placeholder="123456"
        className="input min-h-11 text-center font-mono text-xl tracking-[0.4em]"
        data-testid={testid}
        {...errProps(id, error)}
      />
      <FieldError id={`${id}-error`} text={error} />
    </>
  )
}

function CopyButton({ text, label, testid }) {
  const { t } = useI18n()
  const [done, setDone] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setDone(true)
      setTimeout(() => setDone(false), 2000)
    } catch {
      toast.error('Could not copy. Select the text and copy it yourself.')
    }
  }
  return (
    <button type="button" onClick={copy} className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs" data-testid={testid}>
      {done ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />} {done ? t('login.mfaCopied') : (label || t('login.mfaCopy'))}
    </button>
  )
}

export function RecoveryCodes({ codes, onContinue, continueLabel }) {
  const { t } = useI18n()
  const [saved, setSaved] = useState(false)
  const text = codes.join('\n')
  const download = () => {
    const blob = new Blob([`HR Manager recovery codes (each works once)\n\n${text}\n`], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'recovery-codes.txt'
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <div className="space-y-4" data-testid="mfa-codes">
      <div className="flex items-start gap-2.5">
        <KeyRound size={18} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">{t('login.codesTitle')}</p>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('login.codesHint')}</p>
        </div>
      </div>
      <ul className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-sm text-slate-900" dir="ltr">
        {codes.map((c) => <li key={c} className="select-all break-all" data-testid="mfa-code-item">{c}</li>)}
      </ul>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={download} className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs">
          <Download size={14} aria-hidden="true" /> {t('login.codesDownload')}
        </button>
        <CopyButton text={text} label={t('login.codesCopy')} />
      </div>
      {onContinue && (
        <>
          <label className="flex min-h-11 items-center gap-2.5 text-sm text-slate-700">
            <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} className="h-5 w-5 rounded border-slate-300"
              data-testid="mfa-codes-saved" />
            {t('login.codesSaved')}
          </label>
          <button type="button" disabled={!saved} onClick={onContinue} className="btn-primary min-h-11 w-full" data-testid="mfa-codes-continue">
            {continueLabel || t('login.codesContinue')}
          </button>
        </>
      )}
    </div>
  )
}

/* start(): Promise<{ secret, otpauth_uri, qr }>; confirm(code, remember): Promise<data with recovery_codes>.
 * onDone(data) runs after the person confirmed they saved the recovery codes. */
export function AuthenticatorSetup({ start, confirm, onDone, showRemember = false, autoStart = false, doneLabel }) {
  const { t } = useI18n()
  const [setup, setSetup] = useState(null)
  const [starting, setStarting] = useState(false)
  const [code, setCode] = useState('')
  const [remember, setRemember] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [codeError, setCodeError] = useState('')
  const [result, setResult] = useState(null)
  const codeRef = useRef(null)

  const begin = async () => {
    setStarting(true)
    setError('')
    try {
      setSetup(await start())
      setTimeout(() => codeRef.current?.focus(), 0)
    } catch (e) {
      setError(errorText(e, 'Could not start the set-up'))
    } finally {
      setStarting(false)
    }
  }
  useEffect(() => { if (autoStart) begin() }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (code.length !== 6) {
      setCodeError(t('login.mfaEnterCode'))
      setTimeout(() => codeRef.current?.focus(), 0)
      return
    }
    setSaving(true)
    try {
      setResult(await confirm(code, remember))
    } catch (err) {
      const fe = fieldErrors(err)
      if (fe.code) {
        setCodeError(fe.code)
        setCode('')
      } else {
        setError(errorText(err, 'Could not turn it on'))
      }
      setTimeout(() => codeRef.current?.focus(), 0)
    } finally {
      setSaving(false)
    }
  }

  if (result) {
    return <RecoveryCodes codes={result.recovery_codes || []} onContinue={() => onDone(result)} continueLabel={doneLabel} />
  }

  return (
    <div className="space-y-4" data-testid="mfa-setup">
      <p className="text-sm text-slate-700">{t('login.mfaStep1')}</p>
      {!setup ? (
        <>
          <FormError text={error} testid="mfa-setup-error" />
          <button type="button" onClick={begin} disabled={starting} className="btn-primary min-h-11 w-full" data-testid="mfa-setup-start">
            {starting ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <QrCode size={16} aria-hidden="true" />}
            {starting ? t('login.mfaStarting') : t('login.mfaStart')}
          </button>
        </>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <p className="text-sm text-slate-700">{t('login.mfaStep2')}</p>
          <div className="flex justify-center">
            <img src={setup.qr} alt={t('login.mfaQrAlt')} className="h-48 w-48 rounded-lg border border-slate-200 bg-white p-1" data-testid="mfa-qr" />
          </div>
          <div className="rounded-lg bg-slate-50 px-3 py-2.5">
            <p className="text-xs text-slate-600">{t('login.mfaCantScan')}</p>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              <code className="min-w-0 flex-1 break-all font-mono text-sm text-slate-900 select-all" dir="ltr" data-testid="mfa-secret">
                {setup.secret.replace(/(.{4})/g, '$1 ').trim()}
              </code>
              <CopyButton text={setup.secret} />
            </div>
          </div>
          <div>
            <label htmlFor="mfa-setup-code" className="label">{t('login.mfaStep3')}</label>
            <CodeInput id="mfa-setup-code" value={code} onChange={(v) => { setCode(v); setCodeError('') }}
              error={codeError} inputRef={codeRef} testid="mfa-setup-code" />
          </div>
          {showRemember && (
            <label className="flex min-h-11 items-start gap-2.5 text-sm text-slate-700">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)}
                className="mt-0.5 h-5 w-5 shrink-0 rounded border-slate-300" data-testid="mfa-setup-remember" />
              <span>{t('login.mfaRemember')}<span className="block text-xs text-slate-500">{t('login.mfaRememberHint')}</span></span>
            </label>
          )}
          <FormError text={error} testid="mfa-setup-error" />
          <button type="submit" disabled={saving} className="btn-primary min-h-11 w-full" data-testid="mfa-setup-confirm">
            {saving ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <ShieldCheck size={16} aria-hidden="true" />}
            {saving ? t('login.mfaVerifying') : t('login.mfaTurnOn')}
          </button>
        </form>
      )}
    </div>
  )
}

/* A countdown in seconds (the 60 s before a new code). */
function useTicker(start = 0) {
  const [left, setLeft] = useState(start)
  useEffect(() => {
    if (left <= 0) return undefined
    const id = setTimeout(() => setLeft((n) => n - 1), 1000)
    return () => clearTimeout(id)
  }, [left])
  return [left, setLeft]
}

const retryAfter = (err) => Number(err?.response?.headers?.['retry-after']) || 0

function StepHeader({ icon, title, hint }) {
  return (
    <div className="flex items-start gap-3">
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-brand-50 text-brand-600">{icon}</span>
      <div className="min-w-0">
        <p className="text-base font-semibold text-slate-900">{title}</p>
        {hint && <p className="mt-0.5 text-xs leading-relaxed text-slate-500 break-words" data-testid="mfa-hint">{hint}</p>}
      </div>
    </div>
  )
}

function BackButton({ onClick, label, testid = 'mfa-back' }) {
  return (
    <button type="button" onClick={onClick} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
      data-testid={testid}>
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {label}
    </button>
  )
}

function RememberBox({ checked, onChange, testid }) {
  const { t } = useI18n()
  return (
    <label className="flex min-h-11 items-start gap-2.5 text-sm text-slate-700">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-5 w-5 shrink-0 rounded border-slate-300" data-testid={testid} />
      <span>{t('login.mfaRemember')}<span className="block text-xs text-slate-500">{t('login.mfaRememberHint')}</span></span>
    </label>
  )
}

/* The code (authenticator, or the email / phone code), or a recovery code, after the password.
 * Roadmap 18 A: "Use another way" switches between the ways the person set up. */
function VerifyStep({ challenge, onDone, onCancel, expired }) {
  const { t } = useI18n()
  const token = challenge.mfa_token
  const methods = challenge.methods || []
  const [method, setMethod] = useState(challenge.method || null)
  const [useRecovery, setUseRecovery] = useState(!challenge.method)
  const [codeTo, setCodeTo] = useState(challenge.code_to || null)
  const [notice, setNotice] = useState(challenge.code_error || '')
  const [left, setLeft] = useTicker(challenge.resend_after || 0)
  const [switching, setSwitching] = useState(false)
  const [code, setCode] = useState('')
  const [recovery, setRecovery] = useState('')
  const [remember, setRemember] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fieldError, setFieldError] = useState('')
  const codeRef = useRef(null)
  const recoveryRef = useRef(null)
  const focusField = (recoveryOn = useRecovery) => setTimeout(() => (recoveryOn ? recoveryRef : codeRef).current?.focus(), 0)

  // The code way: a (new) code to the verified email and phone. Also "Send a new code".
  const switchTo = async (m) => {
    setFieldError('')
    setError('')
    setCode('')
    setUseRecovery(false)
    if (m === 'code') {
      setSwitching(true)
      try {
        const { data } = await api.post('/api/auth/mfa/challenge/method', { mfa_token: token, method: 'code' })
        setCodeTo(data.code_to || null)
        setLeft(Number(data.resend_after) || 60)
        setNotice('')
      } catch (err) {
        if (expired(err)) return
        if (err?.response?.status === 429 && retryAfter(err) && retryAfter(err) <= 60) setLeft(retryAfter(err))
        else setNotice(errorText(err, t('login.errLoginFailed')))
      } finally {
        setSwitching(false)
      }
    }
    setMethod(m)
    focusField(false)
  }

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    const value = useRecovery ? recovery.trim() : code
    if (useRecovery ? !value : value.length !== 6) {
      setFieldError(useRecovery ? t('login.mfaEnterRecovery') : t('login.mfaEnterCode'))
      focusField()
      return
    }
    setBusy(true)
    try {
      const body = { mfa_token: token, remember_device: remember, ...(method ? { method } : {}),
        ...(useRecovery ? { recovery_code: value } : { code: value }) }
      const { data } = await api.post('/api/auth/mfa/verify', body)
      onDone(data)
    } catch (err) {
      if (expired(err)) return
      const fe = fieldErrors(err)
      const msg = fe.code || fe.recovery_code
      if (msg) {
        setFieldError(msg)
        if (!useRecovery) setCode('')
      } else {
        setError(errorText(err, t('login.errLoginFailed')))
      }
      focusField()
    } finally {
      setBusy(false)
    }
  }

  const isCode = method === 'code' && !useRecovery
  const title = useRecovery ? t('login.mfaTitle') : isCode ? t('login.mfaCodeTitle') : t('login.mfaTitle')
  const hint = useRecovery ? t('login.mfaRecoveryHint')
    : isCode ? (codeTo?.length ? t('login.mfaCodeHint', { to: codeTo.join(', ') }) : '') : t('login.mfaHint')
  const others = methods.filter((m) => m !== method || useRecovery)

  return (
    <form onSubmit={submit} className="space-y-5" noValidate data-testid="mfa-step">
      <StepHeader icon={isCode ? <Mail size={20} aria-hidden="true" /> : <ShieldCheck size={20} aria-hidden="true" />}
        title={title} hint={hint} />
      {notice && (
        <p className="rounded-lg bg-amber-50 px-3 py-2.5 text-sm text-amber-900 break-words" role="status" data-testid="mfa-notice">{notice}</p>
      )}
      {useRecovery ? (
        <div>
          <label htmlFor="mfa-recovery" className="label">{t('login.mfaRecovery')}</label>
          <input id="mfa-recovery" ref={recoveryRef} type="text" autoComplete="off" autoCapitalize="none" spellCheck={false} dir="ltr"
            autoFocus value={recovery} onChange={(e) => { setRecovery(e.target.value); setFieldError('') }}
            placeholder="abcde-fghjk" className="input min-h-11 font-mono" data-testid="mfa-recovery"
            {...errProps('mfa-recovery', fieldError)} />
          <FieldError id="mfa-recovery-error" text={fieldError} />
        </div>
      ) : (
        <div>
          <label htmlFor="mfa-code" className="label">{t('login.mfaCode')}</label>
          <CodeInput id="mfa-code" value={code} onChange={(v) => { setCode(v); setFieldError('') }} error={fieldError}
            inputRef={codeRef} autoFocus testid="mfa-code" />
        </div>
      )}
      <RememberBox checked={remember} onChange={setRemember} testid="mfa-remember" />
      <FormError text={error} testid="mfa-error" />
      <button type="submit" disabled={busy || switching} className="btn-primary min-h-11 w-full" data-testid="mfa-verify">
        {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
        {busy ? t('login.mfaVerifying') : t('login.mfaVerify')}
      </button>
      {isCode && (
        <button type="button" onClick={() => switchTo('code')} disabled={left > 0 || switching} aria-live="polite"
          className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700 disabled:text-slate-400"
          data-testid="mfa-resend">
          {switching ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <RotateCw size={15} aria-hidden="true" />}
          {left > 0 ? t('login.codeResendIn', { n: left }) : t('login.codeResend')}
        </button>
      )}
      {others.length > 0 && (
        <div className="space-y-1 border-t border-slate-100 pt-3" data-testid="mfa-other-ways">
          <p className="text-xs font-medium text-slate-500">{t('login.mfaOtherWay')}</p>
          {others.map((m) => (
            <button key={m} type="button" onClick={() => switchTo(m)} disabled={switching}
              className="flex min-h-11 w-full items-center gap-2 text-start text-sm font-medium text-brand-600 hover:text-brand-700"
              data-testid={`mfa-way-${m}`}>
              {m === 'code' ? <Mail size={15} aria-hidden="true" /> : <Smartphone size={15} aria-hidden="true" />}
              {m === 'code' ? t('login.mfaWayCode') : t('login.mfaWayApp')}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <BackButton onClick={onCancel} label={t('login.mfaBack')} />
        {(method || !useRecovery) && (
          <button type="button" onClick={() => { const on = !useRecovery; setUseRecovery(on); setFieldError(''); setError(''); focusField(on) }}
            className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700" data-testid="mfa-use-recovery">
            <KeyRound size={15} aria-hidden="true" />
            {useRecovery ? (method === 'code' ? t('login.mfaWayCode') : t('login.mfaUseApp')) : t('login.mfaUseRecovery')}
          </button>
        )}
      </div>
    </form>
  )
}

/* Roadmap 18 A: HR setting up "code by email and phone" during sign-in: prove the email or phone
 * on record with a code, which turns the code way on and signs in. */
function CodeWaySetup({ challenge, onDone, onBack, expired }) {
  const { t } = useI18n()
  const token = challenge.mfa_token
  const c = challenge.contacts || {}
  const options = [['email', c.email, c.email_verified], ['phone', c.phone, c.phone_verified]].filter(([, v]) => v)
  const [channel, setChannel] = useState(options[0]?.[0] || null)
  const [sentTo, setSentTo] = useState(null)
  const [left, setLeft] = useTicker(0)
  const [code, setCode] = useState('')
  const [remember, setRemember] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [codeError, setCodeError] = useState('')
  const [result, setResult] = useState(null)
  const codeRef = useRef(null)

  const send = async () => {
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post('/api/auth/mfa/setup/code/send', { mfa_token: token, channel })
      setSentTo((data.to || []).join(', '))
      setLeft(Number(data.resend_after) || 60)
      setTimeout(() => codeRef.current?.focus(), 0)
    } catch (err) {
      if (expired(err)) return
      if (err?.response?.status === 429 && retryAfter(err) && retryAfter(err) <= 60) {
        setLeft(retryAfter(err))
        setSentTo((v) => v || options.find(([k]) => k === channel)?.[1] || '')
      } else setError(errorText(err, t('login.errLoginFailed')))
    } finally {
      setBusy(false)
    }
  }

  const confirm = async (e) => {
    e.preventDefault()
    setError('')
    if (code.length !== 6) { setCodeError(t('login.mfaEnterCode')); setTimeout(() => codeRef.current?.focus(), 0); return }
    setBusy(true)
    try {
      const { data } = await api.post('/api/auth/mfa/setup/code/confirm', { mfa_token: token, channel, code, remember_device: remember })
      if (data.recovery_codes?.length) setResult(data)
      else onDone(data)
    } catch (err) {
      if (expired(err)) return
      const fe = fieldErrors(err)
      if (fe.code) { setCodeError(fe.code); setCode('') } else setError(errorText(err, t('login.errLoginFailed')))
      setTimeout(() => codeRef.current?.focus(), 0)
    } finally {
      setBusy(false)
    }
  }

  if (result) return <RecoveryCodes codes={result.recovery_codes} onContinue={() => onDone(result)} />
  if (!options.length) {
    return (
      <div className="space-y-4">
        <p className="rounded-lg bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status">{t('login.mfaSetupNoContact')}</p>
        <BackButton onClick={onBack} label={t('login.mfaSetupBackChoice')} testid="mfa-setup-back-choice" />
      </div>
    )
  }
  return (
    <div className="space-y-4" data-testid="mfa-setup-code-way">
      {!sentTo ? (
        <>
          <fieldset>
            <legend className="text-sm text-slate-700">{t('login.mfaSetupPick')}</legend>
            <div className="mt-2 space-y-2">
              {options.map(([k, masked, ok]) => (
                <label key={k} className="flex min-h-11 items-center gap-2.5 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-800">
                  <input type="radio" name="mfa-setup-channel" value={k} checked={channel === k} onChange={() => setChannel(k)}
                    className="h-5 w-5 shrink-0" data-testid={`mfa-setup-channel-${k}`} />
                  <span className="min-w-0 flex-1 break-all">
                    <span className="block text-xs text-slate-500">{k === 'email' ? t('login.mfaEmail') : t('login.mfaPhone')}</span>
                    <span dir="ltr">{masked}</span>
                  </span>
                  {ok && <span className="shrink-0 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">{t('login.mfaVerified')}</span>}
                </label>
              ))}
            </div>
          </fieldset>
          <FormError text={error} testid="mfa-setup-code-error" />
          <button type="button" onClick={send} disabled={busy || !channel} className="btn-primary min-h-11 w-full" data-testid="mfa-setup-code-send">
            {busy ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Mail size={16} aria-hidden="true" />}
            {busy ? t('login.codeSending') : t('login.mfaSetupSend')}
          </button>
        </>
      ) : (
        <form onSubmit={confirm} className="space-y-4" noValidate>
          <p className="rounded-lg bg-emerald-50 px-3 py-2.5 text-sm text-emerald-900 break-words" role="status" data-testid="mfa-setup-code-sent">
            {t('login.mfaCodeHint', { to: sentTo })}
          </p>
          <div>
            <label htmlFor="mfa-setup-code-input" className="label">{t('login.codeEnter')}</label>
            <CodeInput id="mfa-setup-code-input" value={code} onChange={(v) => { setCode(v); setCodeError('') }} error={codeError}
              inputRef={codeRef} autoFocus testid="mfa-setup-code-input" />
          </div>
          <RememberBox checked={remember} onChange={setRemember} testid="mfa-setup-code-remember" />
          <FormError text={error} testid="mfa-setup-code-error" />
          <button type="submit" disabled={busy} className="btn-primary min-h-11 w-full" data-testid="mfa-setup-code-confirm">
            {busy ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <ShieldCheck size={16} aria-hidden="true" />}
            {busy ? t('login.mfaVerifying') : t('login.mfaTurnOn')}
          </button>
          <button type="button" onClick={send} disabled={left > 0 || busy} aria-live="polite"
            className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700 disabled:text-slate-400"
            data-testid="mfa-setup-code-resend">
            <RotateCw size={15} aria-hidden="true" /> {left > 0 ? t('login.codeResendIn', { n: left }) : t('login.codeResend')}
          </button>
        </form>
      )}
      <BackButton onClick={onBack} label={t('login.mfaSetupBackChoice')} testid="mfa-setup-back-choice" />
    </div>
  )
}

/* HR past the grace period: set up the second step during sign-in, the authenticator or (roadmap 18 A)
 * codes by email and phone, unless HR must use the authenticator. */
function SetupStep({ challenge, onDone, onCancel, expired }) {
  const { t } = useI18n()
  const token = challenge.mfa_token
  const ways = challenge.setup_methods?.length ? challenge.setup_methods : ['app']
  const [way, setWay] = useState(ways.length === 1 ? ways[0] : null)
  const guard = (p) => p.then((r) => r.data).catch((err) => { if (!expired(err)) throw err; return new Promise(() => {}) })
  const choice = ways.length > 1
  return (
    <div className="space-y-5" data-testid="mfa-step">
      <StepHeader icon={<Smartphone size={20} aria-hidden="true" />} title={t('login.mfaSetupTitle')}
        hint={choice ? t('login.mfaSetupHintChoice') : t('login.mfaSetupHint')} />
      {!way && (
        <div className="space-y-2" data-testid="mfa-setup-ways">
          {[['app', <Smartphone key="i" size={18} aria-hidden="true" />, t('login.mfaSetupApp'), t('login.mfaSetupAppHint')],
            ['code', <Mail key="i" size={18} aria-hidden="true" />, t('login.mfaSetupCode'), t('login.mfaSetupCodeHint')]]
            .filter(([k]) => ways.includes(k)).map(([k, icon, label, hint]) => (
              <button key={k} type="button" onClick={() => setWay(k)} data-testid={`mfa-setup-way-${k}`}
                className="flex min-h-11 w-full items-start gap-3 rounded-lg border border-slate-200 bg-white px-3 py-3 text-start hover:border-brand-300 hover:bg-brand-50/40">
                <span className="mt-0.5 shrink-0 text-brand-600">{icon}</span>
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-slate-900">{label}</span>
                  <span className="block text-xs text-slate-500">{hint}</span>
                </span>
              </button>
            ))}
        </div>
      )}
      {way === 'app' && (
        <AuthenticatorSetup
          showRemember
          start={() => guard(api.post('/api/auth/mfa/setup/start', { mfa_token: token }))}
          confirm={(c, rememberIt) => guard(api.post('/api/auth/mfa/setup/confirm', { mfa_token: token, code: c, remember_device: rememberIt }))}
          onDone={onDone}
        />
      )}
      {way === 'code' && <CodeWaySetup challenge={challenge} onDone={onDone} onBack={() => setWay(null)} expired={expired} />}
      {way === 'app' && choice && <BackButton onClick={() => setWay(null)} label={t('login.mfaSetupBackChoice')} testid="mfa-setup-back-choice" />}
      <BackButton onClick={onCancel} label={t('login.mfaBack')} />
    </div>
  )
}

export default function MfaStep({ challenge: first, onDone, onCancel }) {
  const { t } = useI18n()
  const [challenge, setChallenge] = useState(first)
  // The step's token lives 5 minutes: after that, back to the password
  const expired = (err) => {
    if (err?.response?.status !== 401) return false
    toast.error(t('login.mfaExpired'))
    onCancel()
    return true
  }
  // Roadmap 18: after the right code an HR person who must use the authenticator gets its set-up next
  const finish = (data) => (data?.mfa_required ? setChallenge(data) : onDone(data))
  if (challenge.setup_required) {
    return <SetupStep key={challenge.mfa_token} challenge={challenge} onDone={finish} onCancel={onCancel} expired={expired} />
  }
  return <VerifyStep key={challenge.mfa_token} challenge={challenge} onDone={finish} onCancel={onCancel} expired={expired} />
}
