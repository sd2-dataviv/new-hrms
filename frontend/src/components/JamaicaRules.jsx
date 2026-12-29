import { Plus, X } from 'lucide-react'
import { invalidProps } from '../services/validate'

// §79: the keys a Jamaican entity's rules edit (models/org.py JAMAICA_RULES). All data; confirm with the client's adviser.
const PERCENTS = ['nis_employee_percent', 'nis_employer_percent', 'nht_employee_percent', 'nht_employer_percent',
  'edtax_employee_percent', 'edtax_employer_percent', 'heart_employer_percent', 'paye_rate', 'paye_higher_rate',
  'pension_employee_percent', 'pension_employer_percent', 'pension_tax_cap_percent']
const AMOUNTS = ['nis_yearly_ceiling', 'heart_min_monthly_payroll', 'paye_higher_from_yearly']
const COUNTS = ['minimum_wage_weekly_hours', 'annual_leave_days', 'annual_leave_days_after_10y', 'sick_leave_days',
  'leave_per_days_worked', 'encashment_divisor', 'redundancy_min_weeks', 'data_breach_hours']
const RANGES = { leave_per_days_worked: [1, 60], encashment_divisor: [1, 31], minimum_wage_weekly_hours: [1, 168], data_breach_hours: [1, 720] }
const DATED = { paye_threshold_schedule: 'yearly', minimum_wage_schedule: 'weekly' }
const TIERS = { notice_tiers: 'under_years', redundancy_tiers: 'years' }
export const JAMAICA_KEYS = [...PERCENTS, ...AMOUNTS, ...COUNTS, ...Object.keys(DATED), ...Object.keys(TIERS),
  'pension_name', 'pension_from', 'holiday_sunday_to_monday']

// The entity's registration keys for Jamaica (routers/org.py EntityFields)
export const JM_REGISTRATION = [
  ['trn', 'TRN (Taxpayer Registration Number)', '123-456-789', 11], ['nis_employer', 'NIS Employer Number', '', 20],
  ['nht_employer', 'NHT Employer Number', '', 20], ['heart_number', 'HEART/NSTA Trust Number', '', 20],
  ['companies_office', 'Companies Office Number', '', 30],
]
const REG_PREFIX = { trn: /^TRN\b/i, nis_employer: /^NIS\b/i, nht_employer: /^NHT\b/i, heart_number: /^HEART\b/i, companies_office: /^Companies Office\b/i }
const regKey = (k) => String(k).trim().toLowerCase().replace(/[\s/-]+/g, '_')

/** A registration dict split into the Jamaican keys and the rest (shown as free lines). */
export function splitJamaicaRegistration(reg = {}) {
  const jm = {}
  const rest = {}
  for (const [k, v] of Object.entries(reg || {})) {
    const key = regKey(k)
    if (JM_REGISTRATION.some(([x]) => x === key)) jm[key] = String(v ?? '')
    else rest[k] = v
  }
  return { jm, rest }
}

const blank = (v) => v === '' || v === null || v === undefined

/** The body's rules for a Jamaican entity, typed. */
export function jamaicaRulesBody(rules) {
  const out = {}
  for (const k of [...PERCENTS, ...AMOUNTS, ...COUNTS]) if (!blank(rules[k])) out[k] = Number(rules[k])
  out.pension_name = String(rules.pension_name || '').trim()
  out.pension_from = rules.pension_from || 'joining'
  out.holiday_sunday_to_monday = !!rules.holiday_sunday_to_monday
  for (const [k, f] of Object.entries(DATED)) {
    out[k] = (rules[k] || []).filter((r) => r.from || !blank(r[f])).map((r) => ({ from: r.from, [f]: Number(r[f]) }))
  }
  for (const [k, f] of Object.entries(TIERS)) {
    const t = rules[k] || []
    out[k] = t.map((r, i) => ({ [f]: i === t.length - 1 ? null : Number(r[f]), weeks: Number(r.weeks) }))
  }
  return out
}

