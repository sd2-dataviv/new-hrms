import { useQuery } from '@tanstack/react-query'
import api from './api'

// 34 D / 50 E: each module's pages, which the cloud plan or the company's kind can switch off
export const MODULE_PATHS = {
  payroll: ['/payroll', '/pay-grades', '/salary-structures', '/pay-revisions', '/salary-benchmarks', '/tax'],
  factory: ['/factory', '/shop-floor'],
  cameras: ['/face-attendance'],
  contract: ['/contract-labour', '/agencies'],
  manpower: ['/manpower'],
  gate: ['/gate'],
  field: ['/field'],
  timesheets: ['/timesheets'],
  goals: ['/okrs', '/feedback', '/one-on-ones'],
  interns: ['/interns'],
  hiring: ['/hiring', '/jobs', '/my-interviews'],
  learning: ['/learning'],
  ai: ['/llm-query', '/reviews', '/ai-insights', '/agents'],
  // 53: the rest a company can do without (the root's setup checklist)
  expenses: ['/expenses'],
  performance: ['/performance', '/reviews', '/awards'],
  surveys: ['/surveys'],
  helpdesk: ['/helpdesk'],
  assets: ['/asset-register', '/my-assets'],
  relations: ['/employment-relations', '/my-cases'],
  shifts: ['/shifts'],
  feed: ['/feed'],
  journeys: ['/journeys'],
  probation: ['/probation'],
  benefits: ['/benefits'],
  tax_in: ['/tax/admin', '/tax'],
  insights: ['/analytics', '/attrition', '/team-efficiency', '/salary-benchmarks'],
  esign: ['/agreements'],
  orgchart: ['/org-chart'],
  cctv: ['/cctv'],                       // 68: opt-in, off until the root switches it on
  supplies: ['/supplies'],               // 76: opt-in too
}

// 50 E: the only copy of these names here (HR can't read /api/system)
export const KIND_LABELS = { factory: 'Factory', office: 'Office', it: 'IT & Software', all: 'All Features' }
export const MODULE_LABELS = {
  factory: 'Factory Floor', cameras: 'Face & CCTV Attendance', contract: 'Contract Labour', manpower: 'Manpower Plan',
  gate: 'Gate & Visitors', field: 'Field Staff', timesheets: 'Project Timesheets', goals: 'Goals & Check-ins',
  interns: 'Interns', hiring: 'Hiring', learning: 'Learning', ai: 'AI', payroll: 'Payroll', expenses: 'Expenses',
  performance: 'Performance Reviews', surveys: 'Surveys', helpdesk: 'Helpdesk', assets: 'Assets',
  relations: 'Employee Relations', shifts: 'Shifts', feed: 'Company Feed', journeys: 'Onboarding Journeys',
  probation: 'Probation', benefits: 'Benefits', tax_in: 'India Income Tax', insights: 'Analytics',
  esign: 'Agreements & E-sign', orgchart: 'Org Chart', cctv: 'CCTV Alerts',
  supplies: 'Supplies',
}

// {cloud: false} when standalone; company_off: the modules off in the person's company
export function usePlan(enabled = true) {
  return useQuery({
    queryKey: ['plan'],
    queryFn: () => api.get('/api/plan').then((r) => r.data),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
}

const under = (to, m) => (MODULE_PATHS[m] || []).some((p) => to === p || to.startsWith(`${p}/`))

export function hiddenByPlan(plan, to) {
  if (!plan || !to) return false
  const path = to.split('?')[0]
  const off = [...(plan.company_off || []), ...(plan.cloud ? plan.modules_off || [] : [])]
  return off.some((m) => under(path, m))
}

// The company module a page belongs to (any / off for this person), else null
export function companyModuleOf(to) {
  const path = (to || '').split('?')[0]
  return Object.keys(MODULE_LABELS).find((m) => under(path, m)) || null
}
export function companyOffModule(plan, to) {
  const path = (to || '').split('?')[0]
  return (plan?.company_off || []).find((m) => under(path, m)) || null
}

// Is the page at this address off? (nothing is while the plan loads)
export function usePageOff() {
  const { data: plan } = usePlan()
  return (to) => hiddenByPlan(plan, to)
}
