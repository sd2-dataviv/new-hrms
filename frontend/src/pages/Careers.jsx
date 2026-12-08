import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Briefcase, MessageCircle, Search } from 'lucide-react'
import api from '../services/api'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { PUBLIC, statusOf } from '../components/linkCommon'
import { CAREERS_API, JobFacts, Loading, Notice, Shell, isMissing, useCareersHome, useKeepQuery, useUrlLang } from '../components/careersCommon'
import MeeraChat, { openMeera } from '../components/MeeraChat'
import { useI18n } from '../i18n'

/* Roadmap 29 D: the public careers page of one company (/careers/:entityId). No sign-in.
 *   GET /api/public/careers/{entity}                  company, sites, assistant name
 *   GET /api/public/careers/{entity}/jobs?q&location_id&lang   the open jobs */

export default function Careers() {
  const { entityId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const { t, lang } = useI18n()
  const keep = useKeepQuery()
  useUrlLang()
  const q = params.get('q') || ''
  const site = params.get('site') || ''
  const [words, setWords] = useState(q)
  const home = useCareersHome(entityId)
  const jobs = useQuery({
    queryKey: ['careers-jobs', entityId, q, site, lang],
    queryFn: () => api.get(`${CAREERS_API}/${encodeURIComponent(entityId)}/jobs`,
      { ...PUBLIC, params: { q: q || undefined, location_id: site || undefined, lang } }).then((r) => r.data),
    enabled: !!home.data,
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    placeholderData: (prev) => prev,
  })

  const search = (next) => {
    const p = new URLSearchParams(params)
    for (const [k, v] of Object.entries(next)) { if (v) p.set(k, v); else p.delete(k) }
    setParams(p, { replace: true })
  }

  const h = home.data
  if (home.isLoading) return <Shell title={t('careers.searchLabel')}><Loading /></Shell>
  if (home.isError) {
    return (
      <Shell title={t('careers.searchLabel')}>
        {isMissing(home.error) ? <Notice title={t('careers.pageMissing')} testid="careers-missing" />
          : <LoadError error={home.error} onRetry={home.refetch} retrying={home.isFetching} fallback={t('careers.errLoad')} />}
      </Shell>
    )
  }
  const name = h.assistant_name || 'Meera'
  const list = jobs.data || []
  return (
    <Shell title={t('careers.title', { company: h.company })} homeTo={keep(`/careers/${entityId}`)} wide logo={h.logo} company={h.company}>
      <section className="space-y-3">
        <h1 className="text-2xl font-semibold break-words" dir="auto">{t('careers.title', { company: h.company })}</h1>
        <div className="card p-4 flex flex-col sm:flex-row sm:items-center gap-3 border-brand-200 bg-brand-50/50">
          <p className="flex-1 text-base text-slate-700">{t('careers.chatHint')}</p>
          <button type="button" onClick={openMeera} className="btn-primary min-h-12 text-base justify-center" data-testid="careers-chat">
            <MessageCircle size={20} aria-hidden="true" /> {t('careers.chatWith', { name })}
          </button>
        </div>
      </section>

      <form role="search" className="card p-4 space-y-3" onSubmit={(e) => { e.preventDefault(); search({ q: words.trim() }) }}>
        <div>
          <label htmlFor="careers-q" className="label text-base">{t('careers.searchLabel')}</label>
          <div className="flex gap-2">
            <input id="careers-q" type="search" className="input min-h-12 text-base flex-1" value={words} maxLength={100} dir="auto"
              placeholder={t('careers.searchPlaceholder')} onChange={(e) => setWords(e.target.value)} data-testid="careers-search" />
            <button type="submit" className="btn-primary min-h-12 min-w-12 justify-center" aria-label={t('careers.search')}>
              <Search size={20} aria-hidden="true" /><span className="hidden sm:inline">{t('careers.search')}</span>
            </button>
          </div>
        </div>
        {h.sites?.length > 1 && (
          <div>
            <label htmlFor="careers-site" className="label text-base">{t('careers.site')}</label>
            <select id="careers-site" className="input min-h-12 text-base" value={site} onChange={(e) => search({ site: e.target.value })} data-testid="careers-site">
              <option value="">{t('careers.allSites')}</option>
              {h.sites.map((s) => <option key={s.id} value={s.id}>{s.name}{s.state ? `, ${s.state}` : ''}</option>)}
            </select>
          </div>
        )}
      </form>

      <section aria-labelledby="careers-list-title" className="space-y-3">
        <h2 id="careers-list-title" className="text-lg font-semibold" aria-live="polite">
          {jobs.isLoading ? t('careers.loading') : t('careers.jobsCount', { n: list.length })}
        </h2>
        {jobs.isError && <LoadError error={jobs.error} onRetry={jobs.refetch} retrying={jobs.isFetching} fallback={t('careers.errLoad')} />}
        {!jobs.isLoading && !jobs.isError && list.length === 0 && (
          <div className="card">
            <EmptyState icon={q || site ? Search : Briefcase} testid="careers-empty" title={q || site ? t('careers.noMatch') : t('careers.noJobs')}
              action={(q || site) ? (
                <button type="button" className="btn-secondary min-h-12 text-base" onClick={() => { setWords(''); search({ q: '', site: '' }) }}>
                  {t('careers.showAll')}
                </button>
              ) : null} />
          </div>
        )}
        <ul className="space-y-3">
          {list.map((j) => (
            <li key={j.code}>
              <Link to={keep(`/careers/${entityId}/jobs/${encodeURIComponent(j.code)}`)} data-testid="careers-job-card"
                className="card block p-4 hover:border-brand-300 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30">
                <h3 className="text-lg font-semibold text-slate-900 break-words" dir="auto">{j.title}</h3>
                {j.summary && <p className="mt-1 text-base text-slate-600 line-clamp-2" dir="auto">{j.summary}</p>}
                <JobFacts job={j} className="mt-2" />
                <span className="mt-3 inline-flex min-h-11 items-center rounded-lg bg-brand-600 px-4 text-base font-medium text-white">{t('careers.view')}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
      <MeeraChat entityId={entityId} name={name} />
    </Shell>
  )
}
