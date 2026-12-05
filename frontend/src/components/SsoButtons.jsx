import { useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { KeyRound, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'

/* Phase 17 B: "Sign in with <provider>" for each active OIDC provider (Entra ID, Google Workspace, Okta, ...).
 * Renders nothing when HR set none up, while loading, or when the list can't be had: the password form
 * below always stays. A click asks the server for the provider's address (state, nonce and PKCE kept
 * server-side) and sends the browser there; the provider comes back to /sso/callback. */

export const ssoRedirectUri = () => `${window.location.origin}/sso/callback`

function nextFrom(location) {
  const q = new URLSearchParams(location.search).get('next')
  const fromState = location.state?.from?.pathname
  const n = q || fromState || ''
  return n.startsWith('/') && !n.startsWith('//') ? n : ''
}

export default function SsoButtons({ className = '' }) {
  const location = useLocation()
  const [busy, setBusy] = useState(null)
  const { data } = useQuery({
    queryKey: ['sso-providers-public'],
    queryFn: () => api.get('/api/sso/providers', { __public: true, __noRetry: true }).then((r) => r.data),
    staleTime: 5 * 60_000,
    retry: false,
  })
  const providers = Array.isArray(data) ? data : []
  if (!providers.length) return null

  const go = async (p) => {
    setBusy(p.id)
    try {
      const params = { redirect_uri: ssoRedirectUri() }
      const next = nextFrom(location)
      if (next) params.next = next
      const { data: r } = await api.get(`/api/sso/${p.id}/start`, { params, __public: true })
      window.location.assign(r.authorize_url)
    } catch (e) {
      setBusy(null)
      toast.error(errorText(e, `Could not start sign-in with ${p.name}`))
    }
  }

  return (
    <div className={`space-y-3 ${className}`} data-testid="sso-buttons">
      <div className="flex items-center gap-3 text-xs text-slate-400" aria-hidden="true">
        <span className="h-px flex-1 bg-slate-200" /> or <span className="h-px flex-1 bg-slate-200" />
      </div>
      {providers.map((p) => (
        <button key={p.id} type="button" onClick={() => go(p)} disabled={busy !== null}
          className="btn-secondary w-full justify-center py-2.5 min-h-11" data-testid={`sso-button-${p.id}`}>
          {busy === p.id ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <KeyRound size={16} aria-hidden="true" />}
          <span className="min-w-0 truncate">Sign in with {p.name}</span>
        </button>
      ))}
    </div>
  )
}
