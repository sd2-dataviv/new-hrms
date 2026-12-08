import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cake, PartyPopper } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadError from './LoadError'
import { splitErrors } from './expenseCommon'

/* Phase 16 B: My profile's switches: is my birthday (day and month only, never the year) and my work
 * anniversary posted in the company feed? Both on by default. */

const ROWS = [
  ['show_birthday', Cake, 'Show my birthday in the feed', 'Only the day and month, never the year. Your manager is reminded the day before.',
    'Your birthday will be shown in the feed', 'Your birthday will not be shown'],
  ['show_work_anniversary', PartyPopper, 'Show my work anniversary in the feed', 'e.g. "5 years at the company", on the day you joined.',
    'Your work anniversary will be shown in the feed', 'Your work anniversary will not be shown'],
]

export default function CelebrationSettings() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['feed-settings'], queryFn: () => api.get('/api/feed/me/settings').then((r) => r.data) })
  const save = useMutation({
    mutationFn: (body) => api.put('/api/feed/me/settings', body).then((r) => r.data),
    onSuccess: (d, body) => {
      qc.setQueryData(['feed-settings'], d)
      const row = ROWS.find(([k]) => k in body)
      if (row) toast.success(d[row[0]] ? row[4] : row[5])
    },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not save the celebration setting').toast),
  })
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your celebration settings" compact testId="cs-error" />
  const d = q.data
  return (
    <div className="card p-4 space-y-3" data-testid="celebration-settings">
      <h2 className="font-semibold text-slate-900">Celebrations in the Feed</h2>
      {ROWS.map(([key, Icon, label, hint]) => {
        const on = d ? d[key] !== false : true
        return (
          <div key={key} className="flex items-start gap-3">
            <Icon size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="font-medium text-slate-900">{label}</p>
              <p className="text-xs text-slate-500">{hint}</p>
              {key === 'show_birthday' && d && !d.has_date_of_birth && (
                <p className="text-xs text-amber-800 mt-0.5">HR has no date of birth for you yet, so nothing is posted.</p>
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
