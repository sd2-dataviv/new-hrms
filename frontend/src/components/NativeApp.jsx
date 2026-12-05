import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Fingerprint, LogOut } from 'lucide-react'
import toast from 'react-hot-toast'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { installBackButton, installLinks, isNative, listen, lockOn, unlock } from '../native'

// 34 E2: back to the app after this long in the background asks for the fingerprint again
const LOCK_AFTER_MS = 5 * 60 * 1000

/* Inside the phone app only: the back button, hrms:// links, file errors and the fingerprint / face lock */
export default function NativeApp() {
  const native = isNative()
  const navigate = useNavigate()
  const { user, logout } = useAuth()
  const { t } = useI18n()
  const [locked, setLocked] = useState(() => native && lockOn() && !!localStorage.getItem('token'))
  const [busy, setBusy] = useState(false)
  const pausedAt = useRef(0)

  useEffect(() => {
    if (!native) return undefined
    const offs = [
      installBackButton(navigate),
      installLinks(navigate),
      listen('App', 'pause', () => { pausedAt.current = Date.now() }),
      listen('App', 'resume', () => {
        if (lockOn() && localStorage.getItem('token') && pausedAt.current && Date.now() - pausedAt.current > LOCK_AFTER_MS) setLocked(true)
      }),
    ]
    const onError = () => toast.error(t('app.native.file_error'))
    window.addEventListener('hrms:native-error', onError)
    return () => { offs.forEach((off) => off()); window.removeEventListener('hrms:native-error', onError) }
  }, [native, navigate, t])

  const tryUnlock = useCallback(async () => {
    setBusy(true)
    try {
      await unlock({ reason: t('app.lock.reason'), title: t('app.lock.title'), cancel: t('common.cancel') })
      setLocked(false)
    } catch { /* cancelled or not recognised: stay locked */ }
    setBusy(false)
  }, [t])

  // Ask at once when the lock shows
  useEffect(() => { if (locked) tryUnlock() }, [locked, tryUnlock])

  if (!locked || !user) return null
  return (
    <div className="fixed inset-0 z-[100] flex flex-col items-center justify-center gap-5 bg-slate-900 p-6 text-center text-white"
      role="dialog" aria-modal="true" aria-labelledby="app-lock-title" data-testid="app-lock">
      <Fingerprint size={56} className="text-brand-300" aria-hidden="true" />
      <h1 id="app-lock-title" className="text-xl font-semibold">{t('app.lock.title')}</h1>
      <button type="button" className="btn-primary min-h-11 px-6" disabled={busy} onClick={tryUnlock} data-testid="app-lock-unlock">
        {t('app.lock.unlock')}
      </button>
      <button type="button" className="flex min-h-11 items-center gap-1.5 text-sm text-slate-300 underline"
        onClick={() => { setLocked(false); logout() }} data-testid="app-lock-signout">
        <LogOut size={15} aria-hidden="true" /> {t('app.lock.signout')}
      </button>
    </div>
  )
}
