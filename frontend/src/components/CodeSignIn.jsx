import { useEffect, useRef, useState } from 'react'
import { Loader2, MessageSquareText, ArrowLeft, UserRound, RotateCw } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { FormError } from './expenseCommon'
import { FieldError, errProps } from './journeyCommon'
import { CodeInput } from './MfaStep'
import { useI18n } from '../i18n'

/* Roadmap 17: a one-time code instead of a password, and the pieces "Forgot password" reuses.
 *   <CodeSignIn onDone />          the login page's "Code on my phone" tab: number -> code -> (choose) -> tokens
 *   <LoginStep ... />              the mobile number / employee code (/ email) and "Send code"
 *   <CodeStep ... />               the 6-digit code, the resend countdown, "Use another number"
 *   <ChoosePerson ... />           a shared phone: first name + employee code only
 * Phone first: 44 px targets, a numeric keypad with one-time-code autofill, no sideways scroll, RTL-safe.
 * The server answers the same whether or not the login belongs to anyone, and so does this page. */

export function useCountdown() {
  const [left, setLeft] = useState(0)
  useEffect(() => {
    if (left <= 0) return undefined
    const id = setTimeout(() => setLeft((n) => n - 1), 1000)
    return () => clearTimeout(id)
  }, [left])
  return [left, setLeft]
}

const retryAfter = (err) => Number(err?.response?.headers?.['retry-after']) || 0

/* POST /api/auth/code/send. Returns the seconds to wait before the next code. */
export async function sendCode(login, purpose) {
  const { data } = await api.post('/api/auth/code/send', { login, purpose })
  return Number(data?.resend_after) || 60
}

