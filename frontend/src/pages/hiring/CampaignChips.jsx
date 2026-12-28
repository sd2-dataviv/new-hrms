import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Flag } from 'lucide-react'
import api from '../../services/api'

/* §78 K: the campaigns a vacancy is in, on its page (HR) */
const STATUS = { planned: ['Planned', 'bg-sky-50 text-sky-700'], running: ['Running', 'bg-emerald-50 text-emerald-700'],
  ended: ['Ended', 'bg-slate-100 text-slate-700'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-600'] }

export default function CampaignChips({ vacancyId }) {
  const q = useQuery({
    queryKey: ['hiring', 'campaigns', { vacancy_id: vacancyId }],
    queryFn: () => api.get('/api/recruit/campaigns', { params: { vacancy_id: vacancyId } }).then((r) => r.data),
    staleTime: 60_000, retry: false,
  })
  if (!q.data?.length) return null
  return (
    <p className="flex flex-wrap items-center gap-1.5 text-xs text-slate-600" data-testid="vacancy-campaigns">
      <Flag size={13} aria-hidden="true" /> Campaigns:
      {q.data.map((c) => {
        const [label, tone] = STATUS[c.status] || STATUS.ended
        return (
          <Link key={c.id} to={`/hiring/campaigns/${c.id}`} className={`chip hover:underline ${tone}`} data-testid="vacancy-campaign-chip">
            {c.name} · {label}
          </Link>
        )
      })}
    </p>
  )
}
