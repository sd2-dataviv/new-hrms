import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Loader2, Eye, EyeOff, HelpCircle, FlaskConical, Info, CheckCircle2, ShieldAlert, X, ArrowLeft, RotateCw } from 'lucide-react'
import { useAuth, afterSignIn } from '../context/AuthContext'
import { BrandMark } from '../components/Sidebar'
import { AccessGuideCompact, AccessGuideDialog } from '../components/AccessGuide'
import toast from 'react-hot-toast'
import { usePortalConfig } from '../services/portal'
import { RoleBadge } from '../services/roles'
import { DEMO_ACCOUNTS } from '../services/demoAccounts'
import { getSsoNotice } from '../services/platformSso'
import { useI18n, LanguagePicker } from '../i18n'
import SsoButtons from '../components/SsoButtons'   // Phase 17 B: "Sign in with <company>" (nothing when none)
import MfaStep, { CodeInput } from '../components/MfaStep'   // Phase 17 A: the code (or set-up) after the password
import api from '../services/api'
import { fieldErrors, say } from '../services/errors'
import { focusFirstError, formatProblem } from '../services/validate'
import { FieldError, errProps } from '../components/journeyCommon'
import CodeSignIn from '../components/CodeSignIn'   // roadmap 17: "Code on my phone" (only when HR turned it on)

function apiError(err, fallback, t) {
  // The rate limiter answers 429 with no `detail`; without this the user saw
  // "Login failed" and assumed their (correct) password was wrong.
  const detail = err?.response?.data?.detail
  // A sign-in delay says how many seconds to wait; the plain limiter sends no text
  if (err?.response?.status === 429) {
    return typeof detail === 'string' && detail && !detail.startsWith('Too many requests') ? detail : t('login.errTooMany')
  }
  if (!err?.response) return t('login.errNoServer')
  // The server's own messages are shown as they come (not translated)
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => (d.msg || '').replace(/^value error,\s*/i, '')).join(', ')
  return fallback
}

/** Puts a React node where {name} stands in a translated text (e.g. a bold role name). */
function fillIn(text, name, node) {
  const [before, after = ''] = text.split(`{${name}}`)
  return <>{before}{node}{after}</>
}

