import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ClipboardList, ChevronRight, CheckCircle2, Clock, Settings2, Inbox as InboxIcon } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { AnonBadge, dayText, useSurveyT } from '../components/surveyCommon'
import { useI18n } from '../i18n'

/* Phase 16 A: my surveys (/surveys): the ones to answer (soonest closing first), the ones I answered, and the ones that
 * closed before I did. In the person's language; HR also gets a way to their survey builder. */

function Row({ s, done, st, locale }) {
  const n = s.question_count
  return (
    <li>
      <Link to={`/surveys/${s.id}`} data-testid={`sv-row-${s.id}`}
        className="card p-3.5 flex items-center gap-3 min-h-11 hover:border-brand-300 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/20">
        {done ? <CheckCircle2 size={18} className="text-emerald-600 shrink-0" aria-hidden="true" />
          : <ClipboardList size={18} className="text-brand-600 shrink-0" aria-hidden="true" />}
        <div className="min-w-0 flex-1">
          <p className="font-medium text-slate-900 break-words" dir="auto">{s.title}</p>
          <p className="text-xs text-slate-500 flex flex-wrap items-center gap-x-2 gap-y-1 mt-0.5">
            <span>{n === 1 ? st('question_1') : st('questions', { n })}</span>
            {s.status === 'open' ? <span className="inline-flex items-center gap-1"><Clock size={11} aria-hidden="true" /> {st('closes', { day: dayText(s.closes_on, locale) })}</span>
              : <span>{st('closed')}</span>}
            <AnonBadge anonymous={s.anonymous} label={s.anonymous ? st('anonymous') : st('named')} />
          </p>
        </div>
        <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
      </Link>
    </li>
  )
}

export default function Surveys() {
  const { st } = useSurveyT()
  const { locale } = useI18n()
  const { user } = useAuth() || {}
  const q = useQuery({ queryKey: ['surveys-me'], queryFn: () => api.get('/api/surveys/me').then((r) => r.data) })
  const d = q.data
  return (
    <div className="space-y-5 max-w-3xl" data-testid="surveys-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 me-auto">
          <h1 className="page-title">{st('my_title')}</h1>
          <p className="text-sm text-slate-500 mt-0.5">{st('my_intro')}</p>
        </div>
        {user?.role === 'admin' && (
          <Link to="/surveys/admin" className="btn-secondary min-h-11 sm:min-h-0" data-testid="sv-manage">
            <Settings2 size={15} aria-hidden="true" /> Manage surveys
          </Link>
        )}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your surveys" />
      ) : (
        <>
          <section aria-labelledby="sv-open-title" className="space-y-2">
            <h2 id="sv-open-title" className="section-title mb-0">{st('to_answer')}</h2>
            {d.open.length ? (
              <ul className="space-y-2" data-testid="sv-open">{d.open.map((s) => <Row key={s.id} s={s} st={st} locale={locale} />)}</ul>
            ) : (
              <div className="card p-6 text-center" data-testid="sv-open-empty">
                <InboxIcon size={26} className="mx-auto text-slate-400" aria-hidden="true" />
                <p className="mt-2 font-medium text-slate-900">{st('none_open')}</p>
                <p className="text-sm text-slate-500 mt-0.5">{st('none_open_hint')}</p>
              </div>
            )}
          </section>
          {d.answered.length > 0 && (
            <section aria-labelledby="sv-done-title" className="space-y-2">
              <h2 id="sv-done-title" className="section-title mb-0">{st('answered')}</h2>
              <ul className="space-y-2" data-testid="sv-answered">{d.answered.map((s) => <Row key={s.id} s={s} done st={st} locale={locale} />)}</ul>
            </section>
          )}
          {d.missed.length > 0 && (
            <section aria-labelledby="sv-missed-title" className="space-y-2">
              <h2 id="sv-missed-title" className="section-title mb-0 text-slate-500">{st('missed')}</h2>
              <ul className="space-y-2" data-testid="sv-missed">{d.missed.map((s) => <Row key={s.id} s={s} st={st} locale={locale} />)}</ul>
            </section>
          )}
        </>
      )}
    </div>
  )
}
