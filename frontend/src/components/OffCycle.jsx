import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Loader2, Trash2, Download, Upload, Calculator, Lock, RotateCcw, ArrowLeft, AlertTriangle, CheckCircle2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { downloadFile } from './taxCommon'
import { FormError, splitErrors } from './expenseCommon'
import { useDebounced, usePick } from './EmployeePick'

/* Roadmap 26 E: off-cycle payroll: a payslip besides the monthly one (bonus, arrears now, claims now, a correction). */

const KINDS = [
  ['bonus', 'Bonus / incentive', 'An amount or a % of the monthly gross.'],
  ['arrears', 'Arrears now', 'Pays pending arrears of job changes now.'],
  ['reimbursement', 'Expense claims now', 'Pays approved claims now instead of with the salary.'],
  ['correction', 'Correction', 'A one-time amount with a reason.'],
]
const KIND_LABEL = Object.fromEntries(KINDS.map(([k, l]) => [k, l]))
const KIND_TONE = { bonus: 'bg-violet-50 text-violet-700', arrears: 'bg-sky-50 text-sky-700', reimbursement: 'bg-emerald-50 text-emerald-700', correction: 'bg-amber-50 text-amber-800' }
const LONG = { timeout: 15 * 60_000 }
const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
export const payDateText = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '')

