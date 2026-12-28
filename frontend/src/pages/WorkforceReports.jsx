import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { CalendarSearch, CheckCircle2, AlertTriangle, ArrowRightLeft, Users, TrendingUp } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import ReportChart from '../components/ReportChart'
import { Modal } from '../components/salaryCommon'
import { FieldError, fmtDay, isoDay, todayIso } from '../components/journeyCommon'
import { invalidProps } from '../services/validate'
import { PERIODS, periodOf, FileButton } from '../components/workforceCommon'

/* §74: staff movement (opening, joiners, transfers, leavers, closing per department / site / company) and the
 * headcount on a past date, both from the employment history; §78: the headcount trend per month.
 * GET /api/analytics/workforce/... */

const BASE = '/api/analytics/workforce'
const COLS = [['opening', 'Opening'], ['joiners', 'Joiners'], ['transfers_in', 'Transfers In'], ['leavers', 'Leavers'],
  ['transfers_out', 'Transfers Out'], ['closing', 'Closing']]
const BYS = [['department', 'Department'], ['site', 'Site'], ['company', 'Company']]
const GROUPS = [['department', 'Department'], ['site', 'Site'], ['company', 'Company'], ['division', 'Division'],
  ['designation', 'Designation'], ['grade', 'Pay Grade'], ['employment_type', 'Employment Type'],
  ['employment_status', 'Status'], ['manager', 'Manager']]
const TABS = [['movement', 'Staff Movement'], ['headcount', 'Headcount On a Date'], ['trend', 'Headcount Trend']]
const TREND_COLS = [['opening', 'Opening'], ['joiners', 'Joiners'], ['transfers_in', 'Transfers In'], ['leavers', 'Leavers'],
  ['transfers_out', 'Transfers Out'], ['closing', 'Closing']]
const TREND_PERIODS = [['last_12_months', 'Last 12 Months'], ['this_year', 'This Year'], ['last_year', 'Last Year'], ['custom', 'Choose Dates']]

function trendRange(name) {
  if (name !== 'last_12_months') return periodOf(name)
  const now = new Date()
  return [isoDay(new Date(now.getFullYear(), now.getMonth() - 11, 1)), isoDay(now)]
}

