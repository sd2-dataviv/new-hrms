import { AlertTriangle, OctagonAlert } from 'lucide-react'
import { fillParts, useI18n } from '../i18n'
import { usePlan } from '../services/plan'

const KEYS = ['employees', 'sites', 'hr']

/* 56 C: HR's note when a company is at 90 % or more of a limit the system admin set (from /api/plan).
   keys: the limits this page is about (Employees: only employees) */
export default function CompanyLimitBanner({ keys = KEYS }) {
  const { t } = useI18n()
  const { data: plan } = usePlan()
  const rows = (plan?.company_limits || []).filter((l) => keys.includes(l.key) && ['near', 'full', 'over'].includes(l.state) && l.limit)
  if (!rows.length) return null
  return (
    <div className="space-y-2" role="status" data-testid="company-limit-banner">
      {rows.map((l) => {
        const near = l.state === 'near'
        const Icon = near ? AlertTriangle : OctagonAlert
        const key = near ? `common.limit.near.${l.key}` : `common.limit.full.${l.key}${Number(l.limit) === 1 ? '_one' : ''}`
        return (
          <p key={`${l.company_id}-${l.key}`} data-testid={`company-limit-${l.key}`} data-state={l.state}
            className={`flex items-start gap-2 rounded-lg border px-3 py-2.5 text-sm ${near ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-red-200 bg-red-50 text-red-800'}`}>
            <Icon size={16} className={`mt-0.5 shrink-0 ${near ? 'text-amber-600' : 'text-red-600'}`} aria-hidden="true" />
            <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
              {fillParts(t(key), { company: <bdi>{l.company}</bdi>, used: l.used ?? 0, limit: l.limit })}</span>
          </p>
        )
      })}
    </div>
  )
}
