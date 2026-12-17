import { useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, NavLink } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  LayoutDashboard,
  GraduationCap,
  Users,
  Clock,
  Wallet,
  FileText,
  BarChart3,
  FileSpreadsheet,
  Sparkles,
  Bot,
  LogOut,
  KeyRound,
  ShieldCheck,
  TrendingDown,
  CalendarDays,
  BookOpen,
  Star,
  ScanFace,
  CalendarClock,
  Fingerprint,
  ClipboardCheck,
  Building2,
  Network,
  X,
  Scale,
  Cctv,
  MessageCircle,
  Factory,
  Gauge,
  Plug,
  Inbox,
  Workflow,
  Route as RouteIcon,
  UserPlus,
  BadgeCheck,
  DoorOpen,
  Receipt, Calculator, Landmark, LifeBuoy, Headset, Package, Boxes, FolderLock, FileCheck2, UserCog, Contact, GitFork, UserCheck, Target, MessageSquare, Handshake, Award, Briefcase, Layers, TrendingUp, ClipboardList, ListChecks, Newspaper, Trophy, Table2, HeartPulse, FileSignature, UserSearch, DoorClosed, ShieldHalf, UsersRound, MapPinned, CreditCard, HardHat, Gavel
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import api from '../services/api'
import { roleLabel } from '../services/roles'
import ChangePasswordModal from './ChangePasswordModal'
import { usePlan, hiddenByPlan } from '../services/plan'   // 34 D
import UserPhoto from './UserPhoto'

