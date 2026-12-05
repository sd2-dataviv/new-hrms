import { NavLink } from 'react-router-dom'
import { LayoutDashboard, Fingerprint, Clock, CalendarDays, Menu } from 'lucide-react'
import { useI18n } from '../i18n'

const TABS = [
  { to: '/dashboard',  icon: LayoutDashboard, label: 'nav.tab.home' },
  { to: '/punch',      icon: Fingerprint,     label: 'nav.punch' },
  { to: '/attendance', icon: Clock,           label: 'nav.attendance' },
  { to: '/leaves',     icon: CalendarDays,    label: 'nav.leaves' },
]

/* Bottom tabs on phones (the installed app): the everyday pages one thumb away.
 * "More" opens the full menu. Hidden from lg up, where the sidebar is always shown. */
export default function MobileTabBar({ onMore }) {
  const { t } = useI18n()
  return (
    <nav aria-label={t('nav.quick')} data-testid="mobile-tabbar"
      className="lg:hidden fixed bottom-0 inset-x-0 z-20 bg-white/95 backdrop-blur border-t border-slate-200 pb-[env(safe-area-inset-bottom)]">
      <div className="grid grid-cols-5">
        {TABS.map(({ to, icon: Icon, label }) => (
          <NavLink key={to} to={to}
            className={({ isActive }) => `flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${
              isActive ? 'text-brand-700' : 'text-slate-500'}`}>
            <Icon size={20} />
            {t(label)}
          </NavLink>
        ))}
        <button type="button" onClick={onMore} className="flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium text-slate-500">
          <Menu size={20} />
          {t('nav.tab.more')}
        </button>
      </div>
    </nav>
  )
}
