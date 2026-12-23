import { Info } from 'lucide-react'
import { useI18n } from '../i18n'

// 57: a server value only the system admin changes (System Console → Settings)
export default function SetByRoot({ testid, small = false, className = 'rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700' }) {
  const { t } = useI18n()
  return (
    <p className={`flex items-start gap-2 ${small ? 'text-xs text-slate-500' : className}`} data-testid={testid}>
      <Info size={small ? 14 : 16} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" /> <span className="min-w-0">{t('common.set_by_root')}</span>
    </p>
  )
}
