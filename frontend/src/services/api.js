import axios from 'axios'
import { API_BASE } from './config'
import { SSO_FINGERPRINT_KEY } from './platformSso'
import { clearRefresh, getRefresh, setRefresh } from '../native'   // 34 E2: the phone's secure store in the app

const api = axios.create({
  baseURL: API_BASE,
  timeout: 120_000,      // a request that hangs ends with "taking too long" instead of spinning forever
})

// Also forgets which platform token the session came from, so inside
// WorkflowHub the next page load signs in through SSO again instead of
// stopping at the login form.
const clearSession = () => {
  localStorage.removeItem('token')
  clearRefresh()
  localStorage.removeItem('user')
  localStorage.removeItem(SSO_FINGERPRINT_KEY)
}

// Phase 10 A: every call carries a request id (shown as "Reference" on errors and in the
// server log), and every write an Idempotency-Key, so a retry never does the work twice.
const newId = () => (globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`)
const WRITES = ['post', 'put', 'patch', 'delete']

// Phase 11 B / C: the candidate's offer page (/offer/:token) and pre-boarding page (/join/:token)
// have no sign-in. Their calls pass
// `__public: true`: no Authorization header (a stale one must not matter), and a 401 there
// is the page's own business (its code session ran out), never a token refresh. On that
// page an expired staff session is also never a jump to /login.
const onPublicPage = () => typeof window !== 'undefined' && /^\/(offer|join|sign|task|careers|interview|hiring\/agency)\//.test(window.location.pathname)
const toLogin = () => { if (!onPublicPage()) window.location.href = '/login' }

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token && !config.__public) config.headers.Authorization = `Bearer ${token}`
  config.headers['X-Request-ID'] = newId().replace(/-/g, '').slice(0, 16)
  if (WRITES.includes((config.method || 'get').toLowerCase()) && !config.headers['Idempotency-Key']
      && !String(config.url || '').includes('/api/auth/')) {
    config.headers['Idempotency-Key'] = newId()       // kept on the config: a retry re-sends the same key
  }
  return config
})

// Retry what is safe to retry: a read, or a write that has an Idempotency-Key, when the
// network dropped or the server / a gateway said "busy" (502 / 503 / 504). Backoff 0.6 s, 1.8 s.
const RETRIES = 2
const retryable = (error) => {
  const cfg = error.config
  if (!cfg || cfg.__noRetry || (cfg.__tries || 0) >= RETRIES || error.code === 'ERR_CANCELED') return false
  const status = error.response?.status
  if (error.response && ![502, 503, 504].includes(status)) return false
  const read = (cfg.method || 'get').toLowerCase() === 'get'
  return read || !!cfg.headers?.['Idempotency-Key']
}
const pause = (ms) => new Promise((r) => setTimeout(r, ms))

// Access tokens now expire in 30 minutes, so a 401 mid-session is expected
// rather than exceptional. Refresh once, transparently, and replay the request.
//
// `refreshing` holds the in-flight refresh promise so that N requests failing
// at the same moment trigger ONE refresh, not N. Without this, parallel calls
// would each rotate the token and every rotation after the first would present
// an already-rotated value — which the backend treats as theft and responds to
// by revoking every session.
let refreshing = null

// 2026-12-08 sweep (M20): tabs share one refresh token, so only one tab refreshes at a time.
const LOCK_NAME = 'hrms-refresh'
const CHANNEL_WAIT_MS = 5000
let channel = null
let otherTabSince = 0
const waiters = new Set()
if (typeof BroadcastChannel !== 'undefined') {
  channel = new BroadcastChannel(LOCK_NAME)
  channel.onmessage = ({ data }) => {
    if (data === 'start') otherTabSince = Date.now()
    if (data === 'done') { otherTabSince = 0; waiters.forEach((w) => w()); waiters.clear() }
  }
}

const viaChannel = async (fn) => {
  if (otherTabSince && Date.now() - otherTabSince < CHANNEL_WAIT_MS) {
    await new Promise((resolve) => {
      waiters.add(resolve)
      setTimeout(() => { waiters.delete(resolve); resolve() }, CHANNEL_WAIT_MS)
    })
  }
  channel?.postMessage('start')
  try { return await fn() } finally { channel?.postMessage('done') }
}

export const withRefreshLock = (fn) => (typeof navigator !== 'undefined' && navigator.locks?.request
  ? navigator.locks.request(LOCK_NAME, fn)
  : viaChannel(fn))

const refreshSession = async (staleToken) => {
  const before = await getRefresh()
  return withRefreshLock(async () => {
    const refresh_token = await getRefresh()
    if (!refresh_token) throw new Error('no refresh token')
    const stored = localStorage.getItem('token')
    // Another tab refreshed while this one waited.
    if (stored && (refresh_token !== before || (staleToken && stored !== staleToken))) return stored

    try {
      // Bare axios, not `api` — this must not recurse through these interceptors.
      const { data } = await axios.post(`${api.defaults.baseURL}/api/auth/refresh`, { refresh_token })
      localStorage.setItem('token', data.access_token)
      await setRefresh(data.refresh_token)
      return data.access_token
    } catch (e) {
      // 409: another tab rotated this token a moment ago; take what it stored.
      if (e.response?.status !== 409) throw e
      await pause(1500)
      const token = localStorage.getItem('token')
      if (!token || (await getRefresh()) === refresh_token) throw e
      return token
    }
  })
}

// One shared refresh for every caller — the interceptor below and code that
// cannot go through axios (the streaming chat uses fetch).
export const refreshAccessToken = (staleToken) => {
  refreshing = refreshing || refreshSession(staleToken).finally(() => { refreshing = null })
  return refreshing
}

// Phase 8 A: someone signed in with a temporary password gets 403 "Change your
// password first" from every API but a few auth ones until they set their own.
// That is not a sign-out: tell the app (AuthContext shows the change form) and
// mark the error so pages can skip their own error toast.
export const PASSWORD_CHANGE_EVENT = 'hrms:password-change-required'
export const isPasswordChangeRequired = (error) =>
  error?.response?.status === 403 && /change your password first/i.test(String(error?.response?.data?.detail || ''))

// No answer from the server (online): OfflineBanner says so instead of empty pages
export const UNREACHABLE_EVENT = 'hrms:unreachable'
let unreachable = false
const reachable = (yes) => {
  if (unreachable === !yes) return
  unreachable = !yes
  window.dispatchEvent(new CustomEvent(UNREACHABLE_EVENT, { detail: unreachable }))
}

// A sign-in gateway in front (Cloudflare Access) whose session ran out redirects every call,
// which axios sees as a network error: reload once so the gateway's sign-in page shows
const GATEWAY_RELOAD = 'hrms:gateway-reload'
export const gatewaySignIn = async () => {
  try {
    const r = await fetch(`${API_BASE}/api/health`, { redirect: 'manual', cache: 'no-store' })
    if (r.type !== 'opaqueredirect') return false
  } catch {
    return false
  }
  if (Date.now() - Number(sessionStorage.getItem(GATEWAY_RELOAD) || 0) < 60_000) return false   // no reload loop
  sessionStorage.setItem(GATEWAY_RELOAD, String(Date.now()))
  window.location.reload()
  return true
}

api.interceptors.response.use(
  (res) => { reachable(true); return res },
  async (error) => {
    const original = error.config

    if (retryable(error)) {
      original.__tries = (original.__tries || 0) + 1
      await pause(600 * 3 ** (original.__tries - 1))
      return api(original)
    }

    if (error.response) reachable(true)
    else if (error.code === 'ERR_NETWORK' && navigator.onLine !== false) {
      if (await gatewaySignIn()) return new Promise(() => {})   // the page is reloading
      reachable(false)
    }

    if (original?.__public) return Promise.reject(error)

    if (isPasswordChangeRequired(error)) {
      error.passwordChangeRequired = true
      window.dispatchEvent(new Event(PASSWORD_CHANGE_EVENT))
      return Promise.reject(error)
    }

    const isAuthCall = original?.url?.includes('/api/auth/')
    if (error.response?.status !== 401 || original?._retried || isAuthCall) {
      if (error.response?.status === 401 && !isAuthCall) {
        clearSession()
        toLogin()
      }
      return Promise.reject(error)
    }

    original._retried = true
    try {
      const sent = String(original.headers?.Authorization || '').replace(/^Bearer /, '')
      const token = await refreshAccessToken(sent || undefined)
      original.headers.Authorization = `Bearer ${token}`
      return api(original)
    } catch {
      clearSession()
      toLogin()
      return Promise.reject(error)
    }
  }
)

/* POST `body` to `path` and call onEvent(event) for every server-sent event
 * ("data: {...}" lines). fetch, not axios (axios can't stream), so the
 * expired-token refresh is done here. Resolves when the stream ends. */
export async function postEventStream(path, body, onEvent, signal) {
  const send = (token) => fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
    signal,
  })
  const first = localStorage.getItem('token')
  let res = await send(first)
  if (res.status === 401) res = await send(await refreshAccessToken(first || undefined))
  if (!res.ok) {
    let detail = `Request failed (HTTP ${res.status})`
    try { detail = (await res.json()).detail || detail } catch { /* not JSON */ }
    throw new Error(detail)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue        // ": keep-alive" comments and blanks
      try { onEvent(JSON.parse(line.slice(6))) } catch { /* a partial or odd line */ }
    }
  }
}

// Two tabs: the version a form was opened with; the server answers 412 if someone saved in between
export const ifMatch = (version) => (version ? { headers: { 'If-Match': `"${version}"` } } : undefined)

export default api
