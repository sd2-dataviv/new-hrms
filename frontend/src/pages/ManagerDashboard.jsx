import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Users, CalendarCheck, TrendingUp, AlertTriangle, ArrowRight, CalendarDays,
} from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { ProbationEndingCard } from '../components/ProbationCard'
import PinnedReports from '../components/PinnedReports'
import MyCards from '../components/MyCards'                 // 61
import { useAuth } from '../context/AuthContext'
import { plural } from '../services/plural'

// A manager's landing page: the team first, their own figures underneath.
// Everything here is scoped server-side to their direct reports.

function Stat({ icon: Icon, label, value, suffix, hint, tone = 'indigo' }) {
  const tones = {
    indigo: 'bg-brand-50 text-brand-600',
    green:  'bg-green-50 text-green-600',
    amber:  'bg-amber-50 text-amber-600',
    rose:   'bg-rose-50 text-rose-600',
  }
  return (
    <div className="card p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-slate-500">{label}</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">
            {value}{suffix && <span className="text-base font-normal text-slate-400 ms-0.5">{suffix}</span>}
          </p>
          {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
        </div>
        <div className={`p-2.5 rounded-lg shrink-0 ${tones[tone]}`}><Icon size={20} aria-hidden="true" /></div>
      </div>
    </div>
  )
}

// 43 A: the team's leave left this year and who is off in the next 14 days
function TeamLeave() {
  const { data: reg } = useQuery({
    queryKey: ['leave-register-team'],
    queryFn: () => api.get('/api/leaves/register', { params: { size: 1 } }).then((r) => r.data),
  })
  const { data: next } = useQuery({
    queryKey: ['leave-register-upcoming'],
    queryFn: () => api.get('/api/leaves/register/upcoming', { params: { days: 14 } }).then((r) => r.data),
  })
  if (!reg?.total) return null
  const items = next?.items || []
  const n = (x) => +Number(x || 0).toFixed(1)
  const day = (d) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  return (
    <div className="card p-5 space-y-4" data-testid="mgr-team-leave">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-700 flex items-center gap-2">
          <CalendarDays size={16} className="text-brand-600" aria-hidden="true" /> Team Leave
        </h2>
        <Link to="/leaves?tab=register" className="text-sm font-medium text-brand-700 hover:underline">Open Leave Register</Link>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div>
          <p className="text-xs font-medium text-slate-500 mb-2">Days Left This Year</p>
          <ul className="space-y-1.5 text-sm">
            {reg.columns.map((c) => (
              <li key={c.code} className="flex justify-between gap-2">
                <span className="text-slate-700">{c.label}</span>
                <span className="tabular-nums text-slate-900 font-medium">{n(reg.totals[c.code]?.available)} of {n(reg.totals[c.code]?.entitled)}</span>
              </li>
            ))}
          </ul>
          {reg.flag_counts?.low > 0 && (
            <p className="mt-2 text-xs text-red-700" data-testid="mgr-team-leave-low">
              {reg.flag_counts.low} {reg.flag_counts.low === 1 ? 'person has' : 'people have'} under 2 days of a leave type left
            </p>
          )}
          {reg.flag_counts?.no_leave > 0 && (
            <p className="mt-1 text-xs text-sky-700">
              {reg.flag_counts.no_leave} {reg.flag_counts.no_leave === 1 ? 'person has' : 'people have'} taken no leave in 6 months
            </p>
          )}
        </div>
        <div>
          <p className="text-xs font-medium text-slate-500 mb-2">Off in the Next 14 Days</p>
          {!items.length ? <p className="text-sm text-slate-500">Nobody in your team.</p> : (
            <ul className="divide-y divide-slate-100 text-sm" data-testid="mgr-team-leave-next">
              {items.map((x) => (
                <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                  <span className="text-slate-800 [overflow-wrap:anywhere]">{x.name}<span className="text-slate-500"> · {x.label}</span></span>
                  <span className="text-xs text-slate-600 tabular-nums">
                    {x.start_date === x.end_date ? day(x.start_date) : `${day(x.start_date)} – ${day(x.end_date)}`}
                    {x.status !== 'approved' && <span className="ms-1.5 rounded bg-amber-50 px-1.5 py-0.5 text-amber-800">Waiting</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}

export default function ManagerDashboard() {
  const { user } = useAuth()

  const { data: team, isLoading } = useQuery({
    queryKey: ['team-summary'],
    queryFn: async () => (await api.get('/api/team/summary')).data,
  })

  const { data: mine } = useQuery({
    queryKey: ['my-summary'],
    queryFn: async () => (await api.get('/api/analytics/me/summary')).data,
  })

  if (isLoading) return <LoadingSpinner />
  if (!team) return null

  return (
    <div className="space-y-6">
      <div>
        <h1 className="page-title [overflow-wrap:anywhere]">Welcome back, {user?.name}</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          {team.team_size} direct report{team.team_size === 1 ? '' : 's'}
        </p>
      </div>

      {/* Anything needing a decision goes first. */}
      {team.pending_leave_requests > 0 && (
        <Link
          to="/leaves"
          className="flex items-center justify-between gap-3 bg-amber-50 border border-amber-200 rounded-xl px-5 py-4 hover:bg-amber-100 transition-colors"
        >
          <div className="flex items-center gap-3 min-w-0">
            <AlertTriangle size={18} className="text-amber-600 shrink-0" aria-hidden="true" />
            <p className="text-sm text-amber-800">
              <b>{team.pending_leave_requests}</b> leave request
              {team.pending_leave_requests > 1 ? 's are' : ' is'} awaiting your decision
            </p>
          </div>
          <ArrowRight size={16} className="text-amber-600 shrink-0 rtl:rotate-180" aria-hidden="true" />
        </Link>
      )}

      {team.team_size > 0 && (
        <>
          <h2 className="text-sm font-semibold text-slate-700">My Team This Month</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Stat
              icon={Users} label="Present Today" value={team.attendance.present_today}
              suffix={`/${team.team_size}`} tone="green"
              hint={team.attendance.absent_today > 0 ? `${team.attendance.absent_today} absent` : 'Everyone in'}
            />
            <Stat
              icon={CalendarCheck} label="Team Attendance"
              value={team.attendance.attendance_percentage} suffix="%"
              tone={team.attendance.late_days_this_month > 0 ? 'amber' : 'green'}
              hint={team.attendance.late_days_this_month > 0
                ? plural(team.attendance.late_days_this_month, 'late arrival') : 'No late arrivals'}
            />
            <Stat
              icon={TrendingUp} label="Team Productivity"
              value={team.attendance.productivity_score} suffix="%"
              hint="Active vs tracked time"
            />
          </div>

        </>
      )}

      {team.team_size > 0 && <TeamLeave />}
      <ProbationEndingCard />

      {/* A manager is also an employee — their own numbers still matter. */}
      <MyCards />
      {mine && (
        <>
          <h2 className="text-sm font-semibold text-slate-700 pt-2">My Own Performance</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Stat icon={CalendarCheck} label="My Attendance"
                  value={mine.attendance.attendance_percentage} suffix="%" tone="green"
                  hint={`${mine.attendance.days_present}/${mine.attendance.working_days} days`} />
            <Stat icon={TrendingUp} label="My Productivity"
                  value={mine.attendance.productivity_score} suffix="%" />
          </div>
        </>
      )}
      <PinnedReports />
    </div>
  )
}
