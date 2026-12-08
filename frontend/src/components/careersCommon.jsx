import { useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, Briefcase, CalendarDays, Clock, Loader2, MapPin, Wallet } from 'lucide-react'
import api from '../services/api'
import { API_BASE } from '../services/config'
import { LANGS, LanguagePicker, useI18n } from '../i18n'
import { PUBLIC, statusOf, useLongDate } from './linkCommon'

/* Roadmap 29 D/E: what the candidate's public pages share (careers, status link, interview booking, drive token).
 * No sign-in: every call passes `__public` and the page's language (errors come back in it).
 * Language: ?lang= first, else the browser's / last choice. */

export const CAREERS_API = '/api/public/careers'
export const INTERVIEW_API = '/api/public/interview'
export const RESUME_MAX_MB = 10         // the server's limit (services/careers.RESUME_MAX)
export const RESUME_EXT = ['.pdf', '.doc', '.docx', '.jpg', '.jpeg', '.png', '.webp']

const isLang = (l) => LANGS.some((x) => x.code === l)

// ?lang=hi on the link picks the page's language once (not saved)
export function useUrlLang() {
  const [params] = useSearchParams()
  const { setLang } = useI18n()
  const want = params.get('lang')
  const done = useRef(false)
  useEffect(() => {
    if (done.current || !isLang(want)) return
    done.current = true
    setLang(want, { save: false })
  }, [want, setLang])
  return isLang(want) ? want : null
}

// The person's own language from the server, once, unless the link said ?lang=
export function useServerLang(serverLang, urlLang) {
  const { setLang } = useI18n()
  const done = useRef(false)
  useEffect(() => {
    if (done.current || urlLang || !isLang(serverLang)) return
    done.current = true
    setLang(serverLang, { save: false })
  }, [serverLang, urlLang, setLang])
}

// A server URL (logo, QR): absolute as given, else under the API's base
export const serverUrl = (u) => (!u ? '' : /^https?:\/\//i.test(u) ? u : `${API_BASE}${u}`)

export function useCareersHome(entityId) {
  const { lang } = useI18n()
  return useQuery({
    queryKey: ['careers-home', entityId, lang],
    queryFn: () => api.get(`${CAREERS_API}/${encodeURIComponent(entityId)}`, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    placeholderData: (prev) => prev,
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    staleTime: 5 * 60_000,
  })
}

export const isMissing = (e) => [404, 410, 422].includes(statusOf(e))

export function Shell({ title, homeTo, children, wide = false, logo = '', company = '' }) {
  const { t } = useI18n()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200">
        <div className={`${wide ? 'max-w-3xl' : 'max-w-xl'} mx-auto px-4 py-3 flex items-center justify-between gap-3`}>
          <p className="text-lg font-semibold flex items-center gap-2 min-w-0">
            {logo ? <img src={serverUrl(logo)} alt={t('careers.logoAlt', { company })} className="h-8 w-auto max-w-[6rem] shrink-0 object-contain" data-testid="careers-logo" />
              : <Briefcase size={20} className="text-brand-600 shrink-0" aria-hidden="true" />}
            {homeTo ? <Link to={homeTo} className="truncate hover:underline">{title}</Link> : <span className="truncate">{title}</span>}
          </p>
          <LanguagePicker compact save={false} />
        </div>
      </header>
      <main className={`${wide ? 'max-w-3xl' : 'max-w-xl'} mx-auto px-4 py-5 pb-28 space-y-4 text-base`}>{children}</main>
    </div>
  )
}

export function Loading() {
  const { t } = useI18n()
  return (
    <p className="flex items-center gap-2 text-slate-500" role="status">
      <Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('careers.loading')}
    </p>
  )
}

export function Notice({ title, text, children, testid }) {
  return (
    <div className="card p-5 space-y-3 border-amber-200 bg-amber-50/60" role="alert" data-testid={testid}>
      <p className="flex items-start gap-2 text-lg font-medium text-amber-900">
        <AlertTriangle size={20} className="mt-1 shrink-0" aria-hidden="true" />
        <span className="min-w-0 break-words">{title}</span>
      </p>
      {text && <p className="text-base text-amber-900/80">{text}</p>}
      {children}
    </div>
  )
}

// "Mon 3 Dec, 10:30" from a UTC time, in this browser's time zone
export function useWhen() {
  const { fmtDate, fmtTime } = useI18n()
  return (iso) => {
    if (!iso) return ''
    const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
    if (Number.isNaN(d.getTime())) return iso
    return `${fmtDate(d, { weekday: 'short', day: 'numeric', month: 'short' })}, ${fmtTime(d)}`
  }
}

// A place that is a link (video call) opens; else plain text
export function PlaceText({ place, mode }) {
  const { t } = useI18n()
  if (!place) return mode === 'phone' ? <span>{t('careers.phoneCall')}</span> : null
  if (/^https?:\/\//i.test(place)) {
    return <a href={place} target="_blank" rel="noopener noreferrer" className="text-brand-700 underline underline-offset-4 break-all">{t('careers.videoLink')}</a>
  }
  return <span dir="auto" className="break-words">{place}</span>
}

export const modeText = (t, mode) => (mode ? t(`careers.mode_${mode}`) : '')

// Keeps ?src= (and ?lang=) on links within the careers pages
export function useKeepQuery() {
  const [params] = useSearchParams()
  const keep = new URLSearchParams()
  for (const k of ['src', 'lang']) if (params.get(k)) keep.set(k, params.get(k))
  const q = keep.toString()
  return (path) => (q ? `${path}?${q}` : path)
}

// A job's place, type / shift, pay and dates (cards and the job page)
export function JobFacts({ job, className = '' }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const type = job.employment_type ? t(`careers.type_${job.employment_type}`) : ''
  return (
    <ul className={`flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-600 ${className}`}>
      {job.location?.name && <li className="inline-flex items-center gap-1 max-w-full"><MapPin size={15} className="shrink-0" aria-hidden="true" /><span dir="auto" className="min-w-0 break-words">{job.location.name}{job.location.state ? `, ${job.location.state}` : ''}</span></li>}
      {(job.shift || type) && (
        <li className="inline-flex items-center gap-1"><Clock size={15} aria-hidden="true" />
          <span dir="auto">{[type.startsWith('careers.') ? job.employment_type : type, job.shift && t('careers.shift', { shift: job.shift })].filter(Boolean).join(' · ')}</span>
        </li>
      )}
      {job.pay_text && <li className="inline-flex items-center gap-1 font-medium text-slate-800"><Wallet size={15} aria-hidden="true" /><span dir="auto">{job.pay_text}</span></li>}
      {(job.posted_on || job.closes_on) && (
        <li className="inline-flex items-center gap-1"><CalendarDays size={15} aria-hidden="true" />
          <span>{[job.posted_on && t('careers.posted', { date: longDate(job.posted_on) }), job.closes_on && t('careers.closes', { date: longDate(job.closes_on) })].filter(Boolean).join(' · ')}</span>
        </li>
      )}
    </ul>
  )
}
