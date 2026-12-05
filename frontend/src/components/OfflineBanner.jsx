// A bar at the top while the device is offline, so people know before they press
// Save. (The punch page keeps its own offline queue and says so itself.)
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { WifiOff } from 'lucide-react'

// Pages that handle being offline themselves (their own queue and message)
const OWN = ['/punch']

export default function OfflineBanner() {
  const { pathname } = useLocation()
  const [offline, setOffline] = useState(() => typeof navigator !== 'undefined' && navigator.onLine === false)
  useEffect(() => {
    const on = () => setOffline(false)
    const off = () => setOffline(true)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])
  if (!offline || OWN.some((p) => pathname.startsWith(p))) return null
  return (
    <div role="status" data-testid="app-offline-banner"
      className="sticky top-0 z-30 flex items-center gap-2 bg-amber-100 text-amber-900 border-b border-amber-200 px-4 py-2 text-sm">
      <WifiOff size={16} className="shrink-0" aria-hidden="true" />
      <span>You're offline. You can look around, but changes can't be saved until the connection is back.</span>
    </div>
  )
}
