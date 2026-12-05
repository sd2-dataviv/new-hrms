/* Amounts in the entity's currency (Phase 6 A): ₹12,34,567.50 for INR,
 * AED 1,234,567.50, KWD 1,234.567 (3 decimals for KWD / OMR / BHD). */
const THREE = new Set(['KWD', 'OMR', 'BHD'])

export function money(n, currency = 'INR') {
  const cur = (currency || 'INR').toUpperCase()
  const digits = THREE.has(cur) ? 3 : 2
  try {
    return new Intl.NumberFormat(cur === 'INR' ? 'en-IN' : 'en', {
      style: 'currency', currency: cur, minimumFractionDigits: digits, maximumFractionDigits: digits,
    }).format(n ?? 0)
  } catch {
    return `${cur} ${(n ?? 0).toFixed(digits)}`
  }
}

export const currencySymbol = (currency = 'INR') => money(0, currency).replace(/[\d.,\s]/g, '') || currency

/* A person's pay as it is agreed: ₹780.00 / day for daily pay, not the monthly salary (0 for them) */
export function payText(e) {
  if (!e) return null
  const hidden = [e.monthly_salary, e.pay_rate].find((v) => typeof v === 'string' && v.startsWith('••••'))
  if (hidden) return hidden                           // pay is hidden from this viewer
  const basis = e.pay_basis || 'monthly'
  if (basis === 'daily' || basis === 'hourly') return e.pay_rate ? `${money(e.pay_rate, e.currency)} / ${basis === 'daily' ? 'day' : 'hour'}` : null
  if (basis === 'piece') return 'Piece rate'
  if (basis === 'unpaid') return 'Unpaid'
  if (!e.monthly_salary) return null
  return basis === 'stipend' ? `${money(e.monthly_salary, e.currency)} stipend` : money(e.monthly_salary, e.currency)
}
