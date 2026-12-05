import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Users, CalendarCheck, TrendingUp, AlertTriangle, ArrowRight,
} from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { ProbationEndingCard } from '../components/ProbationCard'
import PinnedReports from '../components/PinnedReports'
import { useAuth } from '../context/AuthContext'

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
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm text-slate-500">{label}</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">
            {value}{suffix && <span className="text-base font-normal text-slate-400 ml-0.5">{suffix}</span>}
          </p>
          {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
        </div>
        <div className={`p-2.5 rounded-lg ${tones[tone]}`}><Icon size={20} /></div>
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
        <h1 className="page-title">Welcome back, {user?.name}</h1>
        <p className="text-sm text-slate-500 mt-0.5">
          {team.team_size} direct report{team.team_size === 1 ? '' : 's'}
        </p>
      </div>

      {/* Anything needing a decision goes first. */}
      {team.pending_leave_requests > 0 && (
        <Link
          to="/leaves"
          className="flex items-center justify-between bg-amber-50 border border-amber-200 rounded-xl px-5 py-4 hover:bg-amber-100 transition-colors"
        >
          <div className="flex items-center gap-3">
            <AlertTriangle size={18} className="text-amber-600" />
            <p className="text-sm text-amber-800">
              <b>{team.pending_leave_requests}</b> leave request
              {team.pending_leave_requests > 1 ? 's are' : ' is'} awaiting your decision
            </p>
          </div>
          <ArrowRight size={16} className="text-amber-600" />
        </Link>
      )}

      {team.team_size > 0 && (
        <>
          <h2 className="text-sm font-semibold text-slate-700">My team this month</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Stat
              icon={Users} label="Present today" value={team.attendance.present_today}
              suffix={`/${team.team_size}`} tone="green"
              hint={team.attendance.absent_today > 0 ? `${team.attendance.absent_today} absent` : 'Everyone in'}
            />
            <Stat
              icon={CalendarCheck} label="Team attendance"
              value={team.attendance.attendance_percentage} suffix="%"
              tone={team.attendance.late_days_this_month > 0 ? 'amber' : 'green'}
              hint={team.attendance.late_days_this_month > 0
                ? `${team.attendance.late_days_this_month} late arrival(s)` : 'No late arrivals'}
            />
            <Stat
              icon={TrendingUp} label="Team productivity"
              value={team.attendance.productivity_score} suffix="%"
              hint="Active vs tracked time"
            />
          </div>

        </>
      )}

      <ProbationEndingCard />

      {/* A manager is also an employee — their own numbers still matter. */}
      {mine && (
        <>
          <h2 className="text-sm font-semibold text-slate-700 pt-2">My own performance</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Stat icon={CalendarCheck} label="My attendance"
                  value={mine.attendance.attendance_percentage} suffix="%" tone="green"
                  hint={`${mine.attendance.days_present}/${mine.attendance.working_days} days`} />
            <Stat icon={TrendingUp} label="My productivity"
                  value={mine.attendance.productivity_score} suffix="%" />
          </div>
        </>
      )}
      <PinnedReports />
    </div>
  )
}
