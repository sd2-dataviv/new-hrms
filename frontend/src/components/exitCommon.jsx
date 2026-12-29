import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Camera, Loader2, Upload } from 'lucide-react'
import api from '../services/api'
import { money } from '../services/money'
import { useI18n } from '../i18n'
import { fmtDay } from './journeyCommon'
import { fileProblem } from './vaultCommon'

/* Phase 13: what the exit screens share (HR / managers: pages/Exits.jsx; the person leaving:
 * pages/MyExit.jsx; a former employee: pages/Alumni.jsx). The server's labels
 * (GET /api/exits/meta) win over these; these only stop a slow meta call showing raw keys. */

export const DEFAULT_EXIT_LABELS = {
  kinds: {
    resignation: 'Resignation', termination: 'Termination', end_of_contract: 'End of contract', absconding: 'Absconding',
    retirement: 'Retirement', death: 'Death', not_confirmed: 'Not confirmed after probation', other: 'Other',
    redundancy: 'Redundancy',
  },
  reasons: {
    better_pay: 'Better pay elsewhere', career_growth: 'Career growth', relocation: 'Moving city', family: 'Family reasons',
    health: 'Health', studies: 'Studies', manager: 'My manager', workload: 'Workload / hours', culture: 'Work culture',
    retirement: 'Retirement', other: 'Other',
  },
  ratings: { manager: 'My manager', pay: 'Pay', growth: 'Growth', workload: 'Workload', culture: 'Culture' },
  // §80: the pension administrator's member-exit types; how an absence was confirmed
  member_exit_types: {
    resignation: 'Termination: resignation', redundancy: 'Termination: redundancy', dismissal: 'Termination: dismissal',
    death: 'Termination: death', retirement_early: 'Retirement: early', retirement_normal: 'Retirement: normal',
    retirement_late: 'Retirement: late', retirement_disability: 'Retirement: disability', transfer: 'Transfer',
  },
  confirm_how: { phone: 'Phone call', email: 'E-mail', in_person: 'In person', message: 'Message (WhatsApp or SMS)', letter: 'Letter', other: 'Other' },
}
export const RATING_KEYS = ['manager', 'pay', 'growth', 'workload', 'culture']
export const OPEN_STATUSES = ['requested', 'acknowledged', 'approved']
export const NOTICE_COUNTRIES = [['IN', 'India'], ['AE', 'UAE'], ['SA', 'Saudi Arabia'], ['QA', 'Qatar'], ['KW', 'Kuwait'], ['OM', 'Oman'], ['BH', 'Bahrain'], ['JM', 'Jamaica']]
export const CONFIDENTIAL_KINDS = ['termination', 'not_confirmed', 'redundancy']     // 69: HR only until released
// 69: the letters an exit publishes: [key in exit.letters, document type, HR's label, §77: HR's draft, never theirs]
export const EXIT_LETTERS = [
  ['relieving', 'relieving_letter', 'Relieving letter'], ['experience', 'experience_letter', 'Experience letter'],
  ['acknowledgement', 'exit_acknowledgement_letter', 'Acknowledgement of resignation'],
  ['final', 'final_settlement_letter', 'Full and final settlement letter'],
  // §77: made one at a time by HR (services/exit_extras.py LETTER_KINDS)
  ['termination', 'termination_letter', 'Termination letter'],
  ['labour_notice', 'labour_office_notice', 'Notice to the labour office', true],
  ['retirement', 'retirement_statement', 'Retirement benefits statement'],
  ['leaving_tax', 'leaving_tax_statement', 'Leaving tax statement'],
  // §79 Jamaica: the P45 in place of the leaving tax statement; a retiree's NIS contributions
  ['p45', 'p45', 'P45'],
  ['nis_contributions', 'nis_contribution_letter', 'NIS contribution letter'],
  // §80: the pension and fixed asset notices are HR's to send; the counselling and the signed checklist are theirs
  ['pension_notice', 'pension_exit_notice', 'Pension exit notice', true],
  ['fixed_asset_notice', 'fixed_asset_notice', 'Fixed asset transfer notice', true],
  ['counselling', 'counselling_information', 'Counselling and support information'],
  ['separation_checklist', 'separation_checklist', 'Signed separation checklist'],
]

// 69: the exit meeting is in the person's site time (no zone), shown as written
export function meetingWhen(at, locale) {
  const d = new Date(String(at || '').slice(0, 16))
  if (Number.isNaN(d.getTime())) return String(at || '')
  return d.toLocaleString(locale, {
    weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
    ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}),
  })
}

