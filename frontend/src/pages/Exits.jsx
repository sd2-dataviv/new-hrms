import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  DoorOpen, Plus, Settings2, Search, Loader2, ArrowLeft, Check, X, AlertTriangle, CalendarDays, ClipboardList, HardHat,
  Wallet, FileText, Power, Undo2, ExternalLink, MessageSquare, Pencil, UserMinus, CheckCircle2, Package,
  Lock, LockOpen, Siren, Contact, Send, Bell, Megaphone, CalendarClock, Mail,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorCode, errorText, fieldErrors } from '../services/errors'
import { money } from '../services/money'
import {
  FieldError, errProps, usePeople, personText, fmtDay, fmtWhen, todayIso, daysBetween, addDays, ProgressBar,
} from '../components/journeyCommon'
import {
  useExitMeta, ExitStatusBadge, ExitKindBadge, lastDayText, shortfallText, ExitTimeline, NOTICE_COUNTRIES, RATING_KEYS,
  CONFIDENTIAL_KINDS, EXIT_LETTERS, meetingWhen, resignationLetterUrl, OPEN_STATUSES, uploadResignationLetter, LetterPick,
} from '../components/exitCommon'
import { AssetStatusBadge, assetMoney } from '../components/assetCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { FileButton } from '../components/vaultCommon'
import EmptyState from '../components/EmptyState'
import { checkField, checkForm, confirmDiscard, focusFirstError, isoDaysFromToday } from '../services/validate'
import RehireForm from '../components/RehireForm'      // roadmap 21
import EmployeePick from '../components/EmployeePick'
import { Modal } from '../components/salaryCommon'
import { ConfirmDialog, Field } from '../components/hiringCommon'
import { CaseAccessCard, RestrictedChip } from '../components/CaseAccess'
import Tabs from '../components/Tabs'
import { useEntities } from './hiring/channelsCommon'
import {
  PensionNotice, SeparationChecklist, FixedAssetNotice, RedundancyMeetings, Counselling, EmailDocuments, DeathNotice,
  NomineeSplit, AlertConfirmations, AbandonmentConfirmations, confirmationsDone, FormAnswers, FormTotals, ExitDetailSettings,
} from '../components/exitDetails'

/* Phase 13: exits, for HR and managers.
 *   /exits       the open exits (filters: status, kind, search); HR also: people on notice without an exit,
 *                "Start an exit", Exit settings (notice days per country, alumni days), the exit interview totals
 *   /exits/:id   one exit: dates and notice, the manager's acknowledgement, HR's approval (last day + shortfall),
 *                withdraw, clearance (the exit journey), PPE to collect, F&F, letters, end access, the interview
 *   69: confidential exits (Release), End Access Now, next of kin, documents posted, the exit meeting,
 *       /exits?tab=alerts (absent with no word, retirement due)
 *   §77: the signed resignation letter, four more letters, funeral and welfare support per company
 *   §80: the SOP's details (components/exitDetails.jsx): pension notice, signed checklist, fixed asset notice, ...
 * The server checks every rule again; these screens help people get it right first time. */

const STATUS_FILTERS = [
  ['open', 'Open (not finished)'], ['requested', 'Waiting for the manager'], ['acknowledged', 'Waiting for HR'],
  ['approved', 'Approved: on notice'], ['completed', 'Left'], ['withdrawn', 'Withdrawn'], ['cancelled', 'Cancelled: stayed'], ['all', 'All'],
]
const REFRESH_KEYS = [['exits'], ['exit-suggestions'], ['exit-interview-summary'], ['inbox'], ['inbox-count'], ['my-exit'],
  ['journeys'], ['journey'], ['exit-alerts']]
const KIN_KINDS = ['death', 'absconding']                  // 69: next of kin asked for at the start
const NO_NOTICE_PAY = ['death', 'absconding']

/* 69: next of kin (death: the F&F is paid to them; absconding: to reach the person) */
const KIN_FIELDS = [['name', 'Name', 120], ['relation', 'Relation', 60], ['phone', 'Phone', 30], ['email', 'Email', 120], ['address', 'Address', 300]]
const toKin = (k) => Object.fromEntries(KIN_FIELDS.map(([f]) => [f, k?.[f] || '']))
const kinBody = (k) => Object.fromEntries(KIN_FIELDS.map(([f]) => [f, k[f].trim() || null]))
const kinFilled = (k) => KIN_FIELDS.some(([f]) => k[f].trim())
// required: the card's form (the server needs a name or a phone); the start form may leave it all empty
function kinErrors(k, required) {
  const errs = checkForm(k, Object.fromEntries(KIN_FIELDS.map(([f, label, max]) => [f, f === 'email' ? { max, pattern: 'email' } : { max, label }])))
  if ((required || kinFilled(k)) && !k.name.trim() && !k.phone.trim()) errs.name = errs.name || 'Give at least a name or a phone number.'
  return errs
}

function KinFields({ prefix, value, onChange, errors, disabled }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {KIN_FIELDS.map(([f, label, max]) => {
        const id = `${prefix}-${f}`
        const common = { id, maxLength: max, value: value[f], disabled, 'data-testid': id, onChange: (e) => onChange(f, e.target.value), ...errProps(id, errors[f]) }
        return (
          <Field key={f} id={id} label={label} error={errors[f]} className={f === 'address' ? 'sm:col-span-2' : ''}>
            {f === 'address' ? <textarea rows={2} className="input" {...common} /> : (
              <input type={f === 'email' ? 'email' : f === 'phone' ? 'tel' : 'text'} className="input min-h-11 sm:min-h-0" autoComplete="off"
                dir={f === 'email' || f === 'phone' ? 'ltr' : undefined} {...common} />
            )}
          </Field>
        )
      })}
    </div>
  )
}

function useWide(query = '(min-width: 768px)') {
  const get = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(query).matches : true)
  const [wide, setWide] = useState(get)
  useEffect(() => {
    if (!window.matchMedia) return undefined
    const m = window.matchMedia(query)
    const on = () => setWide(m.matches)
    m.addEventListener?.('change', on)
    return () => m.removeEventListener?.('change', on)
  }, [query])
  return wide
}

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

// After an exit changed: the new view in the cache, everything that shows it refreshed
function useApply(id) {
  const qc = useQueryClient()
  return (data) => {
    if (data?.id) qc.setQueryData(['exit', String(id)], data)
    qc.invalidateQueries({ queryKey: ['exit', String(id)] })
    for (const key of REFRESH_KEYS) qc.invalidateQueries({ queryKey: key })
  }
}

/* ─────────────────────────────────────────────────────────────── HR: start an exit */

// Server (services/exits.py _check_last_day): not more than 60 days back; one spare day for time zones
const lastDayRule = () => ({ required: true, requiredText: 'Pick the last working day.', minDate: isoDaysFromToday(-61),
  minDateText: 'More than 60 days in the past: check the date' })
const START_RULES = () => ({
  employee_id: { required: true, requiredText: 'Choose the person.' },
  kind: { required: true, requiredText: 'Choose why they are leaving.' },
  last_day: lastDayRule(),
  reason: { max: 2000, label: 'Reason' },
  note: { max: 500, label: 'Note' },
  notice_pay_days: { number: true, integer: true, minNum: 0, maxNum: 365 },
})
const START_SHOWN = ['employee_id', 'kind', 'last_day', 'reason', 'note', 'confidential', 'notice_pay_days']

