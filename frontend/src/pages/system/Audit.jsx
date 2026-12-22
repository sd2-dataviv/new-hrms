import { useMemo, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Loader2, ScrollText, Search } from 'lucide-react'
import sys from '../../services/systemApi'
import EmptyState from '../../components/EmptyState'
import LoadError from '../../components/LoadError'
import { SkeletonRows, when } from '../../components/system/sysCommon'

const PAGE = 200
const MOST = 1000      // the server's own cap
const detailsText = (d) => Object.entries(d || {}).map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')

export default function Audit() {
  const [limit, setLimit] = useState(PAGE)
  const [text, setText] = useState('')
  const [only, setOnly] = useState('')        // '' | failure
  const q = useQuery({
    queryKey: ['sys', 'audit', limit],
    queryFn: () => sys.get('/api/system/audit', { params: { limit } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
  const all = q.data || []
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase()
    return all.filter((r) => (!only || r.status === only)
      && (!t || [r.action, r.by, r.ip, detailsText(r.details)].some((v) => (v || '').toLowerCase().includes(t))))
  }, [all, text, only])
  const more = all.length >= limit && limit < MOST
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the audit" testId="sys-audit-error" />
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 sm:max-w-sm">
          <label className="label" htmlFor="sys-audit-q">Search</label>
          <div className="relative">
            <Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input id="sys-audit-q" type="search" className="input ps-9" value={text} onChange={(e) => setText(e.target.value)}
              placeholder="Action, email, company, IP" data-testid="sys-audit-search" />
          </div>
        </div>
        <div>
          <label className="label" htmlFor="sys-audit-only">Show</label>
          <select id="sys-audit-only" className="input" value={only} onChange={(e) => setOnly(e.target.value)} data-testid="sys-audit-only">
            <option value="">Everything</option><option value="failure">Failures Only</option>
          </select>
        </div>
        {!q.isLoading && <p className="pb-2 text-xs text-slate-500" role="status">{rows.length === all.length ? `${all.length} entries` : `${rows.length} of ${all.length} entries`}</p>}
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[720px]" data-testid="sys-audit">
          <thead className="table-head"><tr>
            <th className="px-3 py-2 text-start">When</th><th className="px-3 py-2 text-start">Who</th><th className="px-3 py-2 text-start">What</th><th className="px-3 py-2 text-start">Details</th><th className="px-3 py-2 text-start">From</th>
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {q.isLoading && <SkeletonRows cols={5} rows={4} />}
            {!q.isLoading && !all.length && <tr><td colSpan={5}><EmptyState icon={ScrollText} title="Nothing Recorded Yet" text="What roots do here shows up in this list." compact testid="sys-audit-empty" /></td></tr>}
            {!q.isLoading && all.length > 0 && !rows.length && <tr><td colSpan={5}><EmptyState icon={Search} title="Nothing Matches" text="Try other words, or show everything." compact testid="sys-audit-none" /></td></tr>}
            {rows.map((r) => (
              <tr key={r.id} className={r.status === 'failure' ? 'bg-red-50/40' : ''}>
                <td className="px-3 py-2 text-xs whitespace-nowrap">{when(r.at)}</td>
                <td className="px-3 py-2 text-xs" dir="ltr">{r.by || '—'}</td>
                <td className="px-3 py-2 font-mono text-xs" dir="ltr">{r.action}{r.status === 'failure' && <span className="ms-2 chip bg-red-50 text-red-700">Failed</span>}</td>
                <td className="px-3 py-2 text-xs text-slate-600 min-w-[12rem] [overflow-wrap:anywhere]">{detailsText(r.details)}</td>
                <td className="px-3 py-2 text-xs font-mono" dir="ltr">{r.ip || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {more && (
        <div className="flex justify-center">
          <button type="button" className="btn-secondary min-h-11" onClick={() => setLimit((n) => Math.min(n + PAGE, MOST))} disabled={q.isFetching} data-testid="sys-audit-more">
            {q.isFetching && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Show Older Entries</button>
        </div>
      )}
    </section>
  )
}
