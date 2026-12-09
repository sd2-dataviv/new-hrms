import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MapPinned, Users, Route, ClipboardList, MapPin, UserCog, Settings2, Download, LocateFixed, Loader2, Plus, Radar, BellRing, Shapes, Play, Pause, Check } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmployeePick from '../components/EmployeePick'
import EmptyState from '../components/EmptyState'
import { splitErrors } from '../components/expenseCommon'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { downloadFile } from '../components/taxCommon'
import { FieldMap } from '../components/fieldCommon'

// a UTC time as this browser's calendar day (YYYY-MM-DD), not UTC's
const localDay = (utc) => (utc ? new Date(utc).toLocaleDateString('en-CA') : '')

/* Roadmap 34 I1 + 35 C: field staff for managers and HR. /field/team
 *   Live (map every 30 s), Alerts, Last seen (the team's latest location, on duty or not), Day map (one person's route, visits and km),
 *   Visits (a report, Excel), and for HR: Places, Field staff (who is on) and Settings.
 * Opening someone's route, the last-seen list or the visits report is written to the audit log. */

const todayIso = () => new Date().toLocaleDateString('en-CA')
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toLocaleDateString('en-CA') }
const ago = (m) => (m == null ? '' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`)
const VEHICLES = { car: 'Car', two_wheeler: 'Two-wheeler' }
const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
// services/field.py _coords: -90..90, -180..180, not 0,0
const coordProblem = (lat, lng) => {
  const a = Number(lat); const b = Number(lng)
  if (lat === '' || lng === '' || !Number.isFinite(a) || !Number.isFinite(b) || a < -90 || a > 90 || b < -180 || b > 180 || (a === 0 && b === 0)) {
    return 'Latitude -90 to 90 and longitude -180 to 180 (or click the map)'
  }
  return ''
}
const NO_STAFF = <div className="card"><EmptyState icon={Users} title="No Field Staff Yet" text="No field staff in your team yet. HR turns field visits on for a person." /></div>

function AuditNote() {
  return <p className="text-xs text-slate-500">Opening a person's route is recorded in the audit log. Use it for work only.</p>
}

function LastSeen({ data, onOpen, onRefresh, refreshing }) {
  const people = data.people
  const marks = useMemo(() => people.filter((p) => p.last).map((p) => ({ lat: p.last.lat, lng: p.last.lng, label: `${p.employee.name} · ${p.last.time}` })), [people])
  if (!people.length) return NO_STAFF
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <AuditNote /><span className="flex-1" />
        <button type="button" className="btn-secondary text-xs" onClick={onRefresh} disabled={refreshing}>
          {refreshing && <Loader2 size={13} className="animate-spin" aria-hidden="true" />} Refresh
        </button>
      </div>
      <FieldMap people={marks} tileUrl={data.settings.tile_url} attribution={data.settings.tile_attribution} className="h-72" testId="field-team-map" />
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full text-sm" data-testid="field-last-seen">
          <thead className="bg-slate-50 text-start text-xs text-slate-500">
            <tr><th className="p-2 text-start">Person</th><th className="p-2 text-start">Now</th><th className="p-2 text-start">Last Seen</th>
              <th className="p-2 text-start">Visit</th><th className="p-2 text-end">Km Today</th><th className="p-2 text-end">Visits</th><th className="p-2" /></tr>
          </thead>
          <tbody>
            {people.map((p) => (
              <tr key={p.employee.id} className="border-t border-slate-100">
                <td className="p-2 font-medium text-slate-900 max-w-[14rem] truncate" title={p.employee.name}>{p.employee.name}<span className="block text-xs text-slate-400">{p.employee.code}</span></td>
                <td className="p-2">
                  {!p.consent ? <span className="text-amber-700">Not agreed yet</span>
                    : p.on_duty ? <span className="text-emerald-700">On duty</span> : <span className="text-slate-500">Off duty</span>}
                </td>
                <td className="p-2 text-slate-700">{p.last ? <>{p.last.day === p.today ? p.last.time : `${p.last.day} ${p.last.time}`} <span className="text-xs text-slate-400">({ago(p.last.minutes_ago)}, ±{Math.round(p.last.accuracy)} m)</span></> : '—'}</td>
                <td className="p-2 text-slate-700">{p.open_visit ? `${p.open_visit.place} since ${p.open_visit.since}` : '—'}</td>
                <td className="p-2 text-end tabular-nums">{p.km_today}</td>
                <td className="p-2 text-end tabular-nums">{p.visits_today}</td>
                <td className="p-2 text-end"><button type="button" className="btn-secondary text-xs" onClick={() => onOpen(p.employee.id)}>Day Map</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const toRad = (d) => (d * Math.PI) / 180
const meters = (a, b) => {
  const x = Math.sin(toRad(b.lat - a.lat) / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(toRad(b.lng - a.lng) / 2) ** 2
  return 2 * 6371000 * Math.asin(Math.sqrt(x))
}
const SPEEDS = [1, 10, 60]

/* 35 C: play the day back. The slider is the time; speed = minutes of the day per second. */
function Replay({ data, settings }) {
  const pts = data.points
  const times = useMemo(() => pts.map((p) => Date.parse(p.at)), [pts])
  const first = times[0]
  const last = times[times.length - 1]
  const [pos, setPos] = useState(last)
  const [speed, setSpeed] = useState(10)
  const [playing, setPlaying] = useState(false)
  useEffect(() => { setPos(last); setPlaying(false) }, [last])
  useEffect(() => {
    if (!playing) return undefined
    const timer = setInterval(() => setPos((x) => {
      const next = x + speed * 60_000 * 0.25
      if (next >= last) { setPlaying(false); return last }
      return next
    }), 250)
    return () => clearInterval(timer)
  }, [playing, speed, last])
  let idx = 0
  while (idx + 1 < times.length && times[idx + 1] <= pos) idx += 1
  const shown = useMemo(() => pts.slice(0, idx + 1), [pts, idx])
  const km = useMemo(() => {
    let m = 0
    for (let i = 1; i < shown.length; i += 1) m += meters(shown[i - 1], shown[i])
    return (m / 1000).toFixed(1)
  }, [shown])
  const at = pts[idx]
  const clock = new Date(pos).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', timeZone: data.timezone })
  return (
    <div className="space-y-3">
      <div className="card p-3 flex flex-wrap items-center gap-3" data-testid="field-replay">
        <button type="button" className="btn-secondary" aria-label={playing ? 'Pause' : 'Play'} data-testid="field-replay-play"
          onClick={() => { if (pos >= last) setPos(first); setPlaying((x) => !x) }}>
          {playing ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
        </button>
        <input type="range" className="flex-1 min-w-0 sm:min-w-[10rem]" min={first} max={last} step={60_000} value={pos}
          aria-label="Time of day" onChange={(e) => { setPlaying(false); setPos(Number(e.target.value)) }} data-testid="field-replay-slider" />
        <span className="tabular-nums text-sm font-medium text-slate-800 w-14" data-testid="field-replay-time">{clock}</span>
        <span className="tabular-nums text-sm text-slate-600" data-testid="field-replay-km">{km} km so far</span>
        <div className="flex gap-1" role="group" aria-label="Speed">
          {SPEEDS.map((n) => (
            <button key={n} type="button" aria-pressed={speed === n} title={`${n} min of the day per second`}
              className={`rounded px-2 py-1 text-xs border ${speed === n ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-300 text-slate-600'}`}
              onClick={() => setSpeed(n)}>{n}×</button>
          ))}
        </div>
      </div>
      <FieldMap points={shown} visits={data.visits} stops={data.stops} cursor={at ? { lat: at.lat, lng: at.lng } : null} keepView
        tileUrl={settings.tile_url} attribution={settings.tile_attribution} className="h-96" />
    </div>
  )
}

