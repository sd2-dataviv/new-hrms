import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, AlertTriangle, Clock, Lock, Mail, SearchX, XCircle } from 'lucide-react'
import EmptyState from './EmptyState'
import api from '../services/api'
import { blobError } from './expenseCommon'
import { fmtDay } from './journeyCommon'

/* Phase 17 D: what the report builder screens share (pages/ReportBuilder.jsx, pages/ReportEditor.jsx).
 * The catalogue (datasets, fields, operators, limits) comes from the server: GET /api/report-builder/catalogue.
 * A definition is { dataset, fields, filters, match, group_by, aggregates, sort, limit }, checked by the server. */

export function useCatalogue(enabled = true) {
  return useQuery({
    queryKey: ['rb-catalogue'],
    queryFn: () => api.get('/api/report-builder/catalogue').then((r) => r.data),
    staleTime: 300_000,
    enabled,
    retry: (n, e) => ![401, 403].includes(e?.response?.status) && n < 2,
  })
}

export function useTemplates(enabled = true) {
  return useQuery({
    queryKey: ['rb-templates'],
    queryFn: () => api.get('/api/report-builder/templates').then((r) => r.data),
    staleTime: 300_000,
    enabled,
    retry: (n, e) => ![401, 403].includes(e?.response?.status) && n < 2,
  })
}

export function useLibrary(enabled = true) {
  return useQuery({
    queryKey: ['rb-library'],
    queryFn: () => api.get('/api/report-builder/library').then((r) => r.data),
    staleTime: 300_000,
    enabled,
    retry: (n, e) => ![401, 403].includes(e?.response?.status) && n < 2,
  })
}

export const RB_KEYS = [['rb-reports'], ['rb-report'], ['rb-runs'], ['rb-library'], ['rb-pins']]

export const FREQ_LABELS = {
  none: 'Not scheduled',
  daily: 'Every day',
  weekly: 'Every Monday',
  monthly: 'On the 1st of each month',
}

export const BUCKET_LABELS = { day: 'by day', month: 'by month', year: 'by year' }

// A run's outcome: an icon and words, never colour alone
const RUN_STATUS = {
  ok: ['Done', 'bg-emerald-50 text-emerald-800', CheckCircle2],
  emailed: ['E-mailed', 'bg-emerald-50 text-emerald-800', Mail],
  not_emailed: ['Not e-mailed', 'bg-amber-50 text-amber-800', Clock],
  failed: ['Failed', 'bg-red-50 text-red-700', XCircle],
}
export function RunStatus({ status, testid }) {
  const [label, tone, Icon] = RUN_STATUS[status] || [status, 'bg-slate-100 text-slate-700', AlertTriangle]
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>
      <Icon size={12} aria-hidden="true" /> {label}
    </span>
  )
}

export const RUN_FORMAT_LABELS = { view: 'Opened', xlsx: 'Excel', csv: 'CSV', pdf: 'PDF' }

/* ─────────────────────────────────────────────────────────────── definitions */

export const groupKey = (g) => (!g.bucket || g.bucket === 'day' ? g.field : `${g.field}__${g.bucket}`)
export const aggKey = (a) => (a.field ? `${a.fn}__${a.field}` : a.fn)

export function blankDefinition(ds) {
  return {
    dataset: ds?.key || 'employees', fields: [...(ds?.default_fields || [])], filters: [], match: 'all',
    group_by: [], aggregates: [], sort: [], limit: null,
  }
}

export const fieldOf = (ds, key) => ds?.fields?.find((f) => f.key === key)

