import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Loader2, CheckCircle2, Clock, AlertTriangle, Eye, EyeOff, MailCheck, RefreshCw, WifiOff } from 'lucide-react'
import api from '../services/api'
import { BrandMark } from '../components/Sidebar'
import { FieldError, errProps } from '../components/journeyCommon'
import { useI18n, LanguagePicker } from '../i18n'

/* Roadmap 20: /set-password?token=... (public, no app shell), opened from the invitation email:
 *   ok       -> the name and login, the new password twice -> done -> sign in (the system console for a root)
 *   expired  -> "Send me a new link" (it goes to the account's own email; the same answer always)
 *   used / invalid -> what to do instead
 *   offline  -> the server didn't answer (it is down or restarting): the link itself may be fine; try again
 * The token is never kept: it is read from the address and sent with each call. */

function PasswordField({ id, label, value, onChange, error, autoFocus }) {
  const { t } = useI18n()
  const [show, setShow] = useState(false)
  return (
    <div>
      <label className="label" htmlFor={id}>{label}</label>
      <div className="relative">
        <input id={id} type={show ? 'text' : 'password'} autoComplete="new-password" required minLength={10}
          value={value} onChange={(e) => onChange(e.target.value)} className="input min-h-11 py-2.5 pe-11" dir="ltr"
          autoFocus={autoFocus} data-testid={id} {...errProps(id, error)} />
        <button type="button" onClick={() => setShow((v) => !v)} className="absolute inset-y-0 end-0 min-w-11 px-3 text-slate-400 hover:text-slate-600"
          aria-label={show ? t('login.hidePassword') : t('login.showPassword')}>
          {show ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
        </button>
      </div>
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

// No answer, or the web server's "backend down" (502 / 503 / 504): not a judgement on the link.
const RETRY_SECONDS = 10
export const serverDown = (err) => !err?.response || [502, 503, 504].includes(err.response.status)

function errorOf(err, fallback, offline) {
  if (offline && serverDown(err)) return { form: offline }
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string') return { form: detail }
  if (Array.isArray(detail)) {
    const pw = detail.find((d) => d.loc?.[d.loc.length - 1] === 'password')
    if (pw) return { password: (pw.msg || '').replace(/^value error,\s*/i, '') }
  }
  if (err?.response?.status === 429) return { form: 'Too many tries. Please wait a minute.' }
  return { form: fallback }
}

export default function SetPassword() {
  const { t } = useI18n()
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const [info, setInfo] = useState(null)         // {state, name, login, kind}
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(null)         // {kind, login}
  const [sent, setSent] = useState(false)
  const [attempt, setAttempt] = useState(0)      // "Try again" (and every RETRY_SECONDS while the server is down)

  useEffect(() => {
    let live = true
    if (!token) { setInfo({ state: 'invalid' }); return undefined }
    api.get('/api/auth/password-link', { params: { token }, __public: true })
      .then((r) => { if (live) setInfo(r.data) })
      .catch((err) => { if (live) setInfo({ state: serverDown(err) ? 'offline' : 'invalid' }) })
    return () => { live = false }
  }, [token, attempt])

  useEffect(() => {
    if (info?.state !== 'offline') return undefined
    const timer = setTimeout(() => setAttempt((n) => n + 1), RETRY_SECONDS * 1000)
    return () => clearTimeout(timer)
  }, [info, attempt])

  const submit = async (e) => {
    e.preventDefault()
    if (pw !== pw2) { setErrors({ again: t('setpw.mismatch') }); return }
    setBusy(true); setErrors({})
    try {
      const r = await api.post('/api/auth/password-link/set', { token, password: pw }, { __public: true })
      setDone(r.data)
    } catch (err) {
      const status = err?.response?.status
      if (status === 410) setInfo((i) => ({ ...i, state: /used/i.test(err.response.data?.detail || '') ? 'used' : 'expired' }))
      else setErrors(errorOf(err, t('setpw.failed'), t('setpw.offlineTry')))
    } finally { setBusy(false) }
  }

  const askNew = async () => {
    setBusy(true)
    try { await api.post('/api/auth/password-link/new', { token }, { __public: true }); setSent(true) }
    catch (err) { setErrors(errorOf(err, t('setpw.failed'), t('setpw.offlineTry'))) }
    finally { setBusy(false) }
  }

  const signInPath = (done?.kind || info?.kind) === 'system' ? '/system/login' : '/login'

  return (
    <main className="min-h-screen bg-slate-50 flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md">
        <div className="flex items-center justify-between mb-6">
          <div className="inline-flex rounded-xl bg-ink-950 px-4 py-3"><BrandMark /></div>
          <LanguagePicker />
        </div>
        <div className="card p-6 space-y-5">
          <h1 className="text-lg font-semibold text-slate-900">{t('setpw.title')}</h1>

          {!info && (
            <p className="flex items-center gap-2 text-sm text-slate-500" role="status">
              <Loader2 size={16} className="animate-spin" aria-hidden="true" /> {t('setpw.checking')}
            </p>
          )}

          {done && (
            <div className="space-y-4" data-testid="setpw-done">
              <p className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 size={18} aria-hidden="true" /> {t('setpw.done')}</p>
              <Link to={signInPath} className="btn-primary w-full justify-center min-h-11">{t('setpw.signIn')}</Link>
            </div>
          )}

          {!done && info?.state === 'ok' && (
            <form onSubmit={submit} className="space-y-4" noValidate>
              <div className="text-sm text-slate-700">
                <p className="font-medium">{t('setpw.hello', { name: info.name })}</p>
                <p className="mt-1">{t('setpw.login')}: <b dir="ltr">{info.login}</b></p>
              </div>
              <PasswordField id="setpw-new" label={t('setpw.new')} value={pw} onChange={setPw} error={errors.password} autoFocus />
              <PasswordField id="setpw-again" label={t('setpw.again')} value={pw2} onChange={setPw2} error={errors.again} />
              <p className="text-xs text-slate-500">{t('setpw.rules')}</p>
              {errors.form && <p className="text-sm text-red-600" role="alert">{errors.form}</p>}
              <button type="submit" className="btn-primary w-full justify-center min-h-11" disabled={busy || !pw || !pw2} data-testid="setpw-save">
                {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {t('setpw.save')}
              </button>
            </form>
          )}

          {!done && info?.state === 'expired' && (
            <div className="space-y-4" data-testid="setpw-expired">
              <p className="flex items-center gap-2 text-sm font-medium text-amber-800"><Clock size={18} aria-hidden="true" /> {t('setpw.expired')}</p>
              <p className="text-sm text-slate-600">{t('setpw.expiredHint')}</p>
              {sent ? (
                <p className="flex items-start gap-2 text-sm text-emerald-700" role="status"><MailCheck size={18} className="shrink-0" aria-hidden="true" /> {t('setpw.sent')}</p>
              ) : (
                <button type="button" onClick={askNew} className="btn-primary w-full justify-center min-h-11" disabled={busy} data-testid="setpw-new-link">
                  {busy && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {t('setpw.sendNew')}
                </button>
              )}
              {errors.form && <p className="text-sm text-red-600" role="alert">{errors.form}</p>}
            </div>
          )}

          {!done && info?.state === 'offline' && (
            <div className="space-y-4" data-testid="setpw-offline">
              <p className="flex items-center gap-2 text-sm font-medium text-slate-800" role="alert">
                <WifiOff size={18} className="text-amber-600" aria-hidden="true" /> {t('setpw.offline')}</p>
              <p className="text-sm text-slate-600">{t('setpw.offlineHint')}</p>
              <button type="button" onClick={() => setAttempt((n) => n + 1)} className="btn-primary w-full justify-center min-h-11" data-testid="setpw-retry">
                <RefreshCw size={16} aria-hidden="true" /> {t('setpw.retry')}
              </button>
            </div>
          )}

          {!done && (info?.state === 'used' || info?.state === 'invalid') && (
            <div className="space-y-4" data-testid={`setpw-${info.state}`}>
              <p className="flex items-center gap-2 text-sm font-medium text-slate-800"><AlertTriangle size={18} className="text-amber-600" aria-hidden="true" />
                {t(info.state === 'used' ? 'setpw.used' : 'setpw.invalid')}</p>
              <p className="text-sm text-slate-600">{t(info.state === 'used' ? 'setpw.usedHint' : 'setpw.invalidHint')}</p>
              <Link to={signInPath} className="btn-secondary w-full justify-center min-h-11">{t('setpw.signIn')}</Link>
            </div>
          )}
        </div>
      </div>
    </main>
  )
}
