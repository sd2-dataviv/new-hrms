import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { cellText } from './reportBuilderCommon'
import { cssColor } from '../services/themeColors'

/* Roadmap 35 A: a saved report's chart (bar, line, pie or one big number) from its result.
 * Series colours: the validated categorical order (dataviz reference palette), never cycled. */

export const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
const OTHER = '#9ca3af'
const MAX_SLICES = 7
const MAX_POINTS = 60

const isNum = (v) => typeof v === 'number' && Number.isFinite(v)

/* The y columns: the chosen ones, or (a pivot without a choice) every number column but the row total */
export function chartSeries(result, chart) {
  const cols = result?.columns || []
  const ys = (chart?.y || []).filter((k) => cols.some((c) => c.key === k))
  if (ys.length) return ys
  return cols.filter((c, i) => i > 0 && c.type === 'number' && !c.key.startsWith('total__')).map((c) => c.key).slice(0, 6)
}

function rowsFor(result, chart, ys) {
  const cols = result.columns
  const xi = cols.findIndex((c) => c.key === chart.x)
  return result.rows.slice(0, MAX_POINTS).map((r) => {
    const o = { _x: xi >= 0 ? (cellText(r[xi], cols[xi].type) || '–') : '' }
    for (const k of ys) {
      const v = r[cols.findIndex((c) => c.key === k)]
      o[k] = isNum(v) ? v : null
    }
    return o
  })
}

const fmt = (v) => (isNum(v) ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : '–')

export default function ReportChart({ result, chart, height = 260, testid = 'rb-chart' }) {
  if (!result || !chart?.type) return null
  const axis = { fontSize: 11, fill: cssColor('--slate-500') }
  const cols = result.columns || []
  const label = (k) => cols.find((c) => c.key === k)?.label || k
  const ys = chartSeries(result, chart)
  const masked = ys.some((k) => (result.masked || []).includes(k))
  if (masked) return <p className="text-xs text-slate-500" data-testid={testid}>The chart is hidden: some of its values are masked for you.</p>
  if (!result.rows?.length) return <p className="text-xs text-slate-500" data-testid={testid}>No rows to chart.</p>

  if (chart.type === 'number') {
    const k = ys[0] || cols.find((c) => c.type === 'number')?.key
    const i = cols.findIndex((c) => c.key === k)
    const v = result.totals?.[i] ?? result.rows[0]?.[i]
    return (
      <div className="py-2" data-testid={testid}>
        <p className="text-3xl font-semibold tracking-tight text-slate-900 tabular-nums">{fmt(v)}</p>
        <p className="text-xs text-slate-500 mt-1">{label(k)}{result.totals ? ' (total)' : ''}</p>
      </div>
    )
  }

  const data = rowsFor(result, chart, ys)
  const more = result.rows.length > MAX_POINTS ? <p className="text-[11px] text-slate-500">The first {MAX_POINTS} rows are charted.</p> : null
  const tip = <Tooltip formatter={(v, k) => [fmt(v), label(k)]} labelFormatter={(x) => x} cursor={{ fill: 'rgba(15,23,42,0.04)' }} />
  const legend = ys.length > 1 ? <Legend formatter={(k) => <span className="text-xs text-slate-700">{label(k)}</span>} /> : null

  if (chart.type === 'pie') {
    const k = ys[0]
    const sorted = data.filter((d) => isNum(d[k]) && d[k] > 0).sort((a, b) => b[k] - a[k])
    const slices = sorted.slice(0, MAX_SLICES).map((d) => ({ name: d._x, value: d[k] }))
    const rest = sorted.slice(MAX_SLICES).reduce((s, d) => s + d[k], 0)
    if (rest > 0) slices.push({ name: 'Other', value: rest })
    return (
      <div data-testid={testid} role="img" aria-label={`Pie chart of ${label(k)}`}>
        <ResponsiveContainer width="100%" height={height}>
          <PieChart>
            <Pie data={slices} dataKey="value" nameKey="name" innerRadius="45%" outerRadius="80%" stroke="#ffffff" strokeWidth={2}>
              {slices.map((s, i) => <Cell key={s.name} fill={s.name === 'Other' && rest > 0 && i === slices.length - 1 ? OTHER : SERIES[i]} />)}
            </Pie>
            <Tooltip formatter={(v) => fmt(v)} />
            <Legend formatter={(n) => <span className="text-xs text-slate-700">{n}</span>} />
          </PieChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const Chart = chart.type === 'line' ? LineChart : BarChart
  return (
    <div data-testid={testid} role="img" aria-label={`${chart.type === 'line' ? 'Line' : 'Bar'} chart of ${ys.map(label).join(', ')} by ${label(chart.x)}`}>
      <ResponsiveContainer width="100%" height={height}>
        <Chart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }} barCategoryGap="20%" barGap={2}>
          <CartesianGrid stroke={cssColor('--slate-100')} vertical={false} />
          <XAxis dataKey="_x" tick={axis} tickLine={false} axisLine={{ stroke: cssColor('--slate-300') }} interval="preserveStartEnd" minTickGap={8} />
          <YAxis tick={axis} tickLine={false} axisLine={false} width={56} tickFormatter={(v) => v.toLocaleString(undefined, { notation: 'compact' })} />
          {tip}
          {legend}
          {ys.map((k, i) => (chart.type === 'line'
            ? <Line key={k} type="monotone" dataKey={k} stroke={SERIES[i]} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: '#ffffff' }} activeDot={{ r: 5 }} />
            : <Bar key={k} dataKey={k} fill={SERIES[i]} radius={[4, 4, 0, 0]} maxBarSize={36} stroke="#ffffff" strokeWidth={ys.length > 1 ? 1 : 0} />))}
        </Chart>
      </ResponsiveContainer>
      {more}
    </div>
  )
}
