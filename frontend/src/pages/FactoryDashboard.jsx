import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Gauge, Users, UserX, Clock, CalendarDays, Timer, Hourglass, Package, ShieldCheck, AlertTriangle,
} from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { useAuth } from '../context/AuthContext'
import { money } from '../services/money'
import { errorText } from '../services/errors'

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const hhmm = (d) => `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
const pct = (n) => `${Number(n ?? 0).toLocaleString('en', { maximumFractionDigits: 1 })}%`
const hours = (n) => `${Number(n ?? 0).toLocaleString('en', { maximumFractionDigits: 1 })} h`
// "2026-11-13T08:42:10" or "08:42:10" → "08:42"
const clock = (t) => (!t ? '—' : String(t).includes('T') ? String(t).slice(11, 16) : String(t).slice(0, 5))

const Th = ({ children, end }) => <th className={`px-4 py-3 font-medium whitespace-nowrap ${end ? 'text-end' : 'text-start'}`}>{children}</th>
const Note = ({ children }) => <p className="text-sm text-slate-400">{children}</p>

function Kpi({ testId, icon: Icon, label, value, sub, tone = 'text-slate-900' }) {
  return (
    <div className="card p-4" data-testid={testId}>
      <p className="flex items-center gap-1.5 text-xs text-slate-500"><Icon size={14} /> {label}</p>
      <p className={`mt-1 text-2xl font-semibold tabular-nums ${tone}`}>{value}</p>
      {sub && <div className="text-xs text-slate-500 mt-0.5">{sub}</div>}
    </div>
  )
}

/* Online / total, red with the offline names when something is down */
function DeviceCell({ d, none }) {
  if (!d || !d.total) return <span className="text-xs text-slate-400">{none}</span>
  const offline = d.offline || []
  const down = offline.length > 0 || d.online < d.total
  return (
    <span className={down ? 'text-red-600 font-medium' : 'text-green-700'} title={offline.length ? `Offline: ${offline.join(', ')}` : 'All online'}>
      {d.online}/{d.total} online
      {offline.length > 0 && <span className="block text-xs font-normal">Offline: {offline.join(', ')}</span>}
    </span>
  )
}

function PeopleList({ testId, title, rows, withTime }) {
  return (
    <section className="card" data-testid={testId}>
      <h3 className="px-4 pt-4 pb-2 font-semibold text-slate-800">{title} <span className="text-sm font-normal text-slate-400">({rows.length})</span></h3>
      {rows.length === 0 ? <p className="px-4 pb-4 text-sm text-slate-400">No one</p> : (
        <ul className="relative divide-y divide-slate-100 max-h-80 overflow-y-auto" tabIndex={0} aria-label={title}>
          {rows.map((r) => (
            <li key={r.employee_id} className="flex items-center gap-3 px-4 py-2 text-sm">
              <span className="flex-1 min-w-0 truncate font-medium text-slate-900" title={r.name}>{r.name}</span>
              <span className="text-slate-500 max-w-[40%] truncate" title={r.site || ''}>{r.site || '—'}</span>
              {withTime && <span className="w-14 text-end tabular-nums text-amber-700">{clock(r.login_time)}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/* Safety: this_month may be a count or counts per kind */
const monthCount = (m) => (m && typeof m === 'object' ? Object.values(m).reduce((a, b) => a + (Number(b) || 0), 0) : Number(m || 0))

/* Factory dashboard (Phase 8 C): the plant today at a glance. HR sees every site; a manager sees their own team. */
export default function FactoryDashboard() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [day, setDay] = useState(() => iso(new Date()))
  const [site, setSite] = useState('')
  const locations = useQuery({ queryKey: ['locations'], enabled: isHR, retry: false, queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const showSites = isHR && !locations.isError
  const { data, isLoading, error, dataUpdatedAt } = useQuery({
    queryKey: ['factory-dashboard', day, site],
    refetchInterval: 60000,
    enabled: !!day,
    queryFn: () => api.get(`/api/factory/dashboard?date=${day}${site ? `&location_id=${site}` : ''}`).then((r) => r.data),
  })
  const t = data?.totals || {}
  const sites = data?.sites || []
  const lines = data?.lines || []
  const prod = data?.production || {}
  const safety = data?.safety || {}
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 basis-full sm:basis-auto min-w-0 sm:min-w-[240px]">
          <h1 className="page-title flex items-center gap-2"><Gauge size={22} className="text-brand-600" aria-hidden="true" /> Factory Dashboard</h1>
          <p className="text-sm text-slate-500 mt-0.5">{isHR ? 'Every site today: who is in, overtime, cameras and machines, lines, production and safety.' : 'Your team today: who is in, overtime, lines, production and safety.'}</p>
        </div>
        <div><label className="label" htmlFor="fd-date">Date</label>
          <input id="fd-date" type="date" className="input py-1.5" value={day} onChange={(e) => setDay(e.target.value)} /></div>
        {showSites && (
          <div><label className="label" htmlFor="fd-site">Site</label>
            <select id="fd-site" className="input py-1.5" value={site} onChange={(e) => setSite(e.target.value)}>
              <option value="">All sites</option>
              {(locations.data || []).filter((l) => l.is_active !== false).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select></div>
        )}
        {dataUpdatedAt > 0 && <p className="pb-2 text-xs text-slate-400" data-testid="fd-updated">Updated {hhmm(new Date(dataUpdatedAt))}</p>}
      </div>

      {isLoading ? <LoadingSpinner /> : error ? <p className="text-sm text-red-600">{errorText(error, 'Could not load the dashboard')}</p> : data && (<>
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3" data-testid="fd-kpis">
          <Kpi testId="fd-kpi-present" icon={Users} label="Present" value={`${t.present ?? 0} of ${t.staff ?? 0}`} sub={pct(t.present_percent)} tone="text-green-700" />
          <Kpi testId="fd-kpi-absent" icon={UserX} label="Absent" value={t.absent ?? 0} sub={t.not_started ? `${t.not_started} on a later shift` : null} tone={t.absent ? 'text-red-600' : 'text-slate-900'} />
          <Kpi testId="fd-kpi-late" icon={Clock} label="Late" value={t.late ?? 0} tone={t.late ? 'text-amber-700' : 'text-slate-900'} />
          <Kpi testId="fd-kpi-leave" icon={CalendarDays} label="On leave" value={t.on_leave ?? 0} sub={t.off ? `${t.off} off today` : null} />
          <Kpi testId="fd-kpi-ot-today" icon={Timer} label="Overtime today" value={hours(t.ot_hours_today)} />
          <Kpi testId="fd-kpi-ot-month" icon={Hourglass} label="Overtime this month" value={hours(t.ot_hours_month)}
            sub={(data.ot_cost_month || []).length ? (data.ot_cost_month.map((c) => (
              <span key={c.currency} className="block" data-testid={`fd-ot-cost-${c.currency}`}>{money(c.amount, c.currency)}
                {c.estimate > 0 && <span className="block text-[11px] text-slate-400">{c.actual > 0 ? `${money(c.actual, c.currency)} from payroll + ` : ''}{money(c.estimate, c.currency)} estimated</span>}
              </span>))) : null} />
        </div>

        <section className="space-y-2">
          <h3 className="font-semibold text-slate-800">Sites</h3>
          {sites.length === 0 ? <Note>No sites to show.</Note> : (
            <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Sites">
              <table className="w-full text-sm min-w-[880px]" data-testid="fd-sites">
                <thead className="table-head"><tr>
                  <Th>Site</Th><Th end>Staff</Th><Th end>Present</Th><Th end>%</Th><Th end>Absent</Th><Th end>Late</Th><Th end>On leave</Th>
                  <Th>Cameras</Th><Th>Machines</Th><Th end>Unmatched faces today</Th>
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {sites.map((s) => (
                    <tr key={s.location_id ?? 'none'} data-testid={`fd-site-${s.location_id ?? 'none'}`}>
                      <td className="px-4 py-3 font-medium">{s.name}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{s.staff}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{s.present}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{pct(s.present_percent)}</td>
                      <td className={`px-4 py-3 text-end tabular-nums ${s.absent ? 'text-red-600' : ''}`}>{s.absent}</td>
                      <td className={`px-4 py-3 text-end tabular-nums ${s.late ? 'text-amber-700' : ''}`}>{s.late}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{s.on_leave}</td>
                      <td className="px-4 py-3"><DeviceCell d={s.cameras} none="No cameras" /></td>
                      <td className="px-4 py-3"><DeviceCell d={s.machines} none="No machines" /></td>
                      <td className={`px-4 py-3 text-end tabular-nums ${s.unmatched_today ? 'text-amber-700 font-medium' : ''}`}>{s.unmatched_today ?? 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="space-y-2">
          <h3 className="font-semibold text-slate-800">Lines</h3>
          {lines.length === 0 ? <Note>No production lines set up (Shop floor → Lines & staffing).</Note> : (
            <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Production Lines">
              <table className="w-full text-sm min-w-[760px]" data-testid="fd-lines">
                <thead className="table-head"><tr>
                  <Th>Line</Th><Th>Site</Th><Th end>Present / Headcount</Th><Th>Staffing OK</Th><Th end>Good</Th><Th end>Rejected</Th><Th end>Reject %</Th>
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {lines.map((l) => (
                    <tr key={l.line_id} data-testid={`fd-line-${l.line_id}`}>
                      <td className="px-4 py-3 font-medium">{l.name}</td>
                      <td className="px-4 py-3 text-slate-600">{l.site || '—'}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{l.present} / {l.headcount || l.members}</td>
                      <td className="px-4 py-3">{l.ok ? <span className="font-medium text-green-700">✓</span> : (
                        <ul className="space-y-0.5 text-xs text-red-600">
                          {(l.gaps || []).map((g) => <li key={g} className="flex gap-1"><AlertTriangle size={12} className="mt-0.5 shrink-0" />{g}</li>)}
                        </ul>
                      )}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{l.good ?? 0}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{l.rejected ?? 0}</td>
                      <td className="px-4 py-3 text-end tabular-nums">{pct(l.reject_percent)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <div className="grid gap-3 md:grid-cols-2">
          <section className="card p-4 space-y-2" data-testid="fd-production">
            <h3 className="font-semibold text-slate-800 flex items-center gap-2"><Package size={16} aria-hidden="true" /> Production Today</h3>
            <div className="grid grid-cols-3 gap-3 text-sm">
              <div><p className="text-xs text-slate-500">Good</p><p className="text-xl font-semibold tabular-nums text-slate-900">{prod.good ?? 0}</p></div>
              <div><p className="text-xs text-slate-500">Rejected</p><p className="text-xl font-semibold tabular-nums text-slate-900">{prod.rejected ?? 0}</p></div>
              <div><p className="text-xs text-slate-500">Reject %</p><p className={`text-xl font-semibold tabular-nums ${prod.reject_percent > 5 ? 'text-red-600' : 'text-slate-900'}`}>{pct(prod.reject_percent)}</p></div>
            </div>
            {!prod.good && !prod.rejected && <Note>No production entered for this day.</Note>}
          </section>
          <section className="card p-4 space-y-2" data-testid="fd-safety">
            <h3 className="font-semibold text-slate-800 flex items-center gap-2"><ShieldCheck size={16} /> Safety</h3>
            <div className="grid grid-cols-3 gap-3 text-sm">
              <div><p className="text-xs text-slate-500">Days since a lost-time injury</p>
                {safety.days_since_lost_time == null ? <p className="text-sm font-semibold text-green-700">None recorded</p>
                  : <p className="text-xl font-semibold tabular-nums text-slate-900" data-testid="fd-days-since-lti">{safety.days_since_lost_time}</p>}</div>
              <div><p className="text-xs text-slate-500">Open incidents</p><p className={`text-xl font-semibold tabular-nums ${safety.open ? 'text-amber-700' : 'text-slate-900'}`}>{safety.open ?? 0}</p></div>
              <div><p className="text-xs text-slate-500">Incidents this month</p><p className="text-xl font-semibold tabular-nums text-slate-900">{monthCount(safety.this_month)}</p></div>
            </div>
          </section>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <PeopleList testId="fd-late" title="Late Today" rows={data.late_list || []} withTime />
          <PeopleList testId="fd-absent" title="Absent Today" rows={data.absent_list || []} />
        </div>
      </>)}
    </div>
  )
}
