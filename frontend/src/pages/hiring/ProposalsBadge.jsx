import { useQuery } from '@tanstack/react-query'
import api from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { CountBadge } from '../../components/hiringCommon'

// §77: the JD template changes managers proposed, waiting for HR (HR sees all; a manager only their own)
export function usePendingProposals(enabled = true, options = {}) {
  return useQuery({
    queryKey: ['hiring', 'template-proposals', 'pending'],
    queryFn: () => api.get('/api/recruit/template-proposals', { params: { status: 'pending' } }).then((r) => r.data),
    enabled, ...options,
  })
}

// the Templates tab's count for HR who decide (not their own, not an auditor); a manager sees none
export default function ProposalsBadge() {
  const { user, can } = useAuth()
  const decides = user?.role === 'admin' && !(typeof can === 'function' && can('hr.auditor'))
  const q = usePendingProposals(decides, { refetchInterval: 60_000, staleTime: 30_000, retry: false })
  const n = decides ? (q.data || []).filter((p) => p.proposed_by_id !== user?.id).length : 0
  return <CountBadge n={n} what="waiting for you" testid="templates-tab-badge" />
}