// Grouped so the menu reads as a product, not a list. Items the user lacks the
// permission for are hidden, and a group with nothing left disappears too.
export const navGroups = [
  {
    label: 'Overview',
    items: [
      { to: '/inbox',     icon: Inbox,           label: 'Inbox', badge: 'inbox' },     // Phase 10 B: everyone
      { to: '/dashboard', icon: LayoutDashboard, label: 'Dashboard' },
      { to: '/feed', icon: Newspaper, label: 'Feed' },   // Phase 16 B: everyone
      { to: '/factory', area: 'attendance',   icon: Gauge,           label: 'Factory Dashboard', permission: 'team.timesheet.approve' },
      { to: '/llm-query', area: 'reports', icon: Sparkles,        label: 'AI Assistant', permission: 'ai.query' },
    ],
  },
  {
    label: 'People',
    items: [
      { to: '/employees', area: 'employees', icon: Users,  label: 'Employees',           permission: 'employee.read.all' },
      { to: '/hiring', area: 'hiring',    icon: UserSearch, label: 'Hiring',          permission: 'team.timesheet.approve' },   // Roadmap 29: HR and managers
      { to: '/manpower', area: 'joining',  icon: UsersRound, label: 'Manpower Plan',   permission: 'employee.write' },   // 34 B: HR
      { to: '/jobs',      icon: Briefcase, label: 'Jobs & Referrals' },                                // Roadmap 29 F: everyone
      { to: '/joiners', area: 'joining',   icon: UserPlus, label: 'Joiners',           permission: 'employee.write' },   // Phase 11 B: HR only
      { to: '/face-attendance', area: 'attendance', icon: ScanFace, label: 'Face Attendance', permission: 'employee.write' },
      { to: '/reviews', area: 'performance',   icon: Star,   label: 'AI Review Write-up', permission: 'review.generate' },
      { to: '/my-profile', icon: UserCog, label: 'My Profile' },          // Phase 14 F: everyone
      { to: '/security',   icon: ShieldCheck, label: 'Sign-in Security' }, // Phase 17 A: everyone (MFA, sessions)
      { to: '/privacy',    icon: ShieldCheck, label: 'Privacy' },          // Phase 17 C: everyone (consent, my data)
      { to: '/directory', icon: Contact, label: 'Directory' },            // everyone (phone only if the person allows)
      { to: '/org-chart', icon: GitFork, label: 'Org Chart' },            // everyone
      { to: '/profile-changes', area: 'employees', icon: UserCheck, label: 'Profile Changes', permission: 'employee.write' },   // HR
      { to: '/job-changes', area: 'joining',   icon: Briefcase,  label: 'Job Changes',   permission: 'team.timesheet.approve' },   // Phase 15 D: HR and managers
      { to: '/pay-grades', area: 'payroll',    icon: Layers,     label: 'Pay Grades',    permission: 'payroll.compute' },          // pay HR
      { to: '/salary-structures', area: 'payroll', icon: Calculator, label: 'Salary Structures', permission: 'payroll.compute' },   // pay HR
      { to: '/pay-revisions', area: 'payroll', icon: TrendingUp, label: 'Pay Revisions', permission: 'team.timesheet.approve' },   // HR and managers
      { to: '/salary-benchmarks', area: 'payroll', icon: BarChart3, label: 'Salary Benchmarks', permission: 'payroll.compute' },   // pay HR
      { to: '/performance', icon: Award,         label: 'Performance' },  // Phase 15 B: everyone (my reviews); managers their team; HR cycles
      { to: '/okrs',        icon: Target,        label: 'OKRs' },        // Phase 15 C: everyone
      { to: '/feedback',    icon: MessageSquare, label: 'Feedback' },    // everyone
      { to: '/one-on-ones', icon: Handshake,     label: '1:1s' },        // everyone (managers book them)
      { to: '/my-interviews', icon: CalendarClock, label: 'My Interviews' }, // 29 E: everyone (interviewers)
      { to: '/awards',      icon: Trophy,        label: 'Awards' },      // Phase 16 B: everyone (managers nominate, HR manages)
      { to: '/surveys',       icon: ClipboardList, label: 'Surveys' },                                    // Phase 16 A: everyone
      { to: '/surveys/admin', area: 'learning', icon: ListChecks,    label: 'Survey Admin', permission: 'employee.write' },   // HR
      { to: '/learning/admin', area: 'learning', icon: BookOpen,     label: 'Learning Admin', permission: 'employee.write' },   // 34 J: HR
      { to: '/learning',      icon: GraduationCap, label: 'Learning' },                                   // 34 J: everyone
      { to: '/access-review', area: 'security', icon: ShieldCheck, label: 'Access Review', permission: 'team.read' },     // 34 K: managers and HR
    ],
  },
  {
    label: 'Workforce',
    items: [
      { to: '/punch',       icon: Fingerprint,  label: 'Punch' },
      { to: '/attendance',  icon: Clock,        label: 'Attendance' },
      { to: '/shifts', area: 'attendance',      icon: CalendarClock, label: 'Shifts',     permission: 'shift.manage' },
      { to: '/timesheets', area: 'attendance',  icon: ClipboardCheck, label: 'Timesheets', permission: 'team.timesheet.approve' },
      { to: '/workflow', area: 'organisation',    icon: Workflow,      label: 'Workflow',   permission: 'team.timesheet.approve' },   // Phase 10 C
      { to: '/journeys',    icon: RouteIcon,     label: 'Journeys' },   // Phase 11 A: everyone (their own tasks)
      { to: '/probation', area: 'joining',   icon: BadgeCheck,    label: 'Probation',  permission: 'team.timesheet.approve' },   // Phase 12: HR and managers
      { to: '/interns', area: 'joining',     icon: GraduationCap, label: 'Interns',    permission: 'team.timesheet.approve' },   // internships and apprenticeships
      { to: '/exits', area: 'joining',       icon: DoorOpen,      label: 'Exits',      permission: 'team.timesheet.approve' },   // Phase 13: HR and managers
      { to: '/my-exit', key: 'exits',        icon: DoorOpen,      label: 'Exits',      without: 'team.timesheet.approve' },   // round 3: everyone else, their own resignation
      { to: '/employment-relations', area: 'relations', icon: Gavel, label: 'Employment Relations', permission: 'team.timesheet.approve' },   // 43 B: HR and managers
      { to: '/organisation', area: 'organisation', icon: Network,     label: 'Organisation', permission: 'shift.manage' },
      { to: '/devices', area: 'attendance',     icon: Cctv,          label: 'Devices',    permission: 'shift.manage' },
      { to: '/messaging', area: 'organisation',   icon: MessageCircle, label: 'Messaging',  permission: 'shift.manage' },
      { to: '/integrations', area: 'organisation', icon: Plug,         label: 'Integrations', permission: 'shift.manage' },
      { to: '/sso-settings', area: 'organisation', icon: KeyRound,     label: 'Single Sign-on', permission: 'shift.manage' },   // Phase 17 B: HR
      { to: '/settings/roles', icon: UserCog, label: 'Roles and Access', permission: 'hr.full' },   // 28 K: full HR
      { to: '/security/controls', area: 'security', icon: ShieldCheck, label: 'Security Controls', permission: 'audit.read' },   // 35 B: full Group HR and auditors
      { to: '/privacy/admin', area: 'privacy', icon: ShieldCheck,  label: 'Privacy (HR)', permission: 'audit.read' },     // Phase 17 C: every HR sub-role; changes: full HR
      { to: '/agencies', area: 'payroll',    icon: Building2,     label: 'Agencies',   permission: 'shift.manage' },
      { to: '/compliance', area: 'compliance',  icon: Scale,         label: 'Compliance', permission: 'team.timesheet.approve' },
      { to: '/contract-labour', area: 'compliance', icon: HardHat,  label: 'Contract Labour', permission: 'shift.manage' },   // 36 A-B: HR
      { to: '/shop-floor', area: 'attendance',  icon: Factory,       label: 'Shop Floor', permission: 'team.timesheet.approve' },
      { to: '/leaves',      icon: CalendarDays, label: 'Leaves' },
      { to: '/payroll',     icon: Wallet,       label: 'Payroll' },
      { to: '/expenses',    icon: Receipt,      label: 'Expenses' },     // Phase 14 A: everyone (claims, travel)
      { to: '/my-assets',   icon: Package,      label: 'My Assets' },    // Phase 14 C: everyone (what they hold)
      { to: '/gate',        icon: DoorClosed,   label: 'Gate Pass' },    // Roadmap 33: everyone (passes, visitors, material)
      { to: '/gate/desk', area: 'gate_assets',   icon: ShieldHalf,   label: 'Gate Desk', permission: 'gate.desk' },   // the guard; HR
      { to: '/field/team', area: 'attendance',  icon: MapPinned,    label: 'Field Staff', permission: 'team.read' },   // 34 I1: HR and managers
      { to: '/my-documents', icon: FolderLock,  label: 'My Documents' }, // Phase 14 D: everyone (papers, policies, letters)
      { to: '/my-cases',    icon: Gavel,        label: 'My Cases', when: 'cases' },   // 43 B: only with a case
      { to: '/documents/check', area: 'documents', icon: FileCheck2, label: 'Check Documents', permission: 'employee.write' },   // HR
      { to: '/asset-register', area: 'gate_assets',      icon: Boxes,        label: 'Assets',     permission: 'team.timesheet.approve' },   // HR and managers; category owners reach it from My assets
      { to: '/tax',         icon: Calculator,   label: 'My Tax' },       // Phase 14 E: India (the page says so elsewhere)
      { to: '/benefits',    icon: HeartPulse,   label: 'My Benefits' },  // Roadmap 28 M: everyone (group insurance)
      { to: '/tax/admin', area: 'payroll',   icon: Landmark,     label: 'Income Tax', permission: 'payroll.compute' },   // pay HR
      { to: '/help',        icon: LifeBuoy,     label: 'Help' },         // Phase 14 B: everyone (articles, tickets)
      { to: '/helpdesk', area: 'helpdesk',    icon: Headset,      label: 'Helpdesk',   permission: 'team.timesheet.approve' },   // HR and managers; owners reach it from Help / the Inbox
      { to: '/documents',   icon: FileText,     label: 'Documents' },
      { to: '/agreements', area: 'documents',  icon: FileSignature, label: 'Agreements', permission: 'document.manage' },   // Roadmap 28 R: HR (e-sign)
      { to: '/hr-policies', icon: BookOpen,     label: 'HR Policies' },
    ],
  },
  {
    label: 'Insights',
    items: [
      { to: '/analytics', area: 'reports',  icon: BarChart3,    label: 'Analytics',  permission: 'analytics.org.read' },
      { to: '/reports', area: 'reports',    icon: FileSpreadsheet, label: 'Reports', permission: 'analytics.org.read' },
      { to: '/team-efficiency', area: 'reports', icon: Gauge,     label: 'Team Efficiency', permission: 'team.read' },   // 43 D: HR and managers
      { to: '/report-builder', area: 'reports', icon: Table2,     label: 'Report Builder', permission: 'team.read' },   // Phase 17 D: HR (and managers: reports shared with them)
      { to: '/attrition', area: 'reports',  icon: TrendingDown, label: 'Attrition',  permission: 'analytics.org.read' },
      { to: '/ai-insights', area: 'reports', icon: Sparkles,    label: 'AI Insights', permission: 'audit.read' },   // AI-4
      { to: '/agents', area: 'reports', icon: Bot,           label: 'AI Agents', permission: 'audit.read' },   // 47 B
      { to: '/audit-logs', area: 'security', icon: ShieldCheck,  label: 'Audit Logs', permission: 'audit.read' },
      { to: '/billing', area: 'organisation',    icon: CreditCard,   label: 'Billing', permission: 'shift.manage', cloud: true },   // 34 D: cloud accounts
    ],
  },
]

