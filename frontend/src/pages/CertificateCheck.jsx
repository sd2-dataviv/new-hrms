import { useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { BadgeCheck, AlertTriangle } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { LanguagePicker, useI18n } from '../i18n'
import { PUBLIC } from '../components/linkCommon'

/* Roadmap 34 J: the certificate's QR code opens this (no sign-in): valid or expired, for whom, which course. */

export default function CertificateCheck() {
  const { number } = useParams()
  const [params] = useSearchParams()
  const { t, fmtDate } = useI18n()
  const q = useQuery({
    queryKey: ['cert-check', number, params.get('k')], retry: 0,
    queryFn: () => api.get(`/api/public/learning/certificates/${encodeURIComponent(number)}`, { params: { k: params.get('k') || '' }, ...PUBLIC }).then((r) => r.data),
  })
  const d = q.data
  const day = (x) => (x ? fmtDate(x, { day: 'numeric', month: 'long', year: 'numeric' }) : '—')
  return (
    <main className="min-h-screen bg-slate-50 flex items-start justify-center p-4 sm:p-10">
      <div className="w-full max-w-md space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold text-slate-900">{t('learning.check.title')}</h1>
          <LanguagePicker compact save={false} />
        </div>
        {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : !d.found ? (
          <div className="card p-5 flex items-start gap-3 text-red-700 border-red-200 bg-red-50" data-testid="cert-not-found">
            <AlertTriangle size={20} className="shrink-0" aria-hidden="true" /> <p>{t('learning.check.not_found')}</p>
          </div>
        ) : (
          <div className={`card p-5 space-y-3 ${d.valid ? 'border-emerald-200' : 'border-amber-200'}`} data-testid="cert-result">
            <p className={`flex items-center gap-2 font-semibold ${d.valid ? 'text-emerald-700' : 'text-amber-700'}`}>
              {d.valid ? <BadgeCheck size={20} aria-hidden="true" /> : <AlertTriangle size={20} aria-hidden="true" />}
              {d.valid ? t('learning.check.valid') : t('learning.check.expired')}
            </p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
              <dt className="text-slate-500">{t('learning.check.name')}</dt><dd className="font-medium text-slate-900" dir="auto">{d.name}</dd>
              <dt className="text-slate-500">{t('learning.check.course')}</dt><dd dir="auto">{d.course}</dd>
              <dt className="text-slate-500">{t('learning.check.completed')}</dt><dd>{day(d.completed_on)}</dd>
              <dt className="text-slate-500">{t('learning.check.until')}</dt><dd>{d.valid_until ? day(d.valid_until) : t('learning.no_expiry')}</dd>
              <dt className="text-slate-500">{t('learning.check.number')}</dt><dd dir="ltr">{d.number}</dd>
            </dl>
          </div>
        )}
      </div>
    </main>
  )
}
