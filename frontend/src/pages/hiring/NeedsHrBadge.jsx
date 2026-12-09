import { useQuery } from '@tanstack/react-query'
import api from '../../services/api'

// Roadmap 29 D: how many conversations need HR, on the Conversations tab (polled while Hiring is open)
export default function NeedsHrBadge() {
  const q = useQuery({
    queryKey: ['hiring', 'conversations', 'count'],
    queryFn: () => api.get('/api/recruit/conversations/count').then((r) => r.data.needs_hr),
    refetchInterval: 60_000, staleTime: 30_000, retry: false,
  })
  if (!q.data) return null
  return (
    <span className="relative rounded-full bg-amber-700 text-white text-[11px] font-semibold px-1.5 min-w-5 text-center tabular-nums"
      data-testid="conv-tab-badge"><span aria-hidden="true">{q.data > 99 ? '99+' : q.data}</span><span className="sr-only">({q.data} need HR)</span></span>
  )
}