// The menu as this person sees it (Sidebar, and the Ctrl K search's "Pages")
export function visibleNavGroups(can, plan = null, shown = {}) {
  return navGroups
    .map((g) => ({ ...g, items: g.items.filter((i) => (!i.permission || can(i.permission)) && (!i.without || !can(i.without)) && (!i.when || shown[i.when])
      && (!i.area || !can('hr.custom') || can(`area.${i.area}.view`))   // 28 K: a custom HR role's areas
      && (!i.cloud || plan?.cloud) && !hiddenByPlan(plan, i.to)) }))
    .filter((g) => g.items.length)
}

// An item's name in the current language (its English label when there is no translation)
export function navLabel(t, item) {
  const key = `nav.${item.key || item.to.slice(1)}`
  return t(key) === key ? item.label : t(key)
}

/* Phase 10 B: how many things wait in the Inbox (hidden at 0) */
export function useInboxCount() {
  return useQuery({
    queryKey: ['inbox-count'],
    queryFn: () => api.get('/api/inbox/count').then((r) => r.data?.total || 0),
    refetchInterval: 60_000,
  })
}

/* 43 B: My Cases shows only to someone with a disciplinary case they have been told about */
function useMyCasesCount(enabled) {
  return useQuery({ queryKey: ['discipline-mine-count'], queryFn: () => api.get('/api/discipline/mine/count').then((r) => r.data?.count || 0),
    enabled, staleTime: 5 * 60_000 })
}

