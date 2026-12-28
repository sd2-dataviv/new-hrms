import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CalendarDays, CheckCircle2, ChevronLeft, ChevronRight, XCircle, Clock3, AlertTriangle, Loader2, Users, Thermometer, Coffee, Palmtree, Gift, Timer, House } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { hijri, useHijri } from '../services/hijri'
import { useI18n } from '../i18n'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { FormError, splitErrors } from '../components/expenseCommon'
import { checkForm, focusFirstError, invalidProps, isoDaysFromToday, todayISO } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { CompOffPanel, CompOffQueue, ExtrasCards, YearEndButton } from '../components/LeaveExtras'
import SavedCopyNote from '../components/SavedCopyNote'
import { withSavedCopy } from '../services/savedCopy'
import EmployeePick, { usePick } from '../components/EmployeePick'
import LeaveTypesAdmin from '../components/LeaveTypesAdmin'
import LeaveRegister from '../components/LeaveRegister'
import Tabs from '../components/Tabs'
import { useConfirm } from '../components/hiringCommon'
import { eligibilityText, leaveRulesText, leaveTypeName, paySplitText, useLeaveTypeNames, useLeaveTypes } from '../services/leaveTypes'
import { RouteSteps, stepText, useFlows } from '../components/approvalSteps'

const LEAVE_COLORS = {
  sick:    { bg: 'bg-red-50',    text: 'text-red-700',    bar: 'bg-red-400',    ring: 'ring-red-600/15',    icon: Thermometer },
  casual:  { bg: 'bg-blue-50',   text: 'text-blue-700',   bar: 'bg-blue-400',   ring: 'ring-blue-600/15',   icon: Coffee },
  earned:  { bg: 'bg-green-50',  text: 'text-green-700',  bar: 'bg-green-400',  ring: 'ring-green-600/15',  icon: Palmtree },   // stored as 'earned'
  comp_off: { bg: 'bg-violet-50', text: 'text-violet-700', bar: 'bg-violet-400', ring: 'ring-violet-600/15', icon: Gift },
  short:   { bg: 'bg-amber-50',  text: 'text-amber-700',  bar: 'bg-amber-400',  ring: 'ring-amber-600/20',  icon: Timer },
  wfh:     { bg: 'bg-sky-50',    text: 'text-sky-700',    bar: 'bg-sky-400',    ring: 'ring-sky-600/20',    icon: House },
}

// 38 A: HR's own types get a colour of their own from these
const MORE_COLORS = [
  { bg: 'bg-rose-50', text: 'text-rose-700', bar: 'bg-rose-400', ring: 'ring-rose-600/15' },
  { bg: 'bg-emerald-50', text: 'text-emerald-700', bar: 'bg-emerald-400', ring: 'ring-emerald-600/15' },
  { bg: 'bg-indigo-50', text: 'text-indigo-700', bar: 'bg-indigo-400', ring: 'ring-indigo-600/15' },
  { bg: 'bg-teal-50', text: 'text-teal-700', bar: 'bg-teal-400', ring: 'ring-teal-600/20' },
  { bg: 'bg-fuchsia-50', text: 'text-fuchsia-700', bar: 'bg-fuchsia-400', ring: 'ring-fuchsia-600/15' },
  { bg: 'bg-orange-50', text: 'text-orange-700', bar: 'bg-orange-400', ring: 'ring-orange-600/20' },
]
const colorOf = (k) => LEAVE_COLORS[k] || MORE_COLORS[[...(k || '')].reduce((a, ch) => a + ch.charCodeAt(0), 0) % MORE_COLORS.length]

// The type's name in the person's language (38 A: HR's own names from the server)
function useTypeLabel() {
  const { t, lang } = useI18n()
  const names = useLeaveTypeNames()
  return (k) => leaveTypeName(t, lang, names[k], k)
}
// 38 C: "Delivery Date: 2026-12-20" for a request that names its event
function useEventText() {
  const { t } = useI18n()
  const names = useLeaveTypeNames()
  return (r) => {
    if (!r?.event_date) return ''
    const ev = names[r.leave_type]?.event
    return ev ? t('lv.event_on', { label: t(`lt.event.${ev}`), date: r.event_date }) : r.event_date
  }
}
const statusLabel = (t, s) => (['pending', 'pending_hr', 'approved', 'rejected', 'cancelled'].includes(s) ? t(`lv.st.${s}`) : s)

const STATUS_BADGE = {
  pending:  'bg-amber-50 text-amber-700 ring-amber-600/20',
  pending_hr: 'bg-orange-50 text-orange-700 ring-orange-600/20',
  approved: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  rejected: 'bg-red-50 text-red-700 ring-red-600/15',
  cancelled: 'bg-slate-100 text-slate-600',
}