export function LoginStep({ id, label, hint, placeholder, value, onChange, onSent, purpose, inputMode = 'tel', needText, testid }) {
  const { t } = useI18n()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const ref = useRef(null)
  const focus = () => setTimeout(() => ref.current?.focus(), 0)

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    const login = value.trim()
    if (!login) { setError(needText); focus(); return }
    setBusy(true)
    try {
      onSent(login, await sendCode(login, purpose))
    } catch (err) {
      const fe = fieldErrors(err)
      if (fe.login) { setError(fe.login); focus() } else if (err?.response?.status === 429 && retryAfter(err) && retryAfter(err) <= 60) {
        onSent(login, retryAfter(err))           // a code was just sent: it still works
      } else setFormError(errorText(err, t('login.errLoginFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate data-testid={testid}>
      <div>
        <label htmlFor={id} className="label label-req">{label}</label>
        <input id={id} ref={ref} type="text" inputMode={inputMode} autoComplete="username" autoCapitalize="none" spellCheck={false}
          dir="ltr" required value={value} onChange={(e) => { onChange(e.target.value); setError('') }}
          placeholder={placeholder} className="input min-h-11 py-2.5" data-testid={`${testid}-login`} {...errProps(id, error)} />
        <FieldError id={`${id}-error`} text={error} />
        {!error && hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
      </div>
      <FormError text={formError} testid={`${testid}-error`} />
      <button type="submit" disabled={busy} className="btn-primary min-h-11 w-full py-2.5" data-testid={`${testid}-send`}>
        {busy ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <MessageSquareText size={16} aria-hidden="true" />}
        {busy ? t('login.codeSending') : t('login.codeSend')}
      </button>
    </form>
  )
}

/* verify(code): Promise that resolves (the parent moves on) or rejects with the API error. */
export function CodeStep({ login, purpose, wait, verify, submitLabel, onBack, testid }) {
  const { t } = useI18n()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [left, setLeft] = useCountdown()
  const [resending, setResending] = useState(false)
  const ref = useRef(null)
  const focus = () => setTimeout(() => ref.current?.focus(), 0)
  useEffect(() => { setLeft(wait || 60); focus() }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    if (code.length !== 6) { setError(t('login.codeEnterError')); focus(); return }
    setBusy(true)
    try {
      await verify(code)
    } catch (err) {
      const fe = fieldErrors(err)
      if (fe.code) { setError(fe.code); setCode('') } else setFormError(errorText(err, t('login.errLoginFailed')))
      focus()
    } finally {
      setBusy(false)
    }
  }

  const resend = async () => {
    setResending(true)
    setFormError('')
    try {
      setLeft(await sendCode(login, purpose))
      setCode('')
      setError('')
      focus()
    } catch (err) {
      if (err?.response?.status === 429 && retryAfter(err) <= 60) setLeft(retryAfter(err) || 60)
      else setFormError(errorText(err, t('login.errLoginFailed')))
    } finally {
      setResending(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate data-testid={testid}>
      <p className="rounded-lg bg-emerald-50 px-3 py-2.5 text-sm text-emerald-900" role="status" data-testid={`${testid}-sent`}>
        {t('login.codeSent')}
      </p>
      <div>
        <label htmlFor={`${testid}-input`} className="label label-req">{t('login.codeEnter')}</label>
        <CodeInput id={`${testid}-input`} value={code} onChange={(v) => { setCode(v); setError('') }} error={error}
          inputRef={ref} testid={`${testid}-input`} />
      </div>
      <FormError text={formError} testid={`${testid}-error`} />
      <button type="submit" disabled={busy} className="btn-primary min-h-11 w-full py-2.5" data-testid={`${testid}-verify`}>
        {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
        {busy ? t('login.codeVerifying') : submitLabel}
      </button>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" onClick={onBack} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
          data-testid={`${testid}-back`}>
          <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('login.codeChange')}
        </button>
        <button type="button" onClick={resend} disabled={left > 0 || resending} aria-live="polite"
          className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700 disabled:text-slate-400"
          data-testid={`${testid}-resend`}>
          {resending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <RotateCw size={15} aria-hidden="true" />}
          {left > 0 ? t('login.codeResendIn', { n: left }) : t('login.codeResend')}
        </button>
      </div>
    </form>
  )
}

/* choose(id): Promise; the list comes from the server (first name + employee code only). */
export function ChoosePerson({ people, choose, onBack, testid }) {
  const { t } = useI18n()
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')
  const pick = async (p) => {
    setBusy(p.id)
    setError('')
    try {
      await choose(p.id)
    } catch (err) {
      setError(errorText(err, t('login.errLoginFailed')))
    } finally {
      setBusy(null)
    }
  }
  return (
    <div className="space-y-4" data-testid={testid}>
      <div>
        <p className="text-base font-semibold text-slate-900">{t('login.chooseTitle')}</p>
        <p className="mt-0.5 text-sm text-slate-500">{t('login.chooseHint')}</p>
      </div>
      <ul className="space-y-2">
        {people.map((p) => (
          <li key={p.id}>
            <button type="button" onClick={() => pick(p)} disabled={busy !== null}
              className="flex min-h-11 w-full items-center gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-start hover:border-brand-300 hover:bg-brand-50/40"
              data-testid={`${testid}-person-${p.id}`}>
              {busy === p.id ? <Loader2 size={18} className="shrink-0 animate-spin text-brand-600" aria-hidden="true" />
                : <UserRound size={18} className="shrink-0 text-slate-400" aria-hidden="true" />}
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-slate-900">{p.first_name}</span>
                {p.employee_code && <span className="block text-xs text-slate-500">{t('login.chooseCode', { code: p.employee_code })}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <FormError text={error} testid={`${testid}-error`} />
      <button type="button" onClick={onBack} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
        <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('login.codeChange')}
      </button>
    </div>
  )
}

/* The login page's "Code on my phone" tab. onDone(tokens, loginId) starts the session. */
export default function CodeSignIn({ onDone }) {
  const { t } = useI18n()
  const [login, setLogin] = useState('')
  const [step, setStep] = useState('login')        // login | code | choose
  const [wait, setWait] = useState(60)
  const [choice, setChoice] = useState(null)
  const restart = () => { setStep('login'); setChoice(null) }

  const verify = async (code) => {
    const { data } = await api.post('/api/auth/code/verify', { login: login.trim(), code, purpose: 'login' })
    if (data?.choose) { setChoice(data); setStep('choose'); return }
    onDone(data, login.trim())
  }
  const choose = async (employeeId) => {
    try {
      const { data } = await api.post('/api/auth/code/choose', { choice_token: choice.choice_token, employee_id: employeeId })
      onDone(data, login.trim())
    } catch (err) {
      if (err?.response?.status !== 401) throw err
      toast.error(t('login.codeExpired'))           // the 10-minute step ran out: start again
      restart()
    }
  }

  if (step === 'choose' && choice) {
    return <ChoosePerson people={choice.choose} choose={choose} onBack={restart} testid="code-choose" />
  }
  if (step === 'code') {
    return <CodeStep login={login.trim()} purpose="login" wait={wait} verify={verify} submitLabel={t('login.codeVerify')}
      onBack={restart} testid="code-step" />
  }
  return (
    <>
      <LoginStep id="code-login" label={t('login.codeLogin')} hint={t('login.codeLoginHint')} placeholder="+91 98765 43210"
        value={login} onChange={setLogin} purpose="login" needText={t('login.codeNeedLogin')} testid="code-login"
        onSent={(_, seconds) => { setWait(seconds); setStep('code') }} />
      <p className="mt-4 text-xs text-slate-500">{t('login.codeHrHint')}</p>
    </>
  )
}
