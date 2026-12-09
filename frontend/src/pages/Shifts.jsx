import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CalendarRange, ChevronLeft, ChevronRight, Clock4, Loader2, Moon, Pencil, Plus, Star, Trash2, Users, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import LoadError from '../components/LoadError'
import { FormError, splitErrors } from '../components/expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../services/validate'

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']   // date.weekday(): Mon = 0
// One colour per shift (by id), so the roster reads at a glance.
const PALETTE = [
  'bg-sky-50 text-sky-800 border-sky-200',
  'bg-violet-50 text-violet-800 border-violet-200',
  'bg-emerald-50 text-emerald-800 border-emerald-200',
  'bg-amber-50 text-amber-800 border-amber-200',
  'bg-rose-50 text-rose-800 border-rose-200',
  'bg-teal-50 text-teal-800 border-teal-200',
  'bg-indigo-50 text-indigo-800 border-indigo-200',
]
const colourFor = (id) => PALETTE[(id ?? 0) % PALETTE.length]

const iso = (d) => {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000)
  return z.toISOString().slice(0, 10)
}
const parseIso = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
const addDays = (s, n) => { const d = parseIso(s); d.setDate(d.getDate() + n); return iso(d) }
const mondayOf = (s) => { const d = parseIso(s); const wd = (d.getDay() + 6) % 7; d.setDate(d.getDate() - wd); return iso(d) }
const fmtDay = (s) => parseIso(s).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
const minutes = (m) => (m % 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m / 60}h`)
// Shown on hover, on keyboard focus, and always on touch screens (no hover there)
const REVEAL = 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100'

const EMPTY = {
  name: '', start_time: '09:00', end_time: '18:00', grace_minutes: 15,
  lunch_start: '13:00', lunch_end: '14:00', checkout_from: '17:00',
  half_day_minutes: 240, overtime_after_minutes: 540,
  overtime_multiplier: 1.5, holiday_ot_multiplier: 2, auto_break_minutes: 0, ot_min_minutes: 0, ot_round_minutes: 0,
  weekly_offs: [6],
}

/* ──────────────────────────────────────────────────────── shift form */

const NUM_KEYS = ['grace_minutes', 'half_day_minutes', 'overtime_after_minutes', 'overtime_multiplier', 'holiday_ot_multiplier',
  'auto_break_minutes', 'ot_min_minutes', 'ot_round_minutes']
const TIME_KEYS = ['start_time', 'end_time', 'lunch_start', 'lunch_end', 'checkout_from']
const SHIFT_RULES = {
  name: { required: true, label: 'Shift name', max: 100 },
  start_time: { required: true, label: 'Start' },
  end_time: { required: true, label: 'End' },
  lunch_start: { required: true, label: 'Lunch from' },
  lunch_end: { required: true, label: 'Lunch until' },
  checkout_from: { required: true, label: 'Check-out from' },
  grace_minutes: { required: true, label: 'Grace', integer: true, minNum: 0, maxNum: 240 },
  half_day_minutes: { required: true, label: 'Half day', integer: true, minNum: 0, maxNum: 1440 },
  overtime_after_minutes: { required: true, label: 'Overtime after', integer: true, minNum: 0, maxNum: 1440 },
  overtime_multiplier: { required: true, label: 'Overtime pay', minNum: 1, maxNum: 5 },
  holiday_ot_multiplier: { required: true, label: 'Holiday overtime', minNum: 1, maxNum: 5 },
  auto_break_minutes: { required: true, label: 'Unpaid break', integer: true, minNum: 0, maxNum: 240 },
  ot_min_minutes: { required: true, label: 'Overtime counts from', integer: true, minNum: 0, maxNum: 240 },
  ot_round_minutes: { required: true, label: 'Overtime rounding', integer: true, minNum: 0, maxNum: 120 },
}
const hmToMin = (v) => { const [h, m] = String(v).split(':').map(Number); return h * 60 + m }

// The server's window checks (routers/shifts.py _check_windows): a night shift's times before its start are the next day
function windowErrors(f) {
  const errs = {}
  if (TIME_KEYS.some((k) => !f[k])) return errs
  const s = hmToMin(f.start_time)
  const e0 = hmToMin(f.end_time)
  if (s === e0) { errs.end_time = "Start and end can't be the same time"; return errs }
  const night = e0 < s
  const at = (v) => { const m = hmToMin(v); return night && m < s ? m + 1440 : m }
  const end = night ? e0 + 1440 : e0
  const ls = at(f.lunch_start); const le = at(f.lunch_end); const co = at(f.checkout_from)
  if (!(s <= ls && ls < le && le <= end)) {
    errs.lunch_start = `Lunch (${f.lunch_start}-${f.lunch_end}) must be within the shift (${f.start_time}-${f.end_time}) and end after it starts`
  }
  if (!(s < co && co <= end)) errs.checkout_from = `Check-out from (${f.checkout_from}) must be after the shift starts and no later than it ends (${f.end_time})`
  const length = end - s
  if (Number(f.half_day_minutes) > length) errs.half_day_minutes = `The half-day threshold (${f.half_day_minutes} min) is longer than the shift (${length} min)`
  if (Number(f.auto_break_minutes) >= length) errs.auto_break_minutes = `The unpaid break (${f.auto_break_minutes} min) must be shorter than the shift (${length} min)`
  const ot = Number(f.overtime_after_minutes)
  if (ot <= 0 || ot < Number(f.half_day_minutes)) errs.overtime_after_minutes = `Overtime after must be more than 0 and at least the half-day threshold (${f.half_day_minutes} min)`
  return errs
}

function ShiftModal({ shift, onClose }) {
  const qc = useQueryClient()
  const editing = Boolean(shift?.id)
  const [initial] = useState(() => editing ? {
    name: shift.name, start_time: shift.start, end_time: shift.end, grace_minutes: shift.grace_minutes,
    lunch_start: shift.lunch_start, lunch_end: shift.lunch_end, checkout_from: shift.checkout_from,
    half_day_minutes: shift.half_day_minutes, overtime_after_minutes: shift.overtime_after_minutes,
    overtime_multiplier: shift.overtime_multiplier, holiday_ot_multiplier: shift.holiday_ot_multiplier,
    auto_break_minutes: shift.auto_break_minutes ?? 0,
    ot_min_minutes: shift.ot_min_minutes ?? 0, ot_round_minutes: shift.ot_round_minutes ?? 0,
    weekly_offs: shift.weekly_offs,
  } : EMPTY)
  const [form, setForm] = useState(initial)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(initial)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEffect(() => {
    // focus moves into the dialog, and back to what opened it on close
    const opener = document.activeElement
    document.getElementById('sf-name')?.focus()
    return () => { if (opener && typeof opener.focus === 'function') opener.focus() }
  }, [])
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const toggleOff = (d) => {
    setForm({
      ...form,
      weekly_offs: form.weekly_offs.includes(d) ? form.weekly_offs.filter((x) => x !== d) : [...form.weekly_offs, d].sort(),
    })
    setErrors((er) => ({ ...er, weekly_offs: undefined }))
  }
  const night = form.end_time && form.start_time && form.end_time <= form.start_time

  const save = useMutation({
    mutationFn: (body) => editing ? api.put(`/api/shifts/${shift.id}`, body, ifMatch(shift.version)) : api.post('/api/shifts', body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['shifts'] })
      qc.invalidateQueries({ queryKey: ['roster'] })
      qc.invalidateQueries({ queryKey: ['daily-punches'] })
      qc.invalidateQueries({ queryKey: ['monthly-report'] })
      toast.success(editing ? 'Shift updated' : 'Shift created')
      onClose()
    },
    onError: (e) => {
      if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['shifts'] })
      const r = splitErrors(e, [...Object.keys(SHIFT_RULES), 'weekly_offs'], 'Could not save the shift')
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })

  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, SHIFT_RULES)
    if (!Object.keys(errs).length) Object.assign(errs, windowErrors(form))
    if (form.weekly_offs.length >= 7) errs.weekly_offs = 'A shift needs at least one working day'
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const body = { ...form, name: form.name.trim() }
    for (const k of NUM_KEYS) body[k] = Number(form[k])
    save.mutate(body)
  }

  const field = (label, key, props = {}) => (
    <div>
      <label htmlFor={`sf-${key}`} className="label label-req">{label}</label>
      <input id={`sf-${key}`} value={form[key]} onChange={set(key)} className="input" {...props}
        {...(props.type === 'number' ? { inputMode: props.step ? 'decimal' : 'numeric' } : {})}
        {...invalidProps(`sf-${key}`, errors[key])} />
      {errors[key] && <p id={`sf-${key}-error`} className="field-error" role="alert">{errors[key]}</p>}
    </div>
  )

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <form onSubmit={submit} noValidate role="dialog" aria-modal="true" aria-labelledby="sf-title"
        className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[90dvh] flex flex-col">
        <div className="flex items-start justify-between gap-4 px-4 sm:px-6 pt-5 pb-4 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="sf-title" className="text-base font-semibold text-slate-900 [overflow-wrap:anywhere]">{editing ? `Edit ${shift.name}` : 'New Shift'}</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              Times are 24-hour, each office's local time. A shift whose end is before its start runs overnight.
            </p>
          </div>
          <button type="button" onClick={close} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="overflow-y-auto px-4 sm:px-6 py-4 space-y-5">
          {field('Shift Name', 'name', { placeholder: 'e.g. Morning', maxLength: 100 })}

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Hours</legend>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {field('Starts', 'start_time', { type: 'time' })}
              {field('Ends', 'end_time', { type: 'time' })}
              {field('Grace (Minutes)', 'grace_minutes', { type: 'number', min: 0, max: 240 })}
            </div>
            {night && (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-indigo-700">
                <Moon size={13} /> Night shift: it ends the next morning. Times before the start are the next day.
              </p>
            )}
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Punch Windows</legend>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {field('Lunch From', 'lunch_start', { type: 'time' })}
              {field('Lunch Until', 'lunch_end', { type: 'time' })}
              {field('Check-Out From', 'checkout_from', { type: 'time' })}
            </div>
            <p className="mt-2 text-xs text-slate-500">
              The first face sighting is the check-in; one in the lunch window is lunch; from "Check-out from" on, the latest is the check-out.
            </p>
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Policies</legend>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {field('Half Day Below (Min)', 'half_day_minutes', { type: 'number', min: 0, max: 1440 })}
              {field('Overtime After (Min)', 'overtime_after_minutes', { type: 'number', min: 0, max: 1440 })}
              {field('Overtime Pay ×', 'overtime_multiplier', { type: 'number', min: 1, max: 5, step: 0.25 })}
              {field('Holiday Overtime ×', 'holiday_ot_multiplier', { type: 'number', min: 1, max: 5, step: 0.25 })}
              {field('Unpaid Break (Min)', 'auto_break_minutes', { type: 'number', min: 0, max: 240 })}
              {field('Overtime Counts From (Min)', 'ot_min_minutes', { type: 'number', min: 0, max: 240 })}
              {field('Overtime Rounded Down To (Min)', 'ot_round_minutes', { type: 'number', min: 0, max: 120 })}
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Unpaid break: taken off the time worked from punch in/out when the person punched no break (days of at least a half day).
              Overtime below the minimum counts as none (e.g. 30); the rest is rounded down (e.g. to 15 or 30 min). 0 = every minute.
            </p>
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Weekly Offs</legend>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Weekly offs" aria-describedby={errors.weekly_offs ? 'sf-offs-error' : undefined}>
              {WEEKDAYS.map((d, i) => {
                const on = form.weekly_offs.includes(i)
                return (
                  <button key={d} type="button" onClick={() => toggleOff(i)} aria-pressed={on}
                    className={`px-3 py-1.5 rounded-lg border text-sm font-medium ${on
                      ? 'bg-slate-800 text-white border-slate-800' : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-50'}`}>
                    {d}
                  </button>
                )
              })}
            </div>
            {errors.weekly_offs && <p id="sf-offs-error" className="field-error" role="alert">{errors.weekly_offs}</p>}
          </fieldset>
          <FormError text={error} testid="sf-error" />
        </div>

        <div className="flex flex-wrap justify-end gap-2 px-4 sm:px-6 py-4 border-t border-slate-100">
          <button type="button" onClick={close} className="btn-secondary">Cancel</button>
          <button type="submit" disabled={save.isPending} className="btn-primary">
            {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : editing ? 'Save Changes' : 'Create Shift'}
          </button>
        </div>
      </form>
    </div>
  )
}