export function BalanceCards({ employeeId }) {
  const { t } = useI18n()
  const typeLabel = useTypeLabel()
  // 34 E1: kept for offline viewing
  const { data: got, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['leave-balance', employeeId],
    queryFn: () => withSavedCopy('leave-balance', employeeId, () => api.get(`/api/leaves/balance/${employeeId}`).then((r) => r.data)),
  })
  const balances = got?.data || []

  if (isLoading) return <LoadingSpinner />
  if (isError) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback={t('lv.balance_failed')} testId="leave-balance-error" />

  return (
    <div className="space-y-4">
    <SavedCopyNote at={got?.savedAt} testId="leave-balance-saved-copy" />
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
      {balances.map((b) => {
        const c = colorOf(b.leave_type)
        const Icon = c.icon || CalendarDays
        const pct = b.total_days > 0 ? Math.round((b.remaining_days / b.total_days) * 100) : 0
        return (
          <div key={b.leave_type} className="card p-5" data-testid={`leave-balance-${b.leave_type}`}>
            <div className="flex items-start justify-between gap-3 mb-2">
              <p className="min-w-0 text-sm font-medium text-slate-700 break-words">
                {typeLabel(b.leave_type)}
                {b.active === false && (
                  <span className="chip ms-2 bg-slate-100 text-slate-600"
                    data-testid={`leave-balance-off-${b.leave_type}`}>{t('lv.switched_off')}</span>
                )}
              </p>
              <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-[10px] ${c.bg} ${c.text}`}><Icon size={18} aria-hidden="true" /></span>
            </div>
            <div className="flex items-end justify-between gap-2 mb-3">
              <span className="text-2xl font-semibold text-slate-900 tabular-nums">{b.remaining_days}</span>
              <span className="text-sm text-slate-500">{t('dash.days_left', { total: b.total_days })}</span>
            </div>
            {/* UI-013: days left, in the one accent colour (red is kept for warnings) */}
            <div className="w-full bg-slate-100 rounded-full h-1.5 mb-2" aria-hidden="true">
              <div className="bg-brand-500 h-1.5 rounded-full" style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} />
            </div>
            <div className="flex justify-between gap-2 text-xs text-slate-500 mt-1">
              <span>{t('lv.used', { n: b.used_days })}{b.carried_days > 0 ? t('lv.carried', { n: b.carried_days }) : ''}</span>
              {b.lop_days > 0 && <span className="text-red-700">{t('lv.lop', { n: b.lop_days })}</span>}
            </div>
            {b.pending_days > 0 && (
              <p className="mt-1 text-xs text-amber-700" data-testid={`leave-balance-pending-${b.leave_type}`}>{t('lv.pending_days', { n: b.pending_days })}</p>
            )}
          </div>
        )
      })}
    </div>
    <ExtrasCards employeeId={employeeId} />
    </div>
  )
}

// "1", "0.5 (first half)", ...
const daysText = (t, r) => (r.hours ? t('lv.hours', { n: r.hours, from: (r.start_time || '').slice(0, 5), to: (r.end_time || '').slice(0, 5) })
  : r.half_day ? t(r.half_day === 'first' ? 'lv.half_first' : 'lv.half_second') : `${+r.days_requested}`)

const BLANK = { leave_type: 'casual', start_date: '', end_date: '', reason: '', half_day: '', start_time: '', end_time: '',
  event_date: '', reduced_reason: '', override_reason: '' }
const LEAVE_FIELDS = ['employee_id', 'leave_type', 'start_date', 'end_date', 'reason', 'half_day', 'start_time', 'end_time',
  'event_date', 'reduced_reason', 'override_reason']
const REDUCED = ['third_child', 'adoption', 'commissioning']
const dayCount = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86400000) + 1
const toHours = (a, b) => { const m = (v) => { const [h, mi] = v.split(':').map(Number); return h * 60 + mi }; return (m(b) - m(a)) / 60 }

function FieldMsg({ id, text }) {
  return text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null
}

function RequestForm({ onSuccess }) {
  const { t, lang } = useI18n()          // Phase 7 C: the worker's own form in their language
  const [form, setForm] = useState(BLANK)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [forId, setForId] = useState('')
  // 38 A: the types this person can ask for, from the server
  const typesQ = useLeaveTypes(forId)
  const types = typesQ.data || []
  const type = types.find((x) => x.code === form.leave_type)
  const isShort = type ? type.kind === 'short' : form.leave_type === 'short'
  const halfOk = !type || type.half_day_allowed
  useEffect(() => {
    if (types.length && !types.some((x) => x.code === form.leave_type)) {
      const first = types.find((x) => x.code === 'casual') || types[0]
      setForm((f) => ({ ...f, leave_type: first.code, ...(first.half_day_allowed ? {} : { half_day: '' }) }))
    }
  }, [types, form.leave_type])
  const qc = useQueryClient()
  const { user } = useAuth()
  // HR, or a manager for their team, can file leave for someone (e.g. sick leave after the absence)
  const canFileFor = user?.role === 'admin' || user?.role === 'manager'
  const people = usePick({ enabled: canFileFor, limit: 2 })      // 34 S: is there anyone to file for
  // 38 C: rules this person doesn't meet; HR filing for them can go past one with a reason
  const hints = type?.eligibility || []
  const [askOverride, setAskOverride] = useState(false)
  const canOverride = user?.role === 'admin' && !!forId && Number(forId) !== user?.id
  const showOverride = canOverride && (hints.length > 0 || askOverride)
  const calDays = type?.day_basis === 'calendar' && !form.half_day && form.start_date && form.end_date && form.end_date >= form.start_date
    ? dayCount(form.start_date, form.end_date) : 0
  const change = (patch) => {
    setForm((f) => ({ ...f, ...patch }))
    setErrors((er) => { const n = { ...er }; for (const k of Object.keys(patch)) delete n[k]; return n })
  }

  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/leaves/request', { ...data, employee_id: forId ? Number(forId) : null }),
    onSuccess: () => {
      qc.invalidateQueries(['leave-balance', user.id])
      qc.invalidateQueries(['leave-history', user.id])
      qc.invalidateQueries({ queryKey: ['leave-types'] })
      toast.success(t('leave.submitted'))
      setForm(BLANK)
      setAskOverride(false)
      onSuccess?.()
    },
    onError: (e) => {
      const r = splitErrors(e, LEAVE_FIELDS, t('leave.failed'))
      if (r.fields.override_reason && canOverride) setAskOverride(true)
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })

  const today = todayISO()
  const earliest = isoDaysFromToday(-31)    // a past absence, up to 31 days back
  const latest = `${new Date().getFullYear() + 1}-12-31`     // 37 B2: this year and next only

  const check = () => {
    const errs = {}
    const day = { maxDate: latest }
    if (isShort) {
      Object.assign(errs, checkForm(form, {
        start_date: { required: true, requiredText: t('leave.pick_day_hours'), ...day, minDate: today, minDateText: t('leave.past_day') },
        start_time: { required: true, requiredText: t('leave.pick_day_hours') },
        end_time: { required: true, requiredText: t('leave.pick_day_hours') },
      }))
      if (!errs.start_time && !errs.end_time) {
        const h = toHours(form.start_time, form.end_time)
        if (h < 0.5 || h > 4) errs.end_time = t('lv.x.short_hint')
      }
    } else if (form.half_day) {
      Object.assign(errs, checkForm(form, {
        start_date: { required: true, requiredText: t('leave.pick_day'), ...day, minDate: earliest, minDateText: t('leave.past_start') },
      }))
    } else {
      Object.assign(errs, checkForm(form, {
        start_date: { required: true, requiredText: t('leave.pick_dates'), minDate: earliest, minDateText: t('leave.past_start') },
        end_date: { required: true, requiredText: t('leave.pick_dates'), ...day },
      }))
      if (!errs.start_date && !errs.end_date && form.end_date < form.start_date) errs.end_date = t('leave.end_before')
    }
    Object.assign(errs, checkForm(form, { reason: { max: 500 } }))
    if (type?.event && !form.event_date) errs.event_date = t('lv.err.event', { label: t(`lt.event.${type.event}`) })
    if (showOverride && (hints.length || form.override_reason.trim()) && form.override_reason.trim().length < 5) {
      errs.override_reason = t('lv.err.override')
    }
    return errs
  }
  // only what this type asks for goes to the server
  const extras = () => ({
    event_date: type?.event ? form.event_date || null : null,
    reduced_reason: type?.reduced_days ? form.reduced_reason || null : null,
    override_reason: showOverride ? form.override_reason.trim() || null : null,
  })

  const handle = (e) => {
    e.preventDefault()
    const errs = check()
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    if (isShort) {
      const { half_day, ...rest } = form
      return mutation.mutate({ ...rest, end_date: form.start_date, ...extras() })
    }
    if (form.half_day) return mutation.mutate({ ...form, end_date: form.start_date, start_time: null, end_time: null, ...extras() })
    mutation.mutate({ ...form, half_day: null, start_time: null, end_time: null, ...extras() })
  }

  return (
    <div className="card p-5 sm:p-6 max-w-lg">
      <h3 className="section-title">{t('leave.request_title')}</h3>
      <form onSubmit={handle} noValidate className="space-y-4">
        {canFileFor && (people.data || []).some((p) => p.id !== user.id) && (
          <div>
            <label className="label" htmlFor="leave-for">{t('leave.for_whom')}</label>
            <EmployeePick id="leave-for" value={forId} onChange={(e) => { setForId(e.target.value); setErrors((er) => ({ ...er, employee_id: undefined })) }} data-testid="leave-for"
              placeholder={t('leave.myself')} exclude={user.id}
              searchLabel={t('common.search_people')} searchPlaceholder={t('common.search_people_hint')} {...invalidProps('leave-for', errors.employee_id)} />
            <FieldMsg id="leave-for" text={errors.employee_id} />
          </div>
        )}
        <div>
          <label className="label label-req" htmlFor="leave-type">{t('leave.type')}</label>
          <select
            id="leave-type"
            value={form.leave_type}
            onChange={(e) => {
              const next = types.find((x) => x.code === e.target.value)
              change({ leave_type: e.target.value, ...(next && !next.half_day_allowed ? { half_day: '' } : {}) })
            }}
            className="input"
            {...invalidProps('leave-type', errors.leave_type)}
          >
            {!types.length && <option value={form.leave_type}>{typesQ.isError ? leaveTypeName(t, lang, null, form.leave_type, 'leave.') : t('lv.c.loading')}</option>}
            {types.map((x) => <option key={x.code} value={x.code}>{leaveTypeName(t, lang, x, x.code, 'leave.')}</option>)}
          </select>
          {type && !type.builtin ? <p className="mt-1 text-xs text-slate-600" data-testid="leave-type-rules">{leaveRulesText(t, type)}</p> : null}
          {type?.day_basis === 'calendar' && <p className="mt-1 text-xs text-slate-500" data-testid="leave-type-calendar">{t('lt.calendar_days')}</p>}
          {hints.length > 0 && (
            <ul className="mt-2 space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800" data-testid="leave-elig-hints">
              {hints.map((h) => (
                <li key={h.check} className="flex items-start gap-1.5" data-testid={`leave-elig-${h.check}`}>
                  <AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> {eligibilityText(t, h)}
                </li>
              ))}
            </ul>
          )}
          <FieldMsg id="leave-type" text={errors.leave_type} />
        </div>

        {type?.event && (
          <div>
            <label className="label label-req" htmlFor="leave-event">{t(`lt.event.${type.event}`)}</label>
            <input id="leave-event" type="date" max={latest} value={form.event_date} className="input" data-testid="leave-event"
              onChange={(e) => change({ event_date: e.target.value })} {...invalidProps('leave-event', errors.event_date)} />
            <FieldMsg id="leave-event" text={errors.event_date} />
          </div>
        )}
        {type?.reduced_days ? (
          <div>
            <label className="label" htmlFor="leave-reduced">{t('lv.f.reduced')}</label>
            <select id="leave-reduced" className="input" value={form.reduced_reason} data-testid="leave-reduced"
              onChange={(e) => change({ reduced_reason: e.target.value })} {...invalidProps('leave-reduced', errors.reduced_reason)}>
              <option value="">{t('lv.reduced.none')}</option>
              {REDUCED.map((k) => <option key={k} value={k}>{t(`lv.reduced.${k}`)}</option>)}
            </select>
            <FieldMsg id="leave-reduced" text={errors.reduced_reason} />
          </div>
        ) : null}

        {!isShort && halfOk && <div>
          <label className="label" htmlFor="leave-duration">{t('leave.duration')}</label>
          <select id="leave-duration" value={form.half_day}
            onChange={(e) => change({ half_day: e.target.value, end_date: e.target.value ? form.start_date : form.end_date })}
            className="input" {...invalidProps('leave-duration', errors.half_day)}>
            <option value="">{t('leave.full')}</option>
            <option value="first">{t('leave.first_half')}</option>
            <option value="second">{t('leave.second_half')}</option>
          </select>
          <FieldMsg id="leave-duration" text={errors.half_day} />
        </div>}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="label label-req" htmlFor="leave-start">{form.half_day || isShort ? t('leave.day') : t('leave.from')}</label>
            <input
              id="leave-start"
              type="date"
              min={isShort ? today : earliest}
              max={latest}
              value={form.start_date}
              onChange={(e) => change({ start_date: e.target.value, ...(form.half_day || isShort ? { end_date: e.target.value } : {}) })}
              className="input"
              {...invalidProps('leave-start', errors.start_date)}
            />
            <FieldMsg id="leave-start" text={errors.start_date} />
          </div>
          {isShort && <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="label label-req" htmlFor="short-from">{t('leave.from')}</label>
              <input id="short-from" type="time" className="input" value={form.start_time}
                onChange={(e) => change({ start_time: e.target.value })} {...invalidProps('short-from', errors.start_time)} />
              <FieldMsg id="short-from" text={errors.start_time} />
            </div>
            <div>
              <label className="label label-req" htmlFor="short-to">{t('leave.to')}</label>
              <input id="short-to" type="time" className="input" value={form.end_time}
                onChange={(e) => change({ end_time: e.target.value })} {...invalidProps('short-to', errors.end_time)} />
              <FieldMsg id="short-to" text={errors.end_time} />
            </div>
          </div>}
          {!form.half_day && !isShort && <div>
            <label className="label label-req" htmlFor="leave-end">{t('leave.to')}</label>
            <input
              id="leave-end"
              type="date"
              min={form.start_date || earliest}
              max={latest}
              value={form.end_date}
              onChange={(e) => change({ end_date: e.target.value })}
              className="input"
              {...invalidProps('leave-end', errors.end_date)}
            />
            <FieldMsg id="leave-end" text={errors.end_date} />
          </div>}
        </div>
        {calDays > 0 && <p className="text-xs text-slate-600" data-testid="leave-pay-split">{paySplitText(t, type, calDays)}</p>}

        <div>
          <label className="label" htmlFor="leave-reason">{t('leave.reason')}</label>
          <textarea
            id="leave-reason"
            value={form.reason}
            onChange={(e) => change({ reason: e.target.value })}
            rows={3}
            maxLength={500}
            placeholder={t('leave.reason_ph')}
            className="input resize-none"
            {...invalidProps('leave-reason', errors.reason)}
          />
          <FieldMsg id="leave-reason" text={errors.reason} />
        </div>

        {showOverride && (
          <div>
            <label className="label label-req" htmlFor="leave-override">{t('lv.f.override')}</label>
            <textarea id="leave-override" rows={2} maxLength={300} className="input resize-none" value={form.override_reason}
              onChange={(e) => change({ override_reason: e.target.value })} data-testid="leave-override"
              aria-describedby={errors.override_reason ? 'leave-override-error' : 'leave-override-hint'}
              aria-invalid={errors.override_reason ? true : undefined} />
            {errors.override_reason ? <FieldMsg id="leave-override" text={errors.override_reason} />
              : <p id="leave-override-hint" className="mt-1 text-xs text-slate-500">{t('lv.f.override_hint')}</p>}
          </div>
        )}

        <FormError text={error} testid="leave-form-error" />
        <button
          type="submit"
          disabled={mutation.isPending}
          className="btn-primary w-full py-2.5"
        >
          {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
          {mutation.isPending ? t('join.sending') : t('leave.submit')}
        </button>
      </form>
    </div>
  )
}

export function HistoryTable({ employeeId, onRequest }) {
  const { t } = useI18n()
  const typeLabel = useTypeLabel()
  const eventText = useEventText()
  const { user } = useAuth()
  const qc = useQueryClient()
  const showHijri = useHijri()
  const [ask, confirmBox] = useConfirm()
  const { data: requests = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['leave-history', employeeId],
    queryFn: () => api.get(`/api/leaves/history/${employeeId}`).then((r) => r.data),
  })
  // §78 A: a leave on an approval route shows its step
  const flows = useFlows('leave', requests.filter((r) => r.status === 'pending' || r.status === 'pending_hr').map((r) => r.id))
  // 37 A1: withdraw a pending leave, or cancel an approved one (yours before it starts; HR: anyone else's)
  const cancel = useMutation({
    mutationFn: (id) => api.put(`/api/leaves/${id}/cancel`, {}),
    onSuccess: () => {
      toast.success(t('lv.cancelled_ok'))
      qc.invalidateQueries({ queryKey: ['leave-history'] })
      qc.invalidateQueries({ queryKey: ['leave-balance'] })
    },
    onError: (e) => toast.error(errorText(e, t('lv.cancel_failed'))),
  })
  const today = todayISO()                  // local day, as the server's site day
  const canCancel = (r) => {
    const own = r.employee_id === user?.id
    if (r.status === 'pending' || r.status === 'pending_hr') return own || user?.role === 'admin'
    if (r.status === 'approved') return own ? r.start_date > today : user?.role === 'admin'
    return false
  }

  if (isLoading) return <LoadingSpinner />
  if (isError) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback={t('lv.history_failed')} testId="leave-history-error" />

  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-full sm:min-w-[640px] text-sm">
        <thead className="table-head">
          <tr>
            {['type', 'from', 'to', 'days', 'status', 'lop', 'reason', 'action'].map((h) => (
              <th key={h} className={`px-4 py-3 font-medium whitespace-nowrap ${h === 'days' ? 'text-end' : 'text-start'}`}>{t(`lv.col.${h}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {requests.map((r) => (
            <tr key={r.id} className="hover:bg-slate-50 transition-colors">
              <td className="px-4 py-3 font-medium text-slate-900 min-w-[8rem] break-words">
                {typeLabel(r.leave_type)}
                {r.event_date && <div className="text-xs font-normal text-slate-500" data-testid={`leave-event-${r.id}`}>{eventText(r)}</div>}
              </td>
              <td className="px-4 py-3 text-slate-700 whitespace-nowrap">{r.start_date}{showHijri && <div className="text-xs text-slate-500">{hijri(r.start_date)}</div>}</td>
              <td className="px-4 py-3 text-slate-700 whitespace-nowrap">{r.end_date}{showHijri && <div className="text-xs text-slate-500">{hijri(r.end_date)}</div>}</td>
              <td className="px-4 py-3 text-end text-slate-700 tabular-nums">{daysText(t, r)}</td>
              <td className="px-4 py-3">
                <span className={`chip ${STATUS_BADGE[r.status] || 'bg-slate-100 text-slate-600'}`}>
                  {r.status === 'approved' && <CheckCircle2 size={11} />}
                  {r.status === 'rejected' && <XCircle size={11} />}
                  {(r.status === 'pending' || r.status === 'pending_hr') && <Clock3 size={11} />}
                  {statusLabel(t, r.status)}
                </span>
                {stepText(t, 'lv.step', flows[r.id]) && (
                  <div className="text-xs text-slate-600 mt-1 max-w-[220px] [overflow-wrap:anywhere]" data-testid={`leave-step-${r.id}`}>{stepText(t, 'lv.step', flows[r.id])}</div>
                )}
                {r.status === 'rejected' && r.decision_note && (
                  <div className="text-xs text-slate-500 mt-1 max-w-[220px]" data-testid={`leave-reject-note-${r.id}`}>{t('lv.reject_note', { note: r.decision_note })}</div>
                )}
              </td>
              <td className="px-4 py-3">
                {r.is_lop ? (
                  <span className="text-xs text-red-700 font-medium flex items-center gap-1 whitespace-nowrap">
                    <AlertTriangle size={11} /> {t('lv.lop_days', { n: r.lop_days })}
                  </span>
                ) : <span className="text-slate-400 text-xs">—</span>}
              </td>
              <td className="px-4 py-3 text-slate-500 max-w-[180px] truncate" title={r.reason || undefined}>{r.reason || '—'}</td>
              <td className="px-4 py-3">
                {canCancel(r) && (
                  <button type="button" className="inline-flex items-center min-h-10 sm:min-h-0 text-xs font-medium text-red-700 hover:underline whitespace-nowrap disabled:opacity-50"
                    disabled={cancel.isPending} data-testid={`leave-cancel-${r.id}`}
                    onClick={async () => {
                      const label = r.status === 'approved' ? t('lv.cancel_leave') : t('lv.withdraw')
                      if (await ask({ title: `${label}?`, text: t('lv.cancel_confirm'), confirmLabel: label, cancelLabel: t('common.close'), danger: true })) cancel.mutate(r.id)
                    }}>
                    {r.status === 'approved' ? t('lv.cancel_leave') : t('lv.withdraw')}
                  </button>
                )}
              </td>
            </tr>
          ))}
          {requests.length === 0 && (
            <tr>
              <td colSpan={8}>
                <EmptyState icon={CalendarDays} title={t('lv.none')} compact
                  action={onRequest && <button type="button" className="btn-primary" onClick={onRequest}>{t('lv.tab.request')}</button>} />
              </td>
            </tr>
          )}
        </tbody>
      </table>
      {confirmBox}
    </div>
  )
}

const PAGE = 50

function PendingApprovals({ orgWide }) {
  const { t } = useI18n()
  const { user } = useAuth()
  const typeLabel = useTypeLabel()
  const eventText = useEventText()
  const showHijri = useHijri()
  const qc = useQueryClient()

  // Admins read the organisation-wide queue; managers read only their own
  // team's. Calling the org endpoint as a manager would 403 — the backend
  // keeps team scope and org scope deliberately separate.
  const [page, setPage] = useState(1)
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['leaves-pending', orgWide, page],
    queryFn: () =>
      orgWide
        ? api.get('/api/leaves/pending', { params: { page, size: PAGE } }).then((r) => r.data)
        : api.get('/api/team/leaves/pending', { params: { page, size: PAGE } })
          .then((r) => ({ items: r.data.pending, total: r.data.total ?? r.data.pending.length })),
    placeholderData: (prev) => prev,
  })
  const pending = data?.items || []
  const total = data?.total ?? pending.length
  const pages = Math.max(1, Math.ceil(total / PAGE))
  const flows = useFlows('leave', pending.map((r) => r.id))            // §78 A: a routed leave's steps
  const notMine = (r) => !!flows[r.id] && !flows[r.id].can_decide
  useEffect(() => { if (page > pages) setPage(pages) }, [page, pages])     // the last one on a page was decided

  // 38 C: HR approving past a rule (e.g. the gender warning) gives a reason; it is logged
  const [overriding, setOverriding] = useState(null)
  const [why, setWhy] = useState('')
  const [whyErr, setWhyErr] = useState('')
  const approve = useMutation({
    mutationFn: ({ id, note }) => api.put(`/api/leaves/${id}/approve`, note ? { note } : {}),
    onSuccess: () => {
      qc.invalidateQueries(['leaves-pending']); toast.success(t('lv.approved'))
      setOverriding(null); setWhy(''); setWhyErr('')
    },
    onError: (e, v) => {
      const fe = splitErrors(e, ['note'], t('lv.error'))
      if (v.note !== undefined && fe.fields.note) { setWhyErr(fe.fields.note); return }
      toast.error(errorText(e, t('lv.error')))
    },
  })
  const openWarnings = (r) => (r.eligibility?.warnings?.length && !r.eligibility?.override ? r.eligibility.warnings : null)
  const askWhy = (r) => user?.role === 'admin' && !!openWarnings(r)
  const sendWhy = (r) => {
    if (why.trim().length < 5) { setWhyErr(t('lv.err.override')); return }
    approve.mutate({ id: r.id, note: why.trim() })
  }

  // Phase 11 D: rejecting asks for an optional reason; the employee sees it
  const [rejecting, setRejecting] = useState(null)
  const [note, setNote] = useState('')
  const reject = useMutation({
    mutationFn: ({ id, note }) => api.put(`/api/leaves/${id}/reject`, { note: note.trim() || null }),
    onSuccess: () => { qc.invalidateQueries(['leaves-pending']); toast.success(t('lv.rejected')); setRejecting(null); setNote('') },
    onError: (e) => toast.error(errorText(e, t('lv.reject_failed'))),
  })

  if (isLoading) return <LoadingSpinner />
  if (isError) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback={t('lv.pending_failed')} testId="leave-pending-error" />

  return (
    <div className="card overflow-x-auto">
      {total > 0 && (
        <div className="px-4 py-2.5 bg-amber-50/70 border-b border-amber-100 text-xs font-medium text-amber-800">
          {total === 1 ? t('lv.awaiting_one') : t('lv.awaiting', { n: total })}
        </div>
      )}
      <table className="w-full min-w-full sm:min-w-[760px] text-sm">
        <thead className="table-head">
          <tr>
            {['employee', 'type', 'from', 'to', 'days', 'lop', 'reason', 'action'].map((h) => (
              <th key={h} className={`px-4 py-3 font-medium whitespace-nowrap ${h === 'days' ? 'text-end' : 'text-start'}`}>{t(`lv.col.${h}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {pending.map((r) => (
            <tr key={r.id} className="hover:bg-slate-50 transition-colors">
              <td className="px-4 py-3">
                <div className="font-medium text-slate-900 max-w-[14rem] truncate" title={r.employee_name || undefined}>{r.employee_name || t('lv.employee_n', { id: r.employee_id })}</div>
                <div className="text-xs text-slate-500 max-w-[14rem] truncate" title={r.employee_email || undefined}>{r.employee_email || t('lv.id', { id: r.employee_id })}</div>
              </td>
              <td className="px-4 py-3 text-slate-900 min-w-[8rem]">
                {typeLabel(r.leave_type)}
                {r.status === 'pending_hr' && !flows[r.id] && <div className="text-xs text-orange-700" data-testid={`pending-hr-${r.id}`}>{t('lv.mgr_ok')}</div>}
                <RouteSteps flow={flows[r.id]} testid={`pending-route-${r.id}`} />
                {r.event_date && <div className="text-xs text-slate-500" data-testid={`pending-event-${r.id}`}>{eventText(r)}</div>}
                {openWarnings(r) && (
                  <div className="mt-1 space-y-0.5" data-testid={`pending-warn-${r.id}`}>
                    <span className="chip bg-amber-50 text-amber-800 ring-amber-600/20">
                      <AlertTriangle size={11} aria-hidden="true" /> {t('lv.warn')}
                    </span>
                    {openWarnings(r).map((w) => <div key={w.check} className="max-w-[16rem] text-xs text-amber-800">{eligibilityText(t, w)}</div>)}
                  </div>
                )}
                {r.eligibility?.override && (
                  <div className="max-w-[16rem] text-xs text-slate-500" data-testid={`pending-override-${r.id}`}>
                    {t('lv.override_by', { name: r.eligibility.override.by_name || '', reason: r.eligibility.override.reason || '' })}
                  </div>
                )}
              </td>
              <td className="px-4 py-3 text-slate-700 whitespace-nowrap">{r.start_date}{showHijri && <div className="text-xs text-slate-500">{hijri(r.start_date)}</div>}</td>
              <td className="px-4 py-3 text-slate-700 whitespace-nowrap">{r.end_date}{showHijri && <div className="text-xs text-slate-500">{hijri(r.end_date)}</div>}</td>
              <td className="px-4 py-3 text-end text-slate-700 tabular-nums">{daysText(t, r)}</td>
              <td className="px-4 py-3">
                {r.is_lop
                  ? <span className="text-xs text-red-700 font-medium whitespace-nowrap">{t('lv.lop_days', { n: r.lop_days })}</span>
                  : <span className="text-slate-400 text-xs">—</span>}
              </td>
              <td className="px-4 py-3 text-slate-500 max-w-[160px] truncate" title={r.reason || undefined}>{r.reason || '—'}</td>
              <td className="px-4 py-3">
                {notMine(r) ? <span className="text-xs text-slate-500" data-testid={`leave-not-mine-${r.id}`}>{t('lv.route.not_yours')}</span> : (
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    onClick={() => {
                      if (askWhy(r)) { setOverriding(overriding === r.id ? null : r.id); setWhy(''); setWhyErr(''); setRejecting(null) }
                      else approve.mutate({ id: r.id })
                    }}
                    disabled={approve.isPending}
                    aria-expanded={askWhy(r) ? overriding === r.id : undefined}
                    data-testid={`leave-approve-${r.id}`}
                    className="inline-flex items-center gap-1 min-h-10 sm:min-h-0 rounded-lg px-2.5 py-1.5 text-xs font-medium bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20 hover:bg-emerald-100 disabled:opacity-50"
                  >
                    <CheckCircle2 size={13} /> {t('lv.approve')}
                  </button>
                  <button
                    onClick={() => { setRejecting(rejecting === r.id ? null : r.id); setNote(''); setOverriding(null) }}
                    disabled={reject.isPending}
                    aria-expanded={rejecting === r.id}
                    data-testid={`leave-reject-open-${r.id}`}
                    className="inline-flex items-center gap-1 min-h-10 sm:min-h-0 rounded-lg px-2.5 py-1.5 text-xs font-medium bg-red-50 text-red-700 ring-1 ring-inset ring-red-600/15 hover:bg-red-100 disabled:opacity-50"
                  >
                    <XCircle size={13} /> {t('lv.reject')}
                  </button>
                </div>
                )}
                {overriding === r.id && (
                  <form className="mt-2 space-y-1.5 w-56" data-testid={`leave-approve-form-${r.id}`} noValidate
                    onSubmit={(e) => { e.preventDefault(); sendWhy(r) }}>
                    <label htmlFor={`leave-approve-why-${r.id}`} className="text-xs text-slate-600">{t('lv.approve_reason')}</label>
                    <input id={`leave-approve-why-${r.id}`} className="input text-xs py-1.5" maxLength={500} autoFocus value={why}
                      placeholder={t('lv.approve_reason_ph')} onChange={(e) => { setWhy(e.target.value); setWhyErr('') }}
                      onKeyDown={(e) => { if (e.key === 'Escape') setOverriding(null) }} data-testid={`leave-approve-why-${r.id}`}
                      {...invalidProps(`leave-approve-why-${r.id}`, whyErr)} />
                    <FieldMsg id={`leave-approve-why-${r.id}`} text={whyErr} />
                    <div className="flex gap-1.5">
                      <button type="button" className="btn-secondary px-2.5 py-1 text-xs" onClick={() => setOverriding(null)}>{t('lv.cancel')}</button>
                      <button type="submit" className="btn-primary px-2.5 py-1 text-xs" disabled={approve.isPending}
                        data-testid={`leave-approve-confirm-${r.id}`}>{t('lv.approve_anyway')}</button>
                    </div>
                  </form>
                )}
                {rejecting === r.id && (
                  <form className="mt-2 space-y-1.5 w-56" data-testid={`leave-reject-form-${r.id}`} noValidate
                    onSubmit={(e) => { e.preventDefault(); reject.mutate({ id: r.id, note }) }}>
                    <label htmlFor={`leave-reject-note-in-${r.id}`} className="text-xs text-slate-600">
                      {t('lv.reason')} <span className="text-slate-400">{t('lv.reason_optional', { name: r.employee_name?.split(' ')[0] || t('lv.they') })}</span>
                    </label>
                    <input id={`leave-reject-note-in-${r.id}`} className="input text-xs py-1.5" maxLength={500} autoFocus value={note}
                      placeholder={t('lv.reject_ph')} onChange={(e) => setNote(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Escape') setRejecting(null) }} />
                    <div className="flex gap-1.5">
                      <button type="button" className="btn-secondary px-2.5 py-1 text-xs" onClick={() => setRejecting(null)}>{t('lv.cancel')}</button>
                      <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 px-2.5 py-1 text-xs" disabled={reject.isPending}
                        data-testid={`leave-reject-confirm-${r.id}`}>{t('lv.reject')}</button>
                    </div>
                  </form>
                )}
              </td>
            </tr>
          ))}
          {pending.length === 0 && (
            <tr>
              <td colSpan={8}>
                <EmptyState icon={CheckCircle2} title={t('lv.no_pending')} compact />
              </td>
            </tr>
          )}
        </tbody>
      </table>
      {pages > 1 && (
        <nav className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 px-4 py-2 text-xs text-slate-600"
          aria-label={t('lv.pages')} data-testid="leave-pending-pager">
          <button type="button" className="btn-secondary px-2.5 py-1 text-xs" disabled={page <= 1 || isFetching}
            onClick={() => setPage((p) => Math.max(1, p - 1))} data-testid="leave-pending-prev">{t('lv.prev')}</button>
          <span>{t('lv.page_of', { page, pages })}</span>
          <button type="button" className="btn-secondary px-2.5 py-1 text-xs" disabled={page >= pages || isFetching}
            onClick={() => setPage((p) => Math.min(pages, p + 1))} data-testid="leave-pending-next">{t('lv.next')}</button>
        </nav>
      )}
    </div>
  )
}

// 38 D: approved leave of the people around me; a type hidden from the team shows as On Leave
const monthOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
const shiftMonth = (m, n) => { const [y, mo] = m.split('-').map(Number); return monthOf(new Date(y, mo - 1 + n, 1)) }

function TeamCalendar() {
  const { t, lang } = useI18n()
  const typeLabel = useTypeLabel()
  const [month, setMonth] = useState(() => monthOf(new Date()))
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['leave-team-calendar', month],
    queryFn: () => api.get('/api/leaves/team-calendar', { params: { month } }).then((r) => r.data),
    placeholderData: (prev) => prev,
  })
  const items = data?.items || []
  const [y, mo] = month.split('-').map(Number)
  const title = new Date(y, mo - 1, 1).toLocaleDateString(lang === 'en' ? 'en-IN' : lang, { month: 'long', year: 'numeric' })
  const typeOf = (x) => (x.leave_type ? typeLabel(x.leave_type) : t('lv.on_leave'))

  return (
    <div className="space-y-3" data-testid="leave-team-calendar">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-slate-500">{t('lv.team.hint')}</p>
        <div className="flex items-center gap-1">
          <button type="button" className="btn-secondary h-10 w-10 p-0" onClick={() => setMonth((m) => shiftMonth(m, -1))}
            aria-label={t('lv.team.prev')} data-testid="leave-team-prev"><ChevronLeft size={16} className="rtl:rotate-180" /></button>
          <span className="min-w-[9rem] text-center text-sm font-medium text-slate-900" aria-live="polite" data-testid="leave-team-month">{title}</span>
          <button type="button" className="btn-secondary h-10 w-10 p-0" onClick={() => setMonth((m) => shiftMonth(m, 1))}
            aria-label={t('lv.team.next')} data-testid="leave-team-next"><ChevronRight size={16} className="rtl:rotate-180" /></button>
        </div>
      </div>
      {isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback={t('lv.team.failed')} testId="leave-team-error" />
      ) : !items.length ? (
        <div className="card"><EmptyState icon={Users} title={t('lv.team.none')} compact testid="leave-team-empty" /></div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="leave-team-list">
          {items.map((x) => {
            const c = x.leave_type ? colorOf(x.leave_type) : { bg: 'bg-slate-100', text: 'text-slate-700', ring: '' }
            return (
              <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 px-4 sm:px-5 py-3" data-testid={`leave-team-${x.id}`}>
                <div className="min-w-0">
                  <p className="font-medium text-slate-900 break-words">{x.mine ? t('lv.team.you') : x.name}</p>
                  <p className="text-xs text-slate-500">
                    {x.start_date === x.end_date ? x.start_date : `${x.start_date} – ${x.end_date}`}
                    {x.half_day ? ` · ${t('lv.team.half')}` : ''}
                  </p>
                </div>
                <span className={`chip shrink-0 ${c.bg} ${c.text} ${c.ring}`} data-testid={`leave-team-type-${x.id}`}>
                  {typeOf(x)}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export default function Leaves() {
  const { user, can } = useAuth()
  const { t } = useI18n()
  // Managers hold team.leave.approve too — gating this tab on role === 'admin'
  // hid the approvals queue from the very people expected to action it.
  const canApprove = can('team.leave.approve')
  const orgWide = can('leave.read.all')
  const hrTypes = can('leave.read.all')            // 38 A: HR keeps the leave types
  const register = ['admin', 'manager'].includes(user?.role)   // 43 A
  const typeLabel = useTypeLabel()
  const [historyOf, setHistoryOf] = useState('')   // 37 A1: HR looks at (and cancels) someone's leave
  const tabs = [
    ...(canApprove ? ['pending'] : []), 'balance', 'request', 'compoff', 'history', 'team', ...(register ? ['register'] : []),
    ...(hrTypes ? ['types'] : []),
  ]
  // The tab is in the URL (?tab=), so refresh, Back and links keep it
  const [params, setParams] = useSearchParams()
  const asked = params.get('tab')
  const tab = tabs.includes(asked) ? asked : (canApprove ? 'pending' : 'balance')
  const setTab = (id) => { const n = new URLSearchParams(params); n.set('tab', id); setParams(n) }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="page-title flex items-center gap-2">
          <CalendarDays size={24} className="text-brand-600" />
          {t('nav.leaves')}
        </h1>
        <p className="page-subtitle">{t('lv.subtitle')}</p>
      </div>

      <Tabs label={t('nav.leaves')} value={tab} onChange={setTab}
        tabs={tabs.map((id) => ({ id, label: t(`lv.tab.${id}`), testid: `leave-tab-${id}` }))} />

      {/* Content */}
      {tab === 'pending' && canApprove && (
        <div className="space-y-4">
          <PendingApprovals orgWide={orgWide} />
          <CompOffQueue />
          {user?.role === 'admin' && <YearEndButton />}
        </div>
      )}
      {tab === 'compoff' && <CompOffPanel />}
      {tab === 'types' && hrTypes && <LeaveTypesAdmin />}
      {tab === 'team' && <TeamCalendar />}
      {tab === 'register' && register && (
        <LeaveRegister typeLabel={typeLabel}
          renderPerson={(id) => <><BalanceCards employeeId={id} /><HistoryTable employeeId={id} /></>} />
      )}
      {tab === 'balance' && <BalanceCards employeeId={user?.id} />}
      {tab === 'request' && <RequestForm onSuccess={() => setTab('history')} />}
      {tab === 'history' && (
        <div className="space-y-3">
          {user?.role === 'admin' && (
            <div className="max-w-xs">
              <EmployeePick id="leave-history-of" value={historyOf} onChange={(e) => setHistoryOf(e.target.value)}
                data-testid="leave-history-of" placeholder={t('leave.myself')} exclude={user.id}
                searchLabel={t('common.search_people')} searchPlaceholder={t('common.search_people_hint')} />
            </div>
          )}
          <HistoryTable employeeId={historyOf ? Number(historyOf) : user?.id} onRequest={historyOf ? undefined : () => setTab('request')} />
        </div>
      )}
    </div>
  )
}