function DayMap({ people, settings, who, setWho }) {
  const [day, setDay] = useState(todayIso())
  const q = useQuery({
    queryKey: ['field-day', who, day],
    queryFn: () => api.get('/api/field/day', { params: { employee_id: who, day } }).then((r) => r.data),
    enabled: !!who,
    refetchOnWindowFocus: false,
  })
  const d = q.data
  return (
    <div className="space-y-3">
      <AuditNote />
      <div className="card p-3 flex flex-wrap items-end gap-3">
        <div className="min-w-0 sm:min-w-[12rem]"><label htmlFor="fd-who" className="label">Person</label>
          <select id="fd-who" className="input" value={who || ''} onChange={(e) => setWho(Number(e.target.value) || null)} data-testid="field-day-who">
            <option value="">Choose…</option>
            {people.map((p) => <option key={p.employee.id} value={p.employee.id}>{p.employee.name}</option>)}
          </select></div>
        <div><label htmlFor="fd-day" className="label">Day</label>
          <input id="fd-day" type="date" className="input" value={day} max={todayIso()} onChange={(e) => setDay(e.target.value)} /></div>
        {d && <p className="text-sm text-slate-700 pb-2" data-testid="field-day-km">{d.km} km · {d.points.length} points · {d.visits.length} visits · {d.stops?.length || 0} stops</p>}
      </div>
      {q.isError && <LoadError error={q.error} onRetry={q.refetch} />}
      {who && d && d.points.length > 1 && <Replay data={d} settings={settings} />}
      {who && (!d || d.points.length <= 1) && <FieldMap points={d?.points || []} visits={d?.visits || []} tileUrl={settings.tile_url} attribution={settings.tile_attribution} className="h-96" />}
      {d?.stops?.length > 0 && (
        <div className="card p-3 text-sm" data-testid="field-day-stops">
          <h3 className="font-medium text-slate-800 mb-1">Stops (10 Min or More in One Spot)</h3>
          <ul className="space-y-0.5 text-slate-700">{d.stops.map((st) => <li key={st.from} className="tabular-nums">{st.start}–{st.end} · {st.minutes} min</li>)}</ul>
        </div>
      )}
      {d?.alerts?.length > 0 && <AlertTable rows={d.alerts} showWho={false} />}
      {d?.visits?.length > 0 && <VisitTable rows={d.visits} showWho={false} />}
    </div>
  )
}

function VisitPhoto({ v }) {
  const [busy, setBusy] = useState(false)
  if (!v.photo) return null
  const open = async () => {
    setBusy(true)
    try {
      const r = await api.get(v.photo, { responseType: 'blob' })
      window.open(URL.createObjectURL(r.data), '_blank', 'noopener')
    } catch (e) { toast.error(errorText(e, 'Could not open the photo')) } finally { setBusy(false) }
  }
  return <button type="button" className="text-brand-700 hover:underline text-xs" onClick={open} disabled={busy}>{busy ? '…' : 'Photo'}</button>
}

