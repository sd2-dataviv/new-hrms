import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ClipboardList, ChevronRight, Lock } from 'lucide-react'
import api from '../services/api'
import { dayText, useSurveyT } from './surveyCommon'
import { useI18n } from '../i18n'

/* Phase 16 A: the dashboard card: the surveys waiting for my answers (nothing at all when there are none).
 * In the person's language; each one opens straight on its answer page. */

export default function SurveyCard() {
  const { st } = useSurveyT()
  const { locale } = useI18n()
  const count = useQuery({ queryKey: ['survey-count'], queryFn: () => api.get('/api/surveys/me/count').then((r) => r.data), staleTime: 60_000 })
  const n = count.data?.count || 0
  const mine = useQuery({ queryKey: ['surveys-me'], queryFn: () => api.get('/api/surveys/me').then((r) => r.data), enabled: n > 0, staleTime: 60_000 })
  if (!n) return null
  const open = (mine.data?.open || []).slice(0, 3)
  return (
    <section className="card p-4 space-y-1 border-brand-200" aria-labelledby="survey-card-title" data-testid="survey-card">
      <h2 id="survey-card-title" className="section-title mb-1 flex items-center gap-1.5">
        <ClipboardList size={15} className="text-brand-600" aria-hidden="true" /> {n === 1 ? st('card_one') : st('card_many', { n })}
      </h2>
      <ul>
        {open.map((s) => (
          <li key={s.id}>
            <Link to={`/surveys/${s.id}`} className="flex items-center gap-2 min-h-11 text-sm text-slate-800 hover:text-brand-700" data-testid={`survey-card-${s.id}`}>
              {s.anonymous && <Lock size={13} className="text-emerald-600 shrink-0" aria-label={st('anonymous')} />}
              <span className="flex-1 min-w-0 truncate" dir="auto" title={s.title}>{s.title}</span>
              <span className="text-xs text-slate-500 shrink-0">{st('closes', { day: dayText(s.closes_on, locale) })}</span>
              <ChevronRight size={15} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
          </li>
        ))}
        {(!open.length || n > open.length) && (
          <li>
            <Link to="/surveys" className="flex items-center gap-2 min-h-11 text-sm font-medium text-brand-700 hover:underline" data-testid="survey-card-all">
              <span className="flex-1">{st('open_it')}</span>
              <ChevronRight size={15} className="shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
          </li>
        )}
      </ul>
    </section>
  )
}
