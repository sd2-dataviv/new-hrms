import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, ArrowDownUp, CalendarClock, Database, Download, Eye, FileSpreadsheet, FileText, Filter, Layers, ListChecks, Loader2, Lock,
  Pin, PinOff, Plus, Save, Share2, Sigma, Trash2, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps } from '../components/journeyCommon'
import { FormError, splitErrors } from '../components/expenseCommon'
import { BackLink, focusFirst } from '../components/performanceCommon'
import {
  BUCKET_LABELS, FREQ_LABELS, RB_KEYS, RUN_FORMAT_LABELS, ResultTable, RunStatus, blankDefinition, cleanDefinition,
  downloadRun, exportReport, fieldOf, fmtWhenShort, outputColumns, useCatalogue, useLibrary,
} from '../components/reportBuilderCommon'
import ReportChart from '../components/ReportChart'
import EmptyState from '../components/EmptyState'
import { useConfirm } from '../components/hiringCommon'
import { checkField, focusFirstError } from '../services/validate'
import { CalcStep, CombineStep, LayoutStep } from '../components/ReportExtras'

/* Phase 17 D: build or open one report (/report-builder/new, /report-builder/new?template=…, /report-builder/:id).
 *   Steps (stacked on a phone; beside the preview on a wide screen):
 *     1 Dataset   2 Fields (checkboxes by group)   3 Filters   4 Group and summarise   5 Sort and limit
 *   The preview (first 50 rows and the total) follows every change; the table scrolls inside its own box.
 *   HR saves (not an auditor), shares with HR users and managers, schedules an e-mail and exports Excel / CSV.
 *   Someone a report is shared with (a manager) only runs it as saved: their team's rows, masked where they may not see. */

const NO_VALUE = ['is_empty', 'not_empty']
const nice = (s) => String(s ?? '').replace(/_/g, ' ')

function defaultOp(f) {
  if (!f) return ''
  if (f.type === 'date') return 'relative'
  if (f.type === 'text') return f.options?.length ? 'in' : 'contains'
  if (f.type === 'number') return 'gt'
  if (f.type === 'bool') return 'is'
  return f.ops?.[0] || ''
}

function defaultValue(f, op) {
  if (!f || NO_VALUE.includes(op)) return undefined
  if (f.type === 'bool') return true
  if (f.type === 'date') return op === 'relative' ? 'last_month' : op === 'between' ? ['', ''] : ''
  if (f.type === 'number') return op === 'between' ? ['', ''] : ''
  if (['in', 'not_in'].includes(op)) return []
  return ''
}

const withDefaults = (d) => ({
  fields: [], filters: [], match: 'all', group_by: [], aggregates: [], sort: [], limit: null,
  calc: [], combine: null, pivot: null, totals: false, chart: null, ...d,
})

// The element to focus for a server error key ("definition.filters.2", "name", ...)
function errIds(key, def) {
  if (key === 'name') return ['rb-name']
  if (key === 'description') return ['rb-description']
  const m = key.match(/^definition(?:\.(\w+)(?:\.(\d+))?)?/)
  if (!m) return []
  const [, part, i] = m
  if (!part) return ['rb-dataset']
  if (part === 'dataset') return ['rb-dataset']
  if (part === 'fields') return [i !== undefined && def?.fields?.[i] ? `rb-field-${def.fields[i]}` : '', 'rb-fields-first']
  if (part === 'filters') return [`rb-filter-${i ?? 0}-value`, `rb-filter-${i ?? 0}-field`, 'rb-add-filter']
  if (part === 'group_by') return [`rb-group-${i ?? 0}`]
  if (part === 'aggregates') return [`rb-agg-${i ?? 0}-fn`, 'rb-add-agg']
  if (part === 'sort') return [`rb-sort-${i ?? 0}`, 'rb-add-sort']
  if (part === 'limit') return ['rb-limit']
  if (part === 'match') return ['rb-match']
  if (part === 'calc') return [`rb-calc-${i ?? 0}-formula`, `rb-calc-${i ?? 0}-label`, 'rb-add-calc']
  if (part === 'combine') return ['rb-comb-g0', 'rb-comb-ds']
  if (part === 'pivot') return ['rb-pivot']
  if (part === 'chart') return ['rb-chart-type']
  return []
}

