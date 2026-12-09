import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart3, Check, Loader2, Plus, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { focusFirstError } from '../services/validate'
import { FieldError, errProps, todayIso } from './journeyCommon'
import { CATEGORY_KEYS, categoryLabel, splitErrors, FormError, fmtMoney } from './expenseCommon'

/* Phase 14 A, HR / Finance:
 *   <ExpenseReports />   approved and paid expenses in a date range, by category / department / person
 *   <ExpensePolicy />    per company: each category on/off, limits a day and a claim (warn or block),
 *                        receipts above an amount, how old a bill can be, weekend flag, rates per km,
 *                        different limits for a designation or grade */

/* ─────────────────────────────────────────────────────────────── reports */

const firstOfMonth = () => `${todayIso().slice(0, 8)}01`

export function ExpenseReports() {
  const [start, setStart] = useState(firstOfMonth)
  const [end, setEnd] = useState(todayIso)
  const [by, setBy] = useState('category')
  const span = start && end ? (Date.parse(end) - Date.parse(start)) / 86_400_000 : 0
  const bad = !start || !end ? 'Pick both dates.' : end < start ? "The end can't be before the start." : span > 400 ? 'At most about a year at a time.' : ''
  const q = useQuery({
    queryKey: ['expense-report', { start, end, by }],
    queryFn: () => api.get('/api/expenses/report', { params: { start, end, by } }).then((r) => r.data),
    enabled: !bad,
    placeholderData: (prev) => prev,
  })
  const rows = q.data?.rows || []
  const totals = q.data?.totals || {}
  const head = { category: 'Category', department: 'Department', person: 'Person' }[by]
  return (
    <section className="space-y-3" aria-labelledby="rp-title">
      <h2 id="rp-title" className="section-title mb-0">Approved Expenses</h2>
      <p className="text-xs text-slate-500">Approved and paid claims, by the date of each expense. Cut lines count at the approved amount.</p>
      <div className="grid grid-cols-2 sm:grid-cols-[auto_auto_auto] gap-2 sm:items-end">
        <div>
          <label htmlFor="rp-start" className="label">From</label>
          <input id="rp-start" type="date" className="input min-h-11 sm:min-h-0" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div>
          <label htmlFor="rp-end" className="label">To</label>
          <input id="rp-end" type="date" className="input min-h-11 sm:min-h-0" value={end} onChange={(e) => setEnd(e.target.value)} {...errProps('rp-end', bad)} />
        </div>
        <div className="col-span-2 sm:col-span-1">
          <label htmlFor="rp-by" className="label">Group by</label>
          <select id="rp-by" className="input min-h-11 sm:min-h-0" value={by} onChange={(e) => setBy(e.target.value)}>
            <option value="category">Category</option>
            <option value="department">Department</option>
            <option value="person">Person</option>
          </select>
        </div>
      </div>
      <FieldError id="rp-end-error" text={bad} />
      {bad ? null : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the report" testId="exp-report-load-error" />
      ) : !rows.length ? (
        <div className="card"><EmptyState icon={BarChart3} title="No Approved Expenses" text="Nothing approved or paid in these dates. Try a wider range." testid="exp-report-empty" compact /></div>
      ) : (
        <div className={`card overflow-x-auto ${q.isFetching ? 'opacity-70' : ''}`}>
          <table className="w-full min-w-full text-sm" data-testid="exp-report-table">
            <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-500">
              <tr>
                <th scope="col" className="px-3 py-2 text-start font-semibold">{head}</th>
                <th scope="col" className="px-3 py-2 text-end font-semibold">Claims</th>
                <th scope="col" className="px-3 py-2 text-end font-semibold">Expenses</th>
                <th scope="col" className="px-3 py-2 text-end font-semibold">Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={`${r.currency}-${r.key}`} data-testid={`exp-report-row-${r.key}`}>
                  <td className="px-3 py-2 text-slate-900 [overflow-wrap:anywhere]">{r.label}</td>
                  <td className="px-3 py-2 text-end tabular-nums">{r.claims}</td>
                  <td className="px-3 py-2 text-end tabular-nums">{r.lines}</td>
                  <td className="px-3 py-2 text-end tabular-nums font-medium whitespace-nowrap" dir="ltr">{fmtMoney(r.total, r.currency)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot className="border-t-2 border-slate-200">
              {Object.entries(totals).map(([cur, n]) => (
                <tr key={cur}>
                  <th scope="row" colSpan={3} className="px-3 py-2 text-start font-semibold text-slate-900">Total{Object.keys(totals).length > 1 ? ` (${cur})` : ''}</th>
                  <td className="px-3 py-2 text-end tabular-nums font-bold whitespace-nowrap" dir="ltr" data-testid={`exp-report-total-${cur}`}>{fmtMoney(n, cur)}</td>
                </tr>
              ))}
            </tfoot>
          </table>
        </div>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── policy */

// The server's ranges (services/expenses.py save_policy)
const MAX_AMOUNT = 10_000_000
const MAX_KM_RATE = 1000
const str = (v) => (v === null || v === undefined ? '' : String(v))
const numOrNull = (v) => (String(v).trim() === '' ? null : Number(v))

function toForm(p) {
  return {
    categories: Object.fromEntries(CATEGORY_KEYS.map((k) => {
      const c = p.categories?.[k] || {}
      return [k, { enabled: c.enabled !== false, day: str(c.limit_per_day), claim: str(c.limit_per_claim), mode: c.mode || 'warn' }]
    })),
    receipt_above: str(p.receipt_above), receipt_mode: p.receipt_mode || 'warn',
    max_age_days: str(p.max_age_days), age_mode: p.age_mode || 'warn', flag_weekends: p.flag_weekends !== false, pay_now_default: !!p.pay_now_default,
    km_car: str(p.km_rates?.car), km_two: str(p.km_rates?.two_wheeler),
    max_line: str(p.max_line), unusual_above: str(p.unusual_above), max_km_day: str(p.max_km_day),
    overrides: (p.overrides || []).map((o) => ({ match: o.match || 'designation', value: o.value || '', category: o.category || 'food', day: str(o.limit_per_day), claim: str(o.limit_per_claim) })),
  }
}

// a server field -> the input that shows it
function inputFor(field) {
  let m = /^categories\.(\w+)\.limit_per_(day|claim)$/.exec(field)
  if (m) return `pol-${m[1]}-${m[2]}`
  m = /^categories\.(\w+)\.mode$/.exec(field)
  if (m) return `pol-${m[1]}-mode`
  m = /^overrides\.(\d+)\.(match|value|category|limit_per_day|limit_per_claim)$/.exec(field)
  if (m) return `pol-ov-${m[1]}-${{ limit_per_day: 'day', limit_per_claim: 'claim' }[m[2]] || m[2]}`
  return {
    receipt_above: 'pol-receipt-above', receipt_mode: 'pol-receipt-mode', max_age_days: 'pol-max-age', age_mode: 'pol-age-mode',
    'km_rates.car': 'pol-km-car', 'km_rates.two_wheeler': 'pol-km-two_wheeler',
    max_line: 'pol-max-line', unusual_above: 'pol-unusual-above', max_km_day: 'pol-max-km-day',
  }[field] || null
}

function NumField({ id, label, value, onChange, error, disabled, placeholder, suffix, req, max = MAX_AMOUNT, integer }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className={`label${req ? ' label-req' : ''}`}>{label}</label>
      <div className="flex items-center gap-1.5">
        <input id={id} type="number" inputMode={integer ? 'numeric' : 'decimal'} min={0} max={max} step={integer ? 1 : 'any'} dir="ltr" className="input min-h-11 sm:min-h-0 min-w-0" value={value}
          placeholder={placeholder} disabled={disabled} onChange={(e) => onChange(e.target.value)} {...errProps(id, error)} />
        {suffix && <span className="text-xs text-slate-500 shrink-0">{suffix}</span>}
      </div>
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

function ModeSelect({ id, label, value, onChange, disabled, error }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="label">{label}</label>
      <select id={id} className="input min-h-11 sm:min-h-0" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} {...errProps(id, error)}>
        <option value="warn">Warn (flag it)</option>
        <option value="block">Block (can't send)</option>
      </select>
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

export function ExpensePolicy({ meta }) {
  const qc = useQueryClient()
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const [entityId, setEntityId] = useState('')
  const q = useQuery({
    queryKey: ['expense-policy', entityId || 'default'],
    queryFn: () => api.get('/api/expenses/policy', { params: { entity_id: entityId || undefined } }).then((r) => r.data),
  })
  const [f, setF] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => { if (q.data) { setF(toForm(q.data)); setErrors({}); setError('') } }, [q.data])
  const cur = q.data?.currency || q.data?.entity?.currency || 'INR'
  const save = useMutation({
    mutationFn: (body) => api.put('/api/expenses/policy', body, { params: { entity_id: q.data?.entity?.id || entityId || undefined } }).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['expense-policy', entityId || 'default'], data)
      qc.invalidateQueries({ queryKey: ['expense-my-policy'] })
      qc.invalidateQueries({ queryKey: ['expense-claim'] })
      toast.success('Expense policy saved')
    },
    onError: (e) => {
      const fe = {}
      const r = splitErrors(e, (k) => !!inputFor(k), 'Could not save the policy')
      for (const [k, v] of Object.entries(r.fields)) { const id = inputFor(k); if (id) fe[id] = v }
      setErrors(fe)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const setCat = (k, key) => (v) => { setF((o) => ({ ...o, categories: { ...o.categories, [k]: { ...o.categories[k], [key]: v } } })); setErrors((er) => ({ ...er, [`pol-${k}-${key}`]: undefined })) }
  const setTop = (key, id) => (v) => { setF((o) => ({ ...o, [key]: v })); if (id) setErrors((er) => ({ ...er, [id]: undefined })) }
  const setOv = (i, key) => (v) => { setF((o) => ({ ...o, overrides: o.overrides.map((x, j) => (j === i ? { ...x, [key]: v } : x)) })); setErrors((er) => ({ ...er, [`pol-ov-${i}-${key}`]: undefined })) }

  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    const pos = (v) => String(v).trim() === '' || (Number.isFinite(Number(v)) && Number(v) > 0 && Number(v) <= MAX_AMOUNT)
    const rate = (v) => String(v).trim() !== '' && Number(v) >= 0 && Number(v) <= MAX_KM_RATE
    for (const k of CATEGORY_KEYS) {
      const c = f.categories[k]
      if (!pos(c.day)) errs[`pol-${k}-day`] = 'More than 0 (at most 10,000,000), or empty for no limit'
      if (!pos(c.claim)) errs[`pol-${k}-claim`] = 'More than 0 (at most 10,000,000), or empty for no limit'
    }
    const ra = Number(f.receipt_above)
    if (String(f.receipt_above).trim() === '' || !(ra >= 0) || ra > MAX_AMOUNT) errs['pol-receipt-above'] = 'An amount (0 = a receipt for everything)'
    const age = Number(f.max_age_days)
    if (!Number.isInteger(age) || age < 1 || age > 366) errs['pol-max-age'] = '1 to 366 days'
    if (!rate(f.km_car)) errs['pol-km-car'] = `A rate from 0 to ${MAX_KM_RATE}`
    if (!rate(f.km_two)) errs['pol-km-two_wheeler'] = `A rate from 0 to ${MAX_KM_RATE}`
    const amt = (v) => String(v).trim() !== '' && Number(v) > 0 && Number(v) <= MAX_AMOUNT
    if (!amt(f.max_line)) errs['pol-max-line'] = 'More than 0 (at most 10,000,000)'
    if (!amt(f.unusual_above)) errs['pol-unusual-above'] = 'More than 0 (at most 10,000,000)'
    else if (!errs['pol-max-line'] && Number(f.unusual_above) >= Number(f.max_line)) errs['pol-unusual-above'] = "Less than the Largest Line Allowed (a larger line can't be sent)"
    const km = Number(f.max_km_day)
    if (!Number.isInteger(km) || km < 1 || km > 5000) errs['pol-max-km-day'] = '1 to 5,000 km'
    f.overrides.forEach((o, i) => {
      if (!o.value.trim()) errs[`pol-ov-${i}-value`] = 'Which designation or grade'
      if (!pos(o.day)) errs[`pol-ov-${i}-day`] = 'More than 0, or empty'
      if (!pos(o.claim)) errs[`pol-ov-${i}-claim`] = 'More than 0, or empty'
    })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({
      categories: Object.fromEntries(CATEGORY_KEYS.map((k) => {
        const c = f.categories[k]
        return [k, { enabled: c.enabled, limit_per_day: numOrNull(c.day), limit_per_claim: numOrNull(c.claim), mode: c.mode }]
      })),
      receipt_above: Number(f.receipt_above), receipt_mode: f.receipt_mode, max_age_days: age, age_mode: f.age_mode,
      flag_weekends: f.flag_weekends, pay_now_default: f.pay_now_default, km_rates: { car: Number(f.km_car), two_wheeler: Number(f.km_two) },
      max_line: Number(f.max_line), unusual_above: Number(f.unusual_above), max_km_day: km,
      overrides: f.overrides.map((o) => ({ match: o.match, value: o.value.trim(), category: o.category, limit_per_day: numOrNull(o.day), limit_per_claim: numOrNull(o.claim) })),
    })
  }
  const list = entities.data || []
  const busy = save.isPending
  return (
    <section className="space-y-4" data-testid="exp-policy" aria-labelledby="pol-title">
      <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-end sm:justify-between gap-2">
        <div className="min-w-0">
          <h2 id="pol-title" className="section-title mb-0 [overflow-wrap:anywhere]">Expense Policy{q.data?.entity?.name ? `: ${q.data.entity.name}` : ''}</h2>
          <p className="text-xs text-slate-500 mt-0.5">Amounts in {cur}. "Warn" flags a line for the approvers; "Block" stops the claim being sent.</p>
        </div>
        {list.length > 1 && (
          <div className="sm:w-64">
            <label htmlFor="pol-entity" className="label">Company</label>
            <select id="pol-entity" className="input min-h-11 sm:min-h-0" value={entityId || String(q.data?.entity?.id || '')} onChange={(e) => setEntityId(e.target.value)}>
              {list.map((en) => <option key={en.id} value={String(en.id)}>{en.name}{en.currency ? ` (${en.currency})` : ''}</option>)}
            </select>
          </div>
        )}
      </div>
      {q.isLoading || (!f && !q.isError) ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the expense policy" testId="exp-policy-load-error" />
      ) : (
        <form className="space-y-4" onSubmit={submit} noValidate>
          <fieldset className="card p-4 space-y-3">
            <legend className="sr-only">Categories</legend>
            <h3 className="text-sm font-semibold text-slate-900">Categories and Limits</h3>
            <p className="text-xs text-slate-500">Leave a limit empty for no limit. A day's limit adds up the person's other claims for that day too.</p>
            <ul className="divide-y divide-slate-100">
              {CATEGORY_KEYS.map((k) => {
                const c = f.categories[k]
                const label = categoryLabel(meta, k)
                return (
                  <li key={k} className="py-3 grid grid-cols-2 lg:grid-cols-[minmax(10rem,1fr)_9rem_9rem_11rem] gap-x-3 gap-y-2 lg:items-end" data-testid={`pol-row-${k}`}>
                    <label htmlFor={`pol-${k}-enabled`} className="col-span-2 lg:col-span-1 flex items-center gap-2.5 text-sm font-medium text-slate-900 cursor-pointer min-h-11 sm:min-h-0 lg:pb-2">
                      <input id={`pol-${k}-enabled`} type="checkbox" className="h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={c.enabled}
                        disabled={busy} onChange={(e) => setCat(k, 'enabled')(e.target.checked)} />
                      <span className="min-w-0">{label}{!c.enabled && <span className="ms-1 text-xs font-normal text-slate-500">(not claimable)</span>}
                        {k === 'mileage' && <span className="block text-xs font-normal text-slate-500">Paid at the rate per km below</span>}</span>
                    </label>
                    <NumField id={`pol-${k}-day`} label="Limit a day" value={c.day} onChange={setCat(k, 'day')} error={errors[`pol-${k}-day`]} disabled={busy || !c.enabled} placeholder="No limit" />
                    <NumField id={`pol-${k}-claim`} label="Limit a claim" value={c.claim} onChange={setCat(k, 'claim')} error={errors[`pol-${k}-claim`]} disabled={busy || !c.enabled} placeholder="No limit" />
                    <div className="col-span-2 lg:col-span-1">
                      <ModeSelect id={`pol-${k}-mode`} label="Over the limit" value={c.mode} onChange={setCat(k, 'mode')} disabled={busy || !c.enabled} error={errors[`pol-${k}-mode`]} />
                    </div>
                  </li>
                )
              })}
            </ul>
          </fieldset>

          <fieldset className="card p-4 space-y-3">
            <legend className="sr-only">Receipts, dates and rates</legend>
            <h3 className="text-sm font-semibold text-slate-900">Receipts, Dates and Rates</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <NumField id="pol-receipt-above" label={`Receipt needed above (${cur})`} req value={f.receipt_above} onChange={setTop('receipt_above', 'pol-receipt-above')} error={errors['pol-receipt-above']} disabled={busy} />
              <ModeSelect id="pol-receipt-mode" label="No receipt" value={f.receipt_mode} onChange={setTop('receipt_mode')} disabled={busy} error={errors['pol-receipt-mode']} />
              <NumField id="pol-max-age" label="Bills accepted for (days)" req integer max={366} value={f.max_age_days} onChange={setTop('max_age_days', 'pol-max-age')} error={errors['pol-max-age']} disabled={busy} />
              <ModeSelect id="pol-age-mode" label="An older bill" value={f.age_mode} onChange={setTop('age_mode')} disabled={busy} error={errors['pol-age-mode']} />
              <NumField id="pol-km-car" label={`Car, per km (${cur})`} req max={MAX_KM_RATE} value={f.km_car} onChange={setTop('km_car', 'pol-km-car')} error={errors['pol-km-car']} disabled={busy} />
              <NumField id="pol-km-two_wheeler" label={`Two-wheeler, per km (${cur})`} req max={MAX_KM_RATE} value={f.km_two} onChange={setTop('km_two', 'pol-km-two_wheeler')} error={errors['pol-km-two_wheeler']} disabled={busy} />
              <NumField id="pol-max-line" label={`Largest Line Allowed (${cur})`} req value={f.max_line} onChange={setTop('max_line', 'pol-max-line')} error={errors['pol-max-line']} disabled={busy} />
              <NumField id="pol-unusual-above" label={`Unusual Amount Above (${cur})`} req value={f.unusual_above} onChange={setTop('unusual_above', 'pol-unusual-above')} error={errors['pol-unusual-above']} disabled={busy} />
              <NumField id="pol-max-km-day" label="Most Km in a Day" req integer max={5000} value={f.max_km_day} onChange={setTop('max_km_day', 'pol-max-km-day')} error={errors['pol-max-km-day']} disabled={busy} />
            </div>
            <label htmlFor="pol-weekends" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
              <input id="pol-weekends" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={f.flag_weekends}
                disabled={busy} onChange={(e) => setTop('flag_weekends')(e.target.checked)} />
              <span>Flag expenses on a weekly off or a holiday (a warning, never a block)</span>
            </label>
            <label htmlFor="pol-pay-now" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
              <input id="pol-pay-now" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={f.pay_now_default}
                disabled={busy} onChange={(e) => setTop('pay_now_default')(e.target.checked)} data-testid="pol-pay-now" aria-describedby="pol-pay-now-hint" />
              <span>Pay approved claims at once (not with the salary)
                <span id="pol-pay-now-hint" className="block text-xs text-slate-500">Paid in a payment batch (bank file or RazorpayX), approved by a second person. HR / Finance can change it per claim.</span></span>
            </label>
          </fieldset>

          <fieldset className="card p-4 space-y-3">
            <legend className="sr-only">Different limits</legend>
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Different Limits for a Designation or Grade</h3>
              <p className="text-xs text-slate-500">E.g. managers may spend more on lodging. These replace the category's limits for those people (empty = no limit).</p>
            </div>
            {f.overrides.length === 0 && <p className="text-sm text-slate-400" data-testid="pol-ov-empty">None. Everyone has the limits above.</p>}
            <ul className="space-y-3">
              {f.overrides.map((o, i) => (
                <li key={i} className="rounded-lg border border-slate-200 p-3 grid grid-cols-2 lg:grid-cols-[9rem_minmax(8rem,1fr)_11rem_8rem_8rem_auto] gap-x-3 gap-y-2 lg:items-end" data-testid={`pol-ov-${i}`}>
                  <div>
                    <label htmlFor={`pol-ov-${i}-match`} className="label">Match on</label>
                    <select id={`pol-ov-${i}-match`} className="input min-h-11 sm:min-h-0" value={o.match} disabled={busy} onChange={(e) => setOv(i, 'match')(e.target.value)}>
                      <option value="designation">Designation</option>
                      <option value="grade">Grade</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor={`pol-ov-${i}-value`} className="label label-req">{o.match === 'grade' ? 'Grade' : 'Designation'}</label>
                    <input id={`pol-ov-${i}-value`} className="input min-h-11 sm:min-h-0" maxLength={100} value={o.value} disabled={busy}
                      placeholder={o.match === 'grade' ? 'e.g. M2' : 'e.g. Manager'} onChange={(e) => setOv(i, 'value')(e.target.value)} {...errProps(`pol-ov-${i}-value`, errors[`pol-ov-${i}-value`])} />
                    <FieldError id={`pol-ov-${i}-value-error`} text={errors[`pol-ov-${i}-value`]} />
                  </div>
                  <div className="col-span-2 lg:col-span-1">
                    <label htmlFor={`pol-ov-${i}-category`} className="label">Category</label>
                    <select id={`pol-ov-${i}-category`} className="input min-h-11 sm:min-h-0" value={o.category} disabled={busy} onChange={(e) => setOv(i, 'category')(e.target.value)}>
                      {CATEGORY_KEYS.filter((k) => k !== 'mileage').map((k) => <option key={k} value={k}>{categoryLabel(meta, k)}</option>)}
                    </select>
                  </div>
                  <NumField id={`pol-ov-${i}-day`} label="Limit a day" value={o.day} onChange={setOv(i, 'day')} error={errors[`pol-ov-${i}-day`]} disabled={busy} placeholder="No limit" />
                  <NumField id={`pol-ov-${i}-claim`} label="Limit a claim" value={o.claim} onChange={setOv(i, 'claim')} error={errors[`pol-ov-${i}-claim`]} disabled={busy} placeholder="No limit" />
                  <button type="button" className="btn-secondary col-span-2 lg:col-span-1 min-h-11 sm:min-h-0 justify-center text-red-700" disabled={busy}
                    data-testid={`pol-ov-remove-${i}`} aria-label={`Remove the limit for ${o.value || 'this row'}`}
                    onClick={() => { setF((x) => ({ ...x, overrides: x.overrides.filter((_, j) => j !== i) })); setErrors({}) }}>
                    <Trash2 size={15} aria-hidden="true" /> Remove
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={busy} data-testid="pol-ov-add"
              onClick={() => setF((x) => ({ ...x, overrides: [...x.overrides, { match: 'designation', value: '', category: 'lodging', day: '', claim: '' }] }))}>
              <Plus size={15} aria-hidden="true" /> Add a Different Limit
            </button>
          </fieldset>

          <FormError text={error} testid="exp-policy-error" />
          <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => { setF(toForm(q.data)); setErrors({}); setError('') }}>
              Undo Changes
            </button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="exp-policy-save">
              {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save the Policy'}
            </button>
          </div>
          <p className="text-xs text-slate-400">Claims already sent keep the flags they had when they were sent.</p>
        </form>
      )}
    </section>
  )
}