export function useExitMeta(enabled = true) {
  const q = useQuery({
    queryKey: ['exit-meta'],
    queryFn: () => api.get('/api/exits/meta').then((r) => r.data),
    staleTime: 600_000,
    enabled,
  })
  const meta = useMemo(() => {
    const m = q.data || {}
    const labels = Object.fromEntries(Object.keys(DEFAULT_EXIT_LABELS).map((k) => [k, { ...DEFAULT_EXIT_LABELS[k], ...(m.labels?.[k] || {}) }]))
    return {
      labels,
      kinds: m.kinds || Object.keys(DEFAULT_EXIT_LABELS.kinds),
      reasons: m.reasons || Object.keys(DEFAULT_EXIT_LABELS.reasons),
      ratings: m.ratings || RATING_KEYS,
    }
  }, [q.data])
  return { ...meta, query: q }
}

export const EXIT_STATUS = {
  requested: ['Waiting for the manager', 'bg-sky-50 text-sky-700'],
  acknowledged: ['Waiting for HR', 'bg-violet-50 text-violet-700'],
  approved: ['Approved: on notice', 'bg-amber-50 text-amber-800'],
  completed: ['Left', 'bg-slate-100 text-slate-700'],
  withdrawn: ['Withdrawn', 'bg-slate-100 text-slate-500'],
  cancelled: ['Cancelled: stayed', 'bg-emerald-50 text-emerald-700'],
  rejected: ['Rejected', 'bg-red-50 text-red-700'],
}
export const exitStatusLabel = (s) => EXIT_STATUS[s]?.[0] || String(s || '').replace(/_/g, ' ')

export function ExitStatusBadge({ status, exit, testid }) {
  const { t } = useI18n()
  const [label, tone] = EXIT_STATUS[status] || [status, 'bg-slate-100 text-slate-600']
  // a death is recorded, not "on notice"; a confidential exit has not put them on notice yet
  const key = status === 'approved' && exit?.kind === 'death' ? 'recorded'
    : status === 'approved' && exit?.hidden ? 'approved_plain' : EXIT_STATUS[status] ? status : null
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{key ? t(`myexit.st.${key}`) : label}</span>
}

