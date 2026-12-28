import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ShieldAlert } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { fmtDay } from './journeyCommon'

/* Phase 17 A: "set up two-step sign-in by <day>" for an account still in its grace period.
 * §77: anyone the policy covers (HR, managers or everyone), not only HR. Shows nothing for anyone
 * else (one cached call per session; never an error). */
export default function MfaSetupBanner() {
  const { t } = useI18n()
  const { user } = useAuth()
  const { pathname } = useLocation()
  const q = useQuery({
    queryKey: ['security-me'],
    queryFn: () => api.get('/api/security/me').then((r) => r.data),
    enabled: !!user && !user.alumni,
    staleTime: 5 * 60_000,
    retry: false,
  })
  const mfa = q.data?.mfa
  if (!mfa || mfa.enabled || !mfa.required || pathname.startsWith('/security')) return null
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900"
      role="status" data-testid="mfa-setup-banner">
      <ShieldAlert size={16} className="shrink-0 text-amber-600" aria-hidden="true" />
      <span className="min-w-0 flex-1">
        {mfa.setup_due && !mfa.enforced ? t('login.mfaBannerDue', { date: fmtDay(mfa.setup_due) }) : t('login.mfaBannerNow')}
      </span>
      <Link to="/security" className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs">{t('login.mfaBannerSetUp')}</Link>
    </div>
  )
}