function StartExit({ prefill, labels, kinds, onCancel }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const people = usePeople(true)
  const [f, setF] = useState({ employee_id: '', kind: '', last_day: '', reason: '', note: '', confidential: false, notice_pay_days: '' })
  const [kin, setKin] = useState(() => toKin(null))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => {
    if (prefill) setF((o) => ({ ...o, employee_id: String(prefill.employee_id || ''), kind: prefill.kind || o.kind, reason: prefill.reason || o.reason }))
    setErrors({})
    setError('')
    firstRef.current?.focus()
  }, [prefill])
  const set = (k) => (e) => { setF((o) => ({ ...o, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined, employee_id: k === 'employee_id' ? undefined : er.employee_id })) }
  const secret = CONFIDENTIAL_KINDS.includes(f.kind)
  const askKin = KIN_KINDS.includes(f.kind)
  const noticePay = !NO_NOTICE_PAY.includes(f.kind)
  const kinErrs = Object.fromEntries(KIN_FIELDS.map(([k]) => [k, errors[`next_of_kin.${k}`]]))
  const start = useMutation({
    mutationFn: (body) => api.post('/api/exits', body).then((r) => r.data),
    onSuccess: (data) => {
      const who = data?.employee?.name || 'them'
      toast.success(data?.hidden ? `Confidential exit started for ${who}: only HR sees it until you release it`
        : `Exit started for ${who}: ${lastDayText(data).toLowerCase()}`)
      for (const key of REFRESH_KEYS) qc.invalidateQueries({ queryKey: key })
      if (data?.id) navigate(`/exits/${data.id}`)
    },
    onError: (e) => {
      const r = splitErrors(e, (k) => START_SHOWN.includes(k) || k.startsWith('next_of_kin.'), 'Could not start the exit')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, START_RULES())
    if (askKin) for (const [k, m] of Object.entries(kinErrors(kin, false))) errs[`next_of_kin.${k}`] = m
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    start.mutate({
      employee_id: Number(f.employee_id), kind: f.kind, last_day: f.last_day,
      reason: f.reason.trim() || null, note: f.kind === 'death' ? null : f.note.trim() || null,
      confidential: secret && f.confidential,
      // §79: empty: the server's default (a Jamaican redundancy: the law's notice; otherwise none)
      notice_pay_days: !noticePay ? 0 : String(f.notice_pay_days).trim() === '' ? null : Number(f.notice_pay_days),
      next_of_kin: askKin && kinFilled(kin) ? kinBody(kin) : null,
    })
  }
  const choices = kinds.filter((k) => k !== 'resignation')
  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate data-testid="ex-start-form" aria-labelledby="ex-start-title">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 id="ex-start-title" className="section-title mb-0">Start an Exit</h2>
          <p className="text-xs text-slate-500 mt-0.5">For a termination, redundancy, end of contract, absconding, retirement, death or not confirmed. It is approved straight away and the clearance checklist starts. Resignations come from the employee.</p>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the start form" onClick={onCancel}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="sm:col-span-2">
          <label htmlFor="ex-employee" className="label label-req">Who is leaving</label>
          <select id="ex-employee" ref={firstRef} className="input min-h-11 sm:min-h-0" value={f.employee_id} onChange={set('employee_id')}
            disabled={people.isLoading || start.isPending} {...errProps('ex-employee', errors.employee_id)}>
            <option value="">{people.isLoading ? 'Loading people…' : 'Choose a person'}</option>
            {(people.data || []).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}{p.designation ? ` · ${p.designation}` : ''}</option>)}
          </select>
          <FieldError id="ex-employee-error" text={errors.employee_id} />
          {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the list of people" testId="ex-employee-load-error" />}
        </div>
        <div>
          <label htmlFor="ex-kind" className="label label-req">Kind of Exit</label>
          <select id="ex-kind" className="input min-h-11 sm:min-h-0" value={f.kind} onChange={set('kind')} disabled={start.isPending} {...errProps('ex-kind', errors.kind)}>
            <option value="">Choose…</option>
            {choices.map((k) => <option key={k} value={k}>{labels.kinds[k] || k}</option>)}
          </select>
          <FieldError id="ex-kind-error" text={errors.kind} />
        </div>
        <div>
          <label htmlFor="ex-last-day" className="label label-req">Last Working Day</label>
          <input id="ex-last-day" type="date" className="input min-h-11 sm:min-h-0" min={isoDaysFromToday(-61)} value={f.last_day} onChange={set('last_day')} disabled={start.isPending}
            {...errProps('ex-last-day', errors.last_day)} />
          <FieldError id="ex-last-day-error" text={errors.last_day} />
          {f.last_day && f.last_day < todayIso() && !errors.last_day && <p className="text-xs text-amber-700 mt-1">That day is in the past: access ends straight after approval.</p>}
        </div>
        {secret && (
          <div className="sm:col-span-2 rounded-lg border border-slate-200 p-3">
            <label htmlFor="ex-confidential" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
              <input id="ex-confidential" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={f.confidential}
                disabled={start.isPending} data-testid="exit-confidential" aria-invalid={errors.confidential ? true : undefined}
                aria-describedby={`ex-confidential-help${errors.confidential ? ' ex-confidential-error' : ''}`}
                onChange={(e) => { const on = e.target.checked; setF((o) => ({ ...o, confidential: on })); setErrors((er) => ({ ...er, confidential: undefined })) }} />
              <span>
                <span className="font-medium inline-flex items-center gap-1.5"><Lock size={14} aria-hidden="true" /> Keep Confidential</span>
                <span id="ex-confidential-help" className="block text-xs text-slate-500 mt-0.5">Only HR sees this exit until you release it. Security and IT steps start now; the person, their manager and their profile hear nothing until then.</span>
              </span>
            </label>
            <FieldError id="ex-confidential-error" text={errors.confidential} />
          </div>
        )}
        {noticePay && (
          <div>
            <label htmlFor="ex-notice-pay" className="label">Notice Pay in Lieu (Days) <span className="font-normal text-slate-400">(optional)</span></label>
            <input id="ex-notice-pay" type="number" inputMode="numeric" min={0} max={365} step={1} className="input min-h-11 sm:min-h-0" dir="ltr"
              value={f.notice_pay_days} onChange={set('notice_pay_days')} disabled={start.isPending} data-testid="exit-notice-pay"
              aria-describedby={`ex-notice-pay-help${errors.notice_pay_days ? ' ex-notice-pay-error' : ''}`} aria-invalid={errors.notice_pay_days ? true : undefined} />
            <p id="ex-notice-pay-help" className="text-xs text-slate-400 mt-1">Days of pay instead of the notice; added to the full & final. Empty: none, except a Jamaican redundancy, which gets the notice the law sets for their service.</p>
            <FieldError id="ex-notice-pay-error" text={errors.notice_pay_days} />
          </div>
        )}
        <div className="sm:col-span-2">
          <label htmlFor="ex-reason" className="label">Reason <span className="font-normal text-slate-400">(optional; HR only)</span></label>
          <textarea id="ex-reason" rows={2} className="input" maxLength={2000} value={f.reason} onChange={set('reason')} disabled={start.isPending}
            placeholder="e.g. Contract ended on 30 Nov" {...errProps('ex-reason', errors.reason)} />
          <FieldError id="ex-reason-error" text={errors.reason} />
        </div>
        {f.kind !== 'death' && (
          <div className="sm:col-span-2">
            <label htmlFor="ex-note" className="label">Note to them <span className="font-normal text-slate-400">(optional)</span></label>
            <input id="ex-note" className="input min-h-11 sm:min-h-0" maxLength={500} value={f.note} onChange={set('note')} disabled={start.isPending}
              {...errProps('ex-note', errors.note)} />
            <FieldError id="ex-note-error" text={errors.note} />
          </div>
        )}
      </div>
      {askKin && (
        <fieldset className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid="exit-start-kin">
          <legend className="px-1 text-sm font-medium text-slate-800 flex items-center gap-1.5"><Contact size={15} aria-hidden="true" /> Next of Kin</legend>
          <p className="text-xs text-slate-500">
            {f.kind === 'death' ? 'The full & final is paid to them. ' : 'To reach the person, and where documents are posted. '}
            Optional: left empty, their emergency contact is used. You can change it on the exit page.
          </p>
          <KinFields prefix="exit-start-kin" value={kin} errors={kinErrs} disabled={start.isPending}
            onChange={(k, v) => { setKin((o) => ({ ...o, [k]: v })); setErrors((er) => ({ ...er, [`next_of_kin.${k}`]: undefined })) }} />
        </fieldset>
      )}
      <FormError text={error} testid="ex-start-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onCancel}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={start.isPending} data-testid="ex-start-submit">
          {start.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserMinus size={15} aria-hidden="true" />} {start.isPending ? 'Starting…' : 'Start Exit'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: exit settings */

// 69: a retirement age is 0 (none) or 45 to 80; a company's own may be empty (the default)
const AGE_TEXT = '0 (none) or 45 to 80'
const ageProblem = (v, required) => {
  if (String(v ?? '').trim() === '') return required ? AGE_TEXT : ''
  const n = Number(v)
  return Number.isInteger(n) && (n === 0 || (n >= 45 && n <= 80)) ? '' : AGE_TEXT
}
// §77: a company's funeral and welfare support on a death in service; empty or 0 = none (services/exits.py WELFARE_MAX)
const WELFARE_MAX = 10_000_000
const welfareProblem = (v) => (checkField(v, { number: true, minNum: 0, maxNum: WELFARE_MAX }) ? '0 (none) to 10,000,000' : '')
const SETTINGS_SHOWN = (k) => ['alumni_days', 'abandon_days', 'retirement_age'].includes(k)
  || ['notice_days.', 'retirement_ages.', 'retirement_ages_by_gender.', 'cover_months.', 'welfare_amounts.'].some((p) => k.startsWith(p))
// §79: a company's retirement age may differ for men and women (services/exits.py GENDERS)
const GENDER_AGES = [['male', 'Men'], ['female', 'Women']]

function ExitSettings({ onClose, kinds, labels }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['exit-settings'], queryFn: () => api.get('/api/exits/settings').then((r) => r.data) })
  const ents = useEntities()
  const [notice, setNotice] = useState(null)
  const [alumni, setAlumni] = useState('')
  const [abandon, setAbandon] = useState('')
  const [retire, setRetire] = useState('')
  const [ages, setAges] = useState({})
  const [genderAges, setGenderAges] = useState({})
  const [cover, setCover] = useState({})
  const [welfare, setWelfare] = useState({})
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const boxRef = useRef(null)
  useEffect(() => { boxRef.current?.scrollIntoView?.({ block: 'nearest' }) }, [])     // opened from the Alerts tab, further down
  useEffect(() => {
    if (!q.data) return
    setNotice(Object.fromEntries(NOTICE_COUNTRIES.map(([cc]) => [cc, String(q.data.notice_days?.[cc] ?? '')])))
    setAlumni(String(q.data.alumni_days ?? ''))
    setAbandon(String(q.data.abandon_days ?? ''))
    setRetire(String(q.data.retirement_age ?? ''))
    setAges(Object.fromEntries(Object.entries(q.data.retirement_ages || {}).map(([k, v]) => [k, String(v)])))
    setGenderAges(Object.fromEntries(Object.entries(q.data.retirement_ages_by_gender || {})
      .map(([k, v]) => [k, Object.fromEntries(Object.entries(v || {}).map(([g, n]) => [g, String(n)]))])))
    setCover({})
    setWelfare(Object.fromEntries(Object.entries(q.data.welfare_amounts || {}).map(([k, v]) => [k, String(v)])))
  }, [q.data])
  const coverOf = (k) => cover[k] ?? String(q.data?.cover_months?.[k] ?? 0)
  const companies = ents.data || []
  // one company and no company age saved: the default says it all
  const perCompany = companies.length > 1 || Object.keys(q.data?.retirement_ages || {}).length > 0
  const clear = (k) => setErrors((er) => ({ ...er, [k]: undefined }))
  const save = useMutation({
    mutationFn: (body) => api.put('/api/exits/settings', body).then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['exit-settings'], data); setErrors({}); setError(''); toast.success('Exit settings saved') },
    onError: (e) => {
      const r = splitErrors(e, SETTINGS_SHOWN, 'Could not save the exit settings')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    // Server clamps notice to 0..180 and alumni to 0..1095 (services/exits.py); 69: absent days 0..30, cover 0..24 months
    const days = (max, text) => ({ required: true, requiredText: text, number: true, integer: true, minNum: 0, maxNum: max })
    const rules = { alumni_days: days(1095, '0 to 1095 days (3 years)'), abandon_days: days(30, '0 (off) to 30 working days') }
    for (const [cc] of NOTICE_COUNTRIES) rules[`notice_days.${cc}`] = days(180, '0 to 180 days')
    for (const k of kinds) rules[`cover_months.${k}`] = days(24, '0 to 24 months')
    const errs = checkForm({
      alumni_days: alumni, abandon_days: abandon,
      ...Object.fromEntries(NOTICE_COUNTRIES.map(([cc]) => [`notice_days.${cc}`, notice[cc]])),
      ...Object.fromEntries(kinds.map((k) => [`cover_months.${k}`, coverOf(k)])),
    }, rules)
    const age = ageProblem(retire, true)
    if (age) errs.retirement_age = age
    if (perCompany) for (const c of companies) { const m = ageProblem(ages[c.id], false); if (m) errs[`retirement_ages.${c.id}`] = m }
    for (const c of companies) {
      for (const [g] of GENDER_AGES) { const m = ageProblem(genderAges[c.id]?.[g], false); if (m) errs[`retirement_ages_by_gender.${c.id}.${g}`] = m }
    }
    for (const c of companies) { const m = welfareProblem(welfare[c.id]); if (m) errs[`welfare_amounts.${c.id}`] = m }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const blank = (v) => String(v ?? '').trim() === ''
    save.mutate({
      notice_days: Object.fromEntries(NOTICE_COUNTRIES.map(([cc]) => [cc, Number(notice[cc])])), alumni_days: Number(alumni),
      abandon_days: Number(abandon), retirement_age: Number(retire),
      cover_months: Object.fromEntries(kinds.map((k) => [k, Number(coverOf(k))])),
      // only when the companies loaded: never wipe what is saved
      ...(perCompany ? { retirement_ages: Object.fromEntries(companies.map((c) => [String(c.id), blank(ages[c.id]) ? null : Number(ages[c.id])])) } : {}),
      ...(companies.length ? {
        retirement_ages_by_gender: Object.fromEntries(companies.map((c) => [String(c.id),
          Object.fromEntries(GENDER_AGES.map(([g]) => [g, blank(genderAges[c.id]?.[g]) ? null : Number(genderAges[c.id][g])]))])),
      } : {}),
      ...(companies.length ? { welfare_amounts: Object.fromEntries(companies.map((c) => [String(c.id), blank(welfare[c.id]) ? null : Number(welfare[c.id])])) } : {}),
    })
  }
  return (
    <section ref={boxRef} className="card p-4 space-y-4 scroll-mt-4" data-testid="ex-settings" aria-labelledby="ex-settings-title">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 id="ex-settings-title" className="section-title mb-0">Exit Settings</h2>
          <p className="text-xs text-slate-500 mt-0.5">The notice period after confirmation, by country (during probation the probation policy's notice applies). Alumni: how long a former employee can still sign in to download payslips and letters. Then the alerts for HR and the health cover after an exit.</p>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the exit settings" onClick={onClose}><X size={16} /></button>
      </div>
      {q.isLoading || (!notice && !q.isError) ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the exit settings" testId="ex-settings-load-error" />
      ) : (
        <form className="space-y-4" onSubmit={submit} noValidate>
          <fieldset>
            <legend className="text-xs font-medium text-slate-600 mb-2">Notice period (days)</legend>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
              {NOTICE_COUNTRIES.map(([cc, name]) => {
                const k = `notice_days.${cc}`
                return (
                  <div key={cc}>
                    <label htmlFor={`ex-notice-${cc}`} className="label">{name}</label>
                    <input id={`ex-notice-${cc}`} type="number" inputMode="numeric" min={0} max={180} step={1} className="input min-h-11 sm:min-h-0" dir="ltr"
                      value={notice[cc]} disabled={save.isPending}
                      onChange={(e) => { const v = e.target.value; setNotice((n) => ({ ...n, [cc]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }}
                      {...errProps(`ex-notice-${cc}`, errors[k])} />
                    <FieldError id={`ex-notice-${cc}-error`} text={errors[k]} />
                  </div>
                )
              })}
            </div>
          </fieldset>
          <div className="max-w-xs">
            <label htmlFor="ex-alumni-days" className="label">Alumni Access (days after the last day)</label>
            <input id="ex-alumni-days" type="number" inputMode="numeric" min={0} max={1095} step={1} className="input min-h-11 sm:min-h-0" dir="ltr"
              value={alumni} disabled={save.isPending} onChange={(e) => { setAlumni(e.target.value); setErrors((er) => ({ ...er, alumni_days: undefined })) }}
              {...errProps('ex-alumni-days', errors.alumni_days)} />
            <FieldError id="ex-alumni-days-error" text={errors.alumni_days} />
            <p className="text-xs text-slate-400 mt-1">365 = a year. 0 = no sign-in after the last day.</p>
          </div>
          <fieldset className="space-y-3" data-testid="ex-settings-alerts">
            <legend className="text-xs font-medium text-slate-600 mb-2">Alerts for HR</legend>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="ex-abandon-days" className="label">Alert After Absent Working Days</label>
                <input id="ex-abandon-days" type="number" inputMode="numeric" min={0} max={30} step={1} className="input min-h-11 sm:min-h-0 sm:max-w-[10rem]" dir="ltr"
                  value={abandon} disabled={save.isPending} data-testid="ex-abandon-days"
                  onChange={(e) => { setAbandon(e.target.value); clear('abandon_days') }} {...errProps('ex-abandon-days', errors.abandon_days)} />
                <FieldError id="ex-abandon-days-error" text={errors.abandon_days} />
                <p className="text-xs text-slate-400 mt-1">Absent more working days than this in a row, with no leave: HR and the manager are told. 0 = off.</p>
              </div>
              <div>
                <label htmlFor="ex-retirement-age" className="label">Retirement Age</label>
                <input id="ex-retirement-age" type="number" inputMode="numeric" min={0} max={80} step={1} className="input min-h-11 sm:min-h-0 sm:max-w-[10rem]" dir="ltr"
                  value={retire} disabled={save.isPending} data-testid="ex-retirement-age"
                  onChange={(e) => { setRetire(e.target.value); clear('retirement_age') }} {...errProps('ex-retirement-age', errors.retirement_age)} />
                <FieldError id="ex-retirement-age-error" text={errors.retirement_age} />
                <p className="text-xs text-slate-400 mt-1">HR is asked to start the retirement 90 days before. 0 = no retirement age.</p>
              </div>
            </div>
            {ents.isError && <LoadError compact error={ents.error} onRetry={ents.refetch} retrying={ents.isFetching} fallback="Could not load the companies" testId="ex-settings-companies-error" />}
            {perCompany && companies.length > 0 && (
              <fieldset className="rounded-lg border border-slate-200 p-3" data-testid="ex-retirement-ages">
                <legend className="px-1 text-xs font-medium text-slate-600">Retirement Age by Company</legend>
                <p className="text-xs text-slate-400 mb-2">Empty: the age above. 0: no retirement age for that company.</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {companies.map((c) => {
                    const k = `retirement_ages.${c.id}`
                    const id = `ex-retirement-age-${c.id}`
                    return (
                      <div key={c.id} className="min-w-0">
                        <label htmlFor={id} className="label [overflow-wrap:anywhere]">{c.name}{c.country ? ` (${c.country})` : ''}</label>
                        <input id={id} type="number" inputMode="numeric" min={0} max={80} step={1} className="input min-h-11 sm:min-h-0" dir="ltr"
                          placeholder={retire ? `Default (${retire})` : 'Default'} value={ages[c.id] ?? ''} disabled={save.isPending} data-testid={id}
                          onChange={(e) => { const v = e.target.value; setAges((a) => ({ ...a, [c.id]: v })); clear(k) }} {...errProps(id, errors[k])} />
                        <FieldError id={`${id}-error`} text={errors[k]} />
                      </div>
                    )
                  })}
                </div>
              </fieldset>
            )}
            {companies.length > 0 && (
              <fieldset className="rounded-lg border border-slate-200 p-3" data-testid="ex-retirement-ages-gender">
                <legend className="px-1 text-xs font-medium text-slate-600">Retirement Age by Gender</legend>
                <p className="text-xs text-slate-500 mb-2">The age for men and for women at a company (for example 65 and 60). Empty: the company's age. 0: no retirement age.</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {companies.map((c) => (
                    <fieldset key={c.id} className="min-w-0">
                      <legend className="label [overflow-wrap:anywhere]">{c.name}{c.country ? ` (${c.country})` : ''}</legend>
                      <div className="grid grid-cols-2 gap-2">
                        {GENDER_AGES.map(([g, name]) => {
                          const k = `retirement_ages_by_gender.${c.id}.${g}`
                          const id = `ex-retirement-age-${c.id}-${g}`
                          const companyAge = String(ages[c.id] ?? '').trim() || retire
                          return (
                            <div key={g} className="min-w-0">
                              <label htmlFor={id} className="text-xs text-slate-600">{name}</label>
                              <input id={id} type="number" inputMode="numeric" min={0} max={80} step={1} className="input min-h-11 sm:min-h-0" dir="ltr"
                                placeholder={companyAge || ''} value={genderAges[c.id]?.[g] ?? ''} disabled={save.isPending} data-testid={id}
                                onChange={(e) => { const v = e.target.value; setGenderAges((a) => ({ ...a, [c.id]: { ...a[c.id], [g]: v } })); clear(k) }}
                                {...errProps(id, errors[k])} />
                              <FieldError id={`${id}-error`} text={errors[k]} />
                            </div>
                          )
                        })}
                      </div>
                    </fieldset>
                  ))}
                </div>
              </fieldset>
            )}
          </fieldset>
          {companies.length > 0 && (
            <fieldset className="rounded-lg border border-slate-200 p-3" data-testid="p11-ex-welfare">
              <legend className="px-1 text-xs font-medium text-slate-600">Funeral and Welfare Support by Company</legend>
              <p className="text-xs text-slate-500 mb-2">A death exit's F&F then gets this amount as an extra line, with the next of kin as payee. Empty or 0: none.</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {companies.map((c) => {
                  const k = `welfare_amounts.${c.id}`
                  const id = `p11-ex-welfare-${c.id}`
                  const cur = c.currency || 'INR'
                  const v = welfare[c.id] ?? ''
                  return (
                    <div key={c.id} className="min-w-0">
                      <label htmlFor={id} className="label [overflow-wrap:anywhere]">{c.name} ({cur})</label>
                      <input id={id} type="number" inputMode="decimal" min={0} max={WELFARE_MAX} step="any" className="input min-h-11 sm:min-h-0" dir="ltr"
                        placeholder="0" value={v} disabled={save.isPending} data-testid={id}
                        onChange={(e) => { const val = e.target.value; setWelfare((w) => ({ ...w, [c.id]: val })); clear(k) }} {...errProps(id, errors[k])} />
                      <FieldError id={`${id}-error`} text={errors[k]} />
                      {Number(v) > 0 && !errors[k] && <p className="text-xs text-slate-500 mt-1 tabular-nums" dir="ltr" data-testid={`${id}-shown`}>{money(Number(v), cur)}</p>}
                    </div>
                  )
                })}
              </div>
            </fieldset>
          )}
          <fieldset data-testid="ex-settings-cover">
            <legend className="text-xs font-medium text-slate-600 mb-1">Health Cover After Exit (Months)</legend>
            <p className="text-xs text-slate-400 mb-2">Health plans run on this many months after the last day; the company carries the premium. 0 = they end on the last day.</p>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
              {kinds.map((kind) => {
                const k = `cover_months.${kind}`
                const id = `ex-cover-${kind}`
                return (
                  <div key={kind} className="min-w-0">
                    <label htmlFor={id} className="label [overflow-wrap:anywhere]">{labels.kinds[kind] || kind}</label>
                    <input id={id} type="number" inputMode="numeric" min={0} max={24} step={1} className="input min-h-11 sm:min-h-0" dir="ltr"
                      value={coverOf(kind)} disabled={save.isPending} data-testid={id}
                      onChange={(e) => { const v = e.target.value; setCover((c) => ({ ...c, [kind]: v })); clear(k) }} {...errProps(id, errors[k])} />
                    <FieldError id={`${id}-error`} text={errors[k]} />
                  </div>
                )
              })}
            </div>
          </fieldset>
          <FormError text={error} testid="ex-settings-error" />
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose}>Close</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="ex-settings-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Settings'}
            </button>
          </div>
        </form>
      )}
      {q.data && <ExitDetailSettings />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: on notice, no exit yet */

function Suggestions({ onStart, labels }) {
  const q = useQuery({ queryKey: ['exit-suggestions'], queryFn: () => api.get('/api/exits/suggestions').then((r) => r.data) })
  if (q.isLoading) return null
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the people on notice" testId="ex-suggestions-load-error" />
  const rows = q.data || []
  if (!rows.length) return null
  return (
    <section className="card p-4 border-amber-200 bg-amber-50/40" data-testid="ex-suggestions" aria-labelledby="ex-sugg-title">
      <h2 id="ex-sugg-title" className="section-title mb-1">On Notice, No Exit Yet</h2>
      <p className="text-xs text-slate-600 mb-3">They are marked "on notice" (for example not confirmed after probation) but nobody has started their exit. Start it to agree the last day and run the clearance.</p>
      <ul className="divide-y divide-amber-100">
        {rows.map((s) => (
          <li key={s.employee_id} className="py-2 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`ex-suggestion-${s.employee_id}`}>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-slate-900 break-words">{s.name}{s.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-400" dir="ltr">#{s.employee_code}</span>}</p>
              <p className="text-xs text-slate-500">{s.reason || labels.kinds[s.kind] || s.kind}</p>
            </div>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" onClick={() => onStart(s)}
              data-testid={`ex-suggestion-start-${s.employee_id}`} aria-label={`Start exit for ${s.name}`}>
              <UserMinus size={15} aria-hidden="true" /> Start Exit
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: exit interview totals */

function Bar({ value, max, label, tone = 'bg-brand-500' }) {
  const pct = max ? Math.max(0, Math.min(100, (Number(value) / max) * 100)) : 0
  return (
    <div className="h-2 flex-1 rounded-full bg-slate-100 overflow-hidden" role="img" aria-label={label}>
      <div className={`h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
    </div>
  )
}

function InterviewSummary({ labels }) {
  const q = useQuery({ queryKey: ['exit-interview-summary'], queryFn: () => api.get('/api/exits/interviews/summary').then((r) => r.data) })
  const s = q.data
  const reasons = Object.entries(s?.reasons || {}).slice(0, 5)
  const top = reasons.length ? Math.max(...reasons.map(([, n]) => n)) : 0
  const back = s?.would_return || { yes: 0, no: 0 }
  return (
    <section className="card p-4 space-y-4" data-testid="ex-interview-summary" aria-labelledby="ex-ivs-title">
      <div>
        <h2 id="ex-ivs-title" className="section-title mb-0 flex items-center gap-2"><MessageSquare size={16} className="text-brand-600" aria-hidden="true" /> Exit Interviews</h2>
        <p className="text-xs text-slate-500 mt-0.5">Totals of every answer, anonymous ones included. Managers never see these.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the exit interview totals" testId="ex-ivs-load-error" />
      ) : !s?.responses ? (
        <EmptyState compact icon={MessageSquare} title="No Exit Interviews Yet" testid="ex-ivs-empty"
          text="People leaving fill one in on their exit page (it is optional)." />
      ) : (
        <>
          <p className="text-sm text-slate-700"><span className="text-2xl font-semibold text-slate-900 tabular-nums" data-testid="ex-ivs-responses">{s.responses}</span> {s.responses === 1 ? 'answer' : 'answers'}</p>
          {reasons.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1.5">Top Reasons</h3>
              <ul className="space-y-1.5" data-testid="ex-ivs-reasons">
                {reasons.map(([k, n]) => (
                  <li key={k} className="text-sm">
                    <div className="flex justify-between gap-2"><span className="text-slate-700 min-w-0 break-words">{labels.reasons[k] || k}</span><span className="tabular-nums text-slate-500">{n}</span></div>
                    <Bar value={n} max={top} label={`${labels.reasons[k] || k}: ${n}`} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1.5">Average Rating (1 to 5)</h3>
            <ul className="space-y-1.5" data-testid="ex-ivs-ratings">
              {RATING_KEYS.map((k) => {
                const v = s.average?.[k]
                const tone = v == null ? 'bg-slate-200' : v < 2.5 ? 'bg-red-500' : v < 3.5 ? 'bg-amber-500' : 'bg-emerald-500'
                return (
                  <li key={k} className="flex items-center gap-2 text-sm" data-testid={`ex-ivs-rating-${k}`}>
                    <span className="w-24 shrink-0 text-slate-700">{labels.ratings[k] || k}</span>
                    <Bar value={v || 0} max={5} tone={tone} label={`${labels.ratings[k] || k}: ${v == null ? 'no answers' : `${v} of 5`}`} />
                    <span className="w-9 text-end tabular-nums text-slate-600">{v == null ? '—' : Number(v).toFixed(1)}</span>
                  </li>
                )
              })}
            </ul>
          </div>
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1.5">Would Come Back</h3>
            <p className="text-sm text-slate-700" data-testid="ex-ivs-return">
              <span className="font-semibold text-emerald-700">{back.yes} yes</span> · <span className="font-semibold text-red-700">{back.no} no</span>
            </p>
          </div>
          <FormTotals sections={s.sections} />
        </>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the list */

function ClearanceText({ c, testid }) {
  if (!c) return null
  if (!c.journey_id) return <span className="text-xs text-slate-400" data-testid={testid}>No clearance yet</span>
  if (c.done) return <span className="text-xs font-medium text-emerald-700" data-testid={testid}>Clearance done</span>
  return <span className="text-xs text-slate-600" data-testid={testid}>Clearance: <b className="font-semibold text-amber-800">{c.open} open</b> of {c.total}</span>
}

// 69: a confidential exit not released yet (HR's list only)
function HiddenChip({ x }) {
  if (!x.hidden) return null
  return (
    <span className="chip bg-amber-50 text-amber-800" data-testid={`exit-hidden-${x.id}`}>
      <Lock size={11} aria-hidden="true" /> Confidential
    </span>
  )
}

function ExitCard({ x, labels }) {
  return (
    <li data-testid={`exit-${x.id}`}>
      <Link to={`/exits/${x.id}`} className="card block p-3 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 min-h-11">
        <div className="flex flex-wrap items-center gap-1.5">
          <p className="font-medium text-slate-900 me-auto min-w-0 break-words">{x.employee?.name}</p>
          <HiddenChip x={x} />
          {x.restricted && <RestrictedChip testid={`exit-restricted-${x.id}`} />}
          <ExitStatusBadge status={x.status} exit={x} testid={`exit-status-${x.id}`} />
        </div>
        <p className="text-xs text-slate-500 mt-0.5 break-words">
          {[x.employee?.designation, x.employee?.department].filter(Boolean).join(' · ')}
          {x.employee?.employee_code && <span className="ms-1.5 font-mono text-slate-400" dir="ltr">#{x.employee.employee_code}</span>}
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
          <ExitKindBadge kind={x.kind} labels={labels} />
          <span className="text-xs text-slate-700 inline-flex items-center gap-1" data-testid={`exit-day-${x.id}`}><CalendarDays size={12} aria-hidden="true" /> {lastDayText(x)}</span>
          <ClearanceText c={x.clearance} testid={`exit-clearance-${x.id}`} />
        </div>
      </Link>
    </li>
  )
}

function ExitTable({ rows, labels, showClearance }) {
  return (
    <div className="card overflow-x-auto" data-testid="exits-table">
      <table className="w-full min-w-full text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-500">
          <tr>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Person</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Kind</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Status</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Last Day</th>
            {showClearance && <th scope="col" className="px-4 py-2 text-start font-semibold">Clearance</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((x) => (
            <tr key={x.id} data-testid={`exit-${x.id}`} className="hover:bg-slate-50/60">
              <td className="px-4 py-2.5">
                <Link to={`/exits/${x.id}`} className="font-medium text-slate-900 hover:underline">{x.employee?.name}</Link>
                <p className="text-xs text-slate-500">
                  {[x.employee?.designation, x.employee?.department].filter(Boolean).join(' · ')}
                  {x.employee?.employee_code && <span className="ms-1.5 font-mono text-slate-400" dir="ltr">#{x.employee.employee_code}</span>}
                </p>
              </td>
              <td className="px-4 py-2.5"><ExitKindBadge kind={x.kind} labels={labels} /></td>
              <td className="px-4 py-2.5"><span className="inline-flex flex-wrap items-center gap-1.5"><ExitStatusBadge status={x.status} exit={x} testid={`exit-status-${x.id}`} /><HiddenChip x={x} />{x.restricted && <RestrictedChip testid={`exit-restricted-${x.id}`} />}</span></td>
              <td className="px-4 py-2.5 text-slate-700 whitespace-nowrap" data-testid={`exit-day-${x.id}`}>{lastDayText(x)}</td>
              {showClearance && <td className="px-4 py-2.5"><ClearanceText c={x.clearance} testid={`exit-clearance-${x.id}`} /></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── HR: alerts (69) */

const ALERT_STATUS = { open: 'Open', closed: 'Closed', started: 'Exit Started' }
const ALERT_FILTERS = [...Object.entries(ALERT_STATUS), ['all', 'All']]
const ALERT_KIND = { abandonment: ['Absent With No Word', 'bg-red-50 text-red-700'], retirement: ['Retirement Due', 'bg-brand-50 text-brand-700'] }
const alertsQuery = (status) => ({ queryKey: ['exit-alerts', status], queryFn: () => api.get('/api/exits/alerts', { params: { status } }).then((r) => r.data) })

function alertText(a) {
  return a.kind === 'abandonment'
    ? `Absent ${a.days} working day${a.days === 1 ? '' : 's'} since ${fmtDay(a.on_date)}`
    : `Reaches retirement age on ${fmtDay(a.on_date)}`
}

function AlertRow({ a, onStart, onClose }) {
  const e = a.employee || {}
  const c = e.emergency_contact
  const [kindText, tone] = ALERT_KIND[a.kind] || [a.kind, 'bg-slate-100 text-slate-700']
  const absent = a.kind === 'abandonment'
  return (
    <li className="p-3 sm:p-4 flex flex-col sm:flex-row sm:items-start gap-3" data-testid={`alert-row-${a.id}`}>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Link to={`/employees/${e.id}`} className="font-medium text-slate-900 hover:underline [overflow-wrap:anywhere]">{e.name}</Link>
          {e.employee_code && <span className="font-mono text-xs text-slate-500" dir="ltr">#{e.employee_code}</span>}
          <span className={`chip ${tone}`} data-testid={`alert-kind-${a.id}`}>{kindText}</span>
          {a.status !== 'open' && <span className="chip bg-slate-100 text-slate-700" data-testid={`alert-status-${a.id}`}>{ALERT_STATUS[a.status] || a.status}</span>}
        </div>
        {e.department && <p className="text-xs text-slate-500">{e.department}</p>}
        <p className="text-sm text-slate-800" data-testid={`alert-text-${a.id}`}>{alertText(a)}</p>
        {absent && (
          <p className="text-xs text-slate-600 [overflow-wrap:anywhere]" data-testid={`alert-contact-${a.id}`}>
            {c ? <>Emergency contact: <span className="font-medium text-slate-800">{c.name || '—'}</span>{c.relation ? ` (${c.relation})` : ''}
              {c.phone && <> · <a href={`tel:${c.phone}`} className="font-medium text-brand-700 underline" dir="ltr">{c.phone}</a></>}</>
              : 'No emergency contact on record.'}
          </p>
        )}
        {absent && <AlertConfirmations a={a} />}
        {a.status !== 'open' && a.close_reason && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{a.close_reason}</p>}
        {a.exit_id && (
          <Link to={`/exits/${a.exit_id}`} className="inline-flex items-center gap-1 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid={`alert-exit-${a.id}`}>
            <ExternalLink size={13} aria-hidden="true" /> Open the Exit
          </Link>
        )}
      </div>
      {a.status === 'open' && (
        <div className="flex flex-col sm:flex-row gap-2 shrink-0">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => onStart(a)} data-testid={`alert-start-${a.id}`}
            disabled={!confirmationsDone(a)} aria-describedby={confirmationsDone(a) ? undefined : `p14-exit-start-hint-${a.id}`}>
            <UserMinus size={15} aria-hidden="true" /> {absent ? 'Start Absconding Exit' : 'Start Retirement Exit'}
          </button>
          {!confirmationsDone(a) && <p id={`p14-exit-start-hint-${a.id}`} className="text-xs text-amber-800 sm:max-w-[12rem]" data-testid={`p14-exit-start-hint-${a.id}`}>Record the manager's and the next of kin's confirmation first.</p>}
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => onClose(a)} data-testid={`alert-close-${a.id}`}
            aria-label={`Close the alert for ${e.name}`}>
            <X size={15} aria-hidden="true" /> Close…
          </button>
        </div>
      )}
    </li>
  )
}

function ExitAlerts({ onSettings }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [status, setStatus] = useState('open')
  const [starting, setStarting] = useState(null)
  const [startError, setStartError] = useState('')
  const [closing, setClosing] = useState(null)
  const [reason, setReason] = useState('')
  const [closeError, setCloseError] = useState('')
  const [closeFormError, setCloseFormError] = useState('')
  const q = useQuery({ ...alertsQuery(status), placeholderData: (prev) => prev })
  const rows = q.data || []
  const refresh = () => { for (const key of REFRESH_KEYS) qc.invalidateQueries({ queryKey: key }) }
  const start = useMutation({
    mutationFn: (a) => api.post(`/api/exits/alerts/${a.id}/start`, {}).then((r) => r.data),
    onSuccess: (data, a) => {
      setStarting(null)
      refresh()
      toast.success(`${a.kind === 'abandonment' ? 'Absconding' : 'Retirement'} exit started for ${a.employee?.name || 'them'}`)
      if (data?.exit_id) navigate(`/exits/${data.exit_id}`)
    },
    onError: (e) => { const text = errorText(e, 'Could not start the exit'); setStartError(text); toast.error(text); refresh() },
  })
  const close = useMutation({
    mutationFn: ({ a, why }) => api.post(`/api/exits/alerts/${a.id}/close`, { reason: why }).then((r) => r.data),
    onSuccess: (_, { a }) => { setClosing(null); refresh(); toast.success(`Alert closed for ${a.employee?.name || 'them'}`) },
    onError: (e) => {
      const r = splitErrors(e, ['reason'], 'Could not close the alert')
      setCloseError(r.fields.reason || '')
      setCloseFormError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const openStart = (a) => { setStartError(''); setStarting(a) }
  const openClose = (a) => { setReason(''); setCloseError(''); setCloseFormError(''); setClosing(a) }
  const submitClose = (e) => {
    e.preventDefault()
    // AlertCloseIn: 3 to 300 characters
    const m = checkForm({ reason }, { reason: { required: true, requiredText: 'Say why it is closed.', min: 3, max: 300 } }).reason
    setCloseError(m || '')
    setCloseFormError('')
    if (m) { focusFirstError(); return }
    close.mutate({ a: closing, why: reason.trim() })
  }
  const absent = starting?.kind === 'abandonment'
  const who = starting?.employee?.name || 'them'
  return (
    <section className="space-y-3" data-testid="exit-alerts" aria-label="Alerts">
      <div className="flex flex-col sm:flex-row sm:items-end gap-3">
        <div className="flex-1 min-w-0">
          <p className="text-sm text-slate-600">People absent with no word, and retirements due in the next 90 days, checked once a day. An absence alert closes by itself when they punch in again.</p>
          <button type="button" className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0 sm:mt-1" onClick={onSettings} data-testid="alerts-settings">
            <Settings2 size={14} aria-hidden="true" /> Alert Rules in Exit Settings
          </button>
        </div>
        <div className="sm:w-48 shrink-0">
          <label htmlFor="alerts-status" className="sr-only">Show alerts</label>
          <select id="alerts-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="alerts-status">
            {ALERT_FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the alerts" testId="alerts-load-error" />
      ) : rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={status === 'open' ? CheckCircle2 : Bell} testid="alerts-empty"
            title={status === 'open' ? 'No Open Alerts' : 'No Alerts Here'}
            text={status === 'open' ? 'Nobody is absent with no word, and no retirement is due in the next 90 days.' : 'Try another status.'} />
        </div>
      ) : (
        <ul className={`card divide-y divide-slate-100 ${q.isFetching ? 'opacity-70' : ''}`} data-testid="alerts-list">
          {rows.map((a) => <AlertRow key={a.id} a={a} onStart={openStart} onClose={openClose} />)}
        </ul>
      )}
      {rows.length >= 300 && <p className="text-xs text-slate-500">Showing the latest 300.</p>}

      {starting && (
        <ConfirmDialog title={absent ? `Start an Absconding Exit for ${who}?` : `Start the Retirement Exit for ${who}?`}
          confirmLabel={absent ? 'Start Absconding Exit' : 'Start Retirement Exit'} busy={start.isPending}
          onConfirm={() => start.mutate(starting)} onClose={() => { if (!start.isPending) setStarting(null) }} testid="alert-start-confirm">
          <p>
            {absent ? `It is approved straight away with ${fmtDay(addDays(starting.on_date, -1))}, the day before the absence began, as the last working day. Relieving and experience letters are not given.`
              : `It is approved straight away with ${fmtDay(starting.on_date)} as the last working day.`}
            {' '}The clearance checklist starts, and you can change the last day on the exit page.
          </p>
          <FormError text={startError} testid="alert-start-error" />
        </ConfirmDialog>
      )}
      {closing && (
        <Modal title={`Close the Alert for ${closing.employee?.name || 'Them'}?`} onClose={() => { if (!close.isPending) setClosing(null) }} testid="alert-close-modal">
          <form className="space-y-2" noValidate onSubmit={submitClose}>
            <p className="text-sm text-slate-700">
              {closing.kind === 'abandonment' ? 'For example: you reached them and they are on sick leave. Nothing else changes.'
                : 'For example: they stay on past the retirement age, or the date of birth is wrong.'}
            </p>
            <label htmlFor="alert-close-reason" className="label label-req">Why</label>
            <input id="alert-close-reason" className="input min-h-11 sm:min-h-0" maxLength={300} value={reason} disabled={close.isPending}
              data-testid="alert-close-reason" onChange={(e) => { setReason(e.target.value); setCloseError('') }} {...errProps('alert-close-reason', closeError)} />
            <FieldError id="alert-close-reason-error" text={closeError} />
            <FormError text={closeFormError} testid="alert-close-error" />
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setClosing(null)} disabled={close.isPending}>Keep It Open</button>
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={close.isPending} data-testid="alert-close-save">
                {close.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Close Alert
              </button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  )
}

export default function Exits() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const wide = useWide()
  const lgUp = useWide('(min-width: 1024px)')        // the HR side column (suggestions, interview totals)
  const meta = useExitMeta()
  const { labels } = meta
  const [status, setStatus] = useState('open')
  const [kind, setKind] = useState('')
  const [q, setQ] = useState('')
  const term = useDebounced(q.trim())
  const [panel, setPanel] = useState(null)          // 'start' | 'settings'
  const [prefill, setPrefill] = useState(null)
  const [params, setParams] = useSearchParams()
  const tab = isHR && params.get('tab') === 'alerts' ? 'alerts' : 'list'
  const openAlerts = useQuery({ ...alertsQuery('open'), enabled: isHR })      // the count on the tab
  const alertCount = openAlerts.data?.length || 0
  const list = useQuery({
    queryKey: ['exits', { status, kind, q: term }],
    queryFn: () => api.get('/api/exits', { params: { status, kind: kind || undefined, q: term || undefined } }).then((r) => r.data),
    placeholderData: (prev) => prev,
    enabled: tab === 'list',
  })
  const rows = list.data || []
  const filtered = !!(term || kind || status !== 'open')
  const showClearance = rows.some((x) => x.clearance)
  const kindFilterId = isHR && panel === 'start' ? 'ex-kind-filter' : 'ex-kind'
  const startFor = (s) => { setPrefill({ ...s }); setPanel('start'); window.scrollTo?.({ top: 0, behavior: 'smooth' }) }

  return (
    <div className="space-y-4" data-testid="exits-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><DoorOpen size={22} className="text-brand-600" aria-hidden="true" /> Exits</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {isHR ? 'Resignations and other exits: the last day, clearance, full & final, letters and the end of access.'
              : 'Resignations from your team: acknowledge them and see the clearance. HR approves the last day.'}
          </p>
        </div>
        {isHR && (
          <div className="flex flex-col sm:flex-row gap-2 w-full sm:w-auto">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" aria-expanded={panel === 'settings'}
              onClick={() => setPanel((p) => (p === 'settings' ? null : 'settings'))} data-testid="ex-settings-open">
              <Settings2 size={15} aria-hidden="true" /> Exit Settings
            </button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" aria-expanded={panel === 'start'}
              onClick={() => { setPrefill(null); setPanel((p) => (p === 'start' ? null : 'start')) }} data-testid="ex-start-open">
              <Plus size={15} aria-hidden="true" /> Start an Exit
            </button>
          </div>
        )}
      </div>

      {isHR && panel === 'start' && <StartExit prefill={prefill} labels={labels} kinds={meta.kinds} onCancel={() => { setPanel(null); setPrefill(null) }} />}
      {isHR && panel === 'settings' && <ExitSettings onClose={() => setPanel(null)} kinds={meta.kinds} labels={labels} />}

      {isHR && (
        <Tabs label="Exits" value={tab} onChange={(k) => setParams(k === 'alerts' ? { tab: 'alerts' } : {})} tabs={[
          { id: 'list', label: 'Exits', icon: DoorOpen, testid: 'exits-tab-list' },
          { id: 'alerts', label: 'Alerts', icon: Bell, testid: 'exits-tab-alerts', badge: alertCount > 0 && (
            <><span className="rounded-full bg-amber-100 px-1.5 text-[11px] font-semibold tabular-nums text-amber-900" aria-hidden="true" data-testid="exits-alerts-badge">{alertCount}</span>
              <span className="sr-only">({alertCount} open)</span></>
          ) },
        ]} />
      )}

      {tab === 'alerts' ? <ExitAlerts onSettings={() => setPanel('settings')} /> : (
      <div className={isHR ? 'grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_20rem] gap-4 items-start' : 'space-y-4'}>
        <div className="space-y-3 min-w-0">
          {isHR && !lgUp && <Suggestions onStart={startFor} labels={labels} />}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1fr_auto_auto] gap-2" role="search">
            <div className="relative sm:col-span-2 lg:col-span-1">
              <label htmlFor="ex-search" className="sr-only">Search by name or employee code</label>
              <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
              <input id="ex-search" type="search" className="input ps-9 min-h-11 sm:min-h-0" placeholder="Search by name or code" maxLength={60}
                value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div>
              <label htmlFor="ex-status" className="sr-only">Status</label>
              <select id="ex-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)}>
                {STATUS_FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
            <div>
              {/* #ex-kind is the filter; while the start form (which has its own #ex-kind) is open, this one steps aside */}
              <label htmlFor={kindFilterId} className="sr-only">Kind of Exit</label>
              <select id={kindFilterId} className="input min-h-11 sm:min-h-0" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">Every kind</option>
                {meta.kinds.map((k) => <option key={k} value={k}>{labels.kinds[k] || k}</option>)}
              </select>
            </div>
          </div>

          {list.isLoading ? <LoadingSpinner /> : list.isError ? (
            <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the exits" testId="exits-load-error" />
          ) : rows.length === 0 ? (
            <div className="card">
              <EmptyState icon={filtered ? Search : CheckCircle2} testid="exits-empty"
                title={filtered ? 'No Exits Match' : 'No One Is Leaving Right Now'}
                text={filtered ? 'Try another search, status or kind.' : isHR ? 'Resignations show up here as people send them. For anything else, start an exit.'
                  : 'When someone in your team resigns, it shows up here and in your Inbox.'}
                action={isHR && !filtered && panel !== 'start' ? (
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setPrefill(null); setPanel('start') }}>
                    <Plus size={15} aria-hidden="true" /> Start an Exit
                  </button>
                ) : null} />
            </div>
          ) : wide ? (
            <div className={list.isFetching ? 'opacity-70' : ''}><ExitTable rows={rows} labels={labels} showClearance={showClearance} /></div>
          ) : (
            <ul className={`space-y-2 ${list.isFetching ? 'opacity-70' : ''}`} data-testid="exits-cards">
              {rows.map((x) => <ExitCard key={x.id} x={x} labels={labels} />)}
            </ul>
          )}
          {rows.length >= 300 && <p className="text-xs text-slate-500">Showing the latest 300. Narrow the search to see the rest.</p>}
        </div>
        {isHR && (
          <aside className="space-y-4 min-w-0">
            {lgUp && <Suggestions onStart={startFor} labels={labels} />}
            <InterviewSummary labels={labels} />
          </aside>
        )}
      </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /exits/:id: actions */

function AckForm({ x }) {
  const apply = useApply(x.id)
  const [note, setNote] = useState('')
  const [day, setDay] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const ack = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/acknowledge`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success('Acknowledged. HR approves the last day next.') },
    onError: (e) => { const r = splitErrors(e, ['note', 'proposed_last_day'], 'Could not acknowledge it'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ note, proposed_last_day: day }, {
      note: { max: 500, label: 'Note' },
      proposed_last_day: { minDate: todayIso(), minDateText: "The last day can't be in the past." },
    })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    ack.mutate({ note: note.trim() || null, proposed_last_day: day || null })
  }
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" onSubmit={submit} noValidate data-testid="ex-ack-form" aria-labelledby="ex-ack-title">
      <div>
        <h3 id="ex-ack-title" className="text-sm font-semibold text-slate-900">Acknowledge the Resignation</h3>
        <p className="text-xs text-slate-500">{x.employee?.name} asked for {fmtDay(x.requested_last_day)} as the last day. You can propose another day; HR decides.</p>
      </div>
      <div>
        <label htmlFor="ex-ack-note" className="label">Note for HR <span className="font-normal text-slate-400">(optional)</span></label>
        <input id="ex-ack-note" className="input min-h-11 sm:min-h-0" maxLength={500} value={note} disabled={ack.isPending}
          placeholder="e.g. Tried to retain; handover to Ravi" onChange={(e) => { setNote(e.target.value); setErrors((er) => ({ ...er, note: undefined })) }} {...errProps('ex-ack-note', errors.note)} />
        <FieldError id="ex-ack-note-error" text={errors.note} />
      </div>
      <div className="max-w-xs">
        <label htmlFor="ex-ack-day" className="label">Propose Another Last Day <span className="font-normal text-slate-400">(optional)</span></label>
        <input id="ex-ack-day" type="date" className="input min-h-11 sm:min-h-0" min={todayIso()} value={day} disabled={ack.isPending}
          onChange={(e) => { setDay(e.target.value); setErrors((er) => ({ ...er, proposed_last_day: undefined })) }} {...errProps('ex-ack-day', errors.proposed_last_day)} />
        <FieldError id="ex-ack-day-error" text={errors.proposed_last_day} />
      </div>
      <FormError text={error} testid="ex-ack-error" />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={ack.isPending} data-testid="ex-ack-submit">
        {ack.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Acknowledge
      </button>
    </form>
  )
}

// "N days short of the notice": waive them or recover them in F&F (only resignations have an earliest day)
function shortBy(x, day) {
  if (x.kind !== 'resignation' || !x.earliest_last_day || !day) return 0
  return Math.max(0, daysBetween(day, x.earliest_last_day))
}

function ShortfallChoice({ n, value, onChange, error, prefix, disabled }) {
  if (!n) return null
  return (
    <fieldset className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 space-y-2" {...(error ? { 'aria-describedby': `${prefix}-error` } : {})}>
      <legend className="sr-only">What happens to the shortfall</legend>
      <p className="text-sm font-medium text-amber-900 flex items-start gap-1.5" data-testid={`${prefix}-hint`}>
        <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {n} day{n === 1 ? '' : 's'} short of the notice
      </p>
      <div className="flex flex-col sm:flex-row gap-2">
        {[['waived', 'Waive them'], ['recovered', 'Recover them in F&F (a buyout)']].map(([v, l]) => (
          <label key={v} htmlFor={`${prefix}-${v}`} className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm cursor-pointer min-h-11 sm:min-h-0 ${value === v ? 'border-brand-500 bg-white' : 'border-slate-200 bg-white/70'}`}>
            <input type="radio" id={`${prefix}-${v}`} name={prefix} value={v} checked={value === v} disabled={disabled}
              onChange={() => onChange(v)} className="text-brand-600" />
            {l}
          </label>
        ))}
      </div>
      <FieldError id={`${prefix}-error`} text={error} />
    </fieldset>
  )
}

function ApproveForm({ x }) {
  const apply = useApply(x.id)
  const [day, setDay] = useState(x.manager_last_day || x.requested_last_day || x.earliest_last_day || '')
  const [shortfall, setShortfall] = useState('')
  const [note, setNote] = useState('')
  const [reportsTo, setReportsTo] = useState('')   // 37 B4: blank = the leaver's own manager
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const n = shortBy(x, day)
  const approve = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/approve`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(`Approved: last day ${fmtDay(data?.last_day || day)}`) },
    onError: (e) => { const r = splitErrors(e, ['last_day', 'shortfall', 'note', 'reports_to_id'], 'Could not approve it'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ last_day: day, note }, { last_day: lastDayRule(), note: { max: 500, label: 'Note' } })
    if (n && !shortfall) errs.shortfall = 'Choose: waive them, or recover them in F&F.'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    approve.mutate({ last_day: day, shortfall: n ? shortfall : 'none', note: note.trim() || null,
      reports_to_id: reportsTo ? Number(reportsTo) : null })
  }
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" onSubmit={submit} noValidate data-testid="ex-approve-form" aria-labelledby="ex-approve-title">
      <div>
        <h3 id="ex-approve-title" className="text-sm font-semibold text-slate-900">Approve and Set the Last Day</h3>
        <p className="text-xs text-slate-500">
          {x.manager_last_day ? `The manager proposes ${fmtDay(x.manager_last_day)}. ` : x.status === 'requested' ? 'The manager has not acknowledged it yet; you can approve it anyway. ' : ''}
          They become "on notice" and the clearance checklist starts.
        </p>
      </div>
      <div className="max-w-xs">
        <label htmlFor="ex-approve-day" className="label label-req">Last Working Day</label>
        <input id="ex-approve-day" type="date" className="input min-h-11 sm:min-h-0" min={isoDaysFromToday(-61)} value={day} disabled={approve.isPending}
          onChange={(e) => { setDay(e.target.value); setErrors((er) => ({ ...er, last_day: undefined, shortfall: undefined })) }} {...errProps('ex-approve-day', errors.last_day)} />
        <FieldError id="ex-approve-day-error" text={errors.last_day} />
        {day && day < todayIso() && !errors.last_day && <p className="text-xs text-amber-700 mt-1" data-testid="ex-approve-past">That day is in the past: access ends straight after approval.</p>}
        {x.earliest_last_day && x.kind === 'resignation' && <p className="text-xs text-slate-400 mt-1">Earliest by the notice: {fmtDay(x.earliest_last_day)}</p>}
      </div>
      <ShortfallChoice n={n} value={shortfall} onChange={(v) => { setShortfall(v); setErrors((er) => ({ ...er, shortfall: undefined })) }}
        error={errors.shortfall} prefix="ex-shortfall" disabled={approve.isPending} />
      <div className="max-w-xs">
        <label htmlFor="ex-approve-reports-to" className="label">Their Direct Reports Move To <span className="font-normal text-slate-400">(at the end)</span></label>
        <EmployeePick id="ex-approve-reports-to" value={reportsTo} onChange={(e) => setReportsTo(e.target.value)}
          placeholder={x.manager?.name ? `${x.manager.name} (their manager)` : 'Their own manager'} exclude={x.employee?.id}
          testid="ex-approve-reports-to" disabled={approve.isPending} />
        <FieldError id="ex-approve-reports-to-error" text={errors.reports_to_id} />
      </div>
      <div>
        <label htmlFor="ex-approve-note" className="label">Note to them <span className="font-normal text-slate-400">(optional)</span></label>
        <input id="ex-approve-note" className="input min-h-11 sm:min-h-0" maxLength={500} value={note} disabled={approve.isPending}
          onChange={(e) => { setNote(e.target.value); setErrors((er) => ({ ...er, note: undefined })) }} {...errProps('ex-approve-note', errors.note)} />
        <FieldError id="ex-approve-note-error" text={errors.note} />
      </div>
      <FormError text={error} testid="ex-approve-error" />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={approve.isPending} data-testid="ex-approve-submit">
        {approve.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {approve.isPending ? 'Approving…' : 'Approve'}
      </button>
    </form>
  )
}

function WithdrawForm({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const withdraw = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/withdraw`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success('Withdrawn: they stay on') },
    onError: (e) => { const text = errorText(e, 'Could not withdraw it'); setError(fieldErrors(e).note || text); toast.error(text) },
  })
  return (
    <>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="ex-withdraw-open" onClick={() => { setError(''); setOpen(true) }}>
        <Undo2 size={15} aria-hidden="true" /> Withdraw…
      </button>
      {open && (
        <Modal title={`Withdraw ${x.kind === 'resignation' ? 'the Resignation' : 'This Exit'}?`} onClose={() => setOpen(false)}>
          <form className="space-y-2" data-testid="ex-withdraw-form" noValidate
            onSubmit={(e) => { e.preventDefault(); setError(''); withdraw.mutate({ note: note.trim() || null }) }}>
            <p className="text-sm text-slate-800">Withdraw {x.kind === 'resignation' ? 'the resignation' : 'this exit'}? {x.employee?.name} stays on as before; their manager and HR are told.</p>
            <label htmlFor="ex-withdraw-note" className="label">Why <span className="font-normal text-slate-400">(optional)</span></label>
            <input id="ex-withdraw-note" className="input min-h-11 sm:min-h-0" maxLength={300} value={note} disabled={withdraw.isPending}
              placeholder="e.g. Agreed to stay after a talk" onChange={(e) => { setNote(e.target.value); setError('') }}
              {...errProps('ex-withdraw-note', error)} />
            <FieldError id="ex-withdraw-note-error" text={error} />
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>Keep It</button>
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={withdraw.isPending} data-testid="ex-withdraw-confirm">
                {withdraw.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} Withdraw It
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}

/* Roadmap 21: an approved exit called off (a counter-offer accepted), before the access ends */
function CancelExitForm({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const cancel = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/cancel`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success('Exit cancelled: they stay') },
    onError: (e) => { const text = errorText(e, 'Could not cancel it'); setError(fieldErrors(e).reason || text); toast.error(text) },
  })
  return (
    <>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="ex-cancel-open" onClick={() => { setError(''); setOpen(true) }}>
        <Undo2 size={15} aria-hidden="true" /> Cancel Exit…
      </button>
      {open && (
        <Modal title="Cancel the Exit?" onClose={() => { if (!cancel.isPending) setOpen(false) }}>
    <form className="space-y-2" data-testid="ex-cancel-form" noValidate
      onSubmit={(e) => {
        e.preventDefault()
        // CancelIn: reason 3 to 300 characters
        const m = checkForm({ reason }, { reason: { required: true, requiredText: 'Say why they stay.', min: 3, max: 300 } }).reason
        setError(m || '')
        if (m) { focusFirstError(); return }
        cancel.mutate({ reason: reason.trim() })
      }}>
      <p className="text-sm text-slate-700">They stay: the last working day is removed and the clearance tasks are closed.</p>
      <label htmlFor="ex-cancel-reason" className="label label-req">Why</label>
      <input id="ex-cancel-reason" className="input min-h-11 sm:min-h-0" maxLength={300} value={reason} disabled={cancel.isPending}
        onChange={(e) => { setReason(e.target.value); setError('') }} placeholder="e.g. Accepted the counter-offer" {...errProps('ex-cancel-reason', error)} />
      <FieldError id="ex-cancel-reason-error" text={error} />
      <div className="flex flex-col-reverse sm:flex-row gap-2 sm:justify-end pt-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)} disabled={cancel.isPending}>Keep the Exit</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={cancel.isPending} data-testid="ex-cancel-confirm">
          {cancel.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} Cancel the Exit
        </button>
      </div>
    </form>
        </Modal>
      )}
    </>
  )
}

function LastDayForm({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [day, setDay] = useState(x.last_day || '')
  const [shortfall, setShortfall] = useState(x.shortfall === 'waived' || x.shortfall === 'recovered' ? x.shortfall : '')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => { if (!open) { setDay(x.last_day || ''); setErrors({}); setError('') } }, [open, x.last_day])
  const n = shortBy(x, day)
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/${x.id}/last-day`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success(`Last day moved to ${fmtDay(data?.last_day || day)}; the clearance moved with it`) },
    onError: (e) => { const r = splitErrors(e, ['last_day', 'shortfall'], 'Could not change the last day'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const opener = (
    <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="ex-lastday-open" onClick={() => setOpen(true)}>
      <Pencil size={15} aria-hidden="true" /> Change the Last Day
    </button>
  )
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ last_day: day }, { last_day: lastDayRule() })
    if (n && !shortfall) errs.shortfall = 'Choose: waive them, or recover them in F&F.'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ last_day: day, shortfall: n ? shortfall : null })
  }
  return (
    <>
      {opener}
      {open && <Modal title="Change the Last Day" subtitle={x.employee?.name} onClose={() => setOpen(false)}>
    <form className="space-y-3" onSubmit={submit} noValidate data-testid="ex-lastday-form">
      <div className="max-w-xs">
        <label htmlFor="ex-new-day" className="label label-req">New Last Working Day</label>
        <input id="ex-new-day" type="date" className="input min-h-11 sm:min-h-0" min={isoDaysFromToday(-61)} value={day} disabled={save.isPending}
          onChange={(e) => { setDay(e.target.value); setErrors((er) => ({ ...er, last_day: undefined, shortfall: undefined })) }} {...errProps('ex-new-day', errors.last_day)} />
        <FieldError id="ex-new-day-error" text={errors.last_day} />
        <p className="text-xs text-slate-400 mt-1">Open clearance tasks move with it.</p>
      </div>
      <ShortfallChoice n={n} value={shortfall} onChange={(v) => { setShortfall(v); setErrors((er) => ({ ...er, shortfall: undefined })) }}
        error={errors.shortfall} prefix="ex-new-shortfall" disabled={save.isPending} />
      <FormError text={error} testid="ex-lastday-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending || day === x.last_day} data-testid="ex-lastday-submit">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CalendarDays size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Last Day'}
        </button>
      </div>
    </form>
      </Modal>}
    </>
  )
}

function EndAccess({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  const end = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/end-access`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success(`${x.employee?.name || 'Their'} access ended`) },
    onError: (e) => { const text = errorText(e, 'Could not end their access'); setError(text); toast.error(text) },
  })
  return (
    <div className="space-y-1">
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" data-testid="ex-end-access" onClick={() => { setError(''); setOpen(true) }}>
        <Power size={15} aria-hidden="true" /> End Access Now…
      </button>
      <p className="text-xs text-slate-400">Otherwise it ends by itself at the end of the last day{x.last_day ? ` (${fmtDay(x.last_day)})` : ''}.</p>
      {open && (
        <ConfirmDialog title={x.employee?.name ? `End ${x.employee.name}'s Access Now?` : 'End Their Access Now?'} confirmLabel="End Access Now" danger busy={end.isPending}
          onConfirm={() => end.mutate()} onClose={() => setOpen(false)} testid="ex-end-access-confirm" okTestid="ex-end-access-yes">
          <p>Login off, face recognition off, punches refused; they keep read-only alumni access to payslips and letters for 12 months.</p>
          <FormError text={error} testid="ex-end-access-error" />
        </ConfirmDialog>
      )}
    </div>
  )
}

/* 69: End Access Now for an urgent exit: access off at once, and a task for today each for IT, Security and Finance */
function EndAccessNow({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  const name = x.employee?.name
  const end = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/end-access`, { urgent: true }).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success(`${name || 'Their'} access ended; IT, Security and Finance each have a task for today`) },
    onError: (e) => { const text = errorText(e, 'Could not end their access'); setError(text); toast.error(text) },
  })
  return (
    <div className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" data-testid="exit-urgent">
      <h3 className="text-sm font-semibold text-red-800 flex items-center gap-1.5"><Siren size={15} aria-hidden="true" /> Urgent Exit</h3>
      <p className="text-xs text-slate-700">Cut access at once and get IT, Security and Finance acting today, for example after a termination for misconduct.</p>
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 w-full sm:w-auto justify-center"
        data-testid="exit-end-now" onClick={() => { setError(''); setOpen(true) }}>
        <Power size={15} aria-hidden="true" /> End Access Now and Tell IT, Security, Finance…
      </button>
      {open && (
        <ConfirmDialog title={name ? `Urgent Exit: End ${name}'s Access Now?` : 'Urgent Exit: End Their Access Now?'} confirmLabel="End Access Now" danger
          busy={end.isPending} onConfirm={() => end.mutate()} onClose={() => { if (!end.isPending) setOpen(false) }} testid="exit-end-now-confirm">
          <ul className="list-disc ps-5 space-y-1">
            <li>{name ? `${name}'s` : 'Their'} login, open sessions and face recognition are removed now.</li>
            <li>IT, Security and Finance each get a task for today.</li>
            {(!x.last_day || x.last_day > todayIso()) && <li>The last working day becomes today.</li>}
            {x.hidden && <li className="font-medium text-red-800" data-testid="exit-end-now-releases">This confidential exit is released: {name || 'the person'} and their manager are told.</li>}
          </ul>
          <p>No alumni sign-in either: HR shares their payslips and letters if needed.</p>
          <FormError text={error} testid="exit-end-now-error" />
        </ConfirmDialog>
      )}
    </div>
  )
}

/* 69: a confidential exit: HR only until released (any HR person with exit rights) */
function Confidential({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  const name = x.employee?.name || 'They'
  const release = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/release`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success(`Released: ${name} and their manager are told`) },
    onError: (e) => { const text = errorText(e, 'Could not release the exit'); setError(text); toast.error(text) },
  })
  if (!x.confidential) return null
  if (!x.hidden) {
    return (
      <p className="text-xs text-slate-500 flex items-center gap-1.5" data-testid="exit-released-note">
        <LockOpen size={13} aria-hidden="true" /> Confidential exit, released{x.released_at ? ` ${fmtWhen(x.released_at)}` : ''}
      </p>
    )
  }
  return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 flex flex-col sm:flex-row sm:items-center gap-3" data-testid="exit-confidential-panel">
      <div className="min-w-0 flex-1 space-y-1">
        <span className="chip bg-amber-100 text-amber-900" data-testid="exit-hidden-badge"><Lock size={12} aria-hidden="true" /> Confidential: Not Released</span>
        <p className="text-sm text-amber-900">Only HR can see this exit. {name} and their manager have not been told, their profile is unchanged and only the Security and IT steps have started.</p>
      </div>
      {x.status === 'approved' && (
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center shrink-0" data-testid="exit-release" onClick={() => { setError(''); setOpen(true) }}>
          <Send size={15} aria-hidden="true" /> Release the Exit…
        </button>
      )}
      {open && (
        <ConfirmDialog title={`Release ${x.employee?.name ? `${x.employee.name}'s` : 'This'} Exit?`} confirmLabel="Release Now" busy={release.isPending}
          onConfirm={() => release.mutate()} onClose={() => { if (!release.isPending) setOpen(false) }} testid="exit-release-confirm">
          <p>{name} and their manager are told now.</p>
          <ul className="list-disc ps-5 space-y-1">
            <li>Their profile shows the notice{x.last_day ? ` and the last day (${fmtDay(x.last_day)})` : ''}.</li>
            <li>The rest of the clearance steps start.</li>
            <li>Leave after the last day is cancelled.</li>
          </ul>
          <p>This can't be undone.</p>
          <FormError text={error} testid="exit-release-error" />
        </ConfirmDialog>
      )}
    </div>
  )
}

/* 69: next of kin: from the emergency contact when the exit started; HR keeps it right */
function NextOfKin({ x }) {
  const apply = useApply(x.id)
  const [open, setOpen] = useState(false)
  const [kin, setKin] = useState(() => toKin(x.next_of_kin))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const k = x.next_of_kin
  const dirty = JSON.stringify(kin) !== JSON.stringify(toKin(k))
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/${x.id}/next-of-kin`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success('Next of kin saved') },
    onError: (e) => {
      const r = splitErrors(e, KIN_FIELDS.map(([f]) => f), 'Could not save the next of kin')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const edit = () => { setKin(toKin(k)); setErrors({}); setError(''); setOpen(true) }
  const shut = () => { if (!save.isPending && confirmDiscard(dirty)) setOpen(false) }
  const submit = (e) => {
    e.preventDefault()
    const errs = kinErrors(kin, true)
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate(kinBody(kin))
  }
  return (
    <section className="card p-4 space-y-3" data-testid="exit-kin" aria-labelledby="ex-kin-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="ex-kin-title" className="section-title mb-0 flex items-center gap-2"><Contact size={16} className="text-brand-600" aria-hidden="true" /> Next of Kin</h2>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={edit} data-testid="exit-kin-edit">
          {k ? <><Pencil size={15} aria-hidden="true" /> Edit</> : <><Plus size={15} aria-hidden="true" /> Add Next of Kin</>}
        </button>
      </div>
      <p className="text-xs text-slate-500">
        {x.kind === 'death' ? 'The full & final is paid to them, and they receive the documents.'
          : x.kind === 'absconding' ? 'To reach the person; their documents may go here too.' : 'Who to contact for this exit.'}
      </p>
      {k ? (
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm" data-testid="exit-kin-shown">
          <div className="min-w-0"><dt className="text-xs text-slate-500">Name</dt><dd className="text-slate-900 [overflow-wrap:anywhere]">{k.name || '—'}{k.relation ? ` (${k.relation})` : ''}</dd></div>
          {k.phone && <div className="min-w-0"><dt className="text-xs text-slate-500">Phone</dt><dd><a href={`tel:${k.phone}`} className="font-medium text-brand-700 underline" dir="ltr">{k.phone}</a></dd></div>}
          {k.email && <div className="min-w-0"><dt className="text-xs text-slate-500">Email</dt><dd className="[overflow-wrap:anywhere]"><a href={`mailto:${k.email}`} className="font-medium text-brand-700 underline" dir="ltr">{k.email}</a></dd></div>}
          {k.address && <div className="min-w-0 sm:col-span-2"><dt className="text-xs text-slate-500">Address</dt><dd className="text-slate-900 whitespace-pre-line [overflow-wrap:anywhere]">{k.address}</dd></div>}
        </dl>
      ) : (
        <p className="text-sm text-slate-600" data-testid="exit-kin-empty">No next of kin recorded, and no emergency contact on their profile.</p>
      )}
      {open && (
        <Modal title="Next of Kin" subtitle={x.employee?.name} onClose={shut} testid="exit-kin-modal">
          <form className="space-y-3" onSubmit={submit} noValidate>
            <KinFields prefix="exit-kin" value={kin} errors={errors} disabled={save.isPending}
              onChange={(f, v) => { setKin((o) => ({ ...o, [f]: v })); setErrors((er) => ({ ...er, [f]: undefined, ...(f === 'phone' ? { name: undefined } : {}) })) }} />
            <p className="text-xs text-slate-400">At least a name or a phone number. Personal data: removed with the emergency contact under retention.</p>
            <FormError text={error} testid="exit-kin-error" />
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={shut} disabled={save.isPending}>Cancel</button>
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="exit-kin-save">
                {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Next of Kin'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  )
}

/* 69: absconding: the date and address the documents were posted to */
function DocumentsPosted({ x }) {
  const apply = useApply(x.id)
  const posted = x.letters?.posted
  const [editing, setEditing] = useState(!posted)
  const [f, setF] = useState({ posted_on: posted?.on || todayIso(), address: posted?.address || '' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const ready = ['approved', 'completed'].includes(x.status)
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/${x.id}/documents-posted`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setEditing(false); toast.success('Documents posted: recorded') },
    onError: (e) => {
      const r = splitErrors(e, ['posted_on', 'address'], 'Could not save it')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => { setF((o) => ({ ...o, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    // PostedIn: a day not in the future; the address 5 to 300 characters
    const errs = checkForm(f, {
      posted_on: { required: true, requiredText: 'Pick the day they were posted.', notFuture: true },
      address: { required: true, requiredText: 'Write the address the documents went to.', min: 5, max: 300 },
    })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ posted_on: f.posted_on, address: f.address.trim() })
  }
  return (
    <section className="card p-4 space-y-3" data-testid="exit-posted" aria-labelledby="ex-posted-title">
      <h2 id="ex-posted-title" className="section-title mb-0 flex items-center gap-2"><Mail size={16} className="text-brand-600" aria-hidden="true" /> Documents Posted</h2>
      <p className="text-xs text-slate-500">No relieving or experience letter for absconding. Record when the other documents (the F&F statement, notices) were posted to their last known address.</p>
      {!ready ? <p className="text-sm text-slate-500">After HR approves the exit.</p> : !editing && posted ? (
        <div className="flex flex-wrap items-start justify-between gap-2" data-testid="exit-posted-saved">
          <p className="text-sm text-slate-800 min-w-0 [overflow-wrap:anywhere]">
            Posted on <b className="font-semibold">{fmtDay(posted.on)}</b> to <span className="whitespace-pre-line">{posted.address}</span>
          </p>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="exit-posted-edit"
            onClick={() => { setF({ posted_on: posted.on, address: posted.address }); setErrors({}); setError(''); setEditing(true) }}>
            <Pencil size={15} aria-hidden="true" /> Change
          </button>
        </div>
      ) : (
        <form className="space-y-3" onSubmit={submit} noValidate>
          <div className="max-w-xs">
            <label htmlFor="exit-posted-on" className="label label-req">Posted On</label>
            <input id="exit-posted-on" type="date" className="input min-h-11 sm:min-h-0" max={todayIso()} value={f.posted_on} disabled={save.isPending}
              data-testid="exit-posted-on" onChange={set('posted_on')} {...errProps('exit-posted-on', errors.posted_on)} />
            <FieldError id="exit-posted-on-error" text={errors.posted_on} />
          </div>
          <div>
            <label htmlFor="exit-posted-address" className="label label-req">Address</label>
            <textarea id="exit-posted-address" rows={2} className="input" maxLength={300} value={f.address} disabled={save.isPending}
              data-testid="exit-posted-address" onChange={set('address')} {...errProps('exit-posted-address', errors.address)} />
            <FieldError id="exit-posted-address-error" text={errors.address} />
          </div>
          <FormError text={error} testid="exit-posted-error" />
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            {posted && <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setEditing(false)} disabled={save.isPending}>Cancel</button>}
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="exit-posted-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}

/* 69: the exit meeting, in the person's site time; Send also e-mails it as a calendar invite */
const toMeeting = (m) => ({ at: m?.at ? String(m.at).slice(0, 16) : '', minutes: String(m?.minutes ?? 30), place: m?.place || '', note: m?.note || '' })
const meetingBody = (f, send) => ({ at: f.at, minutes: Number(f.minutes), place: f.place.trim() || null, note: f.note.trim() || null, send })

function ExitMeeting({ x }) {
  const apply = useApply(x.id)
  const m = x.meeting
  const [editing, setEditing] = useState(!m?.at)
  const [f, setF] = useState(() => toMeeting(m))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const open = x.status === 'approved'
  const hidden = !!x.hidden
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/${x.id}/meeting`, body).then((r) => r.data),
    onSuccess: (data, body) => { apply(data); setEditing(false); setError(''); toast.success(body.send ? 'Meeting saved and the invite sent' : 'Meeting saved') },
    onError: (e) => {
      const r = splitErrors(e, ['at', 'minutes', 'place', 'note'], 'Could not save the meeting')
      setErrors(r.fields)
      setError(editing ? r.text : r.toast)          // sent from the summary: no field to show it on
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => { setF((o) => ({ ...o, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const go = (send) => {
    // MeetingIn: from today to a year ahead, 10 to 240 minutes
    const errs = checkForm(f, {
      at: { required: true, requiredText: 'Pick the date and time.', minDate: todayIso(), maxDate: isoDaysFromToday(365), minDateText: 'From today to a year ahead', maxDateText: 'From today to a year ahead' },
      minutes: { required: true, requiredText: '10 to 240 minutes', number: true, integer: true, minNum: 10, maxNum: 240 },
      place: { max: 120, label: 'Place' },
      note: { max: 300, label: 'Note' },
    })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate(meetingBody(f, send))
  }
  const sendBtn = (onClick) => (
    <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending || hidden} onClick={onClick}
      data-testid="exit-meeting-send" aria-describedby={hidden ? 'exit-meeting-hidden-hint' : undefined}>
      {save.isPending && save.variables?.send ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
      {m?.sent_at && !editing ? 'Send Again' : 'Save & Send Invite'}
    </button>
  )
  return (
    <section className="card p-4 space-y-3" data-testid="exit-meeting" aria-labelledby="ex-meeting-title">
      <h2 id="ex-meeting-title" className="section-title mb-0 flex items-center gap-2"><CalendarClock size={16} className="text-brand-600" aria-hidden="true" /> Exit Meeting</h2>
      {!open && !m?.at ? <p className="text-sm text-slate-500">{x.status === 'completed' ? 'No exit meeting was set.' : 'After HR approves the exit and its last day.'}</p>
        : (!editing || !open) && m?.at ? (
          <div className="space-y-2" data-testid="exit-meeting-saved">
            <p className="text-sm font-medium text-slate-900">{meetingWhen(m.at)} <span className="font-normal text-slate-500">· {m.minutes} min</span></p>
            {m.place && <p className="text-sm text-slate-700 [overflow-wrap:anywhere]">{m.place}</p>}
            {m.note && <p className="text-sm text-slate-600 whitespace-pre-line [overflow-wrap:anywhere]">{m.note}</p>}
            <p className={`text-xs ${m.sent_at ? 'text-emerald-700' : 'text-slate-500'}`} data-testid="exit-meeting-sent">
              {m.sent_at ? `Invite sent ${fmtWhen(m.sent_at)}` : 'Not sent to them yet.'}
            </p>
            {open && (
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="exit-meeting-edit"
                  onClick={() => { setF(toMeeting(m)); setErrors({}); setError(''); setEditing(true) }}>
                  <Pencil size={15} aria-hidden="true" /> Change
                </button>
                {sendBtn(() => save.mutate(meetingBody(toMeeting(m), true)))}
              </div>
            )}
          </div>
        ) : (
          <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); go(false) }}>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 gap-3">
              <div>
                <label htmlFor="exit-meeting-at" className="label label-req">Date and Time</label>
                <input id="exit-meeting-at" type="datetime-local" className="input min-h-11 sm:min-h-0" min={`${todayIso()}T00:00`} max={`${isoDaysFromToday(365)}T23:59`}
                  value={f.at} disabled={save.isPending} data-testid="exit-meeting-at" onChange={set('at')}
                  aria-describedby={`exit-meeting-at-help${errors.at ? ' exit-meeting-at-error' : ''}`} aria-invalid={errors.at ? true : undefined} />
                <p id="exit-meeting-at-help" className="text-xs text-slate-400 mt-1">Their site's local time.</p>
                <FieldError id="exit-meeting-at-error" text={errors.at} />
              </div>
              <div>
                <label htmlFor="exit-meeting-minutes" className="label label-req">Minutes</label>
                <input id="exit-meeting-minutes" type="number" inputMode="numeric" min={10} max={240} step={5} className="input min-h-11 sm:min-h-0" dir="ltr"
                  value={f.minutes} disabled={save.isPending} data-testid="exit-meeting-minutes" onChange={set('minutes')} {...errProps('exit-meeting-minutes', errors.minutes)} />
                <FieldError id="exit-meeting-minutes-error" text={errors.minutes} />
              </div>
            </div>
            <div>
              <label htmlFor="exit-meeting-place" className="label">Place <span className="font-normal text-slate-400">(optional)</span></label>
              <input id="exit-meeting-place" className="input min-h-11 sm:min-h-0" maxLength={120} value={f.place} disabled={save.isPending} placeholder="e.g. HR room, first floor"
                data-testid="exit-meeting-place" onChange={set('place')} {...errProps('exit-meeting-place', errors.place)} />
              <FieldError id="exit-meeting-place-error" text={errors.place} />
            </div>
            <div>
              <label htmlFor="exit-meeting-note" className="label">Note to Them <span className="font-normal text-slate-400">(optional)</span></label>
              <textarea id="exit-meeting-note" rows={2} className="input" maxLength={300} value={f.note} disabled={save.isPending} placeholder="e.g. Bring your ID card and laptop"
                data-testid="exit-meeting-note" onChange={set('note')} {...errProps('exit-meeting-note', errors.note)} />
              <FieldError id="exit-meeting-note-error" text={errors.note} />
            </div>
            {m?.sent_at && !hidden && <p className="text-xs text-slate-500">The invite already went out: use Save & Send Invite so they get the change.</p>}
            <FormError text={error} testid="exit-meeting-error" />
            <div className="flex flex-col-reverse sm:flex-row sm:flex-wrap sm:justify-end gap-2">
              {m?.at && <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setEditing(false)} disabled={save.isPending}>Cancel</button>}
              <button type="submit" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="exit-meeting-save">
                {save.isPending && !save.variables?.send ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Save
              </button>
              {sendBtn(() => go(true))}
            </div>
          </form>
        )}
      {open && hidden && <p id="exit-meeting-hidden-hint" className="text-xs text-amber-800" data-testid="exit-meeting-hidden-hint">Release the exit before sending the invite: until then the person is told nothing.</p>}
      {!editing && error && <FormError text={error} testid="exit-meeting-error" />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── /exits/:id: cards */

function Clearance({ x, isHR }) {
  const c = x.clearance
  if (!c) return null
  const doneCount = c.total - c.open
  return (
    <section className="card p-4 space-y-3" data-testid="ex-clearance" aria-labelledby="ex-clr-title">
      <h2 id="ex-clr-title" className="section-title mb-0 flex items-center gap-2"><ClipboardList size={16} className="text-brand-600" aria-hidden="true" /> Clearance</h2>
      {!c.journey_id ? (
        <p className="text-sm text-slate-500" data-testid="ex-clearance-none">
          {['requested', 'acknowledged'].includes(x.status) ? 'The clearance checklist starts when HR approves the exit.'
            : isHR ? <>No clearance checklist: no exit template fits this person. Add one under <Link to="/journeys?tab=templates" className="text-brand-700 underline">Journeys → Templates</Link>.</>
              : 'No clearance checklist for this exit.'}
        </p>
      ) : (
        <>
          <ProgressBar value={c.total ? (doneCount / c.total) * 100 : 100} label="Clearance done" testid="ex-clearance-progress" />
          <p className="text-sm text-slate-700" data-testid="ex-clearance-open">
            {c.done ? <span className="font-medium text-emerald-700">All done</span> : <><b className="font-semibold text-amber-800">{c.open} open</b> of {c.total}</>}
          </p>
          {c.open_titles?.length > 0 && (
            <ul className="list-disc ps-5 text-sm text-slate-700 space-y-0.5" data-testid="ex-clearance-titles">
              {c.open_titles.map((t, i) => <li key={`${t}-${i}`} className="break-words">{t}</li>)}
            </ul>
          )}
          <Link to={`/journeys/${c.journey_id}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="ex-clearance-link">
            <ExternalLink size={14} aria-hidden="true" /> Open the Clearance Checklist
          </Link>
        </>
      )}
      {c.charges?.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1">Charges (Recovered in the F&F)</h3>
          <ul className="divide-y divide-slate-100 text-sm" data-testid="ex-charges">
            {c.charges.map((ch) => (
              <li key={ch.task_id} className="flex justify-between gap-3 py-1.5" data-testid={`ex-charge-${ch.task_id}`}>
                <span className="text-slate-700 min-w-0 break-words">{ch.label}</span>
                <span className="font-medium text-red-600 tabular-nums shrink-0" dir="ltr">{c.currency ? `${c.currency} ` : ''}{Number(ch.amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

function PPE({ x }) {
  if (!x.ppe) return null
  return (
    <section className="card p-4 space-y-2" data-testid="ex-ppe" aria-labelledby="ex-ppe-title">
      <h2 id="ex-ppe-title" className="section-title mb-0 flex items-center gap-2"><HardHat size={16} className="text-brand-600" aria-hidden="true" /> PPE Issued</h2>
      <p className="text-xs text-slate-500">For Stores: what to collect back (or charge for on the clearance step).</p>
      {x.ppe.length === 0 ? <EmptyState compact icon={HardHat} title="Nothing on the PPE Register" text="Nothing to collect back." testid="ex-ppe-empty" /> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {x.ppe.map((p) => (
            <li key={p.id} className="py-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-0.5" data-testid={`ex-ppe-${p.id}`}>
              <span className="font-medium text-slate-900 me-auto min-w-0 break-words">{p.item}{Number(p.quantity) > 1 ? ` × ${p.quantity}` : ''}</span>
              {p.size && <span className="text-xs text-slate-500">Size {p.size}</span>}
              {p.issued_on && <span className="text-xs text-slate-500">Issued {fmtDay(p.issued_on)}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/* Phase 14 C: what they still hold from the assets register (HR). Not returned: the exit charge
 * (the book value unless HR changes it) goes into the F&F. */
function ExitAssets({ x }) {
  if (!x.assets) return null
  return (
    <section className="card p-4 space-y-2" data-testid="ex-assets" aria-labelledby="ex-assets-title">
      <h2 id="ex-assets-title" className="section-title mb-0 flex items-center gap-2"><Package size={16} className="text-brand-600" aria-hidden="true" /> Assets to Return</h2>
      {x.assets.length === 0 ? <EmptyState compact icon={Package} title="No Assets to Return" text="Holds nothing from the assets register." testid="ex-assets-empty" /> : (
        <>
          <p className="text-xs text-slate-500">Not returned by the last day: the exit charge goes into the full & final.</p>
          <ul className="divide-y divide-slate-100 text-sm">
            {x.assets.map((a) => (
              <li key={a.id} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1" data-testid={`ex-asset-${a.id}`}>
                <span className="font-mono font-semibold text-slate-900" dir="ltr">{a.tag}</span>
                <span className="text-slate-800 me-auto min-w-0 break-words">{a.name}</span>
                <AssetStatusBadge status={a.status} label={a.status_label} />
                <span className="text-xs text-slate-600 w-full sm:w-auto">
                  Book value <b className="tabular-nums" dir="ltr">{assetMoney(a.book_value, a.currency)}</b>
                  {a.exit_charge != null && <> · charge <b className="tabular-nums" dir="ltr">{Number(a.exit_charge) === 0 ? 'waived' : assetMoney(a.exit_charge, a.currency)}</b></>}
                </span>
                <Link to={`/asset-register/${a.id}`} className="inline-flex items-center gap-1 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0"
                  data-testid={`ex-asset-take-${a.id}`}><Undo2 size={13} aria-hidden="true" /> Take Back</Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

const FNF_LINK = '/compliance?tab=fnf'

function Settlement({ x }) {
  const apply = useApply(x.id)
  const [result, setResult] = useState(null)
  const [blocked, setBlocked] = useState('')
  const [override, setOverride] = useState('')
  const [error, setError] = useState('')
  const [overrideErr, setOverrideErr] = useState('')
  const make = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/settlement`, body).then((r) => r.data),
    onSuccess: (data) => { setResult(data); setBlocked(''); setError(''); apply(null); toast.success('F&F made as a draft') },
    onError: (e) => {
      const text = errorText(e, 'Could not make the F&F')
      if (e?.response?.status === 409 && /clearance is not finished/i.test(text)) { setBlocked(text); setError('') }
      else { setError(fieldErrors(e).override || text); if (/already made/i.test(text)) apply(null) }
      toast.error(text)
    },
  })
  const ready = ['approved', 'completed'].includes(x.status)
  const made = result || x.settlement_id
  // just made (with its warnings), or after a reload: the saved summary from the server
  const shown = result || (x.settlement_summary ? { total: x.settlement_summary.total, currency: x.settlement_summary.currency } : null)
  return (
    <section className="card p-4 space-y-3" data-testid="ex-settlement" aria-labelledby="ex-fnf-title">
      <h2 id="ex-fnf-title" className="section-title mb-0 flex items-center gap-2"><Wallet size={16} className="text-brand-600" aria-hidden="true" /> Full & Final</h2>
      {ready && x.hidden && <p className="text-xs text-amber-800" data-testid="ex-settlement-confidential">The final payments letter reaches their documents only when you release the exit.</p>}
      {!ready ? <p className="text-sm text-slate-500">After HR approves the exit and its last day.</p> : made ? (
        <div className="space-y-2" data-testid="ex-settlement-made">
          <p className="text-sm text-emerald-700 font-medium flex items-center gap-1.5"><CheckCircle2 size={15} aria-hidden="true" /> F&F made{
            result ? ' (a draft to approve)' : x.settlement_summary ? ` (${x.settlement_summary.status === 'approved' ? 'approved' : 'a draft to approve'})` : ''}</p>
          {shown && shown.total == null && (
            <p className="text-sm text-slate-500" data-testid="ex-settlement-hidden">The amount is shown to HR with pay access.</p>
          )}
          {shown && shown.total != null && (
            <p className="text-sm text-slate-700">{Number(shown.total) < 0 ? 'They owe the company: ' : 'Total payable: '}<b className={`text-lg tabular-nums ${Number(shown.total) < 0 ? 'text-red-700' : 'text-brand-700'}`} dir="ltr" data-testid="ex-settlement-total">{money(Math.abs(Number(shown.total) || 0), shown.currency)}</b> <span className="text-xs text-slate-500">{shown.currency}</span></p>
          )}
          {(result?.warnings || []).map((w) => <p key={w} className="text-xs text-amber-700 flex gap-1"><AlertTriangle size={13} className="shrink-0 mt-0.5" aria-hidden="true" /> {w}</p>)}
          {x.settlement_override && <p className="text-xs text-slate-500">Made while the clearance was open: “{x.settlement_override}”</p>}
          <Link to={FNF_LINK} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="ex-settlement-link">
            <ExternalLink size={14} aria-hidden="true" /> Open It Under Compliance → Full & Final
          </Link>
        </div>
      ) : (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">Prefilled from the last day: salary, leave encashment, gratuity / end-of-service, notice pay in lieu, redundancy pay, loans, the notice shortfall (if recovered) and the clearance charges. Saved as a draft for you to check and approve.</p>
          {x.kind === 'death' && <p className="text-xs text-slate-600" data-testid="ex-settlement-kin">Paid to the next of kin. An open loan is not recovered by itself: you decide under Compliance → Full & Final.</p>}
          {!blocked && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={make.isPending}
              onClick={() => { setError(''); make.mutate({}) }} data-testid="ex-settlement-make">
              {make.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Wallet size={15} aria-hidden="true" />} {make.isPending ? 'Making…' : 'Make the F&F'}
            </button>
          )}
          {blocked && (
            <form className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 space-y-2" noValidate data-testid="ex-settlement-blocked"
              onSubmit={(e) => {
                e.preventDefault()
                // the server needs a reason while the clearance is open (SettlementIn: up to 300)
                const m = checkForm({ override }, { override: { required: true, requiredText: 'Say why it goes ahead before the clearance is finished.', max: 300 } }).override
                setOverrideErr(m || '')
                if (m) { focusFirstError(); return }
                make.mutate({ override: override.trim() })
              }}>
              <p className="text-sm text-amber-900 flex items-start gap-1.5" role="alert"><AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{blocked}</span></p>
              <label htmlFor="ex-override" className="label label-req">Reason to go ahead</label>
              <input id="ex-override" className="input min-h-11 sm:min-h-0" maxLength={300} autoFocus value={override} disabled={make.isPending}
                placeholder="e.g. Laptop to be returned by courier; charge added" onChange={(e) => { setOverride(e.target.value); setOverrideErr('') }}
                {...errProps('ex-override', overrideErr)} />
              <FieldError id="ex-override-error" text={overrideErr} />
              <div className="flex flex-col-reverse sm:flex-row gap-2">
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setBlocked(''); setOverride('') }}>Wait for the Clearance</button>
                <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={make.isPending} data-testid="ex-settlement-override">
                  {make.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Make It Anyway
                </button>
              </div>
            </form>
          )}
          <FormError text={error} testid="ex-settlement-error" />
        </div>
      )}
    </section>
  )
}

// §77 (services/exit_extras.py make_letter): made one at a time; kinds: the exits it is for (none: any)
const MORE_LETTERS = [
  { kind: 'termination', label: 'Termination Letter', kinds: ['termination', 'not_confirmed'], done: 'Termination letter made and published' },
  { kind: 'labour_notice', label: 'Notice to the Labour Office', kinds: ['redundancy'], whileHidden: true,
    note: 'Saved as a draft under their documents, for you to download and file with the labour office. It stays hidden from them.',
    done: 'Notice to the labour office saved as a draft' },
  { kind: 'retirement', label: 'Retirement Benefits Statement', kinds: ['retirement'], pay: true, fnf: true, done: 'Retirement benefits statement made and published' },
  { kind: 'leaving_tax', label: 'Leaving Tax Statement', pay: true, india: true, done: 'Leaving tax statement made and published' },
  // §79 Jamaica: the P45 in place of the leaving tax statement; the NIS letter for a retiree's pension claim
  { kind: 'p45', label: 'P45', pay: true, jamaica: true, done: 'P45 made and published',
    note: "From their final payslips this year. Two copies for them; you file it on TAJ e-Services." },
  { kind: 'nis_contributions', label: 'NIS Contribution Letter', kinds: ['retirement'], pay: true, jamaica: true,
    done: 'NIS contribution letter made and published' },
]

// The ones this exit can have; hidden: waits for Release (the card says so); blocked: why else it waits
function moreLetters(x, payHR) {
  const india = x.india ?? x.clearance?.currency === 'INR'   // exits.view tells HR; the currency for an older server
  const jamaica = x.jamaica ?? x.clearance?.currency === 'JMD'
  return MORE_LETTERS.filter((m) => (!m.kinds || m.kinds.includes(x.kind)) && (!m.india || india) && (!m.jamaica || jamaica)).map((m) => ({
    ...m,
    hidden: !!x.hidden && !m.whileHidden,
    // §79: a Jamaican labour notice shows the redundancy pay working
    blocked: (m.pay || (m.kind === 'labour_notice' && jamaica)) && !payHR ? 'Made by HR with pay access.'
      : m.fnf && !x.settlement_id ? 'Make the F&F first: the statement lists its amounts.' : '',
    note: m.note || (m.kind === 'leaving_tax' && x.settlement_summary?.status !== 'approved'
      ? 'Best made once the F&F is approved: it then lists the F&F amounts.' : ''),
  }))
}

function Letters({ x }) {
  const apply = useApply(x.id)
  const { can, meChecked } = useAuth()
  const [error, setError] = useState('')
  const make = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/letters`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setError(''); toast.success('Relieving and experience letters made and published') },
    onError: (e) => { const text = errorText(e, 'Could not make the letters'); setError(text); toast.error(text) },
  })
  const extra = useMutation({
    mutationFn: (kind) => api.post(`/api/exits/${x.id}/letters/${kind}`).then((r) => r.data),
    onSuccess: (data, kind) => { apply(data); setError(''); toast.success(MORE_LETTERS.find((m) => m.kind === kind)?.done || 'Letter made') },
    onError: (e) => { const text = errorText(e, 'Could not make the letter'); setError(text); toast.error(text) },
  })
  const ready = ['approved', 'completed'].includes(x.status)
  const l = x.letters || {}
  const made = !!(l.relieving || l.experience)
  const refused = x.kind === 'death' || x.kind === 'absconding'           // 69: absconding too
  // pay access (the server's "pay" area) is known once /me answered; until then the server decides
  const more = ready && x.last_day ? moreLetters(x, !meChecked || can('payroll.read.all')) : []
  // relieving and experience together once made; the acknowledgement (resignation) and final letter (F&F) when there
  const rows = EXIT_LETTERS.filter(([k]) => (['relieving', 'experience'].includes(k) ? made : !!l[k]))
  const docs = rows.length > 0 && (
    <Link to={`/documents?employee=${x.employee?.id}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="ex-letters-docs">
      <ExternalLink size={14} aria-hidden="true" /> Open Their Documents
    </Link>
  )
  return (
    <section className="card p-4 space-y-3" data-testid="ex-letters" aria-labelledby="ex-letters-title">
      <h2 id="ex-letters-title" className="section-title mb-0 flex items-center gap-2"><FileText size={16} className="text-brand-600" aria-hidden="true" /> Letters</h2>
      {!ready && !refused ? <p className="text-sm text-slate-500">After HR approves the exit and its last day.</p> : (
        <>
          {rows.length > 0 && (
            <ul className="space-y-1 text-sm">
              {rows.map(([k, , label, draft]) => (
                <li key={k} className="flex flex-wrap items-center gap-x-1.5" data-testid={`ex-letter-${k}`}>
                  {l[k] ? <CheckCircle2 size={15} className="text-emerald-600" aria-hidden="true" /> : <X size={15} className="text-slate-400" aria-hidden="true" />}
                  <span className="text-slate-800">{label}</span>
                  <span className="text-xs text-slate-500">{l[k] ? `made (#${l[k]}), ${draft ? 'a draft for you to file' : 'published'}` : 'not made'}</span>
                </li>
              ))}
            </ul>
          )}
          {refused ? (
            <>
              <p className="text-sm text-slate-500" data-testid="ex-letters-refused">No relieving or experience letter for this kind of exit.</p>
              {docs}
            </>
          ) : (
            <>
              {!made && <p className="text-xs text-slate-500">Made from their templates with the last day, and published to their documents (they can download them as alumni too).</p>}
              {x.hidden && <p id="ex-letters-hidden" className="text-xs text-amber-800" data-testid="ex-letters-hidden">Release the exit first: the letters go straight to their documents.</p>}
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
                <button type="button" className={`${made ? 'btn-secondary' : 'btn-primary'} min-h-11 sm:min-h-0 justify-center`} disabled={make.isPending || extra.isPending || !!x.hidden}
                  aria-describedby={x.hidden ? 'ex-letters-hidden' : undefined} onClick={() => make.mutate()} data-testid="ex-letters-make">
                  {make.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />}
                  {make.isPending ? 'Making…' : made ? 'Make Them Again' : 'Make Relieving and Experience Letters'}
                </button>
                {docs}
              </div>
              {made && <p className="text-xs text-slate-400">Making them again archives the old ones.</p>}
            </>
          )}
          {more.length > 0 && (
            <div className="space-y-3 border-t border-slate-100 pt-3" data-testid="p11-ex-more-letters">
              {more.map((m) => {
                const hint = m.blocked || m.note
                const hintId = `p11-ex-more-${m.kind}-hint`
                const busy = extra.isPending && extra.variables === m.kind
                return (
                  <div key={m.kind} className="space-y-1">
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center"
                      disabled={extra.isPending || make.isPending || m.hidden || !!m.blocked}
                      aria-describedby={[m.hidden && 'ex-letters-hidden', hint && hintId].filter(Boolean).join(' ') || undefined}
                      onClick={() => { setError(''); extra.mutate(m.kind) }} data-testid={`p11-ex-letter-make-${m.kind}`}>
                      {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />}
                      {busy ? 'Making…' : `Make ${m.label}${l[m.kind] ? ' Again' : ''}`}
                    </button>
                    {hint && <p id={hintId} className={`text-xs ${m.blocked ? 'text-amber-800' : 'text-slate-500'}`} data-testid={`p11-ex-more-${m.kind}-hint`}>{hint}</p>}
                  </div>
                )
              })}
              {more.some((m) => l[m.kind]) && <p className="text-xs text-slate-500">Making one again archives the old one.</p>}
            </div>
          )}
          {l.notice_post && (
            <div className="rounded-lg bg-slate-50 px-3 py-2 space-y-1" data-testid="exit-notice">
              <p className="text-sm text-slate-700">A hidden announcement is ready for you to edit, and to show in the Feed when the family agrees.</p>
              <Link to={`/feed?post=${l.notice_post}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="exit-notice-post">
                <Megaphone size={14} aria-hidden="true" /> Open the Announcement Draft
              </Link>
            </div>
          )}
        </>
      )}
      <FormError text={error} testid="ex-letters-error" />
    </section>
  )
}

function Interview({ x, isHR, labels }) {
  const iv = x.interview
  return (
    <section className="card p-4 space-y-2" data-testid="ex-interview" aria-labelledby="ex-iv-title">
      <h2 id="ex-iv-title" className="section-title mb-0 flex items-center gap-2"><MessageSquare size={16} className="text-brand-600" aria-hidden="true" /> Exit Interview</h2>
      {!iv ? (
        <p className="text-sm text-slate-500" data-testid="ex-interview-none">Not filled in yet. {isHR ? 'They can fill it in on their exit page (optional).' : ''}</p>
      ) : !isHR ? (
        <p className="text-sm text-emerald-700 font-medium flex items-center gap-1.5" data-testid="ex-interview-done"><CheckCircle2 size={15} aria-hidden="true" /> Done. The answers are for HR only.</p>
      ) : iv.anonymous ? (
        <p className="text-sm text-slate-700" data-testid="ex-interview-anonymous">Anonymous: shown only in the totals{iv.at ? ` (sent ${fmtWhen(iv.at)})` : ''}.</p>
      ) : iv.form ? (<>
        <p className="text-xs text-slate-500" data-testid="p14-exit-iv-form-name">{iv.form.name}</p>
        <FormAnswers iv={iv} />
        <p className="text-sm text-slate-900"><span className="text-xs text-slate-500">Would come back: </span>{iv.would_return === true ? 'Yes' : iv.would_return === false ? 'No' : '—'}</p>
        {iv.at && <p className="text-xs text-slate-400">Sent {fmtWhen(iv.at)}</p>}
      </>) : (<>
        <dl className="space-y-1.5 text-sm" data-testid="ex-interview-answers">
          <div><dt className="text-xs text-slate-500">Main reason</dt><dd className="text-slate-900">{iv.main_reason ? labels.reasons[iv.main_reason] || iv.main_reason : '—'}</dd></div>
          <div>
            <dt className="text-xs text-slate-500">Ratings (1 to 5)</dt>
            <dd className="grid grid-cols-2 gap-x-3 gap-y-0.5">
              {RATING_KEYS.map((k) => (
                <span key={k} className="flex justify-between gap-2"><span className="text-slate-600">{labels.ratings[k] || k}</span><b className="tabular-nums">{iv.ratings?.[k] ?? '—'}</b></span>
              ))}
            </dd>
          </div>
          <div><dt className="text-xs text-slate-500">Would come back</dt><dd className="text-slate-900">{iv.would_return === true ? 'Yes' : iv.would_return === false ? 'No' : '—'}</dd></div>
          {iv.comments && <div><dt className="text-xs text-slate-500">Comments</dt><dd className="text-slate-900 whitespace-pre-line break-words">{iv.comments}</dd></div>}
        </dl>
        {iv.at && <p className="text-xs text-slate-400">Sent {fmtWhen(iv.at)}</p>}
      </>)}
    </section>
  )
}

function Dates({ x }) {
  const resign = x.kind === 'resignation'
  const rows = [
    ['Asked for', resign && x.requested_last_day ? fmtDay(x.requested_last_day) : null, 'ex-date-requested'],
    ['Earliest by the notice', resign && x.earliest_last_day ? `${fmtDay(x.earliest_last_day)} (${x.notice_days} days' notice)` : null, 'ex-date-earliest'],
    ['Notice period', !resign ? `${x.notice_days} days` : null, 'ex-date-notice'],
    ['Manager proposes', x.manager_last_day ? fmtDay(x.manager_last_day) : null, 'ex-date-manager'],
    ['Agreed last day', x.last_day ? fmtDay(x.last_day) : 'Not agreed yet', 'ex-date-last'],
    ['Notice shortfall', resign && x.last_day ? shortfallText(x) : null, 'ex-date-shortfall'],
    ['Notice pay in lieu', x.notice_pay_days ? `${x.notice_pay_days} day${x.notice_pay_days === 1 ? '' : 's'}, paid in the F&F` : null, 'ex-date-notice-pay'],
    ['Access ended', x.access_off_at ? fmtWhen(x.access_off_at) : null, 'ex-date-access'],
    ['Alumni sign-in until', x.alumni_until ? fmtDay(x.alumni_until) : null, 'ex-date-alumni'],
  ].filter(([, v]) => v)
  return (
    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm" data-testid="ex-dates">
      {rows.map(([k, v, tid]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs text-slate-500">{k}</dt>
          <dd className="text-slate-900 break-words" data-testid={tid}>{v}</dd>
        </div>
      ))}
    </dl>
  )
}

/* §77: the signed resignation letter; HR adds one given on paper, or replaces it, until the exit closes (the server's rule) */
function ResignLetter({ x, isHR }) {
  const apply = useApply(x.id)
  const [error, setError] = useState('')
  const [asking, setAsking] = useState(null)
  const f = x.resignation_file
  const canAdd = isHR && x.kind === 'resignation' && OPEN_STATUSES.includes(x.status)
  const upload = useMutation({
    mutationFn: ({ file }) => uploadResignationLetter(x.id, file),
    onSuccess: (data, v) => { apply(data); setAsking(null); setError(''); toast.success(v.replacing ? 'Resignation letter replaced' : 'Resignation letter added') },
    onError: (e) => {
      const text = errorText(e, 'Could not upload the letter')
      setAsking(null)
      setError(text)
      toast.error(text)
      if (errorCode(e) === 'exit_closed') apply()
    },
  })
  if (!f && !canAdd) return null
  const pick = (file, bad) => {
    setError(bad)
    if (bad) return
    if (f) setAsking(file)                                  // the letter on file is deleted: ask first
    else upload.mutate({ file, replacing: false })
  }
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm space-y-2" data-testid="p11-ex-resign-letter">
      <div className="flex flex-col sm:flex-row sm:items-center gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-xs text-slate-500">Resignation Letter</p>
          {f ? (<>
            <p className="text-slate-800 [overflow-wrap:anywhere]" data-testid="p11-ex-resign-letter-name">{f.name}</p>
            {f.at && <p className="text-xs text-slate-500">Added {fmtWhen(f.at)}</p>}
          </>) : (
            <p className="text-slate-700" data-testid="p11-ex-resign-letter-none">No signed letter yet. If they gave you one on paper, add a photo or a scan of it.</p>
          )}
        </div>
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-start sm:justify-end gap-2">
          {f && <FileButton url={resignationLetterUrl(x.id)} name={f.name} title="Resignation Letter" testid="p11-ex-resign-letter-view" />}
          {canAdd && (
            <LetterPick id="p11-ex-resign-letter-add" hint="p11-ex-resign-letter-hint" busy={upload.isPending} error={error} onPick={pick}
              label={upload.isPending ? 'Uploading…' : f ? 'Replace Letter' : 'Add Letter'} />
          )}
        </div>
      </div>
      {canAdd && <p id="p11-ex-resign-letter-hint" className="text-xs text-slate-500">A PDF or a photo, up to 8 MB. Their manager does not see it.</p>}
      <FieldError id="p11-ex-resign-letter-add-error" text={error} />
      {asking && f && (
        <ConfirmDialog title="Replace the Resignation Letter?" confirmLabel="Replace Letter" danger busy={upload.isPending}
          onConfirm={() => upload.mutate({ file: asking, replacing: true })} onClose={() => { if (!upload.isPending) setAsking(null) }}
          testid="p11-ex-resign-replace-confirm">
          <p><bdi className="font-medium">{f.name}</bdi> is deleted, and <bdi className="font-medium">{asking.name}</bdi> is kept as their resignation letter.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

export function ExitDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const { labels } = useExitMeta()
  const apply = useApply(id)
  const q = useQuery({ queryKey: ['exit', String(id)], queryFn: () => api.get(`/api/exits/${id}`).then((r) => r.data) })
  const x = q.data
  const back = (isHR || user?.role === 'manager') ? (
    <Link to="/exits" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Exits
    </Link>
  ) : null
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !x) {
    return <div className="space-y-4">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this exit" testId="exit-load-error" /></div>
  }
  if (x.employee?.id === user?.id) return <Navigate to="/my-exit" replace />     // their own: the self-service page

  const s = x.status
  const before = s === 'requested' || s === 'acknowledged'
  const canAck = !isHR && s === 'requested' && x.kind === 'resignation'
  const reason = x.reason_code || x.reason
  const actions = canAck || (isHR && (before || s === 'approved'))

  return (
    <div className="space-y-4" data-testid="exit-detail">
      {back}
      <div className="card p-4 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="page-title break-words min-w-0" data-testid="ex-name">{x.employee?.name}</h1>
          <ExitKindBadge kind={x.kind} labels={labels} testid="ex-kind-badge" />
          <ExitStatusBadge status={s} exit={x} testid="ex-status" />
          {isHR && x.restricted && <RestrictedChip testid="ex-restricted" />}
        </div>
        <p className="text-sm text-slate-600 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>{[x.employee?.designation, x.employee?.department].filter(Boolean).join(' · ')}</span>
          {x.employee?.employee_code && <span className="font-mono text-slate-400" dir="ltr">#{x.employee.employee_code}</span>}
          <span className="inline-flex items-center gap-1" data-testid="ex-lastday-text"><CalendarDays size={13} aria-hidden="true" /> {lastDayText(x)}</span>
          {x.manager?.name && <span>Manager: {x.manager.name}</span>}
        </p>
        {isHR && <Confidential x={x} />}
        {isHR && x.employee?.id && <p className="text-sm"><Link to={`/employees/${x.employee.id}`} className="font-medium text-brand-700 underline">Open their employee record</Link></p>}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
        <div className="lg:col-span-2 space-y-4 min-w-0">
          <section className="card p-4 space-y-3" aria-labelledby="ex-dates-title">
            <h2 id="ex-dates-title" className="section-title mb-0">Dates and Notice</h2>
            <Dates x={x} />
            {reason && (
              <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="ex-reason">
                <p className="text-xs text-slate-500">Reason</p>
                {x.reason_code && <p className="font-medium text-slate-900">{labels.reasons[x.reason_code] || x.reason_code}</p>}
                {x.reason && <p className="text-slate-800 whitespace-pre-line break-words">{x.reason}</p>}
              </div>
            )}
            <ResignLetter x={x} isHR={isHR} />
            {(x.manager_note || x.manager_last_day) && (
              <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="ex-manager-note">
                <p className="text-xs text-slate-500">{x.manager?.name || 'The manager'}</p>
                {x.manager_note && <p className="text-slate-800 whitespace-pre-line break-words">“{x.manager_note}”</p>}
                {x.manager_last_day && <p className="text-slate-700">Proposes {fmtDay(x.manager_last_day)} as the last day</p>}
              </div>
            )}
            {x.hr_note && <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="ex-hr-note"><p className="text-xs text-slate-500">HR's note</p><p className="text-slate-800 break-words">{x.hr_note}</p></div>}
            {x.closed_note && <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm" data-testid="ex-closed-note"><p className="text-xs text-slate-500">Note</p><p className="text-slate-800 break-words">{x.closed_note}</p></div>}
          </section>

          {actions && (
            <section className="card p-4 space-y-3" data-testid="ex-actions" aria-label="What to do next">
              <h2 className="section-title mb-0">What to Do Next</h2>
              {canAck && <AckForm x={x} />}
              {isHR && before && <ApproveForm key={`${x.id}-${x.manager_last_day}-${x.requested_last_day}`} x={x} />}
              {isHR && s === 'approved' && <LastDayForm x={x} />}
              <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
                {isHR && before && <WithdrawForm x={x} />}
                {isHR && s === 'approved' && <CancelExitForm x={x} />}
              </div>
              {isHR && s === 'approved' && <EndAccess x={x} />}
              {isHR && s === 'approved' && <EndAccessNow x={x} />}
            </section>
          )}
          {isHR && (KIN_KINDS.includes(x.kind) || x.next_of_kin) && <NextOfKin x={x} />}
          {isHR && <AbandonmentConfirmations x={x} labels={labels} />}
          {isHR && x.kind === 'absconding' && <DocumentsPosted x={x} />}
          {isHR && <EmailDocuments x={x} />}
          {isHR && <RedundancyMeetings x={x} />}
          {isHR && s === 'completed' && x.employee && (
            <section className="card p-4 space-y-2" data-testid="ex-rehire" aria-label="Rehire">
              <h2 className="section-title mb-0">Bring Them Back</h2>
              <RehireForm employee={x.employee} />
            </section>
          )}
          {!isHR && !canAck && before && (
            <p className="text-sm text-slate-600 rounded-lg bg-slate-50 px-3 py-2" data-testid="ex-waiting-hr">HR approves the last day next; you get a notification.</p>
          )}

          <Clearance x={x} isHR={isHR} />
          {isHR && <SeparationChecklist x={x} />}
          {isHR && <PPE x={x} />}
          {isHR && <ExitAssets x={x} />}
          {isHR && <FixedAssetNotice x={x} />}
        </div>

        <div className="space-y-4 min-w-0">
          {isHR && x.confidential && <CaseAccessCard kind="exit" caseId={x.id} onChanged={() => apply()} />}
          {isHR && <Settlement x={x} />}
          {isHR && <NomineeSplit x={x} />}
          {isHR && <Letters x={x} />}
          {isHR && <PensionNotice key={`${x.id}-${x.pension?.made_on || ''}`} x={x} labels={labels} />}
          {isHR && <DeathNotice x={x} />}
          {isHR && <Counselling x={x} />}
          {isHR && x.kind !== 'death' && <ExitMeeting x={x} />}
          {x.kind !== 'death' && <Interview x={x} isHR={isHR} labels={labels} />}
          <section className="card p-4" aria-labelledby="ex-tl-title">
            <h2 id="ex-tl-title" className="section-title">What Happened</h2>
            <ExitTimeline x={x} fmtWhen={fmtWhen} />
          </section>
        </div>
      </div>
    </div>
  )
}
