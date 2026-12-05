import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Fragment, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Clock, Plus, X, Loader2, ChevronLeft, ChevronRight, CalendarDays, MapPin, Pencil, AlertTriangle, PartyPopper, Fingerprint, ChevronDown, Lock, FilePen, Tablet, Camera, CameraOff, ScanFace } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { useAuth } from '../context/AuthContext'
import LocationsModal from '../components/LocationsModal'
import HolidaysModal from '../components/HolidaysModal'
import KiosksModal from '../components/KiosksModal'
import MyOvertime from '../components/MyOvertime'
import { hijri, useHijri } from '../services/hijri'
import { fmtDistance, osmLink } from '../services/geo'
import EmployeePick, { useDebounced, usePeopleByIds } from '../components/EmployeePick'

// The backend derives every status (services/attendance_status.py); this only names and colours them.
const STATUS = {
  present:        ['Present',        'bg-green-100 text-green-700'],
  late:           ['Late',           'bg-amber-100 text-amber-700'],
  half_day:       ['Half day',       'bg-orange-100 text-orange-700'],
  absent:         ['Absent',         'bg-red-100 text-red-700'],
  not_checked_in: ['Not checked in', 'bg-slate-100 text-slate-500'],
  weekend:        ['Weekend',        'bg-blue-100 text-blue-700'],
  holiday:        ['Holiday',        'bg-purple-100 text-purple-700'],
  sick_leave:     ['Sick leave',     'bg-pink-100 text-pink-700'],
  casual_leave:   ['Casual leave',   'bg-cyan-100 text-cyan-700'],
  paid_leave:     ['Paid leave',     'bg-teal-100 text-teal-700'],
  unpaid_leave:   ['Unpaid leave',   'bg-rose-100 text-rose-700'],
  comp_off_leave: ['Comp-off',       'bg-violet-100 text-violet-700'],
  wfh:            ['Work from home', 'bg-sky-100 text-sky-700'],
  upcoming:       ['Upcoming',       'bg-slate-50 text-slate-400'],
  not_joined:     ['Not joined yet', 'bg-slate-50 text-slate-400'],   // before the joining date
  left:           ['Left',           'bg-slate-50 text-slate-400'],   // after the last working day
}
const PRESENT = ['present', 'late', 'half_day']
const LEAVE = ['sick_leave', 'casual_leave', 'paid_leave', 'unpaid_leave']
const statusLabel = (s) => STATUS[s]?.[0] || (s || 'unknown').replace(/_/g, ' ')