/** The server's checks (routers/org.py, services/jamaica_payroll.py check_rule): { rule_<key>: message }. */
export function jamaicaRuleErrors(rules) {
  const errs = {}
  const bad = (k, m) => { errs[`rule_${k}`] = m }
  for (const k of [...PERCENTS, ...AMOUNTS, ...COUNTS]) {
    const n = Number(rules[k])
    const [lo, hi] = RANGES[k] || [0, PERCENTS.includes(k) ? 100 : undefined]
    if (blank(rules[k]) || !Number.isFinite(n)) bad(k, 'Enter a number')
    else if (n < lo) bad(k, `${lo} or more`)
    else if (hi !== undefined && n > hi) bad(k, `${hi} or less`)
  }
  if (String(rules.pension_name || '').trim().length > 80) bad('pension_name', 'Keep it to 80 characters')
  for (const [k, f] of Object.entries(DATED)) {
    const rows = (rules[k] || []).filter((r) => r.from || !blank(r[f]))
    if (rows.some((r) => !r.from || !(Number(r[f]) > 0))) bad(k, 'Each row needs a date and an amount above 0')
    else if (new Set(rows.map((r) => r.from)).size !== rows.length) bad(k, 'One row per date')
  }
  for (const [k, f] of Object.entries(TIERS)) {
    const t = rules[k] || []
    const lims = t.slice(0, -1).map((r) => Number(r[f]))
    if (t.some((r) => blank(r.weeks) || !(Number(r.weeks) >= 0 && Number(r.weeks) <= 52))) bad(k, 'Weeks: 0 to 52 on every row')
    else if (t.slice(0, -1).some((r) => blank(r[f]) || !(Number(r[f]) > 0))) bad(k, 'Years: more than 0 on every row but the last')
    else if (lims.some((n, i) => i > 0 && n <= lims[i - 1])) bad(k, 'Years in rising order')
  }
  return errs
}

/** A server message about one Jamaican rule or registration, as { field, text } for the form, or null. */
export function jamaicaServerError(field, msg) {
  const text = String(msg || '')
  if (field === 'registration') {
    const hit = JM_REGISTRATION.find(([k]) => REG_PREFIX[k].test(text) || text.startsWith(`${k}:`))
    return hit ? { field: `reg_${hit[0]}`, text } : null
  }
  const m = /^([a-z0-9_]+)(?::\s*|\s+)(.+)$/i.exec(text)
  if (field !== 'rules' || !m || !JAMAICA_KEYS.includes(m[1])) return null
  return { field: `rule_${m[1]}`, text: m[2].charAt(0).toUpperCase() + m[2].slice(1) }
}

const Err = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
const dayText = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

function Num({ k, label, unit, rules, set, errors, step = 'any', max }) {
  const id = `jm-${k}`
  const err = errors[`rule_${k}`]
  const inside = unit && unit.length <= 2                 // a currency goes in the label: big amounts need the room
  return (
    <div className="min-w-0">
      <label className="label text-xs" htmlFor={id}>{label}{unit && (inside ? <span className="sr-only"> ({unit})</span> : ` (${unit})`)}</label>
      <div className="relative">
        <input id={id} type="number" min="0" max={max} step={step} inputMode="decimal" className={`input py-1 tabular-nums ${inside ? 'pe-10' : ''}`}
          value={rules[k] ?? ''} onChange={(e) => set(k, e.target.value)} data-testid={`jm-rule-${k}`} {...invalidProps(id, err)} />
        {inside && <span className="pointer-events-none absolute inset-y-0 end-0 flex items-center pe-3 text-xs text-slate-500" aria-hidden="true">{unit}</span>}
      </div>
      <Err id={id} text={err} />
    </div>
  )
}

function Group({ id, title, children, cols = 'grid-cols-2 sm:grid-cols-3' }) {
  return (
    <div role="group" aria-labelledby={id} className={`grid ${cols} gap-2`}>
      <p id={id} className="col-span-full text-xs font-medium text-slate-700">{title}</p>
      {children}
    </div>
  )
}

function Section({ title, testid, children }) {
  return (
    <fieldset className="space-y-3 border-t border-slate-100 pt-3 first-of-type:border-0 first-of-type:pt-0" data-testid={testid}>
      <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</legend>
      {children}
    </fieldset>
  )
}

