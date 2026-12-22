import { useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ClipboardCheck, Download, Eye, FileSpreadsheet, FileText, Loader2, Lock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError } from '../components/journeyCommon'
import { BackLink } from '../components/performanceCommon'
import { ResultTable, exportBuiltin, useLibrary } from '../components/reportBuilderCommon'
import { checkField, focusFirstError, invalidProps } from '../services/validate'

/* Roadmap 35 A: one ready-made pay check (/report-builder/check/:key): salary change, attendance against paid
 * days, bank against net, PF / ESI wages, headcount against payslips, F&F pending, the payroll statement.
 * HR with pay access; each person's amounts are masked where field security hides their pay. */

function lastMonth() {
  const d = new Date()
  d.setDate(1)
  d.setMonth(d.getMonth() - 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function initial(params) {
  const out = {}
  for (const p of params) out[p.key] = p.type === 'month' ? lastMonth() : p.default
  return out
}

// Same checks as the server (services/report_reconcile.py): a number, and From..To of 1 to 12 months
function checkParams(params, v) {
  const out = {}
  for (const p of params) {
    if (p.type === 'number') {
      const m = checkField(v[p.key], { number: true })
      if (m) out[`params.${p.key}`] = m
    }
  }
  if (v.from && v.to) {
    const [fy, fm] = v.from.split('-').map(Number)
    const [ty, tm] = v.to.split('-').map(Number)
    const n = (ty - fy) * 12 + (tm - fm) + 1
    if (n < 1) out['params.to'] = 'The last month is before the first.'
    else if (n > 12) out['params.to'] = 'At most 12 months in one statement.'
  }
  return out
}

function Components({ value, onChange, from, to, err }) {
  const q = useQuery({
    queryKey: ['rb-components', from, to],
    queryFn: () => api.get('/api/report-builder/builtin/payroll_statement/components', { params: { from, to } }).then((r) => r.data.components),
    enabled: !!from,
  })
  if (q.isLoading) return <LoadingSpinner size="sm" />
  if (q.error) return <LoadError error={q.error} onRetry={q.refetch} compact />
  const chosen = new Set(value || [])
  return (
    <fieldset className="min-w-0 sm:col-span-2" data-testid="rc-components">
      <legend className="label">Pay lines <span className="font-normal text-slate-400">(up to 12)</span></legend>
      <div className="relative max-h-48 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-2 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-3">
        {q.data.map((c) => (
          <label key={c.key} className="flex items-center gap-2 text-sm min-h-9 min-w-0">
            <input type="checkbox" className="h-4 w-4 shrink-0" checked={chosen.has(c.key)} disabled={!chosen.has(c.key) && chosen.size >= 12}
              onChange={() => onChange(chosen.has(c.key) ? value.filter((k) => k !== c.key) : [...(value || []), c.key])} />
            <span className="truncate">{c.label}</span>
          </label>
        ))}
      </div>
      <FieldError id="rc-components-error" text={err} />
    </fieldset>
  )
}

export default function ReportCheck() {
  const { key } = useParams()
  const lib = useLibrary()
  const entry = lib.data?.entries?.find((e) => e.key === `builtin:${key}`)
  const [values, setValues] = useState(null)
  const [ran, setRan] = useState(null)
  const [exporting, setExporting] = useState(null)
  const [local, setLocal] = useState({})
  useEffect(() => { if (entry && !values) { const v = initial(entry.params); setValues(v); setRan(v) } }, [entry, values])
  const preview = useQuery({
    queryKey: ['rb-builtin', key, JSON.stringify(ran)],
    queryFn: () => api.post(`/api/report-builder/builtin/${key}/preview`, { params: ran }).then((r) => r.data),
    enabled: !!ran && !!entry?.allowed,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const serverFe = useMemo(() => (preview.error ? fieldErrors(preview.error) : {}), [preview.error])
  const fe = Object.keys(local).length ? local : serverFe
  if (lib.isLoading || (entry && !values)) return <LoadingSpinner />
  if (lib.error) return <LoadError error={lib.error} onRetry={lib.refetch} fallback="Could not load the report" />
  if (!entry) return <LoadError error={{ response: { status: 404, data: { detail: 'No such report.' } } }} />
  const set = (k, v) => { setValues((x) => ({ ...x, [k]: v })); setLocal({}) }
  const valid = () => {
    const errs = checkParams(entry.params, values)
    setLocal(errs)
    if (Object.keys(errs).length) { focusFirstError(); return false }
    return true
  }
  const doExport = async (format) => {
    if (!valid()) return
    setExporting(format)
    try {
      const r = await exportBuiltin(key, values, format)
      toast.success(`${r.rows.toLocaleString()} rows exported`)
    } catch (e) { toast.error(errorText(e, 'Could not export the report')) } finally { setExporting(null) }
  }
  const data = preview.data
  return (
    <div className="space-y-4 min-w-0">
      <BackLink to="/report-builder">Reports</BackLink>
      <div className="min-w-0">
        <h1 className="page-title flex items-center gap-2 break-words" data-testid="rc-title"><ClipboardCheck size={22} className="text-brand-600 shrink-0" aria-hidden="true" /> {entry.name}</h1>
        <p className="page-subtitle">{entry.description}</p>
      </div>
      {!entry.allowed ? <p className="card p-3 text-sm text-slate-600 flex items-start gap-2"><Lock size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {entry.why}</p> : (
        <>
          <form className="card p-4 space-y-3 min-w-0" noValidate onSubmit={(e) => { e.preventDefault(); if (valid()) setRan({ ...values }) }} data-testid="rc-form">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {entry.params.map((p) => {
                const id = `rc-${p.key}`
                const e = fe[`params.${p.key}`]
                if (p.type === 'components') {
                  return <Components key={p.key} value={values[p.key]} onChange={(v) => set(p.key, v)} from={values.from} to={values.to} err={e} />
                }
                if (p.type === 'bool') {
                  return (
                    <label key={p.key} className="flex items-center gap-2 text-sm min-h-9 self-end">
                      <input type="checkbox" className="h-4 w-4" checked={!!values[p.key]} onChange={(ev) => set(p.key, ev.target.checked)} id={id} /> {p.label}
                    </label>
                  )
                }
                return (
                  <div key={p.key} className="min-w-0">
                    <label className="label" htmlFor={id}>{p.label}</label>
                    {p.type === 'choice' ? (
                      <select id={id} className="input" value={values[p.key] || ''} onChange={(ev) => set(p.key, ev.target.value)} {...invalidProps(id, e)}>
                        {p.options.map((o) => <option key={o} value={o}>{o === 'wide' ? 'Months across' : o === 'long' ? 'A row per month' : o}</option>)}
                      </select>
                    ) : (
                      <input id={id} className="input" type={p.type === 'month' ? 'month' : 'number'} inputMode={p.type === 'number' ? 'decimal' : undefined}
                        step={p.type === 'number' ? 'any' : undefined} value={values[p.key] ?? ''} onChange={(ev) => set(p.key, ev.target.value)} {...invalidProps(id, e)} />
                    )}
                    <FieldError id={`${id}-error`} text={e} />
                  </div>
                )
              })}
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn-primary" data-testid="rc-run"><Eye size={15} aria-hidden="true" /> Show</button>
              <button type="button" className="btn-secondary" onClick={() => doExport('xlsx')} disabled={!!exporting} data-testid="rc-xlsx">
                {exporting === 'xlsx' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileSpreadsheet size={15} aria-hidden="true" />} Excel
              </button>
              <button type="button" className="btn-secondary" onClick={() => doExport('csv')} disabled={!!exporting}>
                {exporting === 'csv' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} CSV
              </button>
              <button type="button" className="btn-secondary" onClick={() => doExport('pdf')} disabled={!!exporting}>
                {exporting === 'pdf' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />} PDF
              </button>
            </div>
          </form>
          <section className="card p-4 space-y-3 min-w-0" aria-labelledby="rc-result-h" data-testid="rc-result">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="rc-result-h" className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                Result {preview.isFetching && <Loader2 size={14} className="animate-spin text-slate-400" aria-label="Updating" />}
              </h2>
              {data && <p className="text-xs text-slate-500" aria-live="polite" data-testid="rc-count">{data.total === 0 ? 'Nothing to check' : `Showing ${data.shown.toLocaleString()} of ${data.total.toLocaleString()} rows`}</p>}
            </div>
            {data?.summary && (
              <p className="text-sm text-slate-700" data-testid="rc-summary">
                Employed: <b>{data.summary.employed}</b> · Payslips: <b>{data.summary.payslips}</b> · Final: <b>{data.summary.final}</b>
              </p>
            )}
            {preview.error && <p role="alert" className="text-sm text-amber-900 rounded-lg border border-amber-200 bg-amber-50 p-3">{Object.values(fe)[0] || errorText(preview.error, 'Could not run the report')}</p>}
            {data?.masked?.length > 0 && <p className="text-xs text-slate-600 flex items-center gap-1"><Lock size={12} aria-hidden="true" /> Some amounts are masked (••••): your access doesn't include them.</p>}
            {data ? <ResultTable result={data} testid="rc-table" caption={entry.name} /> : !preview.error && <LoadingSpinner size="sm" />}
          </section>
        </>
      )}
    </div>
  )
}
