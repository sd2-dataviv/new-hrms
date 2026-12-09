import { Fragment, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ChevronDown, ChevronRight, Download, Flag, ScanFace } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { errorText } from '../services/errors'

/* 2026-11-24: who was seen where on a day. Per person: how often each camera / machine / kiosk / the
 * Punch page saw them, first and last time, where the check-in and check-out came from, and every
 * sighting (time, device, what it did, face score, picture). HR: their scope; a manager: their team. */

const OUTCOME = {
  check_in: ['Check-in', 'bg-emerald-50 text-emerald-700'],
  check_out: ['Check-out', 'bg-sky-50 text-sky-700'],
  present: ['Seen again', 'bg-slate-100 text-slate-600'],
  lunch: ['Lunch', 'bg-amber-50 text-amber-800'],
  break_start: ['Break', 'bg-amber-50 text-amber-800'],
  break_end: ['Back', 'bg-amber-50 text-amber-800'],
}

const todayISO = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const hm = (t) => (t ? t.slice(0, 5) : '—')

function Outcome({ value, label }) {
  const [text, tone] = OUTCOME[value] || [label || '—', 'bg-slate-100 text-slate-600']
  return <span className={`text-xs rounded-full px-2 py-0.5 whitespace-nowrap ${tone}`}>{text}</span>
}

function Photo({ id }) {
  const [src, setSrc] = useState(null)
  useEffect(() => {
    let url = null
    let live = true
    api.get(`/api/attendance/punches/${id}/photo`, { responseType: 'blob' })
      .then((r) => { if (live) { url = URL.createObjectURL(r.data); setSrc(url) } })
      .catch(() => {})
    return () => { live = false; if (url) URL.revokeObjectURL(url) }
  }, [id])
  return src ? <img src={src} alt="Face on camera" className="h-10 w-10 rounded object-cover" /> : <span className="h-10 w-10 rounded bg-slate-100 inline-block" />
}

