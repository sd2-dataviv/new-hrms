import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import {
  CalendarCheck, Clock, Timer, TrendingUp, CalendarDays, Activity, UserCog, Loader2,
} from 'lucide-react'
import {
  ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from 'recharts'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import MessageConsent from '../components/MessageConsent'
import MyCards from '../components/MyCards'                 // 61
import { MyProbation } from '../components/ProbationCard'
import { PerformanceCard } from '../components/PastRatings'   // Phase 15 B
import MyRankCard from '../components/MyRankCard'             // 43 C
import SurveyCard from '../components/SurveyCard'   // Phase 16 A
import { InductionNudge, LearningCard } from '../components/learningCommon'   // 34 J
import FeedCard from '../components/FeedCard'       // Phase 16 B
import { MyInternship } from '../components/InternshipCard'
import { ModuleOn } from '../components/ModuleOff'   // 50 E
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError } from '../services/validate'
import { CustomFieldInputs, customPayload, useCustomFields } from '../components/CustomFields'
import { myPoliciesQuery } from '../components/vaultCommon'
import { useI18n } from '../i18n'
import { leaveTypeName, useLeaveTypeNames } from '../services/leaveTypes'
import { cssColor } from '../services/themeColors'

/* Phase 14 D: policies waiting to be accepted, and my documents expiring (or expired) */
function VaultNudges() {
  const { t } = useI18n()
  const pol = useQuery({ ...myPoliciesQuery, retry: 0 })
  const docs = useQuery({ queryKey: ['vault-me'], queryFn: () => api.get('/api/vault/me').then((r) => r.data), retry: 0 })
  const toRead = pol.data?.to_read || []
  const expiring = (docs.data?.documents || []).filter((d) => d.expiry_state === 'soon' || d.expiry_state === 'expired')
  if (!toRead.length && !expiring.length) return null
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {toRead.length > 0 && (
        <Link to={toRead.length === 1 ? `/policies/${toRead[0].id}` : '/my-documents?tab=policies'} data-testid="dash-policies"
          className="card p-4 flex items-start gap-3 border-amber-200 bg-amber-50/60 hover:border-amber-300 min-h-11">
          <span className="text-2xl font-semibold text-amber-800 tabular-nums">{toRead.length}</span>
          <span className="min-w-0">
            <span className="block font-semibold text-slate-900">{toRead.length === 1 ? t('dash.policy_one') : t('dash.policy_many')}</span>
            <span className="block text-sm text-slate-600 break-words">{toRead.slice(0, 2).map((p) => p.policy_name).join(', ')}{toRead.length > 2 ? ', …' : ''}</span>
          </span>
        </Link>
      )}
      {expiring.length > 0 && (
        <Link to="/my-documents" data-testid="dash-docs-expiring"
          className="card p-4 flex items-start gap-3 border-red-200 bg-red-50/60 hover:border-red-300 min-h-11">
          <span className="text-2xl font-semibold text-red-700 tabular-nums">{expiring.length}</span>
          <span className="min-w-0">
            <span className="block font-semibold text-slate-900">{expiring.some((d) => d.expiry_state === 'expired') ? t('dash.doc_expired') : t('dash.doc_soon')}</span>
            <span className="block text-sm text-slate-600 break-words">
              {expiring.slice(0, 2).map((d) => `${d.kind ? t(`doc.kind.${d.kind}`) : d.label}${d.days_left != null ? ` ${d.days_left < 0 ? t('dash.expired_tag') : t('dash.days_tag', { n: d.days_left })}` : ''}`).join(', ')}
              {expiring.length > 2 ? ', …' : ''}
            </span>
          </span>
        </Link>
      )}
    </div>
  )
}

// Every request here hits /analytics/me/* — endpoints that take no employee id
// and read the subject from the JWT. There is no id to tamper with client-side.

