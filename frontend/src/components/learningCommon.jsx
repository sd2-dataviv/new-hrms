import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { GraduationCap, ShieldAlert, ChevronRight } from 'lucide-react'
import api from '../services/api'
import { useI18n } from '../i18n'
import { downloadPdf } from './esignCommon'

/* Roadmap 34 J: learning, the parts several screens share (in the person's language). */

export const summaryQuery = { queryKey: ['learning-summary'], queryFn: () => api.get('/api/learning/me/summary').then((r) => r.data), staleTime: 60_000 }

const TONE = {
  assigned: 'bg-slate-100 text-slate-700', in_progress: 'bg-sky-50 text-sky-800', failed: 'bg-amber-50 text-amber-800',
  overdue: 'bg-red-50 text-red-700', passed: 'bg-emerald-50 text-emerald-800', expired: 'bg-stone-100 text-stone-600',
  cancelled: 'bg-stone-100 text-stone-600',
}

export function StateBadge({ state }) {
  const { t } = useI18n()
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${TONE[state] || TONE.assigned}`}>{t(`learning.state.${state}`)}</span>
}

export function useDay() {
  const { fmtDate } = useI18n()
  return (d) => (d ? fmtDate(d, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
}

export function dueText(a, t, day) {
  if (!a.due_on) return ''
  return a.state === 'overdue' ? t('learning.overdue_since', { day: day(a.due_on) }) : t('learning.due_on', { day: day(a.due_on) })
}

export const downloadCertificate = (a, lang) => downloadPdf(`/api/learning/assignments/${a.id}/certificate.pdf${lang ? `?lang=${lang}` : ''}`,
  `certificate-${a.certificate_no}.pdf`)

// An item's file from an authorised route, as a local URL for <img> / <video> / a link
export function useItemFile(itemId, lang, enabled = true) {
  const [url, setUrl] = useState(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    if (!enabled || !itemId) return undefined
    let href = null
    let live = true
    setUrl(null)
    setError(false)
    api.get(`/api/learning/items/${itemId}/file${lang ? `?lang=${lang}` : ''}`, { responseType: 'blob' })
      .then((r) => { if (!live) return; href = URL.createObjectURL(r.data); setUrl(href) })
      .catch(() => { if (live) setError(true) })
    return () => { live = false; if (href) URL.revokeObjectURL(href) }
  }, [itemId, lang, enabled])
  return { url, error }
}

/* The Punch page and the dashboard: "Finish your safety induction" (nothing when there is none). */
export function InductionNudge() {
  const { t } = useI18n()
  const q = useQuery({ ...summaryQuery, retry: 0 })
  const ind = q.data?.induction
  if (!ind) return null
  return (
    <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-800" role="status" data-testid="induction-nudge">
      <ShieldAlert size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
      <div className="flex-1 min-w-0">
        <p className="font-semibold">{t('learning.nudge.title')}</p>
        <p className="mt-0.5" dir="auto">{t('learning.nudge.text', { title: ind.title })}</p>
        <Link to={`/learning/${ind.id}`} className="mt-2 inline-flex items-center gap-1 min-h-11 sm:min-h-0 font-medium underline" data-testid="induction-open">
          {t('learning.nudge.open')} <ChevronRight size={14} className="rtl:rotate-180" aria-hidden="true" />
        </Link>
      </div>
    </div>
  )
}

/* The dashboard card: the courses to finish (nothing at all when there are none). */
export function LearningCard() {
  const { t } = useI18n()
  const day = useDay()
  const q = useQuery({ ...summaryQuery, retry: 0 })
  const d = q.data
  if (!d?.open) return null
  return (
    <section className="card p-4 space-y-1 border-brand-200" aria-labelledby="learning-card-title" data-testid="learning-card">
      <h2 id="learning-card-title" className="section-title mb-1 flex flex-wrap items-center gap-1.5">
        <GraduationCap size={15} className="text-brand-600" aria-hidden="true" />
        {d.open === 1 ? t('learning.card.one') : t('learning.card.many', { n: d.open })}
        {d.overdue > 0 && <span className="ms-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-red-50 text-red-700">{t('learning.card.overdue', { n: d.overdue })}</span>}
      </h2>
      <ul>
        {(d.items || []).map((a) => (
          <li key={a.id}>
            <Link to={`/learning/${a.id}`} className="flex items-center gap-2 min-h-11 text-sm text-slate-800 hover:text-brand-700" data-testid={`learning-card-${a.id}`}>
              <span className="flex-1 min-w-0 truncate" dir="auto" title={a.title}>{a.title}</span>
              <span className={`text-xs shrink-0 ${a.state === 'overdue' ? 'text-red-700' : 'text-slate-500'}`}>{dueText(a, t, day)}</span>
              <ChevronRight size={15} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
          </li>
        ))}
        {d.open > (d.items || []).length && (
          <li>
            <Link to="/learning" className="flex items-center gap-2 min-h-11 text-sm font-medium text-brand-700 hover:underline" data-testid="learning-card-all">
              <span className="flex-1">{t('learning.card.all')}</span>
              <ChevronRight size={15} className="shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
          </li>
        )}
      </ul>
    </section>
  )
}
