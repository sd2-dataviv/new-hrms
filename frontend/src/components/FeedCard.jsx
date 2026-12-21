import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Newspaper, ChevronRight, Pin } from 'lucide-react'
import api from '../services/api'
import LoadError from './LoadError'
import { fmtWhen } from './journeyCommon'
import { KindBadge } from './feedCommon'
import EmptyState from './EmptyState'

/* Phase 16 B: the dashboard card: my latest 3 posts (pinned first) and "Open the feed". */
export default function FeedCard() {
  const q = useQuery({ queryKey: ['feed-card'], queryFn: () => api.get('/api/feed', { params: { limit: 3 } }).then((r) => r.data) })
  const items = (q.data?.items || []).slice(0, 3)
  return (
    <section className="card p-5 space-y-3" data-testid="feed-card" aria-labelledby="feed-card-title">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="feed-card-title" className="text-sm font-semibold text-slate-900 flex items-center gap-2">
          <Newspaper size={16} className="text-brand-600" aria-hidden="true" /> Company Feed
        </h2>
        <Link to="/feed" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="feed-card-open">
          Open the Feed <ChevronRight size={14} className="rtl:rotate-180" aria-hidden="true" />
        </Link>
      </div>
      {q.isLoading ? (
        <div className="space-y-2" aria-hidden="true">{[0, 1, 2].map((i) => <div key={i} className="h-12 rounded-lg bg-slate-100 animate-pulse" />)}</div>
      ) : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the feed" compact testId="feed-card-error" />
      ) : !items.length ? (
        <EmptyState compact icon={Newspaper} testid="feed-card-empty" title="Nothing in the Feed Yet" text="Announcements, celebrations and praise show here." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {items.map((it) => (
            <li key={it.key} data-testid={`feed-card-${it.key}`}>
              <Link to={it.source === 'post' ? `/feed?post=${it.id}` : '/feed'} className="block py-2.5 min-h-11 hover:bg-slate-50 rounded-lg -mx-2 px-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <KindBadge kind={it.kind} />
                  {it.pinned && <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-brand-700"><Pin size={11} aria-hidden="true" /> Pinned</span>}
                  <time className="text-[11px] text-slate-500 ms-auto" dateTime={it.created_at}>{fmtWhen(it.created_at)}</time>
                </div>
                <p className="text-sm text-slate-800 mt-1 line-clamp-2 break-words" dir="auto">
                  {it.title ? <span className="font-semibold">{it.title}: </span> : null}{it.text}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
