import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { NavLink, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  LayoutDashboard, GraduationCap, Users, Clock, Wallet, FileText, BarChart3, FileSpreadsheet, Sparkles, Bot, LogOut, KeyRound,
  ShieldCheck, TrendingDown, CalendarDays, BookOpen, Star, ScanFace, CalendarClock, Fingerprint, ClipboardCheck, Building2,
  Network, X, Scale, Cctv, MessageCircle, Factory, Gauge, Plug, Inbox, Workflow, Route as RouteIcon, UserPlus, BadgeCheck,
  DoorOpen, Receipt, Calculator, Landmark, LifeBuoy, Headset, Package, Boxes, FolderLock, FileCheck2, UserCog, Contact, GitFork,
  UserCheck, Target, MessageSquare, Handshake, Award, Briefcase, Layers, TrendingUp, ClipboardList, ListChecks, Newspaper, Trophy,
  Table2, HeartPulse, FileSignature, UserSearch, DoorClosed, ShieldHalf, UsersRound, MapPinned, CreditCard, HardHat, Gavel, ChevronDown,
  Siren,
  Crown, CalendarSearch, ClipboardPen,
  ShoppingBasket, Warehouse, PackageOpen,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import api from '../services/api'
import { roleLabel } from '../services/roles'
import ChangePasswordModal from './ChangePasswordModal'
import { usePlan, hiddenByPlan } from '../services/plan'   // 34 D
import UserPhoto from './UserPhoto'
import { useAiAccess } from './ai/access'   // plan G
import { setNavSpace } from './navSpace'

const TEAM = 'team.read'                    // has a team (managers and HR)
const APPROVER = 'team.timesheet.approve'   // approves for a team

/* Sidebar plan A (2026-12-19): one list of pages, shown in two spaces. `me` / `manage`: its group in My Space
 * (your own things) / Manage (team and company work); Home has no heading. A page in both shows in Manage only
 * with `manageNeeds` (its team or HR view). `profile`: in the menu under the person's name. */
export const navItems = [
  { to: '/inbox', icon: Inbox, label: 'Inbox', badge: 'inbox', me: 'Home', manage: 'Home' },     // Phase 10 B: everyone
  { to: '/dashboard', icon: LayoutDashboard, label: 'Dashboard', me: 'Home', manage: 'Home' },
  { to: '/feed', icon: Newspaper, label: 'Feed', me: 'Home', manage: 'Workplace', manageNeeds: 'employee.write' },   // Phase 16 B
  { to: '/factory', area: 'attendance', icon: Gauge, label: 'Factory Dashboard', permission: APPROVER, manage: 'Home' },
  { to: '/llm-query', area: 'reports', icon: Sparkles, label: 'AI Assistant', when: 'ai', me: 'Home', manage: 'Home' },   // plan G: everyone HR lets use it

  { to: '/punch', icon: Fingerprint, label: 'Punch', me: 'Work' },
  { to: '/attendance', icon: Clock, label: 'Attendance', me: 'Work', manage: 'Time', manageNeeds: TEAM },
  { to: '/leaves', icon: CalendarDays, label: 'Leaves', me: 'Work', manage: 'Time', manageNeeds: TEAM },
  { to: '/timesheets', area: 'attendance', icon: ClipboardCheck, label: 'Timesheets', permission: APPROVER, manage: 'Time' },
  { to: '/shifts', area: 'attendance', icon: CalendarClock, label: 'Shifts', permission: 'shift.manage', manage: 'Time' },
  { to: '/shop-floor', area: 'attendance', icon: Factory, label: 'Shop Floor', permission: APPROVER, manage: 'Time' },
  { to: '/field/team', area: 'attendance', icon: MapPinned, label: 'Field Staff', permission: TEAM, manage: 'Time' },   // 34 I1
  { to: '/face-attendance', area: 'attendance', icon: ScanFace, label: 'Face Attendance', permission: 'employee.write', manage: 'Time' },
  { to: '/gate', icon: DoorClosed, label: 'Gate Pass', me: 'Work' },                    // Roadmap 33: everyone
  { to: '/my-interviews', icon: CalendarClock, label: 'My Interviews', me: 'Work' },   // 29 E: interviewers
  { to: '/cctv', icon: Siren, label: 'CCTV Alerts', permission: 'cctv.desk', me: 'Work', manage: 'Workplace' },   // 68: CCTV staff
  { to: '/supplies', icon: ShoppingBasket, label: 'Supplies', me: 'Work' },   // 76: everyone, when the module is on
  { to: '/supplies/desk', icon: Warehouse, label: 'Supplies Desk', permission: 'supplies.desk', me: 'Work', manage: 'Workplace' },   // storekeepers, buyers, HR

  { to: '/payroll', icon: Wallet, label: 'Payroll', me: 'PayPapers', manage: 'Pay', manageNeeds: 'payroll.compute' },
  { to: '/expenses', icon: Receipt, label: 'Expenses', me: 'PayPapers', manage: 'Pay', manageNeeds: TEAM },   // Phase 14 A
  { to: '/pay-revisions', area: 'payroll', icon: TrendingUp, label: 'Pay Revisions', permission: APPROVER, manage: 'Pay' },
  { to: '/tax/admin', area: 'payroll', icon: Landmark, label: 'Income Tax', permission: 'payroll.compute', manage: 'Pay' },
  { to: '/compliance', area: 'compliance', icon: Scale, label: 'Compliance', permission: APPROVER, manage: 'Pay' },
  { to: '/contract-labour', area: 'compliance', icon: HardHat, label: 'Contract Labour', permission: 'shift.manage', manage: 'Pay' },   // 36 A-B
  { to: '/tax', icon: Calculator, label: 'My Tax', me: 'PayPapers' },                // Phase 14 E
  { to: '/benefits', icon: HeartPulse, label: 'My Benefits', me: 'PayPapers' },      // Roadmap 28 M
  { to: '/my-documents', icon: FolderLock, label: 'My Documents', me: 'PayPapers' }, // Phase 14 D: also the letters HR issued
  { to: '/my-assets', icon: Package, label: 'My Assets', me: 'PayPapers' },          // Phase 14 C
  { to: '/my-cases', icon: Gavel, label: 'My Cases', when: 'cases', me: 'PayPapers' },   // 43 B: only with a case
  { to: '/disclosures', icon: ClipboardPen, label: 'Disclosures', me: 'PayPapers' },   // §80 D7: the forms HR asks people to fill

  { to: '/employees', area: 'employees', icon: Users, label: 'Employees', permission: 'employee.read.all', manage: 'People' },
  { to: '/directory', icon: Contact, label: 'Directory', me: 'Company', manage: 'People', manageNeeds: TEAM },
  { to: '/org-chart', icon: GitFork, label: 'Org Chart', me: 'Company', manage: 'People', manageNeeds: TEAM },
  { to: '/profile-changes', area: 'employees', icon: UserCheck, label: 'Profile Changes', permission: 'employee.write', manage: 'People' },
  { to: '/job-changes', area: 'joining', icon: Briefcase, label: 'Job Changes', permission: APPROVER, manage: 'People' },   // Phase 15 D
  { to: '/succession', icon: Crown, label: 'Succession', permission: 'succession.open', manage: 'People' },   // §74: leadership, managers of a role
  { to: '/disclosures/admin', area: 'disclosures', icon: ClipboardPen, label: 'Disclosures (HR)', permission: 'disclosures.manage', manage: 'People' },   // §80 D7: restricted
  { to: '/exits', area: 'joining', icon: DoorOpen, label: 'Exits', permission: APPROVER, manage: 'People' },   // Phase 13
  { to: '/employment-relations', area: 'relations', icon: Gavel, label: 'Employment Relations', permission: APPROVER, manage: 'People' },   // 43 B
  { to: '/documents/check', area: 'documents', icon: FileCheck2, label: 'Check Documents', permission: 'employee.write', manage: 'People' },

  { to: '/hiring', area: 'hiring', icon: UserSearch, label: 'Hiring', permission: APPROVER, manage: 'Hiring' },   // Roadmap 29
  { to: '/manpower', area: 'joining', icon: UsersRound, label: 'Manpower Plan', permission: 'employee.write', manage: 'Hiring' },   // 34 B
  { to: '/jobs', icon: Briefcase, label: 'Jobs & Referrals', me: 'Company', manage: 'Hiring', manageNeeds: APPROVER },   // 29 F
  { to: '/joiners', area: 'joining', icon: UserPlus, label: 'Joiners', permission: 'employee.write', manage: 'Hiring' },   // Phase 11 B
  { to: '/probation', area: 'joining', icon: BadgeCheck, label: 'Probation', permission: APPROVER, manage: 'Hiring' },   // Phase 12
  { to: '/interns', area: 'joining', icon: GraduationCap, label: 'Interns', permission: APPROVER, manage: 'Hiring' },
  { to: '/journeys', icon: RouteIcon, label: 'Journeys', me: 'Work', manage: 'Hiring', manageNeeds: APPROVER },   // Phase 11 A

  { to: '/performance', icon: Award, label: 'Performance', me: 'Grow', manage: 'Performance', manageNeeds: TEAM },   // Phase 15 B
  { to: '/okrs', icon: Target, label: 'OKRs', me: 'Grow', manage: 'Performance', manageNeeds: TEAM },
  { to: '/feedback', icon: MessageSquare, label: 'Feedback', me: 'Grow', manage: 'Performance', manageNeeds: TEAM },
  { to: '/one-on-ones', icon: Handshake, label: '1:1s', me: 'Grow', manage: 'Performance', manageNeeds: TEAM },
  { to: '/reviews', area: 'performance', icon: Star, label: 'AI Review Write-up', permission: 'review.generate', manage: 'Performance' },
  { to: '/awards', icon: Trophy, label: 'Awards', me: 'Grow', manage: 'Performance', manageNeeds: TEAM },   // Phase 16 B
  { to: '/learning', icon: GraduationCap, label: 'Learning', me: 'Grow' },   // 34 J
  { to: '/learning/admin', area: 'learning', icon: BookOpen, label: 'Learning Admin', permission: 'employee.write', manage: 'Performance' },
  { to: '/surveys', icon: ClipboardList, label: 'Surveys', me: 'Grow' },   // Phase 16 A
  { to: '/surveys/admin', area: 'learning', icon: ListChecks, label: 'Survey Admin', permission: 'employee.write', manage: 'Performance' },

  { to: '/documents', icon: FileText, label: 'Documents', permission: 'document.generate', manage: 'Workplace' },   // staff: My Documents
  { to: '/agreements', area: 'documents', icon: FileSignature, label: 'Agreements', permission: 'document.manage', manage: 'Workplace' },   // 28 R
  { to: '/hr-policies', icon: BookOpen, label: 'HR Policies', me: 'Company', manage: 'Workplace', manageNeeds: 'employee.write' },
  { to: '/asset-register', area: 'gate_assets', icon: Boxes, label: 'Assets', permission: APPROVER, manage: 'Workplace' },
  { to: '/gate/desk', area: 'gate_assets', icon: ShieldHalf, label: 'Gate Desk', permission: 'gate.desk', manage: 'Workplace' },   // the guard; HR
  { to: '/helpdesk', area: 'helpdesk', icon: Headset, label: 'Helpdesk', permission: APPROVER, manage: 'Workplace' },
  { to: '/help', icon: LifeBuoy, label: 'Help', me: 'Company' },   // Phase 14 B

  { to: '/analytics', area: 'reports', icon: BarChart3, label: 'Analytics', permission: 'analytics.org.read', manage: 'Insights' },
  { to: '/reports', area: 'reports', icon: FileSpreadsheet, label: 'Reports', permission: 'analytics.org.read', manage: 'Insights' },
  { to: '/report-builder', area: 'reports', icon: Table2, label: 'Report Builder', permission: TEAM, manage: 'Insights' },   // Phase 17 D
  { to: '/team-efficiency', area: 'reports', icon: Gauge, label: 'Team Efficiency', permission: TEAM, manage: 'Insights' },   // 43 D
  { to: '/attrition', area: 'reports', icon: TrendingDown, label: 'Attrition', permission: 'analytics.org.read', manage: 'Insights' },
  { to: '/workforce-reports', area: 'reports', icon: CalendarSearch, label: 'Workforce Reports', permission: 'analytics.org.read', manage: 'Insights' },   // §74
  { to: '/salary-benchmarks', area: 'payroll', icon: BarChart3, label: 'Salary Benchmarks', permission: 'payroll.compute', manage: 'Insights' },
  { to: '/ai-insights', area: 'reports', icon: Sparkles, label: 'AI Insights', permission: 'ai.insights', manage: 'Insights' },   // AI-4; 60 A
  { to: '/agents', area: 'reports', icon: Bot, label: 'AI Agents', permission: 'audit.read', manage: 'Insights' },   // 47 B

  // Setup: one Settings group for now; plan step B moves it behind a gear
  { to: '/setup-checklist', area: 'organisation', icon: ListChecks, label: 'Company Setup', permission: 'shift.manage', manage: 'Settings' },   // 53 S3
  { to: '/organisation', area: 'organisation', icon: Network, label: 'Organisation', permission: 'shift.manage', manage: 'Settings' },
  { to: '/devices', area: 'attendance', icon: Cctv, label: 'Devices', permission: 'shift.manage', manage: 'Settings' },
  { to: '/cctv/setup', area: 'cctv', icon: Cctv, label: 'CCTV Setup', permission: 'shift.manage', manage: 'Settings' },   // 68
  { to: '/supplies/setup', area: 'supplies', icon: PackageOpen, label: 'Supplies Setup', permission: 'shift.manage', manage: 'Settings' },   // 76
  { to: '/workflow', area: 'organisation', icon: Workflow, label: 'Workflow', permission: 'shift.manage', manage: 'Settings' },   // a manager: Stand-in, below
  { to: '/messaging', area: 'organisation', icon: MessageCircle, label: 'Messaging', permission: 'shift.manage', manage: 'Settings' },
  { to: '/integrations', area: 'organisation', icon: Plug, label: 'Integrations', permission: 'shift.manage', manage: 'Settings' },
  { to: '/pay-grades', area: 'payroll', icon: Layers, label: 'Pay Grades', permission: 'payroll.compute', manage: 'Settings' },
  { to: '/salary-structures', area: 'payroll', icon: Calculator, label: 'Salary Structures', permission: 'payroll.compute', manage: 'Settings' },
  { to: '/agencies', area: 'payroll', icon: Building2, label: 'Agencies', permission: 'shift.manage', manage: 'Settings' },
  { to: '/settings/roles', icon: UserCog, label: 'Roles and Access', permission: 'hr.full', manage: 'Settings' },   // 28 K
  { to: '/sso-settings', area: 'organisation', icon: KeyRound, label: 'Single Sign-on', permission: 'shift.manage', manage: 'Settings' },   // Phase 17 B
  { to: '/security/controls', area: 'security', icon: ShieldCheck, label: 'Security Controls', permission: 'audit.read', manage: 'Settings' },   // 35 B
  { to: '/privacy/admin', area: 'privacy', icon: ShieldCheck, label: 'Privacy (HR)', permission: 'audit.read', manage: 'Settings' },   // Phase 17 C
  { to: '/access-review', area: 'security', icon: ShieldCheck, label: 'Access Review', permission: TEAM, manage: 'People' },   // 34 K: managers confirm their team, Group HR runs it
  { to: '/audit-logs', area: 'security', icon: ShieldCheck, label: 'Audit Logs', permission: 'audit.read', manage: 'Settings' },
  { to: '/billing', area: 'organisation', icon: CreditCard, label: 'Billing', permission: 'shift.manage', cloud: true, manage: 'Settings' },   // 34 D

  // The profile menu (the person's name at the bottom)
  { to: '/my-profile', icon: UserCog, label: 'My Profile', profile: true },          // Phase 14 F
  { to: '/security', icon: ShieldCheck, label: 'Sign-in Security', profile: true },  // Phase 17 A
  { to: '/privacy', icon: ShieldCheck, label: 'Privacy', profile: true },            // Phase 17 C
  { to: '/workflow?tab=stand-in', key: 'standin', icon: UserCheck, label: 'Stand-in While Away', permission: APPROVER, profile: true },
  { to: '/my-exit', key: 'leaving_item', icon: DoorOpen, label: 'Leaving the Company', profile: true, testid: 'sidebar-leaving-link' },   // Phase 13
]

export const SPACE_GROUPS = {
  me: ['Home', 'Work', 'PayPapers', 'Grow', 'Company'],
  manage: ['Home', 'People', 'Hiring', 'Time', 'Pay', 'Performance', 'Workplace', 'Insights', 'Settings'],
}

const pathOf = (to) => to.split('?')[0]

/* The menu item a page belongs to: its own address, else the longest one it sits under (/gate/desk is Gate Desk) */
export function itemForPath(pathname) {
  const exact = navItems.find((i) => !i.profile && i.to === pathname) || navItems.find((i) => i.to === pathname)
  if (exact) return exact
  return navItems.filter((i) => !i.to.includes('?') && pathname.startsWith(`${i.to}/`)).sort((a, b) => b.to.length - a.to.length)[0] || null
}

// Who sees an item at all (both spaces and the Ctrl K search)
function allowed(i, can, plan, shown) {
  return (!i.permission || can(i.permission)) && (!i.without || !can(i.without)) && (!i.when || shown[i.when])
    && (!i.area || !can('hr.custom') || can(`area.${i.area}.view`))   // 28 K: a custom HR role's areas
    && (!i.cloud || plan?.cloud) && !hiddenByPlan(plan, pathOf(i.to))
}

/* The menu as this person sees it: {me: [{group, items}], manage: [...], profile: [...]} */
export function visibleMenu(can, plan = null, shown = {}) {
  const ok = navItems.filter((i) => allowed(i, can, plan, shown))
  const space = (key, field, extra) => SPACE_GROUPS[key]
    .map((group) => ({ group, items: ok.filter((i) => i[field] === group && extra(i)) }))
    .filter((g) => g.items.length)
  return {
    me: space('me', 'me', () => true),
    manage: space('manage', 'manage', (i) => !i.manageNeeds || can(i.manageNeeds)),
    profile: ok.filter((i) => i.profile),
  }
}

/* Every page this person may open, with the group that names it (the Ctrl K search's "Pages") */
export function visiblePages(can, plan = null, shown = {}) {
  const m = visibleMenu(can, plan, shown)
  const seen = new Set()
  const out = []
  for (const { group, items } of [...m.manage, ...m.me]) {
    for (const i of items) if (!seen.has(i.to)) { seen.add(i.to); out.push({ ...i, group }) }
  }
  for (const i of m.profile) if (!seen.has(i.to)) { seen.add(i.to); out.push({ ...i, group: 'Profile' }) }
  return out
}

// An item's name in the current language (its English label when there is no translation)
export function navLabel(t, item) {
  const key = `nav.${item.key || pathOf(item.to).slice(1)}`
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

/* The menu's shown parts for each person: what extra the plan and scope allow (shared by Sidebar and Ctrl K) */
export function useMenuShown(user) {
  const { data: plan } = usePlan(!!user)      // 34 D: modules off in the cloud plan
  const { data: cases = 0 } = useMyCasesCount(!!user)   // 43 B
  const { allowed: aiOn } = useAiAccess()               // plan G: GET /api/ai/model says who may use the AI
  return { plan, shown: { cases: cases > 0, ai: aiOn } }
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
      <div className="h-8 w-8 rounded-lg bg-brand-600 flex items-center justify-center shadow-sm">
        <span className="text-[13px] font-bold text-white tracking-tight">HR</span>
      </div>
      <div className="leading-tight">
        <p className="text-sm font-semibold text-slate-900">HR Manager</p>
        <p className="text-[11px] text-slate-500">AI-powered HR suite</p>
      </div>
    </div>
  )
}

/* The space and the open groups, kept in this browser per person */
const STORE = (id) => `hr.nav.${id || 'anon'}`
function readStore(id) {
  try { return JSON.parse(localStorage.getItem(STORE(id))) || {} } catch { return {} }
}
function writeStore(id, value) {
  try { localStorage.setItem(STORE(id), JSON.stringify(value)) } catch { /* private mode: not kept */ }
}

// /surveys is not lit on /surveys/admin
const endFor = (to) => navItems.some((o) => o.to !== to && pathOf(o.to).startsWith(`${to}/`))

function MenuLink({ item, t, onClose, className = '', role }) {
  const { to, icon: Icon, badge } = item
  return (
    <NavLink to={to} end={endFor(to)} onClick={onClose} role={role} data-testid={item.testid}
      className={({ isActive }) => `group relative flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-colors ${
        isActive && !role ? 'bg-brand-50 text-brand-700 font-medium' : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'} ${className}`}>
      {({ isActive }) => (
        <>
          {isActive && !role && <span className="absolute start-0 top-1/2 -translate-y-1/2 h-5 w-0.5 rounded-e bg-brand-600" />}
          <Icon size={17} className={isActive && !role ? 'text-brand-600' : 'text-slate-500 group-hover:text-slate-700'} aria-hidden="true" />
          {navLabel(t, item)}
          {badge === 'inbox' && <InboxBadge />}
        </>
      )}
    </NavLink>
  )
}

/* The person's own settings: opened from their name at the bottom */
function ProfileMenu({ items, t, onClose, onNavigate, onPassword, onSignOut, buttonRef }) {
  const ref = useRef(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    ref.current?.querySelector('[role="menuitem"]')?.focus()
    const away = (e) => { if (!ref.current?.contains(e.target) && !buttonRef.current?.contains(e.target)) closeRef.current(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [buttonRef])
  const keys = (e) => {
    const list = [...ref.current.querySelectorAll('[role="menuitem"]')]
    const at = list.indexOf(document.activeElement)
    if (e.key === 'Escape') { e.preventDefault(); onClose(true) }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      list[(at + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length]?.focus()
    }
  }
  const row = 'flex w-full items-center gap-3 px-3 py-2 rounded-lg text-sm text-slate-700 hover:bg-slate-100 hover:text-slate-900 text-start'
  return (
    <div ref={ref} role="menu" aria-label={t('nav.group.Profile')} onKeyDown={keys} data-testid="profile-menu"
      className="absolute bottom-full inset-x-3 mb-2 rounded-xl border border-slate-200 bg-white p-1.5 shadow-pop z-10">
      {items.map((i) => <MenuLink key={i.to} item={i} t={t} onClose={() => { onClose(false); onNavigate() }} role="menuitem" />)}
      <div className="my-1 border-t border-slate-200" role="separator" />
      <button type="button" role="menuitem" className={row} onClick={() => { onClose(false); onPassword() }}>
        <KeyRound size={17} className="text-slate-500" aria-hidden="true" /> {t('nav.change_password')}
      </button>
      <button type="button" role="menuitem" className={row} onClick={onSignOut}>
        <LogOut size={17} className="text-slate-500 rtl:rotate-180" aria-hidden="true" /> {t('nav.sign_out')}
      </button>
    </div>
  )
}

export default function Sidebar({ open = false, onClose = () => {} }) {
  const { user, logout, can, meChecked } = useAuth()
  const [changingPassword, setChangingPassword] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const nameRef = useRef(null)
  const { t } = useI18n()      // Phase 7 C: the menu in the employee's language
  const { pathname } = useLocation()

  const { plan, shown } = useMenuShown(user)
  const menu = useMemo(() => visibleMenu(can, plan, shown), [can, plan, shown.cases, shown.ai])   // eslint-disable-line react-hooks/exhaustive-deps
  const manageWork = menu.manage.some((g) => g.group !== 'Home')     // employees have no Manage space

  const [saved, setSaved] = useState(() => readStore(user?.id))
  useEffect(() => setSaved(readStore(user?.id)), [user?.id])
  const save = (next) => setSaved((s) => { const v = { ...s, ...next }; writeStore(user?.id, v); return v })

  // HR starts in Manage, everyone else in My Space; a page only in the other space shows that one,
  // unless the person picked a space on this page
  const [picked, setPicked] = useState(null)        // the page where the switch was used
  const [shut, setShut] = useState({ path: null, groups: [] })   // the open page's group, closed by hand
  const here = itemForPath(pathname)
  const inSpace = (sp) => menu[sp].some((g) => g.items.some((i) => i.to === here?.to))
  const other = (sp) => (sp === 'me' ? 'manage' : 'me')
  let space = manageWork ? (saved.space || (can('employee.read.all') ? 'manage' : 'me')) : 'me'
  if (manageWork && here && picked !== pathname && !inSpace(space) && inSpace(other(space))) space = other(space)
  const groups = menu[space]
  const current = groups.find((g) => g.items.some((i) => i.to === here?.to))?.group
  const opened = saved.open?.[space] || []
  const isOpen = (group) => opened.includes(group) || (group === current && !(shut.path === pathname && shut.groups.includes(group)))

  useEffect(() => {        // the space a page moved to is remembered
    if (user?.id && manageWork && saved.space !== space) save({ space })
  }, [space, user?.id])   // eslint-disable-line react-hooks/exhaustive-deps

  // plan G: a question asked from a page says which space it was asked in (none for people with one space)
  useEffect(() => { setNavSpace(manageWork ? space : null) }, [manageWork, space])
  useEffect(() => () => setNavSpace(null), [])

  const pick = (key) => { setPicked(pathname); save({ space: key }) }
  const toggle = (group) => {
    const open = isOpen(group)
    setSaved((s) => {          // from the latest state, so quick clicks on two groups both count
      const list = (s.open?.[space] || []).filter((g) => g !== group)
      const v = { ...s, open: { ...(s.open || {}), [space]: open ? list : [...list, group] } }
      writeStore(user?.id, v)
      return v
    })
    setShut((s) => {
      const list = s.path === pathname ? s.groups : []
      return { path: pathname, groups: open ? [...list, group] : list.filter((g) => g !== group) }
    })
  }
  const closeMenu = (refocus) => { setMenuOpen(false); if (refocus) nameRef.current?.focus() }

  return (
    <aside
      className={`w-64 bg-white border-e border-slate-200 text-slate-700 flex flex-col
        fixed inset-y-0 start-0 z-40 transition-transform duration-200 ease-out
        lg:sticky lg:top-0 lg:h-screen lg:translate-x-0
        ${open ? 'translate-x-0 shadow-pop' : '-translate-x-full rtl:translate-x-full lg:rtl:translate-x-0'}`}
      aria-label={t('nav.main')}
    >
      <div className="h-16 px-5 flex items-center justify-between border-b border-slate-200 shrink-0">
        <BrandMark />
        <button
          onClick={onClose}
          className="lg:hidden p-1.5 min-h-11 min-w-11 inline-flex items-center justify-center rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100"
          aria-label={t('nav.close')}
        >
          <X size={18} />
        </button>
      </div>

      {manageWork && meChecked && (
        <div className="px-3 pt-3 shrink-0">
          <div role="group" aria-label={t('nav.space.label')} className="flex rounded-lg bg-slate-100 p-1" data-testid="nav-space">
            {[['me', t('nav.space.me')], ['manage', t('nav.space.manage')]].map(([key, label]) => (
              <button key={key} type="button" aria-pressed={space === key} onClick={() => pick(key)}
                data-testid={`nav-space-${key}`}
                className={`flex-1 rounded-md px-2 min-h-9 text-[13px] transition-colors ${
                  space === key ? 'bg-white text-brand-700 font-semibold shadow-sm' : 'font-medium text-slate-600 hover:text-slate-900'}`}>
                {label}
              </button>
            ))}
          </div>
        </div>
      )}

      <nav className="relative flex-1 overflow-y-auto scroll-thin px-3 py-3 space-y-1" aria-busy={!meChecked}>
        {/* until the server sends the permissions: no employee menu flashing for HR */}
        {!meChecked && (
          <div className="space-y-2 px-3 pt-1" aria-hidden="true" data-testid="nav-loading">
            {[70, 55, 80, 60, 45, 65].map((w) => <div key={w} className="h-4 rounded bg-slate-100 animate-pulse" style={{ width: `${w}%` }} />)}
          </div>
        )}
        {meChecked && groups.map(({ group, items }) => {
          if (group === 'Home') {
            return <div key={group} className="space-y-0.5 pb-1">{items.map((i) => <MenuLink key={i.to} item={i} t={t} onClose={onClose} />)}</div>
          }
          const open = isOpen(group)
          const id = `nav-${space}-${group}`
          return (
            <div key={group}>
              <button type="button" aria-expanded={open} aria-controls={id} onClick={() => toggle(group)}
                data-testid={`nav-group-${group}`}
                className="flex w-full items-center gap-2 rounded-lg px-3 min-h-9 text-xs font-semibold text-slate-500 hover:bg-slate-100 hover:text-slate-900">
                <ChevronDown size={15} aria-hidden="true" className={`text-slate-400 transition-transform ${open ? '' : '-rotate-90 rtl:rotate-90'}`} />
                <span>{t(`nav.group.${group}`)}</span>
                <span className="ms-auto text-xs font-medium text-slate-500" aria-hidden="true">{items.length}</span>
              </button>
              {open && (
                <div id={id} className="space-y-0.5 pb-1">
                  {items.map((i) => <MenuLink key={i.to} item={i} t={t} onClose={onClose} />)}
                </div>
              )}
            </div>
          )
        })}
      </nav>

      <div className="relative p-3 border-t border-slate-200 shrink-0">
        {menuOpen && (
          <ProfileMenu items={menu.profile} t={t} buttonRef={nameRef} onClose={closeMenu} onNavigate={onClose}
            onPassword={() => { setChangingPassword(true); onClose() }} onSignOut={logout} />
        )}
        <div className="flex items-center gap-1">
          <button ref={nameRef} type="button" onClick={() => setMenuOpen((o) => !o)} aria-haspopup="menu" aria-expanded={menuOpen}
            data-testid="profile-menu-button"
            className="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-1.5 min-h-11 text-start hover:bg-slate-100">
            <UserPhoto user={user} className="h-9 w-9 rounded-full bg-brand-100 text-brand-700 flex items-center justify-center text-xs font-semibold shrink-0">
              {initials(user?.name)}
            </UserPhoto>
            <span className="min-w-0 flex-1">
              <span dir="auto" className="block text-sm font-medium text-slate-900 truncate">{user?.name}</span>
              <span className="block text-xs text-slate-500">{roleLabel(user?.role)}</span>
              <span className="sr-only">{t('nav.profile_menu')}</span>
            </span>
          </button>
          <button
            onClick={logout}
            className="p-2 min-h-11 min-w-11 inline-flex items-center justify-center rounded-md text-slate-500 hover:text-red-600 hover:bg-red-50 transition-colors"
            title={t('nav.sign_out')}
            aria-label={t('nav.sign_out')}
          >
            <LogOut size={17} className="rtl:rotate-180" />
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
