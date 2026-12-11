/* Phase 10 A: one way to turn an API error into words for people.
 *
 * The server answers every error as RFC 9457 problem details:
 *   { code, title, detail, errors: [{ field, message }], request_id }
 * `detail` may be text, a validation list or an object (older shapes are kept).
 *
 *   errorText(err, fallback)  -> one plain sentence (+ "Reference: …" for server faults)
 *   fieldErrors(err)          -> { email: 'Not a valid email address', ... } to show on the fields
 *   errorCode(err)            -> 'edit_conflict', 'rate_limited', ... (stable, for code to branch on)
 *   referenceOf(err)          -> the request id to quote to support
 */

import catalogue from '../i18n/messages/errors'

// 29 A: the server's common English messages, shown in the worker's language ({1}, {2} … from the match)
const PATTERNS = [
  [/^Field required$/i, 'err.required'], [/^Input should be a valid (?:number|integer)/i, 'err.number'],
  [/^Input should be a valid date/i, 'err.date'], [/^String should have at least (\d+) characters?/i, 'err.min_chars'],
  [/^String should have at most (\d+) characters?/i, 'err.max_chars'], [/end_date must be >= start_date/, 'err.end_before_start'],
  [/^A half-day leave is for one day/, 'err.half_day_one_day'], [/^A short leave is for one day/, 'err.short_one_day'],
  [/^A short leave is in hours; it has no half day/, 'err.short_no_half'], [/^A short leave needs a start and an end time/, 'err.short_times'],
  [/^A short leave is ([\d.]+) to ([\d.]+) hours \(this is ([\d.]+) h\)/, 'err.short_hours'],
  [/^Not enough comp-off: ([\d.]+) day\(s\) left/, 'err.compoff_left'], [/^Leave can be filed up to (\d+) days back/, 'err.backdate'],
  [/^No working days in the selected range/, 'err.no_working_days'], [/^(\S+ \d{4})'s payroll is final/, 'err.payroll_final'],
  [/^Access denied$/, 'err.access'], [/^Choose what it is about$/, 'err.help_category'],
  [/^A few words on what it is about$/, 'err.help_subject'], [/^Tell us a little more, so we can help$/, 'err.help_more'],
  [/^At most 5,000 characters$/, 'err.help_long'], [/^The file is empty$/, 'err.file_empty'],
  [/^The file is over (\d+) MB/, 'err.file_big'], [/^A PDF, please$/, 'err.pdf_only'],
  [/^A photo \(JPG, PNG, WebP\) or a PDF, please$/, 'err.photo_or_pdf'], [/^A date, YYYY-MM-DD$/, 'err.date_format'],
  [/^Not in the future$/, 'err.not_future'], [/^The expiry is before the issue date$/, 'err.expiry_before_issue'],
  [/^Choose what document it is$/, 'err.doc_kind'], [/ has an expiry date: enter it$/, 'err.needs_expiry'],
  [/^(?:Enter a valid e-?mail address|value is not a valid email address)/i, 'err.email'],
  [/^(?:Invalid phone number|Use digits only, 7 to 15)/, 'err.phone'], [/^PIN code(?: is|:) 6 digits/, 'err.pin'],
  // My Profile's server messages (profile changes, name checks, calendar links)
  [/^The full name, as on your ID$/, 'err.pf_full_name'], [/^That is your name now$/, 'err.pf_same_name'],
  [/^A mobile number, e\.g\. /, 'err.pf_mobile'], [/^That is your number now$/, 'err.pf_same_phone'],
  [/^House, street and area$/, 'err.pf_line'], [/^The city or town$/, 'err.pf_city'], [/^Who should we call\?$/, 'err.pf_who'],
  [/^How they are related to you/, 'err.pf_relation'], [/^Their mobile number$/, 'err.pf_their_mobile'],
  [/^Give someone else's number, not your own$/, 'err.pf_not_own'], [/^The bank's name$/, 'err.pf_bank_name'],
  [/^The account number: 6 to 18 digits$/, 'err.pf_account'], [/^The two account numbers are not the same$/, 'err.pf_account_again'],
  [/^IFSC: 11 characters/, 'err.pf_ifsc'], [/^The IBAN, like /, 'err.pf_iban'], [/^The two IBANs are not the same$/, 'err.pf_iban_again'],
  [/^Choose what to change$/, 'err.pf_group'], [/^A cancelled cheque or passbook photo$/, 'err.pf_proof_bank'],
  [/^A photo of your ID or the gazette$/, 'err.pf_proof_name'], [/^A change of your .+ is already waiting for HR/, 'err.pf_pending'],
  [/^Only the person who asked$/, 'err.pf_only_owner'], [/^This request is approved$/, 'err.pf_is_approved'],
  [/^This request is rejected$/, 'err.pf_is_rejected'], [/^This request is cancelled$/, 'err.pf_is_cancelled'],
  [/^HR approves profile changes$/, 'err.pf_hr_approves'], [/^HR decides profile changes$/, 'err.pf_hr_decides'],
  [/^Another HR person approves your own change$/, 'err.pf_own_approve'], [/^Another HR person decides your own change$/, 'err.pf_own_decide'],
  [/^Say why, so they can ask again correctly$/, 'err.pf_reason'], [/^Request not found$/, 'err.pf_not_found'],
  [/^Nothing to change$/, 'err.pf_nothing'], [/^The new details could not be read$/, 'err.pf_unreadable'],
  [/^No proof for this request$/, 'err.pf_no_proof'], [/^Name cannot be empty$/, 'err.name_empty'],
  [/^Name can't contain < or >$/, 'err.name_angle'], [/^Can't start with = \+ - @/, 'err.formula'],
  [/^You have no team members$/, 'err.no_team'],
]
const lang = () => { try { return document.documentElement.lang || 'en' } catch { return 'en' } }
const fill = (text, vals) => vals.reduce((t, v, i) => t.split(`{${i + 1}}`).join(v), text)
export const say = (key, english, vals = []) => fill(catalogue[lang()]?.[key] || catalogue.en[key] || english, vals)

/** A server message in the person's language when it is a known one; any other stays as it came. */
export function localize(msg) {
  const l = lang()
  if (!msg || l === 'en' || !catalogue[l]) return msg
  for (const [re, key] of PATTERNS) {
    const m = re.exec(msg)
    if (m && catalogue[l][key]) return fill(catalogue[l][key], m.slice(1))
  }
  return msg
}

const clean = (m) => localize(String(m || '').replace(/^value error,\s*/i, '').trim())
const known = (m) => lang() !== 'en' && localize(m) !== m      // translated: no English field name in front

export const errorCode = (e) => e?.response?.data?.code || (e?.response ? null : e?.code === 'ERR_CANCELED' ? 'canceled' : 'network')
export const referenceOf = (e) => e?.response?.data?.request_id || e?.response?.headers?.['x-request-id'] || null

export function fieldErrors(e) {
  const out = {}
  const data = e?.response?.data
  const list = Array.isArray(data?.errors) ? data.errors
    : Array.isArray(data?.detail) ? data.detail.map((d) => ({ field: (d.loc || []).filter((p) => !['body', 'query', 'path'].includes(p)).join('.'), message: d.msg }))
      : []
  for (const x of list) if (x?.field && !out[x.field]) out[x.field] = clean(x.message || x.msg)
  return out
}

function detailText(d) {
  if (typeof d === 'string') return localize(d)
  if (Array.isArray(d)) {
    return d.map((x) => {
      if (typeof x === 'string') return x
      const field = (x.loc || []).filter((p) => !['body', 'query', 'path'].includes(p)).join('.')
      const msg = clean(x.msg || x.message)
      const raw = String(x.msg || x.message || '').replace(/^value error,\s*/i, '').trim()
      return field && !known(raw) && !msg.toLowerCase().includes(field.toLowerCase()) ? `${field.replace(/_/g, ' ')}: ${msg}` : msg
    }).filter(Boolean).join('; ')
  }
  if (d && typeof d === 'object') return localize(d.message || d.detail || '')
  return ''
}

export function errorText(e, fallback) {
  fallback = fallback || say('err.generic', 'Something went wrong. Please try again.')
  if (!e) return fallback
  if (e?.code === 'ERR_CANCELED') return say('err.cancelled', 'Cancelled')
  if (!e.response) {                                          // no answer at all
    if (typeof navigator !== 'undefined' && navigator.onLine === false) return say('err.offline', "You're offline. Check the connection and try again.")
    if (e.code === 'ECONNABORTED' || e.code === 'ETIMEDOUT') return say('err.slow', 'The server is taking too long to answer. Please try again in a moment.')
    return e.message && !/network error/i.test(e.message) && !e.isAxiosError ? e.message
      : say('err.unreachable', "Can't reach the server. Check the connection and try again.")
  }
  const { status, data, headers } = e.response
  // A gateway (nginx / the dev proxy) answering for a server that is down: no problem body
  if ([502, 503, 504].includes(status) && !(data && typeof data === 'object' && (data.detail || data.code))) {
    return say('err.unreachable', "Can't reach the server just now. Check the connection and try again in a moment.")
  }
  if (status === 429) {
    const wait = Number(headers?.['retry-after'])
    if (lang() !== 'en') return say('err.too_many', '')
    return `Too many requests right now. ${wait ? `Please wait ${wait} seconds` : 'Please wait a moment'} and try again.`
  }
  const text = detailText(data?.detail) || (typeof data === 'string' && data.length < 200 ? data : '') || fallback
  if (status >= 500) {
    const ref = referenceOf(e)
    return ref && !text.includes(ref) ? `${text} (Reference: ${ref})` : text
  }
  return text
}
