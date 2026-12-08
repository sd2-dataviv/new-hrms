import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Briefcase, CalendarClock, CheckCircle2, Loader2, Trash2 } from 'lucide-react'
import api from '../services/api'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { PUBLIC, Problem, isGone, sayError, statusOf, useLongDate } from '../components/linkCommon'
import { CAREERS_API, Loading, Notice, PlaceText, Shell, modeText, useServerLang, useUrlLang, useWhen } from '../components/careersCommon'
import { useI18n } from '../i18n'

/* Roadmap 29 D: the candidate's own link (/careers/link/:token): their applications in plain words,
 * a booked interview, "keep my details for future jobs" and "delete my data" (with a confirm step).
 *   GET /api/public/careers/link/{token}?lang   POST .../keep   POST .../erase   (?lang on each: texts and errors)
 * A refused link says why in the X-Reason header: invalid / expired / erased. */

const STAGE_TONE = {
  shortlisted: 'bg-emerald-100 text-emerald-900', interview: 'bg-brand-100 text-brand-900', selected: 'bg-emerald-600 text-white',
  rejected: 'bg-slate-200 text-slate-800', withdrawn: 'bg-slate-200 text-slate-800', on_hold: 'bg-amber-100 text-amber-900',
}

const reasonOf = (e) => e?.response?.headers?.['x-reason'] || ''

function linkProblem(t, e) {
  const why = reasonOf(e)
  if (why === 'erased') return t('careers.erased')
  if (why === 'expired' || (!why && statusOf(e) === 410)) return t('careers.linkExpired')
  return t('careers.linkBad')
}

function Application({ a }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const when = useWhen()
  const label = t(`careers.st_${a.stage}`)
  const help = t(`careers.stHelp_${a.stage}`)
  return (
    <li className="card p-4 space-y-2" data-testid="status-application">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-lg font-semibold min-w-0 break-words" dir="auto">{a.title}</h3>
        <span className={`rounded-full px-3 py-1 text-sm font-medium ${STAGE_TONE[a.stage] || 'bg-slate-100 text-slate-800'}`} data-testid="status-stage">
          {label.startsWith('careers.') ? a.stage_text : label}
        </span>
      </div>
      {!help.startsWith('careers.') && <p className="text-base text-slate-700">{help}</p>}
      {a.interview && (
        <div className="rounded-lg border border-brand-200 bg-brand-50 p-3 space-y-1" data-testid="status-interview">
          <p className="flex items-center gap-2 text-base font-medium">
            <CalendarClock size={18} aria-hidden="true" />
            {t('careers.interviewAt', { when: a.interview.label || when(a.interview.at) })}
          </p>
          <p className="text-sm text-slate-700">
            {[a.interview.round, modeText(t, a.interview.mode), a.interview.minutes && t('careers.minutes', { n: a.interview.minutes })].filter(Boolean).join(' · ')}
          </p>
          {a.interview.label && a.interview.timezone && <p className="text-sm text-slate-600">{t('careers.tzNote', { tz: a.interview.timezone })}</p>}
          {(a.interview.place || a.interview.mode === 'phone') && <p className="text-sm text-slate-700"><PlaceText place={a.interview.place} mode={a.interview.mode} /></p>}
        </div>
      )}
      <p className="text-sm text-slate-500 break-words">{t('careers.appliedOn', { date: longDate(a.applied_at) })} · {a.code}</p>
    </li>
  )
}

