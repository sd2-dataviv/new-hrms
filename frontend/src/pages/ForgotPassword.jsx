import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Loader2, ArrowLeft, CheckCircle2, KeyRound, ShieldCheck, Eye, EyeOff, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { usePortalConfig } from '../services/portal'
import { BrandMark } from '../components/Sidebar'
import { FormError } from '../components/expenseCommon'
import { FieldError, errProps } from '../components/journeyCommon'
import { CodeInput } from '../components/MfaStep'
import { LoginStep, CodeStep, ChoosePerson } from '../components/CodeSignIn'
import { useI18n, LanguagePicker } from '../i18n'

/* Roadmap 17: "Forgot password?" (/forgot-password, public, no app shell).
 *   email / mobile / employee code -> the code (email first, else the phone) -> (a shared phone: choose)
 *   -> (HR: the authenticator code or a recovery code) -> the new password twice -> done -> sign in.
 * The page never says whether the account exists: the server answers "sent" either way. */

function NewPasswordInput({ id, value, onChange, error, inputRef, testid }) {
  const { t } = useI18n()
  const [show, setShow] = useState(false)
  return (
    <>
      <div className="relative">
        <input id={id} ref={inputRef} type={show ? 'text' : 'password'} autoComplete="new-password" required minLength={10}
          value={value} onChange={(e) => onChange(e.target.value)} className="input min-h-11 py-2.5 pe-11" dir="ltr"
          data-testid={testid} {...errProps(id, error)} />
        <button type="button" onClick={() => setShow((v) => !v)} className="absolute inset-y-0 end-0 min-w-11 px-3 text-slate-400 hover:text-slate-600"
          aria-label={show ? t('login.hidePassword') : t('login.showPassword')}>
          {show ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
        </button>
      </div>
      <FieldError id={`${id}-error`} text={error} />
    </>
  )
}

function MfaForReset({ verify, onRestart }) {
  const { t } = useI18n()
  const [useRecovery, setUseRecovery] = useState(false)
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const ref = useRef(null)
  const focus = () => setTimeout(() => ref.current?.focus(), 0)

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    const v = value.trim()
    if (useRecovery ? !v : v.length !== 6) {
      setError(useRecovery ? t('login.mfaEnterRecovery') : t('login.mfaEnterCode'))
      focus()
      return
    }
    setBusy(true)
    try {
      await verify(useRecovery ? { recovery_code: v } : { mfa_code: v })
    } catch (err) {
      const fe = fieldErrors(err)
      if (fe.mfa_code || fe.recovery_code) {
        setError(fe.mfa_code || fe.recovery_code)
        if (!useRecovery) setValue('')
        focus()
      } else if (fe.code) {                        // the emailed / texted code ran out meanwhile
        toast.error(fe.code)
        onRestart()
      } else {
        setFormError(errorText(err, t('login.errLoginFailed')))
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate data-testid="forgot-mfa">
      <div className="flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-brand-50 text-brand-600"><ShieldCheck size={20} aria-hidden="true" /></span>
        <div className="min-w-0">
          <p className="text-base font-semibold text-slate-900">{t('login.forgotMfaTitle')}</p>
          <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{t('login.forgotMfaHint')}</p>
        </div>
      </div>
      {useRecovery ? (
        <div>
          <label htmlFor="forgot-recovery" className="label">{t('login.mfaRecovery')}</label>
          <input id="forgot-recovery" ref={ref} type="text" autoComplete="off" autoCapitalize="none" spellCheck={false} dir="ltr" autoFocus
            value={value} onChange={(e) => { setValue(e.target.value); setError('') }} placeholder="abcde-fghjk"
            className="input min-h-11 font-mono" data-testid="forgot-recovery" {...errProps('forgot-recovery', error)} />
          <FieldError id="forgot-recovery-error" text={error} />
        </div>
      ) : (
        <div>
          <label htmlFor="forgot-mfa-code" className="label">{t('login.mfaCode')}</label>
          <CodeInput id="forgot-mfa-code" value={value} onChange={(v) => { setValue(v); setError('') }} error={error}
            inputRef={ref} autoFocus testid="forgot-mfa-code" />
        </div>
      )}
      <FormError text={formError} testid="forgot-mfa-error" />
      <button type="submit" disabled={busy} className="btn-primary min-h-11 w-full" data-testid="forgot-mfa-continue">
        {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {t('login.forgotContinue')}
      </button>
      <button type="button" onClick={() => { setUseRecovery((x) => !x); setValue(''); setError('') }}
        className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700" data-testid="forgot-mfa-switch">
        <KeyRound size={15} aria-hidden="true" /> {useRecovery ? t('login.mfaUseApp') : t('login.mfaUseRecovery')}
      </button>
    </form>
  )
}

function NewPassword({ token, onDone, onRestart }) {
  const { t } = useI18n()
  const [pw, setPw] = useState('')
  const [again, setAgain] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)
  const pwRef = useRef(null)
  const againRef = useRef(null)

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    if (pw.length < 10) { setErrors({ pw: t('login.passwordShort') }); setTimeout(() => pwRef.current?.focus(), 0); return }
    if (pw !== again) { setErrors({ again: t('login.passwordsMismatch') }); setTimeout(() => againRef.current?.focus(), 0); return }
    setBusy(true)
    try {
      await api.post('/api/auth/password/reset', { reset_token: token, new_password: pw })
      onDone()
    } catch (err) {
      if (err?.response?.status === 401) { toast.error(t('login.codeExpired')); onRestart(); return }
      const fe = fieldErrors(err)
      if (fe.new_password) { setErrors({ pw: fe.new_password }); setTimeout(() => pwRef.current?.focus(), 0) } else setFormError(errorText(err, t('login.errLoginFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate data-testid="forgot-new">
      <p className="text-base font-semibold text-slate-900">{t('login.forgotNewTitle')}</p>
      <div>
        <label htmlFor="forgot-pw" className="label">{t('login.newPassword')}</label>
        <NewPasswordInput id="forgot-pw" value={pw} onChange={(v) => { setPw(v); setErrors({}) }} error={errors.pw}
          inputRef={pwRef} testid="forgot-pw" />
        {!errors.pw && <p className="mt-1 text-xs text-slate-500">{t('login.passwordHint')}</p>}
      </div>
      <div>
        <label htmlFor="forgot-pw2" className="label">{t('login.newPasswordAgain')}</label>
        <NewPasswordInput id="forgot-pw2" value={again} onChange={(v) => { setAgain(v); setErrors({}) }} error={errors.again}
          inputRef={againRef} testid="forgot-pw2" />
      </div>
      <FormError text={formError} testid="forgot-new-error" />
      <button type="submit" disabled={busy} className="btn-primary min-h-11 w-full" data-testid="forgot-save">
        {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {t('login.forgotSave')}
      </button>
    </form>
  )
}

function ResetFlow() {
  const { t } = useI18n()
  const [login, setLogin] = useState('')
  const [step, setStep] = useState('login')     // login | code | choose | mfa | password | done
  const [wait, setWait] = useState(60)
  const [code, setCode] = useState('')
  const [choice, setChoice] = useState(null)
  const [token, setToken] = useState(null)
  const restart = () => { setStep('login'); setCode(''); setChoice(null); setToken(null) }

  const after = (data) => {
    if (data?.reset_token) { setToken(data.reset_token); setStep('password') } else if (data?.choose) { setChoice(data); setStep('choose') } else if (data?.mfa_required) setStep('mfa')
  }
  const verify = async (c, extra = {}) => {
    const { data } = await api.post('/api/auth/code/verify', { login: login.trim(), code: c, purpose: 'reset', ...extra })
    setCode(c)
    after(data)
  }
  const choose = async (employeeId) => {
    try {
      const { data } = await api.post('/api/auth/code/choose', { choice_token: choice.choice_token, employee_id: employeeId })
      after(data)
    } catch (err) {
      if (err?.response?.status !== 401) throw err
      toast.error(t('login.codeExpired'))
      restart()
    }
  }

  if (step === 'done') {
    return (
      <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-5" data-testid="forgot-done" role="status">
        <div className="flex items-start gap-3">
          <CheckCircle2 size={20} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
          <div className="min-w-0">
            <p className="text-sm font-medium text-slate-900">{t('login.forgotDoneTitle')}</p>
            <p className="mt-1 text-sm text-slate-600">{t('login.forgotDone')}</p>
          </div>
        </div>
        <Link to="/login" className="btn-primary mt-4 min-h-11 w-full" data-testid="forgot-to-login">{t('login.backToSignIn')}</Link>
      </div>
    )
  }
  if (step === 'password') return <NewPassword token={token} onDone={() => setStep('done')} onRestart={restart} />
  if (step === 'mfa') return <MfaForReset verify={(extra) => verify(code, extra)} onRestart={restart} />
  if (step === 'choose' && choice) return <ChoosePerson people={choice.choose} choose={choose} onBack={restart} testid="forgot-choose" />
  if (step === 'code') {
    return <CodeStep login={login.trim()} purpose="reset" wait={wait} verify={(c) => verify(c)} submitLabel={t('login.forgotContinue')}
      onBack={restart} testid="forgot-code" />
  }
  return (
    <>
      <LoginStep id="forgot-login" label={t('login.forgotLogin')} placeholder="you@company.com / +91 98765 43210" inputMode="text"
        value={login} onChange={setLogin} purpose="reset" needText={t('login.forgotNeedLogin')} testid="forgot-login"
        onSent={(_, seconds) => { setWait(seconds); setStep('code') }} />
      <p className="mt-4 flex items-start gap-2 rounded-lg bg-slate-50 px-3 py-2.5 text-xs text-slate-600">
        <Info size={14} className="mt-px shrink-0 text-brand-600" aria-hidden="true" /> {t('login.forgotNoContact')}
      </p>
    </>
  )
}

export default function ForgotPassword() {
  const { t } = useI18n()
  const { password_reset: enabled, loaded } = usePortalConfig()
  return (
    <div className="relative min-h-screen bg-white">
      <LanguagePicker compact save={false} className="absolute top-4 end-4" />
      <main className="mx-auto flex min-h-screen w-full max-w-sm flex-col justify-center px-4 py-16 sm:px-0" data-testid="forgot-page">
        <div className="mb-8 inline-flex self-start rounded-xl bg-ink-950 px-4 py-3"><BrandMark /></div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{t('login.forgotTitle')}</h1>
        <p className="mt-1.5 text-sm text-slate-500">{t('login.forgotSub')}</p>
        <div className="mt-6">
          {!loaded ? <Loader2 size={20} className="animate-spin text-slate-400" aria-label="Loading" />
            : enabled ? <ResetFlow />
              : <p className="rounded-lg bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status" data-testid="forgot-off">{t('login.forgotOff')}</p>}
        </div>
        <Link to="/login" className="mt-6 inline-flex min-h-11 items-center gap-1.5 self-start text-sm font-medium text-slate-600 hover:text-slate-900"
          data-testid="forgot-back">
          <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('login.backToSignIn')}
        </Link>
      </main>
    </div>
  )
}
