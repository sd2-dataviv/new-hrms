import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CalendarRange, ChevronLeft, ChevronRight, Clock4, Loader2, Moon, Pencil, Plus, Star, Trash2, Users, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'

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

const EMPTY = {
  name: '', start_time: '09:00', end_time: '18:00', grace_minutes: 15,
  lunch_start: '13:00', lunch_end: '14:00', checkout_from: '17:00',
  half_day_minutes: 240, overtime_after_minutes: 540,
  overtime_multiplier: 1.5, holiday_ot_multiplier: 2, auto_break_minutes: 0, ot_min_minutes: 0, ot_round_minutes: 0,
  weekly_offs: [6],
}

/* ──────────────────────────────────────────────────────── shift form */

function ShiftModal({ shift, onClose }) {
  const qc = useQueryClient()
  const editing = Boolean(shift?.id)
  const [form, setForm] = useState(() => editing ? {
    name: shift.name, start_time: shift.start, end_time: shift.end, grace_minutes: shift.grace_minutes,
    lunch_start: shift.lunch_start, lunch_end: shift.lunch_end, checkout_from: shift.checkout_from,
    half_day_minutes: shift.half_day_minutes, overtime_after_minutes: shift.overtime_after_minutes,
    overtime_multiplier: shift.overtime_multiplier, holiday_ot_multiplier: shift.holiday_ot_multiplier,
    auto_break_minutes: shift.auto_break_minutes ?? 0,
    ot_min_minutes: shift.ot_min_minutes ?? 0, ot_round_minutes: shift.ot_round_minutes ?? 0,
    weekly_offs: shift.weekly_offs,
  } : EMPTY)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === 'number' ? Number(e.target.value) : e.target.value })
  const toggleOff = (d) => setForm({
    ...form,
    weekly_offs: form.weekly_offs.includes(d) ? form.weekly_offs.filter((x) => x !== d) : [...form.weekly_offs, d].sort(),
  })
  const night = form.end_time && form.start_time && form.end_time <= form.start_time

  const save = useMutation({
    mutationFn: (body) => editing ? api.put(`/api/shifts/${shift.id}`, body) : api.post('/api/shifts', body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['shifts'] })
      qc.invalidateQueries({ queryKey: ['roster'] })
      qc.invalidateQueries({ queryKey: ['daily-punches'] })
      qc.invalidateQueries({ queryKey: ['monthly-report'] })
      toast.success(editing ? 'Shift updated' : 'Shift created')
      onClose()
    },
    onError: (e) => toast.error(errorText(e, 'Could not save the shift')),
  })

  const field = (label, key, props = {}) => (
    <div>
      <label htmlFor={`sf-${key}`} className="label">{label}</label>
      <input id={`sf-${key}`} value={form[key]} onChange={set(key)} className="input" required {...props} />
    </div>
  )

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate(form) }}
        className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[92vh] flex flex-col">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div>
            <h2 className="text-base font-semibold text-slate-900">{editing ? `Edit ${shift.name}` : 'New shift'}</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              Times are 24-hour, each office's local time. A shift whose end is before its start runs overnight.
            </p>
          </div>
          <button type="button" onClick={onClose} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="overflow-y-auto px-6 py-4 space-y-5">
          {field('Shift name', 'name', { placeholder: 'e.g. Morning', maxLength: 100 })}

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Hours</legend>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {field('Starts', 'start_time', { type: 'time' })}
              {field('Ends', 'end_time', { type: 'time' })}
              {field('Grace (minutes)', 'grace_minutes', { type: 'number', min: 0, max: 240 })}
            </div>
            {night && (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-indigo-700">
                <Moon size={13} /> Night shift: it ends the next morning. Times before the start are the next day.
              </p>
            )}
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Punch windows</legend>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {field('Lunch from', 'lunch_start', { type: 'time' })}
              {field('Lunch until', 'lunch_end', { type: 'time' })}
              {field('Check-out from', 'checkout_from', { type: 'time' })}
            </div>
            <p className="mt-2 text-xs text-slate-500">
              The first face sighting is the check-in; one in the lunch window is lunch; from "Check-out from" on, the latest is the check-out.
            </p>
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Policies</legend>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {field('Half day below (min)', 'half_day_minutes', { type: 'number', min: 0, max: 1440 })}
              {field('Overtime after (min)', 'overtime_after_minutes', { type: 'number', min: 0, max: 1440 })}
              {field('Overtime pay ×', 'overtime_multiplier', { type: 'number', min: 1, max: 5, step: 0.25 })}
              {field('Holiday overtime ×', 'holiday_ot_multiplier', { type: 'number', min: 1, max: 5, step: 0.25 })}
              {field('Unpaid break (min)', 'auto_break_minutes', { type: 'number', min: 0, max: 240 })}
              {field('Overtime counts from (min)', 'ot_min_minutes', { type: 'number', min: 0, max: 240 })}
              {field('Overtime rounded down to (min)', 'ot_round_minutes', { type: 'number', min: 0, max: 120 })}
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Unpaid break: taken off the time worked from punch in/out when the person punched no break (days of at least a half day).
              Overtime below the minimum counts as none (e.g. 30); the rest is rounded down (e.g. to 15 or 30 min). 0 = every minute.
            </p>
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Weekly offs</legend>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Weekly offs">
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
          </fieldset>
        </div>

        <div className="flex justify-end gap-2 px-6 py-4 border-t border-slate-100">
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" disabled={save.isPending} className="btn-primary">
            {save.isPending && <Loader2 size={15} className="animate-spin" />} {editing ? 'Save changes' : 'Create shift'}
          </button>
        </div>
      </form>
    </div>
  )
}

