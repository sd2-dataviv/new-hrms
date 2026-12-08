// Roadmap 40 B: checks before a form is sent, the same rules as the server (schemas/employee.py, compliance, agencies)
import { say } from './errors'

export const PATTERNS = {
  email: [/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/, 'Enter a valid email address (name@company.com)'],
  phone: [/^\+?[0-9]{7,15}$/, 'Use digits only, 7 to 15 of them (e.g. +919876543210)'],
  pan: [/^[A-Z]{5}[0-9]{4}[A-Z]$/, 'PAN is 10 characters, like ABCDE1234F'],
  tan: [/^[A-Z]{4}[0-9]{5}[A-Z]$/, 'TAN is 10 characters, like ABCD12345E'],
  ifsc: [/^[A-Z]{4}0[A-Z0-9]{6}$/, 'IFSC is 11 characters, like SBIN0001234'],
  gstin: [/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/, 'GSTIN is 15 characters, like 27ABCDE1234F1Z5'],
  uan: [/^\d{12}$/, 'UAN is 12 digits'],
  pincode: [/^\d{6}$/, 'PIN code is 6 digits'],
}

const FORMULA = /^\s*[=+\-@\t\r]/
const blank = (v) => v === undefined || v === null || (typeof v === 'string' && v.trim() === '')
const clean = (k, v) => {
  const s = String(v).trim()
  if (k === 'phone') return s.replace(/[\s\-()]/g, '')
  return k === 'email' ? s : s.toUpperCase()                // codes are checked upper-cased, as the server does
}
const todayIso = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/* One field's problem, or ''. rule: {required, label, max, min, minNum, maxNum, pattern, plain, notFuture,
   notPast, after: [otherValue, 'message'], minDate, maxDate} */
export function checkField(value, rule = {}) {
  const label = rule.label || 'This'
  if (blank(value)) return rule.required ? (rule.requiredText || `${label} is required`) : ''
  const s = typeof value === 'string' ? value.trim() : value
  if (typeof s === 'string') {
    if (rule.max && s.length > rule.max) return `Keep it to ${rule.max} characters (now ${s.length})`
    if (rule.min && s.length < rule.min) return `At least ${rule.min} characters`
    if (rule.plain !== false && FORMULA.test(s) && (rule.plain || rule.name)) return "Can't start with = + - @"
    if (rule.name && /[<>]/.test(s)) return "Can't contain < or >"
  }
  if (rule.pattern) {
    const [re, msg] = PATTERNS[rule.pattern]
    if (!re.test(clean(rule.pattern, s))) return msg
  }
  if (rule.minNum !== undefined || rule.maxNum !== undefined || rule.number) {
    const n = Number(s)
    if (!Number.isFinite(n)) return 'Enter a number'
    if (rule.integer && !Number.isInteger(n)) return 'A whole number'
    if (rule.minNum !== undefined && n < rule.minNum) return `${rule.minNum} or more`
    if (rule.maxNum !== undefined && n > rule.maxNum) return `${Number(rule.maxNum).toLocaleString('en-IN')} or less`
  }
  if (rule.notFuture && String(s).slice(0, 10) > todayIso()) return "Can't be in the future"
  if (rule.notPast && String(s).slice(0, 10) < todayIso()) return "Can't be in the past"
  if (rule.minDate && String(s).slice(0, 10) < rule.minDate) return rule.minDateText || `On or after ${rule.minDate}`
  if (rule.maxDate && String(s).slice(0, 10) > rule.maxDate) return rule.maxDateText || `On or before ${rule.maxDate}`
  if (rule.after && !blank(rule.after[0]) && String(s) <= String(rule.after[0])) return rule.after[1] || 'Must be later'
  return ''
}

// A translated page's format problem (email / phone / pincode) in its language, or ''
export function formatProblem(value, kind) {
  const m = checkField(value, { pattern: kind })
  return m ? say(kind === 'pincode' ? 'err.pin' : `err.${kind}`, m) : ''
}

/* All problems of a form: { field: message }. rules: { field: rule } */
export function checkForm(values, rules) {
  const out = {}
  for (const [k, r] of Object.entries(rules)) {
    const m = checkField(values?.[k], r)
    if (m) out[k] = m
  }
  return out
}

// After a render with errors: the first wrong field gets the focus (and is scrolled into view)
export function focusFirstError(root = document, tries = 5) {
  requestAnimationFrame(() => {
    const el = root.querySelector('[aria-invalid="true"]')
    if (el) { el.focus({ preventScroll: true }); el.scrollIntoView({ block: 'center', behavior: 'smooth' }) }
    else if (tries > 1) focusFirstError(root, tries - 1)      // a server error can render a frame later
  })
}

// Props for an input with a possible error: red border, read out with its message
export const invalidProps = (id, text) => (text ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : { 'aria-invalid': undefined })

// Days from today as YYYY-MM-DD (for min / max on date inputs)
export function isoDaysFromToday(days) {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
export const todayISO = todayIso

// Closing a form with changes: ask first
export const confirmDiscard = (dirty) => !dirty || window.confirm(say('err.discard', 'Close without saving your changes?'))