/* ──────────────────────────────────────────────────────── shifts list */

function ShiftList({ onEdit, onNew }) {
  const qc = useQueryClient()
  const { data: shifts = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['shifts'],
    queryFn: () => api.get('/api/shifts').then((r) => r.data),
  })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['shifts'] }); qc.invalidateQueries({ queryKey: ['roster'] }) }
  const update = useMutation({
    mutationFn: ({ id, ...body }) => api.put(`/api/shifts/${id}`, body),
    onSuccess: () => { refresh(); toast.success('Shift updated') },
    onError: (e) => toast.error(errorText(e, 'Could not update the shift')),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/shifts/${id}`),
    onSuccess: () => { refresh(); toast.success('Shift deleted') },
    onError: (e) => toast.error(errorText(e, 'Could not delete the shift')),
  })

  if (isLoading) return <LoadingSpinner />
  if (isError) return <LoadError error={error} onRetry={refetch} retrying={isFetching} testId="shifts-load-error" />
  if (!shifts.length) {
    return (
      <div className="card">
        <EmptyState icon={Clock4} title="No Shifts Yet" text="Add a shift with its hours and rules; people without a roster entry use the default one."
          action={<button type="button" onClick={onNew} className="btn-primary"><Plus size={16} /> New Shift</button>} />
      </div>
    )
  }

  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      {shifts.map((s) => (
        <div key={s.id} data-testid={`shift-${s.name}`}
          className={`card p-4 flex flex-col gap-3 ${s.is_active ? '' : 'border-dashed bg-slate-50'}`}>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`inline-block w-2.5 h-2.5 rounded-full border ${colourFor(s.id)}`} />
                <h3 className="font-semibold text-slate-900 truncate min-w-0" title={s.name}>{s.name}</h3>
                {s.is_default && <span className="px-2 py-0.5 rounded-full text-xs bg-brand-50 text-brand-700">Default</span>}
                {s.is_night && <span className="px-2 py-0.5 rounded-full text-xs bg-indigo-50 text-indigo-700 inline-flex items-center gap-1"><Moon size={11} />Night</span>}
                {!s.is_active && <span className="px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-500">Inactive</span>}
              </div>
              <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{s.start}–{s.end}</p>
            </div>
            <div className="flex shrink-0 items-center">
              <button onClick={() => onEdit(s)} className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Edit" aria-label={`Edit ${s.name}`}>
                <Pencil size={15} />
              </button>
              {s.is_active && !s.is_default && (
                <button onClick={() => update.mutate({ id: s.id, is_default: true })}
                  className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Make default" aria-label={`Make ${s.name} the default`}>
                  <Star size={15} />
                </button>
              )}
              {!s.is_default && s.employee_count === 0 && (
                <button onClick={() => { if (window.confirm(`Delete the ${s.name} shift? This can't be undone.`)) remove.mutate(s.id) }} className="p-1.5 rounded-md text-slate-500 hover:bg-red-50 hover:text-red-600" title="Delete" aria-label={`Delete ${s.name}`}>
                  <Trash2 size={15} />
                </button>
              )}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-sm">
            <dt className="text-slate-500">Late After</dt><dd className="text-slate-900 tabular-nums">{s.late_after}</dd>
            <dt className="text-slate-500">Lunch</dt><dd className="text-slate-900 tabular-nums">{s.lunch_start}–{s.lunch_end}</dd>
            <dt className="text-slate-500">Check-Out From</dt><dd className="text-slate-900 tabular-nums">{s.checkout_from}</dd>
            <dt className="text-slate-500">Half Day Below</dt><dd className="text-slate-900">{minutes(s.half_day_minutes)}</dd>
            <dt className="text-slate-500">Overtime After</dt><dd className="text-slate-900">{minutes(s.overtime_after_minutes)} · {s.overtime_multiplier}×</dd>
            <dt className="text-slate-500">Holiday Overtime</dt><dd className="text-slate-900">{s.holiday_ot_multiplier}×</dd>
            {s.auto_break_minutes > 0 && (<><dt className="text-slate-500">Unpaid Break</dt><dd className="text-slate-900">{s.auto_break_minutes} min</dd></>)}
            {(s.ot_min_minutes > 0 || s.ot_round_minutes > 0) && (<><dt className="text-slate-500">Overtime Counted</dt><dd className="text-slate-900">{s.ot_min_minutes > 0 ? `from ${s.ot_min_minutes} min` : 'every minute'}{s.ot_round_minutes > 0 ? `, in ${s.ot_round_minutes}-min steps` : ''}</dd></>)}
          </dl>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
            <div className="flex gap-1" title="Weekly offs">
              {WEEKDAYS.map((d, i) => (
                <span key={d} className={`w-7 text-center text-[11px] py-0.5 rounded ${s.weekly_offs.includes(i)
                  ? 'bg-slate-200 text-slate-500 line-through' : 'bg-green-50 text-green-800'}`}>{d[0]}</span>
              ))}
            </div>
            <div className="flex items-center gap-3">
              <span className="flex items-center gap-1 text-sm text-slate-500" title="People on this shift today">
                <Users size={14} /> {s.employee_count}
              </span>
              {!s.is_default && (
                <button onClick={() => update.mutate({ id: s.id, is_active: !s.is_active })}
                  className="text-xs font-medium text-slate-500 hover:text-slate-800">
                  {s.is_active ? 'Deactivate' : 'Activate'}
                </button>
              )}
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