/* The result's columns as the server will name them (for the sort step) */
export function outputColumns(def, ds, catalogue) {
  if (!ds) return []
  const calc = (def.calc || []).filter((c) => c.key).map((c) => ({ key: c.key, label: c.label || c.key, calc: true }))
  const grouped = (def.group_by || []).length || (def.aggregates || []).length
  if (!grouped) return [...(def.fields || []).map((k) => ({ key: k, label: fieldOf(ds, k)?.label || k })), ...calc]
  const cols = (def.group_by || []).filter((g) => g.field).map((g) => {
    const f = fieldOf(ds, g.field)
    return { key: groupKey(g), label: `${f?.label || g.field}${g.bucket && g.bucket !== 'day' ? ` (${g.bucket})` : ''}` }
  })
  const aggs = (def.aggregates || []).length ? def.aggregates : [{ fn: 'count' }]
  for (const a of aggs) {
    if (!a.fn) continue
    const f = a.field ? fieldOf(ds, a.field) : null
    const word = catalogue?.aggregates?.[a.fn] || a.fn
    cols.push({ key: aggKey(a), label: a.fn === 'count' && !f ? 'Count' : `${word} ${f?.label || ''}`.trim() })
  }
  // 35 A: a second dataset's summaries (r__<key>), then the formula columns
  const rd = def.combine?.definition
  const rds = rd && catalogue?.datasets?.find((d) => d.key === rd.dataset)
  if (rds) {
    const right = outputColumns({ ...rd, calc: [], combine: null }, rds, catalogue).slice((rd.group_by || []).filter((g) => g.field).length)
    for (const c of right) cols.push({ key: `r__${c.key}`, label: `${rds.label}: ${c.label}` })
  }
  return [...cols, ...calc]
}

/* What the server gets: empty rows dropped, numbers as numbers */
export function cleanDefinition(def, ds, catalogue) {
  const filters = (def.filters || []).filter((x) => x.field && x.op).map((x) => {
    const f = fieldOf(ds, x.field)
    if (['is_empty', 'not_empty'].includes(x.op)) return { field: x.field, op: x.op }
    let value = x.value
    if (f?.type === 'number') {
      const num = (v) => (v === '' || v === null || v === undefined ? v : Number.isNaN(Number(v)) ? v : Number(v))
      value = Array.isArray(value) ? value.map(num) : num(value)
    }
    if (f?.type === 'text' && ['in', 'not_in'].includes(x.op) && typeof value === 'string') {
      value = value.split(',').map((s) => s.trim()).filter(Boolean)
    }
    return { field: x.field, op: x.op, value }
  })
  const limit = def.limit === '' || def.limit === null || def.limit === undefined ? null : Number(def.limit)
  return {
    dataset: def.dataset,
    fields: def.fields || [],
    filters,
    match: def.match || 'all',
    group_by: (def.group_by || []).filter((g) => g.field).map((g) => (g.bucket && g.bucket !== 'day' ? { field: g.field, bucket: g.bucket } : { field: g.field })),
    aggregates: (def.aggregates || []).filter((a) => a.fn).map((a) => (a.field ? { fn: a.fn, field: a.field } : { fn: a.fn })),
    sort: (def.sort || []).filter((s) => s.field),
    limit: Number.isFinite(limit) ? limit : def.limit,
    ...cleanExtras(def, catalogue),
  }
}

/* 35 A: formulas, a second dataset, pivot, totals, chart (only what is set) */
function cleanExtras(def, catalogue) {
  const out = {}
  const calc = (def.calc || []).filter((c) => c.key || c.formula || c.label)
  if (calc.length) out.calc = calc.map((c) => ({ key: (c.key || '').trim(), label: (c.label || '').trim(), formula: c.formula || '', decimals: Number(c.decimals ?? 2) }))
  const rd = def.combine?.definition
  const rds = rd && catalogue?.datasets?.find((d) => d.key === rd.dataset)
  if (rds) {
    const inner = cleanDefinition({ ...rd, calc: [], combine: null, pivot: null, totals: false, chart: null }, rds)
    out.combine = { how: def.combine.how || 'left', definition: { ...inner, fields: [], sort: [], limit: null } }
  }
  if (def.pivot?.column) out.pivot = { column: def.pivot.column }
  if (def.totals) out.totals = true
  if (def.chart?.type) {
    out.chart = { type: def.chart.type, y: out.pivot ? [] : (def.chart.y || []).filter(Boolean) }
    if (def.chart.x) out.chart.x = def.chart.x
  }
  return out
}

