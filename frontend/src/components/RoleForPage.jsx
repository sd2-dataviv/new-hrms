import { useLocation } from 'react-router-dom'
import { AuthContext, useAuth } from '../context/AuthContext'
import { navGroups } from './Sidebar'

/* Roadmap 28 K: on a page outside a custom HR role's areas the person sees it as an employee (or a manager),
 * the same as the server answers them there: their own data, no HR buttons. */

// pages everyone has, with an HR view, and the area that view needs
const SHARED = {
  '/dashboard': 'reports', '/leaves': 'leave', '/payroll': 'payroll', '/attendance': 'attendance',
  '/expenses': 'expenses', '/documents': 'documents', '/performance': 'performance', '/okrs': 'performance',
  '/feedback': 'performance', '/one-on-ones': 'performance', '/awards': 'performance', '/hr-policies': 'learning',
  '/surveys': 'learning', '/learning': 'learning', '/help': 'helpdesk', '/benefits': 'benefits', '/journeys': 'joining',
}
const PAGES = Object.entries({
  ...SHARED,
  ...Object.fromEntries(navGroups.flatMap((g) => g.items).filter((i) => i.area).map((i) => [i.to, i.area])),
}).sort((a, b) => b[0].length - a[0].length)

export function areaForPage(pathname) {
  const hit = PAGES.find(([p]) => pathname === p || pathname.startsWith(`${p}/`))
  return hit ? hit[1] : null
}

export default function RoleForPage({ children }) {
  const auth = useAuth()
  const { pathname } = useLocation()
  if (!auth?.user || auth.user.role !== 'admin' || !auth.can('hr.custom')) return children
  const area = areaForPage(pathname)
  if (!area || auth.can(`area.${area}.view`)) return children
  const asRole = auth.customAs || 'employee'
  const can = (p) => (asRole === 'employee' && p.startsWith('team.') ? false : auth.can(p))
  return <AuthContext.Provider value={{ ...auth, user: { ...auth.user, role: asRole }, can }}>{children}</AuthContext.Provider>
}
