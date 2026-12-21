import { createContext, useContext, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import api, { PASSWORD_CHANGE_EVENT, isPasswordChangeRequired } from '../services/api'
import { SSO_FINGERPRINT_KEY } from '../services/platformSso'
import { translate } from '../i18n'
import { forgetDevice } from '../services/push'          // 34 E1
import { clearSavedCopies } from '../services/savedCopy'
import { clearRefresh, getRefresh, setRefresh } from '../native'   // 34 E2

// Phase 17 A: "remember this device for 30 days". The server signs a device token after
// a two-step sign-in; the browser keeps one per sign-in id and sends it with the next
// password sign-in, which then skips the code. Not cleared on sign-out (that is the point);
// revoked from the Sign-in security page (or by HR), after which the server ignores it.
const DEVICE_KEY = 'mfa_devices'
const readDevices = () => {
  try { return JSON.parse(localStorage.getItem(DEVICE_KEY) || '{}') || {} } catch { return {} }
}
export const deviceTokenFor = (loginId) => readDevices()[String(loginId || '').trim().toLowerCase()] || null
const saveDeviceToken = (loginId, token) => {
  if (!loginId || !token) return
  try {
    localStorage.setItem(DEVICE_KEY, JSON.stringify({ ...readDevices(), [String(loginId).trim().toLowerCase()]: token }))
  } catch { /* private mode: the code is asked next time */ }
}
const uiLang = () => { try { return localStorage.getItem('lang') || 'en' } catch { return 'en' } }

// Where sign-in returns to: a same-site ?next= path (the AI app consent page), else the dashboard
export function afterSignIn(search = window.location.search) {
  const next = new URLSearchParams(search).get('next') || ''
  return next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login') ? next : '/dashboard'
}

export const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState(() => {
    try {
      const stored = localStorage.getItem('user')
      return stored ? JSON.parse(stored) : null
    } catch {
      return null
    }
  })
  const [permissions, setPermissions] = useState([])
  const [customAs, setCustomAs] = useState(null)       // 28 K: "employee" / "manager" outside a custom role's areas
  // Phase 13: /me answered (or failed) for this session. Until then a fresh sign-in does not
  // know whether it is a former employee's (alumni) read-only one; Layout waits for it.
  const [meChecked, setMeChecked] = useState(false)
  const navigate = useNavigate()

  // Capabilities come from the server, not from inferring them off the role
  // string. Adding a role later needs no change here.
  //
  // The server is also the source of truth for the ROLE: the copy saved at
  // sign-in goes stale when an HR Head promotes someone, which left a newly
  // promoted HR Head looking at the Employee dashboard until they signed out.
  useEffect(() => {
    if (!user) { setMeChecked(false); return setPermissions([]) }
    let cancelled = false
    api.get('/api/auth/me')
      .then(({ data }) => {
        if (cancelled) return
        setPermissions(data.permissions || [])
        setCustomAs(data.custom_as || null)
        // Phase 8 A: a temporary password (bulk import) must be changed first; the
        // employee code is the other way to sign in.
        const mustChange = !!data.must_change_password
        const code = data.employee_code ?? null
        // Phase 13: a former employee (alumni) sees only their payslips, letters and F&F
        const alumni = !!data.alumni
        const lwd = data.last_working_day ?? null
        if (data.role !== user.role || data.name !== user.name
          || mustChange !== !!user.must_change_password || code !== (user.employee_code ?? null)
          || alumni !== user.alumni || lwd !== (user.last_working_day ?? null) || (data.photo ?? null) !== (user.photo ?? null)) {
          const fresh = { ...user, role: data.role, name: data.name, must_change_password: mustChange, employee_code: code,
            alumni, last_working_day: lwd, photo: data.photo ?? null }
          localStorage.setItem('user', JSON.stringify(fresh))
          setUser(fresh)
        }
        setMeChecked(true)
      })
      .catch((err) => {
        if (cancelled) return
        setMeChecked(true)
        setPermissions([])
        // Still on a temporary password: not a reason to sign out (the shell shows the change form)
        if (isPasswordChangeRequired(err)) return markMustChange(true)
        // HR-only portal: a session from before the switch (or for a
        // non-HR account) is refused by the server. Sign out and say why.
        if (err?.response?.status === 403) {
          localStorage.removeItem('token')
          clearRefresh()
          localStorage.removeItem('user')
          localStorage.removeItem(SSO_FINGERPRINT_KEY)
          setUser(null)
          navigate('/login')
          toast.error(err.response.data?.detail || 'You no longer have access to this portal')
        }
      })
    return () => { cancelled = true }
  }, [user])

  // Any API answering "Change your password first" (see services/api.js) puts the
  // signed-in shell into the forced change-password screen.
  useEffect(() => {
    const onRequired = () => markMustChange(true)
    window.addEventListener(PASSWORD_CHANGE_EVENT, onRequired)
    return () => window.removeEventListener(PASSWORD_CHANGE_EVENT, onRequired)
  }, [])

  // 2026-12-08 sweep (L1): signing out in one tab signs out the others.
  useEffect(() => {
    if (!user) return undefined
    const onStorage = (e) => {
      if (e.storageArea !== localStorage) return
      if (e.key !== null && !['token', 'user'].includes(e.key)) return
      if (e.key !== null && e.newValue) return
      setUser(null)
      navigate('/login')
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [user, navigate])

  function markMustChange(value) {
    setUser((u) => {
      if (!u || !!u.must_change_password === value) return u
      const fresh = { ...u, must_change_password: value }
      localStorage.setItem('user', JSON.stringify(fresh))
      return fresh
    })
  }
  // Called after the person set their own password (the tokens are already replaced)
  const passwordChanged = () => markMustChange(false)

  // Roadmap 18 D: the email was verified (or the person chose "Later"): the banner goes
  const clearVerifyEmail = () => setUser((u) => {
    if (!u || !u.verify_email) return u
    const fresh = { ...u, verify_email: false }
    localStorage.setItem('user', JSON.stringify(fresh))
    return fresh
  })

  // a new profile photo (its version) or none: the header and the menu show it at once
  const setPhoto = (photo) => setUser((u) => {
    if (!u) return u
    const fresh = { ...u, photo: photo || null }
    localStorage.setItem('user', JSON.stringify(fresh))
    return fresh
  })

  const can = (permission) => permissions.includes(permission)

  const startSession = ({ access_token, refresh_token, employee_id, role, name, must_change_password, employee_code, alumni,
    verify_email }) => {
    localStorage.setItem('token', access_token)
    setRefresh(refresh_token)
    const userData = { id: employee_id, role, name, must_change_password: !!must_change_password, employee_code: employee_code ?? null,
      alumni: !!alumni,   // Phase 13: known at sign-in, so the app never waits to find out
      verify_email: !!verify_email }   // roadmap 18 D: the email is not verified yet: asked (VerifyEmailBanner), never blocked
    localStorage.setItem('user', JSON.stringify(userData))
    setUser(userData)
    // AI-3: back to where sign-in was asked for (the AI app consent page), same-site paths only
    navigate(afterSignIn())
  }

  // Phase 17 A: a sign-in that needs a second step answers { mfa_required, mfa_token,
  // setup_required } instead of tokens: login() then returns { mfa } for the login page's
  // code step (components/MfaStep.jsx), which calls finishLogin() with the tokens.
  const login = async (email, password) => {
    const device_token = deviceTokenFor(email) || undefined
    const res = await api.post('/api/auth/login', { email, password, device_token })
    if (res.data?.mfa_required) return { mfa: res.data }
    finishLogin(res.data, email)
    return { mfa: null }
  }

  const finishLogin = (data, loginId) => {
    if (data.device_token) saveDeviceToken(loginId, data.device_token)
    startSession(data)
    toast.success(`Welcome back, ${data.name}!`)
    const lang = uiLang()
    if (data.mfa_setup_due) {
      toast(translate(lang, 'login.setupDue', { date: new Date(`${data.mfa_setup_due}T00:00:00`).toLocaleDateString() }),
        { duration: 8000 })
    }
    if (data.recovery_codes_left != null && data.recovery_codes_left <= 3) {
      toast(translate(lang, 'login.codesLow', { n: data.recovery_codes_left }), { duration: 8000 })
    }
  }

  // Self-service from the login page. In HR-only mode the backend files an
  // access request (202, nobody is signed in until an HR Head approves it);
  // otherwise it creates an Employee account and returns a normal session.
  const register = async (details) => {
    const res = await api.post('/api/auth/register', details)
    if (res.data?.status === 'pending') return { pending: true, message: res.data.message }
    startSession(res.data)
    toast.success(`Account created. Welcome, ${res.data.name}!`)
    return { pending: false }
  }

  const logout = async () => {
    // Revoke server-side first — clearing localStorage alone would leave a
    // valid refresh token alive for 14 days.
    const refresh_token = await getRefresh()
    await forgetDevice()          // 34 E1: no more of this person's notifications on this device
    clearSavedCopies()
    if (refresh_token) {
      try {
        await api.post('/api/auth/logout', { refresh_token })
      } catch {
        // Already expired or network down — proceed with the local sign-out
        // regardless; leaving the user stuck signed in would be worse.
      }
    }
    localStorage.removeItem('token')
    await clearRefresh()
    localStorage.removeItem('user')
    localStorage.removeItem(SSO_FINGERPRINT_KEY)
    setUser(null)
    navigate('/login')
    queryClient.clear()           // the next person on this browser sees none of this one's data
    toast.success('Logged out successfully')
  }

  return (
    <AuthContext.Provider value={{ user, permissions, can, customAs, login, finishLogin, startSession, register, logout, passwordChanged, meChecked,
      clearVerifyEmail, setPhoto }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