function Stat({ icon: Icon, label, value, suffix, tone = 'indigo', hint }) {
  const tones = {
    indigo: 'bg-brand-50 text-brand-600',
    green:  'bg-emerald-50 text-emerald-600',
    amber:  'bg-amber-50 text-amber-600',
    rose:   'bg-rose-50 text-rose-600',
  }
  return (
    <div className="card p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm text-slate-500">{label}</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900 tabular-nums">
            {value}
            {suffix && <span className="text-base font-normal text-slate-500 ms-0.5">{suffix}</span>}
          </p>
          {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
        </div>
        <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] ${tones[tone]}`}>
          <Icon size={20} aria-hidden="true" />
        </div>
      </div>
    </div>
  )
}

/* Phase 10 B: the custom fields HR lets people fill in themselves (e.g. emergency contact) */
function MyDetails() {
  const { t } = useI18n()
  const { user } = useAuth()
  const qc = useQueryClient()
  const { data: all = [] } = useCustomFields({ enabled: !!user?.id })
  const fields = all.filter((f) => f.employee_editable)
  const { data: me } = useQuery({
    queryKey: ['my-profile', user?.id],
    queryFn: () => api.get(`/api/employees/${user.id}`).then((r) => r.data),
    enabled: !!user?.id && fields.length > 0,
  })
  const [values, setValues] = useState(null)
  const [errors, setErrors] = useState({})
  useEffect(() => { if (me) setValues({ ...(me.custom || {}) }) }, [me])
  const save = useMutation({
    mutationFn: (custom) => api.put(`/api/employees/${user.id}`, { custom }).then((r) => r.data),
    onSuccess: (fresh) => {
      setErrors({})
      if (fresh) qc.setQueryData(['my-profile', user.id], fresh)
      qc.invalidateQueries({ queryKey: ['my-profile', user.id] })
      toast.success(t('dash.saved'))
    },
    onError: (e) => { setErrors(fieldErrors(e)); toast.error(errorText(e, t('dash.save_failed'))); focusFirstError() },
  })
  if (!fields.length || !me || !values) return null
  const submit = (e) => {
    e.preventDefault()
    const custom = customPayload(fields, values, me.custom || {})
    if (!Object.keys(custom).length) { toast(t('dash.no_changes')); return }
    save.mutate(custom)
  }
  return (
    <form onSubmit={submit} noValidate className="card p-5 space-y-4" data-testid="my-custom-fields">
      <div className="flex flex-wrap items-center gap-2">
        <UserCog size={18} className="text-brand-600" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-slate-900">{t('dash.my_details')}</h2>
        <p className="text-xs text-slate-400 ms-auto">{t('dash.hr_can_see')}</p>
      </div>
      <CustomFieldInputs fields={fields} values={values} onChange={setValues} errors={errors} disabled={save.isPending} />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary" disabled={save.isPending}>
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? t('doc.saving') : t('dash.save_details')}
        </button>
      </div>
    </form>
  )
}

export default function MyDashboard() {
  const { t, fmtDate, lang } = useI18n()
  const typeNames = useLeaveTypeNames()     // 38 A: HR's own types
  const { data: summary, isLoading } = useQuery({
    queryKey: ['my-summary'],
    queryFn: async () => (await api.get('/api/analytics/me/summary')).data,
  })

  const { data: trend } = useQuery({
    queryKey: ['my-trend'],
    queryFn: async () => (await api.get('/api/analytics/me/trend?months=6')).data,
  })

  if (isLoading) return <LoadingSpinner />
  if (!summary) return null

  const { employee, attendance, leave, period, pending_leave_requests } = summary
  // "YYYY-MM" -> month name in the current language
  const monthLabel = (ym, month = 'short') => fmtDate(`${ym}-01`, { month, year: 'numeric' })
  // UI-013: the same name as on the Leaves page
  const leaveName = (code) => leaveTypeName(t, lang, typeNames[code], code)

  return (
    <div className="space-y-6">
      <MessageConsent />
      {/* Identity */}
      <div>
        <h1 className="page-title [overflow-wrap:anywhere]">{t('dash.welcome', { name: employee.name })}</h1>
        <p className="page-subtitle [overflow-wrap:anywhere]">
          {employee.designation} · {employee.department}
          {employee.reporting_manager && <> · {t('dash.reports_to', { name: employee.reporting_manager })}</>}
        </p>
      </div>
      <MyCards />
      <VaultNudges />
      <MyProbation />
      <PerformanceCard />
      <MyRankCard />
      <ModuleOn path="/learning"><InductionNudge /><LearningCard /></ModuleOn>
      <SurveyCard />
      <ModuleOn path="/interns"><MyInternship /></ModuleOn>
      <FeedCard />

      {/* This month */}
      <div>
        <h2 className="text-sm font-semibold text-slate-900 mb-3">
          {t('dash.performance', { period: monthLabel(`${period.year}-${String(period.month).padStart(2, '0')}`, 'long') })}
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Stat
            icon={CalendarCheck} label={t('dash.attendance')} value={attendance.attendance_percentage} suffix="%"
            tone="green" hint={t('dash.days_of', { present: attendance.days_present, total: attendance.working_days })}
          />
          <Stat
            icon={Timer} label={t('dash.punctuality')} value={attendance.punctuality_score} suffix="%"
            tone={attendance.late_days > 0 ? 'amber' : 'green'}
            hint={attendance.late_days > 0 ? t('dash.late', { n: attendance.late_days }) : t('dash.no_late')}
          />
          <Stat
            icon={TrendingUp} label={t('dash.productivity')} value={attendance.productivity_score} suffix="%"
            hint={t('dash.active_vs')}
          />
          <Stat
            icon={Clock} label={t('dash.hours')} value={attendance.active_hours} suffix={t('dash.h')}
            hint={attendance.overtime_hours > 0 ? t('dash.overtime', { n: attendance.overtime_hours }) : t('dash.idle', { n: attendance.idle_hours })}
          />
        </div>
      </div>

      {/* Trend */}
      {trend?.series?.length > 0 && (
        <div className="card p-5">
          <div className="flex items-center gap-2 mb-4">
            <Activity size={18} className="text-brand-600" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-900">{t('dash.trend')}</h2>
          </div>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={trend.series} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={cssColor('--slate-200')} />
              <XAxis dataKey="label" tickFormatter={(v) => monthLabel(v)} tick={{ fontSize: 12, fill: cssColor('--slate-500') }} axisLine={{ stroke: cssColor('--slate-200') }} tickLine={false} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 12, fill: cssColor('--slate-500') }} axisLine={{ stroke: cssColor('--slate-200') }} tickLine={false} />
              <Tooltip labelFormatter={(v) => monthLabel(v, 'long')} />
              {/* legend words in grey: the green and amber lines are too light for 12px text */}
              <Legend wrapperStyle={{ fontSize: 12, left: 0, width: '100%' }} formatter={(v) => <span style={{ color: cssColor('--slate-600') }}>{v}</span>} />
              <Line type="monotone" dataKey="attendance_percentage" name={t('dash.att_pct')} stroke="#059669" strokeWidth={2} dot={{ r: 3 }} />
              <Line type="monotone" dataKey="productivity_score"   name={t('dash.prod_pct')} stroke={cssColor('--brand-600')} strokeWidth={2} dot={{ r: 3 }} />
              <Line type="monotone" dataKey="punctuality_score"    name={t('dash.punc_pct')} stroke="#d97706" strokeWidth={2} dot={{ r: 3 }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Leave */}
      <div className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2">
            <CalendarDays size={18} className="text-brand-600" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-900">{t('dash.leave_balance')}</h2>
          </div>
          {pending_leave_requests > 0 && (
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20">
              {t(pending_leave_requests > 1 ? 'dash.pending_many' : 'dash.pending_one', { n: pending_leave_requests })}
            </span>
          )}
        </div>

        {leave.by_type.length === 0 ? (
          <EmptyState compact icon={CalendarDays} title={t('dash.no_leave', { year: period.year })} />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {leave.by_type.map((b) => (
              <div key={b.leave_type} className="border border-slate-200 rounded-[10px] p-4">
                <p className="text-sm text-slate-500 mb-1 truncate" title={leaveName(b.leave_type)}>{leaveName(b.leave_type)}</p>
                {b.active === false && (
                  <p className="text-[11px] text-slate-500 -mt-0.5 mb-1" data-testid={`dash-leave-off-${b.leave_type}`}>{t('lv.switched_off')}</p>
                )}
                <p className="text-xl font-semibold text-slate-900 tabular-nums">
                  {b.remaining}
                  <span className="text-sm font-normal text-slate-500"> {t('dash.days_left', { total: b.total })}</span>
                </p>
                {/* UI-013: the bar is the days left, as on the Leaves page */}
                <div className="mt-2.5 h-1.5 bg-slate-100 rounded-full overflow-hidden" aria-hidden="true">
                  <div
                    className="h-full rounded-full bg-brand-500"
                    style={{ width: `${b.total ? Math.min(100, Math.max(0, (b.remaining / b.total) * 100)) : 0}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <MyDetails />

      {/* Phase 13: resigning is self-service, kept out of the way */}
      <p className="text-center">
        <Link to="/my-exit" data-testid="my-dashboard-leaving"
          className="inline-flex items-center min-h-11 sm:min-h-0 text-xs text-slate-400 hover:text-slate-600 hover:underline">
          {t('dash.leaving')}
        </Link>
      </p>
    </div>
  )
}