function csv(rows, date) {
  // a cell a spreadsheet would run as a formula (= + - @ tab CR) gets a leading ' (as services/excel.py csv_safe)
  const esc = (v) => {
    const t = String(v ?? '')
    return `"${(/^[=+\-@\t\r]/.test(t) ? `'${t}` : t).replace(/"/g, '""')}"`
  }
  const lines = [['Date', 'Employee', 'Email', 'Time', 'Device', 'What It Did', 'Face Score', 'Flagged'].map(esc).join(',')]
  rows.forEach((r) => r.sightings.forEach((s) => lines.push([date, r.name, r.email, s.time, s.device?.name,
    (OUTCOME[s.outcome] || [s.label])[0], s.face_score != null ? s.face_score.toFixed(2) : '', s.flagged ? s.flag_reason || 'yes' : '']
    .map(esc).join(','))))
  const blob = new Blob([`﻿${lines.join('\r\n')}\r\n`], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `camera-log-${date}.csv`
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

export default function CameraLog() {
  const [date, setDate] = useState(todayISO)
  const [device, setDevice] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState({})
  const { data, isLoading, error } = useQuery({
    queryKey: ['camera-log', date, device],
    queryFn: () => api.get('/api/attendance/camera-log', { params: { date, ...(device ? { device } : {}) } }).then((r) => r.data),
    refetchInterval: date === todayISO() ? 30000 : false,
  })
  const rows = useMemo(() => {
    const s = q.trim().toLowerCase()
    return (data?.rows || []).filter((r) => !s || r.name.toLowerCase().includes(s) || (r.email || '').toLowerCase().includes(s))
  }, [data, q])

  return (
    <div className="space-y-4" data-testid="camera-log">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/attendance" className="p-2 -ms-2 rounded-lg text-slate-500 hover:bg-slate-100" aria-label="Back to Attendance">
          <ArrowLeft size={18} className="rtl:rotate-180" />
        </Link>
        <div className="me-auto min-w-0 flex-1">
          <h1 className="text-xl font-semibold text-slate-900 flex items-center gap-2"><ScanFace size={20} aria-hidden="true" /> Camera Log</h1>
          <p className="text-sm text-slate-500">Who was seen where: each camera, machine, kiosk and the Punch page, for one day.</p>
        </div>
      </div>

      <div className="card p-3 flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="cl-date">Date</label>
          <input id="cl-date" type="date" className="input" value={date} max={todayISO()} onChange={(e) => { setDate(e.target.value); setOpen({}) }} />
        </div>
        <div>
          <label className="label" htmlFor="cl-device">Device</label>
          <select id="cl-device" className="input" value={device} onChange={(e) => setDevice(e.target.value)}>
            <option value="">All</option>
            {(data?.devices || []).map((d) => <option key={d.key} value={d.key}>{d.name}</option>)}
          </select>
        </div>
        <div className="flex-1 basis-full sm:basis-auto min-w-0 sm:min-w-[10rem]">
          <label className="label" htmlFor="cl-q">Person</label>
          <input id="cl-q" className="input" placeholder="Name or email" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <button type="button" className="btn-secondary" disabled={!rows.length} onClick={() => csv(rows, date)}>
          <Download size={15} aria-hidden="true" /> Export CSV
        </button>
      </div>

      {isLoading && <LoadingSpinner />}
      {error && <p className="text-sm text-rose-700" role="alert">{errorText(error, 'Could not load the camera log')}</p>}

      {data && (
        <>
          <p className="text-sm text-slate-600" data-testid="camera-log-summary">
            <b>{rows.length}</b> {rows.length === 1 ? 'person' : 'people'} · <b>{rows.reduce((a, r) => a + r.total, 0)}</b> sightings
            {date === todayISO() && <span className="text-slate-400"> · updates every 30 s</span>}
          </p>
          {rows.length === 0 ? (
            <div className="card"><EmptyState icon={ScanFace} title="Nobody Seen" text={`Nobody was seen on this day${device ? ' at this device' : ''}. Try another day or device.`} /></div>
          ) : (
            <div className="card overflow-x-auto">
              <table className="w-full min-w-full text-sm">
                <thead className="text-left text-xs text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-3 py-2 w-6" />
                    <th className="px-3 py-2">Employee</th>
                    <th className="px-3 py-2">Seen</th>
                    <th className="px-3 py-2">Where</th>
                    <th className="px-3 py-2">First</th>
                    <th className="px-3 py-2">Last</th>
                    <th className="px-3 py-2">Check-in</th>
                    <th className="px-3 py-2">Check-out</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const isOpen = !!open[r.employee_id]
                    return (
                      <Fragment key={r.employee_id}>
                        <tr className="border-t border-slate-100 hover:bg-slate-50 cursor-pointer" data-testid={`camera-log-row-${r.employee_id}`}
                          onClick={() => setOpen((o) => ({ ...o, [r.employee_id]: !o[r.employee_id] }))}>
                          <td className="px-3 py-2 text-slate-400">{isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} className="rtl:rotate-180" />}</td>
                          <td className="px-3 py-2 max-w-[14rem]"><p className="font-medium text-slate-900 truncate" title={r.name}>{r.name}</p><p className="text-xs text-slate-500 truncate" title={r.email}>{r.email}</p></td>
                          <td className="px-3 py-2 font-semibold tabular-nums">{r.total}×</td>
                          <td className="px-3 py-2">
                            <div className="flex flex-wrap gap-1">
                              {r.devices.map((d) => (
                                <span key={d.key} className="text-xs rounded-full bg-slate-100 text-slate-700 px-2 py-0.5 whitespace-nowrap"
                                  title={`${d.name}: first ${hm(d.first)}, last ${hm(d.last)}`}>{d.name} ×{d.count}</span>
                              ))}
                            </div>
                          </td>
                          <td className="px-3 py-2 tabular-nums">{hm(r.first)}</td>
                          <td className="px-3 py-2 tabular-nums">{hm(r.last)}</td>
                          <td className="px-3 py-2">{r.check_in ? <><span className="tabular-nums">{hm(r.check_in.time)}</span><span className="block text-xs text-slate-500">{r.check_in.device?.name || ''}</span></> : '—'}</td>
                          <td className="px-3 py-2">{r.check_out ? <><span className="tabular-nums">{hm(r.check_out.time)}</span><span className="block text-xs text-slate-500">{r.check_out.device?.name || ''}</span></> : '—'}</td>
                        </tr>
                        {isOpen && (
                          <tr className="bg-slate-50/60">
                            <td />
                            <td colSpan={7} className="px-3 pb-3">
                              <ul className="divide-y divide-slate-100" data-testid={`camera-log-sightings-${r.employee_id}`}>
                                {r.sightings.map((s) => (
                                  <li key={s.id} className="flex flex-wrap items-center gap-3 py-2">
                                    {s.has_photo ? <Photo id={s.id} /> : <span className="h-10 w-10" />}
                                    <span className="tabular-nums w-16">{s.time}</span>
                                    <span className="w-36 max-w-full truncate text-slate-700" title={s.device?.name}>{s.device?.name}</span>
                                    <Outcome value={s.outcome} label={s.label} />
                                    {s.face_score != null && <span className="text-xs text-slate-500">match {Math.round(s.face_score * 100)}%</span>}
                                    {s.flagged && <span className="text-xs text-rose-700 flex items-center gap-1" title={s.flag_reason || ''}><Flag size={12} /> {s.flag_reason || 'Flagged'}</span>}
                                  </li>
                                ))}
                              </ul>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-xs text-slate-400">
            A camera reports a person at most once every few minutes, and the same camera twice within 2 minutes counts once,
            so "Seen" is how many times they passed, not video frames.
          </p>
        </>
      )}
    </div>
  )
}
