/* Plan G: the pages with AI help, and the questions offered on each by who is asking.
 * me: in My Space (or the person has one space) · team: in Manage without employee.read.all · hr: in Manage with it.
 * A question is a message key under aih.q. (i18n/messages/aihelp.js) and is asked in the person's language.
 * deep: the pages under it count too · also: another address of the same page · open: questions about what is open. */

export const ASSISTANT = '/llm-query'

const PAGES = [
  { path: '/payroll',
    me: ['pay.lower', 'pay.deductions', 'pay.overtime'],
    hr: ['pay.odd', 'pay.total', 'pay.noAttendance'] },
  { path: '/leaves',
    me: ['leave.left', 'leave.nextWeek', 'leave.sandwich'],
    team: ['leave.teamWeek', 'leave.waiting'],
    hr: ['leave.today', 'leave.longest', 'leave.carry'] },
  { path: '/attendance',
    me: ['att.why', 'att.lateMine', 'att.fix'],
    team: ['att.lateMost', 'att.absentToday'],
    hr: ['att.exceptions', 'att.lateMost', 'att.noPunch'] },
  { path: '/tax',
    me: ['tax.regime', 'tax.tds', 'tax.save'] },
  { path: '/hr-policies', also: /^\/policies\/[^/]+$/,
    open: { kind: 'policy', first: ['pol.sum'] },
    me: ['pol.carry', 'pol.wfh', 'pol.notice'],
    hr: ['pol.draftWfh', 'pol.notAccepted', 'pol.update'] },
  { path: '/expenses', deep: true,
    me: ['exp.limits', 'exp.stuck'],
    team: ['exp.waiting'],
    hr: ['exp.longest', 'exp.month'] },
  { path: '/help', deep: true,
    me: ['help.leave', 'help.attendance', 'help.payslip'] },
  { path: '/performance', deep: true,
    me: ['perf.self', 'perf.goals'],
    team: ['perf.feedback', 'perf.risk'],
    hr: ['perf.unfinished', 'perf.risk'] },
  { path: '/inbox',
    me: ['inbox.waiting', 'inbox.oldest'] },
  { path: '/hiring', deep: true,
    team: ['hire.applicants', 'hire.questions'],
    hr: ['hire.post', 'hire.longest', 'hire.applicants'] },
  { path: '/timesheets',
    team: ['ts.missing', 'ts.waiting'] },
  { path: '/dashboard',
    me: ['dash.today', 'leave.left'],
    team: ['dash.team'],
    hr: ['dash.headcount', 'dash.attrition', 'dash.attention'] },
  { path: '/analytics',
    hr: ['ana.attrition', 'ana.attendance'] },
  { path: '/employees', also: /^\/employees\/\d+$/,
    open: { kind: 'employee', first: ['emp.sum', 'emp.att', 'emp.leave'] },
    hr: ['emp.probation', 'emp.joined', 'emp.docs'] },
  { path: '/reports',
    hr: ['rep.joiners', 'rep.headcount', 'rep.overtime'] },
  { path: '/compliance',
    hr: ['comp.due', 'comp.late'] },
  { path: '/exits', deep: true,
    hr: ['exit.notice', 'exit.fnf'] },
]

// The AI Assistant page's own four, by who is asking: [title, question]
const HOME = {
  me: [['leave', 'leave.left'], ['payslip', 'home.payslip'], ['policy', 'pol.carry'], ['attendance', 'home.attendance']],
  team: [['approvals', 'home.approvals'], ['teamLeave', 'leave.teamWeek'], ['late', 'att.lateMost'], ['goals', 'perf.risk']],
  hr: [['attrition', 'home.attrition'], ['highRisk', 'home.highRisk'], ['teamAttendance', 'home.teamAttendance'], ['policy', 'leave.carry']],
}

// A missing set falls back: hr → team → me
const CHAIN = { hr: ['hr', 'team', 'me'], team: ['team', 'me'], me: ['me'] }
const setFor = (page, who) => (CHAIN[who] || CHAIN.me).map((w) => page[w]).find((set) => set?.length) || []

/* The listed page an address belongs to, or null (the AI Assistant page itself is not one) */
export function pageFor(pathname) {
  if (!pathname || pathname === ASSISTANT) return null
  return PAGES.find((p) => p.path === pathname || (p.deep && pathname.startsWith(`${p.path}/`)) || p.also?.test(pathname)) || null
}

// The address the server is told: one of the person's own pages (/policies/3 is a part of HR Policies)
export const sentPath = (page, pathname) => (pathname === page.path || pathname.startsWith(`${page.path}/`) ? pathname : page.path)

// The Sidebar's space and the person's reach say who is asking
export const whoAsks = (space, can) => (space === 'manage' ? (can('employee.read.all') ? 'hr' : 'team') : 'me')

/* Up to three questions for the panel: about what is open on the page first, then the page's own.
 * None when this person has no set for the page and nothing is open. */
export function questionsFor(page, who, record = null) {
  if (!page) return []
  const first = record && page.open?.kind === record.kind ? page.open.first : []
  return [...first, ...setFor(page, who)].slice(0, 3).map((key) => `aih.q.${key}`)
}

export const homeQuestions = (who) => (HOME[who] || HOME.me).map(([title, q]) => ({ title: `aih.t.${title}`, q: `aih.q.${q}` }))
