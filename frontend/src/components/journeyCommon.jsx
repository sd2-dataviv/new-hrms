import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import api from '../services/api'
import { errorText } from '../services/errors'

/* Phase 11 A: what the Journeys screens share (labels, dates, the progress bar, badges).
 * The server's own labels (GET /api/journeys/meta) win over these; these are only there so
 * a slow or failed meta call never leaves a screen with raw keys. */

export const DEFAULT_LABELS = {
  kinds: { preboarding: 'Pre-boarding', onboarding: 'Onboarding', probation: 'Probation', confirmation: 'Confirmation', exit: 'Exit' },
  owners: {
    hr: 'HR', it: 'IT', admin: 'Admin', stores: 'Stores', finance: 'Finance', manager: 'Their manager',
    buddy: 'Their buddy', employee: 'The employee', candidate: 'The candidate', security: 'Security',
    facilities: 'Facilities', payroll: 'Payroll', vendor: 'Outside vendor',
  },
  types: {
    checklist: 'Tick when done', form: 'Fill a form', upload: 'Upload a file', acknowledge: 'Read and accept',
    issue_ppe: 'Issue PPE', issue_asset: 'Issue an asset', letter: 'A letter', webhook: "Tell the company's IT (webhook)",
    whatsapp: 'Send a WhatsApp message', assign_course: 'Assign a course',
    helpdesk: 'HelpDesk ticket (IT access and devices)', meeting: 'Orientation meeting',
  },
  conditions: {
    entity_id: 'Company', location_id: 'Site', department: 'Department', employment_type: 'Employment type',
    pay_basis: 'Pay basis', country: 'Country', site_type: 'Kind of site', grade_id: 'Grade',
  },
}
const DEFAULT_LETTERS = ['offer_letter', 'appointment_letter', 'promotion_letter', 'appraisal_letter', 'relieving_letter', 'warning_letter']

export const CHOICES = {
  employment_type: [['full_time', 'Full time'], ['part_time', 'Part time'], ['contract', 'Contract'], ['intern', 'Intern']],
  pay_basis: [['monthly', 'Monthly'], ['daily', 'Daily'], ['hourly', 'Hourly'], ['piece', 'Piece rate'],
    ['stipend', 'Stipend (interns)'], ['unpaid', 'Unpaid (interns)']],
  country: [['IN', 'India'], ['AE', 'UAE'], ['SA', 'Saudi Arabia'], ['QA', 'Qatar'], ['KW', 'Kuwait'], ['OM', 'Oman'], ['BH', 'Bahrain'], ['JM', 'Jamaica']],
}
export const choiceLabel = (key, v) => (CHOICES[key] || []).find(([k]) => k === v)?.[1] || String(v).replace(/_/g, ' ')
export const letterLabel = (k) => String(k || '').replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

export const KIND_TONE = {
  preboarding: 'bg-sky-50 text-sky-700', onboarding: 'bg-emerald-50 text-emerald-700', probation: 'bg-amber-50 text-amber-800',
  confirmation: 'bg-violet-50 text-violet-700', exit: 'bg-slate-100 text-slate-700',
}
export const JOURNEY_STATUS = {
  active: ['Active', 'bg-sky-50 text-sky-700'],
  completed: ['Completed', 'bg-emerald-50 text-emerald-700'],
  cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}
export const TASK_STATUS = {
  open: ['Open', 'bg-sky-50 text-sky-700'],
  blocked: ['Waiting', 'bg-amber-50 text-amber-800'],
  done: ['Done', 'bg-emerald-50 text-emerald-700'],
  skipped: ['Skipped', 'bg-slate-100 text-slate-500'],
  overdue: ['Overdue', 'bg-red-100 text-red-700'],
}

export function useJourneyMeta() {
  const q = useQuery({
    queryKey: ['journey-meta'],
    queryFn: () => api.get('/api/journeys/meta').then((r) => r.data),
    staleTime: 600_000,
  })
  const meta = useMemo(() => {
    const m = q.data || {}
    const labels = Object.fromEntries(Object.keys(DEFAULT_LABELS).map((k) => [k, { ...DEFAULT_LABELS[k], ...(m.labels?.[k] || {}) }]))
    return {
      labels,
      kinds: m.kinds || Object.keys(DEFAULT_LABELS.kinds),
      owners: m.owners || Object.keys(DEFAULT_LABELS.owners),
      roleOwners: m.role_owners || ['it', 'admin', 'stores', 'finance', 'security', 'facilities', 'payroll', 'vendor'],
      types: m.types || Object.keys(DEFAULT_LABELS.types),
      conditions: m.conditions || Object.keys(DEFAULT_LABELS.conditions),
      letters: m.letters || DEFAULT_LETTERS,
      grades: m.grades || [],                     // Phase 5: HR only, for grade rules
    }
  }, [q.data])
  return { ...meta, query: q }
}

// HR's list of everyone (HR only), by name; 34 S: the light list (id, name, code, department, role ...)
export function usePeople(enabled = true) {
  return useQuery({
    queryKey: ['employees', 'light'],
    queryFn: () => api.get('/api/employees/pick', { params: { all: true } }).then((r) => r.data),
    select: (rows) => [...(rows || [])].sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''))),
    staleTime: 60_000,
    enabled,
  })
}
export const personText = (p) => (p ? `${p.name}${p.employee_code ? ` (#${p.employee_code})` : ''}` : '')

/* ─────────────────────────────────────────────────────────────── dates */

export const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const todayIso = () => isoDay(new Date())
export const addDays = (iso, n) => { const d = new Date(`${iso}T00:00:00`); d.setDate(d.getDate() + n); return isoDay(d) }
export const daysBetween = (a, b) => Math.round((new Date(`${b}T00:00:00`) - new Date(`${a}T00:00:00`)) / 86400000)
export function fmtDay(iso) {
  if (!iso) return ''
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(d.getTime())) return String(iso)
  const opts = { day: 'numeric', month: 'short', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) }
  return d.toLocaleDateString(undefined, opts)
}
export function fmtWhen(iso) {
  if (!iso) return ''
  const s = String(iso)
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
  if (Number.isNaN(d.getTime())) return s
  return d.toLocaleString(undefined, {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
    ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}),
  })
}

