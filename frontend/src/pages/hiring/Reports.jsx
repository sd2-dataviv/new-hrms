import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, Download, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { blobError } from '../../components/expenseCommon'
import { FieldError } from '../../components/journeyCommon'
import { invalidProps } from '../../services/validate'
import { CHANNELS, cap, money, useVacancyList } from '../../components/hiringCommon'
import { plural } from '../../services/plural'
import { useEntities } from './channelsCommon'
import { fmtDay } from '../../components/journeyCommon'

/* Roadmap 29 G: hiring reports. GET /api/recruit/reports/{funnel|time-to-hire|sources|cost|interviewers|offers|campaigns}
 *   ?vacancy_id&entity_id&from&to&format=json|csv */

const BASE = '/api/recruit/reports'
const STEP_LABEL = { applied: 'Applied', screened: 'Screened', interviewed: 'Interviewed', selected: 'Selected', joined: 'Joined' }
const pct = (n) => (n === null || n === undefined ? '—' : `${n}%`)
const num = (n) => (n === null || n === undefined ? '—' : Number(n).toLocaleString('en-IN'))

function useReport(name, params, enabled) {
  return useQuery({
    queryKey: ['hiring', 'reports', name, params],
    queryFn: () => api.get(`${BASE}/${name}`, { params }).then((r) => r.data),
    enabled, staleTime: 60_000,
  })
}

