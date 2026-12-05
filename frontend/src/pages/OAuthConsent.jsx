import { useEffect, useState } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, Bot, Check, Loader2, ShieldCheck, X } from 'lucide-react'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useAuth } from '../context/AuthContext'

/* AI-3: an outside AI app (Claude, ChatGPT, Cursor ...) asks to use the HRMS as this person. Opened by the
 * app through /mcp/authorize; Allow sends the browser back to the app with a one-time code. Outside the app
 * shell; signs in first (and comes back here) when needed. */

function Shell({ children }) {
  return (
    <main className="min-h-screen flex items-center justify-center bg-slate-50 p-4" data-testid="oauth-consent">
      <div className="card w-full max-w-md p-6 space-y-4">{children}</div>
    </main>
  )
}

function Problem({ text }) {
  return (
    <div role="alert" className="space-y-3" data-testid="oauth-error">
      <h1 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
        <AlertTriangle size={20} className="text-red-600 shrink-0" aria-hidden="true" /> Can't connect the app
      </h1>
      <p className="text-sm text-slate-700 break-words">{text}</p>
      <p className="text-xs text-slate-500">You can close this window.</p>
    </div>
  )
}

export default function OAuthConsent() {
  const [params] = useSearchParams()
  const rid = params.get('req') || ''
  const { user } = useAuth()
  const [approveApp, setApproveApp] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const signedIn = !!localStorage.getItem('token')
  const q = useQuery({
    queryKey: ['oauth-request', rid], enabled: signedIn && !!rid, retry: false,
    queryFn: () => api.get(`/api/oauth/requests/${encodeURIComponent(rid)}`).then((r) => r.data),
  })
  const go = (r) => { setLeaving(true); window.location.assign(r.data.redirect) }
  const allow = useMutation({ mutationFn: () => api.post(`/api/oauth/requests/${encodeURIComponent(rid)}/allow`, { approve_app: approveApp }), onSuccess: go })
  const deny = useMutation({ mutationFn: () => api.post(`/api/oauth/requests/${encodeURIComponent(rid)}/deny`), onSuccess: go })
  useEffect(() => { document.title = 'Connect an AI app' }, [])

  if (!signedIn) return <Navigate to={`/login?next=${encodeURIComponent(`/oauth/consent?req=${rid}`)}`} replace />
  if (!rid) return <Shell><Problem text="This page is opened by an AI app when you connect it. Start from the app." /></Shell>
  if (q.isLoading) return <Shell><p className="flex items-center gap-2 text-slate-700" role="status"><Loader2 className="animate-spin" size={18} /> Loading…</p></Shell>
  if (q.isError) return <Shell><Problem text={errorText(q.error, 'This sign-in link is not valid. Start again from the app.')} /></Shell>
  if (leaving) return <Shell><p className="flex items-center gap-2 text-slate-700" role="status" data-testid="oauth-leaving"><Loader2 className="animate-spin" size={18} /> Going back to the app…</p></Shell>

  const v = q.data
  const pending = v.app.status === 'pending'
  const blocked = !v.may_connect || (pending && !v.can_approve_app)
  const write = v.will_get.includes('mcp:write')
  const failed = allow.error || deny.error
  return (
    <Shell>
      <div className="flex items-center gap-3">
        <span className="h-10 w-10 rounded-full bg-brand-50 text-brand-700 flex items-center justify-center shrink-0"><Bot size={20} aria-hidden="true" /></span>
        <div className="min-w-0">
          <h1 className="text-lg font-semibold text-slate-900 break-words" data-testid="oauth-app-name">{v.app.name}</h1>
          <p className="text-xs text-slate-500 break-all" dir="ltr">returns to {v.redirect_host}</p>
        </div>
      </div>
      <p className="text-sm text-slate-700">wants to use the HRMS as <strong>{user?.name || 'you'}</strong>. It can:</p>
      <ul className="text-sm space-y-1.5" data-testid="oauth-scopes">
        <li className="flex gap-2"><Check size={16} className="text-emerald-600 shrink-0 mt-0.5" aria-hidden="true" /> Read HR data you can see (attendance, leave, people, policies …)</li>
        {write
          ? <li className="flex gap-2" data-testid="oauth-write"><Check size={16} className="text-amber-600 shrink-0 mt-0.5" aria-hidden="true" /> Make changes you are allowed to make (leave, shifts, corrections …)</li>
          : <li className="flex gap-2 text-slate-500"><X size={16} className="shrink-0 mt-0.5" aria-hidden="true" /> Make changes (not allowed for this app)</li>}
        <li className="flex gap-2 text-slate-500"><X size={16} className="shrink-0 mt-0.5" aria-hidden="true" /> Delete anything (never from an app)</li>
      </ul>
      {!v.may_connect && <p className="text-sm text-amber-800 bg-amber-50 rounded p-2" data-testid="oauth-not-allowed">Only HR can connect AI apps here. Ask HR if you need one.</p>}
      {v.may_connect && pending && !v.can_approve_app && <p className="text-sm text-amber-800 bg-amber-50 rounded p-2" data-testid="oauth-wait-hr">HR has to approve this app before anyone can use it.</p>}
      {v.may_connect && pending && v.can_approve_app && (
        <label className="flex items-start gap-2 text-sm bg-amber-50 rounded p-2 min-h-11 sm:min-h-0">
          <input type="checkbox" className="mt-0.5" checked={approveApp} onChange={(e) => setApproveApp(e.target.checked)} data-testid="oauth-approve-app" />
          <span>This app is new. Approve <strong>{v.app.name}</strong> for the company (you can block it later under Integrations → AI apps).</span>
        </label>
      )}
      {failed && <p role="alert" className="text-sm text-red-700" data-testid="oauth-action-error">{errorText(failed, 'Could not finish')}</p>}
      <div className="flex gap-2">
        <button type="button" className="btn-secondary flex-1 justify-center min-h-11" disabled={deny.isPending || allow.isPending}
          onClick={() => deny.mutate()} data-testid="oauth-deny">Deny</button>
        <button type="button" className="btn-primary flex-1 justify-center min-h-11" data-testid="oauth-allow"
          disabled={blocked || (pending && !approveApp) || allow.isPending || deny.isPending} onClick={() => allow.mutate()}>
          {allow.isPending ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} aria-hidden="true" />} Allow
        </button>
      </div>
      <p className="text-xs text-slate-500">You can disconnect it any time under My profile → Connected AI apps.</p>
    </Shell>
  )
}