function useEntities(enabled) {
  return useQuery({ queryKey: ['wf-entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data),
    enabled, staleTime: 300_000, retry: false })
}

function CompanyPicker({ value, onChange, id }) {
  const q = useEntities(true)
  const list = Array.isArray(q.data) ? q.data : q.data?.entities || []
  if (list.length < 2) return null
  return (
    <div>
      <label className="label" htmlFor={id}>Company</label>
      <select id={id} className="input min-h-11 sm:min-h-0" value={value} onChange={(e) => onChange(e.target.value)} data-testid={id}>
        <option value="">All companies</option>
        {list.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
      </select>
    </div>
  )
}

function PeopleBehind({ ask, onClose }) {
  const q = useQuery({
    queryKey: ['wf-people-behind', ask],
    queryFn: () => api.get(`${BASE}/movement/people`, { params: ask }).then((r) => r.data),
  })
  return (
    <Modal title={q.data ? `${q.data.column_label}: ${q.data.label}` : 'People'} onClose={onClose} testid="wf-people-dialog">
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : (
        !q.data.people.length ? <p className="text-sm text-slate-500">Nobody.</p> : (
          <ul className="divide-y divide-slate-100" data-testid="wf-people-list">
            {q.data.people.map((p) => (
              <li key={`${p.employee_id}-${p.day}`} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <Link to={`/employees/${p.employee_id}`} className="font-medium text-brand-700 hover:underline me-auto [overflow-wrap:anywhere]"><bdi>{p.name}</bdi></Link>
                {p.code && <span className="font-mono text-xs text-slate-500" dir="ltr">#{p.code}</span>}
                {p.day && <span className="text-xs text-slate-600">{fmtDay(p.day)}</span>}
              </li>
            ))}
          </ul>
        )
      )}
    </Modal>
  )
}

function Movement() {
  const [period, setPeriod] = useState('last_month')
  const [custom, setCustom] = useState({ from: '', to: '' })
  const [by, setBy] = useState('department')
  const [entity, setEntity] = useState('')
  const [ask, setAsk] = useState(null)
  const range = period === 'custom' ? [custom.from, custom.to] : periodOf(period)
  const bad = period === 'custom' && custom.from && custom.to && custom.from > custom.to ? 'From is after To' : ''
  const ready = !!(range[0] && range[1]) && !bad
  const params = { from: range[0], to: range[1], by, ...(entity ? { entity_id: entity } : {}) }
  const q = useQuery({
    queryKey: ['wf-movement', params],
    queryFn: () => api.get(`${BASE}/movement`, { params }).then((r) => r.data),
    enabled: ready,
  })
  const d = q.data
  const label = BYS.find(([k]) => k === by)?.[1]
  const cell = (r, key, n) => (n ? (
    <button type="button" className="text-brand-700 hover:underline tabular-nums min-h-11 sm:min-h-0 px-1 -mx-1 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40"
      onClick={() => setAsk({ ...params, row: r.key, column: key })} data-testid={`wf-cell-${r.key || 'none'}-${key}`}
      aria-label={`${n} ${COLS.find(([k]) => k === key)?.[1] || 'Promotions'}: ${r.label}`}>{n}</button>
  ) : <span className="text-slate-500 tabular-nums">0</span>)
  return (
    <div className="space-y-4">
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="wf-period">Period</label>
          <select id="wf-period" className="input min-h-11 sm:min-h-0" value={period} onChange={(e) => setPeriod(e.target.value)} data-testid="wf-period">
            {PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        {period === 'custom' && (
          <>
            <div>
              <label className="label" htmlFor="wf-from">From</label>
              <input id="wf-from" type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={custom.from}
                onChange={(e) => setCustom((c) => ({ ...c, from: e.target.value }))} data-testid="wf-from" {...invalidProps('wf-from', bad)} />
            </div>
            <div>
              <label className="label" htmlFor="wf-to">To</label>
              <input id="wf-to" type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={custom.to}
                onChange={(e) => setCustom((c) => ({ ...c, to: e.target.value }))} data-testid="wf-to" />
            </div>
          </>
        )}
        <div>
          <label className="label" htmlFor="wf-by">Rows</label>
          <select id="wf-by" className="input min-h-11 sm:min-h-0" value={by} onChange={(e) => setBy(e.target.value)} data-testid="wf-by">
            {BYS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <CompanyPicker id="wf-entity" value={entity} onChange={setEntity} />
        <div className="ms-auto">
          {ready && <FileButton url={`${BASE}/movement.xlsx`} params={params} name="staff-movement.xlsx" testid="wf-movement-file" />}
        </div>
        <div className="w-full"><FieldError id="wf-from-error" text={bad} /></div>
      </div>
      {!ready ? (
        <div className="card"><EmptyState compact icon={CalendarSearch} title="Choose the Dates" text="Pick a From and a To date (up to today)." testid="wf-pick" /></div>
      ) : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the staff movement" testId="wf-error" />
      ) : !d.rows.length ? (
        <div className="card"><EmptyState icon={Users} title="Nobody in This Period" text="Nobody was on the rolls, joined or left between these dates." testid="wf-empty" /></div>
      ) : (
        <section className="card overflow-hidden" aria-labelledby="wf-mv-title" data-testid="wf-movement">
          <div className="px-4 pt-4 flex flex-wrap items-center gap-2">
            <h2 id="wf-mv-title" className="section-title me-auto">{fmtDay(d.from)} to {fmtDay(d.to)}</h2>
            <p role="status" className={`chip ${d.balanced ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}`} data-testid="wf-balanced">
              {d.balanced ? <CheckCircle2 size={14} aria-hidden="true" /> : <AlertTriangle size={14} aria-hidden="true" />}
              {d.balanced ? 'Balances: opening + in − out = closing' : 'Does not balance: tell support'}
            </p>
          </div>
          <div className="overflow-x-auto mt-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Staff movement table">
            <table className="w-full text-sm" style={{ minWidth: 760 }}>
              <thead className="table-head"><tr>
                <th scope="col" className="px-4 py-2 text-start font-medium">{label}</th>
                {COLS.map(([k, l]) => <th key={k} scope="col" className="px-3 py-2 text-end font-medium">{l}</th>)}
                <th scope="col" className="px-3 py-2 text-end font-medium">Promotions</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.rows.map((r) => (
                  <tr key={r.key || 'none'} data-testid={`wf-row-${r.key || 'none'}`}>
                    <th scope="row" className="px-4 py-2 text-start font-medium text-slate-800 [overflow-wrap:anywhere]">
                      {r.label}{!r.balanced && <span className="sr-only"> (does not balance)</span>}
                    </th>
                    {COLS.map(([k]) => <td key={k} className="px-3 py-2 text-end">{cell(r, k, r[k])}</td>)}
                    <td className="px-3 py-2 text-end">{cell(r, 'promotions', r.promotions)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t-2 border-slate-200 font-semibold"><tr data-testid="wf-total">
                <th scope="row" className="px-4 py-2 text-start">Total</th>
                {COLS.map(([k]) => <td key={k} className="px-3 py-2 text-end tabular-nums">{d.total[k]}</td>)}
                <td className="px-3 py-2 text-end tabular-nums">{d.total.promotions}</td>
              </tr></tfoot>
            </table>
          </div>
          <p className="px-4 py-3 text-xs text-slate-500 flex items-start gap-1.5"><ArrowRightLeft size={13} className="mt-0.5 shrink-0" aria-hidden="true" />{d.note}</p>
        </section>
      )}
      {ask && <PeopleBehind ask={ask} onClose={() => setAsk(null)} />}
    </div>
  )
}

function Headcount() {
  const [day, setDay] = useState(todayIso())
  const [by, setBy] = useState('department')
  const [entity, setEntity] = useState('')
  const [showPeople, setShowPeople] = useState(false)
  const bad = !day ? 'Choose a date' : day > todayIso() ? 'A past date or today' : ''
  const params = { as_of: day, by, ...(entity ? { entity_id: entity } : {}) }
  const q = useQuery({ queryKey: ['wf-headcount', params], queryFn: () => api.get(`${BASE}/headcount`, { params }).then((r) => r.data), enabled: !bad })
  const people = useQuery({
    queryKey: ['wf-people', day, entity], enabled: !bad && showPeople,
    queryFn: () => api.get(`${BASE}/people`, { params: { as_of: day, ...(entity ? { entity_id: entity } : {}) } }).then((r) => r.data),
  })
  const pParams = { as_of: day, ...(entity ? { entity_id: entity } : {}) }
  return (
    <div className="space-y-4">
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div>
          <label className="label label-req" htmlFor="wf-asof">On</label>
          <input id="wf-asof" type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={day} onChange={(e) => setDay(e.target.value)}
            data-testid="wf-asof" {...invalidProps('wf-asof', bad)} />
        </div>
        <div>
          <label className="label" htmlFor="wf-group">Group By</label>
          <select id="wf-group" className="input min-h-11 sm:min-h-0" value={by} onChange={(e) => setBy(e.target.value)} data-testid="wf-group">
            {GROUPS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <CompanyPicker id="wf-hc-entity" value={entity} onChange={setEntity} />
        <div className="w-full"><FieldError id="wf-asof-error" text={bad} /></div>
      </div>
      {bad ? null : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the headcount" testId="wf-hc-error" />
      ) : (
        <section className="card p-4 space-y-3" aria-labelledby="wf-hc-title" data-testid="wf-headcount">
          <div className="flex flex-wrap items-baseline gap-2">
            <h2 id="wf-hc-title" className="section-title me-auto">On the Rolls on {fmtDay(q.data.as_of)}</h2>
            <p className="text-2xl font-semibold text-slate-900 tabular-nums" data-testid="wf-hc-total">{q.data.total}</p>
          </div>
          {!q.data.rows.length ? (
            <EmptyState compact icon={Users} title="Nobody on That Date" text="The history has nobody on the rolls on this day." testid="wf-hc-empty" />
          ) : (
            <ul className="divide-y divide-slate-100" data-testid="wf-hc-rows">
              {q.data.rows.map((r) => (
                <li key={r.key || 'none'} className="py-2 flex items-center gap-3 text-sm">
                  <span className="me-auto text-slate-800 [overflow-wrap:anywhere]">{r.label}</span>
                  <span className="tabular-nums font-medium">{r.count}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-slate-500">{q.data.note}</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setShowPeople((v) => !v)} aria-expanded={showPeople}
              data-testid="wf-people-toggle">
              <Users size={15} aria-hidden="true" /> {showPeople ? 'Hide People' : 'People on That Date'}
            </button>
            <FileButton url={`${BASE}/people.xlsx`} params={pParams} name="people.xlsx" label="Download People" testid="wf-people-file" />
          </div>
          {showPeople && (people.isLoading ? <LoadingSpinner size="sm" /> : people.isError ? (
            <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} />
          ) : (
            <div className="overflow-x-auto -mx-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="People on that date">
              <table className="w-full text-sm" style={{ minWidth: 820 }} data-testid="wf-people-table">
                <thead className="table-head"><tr>
                  {['Name', 'Company', 'Site', 'Department', 'Designation', 'Type', 'Status', 'Manager'].map((h) => <th key={h} scope="col" className="px-4 py-2 text-start font-medium">{h}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {people.data.people.map((p) => (
                    <tr key={p.employee_id}>
                      <td className="px-4 py-2"><Link to={`/employees/${p.employee_id}`} className="text-brand-700 hover:underline"><bdi>{p.name}</bdi></Link></td>
                      <td className="px-4 py-2">{p.company}</td><td className="px-4 py-2">{p.site}</td><td className="px-4 py-2">{p.department}</td>
                      <td className="px-4 py-2">{p.designation || '—'}</td><td className="px-4 py-2">{p.employment_type}</td>
                      <td className="px-4 py-2">{p.employment_status}</td><td className="px-4 py-2">{p.manager}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </section>
      )}
    </div>
  )
}

function Trend() {
  const [period, setPeriod] = useState('last_12_months')
  const [custom, setCustom] = useState({ from: '', to: '' })
  const [entity, setEntity] = useState('')
  const range = period === 'custom' ? [custom.from, custom.to] : trendRange(period)
  const bad = period === 'custom' && custom.from && custom.to && custom.from > custom.to ? 'From is after To' : ''
  const ready = !!(range[0] && range[1]) && !bad
  const params = { from: range[0], to: range[1], ...(entity ? { entity_id: entity } : {}) }
  const q = useQuery({
    queryKey: ['wf-trend', params],
    queryFn: () => api.get(`${BASE}/trend`, { params }).then((r) => r.data),
    enabled: ready,
  })
  const d = q.data
  const cols = TREND_COLS.filter(([k]) => !k.startsWith('transfers') || (d?.total?.[k] || 0) > 0)
  const result = d && {
    columns: [{ key: 'month', label: 'Month', type: 'text' }, { key: 'closing', label: 'Headcount', type: 'number' },
      { key: 'joiners', label: 'Joiners', type: 'number' }, { key: 'leavers', label: 'Leavers', type: 'number' }],
    rows: d.rows.map((r) => [r.label, r.closing, r.joiners, r.leavers]),
  }
  const net = d ? d.total.closing - d.total.opening : 0
  return (
    <div className="space-y-4">
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="wf-trend-period">Period</label>
          <select id="wf-trend-period" className="input min-h-11 sm:min-h-0" value={period} onChange={(e) => setPeriod(e.target.value)} data-testid="wf-trend-period">
            {TREND_PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        {period === 'custom' && (
          <>
            <div>
              <label className="label" htmlFor="wf-trend-from">From</label>
              <input id="wf-trend-from" type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={custom.from}
                onChange={(e) => setCustom((c) => ({ ...c, from: e.target.value }))} data-testid="wf-trend-from" {...invalidProps('wf-trend-from', bad)} />
            </div>
            <div>
              <label className="label" htmlFor="wf-trend-to">To</label>
              <input id="wf-trend-to" type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={custom.to}
                onChange={(e) => setCustom((c) => ({ ...c, to: e.target.value }))} data-testid="wf-trend-to" />
            </div>
          </>
        )}
        <CompanyPicker id="wf-trend-entity" value={entity} onChange={setEntity} />
        <div className="ms-auto">
          {ready && <FileButton url={`${BASE}/trend.xlsx`} params={params} name="headcount-trend.xlsx" testid="wf-trend-file" />}
        </div>
        <div className="w-full"><FieldError id="wf-trend-from-error" text={bad} /></div>
      </div>
      {!ready ? (
        <div className="card"><EmptyState compact icon={CalendarSearch} title="Choose the Dates" text="Pick a From and a To date (up to today)." testid="wf-trend-pick" /></div>
      ) : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the headcount trend" testId="wf-trend-error" />
      ) : (
        <section className="card overflow-hidden" aria-labelledby="wf-trend-title" data-testid="wf-trend">
          <div className="px-4 pt-4 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h2 id="wf-trend-title" className="section-title me-auto">{fmtDay(d.from)} to {fmtDay(d.to)}</h2>
            <p className="text-sm text-slate-600" data-testid="wf-trend-summary">
              Opening <strong className="text-slate-900 tabular-nums">{d.total.opening}</strong> · Closing <strong className="text-slate-900 tabular-nums">{d.total.closing}</strong>
              <span className={`ms-2 tabular-nums ${net < 0 ? 'text-red-700' : net > 0 ? 'text-emerald-700' : ''}`}>({net > 0 ? `+${net}` : net})</span>
            </p>
          </div>
          <div className="grid gap-4 p-4 lg:grid-cols-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-800 mb-1">Headcount at Month End</h3>
              <ReportChart result={result} chart={{ type: 'line', x: 'month', y: ['closing'] }} height={220} testid="wf-trend-chart" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-slate-800 mb-1">Joiners and Leavers</h3>
              <ReportChart result={result} chart={{ type: 'bar', x: 'month', y: ['joiners', 'leavers'] }} height={220} testid="wf-trend-moves" />
            </div>
          </div>
          <div className="overflow-x-auto border-t border-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Headcount trend table">
            <table className="w-full text-sm" style={{ minWidth: 560 }} data-testid="wf-trend-table">
              <thead className="table-head"><tr>
                <th scope="col" className="px-4 py-2 text-start font-medium">Month</th>
                {cols.map(([k, l]) => <th key={k} scope="col" className="px-3 py-2 text-end font-medium">{l}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.rows.map((r) => (
                  <tr key={r.month} data-testid={`wf-trend-row-${r.month}`}>
                    <th scope="row" className="px-4 py-2 text-start font-medium text-slate-800">{r.label}</th>
                    {cols.map(([k]) => <td key={k} className={`px-3 py-2 text-end tabular-nums ${r[k] ? '' : 'text-slate-500'}`}>{r[k]}</td>)}
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t-2 border-slate-200 font-semibold"><tr data-testid="wf-trend-total">
                <th scope="row" className="px-4 py-2 text-start">Whole Period</th>
                {cols.map(([k]) => <td key={k} className="px-3 py-2 text-end tabular-nums">{d.total[k]}</td>)}
              </tr></tfoot>
            </table>
          </div>
          <p className="px-4 py-3 text-xs text-slate-500 flex items-start gap-1.5"><TrendingUp size={13} className="mt-0.5 shrink-0" aria-hidden="true" />{d.note}</p>
        </section>
      )}
    </div>
  )
}

function NeedsDate() {
  const { can } = useAuth()
  const allowed = !can('hr.custom') || can('area.joining.view')
  const q = useQuery({ queryKey: ['wf-needs-date'], queryFn: () => api.get('/api/job-changes/history/needs-date').then((r) => r.data.rows),
    enabled: allowed, staleTime: 300_000 })
  if (!allowed || !q.data?.length) return null
  return (
    <section className="card p-4 space-y-2 border-amber-200" aria-labelledby="wf-needs-title" data-testid="wf-needs-date">
      <h2 id="wf-needs-title" className="text-sm font-semibold text-slate-900 flex items-center gap-2">
        <AlertTriangle size={16} className="text-amber-700" aria-hidden="true" /> Dates the History Could Not Find
      </h2>
      <p className="text-xs text-slate-600">Rebuilt from older records with a guessed date. Open each person's Employment History and press Correct.</p>
      <ul className="text-sm divide-y divide-slate-100">
        {q.data.slice(0, 50).map((r) => (
          <li key={r.entry_id} className="py-1.5 flex flex-wrap gap-x-3">
            <Link to={`/employees/${r.employee_id}#employment-history`} className="text-brand-700 hover:underline"><bdi>{r.name}</bdi></Link>
            <span className="text-slate-600">{r.needs === 'leaving' ? 'Leaving day' : 'Joining day'} · {fmtDay(r.effective_date)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function WorkforceReports() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'movement'
  const tabs = useMemo(() => TABS.map(([id, label]) => ({ id, label, testid: `wf-tab-${id}` })), [])
  return (
    <div className="space-y-4 max-w-6xl" data-testid="workforce-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Users size={22} className="text-brand-600" aria-hidden="true" /> Workforce Reports</h1>
        <p className="page-subtitle">Who was where, on any past date, from each person's dated history of jobs and status.</p>
      </div>
      <Tabs label="Workforce reports" value={tab} tabs={tabs}
        onChange={(k) => setParams(k === 'movement' ? {} : { tab: k }, { replace: true })} />
      {tab === 'movement' ? <Movement /> : tab === 'trend' ? <Trend /> : <Headcount />}
      <NeedsDate />
    </div>
  )
}
