import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Fragment, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useSearchParams } from 'react-router-dom'
import { Clock, Plus, X, Loader2, ChevronLeft, ChevronRight, CalendarDays, MapPin, Pencil, AlertTriangle, PartyPopper, Fingerprint, ChevronDown, Lock, FilePen, Tablet, Camera, CameraOff, ScanFace, Ban } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { FormError, splitErrors } from '../components/expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps, todayISO } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import LocationsModal from '../components/LocationsModal'
import HolidaysModal from '../components/HolidaysModal'
import KiosksModal from '../components/KiosksModal'
import MyOvertime from '../components/MyOvertime'
import { hijri, useHijri } from '../services/hijri'
import { fmtDistance, osmLink } from '../services/geo'
import EmployeePick, { useDebounced, usePeopleByIds } from '../components/EmployeePick'
import LoadError from '../components/LoadError'
import useBlobUrl from '../services/useBlobUrl'
import { useI18n } from '../i18n'
import { leaveTypeName, useLeaveTypeNames } from '../services/leaveTypes'

// The backend derives every status (services/attendance_status.py); this only names and colours them.
const STATUS = {
  present:        ['Present',        'bg-emerald-50 text-emerald-700 ring-emerald-600/15'],
  late:           ['Late',           'bg-amber-50 text-amber-700 ring-amber-600/20'],
  half_day:       ['Half Day',       'bg-orange-50 text-orange-700 ring-orange-600/20'],
  absent:         ['Absent',         'bg-red-50 text-red-700 ring-red-600/15'],
  not_checked_in: ['Not Checked In', 'bg-slate-100 text-slate-600'],
  weekend:        ['Weekend',        'bg-blue-50 text-blue-700 ring-blue-600/15'],
  holiday:        ['Holiday',        'bg-purple-50 text-purple-700 ring-purple-600/15'],
  sick_leave:     ['Sick Leave',     'bg-pink-50 text-pink-700 ring-pink-600/15'],
  casual_leave:   ['Casual Leave',   'bg-cyan-50 text-cyan-700 ring-cyan-600/20'],
  paid_leave:     ['Paid Leave',     'bg-teal-50 text-teal-700 ring-teal-600/20'],
  unpaid_leave:   ['Unpaid Leave',   'bg-rose-50 text-rose-700 ring-rose-600/15'],
  comp_off_leave: ['Comp-off',       'bg-violet-50 text-violet-700 ring-violet-600/15'],
  wfh:            ['Work from Home', 'bg-sky-50 text-sky-700 ring-sky-600/20'],
  upcoming:       ['Upcoming',       'bg-slate-50 text-slate-400'],
  not_joined:     ['Not Joined Yet', 'bg-slate-50 text-slate-400'],   // before the joining date
  left:           ['Left',           'bg-slate-50 text-slate-400'],   // after the last working day
  no_punch:       ['No Punch',       'bg-yellow-50 text-yellow-800 ring-yellow-600/20'], // 45: fixed salary, paid
  before_go_live: ['Before Go-live', 'bg-slate-50 text-slate-400'],
  needs_check:    ['Needs Check',    'bg-amber-50 text-amber-800 ring-amber-600/20'],  // 47 A: no punch, camera was down
}
const PRESENT = ['present', 'late', 'half_day']
const LEAVE = ['sick_leave', 'casual_leave', 'paid_leave', 'unpaid_leave']
// 38 B: HR's own leave types show as <code>_leave too
const isLeave = (s) => LEAVE.includes(s) || (s?.endsWith('_leave') && s !== 'short_leave')
const titled = (s) => (s || 'unknown').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())

// A status's name; HR's own "<code>_leave" types by the type's name
function useStatusLabel() {
  const { t, lang } = useI18n()
  const names = useLeaveTypeNames()
  return (s) => {
    if (STATUS[s]) return STATUS[s][0]
    const code = s?.endsWith('_leave') ? s.slice(0, -6) : null
    return code && names[code] ? leaveTypeName(t, lang, names[code], code) : titled(s)
  }
}

function StatusBadge({ status }) {
  const statusLabel = useStatusLabel()
  const cls = STATUS[status]?.[1] || (isLeave(status) ? 'bg-teal-50 text-teal-700 ring-teal-600/20' : 'bg-slate-100 text-slate-600')
  return <span className={`chip ${cls}`}>{statusLabel(status)}</span>
}

// a tile's colour dot (six tiles a row leave no room for an icon square)
const TONES = {
  green: 'bg-emerald-500', amber: 'bg-amber-500', orange: 'bg-orange-500',
  gray: 'bg-slate-400', indigo: 'bg-brand-500', red: 'bg-red-500', teal: 'bg-teal-500',
  purple: 'bg-purple-500',
}

function StatCard({ label, value, tone = 'gray' }) {
  return (
    <div className="rounded-[12px] border border-slate-200 bg-white px-4 py-3">
      <div className="flex items-center gap-1.5 text-sm text-slate-500">
        <span className={`h-2 w-2 shrink-0 rounded-full ${TONES[tone] || TONES.gray}`} aria-hidden="true" />
        <span className="min-w-0 break-words">{label}</span>
      </div>
      <div className="mt-1 text-2xl font-semibold text-slate-900 tabular-nums">{value}</div>
    </div>
  )
}

// "930" / "9:30" / "0930" -> "09:30"; anything else is left for the pattern check to flag.
const normaliseTime = (v) => {
  const m = v.trim().match(/^([01]?\d|2[0-3]):?([0-5]\d)$/)
  return m ? `${m[1].padStart(2, '0')}:${m[2]}` : v.trim()
}
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/
const timeProblem = (v) => (v && !TIME_RE.test(normaliseTime(v)) ? 'Use 24-hour HH:MM, e.g. 09:30 or 18:05' : '')
const toMin = (v) => { const [h, m] = normaliseTime(v).split(':').map(Number); return h * 60 + m }
const TIME_KEYS = ['login_time', 'lunch_time', 'logout_time']

function FieldMsg({ id, text }) {
  return text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null
}

// Escape closes a dialog (after asking when something was typed)
function useEscape(fn) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') fn() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
}

/* 24-hour HH:MM entry. The native time picker follows the browser locale and
 * shows AM/PM on many machines, so a plain text field is used instead. */
function Time24Input({ id, value, onChange, error }) {
  return (
    <>
      <input id={id} type="text" inputMode="numeric" placeholder="HH:MM" maxLength={5}
        pattern="([01]\d|2[0-3]):[0-5]\d" title="24-hour time, e.g. 09:30 or 18:05"
        value={value} onChange={(e) => onChange(e.target.value)} onBlur={(e) => onChange(normaliseTime(e.target.value))}
        className="input" {...invalidProps(id, error)} />
      <FieldMsg id={id} text={error} />
    </>
  )
}

