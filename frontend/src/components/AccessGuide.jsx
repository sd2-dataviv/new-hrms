import {
  UserPlus, KeyRound, LayoutDashboard, ArrowRight, ArrowDown, Building2, Users, User,
  ShieldCheck, X, Send, BadgeCheck, Wallet, CalendarDays, FileText, BarChart3, Clock,
} from 'lucide-react'
import { ROLES } from '../services/roles'

/* How access works, in one picture, for both portal modes (see PORTAL_MODE):
 *   hr_only   — only the HR team signs in; everyone else is a record HR manages.
 *   all_roles — HR Head, Manager and Employee each sign in to their own view.
 */

const STEPS = {
  hr: [
    { icon: Send,       title: 'Request Access',        text: 'from this page, or an HR Head adds you directly.' },
    { icon: BadgeCheck, title: 'An HR Head Approves',   text: 'so only the HR team ever gets in.' },
    { icon: KeyRound,   title: 'Sign In to the Portal', text: 'with your work email and password, or from the company platform.' },
  ],
  all: [
    { icon: UserPlus,        title: 'HR Head Creates Your Account', text: 'with your work email, a temporary password and a role.' },
    { icon: KeyRound,        title: 'You Sign In',                  text: 'with that email and password, or automatically from the company platform.' },
    { icon: LayoutDashboard, title: 'You Land in Your Workspace',   text: 'which shows exactly what your role allows.' },
  ],
}

const WORKSPACES = [
  { role: 'admin',    icon: Building2, lands: 'Company dashboard', sees: 'All people, payroll, documents, analytics, audit log' },
  { role: 'manager',  icon: Users,     lands: 'Team dashboard',    sees: 'Direct reports: attendance, leave approvals, tasks, goals' },
  { role: 'employee', icon: User,      lands: 'My dashboard',      sees: 'Own attendance, leave, payslips, documents, policies' },
]

const HR_MANAGES = [
  { icon: Users,        label: 'People and roles' },
  { icon: Clock,        label: 'Attendance' },
  { icon: CalendarDays, label: 'Leave approvals' },
  { icon: Wallet,       label: 'Payroll and payslips' },
  { icon: FileText,     label: 'HR documents' },
  { icon: BarChart3,    label: 'Analytics and attrition' },
]

