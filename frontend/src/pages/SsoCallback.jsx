import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import axios from 'axios'
import { AlertTriangle, ArrowLeft, Loader2, ShieldCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import { useAuth } from '../context/AuthContext'
import { API_BASE } from '../services/config'
import { errorText, referenceOf } from '../services/errors'
import { setRefresh } from '../native'   // 34 E2
import MfaStep from '../components/MfaStep'

/* Phase 17 B: the identity provider (Entra ID, Google Workspace, Okta, ...) sends the person back here with
 * ?code&state (or ?error). The code goes to the API once (a state is single-use: React's double effect
 * in development must not spend it twice), and the session is stored the way the sign-in page stores it.
 * Public route, outside the signed-in layout. */

const safeNext = (n) => (typeof n === 'string' && n.startsWith('/') && !n.startsWith('//') && !n.startsWith('/sso') ? n : '/dashboard')

// The same keys AuthContext.startSession writes; used only when the context does not offer startSession.
function storeSession(d) {
  localStorage.setItem('token', d.access_token)
  setRefresh(d.refresh_token)
  localStorage.setItem('user', JSON.stringify({
    id: d.employee_id, role: d.role, name: d.name, must_change_password: !!d.must_change_password,
    employee_code: d.employee_code ?? null, alumni: !!d.alumni,
  }))
}

let spent = ''          // the state already sent (survives StrictMode's remount)

export default function SsoCallback() {
  const auth = useAuth()
  const navigate = useNavigate()
  const [failure, setFailure] = useState(null)
  const [challenge, setChallenge] = useState(null)   // 2026-12-08 sweep (M7): HR's second step after SSO
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return
    started.current = true
    const q = new URLSearchParams(window.location.search)
    const body = { code: q.get('code'), state: q.get('state'), error: q.get('error'), error_description: q.get('error_description') }
    // The code must not stay in the address bar or the history
    window.history.replaceState(null, '', '/sso/callback')
    if (!body.code && !body.error) {
      if (!spent) setFailure({ text: 'This page is opened by your identity provider after you sign in. Start from the sign-in page.' })
      return
    }
    if (body.state && body.state === spent) return
    spent = body.state || ''
    // Bare axios: no stale Authorization header, no token refresh, no Idempotency-Key replay of a session
    axios.post(`${API_BASE}/api/sso/callback`, body, { timeout: 30_000 })
      .then(({ data }) => {
        const next = safeNext(data.next)
        if (data.mfa_required) { setChallenge({ ...data, next }); return }
        toast.success(`Welcome, ${data.name}!`)
        if (typeof auth?.startSession === 'function') {
          auth.startSession(data)
          navigate(next, { replace: true })
        } else {
          storeSession(data)
          window.location.replace(next)        // AuthProvider reads the stored session on load
        }
      })
      .catch((e) => setFailure({ text: errorText(e, 'Could not sign you in'), ref: referenceOf(e) }))
  }, [])                                       // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4" data-testid="sso-callback">
      <div className="card w-full max-w-md p-6 space-y-4">
        {challenge && !failure ? (
          <MfaStep
            challenge={challenge}
            onDone={(data) => { auth.finishLogin(data, ''); navigate(challenge.next, { replace: true }) }}
            onCancel={() => navigate('/login', { replace: true })}
          />
        ) : failure ? (
          <div role="alert" className="space-y-4" data-testid="sso-callback-error">
            <h1 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
              <AlertTriangle size={20} className="text-red-600 shrink-0" aria-hidden="true" /> Single Sign-on Did Not Work
            </h1>
            <p className="text-sm text-slate-700 break-words">{failure.text}</p>
            {failure.ref && <p className="text-xs text-slate-500">Reference: <span className="font-mono" dir="ltr">{failure.ref}</span></p>}
            <p className="text-xs text-slate-500">If this keeps happening, tell HR what it says above. You can still sign in with your password if HR allows it.</p>
            <Link to="/login" replace className="btn-primary w-full justify-center min-h-11" data-testid="sso-back-to-login">
              <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Back to Sign-in
            </Link>
          </div>
        ) : (
          <div className="flex items-center gap-3 text-slate-700" role="status" aria-live="polite">
            <Loader2 size={20} className="animate-spin text-brand-600 shrink-0" aria-hidden="true" />
            <p className="text-sm flex items-center gap-1.5"><ShieldCheck size={16} aria-hidden="true" /> Signing you in…</p>
          </div>
        )}
      </div>
    </main>
  )
}