// Three time boxes: each must be HH:MM (order is checked by the server for night shifts)
function TimeBoxes({ prefix, form, set, errors }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
      <div><label className="label" htmlFor={`${prefix}-in`}>Check-in</label><Time24Input id={`${prefix}-in`} value={form.login_time} onChange={set('login_time')} error={errors.login_time} /></div>
      <div><label className="label" htmlFor={`${prefix}-lunch`}>Lunch</label><Time24Input id={`${prefix}-lunch`} value={form.lunch_time} onChange={set('lunch_time')} error={errors.lunch_time} /></div>
      <div><label className="label" htmlFor={`${prefix}-out`}>Check-out</label><Time24Input id={`${prefix}-out`} value={form.logout_time} onChange={set('logout_time')} error={errors.logout_time} /></div>
    </div>
  )
}

const timeErrors = (form) => {
  const errs = {}
  for (const k of TIME_KEYS) { const m = timeProblem(form[k]); if (m) errs[k] = m }
  return errs
}

const LOG_FIELDS = ['employee_id', 'date', 'login_time', 'lunch_time', 'logout_time', 'active_minutes', 'idle_minutes']

function LogModal({ defaultDate, onClose }) {
  const qc = useQueryClient()
  const { user } = useAuth()

  const [start] = useState(() => ({
    employee_id: user?.role === 'admin' ? '' : String(user?.id),
    date: defaultDate,
    login_time: '',
    lunch_time: '',
    logout_time: '',
    active_minutes: '',
    idle_minutes: '',
  }))
  const [form, setForm] = useState(start)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(start)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEscape(close)
  const set = (key) => (v) => { setForm((f) => ({ ...f, [key]: v })); setErrors((er) => ({ ...er, [key]: undefined })) }

  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/attendance/log', data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['daily-punches'] }); toast.success('Logged!'); onClose() },
    onError: (e, data) => {
      // 37 A2: the day already has times: replace only when HR says so
      if (e.response?.data?.code === 'day_has_times' && window.confirm(errorText(e))) {
        mutation.mutate({ ...data, replace: true })
        return
      }
      const r = splitErrors(e, LOG_FIELDS, 'Could not log the attendance')
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })

  const check = () => {
    const errs = {
      ...checkForm(form, {
        employee_id: { required: true, requiredText: 'Choose the employee' },
        date: { required: true, label: 'Date', notFuture: true },
        active_minutes: { integer: true, minNum: 0, maxNum: 1440 },
        idle_minutes: { integer: true, minNum: 0, maxNum: 1440 },
      }),
      ...timeErrors(form),
    }
    const has = (k) => form[k] && !errs[k]
    if (has('login_time') && has('logout_time') && toMin(form.logout_time) <= toMin(form.login_time)) errs.logout_time = 'Check-out must be after check-in'
    if (has('lunch_time') && ((has('login_time') && toMin(form.lunch_time) <= toMin(form.login_time))
      || (has('logout_time') && toMin(form.lunch_time) >= toMin(form.logout_time)))) errs.lunch_time = 'Lunch must be between check-in and check-out'
    if (!errs.active_minutes && !errs.idle_minutes && !errs.logout_time) {
      const span = has('login_time') && has('logout_time') ? toMin(form.logout_time) - toMin(form.login_time) : 1440
      if ((parseInt(form.active_minutes) || 0) + (parseInt(form.idle_minutes) || 0) > span) {
        errs.active_minutes = `Active and idle minutes add up to more than the day (${span} min)`
      }
    }
    return errs
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    const errs = check()
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const at = (t) => (t ? `${form.date}T${normaliseTime(t)}` : null)
    mutation.mutate({
      employee_id: parseInt(form.employee_id),
      date: form.date,
      login_time: at(form.login_time),
      lunch_time: at(form.lunch_time),
      logout_time: at(form.logout_time),
      active_minutes: parseInt(form.active_minutes) || 0,
      idle_minutes: parseInt(form.idle_minutes) || 0,
    })
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm max-h-[90dvh] overflow-y-auto p-6" role="dialog" aria-modal="true" aria-labelledby="log-title">
        <div className="flex justify-between items-center mb-4">
          <h2 id="log-title" className="text-lg font-semibold">Log Attendance</h2>
          <button type="button" onClick={close} aria-label="Close"><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={handleSubmit} noValidate className="space-y-3 text-sm">
          {user?.role === 'admin' && (
            <div>
              <label className="label label-req" htmlFor="log-emp">Employee</label>
              <EmployeePick id="log-emp" value={form.employee_id} onChange={(e) => set('employee_id')(e.target.value)}
                placeholder="Select employee" optionLabel={(e) => e.name} {...invalidProps('log-emp', errors.employee_id)} />
              <FieldMsg id="log-emp" text={errors.employee_id} />
            </div>
          )}
          <div>
            <label className="label label-req" htmlFor="log-date">Date</label>
            <input id="log-date" type="date" value={form.date} max={todayISO()} onChange={(e) => set('date')(e.target.value)}
              className="input" {...invalidProps('log-date', errors.date)} />
            <FieldMsg id="log-date" text={errors.date} />
          </div>
          <TimeBoxes prefix="log" form={form} set={set} errors={errors} />
          <p className="text-xs text-slate-400 -mt-1">24-hour time, in the employee's office local time.</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="log-active">Active Min</label>
              <input id="log-active" type="number" min={0} max={1440} step={1} inputMode="numeric" value={form.active_minutes}
                onChange={(e) => set('active_minutes')(e.target.value)} className="input" {...invalidProps('log-active', errors.active_minutes)} />
              <FieldMsg id="log-active" text={errors.active_minutes} />
            </div>
            <div>
              <label className="label" htmlFor="log-idle">Idle Min</label>
              <input id="log-idle" type="number" min={0} max={1440} step={1} inputMode="numeric" value={form.idle_minutes}
                onChange={(e) => set('idle_minutes')(e.target.value)} className="input" {...invalidProps('log-idle', errors.idle_minutes)} />
              <FieldMsg id="log-idle" text={errors.idle_minutes} />
            </div>
          </div>
          <FormError text={error} testid="log-error" />
          <button type="submit" disabled={mutation.isPending}
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            {mutation.isPending ? 'Saving…' : 'Log Attendance'}
          </button>
        </form>
      </div>
    </div>
  )
}

