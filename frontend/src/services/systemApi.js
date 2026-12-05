import axios from 'axios'
import { API_BASE } from './config'

/* Roadmap 20: the system console's own API client. The root's token is kept apart from the
 * employee session (sessionStorage: it ends with the tab), is 15 minutes long and is renewed while
 * the console is in use (up to 8 hours from the sign-in). A 401 goes back to /system/login. */

const KEY = 'sys_token'
const EXP = 'sys_token_exp'

export const systemToken = () => {
  try { return sessionStorage.getItem(KEY) } catch { return null }
}

export const saveSystemSession = (data) => {
  try {
    sessionStorage.setItem(KEY, data.access_token)
    sessionStorage.setItem(EXP, String(Date.now() + (data.expires_in || 900) * 1000))
    sessionStorage.setItem('sys_name', data.name || '')
  } catch { /* private mode: the session lasts this page only */ }
}

export const clearSystemSession = () => {
  try { [KEY, EXP, 'sys_name'].forEach((k) => sessionStorage.removeItem(k)) } catch { /* nothing kept */ }
}

const sys = axios.create({ baseURL: API_BASE, timeout: 60_000 })

let renewing = null
const renew = () => {
  renewing = renewing || axios.post(`${API_BASE}/api/system/auth/refresh`, null,
    { headers: { Authorization: `Bearer ${systemToken()}` } })
    .then((r) => saveSystemSession(r.data))
    .finally(() => { renewing = null })
  return renewing
}

sys.interceptors.request.use(async (config) => {
  let exp = 0
  try { exp = Number(sessionStorage.getItem(EXP) || 0) } catch { exp = 0 }
  // renew in the last 3 minutes (not for the sign-in calls themselves)
  if (systemToken() && exp && exp - Date.now() < 180_000 && !String(config.url).includes('/system/auth/')) {
    try { await renew() } catch { /* the call below answers 401 and goes to the sign-in */ }
  }
  const token = systemToken()
  if (token && !String(config.url).includes('/system/auth/login') && !String(config.url).includes('/system/auth/verify')
      && !String(config.url).includes('/system/auth/method')) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

sys.interceptors.response.use((r) => r, (error) => {
  const url = String(error.config?.url || '')
  if (error.response?.status === 401 && !url.includes('/system/auth/')) {
    clearSystemSession()
    if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/system/login')) {
      window.location.href = '/system/login'
    }
  }
  return Promise.reject(error)
})

export default sys