function StatusBadge({ status }) {
  const cls = STATUS[status]?.[1] || 'bg-slate-100 text-slate-500'
  return <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${cls}`}>{statusLabel(status)}</span>
}

const TONES = {
  green: 'text-green-700', amber: 'text-amber-700', orange: 'text-orange-700',
  gray: 'text-slate-600', indigo: 'text-brand-700', red: 'text-red-700', teal: 'text-teal-700',
  purple: 'text-purple-700',
}

function StatCard({ label, value, tone = 'gray' }) {
  return (
    <div className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2.5">
      <div className={`text-xl font-bold ${TONES[tone] || TONES.gray}`}>{value}</div>
      <div className="text-xs text-slate-500 mt-0.5">{label}</div>
    </div>
  )
}

// "930" / "9:30" / "0930" -> "09:30"; anything else is left for the pattern check to flag.
const normaliseTime = (v) => {
  const m = v.trim().match(/^([01]?\d|2[0-3]):?([0-5]\d)$/)
  return m ? `${m[1].padStart(2, '0')}:${m[2]}` : v.trim()
}

/* 24-hour HH:MM entry. The native time picker follows the browser locale and
 * shows AM/PM on many machines, so a plain text field is used instead. */
function Time24Input({ value, onChange }) {
  return (
    <input type="text" inputMode="numeric" placeholder="HH:MM" maxLength={5}
      pattern="([01]\d|2[0-3]):[0-5]\d" title="24-hour time, e.g. 09:30 or 18:05"
      value={value} onChange={(e) => onChange(e.target.value)} onBlur={(e) => onChange(normaliseTime(e.target.value))}
      className="input" />
  )
}

function LogModal({ defaultDate, onClose }) {
  const qc = useQueryClient()
  const { user } = useAuth()

  const [form, setForm] = useState({
    employee_id: user?.role === 'admin' ? '' : String(user?.id),
    date: defaultDate,
    login_time: '',
    lunch_time: '',
    logout_time: '',
    active_minutes: '',
    idle_minutes: '',
  })

  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/attendance/log', data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['daily-punches'] }); toast.success('Logged!'); onClose() },
    onError: (e) => toast.error(e.response?.data?.detail || 'Error'),
  })

  const handleSubmit = (e) => {
    e.preventDefault()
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
    <div className="modal-backdrop">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm p-6">
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-lg font-semibold">Log Attendance</h2>
          <button onClick={onClose}><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-3 text-sm">
          {user?.role === 'admin' && (
            <div>
              <label className="label">Employee</label>
              <EmployeePick value={form.employee_id} onChange={(e) => setForm({ ...form, employee_id: e.target.value })}
                required placeholder="Select employee" optionLabel={(e) => e.name} />
            </div>
          )}
          <div>
            <label className="label">Date</label>
            <input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })}
              className="input" required />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="label">Check-in</label>
              <Time24Input value={form.login_time} onChange={(v) => setForm((f) => ({ ...f, login_time: v }))} />
            </div>
            <div>
              <label className="label">Lunch</label>
              <Time24Input value={form.lunch_time} onChange={(v) => setForm((f) => ({ ...f, lunch_time: v }))} />
            </div>
            <div>
              <label className="label">Check-out</label>
              <Time24Input value={form.logout_time} onChange={(v) => setForm((f) => ({ ...f, logout_time: v }))} />
            </div>
          </div>
          <p className="text-xs text-slate-400 -mt-1">24-hour time, in the employee's office local time.</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="label">Active Min</label>
              <input type="number" value={form.active_minutes} onChange={(e) => setForm({ ...form, active_minutes: e.target.value })}
                className="input" />
            </div>
            <div>
              <label className="label">Idle Min</label>
              <input type="number" value={form.idle_minutes} onChange={(e) => setForm({ ...form, idle_minutes: e.target.value })}
                className="input" />
            </div>
          </div>
          <button type="submit" disabled={mutation.isPending}
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            Log Attendance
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
  const [form, setForm] = useState({
    login_time: row.check_in || '', lunch_time: row.lunch || '', logout_time: row.check_out || '',
  })
  const set = (key) => (v) => setForm((f) => ({ ...f, [key]: v }))

  const mutation = useMutation({
    mutationFn: (data) => api.put('/api/attendance/day', data).then((r) => r.data),
    onSuccess: (updated) => {
      qc.invalidateQueries({ queryKey: ['daily-punches'] })
      qc.invalidateQueries({ queryKey: ['monthly-report'] })
      toast.success(`Saved — status is now ${statusLabel(updated.status)}`)
      onClose()
    },
    onError: (e) => {
      const d = e.response?.data?.detail
      toast.error(typeof d === 'string' ? d : Array.isArray(d) ? d.map((x) => (x.msg || '').replace(/^value error,\s*/i, '')).join(', ') : 'Could not save')
    },
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    mutation.mutate({
      employee_id: row.employee_id,
      date,
      login_time: normaliseTime(form.login_time) || null,
      lunch_time: normaliseTime(form.lunch_time) || null,
      logout_time: normaliseTime(form.logout_time) || null,
    })
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm p-6">
        <div className="flex justify-between items-start mb-4">
          <div>
            <h2 className="text-lg font-semibold">Edit attendance</h2>
            <p className="text-sm text-slate-500">{row.name} · {date} · {row.timezone}</p>
          </div>
          <button onClick={onClose}><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-3 text-sm">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div><label className="label">Check-in</label><Time24Input value={form.login_time} onChange={set('login_time')} /></div>
            <div><label className="label">Lunch</label><Time24Input value={form.lunch_time} onChange={set('lunch_time')} /></div>
            <div><label className="label">Check-out</label><Time24Input value={form.logout_time} onChange={set('logout_time')} /></div>
          </div>
          <p className="text-xs text-slate-400 -mt-1">
            24-hour office time. Leave a box empty to remove that punch. Status (present, late, half day,
            absent) is recalculated on save and the change is recorded in the audit log.
          </p>
          <div className="flex items-center gap-2 text-xs text-slate-500">
            Current status: <StatusBadge status={row.status} />
          </div>
          <button type="submit" disabled={mutation.isPending}
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            Save changes
          </button>
        </form>
      </div>
    </div>
  )
}

const hm = (mins) => `${Math.floor(mins / 60)}h ${String(mins % 60).padStart(2, '0')}m`
const SOURCE = { selfie: 'selfie', camera: 'CCTV', manual: 'manual', agent: 'desktop', kiosk: 'kiosk', biometric: 'biometric' }

// The face picture kept with a CCTV punch (Phase 7 A), fetched with the session's token
function PunchPhoto({ id }) {
  const [src, setSrc] = useState(null)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open || src) return
    let url
    api.get(`/api/attendance/punches/${id}/photo`, { responseType: 'blob' })
      .then((r) => { url = URL.createObjectURL(r.data); setSrc(url) })
      .catch(() => setSrc(''))
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [open, id, src])
  return (
    <span className="relative">
      <button type="button" className="text-slate-400 hover:text-brand-600" title="Face picture" aria-label="Face picture" onClick={() => setOpen(!open)}><Camera size={13} /></button>
      {open && (
        <span className="absolute z-20 left-0 top-5 rounded-lg border border-slate-200 bg-white p-1 shadow-pop">
          {src ? <img src={src} alt="Face at the punch" className="h-28 w-28 object-cover rounded" /> : <span className="block p-2 text-slate-500 w-28">{src === '' ? 'Deleted after the retention period' : 'Loading…'}</span>}
        </span>
      )}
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
          {p.has_photo && <PunchPhoto id={p.id} />}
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

const errorDetail = (e, fallback) => {
  const d = e?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => (x.msg || '').replace(/^value error,\s*/i, '')).join(', ')
  return fallback
}

/* Ask your manager (or HR) to change one of your days. */
function CorrectionModal({ row, date, onClose }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({
    login_time: row.check_in || '', lunch_time: row.lunch || '', logout_time: row.check_out || '', reason: '',
  })
  const set = (key) => (v) => setForm((f) => ({ ...f, [key]: v }))
  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/attendance/corrections', data).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['corrections'] })
      toast.success('Correction requested. Your manager has been told.')
      onClose()
    },
    onError: (e) => toast.error(errorDetail(e, 'Could not send the request')),
  })
  const submit = (e) => {
    e.preventDefault()
    mutation.mutate({
      date,
      login_time: normaliseTime(form.login_time) || null,
      lunch_time: normaliseTime(form.lunch_time) || null,
      logout_time: normaliseTime(form.logout_time) || null,
      reason: form.reason,
    })
  }
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm p-6">
        <div className="flex justify-between items-start mb-4">
          <div>
            <h2 className="text-lg font-semibold">Request a correction</h2>
            <p className="text-sm text-slate-500">
              {date} · recorded {row.check_in || '—'} / {row.lunch || '—'} / {row.check_out || '—'}
            </p>
          </div>
          <button onClick={onClose} aria-label="Close"><X size={18} className="text-slate-400" /></button>
        </div>
        <form onSubmit={submit} className="space-y-3 text-sm">
          <div className="grid grid-cols-3 gap-3">
            <div><label className="label">Check-in</label><Time24Input value={form.login_time} onChange={set('login_time')} /></div>
            <div><label className="label">Lunch</label><Time24Input value={form.lunch_time} onChange={set('lunch_time')} /></div>
            <div><label className="label">Check-out</label><Time24Input value={form.logout_time} onChange={set('logout_time')} /></div>
          </div>
          <div>
            <label className="label" htmlFor="corr-reason">Why are the times wrong?</label>
            <textarea id="corr-reason" required minLength={5} maxLength={1000} rows={3} value={form.reason}
              onChange={(e) => set('reason')(e.target.value)} className="input"
              placeholder="e.g. The face camera was down when I left" />
          </div>
          <p className="text-xs text-slate-400 -mt-1">
            24-hour office time; leave a box empty for "no such punch". Your manager decides (HR if you have none).
          </p>
          <button type="submit" disabled={mutation.isPending}
            className="w-full bg-brand-600 text-white py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />} Send request
          </button>
        </form>
      </div>
    </div>
  )
}

const CORR_TONE = {
  pending: 'bg-amber-100 text-amber-700', approved: 'bg-green-100 text-green-700',
  rejected: 'bg-red-100 text-red-700', cancelled: 'bg-slate-100 text-slate-500',
}

/* Your own correction requests and what became of them. */
// Phase 7 A: cameras / machines that were offline that day (a missing punch may be the device's)
function DeviceOutages({ date }) {
  const { data = [] } = useQuery({ queryKey: ['outages', date], queryFn: () => api.get(`/api/devices/outages?day=${date}`).then((r) => r.data) })
  if (!data.length) return null
  const hm = (iso) => (iso ? new Date(`${iso}Z`).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false }) : 'now')
  return (
    <div className="rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-sm text-orange-800 space-y-0.5" data-testid="device-outages">
      {data.map((o) => (
        <p key={o.id} className="flex items-center gap-1.5"><CameraOff size={14} className="shrink-0" />
          {o.kind === 'camera' ? 'Camera' : 'Biometric machine'} <strong>{o.name}</strong> was offline {hm(o.started_at)}–{hm(o.ended_at)}: punches at its gate in that time may be missing.</p>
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
    onError: (e) => toast.error(errorDetail(e, 'Could not cancel')),
  })
  if (!data.length) return null
  const times = (c) => [c.login_time, c.lunch_time, c.logout_time].map((x) => x || '—').join(' / ')
  return (
    <div className="card p-4" data-testid="my-corrections">
      <h2 className="text-sm font-semibold text-slate-700 mb-2">My correction requests</h2>
      <ul className="divide-y divide-slate-50">
        {data.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
            <span className="w-28 font-medium text-slate-900">{c.date}</span>
            <span className="tabular-nums text-slate-700">{times(c)}</span>
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${CORR_TONE[c.status]}`}>{c.status}</span>
            {c.decision_note && <span className="text-xs text-slate-500">“{c.decision_note}”</span>}
            <span className="flex-1" />
            {c.status === 'pending' && (
              <button onClick={() => cancel.mutate(c.id)} className="text-xs font-medium text-slate-500 hover:text-red-600">Cancel</button>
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
  const [showModal, setShowModal] = useState(false)
  const [showLocations, setShowLocations] = useState(false)
  const [showHolidays, setShowHolidays] = useState(false)
  const [showKiosks, setShowKiosks] = useState(false)
  const [editing, setEditing] = useState(null)   // a daily-punches row
  const [open, setOpen] = useState({})            // employee_id -> punches expanded
  const [correcting, setCorrecting] = useState(null)  // your own daily-punches row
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
  const { data: report } = useQuery({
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
  const onLeave = c ? c.on_leave : countOf(LEAVE)
  const absent = c ? c.absent : countOf(['absent'])
  const notIn = c ? c.not_checked_in : countOf(['not_checked_in'])
  const total = data?.total ?? punches.length
  const pages = Math.max(1, Math.ceil(total / size))
  const isToday = date === todayStr()
  const showHijri = useHijri()

  const prettyDate = new Date(`${date}T00:00:00`).toLocaleDateString(undefined, {
    weekday: 'short', day: 'numeric', month: 'short', year: 'numeric',
  })

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="page-title">Attendance</h1>
          <p className="text-sm text-slate-500 mt-0.5">Daily punches: check-in, lunch, check-out and every punch with its location (24-hour, each office's local time)</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin && (
            <>
              <button onClick={() => setShowHolidays(true)}
                className="flex items-center gap-2 border border-slate-200 text-slate-700 hover:bg-slate-50 text-sm font-medium px-4 py-2 rounded-lg">
                <PartyPopper size={16} /> Holidays
              </button>
              <button onClick={() => setShowLocations(true)}
                className="flex items-center gap-2 border border-slate-200 text-slate-700 hover:bg-slate-50 text-sm font-medium px-4 py-2 rounded-lg">
                <MapPin size={16} /> Locations
              </button>
              <button onClick={() => setShowKiosks(true)}
                className="flex items-center gap-2 border border-slate-200 text-slate-700 hover:bg-slate-50 text-sm font-medium px-4 py-2 rounded-lg">
                <Tablet size={16} /> Kiosks
              </button>
            </>
          )}
          <Link to="/camera-log" data-testid="camera-log-link"
            className="flex items-center gap-2 border border-slate-200 text-slate-700 hover:bg-slate-50 text-sm font-medium px-4 py-2 rounded-lg">
            <ScanFace size={16} /> Camera log
          </Link>
          <Link to="/punch"
            className="flex items-center gap-2 border border-brand-600 text-brand-700 hover:bg-brand-50 text-sm font-medium px-4 py-2 rounded-lg">
            <Fingerprint size={16} /> Punch
          </Link>
          <button onClick={() => setShowModal(true)}
            className="flex items-center gap-2 bg-brand-600 hover:bg-brand-700 text-white text-sm font-medium px-4 py-2 rounded-lg">
            <Plus size={16} /> Log Attendance
          </button>
        </div>
      </div>

      {/* Date navigator + quick stats */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button onClick={() => setDate(shiftDay(date, -1))}
            className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50" title="Previous day">
            <ChevronLeft size={16} />
          </button>
          <div className="flex items-center gap-2 border border-slate-200 rounded-lg px-3 py-1.5">
            <CalendarDays size={15} className="text-slate-400" />
            <input type="date" value={date} max={todayStr()} onChange={(e) => setDate(e.target.value)}
              className="text-sm focus:outline-none" aria-label="Day" />
          </div>
          <button onClick={() => setDate(shiftDay(date, 1))} disabled={isToday}
            className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-40" title="Next day">
            <ChevronRight size={16} />
          </button>
          {!isToday && (
            <button onClick={() => setDate(todayStr())}
              className="text-sm text-brand-600 hover:text-brand-700 font-medium px-2">Today</button>
          )}
        </div>
        <div className="text-sm text-slate-500">
          <span className="font-medium text-slate-700">{prettyDate}{showHijri && <span className="ml-2 text-xs font-normal text-slate-500" data-testid="hijri-date">{hijri(date)}</span>}</span>
          <span className="mx-2">·</span>
          <span className="text-green-700 font-medium">{present} present</span>
          <span className="mx-2">·</span>
          <span className="text-amber-700 font-medium">{lateCount} late</span>
          <span className="mx-2">·</span>
          <span className="text-teal-700 font-medium">{onLeave} on leave</span>
          <span className="mx-2">·</span>
          <span className="text-red-700 font-medium">{absent} absent</span>
          {notIn > 0 && (<><span className="mx-2">·</span><span className="font-medium">{notIn} not checked in</span></>)}
        </div>
      </div>

      {/* Monthly summary */}
      <div className="card p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <h2 className="text-sm font-semibold text-slate-700">Monthly summary — {monthLabel}</h2>
          {user?.role === 'admin' && (
            <div className="flex flex-wrap items-center gap-2">
              <EmployeePick value={empId} onChange={(e) => setEmpId(e.target.value)} aria-label="Employee for the monthly summary"
                className="border border-slate-200 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500"
                searchClassName="border border-slate-200 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500"
                placeholder="Select employee…" optionLabel={(e) => e.name} />
            </div>
          )}
        </div>
        {!empId ? (
          <p className="text-sm text-slate-400">Select an employee to see their monthly summary.</p>
        ) : !report ? (
          <p className="text-sm text-slate-400">Loading…</p>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              <StatCard label="Present days" value={report.present_days} tone="green" />
              <StatCard label="Absent" value={report.absent_days} tone="red" />
              <StatCard label="Late" value={report.late_count} tone="amber" />
              <StatCard label="Half-days" value={report.half_days} tone="orange" />
              <StatCard label="Overtime" value={`${report.overtime_hours}h`} tone="indigo" />
              <StatCard label="Attendance" value={`${report.attendance_percentage}%`} tone="green" />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              <StatCard label="Sick leave" value={report.sick_leave_days ?? 0} tone="teal" />
              <StatCard label="Casual leave" value={report.casual_leave_days ?? 0} tone="teal" />
              <StatCard label="Paid leave" value={report.paid_leave_days ?? 0} tone="teal" />
              <StatCard label="Unpaid leave" value={report.unpaid_leave_days ?? 0} tone="red" />
              <StatCard label="Holidays" value={report.holiday_count} tone="purple" />
              <StatCard label="Working days" value={report.working_days} tone="gray" />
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
              <select id="att-site" data-testid="att-site" value={site} onChange={(e) => chooseSite(e.target.value)} className="input w-auto max-w-full">
                <option value="">All sites</option>
                {sites.map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
              </select>
            </>
          )}
          <label className="sr-only" htmlFor="att-status">Status</label>
          <select id="att-status" data-testid="att-status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input w-auto">
            <option value="">Everyone</option>
            <option value="present">Present</option>
            <option value="late">Late</option>
            <option value="on_leave">On leave</option>
            <option value="absent">Absent</option>
            <option value="not_checked_in">Not checked in</option>
          </select>
          <input type="search" aria-label="Search people on this day" placeholder="Search by name, email or code" value={search}
            onChange={(e) => setSearch(e.target.value)} className="input w-auto flex-1 min-w-[12rem]" data-testid="att-search" />
        </div>
      )}

      {isLoading || waitForSites ? <LoadingSpinner /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="table-head">
              <tr>
                {['Employee', 'Location', 'Shift', 'Check-in', 'Lunch', 'Check-out', 'Punches', 'Status', ''].map((h) => (
                  <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {punches.map((p) => (
                <Fragment key={p.employee_id}>
                <tr className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{p.name || `Employee #${p.employee_id}`}</div>
                    <div className="text-xs text-slate-500">{p.email || `ID: ${p.employee_id}`}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="text-slate-700">{p.location || '—'}</div>
                    <div className="text-xs text-slate-400">{p.timezone}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="text-slate-700">{p.shift || '—'}</div>
                    <div className="text-xs text-slate-400 tabular-nums">{p.shift_hours}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{p.check_in || '—'}</td>
                  <td className="px-4 py-3 text-slate-700">{p.lunch || '—'}</td>
                  <td className="px-4 py-3 text-slate-700">{p.check_out || '—'}</td>
                  <td className="px-4 py-3">
                    {p.punches?.length ? (
                      <button onClick={() => setOpen((o) => ({ ...o, [p.employee_id]: !o[p.employee_id] }))}
                        data-testid={`punches-${p.employee_id}`} aria-expanded={!!open[p.employee_id]}
                        className="flex items-center gap-1 text-sm text-brand-700 hover:text-brand-800 whitespace-nowrap">
                        {p.punches.length} {p.punches.length === 1 ? 'punch' : 'punches'}
                        <ChevronDown size={14} className={open[p.employee_id] ? 'rotate-180' : ''} />
                      </button>
                    ) : <span className="text-slate-300">—</span>}
                    {p.worked_minutes != null && <div className="text-xs text-slate-400 mt-0.5">worked {hm(p.worked_minutes)}</div>}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={p.status} />
                    {p.half_leave && (
                      <span className="ml-1 inline-block px-2 py-0.5 rounded-full text-xs font-medium bg-cyan-50 text-cyan-700"
                        data-testid={`half-leave-${p.employee_id}`} title={`${statusLabel(p.leave)}, ${p.half_leave} half`}>
                        ½ leave ({p.half_leave} half)
                      </span>
                    )}
                    {p.flagged && (
                      <span className="ml-1 inline-block px-2 py-0.5 rounded-full text-xs font-medium bg-red-100 text-red-700"
                        data-testid={`flagged-${p.employee_id}`} title={p.punches.filter((x) => x.flagged).map((x) => `${x.time} ${x.flag_reason}`).join(' · ')}>
                        Flagged
                      </span>
                    )}
                    {p.holiday && p.status === 'holiday' && <div className="text-xs text-slate-400 mt-0.5">{p.holiday}</div>}
                    {p.leave_conflict && (
                      <div className="flex items-center gap-1 text-xs text-amber-700 mt-0.5" title="Checked in on a day of approved leave — cancel the leave to restore the balance">
                        <AlertTriangle size={12} /> On approved {statusLabel(p.leave).toLowerCase()}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right whitespace-nowrap">
                    {p.locked ? (
                      <span className="inline-flex p-1.5 text-slate-400" title="This month is signed off. HR can reopen it."
                        data-testid={`locked-${p.employee_id}`}><Lock size={15} /></span>
                    ) : p.status !== 'upcoming' && (
                      <>
                        {p.employee_id === user?.id && (
                          <button onClick={() => setCorrecting(p)} title="Request a correction" aria-label="Request a correction"
                            className="p-1.5 rounded-md text-slate-400 hover:text-brand-700 hover:bg-brand-50">
                            <FilePen size={15} />
                          </button>
                        )}
                        {isAdmin && (
                          <button onClick={() => setEditing(p)} title="Edit times"
                            className="p-1.5 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100">
                            <Pencil size={15} />
                          </button>
                        )}
                      </>
                    )}
                  </td>
                </tr>
                {open[p.employee_id] && p.punches?.length > 0 && (
                  <tr className="bg-slate-50/60">
                    <td colSpan={9} className="px-4 py-3"><PunchTimeline punches={p.punches} /></td>
                  </tr>
                )}
                </Fragment>
              ))}
              {punches.length === 0 && (
                <tr><td colSpan={9} className="text-center py-12 text-slate-400">
                  <Clock size={32} className="mx-auto mb-2 opacity-30" />
                  No attendance for this day
                </td></tr>
              )}
            </tbody>
          </table>
          {isAdmin && total > size && (
            <div className="flex items-center justify-between gap-2 px-4 py-2 border-t border-slate-100 text-sm text-slate-600" data-testid="att-pages">
              <span>{(page - 1) * size + 1}–{Math.min(page * size, total)} of {total.toLocaleString()}</span>
              <span className="flex gap-2">
                <button type="button" className="btn-secondary px-3 py-1" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                <button type="button" className="btn-secondary px-3 py-1" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
              </span>
            </div>
          )}
        </div>
      )}

      {showModal && <LogModal defaultDate={date} onClose={() => setShowModal(false)} />}
      {showLocations && <LocationsModal onClose={() => setShowLocations(false)} />}
      {showHolidays && <HolidaysModal onClose={() => setShowHolidays(false)} />}
      {showKiosks && <KiosksModal onClose={() => setShowKiosks(false)} />}
      {editing && <EditDayModal row={editing} date={date} onClose={() => setEditing(null)} />}
      {correcting && <CorrectionModal row={correcting} date={date} onClose={() => setCorrecting(null)} />}
    </div>
  )
}
