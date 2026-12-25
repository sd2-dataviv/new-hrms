import { useCallback, useState } from 'react'
import { Plus, Trash2, X, Check, Info, AlertTriangle } from 'lucide-react'
import { money, currencySymbol } from '../services/money'
import { todayISO } from '../services/validate'
import { FieldError, errProps } from './journeyCommon'
import { Field } from './hiringCommon'
import LoadError from './LoadError'

/* Phase 7 (§66): what the Incentives tab shares: labels, plan periods, the formula in plain words, the version editor. */

export const TONE = {
  slate: 'bg-slate-100 text-slate-700',
  brand: 'bg-brand-50 text-brand-700 ring-brand-600/15',
  amber: 'bg-amber-50 text-amber-800 ring-amber-600/20',
  red: 'bg-red-50 text-red-700 ring-red-600/15',
  green: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
}
export const CADENCE = { monthly: 'Monthly', quarterly: 'Quarterly', half_yearly: 'Half-Yearly', yearly: 'Yearly' }
export const MONTHS_OF = { monthly: 1, quarterly: 3, half_yearly: 6, yearly: 12 }
export const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
export const PLAN_KIND = { standard: ['Standard', 'slate'], production: ['Production', 'brand'] }
export const RUN_KIND = { regular: ['Regular', 'slate'], correction: ['Correction', 'brand'] }
export const RUN_STATUS = {
  draft: ['Draft', 'slate'], submitted: ['Waiting for Approval', 'brand'], returned: ['Returned', 'amber'],
  approved: ['Approved', 'green'], cancelled: ['Cancelled', 'slate'],
}
export const LINE_STATUS = {
  ready: ['Ready', 'slate'], held_back: ['Held Back', 'amber'], approved: ['Approved', 'green'], outside_payroll: ['Paid Outside Payroll', 'amber'],
}
// [label, what it means, tone]
export const FLAGS = {
  above_cap: ['Above Cap', "Worked out above the plan's cap: the cap is paid", 'amber'],
  joiner: ['Joined In Period', "Joined during the period: paid by the plan's joiners and leavers rule", 'slate'],
  leaver: ['Left In Period', "Left during the period: paid by the plan's joiners and leavers rule", 'slate'],
  on_notice: ['On Notice', "On notice on the period's last day", 'amber'],
  no_data: ['No Figure', 'A figure the formula needs is missing: that part counts as 0', 'amber'],
  changed: ['Changed By Hand', 'Pay HR changed the amount, with a note', 'brand'],
  negative: ['Takes Back', 'Less than was already paid: the difference is taken back', 'red'],
  no_open_month: ['Paid Outside Payroll', 'No open payroll month to pay it in (e.g. they left): it is paid outside payroll', 'amber'],
}
export const SOURCES = { sheet: 'Sheet (Uploaded)', production: 'Production (Shop Floor)', review: 'Review Rating' }
export const PRORATE = { days: ['By Days', 'by days'], full: ['Full Amount', 'get the full amount'], none: ['Nothing', 'get nothing'] }
export const PAY_BASIS = { monthly: 'Monthly', daily: 'Daily', hourly: 'Hourly', piece: 'Piece Rate', stipend: 'Stipend' }
export const PART_KINDS = {
  percent: ['Percent of a Measure', 'A % of the measure, e.g. 2% of sales.'],
  per_unit: ['Per Unit Above a Threshold', 'A rate for each unit above the threshold, e.g. 5 a piece above 1,000.'],
  slabs: ['Achievement Slabs', 'Achievement = the measure ÷ the target × 100. The highest slab reached pays its % of the base.'],
  rating: ['Rating Table', 'The review rating (1 to 5) pays a % of the base.'],
  production: ['Production Incentive', "The shop floor's above-target incentive, as entered in Production."],
}
export const typeLabel = (t) => String(t || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())

export function Chip({ map, k, testid, title }) {
  const [label, tone] = map[k] || [typeLabel(k), 'slate']
  return <span className={`chip ${TONE[tone] || TONE.slate}`} data-testid={testid} title={title}>{label}</span>
}

export function FlagChip({ flag }) {
  const [label, help, tone] = FLAGS[flag] || [typeLabel(flag), '', 'amber']
  return <span className={`chip ${TONE[tone] || TONE.amber}`} title={help}>{label}</span>
}

