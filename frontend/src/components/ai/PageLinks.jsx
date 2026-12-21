import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { useI18n } from '../../i18n'
import { itemForPath, navLabel } from '../Sidebar'

// Only pages of this app: never an outside address
const inApp = (path) => typeof path === 'string' && /^\/(?!\/)/.test(path)
const bare = (path) => path.split(/[?#]/)[0]

// The menu's own name for the page, else the server's label
function nameOf(t, page) {
  const item = itemForPath(page.path) || itemForPath(bare(page.path))
  return item && bare(item.to) === bare(page.path) ? navLabel(t, item) : page.label || bare(page.path)
}

/* 51: the pages an answer names, as "Open HR Policies" chips under it. */
export default function PageLinks({ pages }) {
  const { t } = useI18n()
  const list = (pages || []).filter((p) => inApp(p?.path)).slice(0, 3)
  if (!list.length) return null
  return (
    <ul className="mt-3 flex flex-wrap gap-2" data-testid="ai-links">
      {list.map((p) => (
        <li key={p.path}>
          <Link to={p.path} title={p.where || undefined} data-testid="ai-link"
            className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 text-xs font-medium text-brand-700 transition-colors hover:border-brand-300 hover:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
            <span className="[overflow-wrap:anywhere]">{t('ai.openPage', { page: nameOf(t, p) })}</span>
            <ArrowRight size={13} className="shrink-0 rtl:rotate-180" aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ul>
  )
}
