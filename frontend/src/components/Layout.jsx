import { useEffect, useState } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import ErrorBoundary from './ErrorBoundary'
import LoadingSpinner from './LoadingSpinner'
import OfflineBanner from './OfflineBanner'
import { Menu, LogOut } from 'lucide-react'
import Sidebar, { navGroups, initials } from './Sidebar'
import NotificationBell from './NotificationBell'
import LivePunchAlerts, { LivePunchToggle } from './LivePunchAlerts'   // 2026-11-24
import CommandPalette from './CommandPalette'
import MobileTabBar from './MobileTabBar'
import InstallAppButton from './InstallAppButton'
import { useAuth } from '../context/AuthContext'
import { roleLabel } from '../services/roles'
import ScopeBadge from './ScopeBadge'
import ChangePasswordModal from './ChangePasswordModal'
import { BrandMark } from './Sidebar'
import ConsentGate from './ConsentGate'         // Phase 17 C: the privacy notice, once HR publishes one
import MfaSetupBanner from './MfaSetupBanner'   // Phase 17 A: HR still to set up MFA (grace period)
import PlanBanner from './PlanBanner'         // 34 D: the cloud account's billing state
import VerifyEmailBanner from './VerifyContact'  // roadmap 18 D: "please confirm your email" after such a sign-in
import { LanguagePicker, useI18n } from '../i18n'
import { syncPush } from '../services/push'   // 34 E1
import { FieldTracker } from './fieldCommon'  // 34 I1: location while on duty, app open, agreed
import { isNative } from '../native'   // 34 E2
import RoleForPage from './RoleForPage'   // 28 K
import UserPhoto from './UserPhoto'

const titleFor = (pathname) => {
  if (pathname === '/employees/import') return 'Bulk Import'
  if (pathname === '/my-exit') return 'Leaving the company'     // Phase 13: not in the menu
  if (pathname.startsWith('/employees/')) return 'Employee Profile'
  if (pathname.startsWith('/tax/')) return 'Income Tax'          // Phase 14 E: HR's pages, not "My tax"
  if (pathname.startsWith('/help/')) return 'Help'               // Phase 14 B: an article or a ticket
  if (pathname.startsWith('/privacy/admin')) return 'Privacy (HR)'   // Phase 17 C
  if (pathname === '/surveys/admin' || pathname.startsWith('/surveys/admin/')) return 'Survey Admin'   // Phase 16 A
  if (pathname === '/my-assets') return 'My Assets'               // Phase 14 C
  if (pathname === '/my-documents') return 'My Documents'         // Phase 14 D
  if (pathname === '/documents/check') return 'Check Documents'   // HR (not "Documents", the letters page)
  if (pathname.startsWith('/policies/')) return 'HR Policies'     // one policy to read
  if (pathname === '/asset-register' || pathname.startsWith('/asset-register/')) return 'Assets'   // the register and one asset
  for (const g of navGroups) {
    const hit = g.items.find((i) => pathname === i.to || pathname.startsWith(`${i.to}/`))
    if (hit) return hit.label
  }
  return ''
}

// The translation key of the page's name: a special page's own, else its menu item's (not the first path part:
// /tax/admin is "Income Tax", not "My Tax")
const keyFor = (pathname) => {
  if (pathname === '/employees/import') return 'nav.employees/import'
  if (pathname === '/my-exit') return 'nav.my-exit'
  if (pathname.startsWith('/employees/')) return 'nav.employee-profile'
  if (pathname.startsWith('/tax/')) return 'nav.tax/admin'
  if (pathname.startsWith('/surveys/admin')) return 'nav.surveys/admin'
  if (pathname.startsWith('/privacy/admin')) return 'nav.privacy/admin'
  if (pathname === '/documents/check') return 'nav.documents/check'
  if (pathname.startsWith('/policies/')) return 'nav.hr-policies'
  for (const g of navGroups) {
    const hit = g.items.find((i) => pathname === i.to || pathname.startsWith(`${i.to}/`))
    if (hit) return `nav.${hit.key || hit.to.slice(1)}`
  }
  return `nav.${pathname.split('/')[1] || 'dashboard'}`
}