/* ──────────────────────────────────────────────────────── roster */

function Roster() {
  const qc = useQueryClient()
  const [start, setStart] = useState(() => mondayOf(iso(new Date())))
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const typing = useRef(null)
  const onSearch = (v) => {
    setSearch(v)
    clearTimeout(typing.current)
    typing.current = setTimeout(() => setQuery(v.trim()), 300)
  }
  const [selected, setSelected] = useState([])
  const [form, setForm] = useState({ shift_id: '', start_date: '', end_date: '' })
  const [errors, setErrors] = useState({})
  const setF = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['roster', start, query],
    queryFn: () => api.get('/api/shifts/roster', { params: { start, days: 7, ...(query ? { search: query } : {}) } }).then((r) => r.data),
  })
  const rows = data?.rows || []
  const allSelected = rows.length > 0 && selected.length === rows.length
  const toggle = (id) => setSelected((s) => s.includes(id) ? s.filter((x) => x !== id) : [...s, id])

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['roster'] })
    qc.invalidateQueries({ queryKey: ['shifts'] })
    qc.invalidateQueries({ queryKey: ['daily-punches'] })
    qc.invalidateQueries({ queryKey: ['monthly-report'] })
  }
  const assign = useMutation({
    mutationFn: (body) => api.post('/api/shifts/assign', body),
    onSuccess: ({ data: r }) => {
      refresh()
      setSelected([])
      toast.success(`${r.assigned} ${r.assigned === 1 ? 'person' : 'people'} on ${r.shift}`)
      for (const w of r.warnings || []) toast(w, { icon: '☀', duration: 8000 })
    },
    onError: (e) => {
      const r = splitErrors(e, ['shift_id', 'start_date', 'end_date'], 'Could not assign the shift')
      setErrors(r.fields); if (r.toast) toast.error(r.toast); focusFirstError()
    },
  })
  const weeklyOff = useMutation({
    mutationFn: (body) => api.put('/api/shifts/roster/weekly-off', body).then((r) => r.data),
    onSuccess: (r) => { refresh(); toast.success(r.is_off ? `${fmtDay(r.date)} is now an off day` : `${fmtDay(r.date)} is now a working day`) },
    onError: (e) => toast.error(errorText(e, 'Could not change the weekly off')),
  })
  const unassign = useMutation({
    mutationFn: (id) => api.delete(`/api/shifts/assignments/${id}`),
    onSuccess: () => { refresh(); toast.success('Roster entry removed') },
    onError: (e) => toast.error(errorText(e, 'Could not remove the roster entry')),
  })

  const todayIso = iso(new Date())
  // From starts at today (or the week shown, when it is ahead): past days are judged again only on purpose
  const defaultFrom = start > todayIso ? start : todayIso

  const submit = (e) => {
    e.preventDefault()
    if (!selected.length) return toast.error('Select at least one person')
    if (selected.length > 500) return toast.error('Assign at most 500 people at a time')
    const from = form.start_date || defaultFrom
    const errs = checkForm({ ...form, start_date: from }, {
      shift_id: { required: true, requiredText: 'Choose a shift' },
      start_date: { required: true, label: 'From' },
      end_date: { minDate: from, minDateText: 'The end date is before the start date' },
    })
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    if (from < todayIso && !window.confirm(`From ${fmtDay(from)} is in the past: those days are judged again by the new shift (late, half day, overtime). Continue?`)) return
    assign.mutate({
      employee_ids: selected,
      shift_id: Number(form.shift_id),
      start_date: from,
      end_date: form.end_date || null,
    })
  }

  return (
    <div className="space-y-4">
      <form onSubmit={submit} noValidate className="card p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1.2fr_1fr_1fr_auto] items-start">
        <div>
          <label htmlFor="ro-shift" className="label label-req">Assign Shift</label>
          <select id="ro-shift" value={form.shift_id} onChange={(e) => setF('shift_id', e.target.value)} className="input" {...invalidProps('ro-shift', errors.shift_id)}>
            <option value="">Choose a shift…</option>
            {(data?.shifts || []).map((s) => <option key={s.id} value={s.id}>{s.name} ({s.start}–{s.end})</option>)}
          </select>
          {errors.shift_id && <p id="ro-shift-error" className="field-error" role="alert">{errors.shift_id}</p>}
        </div>
        <div>
          <label htmlFor="ro-from" className="label label-req">From</label>
          <input id="ro-from" type="date" value={form.start_date || defaultFrom} onChange={(e) => setF('start_date', e.target.value)} className="input" {...invalidProps('ro-from', errors.start_date)} />
          {errors.start_date && <p id="ro-from-error" className="field-error" role="alert">{errors.start_date}</p>}
        </div>
        <div>
          <label htmlFor="ro-to" className="label">Until <span className="font-normal text-slate-400">(empty = ongoing)</span></label>
          <input id="ro-to" type="date" value={form.end_date} min={form.start_date || defaultFrom} onChange={(e) => setF('end_date', e.target.value)} className="input" {...invalidProps('ro-to', errors.end_date)} />
          {errors.end_date && <p id="ro-to-error" className="field-error" role="alert">{errors.end_date}</p>}
        </div>
        <button type="submit" disabled={assign.isPending} className="btn-primary lg:mt-6">
          {assign.isPending ? <Loader2 size={15} className="animate-spin" /> : <CalendarRange size={15} />}
          Assign to {selected.length || '…'}
        </button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => setStart(addDays(start, -7))} className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50" title="Previous week" aria-label="Previous week">
            <ChevronLeft size={16} />
          </button>
          <span className="text-sm font-medium text-slate-700 sm:min-w-[11rem] text-center">
            {fmtDay(start)} – {fmtDay(addDays(start, 6))}
          </span>
          <button onClick={() => setStart(addDays(start, 7))} className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50" title="Next week" aria-label="Next week">
            <ChevronRight size={16} />
          </button>
          {start !== mondayOf(todayIso) && (
            <button onClick={() => setStart(mondayOf(todayIso))} className="text-sm text-brand-600 hover:text-brand-700 font-medium px-2">This Week</button>
          )}
        </div>
        <input type="search" value={search} onChange={(e) => onSearch(e.target.value)} maxLength={100}
          placeholder="Search Name, Department or Code" aria-label="Search the roster" className="input w-full sm:w-64" data-testid="roster-search" />
        <p className="text-xs text-slate-500 basis-full">Bold = rostered; plain = default shift. Grey = weekly off; dashed = moved for that person (use a day's buttons to change it).</p>
      </div>

      <div className="card overflow-x-auto scroll-thin">
        {isLoading ? <LoadingSpinner /> : isError ? (
          <LoadError error={error} onRetry={refetch} retrying={isFetching} testId="roster-load-error" />
        ) : !rows.length ? (
          <EmptyState icon={Users} title={query ? 'Nobody Matches' : 'No People to Roster'} text={query ? 'Try another name, department or code.' : 'Active employees show here, a week at a time.'} />
        ) : (
          <table className="w-full min-w-full sm:min-w-[760px] text-sm">
            <thead className="table-head">
              <tr>
                <th className="px-3 py-2 text-left w-8">
                  <input type="checkbox" aria-label="Select everyone" checked={allSelected}
                    onChange={() => setSelected(allSelected ? [] : rows.map((r) => r.employee_id))} />
                </th>
                <th className="px-3 py-2 text-left font-medium">Employee</th>
                {data.days.map((d) => (
                  <th key={d} className={`px-2 py-2 text-left font-medium ${d === todayIso ? 'text-brand-700' : ''}`}>{fmtDay(d)}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.employee_id} className={selected.includes(r.employee_id) ? 'bg-brand-50/40' : ''}>
                  <td className="px-3 py-2">
                    <input type="checkbox" aria-label={`Select ${r.name}`} checked={selected.includes(r.employee_id)} onChange={() => toggle(r.employee_id)} />
                  </td>
                  <td className="px-3 py-2">
                    <div className="font-medium text-slate-900 max-w-[12rem] truncate" title={r.name}>{r.name}</div>
                    <div className="text-xs text-slate-500 max-w-[12rem] truncate">{r.department || r.designation || '—'}</div>
                  </td>
                  {r.cells.map((c) => (
                    <td key={c.date} className="px-1.5 py-1.5" data-testid={`cell-${r.employee_id}-${c.date}`}>
                      <div className={`group relative rounded-md border px-2 py-1 leading-tight ${c.override ? 'border-dashed' : ''} ${c.is_off
                        ? 'bg-slate-100 text-slate-400 border-slate-200' : colourFor(c.shift_id)}`}
                        title={c.rostered ? 'Rostered' : 'Default shift'}>
                        <div className={`text-xs truncate ${c.rostered ? 'font-semibold' : ''}`}>{c.is_off ? 'Off' : c.shift}</div>
                        {c.work_block && <div className="text-[10px] font-semibold text-red-700 truncate" title={c.work_block} data-testid={`work-block-${r.employee_id}-${c.date}`}>⚠ {c.work_block}</div>}
                        {c.midday_ban && <div className="text-[10px] font-semibold text-orange-700 truncate" title={c.midday_ban} data-testid={`midday-ban-${r.employee_id}-${c.date}`}>☀ {c.midday_ban}</div>}
                        <div className="text-[10px] tabular-nums opacity-80">{c.is_off ? c.shift : c.hours}</div>
                        <div className={`flex gap-1 mt-0.5 ${REVEAL}`}>
                          <button onClick={() => weeklyOff.mutate({ employee_id: r.employee_id, date: c.date, is_off: !c.is_off })}
                            className="text-[10px] underline text-slate-600 hover:text-brand-700"
                            aria-label={`Make ${c.date} ${c.is_off ? 'a working day' : 'an off day'} for ${r.name}`}>
                            {c.is_off ? 'Make Working' : 'Make Off'}
                          </button>
                          {c.override && (
                            <button onClick={() => weeklyOff.mutate({ employee_id: r.employee_id, date: c.date, is_off: null })}
                              className="text-[10px] underline text-slate-500" aria-label={`Reset ${c.date} for ${r.name}`}>Reset</button>
                          )}
                        </div>
                        {c.assignment_id && (
                          <button onClick={() => { if (window.confirm(`Remove ${r.name}'s roster entry? All its days go back to the default shift.`)) unassign.mutate(c.assignment_id) }}
                            className={`absolute -top-1.5 -right-1.5 flex items-center justify-center w-4 h-4 rounded-full bg-white border border-slate-300 text-slate-500 hover:text-red-600 ${REVEAL}`}
                            title="Remove this roster entry (all its days)" aria-label={`Remove roster entry for ${r.name}`}>
                            <X size={10} />
                          </button>
                        )}
                      </div>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

/* ──────────────────────────────────────────────────────── page */

export default function Shifts() {
  const [tab, setTab] = useState('shifts')
  const [editing, setEditing] = useState(null)     // null | {} (new) | shift
  const tabs = useMemo(() => [['shifts', 'Shifts & Policies', Clock4], ['roster', 'Roster', CalendarRange]], [])

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="page-title">Shifts</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Working hours and attendance rules per shift, and who works which shift. Days without a roster entry use the default shift.
          </p>
        </div>
        <button onClick={() => setEditing({})} className="btn-primary"><Plus size={16} /> New Shift</button>
      </div>

      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`flex shrink-0 items-center gap-2 px-4 py-2 -mb-px text-sm font-medium border-b-2 ${tab === key
              ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>

      {tab === 'shifts' ? <ShiftList onEdit={setEditing} onNew={() => setEditing({})} /> : <Roster />}
      {editing && <ShiftModal shift={editing} onClose={() => setEditing(null)} />}
    </div>
  )
}
