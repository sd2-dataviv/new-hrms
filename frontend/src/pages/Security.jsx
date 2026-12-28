import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ShieldCheck, ShieldAlert, ShieldOff, Smartphone, Monitor, LogOut, KeyRound, Loader2, History, Laptop, Trash2, Settings2, X,
  MessageSquareText, Mail, QrCode, BadgeCheck, Building2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtWhen, fmtDay } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkField, focusFirstError } from '../services/validate'
import { AuthenticatorSetup, RecoveryCodes } from '../components/MfaStep'
import { SignInRow, isPhone } from '../components/securityCommon'
import { VerifyContact } from '../components/VerifyContact'   // roadmap 18 D

/* Phase 17 A: Sign-in security (/security), everyone. Two-step sign-in with an authenticator
 * app (§77: required for HR, HR and managers, or everyone, as the policy says; optional for the rest),
 * recovery codes, "Where you're signed in" (sign out one or all), remembered devices and the last 20
 * sign-ins. HR also sets the policy here (who needs MFA and the grace period, the lock, an optional password expiry).
 * Roadmap 18: the second way (a code to the verified email and phone) and the default, "Verify"
 * my email / phone, and HR's official accounts card (allowed domains, codes to all channels or the
 * first, HR must use the authenticator, who is not verified yet). */

