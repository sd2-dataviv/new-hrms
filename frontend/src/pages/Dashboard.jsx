import { useQuery } from '@tanstack/react-query'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from 'recharts'
import { Users, UserCheck, TrendingUp, Award, LineChart as LineIcon, Trophy } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { ProbationEndingCard } from '../components/ProbationCard'
import { InternsEndingCard } from '../components/InternshipCard'
import { ModuleOn } from '../components/ModuleOff'
import { DueSoonCard } from '../components/StatutoryDues'
import PinnedReports from '../components/PinnedReports'
import CompanyLimitBanner from '../components/CompanyLimitBanner'
import { useAuth } from '../context/AuthContext'
import { cssColor } from '../services/themeColors'
import { SetupChecklistCard } from './SetupChecklist'   // 53 S3

function StatCard({ icon: Icon, label, value, tone = 'brand' }) {
  const tones = {
    brand:  'bg-brand-50 text-brand-600',
    green:  'bg-emerald-50 text-emerald-600',
    amber:  'bg-amber-50 text-amber-600',
    violet: 'bg-violet-50 text-violet-600',
  }
  return (
    <div className="card p-5 flex items-start justify-between gap-4">
      <div className="min-w-0">
        <p className="text-sm text-slate-500">{label}</p>
        <p className="mt-1 text-2xl font-semibold text-slate-900 tabular-nums truncate" title={typeof value === 'string' ? value : undefined}>{value ?? '—'}</p>
      </div>
      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] ${tones[tone]}`}>
        <Icon size={20} aria-hidden="true" />
      </div>
    </div>
  )
}

function MiniStat({ label, value, tone = 'text-slate-700' }) {
  return (
    <div className="rounded-[10px] bg-slate-50 px-3.5 py-3">
      <div className={`text-xl font-semibold tabular-nums ${tone}`}>{value}</div>
      <div className="text-xs text-slate-500 mt-0.5">{label}</div>
    </div>
  )
}

export default function Dashboard() {
  const { user } = useAuth()

  const { data, isLoading } = useQuery({
    queryKey: ['analytics-dashboard'],
    queryFn: () => api.get('/api/analytics/dashboard').then((r) => r.data),
  })

  const { data: productivity } = useQuery({
    queryKey: ['analytics-productivity'],
    queryFn: () => api.get('/api/analytics/productivity').then((r) => r.data),
  })

  // Current user's attendance summary for this month.
  const now = new Date()
  const month = now.getMonth() + 1
  const year = now.getFullYear()
  const monthLabel = now.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
  const { data: myMonth } = useQuery({
    queryKey: ['my-monthly', user?.id, month, year],
    queryFn: () => api.get(`/api/attendance/monthly-report/${user.id}?month=${month}&year=${year}`).then((r) => r.data),
    enabled: !!user?.id,
  })

  if (isLoading) return <LoadingSpinner />

  const chartData = (productivity?.data || []).slice(0, 7).map((emp) => ({
    name: emp.name.split(' ')[0],
    'Active Hours': parseFloat((emp.active_minutes / 60).toFixed(1)),
    'Idle Hours': parseFloat((emp.idle_minutes / 60).toFixed(1)),
  }))

  return (
    <div className="space-y-6">
      <h1 className="page-title">Dashboard</h1>

      <CompanyLimitBanner />
      <SetupChecklistCard />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard icon={Users} label="Total Employees" value={data?.total_employees} tone="brand" />
        <StatCard icon={UserCheck} label="Active Employees" value={data?.active_employees} tone="green" />
        <StatCard icon={TrendingUp} label="Avg Productivity" value={data?.average_productivity_score != null ? `${data.average_productivity_score}%` : '—'} tone="amber" />
        <StatCard icon={Award} label="Top Performer" value={data?.top_performers?.[0]?.employee ?? '—'} tone="violet" />
      </div>

      <ProbationEndingCard />
      <ModuleOn path="/interns"><InternsEndingCard /></ModuleOn>
      <DueSoonCard />
      <PinnedReports />

      {myMonth && (
        <div className="card p-6">
          <h2 className="section-title">My Attendance — {monthLabel}</h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <MiniStat label="Present Days" value={myMonth.present_days} tone="text-emerald-700" />
            <MiniStat label="Absent" value={myMonth.absent_days} tone="text-slate-700" />
            <MiniStat label="Late" value={myMonth.late_count} tone="text-amber-700" />
            <MiniStat label="Half-days" value={myMonth.half_days} tone="text-amber-700" />
            <MiniStat label="Overtime" value={`${myMonth.overtime_hours}h`} tone="text-brand-700" />
            <MiniStat label="Attendance" value={`${myMonth.attendance_percentage}%`} tone="text-emerald-700" />
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 lg:items-start">
        <div className="lg:col-span-2 card p-6">
          <h2 className="section-title">Attendance Overview (Active vs Idle Hours)</h2>
          {chartData.length > 0 ? (
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke={cssColor('--slate-200')} />
                <XAxis dataKey="name" tick={{ fontSize: 12, fill: cssColor('--slate-500') }} axisLine={{ stroke: cssColor('--slate-200') }} tickLine={false} />
                <YAxis tick={{ fontSize: 12, fill: cssColor('--slate-500') }} axisLine={{ stroke: cssColor('--slate-200') }} tickLine={false} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="Active Hours" stroke={cssColor('--brand-600')} strokeWidth={2} dot={{ r: 4 }} />
                {/* dashed: the two lines differ by shape, not only colour */}
                <Line type="monotone" dataKey="Idle Hours" stroke={cssColor('--slate-400')} strokeWidth={2} strokeDasharray="4 3" dot={{ r: 4, strokeDasharray: 'none' }} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState compact icon={LineIcon} title="No Attendance Data Yet" text="Active and idle hours show here once people start checking in." />
          )}
        </div>

        <div className="card p-6">
          <h2 className="section-title">Top Performers</h2>
          {data?.top_performers?.length > 0 ? (
            <ul className="space-y-3">
              {data.top_performers.map((p, i) => (
                <li key={i} className="flex items-center justify-between gap-2 text-sm">
                  <span className="flex items-center gap-2 min-w-0">
                    <span className="w-6 h-6 shrink-0 bg-brand-50 text-brand-700 rounded-full flex items-center justify-center text-xs font-semibold tabular-nums">
                      {i + 1}
                    </span>
                    <span className="truncate text-slate-800" title={p.employee}>{p.employee}</span>
                  </span>
                  <span className="text-slate-500 shrink-0 tabular-nums">{Math.round(p.active_minutes / 60)}h</span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState compact icon={Trophy} title="No Data Yet" text="The most active people show here once hours are tracked." />
          )}

          <div className="mt-6">
            <h3 className="text-sm font-medium text-slate-700 mb-2">Departments</h3>
            {data?.department_distribution && Object.entries(data.department_distribution).map(([dept, count]) => (
              <div key={dept} className="flex justify-between gap-2 text-sm py-1.5 border-b border-slate-100 last:border-b-0">
                <span className="text-slate-600 truncate min-w-0" title={dept}>{dept}</span>
                <span className="font-medium text-slate-900 shrink-0 tabular-nums">{count}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
