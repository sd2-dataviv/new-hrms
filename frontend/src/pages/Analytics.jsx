import { useQuery } from '@tanstack/react-query'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  LineChart, Line, Legend,
} from 'recharts'
import { AlertTriangle, TrendingDown, UserX, BarChart3, LineChart as LineIcon } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'

export default function Analytics() {
  const { data: dashboard, isLoading: dashLoading } = useQuery({
    queryKey: ['analytics-dashboard'],
    queryFn: () => api.get('/api/analytics/dashboard').then((r) => r.data),
  })

  const { data: productivity, isLoading: prodLoading } = useQuery({
    queryKey: ['analytics-productivity'],
    queryFn: () => api.get('/api/analytics/productivity').then((r) => r.data),
  })

  const { data: anomalies, isLoading: anomLoading } = useQuery({
    queryKey: ['analytics-anomalies'],
    queryFn: () => api.get('/api/analytics/anomalies').then((r) => r.data),
  })

  if (dashLoading || prodLoading) return <LoadingSpinner />

  const deptData = Object.entries(dashboard?.department_distribution || {}).map(([dept, count]) => ({
    department: dept,
    employees: count,
  }))

  const prodChartData = (productivity?.data || []).map((e) => ({
    name: e.name.split(' ')[0],
    'Active hrs': parseFloat((e.active_minutes / 60).toFixed(1)),
    'Idle hrs': parseFloat((e.idle_minutes / 60).toFixed(1)),
    'Score %': e.productivity_score,
  }))

  return (
    <div className="space-y-6">
      <h1 className="page-title">Analytics</h1>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card p-6">
          <h2 className="section-title">Department Distribution</h2>
          {deptData.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={deptData} barSize={40}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="department" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="employees" fill="#2557e0" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState compact icon={BarChart3} title="No Departments Yet" text="Add employees to departments and the split shows here." />
          )}
        </div>

        <div className="card p-6">
          <h2 className="section-title">Productivity Score by Employee</h2>
          {prodChartData.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={prodChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="Active hrs" stroke="#2557e0" strokeWidth={2} dot={{ r: 4 }} />
                <Line type="monotone" dataKey="Score %" stroke="#10B981" strokeWidth={2} dot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState compact icon={LineIcon} title="No Productivity Data Yet" text="Scores show here once working hours are tracked." />
          )}
        </div>
      </div>

      <div className="card p-6">
        <h2 className="section-title flex items-center gap-2">
          <AlertTriangle size={18} className="text-amber-500" aria-hidden="true" /> Anomaly Report
        </h2>
        {anomLoading ? <LoadingSpinner size="sm" /> : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div>
              <h3 className="text-sm font-medium text-slate-700 mb-3 flex items-center gap-2">
                <UserX size={15} className="text-red-500" aria-hidden="true" /> Absent Today ({anomalies?.absent_today?.length || 0})
              </h3>
              {anomalies?.absent_today?.length > 0 ? (
                <ul className="space-y-2">
                  {anomalies.absent_today.map((e) => (
                    <li key={e.id} className="flex items-center justify-between gap-2 text-sm bg-red-50 border border-red-100 rounded-lg px-3 py-2">
                      <span className="font-medium text-red-800 truncate min-w-0" title={e.name}>{e.name}</span>
                      <span className="text-red-500 text-xs truncate max-w-[45%]" title={e.department}>{e.department}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-green-600 bg-green-50 border border-green-100 rounded-lg px-3 py-2">
                  All employees present today
                </p>
              )}
            </div>

            <div>
              <h3 className="text-sm font-medium text-slate-700 mb-3 flex items-center gap-2">
                <TrendingDown size={15} className="text-amber-500" aria-hidden="true" /> Low Productivity ({anomalies?.low_productivity_this_month?.length || 0})
              </h3>
              {anomalies?.low_productivity_this_month?.length > 0 ? (
                <ul className="space-y-2">
                  {anomalies.low_productivity_this_month.map((e) => (
                    <li key={e.id} className="flex items-center justify-between gap-2 text-sm bg-amber-50 border border-amber-100 rounded-lg px-3 py-2">
                      <span className="font-medium text-amber-800 truncate min-w-0" title={e.name}>{e.name}</span>
                      <span className="text-amber-600 text-xs font-semibold shrink-0">{e.productivity_score}%</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-green-600 bg-green-50 border border-green-100 rounded-lg px-3 py-2">
                  No low-productivity employees this month
                </p>
              )}
            </div>
          </div>
        )}
      </div>

      {prodChartData.length > 0 && (
        <div className="card p-6">
          <h2 className="section-title">Detailed Productivity Table</h2>
          <div className="overflow-x-auto">
          <table className="min-w-full w-full text-sm whitespace-nowrap">
            <thead className="table-head">
              <tr>
                {['Employee', 'Department', 'Days Present', 'Active Hrs', 'Idle Hrs', 'Score'].map((h) => (
                  <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {(productivity?.data || []).map((e) => (
                <tr key={e.employee_id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900 max-w-[14rem] truncate" title={e.name}>{e.name}</td>
                  <td className="px-4 py-3 text-slate-500 max-w-[12rem] truncate" title={e.department || undefined}>{e.department || '—'}</td>
                  <td className="px-4 py-3 text-slate-700">{e.days_present}</td>
                  <td className="px-4 py-3 text-green-700">{(e.active_minutes / 60).toFixed(1)}h</td>
                  <td className="px-4 py-3 text-amber-600">{(e.idle_minutes / 60).toFixed(1)}h</td>
                  <td className="px-4 py-3">
                    <span className={`font-semibold ${e.productivity_score >= 70 ? 'text-green-600' : e.productivity_score >= 50 ? 'text-amber-500' : 'text-red-500'}`}>
                      {e.productivity_score}%
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </div>
      )}
    </div>
  )
}