// A calm note (slate) or a warning (amber) in a box
export function InfoNote({ children, tone = 'slate', testid }) {
  const amber = tone === 'amber'
  const Icon = amber ? AlertTriangle : Info
  return (
    <div className={`flex items-start gap-2 rounded-[10px] border px-3 py-2 text-sm ${amber ? 'border-amber-200 bg-amber-50 text-amber-800' : 'border-slate-200 bg-slate-50 text-slate-700'}`} data-testid={testid}>
      <Icon size={15} className={`mt-0.5 shrink-0 ${amber ? '' : 'text-brand-600'}`} aria-hidden="true" />
      <div className="min-w-0 [overflow-wrap:anywhere]">{children}</div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── periods */

const pad = (n) => String(n).padStart(2, '0')
export const isoOf = (y, m) => `${y}-${pad(m)}-01`
export const ymOf = (iso) => String(iso || '').split('-').slice(0, 2).map(Number)
export const addMonths = (y, m, n) => { const t = y * 12 + (m - 1) + n; return [Math.floor(t / 12), (t % 12) + 1] }
export const shiftIso = (iso, n) => { const [y, m] = ymOf(iso); return isoOf(...addMonths(y, m, n)) }
export const maxIso = (a, b) => (a > b ? a : b)
export const monthText = (y, m) => `${MON[m - 1]} ${y}`
// The period's last month: [year, month]
export const periodEnd = (iso, cadence) => { const [y, m] = ymOf(iso); return addMonths(y, m, (MONTHS_OF[cadence] || 1) - 1) }

// "Sep 2026", "Jul–Sep 2026", "Nov 2026 – Jan 2027" (the server's period_label)
export function periodText(iso, cadence) {
  const [y, m] = ymOf(iso)
  if (!y || !m) return ''
  const [ey, em] = periodEnd(iso, cadence)
  if (ey === y && em === m) return monthText(y, m)
  if (ey === y) return `${MON[m - 1]}–${MON[em - 1]} ${ey}`
  return `${MON[m - 1]} ${y} – ${MON[em - 1]} ${ey}`
}

export const isStart = (m, cadence, ysm) => { const n = MONTHS_OF[cadence] || 1; return (((m - (Number(ysm) || 1)) % n) + n) % n === 0 }

// The first day of the period today is in
export function currentStart(cadence, ysm, today = new Date()) {
  let [y, m] = [today.getFullYear(), today.getMonth() + 1]
  for (let i = 0; i < 12 && !isStart(m, cadence, ysm); i++) [y, m] = addMonths(y, m, -1)
  return isoOf(y, m)
}

// The period starts from `from` to `to` (first days, oldest first): [{ value, label }]
export function periodOptions(cadence, ysm, from, to) {
  const out = []
  let [y, m] = ymOf(from)
  for (let i = 0; i < 480 && isoOf(y, m) <= to; i++) {
    if (isStart(m, cadence, ysm)) out.push({ value: isoOf(y, m), label: periodText(isoOf(y, m), cadence) })
    ;[y, m] = addMonths(y, m, 1)
  }
  return out
}

// The version used today (else the first one, when every version starts later)
export function versionInEffect(plan) {
  const vs = plan?.versions || []
  const today = todayISO()
  const past = vs.filter((v) => v.effective_from <= today)
  return past.length ? past[past.length - 1] : vs[0] || null
}

const CURRENCIES = new Set(['INR', 'AED', 'SAR', 'QAR', 'OMR', 'KWD', 'BHD', 'USD', 'EUR', 'GBP'])
export const isMoneyUnit = (unit) => String(unit || '').trim().toLowerCase() === 'money' || CURRENCIES.has(String(unit || '').trim().toUpperCase())

// A measure's value as people read it: money for a money unit, else the number
export function fmtValue(v, unit, cur) {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (!Number.isFinite(n)) return String(v)
  const u = String(unit || '').trim()
  if (u.toLowerCase() === 'money') return money(n, cur)
  if (CURRENCIES.has(u.toUpperCase())) return money(n, u.toUpperCase())
  const text = n.toLocaleString(cur === 'INR' ? 'en-IN' : 'en', { maximumFractionDigits: 3 })
  return u === '%' ? `${text}%` : text
}

/* ─────────────────────────────────────────────────────────────── the version in the editor */

const RATINGS = ['1', '2', '3', '4', '5']
const MAX = 100000000
const KEY_RE = /^[a-z][a-z0-9_]{0,29}$/
let seq = 0
const uid = () => `iv${++seq}`
const str = (x, d = '') => (x === null || x === undefined ? d : String(x))
const isNum = (v) => String(v ?? '').trim() !== '' && Number.isFinite(Number(v))
const numOr = (v, d = null) => (isNum(v) ? Number(v) : d)
const blankTable = () => Object.fromEntries(RATINGS.map((r) => [r, '']))
const newSlab = (from = '', pay = '') => ({ _k: uid(), from, pay })
const blankEl = () => ({ grade_ids: [], department_ids: [], location_ids: [], employment_types: [], pay_basis: [], min_service_months: '0', exclude_notice: true })
export const slugKey = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^[^a-z]+/, '').replace(/_+$/, '').slice(0, 30)
const fits = (kind, m) => (kind === 'production' ? m.source === 'production' : kind === 'rating' ? m.source === 'review' : true)
const pickFor = (kind, cur, measures) => { const ok = measures.filter((m) => fits(kind, m)); return ok.some((m) => m._k === cur) ? cur : ok[0]?._k || '' }

function newMeasure(source = 'sheet') { return { _k: uid(), key: '', keyTouched: false, name: '', source, unit: '', cycle_id: '' } }
function newPart(kind = 'percent', m = '') {
  return { _k: uid(), kind, m, threshold: '0', rate: '', percent: '', target: '', base: 'fixed', amount: '', slabs: [newSlab()], table: blankTable() }
}

// The server's defaults for a production plan (services/incentives.py PRODUCTION_DEFAULTS)
const PRODUCTION_DEFAULTS = {
  eligibility: { pay_basis: ['monthly', 'daily', 'hourly'] },
  measures: [{ key: 'production', name: 'Production above target', source: 'production', unit: 'money' }],
  formula: { parts: [{ kind: 'production', measure: 'production' }], cap: null, min_payout: '0', prorate: 'full' },
}

export function versionFromApi(v) {
  const el = v?.eligibility || {}
  const measures = (v?.measures || []).map((m) => ({ _k: uid(), key: m.key || '', keyTouched: true, name: m.name || '', source: m.source || 'sheet',
    unit: m.unit || '', cycle_id: m.cycle_id ? String(m.cycle_id) : '' }))
  const byKey = Object.fromEntries(measures.map((m) => [m.key, m._k]))
  const f = v?.formula || {}
  const table = (t) => Object.fromEntries(RATINGS.map((r) => [r, str(t?.[r])]))
  return {
    effective_from: v?.effective_from || '',
    el: { ...blankEl(), ...el, min_service_months: str(el.min_service_months, '0'), exclude_notice: el.exclude_notice !== false },
    measures,
    parts: (f.parts || []).map((p) => ({
      ...newPart(p.kind, byKey[p.measure] || ''), threshold: str(p.threshold, '0'), rate: str(p.rate), percent: str(p.percent), target: str(p.target),
      base: p.base || 'fixed', amount: str(p.amount), slabs: p.slabs?.length ? p.slabs.map((x) => newSlab(str(x.from), str(x.pay))) : [newSlab()],
      table: p.table ? table(p.table) : blankTable(),
    })),
    mult: f.multiplier ? { on: true, m: byKey[f.multiplier.measure] || '', table: table(f.multiplier.table) } : { on: false, m: '', table: blankTable() },
    cap: str(f.cap), min_payout: str(f.min_payout, '0'), prorate: f.prorate || 'days', budget: str(v?.budget),
  }
}

export function emptyVersion(kind = 'standard', effective_from = '') {
  if (kind === 'production') return versionFromApi({ ...PRODUCTION_DEFAULTS, effective_from })
  const m = newMeasure('sheet')
  return { effective_from, el: blankEl(), measures: [m], parts: [newPart('percent', m._k)], mult: { on: false, m: '', table: blankTable() },
    cap: '', min_payout: '0', prorate: 'days', budget: '' }
}

// {effective_from, eligibility, measures, formula, budget} as the API takes them
export function versionToApi(s) {
  const keyOf = Object.fromEntries(s.measures.map((m) => [m._k, m.key.trim().toLowerCase()]))
  const table = (t) => Object.fromEntries(RATINGS.map((r) => [r, numOr(t[r], 0)]))
  return {
    effective_from: s.effective_from,
    eligibility: { ...s.el, min_service_months: numOr(s.el.min_service_months, 0) },
    measures: s.measures.map((m) => ({ key: m.key.trim().toLowerCase(), name: m.name.trim(), source: m.source, unit: m.unit.trim(),
      ...(m.source === 'review' && m.cycle_id ? { cycle_id: Number(m.cycle_id) } : {}) })),
    formula: {
      parts: s.parts.map((p) => {
        const out = { kind: p.kind, measure: keyOf[p.m] || '' }
        if (p.kind === 'per_unit') Object.assign(out, { threshold: numOr(p.threshold, 0), rate: numOr(p.rate) })
        if (p.kind === 'percent') out.percent = numOr(p.percent)
        if (p.kind === 'slabs' || p.kind === 'rating') Object.assign(out, { base: p.base, ...(p.base === 'fixed' ? { amount: numOr(p.amount) } : {}) })
        if (p.kind === 'slabs') Object.assign(out, { target: numOr(p.target), slabs: p.slabs.map((x) => ({ from: numOr(x.from), pay: numOr(x.pay) })) })
        if (p.kind === 'rating') out.table = table(p.table)
        return out
      }),
      multiplier: s.mult.on ? { measure: keyOf[s.mult.m] || '', table: table(s.mult.table) } : null,
      cap: numOr(s.cap), min_payout: numOr(s.min_payout, 0), prorate: s.prorate,
    },
    budget: numOr(s.budget),
  }
}

// The server's checks, with its field names: { 'formula.parts.0.rate': 'Enter a number', ... }
export function checkVersion(s, { needsStart = true } = {}) {
  const e = {}
  const range = (path, v, lo, hi, { required = true, above = false } = {}) => {
    if (String(v ?? '').trim() === '') { if (required) e[path] = 'Enter a number'; return }
    const x = Number(v)
    if (!Number.isFinite(x)) e[path] = 'Enter a number'
    else if (above ? x <= lo : x < lo) e[path] = above ? `More than ${lo}` : `${lo} or more`
    else if (x > hi) e[path] = `${hi.toLocaleString('en-IN')} or less`
  }
  if (needsStart && !s.effective_from) e.effective_from = 'Pick the period it starts with'
  range('eligibility.min_service_months', s.el.min_service_months, 0, 600, { required: false })
  if (!e['eligibility.min_service_months'] && !Number.isInteger(numOr(s.el.min_service_months, 0))) e['eligibility.min_service_months'] = 'A whole number of months'
  if (!s.measures.length) e.measures = 'Add at least one measure'
  const keys = new Set()
  s.measures.forEach((m, i) => {
    const k = m.key.trim().toLowerCase()
    if (!KEY_RE.test(k)) e[`measures.${i}.key`] = 'A short key: small letters, digits and _ (e.g. sales)'
    else if (keys.has(k)) e[`measures.${i}.key`] = 'Each measure has its own key'
    keys.add(k)
    if (!m.name.trim()) e[`measures.${i}.name`] = "The measure's name"
  })
  if (!s.parts.length) e['formula.parts'] = 'Add at least one part'
  const src = Object.fromEntries(s.measures.map((m) => [m._k, m.source]))
  s.parts.forEach((p, i) => {
    const at = `formula.parts.${i}`
    if (!src[p.m]) e[`${at}.measure`] = 'Pick a measure'
    else if (p.kind === 'production' && src[p.m] !== 'production') e[`${at}.measure`] = 'A production measure'
    else if (p.kind === 'rating' && src[p.m] !== 'review') e[`${at}.measure`] = 'A review rating measure'
    if (p.kind === 'per_unit') { range(`${at}.threshold`, p.threshold, 0, MAX, { required: false }); range(`${at}.rate`, p.rate, 0, MAX) }
    if (p.kind === 'percent') range(`${at}.percent`, p.percent, 0, 100)
    if ((p.kind === 'slabs' || p.kind === 'rating') && p.base === 'fixed') range(`${at}.amount`, p.amount, 0, MAX)
    if (p.kind === 'slabs') {
      range(`${at}.target`, p.target, 0, MAX, { above: true })
      if (!p.slabs.length) e[`${at}.slabs`] = 'Add at least one slab'
      const froms = new Set()
      p.slabs.forEach((x, j) => {
        range(`${at}.slabs.${j}.from`, x.from, 0, 1000)
        range(`${at}.slabs.${j}.pay`, x.pay, 0, 1000)
        if (isNum(x.from) && !e[`${at}.slabs.${j}.from`]) {
          if (froms.has(Number(x.from))) e[`${at}.slabs.${j}.from`] = 'Each slab starts at its own %'
          froms.add(Number(x.from))
        }
      })
    }
    if (p.kind === 'rating') RATINGS.forEach((r) => range(`${at}.table.${r}`, p.table[r], 0, 1000))
  })
  if (s.mult.on) {
    if (src[s.mult.m] !== 'review') e['formula.multiplier.measure'] = 'A review rating measure'
    RATINGS.forEach((r) => range(`formula.multiplier.table.${r}`, s.mult.table[r], 0, 10))
  }
  range('formula.cap', s.cap, 0, MAX, { required: false, above: true })
  range('formula.min_payout', s.min_payout, 0, MAX, { required: false })
  range('budget', s.budget, 0, MAX, { required: false, above: true })
  return e
}

// The server's field names the editor shows next to a field (the rest go in the form's error line)
export const EDITOR_FIELD = /^(effective_from|budget|eligibility\.\w+|measures(\.\d+\.\w+)?|formula\.(parts(\.\d+\.(\w+|slabs(\.\d+\.(from|pay))?|table\.[1-5]))?|multiplier\.(measure|table\.[1-5])|cap|min_payout|prorate))$/

// Errors gone for the paths edited ('measures*' clears every measure's)
export function clearErrs(e, paths) {
  let n = e
  for (const p of paths) {
    const pre = p.endsWith('*') ? p.slice(0, -1) : null
    for (const k of Object.keys(n)) {
      if (pre !== null ? k.startsWith(pre) : k === p) {
        if (n === e) n = { ...e }
        delete n[k]
      }
    }
  }
  return n
}

export function useEditorState(init) {
  const [v, setV] = useState(init)
  const [errs, setErrs] = useState({})
  const [dirty, setDirty] = useState(false)
  const edit = useCallback((fn, paths) => {
    setV(fn)
    setDirty(true)
    const ps = [].concat(paths || [])
    if (ps.length) setErrs((e) => clearErrs(e, ps))
  }, [])
  return { v, setV, errs, setErrs, edit, dirty, setDirty }
}

/* ─────────────────────────────────────────────────────────────── in plain words */

const numText = (v) => (isNum(v) ? Number(v).toLocaleString('en-IN', { maximumFractionDigits: 3 }) : '…')

// "2% of Sales, capped at ₹15,000.00; joiners and leavers by days."
export function formulaSummary(s, cur = 'INR', cadence = 'monthly') {
  const amt = (v) => (isNum(v) ? money(Number(v), cur) : '…')
  const byK = Object.fromEntries((s.measures || []).map((m) => [m._k, m]))
  const nm = (k) => byK[k]?.name?.trim() || byK[k]?.key || 'a measure'
  const base = (p) => (p.base === 'salary' ? (cadence === 'monthly' ? 'the monthly salary' : "the period's salary") : amt(p.amount))
  const parts = (s.parts || []).map((p) => {
    const m = nm(p.m)
    if (p.kind === 'percent') return `${numText(p.percent)}% of ${m}`
    if (p.kind === 'per_unit') return `${amt(p.rate)} for each unit of ${m}${Number(p.threshold) > 0 ? ` above ${numText(p.threshold)}` : ''}`
    if (p.kind === 'slabs') return `${m} against a target of ${numText(p.target)} (${(p.slabs || []).map((x) => `from ${numText(x.from)}% pays ${numText(x.pay)}%`).join(', ')}) of ${base(p)}`
    if (p.kind === 'rating') return `by ${m} (${RATINGS.map((r) => `${r}: ${numText(p.table?.[r])}%`).join(', ')}) of ${base(p)}`
    return `the shop floor's above-target incentive (${m})`
  })
  let text = parts.join(' + ') || 'nothing yet'
  if (s.mult?.on) text += `, times a factor by ${nm(s.mult.m)} (${RATINGS.map((r) => `${r}: ×${numText(s.mult.table?.[r])}`).join(', ')})`
  if (isNum(s.cap)) text += `, capped at ${amt(s.cap)}`
  if (Number(s.min_payout) > 0) text += `; nothing below ${amt(s.min_payout)}`
  text += `; joiners and leavers ${PRORATE[s.prorate]?.[1] || 'by days'}.`
  if (isNum(s.budget)) text += ` Budget ${amt(s.budget)} a period.`
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function eligibilityText(el = {}, opt) {
  const names = (ids, list) => ids.map((id) => list?.find((x) => x.id === id)?.name || `#${id}`).join(', ')
  const out = []
  if (el.grade_ids?.length) out.push(`Grades: ${names(el.grade_ids, opt?.grades)}`)
  if (el.department_ids?.length) out.push(`Departments: ${names(el.department_ids, opt?.departments)}`)
  if (el.location_ids?.length) out.push(`Sites: ${names(el.location_ids, opt?.locations)}`)
  if (el.employment_types?.length) out.push(`Employment: ${el.employment_types.map(typeLabel).join(', ')}`)
  if (el.pay_basis?.length) out.push(`Paid: ${el.pay_basis.map((b) => PAY_BASIS[b] || b).join(', ')}`)
  if (Number(el.min_service_months) > 0) out.push(`${el.min_service_months}+ months' service`)
  if (!out.length) out.push('Everyone in the company')
  out.push(el.exclude_notice === false ? 'people on notice are in' : 'people on notice are left out')
  return out.join(' · ')
}

export const measuresText = (list = []) => list.map((m) => `${m.name} (${SOURCES[m.source] || m.source}${m.unit ? `, ${m.unit}` : ''})`).join(' · ')

/* ─────────────────────────────────────────────────────────────── the editor */

// Several values: toggle chips for a few, chips with an "Add…" list for more
export function MultiPick({ id, label, options = [], value = [], onChange, error, disabled, noun = 'one', empty = 'None set up yet', testid }) {
  const has = (v) => value.includes(v)
  const toggle = (v) => onChange(has(v) ? value.filter((x) => x !== v) : [...value, v])
  const note = value.length ? '' : 'Any (none chosen)'
  if (options.length && options.length <= 6) {
    return (
      <fieldset className="min-w-0" data-testid={testid}>
        <legend className="label">{label}</legend>
        <div className="flex flex-wrap gap-1.5" id={id}>
          {options.map((o) => {
            const on = has(o.value)
            return (
              <button key={o.value} type="button" aria-pressed={on} disabled={disabled} onClick={() => toggle(o.value)}
                aria-describedby={error ? `${id}-error` : undefined}
                className={`inline-flex items-center gap-1 rounded-full border px-3 min-h-11 sm:min-h-8 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 disabled:opacity-60 ${on ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
                {on && <Check size={13} aria-hidden="true" />}{o.label}
              </button>
            )
          })}
        </div>
        {note && <p className="mt-1 text-xs text-slate-500">{note}</p>}
        <FieldError id={`${id}-error`} text={error} />
      </fieldset>
    )
  }
  const left = options.filter((o) => !has(o.value))
  return (
    <div className="min-w-0" data-testid={testid}>
      <label className="label" htmlFor={id}>{label}</label>
      {value.length > 0 && (
        <ul className="mb-1.5 flex flex-wrap gap-1.5" aria-label={`${label}: chosen`}>
          {value.map((v) => {
            const text = options.find((x) => x.value === v)?.label || `#${v}`
            return (
              <li key={v} className="inline-flex max-w-full items-center gap-0.5 rounded-full bg-brand-50 ps-2.5 text-xs font-medium text-brand-700">
                <span className="min-w-0 [overflow-wrap:anywhere]">{text}</span>
                <button type="button" className="btn-icon rounded-full text-brand-700 hover:bg-brand-100" onClick={() => toggle(v)} disabled={disabled}
                  aria-label={`Remove ${text}`} title={`Remove ${text}`}><X size={12} aria-hidden="true" /></button>
              </li>
            )
          })}
        </ul>
      )}
      <select id={id} className="input" value="" disabled={disabled || !left.length} {...errProps(id, error)}
        onChange={(e) => { const o = left.find((x) => String(x.value) === e.target.value); if (o) toggle(o.value) }}>
        <option value="">{!options.length ? empty : left.length ? `Add ${noun}…` : 'All added'}</option>
        {left.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {note && <p className="mt-1 text-xs text-slate-500">{note}</p>}
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

const REMOVE_BTN = 'btn-icon text-slate-500 hover:text-red-700 hover:bg-red-50'

function NumInput({ id, value, onChange, error, min, max, step = 'any', disabled, className = 'input', placeholder }) {
  return (
    <input id={id} type="number" inputMode="decimal" step={step} min={min} max={max} className={className} value={value} disabled={disabled}
      placeholder={placeholder} onChange={(e) => onChange(e.target.value)} {...errProps(id, error)} />
  )
}

function RatingTable({ idp, path, legend, table, onChange, errors, unit, max, disabled }) {
  return (
    <fieldset className="min-w-0">
      <legend className="label">{legend}</legend>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
        {RATINGS.map((r) => {
          const id = `${idp}-${path.replace(/\./g, '-')}-${r}`
          const err = errors[`${path}.${r}`]
          return (
            <div key={r} className="min-w-0">
              <label htmlFor={id} className="mb-1 block text-xs text-slate-600">Rating {r}{unit ? ` (${unit})` : ''}</label>
              <NumInput id={id} value={table[r]} min={0} max={max} error={err} disabled={disabled} onChange={(val) => onChange(r, val)} />
              <FieldError id={`${id}-error`} text={err} />
            </div>
          )
        })}
      </div>
    </fieldset>
  )
}

function PartBox({ p, i, count, measures, idp, errors, sym, onSet, onRemove, disabled }) {
  const at = `formula.parts.${i}`
  const fid = (f) => `${idp}-formula-parts-${i}-${f.replace(/\./g, '-')}`
  const err = (f) => errors[`${at}.${f}`]
  const ok = measures.filter((m) => fits(p.kind, m))
  const set = (patch, f) => onSet(i, patch, f)
  const setSlab = (j, patch, f) => set({ slabs: p.slabs.map((x, k) => (k === j ? { ...x, ...patch } : x)) }, `slabs.${j}.${f}`)
  const none = p.kind === 'production' ? 'Add a Production measure first' : p.kind === 'rating' ? 'Add a Review Rating measure first' : 'Add a measure first'
  return (
    <div className="space-y-3 rounded-[10px] border border-slate-200 p-3" data-testid={`inc-part-${i}`}>
      <div className="flex items-start gap-2">
        <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-2">
          <Field id={fid('kind')} label={`Part ${i + 1}`} error={err('kind')}>
            <select id={fid('kind')} className="input" value={p.kind} disabled={disabled} {...errProps(fid('kind'), err('kind'))}
              onChange={(e) => set({ kind: e.target.value, m: pickFor(e.target.value, p.m, measures) }, ['kind', 'measure'])}>
              {Object.entries(PART_KINDS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
          <Field id={fid('measure')} label="Measure" error={err('measure')} required>
            <select id={fid('measure')} className="input" value={p.m} disabled={disabled} {...errProps(fid('measure'), err('measure'))}
              onChange={(e) => set({ m: e.target.value }, 'measure')}>
              <option value="">{ok.length ? 'Pick a measure…' : none}</option>
              {ok.map((m) => <option key={m._k} value={m._k}>{m.name.trim() || m.key || '(no name yet)'}</option>)}
            </select>
          </Field>
        </div>
        <button type="button" className={`${REMOVE_BTN} mt-6`} onClick={() => onRemove(i)} disabled={disabled || count <= 1}
          aria-label={`Remove part ${i + 1}`} title={`Remove part ${i + 1}`}><Trash2 size={16} aria-hidden="true" /></button>
      </div>
      <p className="text-xs text-slate-500">{PART_KINDS[p.kind]?.[1]}</p>

      {p.kind === 'per_unit' && (
        <div className="grid gap-2 sm:grid-cols-2">
          <Field id={fid('threshold')} label="Threshold" hint="units not paid" error={err('threshold')}>
            <NumInput id={fid('threshold')} value={p.threshold} min={0} error={err('threshold')} disabled={disabled} onChange={(v) => set({ threshold: v }, 'threshold')} />
          </Field>
          <Field id={fid('rate')} label="Rate a Unit" hint={sym} error={err('rate')} required>
            <NumInput id={fid('rate')} value={p.rate} min={0} error={err('rate')} disabled={disabled} onChange={(v) => set({ rate: v }, 'rate')} />
          </Field>
        </div>
      )}
      {p.kind === 'percent' && (
        <Field id={fid('percent')} label="Percent" hint="0 to 100" error={err('percent')} required className="max-w-xs">
          <NumInput id={fid('percent')} value={p.percent} min={0} max={100} error={err('percent')} disabled={disabled} onChange={(v) => set({ percent: v }, 'percent')} />
        </Field>
      )}
      {(p.kind === 'slabs' || p.kind === 'rating') && (
        <div className="grid gap-2 sm:grid-cols-3">
          {p.kind === 'slabs' && (
            <Field id={fid('target')} label="Target" error={err('target')} required>
              <NumInput id={fid('target')} value={p.target} min={0} error={err('target')} disabled={disabled} onChange={(v) => set({ target: v }, 'target')} />
            </Field>
          )}
          <Field id={fid('base')} label="Base" error={err('base')}>
            <select id={fid('base')} className="input" value={p.base} disabled={disabled} {...errProps(fid('base'), err('base'))}
              onChange={(e) => set({ base: e.target.value }, ['base', 'amount'])}>
              <option value="fixed">A Fixed Amount</option>
              <option value="salary">The Salary for the Period</option>
            </select>
          </Field>
          {p.base === 'fixed' && (
            <Field id={fid('amount')} label="Fixed Amount" hint={sym} error={err('amount')} required>
              <NumInput id={fid('amount')} value={p.amount} min={0} error={err('amount')} disabled={disabled} onChange={(v) => set({ amount: v }, 'amount')} />
            </Field>
          )}
        </div>
      )}
      {p.kind === 'slabs' && (
        <fieldset className="space-y-2">
          <legend className="label">Slabs</legend>
          <FieldError id={`${fid('slabs')}-error`} text={err('slabs')} />
          {p.slabs.map((x, j) => (
            <div key={x._k} className="flex items-start gap-2" data-testid={`inc-part-${i}-slab-${j}`}>
              <div className="grid min-w-0 flex-1 grid-cols-2 gap-2">
                <Field id={fid(`slabs.${j}.from`)} label="From % Achieved" error={err(`slabs.${j}.from`)} required>
                  <NumInput id={fid(`slabs.${j}.from`)} value={x.from} min={0} max={1000} error={err(`slabs.${j}.from`)} disabled={disabled}
                    onChange={(v) => setSlab(j, { from: v }, 'from')} />
                </Field>
                <Field id={fid(`slabs.${j}.pay`)} label="Pays % of the Base" error={err(`slabs.${j}.pay`)} required>
                  <NumInput id={fid(`slabs.${j}.pay`)} value={x.pay} min={0} max={1000} error={err(`slabs.${j}.pay`)} disabled={disabled}
                    onChange={(v) => setSlab(j, { pay: v }, 'pay')} />
                </Field>
              </div>
              <button type="button" className={`${REMOVE_BTN} mt-6`} disabled={disabled || p.slabs.length <= 1}
                onClick={() => set({ slabs: p.slabs.filter((_, k) => k !== j) }, 'slabs*')}
                aria-label={`Remove slab ${j + 1} of part ${i + 1}`} title={`Remove slab ${j + 1}`}><Trash2 size={16} aria-hidden="true" /></button>
            </div>
          ))}
          <button type="button" className="btn-secondary text-sm" disabled={disabled || p.slabs.length >= 10}
            onClick={() => set({ slabs: [...p.slabs, newSlab()] }, 'slabs')}><Plus size={15} aria-hidden="true" /> Add Slab</button>
        </fieldset>
      )}
      {p.kind === 'rating' && (
        <RatingTable idp={idp} path={`${at}.table`} legend="Pays % of the Base, by Rating" table={p.table} errors={errors} max={1000} unit="%" disabled={disabled}
          onChange={(r, v) => set({ table: { ...p.table, [r]: v } }, `table.${r}`)} />
      )}
    </div>
  )
}

/* The eligibility, measures and formula of one plan version (new plan, new version, edit).
   onChange(updater, paths): paths are the error keys the change clears. */
export function VersionEditor({ value: s, onChange, errors = {}, options, optionsQuery, currency = 'INR', cadence = 'monthly', periods, kind = 'standard',
  idp = 'iv', disabled = false, startHelp }) {
  const fid = (p) => `${idp}-${p.replace(/\./g, '-')}`
  const err = (p) => errors[p]
  const sym = currencySymbol(currency)
  const setEl = (k, v) => onChange((x) => ({ ...x, el: { ...x.el, [k]: v } }), `eligibility.${k}`)
  const setM = (i, patch, f) => onChange((x) => ({ ...x, measures: x.measures.map((m, j) => (j === i ? { ...m, ...patch } : m)) }), [].concat(f).map((k) => `measures.${i}.${k}`))
  const setP = (i, patch, f) => onChange((x) => ({ ...x, parts: x.parts.map((p, j) => (j === i ? { ...p, ...patch } : p)) }),
    [].concat(f).map((k) => `formula.parts.${i}.${k}`))
  const removeM = (i) => onChange((x) => ({ ...x, measures: x.measures.filter((_, j) => j !== i) }), ['measures*', 'formula*'])
  const removeP = (i) => onChange((x) => ({ ...x, parts: x.parts.filter((_, j) => j !== i) }), ['formula.parts*'])
  const addP = () => onChange((x) => ({ ...x, parts: [...x.parts, newPart('percent', pickFor('percent', '', x.measures))] }), 'formula.parts')
  const review = s.measures.filter((m) => m.source === 'review')
  const ids = (list) => (list || []).map((x) => ({ value: x.id, label: x.name }))
  const optsMissing = optionsQuery?.isError
  return (
    <div className="space-y-6" data-testid="inc-version-editor">
      {kind === 'production' && (
        <InfoNote>A production plan pays the shop floor&apos;s above-target incentive from Production, after approval. The defaults below need no change; add a cap or narrow who is in it if you like.</InfoNote>
      )}
      {periods && (
        <div className="max-w-sm">
          <Field id={fid('effective_from')} label="Effective From" error={err('effective_from')} required>
            <select id={fid('effective_from')} className="input" value={s.effective_from} disabled={disabled || !periods.length} {...errProps(fid('effective_from'), err('effective_from'))}
              onChange={(e) => onChange((x) => ({ ...x, effective_from: e.target.value }), 'effective_from')} data-testid="inc-version-from">
              {!periods.length && <option value="">No period to start with</option>}
              {periods.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
            </select>
          </Field>
          <p className="mt-1 text-xs text-slate-500">{startHelp || 'The first period this version is used for.'}</p>
        </div>
      )}

      <fieldset className="space-y-3" disabled={disabled}>
        <legend className="section-title mb-1">Who Is in the Plan</legend>
        <p className="text-xs text-slate-500">Leave a list empty to take everyone in the plan&apos;s company.</p>
        {optsMissing ? (
          <LoadError compact error={optionsQuery.error} onRetry={optionsQuery.refetch} retrying={optionsQuery.isFetching} fallback="Could not load the grades, departments and sites" />
        ) : (
          <div className="grid gap-3 md:grid-cols-3">
            <MultiPick id={fid('eligibility.grade_ids')} label="Grades" noun="a grade" options={ids(options?.grades)} value={s.el.grade_ids}
              onChange={(v) => setEl('grade_ids', v)} error={err('eligibility.grade_ids')} disabled={disabled || !options} empty={options ? 'No grades set up' : 'Loading…'} />
            <MultiPick id={fid('eligibility.department_ids')} label="Departments" noun="a department" options={ids(options?.departments)} value={s.el.department_ids}
              onChange={(v) => setEl('department_ids', v)} error={err('eligibility.department_ids')} disabled={disabled || !options} empty={options ? 'No departments set up' : 'Loading…'} />
            <MultiPick id={fid('eligibility.location_ids')} label="Sites" noun="a site" options={ids(options?.locations)} value={s.el.location_ids}
              onChange={(v) => setEl('location_ids', v)} error={err('eligibility.location_ids')} disabled={disabled || !options} empty={options ? 'No sites set up' : 'Loading…'} />
          </div>
        )}
        <div className="grid gap-3 md:grid-cols-2">
          <MultiPick id={fid('eligibility.employment_types')} label="Employment Types" noun="a type" value={s.el.employment_types}
            options={(options?.employment_types || []).map((t) => ({ value: t, label: typeLabel(t) }))} onChange={(v) => setEl('employment_types', v)}
            error={err('eligibility.employment_types')} disabled={disabled || !options} empty={options ? 'No employment types on people yet' : 'Loading…'} />
          <MultiPick id={fid('eligibility.pay_basis')} label="Pay Basis" noun="a pay basis" value={s.el.pay_basis}
            options={(options?.pay_basis || Object.keys(PAY_BASIS)).map((b) => ({ value: b, label: PAY_BASIS[b] || typeLabel(b) }))}
            onChange={(v) => setEl('pay_basis', v)} error={err('eligibility.pay_basis')} disabled={disabled} />
        </div>
        <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
          <Field id={fid('eligibility.min_service_months')} label="Minimum Months of Service" error={err('eligibility.min_service_months')} className="w-56 max-w-full">
            <NumInput id={fid('eligibility.min_service_months')} value={s.el.min_service_months} min={0} max={600} step={1} error={err('eligibility.min_service_months')}
              onChange={(v) => setEl('min_service_months', v)} />
          </Field>
          <label className="flex min-h-11 items-center gap-2 text-sm text-slate-800 sm:min-h-10" htmlFor={fid('eligibility.exclude_notice')}>
            <input id={fid('eligibility.exclude_notice')} type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={s.el.exclude_notice}
              onChange={(e) => setEl('exclude_notice', e.target.checked)} data-testid="inc-exclude-notice" />
            Leave Out People on Notice
          </label>
        </div>
      </fieldset>

      <fieldset className="space-y-3" disabled={disabled}>
        <legend className="section-title mb-1">Measures</legend>
        <p className="text-xs text-slate-500">The figures the formula uses: uploaded on a sheet each period, read from Production, or the person&apos;s review rating. Uploaded figures are kept by the key, so keep a measure&apos;s key once figures are in.</p>
        <FieldError id={`${fid('measures')}-error`} text={err('measures')} />
        {s.measures.map((m, i) => {
          const at = `measures.${i}`
          return (
            <div key={m._k} className="rounded-[10px] border border-slate-200 p-3" data-testid={`inc-measure-${i}`}>
              <div className="flex items-start gap-2">
                <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1.3fr_0.9fr]">
                  <Field id={fid(`${at}.name`)} label="Name" error={err(`${at}.name`)} required>
                    <input id={fid(`${at}.name`)} className="input" maxLength={60} placeholder="e.g. Sales" value={m.name} {...errProps(fid(`${at}.name`), err(`${at}.name`))}
                      onChange={(e) => { const name = e.target.value; setM(i, m.keyTouched ? { name } : { name, key: slugKey(name) }, ['name', 'key']) }} />
                  </Field>
                  <Field id={fid(`${at}.key`)} label="Key" error={err(`${at}.key`)} required>
                    <input id={fid(`${at}.key`)} className="input font-mono" dir="ltr" maxLength={30} placeholder="sales" value={m.key} autoCapitalize="off" spellCheck={false}
                      {...errProps(fid(`${at}.key`), err(`${at}.key`))} onChange={(e) => setM(i, { key: e.target.value.toLowerCase(), keyTouched: true }, 'key')} />
                  </Field>
                  <Field id={fid(`${at}.source`)} label="Comes From" error={err(`${at}.source`)}>
                    <select id={fid(`${at}.source`)} className="input" value={m.source} {...errProps(fid(`${at}.source`), err(`${at}.source`))}
                      onChange={(e) => setM(i, { source: e.target.value, cycle_id: '' }, ['source', 'cycle_id'])}>
                      {Object.entries(SOURCES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                  </Field>
                  <Field id={fid(`${at}.unit`)} label="Unit" hint="optional" error={err(`${at}.unit`)}>
                    <input id={fid(`${at}.unit`)} className="input" maxLength={20} placeholder={`e.g. ${currency}, pieces, %`} value={m.unit}
                      {...errProps(fid(`${at}.unit`), err(`${at}.unit`))} onChange={(e) => setM(i, { unit: e.target.value }, 'unit')} />
                  </Field>
                  {m.source === 'review' && (
                    <Field id={fid(`${at}.cycle_id`)} label="Review Cycle" error={err(`${at}.cycle_id`)} className="sm:col-span-2">
                      <select id={fid(`${at}.cycle_id`)} className="input" value={m.cycle_id} {...errProps(fid(`${at}.cycle_id`), err(`${at}.cycle_id`))}
                        onChange={(e) => setM(i, { cycle_id: e.target.value }, 'cycle_id')}>
                        <option value="">The latest released rating up to the period&apos;s end</option>
                        {(options?.review_cycles || []).map((c) => <option key={c.id} value={c.id}>{c.name} (ends {c.period_end})</option>)}
                      </select>
                    </Field>
                  )}
                </div>
                <button type="button" className={`${REMOVE_BTN} mt-6`} onClick={() => removeM(i)} disabled={s.measures.length <= 1}
                  aria-label={`Remove measure ${i + 1}`} title={`Remove measure ${i + 1}`}><Trash2 size={16} aria-hidden="true" /></button>
              </div>
            </div>
          )
        })}
        <button type="button" className="btn-secondary text-sm" disabled={s.measures.length >= 10}
          onClick={() => onChange((x) => ({ ...x, measures: [...x.measures, newMeasure('sheet')] }), 'measures')} data-testid="inc-measure-add">
          <Plus size={15} aria-hidden="true" /> Add Measure
        </button>
      </fieldset>

      <fieldset className="space-y-3" disabled={disabled}>
        <legend className="section-title mb-1">Formula</legend>
        <div className="rounded-[10px] border border-brand-200 bg-brand-50 px-3 py-2 text-sm text-slate-800" data-testid="inc-formula-summary">
          <span className="font-semibold text-brand-700">In Plain Words: </span>{formulaSummary(s, currency, cadence)}
        </div>
        <p className="text-xs text-slate-500">The parts add up, then the rating factor (if any), then joiners and leavers, then the cap. Below the minimum payout nothing is paid.</p>
        <FieldError id={`${fid('formula.parts')}-error`} text={err('formula.parts')} />
        {s.parts.map((p, i) => (
          <PartBox key={p._k} p={p} i={i} count={s.parts.length} measures={s.measures} idp={idp} errors={errors} sym={sym} disabled={disabled}
            onSet={setP} onRemove={removeP} />
        ))}
        <button type="button" className="btn-secondary text-sm" disabled={s.parts.length >= 10} onClick={addP} data-testid="inc-part-add">
          <Plus size={15} aria-hidden="true" /> Add Part
        </button>

        <div className="space-y-3 rounded-[10px] border border-slate-200 p-3">
          <label className="flex min-h-11 items-center gap-2 text-sm font-medium text-slate-800 sm:min-h-0" htmlFor={fid('formula.multiplier.on')}>
            <input id={fid('formula.multiplier.on')} type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={s.mult.on}
              onChange={(e) => { const on = e.target.checked; onChange((x) => ({ ...x, mult: { ...x.mult, on, m: on ? pickFor('rating', x.mult.m, x.measures) : x.mult.m } }), 'formula.multiplier*') }}
              data-testid="inc-multiplier" />
            Multiply by a Rating Factor
          </label>
          <p className="text-xs text-slate-500">The parts&apos; total times a factor for the person&apos;s review rating, e.g. 0 for rating 1 and 1.2 for rating 4.</p>
          {s.mult.on && (
            <>
              <Field id={fid('formula.multiplier.measure')} label="Rating Measure" error={err('formula.multiplier.measure')} required className="max-w-sm">
                <select id={fid('formula.multiplier.measure')} className="input" value={s.mult.m} {...errProps(fid('formula.multiplier.measure'), err('formula.multiplier.measure'))}
                  onChange={(e) => { const m = e.target.value; onChange((x) => ({ ...x, mult: { ...x.mult, m } }), 'formula.multiplier.measure') }}>
                  <option value="">{review.length ? 'Pick a measure…' : 'Add a Review Rating measure first'}</option>
                  {review.map((m) => <option key={m._k} value={m._k}>{m.name.trim() || m.key || '(no name yet)'}</option>)}
                </select>
              </Field>
              <RatingTable idp={idp} path="formula.multiplier.table" legend="Factor by Rating" table={s.mult.table} errors={errors} max={10} unit="×"
                onChange={(r, v) => onChange((x) => ({ ...x, mult: { ...x.mult, table: { ...x.mult.table, [r]: v } } }), `formula.multiplier.table.${r}`)} />
            </>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field id={fid('formula.cap')} label="Cap a Person" hint={`optional, ${sym}`} error={err('formula.cap')}>
            <NumInput id={fid('formula.cap')} value={s.cap} min={0} error={err('formula.cap')} placeholder="No cap"
              onChange={(v) => onChange((x) => ({ ...x, cap: v }), 'formula.cap')} />
          </Field>
          <Field id={fid('formula.min_payout')} label="Minimum Payout" hint={sym} error={err('formula.min_payout')}>
            <NumInput id={fid('formula.min_payout')} value={s.min_payout} min={0} error={err('formula.min_payout')}
              onChange={(v) => onChange((x) => ({ ...x, min_payout: v }), 'formula.min_payout')} />
          </Field>
          <Field id={fid('formula.prorate')} label="Joiners and Leavers" error={err('formula.prorate')}>
            <select id={fid('formula.prorate')} className="input" value={s.prorate} {...errProps(fid('formula.prorate'), err('formula.prorate'))}
              onChange={(e) => { const p = e.target.value; onChange((x) => ({ ...x, prorate: p }), 'formula.prorate') }}>
              {Object.entries(PRORATE).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
          <Field id={fid('budget')} label="Budget a Period" hint={`optional, ${sym}`} error={err('budget')}>
            <NumInput id={fid('budget')} value={s.budget} min={0} error={err('budget')} placeholder="No budget"
              onChange={(v) => onChange((x) => ({ ...x, budget: v }), 'budget')} />
          </Field>
        </div>
        <p className="text-xs text-slate-500">A run above the budget needs a note for the approver.</p>
      </fieldset>
    </div>
  )
}
