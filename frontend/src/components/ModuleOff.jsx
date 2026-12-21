import { Link, useLocation } from 'react-router-dom'
import { PowerOff } from 'lucide-react'
import EmptyState from './EmptyState'
import LoadingSpinner from './LoadingSpinner'
import { useI18n } from '../i18n'
import { MODULE_LABELS, companyModuleOf, companyOffModule, usePageOff, usePlan } from '../services/plan'

// 50 E: a page of a feature off for the person's company shows a notice instead (a bookmark, a typed address)
export default function ModuleGate({ title, children }) {
  const { pathname } = useLocation()
  const { t } = useI18n()
  const { data: plan, isLoading } = usePlan()
  if (isLoading && companyModuleOf(pathname)) return <LoadingSpinner />    // no flash of a page that is off
  const module = companyOffModule(plan, pathname)
  if (!module) return children
  return (
    <div className="card" data-testid="module-off" data-module={module}>
      <EmptyState icon={PowerOff} title={t('common.module_off.title')}
        text={t('common.module_off.text', { feature: title || MODULE_LABELS[module] || module })}
        action={<Link to="/dashboard" className="btn-secondary min-h-11 sm:min-h-0" data-testid="module-off-back">{t('common.module_off.back')}</Link>} />
    </div>
  )
}

// Shows its children only while the page at `path` is on (cards and links on dashboards)
export function ModuleOn({ path, children }) {
  const off = usePageOff()
  return off(path) ? null : children
}
