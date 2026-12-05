/* Platform SSO — sign in automatically when WorkflowHub already knows the user.
 *
 * ONE exported promise, `ssoReady`. main.jsx awaits it before rendering. By the
 * time the app mounts, either a session exists in localStorage (exactly the
 * shape AuthContext already reads) or it does not and the normal login form
 * appears.
 *
 * WHY IT MUST BE AWAITED: AuthContext seeds its `user` state from localStorage
 * in a useState initialiser, which runs once at mount. Writing the session
 * after that first render leaves the app convinced it is signed out until a
 * manual reload. Awaiting is what makes this invisible.
 *
 * WHERE THE TOKEN COMES FROM, in order:
 *   1. `window.__wfhSsoToken`, published by WorkflowHub's injected
 *      __wfh_sso.js. That script fetches the token itself (whoami / refresh),
 *      so it can arrive AFTER this bundle starts: when the page is running
 *      inside WorkflowHub we wait for it briefly instead of reading it once.
 *   2. `#sso_token=...` in the URL — a fragment, never sent to a server, and
 *      stripped from the address bar at once so a copied URL can't leak it.
 *
 * THE PLATFORM IDENTITY WINS. Inside WorkflowHub the person is whoever the
 * platform says they are, so a platform token is exchanged even when an older
 * HR session is stored. Keeping the stored one ("existing session wins") is
 * what showed the login page: an expired session blocked SSO, its API calls
 * got 401, and the app fell through to /login. To avoid a fresh exchange on
 * every page load, a fingerprint of the token last exchanged is kept; when it
 * matches and a session exists, that session is reused. api.js clears the
 * fingerprint whenever it drops a session, so the next load exchanges again.
 *
 * The token is only ever POSTed to our own backend, which verifies it against
 * the platform's auth service. The browser never asserts an identity.
 */

import { API_BASE } from './config'
import { setRefresh } from '../native'   // 34 E2

// How long to wait for WorkflowHub's script to publish the token.
const HOST_TOKEN_WAIT_MS = 4000
export const SSO_FINGERPRINT_KEY = 'sso_token_fp'

// Why automatic sign-in was refused, when the person can do something about
// it (see exchange). Read by the Login page once ssoReady has resolved.
let ssoNotice = null
export const getSsoNotice = () => ssoNotice

function readFragmentToken() {
  const hash = window.location.hash || ''
  const m = hash.match(/[#&]sso_token=([^&]+)/)
  if (!m) return null

  const token = decodeURIComponent(m[1])
  const cleaned = hash.replace(/[#&]sso_token=[^&]*/, '')
  const url =
    window.location.pathname +
    window.location.search +
    (cleaned && cleaned !== '#' ? cleaned : '')
  try {
    window.history.replaceState(null, '', url)
  } catch {
    /* older browsers: the token stays visible, the exchange still works */
  }
  return token
}

// Running inside WorkflowHub: embedded in its page, or its SSO script is loaded.
function insideWorkflowHub() {
  try {
    if (window.self !== window.top) return true
  } catch {
    return true // cross-origin parent: we are framed
  }
  if (document.querySelector('script[src*="wfh_sso"]')) return true
  return Object.keys(window).some((k) => k.startsWith('__wfh'))
}

async function waitForHostToken() {
  const deadline = Date.now() + HOST_TOKEN_WAIT_MS
  while (Date.now() < deadline) {
    if (window.__wfhSsoToken) return window.__wfhSsoToken
    await new Promise((r) => setTimeout(r, 50))
  }
  return null
}

async function findToken() {
  const fromFragment = readFragmentToken() // always strip it from the URL
  if (window.__wfhSsoToken) return window.__wfhSsoToken
  if (fromFragment) return fromFragment
  return insideWorkflowHub() ? waitForHostToken() : null
}

// Not a security measure (the raw token is never stored): just enough to tell
// "same platform token as the stored session" from "a different one".
function fingerprint(token) {
  let h = 0x811c9dc5
  for (let i = 0; i < token.length; i++) {
    h ^= token.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return (h >>> 0).toString(16) + ':' + token.length
}

async function exchange(token) {
  const res = await fetch(`${API_BASE}/api/auth/platform-session`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token }),
  })
  if (!res.ok) {
    // 401 (bad/expired token), 403 (no access / disabled) and 409 (no email on
    // the platform account) all mean we cannot sign this person in silently.
    console.warn('[SSO] handshake refused:', res.status)
    // 403 is the one refusal the person should hear about: the platform knows
    // them but this portal does not let them in. The login page shows why.
    if (res.status === 403) {
      const d = await res.json().catch(() => ({}))
      ssoNotice = d.detail || 'Your platform account does not have access to the HR portal.'
    }
    return false
  }

  // Exactly the keys AuthContext.login writes, so the two paths are
  // indistinguishable to the rest of the app.
  const d = await res.json()
  localStorage.setItem('token', d.access_token)
  setRefresh(d.refresh_token)
  localStorage.setItem(
    'user',
    JSON.stringify({ id: d.employee_id, role: d.role, name: d.name })
  )
  localStorage.setItem(SSO_FINGERPRINT_KEY, fingerprint(token))
  console.log('[SSO] signed in as', d.name)
  return true
}

async function run() {
  const token = await findToken()
  if (!token) return false

  // Same platform token as the stored session: reuse it, no new handshake.
  if (localStorage.getItem('token') && localStorage.getItem(SSO_FINGERPRINT_KEY) === fingerprint(token)) {
    return true
  }

  try {
    // A refusal leaves any stored session untouched.
    return await exchange(token)
  } catch (e) {
    // Network failure. Never block boot on it — the login form is the fallback.
    console.warn('[SSO] handshake failed:', e && e.message)
    return false
  }
}

export const ssoReady = run()
