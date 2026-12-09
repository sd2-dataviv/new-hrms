// Roadmap 38 A: leave types from the server, named in the person's language
import { useQuery } from '@tanstack/react-query'
import api from './api'

export const BUILTIN_CODES = ['casual', 'sick', 'earned', 'comp_off', 'short', 'wfh']

// What this person (or someone HR / their manager files for) can ask for
export function useLeaveTypes(employeeId) {
  return useQuery({
    queryKey: ['leave-types', employeeId ? Number(employeeId) : 'me'],
    queryFn: () => api.get('/api/leaves/types', { params: employeeId ? { employee_id: employeeId } : {} }).then((r) => r.data),
    staleTime: 60_000,
  })
}

// Every type, switched-off ones too: names for past leave
export function useLeaveTypeNames() {
  const q = useQuery({
    queryKey: ['leave-types', 'every'],
    queryFn: () => api.get('/api/leaves/types', { params: { every: true } }).then((r) => r.data),
    staleTime: 60_000,
  })
  const byCode = {}
  for (const x of q.data || []) byCode[x.code] = x
  return byCode
}

/* HR's name in this language, else the app's own words for a built-in (prefix: 'lv.type.' or 'leave.'),
   else the English name, else the code */
export function leaveTypeName(t, lang, type, code, prefix = 'lv.type.') {
  const k = type?.code || code || ''
  const own = type?.names?.[lang]
  if (own) return own
  if (BUILTIN_CODES.includes(k)) {
    const key = `${prefix}${k}`
    const s = t(key)
    if (s !== key) return s
  }
  return type?.names?.en || type?.name || k.replace(/_/g, ' ')
}

// 38 C: a type's rules in a line ("Up to 60 days at a time · calendar days · 45 days at full pay · then half pay")
const payWord = (t, share) => t(`lt.r.pay.${Number(share) >= 1 ? 'full' : Number(share) > 0 ? 'half' : 'unpaid'}`)
export function leaveRulesText(t, x) {
  if (!x) return ''
  const parts = []
  if (x.kind === 'yearly' && x.days) parts.push(t('lt.r.year', { n: x.days }))
  if (x.kind === 'per_event' && x.days) parts.push(t('lt.r.event', { n: x.days }))
  if (x.kind === 'yearly' || x.kind === 'per_event') parts.push(t(x.day_basis === 'calendar' ? 'lt.r.calendar' : 'lt.r.working'))
  const tiers = x.pay_tiers || []
  for (const s of tiers) parts.push(t('lt.r.step', { n: s.days, pay: payWord(t, s.share) }))
  const rest = t(`lt.r.pay.${x.pay === 'half' ? 'half' : x.pay === 'unpaid' ? 'unpaid' : 'full'}`)
  parts.push(tiers.length ? t('lt.r.then', { pay: rest }) : rest)
  if (x.gender) parts.push(t(`lt.r.for_${x.gender}`))
  if (x.min_service_days) parts.push(t('lt.r.service', { n: x.min_service_days }))
  if (x.times_per_service) parts.push(x.times_per_service === 1 ? t('lt.r.once') : t('lt.r.times', { n: x.times_per_service }))
  if (x.worked_days_12m) parts.push(t('lt.r.worked', { n: x.worked_days_12m }))
  if (x.reduced_days) parts.push(t('lt.r.reduced', { n: x.reduced_days }))
  return parts.join(' · ')
}

// 38 C: a rule this person doesn't meet, in their language (the server's English if the check is new)
export function eligibilityText(t, h) {
  if (h.check === 'gender') return t('lv.elig.gender', { who: t(`lt.r.for_${h.need === 'male' ? 'male' : 'female'}`) })
  if (h.check === 'service') return t('lv.elig.service', { need: h.need, have: h.have })
  if (h.check === 'times') return t('lv.elig.times')
  if (h.check === 'worked_days') return t('lv.elig.worked', { need: h.need, have: h.have })
  return h.msg
}

// 38 C: n days of this request split by the type's pay steps ("60 day(s) · 45 days at full pay · 15 days at half pay")
export function paySplitText(t, x, n) {
  if (!x || !n) return ''
  const parts = [t('lt.days_n', { n })]
  let left = n
  for (const s of x.pay_tiers || []) {
    if (left <= 0) break
    const take = Math.min(left, Number(s.days))
    parts.push(t('lt.r.step', { n: take, pay: payWord(t, s.share) }))
    left -= take
  }
  if (left > 0) parts.push(t('lt.r.step', { n: left, pay: payWord(t, x.pay === 'half' ? 0.5 : x.pay === 'unpaid' ? 0 : 1) }))
  return parts.join(' · ')
}
