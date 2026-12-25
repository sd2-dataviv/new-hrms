import { useQuery } from '@tanstack/react-query'
import api from '../../services/api'
import { CountBadge } from '../../components/hiringCommon'

// §70: the hiring manager's (or stand-in's) open shortlist requests and adverts to approve; HR: every open request
export function useShortlist(vacancyId = null, options = {}) {
  return useQuery({
    queryKey: ['hiring', 'shortlist', vacancyId ? { vacancy_id: vacancyId } : {}],
    queryFn: () => api.get('/api/recruit/shortlist', { params: vacancyId ? { vacancy_id: vacancyId } : {} }).then((r) => r.data),
    staleTime: 30_000, ...options,
  })
}

// HR sees every open request; the server says who may decide (the hiring manager or the person standing in)
export const decidesFor = (r) => !!r.can_decide

// the To Shortlist tab's count: what waits for this person (polled while Hiring is open)
export default function ShortlistBadge() {
  const q = useShortlist(null, { refetchInterval: 60_000, retry: false })
  const n = q.data ? (q.data.requests || []).filter((r) => decidesFor(r)).length + (q.data.adverts || []).length : 0
  return <CountBadge n={n} what="waiting for you" testid="shortlist-tab-badge" />
}
