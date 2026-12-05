import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, ChevronRight } from 'lucide-react'
import api from '../services/api'
import ReportChart from './ReportChart'
import { ResultTable } from './reportBuilderCommon'

/* Roadmap 35 A: saved reports pinned to my dashboard, run as me (chart, else the first rows). Nothing when none. */
export default function PinnedReports() {
  const { data } = useQuery({
    queryKey: ['rb-pins'],
    queryFn: () => api.get('/api/report-builder/pins').then((r) => r.data.pins),
    staleTime: 120_000,
    retry: false,
  })
  if (!data?.length) return null
  return (
    <section aria-labelledby="pins-h" className="space-y-3" data-testid="pinned-reports">
      <h2 id="pins-h" className="section-title !mb-0 flex items-center gap-2"><BarChart3 size={16} aria-hidden="true" /> My pinned reports</h2>
      <div className="grid gap-4 lg:grid-cols-2">
        {data.map((p) => (
          <div key={p.report_id} className="card p-4 space-y-2 min-w-0" data-testid={`pin-${p.report_id}`}>
            <Link to={`/report-builder/${p.report_id}`} className="flex items-center gap-1 font-medium text-slate-900 hover:text-brand-700 min-w-0">
              <span className="truncate">{p.name}</span><ChevronRight size={15} className="shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
            {p.error ? <p className="text-xs text-amber-800">{p.error}</p> : p.chart?.type
              ? <ReportChart result={p.result} chart={p.chart} height={220} testid={`pin-chart-${p.report_id}`} />
              : <ResultTable result={p.result} testid={`pin-table-${p.report_id}`} caption={p.name} />}
            {!p.error && <p className="text-[11px] text-slate-500">{p.result.total.toLocaleString()} {p.result.grouped ? 'groups' : 'rows'}</p>}
          </div>
        ))}
      </div>
    </section>
  )
}