function PasswordInput({ id, value, onChange, autoComplete, placeholder = '••••••••', minLength, error }) {
  const { t } = useI18n()
  const [show, setShow] = useState(false)
  return (
    <div className="relative">
      <input
        id={id}
        type={show ? 'text' : 'password'}
        required
        minLength={minLength}
        autoComplete={autoComplete}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        className="input py-2.5 pe-10"
        {...errProps(id, error)}
      />
      <button
        type="button"
        onClick={() => setShow((v) => !v)}
        className="absolute inset-y-0 end-0 px-3 text-slate-400 hover:text-slate-600"
        aria-label={show ? t('login.hidePassword') : t('login.showPassword')}
      >
        {show ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  )
}

/** Test logins for trying the app out. Display only. In HR-only mode just the
 *  HR accounts are listed, since the others are records that can't sign in. */
function TestAccounts({ onUse, hrOnly }) {
  const { t } = useI18n()
  const { demo_accounts: live } = usePortalConfig()
  // The server's current name, role and job for each demo login (the password stays the demo one)
  const all = Array.isArray(live) && live.length
    ? live.map((a) => ({ ...(DEMO_ACCOUNTS.find((d) => d.email === a.email) || {}), ...a })).filter((a) => a.password)
    : DEMO_ACCOUNTS
  const accounts = hrOnly ? all.filter((a) => a.role === 'admin') : all
  return (
    <div className="mt-8 rounded-xl border border-amber-200 bg-amber-50/50">
      <div className="flex items-center gap-2 px-4 pt-3.5">
        <FlaskConical size={15} className="text-amber-600" />
        <p className="text-sm font-medium text-slate-900">{t('login.testAccounts')}</p>
      </div>
      <p className="px-4 mt-0.5 text-xs text-slate-500">
        {hrOnly ? t('login.testHintHr') : t('login.testHint')}
      </p>
      <ul className="mt-3 divide-y divide-amber-100 border-t border-amber-100">
        {accounts.map((a) => (
          <li key={a.email} className="flex items-center gap-3 px-4 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-sm font-medium text-slate-900 min-w-0 break-words">{a.name}</span>
                <RoleBadge role={a.role} />
              </div>
              <p className="mt-0.5 truncate text-xs text-slate-500">{a.detail}</p>
              <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 font-mono text-[11px] leading-5 text-slate-600">
                <dt className="text-slate-400">{t('login.testId')}</dt>
                <dd className="break-all select-all" dir="ltr">{a.email}</dd>
                <dt className="text-slate-400">{t('login.testPassword')}</dt>
                <dd className="break-all select-all" dir="ltr">{a.password}</dd>
              </dl>
            </div>
            <button type="button" onClick={() => onUse(a)} className="btn-secondary px-3 py-1.5 text-xs shrink-0">
              {t('login.use')}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* Roadmap 17: "Password" | "Code on my phone", when HR turned code sign-in on (portal-config otp_login) */
function SignInTabs({ hrOnly, demoMode, otpLogin, passwordReset }) {
  const { t } = useI18n()
  const { finishLogin } = useAuth()
  const [tab, setTab] = useState('password')
  const forgot = passwordReset && (
    <p className="mt-4 text-center">
      <Link to="/forgot-password" className="inline-flex min-h-11 items-center text-sm font-medium text-brand-600 hover:text-brand-700"
        data-testid="login-forgot">{t('login.forgot')}</Link>
    </p>
  )
  if (!otpLogin) return <><SignInForm hrOnly={hrOnly} demoMode={demoMode} />{forgot}</>
  const tabs = [['password', t('login.tabPassword')], ['code', t('login.tabCode')]]
  return (
    <>
      <div className="mb-5 grid grid-cols-2 rounded-lg bg-slate-100 p-1" role="tablist" aria-label={t('login.signIn')}>
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" id={`signin-tab-${key}`} aria-selected={tab === key} aria-controls={`signin-panel-${key}`}
            onClick={() => setTab(key)} data-testid={`signin-tab-${key}`}
            className={`min-h-11 rounded-md px-2 py-1.5 text-sm font-medium transition ${
              tab === key ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}>
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`signin-panel-${tab}`} aria-labelledby={`signin-tab-${tab}`}>
        {tab === 'code'
          ? <CodeSignIn onDone={(data, loginId) => finishLogin(data, loginId)} />
          : <SignInForm hrOnly={hrOnly} demoMode={demoMode} />}
      </div>
      {forgot}
    </>
  )
}

function SignInForm({ hrOnly, demoMode }) {
  const { t } = useI18n()
  const { login, finishLogin } = useAuth()
  const [form, setForm] = useState({ email: '', password: '' })
  const [errors, setErrors] = useState({})
  const [loading, setLoading] = useState(false)
  // Phase 17 A: the password was right and a second step is needed
  const [challenge, setChallenge] = useState(null)
  const setField = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const errs = {}
    if (!form.email.trim()) errs.email = say('err.required', 'This is needed')
    else if (form.email.includes('@') && formatProblem(form.email, 'email')) errs.email = formatProblem(form.email, 'email')
    if (!form.password) errs.password = say('err.required', 'This is needed')
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    setLoading(true)
    try {
      const { mfa } = await login(form.email.trim(), form.password)
      if (mfa) setChallenge(mfa)
    } catch (err) {
      toast.error(apiError(err, t('login.errLoginFailed'), t))
    } finally {
      setLoading(false)
    }
  }

  if (challenge) {
    return (
      <MfaStep
        challenge={challenge}
        onDone={(data) => finishLogin(data, form.email.trim())}
        onCancel={() => { setChallenge(null); setForm((f) => ({ ...f, password: '' })) }}
      />
    )
  }

  return (
    <>
      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        <div>
          {/* Phase 8 A: workers added by bulk import may have no email: they sign in with their employee code */}
          <label htmlFor="email" className="label label-req">{t('login.emailOrCode')}</label>
          <input
            id="email"
            type="text"
            required
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            dir="ltr"
            value={form.email}
            maxLength={254}
            onChange={(e) => setField('email', e.target.value)}
            placeholder="you@company.com"
            className="input py-2.5"
            {...errProps('email', errors.email)}
          />
          <FieldError id="email-error" text={errors.email} />
        </div>
        <div>
          <label htmlFor="password" className="label label-req">{t('login.password')}</label>
          <PasswordInput
            id="password"
            autoComplete="current-password"
            value={form.password}
            onChange={(e) => setField('password', e.target.value)}
            error={errors.password}
          />
          <FieldError id="password-error" text={errors.password} />
        </div>
        <button type="submit" disabled={loading} className="btn-primary w-full py-2.5">
          {loading && <Loader2 size={16} className="animate-spin" />}
          {loading ? t('login.signingIn') : t('login.signIn')}
        </button>
      </form>

      {/* Only when the backend runs DEMO_MODE: a real deployment must not
          advertise passwords on its sign-in page. */}
      {demoMode && <TestAccounts hrOnly={hrOnly} onUse={(a) => { setForm({ email: a.email, password: a.password }); setErrors({}) }} />}
    </>
  )
}

const EMPTY_SIGNUP = { name: '', email: '', password: '', confirm: '', phone: '', department: '', designation: '' }

function RequestSent({ email, message, onBack }) {
  const { t } = useI18n()
  return (
    <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-5">
      <div className="flex items-start gap-3">
        <CheckCircle2 size={20} className="mt-0.5 shrink-0 text-emerald-600" />
        <div>
          <p className="text-sm font-medium text-slate-900">{t('login.requestSent')}</p>
          <p className="mt-1 text-sm text-slate-600">{message}</p>
          <p className="mt-2 text-xs text-slate-500">
            {fillIn(t('login.onceApproved'), 'email', <span className="font-mono" dir="ltr">{email}</span>)}
          </p>
        </div>
      </div>
      <button type="button" onClick={onBack} className="btn-secondary mt-4 w-full">{t('login.backToSignIn')}</button>
    </div>
  )
}

function CreateAccountForm({ hrOnly, onDone, domains = [] }) {
  const { t, lang } = useI18n()
  const { register } = useAuth()
  const [form, setForm] = useState(EMPTY_SIGNUP)
  const [loading, setLoading] = useState(false)
  const [sent, setSent] = useState(null)
  // Roadmap 18 D: step 1 the details and "Send a code to my email"; step 2 the code, then the account
  const [step, setStep] = useState('form')
  const [code, setCode] = useState('')
  const [codeError, setCodeError] = useState('')
  const [emailError, setEmailError] = useState('')
  const [errors, setErrors] = useState({})
  const [left, setLeft] = useState(0)
  const codeRef = useRef(null)
  const emailRef = useRef(null)
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setErrors((x) => ({ ...x, [key]: '' })); if (key === 'email') setEmailError('') }
  const mismatch = form.confirm && form.password !== form.confirm
  const email = form.email.trim().toLowerCase()
  useEffect(() => {
    if (left <= 0) return undefined
    const id = setTimeout(() => setLeft((n) => n - 1), 1000)
    return () => clearTimeout(id)
  }, [left])

  const emailRefused = (err) => {
    const fe = fieldErrors(err)
    if (!fe.email) return false
    setEmailError(fe.email)
    setStep('form')
    setTimeout(() => emailRef.current?.focus(), 0)
    return true
  }

  const sendCode = async () => {
    try {
      const { data } = await api.post('/api/auth/register/start', { email, lang })
      setLeft(Number(data?.resend_after) || 60)
      return true
    } catch (err) {
      if (emailRefused(err)) return false
      const wait = Number(err?.response?.headers?.['retry-after']) || 0
      if (err?.response?.status === 429 && wait && wait <= 60) { setLeft(wait); return true }   // the code sent still works
      toast.error(apiError(err, t('login.errCreateFailed'), t))
      return false
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const need = say('err.required', 'This is needed')
    const errs = {}
    if (!form.name.trim()) errs.name = need
    if (!form.email.trim()) errs.email = need
    else if (formatProblem(form.email, 'email')) errs.email = formatProblem(form.email, 'email')
    if (!form.password) errs.password = need
    else if (form.password.length < 10) errs.password = t('login.passwordShort')
    if (!form.confirm) errs.confirm = need
    else if (form.password !== form.confirm) errs.confirm = t('login.passwordsMismatch')
    if (formatProblem(form.phone, 'phone')) errs.phone = formatProblem(form.phone, 'phone')
    setErrors(errs)
    if (errs.email) setEmailError(errs.email)
    if (Object.keys(errs).length) { focusFirstError(); return }
    setLoading(true)
    try {
      if (await sendCode()) {
        setStep('code')
        setCode('')
        setCodeError('')
        setTimeout(() => codeRef.current?.focus(), 0)
      }
    } finally {
      setLoading(false)
    }
  }

  const handleCreate = async (e) => {
    e.preventDefault()
    if (code.length !== 6) { setCodeError(t('login.codeEnterError')); setTimeout(() => codeRef.current?.focus(), 0); return }
    setLoading(true)
    try {
      const { confirm, ...details } = form
      const payload = Object.fromEntries(
        Object.entries({ ...details, email, code })
          .filter(([, v]) => String(v).trim() !== ''),
      )
      const result = await register(payload)
      if (result?.pending) setSent({ email: payload.email, message: result.message })
    } catch (err) {
      if (emailRefused(err)) return
      const fe = fieldErrors(err)
      if (fe.code) { setCodeError(fe.code); setCode(''); setTimeout(() => codeRef.current?.focus(), 0) }
      else toast.error(apiError(err, t('login.errCreateFailed'), t))
    } finally {
      setLoading(false)
    }
  }

  const resend = async () => {
    setLoading(true)
    try { if (await sendCode()) { setCode(''); setCodeError(''); setTimeout(() => codeRef.current?.focus(), 0) } } finally { setLoading(false) }
  }

  if (sent) return <RequestSent {...sent} onBack={onDone} />

  if (step === 'code') {
    return (
      <form onSubmit={handleCreate} className="space-y-4" noValidate data-testid="signup-code-step">
        <p className="rounded-lg bg-emerald-50 px-3 py-2.5 text-sm text-emerald-900 break-words" role="status" data-testid="signup-code-sent">
          {fillIn(t('login.regCodeSent'), 'email', <span className="font-mono" dir="ltr">{email}</span>)}
        </p>
        <div>
          <label htmlFor="su-code" className="label">{t('login.regCodeLabel')}</label>
          <CodeInput id="su-code" value={code} onChange={(v) => { setCode(v); setCodeError('') }} error={codeError}
            inputRef={codeRef} autoFocus testid="signup-code" />
        </div>
        <button type="submit" disabled={loading} className="btn-primary w-full min-h-11 py-2.5" data-testid="signup-create">
          {loading && <Loader2 size={16} className="animate-spin" />}
          {loading ? t('login.sending') : hrOnly ? t('login.requestAccess') : t('login.createAccount')}
        </button>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button type="button" onClick={() => setStep('form')}
            className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900" data-testid="signup-back">
            <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('login.regChangeEmail')}
          </button>
          <button type="button" onClick={resend} disabled={left > 0 || loading} aria-live="polite"
            className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700 disabled:text-slate-400"
            data-testid="signup-resend">
            <RotateCw size={15} aria-hidden="true" /> {left > 0 ? t('login.codeResendIn', { n: left }) : t('login.codeResend')}
          </button>
        </div>
      </form>
    )
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4" noValidate data-testid="signup-form">
      <div>
        <label htmlFor="su-name" className="label label-req">{t('login.fullName')}</label>
        <input id="su-name" required autoComplete="name" maxLength={100} value={form.name} onChange={set('name')}
          className="input py-2.5" placeholder={t('login.namePlaceholder')} {...errProps('su-name', errors.name)} />
        <FieldError id="su-name-error" text={errors.name} />
      </div>
      <div>
        <label htmlFor="su-email" className="label label-req">{t('login.workEmail')}</label>
        <input id="su-email" ref={emailRef} type="email" inputMode="email" required autoComplete="email" maxLength={100} value={form.email} onChange={set('email')}
          className="input py-2.5" placeholder={domains[0] ? `you@${domains[0]}` : 'you@company.com'} dir="ltr"
          data-testid="signup-email" {...errProps('su-email', emailError)} />
        <FieldError id="su-email-error" text={emailError} />
        {!emailError && (
          <p className="mt-1 text-xs text-slate-500">
            {domains.length ? `${t('login.regDomainHint', { domains: domains.join(', ') })} ` : ''}{t('login.regCodeHint')}
          </p>
        )}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label htmlFor="su-password" className="label label-req">{t('login.password')} <span className="font-normal text-slate-400">{t('login.minChars')}</span></label>
          <PasswordInput id="su-password" minLength={10} autoComplete="new-password" value={form.password} onChange={set('password')} error={errors.password} />
          <FieldError id="su-password-error" text={errors.password} />
        </div>
        <div>
          <label htmlFor="su-confirm" className="label label-req">{t('login.confirmPassword')}</label>
          <PasswordInput id="su-confirm" minLength={10} autoComplete="new-password" value={form.confirm} onChange={set('confirm')} error={errors.confirm} />
          {errors.confirm ? <FieldError id="su-confirm-error" text={errors.confirm} />
            : mismatch && <p className="mt-1 text-xs text-rose-600">{t('login.passwordsMismatch')}</p>}
        </div>
      </div>
      <div>
        <label htmlFor="su-phone" className="label">{t('login.phone')}</label>
        <input id="su-phone" type="tel" inputMode="tel" maxLength={20} autoComplete="tel" value={form.phone} onChange={set('phone')}
          className="input py-2.5" placeholder="+91 98765 43210" dir="ltr" data-testid="signup-phone" {...errProps('su-phone', errors.phone)} />
        <FieldError id="su-phone-error" text={errors.phone} />
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label htmlFor="su-dept" className="label">{t('login.department')}</label>
          <input id="su-dept" maxLength={100} value={form.department} onChange={set('department')} className="input py-2.5" placeholder={t('login.deptPlaceholder')} />
        </div>
        <div>
          <label htmlFor="su-desig" className="label">{t('login.designation')}</label>
          <input id="su-desig" maxLength={100} value={form.designation} onChange={set('designation')} className="input py-2.5" placeholder={t('login.desigPlaceholder')} />
        </div>
      </div>

      <p className="flex items-start gap-2 rounded-lg bg-slate-50 px-3 py-2.5 text-xs text-slate-600">
        <Info size={14} className="mt-px shrink-0 text-brand-600" />
        {hrOnly ? (
          <span>
            {fillIn(t('login.hrOnlyApproval'), 'role', <b>{t('login.roleHrHead')}</b>)}
          </span>
        ) : (
          <span>
            {fillIn(t('login.newAccountsStart'), 'role', <b>{t('login.roleEmployee')}</b>)}
          </span>
        )}
      </p>

      <button type="submit" disabled={loading || mismatch} className="btn-primary w-full py-2.5" data-testid="signup-send-code">
        {loading && <Loader2 size={16} className="animate-spin" />}
        {loading ? t('login.codeSending') : t('login.regCodeSend')}
      </button>
    </form>
  )
}

export default function Login() {
  const { t } = useI18n()
  const [mode, setMode] = useState('signin')
  const [showGuide, setShowGuide] = useState(false)
  const [ssoNotice, setSsoNotice] = useState(getSsoNotice)
  const { hrOnly, allow_signup: signupAllowed, demo_mode: demoMode, otp_login: otpLogin, password_reset: passwordReset,
    email_domains: emailDomains } = usePortalConfig()

  const { user } = useAuth()
  const { search } = useLocation()

  const signingUp = mode === 'signup' && signupAllowed
  const signupLabel = hrOnly ? t('login.requestAccess') : t('login.createAccount')

  // Already signed in (typically just now, by WorkflowHub SSO after a dropped
  // session sent the browser here): go straight to the app, not the form.
  if (user && localStorage.getItem('token')) return <Navigate to={afterSignIn(search)} replace />

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-2 bg-white">
      {/* Brand panel — hidden on small screens, where the form is the page. */}
      <div className="relative hidden lg:flex flex-col justify-between overflow-hidden bg-brand-50 border-e border-brand-100 p-12 text-slate-900">
        <div
          className="absolute inset-0"
          style={{
            background:
              'radial-gradient(60% 50% at 20% 10%, rgb(var(--brand-200) / 0.55), transparent 70%), radial-gradient(50% 40% at 90% 90%, rgb(var(--brand-100) / 0.9), transparent 70%)',
          }}
          aria-hidden="true"
        />
        <BrandMark className="relative" />

        <div className="relative max-w-md">
          <h1 className="text-3xl font-semibold tracking-tight leading-tight text-slate-900">
            {hrOnly ? t('login.brandTitleHr') : t('login.brandTitle')}
          </h1>
          <p className="mt-3 text-slate-600">
            {hrOnly ? t('login.brandTextHr') : t('login.brandText')}
          </p>
          <div className="mt-10">
            <AccessGuideCompact hrOnly={hrOnly} />
          </div>
        </div>

        <p className="relative text-xs text-slate-500">© {new Date().getFullYear()} HR Manager</p>
      </div>

      <div className="relative min-w-0 flex items-center justify-center p-6 sm:p-10">
        {/* Not signed in yet: the choice is kept in this browser only */}
        <LanguagePicker compact save={false} className="absolute top-4 end-4" />
        <div className="w-full max-w-sm">
          <div className="lg:hidden mb-10 inline-flex">
            <BrandMark />
          </div>

          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
            {signingUp ? (hrOnly ? t('login.titleRequestHr') : t('login.titleCreate')) : t('login.titleWelcome')}
          </h2>
          <p className="mt-1.5 text-sm text-slate-500">
            {signingUp
              ? (hrOnly ? t('login.subRequestHr') : t('login.subCreate'))
              : (hrOnly ? t('login.subSignInHr') : t('login.subSignIn'))}
          </p>

          {signupAllowed && (
            <div className="mt-6 grid grid-cols-2 rounded-lg bg-slate-100 p-1" role="tablist">
              {[['signin', t('login.signIn')], ['signup', signupLabel]].map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={mode === key}
                  onClick={() => setMode(key)}
                  className={`rounded-md py-1.5 text-sm font-medium transition ${
                    mode === key ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          )}

          {ssoNotice && (
            <div className="mt-6 flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status">
              <ShieldAlert size={16} className="mt-0.5 shrink-0 text-amber-600" />
              <div className="min-w-0 flex-1">
                <p className="font-medium">{t('login.ssoRefused')}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-amber-800">
                  {ssoNotice} {t('login.ssoOnlyHrHead')}
                </p>
              </div>
              <button type="button" onClick={() => setSsoNotice(null)} className="shrink-0 rounded p-0.5 text-amber-500 hover:bg-amber-100 hover:text-amber-700" aria-label={t('login.dismiss')}>
                <X size={14} />
              </button>
            </div>
          )}

          {!signingUp && <SsoButtons className="mt-5" />}
          <div className="mt-6">
            {signingUp
              ? <CreateAccountForm key={mode} hrOnly={hrOnly} onDone={() => setMode('signin')} domains={emailDomains || []} />
              : <SignInTabs hrOnly={hrOnly} demoMode={demoMode} otpLogin={!!otpLogin && !hrOnly} passwordReset={!!passwordReset} />}
          </div>

          <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
            <p className="text-sm font-medium text-slate-900">
              {signingUp ? t('login.haveAccount') : t('login.noAccount')}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">
              {signingUp
                ? t('login.helpSignup')
                : hrOnly
                  ? (signupAllowed ? t('login.helpHrSignup') : t('login.helpHr'))
                  : signupAllowed
                    ? t('login.helpSignupAllowed')
                    : t('login.helpNoSignup')}
            </p>
            <button type="button" onClick={() => setShowGuide(true)}
              className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-brand-600 hover:text-brand-700">
              <HelpCircle size={14} /> {t('login.howSignInWorks')}
            </button>
          </div>
        </div>
      </div>

      {showGuide && <AccessGuideDialog hrOnly={hrOnly} onClose={() => setShowGuide(false)} />}
    </div>
  )
}