/* ──────────────────────────────────────────────────────── shifts list */

function ShiftList({ onEdit }) {
  const qc = useQueryClient()
  const { data: shifts = [], isLoading } = useQuery({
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

  if (isLoading) return <p className="text-sm text-slate-400">Loading…</p>

  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      {shifts.map((s) => (
        <div key={s.id} data-testid={`shift-${s.name}`}
          className={`card p-4 flex flex-col gap-3 ${s.is_active ? '' : 'border-dashed bg-slate-50'}`}>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`inline-block w-2.5 h-2.5 rounded-full border ${colourFor(s.id)}`} />
                <h3 className="font-semibold text-slate-900 truncate">{s.name}</h3>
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
                  className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Make default">
                  <Star size={15} />
                </button>
              )}
              {!s.is_default && s.employee_count === 0 && (
                <button onClick={() => remove.mutate(s.id)} className="p-1.5 rounded-md text-slate-500 hover:bg-red-50 hover:text-red-600" title="Delete" aria-label={`Delete ${s.name}`}>
                  <Trash2 size={15} />
                </button>
              )}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-sm">
            <dt className="text-slate-500">Late after</dt><dd className="text-slate-900 tabular-nums">{s.late_after}</dd>
            <dt className="text-slate-500">Lunch</dt><dd className="text-slate-900 tabular-nums">{s.lunch_start}–{s.lunch_end}</dd>
            <dt className="text-slate-500">Check-out from</dt><dd className="text-slate-900 tabular-nums">{s.checkout_from}</dd>
            <dt className="text-slate-500">Half day below</dt><dd className="text-slate-900">{minutes(s.half_day_minutes)}</dd>
            <dt className="text-slate-500">Overtime after</dt><dd className="text-slate-900">{minutes(s.overtime_after_minutes)} · {s.overtime_multiplier}×</dd>
            <dt className="text-slate-500">Holiday overtime</dt><dd className="text-slate-900">{s.holiday_ot_multiplier}×</dd>
            {s.auto_break_minutes > 0 && (<><dt className="text-slate-500">Unpaid break</dt><dd className="text-slate-900">{s.auto_break_minutes} min</dd></>)}
            {(s.ot_min_minutes > 0 || s.ot_round_minutes > 0) && (<><dt className="text-slate-500">Overtime counted</dt><dd className="text-slate-900">{s.ot_min_minutes > 0 ? `from ${s.ot_min_minutes} min` : 'every minute'}{s.ot_round_minutes > 0 ? `, in ${s.ot_round_minutes}-min steps` : ''}</dd></>)}
          </dl>

          <div className="flex items-center justify-between gap-2 border-t border-slate-100 pt-3">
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
  const [selected, setSelected] = useState([])
  const [form, setForm] = useState({ shift_id: '', start_date: '', end_date: '' })

  const { data, isLoading } = useQuery({
    queryKey: ['roster', start],
    queryFn: () => api.get(`/api/shifts/roster?start=${start}&days=7`).then((r) => r.data),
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
    onError: (e) => toast.error(errorText(e, 'Could not assign the shift')),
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

  const submit = (e) => {
    e.preventDefault()
    if (!selected.length) return toast.error('Select at least one person')
    assign.mutate({
      employee_ids: selected,
      shift_id: Number(form.shift_id),
      start_date: form.start_date || start,
      end_date: form.end_date || null,
    })
  }

  const todayIso = iso(new Date())

  return (
    <div className="space-y-4">
      <form onSubmit={submit} className="card p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1.2fr_1fr_1fr_auto] items-end">
        <div>
          <label htmlFor="ro-shift" className="label">Assign shift</label>
          <select id="ro-shift" required value={form.shift_id} onChange={(e) => setForm({ ...form, shift_id: e.target.value })} className="input">
            <option value="">Choose a shift…</option>
            {(data?.shifts || []).map((s) => <option key={s.id} value={s.id}>{s.name} ({s.start}–{s.end})</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ro-from" className="label">From</label>
          <input id="ro-from" type="date" value={form.start_date || start} onChange={(e) => setForm({ ...form, start_date: e.target.value })} className="input" />
        </div>
        <div>
          <label htmlFor="ro-to" className="label">Until <span className="font-normal text-slate-400">(empty = ongoing)</span></label>
          <input id="ro-to" type="date" value={form.end_date} min={form.start_date || start} onChange={(e) => setForm({ ...form, end_date: e.target.value })} className="input" />
        </div>
        <button type="submit" disabled={assign.isPending} className="btn-primary">
          {assign.isPending ? <Loader2 size={15} className="animate-spin" /> : <CalendarRange size={15} />}
          Assign to {selected.length || '…'}
        </button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button onClick={() => setStart(addDays(start, -7))} className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50" title="Previous week" aria-label="Previous week">
            <ChevronLeft size={16} />
          </button>
          <span className="text-sm font-medium text-slate-700 min-w-[11rem] text-center">
            {fmtDay(start)} – {fmtDay(addDays(start, 6))}
          </span>
          <button onClick={() => setStart(addDays(start, 7))} className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50" title="Next week" aria-label="Next week">
            <ChevronRight size={16} />
          </button>
          {start !== mondayOf(todayIso) && (
            <button onClick={() => setStart(mondayOf(todayIso))} className="text-sm text-brand-600 hover:text-brand-700 font-medium px-2">This week</button>
          )}
        </div>
        <p className="text-xs text-slate-500">Bold = rostered; plain = default shift. Grey = weekly off; dashed = moved for that person (hover a day to change it).</p>
      </div>

      <div className="card overflow-x-auto scroll-thin">
        {isLoading ? <p className="p-4 text-sm text-slate-400">Loading…</p> : (
          <table className="w-full text-sm min-w-[760px]">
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
                    <div className="font-medium text-slate-900">{r.name}</div>
                    <div className="text-xs text-slate-500">{r.department || r.designation || '—'}</div>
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
                        <div className="hidden group-hover:flex gap-1 mt-0.5">
                          <button onClick={() => weeklyOff.mutate({ employee_id: r.employee_id, date: c.date, is_off: !c.is_off })}
                            className="text-[10px] underline text-slate-600 hover:text-brand-700"
                            aria-label={`Make ${c.date} ${c.is_off ? 'a working day' : 'an off day'} for ${r.name}`}>
                            {c.is_off ? 'Make working' : 'Make off'}
                          </button>
                          {c.override && (
                            <button onClick={() => weeklyOff.mutate({ employee_id: r.employee_id, date: c.date, is_off: null })}
                              className="text-[10px] underline text-slate-500" aria-label={`Reset ${c.date} for ${r.name}`}>Reset</button>
                          )}
                        </div>
                        {c.assignment_id && (
                          <button onClick={() => unassign.mutate(c.assignment_id)}
                            className="absolute -top-1.5 -right-1.5 hidden group-hover:flex items-center justify-center w-4 h-4 rounded-full bg-white border border-slate-300 text-slate-500 hover:text-red-600"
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
  const tabs = useMemo(() => [['shifts', 'Shifts & policies', Clock4], ['roster', 'Roster', CalendarRange]], [])

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="page-title">Shifts</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Working hours and attendance rules per shift, and who works which shift. Days without a roster entry use the default shift.
          </p>
        </div>
        <button onClick={() => setEditing({})} className="btn-primary"><Plus size={16} /> New shift</button>
      </div>

      <div className="flex gap-1 border-b border-slate-200" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`flex items-center gap-2 px-4 py-2 -mb-px text-sm font-medium border-b-2 ${tab === key
              ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>

      {tab === 'shifts' ? <ShiftList onEdit={setEditing} /> : <Roster />}
      {editing && <ShiftModal shift={editing} onClose={() => setEditing(null)} />}
    </div>
  )
}
