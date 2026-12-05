/* The three roles, as people in the company know them.
 *
 * The backend's role values are admin / manager / employee. "admin" is shown
 * as "HR Head" everywhere in the UI — it is the HR function's account, not a
 * technical superuser. Keep every role label and description here so the
 * login guide, the create-user form and the badges can never disagree.
 */
export const ROLES = {
  admin: {
    label: 'HR Head',
    summary: 'Runs HR for the whole company.',
    abilities: [
      'Creates user accounts and assigns roles',
      'Runs payroll and generates HR documents',
      'Approves leave, sets policies, sees analytics and audit logs',
    ],
    badge: 'bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-600/20',
  },
  manager: {
    label: 'Manager',
    summary: 'Leads a team of direct reports.',
    abilities: [
      "Sees the team's attendance, tasks and goals",
      "Approves the team's leave requests",
      'No access to salaries or payroll',
    ],
    badge: 'bg-sky-50 text-sky-700 ring-1 ring-inset ring-sky-600/20',
  },
  employee: {
    label: 'Employee',
    summary: 'Self-service for their own records.',
    abilities: [
      'Views own attendance, payslips and documents',
      'Requests leave and tracks balances',
      'Reads company HR policies',
    ],
    badge: 'bg-slate-100 text-slate-700 ring-1 ring-inset ring-slate-500/20',
  },
}

export const ROLE_ORDER = ['admin', 'manager', 'employee']

export const roleLabel = (role) => ROLES[role]?.label ?? role ?? ''

export function RoleBadge({ role }) {
  const meta = ROLES[role]
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${meta?.badge ?? ROLES.employee.badge}`}>
      {roleLabel(role)}
    </span>
  )
}

/* Phase 17 C: the kind of HR access an HR Head has (employees.hr_role). Full HR gives it; nobody changes their own. */
export const HR_ACCESS = {
  full: { label: 'Full HR', summary: 'Everything HR does, including pay, bank, tax and privacy settings.' },
  assistant: { label: 'HR assistant', summary: 'Everything HR does except pay, bank and tax: salaries and account numbers are masked.' },
  payroll: { label: 'Payroll officer', summary: 'Pay, bank, tax and payroll; no performance reviews or helpdesk.' },
  auditor: { label: 'Auditor (read only)', summary: 'Reads everything and the audit log; changes nothing. Every export is logged.' },
}
export const HR_ACCESS_ORDER = ['full', 'assistant', 'payroll', 'auditor']
export const hrAccessLabel = (r) => HR_ACCESS[r || 'full']?.label ?? r
// A value the server masked for this viewer ("••••" or "••••1234")
export const isMasked = (v) => typeof v === 'string' && v.startsWith('••••')
