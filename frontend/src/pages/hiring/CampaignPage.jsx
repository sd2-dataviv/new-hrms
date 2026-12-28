import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Ban, CalendarClock, Loader2, Pencil } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { money } from '../../services/money'
import { errorText } from '../../services/errors'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { fmtDay, fmtWhen } from '../../components/journeyCommon'
import { CHANNELS, ConfirmDialog, StatusBadge, cap } from '../../components/hiringCommon'
import { CAMPAIGN_KEYS, CampaignBadge, CampaignDialog } from './Campaigns'

/* §78 K: one campaign: spend against budget per channel, applications by source, shortlisted, hired, cost per hire,
 * its vacancies and its date history. */

const th = 'px-4 py-2 font-medium'

function Stat({ label, value, note, tone = '', testid }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3" data-testid={testid}>
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`text-xl font-semibold tabular-nums ${tone || 'text-slate-900'}`}>{value}</p>
      {note && <p className="text-xs text-slate-500">{note}</p>}
    </div>
  )
}

export default function CampaignPage() {
  const { id } = useParams()
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const q = useQuery({ queryKey: ['hiring', 'campaign', Number(id)], queryFn: () => api.get(`/api/recruit/campaigns/${id}`).then((r) => r.data) })
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/recruit/campaigns/${id}/cancel`).then((r) => r.data),
    onSuccess: () => { CAMPAIGN_KEYS.forEach((k) => qc.invalidateQueries({ queryKey: k })); setCancelling(false); toast.success('Campaign cancelled') },
    onError: (e) => { setCancelling(false); toast.error(errorText(e, 'Could not cancel the campaign')) },
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const c = q.data
  const n = c.numbers
  const cur = c.currency
  const open = ['planned', 'running'].includes(c.status)
  return (
    <div className="space-y-4" data-testid="campaign-page">
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-start gap-3">
          <Link to="/hiring/campaigns" className="btn-icon text-slate-500 hover:bg-slate-100" aria-label="Back to campaigns" title="Back to campaigns"><ArrowLeft size={18} aria-hidden="true" /></Link>
          <div className="flex-1 min-w-0">
            <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere] flex flex-wrap items-center gap-2">{c.name} <CampaignBadge status={c.status} testid="campaign-status" /></h2>
            <p className="text-sm text-slate-500">{fmtDay(c.starts_on)} – {fmtDay(c.ends_on)}{c.owner_name ? ` · Owner ${c.owner_name}` : ''} · {c.close_posts ? 'Its live posts close at the end' : 'Its posts stay live at the end'}</p>
            {c.purpose && <p className="mt-1 text-sm text-slate-700 [overflow-wrap:anywhere]">{c.purpose}</p>}
          </div>
          {open && (
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary text-sm" onClick={() => setEditing(true)} data-testid="campaign-page-edit"><Pencil size={15} aria-hidden="true" /> Edit</button>
              <button type="button" className="btn-secondary text-sm text-red-700" onClick={() => setCancelling(true)} data-testid="campaign-cancel"><Ban size={15} aria-hidden="true" /> Cancel Campaign</button>
            </div>
          )}
        </div>
        <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-6" data-testid="campaign-numbers">
          <Stat label="Budget" value={n.budget == null ? '—' : money(n.budget, cur)} testid="campaign-budget-total" />
          <Stat label="Spend" value={money(n.spend, cur)} tone={n.over ? 'text-red-700' : ''} testid="campaign-spend"
            note={n.budget == null ? 'Posts and agency fees' : n.over ? `${money(-n.left, cur)} over` : `${money(n.left, cur)} left`} />
          <Stat label="Applications" value={n.applications} testid="campaign-applications" />
          <Stat label="Shortlisted" value={n.shortlisted} testid="campaign-shortlisted" />
          <Stat label="Hired" value={n.hired} testid="campaign-hired" />
          <Stat label="Cost per Hire" value={n.cost_per_hire == null ? '—' : money(n.cost_per_hire, cur)} testid="campaign-cost-per-hire" />
        </div>
        {n.other_currency_posts > 0 && <p className="text-xs text-amber-800">{n.other_currency_posts} post cost{n.other_currency_posts === 1 ? ' is' : 's are'} in another currency and not added.</p>}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card overflow-x-auto" aria-labelledby="cp-spend" data-testid="campaign-channels-table">
          <h3 id="cp-spend" className="px-4 pt-3 font-semibold text-slate-900">Spend Against Budget</h3>
          <p className="px-4 text-xs text-slate-500">Posts of its vacancies started in its dates, and agency fees of its joiners.</p>
          {!n.channels.length ? <EmptyState compact title="No Spend Yet" text="Post costs and agency fees show here, by channel." /> : (
            <table className="w-full min-w-[420px] text-sm mt-2">
              <thead className="table-head"><tr>
                <th scope="col" className={`${th} text-start`}>Channel</th>
                {['Budget', 'Spend', 'Left'].map((h) => <th key={h} scope="col" className={`${th} text-end`}>{h}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {n.channels.map((r) => (
                  <tr key={r.channel} data-testid={`campaign-channel-${r.channel}`}>
                    <td className="px-4 py-2">{CHANNELS[r.channel] || cap(r.channel)}</td>
                    <td className="px-4 py-2 text-end tabular-nums">{r.budget == null ? '—' : money(r.budget, cur)}</td>
                    <td className={`px-4 py-2 text-end tabular-nums ${r.over ? 'font-medium text-red-700' : ''}`}>{money(r.spend, cur)}</td>
                    <td className="px-4 py-2 text-end tabular-nums">{r.left == null ? '—' : r.over ? `${money(-r.left, cur)} over` : money(r.left, cur)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section className="card overflow-x-auto" aria-labelledby="cp-sources" data-testid="campaign-sources">
          <h3 id="cp-sources" className="px-4 pt-3 font-semibold text-slate-900">Applications by Source</h3>
          <p className="px-4 text-xs text-slate-500">Applications to its vacancies while it ran.</p>
          {!n.by_source.length ? <EmptyState compact title="No Applications Yet" text="Applications to its vacancies count here while it runs." /> : (
            <table className="w-full min-w-[420px] text-sm mt-2">
              <thead className="table-head"><tr>
                <th scope="col" className={`${th} text-start`}>Source</th>
                {['Applications', 'Shortlisted', 'Hired'].map((h) => <th key={h} scope="col" className={`${th} text-end`}>{h}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {n.by_source.map((r) => (
                  <tr key={r.source}>
                    <td className="px-4 py-2">{CHANNELS[r.source] || cap(r.source)}</td>
                    <td className="px-4 py-2 text-end tabular-nums">{r.applications}</td>
                    <td className="px-4 py-2 text-end tabular-nums">{r.shortlisted}</td>
                    <td className="px-4 py-2 text-end tabular-nums">{r.hired}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card p-4 space-y-2" aria-labelledby="cp-vacancies" data-testid="campaign-vacancy-list">
          <h3 id="cp-vacancies" className="font-semibold text-slate-900">Vacancies</h3>
          {!c.vacancies.length ? <p className="text-sm text-slate-500">No vacancies yet: a campaign with none shows zeros.</p> : (
            <ul className="divide-y divide-slate-100">
              {c.vacancies.map((v) => (
                <li key={v.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <Link to={`/hiring/vacancies/${v.id}`} className="font-medium text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]">{v.title}</Link>
                  <span className="font-mono text-xs text-slate-500" dir="ltr">{v.code}</span>
                  <StatusBadge status={v.status} />
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="card p-4 space-y-2" aria-labelledby="cp-history" data-testid="campaign-history">
          <h3 id="cp-history" className="font-semibold text-slate-900 flex items-center gap-1.5"><CalendarClock size={16} aria-hidden="true" /> Date History</h3>
          {!c.date_changes.length ? <p className="text-sm text-slate-500">No date changed since it started.</p> : (
            <ol className="space-y-2 text-sm">
              {[...c.date_changes].reverse().map((h, i) => (
                <li key={i} className="[overflow-wrap:anywhere]">
                  <span className="font-medium text-slate-900">{h.field === 'ends_on' ? 'End' : 'Start'}: {fmtDay(h.from)} → {fmtDay(h.to)}</span>
                  <span className="block text-xs text-slate-500">{h.by_name || 'HR'} · {fmtWhen(h.at)}{h.reason ? ` · ${h.reason}` : ''}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      {editing && <CampaignDialog campaign={c} onClose={() => setEditing(false)} />}
      {cancelling && (
        <ConfirmDialog title={`Cancel ${c.name}?`} danger confirmLabel={cancel.isPending ? 'Cancelling…' : 'Cancel Campaign'} cancelLabel="Keep It" busy={cancel.isPending}
          onConfirm={() => cancel.mutate()} onClose={() => setCancelling(false)} testid="campaign-cancel-dialog">
          <p>Applications stop counting for it. Its posts stay as they are.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
