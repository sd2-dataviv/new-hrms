import { useEffect, useState } from 'react'
import { API_BASE } from './config'

/* The backend's PORTAL_MODE, read once per page load.
 *
 *   hr_only   — only the HR team signs in; employees and managers are records.
 *   all_roles — HR Head, Manager and Employee each have their own view.
 *
 * Defaults to hr_only until the answer arrives (and if the request fails),
 * because that is the stricter reading: it never offers an employee a sign-in
 * the backend would refuse.
 */
const DEFAULT = { portal_mode: 'hr_only', allow_signup: true, demo_mode: false, loaded: false }
let cached = null
let inflight = null

function load() {
  if (cached) return Promise.resolve(cached)
  inflight =
    inflight ||
    fetch(`${API_BASE}/api/auth/portal-config`)
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}))
      .then((d) => (cached = { ...DEFAULT, ...d, loaded: true }))
  return inflight
}

export function usePortalConfig() {
  const [config, setConfig] = useState(cached || DEFAULT)
  useEffect(() => {
    let alive = true
    load().then((c) => alive && setConfig(c))
    return () => { alive = false }
  }, [])
  return { ...config, hrOnly: config.portal_mode !== 'all_roles' }
}