function InboxBadge() {
  const { data: total = 0 } = useInboxCount()
  if (!total) return null
  return (
    <span className="ms-auto min-w-[1.25rem] rounded-full bg-red-600 px-1.5 py-0.5 text-center text-[11px] font-semibold leading-none text-white"
      data-testid="inbox-badge" title={`${total} waiting`}>
      {total > 99 ? '99+' : total}
    </span>
  )
}

export function initials(name = '') {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || '?'
}

export function BrandMark({ className = '' }) {
  return (
    <div className={`flex items-center gap-2.5 ${className}`}>
      <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-brand-400 to-brand-700 flex items-center justify-center shadow-sm ring-1 ring-white/10">
        <span className="text-[13px] font-bold text-white tracking-tight">HR</span>
      </div>
      <div className="leading-tight">
        <p className="text-sm font-semibold text-white">HR Manager</p>
        <p className="text-[11px] text-slate-300">AI-powered HR suite</p>
      </div>
    </div>
  )
}

export default function Sidebar({ open = false, onClose = () => {} }) {
  const { user, logout, can } = useAuth()
  const [changingPassword, setChangingPassword] = useState(false)
  const { t } = useI18n()      // Phase 7 C: the menu in the employee's language

  const { data: plan } = usePlan(!!user)      // 34 D: modules off in the cloud plan
  const { data: cases = 0 } = useMyCasesCount(!!user)   // 43 B
  const groups = visibleNavGroups(can, plan, { cases: cases > 0 })

  return (
    <aside
      className={`w-64 bg-ink-950 text-slate-300 flex flex-col
        fixed inset-y-0 start-0 z-40 transition-transform duration-200 ease-out
        lg:sticky lg:top-0 lg:h-screen lg:translate-x-0
        ${open ? 'translate-x-0 shadow-pop' : '-translate-x-full rtl:translate-x-full lg:rtl:translate-x-0'}`}
      aria-label={t('nav.main')}
    >
      <div className="h-16 px-5 flex items-center justify-between border-b border-white/5 shrink-0">
        <BrandMark />
        <button
          onClick={onClose}
          className="lg:hidden p-1.5 min-h-11 min-w-11 inline-flex items-center justify-center rounded-md text-slate-400 hover:text-white hover:bg-white/5"
          aria-label={t('nav.close')}
        >
          <X size={18} />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto scroll-thin px-3 py-4 space-y-6">
        {groups.map((group) => (
          <div key={group.label}>
            <p className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
              {t(`nav.group.${group.label}`)}
            </p>
            <div className="space-y-0.5">
              {group.items.map((item) => { const { to, icon: Icon, badge } = item; return (
                <NavLink
                  key={to}
                  to={to}
                  end={group.items.some((o) => o.to !== to && o.to.startsWith(`${to}/`))}   // /surveys is not lit on /surveys/admin
                  onClick={onClose}
                  className={({ isActive }) =>
                    `group relative flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-colors ${
                      isActive
                        ? 'bg-white/[0.07] text-white font-medium'
                        : 'text-slate-300 hover:bg-white/[0.04] hover:text-slate-100'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && (
                        <span className="absolute start-0 top-1/2 -translate-y-1/2 h-5 w-0.5 rounded-e bg-brand-400" />
                      )}
                      <Icon size={17} className={isActive ? 'text-brand-300' : 'text-slate-400 group-hover:text-slate-300'} />
                      {navLabel(t, item)}
                      {badge === 'inbox' && <InboxBadge />}
                    </>
                  )}
                </NavLink>
              ) })}
            </div>
          </div>
        ))}
      </nav>

      <div className="p-3 border-t border-white/5 shrink-0">
        <div className="flex items-center gap-3 px-2 py-2">
          <UserPhoto user={user} className="h-9 w-9 rounded-full bg-brand-600/20 text-brand-200 ring-1 ring-brand-400/30 flex items-center justify-center text-xs font-semibold shrink-0">
            {initials(user?.name)}
          </UserPhoto>
          <div className="min-w-0 flex-1">
            <p dir="auto" className="text-sm font-medium text-slate-100 truncate">{user?.name}</p>
            <p className="text-xs text-slate-300">{roleLabel(user?.role)}</p>
            {/* Phase 13: resigning is self-service, but not something for the main menu */}
            <Link to="/my-exit" onClick={onClose} data-testid="sidebar-leaving-link"
              className="inline-flex items-center min-h-11 lg:min-h-0 text-[11px] text-slate-300 hover:text-white hover:underline">{t('nav.leaving')}</Link>
          </div>
          <button
            onClick={() => setChangingPassword(true)}
            className="p-2 rounded-md text-slate-300 hover:text-white hover:bg-white/5 transition-colors"
            title={t('nav.change_password')}
            aria-label={t('nav.change_password')}
          >
            <KeyRound size={17} />
          </button>
          <button
            onClick={logout}
            className="p-2 rounded-md text-slate-300 hover:text-rose-300 hover:bg-white/5 transition-colors"
            title={t('nav.sign_out')}
            aria-label={t('nav.sign_out')}
          >
            <LogOut size={17} />
          </button>
        </div>
      </div>
      {/* Portalled: the sidebar's transform would otherwise trap the fixed overlay inside it */}
      {changingPassword && createPortal(
        <ChangePasswordModal onClose={() => setChangingPassword(false)} />,
        document.body,
      )}
    </aside>
  )
}