function VisitTable({ rows, showWho = true }) {
  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-full text-sm" data-testid="field-visits-table">
        <thead className="bg-slate-50 text-xs text-slate-500">
          <tr>{showWho && <th className="p-2 text-start">Person</th>}<th className="p-2 text-start">Date</th><th className="p-2 text-start">Place</th>
            <th className="p-2 text-start">Time</th><th className="p-2 text-start">At the Place</th><th className="p-2 text-start">Note</th><th className="p-2" /></tr>
        </thead>
        <tbody>
          {rows.map((v) => (
            <tr key={v.id} className="border-t border-slate-100 align-top">
              {showWho && <td className="p-2 font-medium text-slate-900 max-w-[12rem] truncate" title={v.employee?.name}>{v.employee?.name}</td>}
              <td className="p-2 tabular-nums">{v.day}</td>
              <td className="p-2 max-w-[16rem] [overflow-wrap:anywhere]">{v.place}{v.address && <span className="block text-xs text-slate-400">{v.address}</span>}</td>
              <td className="p-2 tabular-nums">{v.start}–{v.end || (v.status === 'open' ? 'now' : '?')}{v.end && v.minutes != null && <span className="text-xs text-slate-400"> ({v.minutes} min)</span>}</td>
              <td className="p-2">{v.at_place == null ? '—' : v.at_place ? 'Yes' : <span className="text-amber-700">No ({Math.round(v.distance_m)} m away)</span>}</td>
              <td className="p-2 text-slate-700 max-w-[16rem] [overflow-wrap:anywhere]">{v.note || ''}</td>
              <td className="p-2"><VisitPhoto v={v} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Visits({ people }) {
  const [start, setStart] = useState(daysAgo(7))
  const [end, setEnd] = useState(todayIso())
  const [who, setWho] = useState('')
  const params = { start, end, employee_id: who || undefined }
  // the server: up to a year, start before end
  const yearAfter = start ? (() => { const d = new Date(`${start}T00:00:00`); d.setFullYear(d.getFullYear() + 1); return d.toLocaleDateString('en-CA') })() : undefined
  const errs = checkForm({ start, end }, {
    start: { required: true, label: 'From' },
    end: { required: true, label: 'To', minDate: start || undefined, minDateText: 'The end is before the start', maxDate: yearAfter, maxDateText: 'Choose up to a year' },
  })
  const ok = !Object.keys(errs).length
  const q = useQuery({ queryKey: ['field-visits', params], enabled: ok, queryFn: () => api.get('/api/field/visits', { params }).then((r) => r.data) })
  const download = async () => {
    const msg = await downloadFile('/api/field/visits.xlsx', params, `field_visits_${start}_${end}.xlsx`)
    if (msg) toast.error(msg)
  }
  return (
    <div className="space-y-3">
      <div className="card p-3 flex flex-wrap items-end gap-3">
        <div><label htmlFor="fv-start" className="label">From</label><input id="fv-start" type="date" className="input" value={start} onChange={(e) => setStart(e.target.value)} {...invalidProps('fv-start', errs.start)} /><Msg id="fv-start" text={errs.start} /></div>
        <div><label htmlFor="fv-end" className="label">To</label><input id="fv-end" type="date" className="input" min={start} value={end} onChange={(e) => setEnd(e.target.value)} {...invalidProps('fv-end', errs.end)} /><Msg id="fv-end" text={errs.end} /></div>
        <div className="min-w-0 sm:min-w-[12rem]"><label htmlFor="fv-who" className="label">Person</label>
          <select id="fv-who" className="input" value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">Everyone</option>
            {people.map((p) => <option key={p.employee.id} value={p.employee.id}>{p.employee.name}</option>)}
          </select></div>
        <button type="button" className="btn-secondary" onClick={download} disabled={!ok} data-testid="field-visits-xlsx"><Download size={14} aria-hidden="true" /> Excel</button>
      </div>
      {!ok ? null : q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} />
        : q.data.length ? <VisitTable rows={q.data} /> : <div className="card"><EmptyState icon={ClipboardList} title="No Visits in These Dates" text="Change the dates or the person to see more." compact /></div>}
    </div>
  )
}

function Places({ settings }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['field-places', 'all'], queryFn: () => api.get('/api/field/places', { params: { all: true } }).then((r) => r.data) })
  const blank = { name: '', address: '', latitude: '', longitude: '', radius_m: 150 }
  const [f, setF] = useState(blank)
  const [editing, setEditing] = useState(null)
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (body) => (body.id ? api.put(`/api/field/places/${body.id}`, body) : api.post('/api/field/places', body)).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); setF(blank); setEditing(null); setErrors({}); qc.invalidateQueries({ queryKey: ['field-places'] }) },
    onError: (e) => { const r = splitErrors(e, ['name', 'address', 'latitude', 'longitude', 'radius_m'], 'Could not save the place'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const here = () => navigator.geolocation?.getCurrentPosition(
    (p) => setF((x) => ({ ...x, latitude: p.coords.latitude.toFixed(6), longitude: p.coords.longitude.toFixed(6) })),
    () => toast.error('Could not read your location'), { enableHighAccuracy: true, timeout: 20_000 })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      name: { required: true, label: 'Name', min: 2, max: 150 }, address: { max: 300 },
      radius_m: { required: true, label: 'Radius', integer: true, minNum: 20, maxNum: 5000 },
    })
    const c = coordProblem(f.latitude, f.longitude)
    if (c) errs.latitude = c
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate({ ...(editing ? { id: editing } : {}), name: f.name, address: f.address, latitude: Number(f.latitude), longitude: Number(f.longitude), radius_m: Number(f.radius_m) })
  }
  const rows = q.data || []
  const draft = f.latitude !== '' && f.longitude !== '' ? [{ id: 'new', name: f.name || 'New place', latitude: Number(f.latitude), longitude: Number(f.longitude), radius_m: Number(f.radius_m) || 150 }] : []
  return (
    <div className="space-y-3">
      <form className="card p-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-6 items-start" onSubmit={submit} noValidate data-testid="field-place-form">
        <div className="lg:col-span-2"><label htmlFor="fp-name" className="label label-req">Name</label><input id="fp-name" className="input" value={f.name} onChange={set('name')} maxLength={150} {...invalidProps('fp-name', errors.name)} /><Msg id="fp-name" text={errors.name} /></div>
        <div className="lg:col-span-4"><label htmlFor="fp-address" className="label">Address</label><input id="fp-address" className="input" value={f.address} onChange={set('address')} maxLength={300} {...invalidProps('fp-address', errors.address)} /><Msg id="fp-address" text={errors.address} /></div>
        <div><label htmlFor="fp-lat" className="label label-req">Latitude</label><input id="fp-lat" className="input" dir="ltr" inputMode="decimal" value={f.latitude} onChange={set('latitude')} {...invalidProps('fp-lat', errors.latitude)} /><Msg id="fp-lat" text={errors.latitude} /></div>
        <div><label htmlFor="fp-lng" className="label label-req">Longitude</label><input id="fp-lng" className="input" dir="ltr" inputMode="decimal" value={f.longitude} onChange={(e) => { set('longitude')(e); setErrors((er) => ({ ...er, latitude: undefined })) }} {...invalidProps('fp-lng', errors.longitude)} /><Msg id="fp-lng" text={errors.longitude} /></div>
        <div><label htmlFor="fp-radius" className="label label-req">Radius (m)</label><input id="fp-radius" type="number" min={20} max={5000} step={1} inputMode="numeric" className="input" value={f.radius_m} onChange={set('radius_m')} {...invalidProps('fp-radius', errors.radius_m)} /><Msg id="fp-radius" text={errors.radius_m} /></div>
        <button type="button" className="btn-secondary lg:mt-6" onClick={here}><LocateFixed size={14} aria-hidden="true" /> My Location</button>
        <button type="submit" className="btn-primary lg:mt-6" disabled={save.isPending}>{save.isPending ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} {save.isPending ? 'Saving…' : editing ? 'Save' : 'Add Place'}</button>
        {editing && <button type="button" className="btn-secondary lg:mt-6" onClick={() => { setEditing(null); setF(blank); setErrors({}) }}>Cancel</button>}
        <p className="sm:col-span-2 lg:col-span-6 text-xs text-slate-500">Click the map to set the location.</p>
      </form>
      <FieldMap places={[...rows.filter((p) => p.is_active), ...draft]} tileUrl={settings.tile_url} attribution={settings.tile_attribution} className="h-72"
        onPick={({ lat, lng }) => { setF((x) => ({ ...x, latitude: String(lat), longitude: String(lng) })); setErrors((er) => ({ ...er, latitude: undefined })) }} testId="field-places-map" />
      {q.isLoading ? <LoadingSpinner /> : !rows.length ? <div className="card"><EmptyState icon={MapPin} title="No Places Yet" text="Add the customers and sites your field staff visit." compact /></div> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm" data-testid="field-places">
            <thead className="bg-slate-50 text-xs text-slate-500"><tr><th className="p-2 text-start">Place</th><th className="p-2 text-start">Radius</th><th className="p-2 text-start">Added</th><th className="p-2" /></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id} className={`border-t border-slate-100 ${p.is_active ? '' : 'is-off'}`}>
                  <td className="p-2 font-medium text-slate-900 max-w-[18rem] [overflow-wrap:anywhere]">{p.name}{p.address && <span className="block text-xs text-slate-400">{p.address}</span>}</td>
                  <td className="p-2 tabular-nums">{p.radius_m} m</td>
                  <td className="p-2 text-xs text-slate-500">{p.source === 'spot' ? 'On the spot' : 'HR'}</td>
                  <td className="p-2 text-end space-x-2 whitespace-nowrap">
                    <button type="button" className="btn-secondary text-xs" onClick={() => { setEditing(p.id); setErrors({}); setF({ name: p.name, address: p.address || '', latitude: String(p.latitude), longitude: String(p.longitude), radius_m: p.radius_m }) }}>Edit</button>
                    <button type="button" className="btn-secondary text-xs" disabled={save.isPending} onClick={() => save.mutate({ id: p.id, is_active: !p.is_active })}>{p.is_active ? 'Stop Using' : 'Use Again'}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

const STATES = {
  now: ['Location now', '#00b894'], recent: ['A few minutes old', '#f2a600'], stale: ['No location', '#ec4647'], off: ['Off duty', '#94a3b8'],
}
const KINDS = { out_of_area: 'Out of the work area', no_location: 'No location', long_stop: 'Long stop', mock: 'Fake location', stopped: 'Turned location off', arrived: 'Arrived', left: 'Left' }

function Live({ onOpen }) {
  const first = useRef(true)
  const q = useQuery({
    queryKey: ['field-live'],
    queryFn: () => {
      const refresh = !first.current
      first.current = false
      return api.get('/api/field/live', { params: refresh ? { refresh: 1 } : {} }).then((r) => r.data)
    },
    refetchInterval: 30_000,
    refetchOnWindowFocus: false,
  })
  const zones = useQuery({ queryKey: ['field-zones'], queryFn: () => api.get('/api/field/zones').then((r) => r.data), retry: false })
  const [find, setFind] = useState('')
  const [only, setOnly] = useState('')
  const people = useMemo(() => (q.data?.people || []).filter((p) => (!only || p.state === only)
    && (!find || `${p.name} ${p.code || ''}`.toLowerCase().includes(find.toLowerCase()))), [q.data, only, find])
  const marks = useMemo(() => people.filter((p) => p.last).map((p) => ({
    lat: p.last.lat, lng: p.last.lng, color: STATES[p.state][1], label: `${p.name} · ${STATES[p.state][0]} · ${p.last.time}${p.last.mock ? ' · fake?' : ''}`,
  })), [people])
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const d = q.data
  if (!d.people.length) return NO_STAFF
  return (
    <div className="space-y-3" data-testid="field-live">
      <div className="flex flex-wrap items-center gap-2">
        {Object.entries(STATES).map(([k, [label, color]]) => (
          <button key={k} type="button" aria-pressed={only === k} onClick={() => setOnly(only === k ? '' : k)} data-testid={`field-live-count-${k}`}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs ${only === k ? 'border-slate-800 bg-slate-800 text-white' : 'border-slate-300 text-slate-700'}`}>
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: color }} aria-hidden="true" /> {label}: {d.counts[k]}
          </button>
        ))}
        <span className="flex-1" />
        <span className="text-xs text-slate-500">{q.isFetching ? 'Updating…' : 'Updates every 30 s'}</span>
      </div>
      <div className="grid gap-3 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <FieldMap people={marks} zones={(zones.data || []).filter((z) => z.is_active)} keepView tileUrl={d.settings.tile_url}
            attribution={d.settings.tile_attribution} className="h-[28rem]" testId="field-live-map" />
        </div>
        <div className="card p-2 flex flex-col max-h-[28rem] min-w-0">
          <input className="input mb-2" placeholder="Find a person" aria-label="Find a person" value={find} onChange={(e) => setFind(e.target.value)} data-testid="field-live-find" />
          <ul className="overflow-y-auto divide-y divide-slate-100 text-sm" data-testid="field-live-list">
            {people.map((p) => (
              <li key={p.id} className="py-2 px-1 flex items-start gap-2">
                <span className="mt-1.5 h-2.5 w-2.5 rounded-full shrink-0" style={{ background: STATES[p.state][1] }} aria-hidden="true" />
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-slate-900 truncate">{p.name}</p>
                  <p className="text-xs text-slate-500">{STATES[p.state][0]}{p.minutes_ago != null && p.state !== 'off' ? ` · ${ago(p.minutes_ago)}` : ''}{p.background ? ' · phone app' : ''} · {p.km_today} km</p>
                  {p.open_visit && <p className="text-xs text-emerald-700">At {p.open_visit.place} since {p.open_visit.since}</p>}
                  {p.alert && <p className={`text-xs ${p.alert.open ? 'text-red-700' : 'text-slate-500'}`}>{p.alert.label} {p.alert.time}{p.alert.place ? ` · ${p.alert.place}` : ''}</p>}
                </div>
                <button type="button" className="btn-secondary text-xs" onClick={() => onOpen(p.id)}>Day</button>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <AuditNote />
    </div>
  )
}

function AlertTable({ rows, showWho = true, onSeen }) {
  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-full text-sm" data-testid="field-alerts">
        <thead className="bg-slate-50 text-xs text-slate-500">
          <tr>{showWho && <th className="p-2 text-start">Person</th>}<th className="p-2 text-start">When</th><th className="p-2 text-start">Alert</th>
            <th className="p-2 text-start">Where</th><th className="p-2 text-end">Minutes</th>{onSeen && <th className="p-2" />}</tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id} className="border-t border-slate-100 align-top">
              {showWho && <td className="p-2 font-medium text-slate-900 max-w-[12rem] truncate" title={a.employee?.name}>{a.employee?.name}</td>}
              <td className="p-2 tabular-nums whitespace-nowrap">{showWho && `${a.day} `}{a.time}{a.ended ? `–${a.ended}` : a.open ? '–now' : ''}</td>
              <td className={`p-2 ${['arrived', 'left'].includes(a.kind) ? 'text-slate-700' : 'text-red-700 font-medium'}`}>{a.label}{a.detail && <span className="block text-xs font-normal text-slate-500">{a.detail}</span>}</td>
              <td className="p-2 text-slate-700">{a.place || (a.lat != null ? `${a.lat.toFixed(4)}, ${a.lng.toFixed(4)}` : '—')}</td>
              <td className="p-2 text-end tabular-nums">{a.minutes ?? ''}</td>
              {onSeen && (
                <td className="p-2 text-end">
                  {a.seen ? <span className="text-xs text-slate-400">Seen</span>
                    : !['arrived', 'left'].includes(a.kind) && <button type="button" className="btn-secondary text-xs" onClick={() => onSeen(a.id)} data-testid={`field-alert-seen-${a.id}`}><Check size={12} aria-hidden="true" /> OK, Seen</button>}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Alerts({ people }) {
  const qc = useQueryClient()
  const [day, setDay] = useState('')
  const [who, setWho] = useState('')
  const [kind, setKind] = useState('')
  const [unseen, setUnseen] = useState(false)
  const params = { day: day || undefined, employee_id: who || undefined, kind: kind || undefined, unseen: unseen || undefined }
  const q = useQuery({ queryKey: ['field-alerts', params], queryFn: () => api.get('/api/field/alerts', { params }).then((r) => r.data), refetchInterval: 60_000 })
  const seen = useMutation({
    mutationFn: (id) => api.post(`/api/field/alerts/${id}/seen`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['field-alerts'] }); qc.invalidateQueries({ queryKey: ['field-live'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not mark the alert seen')),
  })
  return (
    <div className="space-y-3">
      <div className="card p-3 flex flex-wrap items-end gap-3">
        <div><label htmlFor="fa-day" className="label">Day</label><input id="fa-day" type="date" className="input" value={day} max={todayIso()} onChange={(e) => setDay(e.target.value)} /></div>
        <div className="min-w-0 sm:min-w-[12rem]"><label htmlFor="fa-who" className="label">Person</label>
          <select id="fa-who" className="input" value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">Everyone</option>
            {people.map((p) => <option key={p.employee.id} value={p.employee.id}>{p.employee.name}</option>)}
          </select></div>
        <div><label htmlFor="fa-kind" className="label">Alert</label>
          <select id="fa-kind" className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All</option>{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select></div>
        <label className="flex items-center gap-2 text-sm pb-2"><input type="checkbox" checked={unseen} onChange={(e) => setUnseen(e.target.checked)} data-testid="field-alerts-unseen" /> Only not seen yet</label>
        <p className="w-full text-xs text-slate-500">Managers get a notification for out of area, no location, a long stop, a fake location and location turned off. Arrived and left are listed here only.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} />
        : q.data.length ? <AlertTable rows={q.data} onSeen={(id) => seen.mutate(id)} /> : <div className="card"><EmptyState icon={BellRing} title="No Alerts" text="Out of area, no location, long stops and fake locations show here." testid="field-alerts-none" compact /></div>}
    </div>
  )
}

function Zones({ settings }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['field-zones'], queryFn: () => api.get('/api/field/zones').then((r) => r.data) })
  const blank = { name: '', latitude: '', longitude: '', radius_km: 5 }
  const [f, setF] = useState(blank)
  const [editing, setEditing] = useState(null)
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: ({ id, ...body }) => (id ? api.put(`/api/field/zones/${id}`, body) : api.post('/api/field/zones', body)).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); setF(blank); setEditing(null); setErrors({}); qc.invalidateQueries({ queryKey: ['field-zones'] }) },
    onError: (e) => {
      const r = splitErrors(e, ['name', 'latitude', 'radius_m'], 'Could not save the work area')
      setErrors({ ...r.fields, ...(r.fields.radius_m ? { radius_km: r.fields.radius_m } : {}) }); toast.error(r.toast); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    // services/field_live.py save_zone: a name, a centre, 100 m to 200 km
    const errs = checkForm(f, { name: { required: true, label: 'Work area', max: 120 }, radius_km: { required: true, label: 'Radius', minNum: 0.1, maxNum: 200 } })
    const c = coordProblem(f.latitude, f.longitude)
    if (c) errs.latitude = c
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate({ ...(editing ? { id: editing } : {}), name: f.name, latitude: Number(f.latitude), longitude: Number(f.longitude), radius_m: Math.round(Number(f.radius_km) * 1000) })
  }
  const rows = q.data || []
  const draft = f.latitude !== '' && f.longitude !== '' ? [{ id: 'new', name: f.name || 'New area', latitude: Number(f.latitude), longitude: Number(f.longitude), radius_m: Math.round(Number(f.radius_km) * 1000) || 1000 }] : []
  return (
    <div className="space-y-3">
      <form className="card p-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-6 items-start" onSubmit={submit} noValidate data-testid="field-zone-form">
        <div className="lg:col-span-2"><label htmlFor="fz-name" className="label label-req">Work area</label><input id="fz-name" className="input" value={f.name} onChange={set('name')} maxLength={120} placeholder="e.g. Pune city" {...invalidProps('fz-name', errors.name)} /><Msg id="fz-name" text={errors.name} /></div>
        <div><label htmlFor="fz-lat" className="label label-req">Centre latitude</label><input id="fz-lat" className="input" dir="ltr" inputMode="decimal" value={f.latitude} onChange={set('latitude')} {...invalidProps('fz-lat', errors.latitude)} /><Msg id="fz-lat" text={errors.latitude} /></div>
        <div><label htmlFor="fz-lng" className="label label-req">Centre longitude</label><input id="fz-lng" className="input" dir="ltr" inputMode="decimal" value={f.longitude} onChange={(e) => { set('longitude')(e); setErrors((er) => ({ ...er, latitude: undefined })) }} /></div>
        <div><label htmlFor="fz-radius" className="label label-req">Radius (km)</label><input id="fz-radius" type="number" min={0.1} max={200} step="any" inputMode="decimal" className="input" value={f.radius_km} onChange={set('radius_km')} {...invalidProps('fz-radius', errors.radius_km)} /><Msg id="fz-radius" text={errors.radius_km} /></div>
        <button type="submit" className="btn-primary lg:mt-6" disabled={save.isPending}>{save.isPending ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} {save.isPending ? 'Saving…' : editing ? 'Save' : 'Add Area'}</button>
        {editing && <button type="button" className="btn-secondary lg:mt-6" onClick={() => { setEditing(null); setF(blank); setErrors({}) }}>Cancel</button>}
        <p className="sm:col-span-2 lg:col-span-6 text-xs text-slate-500">Click the map to set the centre. Give each field person an area on the Field staff tab: their manager is told when they go outside it while on duty.</p>
      </form>
      <FieldMap zones={[...rows.filter((z) => z.is_active), ...draft]} tileUrl={settings.tile_url} attribution={settings.tile_attribution} className="h-72"
        onPick={({ lat, lng }) => { setF((x) => ({ ...x, latitude: String(lat), longitude: String(lng) })); setErrors((er) => ({ ...er, latitude: undefined })) }} testId="field-zones-map" />
      {q.isLoading ? <LoadingSpinner /> : !rows.length ? <div className="card"><EmptyState icon={Shapes} title="No Work Areas Yet" text="Add an area, then give field staff their area on the Field Staff tab." compact /></div> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm" data-testid="field-zones">
            <thead className="bg-slate-50 text-xs text-slate-500"><tr><th className="p-2 text-start">Area</th><th className="p-2 text-end">Radius</th><th className="p-2 text-end">People</th><th className="p-2" /></tr></thead>
            <tbody>
              {rows.map((z) => (
                <tr key={z.id} className={`border-t border-slate-100 ${z.is_active ? '' : 'is-off'}`}>
                  <td className="p-2 font-medium text-slate-900 max-w-[16rem] [overflow-wrap:anywhere]">{z.name}</td>
                  <td className="p-2 text-end tabular-nums">{z.radius_m >= 1000 ? `${(z.radius_m / 1000).toFixed(1)} km` : `${z.radius_m} m`}</td>
                  <td className="p-2 text-end tabular-nums">{z.people}</td>
                  <td className="p-2 text-end space-x-2 whitespace-nowrap">
                    <button type="button" className="btn-secondary text-xs" onClick={() => { setEditing(z.id); setErrors({}); setF({ name: z.name, latitude: String(z.latitude), longitude: String(z.longitude), radius_km: z.radius_m / 1000 }) }}>Edit</button>
                    <button type="button" className="btn-secondary text-xs" disabled={save.isPending} onClick={() => save.mutate({ id: z.id, is_active: !z.is_active })}>{z.is_active ? 'Stop Using' : 'Use Again'}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function Staff() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['field-staff'], queryFn: () => api.get('/api/field/staff').then((r) => r.data) })
  const zones = useQuery({ queryKey: ['field-zones'], queryFn: () => api.get('/api/field/zones').then((r) => r.data) })
  const zone = useMutation({
    mutationFn: ({ id, zone_id }) => api.put('/api/field/staff-zone', { employee_ids: [id], zone_id }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); qc.invalidateQueries({ queryKey: ['field-staff'] }); qc.invalidateQueries({ queryKey: ['field-zones'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not save the work area')),
  })
  const [who, setWho] = useState('')
  const [vehicle, setVehicle] = useState('')
  const save = useMutation({
    mutationFn: ({ id, ...body }) => api.put(`/api/field/staff/${id}`, body).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); setWho(''); qc.invalidateQueries({ queryKey: ['field-staff'] }); qc.invalidateQueries({ queryKey: ['field-team'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not save the field staff')),
  })
  return (
    <div className="space-y-3">
      <div className="card p-3 flex flex-wrap items-end gap-3">
        <div className="min-w-0 sm:min-w-[14rem]"><label htmlFor="fs-who" className="label">Person</label>
          <EmployeePick id="fs-who" value={who} onChange={(e) => setWho(e.target.value)} placeholder="Choose…" data-testid="field-staff-who" /></div>
        <div><label htmlFor="fs-vehicle" className="label">Vehicle (mileage)</label>
          <select id="fs-vehicle" className="input" value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
            <option value="">—</option>{Object.entries(VEHICLES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select></div>
        <button type="button" className="btn-primary" disabled={!who || save.isPending} data-testid="field-staff-add"
          onClick={() => save.mutate({ id: Number(who), enabled: true, ...(vehicle ? { vehicle } : {}) })}>
          <MapPinned size={14} aria-hidden="true" /> Turn On Field Visits
        </button>
        <p className="w-full text-xs text-slate-500">The person is told, and nothing is collected until they agree in the app. Only between their punch-in and punch-out: in the browser while the page is open, in the Android app also when it is closed (with a notice on the phone).</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : !q.data.length ? <div className="card"><EmptyState icon={UserCog} title="No Field Staff Yet" text="Choose a person above and turn field visits on." compact /></div> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm" data-testid="field-staff">
            <thead className="bg-slate-50 text-xs text-slate-500"><tr><th className="p-2 text-start">Person</th><th className="p-2 text-start">Consent</th><th className="p-2 text-start">Vehicle</th><th className="p-2 text-start">Work Area</th><th className="p-2" /></tr></thead>
            <tbody>
              {q.data.map((s) => (
                <tr key={s.employee.id} className={`border-t border-slate-100 ${s.enabled ? '' : 'is-off'}`}>
                  <td className="p-2 font-medium text-slate-900 max-w-[14rem] truncate" title={s.employee.name}>{s.employee.name}<span className="block text-xs text-slate-400">{s.employee.code}</span></td>
                  <td className="p-2">{s.consent ? <span className="text-emerald-700">Agreed {localDay(s.consent_at)}</span> : s.withdrawn_at ? <span className="text-red-700">Withdrawn {localDay(s.withdrawn_at)}</span> : <span className="text-amber-700">Not yet</span>}</td>
                  <td className="p-2">
                    <select aria-label={`Vehicle of ${s.employee.name}`} className="input py-1" value={s.vehicle || ''} onChange={(e) => e.target.value && save.mutate({ id: s.employee.id, enabled: s.enabled, vehicle: e.target.value })}>
                      <option value="">—</option>{Object.entries(VEHICLES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                  </td>
                  <td className="p-2">
                    <select aria-label={`Work area of ${s.employee.name}`} className="input py-1" value={s.zone_id || ''} data-testid={`field-staff-zone-${s.employee.id}`}
                      onChange={(e) => zone.mutate({ id: s.employee.id, zone_id: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">Anywhere</option>{(zones.data || []).filter((z) => z.is_active || z.id === s.zone_id).map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
                    </select>
                  </td>
                  <td className="p-2 text-end"><button type="button" className="btn-secondary text-xs" onClick={() => save.mutate({ id: s.employee.id, enabled: !s.enabled })}>{s.enabled ? 'Turn Off' : 'Turn On'}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// services/field.py save_settings
const SETTING_RULES = {
  keep_days: { required: true, label: 'Days', integer: true, minNum: 7, maxNum: 730 },
  max_accuracy_m: { required: true, label: 'Metres', integer: true, minNum: 20, maxNum: 500 },
  max_speed_kmh: { required: true, label: 'Speed', integer: true, minNum: 30, maxNum: 300 },
  no_location_min: { required: true, label: 'Minutes', integer: true, minNum: 10, maxNum: 120 },
  long_stop_min: { required: true, label: 'Minutes', integer: true, minNum: 15, maxNum: 240 },
  tile_url: { max: 300 },
  tile_attribution: { max: 200 },
}

function Settings() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['field-settings'], queryFn: () => api.get('/api/field/settings').then((r) => r.data) })
  const [f, setF] = useState(null)
  const [errors, setErrors] = useState({})
  const v = f || q.data
  const set = (k) => (e) => { setF({ ...v, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: () => api.put('/api/field/settings', {
      interval_min: Number(v.interval_min), keep_days: Number(v.keep_days), max_accuracy_m: Number(v.max_accuracy_m),
      max_speed_kmh: Number(v.max_speed_kmh), tile_url: v.tile_url, tile_attribution: v.tile_attribution,
      no_location_min: Number(v.no_location_min), long_stop_min: Number(v.long_stop_min),
    }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); setF(null); ['field-settings', 'field-me', 'field-team', 'field-live'].forEach((k) => qc.invalidateQueries({ queryKey: [k] })) },
    onError: (e) => { const r = splitErrors(e, Object.keys(SETTING_RULES), 'Could not save the settings'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(v, SETTING_RULES)
    const url = String(v.tile_url || '').trim()
    if (!errs.tile_url && url && (!url.startsWith('https://') || !['{z}', '{x}', '{y}'].every((x) => url.includes(x)))) errs.tile_url = 'An https:// address with {z}, {x} and {y}'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate()
  }
  const num = (id, key) => ({ id, type: 'number', step: 1, inputMode: 'numeric', min: SETTING_RULES[key].minNum, max: SETTING_RULES[key].maxNum,
    className: 'input', value: v[key], onChange: set(key), ...invalidProps(id, errors[key]) })
  return (
    <form className="card p-4 grid gap-3 sm:grid-cols-2 max-w-3xl" onSubmit={submit} noValidate data-testid="field-settings">
      <div><label htmlFor="fset-interval" className="label">A point every</label>
        <select id="fset-interval" className="input" value={v.interval_min} onChange={set('interval_min')}>
          {[2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} minutes</option>)}
        </select></div>
      <div><label htmlFor="fset-keep" className="label">Keep the route for (days)</label>
        <input {...num('fset-keep', 'keep_days')} /><Msg id="fset-keep" text={errors.keep_days} /></div>
      <div><label htmlFor="fset-acc" className="label">Drop points less exact than (m)</label>
        <input {...num('fset-acc', 'max_accuracy_m')} /><Msg id="fset-acc" text={errors.max_accuracy_m} /></div>
      <div><label htmlFor="fset-speed" className="label">Drop jumps faster than (km/h)</label>
        <input {...num('fset-speed', 'max_speed_kmh')} /><Msg id="fset-speed" text={errors.max_speed_kmh} /></div>
      <div><label htmlFor="fset-noloc" className="label">Alert: no location on duty for (minutes)</label>
        <input {...num('fset-noloc', 'no_location_min')} /><Msg id="fset-noloc" text={errors.no_location_min} /></div>
      <div><label htmlFor="fset-stop" className="label">Alert: stopped in one spot for (minutes)</label>
        <input {...num('fset-stop', 'long_stop_min')} /><Msg id="fset-stop" text={errors.long_stop_min} /></div>
      <div className="sm:col-span-2"><label htmlFor="fset-tiles" className="label">Map tiles (https, with {'{z}'}, {'{x}'}, {'{y}'})</label>
        <input id="fset-tiles" className="input" dir="ltr" maxLength={300} value={v.tile_url} onChange={set('tile_url')} {...invalidProps('fset-tiles', errors.tile_url)} /><Msg id="fset-tiles" text={errors.tile_url} /></div>
      <div className="sm:col-span-2"><label htmlFor="fset-attr" className="label">Map credit line</label>
        <input id="fset-attr" className="input" maxLength={200} value={v.tile_attribution} onChange={set('tile_attribution')} {...invalidProps('fset-attr', errors.tile_attribution)} /><Msg id="fset-attr" text={errors.tile_attribution} /></div>
      <p className="sm:col-span-2 text-xs text-slate-500">Route points older than the days above are deleted every night (people on a legal hold are kept). Visits stay as work records.</p>
      <div><button type="submit" className="btn-primary" disabled={save.isPending || !f}>{save.isPending && <Loader2 size={14} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button></div>
    </form>
  )
}

export default function FieldTeam() {
  const [params, setParams] = useSearchParams()
  const [who, setWho] = useState(null)
  const q = useQuery({ queryKey: ['field-team'], queryFn: () => api.get('/api/field/team').then((r) => r.data), refetchOnWindowFocus: false })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the field team" />
  const data = q.data
  const tabs = [
    ['live', 'Live', Radar], ['alerts', 'Alerts', BellRing], ['seen', 'Last Seen', Users], ['day', 'Day Map', Route], ['visits', 'Visits', ClipboardList],
    ...(data.is_hr ? [['places', 'Places', MapPin], ['zones', 'Work Areas', Shapes], ['staff', 'Field Staff', UserCog], ['settings', 'Settings', Settings2]] : []),
  ]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'live'
  const openDay = (id) => { setWho(id); setParams({ tab: 'day' }) }
  return (
    <div className="space-y-4 max-w-6xl" data-testid="field-team-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex-1 min-w-0">
          <h1 className="text-2xl font-bold text-slate-900">Field Staff</h1>
          <p className="text-sm text-slate-600">Live map, alerts, visits and routes. Location is taken only while each person is punched in and has agreed.</p>
        </div>
        <Link to="/field" className="btn-secondary min-h-11 sm:min-h-0"><MapPinned size={15} aria-hidden="true" /> My Field Visits</Link>
      </div>
      <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist" aria-label="Field staff">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`field-tab-${key}`} onClick={() => setParams({ tab: key })}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
          </button>
        ))}
      </div>
      {tab === 'live' && <Live onOpen={openDay} />}
      {tab === 'alerts' && <Alerts people={data.people} />}
      {tab === 'seen' && <LastSeen data={data} onRefresh={() => q.refetch()} refreshing={q.isFetching} onOpen={openDay} />}
      {tab === 'day' && <DayMap people={data.people} settings={data.settings} who={who} setWho={setWho} />}
      {tab === 'visits' && <Visits people={data.people} />}
      {tab === 'places' && <Places settings={data.settings} />}
      {tab === 'zones' && <Zones settings={data.settings} />}
      {tab === 'staff' && <Staff />}
      {tab === 'settings' && <Settings />}
    </div>
  )
}
