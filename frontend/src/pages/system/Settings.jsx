import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Archive, BellRing, Bot, Mail, MessageCircle, ScanFace, ShieldCheck } from 'lucide-react'
import AiServerCard from './AiServerCard'
import FaceServersCard from './FaceServersCard'
import MessagingCard from './MessagingCard'
import { AlertsCard, BackupsCard, EmailCard, ScannerCard } from './ServerCards'
import { jumpTo } from './SettingsParts'
import LmsCard, { LMS_ICON } from './LmsCard'

/* 57 (E): Central Settings, set once for the whole install by the root. Each card loads and saves on its own, so a
 * slow AI or face server never holds the others. Keys and passwords are never sent back. HR sees the state only. */
export const SETTINGS_CARDS = [
  ['ai', 'AI Server', Bot], ['face', 'Face Models', ScanFace], ['messaging', 'WhatsApp & SMS', MessageCircle], ['email', 'Email (SMTP)', Mail],
  ['alerts', 'Alerts to IT', BellRing], ['scanner', 'Virus Scan', ShieldCheck], ['backup', 'Backups', Archive],
  ['lms', 'Outside LMS', LMS_ICON],                                                                    // §75
]

export default function Settings() {
  const [params] = useSearchParams()
  const card = params.get('card')
  const page = useRef(null)
  // an Overview issue opens its card, kept in view while the cards above it load, until the root scrolls or clicks
  useEffect(() => {
    if (!card) return undefined
    jumpTo(card)
    const follow = new ResizeObserver(() => jumpTo(card, false))
    if (page.current) follow.observe(page.current)
    const acts = ['wheel', 'touchstart', 'keydown', 'mousedown']
    const stop = () => { follow.disconnect(); clearTimeout(timer); acts.forEach((a) => window.removeEventListener(a, stop)) }
    const timer = setTimeout(stop, 6000)
    acts.forEach((a) => window.addEventListener(a, stop, { passive: true }))
    return stop
  }, [card])
  return (
    <section ref={page} className="space-y-4" data-testid="sys-settings">
      <div>
        <h1 className="page-title">Settings</h1>
        <p className="page-subtitle">Servers and keys for every company, set once here. Keys and passwords are never shown again; each company's HR sees only whether they work.</p>
      </div>
      <nav aria-label="Settings sections" className="-mx-1 overflow-x-auto scroll-thin">
        <ul className="flex gap-1.5 px-1 pb-1">
          {SETTINGS_CARDS.map(([k, label, Icon]) => (
            <li key={k} className="shrink-0">
              <button type="button" onClick={() => jumpTo(k)} data-testid={`set-jump-${k}`}
                className="chip min-h-11 bg-white px-3 text-sm text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:min-h-9">
                <Icon size={14} aria-hidden="true" /> {label}</button>
            </li>
          ))}
        </ul>
      </nav>
      <AiServerCard />
      <FaceServersCard />
      <MessagingCard />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <EmailCard />
        <div className="grid gap-4">
          <AlertsCard />
          <ScannerCard />
        </div>
      </div>
      <LmsCard />
      <BackupsCard />
    </section>
  )
}
