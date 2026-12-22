import { useQuery } from '@tanstack/react-query'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  LineChart, Line, Legend,
} from 'recharts'
import { AlertTriangle, TrendingDown, UserX, BarChart3, LineChart as LineIcon, CalendarDays } from 'lucide-react'
import { Link } from 'react-router-dom'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { cssColor } from '../services/themeColors'

// 43 A: this year's leave: used of entitled by type (one meter each), and requests by department
function LeaveUse() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['analytics-org-leave'],
    queryFn: () => api.get('/api/analytics/org/leave').then((r) => r.data),
  })
  if (isError) return null
  const u = data?.utilisation || {}
  const types = Object.entries(u.by_type || {}).map(([code, v]) => ({ code, label: u.labels?.[code] || code, ...v }))
    .filter((x) => x.total > 0 || x.used > 0)
  const depts = Object.entries(data?.by_department || {}).sort((a, b) => b[1].days_taken - a[1].days_taken)
  const n = (x) => +Number(x || 0).toFixed(1)
  return (
    <div className="card p-6 space-y-5" data-testid="analytics-leave">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="section-title flex items-center gap-2 mb-0">
          <CalendarDays size={18} className="text-brand-600" aria-hidden="true" /> Leave Use This Year
        </h2>
        <Link to="/leaves?tab=register" className="text-sm font-medium text-brand-700 hover:underline" data-testid="analytics-leave-register">
          Open Leave Register
        </Link>
      </div>
      {isLoading ? <LoadingSpinner size="sm" /> : !types.length ? (
        <EmptyState compact icon={CalendarDays} title="No Leave Balances Yet" text="Balances show here once people have leave for the year." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <ul className="space-y-4" aria-label="Leave used by type">
            {types.map((x) => {
              const pct = x.total > 0 ? Math.min(100, Math.round((x.used / x.total) * 100)) : 0
              return (
                <li key={x.code} data-testid={`analytics-leave-type-${x.code}`}>
                  <div className="flex items-baseline justify-between gap-2 text-sm">
                    <span className="font-medium text-slate-800">{x.label}</span>
                    <span className="text-slate-600 tabular-nums">{n(x.used)} of {n(x.total)} days used ({pct}%)</span>
                  </div>
                  <div className="mt-1.5 h-2 w-full rounded-full bg-slate-100" title={`${x.label}: ${n(x.used)} of ${n(x.total)} days used`}>
                    <div className="h-2 rounded-full bg-brand-500" style={{ width: `${pct}%` }} />
                  </div>
                </li>
              )
            })}
            <li className="pt-1 text-sm text-slate-600 tabular-nums">
              In all: {n(u.used_days)} of {n(u.total_entitlement_days)} days used, {n(u.remaining_days)} left.
              {' '}Requests: {data.requests?.approved || 0} approved, {data.requests?.pending || 0} waiting, {data.requests?.rejected || 0} rejected.
            </li>
          </ul>
          <div className="overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Leave by Department">
            <table className="min-w-full text-sm" data-testid="analytics-leave-depts">
              <caption className="sr-only">Leave requests by department this year</caption>
              <thead className="table-head">
                <tr>
                  <th scope="col" className="px-3 py-2 text-start font-medium">Department</th>
                  <th scope="col" className="px-3 py-2 text-end font-medium">Requests</th>
                  <th scope="col" className="px-3 py-2 text-end font-medium">Approved Days</th>
                  <th scope="col" className="px-3 py-2 text-end font-medium">Waiting</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {depts.map(([d, v]) => (
                  <tr key={d}>
                    <td className="px-3 py-2 text-slate-800 max-w-[14rem] truncate" title={d}>{d}</td>
                    <td className="px-3 py-2 text-end tabular-nums text-slate-700">{v.requests}</td>
                    <td className="px-3 py-2 text-end tabular-nums text-slate-700">{n(v.days_taken)}</td>
                    <td className="px-3 py-2 text-end tabular-nums text-slate-700">{v.pending}</td>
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
                <CartesianGrid strokeDasharray="3 3" stroke={cssColor('--slate-200')} />
                <XAxis dataKey="department" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="employees" fill={cssColor('--brand-600')} radius={[4, 4, 0, 0]} />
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
                <CartesianGrid strokeDasharray="3 3" stroke={cssColor('--slate-200')} />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="Active hrs" stroke={cssColor('--brand-600')} strokeWidth={2} dot={{ r: 4 }} />
                <Line type="monotone" dataKey="Score %" stroke="#10B981" strokeWidth={2} dot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState compact icon={LineIcon} title="No Productivity Data Yet" text="Scores show here once working hours are tracked." />
          )}
        </div>
      </div>

      <LeaveUse />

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
                      <span className="text-red-700 text-xs truncate max-w-[45%]" title={e.department}>{e.department}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-green-700 bg-green-50 border border-green-100 rounded-lg px-3 py-2">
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
                      <span className="text-amber-700 text-xs font-semibold shrink-0">{e.productivity_score}%</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-green-700 bg-green-50 border border-green-100 rounded-lg px-3 py-2">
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
          <div className="overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Detailed Productivity Table">
          <table className="min-w-full w-full text-sm whitespace-nowrap">
            <thead className="table-head">
              <tr>
                {['Employee', 'Department', 'Days Present', 'Active Hrs', 'Idle Hrs', 'Score'].map((h) => (
                  <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>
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
                  <td className="px-4 py-3 text-amber-700">{(e.idle_minutes / 60).toFixed(1)}h</td>
                  <td className="px-4 py-3">
                    <span className={`font-semibold ${e.productivity_score >= 70 ? 'text-green-700' : e.productivity_score >= 50 ? 'text-amber-700' : 'text-red-700'}`}>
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
