import { useQuery } from '@tanstack/react-query'
import { TrendingDown, AlertTriangle, CheckCircle, Minus } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'

const RISK_CONFIG = {
  High:   { color: 'bg-red-100 text-red-700 border-red-200',    icon: AlertTriangle, bar: 'bg-red-500' },
  Medium: { color: 'bg-amber-100 text-amber-700 border-amber-200', icon: Minus,      bar: 'bg-amber-400' },
  Low:    { color: 'bg-green-100 text-green-700 border-green-200', icon: CheckCircle, bar: 'bg-green-500' },
}

export default function Attrition() {
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['attrition'],
    queryFn: () => api.get('/api/analytics/attrition').then((r) => r.data),
  })

  const predictions = data?.predictions || []
  const high   = predictions.filter((p) => p.risk_level === 'High').length
  const medium = predictions.filter((p) => p.risk_level === 'Medium').length
  const low    = predictions.filter((p) => p.risk_level === 'Low').length

  if (isLoading) return <LoadingSpinner />
  if (isError) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the attrition prediction" />

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2">
        <TrendingDown size={22} className="text-brand-600" aria-hidden="true" />
        <h1 className="page-title">Attrition Prediction</h1>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {[
          { label: 'High Risk',   count: high,   color: 'border-red-200 bg-red-50 text-red-700' },
          { label: 'Medium Risk', count: medium, color: 'border-amber-200 bg-amber-50 text-amber-700' },
          { label: 'Low Risk',    count: low,    color: 'border-green-200 bg-green-50 text-green-700' },
        ].map(({ label, count, color }) => (
          <div key={label} className={`rounded-xl border p-5 text-center ${color}`}>
            <p className="text-3xl font-bold">{count}</p>
            <p className="text-sm font-medium mt-1">{label}</p>
          </div>
        ))}
      </div>

      <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Attrition Table">
        <table className="min-w-full w-full text-sm whitespace-nowrap">
          <thead className="table-head">
            <tr>
              {['Employee', 'Department', 'Productivity', 'Attendance', 'Utilization', 'Risk Score', 'Level'].map((h) => (
                <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-50">
            {predictions.map((p) => {
              const cfg = RISK_CONFIG[p.risk_level] || RISK_CONFIG.Low
              return (
                <tr key={p.employee_id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900 max-w-[14rem] truncate" title={p.name}>{p.name}</td>
                  <td className="px-4 py-3 text-slate-500 max-w-[12rem] truncate" title={p.department || undefined}>{p.department || '—'}</td>
                  <td className="px-4 py-3 text-slate-700">{p.productivity_score}%</td>
                  <td className="px-4 py-3 text-slate-700">{p.attendance_rate}%</td>
                  <td className="px-4 py-3 text-slate-700">{p.salary_utilization}%</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <div className="w-16 bg-slate-100 rounded-full h-1.5">
                        <div className={`h-1.5 rounded-full ${cfg.bar}`} style={{ width: `${p.attrition_risk_score}%` }} />
                      </div>
                      <span className="text-xs font-medium text-slate-700">{p.attrition_risk_score}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${cfg.color}`}>
                      {p.risk_level}
                    </span>
                  </td>
                </tr>
              )
            })}
            {!predictions.length && (
              <tr><td colSpan={7}><EmptyState compact icon={TrendingDown} title="No Predictions Yet" text="Risk scores show here once there is attendance and productivity data." /></td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
