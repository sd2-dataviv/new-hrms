import { Link } from 'react-router-dom'
import { AlertTriangle } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { usePlan } from '../services/plan'

const TEXT = {
  trial: null,
  past_due: 'A payment is due.',
  grace: 'A payment is overdue. The account becomes read-only soon.',
  read_only: 'The account is read-only until the payment is made.',
  suspended: 'This account is suspended.',
}

/* 34 D: the cloud account's billing state (nothing when standalone or paid up) */
export default function PlanBanner() {
  const { user } = useAuth()
  const { data: plan } = usePlan(!!user && !user?.alumni)
  if (!plan?.cloud) return null
  const text = plan.notice || TEXT[plan.state]
  if (!text) return null
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900"
      role="status" data-testid="plan-banner">
      <AlertTriangle size={16} className="shrink-0 text-amber-600" aria-hidden="true" />
      <span className="min-w-0 flex-1">{text}</span>
      {user?.role === 'admin' && <Link to="/billing" className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs">Billing</Link>}
    </div>
  )
}