/* A list of dated values (the PAYE threshold, the minimum wage): the row with the latest date on or before a day is in force. */
function DatedList({ k, field, label, valueLabel, unit, rules, set, errors, hint }) {
  const rows = rules[k] || []
  const err = errors[`rule_${k}`]
  const id = `jm-${k}`
  const today = new Date().toLocaleDateString('en-CA')
  const now = rows.filter((r) => r.from && r.from <= today && Number(r[field]) > 0).sort((a, b) => (a.from < b.from ? 1 : -1))[0]
  const setRow = (i, f, v) => set(k, rows.map((r, j) => (j === i ? { ...r, [f]: v } : r)))
  const aria = err ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {}
  return (
    <div role="group" aria-labelledby={`${id}-label`} className="space-y-1.5" data-testid={id}>
      <p id={`${id}-label`} className="text-xs font-medium text-slate-700">{label}</p>
      {rows.length > 0 && (
        <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_2.75rem] gap-2 text-xs text-slate-500" aria-hidden="true">
          <span>From</span><span>{valueLabel} ({unit})</span><span />
        </div>
      )}
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_2.75rem] gap-2 items-center" data-testid={`${id}-row-${i}`}>
          <input type="date" className="input py-1" aria-label={`${label}, row ${i + 1}: from`} value={r.from || ''}
            onChange={(e) => setRow(i, 'from', e.target.value)} {...aria} />
          <input type="number" min="0" step="any" inputMode="decimal" className="input py-1 tabular-nums" aria-label={`${label}, row ${i + 1}: ${valueLabel} (${unit})`}
            value={r[field] ?? ''} onChange={(e) => setRow(i, field, e.target.value)} {...aria} />
          <button type="button" className="btn-icon text-slate-400 hover:text-red-600 hover:bg-red-50" aria-label={`Remove ${label}, row ${i + 1}`}
            title="Remove" onClick={() => set(k, rows.filter((_, j) => j !== i))}><X size={14} aria-hidden="true" /></button>
        </div>
      ))}
      {now && <p className="text-xs text-slate-500" data-testid={`${id}-now`}>In force today: {Number(now[field]).toLocaleString('en')} {unit} (from {dayText(now.from)}){hint ? ` · ${hint(now)}` : ''}</p>}
      <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => set(k, [...rows, { from: '', [field]: '' }])} data-testid={`${id}-add`}>
        <Plus size={13} aria-hidden="true" /> Add a Date
      </button>
      <Err id={id} text={err} />
    </div>
  )
}

/* Tiers by years of service; the last row has no limit (every later year). */
function TierList({ k, field, label, limitLabel, lastLabel, weeksLabel, rules, set, errors }) {
  const rows = rules[k] || []
  const err = errors[`rule_${k}`]
  const id = `jm-${k}`
  const aria = err ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {}
  const setRow = (i, f, v) => set(k, rows.map((r, j) => (j === i ? { ...r, [f]: v } : r)))
  return (
    <div role="group" aria-labelledby={`${id}-label`} className="space-y-1.5" data-testid={id}>
      <p id={`${id}-label`} className="text-xs font-medium text-slate-700">{label}</p>
      {rows.map((r, i) => {
        const last = i === rows.length - 1
        return (
          <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_2.75rem] gap-2 items-end">
            <div className="min-w-0"><label className="label text-xs" htmlFor={`${id}-${i}-limit`}>{last ? lastLabel : limitLabel}</label>
              <input id={`${id}-${i}-limit`} type="number" min="0" step="1" inputMode="numeric" className="input py-1 tabular-nums" disabled={last}
                placeholder={last ? 'Every later year' : ''} value={last ? '' : (r[field] ?? '')} onChange={(e) => setRow(i, field, e.target.value)} {...(last ? {} : aria)} /></div>
            <div className="min-w-0"><label className="label text-xs" htmlFor={`${id}-${i}-weeks`}>{weeksLabel}</label>
              <input id={`${id}-${i}-weeks`} type="number" min="0" max="52" step="any" inputMode="decimal" className="input py-1 tabular-nums"
                value={r.weeks ?? ''} onChange={(e) => setRow(i, 'weeks', e.target.value)} {...aria} /></div>
            <button type="button" className="btn-icon text-slate-400 hover:text-red-600 hover:bg-red-50 disabled:opacity-40" disabled={rows.length < 2}
              aria-label={`Remove ${label}, row ${i + 1}`} title="Remove" onClick={() => set(k, rows.filter((_, j) => j !== i))}><X size={14} aria-hidden="true" /></button>
          </div>
        )
      })}
      <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" data-testid={`${id}-add`}
        onClick={() => set(k, [...rows.slice(0, -1), { [field]: '', weeks: '' }, ...(rows.length ? rows.slice(-1) : [{ [field]: null, weeks: '' }])])}>
        <Plus size={13} aria-hidden="true" /> Add a Row
      </button>
      <Err id={id} text={err} />
    </div>
  )
}

