import { useQueryClient } from '@tanstack/react-query'
import { Clock, CheckCircle2, XCircle, Ban } from 'lucide-react'
import { usePhoto } from '../services/photos'

/* Phase 14 F: what My profile, Profile changes (HR), the Directory and the Org chart share. */

export const GROUP_LABELS = { name: 'Name', phone: 'Phone', address: 'Address', emergency: 'Emergency contact', bank: 'Bank account' }
export const GROUP_ORDER = ['name', 'phone', 'address', 'emergency', 'bank']
export const PROOF_NEEDED = ['name', 'bank']
export const PROOF_HINT = { name: 'A photo of your ID with the new name, or the gazette notice', bank: 'A cancelled cheque or the first page of your passbook' }

// With t (My Profile): the person's language (messages/profile.js); without it, English
const tr = (t, key, en, vars) => (t ? t(`profile.${key}`, vars) : en)
export const groupLabel = (group, t) => tr(t, `group.${group}`, GROUP_LABELS[group])
export const proofHint = (group, t) => tr(t, `proof.${group}`, PROOF_HINT[group])

// The fields each request asks for. Bank: India (account + IFSC) or the Gulf (IBAN).
export function groupFields(group, country, t) {
  const L = (key, en) => tr(t, `f.${key}`, en)
  if (group === 'name') return [['name', L('full_name', 'Full name, as on your ID'), { autoComplete: 'name', maxLength: 100 }]]
  if (group === 'phone') return [['phone', L('mobile', 'Mobile number'), { type: 'tel', inputMode: 'tel', autoComplete: 'tel', placeholder: '+91 98123 45678', dir: 'ltr', maxLength: 20 }]]
  if (group === 'address') {
    return [['line', L('line', 'House, street and area'), { autoComplete: 'street-address', maxLength: 300 }], ['city', L('city', 'City or town'), { autoComplete: 'address-level2', maxLength: 60 }],
      ['state', L('state', 'State / emirate'), { autoComplete: 'address-level1', optional: true, maxLength: 60 }],
      ['pin', country === 'IN' || !country ? L('pin', 'PIN code') : L('postal', 'Postal code'), { inputMode: 'numeric', autoComplete: 'postal-code', optional: country !== 'IN', dir: 'ltr', maxLength: 12 }]]
  }
  if (group === 'emergency') {
    return [['name', L('their_name', 'Their name'), { maxLength: 100 }], ['relation', L('relation', 'Relation (e.g. Wife, Father)'), { maxLength: 40 }],
      ['phone', L('their_mobile', 'Their mobile number'), { type: 'tel', inputMode: 'tel', placeholder: '+91 98123 45678', dir: 'ltr', maxLength: 20 }]]
  }
  if (country && country !== 'IN') {
    return [['bank_name', L('bank_name', 'Bank name'), { maxLength: 100 }], ['iban', L('iban', 'IBAN'), { dir: 'ltr', autoComplete: 'off', placeholder: 'AE07 0331 2345 6789 0123 456', maxLength: 40 }],
      ['iban_again', L('iban_again', 'IBAN again'), { dir: 'ltr', autoComplete: 'off', paste: false, maxLength: 40 }]]
  }
  return [['bank_name', L('bank_name', 'Bank name'), { maxLength: 100 }], ['account', L('account', 'Account number'), { inputMode: 'numeric', dir: 'ltr', autoComplete: 'off', maxLength: 30 }],
    ['account_again', L('account_again', 'Account number again'), { inputMode: 'numeric', dir: 'ltr', autoComplete: 'off', paste: false, maxLength: 30 }],
    ['ifsc', L('ifsc', 'IFSC'), { dir: 'ltr', autoComplete: 'off', placeholder: 'SBIN0001234', maxLength: 11 }]]
}

// One line for a group's values ("12 MG Road, Pune, MH 411038")
export function valueText(group, v, t) {
  if (!v || !Object.keys(v).length) return ''
  if (group === 'name') return v.name || ''
  if (group === 'phone') return v.phone || ''
  if (group === 'address') return [v.line, v.city, [v.state, v.pin].filter(Boolean).join(' '), v.country].filter(Boolean).join(', ')
  if (group === 'emergency') return [v.name, v.relation && `(${v.relation})`, v.phone].filter(Boolean).join(' ')
  return [v.bank_name, v.account && tr(t, 'ac', `A/c ${v.account}`, { n: v.account }), v.ifsc, v.iban && `IBAN ${v.iban}`].filter(Boolean).join(' · ')
}

const pill = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
const STATUS = {
  pending: [Clock, 'Waiting for HR', 'bg-amber-50 text-amber-800'],
  approved: [CheckCircle2, 'Approved', 'bg-emerald-50 text-emerald-700'],
  rejected: [XCircle, 'Not approved', 'bg-red-50 text-red-700'],
  cancelled: [Ban, 'Cancelled', 'bg-slate-100 text-slate-600'],
}
export function RequestStatus({ status, testid, t }) {
  const key = STATUS[status] ? status : 'pending'
  const [Icon, text, tone] = STATUS[key]
  return <span className={`${pill} ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {tr(t, `status.${key}`, text)}</span>
}

export const PROFILE_KEYS = [['profile-me'], ['profile-requests'], ['directory'], ['org-chart'], ['inbox'], ['inbox-count'],
  ['employee'], ['employees'], ['me']]
export function useProfileRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of PROFILE_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

export const initials = (name) => String(name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join('').toUpperCase()

// the person's photo when they have one (id + photo version), else their initials
export function Avatar({ name, size = 'md', id, photo }) {
  const url = usePhoto(id, photo)
  const cls = size === 'sm' ? 'h-8 w-8 text-xs' : size === 'lg' ? 'h-20 w-20 text-2xl' : 'h-10 w-10 text-sm'
  if (url) return <img src={url} alt="" className={`${cls} shrink-0 rounded-full object-cover bg-slate-100`} aria-hidden="true" />
  return (
    <span className={`${cls} shrink-0 rounded-full bg-brand-50 text-brand-700 font-semibold inline-flex items-center justify-center`} aria-hidden="true">
      {initials(name)}
    </span>
  )
}
