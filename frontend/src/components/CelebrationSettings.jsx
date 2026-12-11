import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cake, PartyPopper } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadError from './LoadError'
import { splitErrors } from './expenseCommon'
import { useI18n } from '../i18n'

/* Phase 16 B: My profile's switches: is my birthday (day and month only, never the year) and my work
 * anniversary posted in the company feed? Both on by default. */

// [setting, icon, its profile.cel.* key]
const ROWS = [
  ['show_birthday', Cake, 'birthday'],
  ['show_work_anniversary', PartyPopper, 'anniversary'],
]

export default function CelebrationSettings() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['feed-settings'], queryFn: () => api.get('/api/feed/me/settings').then((r) => r.data) })
  const save = useMutation({
    mutationFn: (body) => api.put('/api/feed/me/settings', body).then((r) => r.data),
    onSuccess: (d, body) => {
      qc.setQueryData(['feed-settings'], d)
      const row = ROWS.find(([k]) => k in body)
      if (row) toast.success(t(`profile.cel.${row[2]}_${d[row[0]] ? 'on' : 'off'}`))
    },
    onError: (e) => toast.error(splitErrors(e, [], t('profile.cel.save_failed')).toast),
  })
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('profile.cel.load_failed')} compact testId="cs-error" />
  const d = q.data
  return (
    <div className="card p-4 space-y-3" data-testid="celebration-settings">
      <h2 className="font-semibold text-slate-900">{t('profile.cel.title')}</h2>
      {ROWS.map(([key, Icon, name]) => {
        const on = d ? d[key] !== false : true
        const label = t(`profile.cel.${name}`)
        return (
          <div key={key} className="flex items-start gap-3">
            <Icon size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="font-medium text-slate-900">{label}</p>
              <p className="text-xs text-slate-500">{t(`profile.cel.${name}_hint`)}</p>
              {key === 'show_birthday' && d && !d.has_date_of_birth && (
                <p className="text-xs text-amber-800 mt-0.5">{t('profile.cel.no_dob')}</p>
              )}
            </div>
            <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={!d || save.isPending}
              onClick={() => save.mutate({ [key]: !on })} data-testid={`cs-${key}`}
              className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition ${on ? 'bg-brand-600' : 'bg-slate-300'} disabled:opacity-60`}>
              <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${on ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
