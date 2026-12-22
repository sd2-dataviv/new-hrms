import { useState } from 'react'
import { useNavigate, Navigate } from 'react-router-dom'
import { Loader2, ShieldCheck, Eye, EyeOff, Mail, Smartphone } from 'lucide-react'
import sys, { saveSystemSession, systemToken } from '../../services/systemApi'
import { CodeInput } from '../../components/MfaStep'
import { checkForm, focusFirstError, invalidProps } from '../../services/validate'
import { FieldError } from '../../components/journeyCommon'

/* Roadmap 20: the system console sign-in (/system/login): email + password, then a 6-digit code
 * sent to the root's email (or the authenticator app, when set up). English only: an operator's screen. */

function errorOf(err, fallback) {
  if (err?.response?.status === 429 && !err.response.data?.detail) return 'Too many tries. Please wait a minute.'
  if (!err?.response) return 'Cannot reach the server. Check your connection and try again.'
  const d = err.response.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => (x.msg || '').replace(/^value error,\s*/i, '')).join(', ')
  return fallback
}

export default function SystemLogin() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [challenge, setChallenge] = useState(null)   // {challenge_token, method, methods, code_to}
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState({})

  if (systemToken() && !challenge) return <Navigate to="/system" replace />

  const signIn = async (e) => {
    e.preventDefault()
    const errs = checkForm({ email, password }, { email: { required: true, requiredText: 'Write your email', max: 120, pattern: 'email' }, password: { required: true, requiredText: 'Write your password' } })
    setErrors(errs)
    if (Object.keys(errs).length) { setError(''); focusFirstError(); return }
    setBusy(true); setError('')
    try {
      const { data } = await sys.post('/api/system/auth/login', { email: email.trim(), password })
      setChallenge(data); setCode('')
    } catch (err) { setError(errorOf(err, 'Could not sign in')) } finally { setBusy(false) }
  }

  const verify = async (e) => {
    e?.preventDefault()
    setBusy(true); setError('')
    try {
      const { data } = await sys.post('/api/system/auth/verify', { challenge_token: challenge.challenge_token, code })
      saveSystemSession(data)
      navigate('/system', { replace: true })
    } catch (err) {
      setError(errorOf(err, 'That code is not right.'))
      if (err?.response?.status === 401) setChallenge(null)
    } finally { setBusy(false) }
  }

  const switchTo = async (method) => {
    setBusy(true); setError(''); setNote('')
    try {
      const { data } = await sys.post('/api/system/auth/method', { challenge_token: challenge.challenge_token, method })
      setChallenge((c) => ({ ...c, ...data })); setCode('')
      if (method === 'email') setNote(`A new code was sent to ${data.code_to}.`)
    } catch (err) { setError(errorOf(err, 'Could not send a new code')) } finally { setBusy(false) }
  }

  return (
    <main className="min-h-screen bg-ink-950 flex items-center justify-center px-4 py-10" dir="ltr" lang="en">
      <div className="w-full max-w-sm">
        <div className="flex items-center gap-2.5 mb-6 text-white">
          <div className="h-9 w-9 rounded-lg bg-brand-600 flex items-center justify-center"><ShieldCheck size={18} aria-hidden="true" /></div>
          <div>
            <p className="font-semibold leading-tight">System Console</p>
            <p className="text-xs text-slate-300">For the people who run this installation</p>
          </div>
        </div>
        <div className="card p-6 space-y-4">
          {!challenge ? (
            <form onSubmit={signIn} noValidate className="space-y-4">
              <h1 className="text-lg font-semibold text-slate-900">Sign In</h1>
              <div>
                <label className="label label-req" htmlFor="sys-email">Email</label>
                <input id="sys-email" type="email" autoComplete="username" maxLength={120} value={email}
                  onChange={(e) => { setEmail(e.target.value); setErrors((x) => ({ ...x, email: '' })) }} className="input min-h-11" dir="ltr" data-testid="sys-email"
                  {...invalidProps('sys-email', errors.email)} />
                <FieldError id="sys-email-error" text={errors.email} />
              </div>
              <div>
                <label className="label label-req" htmlFor="sys-password">Password</label>
                <div className="relative">
                  <input id="sys-password" type={show ? 'text' : 'password'} autoComplete="current-password" maxLength={200}
                    value={password} onChange={(e) => { setPassword(e.target.value); setErrors((x) => ({ ...x, password: '' })) }} className="input min-h-11 pe-11" dir="ltr"
                    data-testid="sys-password" {...invalidProps('sys-password', errors.password)} />
                  <button type="button" onClick={() => setShow((v) => !v)} className="absolute inset-y-0 end-0 min-w-11 px-3 text-slate-400"
                    aria-label={show ? 'Hide password' : 'Show password'}>{show ? <EyeOff size={16} /> : <Eye size={16} />}</button>
                </div>
                <FieldError id="sys-password-error" text={errors.password} />
              </div>
              {error && <p className="text-sm text-red-600" role="alert">{error}</p>}
              <button type="submit" className="btn-primary w-full justify-center min-h-11" disabled={busy} data-testid="sys-signin">
                {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {busy ? 'Checking…' : 'Continue'}
              </button>
            </form>
          ) : (
            <form onSubmit={verify} className="space-y-4">
              <h1 className="text-lg font-semibold text-slate-900">Two-step Sign-in</h1>
              <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">
                {challenge.method === 'app'
                  ? 'Enter the 6-digit code from your authenticator app.'
                  : `We sent a 6-digit code to ${challenge.code_to}. It works for 10 minutes.`}
              </p>
              <label className="label" htmlFor="sys-code">Code</label>
              <CodeInput id="sys-code" value={code} onChange={setCode} autoFocus testid="sys-code" />
              {note && <p className="text-sm text-emerald-700" role="status">{note}</p>}
              {error && <p className="text-sm text-red-600" role="alert">{error}</p>}
              <button type="submit" className="btn-primary w-full justify-center min-h-11" disabled={busy || code.length !== 6} data-testid="sys-verify">
                {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} Sign In
              </button>
              <div className="flex flex-wrap gap-2 justify-between text-sm">
                {challenge.method === 'email' ? (
                  <>
                    <button type="button" className="inline-flex min-h-11 items-center text-brand-700 hover:underline" disabled={busy} onClick={() => switchTo('email')}>
                      <Mail size={14} className="inline me-1" aria-hidden="true" />Send a New Code</button>
                    {(challenge.methods || []).includes('app') && (
                      <button type="button" className="inline-flex min-h-11 items-center text-brand-700 hover:underline" onClick={() => switchTo('app')}>
                        <Smartphone size={14} className="inline me-1" aria-hidden="true" />Use the Authenticator App</button>
                    )}
                  </>
                ) : (
                  <button type="button" className="inline-flex min-h-11 items-center text-brand-700 hover:underline" onClick={() => switchTo('email')}>
                    <Mail size={14} className="inline me-1" aria-hidden="true" />Send a Code to My Email Instead</button>
                )}
                <button type="button" className="inline-flex min-h-11 items-center text-slate-500 hover:underline" onClick={() => { setChallenge(null); setError(''); setNote('') }}>Start Again</button>
              </div>
            </form>
          )}
        </div>
      </div>
    </main>
  )
}