/** Compact version for the sign-in page's brand panel. */
export function AccessGuideCompact({ hrOnly = true }) {
  const steps = hrOnly ? STEPS.hr : STEPS.all
  return (
    <div className="space-y-8">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">How Access Works</p>
        <ol className="mt-4 space-y-4">
          {steps.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="flex gap-3">
              <div className="relative flex flex-col items-center">
                <div className="h-8 w-8 rounded-lg bg-white ring-1 ring-brand-100 flex items-center justify-center">
                  <Icon size={15} className="text-brand-600" />
                </div>
                {i < steps.length - 1 && <span className="mt-1 w-px flex-1 bg-brand-200" />}
              </div>
              <div className="pb-1">
                <p className="text-sm font-medium text-slate-900">{title}</p>
                <p className="text-xs leading-relaxed text-slate-600">{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>

      {hrOnly ? (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">What the HR Team Manages</p>
          <div className="mt-4 grid grid-cols-2 gap-2">
            {HR_MANAGES.map(({ icon: Icon, label }) => (
              <div key={label} className="flex items-center gap-2 rounded-lg bg-white/70 ring-1 ring-brand-100 px-3 py-2">
                <Icon size={14} className="shrink-0 text-brand-600" />
                <span className="text-xs text-slate-700">{label}</span>
              </div>
            ))}
          </div>
          <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
            Employees and managers are records the HR team looks after. They don't sign in here.
          </p>
        </div>
      ) : (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Who Signs In</p>
          <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {WORKSPACES.map(({ role, icon: Icon, lands }) => (
              <div key={role} className="rounded-xl bg-white/70 ring-1 ring-brand-100 p-3 min-w-0">
                <Icon size={16} className="text-brand-600" />
                <p className="mt-2 text-sm font-medium text-slate-900">{ROLES[role].label}</p>
                <p className="mt-0.5 text-[11px] leading-snug text-slate-600">{ROLES[role].summary}</p>
                <p className="mt-2 text-[11px] text-slate-500">→ {lands}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function StepRow({ steps }) {
  return (
    <div className="mt-3 flex flex-col sm:flex-row sm:items-stretch gap-2">
      {steps.map(({ icon: Icon, title, text }, i) => (
        <div key={title} className="flex flex-col sm:flex-row items-center gap-2 flex-1">
          <div className="w-full flex-1 rounded-xl border border-slate-200 p-3">
            <div className="h-8 w-8 rounded-lg bg-brand-50 text-brand-600 flex items-center justify-center">
              <Icon size={16} />
            </div>
            <p className="mt-2 text-sm font-medium text-slate-900">{title}</p>
            <p className="mt-0.5 text-xs text-slate-500 leading-relaxed">{text}</p>
          </div>
          {i < steps.length - 1 && (
            <>
              <ArrowRight size={16} className="hidden sm:block shrink-0 text-slate-400" aria-hidden="true" />
              <ArrowDown size={16} className="sm:hidden shrink-0 text-slate-400" aria-hidden="true" />
            </>
          )}
        </div>
      ))}
    </div>
  )
}

/** Full diagram, in a dialog. */
export function AccessGuideDialog({ onClose, hrOnly = true }) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()} onKeyDown={(e) => e.key === 'Escape' && onClose()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-3xl max-h-[90dvh] overflow-y-auto scroll-thin" role="dialog" aria-modal="true" aria-labelledby="guide-title">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div>
            <h2 id="guide-title" className="text-base font-semibold text-slate-900">How Sign-in Works</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              {hrOnly ? 'This is the HR team’s portal. Here is who gets in, and how.' : 'Who can use HR Manager, and what each person sees.'}
            </p>
          </div>
          <button type="button" onClick={onClose} className="p-1 -me-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="px-6 py-6 space-y-6">
          <section>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">1 · Getting Access</p>
            <StepRow steps={hrOnly ? STEPS.hr : STEPS.all} />
          </section>

          <section>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">2 · Two Ways to Sign In</p>
            <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="rounded-xl border border-slate-200 p-4">
                <p className="text-sm font-medium text-slate-900">Work Email and Password</p>
                <p className="mt-1 text-xs text-slate-500 leading-relaxed">
                  {hrOnly
                    ? 'The password you chose when requesting access, or the one an HR Head gave you.'
                    : 'For accounts the HR Head created. Use the temporary password you were given.'}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 p-4">
                <p className="text-sm font-medium text-slate-900">Company Platform</p>
                <p className="mt-1 text-xs text-slate-500 leading-relaxed">
                  {hrOnly
                    ? 'Opening HR Manager from the company platform signs you in automatically, if your account has HR access.'
                    : <>Opening HR Manager from the company platform signs you in automatically. First-time users start as <b>Employee</b> until the HR Head assigns a role.</>}
                </p>
              </div>
            </div>
          </section>

          {hrOnly ? (
            <section>
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">3 · What the HR Team Manages</p>
              <div className="mt-3 grid grid-cols-2 sm:grid-cols-3 gap-2">
                {HR_MANAGES.map(({ icon: Icon, label }) => (
                  <div key={label} className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5">
                    <Icon size={15} className="shrink-0 text-brand-600" />
                    <span className="text-sm text-slate-700">{label}</span>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-xs text-slate-500 leading-relaxed">
                Employees and managers are <b>records</b> in the system: the HR team manages their attendance, leave,
                payroll and documents. They don't sign in to this portal. Attendance still arrives automatically from
                the desktop agent and the face-recognition camera.
              </p>
            </section>
          ) : (
            <section>
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">3 · Your Role Decides Your Workspace</p>
              <div className="mt-3 overflow-hidden rounded-xl border border-slate-200 divide-y divide-slate-100">
                {WORKSPACES.map(({ role, icon: Icon, lands, sees }) => (
                  <div key={role} className="grid grid-cols-1 sm:grid-cols-[180px_1fr] gap-2 sm:gap-4 p-4">
                    <div className="flex items-center gap-2.5">
                      <div className="h-8 w-8 rounded-lg bg-slate-100 text-slate-600 flex items-center justify-center shrink-0">
                        <Icon size={16} />
                      </div>
                      <div>
                        <p className="text-sm font-medium text-slate-900">{ROLES[role].label}</p>
                        <p className="text-xs text-slate-500">{lands}</p>
                      </div>
                    </div>
                    <div>
                      <p className="text-xs text-slate-600">{sees}</p>
                      <ul className="mt-1.5 flex flex-wrap gap-1.5">
                        {ROLES[role].abilities.map((a) => (
                          <li key={a} className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">{a}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          <p className="flex items-start gap-2 rounded-lg bg-slate-50 px-3 py-2.5 text-xs text-slate-600">
            <ShieldCheck size={15} className="mt-px shrink-0 text-emerald-600" />
            Access is checked on the server for every request, not just hidden in the screen, and HR actions are recorded in the audit log.
          </p>
        </div>
      </div>
    </div>
  )
}