export default function Layout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const { pathname } = useLocation()
  const { user, logout, passwordChanged } = useAuth()
  const { t } = useI18n()
  const page = titleFor(pathname)
  const key = keyFor(pathname)
  // Phase 7 C: the page's name in their language
  const title = pathname === '/install-app' ? t(isNative() ? 'app.native.title' : 'app.install.title') : pathname === '/field' ? t('field.title') : page && t(key) !== key ? t(key) : page

  // Close the mobile drawer on navigation, and lock body scroll while it is open.
  useEffect(() => setSidebarOpen(false), [pathname])
  useEffect(() => {
    document.body.style.overflow = sidebarOpen ? 'hidden' : ''
    return () => { document.body.style.overflow = '' }
  }, [sidebarOpen])

  useEffect(() => {
    document.title = title ? `${title} · HR Manager` : 'HR Manager'
  }, [title])

  // 34 E1: keep this device's phone notifications known to the server
  useEffect(() => { if (user?.id) syncPush() }, [user?.id])

  // Phase 13: a fresh sign-in does not yet know whether it is a former employee's (alumni)
  // read-only one: wait for /me rather than fire page calls the server would refuse.
  // (no waiting: a session saved before alumni existed shows the normal app and moves to /alumni
  // as soon as /me says so; a fresh sign-in already knows, from the login answer)

  // Phase 8 A: signed in with a temporary password (bulk import). Nothing else is
  // rendered, so no page calls an API the server refuses until the password is set.
  if (user?.must_change_password) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-6 bg-slate-50 p-4" data-testid="force-password-change">
        <div className="inline-flex rounded-xl bg-ink-950 px-4 py-3"><BrandMark /></div>
        <ChangePasswordModal forced onDone={passwordChanged} />
        <button type="button" onClick={logout} className="inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-800">
          <LogOut size={14} className="rtl:rotate-180" /> Sign out
        </button>
      </div>
    )
  }

  // Phase 13: a former employee (alumni) reaches only their payslips, letters and F&F. One page,
  // no menu, no tab bar, no search / inbox / scope calls (they would all answer 403).
  if (user?.alumni) {
    if (pathname !== '/alumni') return <Navigate to="/alumni" replace />
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col" data-testid="alumni-shell">
        <header className="sticky top-0 z-20 h-16 bg-white/80 backdrop-blur border-b border-slate-200 flex items-center gap-2 sm:gap-3 px-4 sm:px-6 shrink-0">
          <div className="hidden sm:inline-flex rounded-lg bg-ink-950 px-2.5 py-1.5"><BrandMark /></div>
          <p className="sm:hidden text-sm font-medium text-slate-900 truncate min-w-0">{t('nav.alumni')}</p>
          <div className="flex-1" />
          <LanguagePicker compact />
          <NotificationBell />
          <button type="button" onClick={logout} data-testid="alumni-sign-out" aria-label={t('nav.sign_out')}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 min-h-11 text-sm text-slate-600 hover:text-slate-900 hover:bg-slate-100">
            <LogOut size={16} className="rtl:rotate-180" aria-hidden="true" /> <span className="hidden sm:inline">{t('nav.sign_out')}</span>
          </button>
        </header>
        <OfflineBanner />
        <main className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto w-full max-w-3xl">
            <ErrorBoundary key={pathname}><ConsentGate><Outlet /></ConsentGate></ErrorBoundary>
          </div>
        </main>
      </div>
    )
  }
  if (pathname === '/alumni') return <Navigate to="/dashboard" replace />

  return (
    <div className="flex min-h-screen bg-slate-50">
      <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/50 backdrop-blur-[2px] lg:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-16 bg-white/80 backdrop-blur border-b border-slate-200 flex items-center gap-1.5 sm:gap-3 px-3 sm:px-6 lg:px-8 shrink-0">
          <button
            onClick={() => setSidebarOpen(true)}
            className="lg:hidden -ms-1 p-2 min-h-11 min-w-11 inline-flex items-center justify-center rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100"
            aria-label={t('nav.open')}
          >
            <Menu size={20} />
          </button>

          <p className="text-sm font-medium text-slate-900 truncate">{title}</p>

          <div className="flex-1" />

          {/* Phase 10 B: Ctrl K search over pages, people and places */}
          <CommandPalette />
          <ScopeBadge />
          <LanguagePicker compact tiny />
          <InstallAppButton />
          <LivePunchToggle />
          <LivePunchAlerts />
          <NotificationBell />
          <div className="hidden sm:flex items-center gap-3 ps-3 ms-1 border-s border-slate-200">
            <div className="text-end leading-tight">
              <p className="text-sm font-medium text-slate-900">{user?.name}</p>
              <p className="text-xs text-slate-500">{roleLabel(user?.role)}</p>
            </div>
            <UserPhoto user={user} className="h-9 w-9 rounded-full bg-brand-600 text-white flex items-center justify-center text-xs font-semibold">
              {initials(user?.name)}
            </UserPhoto>
          </div>
        </header>

        <OfflineBanner />
        <main className="flex-1 p-4 sm:p-6 lg:p-8 pb-[calc(6rem+env(safe-area-inset-bottom))] sm:pb-[calc(6rem+env(safe-area-inset-bottom))] lg:pb-8">
          <div className="mx-auto w-full max-w-7xl">
            <MfaSetupBanner />
            <PlanBanner />
            <VerifyEmailBanner />
            <ErrorBoundary key={pathname}><ConsentGate><RoleForPage><Outlet /></RoleForPage></ConsentGate></ErrorBoundary>
          </div>
        </main>
      </div>
      <MobileTabBar onMore={() => setSidebarOpen(true)} />
      <FieldTracker />
    </div>
  )
}
