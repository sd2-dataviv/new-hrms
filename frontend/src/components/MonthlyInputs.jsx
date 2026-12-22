import { useEffect, useMemo, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Upload, Download, FileCheck2, Loader2, AlertTriangle, CheckCircle2, ArrowRight } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { downloadFile } from './taxCommon'
import { FormError } from './expenseCommon'
import EmptyState from './EmptyState'
import { checkField, invalidProps } from '../services/validate'
import { plural } from '../services/plural'

/* Roadmap 26 G: the month's one-time pay inputs for everyone, on screen or from one Excel. */

const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'long' }))
const LONG = { timeout: 15 * 60_000 }
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return { year: d.getFullYear(), month: d.getMonth() + 1 } }
const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
export const signed = (n) => { const x = +Number(n || 0).toFixed(2); return x > 0 ? `+${x}` : String(x) }

export function SourceChip({ source }) {
  return source === 'sheet'
    ? <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-violet-50 text-violet-700 whitespace-nowrap">from the sheet</span>
    : <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-600 whitespace-nowrap">on screen</span>
}

function Stat({ label, value, bad }) {
  return (
    <div className="card p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`text-lg font-semibold ${bad ? 'text-red-600' : 'text-slate-900'}`}>{value}</p>
    </div>
  )
}

