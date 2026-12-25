import { useQuery } from '@tanstack/react-query'
import api from '../../services/api'
import { CountBadge } from '../../components/hiringCommon'

// Roadmap 29 D: how many conversations need HR, on the Conversations tab (polled while Hiring is open)
export default function NeedsHrBadge() {
  const q = useQuery({
    queryKey: ['hiring', 'conversations', 'count'],
    queryFn: () => api.get('/api/recruit/conversations/count').then((r) => r.data.needs_hr),
    refetchInterval: 60_000, staleTime: 30_000, retry: false,
  })
  return <CountBadge n={q.data} what="need HR" testid="conv-tab-badge" />
}
