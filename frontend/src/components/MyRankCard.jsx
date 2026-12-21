import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Trophy } from 'lucide-react'
import api from '../services/api'
import { useI18n } from '../i18n'

/* Roadmap 43 C: "My Rank" on My Dashboard: each leaderboard I am on this period, my place and the next step. */

const num = (n) => (Number.isInteger(n) ? n : +Number(n).toFixed(1))

export default function MyRankCard() {
  const { t, fmtDate } = useI18n()
  const { data } = useQuery({ queryKey: ['my-ranks'], queryFn: () => api.get('/api/leaderboards/me').then((r) => r.data), staleTime: 300_000 })
  if (!data?.length) return null
  const period = (k) => (/^\d{4}-\d{2}$/.test(k) ? fmtDate(`${k}-01`, { month: 'long', year: 'numeric' }) : k.replace(/^(\d{4})-(Q\d)$/, '$2 $1'))
  const measure = (key, label) => { const k = `lb.m.${key}`; const s = t(k); return s === k ? label : s }
  return (
    <section className="card p-5 space-y-3" data-testid="my-rank">
      <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2"><Trophy size={18} className="text-brand-600" aria-hidden="true" /> {t('lb.my_rank')}</h2>
      <ul className="grid gap-3 sm:grid-cols-2">
        {data.map((b) => {
          const me = b.me
          return (
            <li key={b.id} className="rounded-[10px] border border-slate-200 p-4" data-testid={`my-rank-${b.id}`}>
              <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{b.name}</p>
              <p className="text-xs text-slate-500">{period(b.period)}</p>
              {me ? (
                <>
                  <p className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">{t('lb.rank_of', { rank: me.rank, of: me.of })}</p>
                  <p className="text-sm text-slate-600 tabular-nums">{t('lb.score', { score: num(me.score) })}{me.in_top ? ` · ${t('lb.in_top', { n: me.top_n })}` : ''}</p>
                  <p className="mt-1 text-sm text-slate-700">
                    {!me.target_rank ? t('lb.at_top') : me.in_top ? t('lb.to_next', { p: num(me.points_needed), r: me.target_rank })
                      : t('lb.to_top', { p: num(me.points_needed), n: me.top_n })}
                  </p>
                  {me.focus_key && <p className="text-xs text-slate-500">{t('lb.focus', { m: measure(me.focus_key, me.focus) })}</p>}
                </>
              ) : <p className="mt-2 text-sm text-slate-500">{t('lb.not_ranked')}</p>}
              <Link to={`/performance?tab=boards&board=${b.id}`} className="mt-1 inline-flex min-h-10 items-center text-sm font-medium text-brand-700 hover:underline sm:mt-2 sm:min-h-0">{t('lb.see')}</Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