function KindChip({ kind, label }) {
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${KIND_TONE[kind] || 'bg-slate-100 text-slate-600'}`}>{label || KIND_LABEL[kind] || kind}</span>
}

function StatusChip({ status }) {
  return status === 'final'
    ? <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-100 text-blue-700" data-testid="offcycle-status">Final</span>
    : <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-600" data-testid="offcycle-status">Draft</span>
}

function useEntities() {
  return useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
}

export default function OffCycle() {
  const [params, setParams] = useSearchParams()
  const runId = Number(params.get('run')) || null
  const open = (id) => setParams(id ? { tab: 'offcycle', run: String(id) } : { tab: 'offcycle' })
  return (
    <div data-testid="offcycle">
      {runId ? <RunPage key={runId} id={runId} onBack={() => open(null)} /> : <RunList onOpen={open} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the runs */

function RunList({ onOpen }) {
  const thisYear = new Date().getFullYear()
  const [year, setYear] = useState(String(thisYear))
  const [adding, setAdding] = useState(false)
  const { data: entities = [] } = useEntities()
  const list = useQuery({
    queryKey: ['offcycle-runs', year],
    queryFn: () => api.get('/api/payroll/off-cycle', { params: year ? { year: Number(year) } : {} }).then((r) => r.data),
  })
  const curOf = (r) => entities.find((x) => x.id === r.entity_id)?.currency || 'INR'
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="oc-year">Year</label>
          <select id="oc-year" className="input" value={year} onChange={(e) => setYear(e.target.value)}>
            <option value="">All years</option>
            {[thisYear + 1, thisYear, thisYear - 1, thisYear - 2].map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
        </div>
        <span className="flex-1" />
        {!adding && (
          <button type="button" className="btn-primary" onClick={() => setAdding(true)} data-testid="offcycle-new">
            <Plus size={15} aria-hidden="true" /> New off-cycle run
          </button>
        )}
      </div>
      {adding && <NewRunForm entities={entities} onCancel={() => setAdding(false)} onCreated={(id) => { setAdding(false); onOpen(id) }} />}

      <div className="card overflow-x-auto">
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the off-cycle runs" /></div>
        ) : !list.data?.length ? (
          <p className="p-4 text-sm text-slate-400" data-testid="offcycle-empty">No off-cycle runs{year ? ` in ${year}` : ''} yet.</p>
        ) : (
          <table className="w-full text-sm min-w-[820px]" data-testid="offcycle-runs">
            <thead className="table-head"><tr>
              {['Run', 'Kind', 'Pay date', 'Status'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['People', 'Gross', 'TDS', 'Net'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => onOpen(r.id)} data-testid={`offcycle-run-${r.id}`}>
                  <td className={td}>
                    <button type="button" className="font-medium text-brand-700 hover:underline text-start" onClick={(e) => { e.stopPropagation(); onOpen(r.id) }}>{r.label}</button>
                  </td>
                  <td className={td}><KindChip kind={r.kind} label={r.kind_label} /></td>
                  <td className={`${td} whitespace-nowrap`}>{payDateText(r.pay_date)}</td>
                  <td className={td}><StatusChip status={r.status} /></td>
                  <td className={num}>{r.totals?.people ?? 0}</td>
                  <td className={num}>{money(r.totals?.gross || 0, curOf(r))}</td>
                  <td className={num}>{money(r.totals?.tds || 0, curOf(r))}</td>
                  <td className={`${num} font-medium text-slate-900`}>{money(r.totals?.net || 0, curOf(r))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function NewRunForm({ entities, onCancel, onCreated }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({ kind: 'bonus', label: '', pay_date: today(), entity_id: '', notes: '' })
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }))
  const create = useMutation({
    mutationFn: () => api.post('/api/payroll/off-cycle', {
      kind: form.kind, label: form.label.trim(), pay_date: form.pay_date,
      entity_id: form.entity_id ? Number(form.entity_id) : null, notes: form.notes.trim() || null,
    }).then((r) => r.data),
    onSuccess: (run) => {
      qc.invalidateQueries({ queryKey: ['offcycle-runs'] })
      qc.setQueryData(['offcycle-run', run.id], run)
      toast.success(`Created ${run.label}`)
      onCreated(run.id)
    },
    onError: (e) => {
      const s = splitErrors(e, ['kind', 'label', 'pay_date', 'entity_id', 'notes'], 'Could not create the run')
      setErrs({ fields: s.fields, text: s.text })
    },
  })
  const fe = errs.fields
  const fieldErr = (k) => fe[k] && <p className="mt-1 text-xs text-red-600" id={`oc-${k}-err`}>{fe[k]}</p>
  return (
    <form className="card p-5 space-y-4" data-testid="offcycle-form" aria-label="New off-cycle run"
      onSubmit={(e) => { e.preventDefault(); setErrs({ fields: {}, text: '' }); create.mutate() }}>
      <h3 className="font-semibold text-slate-900">New off-cycle run</h3>
      <fieldset>
        <legend className="label">Kind</legend>
        <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Kind">
          {KINDS.map(([k, l, help]) => (
            <label key={k} htmlFor={`oc-kind-${k}`} className={`flex items-start gap-2 rounded-lg border p-3 text-sm cursor-pointer ${form.kind === k ? 'border-brand-500 bg-brand-50/40' : 'border-slate-200'}`}>
              <input id={`oc-kind-${k}`} type="radio" name="oc-kind" value={k} className="mt-1" checked={form.kind === k} onChange={() => set('kind')(k)} />
              <span><span className="font-medium text-slate-900">{l}</span><span className="block text-xs text-slate-500">{help}</span></span>
            </label>
          ))}
        </div>
        {fieldErr('kind')}
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label className="label" htmlFor="oc-label">Label</label>
          <input id="oc-label" className="input" maxLength={120} required value={form.label} onChange={set('label')} placeholder="e.g. Diwali bonus 2026"
            aria-invalid={!!fe.label} aria-describedby={fe.label ? 'oc-label-err' : undefined} />
          {fieldErr('label')}
        </div>
        <div>
          <label className="label" htmlFor="oc-pay-date">Pay date</label>
          <input id="oc-pay-date" type="date" className="input" required value={form.pay_date} onChange={set('pay_date')}
            aria-invalid={!!fe.pay_date} aria-describedby={fe.pay_date ? 'oc-pay_date-err' : 'oc-pay-date-help'} />
          {fe.pay_date ? fieldErr('pay_date') : <p id="oc-pay-date-help" className="mt-1 text-xs text-slate-500">Its month is the payroll month.</p>}
        </div>
        <div>
          <label className="label" htmlFor="oc-entity">Company <span className="font-normal text-slate-400">(optional)</span></label>
          <select id="oc-entity" className="input" value={form.entity_id} onChange={set('entity_id')}
            aria-invalid={!!fe.entity_id} aria-describedby={fe.entity_id ? 'oc-entity_id-err' : undefined}>
            <option value="">Any company</option>
            {entities.filter((x) => x.is_active).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          {fieldErr('entity_id')}
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="oc-notes">Notes <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="oc-notes" className="input" maxLength={500} value={form.notes} onChange={set('notes')} />
          {fieldErr('notes')}
        </div>
      </div>
      <FormError text={errs.text} testid="offcycle-form-error" />
      <div className="flex justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={create.isPending}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={create.isPending} data-testid="offcycle-create">
          {create.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} aria-hidden="true" />} Create run
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── one run */

const itemsText = (l, fmt) => [
  ...(Number(l.bonus) > 0 ? [`Bonus ${fmt(l.bonus)}`] : []),
  ...(l.items || []).map((i) => `${i.label} ${fmt(i.amount)}`),
  ...(l.arrears_items || []).map((i) => `${i.label} ${fmt(i.amount)}`),
  ...(l.reimbursement_items || []).map((i) => `${i.label} ${fmt(i.amount)}`),
]

function RunPage({ id, onBack }) {
  const qc = useQueryClient()
  const key = ['offcycle-run', id]
  const q = useQuery({ queryKey: key, queryFn: () => api.get(`/api/payroll/off-cycle/${id}`).then((r) => r.data) })
  const { data: entities = [] } = useEntities()
  const [warn, setWarn] = useState({})
  const [confirm, setConfirm] = useState(null)
  const [confirmError, setConfirmError] = useState('')
  const run = q.data
  const entity = entities.find((x) => x.id === run?.entity_id)
  const cur = entity?.currency || run?.lines?.[0]?.currency || 'INR'
  const fmt = (n) => money(Number(n) || 0, cur)

  const changed = (v) => {
    if (v) qc.setQueryData(key, v)
    qc.invalidateQueries({ queryKey: ['offcycle-runs'] })
    for (const k of [['payroll'], ['my-payslips']]) qc.invalidateQueries({ queryKey: k })
  }
  const compute = useMutation({
    mutationFn: () => api.post(`/api/payroll/off-cycle/${id}/compute`, null, LONG).then((r) => r.data),
    onSuccess: (v) => {
      setWarn(Object.fromEntries((v.lines || []).map((l) => [l.record_id, l.warnings || []])))
      changed(v)
      toast.success('Computed')
    },
    onError: (e) => toast.error(errorText(e, 'Could not compute the run')),
  })
  const finalise = useMutation({
    mutationFn: () => api.post(`/api/payroll/off-cycle/${id}/finalise`, null, LONG).then((r) => r.data),
    onSuccess: (v) => { setConfirm(null); changed(v); toast.success(`${v.label} is final`) },
    onError: (e) => setConfirmError(errorText(e, 'Could not finalise the run')),
  })
  const reopen = useMutation({
    mutationFn: () => api.post(`/api/payroll/off-cycle/${id}/reopen`).then((r) => r.data),
    onSuccess: (v) => { changed(v); toast.success(`${v.label} reopened`) },
    onError: (e) => toast.error(errorText(e, 'Could not reopen the run')),
  })
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/payroll/off-cycle/${id}`),
    onSuccess: () => {
      toast.success(`Deleted ${run?.label || 'the run'}`)
      qc.removeQueries({ queryKey: key })
      changed(null)
      onBack()
    },
    onError: (e) => setConfirmError(errorText(e, 'Could not delete the run')),
  })
  const removeLine = useMutation({
    mutationFn: (l) => api.delete(`/api/payroll/off-cycle/${id}/people/${l.record_id}`),
    onSuccess: (_, l) => { toast.success(`Removed ${l.name}`); changed(null); qc.invalidateQueries({ queryKey: key }) },
    onError: (e) => toast.error(errorText(e, 'Could not remove the person')),
  })
  const download = async (url, name, fail) => { const err = await downloadFile(url, undefined, name, fail); if (err) toast.error(err) }
  const ask = (k) => { setConfirmError(''); setConfirm(k) }

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-3">
        <button type="button" className="btn-secondary" onClick={onBack}><ArrowLeft size={15} aria-hidden="true" /> All off-cycle runs</button>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the off-cycle run" />
      </div>
    )
  }
  const draft = run.status === 'draft'
  const lines = run.lines || []
  const sum = (k) => lines.reduce((s, l) => s + (Number(l[k]) || 0), 0)
  const busy = compute.isPending || finalise.isPending || reopen.isPending || remove.isPending

  return (
    <div className="space-y-5" data-testid="offcycle-run">
      <button type="button" className="text-sm text-brand-700 hover:underline inline-flex items-center gap-1" onClick={onBack}>
        <ArrowLeft size={14} aria-hidden="true" /> All off-cycle runs
      </button>
      <div className="card p-5 space-y-3">
        <div className="flex flex-wrap items-start gap-3">
          <div className="flex-1 min-w-0">
            <h2 className="text-lg font-semibold text-slate-900 break-words" data-testid="offcycle-run-label">{run.label}</h2>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
              <KindChip kind={run.kind} label={run.kind_label} />
              <span>Paid {payDateText(run.pay_date)}</span>
              <span className="text-slate-400">·</span>
              <span>{new Date(run.year, run.month - 1, 15).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })} payroll</span>
              {entity && <><span className="text-slate-400">·</span><span>{entity.name}</span></>}
              <StatusChip status={run.status} />
            </p>
            {run.notes && <p className="mt-1 text-xs text-slate-500 break-words">{run.notes}</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            {draft && (
              <button type="button" className="btn-secondary" disabled={busy || !lines.length} onClick={() => compute.mutate()} data-testid="offcycle-compute">
                {compute.isPending ? <Loader2 size={15} className="animate-spin" /> : <Calculator size={15} aria-hidden="true" />} Compute
              </button>
            )}
            {draft && (
              <button type="button" className="btn-primary" disabled={busy || !lines.length} aria-expanded={confirm === 'finalise'} onClick={() => ask('finalise')} data-testid="offcycle-finalise">
                <Lock size={15} aria-hidden="true" /> Finalise
              </button>
            )}
            {!draft && (
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => reopen.mutate()} data-testid="offcycle-reopen">
                {reopen.isPending ? <Loader2 size={15} className="animate-spin" /> : <RotateCcw size={15} aria-hidden="true" />} Reopen
              </button>
            )}
            <button type="button" className="btn-secondary" onClick={() => download(`/api/payroll/off-cycle/${id}.xlsx`, `Off_cycle_${id}.xlsx`, 'Could not download the Excel')}>
              <Download size={15} aria-hidden="true" /> Download Excel
            </button>
            {!draft && (
              <button type="button" className="btn-secondary" onClick={() => download(`/api/payroll/off-cycle/${id}/bank.csv`, `Off_cycle_${id}_NEFT.csv`, 'Could not download the bank file')} data-testid="offcycle-bank">
                <Download size={15} aria-hidden="true" /> Download bank file
              </button>
            )}
            {draft && (
              <button type="button" className="btn-secondary text-red-700" disabled={busy} aria-expanded={confirm === 'delete'} onClick={() => ask('delete')} data-testid="offcycle-delete">
                <Trash2 size={15} aria-hidden="true" /> Delete run
              </button>
            )}
          </div>
        </div>
        {confirm === 'finalise' && draft && (
          <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-3 space-y-2" role="group" aria-label="Finalise the run">
            <p className="text-sm text-slate-700">Finalise {run.label} for {lines.length} {lines.length === 1 ? 'person' : 'people'} (net {fmt(run.totals?.net)})? The payslips are locked and the people are told; reopen it to change anything.</p>
            <FormError text={confirmError} testid="offcycle-confirm-error" />
            <div className="flex gap-2 justify-end">
              <button type="button" className="btn-secondary text-xs" onClick={() => setConfirm(null)} disabled={busy}>Cancel</button>
              <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => { setConfirmError(''); finalise.mutate() }} data-testid="offcycle-finalise-yes">
                {finalise.isPending ? <Loader2 size={13} className="animate-spin" /> : <Lock size={13} />} Yes, finalise</button>
            </div>
          </div>
        )}
        {confirm === 'delete' && draft && (
          <div className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" role="group" aria-label="Delete the run">
            <p className="text-sm text-slate-700">Delete {run.label}? Its draft payslips go; claims and arrears it held are free to be paid again.</p>
            <FormError text={confirmError} testid="offcycle-confirm-error" />
            <div className="flex gap-2 justify-end">
              <button type="button" className="btn-secondary text-xs" onClick={() => setConfirm(null)} disabled={busy}>Keep it</button>
              <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 text-xs" disabled={busy} onClick={() => { setConfirmError(''); remove.mutate() }} data-testid="offcycle-delete-yes">
                {remove.isPending ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Yes, delete</button>
            </div>
          </div>
        )}
      </div>

      {draft && <AddPeople run={run} onChanged={changed} />}
      {draft && <UploadSheet run={run} onChanged={changed} />}

      <div className="card overflow-x-auto">
        <p className="px-4 pt-3 font-semibold text-slate-900">People ({lines.length})</p>
        {!lines.length ? (
          <p className="p-4 text-sm text-slate-400" data-testid="offcycle-lines-empty">No one in this run yet.</p>
        ) : (
          <table className="w-full text-sm min-w-[960px] mt-2" data-testid="offcycle-lines">
            <thead className="table-head"><tr>
              <th className={th}>Person</th><th className={th}>What it pays</th>
              {['Gross', 'PF', 'ESI', 'TDS', 'Claims paid', 'Net'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              {draft && <th className={th}><span className="sr-only">Remove</span></th>}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {lines.map((l) => {
                const lineFmt = (n) => money(Number(n) || 0, l.currency || cur)
                const items = itemsText(l, lineFmt)
                const warnings = l.warnings?.length ? l.warnings : warn[l.record_id] || []
                return (
                  <tr key={l.record_id} data-testid={`offcycle-line-${l.employee_id}`}>
                    <td className={td}>
                      <span className="font-medium text-slate-900">{l.name}</span>
                      {l.code && <span className="block text-xs text-slate-500">{l.code}</span>}
                    </td>
                    <td className={`${td} text-xs text-slate-600`}>
                      {items.length ? <ul className="space-y-0.5">{items.map((x, i) => <li key={i}>{x}</li>)}</ul> : <span className="text-slate-400">—</span>}
                      {warnings.map((w) => (
                        <p key={w} className="mt-1 flex items-start gap-1 text-amber-800" data-testid="offcycle-warning">
                          <AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> {w}
                        </p>
                      ))}
                    </td>
                    <td className={num}>{lineFmt(l.gross)}</td>
                    <td className={num}>{lineFmt(l.employee_pf)}</td>
                    <td className={num}>{lineFmt(l.esi)}</td>
                    <td className={num}>{lineFmt(l.tds)}</td>
                    <td className={num}>{lineFmt(l.reimbursement)}</td>
                    <td className={`${num} font-semibold text-slate-900`} data-testid="offcycle-line-net">{lineFmt(l.net)}</td>
                    {draft && (
                      <td className={`${td} text-end`}>
                        <button type="button" className="btn-secondary text-xs" aria-label={`Remove ${l.name}`} disabled={removeLine.isPending}
                          onClick={() => removeLine.mutate(l)}><X size={13} aria-hidden="true" /> Remove</button>
                      </td>
                    )}
                  </tr>
                )
              })}
            </tbody>
            <tfoot className="border-t border-slate-200 font-semibold text-slate-800">
              <tr data-testid="offcycle-totals">
                <th scope="row" className={`${td} text-start`} colSpan={2}>Total</th>
                <td className={num}>{fmt(run.totals?.gross)}</td>
                <td className={num}>{fmt(sum('employee_pf'))}</td>
                <td className={num}>{fmt(sum('esi'))}</td>
                <td className={num}>{fmt(run.totals?.tds)}</td>
                <td className={num}>{fmt(sum('reimbursement'))}</td>
                <td className={num}>{fmt(run.totals?.net)}</td>
                {draft && <td className={td} />}
              </tr>
            </tfoot>
          </table>
        )}
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── adding people */

function ProblemsTable({ list, head, testid }) {
  if (!list?.length) return null
  return (
    <div className="rounded-lg border border-red-200 overflow-x-auto">
      <p className="px-3 pt-2 text-sm font-semibold flex items-center gap-1.5 text-red-700"><AlertTriangle size={15} aria-hidden="true" /> Not added ({list.length})</p>
      <table className="w-full text-sm min-w-[420px] mt-1" data-testid={testid}>
        <thead className="table-head"><tr>{[head, 'Problem'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {list.slice(0, 300).map((e, i) => (
            <tr key={i}><td className={td}>{e.who}</td><td className={`${td} text-red-700`}>{e.message}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function AddPeople({ run, onChanged }) {
  const [search, setSearch] = useState('')
  const [picked, setPicked] = useState([])
  const [mode, setMode] = useState('amount')
  const [value, setValue] = useState('')
  const [label, setLabel] = useState('')
  const [error, setError] = useState('')
  const [problems, setProblems] = useState([])
  // 34 S: the server searches (50 at a time); the people seen so far keep their names for the messages
  const emps = usePick({ q: useDebounced(search), limit: 50 })
  const [seen, setSeen] = useState({})
  useEffect(() => { if (emps.data?.length) setSeen((m) => ({ ...m, ...Object.fromEntries(emps.data.map((e) => [e.id, e])) })) }, [emps.data])
  const inRun = useMemo(() => new Set((run.lines || []).map((l) => l.employee_id)), [run.lines])
  const byId = seen
  const shown = useMemo(() => (emps.data || []).filter((e) => !inRun.has(e.id)), [emps.data, inRun])
  const paid = run.kind === 'bonus' || run.kind === 'correction'
  const pct = run.kind === 'bonus' && mode === 'percent'
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))

  const add = useMutation({
    mutationFn: (people) => api.post(`/api/payroll/off-cycle/${run.id}/people`, { people }, LONG).then((r) => r.data),
    onSuccess: (r, people) => {
      onChanged(r.run)
      const failed = new Set((r.errors || []).map((e) => people[e.index]?.employee_id))
      setPicked((p) => p.filter((x) => failed.has(x)))
      setProblems((r.errors || []).map((e) => ({ who: byId[e.employee_id ?? people[e.index]?.employee_id]?.name || `Person ${e.index + 1}`, message: e.message })))
      if (r.added) toast.success(`Added ${r.added} ${r.added === 1 ? 'person' : 'people'}`)
    },
    onError: (e) => setError(errorText(e, 'Could not add the people')),
  })
  const submit = (e) => {
    e.preventDefault()
    setError('')
    setProblems([])
    if (!picked.length) { setError('Pick at least one person.'); return }
    if (paid && !(Number(value) > 0)) { setError(pct ? 'A percent more than 0.' : 'An amount more than 0.'); return }
    if (run.kind === 'correction' && !label.trim()) { setError('What the correction is for.'); return }
    add.mutate(picked.map((id) => ({
      employee_id: id,
      ...(paid ? (pct ? { percent: Number(value) } : { amount: Number(value) }) : {}),
      ...(run.kind === 'correction' ? { label: label.trim() } : {}),
    })))
  }

  return (
    <form className="card p-5 space-y-4" onSubmit={submit} data-testid="offcycle-add" aria-label="Add people">
      <h3 className="font-semibold text-slate-900">Add people</h3>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-2">
          <label className="label" htmlFor="oc-search">People</label>
          <input id="oc-search" className="input" placeholder="Search by name, code or department" value={search} onChange={(e) => setSearch(e.target.value)} />
          {emps.isLoading ? <LoadingSpinner /> : emps.isError ? (
            <LoadError compact error={emps.error} onRetry={emps.refetch} retrying={emps.isFetching} fallback="Could not load the employees" />
          ) : (
            <div className="max-h-56 overflow-y-auto rounded-lg border border-slate-200 divide-y divide-slate-100" role="group" aria-label="Pick people" data-testid="offcycle-pick">
              {!shown.length && <p className="p-3 text-sm text-slate-400">No one to add.</p>}
              {shown.map((e) => (
                <label key={e.id} className="flex items-center gap-2 px-3 py-1.5 text-sm cursor-pointer hover:bg-slate-50">
                  <input type="checkbox" checked={picked.includes(e.id)} onChange={() => toggle(e.id)} aria-label={e.name} />
                  <span className="min-w-0 truncate">{e.name}<span className="text-xs text-slate-500">{e.employee_code ? ` · ${e.employee_code}` : ''}{e.department ? ` · ${e.department}` : ''}</span></span>
                </label>
              ))}
            </div>
          )}
          <p className="text-xs text-slate-500" data-testid="offcycle-picked">{picked.length} picked
            {picked.length > 0 && <button type="button" className="ms-2 text-brand-700 hover:underline" onClick={() => setPicked([])}>Clear</button>}</p>
        </div>
        <div className="space-y-3">
          {run.kind === 'bonus' && (
            <fieldset className="flex flex-wrap gap-4 text-sm">
              <legend className="label">Bonus as</legend>
              {[['amount', 'An amount'], ['percent', '% of the monthly gross']].map(([k, l]) => (
                <label key={k} className="flex items-center gap-1.5" htmlFor={`oc-mode-${k}`}>
                  <input id={`oc-mode-${k}`} type="radio" name="oc-mode" checked={mode === k} onChange={() => setMode(k)} /> {l}
                </label>
              ))}
            </fieldset>
          )}
          {paid && (
            <div>
              <label className="label" htmlFor="oc-value">{pct ? 'Percent' : 'Amount'} (each person)</label>
              <input id="oc-value" type="number" min="0" step="0.01" className="input" value={value} onChange={(e) => setValue(e.target.value)} />
            </div>
          )}
          {run.kind === 'correction' && (
            <div>
              <label className="label" htmlFor="oc-line-label">What it is for</label>
              <input id="oc-line-label" className="input" maxLength={80} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Overtime missed in September" />
            </div>
          )}
          {!paid && (
            <p className="text-sm text-slate-600">
              {run.kind === 'arrears' ? 'Each person\'s pending arrears of job changes are worked out and paid.' : 'Each person\'s approved expense claims are worked out and paid.'}
            </p>
          )}
        </div>
      </div>
      <FormError text={error} testid="offcycle-add-error" />
      <ProblemsTable list={problems} head="Person" testid="offcycle-add-errors" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary" disabled={add.isPending} data-testid="offcycle-add-submit">
          {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} aria-hidden="true" />} Add {picked.length || ''} {picked.length === 1 ? 'person' : 'people'}
        </button>
      </div>
    </form>
  )
}

function UploadSheet({ run, onChanged }) {
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const upload = useMutation({
    mutationFn: (f) => { const fd = new FormData(); fd.append('file', f); return api.post(`/api/payroll/off-cycle/${run.id}/upload`, fd, LONG).then((r) => r.data) },
    onSuccess: (r) => {
      onChanged(r.run)
      setResult(r)
      setFile(null)
      setFileKey((k) => k + 1)
      if (r.added) toast.success(`Added ${r.added} from the sheet`)
    },
    onError: (e) => setError(errorText(e, 'Could not read the sheet')),
  })
  return (
    <div className="card p-5 space-y-3" data-testid="offcycle-upload">
      <h3 className="font-semibold text-slate-900">Upload a sheet</h3>
      <p className="text-xs text-slate-500">Columns: Employee code, Amount, Percent, Label (Excel or CSV). Percent is for a bonus; Label is needed for a correction.</p>
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="oc-file">The sheet</label>
          <input key={fileKey} id="oc-file" type="file" accept=".xlsx,.csv" className="input py-1.5"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setError(''); setResult(null) }} />
        </div>
        <button type="button" className="btn-secondary" disabled={!file || upload.isPending} onClick={() => { setError(''); upload.mutate(file) }} data-testid="offcycle-upload-submit">
          {upload.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} aria-hidden="true" />} Upload
        </button>
      </div>
      <FormError text={error} testid="offcycle-upload-error" />
      {result && (
        <p className="text-sm text-slate-700 flex items-center gap-1.5" data-testid="offcycle-upload-result">
          <CheckCircle2 size={15} className="text-green-600" aria-hidden="true" /> Added <strong>{result.added}</strong>{result.errors?.length ? <>, <strong>{result.errors.length}</strong> row(s) not added</> : ''}
        </p>
      )}
      <ProblemsTable list={(result?.errors || []).map((e) => ({ who: e.row ?? '—', message: e.message }))} head="Row" testid="offcycle-upload-errors" />
    </div>
  )
}
