import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Award, ThumbsDown, CheckCircle2, ChevronRight } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { fmtDay } from './journeyCommon'
import { RatingBadge, POTENTIAL_LABEL, DEFAULT_SCALE } from './performanceCommon'

/* Phase 15 B: a person's past final ratings (released review cycles), for the employee page.
 * The person, their managers and HR may see it (checked server-side). */

export default function PastRatings({ employeeId }) {
  const q = useQuery({
    queryKey: ['perf-ratings', String(employeeId)],
    queryFn: () => api.get(`/api/performance/employees/${employeeId}/ratings`).then((r) => r.data),
    enabled: !!employeeId,
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="past-ratings-title" data-testid="past-ratings">
      <h2 id="past-ratings-title" className="section-title mb-0 flex items-center gap-1.5"><Award size={15} className="text-brand-600" aria-hidden="true" /> Performance Ratings</h2>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load the ratings" testId="past-ratings-error" />
      ) : !q.data.length ? (
        <EmptyState icon={Award} title="No released reviews yet" text="Ratings show here once a review cycle is released." testid="past-ratings-empty" compact />
      ) : (
        <ul className="divide-y divide-slate-100" data-testid="past-ratings-list">
          {q.data.map((r) => {
            const scale = DEFAULT_SCALE.length === r.scale_max ? DEFAULT_SCALE : Array.from({ length: r.scale_max }, (_, i) => ({ value: i + 1, label: i + 1 === r.final_rating ? r.label : String(i + 1) }))
            return (
              <li key={r.form_id}>
                <Link to={`/performance/forms/${r.form_id}`} className="py-2 flex items-center gap-2 min-h-11 hover:bg-slate-50 rounded" data-testid={`past-rating-${r.form_id}`}>
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium text-slate-900 truncate" title={r.cycle.name}>{r.cycle.name} <span className="text-xs font-normal text-slate-500">· {fmtDay(r.cycle.period_end)}</span></p>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5">
                      <RatingBadge value={r.final_rating} scale={scale} />
                      {r.potential && <span className="text-xs text-slate-600">{POTENTIAL_LABEL[r.potential]} potential</span>}
                      {r.disagreed ? <span className="text-xs text-red-700 inline-flex items-center gap-1"><ThumbsDown size={11} aria-hidden="true" /> disagreed</span>
                        : r.acknowledged && <span className="text-xs text-emerald-700 inline-flex items-center gap-1"><CheckCircle2 size={11} aria-hidden="true" /> acknowledged</span>}
                    </div>
                  </div>
                  <ChevronRight size={15} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

/* The dashboard card: what waits for me in performance (a self review, feedback asked of me, my rating to
 * acknowledge, my team's reviews to write). Nothing to do: nothing shown. */
export function PerformanceCard() {
  const q = useQuery({ queryKey: ['perf-me'], queryFn: () => api.get('/api/performance/me').then((r) => r.data), staleTime: 60_000 })
  const d = q.data
  if (!d) return null
  const self = d.forms.find((f) => f.status === 'self')
  const ack = d.forms.find((f) => f.status === 'released')
  const peers = d.peer_requests.filter((p) => p.status === 'approved').length
  const team = d.team.filter((f) => f.can_edit).length
  const lines = [
    self && { to: `/performance/forms/${self.id}`, text: `Your self review: ${self.cycle?.name}`, testid: 'perfcard-self' },
    ack && { to: `/performance/forms/${ack.id}`, text: `Your review is ready: see your rating`, testid: 'perfcard-ack' },
    peers > 0 && { to: '/performance', text: `${peers} colleague${peers === 1 ? '' : 's'} asked for your feedback`, testid: 'perfcard-peers' },
    team > 0 && { to: '/performance?tab=team', text: `${team} team review${team === 1 ? '' : 's'} to write`, testid: 'perfcard-team' },
  ].filter(Boolean)
  if (!lines.length) return null
  return (
    <section className="card p-4 space-y-1" aria-labelledby="perf-card-title" data-testid="performance-card">
      <h2 id="perf-card-title" className="section-title mb-1 flex items-center gap-1.5"><Award size={15} className="text-brand-600" aria-hidden="true" /> Performance</h2>
      <ul>
        {lines.map((l) => (
          <li key={l.testid}>
            <Link to={l.to} className="flex items-center gap-2 min-h-11 text-sm text-slate-800 hover:text-brand-700" data-testid={l.testid}>
              <span className="flex-1 min-w-0 truncate" title={l.text}>{l.text}</span>
              <ChevronRight size={15} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
