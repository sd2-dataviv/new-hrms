// A bar at the top while the device is offline, so people know before they press
// Save. (The punch page keeps its own offline queue and says so itself.)
// Also when online but the server gives no answer, so pages don't just look empty.
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { CloudOff, WifiOff } from 'lucide-react'
import { UNREACHABLE_EVENT } from '../services/api'

// Pages that handle being offline themselves (their own queue and message)
const OWN = ['/punch']

export default function OfflineBanner() {
  const { pathname } = useLocation()
  const [offline, setOffline] = useState(() => typeof navigator !== 'undefined' && navigator.onLine === false)
  const [unreachable, setUnreachable] = useState(false)
  useEffect(() => {
    const on = () => setOffline(false)
    const off = () => setOffline(true)
    const server = (e) => setUnreachable(!!e.detail)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    window.addEventListener(UNREACHABLE_EVENT, server)
    return () => {
      window.removeEventListener('online', on)
      window.removeEventListener('offline', off)
      window.removeEventListener(UNREACHABLE_EVENT, server)
    }
  }, [])
  if ((!offline && !unreachable) || OWN.some((p) => pathname.startsWith(p))) return null
  const bar = 'sticky top-0 z-30 flex items-center gap-2 bg-amber-100 text-amber-900 border-b border-amber-200 px-4 py-2 text-sm'
  if (offline) {
    return (
      <div role="status" data-testid="app-offline-banner" className={bar}>
        <WifiOff size={16} className="shrink-0" aria-hidden="true" />
        <span>You're offline. You can look around, but changes can't be saved until the connection is back.</span>
      </div>
    )
  }
  return (
    <div role="status" data-testid="app-unreachable-banner" className={bar}>
      <CloudOff size={16} className="shrink-0" aria-hidden="true" />
      <span className="flex-1">Can't reach the server right now, so some figures may be missing or out of date.</span>
      <button type="button" onClick={() => window.location.reload()}
        className="shrink-0 rounded-md border border-amber-300 bg-white/70 px-2.5 py-1 text-xs font-medium hover:bg-white">
        Reload
      </button>
    </div>
  )
}
