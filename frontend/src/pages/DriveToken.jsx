import { useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, MapPin } from 'lucide-react'
import api from '../services/api'
import LoadError from '../components/LoadError'
import { PUBLIC, isGone, statusOf, useLongDate } from '../components/linkCommon'
import { INTERVIEW_API, Loading, Notice, Shell, serverUrl, useUrlLang } from '../components/careersCommon'
import { useI18n } from '../i18n'

/* Roadmap 29 E: a walk-in drive token (/interview/token/:code), shown at the gate. No sign-in.
 *   GET /api/public/interview/token/{code}?lang  -> {number, status, name, code, qr, drive{title, day, starts, ends, venue, location, status}}
 * The QR image (qr -> .../qr.png) is for the gate's scanner; the code is also shown large to type. */

const TONE = { issued: 'bg-amber-100 text-amber-900', checked_in: 'bg-emerald-100 text-emerald-900', tested: 'bg-brand-100 text-brand-900',
  done: 'bg-emerald-600 text-white', no_show: 'bg-slate-200 text-slate-800' }

export default function DriveToken() {
  const { code = '' } = useParams()
  const { t, lang } = useI18n()
  const longDate = useLongDate()
  useUrlLang()
  const q = useQuery({
    queryKey: ['drive-token', code, lang],
    queryFn: () => api.get(`${INTERVIEW_API}/token/${encodeURIComponent(code)}`, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    placeholderData: (prev) => prev,
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchInterval: (query) => (query.state.error ? false : 30_000),
  })
  const d = q.data
  let body
  if (q.isLoading) body = <Loading />
  else if (q.isError) {
    body = isGone(q.error) ? <Notice title={t('careers.tokenBad')} testid="drive-token-error" />
      : <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('careers.errLoad')} />
  } else {
    const dr = d.drive || {}
    const status = t(`careers.tok_${d.status}`)
    body = (
      <div className="space-y-4" data-testid="drive-token">
        {dr.status === 'cancelled' && <Notice title={t('careers.driveCancelled')} testid="drive-cancelled" />}
        {dr.status === 'done' && <p className="card p-4 text-base border-slate-300 bg-slate-100">{t('careers.driveDone')}</p>}
        <section className="card p-6 text-center space-y-3">
          {d.name && <p className="text-lg" dir="auto">{t('careers.hello', { name: d.name })}</p>}
          <p className="text-sm font-medium uppercase tracking-wide text-slate-600">{t('careers.tokenNumber')}</p>
          <p className="text-8xl font-bold leading-none text-brand-700 tabular-nums" dir="ltr" data-testid="drive-token-number">{d.number}</p>
          <p className="text-base text-slate-700">{t('careers.tokenShow')}</p>
          <p className="text-sm text-slate-600">{t('careers.tokenStatus')}</p>
          <p><span className={`inline-block rounded-full px-4 py-1.5 text-base font-semibold ${TONE[d.status] || 'bg-slate-100 text-slate-800'}`} data-testid="drive-token-status">
            {status.startsWith('careers.') ? d.status : status}
          </span></p>
        </section>
        <section className="card p-5 space-y-2">
          <h1 className="text-xl font-semibold" dir="auto">{dr.title}</h1>
          {dr.day && (
            <p className="flex items-center gap-2 text-base"><CalendarDays size={18} className="shrink-0" aria-hidden="true" />
              <span>{t('careers.tokenWhen', { date: longDate(dr.day), from: dr.starts, to: dr.ends })}</span>
            </p>
          )}
          {(dr.venue || dr.location) && (
            <p className="flex items-start gap-2 text-base"><MapPin size={18} className="mt-1 shrink-0" aria-hidden="true" />
              <span dir="auto">{[dr.venue, dr.location].filter(Boolean).join(', ')}</span>
            </p>
          )}
        </section>
        <section className="card p-5 text-center space-y-2">
          {d.qr && (
            <img src={serverUrl(d.qr)} alt={t('careers.tokenQr')} width="240" height="240" data-testid="drive-token-qr"
              className="mx-auto h-60 w-60 max-w-full [image-rendering:pixelated]" />
          )}
          <p className="text-sm text-slate-600">{t('careers.tokenCode')}</p>
          <p className="font-mono text-3xl font-bold tracking-widest break-all select-all" dir="ltr" data-testid="drive-token-code">{d.code}</p>
        </section>
      </div>
    )
  }
  return <Shell title={t('careers.tokenTitle')}>{body}</Shell>
}