function IssuesTable({ list, title, tone, testid, head }) {
  if (!list?.length) return null
  return (
    <div className="card overflow-x-auto">
      <p className={`px-4 pt-3 text-sm font-semibold flex items-center gap-1.5 ${tone}`}><AlertTriangle size={15} aria-hidden="true" /> {title} ({list.length})</p>
      <table className="w-full text-sm min-w-[480px] mt-2" data-testid={testid}>
        <thead className="table-head"><tr>{['Row', 'Column', head].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {list.slice(0, 300).map((e, i) => (
            <tr key={i}><td className={`${td} tabular-nums`}>{e.row ?? '—'}</td><td className={td}>{e.column || '—'}</td><td className={`${td} ${tone}`}>{e.message}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const Lines = ({ items }) => (items?.length ? <ul className="space-y-0.5">{items.map((x, i) => <li key={i}>{x}</li>)}</ul> : <span className="text-slate-400">—</span>)

function CheckPanel({ check, fmt }) {
  return (
    <div className="space-y-3" data-testid="inputs-check">
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3" data-testid="inputs-check-summary">
        <Stat label="Rows" value={check.rows ?? 0} />
        <Stat label="Good" value={check.ok_rows ?? 0} />
        <Stat label="With errors" value={check.error_rows ?? 0} bad={check.error_rows > 0} />
        <Stat label="Earnings" value={fmt(check.totals?.earnings)} />
        <Stat label="Deductions" value={fmt(check.totals?.deductions)} />
      </div>
      <IssuesTable list={check.errors} title="Cells with Problems" tone="text-red-700" testid="inputs-check-errors" head="Problem" />
      <IssuesTable list={check.warnings} title="Worth a Look" tone="text-amber-800" testid="inputs-check-warnings" head="Note" />
      {check.preview?.length > 0 && (
        <div className="card overflow-x-auto">
          <p className="px-4 pt-3 text-sm font-semibold text-slate-800">What Changes</p>
          <table className="w-full text-sm min-w-[640px] mt-2" data-testid="inputs-check-changes">
            <thead className="table-head"><tr>{['Person', 'Added', 'Changed', 'Cleared'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {check.preview.map((p) => (
                <tr key={`${p.row}-${p.employee_id}`}>
                  <td className={td}><span className="block max-w-[14rem] truncate font-medium text-slate-900" title={p.name}>{p.name}</span>{p.code && <span className="block text-xs text-slate-500">{p.code} · row {p.row}</span>}</td>
                  <td className={`${td} text-green-700`}><Lines items={p.added} /></td>
                  <td className={`${td} text-amber-800`}><Lines items={p.changed} /></td>
                  <td className={`${td} text-slate-600`}><Lines items={p.cleared} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function Recompute({ runId, onDone }) {
  const { data: p } = useQuery({
    queryKey: ['payroll-run-progress', runId], enabled: !!runId,
    queryFn: () => api.get(`/api/payroll/runs/${runId}/progress`).then((r) => r.data),
    refetchInterval: (q) => (q.state.data && q.state.data.status !== 'running' ? false : 2000),
  })
  const status = p?.status
  useEffect(() => { if (status && status !== 'running') onDone(status) }, [status]) // eslint-disable-line react-hooks/exhaustive-deps
  const pct = p?.total ? Math.round(100 * p.done / p.total) : 0
  return (
    <div className="card p-4 space-y-2" data-testid="inputs-recompute">
      <div className="flex justify-between text-xs text-slate-500">
        <span>{!p || status === 'running' ? 'Computing the drafts again…' : status === 'failed' ? `Failed: ${p.error || 'see Run payroll'}` : 'Drafts computed again'}</span>
        <span data-testid="inputs-recompute-progress">{p ? `${p.done} / ${p.total}` : ''}</span>
      </div>
      <div className="h-2 rounded-full bg-slate-100 overflow-hidden"><div className={`h-full ${status === 'failed' ? 'bg-red-500' : 'bg-brand-600'} transition-all`} style={{ width: `${pct}%` }} /></div>
    </div>
  )
}

export default function MonthlyInputs({ onOpenPerson }) {
  const qc = useQueryClient()
  const [form, setForm] = useState(() => ({ ...lastMonth(), scope: '' }))
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [check, setCheck] = useState(null)
  const [applyError, setApplyError] = useState('')
  const [mode, setMode] = useState('all_or_nothing')
  const [result, setResult] = useState(null)
  const [runId, setRunId] = useState(null)
  const { data: entities = [] } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const { data: sites = [] } = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })

  const params = useMemo(() => {
    const [kind, id] = form.scope.split(':')
    return { year: Number(form.year), month: Number(form.month),
      ...(kind === 'e' ? { entity_id: Number(id) } : {}), ...(kind === 's' ? { location_id: Number(id) } : {}) }
  }, [form])
  const validMonth = params.year >= 2000 && params.year <= 2100 && params.month >= 1
  const yearErr = checkField(form.year, { required: true, label: 'Year', number: true, integer: true, minNum: 2000, maxNum: 2100 })
  const currency = params.entity_id ? entities.find((x) => x.id === params.entity_id)?.currency : null
  const fmt = (n) => (currency ? money(Number(n) || 0, currency) : (Number(n) || 0).toLocaleString(undefined, { maximumFractionDigits: 3 }))
  const ym = `${params.year}_${String(params.month).padStart(2, '0')}`

  const list = useQuery({
    queryKey: ['pay-inputs', params], enabled: validMonth,
    queryFn: () => api.get('/api/payroll/inputs', { params }).then((r) => r.data),
  })

  const reset = () => { setFile(null); setFileKey((k) => k + 1); setCheck(null); setApplyError('') }
  const change = (patch) => { setForm((f) => ({ ...f, ...patch })); reset(); setResult(null) }
  const body = (f) => { const fd = new FormData(); fd.append('file', f); return fd }
  const refresh = () => {
    for (const key of [['pay-inputs'], ['pay-inputs-person'], ['deductions']]) qc.invalidateQueries({ queryKey: key })
  }

  const doCheck = useMutation({
    mutationFn: (f) => api.post('/api/payroll/inputs/check', body(f), { params, ...LONG }).then((r) => r.data),
    onSuccess: (r) => { setCheck(r); setApplyError('') },
    onError: (e) => { setCheck(null); toast.error(errorText(e, 'Could not check the sheet')) },
  })
  const doImport = useMutation({
    mutationFn: () => api.post('/api/payroll/inputs/import', body(file), { params: { ...params, mode }, ...LONG }).then((r) => r.data),
    onSuccess: (r) => {
      setResult(r)
      reset()
      refresh()
      if (r.recompute_run_id) setRunId(r.recompute_run_id)
      toast.success(`Saved: ${plural(r.imported, 'row')}, ${plural(r.changed, 'person', 'people')} changed`)
    },
    onError: (e) => {
      const d = e?.response?.data?.detail
      if (d && typeof d === 'object' && d.check) setCheck(d.check)
      const msg = errorText(e, 'Could not apply the sheet')
      setApplyError(msg)
      toast.error(msg)
    },
  })
  const pick = (f) => { setCheck(null); setApplyError(''); setResult(null); setFile(f || null); if (f) doCheck.mutate(f) }
  const recomputed = (status) => {
    refresh()
    qc.invalidateQueries({ queryKey: ['payroll-runs'] })
    if (status === 'done') toast.success('Drafts computed again with the new inputs')
    else toast.error('Computing the drafts again failed: see Run payroll')
  }

  const download = async (url, p, name, fail) => { const err = await downloadFile(url, p, name, fail); if (err) toast.error(err) }
  const blocked = check && mode === 'all_or_nothing' && check.error_rows > 0
  const canApply = !!file && !!check && !doImport.isPending && !doCheck.isPending && (check.ok_rows ?? 0) > 0 && !blocked
  const data = list.data
  const daysText = (d) => (d ? `${signed(d.days)} (${d.reason})` : '—')

  return (
    <div className="space-y-5" data-testid="monthly-inputs">
      <div className="card p-5 space-y-4">
        <div className="grid gap-3 md:grid-cols-[1.2fr_0.8fr_2fr] items-end">
          <div><label className="label" htmlFor="inp-month">Month</label>
            <select id="inp-month" className="input" value={form.month} onChange={(e) => change({ month: e.target.value })}>
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></div>
          <div><label className="label" htmlFor="inp-year">Year</label>
            <input id="inp-year" type="number" inputMode="numeric" min={2000} max={2100} step={1} className="input" value={form.year}
              onChange={(e) => change({ year: e.target.value })} {...invalidProps('inp-year', yearErr)} />
            {yearErr && <p id="inp-year-error" className="field-error" role="alert">{yearErr}</p>}</div>
          <div><label className="label" htmlFor="inp-scope">Who</label>
            <select id="inp-scope" className="input" value={form.scope} onChange={(e) => change({ scope: e.target.value })}>
              <option value="">Everyone</option>
              <optgroup label="An entity">{entities.filter((x) => x.is_active).map((x) => <option key={x.id} value={`e:${x.id}`}>{x.name}</option>)}</optgroup>
              <optgroup label="A site">{sites.filter((x) => x.is_active).map((x) => <option key={x.id} value={`s:${x.id}`}>{x.name}</option>)}</optgroup>
            </select></div>
        </div>
        <p className="text-xs text-slate-500">Bonus, incentive, other earnings, fines, damage, uniform, canteen, other deductions and paid-days corrections for the month. Every compute and Run payroll pays them. A paid-days correction changes pay only, never attendance.</p>
        <div className="flex flex-wrap items-end gap-2">
          <button type="button" className="btn-secondary" disabled={!validMonth} data-testid="inputs-download-sheet"
            onClick={() => download('/api/payroll/inputs/sheet.xlsx', params, `Monthly_inputs_${ym}.xlsx`, 'Could not download the sheet')}>
            <Download size={15} aria-hidden="true" /> Download Sheet
          </button>
          <div className="min-w-0 max-w-full">
            <label className="label" htmlFor="inp-file">Upload filled sheet (Excel or CSV)</label>
            <input key={fileKey} id="inp-file" type="file" accept=".xlsx,.csv" className="input py-1.5" disabled={!validMonth} data-testid="inputs-file"
              onChange={(e) => pick(e.target.files?.[0])} />
          </div>
          {file && (
            <button type="button" className="btn-secondary" disabled={doCheck.isPending} onClick={() => doCheck.mutate(file)}>
              {doCheck.isPending ? <Loader2 size={15} className="animate-spin" /> : <FileCheck2 size={15} aria-hidden="true" />} {doCheck.isPending ? 'Checking…' : 'Check Again'}
            </button>
          )}
          <span className="flex-1" />
          <button type="button" className="btn-secondary" disabled={!validMonth} data-testid="inputs-download-register"
            onClick={() => download('/api/payroll/inputs/register.xlsx', { year: params.year, month: params.month }, `Monthly_inputs_register_${ym}.xlsx`, 'Could not download the register')}>
            <Download size={15} aria-hidden="true" /> Download Register
          </button>
        </div>
        {doCheck.isPending && <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" /> Checking the sheet…</p>}
      </div>

      {check && (
        <div className="card p-5 space-y-4" data-testid="inputs-preview">
          <h3 className="font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{check.file_name || 'The sheet'}: {MONTHS[(check.month || params.month) - 1]} {check.year || params.year}</h3>
          <CheckPanel check={check} fmt={fmt} />
          <fieldset className="space-y-2">
            <legend className="text-sm font-semibold text-slate-800">Apply</legend>
            <div className="flex items-start gap-2 text-sm">
              <input type="radio" id="inp-mode-all" name="inp-mode" className="mt-1" checked={mode === 'all_or_nothing'} onChange={() => setMode('all_or_nothing')} />
              <label htmlFor="inp-mode-all">All or nothing: save only if every row is correct</label>
            </div>
            <div className="flex items-start gap-2 text-sm">
              <input type="radio" id="inp-mode-valid" name="inp-mode" className="mt-1" checked={mode === 'valid_only'} onChange={() => setMode('valid_only')} />
              <label htmlFor="inp-mode-valid">Only the good rows: skip rows with errors</label>
            </div>
          </fieldset>
          <FormError text={applyError} testid="inputs-apply-error" />
          <div className="flex flex-wrap items-center justify-end gap-3">
            {blocked && <p className="text-xs text-red-600">Some rows have errors, so nothing would be saved. Fix them and upload again, or apply only the good rows.</p>}
            <button type="button" className="btn-primary" disabled={!canApply} onClick={() => doImport.mutate()} data-testid="inputs-apply">
              {doImport.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} aria-hidden="true" />} {doImport.isPending ? 'Applying…' : 'Apply'}
            </button>
          </div>
        </div>
      )}

      {result && (
        <div className="card p-4 space-y-1" data-testid="inputs-result">
          <p className="font-semibold text-slate-900 flex items-center gap-1.5"><CheckCircle2 size={16} className="text-green-600" aria-hidden="true" /> Sheet Applied</p>
          <p className="text-sm text-slate-700">Rows saved: <strong>{result.imported}</strong> · People changed: <strong>{result.changed}</strong> · Rows skipped: <strong>{result.skipped_rows}</strong>
            {result.recomputing > 0 && <> · Drafts to compute again: <strong>{result.recomputing}</strong></>}</p>
        </div>
      )}
      {runId && <Recompute key={runId} runId={runId} onDone={recomputed} />}

      <div className="card overflow-x-auto">
        <div className="px-4 pt-3 flex flex-wrap items-center gap-2">
          <h3 className="font-semibold text-slate-900 flex-1 min-w-0">Inputs for {MONTHS[params.month - 1] || ''} {validMonth ? params.year : ''}</h3>
          {data && <span className="text-xs text-slate-500">{data.totals?.with_inputs ?? data.rows.length} of {data.people} people have inputs</span>}
        </div>
        {!validMonth ? (
          <EmptyState compact title="Pick a Month" text="Enter a year from 2000 to 2100 to see its inputs." />
        ) : list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the month's inputs" /></div>
        ) : !data?.rows?.length ? (
          <EmptyState icon={FileCheck2} title="No Inputs for This Month Yet" testid="inputs-empty"
            text="Download the sheet, fill it in and upload it, or add one person's inputs on the One Employee tab." />
        ) : (
          <table className="w-full text-sm min-w-[820px] mt-2" data-testid="inputs-table">
            <thead className="table-head"><tr>{['Person', 'Earnings', 'Deductions', 'Paid Days ±', 'Source', ''].map((h, i) => <th key={i} className={th}>{h || <span className="sr-only">Open</span>}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.rows.map((r) => {
                const sources = [...new Set([...r.earnings, ...r.deductions, ...(r.days ? [r.days] : [])].map((x) => x.source || 'screen'))]
                return (
                  <tr key={r.employee_id} data-testid={`inputs-row-${r.employee_id}`}>
                    <td className={td}>
                      <span className="inline-block max-w-[14rem] truncate align-bottom font-medium text-slate-900" title={r.name}>{r.name}</span>
                      {r.final && <span className="ms-2 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-100 text-blue-700">Final</span>}
                      {r.code && <span className="block text-xs text-slate-500">{r.code}</span>}
                    </td>
                    <td className={`${td} text-green-700`}><Lines items={r.earnings.map((x) => `${x.label} ${fmt(x.amount)}`)} /></td>
                    <td className={`${td} text-red-600`}><Lines items={r.deductions.map((x) => `${x.label} ${fmt(x.amount)}`)} /></td>
                    <td className={td}>{daysText(r.days)}</td>
                    <td className={td}><span className="flex flex-wrap gap-1">{sources.map((s) => <SourceChip key={s} source={s} />)}</span></td>
                    <td className={`${td} text-end`}>
                      <button type="button" className="text-brand-700 hover:underline text-xs inline-flex items-center gap-1 whitespace-nowrap"
                        onClick={() => onOpenPerson?.(r.employee_id, params.year, params.month)}>
                        Open {r.name} <ArrowRight size={12} aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
            <tfoot className="border-t border-slate-200 font-semibold text-slate-800">
              <tr data-testid="inputs-totals">
                <th scope="row" className={`${td} text-start`}>Total</th>
                <td className={`${td} text-green-700`}>{fmt(data.totals?.earnings)}</td>
                <td className={`${td} text-red-600`}>{fmt(data.totals?.deductions)}</td>
                <td className={td}>{signed(data.totals?.days)}</td>
                <td className={td} colSpan={2} />
              </tr>
            </tfoot>
          </table>
        )}
      </div>
    </div>
  )
}