export function ExitKindBadge({ kind, labels, testid }) {
  const tone = kind === 'resignation' ? 'bg-slate-100 text-slate-700' : kind === 'death' ? 'bg-slate-200 text-slate-700'
    : kind === 'termination' || kind === 'absconding' ? 'bg-red-50 text-red-700' : 'bg-brand-50 text-brand-700'
  return (
    <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${tone}`} data-testid={testid}>
      {labels?.kinds?.[kind] || DEFAULT_EXIT_LABELS.kinds[kind] || String(kind || '').replace(/_/g, ' ')}
    </span>
  )
}

// "Last day 30 Nov" (agreed) / "Wants 30 Nov" (asked for, not agreed yet)
export function lastDayText(x) {
  if (x?.last_day) return `Last day ${fmtDay(x.last_day)}`
  if (x?.requested_last_day) return `Wants ${fmtDay(x.requested_last_day)}`
  return 'No last day yet'
}

// §77: the signed resignation letter (POST multipart "file"; the server answers with the exit's view)
export function uploadResignationLetter(exitId, file) {
  const fd = new FormData()
  fd.append('file', file, file.name || 'letter')
  return api.post(`/api/exits/${exitId}/resignation-letter`, fd).then((r) => r.data)
}
export const resignationLetterUrl = (exitId) => `/api/exits/${exitId}/resignation-letter`

// §77: the signed letter, a photo (the camera on a phone) or a PDF; the parent lays it out and shows `${id}-error`
export function LetterPick({ id, hint, label, busy, error, onPick }) {
  const { t } = useI18n()
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''                                     // the same file can be picked again
    if (f) onPick(f, fileProblem(f, t))
  }
  const off = busy ? 'opacity-60 pointer-events-none' : ''
  const described = [error && `${id}-error`, hint].filter(Boolean).join(' ') || undefined
  return (
    <>
      <input id={`${id}-camera`} type="file" accept="image/*" capture="environment" className="sr-only peer/cam sm:hidden" onChange={pick} disabled={busy}
        data-testid={`${id}-camera`} aria-describedby={hint} />
      <label htmlFor={`${id}-camera`} className={`btn-secondary sm:hidden min-h-11 justify-center cursor-pointer peer-focus-visible/cam:ring-2 peer-focus-visible/cam:ring-brand-500 ${off}`}>
        <Camera size={15} aria-hidden="true" /> {t('doc.f.take_photo')}
      </label>
      <input id={id} type="file" accept="application/pdf,image/jpeg,image/png,image/webp" className="sr-only peer/file" onChange={pick} disabled={busy}
        data-testid={id} aria-invalid={error ? true : undefined} aria-describedby={described} />
      <label htmlFor={id} className={`btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer peer-focus-visible/file:ring-2 peer-focus-visible/file:ring-brand-500 ${off}`}>
        {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} {label}
      </label>
    </>
  )
}

export const shortfallText = (x) => {
  if (!x?.shortfall_days) return 'None'
  const d = `${x.shortfall_days} day${x.shortfall_days === 1 ? '' : 's'}`
  return x.shortfall === 'waived' ? `${d}, waived` : x.shortfall === 'recovered' ? `${d}, recovered in F&F` : d
}

/* The steps an exit goes through, for a small timeline */
export function exitSteps(x) {
  if (!x) return []
  const s = x.status
  const byHR = x.started_by === 'hr'
  const after = (k) => ['requested', 'acknowledged', 'approved', 'completed'].indexOf(s) >= ['requested', 'acknowledged', 'approved', 'completed'].indexOf(k)
  const steps = [{
    key: 'requested', when: x.created_at, done: true,
    text: byHR ? 'Started by HR' : `Resigned${x.requested_last_day ? `, asking for ${fmtDay(x.requested_last_day)} as the last day` : ''}`,
  }]
  // The view has no "acknowledged at": known while acknowledged, or when the manager left a note / a day
  const mgr = x.manager?.name || 'the manager'
  if (!byHR && s === 'requested') steps.push({ key: 'acknowledged', done: false, text: `Waiting for ${mgr} to acknowledge it` })
  else if (!byHR && (s === 'acknowledged' || x.manager_note || x.manager_last_day)) {
    steps.push({ key: 'acknowledged', done: true, text: `Acknowledged by ${mgr}${x.manager_last_day ? `, proposing ${fmtDay(x.manager_last_day)}` : ''}` })
  }
  if (s === 'withdrawn' || s === 'rejected' || s === 'cancelled') {
    const word = { withdrawn: 'Withdrawn', rejected: 'Rejected', cancelled: 'Cancelled after approval: they stay' }[s]
    steps.push({ key: s, done: true, stop: true, text: `${word}${x.closed_note ? `: “${x.closed_note}”` : ''}` })
    return steps
  }
  steps.push({
    key: 'approved', done: after('approved'),
    text: after('approved') ? `Approved by HR: last day ${fmtDay(x.last_day)}` : 'HR approves the last day',
  })
  steps.push({
    key: 'completed', done: s === 'completed', when: x.access_off_at,
    text: s === 'completed' ? `Access ended${x.alumni_until ? `; payslips and letters until ${fmtDay(x.alumni_until)}` : ''}` : 'Access ends at the end of the last day',
  })
  return steps
}

export function ExitTimeline({ x, testid = 'ex-timeline', fmtWhen }) {
  const steps = exitSteps(x)
  return (
    <ol className="relative border-s-2 border-slate-100 ms-2" data-testid={testid}>
      {steps.map((e) => (
        <li key={e.key} className="relative ps-6 pb-4 last:pb-0" data-testid={`${testid}-${e.key}`}>
          <span className={`absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white ${e.stop ? 'bg-slate-500' : e.done ? 'bg-emerald-500' : 'bg-slate-200'}`} aria-hidden="true" />
          {e.when && fmtWhen && <p className="text-xs text-slate-500"><time dateTime={e.when}>{fmtWhen(e.when)}</time></p>}
          <p className={`text-sm break-words ${e.done ? 'text-slate-900' : 'text-slate-500'}`}>{e.text}</p>
        </li>
      ))}
    </ol>
  )
}

/* The F&F statement the person sees (only once HR approved it) */
export function SettlementStatement({ s, testid = 'fnf-statement' }) {
  if (!s) return null
  const cur = s.currency || 'INR'
  return (
    <div data-testid={testid}>
      <ul className="divide-y divide-slate-100 text-sm">
        {(s.items || []).map((i, k) => (
          <li key={`${i.code || i.label}-${k}`} className="flex items-start justify-between gap-3 py-2">
            <span className="min-w-0 break-words text-slate-700">{i.label}{i.detail && <span className="block text-xs text-slate-400">{i.detail}</span>}</span>
            <span className={`shrink-0 font-medium tabular-nums ${Number(i.amount) < 0 ? 'text-red-600' : 'text-slate-900'}`} dir="ltr">{money(i.amount, cur)}</span>
          </li>
        ))}
        <li className="flex items-center justify-between gap-3 py-2">
          {/* a negative total (e.g. notice not served) is money owed back, said in words, not a minus sign */}
          <span className="font-semibold text-slate-900">{Number(s.total) < 0 ? 'To pay back to the company' : 'Total'}</span>
          <span className={`text-lg font-bold tabular-nums ${Number(s.total) < 0 ? 'text-red-700' : 'text-brand-700'}`} dir="ltr" data-testid={`${testid}-total`}>{money(Math.abs(Number(s.total) || 0), cur)}</span>
        </li>
      </ul>
    </div>
  )
}

/* A document (letter) downloaded through the api client: it needs the sign-in header */
export async function downloadDocument(filename) {
  const res = await api.get(`/api/documents/download/${encodeURIComponent(filename)}`, { responseType: 'blob' })
  const url = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
