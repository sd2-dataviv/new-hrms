import { BarChart3, Calculator, GitMerge, Plus, Table2, Trash2 } from 'lucide-react'
import { FieldError, errProps } from './journeyCommon'
import { aggKey, blankDefinition, fieldOf, groupKey, outputColumns } from './reportBuilderCommon'

/* Roadmap 35 A: the report editor's QueryBuilder steps (formula columns, a second dataset joined on the
 * groups, pivot / totals, the chart). The server checks everything again (services/report_engine.py). */

export function ExtraStep({ n, icon: Icon, title, hint, testid, children }) {
  return (
    <section className="card p-4 space-y-3 min-w-0" aria-labelledby={`rb-step-${n}`} data-testid={testid}>
      <h2 id={`rb-step-${n}`} className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-brand-50 text-brand-700 text-xs" aria-hidden="true">{n}</span>
        <Icon size={15} className="text-slate-500" aria-hidden="true" /> {title}
      </h2>
      {hint && <p className="text-xs text-slate-500">{hint}</p>}
      {children}
    </section>
  )
}

const slug = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').replace(/^(\d)/, 'c_$1').slice(0, 30)
const FUNCS = 'round(x, 2) · abs(x) · min(a, b) · max(a, b) · if(a > b, x, y) · pct(part, whole) · days(from, to) · coalesce(a, b)'

/* 6. formula columns */
export function CalcStep({ ds, cat, def, set, err }) {
  const calc = def.calc || []
  const base = outputColumns({ ...def, calc: [] }, ds, cat)
  const update = (i, patch) => set({ calc: calc.map((c, j) => (j === i ? { ...c, ...patch } : c)) })
  return (
    <ExtraStep n={6} icon={Calculator} title="Formula Columns" testid="rb-step-calc"
      hint="Work out a new column from the others, row by row (and again on the totals row). Use the column names below.">
      <p className="text-xs text-slate-600 break-words" data-testid="rb-calc-columns">
        <span className="font-medium">Columns: </span>
        {base.map((c, i) => <span key={c.key}>{i > 0 && ' · '}<code className="text-[11px] bg-slate-100 rounded px-1">{c.key}</code> {c.label}</span>)}
      </p>
      <p className="text-[11px] text-slate-500">+ − * / ( ) and {FUNCS}</p>
      <ul className="space-y-3">
        {calc.map((c, i) => {
          const e = err(`definition.calc.${i}`)
          return (
            <li key={i} className="rounded-lg border border-slate-200 p-3 space-y-2 min-w-0" data-testid={`rb-calc-${i}`}>
              <div className="grid grid-cols-1 sm:grid-cols-[minmax(0,1fr)_6rem] gap-2">
                <div className="min-w-0">
                  <label className="label" htmlFor={`rb-calc-${i}-label`}>Column name</label>
                  <input id={`rb-calc-${i}-label`} className="input" maxLength={60} value={c.label || ''}
                    onChange={(ev) => update(i, { label: ev.target.value, key: slug(ev.target.value) })} />
                </div>
                <div>
                  <label className="label" htmlFor={`rb-calc-${i}-dec`}>Decimals</label>
                  <select id={`rb-calc-${i}-dec`} className="input" value={c.decimals ?? 2} onChange={(ev) => update(i, { decimals: Number(ev.target.value) })}>
                    {[0, 1, 2, 3, 4].map((d) => <option key={d} value={d}>{d}</option>)}
                  </select>
                </div>
              </div>
              <div>
                <label className="label" htmlFor={`rb-calc-${i}-formula`}>Formula</label>
                <input id={`rb-calc-${i}-formula`} className="input font-mono text-sm" maxLength={300} placeholder="sum__gross - sum__net"
                  value={c.formula || ''} onChange={(ev) => update(i, { formula: ev.target.value })} {...errProps(`rb-calc-${i}-formula`, e)}
                  data-testid={`rb-calc-${i}-formula`} />
                <FieldError id={`rb-calc-${i}-formula-error`} text={e} />
              </div>
              <p className="text-[11px] text-slate-500">Its name in other formulas: <code>{c.key || '…'}</code></p>
              <button type="button" className="btn-secondary text-xs" onClick={() => set({ calc: calc.filter((_, j) => j !== i) })}>
                <Trash2 size={13} aria-hidden="true" /> Remove
              </button>
            </li>
          )
        })}
      </ul>
      {calc.length < 10 && (
        <button type="button" className="btn-secondary text-sm" data-testid="rb-add-calc"
          onClick={() => set({ calc: [...calc, { label: '', key: '', formula: '', decimals: 2 }] })}>
          <Plus size={14} aria-hidden="true" /> Add a Formula Column
        </button>
      )}
    </ExtraStep>
  )
}