// 7 days before / on the day / 30 days after
export function offsetText(n) {
  const v = Number(n)
  if (!Number.isFinite(v) || v === 0) return 'on the day'
  const a = Math.abs(v)
  return `${a} day${a === 1 ? '' : 's'} ${v < 0 ? 'before' : 'after'}`
}
export const dLabel = (n) => (Number(n) === 0 ? 'D0' : Number(n) < 0 ? `D${Number(n)}` : `D+${Number(n)}`)

// "Joins 12 Dec" / "Joined 12 Dec" / "Leaves 3 Jan" ...
export function anchorText(kind, iso) {
  if (!iso) return ''
  const d = fmtDay(iso)
  const diff = daysBetween(todayIso(), String(iso).slice(0, 10))
  const day = diff === 0 ? 'today' : d
  if (kind === 'onboarding' || kind === 'preboarding') return diff >= 0 ? `Joins ${day}` : `Joined ${day}`
  if (kind === 'exit') return diff >= 0 ? `Leaves ${day}` : `Left ${day}`
  if (kind === 'probation') return `Probation from ${day}`
  if (kind === 'confirmation') return `Confirmation ${diff === 0 ? 'today' : `on ${d}`}`
  return day
}
export const anchorFieldLabel = (kind) => (
  kind === 'onboarding' || kind === 'preboarding' ? 'Joining day'
    : kind === 'exit' ? 'Last working day' : kind === 'probation' ? 'Probation starts' : 'Confirmation day')

// "due today" / "in 3 days" / "2 days late"
export function dueText(iso, status) {
  if (!iso) return ''
  const diff = daysBetween(todayIso(), iso)
  if (status && status !== 'open' && status !== 'blocked') return fmtDay(iso)
  if (diff === 0) return 'due today'
  if (diff === 1) return 'due tomorrow'
  if (diff > 0) return `in ${diff} days`
  return `${-diff} day${diff === -1 ? '' : 's'} late`
}

/* ─────────────────────────────────────────────────────────────── bits */

export function FieldError({ id, text }) {
  if (!text) return null
  return <p id={id} className="field-error" role="alert">{text}</p>
}
export const errProps = (id, text) => (text ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {})
// errors['steps.2.config.fields'] for 'steps.2.config'
export const errAt = (errors, key) => errors[key] || Object.entries(errors).find(([k]) => k.startsWith(`${key}.`))?.[1]

export function ProgressBar({ value = 0, label, testid }) {
  const v = Math.max(0, Math.min(100, Math.round(Number(value) || 0)))
  return (
    <div className="flex items-center gap-2 min-w-0">
      <div className="h-2 flex-1 rounded-full bg-slate-100 overflow-hidden" role="progressbar" aria-valuenow={v} aria-valuemin={0}
        aria-valuemax={100} aria-label={label} data-testid={testid}>
        <div className={`h-full rounded-full ${v >= 100 ? 'bg-emerald-500' : 'bg-brand-500'}`} style={{ width: `${v}%` }} />
      </div>
      <span className="text-xs tabular-nums text-slate-600 w-9 text-end shrink-0">{v}%</span>
    </div>
  )
}

export function KindBadge({ kind, labels }) {
  return (
    <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${KIND_TONE[kind] || 'bg-slate-100 text-slate-600'}`}>
      {labels?.kinds?.[kind] || DEFAULT_LABELS.kinds[kind] || kind}
    </span>
  )
}

export function JourneyStatusBadge({ status, testid }) {
  const [label, tone] = JOURNEY_STATUS[status] || [status, 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${tone}`} data-testid={testid}>{label}</span>
}

export const taskState = (t) => (t.overdue ? 'overdue' : t.status)
export function TaskStatusBadge({ task, testid }) {
  const [label, tone] = TASK_STATUS[taskState(task)] || [task.status, 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${tone}`} data-testid={testid}>{label}</span>
}

export const assigneeText = (t) => t.assignee?.name || (t.owner === 'hr' || !t.assignee ? 'HR queue' : '')

/* The uploaded file needs the sign-in header, so it comes through the api client as a blob.
 * An error answer then is a Blob too: read it back as JSON so errorText can say why. */
export async function downloadTaskFile(task) {
  try {
    const { data } = await api.get(`/api/journeys/tasks/${task.id}/file`, { responseType: 'blob' })
    const url = URL.createObjectURL(data)
    const a = document.createElement('a')
    a.href = url
    a.download = task.evidence?.file?.name || 'file'
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 30_000)
    return null
  } catch (e) {
    const body = e?.response?.data
    if (body && typeof Blob !== 'undefined' && body instanceof Blob) {
      try { e.response.data = JSON.parse(await body.text()) } catch { /* not JSON */ }
    }
    return errorText(e, 'Could not download the file')
  }
}

export const safeUrl = (u) => (/^https?:\/\//i.test(String(u || '').trim()) ? String(u).trim() : null)