export default function CareersStatus() {
  const { token = '' } = useParams()
  const { t, lang } = useI18n()
  const longDate = useLongDate()
  const qc = useQueryClient()
  const urlLang = useUrlLang()
  const [qlang, setQlang] = useState(urlLang)
  const [sure, setSure] = useState(false)
  const [erased, setErased] = useState('')
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState(false)
  const base = `${CAREERS_API}/link/${encodeURIComponent(token)}`
  const q = useQuery({
    queryKey: ['careers-link', token, qlang],
    queryFn: () => api.get(base, { ...PUBLIC, params: qlang ? { lang: qlang } : {} }).then((r) => r.data),
    placeholderData: (prev) => prev,
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    enabled: !erased,
  })
  const d = q.data
  useServerLang(d?.language, urlLang)
  useEffect(() => {
    if (d && lang !== (qlang || d.language)) setQlang(lang)
  }, [lang, d]) // eslint-disable-line react-hooks/exhaustive-deps

  const keep = useMutation({
    mutationFn: () => api.post(`${base}/keep`, {}, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onSuccess: (r) => { setErr(''); setSaved(true); qc.setQueryData(['careers-link', token, qlang], (old) => (old ? { ...old, pool_consent: true, delete_after: r.delete_after } : old)) },
    onError: (e) => {
      if (reasonOf(e) === 'erased') { setErased(t('careers.erased')); return }
      setErr(isGone(e) ? linkProblem(t, e) : sayError(e, t('careers.errAction')))
    },
  })
  const erase = useMutation({
    mutationFn: () => api.post(`${base}/erase`, {}, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onSuccess: (r) => { setErr(''); setErased(r?.message || t('careers.erased')); qc.removeQueries({ queryKey: ['careers-link', token] }) },
    onError: (e) => {
      if (reasonOf(e) === 'erased') { setErased(t('careers.erased')); return }
      setErr(isGone(e) ? linkProblem(t, e) : sayError(e, t('careers.errAction')))
      setSure(false)
    },
  })

  let body
  if (erased) {
    body = (
      <div className="card p-5 space-y-2 border-emerald-200 bg-emerald-50/60" role="status" data-testid="status-erased">
        <p className="flex items-center gap-2 text-xl font-semibold text-emerald-800"><CheckCircle2 size={24} aria-hidden="true" /> {t('careers.erased')}</p>
      </div>
    )
  } else if (q.isLoading) body = <Loading />
  else if (q.isError) {
    body = reasonOf(q.error) === 'erased' ? <Notice title={t('careers.erased')} testid="status-erased" />
      : isGone(q.error) ? <Notice title={linkProblem(t, q.error)} testid="status-link-error" />
      : <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('careers.errLoad')} />
  } else {
    const apps = d.applications || []
    body = (
      <div className="space-y-4" data-testid="status-page">
        <section className="space-y-1">
          <h1 className="text-2xl font-semibold break-words" dir="auto">{t('careers.hello', { name: (d.name || '').split(' ')[0] })}</h1>
          <p className="text-base text-slate-600" dir="auto">{t('careers.statusCompany', { company: d.company })}</p>
        </section>
        {apps.length === 0 ? <div className="card"><EmptyState icon={Briefcase} compact title={t('careers.noApps')} /></div> : (
          <ul className="space-y-3">{apps.map((a) => <Application key={`${a.code}-${a.applied_at}`} a={a} />)}</ul>
        )}
        {d.entity_id && (
          <Link to={`/careers/${d.entity_id}`} className="btn-secondary w-full min-h-12 text-base justify-center">{t('careers.moreJobs')}</Link>
        )}

        <section className="card p-5 space-y-3" aria-labelledby="status-pool-title" data-testid="status-pool">
          <h2 id="status-pool-title" className="text-lg font-semibold">{t('careers.poolTitle')}</h2>
          {d.pool_consent ? (
            <p className="text-base" role={saved ? 'status' : undefined}>
              {saved ? t('careers.poolSaved') : d.delete_after ? t('careers.poolOn', { date: longDate(d.delete_after) }) : t('careers.poolOnNoDate')}
            </p>
          ) : (
            <>
              <p className="text-base text-slate-700">{d.delete_after ? t('careers.poolOffDate', { date: longDate(d.delete_after) }) : t('careers.poolOff')}</p>
              <button type="button" className="btn-primary w-full min-h-12 text-base justify-center" disabled={keep.isPending} onClick={() => keep.mutate()} data-testid="status-keep">
                {keep.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
                {keep.isPending ? t('careers.poolSaving') : t('careers.poolAsk')}
              </button>
            </>
          )}
        </section>

        <section className="card p-5 space-y-3 border-red-200" aria-labelledby="status-erase-title">
          <h2 id="status-erase-title" className="text-lg font-semibold">{t('careers.eraseTitle')}</h2>
          <p className="text-base text-slate-700">{t('careers.eraseText')}</p>
          {sure ? (
            <div className="space-y-2 rounded-lg bg-red-50 border border-red-200 p-3" data-testid="status-erase-confirm">
              <p className="text-base text-red-800" role="alert">{t('careers.eraseSure')}</p>
              <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 w-full min-h-12 text-base justify-center" disabled={erase.isPending}
                onClick={() => erase.mutate()} data-testid="status-erase-yes">
                {erase.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
                {erase.isPending ? t('careers.erasing') : t('careers.eraseYes')}
              </button>
              <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" disabled={erase.isPending} onClick={() => setSure(false)}>
                {t('careers.eraseNo')}
              </button>
            </div>
          ) : (
            <button type="button" className="btn-secondary text-red-700 w-full min-h-12 text-base justify-center" onClick={() => { setErr(''); setSure(true) }} data-testid="status-erase">
              <Trash2 size={18} aria-hidden="true" /> {t('careers.eraseOpen')}
            </button>
          )}
        </section>
        <Problem text={err} testid="status-error" />
      </div>
    )
  }
  return <Shell title={t('careers.statusTitle')}>{body}</Shell>
}