/* 7. a second dataset joined on the groups */
export function CombineStep({ ds, cat, def, set, err, renderFilters }) {
  const groups = (def.group_by || []).filter((g) => g.field)
  const comb = def.combine
  const rd = comb?.definition
  const rds = rd ? cat.datasets.find((d) => d.key === rd.dataset) : null
  const setRd = (patch) => set({ combine: { ...comb, definition: { ...rd, ...patch } } })
  const start = (key) => {
    const nd = cat.datasets.find((d) => d.key === key)
    const b = blankDefinition(nd)
    const gb = groups.map((g) => {
      const f = fieldOf(ds, g.field)
      const same = fieldOf(nd, g.field)?.can_group ? g.field : nd.fields.find((x) => x.can_group && x.type === f?.type)?.key
      return same ? { field: same, ...(g.bucket ? { bucket: g.bucket } : {}) } : { field: '' }
    })
    set({ combine: { how: comb?.how || 'left', definition: { ...b, fields: [], group_by: gb, aggregates: [{ fn: 'count', field: '' }] } } })
  }
  const e = err('definition.combine')
  if (!groups.length) {
    return (
      <ExtraStep n={7} icon={GitMerge} title="Add a Second Dataset" testid="rb-step-combine"
        hint="Group the report first (step 4): the second dataset is joined on the same groups, e.g. person and month." />
    )
  }
  return (
    <ExtraStep n={7} icon={GitMerge} title="Add a Second Dataset" testid="rb-step-combine"
      hint="Side by side with a second dataset, matched on the groups: attendance days against pay, leave against overtime…">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <div className="min-w-0">
          <label className="label" htmlFor="rb-comb-ds">Second dataset</label>
          <select id="rb-comb-ds" className="input" value={rd?.dataset || ''} data-testid="rb-comb-ds"
            onChange={(ev) => (ev.target.value ? start(ev.target.value) : set({ combine: null }))} {...errProps('rb-comb-ds', e)}>
            <option value="">None</option>
            {cat.datasets.map((d) => <option key={d.key} value={d.key} disabled={!d.allowed}>{d.label}</option>)}
          </select>
        </div>
        {rd && (
          <div className="min-w-0">
            <label className="label" htmlFor="rb-comb-how">Rows</label>
            <select id="rb-comb-how" className="input" value={comb.how || 'left'} onChange={(ev) => set({ combine: { ...comb, how: ev.target.value } })}>
              <option value="left">All of the first part</option>
              <option value="inner">Only where both have rows</option>
              <option value="full">Everything from both</option>
            </select>
          </div>
        )}
      </div>
      <FieldError id="rb-comb-ds-error" text={e} />
      {rds && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {groups.map((g, i) => {
              const lf = fieldOf(ds, g.field)
              const opts = rds.fields.filter((f) => f.can_group)
              const ge = err(`definition.combine.definition.group_by.${i}`) || (i === 0 ? err('definition.combine.definition.group_by') : '')
              const cur = rd.group_by?.[i] || {}
              return (
                <div key={i} className="min-w-0">
                  <label className="label" htmlFor={`rb-comb-g${i}`}>Match “{lf?.label || g.field}” with</label>
                  <select id={`rb-comb-g${i}`} className="input" value={cur.field || ''} {...errProps(`rb-comb-g${i}`, ge)}
                    onChange={(ev) => {
                      const gb = [...(rd.group_by || [])]
                      const f = fieldOf(rds, ev.target.value)
                      gb[i] = { field: ev.target.value, ...(f?.type === 'date' ? { bucket: g.bucket || 'month' } : {}) }
                      setRd({ group_by: gb })
                    }}>
                    <option value="">Choose…</option>
                    {opts.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
                  </select>
                  <FieldError id={`rb-comb-g${i}-error`} text={ge} />
                </div>
              )
            })}
          </div>
          <div className="space-y-2">
            <p className="label !mb-0">Its summaries</p>
            {(rd.aggregates || []).map((a, i) => {
              const fields = a.fn === 'sum' || a.fn === 'avg' ? rds.fields.filter((f) => f.type === 'number') : rds.fields
              const upd = (patch) => setRd({ aggregates: rd.aggregates.map((x, j) => (j === i ? { ...x, ...patch } : x)) })
              return (
                <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] gap-2 items-end min-w-0">
                  <select className="input" aria-label="Summary" value={a.fn} onChange={(ev) => upd({ fn: ev.target.value, field: ev.target.value === 'count' ? '' : (fields.find((f) => f.type === 'number')?.key || '') })}>
                    {Object.entries(cat.aggregates).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                  </select>
                  <select className="input" aria-label="Of" value={a.field || ''} onChange={(ev) => upd({ field: ev.target.value })}>
                    {a.fn === 'count' && <option value="">Rows</option>}
                    {fields.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
                  </select>
                  <button type="button" className="btn-secondary px-2 py-2" aria-label="Remove this summary"
                    onClick={() => setRd({ aggregates: rd.aggregates.filter((_, j) => j !== i) })}><Trash2 size={14} aria-hidden="true" /></button>
                </div>
              )
            })}
            <button type="button" className="btn-secondary text-sm" onClick={() => setRd({ aggregates: [...(rd.aggregates || []), { fn: 'count', field: '' }] })}>
              <Plus size={14} aria-hidden="true" /> Add a Summary
            </button>
          </div>
          {renderFilters(rds, rd, setRd)}
        </>
      )}
    </ExtraStep>
  )
}

/* 8. pivot, totals and the chart */
export function LayoutStep({ ds, cat, def, set, err }) {
  const groups = (def.group_by || []).filter((g) => g.field)
  const cols = outputColumns(def, ds, cat)
  const numbers = cols.filter((c) => {
    if (c.calc || c.key.startsWith('r__')) return true
    const a = (def.aggregates || []).find((x) => aggKey(x) === c.key)
    if (a) return true
    return fieldOf(ds, c.key)?.type === 'number'
  })
  const chart = def.chart || {}
  const setChart = (patch) => {
    const next = { ...chart, ...patch }
    set({ chart: next.type ? next : null })
  }
  const pe = err('definition.pivot')
  const ce = err('definition.chart')
  return (
    <ExtraStep n={8} icon={BarChart3} title="Layout and Chart" testid="rb-step-layout">
      <label className="flex items-center gap-2 text-sm min-h-9">
        <input type="checkbox" className="h-4 w-4" checked={!!def.totals} onChange={(e) => set({ totals: e.target.checked })} data-testid="rb-totals" />
        A totals row at the bottom
      </label>
      {groups.length === 2 && !def.combine?.definition && (
        <div className="max-w-sm">
          <label className="label flex items-center gap-1" htmlFor="rb-pivot"><Table2 size={13} aria-hidden="true" /> Spread across (pivot)</label>
          <select id="rb-pivot" className="input" value={def.pivot?.column || ''} {...errProps('rb-pivot', pe)} data-testid="rb-pivot"
            onChange={(e) => set({ pivot: e.target.value ? { column: e.target.value } : null })}>
            <option value="">No pivot</option>
            {groups.map((g) => <option key={groupKey(g)} value={groupKey(g)}>{fieldOf(ds, g.field)?.label || g.field}: its values as columns</option>)}
          </select>
          <FieldError id="rb-pivot-error" text={pe} />
        </div>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <div className="min-w-0">
          <label className="label" htmlFor="rb-chart-type">Chart</label>
          <select id="rb-chart-type" className="input" value={chart.type || ''} data-testid="rb-chart-type" {...errProps('rb-chart-type', ce)}
            onChange={(e) => setChart({ type: e.target.value, x: chart.x || cols[0]?.key, y: chart.y?.length ? chart.y : numbers.slice(0, 1).map((c) => c.key) })}>
            <option value="">No chart</option>
            <option value="bar">Bars</option><option value="line">Line</option><option value="pie">Pie</option><option value="number">One number</option>
          </select>
        </div>
        {chart.type && chart.type !== 'number' && (
          <div className="min-w-0">
            <label className="label" htmlFor="rb-chart-x">Labels from</label>
            <select id="rb-chart-x" className="input" value={chart.x || ''} onChange={(e) => setChart({ x: e.target.value })}>
              {cols.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
          </div>
        )}
      </div>
      {chart.type && !def.pivot?.column && (
        <fieldset className="min-w-0">
          <legend className="label">{chart.type === 'pie' || chart.type === 'number' ? 'Value' : 'Values (up to 6)'}</legend>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-3">
            {numbers.map((c) => {
              const on = (chart.y || []).includes(c.key)
              const single = chart.type === 'pie' || chart.type === 'number'
              return (
                <label key={c.key} className="flex items-center gap-2 text-sm min-h-9 min-w-0">
                  <input type={single ? 'radio' : 'checkbox'} name="rb-chart-y" className="h-4 w-4 shrink-0" checked={on}
                    onChange={() => setChart({ y: single ? [c.key] : on ? chart.y.filter((k) => k !== c.key) : [...(chart.y || []), c.key].slice(0, 6) })} />
                  <span className="truncate">{c.label}</span>
                </label>
              )
            })}
          </div>
        </fieldset>
      )}
      {chart.type && def.pivot?.column && <p className="text-xs text-slate-500">With a pivot, the chart shows each spread-out column.</p>}
      <FieldError id="rb-chart-type-error" text={ce} />
    </ExtraStep>
  )
}