function CsvButton({ name, params }) {
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try {
      const r = await api.get(`${BASE}/${name}`, { params: { ...params, format: 'csv' }, responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url
      a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || `hiring-${name}.csv`
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) {
      toast.error(await blobError(e, 'Could not download the CSV'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <button type="button" className="btn-secondary text-xs" onClick={go} disabled={busy} data-testid={`report-csv-${name}`}>
      {busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} CSV
    </button>
  )
}

function Section({ name, title, note, params, enabled, testid, children }) {
  const q = useReport(name, params, enabled)
  return (
    <section className="card p-4 space-y-3" aria-labelledby={`rep-${name}`} data-testid={testid || `report-${name}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="flex-1 min-w-0">
          <h3 id={`rep-${name}`} className="font-semibold text-slate-900">{title}</h3>
          {note && <p className="text-xs text-slate-500">{note}</p>}
        </div>
        <CsvButton name={name} params={params} />
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact /> : children(q.data)}
    </section>
  )
}

function Table({ cols, rows, empty = 'Nothing in this period.', min = 640 }) {
  if (!rows.length) return <EmptyState compact icon={BarChart3} title="Nothing to Show" text={`${empty} Try a wider date range or another vacancy.`} />
  return (
    <div className="overflow-x-auto -mx-4">
      <table className="w-full min-w-full text-sm" style={{ minWidth: min }}>
        <thead className="table-head"><tr>
          {cols.map((c) => <th key={c.key} scope="col" className={`px-4 py-2 font-medium ${c.num ? 'text-end' : 'text-start'}`}>{c.label}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((c) => <td key={c.key} className={`px-4 py-2 ${c.num ? 'text-end tabular-nums' : ''}`}>{c.render ? c.render(r) : r[c.key] ?? '—'}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const vacancyCol = { key: 'vacancy', label: 'Vacancy', render: (r) => (r.vacancy_id ? <Link className="hover:text-brand-700" to={`/hiring/vacancies/${r.vacancy_id}`}><span className="font-mono text-xs" dir="ltr">{r.code}</span> {r.title}</Link> : '—') }

function Funnel({ data }) {
  const steps = data.summary.steps || []
  const top = Math.max(1, ...steps.map((s) => s.count))
  const dropped = data.summary.dropped_after || {}
  return (
    <div className="space-y-4">
      <ol className="space-y-2" aria-label="Hiring funnel">
        {steps.map((s, i) => (
          <li key={s.step} className="grid grid-cols-[5.5rem_1fr_auto] sm:grid-cols-[6.5rem_1fr_auto] items-center gap-2 sm:gap-3 text-sm" data-testid={`funnel-${s.step}`}>
            <span className="font-medium text-slate-700">{STEP_LABEL[s.step] || cap(s.step)}</span>
            <span className="h-6 rounded bg-slate-100 overflow-hidden" aria-hidden="true">
              <span className="block h-full rounded bg-brand-500" style={{ width: `${Math.max(s.count ? 2 : 0, (100 * s.count) / top)}%` }} />
            </span>
            <span className="tabular-nums text-slate-800 whitespace-nowrap text-end sm:min-w-[9rem]">
              <strong>{num(s.count)}</strong>
              <span className="text-slate-500"> · {pct(s.of_applied)} of applied</span>
              {i > 0 && s.drop_off !== null && <span className="block text-xs text-red-700">−{pct(s.drop_off)} from {STEP_LABEL[steps[i - 1].step].toLowerCase()}</span>}
            </span>
          </li>
        ))}
      </ol>
      {Object.keys(dropped).length > 0 && (
        <p className="text-xs text-slate-600">Rejected or withdrew after: {Object.entries(dropped).map(([k, n]) => `${STEP_LABEL[k] || k} ${n}`).join(' · ')}</p>
      )}
      <details>
        <summary className="cursor-pointer text-sm text-brand-700">Per vacancy ({data.rows.length})</summary>
        <div className="mt-2">
          <Table rows={data.rows} cols={[vacancyCol, ...Object.keys(STEP_LABEL).map((k) => ({ key: k, label: STEP_LABEL[k], num: true }))]} />
        </div>
      </details>
    </div>
  )
}

/* §70 (REC-06): did each hiring manager return the shortlist within the working days allowed (last 90 days) */
function ShortlistSla() {
  const q = useQuery({ queryKey: ['hiring', 'reports', 'shortlist-sla'], queryFn: () => api.get('/api/recruit/shortlist/sla').then((r) => r.data), staleTime: 60_000 })
  return (
    <section className="card p-4 space-y-3" aria-labelledby="rep-shortlist-sla" data-testid="report-shortlist-sla">
      <div>
        <h3 id="rep-shortlist-sla" className="font-semibold text-slate-900">Manager Shortlist On Time</h3>
        <p className="text-xs text-slate-500">Applicants HR sent to each hiring manager in the last 90 days{q.data ? `, decided within ${plural(q.data.sla_days, 'working day')}` : ''}. All vacancies; the filters above do not apply.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact /> : !(q.data.managers || []).length ? (
        <EmptyState compact icon={BarChart3} title="Nothing to Show" text="Nobody was sent to a hiring manager in the last 90 days." testid="report-shortlist-sla-empty" />
      ) : (
        <Table min={600} rows={q.data.managers} cols={[
          { key: 'manager_name', label: 'Manager' },
          { key: 'on_time', label: 'On Time', num: true }, { key: 'late', label: 'Late', num: true },
          { key: 'waiting', label: 'Waiting', num: true },
          { key: 'overdue', label: 'Overdue', num: true, render: (r) => (r.overdue ? <span className="font-semibold text-amber-800">{r.overdue}</span> : 0) },
          { key: 'on_time_pct', label: 'On Time %', num: true, render: (r) => pct(r.on_time_pct) },
        ]} />
      )}
    </section>
  )
}

// §74: days per hiring stage (left in the period), those still in it, then the steps after selection
function StageTimes({ data }) {
  const days = (n) => (n === null || n === undefined ? '—' : `${n} d`)
  const rows = [...data.summary.stages, ...data.summary.steps.map((s) => ({ ...s, stage: s.step, still_in: null }))]
  return (
    <div className="space-y-2">
      <Table min={560} rows={rows} empty="No application left a stage in this period." cols={[
        { key: 'label', label: 'Stage' }, { key: 'count', label: 'Left', num: true },
        { key: 'average', label: 'Average', num: true, render: (r) => days(r.average) }, { key: 'median', label: 'Median', num: true, render: (r) => days(r.median) },
        { key: 'longest', label: 'Longest', num: true, render: (r) => days(r.longest) },
        { key: 'still_in', label: 'Still In (Days So Far)', num: true, render: (r) => (r.still_in == null ? '' : r.still_in ? `${r.still_in} (${days(r.still_average)})` : '0') }]} />
      {data.summary.left_out > 0 && (
        <p className="text-xs text-slate-500" data-testid="stage-times-left-out">{plural(data.summary.left_out, 'application')} from before the stage history began left out.</p>
      )}
    </div>
  )
}

function Stat({ label, s }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-2xl font-semibold tabular-nums text-slate-900">{s.average === null ? '—' : `${s.average} days`}</p>
      <p className="text-xs text-slate-500">{s.count ? `Median ${s.median} · ${s.min} to ${s.max} days · ${s.count} people` : 'No one yet'}</p>
    </div>
  )
}

export default function Reports() {
  const [f, setF] = useState({ vacancy: '', entity: '', from: '', to: '' })
  const vacancies = useVacancyList({})
  const entities = useEntities()
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const bad = f.from && f.to && f.from > f.to ? 'From is after To' : ''
  const params = { ...(f.vacancy ? { vacancy_id: Number(f.vacancy) } : {}), ...(f.entity ? { entity_id: Number(f.entity) } : {}), ...(f.from ? { from: f.from } : {}), ...(f.to ? { to: f.to } : {}) }
  const on = !bad
  return (
    <div className="space-y-4" data-testid="reports-page">
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div className="min-w-[14rem] flex-1">
          <label className="label" htmlFor="rep-vacancy">Vacancy</label>
          <select id="rep-vacancy" className="input" value={f.vacancy} onChange={set('vacancy')} data-testid="report-vacancy">
            <option value="">All vacancies</option>
            {(vacancies.data || []).map((v) => <option key={v.id} value={v.id}>{v.code} · {v.title}</option>)}
          </select>
        </div>
        {(entities.data || []).length > 1 && (
          <div>
            <label className="label" htmlFor="rep-entity">Company</label>
            <select id="rep-entity" className="input" value={f.entity} onChange={set('entity')} data-testid="report-entity">
              <option value="">All companies</option>
              {entities.data.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </select>
          </div>
        )}
        <div>
          <label className="label" htmlFor="rep-from">Applied from</label>
          <input id="rep-from" type="date" className="input" max={f.to || undefined} value={f.from} onChange={set('from')} {...invalidProps('rep-from', bad)} data-testid="report-from" />
        </div>
        <div>
          <label className="label" htmlFor="rep-to">To</label>
          <input id="rep-to" type="date" className="input" min={f.from || undefined} value={f.to} onChange={set('to')} data-testid="report-to" />
        </div>
        <div className="w-full"><FieldError id="rep-from-error" text={bad} /></div>
      </div>
      <p className="text-xs text-slate-500">Dates are when people applied (interviewers: the interview date; cost: when the post was made).</p>

      <Section name="funnel" title="Funnel" note="How far applications got, and how many dropped at each step." params={params} enabled={on} testid="report-funnel">
        {(d) => (d.summary.applications ? <Funnel data={d} /> : <EmptyState compact icon={BarChart3} title="No Applications in This Period" text="Try a wider date range or another vacancy." />)}
      </Section>

      <Section name="stage-times" title="Time per Stage" params={params} enabled={on} testid="report-stage-times"
        note="Days in each stage, for applications that left it between these dates; then offer and joining (§74).">
        {(d) => <StageTimes data={d} />}
      </Section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section name="time-to-hire" title="Time to Hire" note="Days from applying to selected, and to joining." params={params} enabled={on}>
          {(d) => (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <Stat label="To selected" s={d.summary.to_selected} />
                <Stat label="To joining" s={d.summary.to_joined} />
              </div>
              {d.rows.length > 0 && (
                <details>
                  <summary className="cursor-pointer text-sm text-brand-700">Each person ({d.rows.length})</summary>
                  <div className="mt-2">
                    <Table min={520} rows={d.rows} cols={[vacancyCol, { key: 'source', label: 'Source', render: (r) => CHANNELS[r.source] || cap(r.source) },
                      { key: 'days_to_select', label: 'Days to Select', num: true }, { key: 'days_to_join', label: 'Days to Join', num: true }]} />
                  </div>
                </details>
              )}
            </div>
          )}
        </Section>

        <Section name="offers" title="Offers" note="Offers made to selected people and what they answered." params={params} enabled={on}>
          {(d) => (
            <div className="space-y-3">
              <dl className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-sm">
                {[['Offered', d.summary.offered], ['Accepted', d.summary.accepted], ['Declined', d.summary.declined], ['Expired', d.summary.expired],
                  ['Waiting', d.summary.waiting], ['Acceptance', pct(d.summary.acceptance_rate)]].map(([l, v]) => (
                  <div key={l} className="rounded-lg border border-slate-200 p-2"><dt className="text-xs text-slate-500">{l}</dt><dd className="text-lg font-semibold tabular-nums">{v ?? 0}</dd></div>
                ))}
              </dl>
              {d.rows.length > 0 && (
                <details>
                  <summary className="cursor-pointer text-sm text-brand-700">Per vacancy ({d.rows.length})</summary>
                  <div className="mt-2">
                    <Table min={560} rows={d.rows} cols={[vacancyCol, { key: 'offered', label: 'Offered', num: true }, { key: 'accepted', label: 'Accepted', num: true },
                      { key: 'declined', label: 'Declined', num: true }, { key: 'joined', label: 'Joined', num: true }, { key: 'acceptance_rate', label: 'Rate', num: true, render: (r) => pct(r.acceptance_rate) }]} />
                  </div>
                </details>
              )}
            </div>
          )}
        </Section>
      </div>

      <Section name="sources" title="Sources" note="Where applicants came from and how far they got." params={params} enabled={on}>
        {(d) => (
          <Table rows={d.rows} cols={[
            { key: 'source', label: 'Source', render: (r) => CHANNELS[r.source] || cap(r.source) },
            { key: 'applicants', label: 'Applicants', num: true }, { key: 'screened', label: 'Screened', num: true },
            { key: 'interviewed', label: 'Interviewed', num: true }, { key: 'selected', label: 'Selected', num: true },
            { key: 'joined', label: 'Joined', num: true }, { key: 'join_rate', label: 'Join Rate', num: true, render: (r) => pct(r.join_rate) },
          ]} />
        )}
      </Section>

      <Section name="cost" title="Cost per Hire" note="Posting spend (cost on each post) and agency fees for joiners from agencies, in each vacancy's currency." params={params} enabled={on}>
        {(d) => (
          <div className="space-y-3">
            {Object.keys(d.summary.by_currency || {}).length > 0 && (
              <ul className="flex flex-wrap gap-3">
                {Object.entries(d.summary.by_currency).map(([cur, x]) => (
                  <li key={cur} className="rounded-lg border border-slate-200 p-3 text-sm">
                    <p className="text-xs text-slate-500">{cur === '-' ? 'Total' : cur}</p>
                    <p className="text-lg font-semibold tabular-nums">{x.cost_per_hire === null ? '—' : money(x.cost_per_hire, cur)} <span className="text-xs font-normal text-slate-500">a hire</span></p>
                    <p className="text-xs text-slate-500">{money(x.total_cost, cur)} spent · {x.joined} joined</p>
                  </li>
                ))}
              </ul>
            )}
            <Table min={720} rows={d.rows} cols={[vacancyCol,
              { key: 'posting_cost', label: 'Posting', num: true, render: (r) => money(r.posting_cost, r.currency || 'INR') },
              { key: 'agency_fees', label: 'Agency Fees', num: true, render: (r) => money(r.agency_fees, r.currency || 'INR') },
              { key: 'total_cost', label: 'Total', num: true, render: (r) => money(r.total_cost, r.currency || 'INR') },
              { key: 'joined', label: 'Joined', num: true },
              { key: 'cost_per_hire', label: 'Per Hire', num: true, render: (r) => (r.cost_per_hire === null ? '—' : money(r.cost_per_hire, r.currency || 'INR')) },
            ]} />
          </div>
        )}
      </Section>

      <Section name="campaigns" title="By Campaign" params={params} enabled={on} testid="report-campaigns"
        note="Campaigns whose dates touch the period (the vacancy filter: campaigns with it). Spend: posts started in its dates and agency fees of its joiners.">
        {(d) => (
          <Table min={860} rows={d.rows} empty="No campaign in this period." cols={[
            { key: 'name', label: 'Campaign', render: (r) => <Link className="hover:text-brand-700 [overflow-wrap:anywhere]" to={`/hiring/campaigns/${r.campaign_id}`}>{r.name}</Link> },
            { key: 'dates', label: 'Dates', render: (r) => <span className="whitespace-nowrap">{fmtDay(r.starts_on)} – {fmtDay(r.ends_on)}</span> },
            { key: 'status', label: 'Status', render: (r) => cap(r.status) },
            { key: 'budget', label: 'Budget', num: true, render: (r) => (r.budget == null ? '—' : money(r.budget, r.currency)) },
            { key: 'spend', label: 'Spend', num: true, render: (r) => money(r.spend, r.currency) },
            { key: 'applications', label: 'Applications', num: true }, { key: 'shortlisted', label: 'Shortlisted', num: true },
            { key: 'hired', label: 'Hired', num: true },
            { key: 'cost_per_hire', label: 'Per Hire', num: true, render: (r) => (r.cost_per_hire == null ? '—' : money(r.cost_per_hire, r.currency)) },
          ]} />
        )}
      </Section>

      <ShortlistSla />

      <Section name="interviewers" title="Interviewer Load" note="Interviews per person and scorecards sent within a day of the interview." params={params} enabled={on}>
        {(d) => (
          <Table min={760} rows={d.rows} empty="No interviews in this period." cols={[
            { key: 'name', label: 'Interviewer', render: (r) => r.name || `#${r.interviewer_id}` },
            { key: 'interviews', label: 'Interviews', num: true }, { key: 'done', label: 'Done', num: true }, { key: 'upcoming', label: 'Upcoming', num: true },
            { key: 'no_show', label: 'No-show', num: true }, { key: 'minutes', label: 'Hours', num: true, render: (r) => (r.minutes / 60).toFixed(1) },
            { key: 'on_time', label: 'Cards on Time', num: true }, { key: 'late', label: 'Late', num: true }, { key: 'missing', label: 'Missing', num: true },
            { key: 'on_time_rate', label: 'On Time', num: true, render: (r) => pct(r.on_time_rate) },
          ]} />
        )}
      </Section>
    </div>
  )
}