/* The company's Jamaican registrations, each under its own key. */
export function JamaicaRegistrations({ values, set, errors }) {
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3 grid gap-2 sm:grid-cols-2" data-testid="jm-registrations">
      <legend className="px-1 text-xs font-semibold text-slate-600">Registrations (Jamaica)</legend>
      {JM_REGISTRATION.map(([k, label, ph, max]) => {
        const id = `jm-reg-${k}`
        return (
          <div key={k} className="min-w-0"><label className="label text-xs" htmlFor={id}>{label}</label>
            <input id={id} className="input py-1 font-mono" dir="ltr" maxLength={max} placeholder={ph} inputMode={k === 'trn' ? 'numeric' : undefined}
              autoComplete="off" value={values[k] || ''} onChange={(e) => set(k, e.target.value)} data-testid={id} {...invalidProps(id, errors[`reg_${k}`])} />
            <Err id={id} text={errors[`reg_${k}`]} /></div>
        )
      })}
    </fieldset>
  )
}

/* Statutory deductions, PAYE, the pension plan, minimum wage, leave, notice and redundancy, holidays and data protection. */
export default function JamaicaRules({ rules, set, errors = {}, currency = 'JMD' }) {
  const p = { rules, set, errors }
  const cur = currency || 'JMD'
  const hours = Number(rules.minimum_wage_weekly_hours) || 40
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3 space-y-4" data-testid="jm-rules">
      <legend className="px-1 text-xs font-semibold text-slate-600">Country Rules (Jamaica)</legend>

      <Section title="Statutory Deductions" testid="jm-rules-statutory">
        <Group id="jm-g-nis" title="NIS (National Insurance Scheme)">
          <Num k="nis_employee_percent" label="Employee" unit="%" max={100} {...p} />
          <Num k="nis_employer_percent" label="Employer" unit="%" max={100} {...p} />
          <Num k="nis_yearly_ceiling" label="Pay Ceiling a Year" unit={cur} step={1} {...p} />
        </Group>
        <Group id="jm-g-nht" title="NHT (National Housing Trust)">
          <Num k="nht_employee_percent" label="Employee" unit="%" max={100} {...p} />
          <Num k="nht_employer_percent" label="Employer" unit="%" max={100} {...p} />
        </Group>
        <Group id="jm-g-edtax" title="Education Tax (on Gross Less NIS and Pension)">
          <Num k="edtax_employee_percent" label="Employee" unit="%" max={100} {...p} />
          <Num k="edtax_employer_percent" label="Employer" unit="%" max={100} {...p} />
        </Group>
        <Group id="jm-g-heart" title="HEART/NSTA Trust (Employer Only)">
          <Num k="heart_employer_percent" label="Employer" unit="%" max={100} {...p} />
          <Num k="heart_min_monthly_payroll" label="None When the Month's Payroll Is at Most" unit={cur} step={1} {...p} />
        </Group>
      </Section>

      <Section title="PAYE Income Tax" testid="jm-rules-paye">
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <Num k="paye_rate" label="Rate" unit="%" max={100} {...p} />
          <Num k="paye_higher_rate" label="Higher Rate" unit="%" max={100} {...p} />
          <Num k="paye_higher_from_yearly" label="Higher Rate Above (a Year)" unit={cur} step={1} {...p} />
        </div>
        <DatedList k="paye_threshold_schedule" field="yearly" label="Tax-Free Threshold" valueLabel="A Year" unit={cur} {...p}
          hint={(r) => `${(Number(r.yearly) / 12).toLocaleString('en', { maximumFractionDigits: 2 })} ${cur} a month`} />
        <p className="text-xs text-slate-500">Worked out each month: a twelfth of the threshold in force on the month's last day.</p>
      </Section>

      <Section title="Pension Plan" testid="jm-rules-pension">
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <div className="col-span-2 sm:col-span-3 min-w-0"><label className="label text-xs" htmlFor="jm-pension_name">Plan Name <span className="font-normal text-slate-400">(empty: no plan)</span></label>
            <input id="jm-pension_name" className="input py-1" maxLength={80} placeholder="e.g. Approved superannuation plan" value={rules.pension_name || ''}
              onChange={(e) => set('pension_name', e.target.value)} data-testid="jm-rule-pension_name" {...invalidProps('jm-pension_name', errors.rule_pension_name)} />
            <Err id="jm-pension_name" text={errors.rule_pension_name} /></div>
          <Num k="pension_employee_percent" label="Employee" unit="%" max={100} {...p} />
          <Num k="pension_employer_percent" label="Employer" unit="%" max={100} {...p} />
          <Num k="pension_tax_cap_percent" label="Tax Relief Up To (of Gross)" unit="%" max={100} {...p} />
          <div className="min-w-0"><label className="label text-xs" htmlFor="jm-pension_from">Members From</label>
            <select id="jm-pension_from" className="input py-1" value={rules.pension_from || 'joining'} onChange={(e) => set('pension_from', e.target.value)} data-testid="jm-rule-pension_from">
              <option value="joining">Joining</option><option value="confirmation">Confirmation (After Probation)</option>
            </select></div>
        </div>
      </Section>

      <Section title="Minimum Wage" testid="jm-rules-minimum-wage">
        <Num k="minimum_wage_weekly_hours" label="Hours in the Week" unit="hours" step={0.5} max={168} {...p} />
        <DatedList k="minimum_wage_schedule" field="weekly" label="National Minimum Wage" valueLabel="A Week" unit={cur} {...p}
          hint={(r) => `${(Number(r.weekly) / hours).toLocaleString('en', { maximumFractionDigits: 2 })} ${cur} an hour`} />
      </Section>

      <Section title="Leave" testid="jm-rules-leave">
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <Num k="annual_leave_days" label="Vacation a Year" unit="days" step={0.5} {...p} />
          <Num k="annual_leave_days_after_10y" label="Vacation After 10 Years" unit="days" step={0.5} {...p} />
          <Num k="sick_leave_days" label="Sick Leave a Year" unit="days" step={0.5} {...p} />
          <Num k="leave_per_days_worked" label="Days Worked for One Day of Leave" unit="days" step={0.5} max={60} {...p} />
          <Num k="encashment_divisor" label="A Day's Pay = the Month ÷" step="any" max={31} {...p} />
        </div>
      </Section>

      <Section title="Notice and Redundancy" testid="jm-rules-notice">
        <TierList k="notice_tiers" field="under_years" label="The Employer's Notice by Service" limitLabel="Service Under (Years)"
          lastLabel="Longer Service" weeksLabel="Notice (Weeks)" {...p} />
        <Num k="redundancy_min_weeks" label="Redundancy Pay After (Service)" unit="weeks" step={1} {...p} />
        <TierList k="redundancy_tiers" field="years" label="Redundancy Pay by Year of Service" limitLabel="Up to Year"
          lastLabel="Later Years" weeksLabel="Weeks' Pay a Year" {...p} />
      </Section>

      <Section title="Holidays and Data Protection" testid="jm-rules-other">
        <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
          <input id="jm-holiday_sunday_to_monday" type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={!!rules.holiday_sunday_to_monday}
            onChange={(e) => set('holiday_sunday_to_monday', e.target.checked)} data-testid="jm-rule-holiday_sunday_to_monday" />
          A public holiday on a Sunday is kept on the Monday
        </label>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <Num k="data_breach_hours" label="Report a Data Breach Within" unit="hours" step={1} max={720} {...p} />
        </div>
      </Section>

      <p className="text-xs text-slate-500">Every figure is data, seeded from public sources: confirm each one with your Jamaican payroll or legal adviser.</p>
    </fieldset>
  )
}
