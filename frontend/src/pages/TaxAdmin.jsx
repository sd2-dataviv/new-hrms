import { useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Landmark, Search, Download, Loader2, Save, Unlock, Eye, CheckCircle2, XCircle, AlertTriangle, ArrowLeft, Plus, Trash2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkField, confirmDiscard, focusFirstError } from '../services/validate'
import { errorCode, errorText } from '../services/errors'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError, blobError, ReceiptViewer } from '../components/expenseCommon'
import {
  PROOF_ITEMS, itemLabel, rupees, dateText, fyBefore, fyText, REGIME_NAMES, ProofStatusChip, fetchProof, downloadFile,
  RegimeCards, Breakdown, ChoicesSummary, DeclStatusChip,
} from '../components/taxCommon'
import TaxCertificates from '../components/TaxCertificates'

/* Phase 14 E, HR: /tax/admin (declarations, settings, tax rules, year end, certificates) and
 * /tax/declarations/:id (one person's declaration: check proofs, unlock the regime, the statement). */

const TABS = [['list', 'Declarations'], ['settings', 'Settings'], ['rules', 'Tax Rules'], ['yearend', 'Year End'], ['certs', 'Certificates']]

function FyPicker({ fy, setFy, current, id = 'tax-admin-fy' }) {
  const options = current ? [current, fyBefore(current)].filter(Boolean) : []
  if (!options.length) return null
  return (
    <div>
      <label htmlFor={id} className="label">Financial year</label>
      <select id={id} className="input min-h-11 sm:min-h-0" value={fy || current} onChange={(e) => setFy(e.target.value === current ? '' : e.target.value)}
        data-testid="tax-fy">
        {options.map((f) => <option key={f} value={f}>{fyText(f)}</option>)}
      </select>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── declarations */

function List({ fy, setFy }) {
  const [q, setQ] = useState('')
  const list = useQuery({
    queryKey: ['tax-declarations', fy],
    queryFn: () => api.get('/api/tax/declarations', { params: { fy: fy || undefined } }).then((r) => r.data),
  })
  if (list.isLoading) return <LoadingSpinner />
  if (list.isError) return <LoadError error={list.error} onRetry={list.refetch} fallback="Could not load the declarations" />
  const d = list.data
  const rows = (d.rows || []).filter((r) => !q.trim() || `${r.employee.name} ${r.employee.employee_code || ''}`.toLowerCase().includes(q.trim().toLowerCase()))
  const waiting = (d.rows || []).reduce((n, r) => n + (r.proofs_pending || 0), 0)
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 sm:grid-cols-[12rem_1fr] gap-3 items-end">
        <FyPicker fy={fy} setFy={setFy} current={fy || d.fy} />
        <div>
          <label htmlFor="tax-search" className="label">Find a person</label>
          <div className="relative">
            <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input id="tax-search" className="input ps-9 min-h-11 sm:min-h-0" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or code" />
          </div>
        </div>
      </div>
      <p className="text-sm text-slate-600" data-testid="taxadmin-summary">
        {(d.rows || []).length} declaration{(d.rows || []).length === 1 ? '' : 's'} for {fyText(d.fy)} · {waiting} proof{waiting === 1 ? '' : 's'} waiting ·
        regime locked from {dateText(d.dates?.lock)} · proofs until {dateText(d.dates?.proof_end)}
      </p>
      {rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={q ? Search : Landmark} testid="taxadmin-empty"
            title={q ? 'No One Matches' : 'No Declarations Yet'}
            text={q ? 'Try another name or employee code.' : 'No one has declared for this year yet. Declarations show here once people save them on My Income Tax.'} />
        </div>
      ) : (
        <ul className="space-y-2" data-testid="taxadmin-list">
          {rows.map((r) => (
            <li key={r.id}>
              <Link to={`/tax/declarations/${r.id}`} className="card p-3 flex flex-wrap items-center gap-x-4 gap-y-1 hover:border-brand-300"
                data-testid={`taxadmin-row-${r.id}`}>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold text-slate-900 [overflow-wrap:anywhere]">{r.employee.name}</span>
                  <span className="block text-xs text-slate-500">{[r.employee.employee_code, r.employee.department].filter(Boolean).join(' · ')}</span>
                </span>
                <span className="text-xs text-slate-700">{REGIME_NAMES[r.regime]}{r.regime_unlocked ? ' · unlocked' : ''}</span>
                <DeclStatusChip status={r.status} />
                <span className="text-xs text-slate-700 tabular-nums" dir="ltr">Declared {rupees(r.declared)} · accepted {rupees(r.accepted)}</span>
                {r.proofs_pending > 0 ? (
                  <span className="text-[11px] font-semibold rounded-full bg-amber-50 text-amber-800 px-2 py-0.5" data-testid={`taxadmin-pending-${r.id}`}>
                    {r.proofs_pending} proof{r.proofs_pending === 1 ? '' : 's'} to check
                  </span>
                ) : <span className="text-xs text-slate-500">{r.proofs} proof{r.proofs === 1 ? '' : 's'}</span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── settings */

const MMDD = /^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/
// The server's checks (services/tax_declarations.py save_settings): a real day, lock in Apr–Dec, proofs in Jan–Mar
const realDay = (s) => { const [m, d] = s.split('-').map(Number); return d <= new Date(2027, m, 0).getDate() }
function checkSettings(v) {
  const errs = {}
  for (const k of ['lock', 'proof_start', 'proof_end']) {
    const x = String(v[k] || '').trim()
    if (!MMDD.test(x)) errs[k] = 'As MM-DD, e.g. 04-30'
    else if (!realDay(x)) errs[k] = 'Not a real date'
  }
  if (!errs.lock && !(Number(v.lock.slice(0, 2)) >= 4)) errs.lock = 'The regime locks between April and December'
  if (!errs.proof_start && !errs.proof_end) {
    const ps = v.proof_start.trim(); const pe = v.proof_end.trim()
    if (!(Number(ps.slice(0, 2)) <= 3 && Number(pe.slice(0, 2)) <= 3 && pe > ps)) errs.proof_end = 'The proof window is in January to March, and ends after it starts'
  }
  return errs
}

function Settings() {
  const qc = useQueryClient()
  const s = useQuery({ queryKey: ['tax-settings'], queryFn: () => api.get('/api/tax/settings').then((r) => r.data) })
  const [f, setF] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => { if (s.data && !f) setF(s.data) }, [s.data, f])
  const save = useMutation({
    mutationFn: (body) => api.put('/api/tax/settings', body).then((r) => r.data),
    onSuccess: (data) => { setF(data); setErrors({}); setError(''); qc.setQueryData(['tax-settings'], data); qc.invalidateQueries({ queryKey: ['tax-declarations'] }); toast.success('Saved') },
    onError: (e) => { const r = splitErrors(e, ['lock', 'proof_start', 'proof_end'], 'Could not save the settings'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  if (s.isLoading || !f) return s.isError ? <LoadError error={s.error} onRetry={s.refetch} fallback="Could not load the settings" /> : <LoadingSpinner />
  const fields = [['lock', 'ts-lock', 'The regime locks on (MM-DD)', 'April to December; after it a change needs your unlock.'],
    ['proof_start', 'ts-proof-start', 'Proof window opens (MM-DD)', 'In January to March of the year’s end.'],
    ['proof_end', 'ts-proof-end', 'Proof window closes (MM-DD)', 'After it only accepted proofs count, from the next payroll.']]
  const submit = (e) => {
    e.preventDefault()
    const errs = checkSettings(f)
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ lock: f.lock.trim(), proof_start: f.proof_start.trim(), proof_end: f.proof_end.trim() })
  }
  return (
    <form className="card p-4 space-y-3 max-w-xl" onSubmit={submit} noValidate data-testid="taxadmin-settings">
      {fields.map(([k, id, label, hint]) => (
        <div key={k}>
          <label htmlFor={id} className="label label-req">{label}</label>
          <input id={id} className="input min-h-11 sm:min-h-0 w-36" inputMode="numeric" maxLength={5} value={f[k] || ''} placeholder="MM-DD"
            onChange={(e) => { setF({ ...f, [k]: e.target.value }); setErrors((x) => ({ ...x, [k]: undefined })) }} {...errProps(id, errors[k])} />
          <FieldError id={`${id}-error`} text={errors[k]} />
          <p className="text-xs text-slate-500 mt-1">{hint}</p>
        </div>
      ))}
      <FormError text={error} />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" disabled={save.isPending} data-testid="ts-save">
        {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
      </button>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── tax rules */

const BIG = 1e14                      // a slab limit this high means "and above"
const LIMIT_FIELDS = [['80c', '80C (incl. PF)'], ['80d_self', '80D self'], ['80d_self_senior', '80D self, 60+'], ['80d_parents', '80D parents'],
  ['80d_parents_senior', '80D parents, 60+'], ['80ccd1b', '80CCD(1B) NPS'], ['24b', '24(b) home loan interest'], ['pt', 'Professional tax'],
  ['landlord_pan_above', 'Landlord PAN above (rent a year)']]
const PCT_FIELDS = [['hra_metro', 'HRA: % of basic, metro'], ['hra_other', 'HRA: % of basic, other'], ['hra_rent_over_basic', 'HRA: rent above % of basic']]

const toRegimeForm = (r) => ({
  slabs: (r.slabs || []).map(([lim, rate]) => ({ limit: lim >= BIG ? '' : String(lim), rate: String(Math.round(rate * 10000) / 100) })),
  standard_deduction: String(r.standard_deduction ?? ''), rebate_limit: String(r.rebate_limit ?? ''), rebate_max: String(r.rebate_max ?? ''),
  cess: String(Math.round((r.cess ?? 0) * 10000) / 100), marginal_relief: !!r.marginal_relief, surcharge: r.surcharge || [],
})

function RegimeRules({ name, f, set, errors }) {
  const upd = (patch) => set({ ...f, ...patch })
  const slab = (i, patch) => upd({ slabs: f.slabs.map((s, k) => (k === i ? { ...s, ...patch } : s)) })
  return (
    <fieldset className="card p-3 space-y-2" data-testid={`tr-${name}`}>
      <legend className="px-1 text-sm font-semibold text-slate-900">{REGIME_NAMES[name]}</legend>
      <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead><tr className="text-xs text-slate-500"><th className="text-start font-medium">Income Up to (₹)</th><th className="text-start font-medium">Rate %</th><th><span className="sr-only">Remove</span></th></tr></thead>
        <tbody>
          {f.slabs.map((s, i) => (
            <tr key={i}>
              <td className="pe-2 py-1">
                <input className="input min-h-11 sm:min-h-0" inputMode="numeric" value={s.limit} aria-label={`${REGIME_NAMES[name]} slab ${i + 1}: income up to`}
                  placeholder={i === f.slabs.length - 1 ? 'and above' : ''} onChange={(e) => slab(i, { limit: e.target.value })} id={`tr-${name}-limit-${i}`}
                  {...errProps(`tr-${name}-slabs`, errors[`${name}.slabs`] && i === 0 ? errors[`${name}.slabs`] : '')} />
              </td>
              <td className="pe-2 py-1">
                <input className="input min-h-11 sm:min-h-0 w-24" inputMode="decimal" value={s.rate} aria-label={`${REGIME_NAMES[name]} slab ${i + 1}: rate %`}
                  onChange={(e) => slab(i, { rate: e.target.value })} id={`tr-${name}-rate-${i}`} />
              </td>
              <td className="py-1">
                {f.slabs.length > 1 && (
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-2" onClick={() => upd({ slabs: f.slabs.filter((_, k) => k !== i) })}
                    aria-label={`Remove slab ${i + 1}`}><Trash2 size={14} aria-hidden="true" /></button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => upd({ slabs: [...f.slabs.slice(0, -1), { limit: '', rate: '' }, f.slabs[f.slabs.length - 1]] })}>
        <Plus size={14} aria-hidden="true" /> Add a Slab
      </button>
      <FieldError id={`tr-${name}-slabs-error`} text={errors[`${name}.slabs`] || errors[name]} />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {[['standard_deduction', 'Standard deduction (₹)'], ['rebate_limit', '87A: taxable up to (₹)'], ['rebate_max', '87A: rebate up to (₹)'], ['cess', 'Cess %']].map(([k, label]) => (
          <div key={k}>
            <label htmlFor={`tr-${name}-${k}`} className="label">{label}</label>
            <input id={`tr-${name}-${k}`} className="input min-h-11 sm:min-h-0" inputMode="decimal" maxLength={20} value={f[k]} onChange={(e) => upd({ [k]: e.target.value })}
              {...errProps(`tr-${name}-${k}`, errors[`${name}.${k}`])} />
            <FieldError id={`tr-${name}-${k}-error`} text={errors[`${name}.${k}`]} />
          </div>
        ))}
      </div>
      <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
        <input type="checkbox" className="h-4 w-4" checked={f.marginal_relief} onChange={(e) => upd({ marginal_relief: e.target.checked })} /> Marginal relief above the 87A limit
      </label>
    </fieldset>
  )
}

function Rules({ fy, setFy }) {
  const qc = useQueryClient()
  const rules = useQuery({ queryKey: ['tax-rules', fy], queryFn: () => api.get('/api/tax/rules', { params: { fy: fy || undefined } }).then((r) => r.data) })
  const [f, setF] = useState(null)
  const [start, setStart] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => {
    if (!rules.data) return
    const l = rules.data.limits || {}
    const next = {
      new: toRegimeForm(rules.data.new), old: toRegimeForm(rules.data.old),
      limits: Object.fromEntries([...LIMIT_FIELDS.map(([k]) => [k, String(l[k] ?? '')]), ...PCT_FIELDS.map(([k]) => [k, String(Math.round((l[k] ?? 0) * 10000) / 100)])]),
    }
    setF(next); setStart(JSON.stringify(next))
    setErrors({}); setError('')
  }, [rules.data])
  const pickFy = (x) => { if (confirmDiscard(!!f && JSON.stringify(f) !== start)) setFy(x) }
  const save = useMutation({
    mutationFn: (body) => api.put('/api/tax/rules', body, {
      params: { fy: rules.data.fy }, headers: rules.data.version ? { 'If-Match': rules.data.version } : undefined,
    }).then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['tax-rules', fy], data); qc.invalidateQueries({ queryKey: ['tax-me'] }); toast.success(`${fyText(data.fy)} saved and confirmed`) },
    onError: (e) => {
      // Someone saved the rules after this page opened: load theirs
      if (errorCode(e) === 'edit_conflict') { qc.invalidateQueries({ queryKey: ['tax-rules'] }); toast.error(errorText(e), { duration: 8000 }); return }
      const r = splitErrors(e, (k) => k.startsWith('new') || k.startsWith('old') || k.startsWith('limits'), 'Could not save the tax rules'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  if (rules.isLoading || !f) return rules.isError ? <LoadError error={rules.error} onRetry={rules.refetch} fallback="Could not load the tax rules" /> : <LoadingSpinner />
  const regimeBody = (name) => {
    const r = f[name]
    const slabs = r.slabs.map((s, i) => [i === r.slabs.length - 1 && String(s.limit).trim() === '' ? 1e15 : Number(s.limit), Number(s.rate) / 100])
    return { slabs, standard_deduction: Number(r.standard_deduction), rebate_limit: Number(r.rebate_limit), rebate_max: Number(r.rebate_max),
      cess: Number(r.cess) / 100, marginal_relief: r.marginal_relief, surcharge: r.surcharge }
  }
  const clearErr = (pre) => setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !k.startsWith(pre))))
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const name of ['new', 'old']) {
      const r = f[name]
      const bad = r.slabs.some((s, i) => !(i === r.slabs.length - 1 && String(s.limit).trim() === '') && !(Number(s.limit) > 0))
        || r.slabs.some((s) => String(s.rate).trim() === '' || Number.isNaN(Number(s.rate)) || Number(s.rate) < 0 || Number(s.rate) > 100)
      const lims = r.slabs.map((s, i) => (i === r.slabs.length - 1 && String(s.limit).trim() === '' ? Infinity : Number(s.limit)))
      if (bad) errs[`${name}.slabs`] = 'Each slab needs an income limit (the last one empty: and above) and a rate from 0 to 100'
      else if (lims.some((x, i) => i > 0 && x < lims[i - 1])) errs[`${name}.slabs`] = 'The income limits must rise from slab to slab'
      else if (lims[lims.length - 1] !== Infinity) errs[`${name}.slabs`] = 'The last slab is for all income above: leave its limit empty'
      for (const k of ['standard_deduction', 'rebate_limit', 'rebate_max', 'cess']) {
        const m = checkField(String(r[k]), { required: true, requiredText: 'A number, 0 or more', minNum: 0, maxNum: k === 'cess' ? 20 : 100_000_000 })
        if (m) errs[`${name}.${k}`] = k === 'cess' && Number(r.cess) > 20 ? 'At most 20 %' : m
      }
    }
    for (const [k] of [...LIMIT_FIELDS, ...PCT_FIELDS]) {
      const m = checkField(String(f.limits[k]), { required: true, requiredText: 'A number, 0 or more', minNum: 0, maxNum: PCT_FIELDS.some(([p]) => p === k) ? 100 : 100_000_000 })
      if (m) errs[`limits.${k}`] = m
    }
    setErrors(errs)
    if (Object.keys(errs).length) { setError('Check the highlighted fields.'); focusFirstError(); return }
    setError('')
    const limits = Object.fromEntries([...LIMIT_FIELDS.map(([k]) => [k, Number(f.limits[k])]), ...PCT_FIELDS.map(([k]) => [k, Number(f.limits[k]) / 100])])
    save.mutate({ new: regimeBody('new'), old: regimeBody('old'), limits })
  }
  return (
    <form className="space-y-3" onSubmit={submit} noValidate data-testid="taxadmin-rules">
      <div className="flex flex-wrap items-end gap-3">
        <FyPicker fy={fy} setFy={pickFy} current={rules.data.years?.includes(rules.data.fy) ? rules.data.fy : rules.data.fy} id="tr-fy" />
      </div>
      {rules.data.to_confirm ? (
        <p className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="tr-to-confirm">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>An advisor should confirm the {fyText(rules.data.fy)} values (they are last year’s, carried forward). Saving marks them confirmed.</span>
        </p>
      ) : <p className="text-xs text-slate-500">{fyText(rules.data.fy)} values are confirmed.</p>}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <RegimeRules name="new" f={f.new} set={(x) => { setF({ ...f, new: x }); clearErr('new') }} errors={errors} />
        <RegimeRules name="old" f={f.old} set={(x) => { setF({ ...f, old: x }); clearErr('old') }} errors={errors} />
      </div>
      <fieldset className="card p-3" data-testid="tr-limits">
        <legend className="px-1 text-sm font-semibold text-slate-900">Old Regime Limits</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
          {[...LIMIT_FIELDS.map(([k, l]) => [k, `${l} (₹)`]), ...PCT_FIELDS.map(([k, l]) => [k, l])].map(([k, label]) => (
            <div key={k}>
              <label htmlFor={`tr-limit-${k}`} className="label">{label}</label>
              <input id={`tr-limit-${k}`} className="input min-h-11 sm:min-h-0" inputMode="decimal" maxLength={20} value={f.limits[k]}
                onChange={(e) => { setF({ ...f, limits: { ...f.limits, [k]: e.target.value } }); clearErr(`limits.${k}`) }} {...errProps(`tr-limit-${k}`, errors[`limits.${k}`])} />
              <FieldError id={`tr-limit-${k}-error`} text={errors[`limits.${k}`]} />
            </div>
          ))}
        </div>
      </fieldset>
      <FormError text={error} />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" disabled={save.isPending} data-testid="tr-save">
        {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : `Save ${fyText(rules.data.fy)} Rules`}
      </button>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── year end */

function YearEnd({ fy, setFy }) {
  const list = useQuery({
    queryKey: ['tax-declarations', fy],
    queryFn: () => api.get('/api/tax/declarations', { params: { fy: fy || undefined } }).then((r) => r.data),
  })
  const [quarter, setQuarter] = useState('1')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const current = list.data?.fy
  const [busy16, setBusy16] = useState(false)
  const download16 = async () => {
    setBusy16(true)
    const err = await downloadFile('/api/tax/cleartax-form16.xlsx', { fy: fy || current }, `ClearTax_Form16_PartB_${fy || current}.xlsx`, 'Could not download the file')
    setError(err)
    setBusy16(false)
  }
  const download = async () => {
    setBusy(true)
    const err = await downloadFile('/api/tax/24q.csv', { fy: fy || current, quarter }, `salary-tds-${fy || current}-Q${quarter}.csv`, 'Could not download the file')
    setError(err)
    setBusy(false)
  }
  return (
    <div className="card p-4 space-y-3 max-w-xl" data-testid="taxadmin-yearend">
      <p className="text-sm text-slate-700">The salary TDS of a quarter from the finalised payslips, per person and month (for the 24Q return). The certificate itself (Form 130, Form 16 before 2026-27) comes from TRACES: upload it under Certificates. Each person’s yearly statement is on their declaration page.</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <FyPicker fy={fy} setFy={setFy} current={current} id="ye-fy" />
        <div>
          <label htmlFor="ye-quarter-select" className="label">Quarter</label>
          <select id="ye-quarter-select" className="input min-h-11 sm:min-h-0" value={quarter} onChange={(e) => setQuarter(e.target.value)} data-testid="ye-quarter">
            <option value="1">Q1 (Apr – Jun)</option><option value="2">Q2 (Jul – Sep)</option>
            <option value="3">Q3 (Oct – Dec)</option><option value="4">Q4 (Jan – Mar)</option>
          </select>
        </div>
      </div>
      <FormError text={error} />
      <div className="flex flex-wrap gap-2">
      <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={download} disabled={busy || !current} data-testid="ye-download">
        {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Download Salary TDS (CSV)
      </button>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={download16} disabled={busy16 || !current} data-testid="ye-cleartax-form16">
        {busy16 ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Form 16 Part B for ClearTax (Excel)
      </button>
      </div>
      <p className="text-xs text-slate-500">The Form 16 Part B file has the year's salary, exemptions, deductions and tax per person in the official Part B fields (ClearTax's own template is not public): map the columns on ClearTax's import screen.</p>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function TaxAdmin() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'list'
  const [fy, setFy] = useState('')
  return (
    <div className="space-y-4" data-testid="taxadmin-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Landmark size={20} className="text-brand-600" aria-hidden="true" /> Income Tax</h1>
        <p className="text-sm text-slate-600">Employees’ declarations and proofs (India), the lock and proof dates, this year’s tax rules, and the year-end files.</p>
      </div>
      <div className="flex gap-1 overflow-x-auto whitespace-nowrap -mx-1 px-1" role="tablist" aria-label="Income tax">
        {TABS.map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k}
            className={`shrink-0 rounded-full px-3 min-h-11 sm:min-h-0 sm:py-1.5 text-sm font-medium ${tab === k ? 'bg-brand-600 text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'}`}
            onClick={() => setParams(k === 'list' ? {} : { tab: k }, { replace: true })} data-testid={`taxadmin-tab-${k}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'list' && <List fy={fy} setFy={setFy} />}
      {tab === 'settings' && <Settings />}
      {tab === 'rules' && <Rules fy={fy} setFy={setFy} />}
      {tab === 'yearend' && <YearEnd fy={fy} setFy={setFy} />}
      {tab === 'certs' && <TaxCertificates />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── one declaration (HR) */

function ProofReview({ p, declId, onView }) {
  const qc = useQueryClient()
  const [mode, setMode] = useState(null)           // 'accept' | 'reject'
  const [amount, setAmount] = useState(String(p.amount))
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [opening, setOpening] = useState(false)
  const review = useMutation({
    mutationFn: (body) => api.post(`/api/tax/proofs/${p.id}/review`, body).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['tax-declaration', String(declId)], data)
      qc.invalidateQueries({ queryKey: ['tax-declarations'] })
      setMode(null); setErrors({}); setError('')
      toast.success(data ? 'Proof checked' : 'Saved')
    },
    onError: (e) => {
      const r = splitErrors(e, ['note', 'accepted_amount'], 'Could not save the check')
      setErrors(r.fields); setError(r.text); toast.error(r.toast)
      const first = r.fields.accepted_amount ? `rv-amount-${p.id}` : r.fields.note ? `rv-note-${p.id}` : null
      if (first) setTimeout(() => document.getElementById(first)?.focus(), 0)
    },
  })
  const submit = () => {
    const errs = {}
    const amt = Number(amount)
    if (mode === 'accept' && (!Number.isFinite(amt) || !(amt > 0) || amt > Number(p.amount) + 0.004)) errs.accepted_amount = `More than 0, at most ${rupees(p.amount)}`
    const nm = checkField(note, { max: 300 })
    if (nm) errs.note = nm
    const part = mode === 'accept' && amt < Number(p.amount) - 0.004
    if ((mode === 'reject' || part) && note.trim().length < 3) errs.note = mode === 'reject' ? 'Say why, so they can send a better proof' : 'Say why only part is accepted'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { document.getElementById(errs.accepted_amount ? `rv-amount-${p.id}` : `rv-note-${p.id}`)?.focus(); return }
    review.mutate(mode === 'accept' ? { status: 'accepted', accepted_amount: amt, note: note.trim() || null } : { status: 'rejected', note: note.trim() })
  }
  const view = async () => {
    setOpening(true)
    try { onView(await fetchProof(p)) } catch (e) { toast.error(await blobError(e, 'Could not open the proof')) } finally { setOpening(false) }
  }
  return (
    <li className="py-3 space-y-2" data-testid={`proof-${p.id}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-sm font-semibold text-slate-900 tabular-nums" dir="ltr">{rupees(p.amount)}</span>
        <ProofStatusChip p={p} testid={`proof-status-${p.id}`} />
        <span className="text-xs text-slate-500 min-w-0 break-all">{p.name}</span>
      </div>
      {p.note && <p className="text-xs text-slate-700">Note: {p.note}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={view} disabled={opening} data-testid={`proof-view-${p.id}`}
          aria-label={`View the proof: ${p.label}, ${rupees(p.amount)}`}>
          {opening ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />} View
        </button>
        {!mode && (
          <>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm text-emerald-800" onClick={() => { setMode('accept'); setAmount(String(p.accepted_amount ?? p.amount)) }}
              data-testid={`proof-accept-${p.id}`}><CheckCircle2 size={14} aria-hidden="true" /> {p.status === 'pending' ? 'Accept' : 'Change: Accept'}</button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm text-red-700" onClick={() => setMode('reject')}
              data-testid={`proof-reject-${p.id}`}><XCircle size={14} aria-hidden="true" /> {p.status === 'pending' ? 'Reject' : 'Change: Reject'}</button>
          </>
        )}
      </div>
      {mode && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" role="group" aria-label={mode === 'accept' ? 'Accept the proof' : 'Reject the proof'}>
          {mode === 'accept' && (
            <div>
              <label htmlFor={`rv-amount-${p.id}`} className="label">Amount accepted (₹)</label>
              <input id={`rv-amount-${p.id}`} className="input min-h-11 sm:min-h-0 w-40 max-w-full" inputMode="decimal" maxLength={15} value={amount}
                onChange={(e) => { setAmount(e.target.value); setErrors((x) => ({ ...x, accepted_amount: undefined })) }} {...errProps(`rv-amount-${p.id}`, errors.accepted_amount)} />
              <FieldError id={`rv-amount-${p.id}-error`} text={errors.accepted_amount} />
            </div>
          )}
          <div>
            <label htmlFor={`rv-note-${p.id}`} className={`label ${mode === 'reject' ? 'label-req' : ''}`}>{mode === 'reject' ? 'Why (they see this)' : 'Note (needed when you accept only part)'}</label>
            <textarea id={`rv-note-${p.id}`} className="input min-h-11" rows={2} maxLength={300} value={note}
              onChange={(e) => { setNote(e.target.value); setErrors((x) => ({ ...x, note: undefined })) }} {...errProps(`rv-note-${p.id}`, errors.note)} />
            <FieldError id={`rv-note-${p.id}-error`} text={errors.note} />
          </div>
          <FormError text={error} />
          <div className="flex flex-wrap gap-2">
            <button type="button" className={`btn-primary ${mode === 'accept' ? '' : 'bg-red-600 hover:bg-red-700 border-red-600'} min-h-11 sm:min-h-0 text-sm`} onClick={submit} disabled={review.isPending}
              data-testid={`proof-review-save-${p.id}`}>
              {review.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : mode === 'accept' ? <CheckCircle2 size={14} aria-hidden="true" /> : <XCircle size={14} aria-hidden="true" />}
              {review.isPending ? ' Saving…' : mode === 'accept' ? ' Accept' : ' Reject'}
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm"
              onClick={() => { if (confirmDiscard(!!note.trim())) { setMode(null); setNote(''); setErrors({}); setError('') } }}>Cancel</button>
          </div>
        </div>
      )}
    </li>
  )
}

export function TaxDeclarationPage() {
  const { id } = useParams()
  const qc = useQueryClient()
  const [view, setView] = useState(null)
  const [unlocking, setUnlocking] = useState(false)
  const [busy, setBusy] = useState(false)
  const q = useQuery({ queryKey: ['tax-declaration', String(id)], queryFn: () => api.get(`/api/tax/declarations/${id}`).then((r) => r.data) })
  const unlock = useMutation({
    mutationFn: () => api.post(`/api/tax/declarations/${id}/unlock`).then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['tax-declaration', String(id)], data); qc.invalidateQueries({ queryKey: ['tax-declarations'] }); setUnlocking(false); toast.success('Unlocked for one change') },
    onError: (e) => { setUnlocking(false); toast.error(errorText(e, 'Could not unlock it')) },
  })
  const byItem = useMemo(() => PROOF_ITEMS.map((k) => [k, (q.data?.proofs || []).filter((p) => p.item === k)]).filter(([, l]) => l.length), [q.data])
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the declaration" />
  const d = q.data
  const e = d.employee
  const statement = async () => {
    setBusy(true)
    const err = await downloadFile(`/api/tax/statement/${e.id}.pdf`, { fy: d.fy }, `tax-statement-${d.fy}.pdf`, 'Could not download the statement')
    if (err) toast.error(err)
    setBusy(false)
  }
  return (
    <div className="space-y-4" data-testid="taxdecl-page">
      <Link to="/tax/admin" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0"><ArrowLeft size={14} aria-hidden="true" /> Income Tax</Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title [overflow-wrap:anywhere]">{e.name}</h1>
          <p className="text-sm text-slate-600">{[e.employee_code, e.designation, e.department].filter(Boolean).join(' · ')} · {fyText(d.fy)}</p>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <DeclStatusChip status={d.status} testid="taxdecl-status" />
            <span className="text-xs font-semibold text-slate-700" data-testid="taxdecl-regime">{REGIME_NAMES[d.regime]}</span>
            {d.regime_unlocked && <span className="text-[11px] rounded-full bg-sky-50 text-sky-700 px-2 py-0.5">Unlocked for one change</span>}
          </div>
        </div>
        <div className="flex flex-wrap gap-2 w-full sm:w-auto">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm justify-center flex-1 sm:flex-none" onClick={statement} disabled={busy} data-testid="taxdecl-statement">
            {busy ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />} Tax Statement (PDF)
          </button>
          {d.regime_locked && !d.regime_unlocked && !unlocking && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm justify-center flex-1 sm:flex-none" onClick={() => setUnlocking(true)} data-testid="taxdecl-unlock">
              <Unlock size={14} aria-hidden="true" /> Unlock the Regime
            </button>
          )}
        </div>
      </div>
      {unlocking && (
        <div className="card p-3 flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Unlock the regime?">
          <span>The choice was locked on {dateText(d.dates?.lock)}. Let {e.name} change it once?</span>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 text-sm" onClick={() => unlock.mutate()} disabled={unlock.isPending} data-testid="taxdecl-unlock-yes">
            {unlock.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Unlock size={14} aria-hidden="true" />} Yes, Unlock
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setUnlocking(false)}>Cancel</button>
        </div>
      )}
      {d.computation && (
        <section className="card p-4 space-y-3" aria-labelledby="taxdecl-figures">
          <h2 id="taxdecl-figures" className="section-title mb-0">The Year Under Both Regimes</h2>
          <RegimeCards comp={d.computation} value={d.regime} readOnly />
          <Breakdown comp={d.computation} regime={d.regime} />
        </section>
      )}
      <section className="card p-4" aria-labelledby="taxdecl-choices-title">
        <h2 id="taxdecl-choices-title" className="section-title">What They Declared</h2>
        <ChoicesSummary d={d} />
      </section>
      <section className="card p-4" aria-labelledby="taxdecl-proofs-title" data-testid="taxdecl-proofs">
        <h2 id="taxdecl-proofs-title" className="section-title mb-0">Proofs</h2>
        <p className="text-xs text-slate-500 mt-0.5">Proof window {dateText(d.dates?.proof_start)} – {dateText(d.dates?.proof_end)}. After it only the amounts you accept count.</p>
        {byItem.length === 0 ? <EmptyState compact icon={Eye} title="No Proofs Yet" text="Proofs they add in the proof window show here for you to check." testid="taxdecl-no-proofs" /> : (
          <div className="space-y-3 mt-2">
            {byItem.map(([k, list]) => (
              <div key={k}>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">{itemLabel(d.labels, k)}</h3>
                <ul className="divide-y divide-slate-100">{list.map((p) => <ProofReview key={p.id} p={p} declId={id} onView={setView} />)}</ul>
              </div>
            ))}
          </div>
        )}
      </section>
      {view && <ReceiptViewer view={view} onClose={() => setView(null)} />}
    </div>
  )
}
