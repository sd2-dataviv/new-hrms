import { useEffect, useRef } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { Briefcase, ClipboardList, FileStack, Users, Settings, UserSearch, CalendarClock, Ticket, ListChecks } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { MessagesSquare, Megaphone, Gift, BarChart3 } from 'lucide-react'
import { Flag } from 'lucide-react'
import NeedsHrBadge from './NeedsHrBadge'
import ShortlistBadge from './ShortlistBadge'
import ProposalsBadge from './ProposalsBadge'
import { isFillPage } from '../../components/Layout'

/* Roadmap 29: the Hiring area. Each tab is a nested route under /hiring (App.jsx).
 * To add a tab: append { to, label, icon, roles, order, also?, Badge? } here and its <Route> under /hiring in App.jsx.
 * order sorts the bar (settings is 100); also lists other path segments that light the tab. */
export const TABS = [
  { to: 'vacancies', label: 'Vacancies', icon: Briefcase, roles: ['admin', 'manager'], order: 10, also: ['applicants', 'applications'] },
  { to: 'shortlist', label: 'To Shortlist', icon: ListChecks, roles: ['admin', 'manager'], order: 15, Badge: ShortlistBadge },
  { to: 'requisitions', label: 'Requisitions', icon: ClipboardList, roles: ['admin', 'manager'], order: 20 },
  { to: 'conversations', label: 'Conversations', icon: MessagesSquare, roles: ['admin'], order: 50, Badge: NeedsHrBadge },
  { to: 'channels', label: 'Channels', icon: Megaphone, roles: ['admin'], order: 60 },
  { to: 'campaigns', label: 'Campaigns', icon: Flag, roles: ['admin'], order: 62 },
  { to: 'referrals', label: 'Referrals', icon: Gift, roles: ['admin'], order: 65 },
  { to: 'reports', label: 'Reports', icon: BarChart3, roles: ['admin'], order: 70 },
  { to: 'interviews', label: 'Interviews', icon: CalendarClock, roles: ['admin', 'manager'], order: 30 },
  { to: 'drives', label: 'Walk-in Drives', icon: Ticket, roles: ['admin'], order: 40 },
  { to: 'templates', label: 'Templates', icon: FileStack, roles: ['admin', 'manager'], order: 80, Badge: ProposalsBadge },
  { to: 'pool', label: 'Talent Pool', icon: UserSearch, roles: ['admin'], order: 85 },
  { to: 'settings', label: 'Settings', icon: Settings, roles: ['admin'], order: 100 },
]

export default function HiringLayout() {
  const { user } = useAuth()
  const { pathname } = useLocation()
  const seg = pathname.replace(/^\/hiring\/?/, '').split('/')[0]
  const tabs = TABS.filter((t) => !t.roles || t.roles.includes(user?.role)).sort((a, b) => (a.order ?? 50) - (b.order ?? 50))
  const litRef = useRef(null)
  // §78: the lit tab scrolled into the row (the tabs are wider than a laptop screen)
  useEffect(() => { litRef.current?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' }) }, [seg])
  return (
    <div className={`space-y-4 ${isFillPage(pathname) ? 'flex-1 min-h-0 flex flex-col' : ''}`} data-testid="hiring-area">
      <div>
        <h1 className="page-title flex items-center gap-2"><Users size={22} className="text-brand-600" aria-hidden="true" /> Hiring</h1>
        <p className="page-subtitle">Vacancies, applicants and the pipeline up to selection.</p>
      </div>
      <nav aria-label="Hiring sections" className="border-b border-slate-200 -mx-1 overflow-x-auto scroll-thin">
        <ul className="flex gap-1 px-1 min-w-max">
          {tabs.map((t) => {
            const Icon = t.icon
            const lit = seg === t.to || (t.also || []).includes(seg)
            return (
              <li key={t.to}>
                <Link ref={lit ? litRef : undefined} to={`/hiring/${t.to}`} data-testid={`hiring-tab-${t.to}`} aria-current={lit ? 'page' : undefined}
                  className={`inline-flex items-center gap-1.5 px-3 min-h-11 text-sm font-medium border-b-2 -mb-px transition
                    ${lit ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800 hover:border-slate-300'}`}>
                  {Icon && <Icon size={15} aria-hidden="true" />} {t.label}{t.Badge && <t.Badge />}
                </Link>
              </li>
            )
          })}
        </ul>
      </nav>
      <Outlet />
    </div>
  )
}