const KEYS = [['security-me'], ['security-sessions'], ['security-devices'], ['security-signins'], ['security-accounts']]
const DOMAIN_RE = /^(?=.{3,120}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/
function useRefresh() {
  const qc = useQueryClient()
  return () => KEYS.forEach((k) => qc.invalidateQueries({ queryKey: k }))
}

/* Asks for the password again (or a code from the app) before a sensitive change */
function Reauth({ title, action, danger = false, onSubmit, onCancel, testid }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const ref = useRef(null)
  const run = useMutation({
    mutationFn: () => onSubmit({ password }),
    onError: (e) => {
      const r = splitErrors(e, ['password'], 'Could not do that')
      setError(r.fields.password || '')
      setFormError(r.fields.password ? '' : r.text)
      setTimeout(() => ref.current?.focus(), 0)
    },
  })
  return (
    <form className="mt-3 space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3" data-testid={testid} noValidate
      onSubmit={(e) => {
        e.preventDefault()
        if (!password) { setError('Enter your current password'); setTimeout(() => ref.current?.focus(), 0); return }
        run.mutate()
      }}>
      <p className="text-sm font-medium text-slate-900">{title}</p>
      <div>
        <label htmlFor={`${testid}-password`} className="label">Your current password</label>
        <input id={`${testid}-password`} ref={ref} type="password" autoComplete="current-password" autoFocus value={password}
          onChange={(e) => { setPassword(e.target.value); setError('') }} className="input min-h-11"
          {...errProps(`${testid}-password`, error)} data-testid={`${testid}-password`} />
        <FieldError id={`${testid}-password-error`} text={error} />
      </div>
      <FormError text={formError} />
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={run.isPending} data-testid={`${testid}-submit`}
          className={`btn min-h-11 sm:min-h-0 text-white ${danger ? 'bg-red-600 hover:bg-red-700' : 'bg-brand-600 hover:bg-brand-700'}`}>
          {run.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {run.isPending ? 'Working…' : action}
        </button>
        <button type="button" onClick={onCancel} className="btn-secondary min-h-11 sm:min-h-0">Cancel</button>
      </div>
    </form>
  )
}

/* Roadmap 18 A: one of the two ways (authenticator app / code by email and phone) */
function WayRow({ icon, title, hint, on, isDefault, testid, children }) {
  return (
    <li className="py-3" data-testid={testid}>
      <div className="flex flex-wrap items-start gap-3">
        <span className="mt-0.5 shrink-0 text-slate-400">{icon}</span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-slate-900 break-words">
            {title}
            {isDefault && <span className="ms-2 rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700" data-testid={`${testid}-default`}>Asked first</span>}
          </p>
          <p className="mt-0.5 text-xs text-slate-500 break-words">{hint}</p>
        </div>
        <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${on ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}
          data-testid={`${testid}-status`}>
          {on ? 'On' : 'Off'}
        </span>
      </div>
      {children}
    </li>
  )
}

function MfaCard({ mfa, methods, contacts }) {
  const refresh = useRefresh()
  const [mode, setMode] = useState(null)        // setup | codes | off | shown | app-off | code-off
  const [codes, setCodes] = useState(null)
  const close = () => { setMode(null); setCodes(null) }
  const m = methods || { app: mfa.enabled, code: false, default: mfa.enabled ? 'app' : null, code_ready: false, code_to: [] }
  const both = m.app && m.code
  const lastWayRequired = mfa.required && ((m.app ? 1 : 0) + (m.code && !m.app_only ? 1 : 0)) <= 1

  const codeOn = useMutation({
    mutationFn: () => api.post('/api/security/mfa/code/enable').then((r) => r.data),
    onSuccess: (d) => {
      toast.success('Codes by email and phone are on')
      if (d.recovery_codes?.length) { setCodes(d.recovery_codes); setMode('shown') }
      refresh()
    },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not turn it on').toast),
  })
  const setDefault = useMutation({
    mutationFn: (method) => api.post('/api/security/mfa/default', { method }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not save it').toast),
  })

  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-mfa-title" data-testid="sec-mfa">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="sec-mfa-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <Smartphone size={18} className="text-brand-600" aria-hidden="true" /> Two-step Sign-in
          </h2>
          <p className="mt-1 text-sm text-slate-500">After your password, a 6-digit code: from an authenticator app on your phone, or sent to your verified email and phone.</p>
        </div>
        <span data-testid="sec-mfa-status"
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${mfa.enabled ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>
          {mfa.enabled ? <ShieldCheck size={14} aria-hidden="true" /> : <ShieldOff size={14} aria-hidden="true" />}
          {mfa.enabled ? `On since ${fmtDay(mfa.enabled_at)}` : 'Off'}
        </span>
      </div>

      {!mfa.enabled && mfa.required && (
        <p className={`mt-3 flex items-start gap-2 rounded-lg px-3 py-2.5 text-sm ${mfa.enforced ? 'bg-red-50 text-red-800' : 'bg-amber-50 text-amber-900'}`}
          role="status" data-testid="sec-mfa-required">
          <ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{mfa.enforced
            ? 'Your company asks you to use it. You will be asked to set it up at your next sign-in.'
            : `Your company asks you to set it up by ${fmtDay(mfa.setup_due)}.`}</span>
        </p>
      )}
      {mfa.enabled && m.app_only && !m.met && (
        <p className="mt-3 flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status" data-testid="sec-mfa-app-only">
          <ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>HR accounts must use the authenticator app. Set it up below.</span>
        </p>
      )}

      {mode === 'shown' && codes ? (
        <div className="mt-3 rounded-lg border border-slate-200 p-3">
          <RecoveryCodes codes={codes} onContinue={close} continueLabel="Done" />
        </div>
      ) : (
        <ul className="mt-2 divide-y divide-slate-100">
          <WayRow icon={<QrCode size={18} />} title="Authenticator App" testid="sec-way-app" on={m.app} isDefault={both && m.default === 'app'}
            hint="Google Authenticator, Microsoft Authenticator or similar. Works without signal.">
            {!m.app && mode !== 'setup' && (
              <button type="button" onClick={() => setMode('setup')} className="btn-primary mt-3 min-h-11 w-full sm:w-auto" data-testid="sec-mfa-setup">
                <ShieldCheck size={16} aria-hidden="true" /> {mfa.enabled ? 'Set Up the Authenticator App' : 'Set Up Two-step Sign-in'}
              </button>
            )}
            {!m.app && mode === 'setup' && (
              <div className="mt-3 rounded-lg border border-slate-200 p-3 sm:p-4">
                <AuthenticatorSetup
                  autoStart
                  start={() => api.post('/api/security/mfa/setup/start').then((r) => r.data)}
                  confirm={(code) => api.post('/api/security/mfa/setup/confirm', { code }).then((r) => r.data)}
                  onDone={() => { toast.success('Two-step sign-in is on'); close(); refresh() }}
                  doneLabel="Done"
                />
                <button type="button" onClick={close} className="btn-secondary mt-3 min-h-11 sm:min-h-0">
                  <X size={15} aria-hidden="true" /> Cancel
                </button>
              </div>
            )}
            {m.app && both && mode !== 'app-off' && (
              <button type="button" onClick={() => setMode('app-off')} className="btn-secondary mt-2 min-h-11 sm:min-h-0 px-3 py-1.5 text-xs text-red-700"
                data-testid="sec-way-app-remove">
                <Trash2 size={14} aria-hidden="true" /> Remove
              </button>
            )}
            {mode === 'app-off' && (
              <Reauth title="Remove the Authenticator App" action="Remove" danger testid="sec-appoff"
                onSubmit={(body) => api.post('/api/security/mfa/app/disable', body).then(() => { toast.success('Removed'); close(); refresh() })}
                onCancel={close} />
            )}
          </WayRow>
          <WayRow icon={<Mail size={18} />} title="Code by Email and Phone" testid="sec-way-code" on={m.code} isDefault={both && m.default === 'code'}
            hint={m.code_ready ? `Codes go to ${m.code_to.join(' and ')}.` : 'Codes go only to a verified email or phone: verify one below first.'}>
            {m.app_only && !m.code && <p className="mt-2 text-xs text-slate-500">HR accounts must use the authenticator app.</p>}
            {!m.code && !m.app_only && (
              <button type="button" onClick={() => codeOn.mutate()} disabled={!m.code_ready || codeOn.isPending}
                className="btn-secondary mt-2 min-h-11 sm:min-h-0" data-testid="sec-way-code-on">
                {codeOn.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Use Codes by Email and Phone
              </button>
            )}
            {m.code && (m.app || !mfa.required) && mode !== 'code-off' && (
              <button type="button" onClick={() => setMode('code-off')} className="btn-secondary mt-2 min-h-11 sm:min-h-0 px-3 py-1.5 text-xs text-red-700"
                data-testid="sec-way-code-remove">
                <Trash2 size={14} aria-hidden="true" /> Remove
              </button>
            )}
            {mode === 'code-off' && (
              <Reauth title="Stop Codes by Email and Phone" action="Remove" danger testid="sec-codeoff"
                onSubmit={(body) => api.post('/api/security/mfa/code/disable', body).then(() => { toast.success('Removed'); close(); refresh() })}
                onCancel={close} />
            )}
          </WayRow>
        </ul>
      )}

      {both && (
        <fieldset className="mt-1 border-t border-slate-100 pt-3" data-testid="sec-mfa-default">
          <legend className="text-sm font-medium text-slate-900">Ask first at sign-in</legend>
          <div className="mt-1 flex flex-wrap gap-x-4">
            {[['app', 'Authenticator app'], ['code', 'Code by email and phone']].map(([k, label]) => (
              <label key={k} className="flex min-h-11 items-center gap-2 text-sm text-slate-700">
                <input type="radio" name="sec-mfa-default" checked={m.default === k} disabled={setDefault.isPending}
                  onChange={() => setDefault.mutate(k)} className="h-5 w-5" data-testid={`sec-mfa-default-${k}`} />
                {label}
              </label>
            ))}
          </div>
          <p className="text-xs text-slate-500">At sign-in, "Use another way" switches to the other one.</p>
        </fieldset>
      )}

      {mfa.enabled && mode !== 'shown' && (
        <>
          <p className="mt-3 flex items-center gap-2 text-sm text-slate-600" data-testid="sec-codes-left">
            <KeyRound size={15} className="text-slate-400" aria-hidden="true" />
            {mfa.recovery_codes_left} of 10 recovery codes left
          </p>
          {mode === 'codes' ? (
            <Reauth title="New Recovery Codes (the old ones stop working)" action="Make New Codes" testid="sec-newcodes"
              onSubmit={(body) => api.post('/api/security/mfa/recovery-codes', body).then((r) => { setCodes(r.data.recovery_codes); setMode('shown'); refresh() })}
              onCancel={close} />
          ) : mode === 'off' ? (
            <Reauth title="Turn Off Two-step Sign-in" action="Turn Off" danger testid="sec-mfaoff"
              onSubmit={(body) => api.post('/api/security/mfa/disable', body).then(() => { toast.success('Two-step sign-in is off'); close(); refresh() })}
              onCancel={close} />
          ) : (
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={() => setMode('codes')} className="btn-secondary min-h-11 sm:min-h-0" data-testid="sec-newcodes-open">
                <KeyRound size={15} aria-hidden="true" /> New Recovery Codes
              </button>
              {mfa.required ? (
                <p className="w-full text-xs text-slate-500">
                  {lastWayRequired
                    ? 'Your company requires it, so your last way can\'t be removed. Set up the other way first, or ask HR to reset it.'
                    : 'Your company requires it, so it can\'t be turned off.'}
                </p>
              ) : (
                <button type="button" onClick={() => setMode('off')} className="btn-secondary min-h-11 sm:min-h-0 text-red-700" data-testid="sec-mfaoff-open">
                  <ShieldOff size={15} aria-hidden="true" /> Turn Off
                </button>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}

/* Roadmap 18 D: my email and phone, verified or not ("Verify" sends a code to it) */
function ContactsCard({ contacts }) {
  const refresh = useRefresh()
  const qc = useQueryClient()
  const { clearVerifyEmail } = useAuth()
  if (!contacts) return null
  const done = (channel) => {
    if (channel === 'email') clearVerifyEmail()
    qc.invalidateQueries({ queryKey: ['profile-me'] })
    refresh()
  }
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-contacts-title" data-testid="sec-contacts">
      <h2 id="sec-contacts-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <BadgeCheck size={18} className="text-brand-600" aria-hidden="true" /> Your Email and Phone
      </h2>
      <p className="mt-1 text-sm text-slate-500">Codes go only to verified addresses. To change one, use My profile → Ask to change.</p>
      <ul className="mt-1 divide-y divide-slate-100">
        <VerifyContact channel="email" masked={contacts.email} verified={contacts.email_verified} onVerified={() => done('email')} />
        <VerifyContact channel="phone" masked={contacts.phone} verified={contacts.phone_verified} onVerified={() => done('phone')} />
      </ul>
    </section>
  )
}

function SessionsCard() {
  const { logout } = useAuth()
  const refresh = useRefresh()
  const q = useQuery({ queryKey: ['security-sessions'], queryFn: () => api.get('/api/security/sessions').then((r) => r.data) })
  const end = useMutation({
    mutationFn: (s) => api.delete(`/api/security/sessions/${s.id}`).then(() => s),
    onSuccess: (s) => {
      if (s.current) return logout()
      toast.success(`Signed out: ${s.device}`)
      refresh()
    },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not sign it out').toast),
  })
  const others = useMutation({
    mutationFn: () => api.post('/api/security/sessions/sign-out-all', { include_current: false }).then((r) => r.data),
    onSuccess: (d) => { toast.success(`Signed out of ${d.ended} other session${d.ended === 1 ? '' : 's'}`); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not sign them out').toast),
  })
  const rows = q.data || []
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-sessions-title" data-testid="sec-sessions">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="sec-sessions-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <Laptop size={18} className="text-brand-600" aria-hidden="true" /> Where You're Signed In
          </h2>
          <p className="mt-1 text-sm text-slate-500">Don't recognise one? Sign it out and change your password.</p>
        </div>
        {rows.length > 1 && (
          <button type="button" onClick={() => others.mutate()} disabled={others.isPending}
            className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto" data-testid="sec-signout-others">
            {others.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <LogOut size={15} className="rtl:rotate-180" aria-hidden="true" />}
            Sign Out Everywhere Else
          </button>
        )}
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <div className="mt-3"><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact /></div>
      ) : (
        <ul className="mt-2 divide-y divide-slate-100">
          {rows.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-3 py-3" data-testid={`sec-session-${s.id}`}>
              {isPhone(s.device)
                ? <Smartphone size={20} className="shrink-0 text-slate-400" aria-hidden="true" />
                : <Monitor size={20} className="shrink-0 text-slate-400" aria-hidden="true" />}
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900 break-words">
                  {s.device}
                  {s.current && <span className="ms-2 rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700" data-testid="sec-session-current">This device</span>}
                </p>
                <p className="mt-0.5 text-xs text-slate-500 break-words">
                  {s.ip && <span dir="ltr">{s.ip}</span>}{s.country ? ` · ${s.country}` : ''} · Active {fmtWhen(s.last_active_at)} · Signed in {fmtWhen(s.started_at)}
                </p>
              </div>
              <button type="button" onClick={() => end.mutate(s)} disabled={end.isPending}
                className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs" data-testid={`sec-session-signout-${s.id}`}>
                <LogOut size={14} className="rtl:rotate-180" aria-hidden="true" /> Sign Out
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function DevicesCard() {
  const refresh = useRefresh()
  const q = useQuery({ queryKey: ['security-devices'], queryFn: () => api.get('/api/security/devices').then((r) => r.data) })
  const forget = useMutation({
    mutationFn: (d) => api.delete(`/api/security/devices/${d.id}`),
    onSuccess: () => { toast.success('That device will be asked for the code again'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not forget it').toast),
  })
  const rows = q.data || []
  if (q.isLoading || (!q.isError && !rows.length)) return null
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-devices-title" data-testid="sec-devices">
      <h2 id="sec-devices-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <ShieldCheck size={18} className="text-brand-600" aria-hidden="true" /> Remembered Devices
      </h2>
      <p className="mt-1 text-sm text-slate-500">These don't ask for the code for 30 days.</p>
      {q.isError ? <div className="mt-3"><LoadError error={q.error} onRetry={q.refetch} compact /></div> : (
        <ul className="mt-2 divide-y divide-slate-100">
          {rows.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-3 py-3" data-testid={`sec-device-${d.id}`}>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900 break-words">{d.label}</p>
                <p className="mt-0.5 text-xs text-slate-500">Remembered {fmtWhen(d.created_at)} · until {fmtDay(d.expires_at)}</p>
              </div>
              <button type="button" onClick={() => forget.mutate(d)} disabled={forget.isPending}
                className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs" data-testid={`sec-device-forget-${d.id}`}>
                <Trash2 size={14} aria-hidden="true" /> Forget
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function SignInsCard() {
  const q = useQuery({ queryKey: ['security-signins'], queryFn: () => api.get('/api/security/sign-ins').then((r) => r.data) })
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-signins-title" data-testid="sec-signins">
      <h2 id="sec-signins-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <History size={18} className="text-brand-600" aria-hidden="true" /> Your Last 20 Sign-ins
      </h2>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <div className="mt-3"><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact /></div>
      ) : !q.data.length ? <p className="mt-2 text-sm text-slate-500">No sign-ins yet. Each one shows here, with the device and place.</p> : (
        <ul className="mt-1 divide-y divide-slate-100">{q.data.map((r) => <SignInRow key={r.id} r={r} />)}</ul>
      )}
    </section>
  )
}

// §77 [value, label, who it covers]: the server's MFA_LEVELS (services/login_security.py)
const MFA_LEVELS = [
  ['none', 'No One', 'Nobody has to use it; anyone may turn it on for themselves.'],
  ['hr', 'HR Only', 'HR accounts must set it up; managers and employees may turn it on.'],
  ['hr_managers', 'HR and Managers', 'HR and managers must set it up; employees may turn it on.'],
  ['everyone', 'Everyone', 'Every account must set it up, workers too.'],
]
const mfaLevel = (p) => (MFA_LEVELS.some(([k]) => k === p?.mfa_required_for) ? p.mfa_required_for : p?.mfa_required_for_hr ? 'hr' : 'none')

// [key, label, hint, min, max]: the server's LIMITS (services/login_security.py)
const POLICY_FIELDS = [
  ['mfa_grace_days', 'Days people have to set it up', 'After this many days from their first sign-in under the rule, it is asked during sign-in.', 0, 90],
  ['lockout_attempts', 'Wrong tries before the account locks', 'Wrong passwords and wrong codes both count.', 3, 20],
  ['lockout_minutes', 'Minutes the account stays locked', 'The person and HR are told.', 1, 1440],
  ['password_expiry_days', 'Passwords expire after (days)', '0 = never (the default). Otherwise at least 30.', 0, 730],
]
const policyProblem = (k, v, lo, hi) => {
  const m = checkField(v, { required: true, requiredText: 'Give a whole number', number: true, integer: true, minNum: lo, maxNum: hi })
  if (m) return m.endsWith('or more') || m.endsWith('or less') ? `Between ${lo} and ${hi}` : m
  return k === 'password_expiry_days' && Number(v) > 0 && Number(v) < 30 ? '0 (never), or at least 30 days' : ''
}

function PolicyCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['security-policy'], queryFn: () => api.get('/api/security/policy').then((r) => r.data) })
  const [form, setForm] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const refs = useRef({})
  const values = form || q.data
  const level = mfaLevel(values)
  const who = MFA_LEVELS.find(([k]) => k === level)
  const save = useMutation({
    mutationFn: () => api.put('/api/security/policy', {
      mfa_required_for: level,            // §77: the server keeps mfa_required_for_hr in step
      ...Object.fromEntries(POLICY_FIELDS.map(([k]) => [k, values[k] === '' ? null : Number(values[k])])),
    }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['security-policy'], d); setForm(null); setErrors({}); setError(''); toast.success('Sign-in policy saved') },
    onError: (e) => {
      const r = splitErrors(e, [...POLICY_FIELDS.map(([k]) => k), 'mfa_required_for'], 'Could not save the policy')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      const k = POLICY_FIELDS.map(([f]) => f).find((f) => r.fields[f])
      if (k) setTimeout(() => refs.current[k]?.focus(), 0)
    },
  })
  const set = (k, v) => { setForm({ ...values, [k]: v }); setErrors((x) => ({ ...x, [k]: '' })) }
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-policy-title" data-testid="sec-policy">
      <h2 id="sec-policy-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <Settings2 size={18} className="text-brand-600" aria-hidden="true" /> Sign-in Policy (HR)
      </h2>
      <p className="mt-1 text-sm text-slate-500">For everyone. New passwords need at least {q.data?.password_min_length || 10} characters and can't be a commonly leaked one.</p>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <div className="mt-3"><LoadError error={q.error} onRetry={q.refetch} compact /></div>
      ) : (
        <form className="mt-4 space-y-4" noValidate onSubmit={(e) => {
          e.preventDefault()
          setError('')
          const errs = Object.fromEntries(POLICY_FIELDS.map(([k, , , lo, hi]) => [k, policyProblem(k, values[k], lo, hi)]).filter(([, m]) => m))
          if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
          save.mutate()
        }}>
          <div data-testid="sec-policy-mfa">
            <label htmlFor="sec-policy-mfa-for" className="label">Two-Step Sign-in Required For</label>
            <select id="sec-policy-mfa-for" value={level} onChange={(e) => set('mfa_required_for', e.target.value)}
              className="input min-h-11 sm:max-w-xs" data-testid="p11-sec-policy-mfa-for"
              {...(errors.mfa_required_for ? errProps('sec-policy-mfa-for', errors.mfa_required_for) : { 'aria-describedby': 'sec-policy-mfa-for-hint' })}>
              {MFA_LEVELS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
            <FieldError id="sec-policy-mfa-for-error" text={errors.mfa_required_for} />
            <p id="sec-policy-mfa-for-hint" className="mt-1 text-xs text-slate-500" data-testid="p11-sec-policy-mfa-hint">
              {who[2]}
              {level !== 'none' && ' Same grace period for all. It is asked after a password or single sign-on, not after a one-time code (the code already proves the phone); HR can\'t sign in with a code.'}
            </p>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {POLICY_FIELDS.map(([k, label, hint, lo, hi]) => (
              <div key={k}>
                <label htmlFor={`sec-policy-${k}`} className="label label-req">{label}</label>
                <input id={`sec-policy-${k}`} ref={(el) => { refs.current[k] = el }} type="number" inputMode="numeric" min={lo} max={hi} step="1"
                  value={values[k] ?? ''} onChange={(e) => set(k, e.target.value)} className="input min-h-11"
                  data-testid={`sec-policy-${k}`} {...errProps(`sec-policy-${k}`, errors[k])} />
                <FieldError id={`sec-policy-${k}-error`} text={errors[k]} />
                {!errors[k] && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
              </div>
            ))}
          </div>
          <FormError text={error} />
          <button type="submit" disabled={save.isPending || !form} className="btn-primary min-h-11 w-full sm:w-auto" data-testid="sec-policy-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Policy'}
          </button>
        </form>
      )}
    </section>
  )
}

/* Roadmap 17: sign in with a code / forgot password (HR). Off until HR turns it on. */
const CODE_CHANNELS = [['whatsapp', 'WhatsApp'], ['sms', 'SMS'], ['email', 'Email']]

function PeopleList({ title, total, people, render, testid }) {
  if (!total) return null
  return (
    <details className="rounded-lg border border-slate-200 px-3 py-2" data-testid={testid}>
      <summary className="flex min-h-11 cursor-pointer items-center text-sm text-slate-800">
        <span className="min-w-0 flex-1">{title}</span>
        <span className="ms-2 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">{total}</span>
      </summary>
      <ul className="mt-1 divide-y divide-slate-100 text-sm">
        {people.map((p, i) => <li key={p.id ?? `${p.phone}-${i}`} className="py-2 break-words text-slate-700">{render(p)}</li>)}
      </ul>
      {total > people.length && <p className="pb-2 text-xs text-slate-500">and {total - people.length} more</p>}
    </details>
  )
}

function IdChecks({ legend, items, selected, onChange, testid }) {
  if (!items.length) return null
  const toggle = (id) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id])
  return (
    <fieldset data-testid={testid}>
      <legend className="label">{legend}</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {items.map((it) => (
          <label key={it.id} className="flex min-h-11 items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={selected.includes(it.id)} onChange={() => toggle(it.id)} className="h-5 w-5 rounded border-slate-300" />
            <span className="break-words">{it.name}</span>
          </label>
        ))}
      </div>
      <p className="mt-1 text-xs text-slate-500">None ticked = everyone.</p>
    </fieldset>
  )
}

function CodesCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['security-codes'], queryFn: () => api.get('/api/security/codes').then((r) => r.data) })
  const [form, setForm] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const d = q.data
  const values = form || (d && { enabled: d.enabled, reset_enabled: d.reset_enabled, channels: d.channels,
    location_ids: d.location_ids, entity_ids: d.entity_ids })
  const set = (k, v) => { setForm({ ...values, [k]: v }); setErrors((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: () => api.put('/api/security/codes', values).then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['security-codes'], data); setForm(null); setErrors({}); setError(''); toast.success('Code settings saved') },
    onError: (e) => {
      const r = splitErrors(e, ['channels', 'location_ids', 'entity_ids'], 'Could not save the code settings')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
    },
  })
  const toggleChannel = (c) => {
    const cur = values.channels || []
    const next = cur.includes(c) ? cur.filter((x) => x !== c) : CODE_CHANNELS.map(([k]) => k).filter((k) => k === c || cur.includes(k))
    set('channels', next)
  }
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-codes-title" data-testid="sec-codes">
      <h2 id="sec-codes-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <MessageSquareText size={18} className="text-brand-600" aria-hidden="true" /> Codes: Sign In and Forgot Password (HR)
      </h2>
      <p className="mt-1 text-sm text-slate-500">
        A 6-digit code on WhatsApp, by SMS or by email. Employees and managers only: HR accounts always use their password and two-step sign-in.
      </p>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <div className="mt-3"><LoadError error={q.error} onRetry={q.refetch} compact /></div>
      ) : (
        <form className="mt-4 space-y-4" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
          {d.portal_hr_only && (
            <p className="rounded-lg bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status">
              The portal is HR-only, so employees can't sign in (with a password or a code) until it is opened to all roles.
            </p>
          )}
          <label className="flex min-h-11 items-start gap-2.5 text-sm text-slate-800">
            <input type="checkbox" checked={!!values.enabled} onChange={(e) => set('enabled', e.target.checked)}
              className="mt-0.5 h-5 w-5 shrink-0 rounded border-slate-300" data-testid="sec-codes-enabled" />
            <span>Sign in with a code
              <span className="block text-xs text-slate-500">Adds "Code on my phone" to the sign-in page.</span></span>
          </label>
          <label className="flex min-h-11 items-start gap-2.5 text-sm text-slate-800">
            <input type="checkbox" checked={!!values.reset_enabled} onChange={(e) => set('reset_enabled', e.target.checked)}
              className="mt-0.5 h-5 w-5 shrink-0 rounded border-slate-300" data-testid="sec-codes-reset" />
            <span>"Forgot password?" by a code
              <span className="block text-xs text-slate-500">People set a new password themselves. HR also needs their authenticator code or a recovery code.</span></span>
          </label>
          <fieldset>
            <legend className="label">Send codes by (in this order)</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              {CODE_CHANNELS.map(([k, label]) => (
                <label key={k} className="flex min-h-11 items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={(values.channels || []).includes(k)} onChange={() => toggleChannel(k)}
                    className="h-5 w-5 rounded border-slate-300" data-testid={`sec-codes-channel-${k}`} />
                  {label}
                </label>
              ))}
            </div>
            <FieldError id="sec-codes-channels-error" text={errors.channels} />
            <p className="mt-1 text-xs text-slate-500">
              Messaging: {d.provider === 'test' ? "test mode (nothing is sent; sign-in codes stay in the server's message log and are hidden on screen)" : d.provider === 'off' ? 'off' : d.provider}
              {d.provider !== 'test' && d.provider !== 'off' && ` (ready: ${d.phone_channels.length ? d.phone_channels.join(', ') : 'none'})`}
              {' · '}Email: {d.email_ready ? 'ready' : 'not set up'}. WhatsApp and SMS messages cost money.
            </p>
          </fieldset>
          <IdChecks legend="Only for these sites" items={d.sites} selected={values.location_ids || []}
            onChange={(v) => set('location_ids', v)} testid="sec-codes-sites" />
          <IdChecks legend="Only for these entities" items={d.entities} selected={values.entity_ids || []}
            onChange={(v) => set('entity_ids', v)} testid="sec-codes-entities" />
          <p className="text-xs text-slate-500">
            A code works {d.rules.minutes} minutes, {d.rules.tries} tries. A new one after {d.rules.gap_seconds} s; at most
            {' '}{d.rules.per_person_hour} an hour per person and {d.rules.per_address_hour} per network address.
          </p>
          <FormError text={error} />
          <button type="submit" disabled={save.isPending || !form} className="btn-primary min-h-11 w-full sm:w-auto" data-testid="sec-codes-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Code Settings'}
          </button>

          <div className="border-t border-slate-100 pt-4" data-testid="sec-codes-today">
            <p className="text-sm font-medium text-slate-900">Today: {d.today.sent} code{d.today.sent === 1 ? '' : 's'} sent</p>
            <p className="mt-0.5 text-xs text-slate-500">
              {Object.entries(d.today.by_channel).map(([k, n]) => `${k}: ${n}`).join(' · ') || 'None yet.'}
              {d.today.sent > 0 && ` · ${d.today.signed_in} sign-in${d.today.signed_in === 1 ? '' : 's'}, ${d.today.passwords_reset} password${d.today.passwords_reset === 1 ? '' : 's'} reset`}
            </p>
          </div>
          <div className="space-y-2" data-testid="sec-codes-check">
            <p className="text-sm font-medium text-slate-900">Who Can't Get a Code on a Phone</p>
            {!d.check.no_phone_total && !d.check.invalid_phone_total && !d.check.shared_phones_total && (
              <p className="text-xs text-slate-500">Everyone active has a usable phone number.</p>
            )}
            <PeopleList title="No phone number" total={d.check.no_phone_total} people={d.check.no_phone} testid="sec-codes-nophone"
              render={(p) => `${p.name}${p.employee_code ? ` (#${p.employee_code})` : ''}${p.has_email ? ' · gets codes by email' : ''}`} />
            <PeopleList title="Phone number can't be used" total={d.check.invalid_phone_total} people={d.check.invalid_phone} testid="sec-codes-badphone"
              render={(p) => <>{p.name}{p.employee_code ? ` (#${p.employee_code})` : ''} · <span dir="ltr">{p.phone}</span></>} />
            <PeopleList title={`Shared phones (${d.check.people_on_shared_phones} people): they choose their name after the code`}
              total={d.check.shared_phones_total} people={d.check.shared_phones} testid="sec-codes-shared"
              render={(p) => <><span dir="ltr">{p.phone}</span> · {p.people} people: {p.names.join(', ')}</>} />
          </div>
        </form>
      )}
    </section>
  )
}

/* Roadmap 18: official accounts (HR; full Group HR to change, like the policy). Allowed email domains,
 * codes to every channel at once or the first that works, "HR must use the authenticator", and the
 * people whose email / phone is not verified yet. */
function AccountsCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['security-accounts'], queryFn: () => api.get('/api/security/accounts').then((r) => r.data) })
  const [form, setForm] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const domainsRef = useRef(null)
  const d = q.data
  const values = form || (d && { domains: (d.allowed_domains || []).join(', '), deliver_to: d.deliver_to, hr_must_use_app: d.hr_must_use_app })
  const set = (k, v) => { setForm({ ...values, [k]: v }); setErrors((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: () => api.put('/api/security/accounts', {
      allowed_domains: values.domains.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean),
      deliver_to: values.deliver_to, hr_must_use_app: !!values.hr_must_use_app,
    }).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['security-accounts'], data)
      qc.invalidateQueries({ queryKey: ['security-codes'] })
      qc.invalidateQueries({ queryKey: ['security-policy'] })
      setForm(null); setErrors({}); setError('')
      toast.success('Official accounts settings saved')
    },
    onError: (e) => {
      const r = splitErrors(e, ['allowed_domains', 'deliver_to', 'hr_must_use_app'], 'Could not save the settings')
      setErrors({ domains: r.fields.allowed_domains, deliver_to: r.fields.deliver_to })
      setError(r.text)
      toast.error(r.toast)
      if (r.fields.allowed_domains) setTimeout(() => domainsRef.current?.focus(), 0)
    },
  })
  // the server's check (login_security.clean_domains)
  const submit = (e) => {
    e.preventDefault()
    const list = values.domains.split(/[\s,;]+/).map((x) => x.trim().toLowerCase().replace(/^@+/, '').replace(/\.+$/, '')).filter(Boolean)
    const bad = list.find((x) => !DOMAIN_RE.test(x))
    const msg = bad ? `Not a domain: ${bad}. Give it like dataviv.in` : new Set(list).size > 20 ? 'At most 20 domains' : ''
    if (msg) { setErrors((x) => ({ ...x, domains: msg })); setError(''); focusFirstError(); return }
    save.mutate()
  }
  const un = d?.unverified
  return (
    <section className="card p-4 sm:p-5" aria-labelledby="sec-accounts-title" data-testid="sec-accounts">
      <h2 id="sec-accounts-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <Building2 size={18} className="text-brand-600" aria-hidden="true" /> Official Accounts (HR)
      </h2>
      <p className="mt-1 text-sm text-slate-500">Who may sign in and register with an email, where codes go, and who still has to verify.</p>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <div className="mt-3"><LoadError error={q.error} onRetry={q.refetch} compact /></div>
      ) : (
        <form className="mt-4 space-y-4" noValidate onSubmit={submit}>
          <div>
            <label htmlFor="sec-accounts-domains" className="label">Allowed email domains</label>
            <input id="sec-accounts-domains" ref={domainsRef} type="text" dir="ltr" autoCapitalize="none" spellCheck={false}
              value={values.domains} onChange={(e) => set('domains', e.target.value)} placeholder="dataviv.in, dataviv.ae"
              className="input min-h-11" data-testid="sec-accounts-domains" {...errProps('sec-accounts-domains', errors.domains)} />
            <FieldError id="sec-accounts-domains-error" text={errors.domains} />
            {!errors.domains && (
              <p className="mt-1 text-xs text-slate-500">
                Empty = any domain. Registration and sign-in with an email need one of these; workers without a company
                email keep signing in with their employee code. Your own email must be on the list.
              </p>
            )}
            {d.sso.length > 0 && (
              <p className="mt-1 text-xs text-amber-800" data-testid="sec-accounts-sso-note">
                Single sign-on keeps its own list ({d.sso.map((p) => `${p.name}: ${p.domains.length ? p.domains.join(', ') : 'any'}`).join('; ')}).
                Keep the two lists the same.
              </p>
            )}
          </div>
          <fieldset>
            <legend className="label">Send one-time codes</legend>
            {[['all', 'To every verified channel at once (email, WhatsApp and SMS)', 'The same code on WhatsApp and SMS; the email gets its own. Whichever arrives first can be used.'],
              ['first', 'To the first channel that works', 'WhatsApp, then SMS, then email, as before.']].map(([k, label, hint]) => (
              <label key={k} className="flex min-h-11 items-start gap-2.5 text-sm text-slate-800">
                <input type="radio" name="sec-accounts-deliver" checked={values.deliver_to === k} onChange={() => set('deliver_to', k)}
                  className="mt-0.5 h-5 w-5 shrink-0" data-testid={`sec-accounts-deliver-${k}`} />
                <span>{label}<span className="block text-xs text-slate-500">{hint}</span></span>
              </label>
            ))}
          </fieldset>
          <label className="flex min-h-11 items-start gap-2.5 text-sm text-slate-800">
            <input type="checkbox" checked={!!values.hr_must_use_app} onChange={(e) => set('hr_must_use_app', e.target.checked)}
              className="mt-0.5 h-5 w-5 shrink-0 rounded border-slate-300" data-testid="sec-accounts-app-only" />
            <span>HR must use the authenticator app
              <span className="block text-xs text-slate-500">Off: HR may choose the app or codes by email and phone for two-step sign-in.</span></span>
          </label>
          <FormError text={error} />
          <button type="submit" disabled={save.isPending || !form} className="btn-primary min-h-11 w-full sm:w-auto" data-testid="sec-accounts-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
          </button>
          <div className="space-y-2 border-t border-slate-100 pt-4" data-testid="sec-accounts-unverified">
            <p className="text-sm font-medium text-slate-900">Not Verified Yet</p>
            {!un.email_total && !un.phone_total && <p className="text-xs text-slate-500">Everyone active has verified their email and phone.</p>}
            <PeopleList title="Email not verified" total={un.email_total} people={un.email} testid="sec-accounts-unverified-email"
              render={(p) => <>{p.name}{p.employee_code ? ` (#${p.employee_code})` : ''} · <span dir="ltr">{p.email}</span></>} />
            <PeopleList title="Phone not verified" total={un.phone_total} people={un.phone} testid="sec-accounts-unverified-phone"
              render={(p) => <>{p.name}{p.employee_code ? ` (#${p.employee_code})` : ''} · <span dir="ltr">{p.phone}</span></>} />
            <p className="text-xs text-slate-500">They are verified the first time a code sent there is used, or with "Verify" on their Sign-in security page.</p>
          </div>
        </form>
      )}
    </section>
  )
}

export default function Security() {
  const { user } = useAuth()
  const me = useQuery({ queryKey: ['security-me'], queryFn: () => api.get('/api/security/me').then((r) => r.data) })
  return (
    <div className="space-y-4 max-w-3xl" data-testid="security-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><ShieldCheck size={22} className="text-brand-600" aria-hidden="true" /> Sign-in Security</h1>
        <p className="page-subtitle">
          {me.data ? `${me.data.policy.lockout_attempts} wrong tries lock the account for ${me.data.policy.lockout_minutes} minutes.` : ' '}
        </p>
      </div>
      {me.isLoading ? <LoadingSpinner /> : me.isError ? (
        <LoadError error={me.error} onRetry={me.refetch} retrying={me.isFetching} fallback="Could not load your sign-in security" />
      ) : <><MfaCard mfa={me.data.mfa} methods={me.data.methods} contacts={me.data.contacts} /><ContactsCard contacts={me.data.contacts} /></>}
      <SessionsCard />
      <DevicesCard />
      <SignInsCard />
      {user?.role === 'admin' && <PolicyCard />}
      {user?.role === 'admin' && <CodesCard />}
      {user?.role === 'admin' && <AccountsCard />}
    </div>
  )
}