/* HR correction of one employee-day. Opens with the current times; a blank
 * field clears that punch. The server re-derives late / half day / status. */
function EditDayModal({ row, date, onClose }) {
  const qc = useQueryClient()
  const statusLabel = useStatusLabel()
  const [start] = useState(() => ({
    login_time: row.check_in || '', lunch_time: row.lunch || '', logout_time: row.check_out || '',
  }))
  const [form, setForm] = useState(start)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(start)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEscape(close)
  const set = (key) => (v) => { setForm((f) => ({ ...f, [key]: v })); setErrors((er) => ({ ...er, [key]: undefined })) }

  const mutation = useMutation({
    mutationFn: (data) => api.put('/api/attendance/day', data).then((r) => r.data),
    onSuccess: (updated) => {
      qc.invalidateQueries({ queryKey: ['daily-punches'] })
      qc.invalidateQueries({ queryKey: ['monthly-report'] })
      toast.success(`Saved — status is now ${statusLabel(updated.status)}`)
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, TIME_KEYS, 'Could not save the times')
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    const errs = timeErrors(form)
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    mutation.mutate({
      employee_id: row.employee_id,
      date,
      login_time: normaliseTime(form.login_time) || null,
      lunch_time: normaliseTime(form.lunch_time) || null,
      logout_time: normaliseTime(form.logout_time) || null,
    })
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm max-h-[90dvh] overflow-y-auto p-6" role="dialog" aria-modal="true" aria-labelledby="edit-day-title">
        <div className="flex justify-between items-start gap-3 mb-4">
          <div className="min-w-0">
            <h2 id="edit-day-title" className="text-lg font-semibold">Edit Attendance</h2>
            <p className="text-sm text-slate-500 [overflow-wrap:anywhere]">{row.name} · {date} · {row.timezone}</p>
          </div>
          <button type="button" onClick={close} aria-label="Close"><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={handleSubmit} noValidate className="space-y-3 text-sm">
          <TimeBoxes prefix="edit" form={form} set={set} errors={errors} />
          <p className="text-xs text-slate-400 -mt-1">
            24-hour office time. Leave a box empty to remove that punch. Status (present, late, half day,
            absent) is recalculated on save and the change is recorded in the audit log.
          </p>
          <div className="flex items-center gap-2 text-xs text-slate-500">
            Current status: <StatusBadge status={row.status} />
          </div>
          <FormError text={error} testid="edit-day-error" />
          <button type="submit" disabled={mutation.isPending}
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            {mutation.isPending ? 'Saving…' : 'Save Changes'}
          </button>
        </form>
      </div>
    </div>
  )
}

// 45 D: HR marks a day without a punch (or a few days) as unpaid; the employee is told the reason
function UnpaidModal({ row, date, onClose }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({ start_date: date, end_date: date, half_day: '', reason: '' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = !!form.reason.trim()
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEscape(close)
  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (body) => api.post('/api/leaves/unpaid-absence', body).then((r) => r.data),
    onSuccess: (r) => {
      ['daily-punches', 'monthly-report', 'leaves'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
      toast.success(`Marked unpaid: ${r.days_requested} day(s). ${row.name} has been told.`)
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, ['start_date', 'end_date', 'half_day', 'reason'], 'Could not mark the absence')
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, { start_date: { required: true }, end_date: { required: true },
      reason: { required: true, requiredText: 'Write why (the employee sees it)', min: 3, max: 500 } })
    if (form.start_date && form.end_date && form.end_date < form.start_date) errs.end_date = 'The end is on or after the start'
    if (form.half_day && form.start_date !== form.end_date) errs.half_day = 'A half day is one day'
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate({ employee_id: row.employee_id, start_date: form.start_date, end_date: form.end_date,
      half_day: form.half_day || null, reason: form.reason.trim() })
  }
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm max-h-[90dvh] overflow-y-auto p-6" role="dialog" aria-modal="true" aria-labelledby="unpaid-title" data-testid="unpaid-modal">
        <div className="flex justify-between items-start gap-3 mb-4">
          <div className="min-w-0">
            <h2 id="unpaid-title" className="text-lg font-semibold">Mark Unpaid Absence</h2>
            <p className="text-sm text-slate-500 [overflow-wrap:anywhere]">{row.name}</p>
          </div>
          <button type="button" onClick={close} aria-label="Close"><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={submit} noValidate className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-2">
            <div><label className="label label-req" htmlFor="ua-start">From</label>
              <input id="ua-start" type="date" className="input" value={form.start_date} onChange={set('start_date')} {...invalidProps('ua-start', errors.start_date)} />
              {errors.start_date && <p id="ua-start-error" className="field-error" role="alert">{errors.start_date}</p>}</div>
            <div><label className="label label-req" htmlFor="ua-end">To</label>
              <input id="ua-end" type="date" className="input" value={form.end_date} min={form.start_date} onChange={set('end_date')} {...invalidProps('ua-end', errors.end_date)} />
              {errors.end_date && <p id="ua-end-error" className="field-error" role="alert">{errors.end_date}</p>}</div>
          </div>
          <div><label className="label" htmlFor="ua-half">Day</label>
            <select id="ua-half" className="input" value={form.half_day} onChange={set('half_day')} {...invalidProps('ua-half', errors.half_day)}>
              <option value="">Whole day</option><option value="first">First half</option><option value="second">Second half</option>
            </select>
            {errors.half_day && <p id="ua-half-error" className="field-error" role="alert">{errors.half_day}</p>}</div>
          <div><label className="label label-req" htmlFor="ua-reason">Reason</label>
            <textarea id="ua-reason" rows={2} maxLength={500} className="input" value={form.reason} onChange={set('reason')} data-testid="ua-reason"
              placeholder="e.g. Not at work and no leave applied" {...invalidProps('ua-reason', errors.reason)} />
            {errors.reason && <p id="ua-reason-error" className="field-error" role="alert">{errors.reason}</p>}</div>
          <p className="text-xs text-slate-500">Recorded as Unpaid Leave (LOP) and cut from salary. The employee gets a notification with the reason.</p>
          <FormError text={error} testid="unpaid-error" />
          <button type="submit" disabled={save.isPending} data-testid="ua-save"
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {save.isPending && <Loader2 size={15} className="animate-spin" />}{save.isPending ? 'Saving…' : 'Mark Unpaid'}
          </button>
        </form>
      </div>
    </div>
  )
}

const hm = (mins) => `${Math.floor(mins / 60)}h ${String(mins % 60).padStart(2, '0')}m`
const SOURCE = { selfie: 'selfie', camera: 'CCTV', manual: 'manual', agent: 'desktop', kiosk: 'kiosk', biometric: 'biometric', web: 'button' }

// The face picture kept with a CCTV punch (Phase 7 A), fetched with the session's token
function PunchPhoto({ id, caption }) {
  const [open, setOpen] = useState(false)
  const [asked, setAsked] = useState(false)          // fetched on the first open, kept after
  const [pos, setPos] = useState(null)
  const btn = useRef(null)
  const pop = useRef(null)
  const src = useBlobUrl(`/api/attendance/punches/${id}/photo`, asked)
  useEffect(() => {
    if (!open) return undefined
    // on <body>, beside the button: a table's scroll box would cut it off; above it when there is no room below
    const place = () => {
      const r = btn.current?.getBoundingClientRect()
      if (!r) return
      const h = 190
      const top = r.bottom + 4 + h > window.innerHeight && r.top - 4 - h > 0 ? r.top - 4 - h : r.bottom + 4
      setPos({ top, left: Math.min(r.left, window.innerWidth - 136) })
    }
    place()
    const away = (e) => { if (!pop.current?.contains(e.target) && !btn.current?.contains(e.target)) setOpen(false) }
    const esc = (e) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => {
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  return (
    <span className="relative">
      <button ref={btn} type="button" className="text-slate-400 hover:text-brand-600" title="Face picture" aria-label="Face picture" aria-expanded={open}
        onClick={() => { setOpen(!open); setAsked(true) }}><Camera size={13} /></button>
      {open && pos && createPortal(
        <span ref={pop} className="fixed z-50 block w-max rounded-lg border border-slate-200 bg-white p-1 shadow-pop" style={{ top: pos.top, left: pos.left }} data-testid="punch-photo">
          {src ? <img src={src} alt="Face at the punch" className="block h-36 w-28 max-w-none object-cover rounded" /> : <span className="block p-2 text-slate-500 w-28">{src === '' ? 'Deleted after the retention period' : 'Loading…'}</span>}
          {caption && <span className="block w-28 px-0.5 pt-1 text-[11px] leading-tight text-slate-600 [overflow-wrap:anywhere]">{caption}</span>}
        </span>, document.body)}
    </span>
  )
}

/* Every punch of one employee-day: time, what it was, where it was made. */
function PunchTimeline({ punches }) {
  return (
    <ol className="flex flex-wrap gap-2" data-testid="row-punches">
      {punches.map((p) => (
        <li key={p.id} className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs ${
          p.flagged ? 'border-red-200 bg-red-50' : 'border-slate-200 bg-white'}`} title={p.flag_reason || undefined}>
          <span className="font-semibold tabular-nums text-slate-900">{p.time}</span>
          <span className="text-slate-700">{p.label}</span>
          <span className="text-slate-400">{SOURCE[p.source] || p.source}{p.device ? ` · ${p.device}` : ''}</span>
          {p.has_photo && <PunchPhoto id={p.id} caption={[p.time, p.device].filter(Boolean).join(' · ')} />}
          {p.offline && <span className="px-1.5 rounded bg-slate-100 text-slate-600" title="Taken without a connection, sent later">offline</span>}
          {p.distance_m != null && (
            <span className={p.inside_geofence ? 'text-green-700' : 'text-red-700'}>
              {p.inside_geofence ? 'at site' : 'outside'} · {fmtDistance(p.distance_m)}
            </span>
          )}
          {p.flagged && <span className="font-medium text-red-700">Flagged</span>}
          {p.lat != null && (
            <a href={osmLink(p.lat, p.lng)} target="_blank" rel="noreferrer" title="Show on map"
              className="text-slate-400 hover:text-brand-600"><MapPin size={13} /></a>
          )}
        </li>
      ))}
    </ol>
  )
}

/* Ask your manager (or HR) to change one of your days. */
function CorrectionModal({ row, date, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({
    login_time: row.check_in || '', lunch_time: row.lunch || '', logout_time: row.check_out || '', reason: '',
  }))
  const [form, setForm] = useState(start)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(start)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEscape(close)
  const set = (key) => (v) => { setForm((f) => ({ ...f, [key]: v })); setErrors((er) => ({ ...er, [key]: undefined })) }
  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/attendance/corrections', data).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['corrections'] })
      toast.success('Correction requested. Your manager has been told.')
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, [...TIME_KEYS, 'reason'], 'Could not send the request')
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {
      ...timeErrors(form),
      ...checkForm(form, { reason: { required: true, requiredText: 'Say briefly why the times are wrong', min: 5, max: 1000 } }),
    }
    if (!TIME_KEYS.some((k) => (form[k] || '').trim())) errs.login_time = 'Enter at least one time to correct'
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    mutation.mutate({
      date,
      login_time: normaliseTime(form.login_time) || null,
      lunch_time: normaliseTime(form.lunch_time) || null,
      logout_time: normaliseTime(form.logout_time) || null,
      reason: form.reason,
    })
  }
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm max-h-[90dvh] overflow-y-auto p-6" role="dialog" aria-modal="true" aria-labelledby="corr-title">
        <div className="flex justify-between items-start gap-3 mb-4">
          <div className="min-w-0">
            <h2 id="corr-title" className="text-lg font-semibold">Request a Correction</h2>
            <p className="text-sm text-slate-500">
              {date} · recorded {row.check_in || '—'} / {row.lunch || '—'} / {row.check_out || '—'}
            </p>
          </div>
          <button type="button" onClick={close} aria-label="Close"><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={submit} noValidate className="space-y-3 text-sm">
          <TimeBoxes prefix="corr" form={form} set={set} errors={errors} />
          <div>
            <label className="label label-req" htmlFor="corr-reason">Why are the times wrong?</label>
            <textarea id="corr-reason" minLength={5} maxLength={1000} rows={3} value={form.reason}
              onChange={(e) => set('reason')(e.target.value)} className="input"
              placeholder="e.g. The face camera was down when I left" {...invalidProps('corr-reason', errors.reason)} />
            <FieldMsg id="corr-reason" text={errors.reason} />
          </div>
          <p className="text-xs text-slate-400 -mt-1">
            24-hour office time; a box left empty keeps the day's own time. Your manager decides (HR if you have none).
          </p>
          <FormError text={error} testid="corr-error" />
          <button type="submit" disabled={mutation.isPending}
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />} {mutation.isPending ? 'Sending…' : 'Send Request'}
          </button>
        </form>
      </div>
    </div>
  )
}

const CORR_TONE = {
  pending: 'bg-amber-50 text-amber-700 ring-amber-600/20', approved: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  rejected: 'bg-red-50 text-red-700 ring-red-600/15', cancelled: 'bg-slate-100 text-slate-600',
}

/* Your own correction requests and what became of them. */
// Phase 7 A: cameras / machines that were offline that day (a missing punch may be the device's)
// QA3: a phone shows each day as a card (the table needs a side scroll to reach the status and buttons)
function usePhone(query = '(max-width: 639px)') {
  const get = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(query).matches : false)
  const [phone, setPhone] = useState(get)
  useEffect(() => {
    if (!window.matchMedia) return undefined
    const m = window.matchMedia(query)
    const on = () => setPhone(m.matches)
    m.addEventListener?.('change', on)
    return () => m.removeEventListener?.('change', on)
  }, [query])
  return phone
}

function DeviceOutages({ date }) {
  const { data = [] } = useQuery({ queryKey: ['outages', date], queryFn: () => api.get(`/api/devices/outages?day=${date}`).then((r) => r.data) })
  if (!data.length) return null
  const hm = (iso) => (iso ? new Date(`${iso}Z`).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false }) : 'now')
  return (
    <div className="rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-sm text-orange-800 space-y-0.5" data-testid="device-outages">
      {data.map((o) => (
        <p key={o.id} className="flex items-start gap-1.5"><CameraOff size={14} className="shrink-0 mt-0.5" />
          <span>{o.kind === 'camera' ? 'Camera' : 'Biometric machine'} <strong>{o.name}</strong> was offline {hm(o.started_at)}–{hm(o.ended_at)}: punches at its gate in that time may be missing.</span></p>
      ))}
    </div>
  )
}

function MyCorrections() {
  const qc = useQueryClient()
  const { data = [] } = useQuery({
    queryKey: ['corrections', 'mine'],
    queryFn: () => api.get('/api/attendance/corrections?scope=mine&limit=20').then((r) => r.data),
  })
  const cancel = useMutation({
    mutationFn: (id) => api.post(`/api/attendance/corrections/${id}/cancel`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['corrections'] }); toast.success('Request cancelled') },
    onError: (e) => toast.error(errorText(e, 'Could not cancel the request')),
  })
  if (!data.length) return null
  const times = (c) => [c.login_time, c.lunch_time, c.logout_time].map((x) => x || '—').join(' / ')
  return (
    <div className="card p-5" data-testid="my-corrections">
      <h2 className="text-sm font-semibold text-slate-900 mb-2">My Correction Requests</h2>
      <ul className="divide-y divide-slate-100">
        {data.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-2 py-2.5 text-sm">
            <span className="w-28 font-medium text-slate-900">{c.date}</span>
            <span className="tabular-nums text-slate-700">{times(c)}</span>
            <span className={`chip ${CORR_TONE[c.status] || 'bg-slate-100 text-slate-600'}`}>{c.status}</span>
            {c.decision_note && <span className="text-xs text-slate-500">“{c.decision_note}”</span>}
            <span className="flex-1" />
            {c.status === 'pending' && (
              <button onClick={() => cancel.mutate(c.id)} className="min-h-10 sm:min-h-0 rounded-lg px-2 py-1 text-xs font-medium text-slate-500 hover:bg-red-50 hover:text-red-700">Cancel</button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

const todayStr = () => new Date().toLocaleDateString('en-CA')  // YYYY-MM-DD in local time
const BIG_COMPANY = 500             // 34 S: above this many people HR starts on one site, 100 rows a page
const SITE_KEY = 'attendance-site'  // the site last chosen
const shiftDay = (d, days) => {
  const dt = new Date(`${d}T00:00:00`)
  dt.setDate(dt.getDate() + days)
  return dt.toLocaleDateString('en-CA')
}

export default function Attendance() {
  const { user } = useAuth()
  const statusLabel = useStatusLabel()
  const [showModal, setShowModal] = useState(false)
  const [showLocations, setShowLocations] = useState(false)
  const [showHolidays, setShowHolidays] = useState(() => new URLSearchParams(window.location.search).has('holidays'))   // 42: HR's link
  const [showKiosks, setShowKiosks] = useState(false)
  const [editing, setEditing] = useState(null)   // a daily-punches row
  const [unpaidFor, setUnpaidFor] = useState(null)   // 45 D: a row to mark unpaid
  const [open, setOpen] = useState({})            // employee_id -> punches expanded
  const [correcting, setCorrecting] = useState(null)  // your own daily-punches row
  const phone = usePhone()
  const isAdmin = user?.role === 'admin'
  // /attendance?date=YYYY-MM-DD&correct=1 (from a punch the phone couldn't send)
  // opens that day with your correction request ready.
  const [params, setParams] = useSearchParams()
  const askedDate = /^\d{4}-\d{2}-\d{2}$/.test(params.get('date') || '') && params.get('date') <= todayStr()
    ? params.get('date') : null
  const [date, setDate] = useState(askedDate || todayStr())
  const [empId, setEmpId] = useState(user?.role === 'admin' ? '' : String(user?.id || ''))

  // 34 S: HR sees one site at a time in a big company (their own, then the last one chosen), a page at a time
  const sitesQ = useQuery({ queryKey: ['locations'], enabled: isAdmin, staleTime: 300_000, retry: false,
    queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const sites = (sitesQ.data || []).filter((s) => s.is_active)
  const big = sites.reduce((n, s) => n + (s.employee_count || 0), 0) > BIG_COMPANY
  const me = usePeopleByIds(isAdmin ? [user?.id] : [])
  const [siteChoice, setSiteChoice] = useState(() => { try { return localStorage.getItem(SITE_KEY) } catch { return null } })
  const ownSite = me.data?.[0] ? String(me.data[0].location_id || sites.find((s) => s.is_default)?.id || '') : ''
  const site = siteChoice != null && (siteChoice === '' || sites.some((s) => String(s.id) === siteChoice)) ? siteChoice
    : big && sites.length > 1 ? (sites.some((s) => String(s.id) === ownSite) ? ownSite : String(sites[0].id)) : ''
  const chooseSite = (v) => { setSiteChoice(v); setPage(1); try { localStorage.setItem(SITE_KEY, v) } catch { /* private mode */ } }
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const q = useDebounced(search.trim())
  const [statusFilter, setStatusFilter] = useState('')
  const size = big ? 100 : 500
  const waitForSites = isAdmin && (sitesQ.isLoading || (me.isLoading && siteChoice == null))
  useEffect(() => { setPage(1) }, [date, q, statusFilter])

  const { data, isLoading } = useQuery({
    queryKey: ['daily-punches', date, isAdmin ? { site, page, size, q, statusFilter } : null],
    queryFn: () => api.get('/api/attendance/daily-punches', { params: { date, ...(isAdmin ? {
      page, size, location_id: site || undefined, q: q || undefined, status: statusFilter || undefined } : {}) } })
      .then((r) => r.data),
    enabled: !waitForSites,
    placeholderData: keepPreviousData,
  })


  const [ry, rm] = date.split('-')
  const { data: report, isError: reportFailed, error: reportError, refetch: reportRetry, isFetching: reportFetching } = useQuery({
    queryKey: ['monthly-report', empId, ry, rm],
    queryFn: () => api.get(`/api/attendance/monthly-report/${empId}?month=${parseInt(rm)}&year=${ry}`).then((r) => r.data),
    enabled: !!empId,
  })
  const monthLabel = new Date(`${date}T00:00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })

  const punches = data?.punches || []
  useEffect(() => {
    if (params.get('correct') !== '1' || !data) return
    const mine = punches.find((p) => p.employee_id === user?.id)
    if (mine && !mine.locked) setCorrecting(mine)
    setParams({}, { replace: true })
  }, [data]) // eslint-disable-line react-hooks/exhaustive-deps
  const countOf = (statuses) => punches.filter((p) => statuses.includes(p.status)).length
  const c = data?.counts            // HR: worked out on the server for the whole site / filter
  const present = c ? c.present : countOf(PRESENT)
  const lateCount = c ? c.late : punches.filter((p) => PRESENT.includes(p.status) && p.is_late).length
  const onLeave = c ? c.on_leave : punches.filter((p) => isLeave(p.status)).length
  const absent = c ? c.absent : countOf(['absent'])
  const notIn = c ? c.not_checked_in : countOf(['not_checked_in'])
  const total = data?.total ?? punches.length
  const pages = Math.max(1, Math.ceil(total / size))
  const isToday = date === todayStr()
  const showHijri = useHijri()

  const prettyDate = new Date(`${date}T00:00:00`).toLocaleDateString(undefined, {
    weekday: 'short', day: 'numeric', month: 'short', year: 'numeric',
  })

  // one row's parts, for the table and for the phone cards
  const punchToggle = (p) => (
    <>
      {p.punches?.length ? (
        <button onClick={() => setOpen((o) => ({ ...o, [p.employee_id]: !o[p.employee_id] }))}
          data-testid={`punches-${p.employee_id}`} aria-expanded={!!open[p.employee_id]}
          className="flex items-center gap-1 min-h-10 sm:min-h-0 text-sm font-medium text-brand-700 hover:text-brand-800 whitespace-nowrap">
          {p.punches.length} {p.punches.length === 1 ? 'punch' : 'punches'}
          <ChevronDown size={14} className={`transition-transform ${open[p.employee_id] ? 'rotate-180' : ''}`} />
        </button>
      ) : <span className="text-slate-400">—</span>}
      {p.worked_minutes != null && <div className="text-xs text-slate-500 mt-0.5 whitespace-nowrap tabular-nums">worked {hm(p.worked_minutes)}</div>}
    </>
  )
  const dayStatus = (p) => (
    <>
      <StatusBadge status={p.status} />
      {p.half_leave && (
        <span className="chip ms-1 bg-cyan-50 text-cyan-700 ring-cyan-600/20"
          data-testid={`half-leave-${p.employee_id}`} title={`${statusLabel(p.leave)}, ${p.half_leave} half`}>
          ½ leave ({p.half_leave} half)
        </span>
      )}
      {p.leave_parts?.length > 0 && (
        <span className="chip ms-1 bg-cyan-50 text-cyan-700 ring-cyan-600/20"
          data-testid={`leave-parts-${p.employee_id}`}>
          {p.leave_parts.map((x) => `½ ${statusLabel(x)}`).join(' + ')}
        </span>
      )}
      {p.flagged && (
        <span className="chip ms-1 bg-red-50 text-red-700 ring-red-600/15"
          data-testid={`flagged-${p.employee_id}`} title={p.punches.filter((x) => x.flagged).map((x) => `${x.time} ${x.flag_reason}`).join(' · ')}>
          Flagged
        </span>
      )}
      {p.via === 'office_network' && (
        <span className="chip ms-1 bg-emerald-50 text-emerald-700 ring-emerald-600/15"
          data-testid={`office-network-${p.employee_id}`}>Office Network</span>
      )}
      {p.note && <div className="text-xs text-slate-500 mt-0.5" data-testid={`day-note-${p.employee_id}`}>{p.note}</div>}
      {p.holiday && p.status === 'holiday' && <div className="text-xs text-slate-400 mt-0.5">{p.holiday}</div>}
      {p.leave_conflict && (
        <div className="flex items-center gap-1 text-xs text-amber-700 mt-0.5" title="Checked in on a day of approved leave — cancel the leave to restore the balance">
          <AlertTriangle size={12} /> On approved {statusLabel(p.leave).toLowerCase()}
        </div>
      )}
    </>
  )
  const dayActions = (p, labelled) => {
    if (p.locked) {
      return (
        <span className="inline-flex items-center gap-1 p-1.5 text-slate-400 text-xs" title="This month is signed off. HR can reopen it."
          data-testid={`locked-${p.employee_id}`}><Lock size={15} />{labelled && 'Signed Off'}</span>
      )
    }
    if (p.status === 'upcoming') return null
    const cls = labelled ? 'btn-secondary min-h-11 px-3 text-sm' : 'p-1.5 rounded-md text-slate-400 hover:bg-slate-100'
    return (
      <>
        {p.employee_id === user?.id && (
          <button onClick={() => setCorrecting(p)} title="Request a correction" aria-label={labelled ? undefined : 'Request a correction'}
            className={`${cls} ${labelled ? '' : 'hover:text-brand-700 hover:bg-brand-50'}`}>
            <FilePen size={15} />{labelled && ' Request a Correction'}
          </button>
        )}
        {isAdmin && (
          <button onClick={() => setEditing(p)} title="Edit times" aria-label={labelled ? undefined : 'Edit times'}
            className={`${cls} ${labelled ? '' : 'hover:text-slate-700'}`}>
            <Pencil size={15} />{labelled && ' Edit Times'}
          </button>
        )}
        {isAdmin && ['absent', 'no_punch', 'needs_check'].includes(p.status) && (
          <button onClick={() => setUnpaidFor(p)} title="Mark unpaid absence" aria-label={labelled ? undefined : 'Mark unpaid absence'}
            data-testid={`unpaid-${p.employee_id}`} className={`${cls} ${labelled ? '' : 'hover:text-rose-700 hover:bg-rose-50'}`}>
            <Ban size={15} />{labelled && ' Mark Unpaid'}
          </button>
        )}
      </>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
        <div className="min-w-0">
          <h1 className="page-title">Attendance</h1>
          <p className="page-subtitle">Daily punches: check-in, lunch, check-out and every punch with its location (24-hour, each office's local time)</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin && (
            <>
              <button onClick={() => setShowHolidays(true)} className="btn-secondary min-h-11 sm:min-h-0">
                <PartyPopper size={16} /> Holidays
              </button>
              <button onClick={() => setShowLocations(true)} className="btn-secondary min-h-11 sm:min-h-0">
                <MapPin size={16} /> Locations
              </button>
              <button onClick={() => setShowKiosks(true)} className="btn-secondary min-h-11 sm:min-h-0">
                <Tablet size={16} /> Kiosks
              </button>
            </>
          )}
          <Link to="/camera-log" data-testid="camera-log-link" className="btn-secondary min-h-11 sm:min-h-0">
            <ScanFace size={16} /> Camera Log
          </Link>
          <Link to="/punch"
            className="btn border border-brand-600 bg-white text-brand-700 shadow-sm hover:bg-brand-50 focus-visible:ring-brand-500/30 min-h-11 sm:min-h-0">
            <Fingerprint size={16} /> Punch
          </Link>
          {isAdmin && (   // staff punch, or ask for a correction (the server takes only today from them)
            <button onClick={() => setShowModal(true)} className="btn-primary min-h-11 sm:min-h-0">
              <Plus size={16} /> Log Attendance
            </button>
          )}
        </div>
      </div>

      {/* Date navigator + quick stats */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button onClick={() => setDate(shiftDay(date, -1))}
            className="grid h-10 w-10 place-items-center rounded-[10px] border border-slate-300 bg-white text-slate-600 shadow-sm hover:bg-slate-50" title="Previous day">
            <ChevronLeft size={16} />
          </button>
          <div className="flex h-10 items-center gap-2 rounded-[10px] border border-slate-300 bg-white px-3 shadow-sm focus-within:border-brand-500 focus-within:ring-4 focus-within:ring-brand-500/15">
            <CalendarDays size={15} className="text-slate-400" />
            <input type="date" value={date} max={todayStr()} onChange={(e) => setDate(e.target.value)}
              className="bg-transparent text-sm text-slate-900 focus:outline-none" aria-label="Day" />
          </div>
          <button onClick={() => setDate(shiftDay(date, 1))} disabled={isToday}
            className="grid h-10 w-10 place-items-center rounded-[10px] border border-slate-300 bg-white text-slate-600 shadow-sm hover:bg-slate-50 disabled:opacity-40 disabled:hover:bg-white" title="Next day">
            <ChevronRight size={16} />
          </button>
          {!isToday && (
            <button onClick={() => setDate(todayStr())}
              className="h-10 rounded-[10px] px-3 text-sm font-medium text-brand-700 hover:bg-brand-50">Today</button>
          )}
        </div>
        <div className="text-sm text-slate-500 min-w-0 tabular-nums">
          <span className="font-medium text-slate-900">{prettyDate}{showHijri && <span className="ms-2 text-xs font-normal text-slate-500" data-testid="hijri-date">{hijri(date)}</span>}</span>
          <span className="mx-2">·</span>
          <span className="text-emerald-700 font-medium">{present} present</span>
          <span className="mx-2">·</span>
          <span className="text-amber-700 font-medium">{lateCount} late</span>
          <span className="mx-2">·</span>
          <span className="text-teal-700 font-medium">{onLeave} on leave</span>
          <span className="mx-2">·</span>
          <span className="text-red-700 font-medium">{absent} absent</span>
          {notIn > 0 && (<><span className="mx-2">·</span><span className="font-medium text-slate-700">{notIn} not checked in</span></>)}
        </div>
      </div>

      {/* Monthly summary */}
      <div className="card p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <h2 className="text-sm font-semibold text-slate-900">Monthly Summary — {monthLabel}</h2>
          {user?.role === 'admin' && (
            <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
              <EmployeePick value={empId} onChange={(e) => setEmpId(e.target.value)} aria-label="Employee for the monthly summary"
                className="input w-full sm:w-56 min-h-11 sm:min-h-0"
                searchClassName="input w-full sm:w-64 min-h-11 sm:min-h-0"
                placeholder="Select employee…" optionLabel={(e) => e.name} />
            </div>
          )}
        </div>
        {!empId ? (
          <p className="text-sm text-slate-500">Select an employee to see their monthly summary.</p>
        ) : reportFailed ? (
          <LoadError compact error={reportError} onRetry={reportRetry} retrying={reportFetching}
            fallback="Could not load the monthly summary" testId="monthly-report-error" />
        ) : !report ? (
          <LoadingSpinner size="sm" />
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-3">
              <StatCard label="Present Days" value={report.present_days} tone="green" />
              <StatCard label="Absent" value={report.absent_days} tone="red" />
              <StatCard label="Late" value={report.late_count} tone="amber" />
              <StatCard label="Half Days" value={report.half_days} tone="orange" />
              <StatCard label="Overtime" value={`${report.overtime_hours}h`} tone="indigo" />
              <StatCard label="Attendance" value={`${report.attendance_percentage}%`} tone="green" />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-3" data-testid="monthly-leave-cards">
              {/* every type with days this month (HR's own too), then unpaid */}
              {Object.entries(report.leave_by_type || {}).filter(([, n]) => n > 0).map(([code, n]) => (
                <StatCard key={code} label={statusLabel(`${code}_leave`)} value={n} tone="teal" />
              ))}
              <StatCard label="Leave Days" value={report.leave_days ?? 0} tone="teal" />
              <StatCard label="Unpaid Leave" value={report.unpaid_leave_days ?? 0} tone="red" />
              <StatCard label="Holidays" value={report.holiday_count} tone="purple" />
              {/* the percentage counts the working days gone by (leave booked ahead isn't one yet) */}
              <StatCard label="Working Days" tone="gray"
                value={report.elapsed_days != null && report.elapsed_days < report.working_days ? `${report.elapsed_days} of ${report.working_days}` : report.working_days} />
            </div>
          </div>
        )}
      </div>

      <DeviceOutages date={date} />
      <MyCorrections />
      <MyOvertime />

      {isAdmin && (
        <div className="flex flex-wrap items-center gap-2" data-testid="day-filters">
          {sites.length > 1 && (
            <>
              <label className="text-sm text-slate-500 flex items-center gap-1" htmlFor="att-site"><MapPin size={14} aria-hidden="true" /> Site</label>
              <select id="att-site" data-testid="att-site" value={site} onChange={(e) => chooseSite(e.target.value)} className="input w-auto max-w-full min-h-11 sm:min-h-0">
                <option value="">All sites</option>
                {sites.map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
              </select>
            </>
          )}
          <label className="sr-only" htmlFor="att-status">Status</label>
          <select id="att-status" data-testid="att-status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input w-auto min-h-11 sm:min-h-0">
            <option value="">Everyone</option>
            <option value="present">Present</option>
            <option value="late">Late</option>
            <option value="on_leave">On leave</option>
            <option value="absent">Absent</option>
            <option value="not_checked_in">Not checked in</option>
          </select>
          <input type="search" aria-label="Search people on this day" placeholder="Search by name, email or code" value={search}
            onChange={(e) => setSearch(e.target.value)} className="input w-auto flex-1 min-w-[12rem] min-h-11 sm:min-h-0" data-testid="att-search" />
        </div>
      )}

      {isLoading || waitForSites ? <LoadingSpinner /> : (
        <div className={phone ? '' : 'card overflow-x-auto'}>
          {phone ? (
            <ul className="space-y-3" data-testid="att-cards">
              {punches.map((p) => (
                <li key={p.employee_id} className="card p-4" data-testid={`att-card-${p.employee_id}`}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-medium text-slate-900 truncate">{p.name || `Employee #${p.employee_id}`}</div>
                      <div className="text-xs text-slate-500 truncate">
                        {[p.location, p.shift && `${p.shift}${p.shift_hours ? ` ${p.shift_hours}` : ''}`].filter(Boolean).join(' · ') || p.email}
                      </div>
                    </div>
                    <div className="shrink-0 text-right">{dayStatus(p)}</div>
                  </div>
                  <dl className="grid grid-cols-3 gap-2 mt-3 rounded-[10px] bg-slate-50 px-3 py-2 text-sm">
                    {[['Check-in', p.check_in], ['Lunch', p.lunch], ['Check-out', p.check_out]].map(([k, v]) => (
                      <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className={`tabular-nums ${v ? 'font-medium text-slate-900' : 'text-slate-400'}`}>{v || '—'}</dd></div>
                    ))}
                  </dl>
                  <div className="flex flex-wrap items-center justify-between gap-2 mt-3">
                    <div>{punchToggle(p)}</div>
                    <div className="flex flex-wrap gap-2">{dayActions(p, true)}</div>
                  </div>
                  {open[p.employee_id] && p.punches?.length > 0 && <div className="mt-3"><PunchTimeline punches={p.punches} /></div>}
                </li>
              ))}
              {punches.length === 0 && (
                <li className="card">
                  <EmptyState icon={Clock} title="No Attendance for This Day"
                    text={q || statusFilter ? 'Nobody matches the search or filter. Clear it to see everyone.' : 'Punches, camera sightings and logged days show here.'} />
                </li>
              )}
            </ul>
          ) : (
          <table className="w-full min-w-full text-sm">
            <thead className="table-head">
              <tr>
                {['Employee', 'Location', 'Shift', 'Check-in', 'Lunch', 'Check-out', 'Punches', 'Status', ''].map((h) => (
                  <th key={h} className="px-4 py-3 text-start font-medium whitespace-nowrap">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {punches.map((p) => (
                <Fragment key={p.employee_id}>
                <tr className="hover:bg-slate-50 transition-colors">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900 max-w-[14rem] truncate" title={p.name || undefined}>{p.name || `Employee #${p.employee_id}`}</div>
                    <div className="text-xs text-slate-500 max-w-[14rem] truncate" title={p.email || undefined}>{p.email || `ID: ${p.employee_id}`}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className={`min-w-[6rem] break-words ${p.location ? 'text-slate-700' : 'text-slate-400'}`}>{p.location || '—'}</div>
                    <div className="text-xs text-slate-500">{p.timezone}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className={`min-w-[6rem] break-words ${p.shift ? 'text-slate-700' : 'text-slate-400'}`}>{p.shift || '—'}</div>
                    <div className="text-xs text-slate-500 tabular-nums whitespace-nowrap">{p.shift_hours}</div>
                  </td>
                  {[p.check_in, p.lunch, p.check_out].map((v, i) => (
                    <td key={i} className={`px-4 py-3 tabular-nums whitespace-nowrap ${v ? 'text-slate-900' : 'text-slate-400'}`}>{v || '—'}</td>
                  ))}
                  <td className="px-4 py-3">{punchToggle(p)}</td>
                  <td className="px-4 py-3">{dayStatus(p)}</td>
                  <td className="px-4 py-3 text-end whitespace-nowrap">{dayActions(p, false)}</td>
                </tr>
                {open[p.employee_id] && p.punches?.length > 0 && (
                  <tr className="bg-slate-50">
                    <td colSpan={9} className="px-4 py-3"><PunchTimeline punches={p.punches} /></td>
                  </tr>
                )}
                </Fragment>
              ))}
              {punches.length === 0 && (
                <tr><td colSpan={9}>
                  <EmptyState icon={Clock} title="No Attendance for This Day"
                    text={q || statusFilter ? 'Nobody matches the search or filter. Clear it to see everyone.' : 'Punches, camera sightings and logged days show here.'} />
                </td></tr>
              )}
            </tbody>
          </table>
          )}
          {isAdmin && total > size && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-t border-slate-100 text-sm text-slate-600" data-testid="att-pages">
              <span className="tabular-nums">{(page - 1) * size + 1}–{Math.min(page * size, total)} of {total.toLocaleString()}</span>
              <span className="flex gap-2">
                <button type="button" className="btn-secondary px-3 py-1.5 min-h-11 sm:min-h-0" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                <button type="button" className="btn-secondary px-3 py-1.5 min-h-11 sm:min-h-0" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
              </span>
            </div>
          )}
        </div>
      )}

      {showModal && <LogModal defaultDate={date} onClose={() => setShowModal(false)} />}
      {showLocations && <LocationsModal onClose={() => setShowLocations(false)} />}
      {showHolidays && isAdmin && <HolidaysModal onClose={() => setShowHolidays(false)} />}
      {showKiosks && <KiosksModal onClose={() => setShowKiosks(false)} />}
      {editing && <EditDayModal row={editing} date={date} onClose={() => setEditing(null)} />}
      {unpaidFor && <UnpaidModal row={unpaidFor} date={date} onClose={() => setUnpaidFor(null)} />}
      {correcting && <CorrectionModal row={correcting} date={date} onClose={() => setCorrecting(null)} />}
    </div>
  )
}