/* ─────────────────────────────────────────────────────────────── cells and the table */

export function cellText(v, type) {
  if (v === null || v === undefined || v === '') return ''
  if (type === 'bool' && typeof v === 'boolean') return v ? 'Yes' : 'No'
  if (type === 'date' && typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v)) return fmtDay(v)
  if (type === 'number' && typeof v === 'number') return v.toLocaleString(undefined, { maximumFractionDigits: 2 })
  return String(v)
}

/* The rows, scrolling inside their own box (sideways and down) so the page itself never scrolls sideways */
export function ResultTable({ result, testid = 'rb-table', caption }) {
  if (!result) return null
  const { columns = [], rows = [] } = result
  return (
    <div className="relative max-w-full overflow-auto max-h-[28rem] sm:max-h-[36rem] rounded-lg border border-slate-200 scroll-thin"
      data-testid={testid} tabIndex={0} role="region" aria-label={caption || 'Report rows'}>
      <table className="w-max min-w-full text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="table-head sticky top-0 z-10">
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`px-3 py-2 whitespace-nowrap ${c.type === 'number' ? 'text-end' : 'text-start'}`}>
                <span className="inline-flex items-center gap-1">
                  {c.label}
                  {(c.masked || result.masked_ids?.includes(c.key)) && <><Lock size={11} aria-hidden="true" /><span className="sr-only">(masked)</span></>}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r, i) => (
            <tr key={i} className="hover:bg-slate-50/60" data-testid="rb-row">
              {columns.map((c, j) => {
                const text = cellText(r[j], c.type)
                return (
                  <td key={c.key} className={`px-3 py-1.5 whitespace-nowrap ${c.type === 'number' ? 'text-end tabular-nums' : 'text-start'} ${text ? 'text-slate-800' : 'text-slate-400'}`}>
                    {text || <span aria-label="blank">–</span>}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
        {result.totals && rows.length > 0 && (
          <tfoot className="sticky bottom-0 bg-slate-50 border-t-2 border-slate-200" data-testid={`${testid}-totals`}>
            <tr>
              {columns.map((c, j) => (
                <td key={c.key} className={`px-3 py-1.5 whitespace-nowrap font-semibold text-slate-900 ${c.type === 'number' ? 'text-end tabular-nums' : 'text-start'}`}>
                  {cellText(result.totals[j], c.type)}
                </td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>
      {!rows.length && <EmptyState compact icon={SearchX} title="No Rows Match" text="Change the filters to see rows here." testid={`${testid}-empty`} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── files */

function saveBlob(r, fallbackName) {
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/* Export: POST /api/report-builder/run → the file. Throws Error(reason) when refused. */
export async function exportReport(body) {
  try {
    const r = await api.post('/api/report-builder/run', body, { responseType: 'blob' })
    saveBlob(r, `report.${body.format || 'xlsx'}`)
    return { rows: Number(r.headers['x-report-rows'] || 0), capped: r.headers['x-report-capped'] === '1' }
  } catch (e) {
    const text = await blobError(e, 'Could not export the report')
    const err = new Error(text)
    err.response = e.response
    throw err
  }
}

/* 35 A: a built-in pay check as a file */
export async function exportBuiltin(key, params, format) {
  try {
    const r = await api.post(`/api/report-builder/builtin/${key}/run`, { params, format }, { responseType: 'blob' })
    saveBlob(r, `${key}.${format}`)
    return { rows: Number(r.headers['x-report-rows'] || 0) }
  } catch (e) {
    throw new Error(await blobError(e, 'Could not export the report'))
  }
}

export async function downloadRun(id) {
  try {
    const r = await api.get(`/api/report-builder/runs/${id}/download`, { responseType: 'blob' })
    saveBlob(r, 'report.xlsx')
  } catch (e) {
    throw new Error(await blobError(e, 'Could not download the file'))
  }
}

export function fmtWhenShort(iso) {
  if (!iso) return ''
  const s = String(iso)
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
  if (Number.isNaN(d.getTime())) return s
  return d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}