function Step({ n, icon: Icon, title, children, testid, hint }) {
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

/* ─────────────────────────────────────────────────────────────── 2. fields */

function FieldsStep({ ds, def, set, err }) {
  const grouped = def.group_by.length > 0 || def.aggregates.length > 0
  const groups = useMemo(() => {
    const out = []
    for (const f of ds.fields) {
      let g = out.find((x) => x.name === f.group)
      if (!g) out.push((g = { name: f.group, fields: [] }))
      g.fields.push(f)
    }
    return out
  }, [ds])
  const chosen = new Set(def.fields)
  const toggle = (key) => set({ fields: chosen.has(key) ? def.fields.filter((k) => k !== key) : [...def.fields, key] })
  return (
    <Step n={2} icon={ListChecks} title="Fields" testid="rb-step-fields"
      hint={grouped ? 'With a group-by or a summary, the columns are the groups and the summaries (step 4).' : 'The columns of the report, in the order you tick them.'}>
      <div className={`space-y-3 ${grouped ? 'opacity-50' : ''}`}>
        {groups.map((g, gi) => (
          <fieldset key={g.name} className="min-w-0" disabled={grouped}>
            <legend className="label">{g.name}</legend>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-3 gap-y-1">
              {g.fields.map((f, fi) => (
                <label key={f.key} className="flex items-center gap-2 text-sm min-h-9 min-w-0">
                  <input type="checkbox" className="h-4 w-4 shrink-0" id={gi === 0 && fi === 0 ? 'rb-fields-first' : `rb-field-${f.key}`}
                    checked={chosen.has(f.key)} onChange={() => toggle(f.key)} data-testid={`rb-field-${f.key}`}
                    aria-describedby={f.sensitive ? `rb-sens-${f.key}` : undefined} />
                  <span className="truncate">{f.label}</span>
                  {f.sensitive && (
                    <span id={`rb-sens-${f.key}`} className="inline-flex items-center gap-0.5 text-[11px] text-amber-700 shrink-0">
                      <Lock size={11} aria-hidden="true" /> {f.can_see ? 'sensitive' : 'masked for you'}
                    </span>
                  )}
                </label>
              ))}
            </div>
          </fieldset>
        ))}
      </div>
      <FieldError id="rb-fields-error" text={err('definition.fields')} />
      {!grouped && def.fields.length > 0 && (
        <button type="button" className="btn-secondary text-xs" onClick={() => set({ fields: [] })}><X size={13} aria-hidden="true" /> Clear the Fields</button>
      )}
    </Step>
  )
}

/* ─────────────────────────────────────────────────────────────── 3. filters */

function ValueInput({ f, flt, onChange, cat, id, err }) {
  const op = flt.op
  const describe = errProps(id, err)
  if (!f || NO_VALUE.includes(op)) return null
  if (f.type === 'bool') {
    return (
      <select id={id} className="input" value={flt.value === false ? 'no' : 'yes'} onChange={(e) => onChange(e.target.value === 'yes')} {...describe}>
        <option value="yes">Yes</option><option value="no">No</option>
      </select>
    )
  }
  const pair = Array.isArray(flt.value) ? flt.value : ['', '']
  if (f.type === 'date') {
    if (op === 'relative') {
      return (
        <select id={id} className="input" value={flt.value || 'last_month'} onChange={(e) => onChange(e.target.value)} {...describe}>
          {Object.entries(cat.relative).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      )
    }
    if (op === 'between') {
      return (
        <div className="grid grid-cols-2 gap-2">
          <input id={id} type="date" className="input" aria-label="From" value={pair[0] || ''} onChange={(e) => onChange([e.target.value, pair[1]])} {...describe} />
          <input type="date" className="input" aria-label="To" value={pair[1] || ''} onChange={(e) => onChange([pair[0], e.target.value])} />
        </div>
      )
    }
    return <input id={id} type="date" className="input" aria-label="Date" value={flt.value || ''} onChange={(e) => onChange(e.target.value)} {...describe} />
  }
  if (f.type === 'number') {
    if (op === 'between') {
      return (
        <div className="grid grid-cols-2 gap-2">
          <input id={id} type="number" inputMode="decimal" className="input" aria-label="From" value={pair[0] ?? ''} onChange={(e) => onChange([e.target.value, pair[1]])} {...describe} />
          <input type="number" inputMode="decimal" className="input" aria-label="To" value={pair[1] ?? ''} onChange={(e) => onChange([pair[0], e.target.value])} />
        </div>
      )
    }
    return <input id={id} type="number" inputMode="decimal" className="input" aria-label="Number" value={flt.value ?? ''} onChange={(e) => onChange(e.target.value)} {...describe} />
  }
  if (['in', 'not_in'].includes(op)) {
    if (f.options?.length) {
      const set = new Set(Array.isArray(flt.value) ? flt.value : [])
      return (
        <fieldset className="min-w-0" {...describe}>
          <legend className="sr-only">Values</legend>
          <div className="relative max-h-40 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-2 grid grid-cols-1 sm:grid-cols-2 gap-x-3">
            {f.options.map((o, i) => (
              <label key={o} className="flex items-center gap-2 text-sm min-h-9 min-w-0">
                <input type="checkbox" className="h-4 w-4 shrink-0" id={i === 0 ? id : undefined} checked={set.has(o)}
                  onChange={() => onChange(set.has(o) ? [...set].filter((x) => x !== o) : [...set, o])} />
                <span className="truncate">{nice(o)}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )
    }
    return (
      <input id={id} className="input" placeholder="Values, separated by commas" value={Array.isArray(flt.value) ? flt.value.join(', ') : flt.value || ''}
        onChange={(e) => onChange(e.target.value)} {...describe} />
    )
  }
  if (f.options?.length && ['eq', 'ne'].includes(op)) {
    return (
      <select id={id} className="input" value={flt.value || ''} onChange={(e) => onChange(e.target.value)} {...describe}>
        <option value="">Choose…</option>
        {f.options.map((o) => <option key={o} value={o}>{nice(o)}</option>)}
      </select>
    )
  }
  return <input id={id} className="input" aria-label="Text" maxLength={200} value={flt.value || ''} onChange={(e) => onChange(e.target.value)} {...describe} />
}

function FiltersStep({ ds, cat, def, set, err, p = 'rb', n = 3, title = 'Filters', base = 'definition.filters' }) {
  const filterable = ds.fields.filter((f) => f.can_filter)
  const update = (i, patch) => set({ filters: def.filters.map((x, j) => (j === i ? { ...x, ...patch } : x)) })
  const add = () => {
    const f = filterable[0]
    const op = defaultOp(f)
    set({ filters: [...def.filters, { field: f.key, op, value: defaultValue(f, op) }] })
    setTimeout(() => document.getElementById(`${p}-filter-${def.filters.length}-field`)?.focus(), 0)
  }
  return (
    <Step n={n} icon={Filter} title={title} testid={`${p}-step-filters`} hint="Only the rows that match. Leave empty for every row.">
      {def.filters.length > 1 && (
        <div className="max-w-xs">
          <label className="label" htmlFor={`${p}-match`}>Rows that match</label>
          <select id={`${p}-match`} className="input" value={def.match} onChange={(e) => set({ match: e.target.value })}>
            <option value="all">All of the filters</option><option value="any">Any of the filters</option>
          </select>
        </div>
      )}
      <ul className="space-y-3">
        {def.filters.map((x, i) => {
          const f = fieldOf(ds, x.field)
          const e = err(`${base}.${i}`)
          return (
            <li key={i} className="rounded-lg border border-slate-200 p-3 space-y-2 min-w-0" data-testid={`${p}-filter-${i}`}>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className="min-w-0">
                  <label className="label" htmlFor={`${p}-filter-${i}-field`}>Field</label>
                  <select id={`${p}-filter-${i}-field`} className="input" value={x.field} onChange={(ev) => {
                    const nf = fieldOf(ds, ev.target.value)
                    const op = defaultOp(nf)
                    update(i, { field: nf.key, op, value: defaultValue(nf, op) })
                  }}>
                    {filterable.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
                  </select>
                </div>
                <div className="min-w-0">
                  <label className="label" htmlFor={`${p}-filter-${i}-op`}>Condition</label>
                  <select id={`${p}-filter-${i}-op`} className="input" value={x.op} onChange={(ev) => update(i, { op: ev.target.value, value: defaultValue(f, ev.target.value) })}>
                    {(f?.ops || []).map((o) => <option key={o} value={o}>{cat.ops[o] || o}</option>)}
                  </select>
                </div>
              </div>
              <ValueInput f={f} flt={x} cat={cat} id={`${p}-filter-${i}-value`} err={e} onChange={(value) => update(i, { value })} />
              <FieldError id={`${p}-filter-${i}-value-error`} text={e} />
              <button type="button" className="btn-secondary text-xs" onClick={() => set({ filters: def.filters.filter((_, j) => j !== i) })}
                aria-label={`Remove the filter on ${f?.label || x.field}`}>
                <Trash2 size={13} aria-hidden="true" /> Remove
              </button>
            </li>
          )
        })}
      </ul>
      {def.filters.length < (cat.limits?.filters || 20) && (
        <button type="button" id={`${p}-add-filter`} className="btn-secondary text-sm" onClick={add} data-testid={`${p}-add-filter`}>
          <Plus size={14} aria-hidden="true" /> Add a Filter
        </button>
      )}
    </Step>
  )
}

/* ─────────────────────────────────────────────────────────────── 4. group and summarise */

function aggFields(ds, fn) {
  if (fn === 'sum' || fn === 'avg') return ds.fields.filter((f) => f.type === 'number')
  if (fn === 'min' || fn === 'max') return ds.fields.filter((f) => ['number', 'date'].includes(f.type))
  return ds.fields
}

function GroupStep({ ds, cat, def, set, err }) {
  const groupable = ds.fields.filter((f) => f.can_group)
  const slots = [0, 1].slice(0, cat.limits?.groups || 2)
  const setGroup = (i, patch) => {
    const next = [...def.group_by]
    next[i] = { ...(next[i] || {}), ...patch }
    if (!next[i].field) next.splice(i)
    set({ group_by: next.filter(Boolean) })
  }
  const setAgg = (i, patch) => set({ aggregates: def.aggregates.map((a, j) => (j === i ? { ...a, ...patch } : a)) })
  return (
    <Step n={4} icon={Layers} title="Group and Summarise" testid="rb-step-group"
      hint="Optional: one row per group (up to two), with counts and totals. Without groups, a summary gives one row of totals.">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {slots.map((i) => {
          const g = def.group_by[i]
          const f = g ? fieldOf(ds, g.field) : null
          if (i > 0 && !def.group_by[0]) return null
          const e = err(`definition.group_by.${i}`)
          return (
            <div key={i} className="min-w-0 space-y-2">
              <div>
                <label className="label" htmlFor={`rb-group-${i}`}>{i === 0 ? 'Group by' : 'Then by'}</label>
                <select id={`rb-group-${i}`} className="input" value={g?.field || ''} {...errProps(`rb-group-${i}`, e)}
                  onChange={(ev) => setGroup(i, { field: ev.target.value, bucket: fieldOf(ds, ev.target.value)?.type === 'date' ? 'month' : undefined })}
                  data-testid={`rb-group-${i}`}>
                  <option value="">{i === 0 ? 'No grouping' : 'Nothing more'}</option>
                  {groupable.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
                </select>
              </div>
              {f?.type === 'date' && (
                <div>
                  <label className="label" htmlFor={`rb-group-${i}-bucket`}>Dates</label>
                  <select id={`rb-group-${i}-bucket`} className="input" value={g.bucket || 'day'} onChange={(ev) => setGroup(i, { bucket: ev.target.value })}>
                    {(cat.buckets || ['day', 'month', 'year']).map((b) => <option key={b} value={b}>{BUCKET_LABELS[b] || b}</option>)}
                  </select>
                </div>
              )}
              <FieldError id={`rb-group-${i}-error`} text={e} />
            </div>
          )
        })}
      </div>
      <div className="space-y-2">
        <p className="label !mb-0 flex items-center gap-1"><Sigma size={13} aria-hidden="true" /> Summaries</p>
        {def.aggregates.length === 0 && <p className="text-xs text-slate-500">{def.group_by.length ? 'A count of the rows in each group.' : 'None: every row is listed.'}</p>}
        <ul className="space-y-2">
          {def.aggregates.map((a, i) => {
            const e = err(`definition.aggregates.${i}`)
            const options = aggFields(ds, a.fn)
            return (
              <li key={i} className="rounded-lg border border-slate-200 p-3 space-y-2 min-w-0" data-testid={`rb-agg-${i}`}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div className="min-w-0">
                    <label className="label" htmlFor={`rb-agg-${i}-fn`}>Summary</label>
                    <select id={`rb-agg-${i}-fn`} className="input" value={a.fn} {...errProps(`rb-agg-${i}-fn`, e)} onChange={(ev) => {
                      const fn = ev.target.value
                      const ok = aggFields(ds, fn).some((o) => o.key === a.field)
                      setAgg(i, { fn, field: ok ? a.field : (fn === 'count' ? '' : aggFields(ds, fn)[0]?.key || '') })
                    }}>
                      {Object.entries(cat.aggregates).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select>
                  </div>
                  <div className="min-w-0">
                    <label className="label" htmlFor={`rb-agg-${i}-field`}>Of</label>
                    <select id={`rb-agg-${i}-field`} className="input" value={a.field || ''} onChange={(ev) => setAgg(i, { field: ev.target.value })}>
                      {a.fn === 'count' && <option value="">Rows</option>}
                      {options.map((o) => <option key={o.key} value={o.key}>{o.label}{o.sensitive && !o.can_see ? ' (masked for you)' : ''}</option>)}
                    </select>
                  </div>
                </div>
                <FieldError id={`rb-agg-${i}-fn-error`} text={e} />
                <button type="button" className="btn-secondary text-xs" onClick={() => set({ aggregates: def.aggregates.filter((_, j) => j !== i) })}>
                  <Trash2 size={13} aria-hidden="true" /> Remove
                </button>
              </li>
            )
          })}
        </ul>
        {def.aggregates.length < (cat.limits?.aggregates || 10) && (
          <button type="button" id="rb-add-agg" className="btn-secondary text-sm"
            onClick={() => set({ aggregates: [...def.aggregates, { fn: 'count', field: '' }] })} data-testid="rb-add-agg">
            <Plus size={14} aria-hidden="true" /> Add a Summary
          </button>
        )}
      </div>
    </Step>
  )
}

/* ─────────────────────────────────────────────────────────────── 5. sort and limit */

function SortStep({ ds, cat, def, set, err }) {
  const cols = outputColumns(def, ds, cat)
  const update = (i, patch) => set({ sort: def.sort.map((s, j) => (j === i ? { ...s, ...patch } : s)) })
  const le = err('definition.limit')
  return (
    <Step n={5} icon={ArrowDownUp} title="Sort and Limit" testid="rb-step-sort">
      <ul className="space-y-2">
        {def.sort.map((s, i) => {
          const e = err(`definition.sort.${i}`)
          return (
            <li key={i} className="grid grid-cols-[minmax(0,1fr)_auto_auto] gap-2 items-end min-w-0">
              <div className="min-w-0">
                <label className="label" htmlFor={`rb-sort-${i}`}>{i === 0 ? 'Sort by' : 'Then by'}</label>
                <select id={`rb-sort-${i}`} className="input" value={s.field} onChange={(ev) => update(i, { field: ev.target.value })} {...errProps(`rb-sort-${i}`, e)}>
                  {!cols.some((c) => c.key === s.field) && <option value={s.field}>Pick a column</option>}
                  {cols.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                </select>
              </div>
              <div>
                <label className="label" htmlFor={`rb-sort-${i}-dir`}>Order</label>
                <select id={`rb-sort-${i}-dir`} className="input" value={s.dir} onChange={(ev) => update(i, { dir: ev.target.value })}>
                  <option value="asc">A → Z, low → high</option><option value="desc">Z → A, high → low</option>
                </select>
              </div>
              <button type="button" className="btn-secondary px-2 py-2" onClick={() => set({ sort: def.sort.filter((_, j) => j !== i) })} aria-label="Remove this sort">
                <Trash2 size={14} aria-hidden="true" />
              </button>
              <FieldError id={`rb-sort-${i}-error`} text={e} />
            </li>
          )
        })}
      </ul>
      {def.sort.length < (cat.limits?.sort || 3) && cols.length > 0 && (
        <button type="button" id="rb-add-sort" className="btn-secondary text-sm"
          onClick={() => set({ sort: [...def.sort, { field: cols.find((c) => !def.sort.some((s) => s.field === c.key))?.key || cols[0].key, dir: 'asc' }] })}>
          <Plus size={14} aria-hidden="true" /> Add a Sort
        </button>
      )}
      <div className="max-w-xs">
        <label className="label" htmlFor="rb-limit">At most this many rows <span className="font-normal text-slate-400">(blank: all, up to {(cat.limits?.cap || 50000).toLocaleString()})</span></label>
        <input id="rb-limit" type="number" inputMode="numeric" min={1} max={cat.limits?.cap || 50000} className="input" value={def.limit ?? ''}
          onChange={(e) => set({ limit: e.target.value === '' ? null : e.target.value })} {...errProps('rb-limit', le)} />
        <FieldError id="rb-limit-error" text={le} />
      </div>
    </Step>
  )
}

/* ─────────────────────────────────────────────────────────────── share, schedule, runs */

function SharePanel({ report }) {
  const qc = useQueryClient()
  const [ids, setIds] = useState(() => (report.shared_with || []).map((p) => p.id))
  const [allHr, setAllHr] = useState(!!report.share_all_hr)
  const [q, setQ] = useState('')
  const [error, setError] = useState('')
  const targets = useQuery({ queryKey: ['rb-share-targets'], queryFn: () => api.get('/api/report-builder/share-targets').then((r) => r.data) })
  const save = useMutation({
    mutationFn: () => api.put(`/api/report-builder/reports/${report.id}/share`, { employee_ids: ids, all_hr: allHr }).then((r) => r.data),
    onSuccess: () => { setError(''); for (const k of RB_KEYS) qc.invalidateQueries({ queryKey: k }); toast.success('Sharing saved') },
    onError: (e) => setError(errorText(e, 'Could not share it')),
  })
  const list = (targets.data || []).filter((p) => !q || p.name.toLowerCase().includes(q.toLowerCase()))
  const chosen = new Set(ids)
  return (
    <section className="card p-4 space-y-3 min-w-0" aria-labelledby="rb-share-h" data-testid="rb-share">
      <h2 id="rb-share-h" className="flex items-center gap-2 text-sm font-semibold text-slate-900"><Share2 size={15} aria-hidden="true" /> Share</h2>
      <p className="text-xs text-slate-500">HR users see the rows their HR access allows; a manager sees only their team. Sensitive fields stay masked for anyone without the right.</p>
      <label className="flex items-center gap-2 text-sm min-h-9">
        <input type="checkbox" className="h-4 w-4" checked={allHr} onChange={(e) => setAllHr(e.target.checked)} data-testid="rb-share-all-hr" /> Every HR user
      </label>
      <div>
        <label className="label" htmlFor="rb-share-q">People (HR and managers)</label>
        <input id="rb-share-q" className="input" placeholder="Search by name" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {targets.isLoading ? <LoadingSpinner size="sm" /> : targets.error ? <LoadError error={targets.error} onRetry={targets.refetch} compact /> : (
        <div className="relative max-h-48 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-2 space-y-1" data-testid="rb-share-list">
          {list.length === 0 && <EmptyState compact title="No One Matches" text={q ? 'Try another name.' : 'There are no HR users or managers to share with yet.'} />}
          {list.map((p) => (
            <label key={p.id} className="flex items-center gap-2 text-sm min-h-9 min-w-0">
              <input type="checkbox" className="h-4 w-4 shrink-0" checked={chosen.has(p.id)} data-testid={`rb-share-${p.id}`}
                onChange={() => setIds(chosen.has(p.id) ? ids.filter((x) => x !== p.id) : [...ids, p.id])} />
              <span className="truncate">{p.name}</span>
              <span className="text-xs text-slate-500 shrink-0">{p.role === 'admin' ? 'HR' : 'Manager'}{p.department ? ` · ${p.department}` : ''}</span>
            </label>
          ))}
        </div>
      )}
      <FormError text={error} testid="rb-share-error" />
      <button type="button" className="btn-primary" onClick={() => save.mutate()} disabled={save.isPending} data-testid="rb-share-save">
        {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Share2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Sharing'}
      </button>
    </section>
  )
}

function SchedulePanel({ report }) {
  const qc = useQueryClient()
  const s = report.schedule || {}
  const [freq, setFreq] = useState(s.frequency || 'none')
  const [at, setAt] = useState(s.time || '08:00')
  const [to, setTo] = useState((s.recipients || []).join(', '))
  const [format, setFormat] = useState(s.format || 'xlsx')
  const [people, setPeople] = useState(() => s.recipient_ids || [])
  const [errors, setErrors] = useState({})
  const canTell = (report.shared_with || []).filter((p) => p.id)
  const [text, setText] = useState('')
  const submit = () => {
    setText('')
    if (freq !== 'none') {
      const errs = {}
      const rec = to.split(/[\s,;]+/).filter(Boolean)
      const bad = rec.filter((x) => !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x))
      if (!/^\d{2}:\d{2}$/.test(at || '')) errs.time = 'A time as HH:MM'
      if (bad.length) errs.recipients = `Not an e-mail address: ${bad.slice(0, 5).join(', ')}`
      else if (!rec.length && !people.length) errs.recipients = 'Add at least one e-mail address or person'
      else if (rec.length > 20) errs.recipients = 'At most 20 addresses'
      if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.put(`/api/report-builder/reports/${report.id}/schedule`, {
      frequency: freq, time: at, format, recipients: to.split(/[\s,;]+/).filter(Boolean), recipient_ids: people,
    }).then((r) => r.data),
    onSuccess: (r) => {
      setErrors({}); setText('')
      for (const k of RB_KEYS) qc.invalidateQueries({ queryKey: k })
      toast.success(r.schedule.frequency === 'none' ? 'Schedule turned off' : `Scheduled: ${FREQ_LABELS[r.schedule.frequency].toLowerCase()} at ${r.schedule.time}`)
    },
    onError: (e) => {
      const sp = splitErrors(e, ['time', 'recipients', 'recipient_ids', 'format', 'frequency'], 'Could not save the schedule')
      setErrors(sp.fields); setText(sp.text)
      focusFirst([sp.fields.time && 'rb-sched-time', sp.fields.recipients && 'rb-sched-to'])
    },
  })
  return (
    <section className="card p-4 space-y-3 min-w-0" aria-labelledby="rb-sched-h" data-testid="rb-schedule">
      <h2 id="rb-sched-h" className="flex items-center gap-2 text-sm font-semibold text-slate-900"><CalendarClock size={15} aria-hidden="true" /> Schedule</h2>
      <p className="text-xs text-slate-500">E-mailed as you, with today's dates ("last month" means the month before each send). Without e-mail (SMTP) set up, the file waits under the runs to download. People picked below get it in the app (and on their phone), run as them: only the rows they may see.</p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
        <div className="min-w-0">
          <label className="label" htmlFor="rb-sched-freq">How often</label>
          <select id="rb-sched-freq" className="input" value={freq} onChange={(e) => { setFreq(e.target.value); setErrors({}) }} data-testid="rb-sched-freq">
            {Object.entries(FREQ_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        {freq !== 'none' && (
          <>
            <div className="min-w-0">
              <label className="label" htmlFor="rb-sched-time">At</label>
              <input id="rb-sched-time" type="time" className="input" value={at} onChange={(e) => { setAt(e.target.value); setErrors((x) => ({ ...x, time: '' })) }} {...errProps('rb-sched-time', errors.time)} />
              <FieldError id="rb-sched-time-error" text={errors.time} />
            </div>
            <div className="min-w-0">
              <label className="label" htmlFor="rb-sched-format">File</label>
              <select id="rb-sched-format" className="input" value={format} onChange={(e) => setFormat(e.target.value)}>
                <option value="xlsx">Excel</option><option value="csv">CSV</option><option value="pdf">PDF</option>
              </select>
            </div>
          </>
        )}
      </div>
      {freq !== 'none' && (
        <div>
          <label className="label" htmlFor="rb-sched-to">E-mail to <span className="font-normal text-slate-400">(commas or spaces)</span></label>
          <input id="rb-sched-to" className="input" inputMode="email" placeholder="hr@company.com, ops@company.com" value={to} onChange={(e) => { setTo(e.target.value); setErrors((x) => ({ ...x, recipients: '' })) }}
            {...errProps('rb-sched-to', errors.recipients)} data-testid="rb-sched-to" />
          <FieldError id="rb-sched-to-error" text={errors.recipients} />
        </div>
      )}
      {freq !== 'none' && (
        <fieldset className="min-w-0" data-testid="rb-sched-people">
          <legend className="label">Tell in the app <span className="font-normal text-slate-400">(people it is shared with)</span></legend>
          {canTell.length === 0 ? <p className="text-xs text-slate-500">Share the report first to pick people.</p> : (
            <div className="relative max-h-40 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-2 space-y-1">
              {canTell.map((p) => (
                <label key={p.id} className="flex items-center gap-2 text-sm min-h-9 min-w-0">
                  <input type="checkbox" className="h-4 w-4 shrink-0" checked={people.includes(p.id)} data-testid={`rb-sched-person-${p.id}`}
                    onChange={() => { setPeople(people.includes(p.id) ? people.filter((x) => x !== p.id) : [...people, p.id]); setErrors((x) => ({ ...x, recipients: '', recipient_ids: '' })) }} />
                  <span className="truncate">{p.name}</span>
                </label>
              ))}
            </div>
          )}
          <FieldError id="rb-sched-people-error" text={errors.recipient_ids} />
        </fieldset>
      )}
      <FormError text={text} testid="rb-sched-error" />
      <button type="button" className="btn-primary" onClick={submit} disabled={save.isPending} data-testid="rb-sched-save">
        {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CalendarClock size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Schedule'}
      </button>
    </section>
  )
}

function ReportRuns({ reportId }) {
  const [busy, setBusy] = useState(null)
  const { data = [], isLoading, error, refetch } = useQuery({
    queryKey: ['rb-runs', reportId],
    queryFn: () => api.get('/api/report-builder/runs', { params: { report_id: reportId, limit: 10 } }).then((r) => r.data),
  })
  if (isLoading) return <LoadingSpinner size="sm" />
  if (error) return <LoadError error={error} onRetry={refetch} compact />
  if (!data.length) return <p className="text-xs text-slate-500">Not run yet. Each export and scheduled send shows here.</p>
  return (
    <ul className="divide-y divide-slate-100 text-sm" data-testid="rb-report-runs">
      {data.map((r) => (
        <li key={r.id} className="py-2 flex flex-wrap items-center gap-2">
          <span className="text-slate-600 whitespace-nowrap">{fmtWhenShort(r.created_at)}</span>
          <span className="text-slate-500 min-w-0 [overflow-wrap:anywhere]">{r.scheduled ? 'Schedule' : r.run_by?.name} · {RUN_FORMAT_LABELS[r.format] || r.format} · {r.rows.toLocaleString()} rows</span>
          <RunStatus status={r.status} />
          {r.downloadable && (
            <button type="button" className="btn-secondary text-xs px-2 py-1" disabled={busy === r.id}
              onClick={async () => { setBusy(r.id); try { await downloadRun(r.id) } catch (e) { toast.error(errorText(e, 'Could not download the file')) } finally { setBusy(null) } }}>
              <Download size={13} aria-hidden="true" /> File
            </button>
          )}
          {r.error && <span className="basis-full text-xs text-slate-500">{r.error}</span>}
        </li>
      ))}
    </ul>
  )
}

/* ─────────────────────────────────────────────────────────────── the preview */

function Preview({ query, chart, testid = 'rb-preview' }) {
  const { data, error, isFetching } = query
  const fe = error ? fieldErrors(error) : {}
  const general = error && !Object.keys(fe).length ? errorText(error, 'Could not make the preview') : ''
  return (
    <section className="card p-4 space-y-3 min-w-0" aria-labelledby="rb-preview-h" data-testid={testid}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="rb-preview-h" className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Eye size={15} aria-hidden="true" /> Preview
          {isFetching && <Loader2 size={14} className="animate-spin text-slate-400" aria-label="Updating" />}
        </h2>
        {data && (
          <p className="text-xs text-slate-500" data-testid="rb-preview-count" aria-live="polite">
            {data.total === 0 ? 'No rows' : `Showing ${data.shown.toLocaleString()} of ${data.total.toLocaleString()} ${data.grouped ? 'groups' : 'rows'}`}
            {data.limit < data.total && !data.capped ? ` · the report keeps ${data.limit.toLocaleString()}` : ''}
          </p>
        )}
      </div>
      {error && (
        <div role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" data-testid="rb-preview-error">
          {general || 'Fix the marked steps to see the rows.'}
          {Object.values(fe).length > 0 && <ul className="mt-1 list-disc ps-5">{[...new Set(Object.values(fe))].map((m) => <li key={m}>{m}</li>)}</ul>}
        </div>
      )}
      {data?.capped && <p className="text-xs text-amber-800 flex items-center gap-1"><AlertTriangle size={12} aria-hidden="true" /> {data.note}</p>}
      {data?.masked?.length > 0 && (
        <p className="text-xs text-slate-600 flex items-center gap-1"><Lock size={12} aria-hidden="true" /> Some values are masked (••••): your access doesn't include them.</p>
      )}
      {data?.masked_ids?.length > 0 && (
        <p className="text-xs text-slate-600 flex items-center gap-1" data-testid="rb-masked-ids"><Lock size={12} aria-hidden="true" /> ID numbers are masked on screen. The download has them in full when your access allows it (logged).</p>
      )}
      {data && chart?.type && <ReportChart result={data} chart={chart} />}
      {data ? <ResultTable result={data} testid="rb-preview-table" caption="Preview of the report" /> : !error && <LoadingSpinner size="sm" />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function ReportEditor() {
  const { id: rawId } = useParams()
  const isNew = !rawId || rawId === 'new'
  const id = isNew ? null : Number(rawId)
  const [params] = useSearchParams()
  const templateKey = isNew ? params.get('template') : null
  const libKey = isNew ? (params.get('lib') || (templateKey ? `template:${templateKey}` : null)) : null
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { user } = useAuth()
  const isHr = user?.role === 'admin'
  const cat = useCatalogue(isHr)
  const library = useLibrary(isHr && !!libKey)
  const report = useQuery({
    queryKey: ['rb-report', id],
    queryFn: () => api.get(`/api/report-builder/reports/${id}`).then((r) => r.data),
    enabled: !isNew,
  })

  const [def, setDef] = useState(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [exporting, setExporting] = useState(null)

  // the starting definition: the saved report, a template, or a blank one
  useEffect(() => {
    if (def) return
    if (!isNew) {
      if (report.data) {
        setDef(withDefaults(report.data.definition || {}))
        setName(report.data.name)
        setDescription(report.data.description || '')
      }
      return
    }
    if (!cat.data) return
    if (libKey) {
      if (library.isLoading) return
      const t = (library.data?.entries || []).find((x) => x.key === libKey && x.definition)
      if (t) {
        setDef(withDefaults(t.definition))
        setName(t.name)
        setDescription(t.description || '')
        return
      }
    }
    setDef(blankDefinition(cat.data.datasets.find((d) => d.allowed) || cat.data.datasets[0]))
  }, [def, isNew, report.data, cat.data, libKey, library.isLoading, library.data])

  const editable = isHr && !!cat.data
  const ds = editable && def ? cat.data.datasets.find((d) => d.key === def.dataset) : null
  const canBuild = !!cat.data?.can_build
  const isOwner = !isNew && !!report.data?.mine
  const set = (patch) => { setDef((d) => ({ ...d, ...patch })); setErrors({}); setFormError('') }

  // what the server runs: the edited definition (HR) or the report as saved (anyone it is shared with)
  const body = useMemo(() => {
    if (editable) {
      if (!def || !ds) return null
      const clean = cleanDefinition(def, ds, cat.data)
      const keys = outputColumns(def, ds, cat.data).map((c) => c.key)
      return { definition: { ...clean, sort: clean.sort.filter((s) => keys.includes(s.field)) } }
    }
    return !isNew && report.data ? { report_id: id } : null
  }, [editable, def, ds, cat.data, isNew, report.data, id])
  const bodyKey = JSON.stringify(body)
  const [debounced, setDebounced] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(body), 450)
    return () => clearTimeout(t)
  }, [bodyKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const preview = useQuery({
    queryKey: ['rb-preview', JSON.stringify(debounced)],
    queryFn: () => api.post('/api/report-builder/preview', debounced).then((r) => r.data),
    enabled: !!debounced,
    placeholderData: (prev) => prev,
    retry: false,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  })

  const previewErrors = preview.error ? fieldErrors(preview.error) : {}
  const err = (key) => errors[key] || previewErrors[key]
    || Object.entries({ ...previewErrors, ...errors }).find(([k]) => k.startsWith(`${key}.`))?.[1]

  const showErrors = (e, fallback) => {
    const sp = splitErrors(e, () => true, fallback)
    setErrors(sp.fields)
    setFormError(sp.text)
    const ids = Object.keys(sp.fields).flatMap((k) => errIds(k, def)).filter(Boolean)
    if (ids.length) focusFirst(ids)
    else toast.error(sp.toast)
  }

  const save = useMutation({
    mutationFn: () => {
      const payload = { name: name.trim(), description: description.trim() || null, definition: body.definition }
      return isOwner
        ? api.put(`/api/report-builder/reports/${id}`, payload).then((r) => r.data)
        : api.post('/api/report-builder/reports', { ...payload, template_key: (libKey || '').slice(0, 40) || report.data?.template_key || null }).then((r) => r.data)
    },
    onSuccess: (r) => {
      for (const k of RB_KEYS) qc.invalidateQueries({ queryKey: k })
      toast.success(isOwner ? 'Report saved' : `${r.name} saved`)
      if (!isOwner) navigate(`/report-builder/${r.id}`, { replace: true })
    },
    onError: (e) => showErrors(e, 'Could not save the report'),
  })

  // name 2 to 120 characters, as the server (services/report_builder.py)
  const submitSave = () => {
    setFormError('')
    const ne = checkField(name, { required: true, requiredText: 'Give the report a name', min: 2, max: 120 })
    if (ne) { setErrors((x) => ({ ...x, name: ne })); focusFirst(['rb-name']); return }
    save.mutate()
  }

  const remove = useMutation({
    mutationFn: () => api.delete(`/api/report-builder/reports/${id}`),
    onSuccess: () => { for (const k of RB_KEYS) qc.invalidateQueries({ queryKey: k }); toast.success('Report deleted'); navigate('/report-builder') },
    onError: (e) => toast.error(errorText(e, 'Could not delete it')),
  })
  const [ask, dialog] = useConfirm()

  const pin = useMutation({
    mutationFn: (on) => (on ? api.post(`/api/report-builder/reports/${id}/pin`) : api.delete(`/api/report-builder/reports/${id}/pin`)),
    onSuccess: (_, on) => { for (const k of RB_KEYS) qc.invalidateQueries({ queryKey: k }); toast.success(on ? 'Pinned to your dashboard' : 'Taken off your dashboard') },
    onError: (e) => toast.error(errorText(e, 'Could not change the dashboard')),
  })

  const doExport = async (format) => {
    if (!body) return
    setExporting(format)
    try {
      const payload = body.definition
        ? { definition: body.definition, name: name.trim() || 'Report', format, ...(id ? { report_id: id } : {}) }
        : { report_id: id, format }
      const r = await exportReport(payload)
      toast.success(`${r.rows.toLocaleString()} rows exported${r.capped ? ' (only the first 50,000)' : ''}`)
      qc.invalidateQueries({ queryKey: ['rb-runs'] })
    } catch (e) {
      if (e.response && Object.keys(fieldErrors(e)).length) showErrors(e, e.message)
      else toast.error(e.response ? e.message : errorText(e, 'Could not export the report'))
    } finally {
      setExporting(null)
    }
  }

  if (!isNew && report.isLoading) return <LoadingSpinner />
  if (!isNew && report.error) return <LoadError error={report.error} onRetry={report.refetch} fallback="Could not open the report" />
  if (isHr && cat.isLoading) return <LoadingSpinner />
  if (isHr && cat.error) return <LoadError error={cat.error} onRetry={cat.refetch} fallback="Could not load the report builder" />
  if (isNew && !isHr) return <LoadError error={{ response: { status: 403, data: { detail: 'Only HR builds reports.' } } }} />
  if (!def && editable) return <LoadingSpinner />

  const exportButtons = (
    <div className="flex flex-wrap gap-2">
      <button type="button" className="btn-secondary" onClick={() => doExport('xlsx')} disabled={!!exporting || !body} data-testid="rb-export-xlsx">
        {exporting === 'xlsx' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileSpreadsheet size={15} aria-hidden="true" />} Excel
      </button>
      <button type="button" className="btn-secondary" onClick={() => doExport('csv')} disabled={!!exporting || !body} data-testid="rb-export-csv">
        {exporting === 'csv' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} CSV
      </button>
      <button type="button" className="btn-secondary" onClick={() => doExport('pdf')} disabled={!!exporting || !body} data-testid="rb-export-pdf">
        {exporting === 'pdf' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />} PDF
      </button>
      {!isNew && report.data && (
        <button type="button" className="btn-secondary" onClick={() => pin.mutate(!report.data.pinned)} disabled={pin.isPending}
          aria-pressed={!!report.data.pinned} data-testid="rb-pin">
          {report.data.pinned ? <PinOff size={15} aria-hidden="true" /> : <Pin size={15} aria-hidden="true" />} {report.data.pinned ? 'Unpin' : 'Pin to Dashboard'}
        </button>
      )}
    </div>
  )

  // someone it is shared with (a manager): run it as it is
  if (!editable) {
    const r = report.data
    return (
      <div className="space-y-4 min-w-0">
        <BackLink to="/report-builder">Reports</BackLink>
        <div className="min-w-0">
          <h1 className="page-title break-words" data-testid="rb-title">{r.name}</h1>
          <p className="page-subtitle">{r.dataset_label}{r.owner?.name ? ` · by ${r.owner.name}` : ''} · your team's rows only</p>
          {r.description && <p className="text-sm text-slate-600 mt-1">{r.description}</p>}
          {r.summary && <p className="text-xs text-slate-500 mt-1">{r.summary}</p>}
        </div>
        {r.problem && <FormError text={`This report needs HR to fix it: ${r.problem}`} testid="rb-problem" />}
        {exportButtons}
        <Preview query={preview} chart={r.chart} />
      </div>
    )
  }

  const nameErr = errors.name
  return (
    <div className="space-y-4 min-w-0">
      <BackLink to="/report-builder">Reports</BackLink>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title break-words" data-testid="rb-title">{isNew ? (name || 'New Report') : report.data?.name}</h1>
          <p className="page-subtitle">
            {isNew ? 'Build it step by step: the preview follows every change.' : `${report.data?.dataset_label}${report.data?.owner?.name && !isOwner ? ` · by ${report.data.owner.name}` : ''}`}
          </p>
        </div>
        {exportButtons}
      </div>
      {!isNew && report.data?.problem && <FormError text={`Saved with something no longer there: ${report.data.problem} Fix it below and save.`} testid="rb-problem" />}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)] items-start">
        <div className="space-y-4 min-w-0">
          <Step n={1} icon={Database} title="Dataset" testid="rb-step-dataset">
            <div>
              <label className="label" htmlFor="rb-dataset">What the rows are</label>
              <select id="rb-dataset" className="input" value={def.dataset} data-testid="rb-dataset"
                onChange={(e) => { const nd = cat.data.datasets.find((d) => d.key === e.target.value); setDef(blankDefinition(nd)); setErrors({}); setFormError('') }}>
                {cat.data.datasets.map((d) => <option key={d.key} value={d.key} disabled={!d.allowed}>{d.label}{d.allowed ? '' : ' (not in your access)'}</option>)}
              </select>
              {ds && <p className="text-xs text-slate-500 mt-1">{ds.description}</p>}
              <FieldError id="rb-dataset-error" text={err('definition.dataset')} />
            </div>
          </Step>
          {ds && <FieldsStep ds={ds} def={def} set={set} err={err} />}
          {ds && <FiltersStep ds={ds} cat={cat.data} def={def} set={set} err={err} />}
          {ds && <GroupStep ds={ds} cat={cat.data} def={def} set={set} err={err} />}
          {ds && <SortStep ds={ds} cat={cat.data} def={def} set={set} err={err} />}
          {ds && <CalcStep ds={ds} cat={cat.data} def={def} set={set} err={err} />}
          {ds && (
            <CombineStep ds={ds} cat={cat.data} def={def} set={set} err={err}
              renderFilters={(rds, rd, setRd) => (
                <FiltersStep ds={rds} cat={cat.data} def={withDefaults(rd)} set={setRd} err={err} p="rb-comb" n="7b"
                  title="Filters of the Second Dataset" base="definition.combine.definition.filters" />
              )} />
          )}
          {ds && <LayoutStep ds={ds} cat={cat.data} def={def} set={set} err={err} />}

          {canBuild ? (
            <section className="card p-4 space-y-3 min-w-0" aria-labelledby="rb-save-h" data-testid="rb-save">
              <h2 id="rb-save-h" className="flex items-center gap-2 text-sm font-semibold text-slate-900"><Save size={15} aria-hidden="true" /> {isOwner ? 'Save' : 'Save as a Report'}</h2>
              <div>
                <label className="label label-req" htmlFor="rb-name">Name</label>
                <input id="rb-name" className="input" maxLength={120} value={name} onChange={(e) => { setName(e.target.value); setErrors((x) => ({ ...x, name: undefined })) }}
                  {...errProps('rb-name', nameErr)} data-testid="rb-name" />
                <FieldError id="rb-name-error" text={nameErr} />
              </div>
              <div>
                <label className="label" htmlFor="rb-description">Description <span className="font-normal text-slate-400">(optional)</span></label>
                <textarea id="rb-description" className="input" rows={2} maxLength={500} value={description} onChange={(e) => { setDescription(e.target.value); setErrors((x) => ({ ...x, description: undefined })) }}
                  {...errProps('rb-description', errors.description)} />
                <FieldError id="rb-description-error" text={errors.description} />
              </div>
              <FormError text={formError} testid="rb-save-error" />
              <div className="flex flex-wrap gap-2">
                <button type="button" className="btn-primary" onClick={submitSave} disabled={save.isPending || !body} data-testid="rb-save-btn">
                  {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : isOwner ? 'Save Changes' : !isNew ? 'Save a Copy' : 'Save Report'}
                </button>
                {isOwner && (
                  <button type="button" className="btn-secondary text-red-700" disabled={remove.isPending} data-testid="rb-delete"
                    onClick={async () => { if (await ask({ title: 'Delete the Report?', text: `Delete "${report.data.name}"? Its schedule stops; the run log is kept.`, confirmLabel: 'Delete', danger: true })) remove.mutate() }}>
                    <Trash2 size={15} aria-hidden="true" /> Delete
                  </button>
                )}
              </div>
            </section>
          ) : (
            <p className="card p-3 text-sm text-slate-600 flex items-start gap-2"><Lock size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              Your HR access is read only: you can preview and export (each export is logged), not save.</p>
          )}
          {isOwner && canBuild && report.data && <SharePanel key={`share-${report.data.id}`} report={report.data} />}
          {isOwner && canBuild && report.data && <SchedulePanel key={`sched-${report.data.id}`} report={report.data} />}
          {!isNew && (
            <section className="card p-4 space-y-2 min-w-0" aria-labelledby="rb-runs-h">
              <h2 id="rb-runs-h" className="flex items-center gap-2 text-sm font-semibold text-slate-900"><Download size={15} aria-hidden="true" /> Runs</h2>
              <ReportRuns reportId={id} />
            </section>
          )}
          <p className="text-xs text-slate-500"><Link to="/reports" className="text-brand-700 underline">Timesheet reports</Link> are on the Reports page.</p>
        </div>
        <div className="min-w-0 lg:sticky lg:top-4">
          <Preview query={preview} chart={body?.definition?.chart} />
        </div>
      </div>
      {dialog}
    </div>
  )
}
