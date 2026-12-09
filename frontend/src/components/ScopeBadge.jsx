import { useQuery } from '@tanstack/react-query'
import { Network } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'

/* For an HR Head limited to some entities: which ones every screen shows. */
export default function ScopeBadge() {
  const { user } = useAuth()
  const { data } = useQuery({
    queryKey: ['org-scope'],
    queryFn: () => api.get('/api/org/scope').then((r) => r.data),
    enabled: user?.role === 'admin',
    staleTime: 60_000,
  })
  if (user?.role !== 'admin' || !data || data.group_hr) return null   // the same query also runs for staff (Hijri dates)
  return (
    <span className="hidden sm:inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 text-xs font-medium"
      title="You see only these entities" data-testid="scope-badge">
      <Network size={13} /> {data.label}
    </span>
  )
}
