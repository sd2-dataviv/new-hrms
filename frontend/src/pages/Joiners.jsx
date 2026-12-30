import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  UserPlus, Plus, Loader2, X, ArrowLeft, Search, CheckCircle2, AlertTriangle, LayoutGrid, List as ListIcon, Pencil,
  FileText, Send, Copy, Check, Download, Ban, ExternalLink, UserX, Link2, CalendarDays, MapPin, Settings2, ShieldCheck,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import LetterSignatory from '../components/LetterSignatory'
import { errorCode, errorText, fieldErrors } from '../services/errors'
import { checkField, confirmDiscard, todayISO, isoDaysFromToday } from '../services/validate'
import EmptyState from '../components/EmptyState'
import { Modal } from '../components/salaryCommon'
import { money } from '../services/money'
import { useAuth } from '../context/AuthContext'
import {
  usePeople, personText, FieldError, errProps, CHOICES, choiceLabel, anchorText, fmtDay, fmtWhen, todayIso, addDays, isoDay, useJourneyMeta,
} from '../components/journeyCommon'
import { PreboardingCard, PreboardingSettings, WelcomeNotice, absLink, copyText, messageText } from '../components/preboardingHr'
import SigningSeal from '../components/SigningSeal'
import DayOneCard from '../components/DayOneCard'          // Phase 11 D (Day 1 hire)
import { useOfferCheck, OfferMarket } from '../components/benchmarkCommon'
import { AgreementsFor } from '../components/esignCommon'   // 28 R
import { LANGS as APP_LANGS, langLabel as nameOf } from '../i18n/langs'

/* Phase 11 B: Joiners. The people HR has selected, from the offer letter to their first day.
 *   /joiners        the pipeline (board on a desktop, cards on a phone), a list view, filters; "Add a joiner";
 *                   "Pre-boarding settings" (Phase 11 C)
 *   /joiners/:id    their details (edit), where they are in the pipeline, and the offer:
 *                   make -> preview -> send a link (WhatsApp / SMS) -> they accept with a code + their name;
 *                   then pre-boarding (Phase 11 C, components/preboardingHr.jsx)
 * The server checks every rule again (duplicates, pay, statuses); these screens help HR get it right first time. */

const PIPELINE = [['selected', 'Selected'], ['offered', 'Offered'], ['accepted', 'Accepted'], ['preboarding', 'Pre-boarding'], ['ready', 'Ready'], ['hired', 'Hired']]
const CLOSED = [['declined', 'Declined'], ['expired', 'Expired'], ['dropped', 'Dropped']]
const STATUS_LABEL = Object.fromEntries([...PIPELINE, ...CLOSED])
const CLOSED_KEYS = CLOSED.map(([k]) => k)
const STATUS_TONE = {
  selected: 'bg-slate-100 text-slate-700', offered: 'bg-sky-50 text-sky-700', accepted: 'bg-emerald-50 text-emerald-700',
  preboarding: 'bg-violet-50 text-violet-700', ready: 'bg-teal-50 text-teal-700', hired: 'bg-emerald-100 text-emerald-800',
  declined: 'bg-red-50 text-red-700', expired: 'bg-amber-50 text-amber-800', dropped: 'bg-slate-100 text-slate-500',
}
const OFFER_STATUS = {
  draft: ['Draft offer', 'bg-slate-100 text-slate-700'], sent: ['Offer sent', 'bg-sky-50 text-sky-700'],
  accepted: ['Offer accepted', 'bg-emerald-50 text-emerald-700'], declined: ['Offer declined', 'bg-red-50 text-red-700'],
  expired: ['Offer expired', 'bg-amber-50 text-amber-800'], withdrawn: ['Offer withdrawn', 'bg-slate-100 text-slate-500'],
}
const SOURCES = [['walk_in', 'Walk-in'], ['referral', 'Referral'], ['agency', 'Agency'], ['portal', 'Job portal'], ['campus', 'Campus'],
  ['internship', 'Internship (offered a job)'], ['other', 'Other']]
const TRACKS = [['intern', 'Intern'], ['apprentice', 'Apprentice (Apprentices Act)']]
const INTERN_BASES = ['stipend', 'unpaid']
const LANGUAGES = APP_LANGS.map((l) => [l.code, nameOf(l.code)])
const WEEKS = [['any', 'Any joining date'], ['this', 'Joining this week'], ['next', 'Joining next week'], ['month', 'Joining this month']]
const CHIPS = [['pipeline', 'All'], ...PIPELINE, ['closed', 'Closed']]
const OFFERABLE = ['selected', 'offered', 'declined', 'expired']
const PHONE_EXAMPLE = {
  IN: '+91 98765 43210', AE: '+971 50 123 4567', SA: '+966 50 123 4567', QA: '+974 3312 3456', KW: '+965 5012 3456',
  OM: '+968 9212 3456', BH: '+973 3612 3456', JM: '+1 876 555 0123',
}
const sourceLabel = (v) => SOURCES.find(([k]) => k === v)?.[1] || String(v || '').replace(/_/g, ' ')
const langLabel = nameOf

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

// One layout at a time (not both hidden by CSS), so every test id is on the page once
function useWide(query = '(min-width: 768px)') {
  const [wide, setWide] = useState(() => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(query).matches : true))
  useEffect(() => {
    const m = window.matchMedia?.(query)
    if (!m) return undefined
    const h = () => setWide(m.matches)
    h()
    m.addEventListener?.('change', h)
    return () => m.removeEventListener?.('change', h)
  }, [query])
  return wide
}

// The server keeps UTC without a zone ("2026-11-20T10:00:00")
const utc = (s) => (s ? new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(String(s)) ? s : `${s}Z`) : null)
function timeLeft(iso) {
  const d = utc(iso)
  if (!d || Number.isNaN(d.getTime())) return ''
  const ms = d.getTime() - Date.now()
  if (ms <= 0) return 'past its date'
  const days = Math.floor(ms / 86_400_000)
  if (days === 0) return 'less than a day left'
  return `${days} day${days === 1 ? '' : 's'} left`
}

function weekRange(key) {
  const today = todayIso()
  const monday = addDays(today, -((new Date().getDay() + 6) % 7))
  if (key === 'this') return [monday, addDays(monday, 6)]
  if (key === 'next') return [addDays(monday, 7), addDays(monday, 13)]
  if (key === 'month') {
    const d = new Date()
    return [isoDay(new Date(d.getFullYear(), d.getMonth(), 1)), isoDay(new Date(d.getFullYear(), d.getMonth() + 1, 0))]
  }
  return [null, null]
}

/* ─────────────────────────────────────────────────────────────── shared lookups */

function useSites() {
  const locations = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data), staleTime: 300_000 })
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const byId = useMemo(() => Object.fromEntries((locations.data || []).map((l) => [String(l.id), l])), [locations.data])
  const entityOf = (locId) => (entities.data || []).find((e) => e.id === byId[String(locId)]?.entity_id)
  return {
    locations, entities, byId,
    countryOf: (locId) => entityOf(locId)?.country || null,
    currencyOf: (locId) => entityOf(locId)?.currency || null,
    paysHra: (locId) => (entityOf(locId)?.payroll_pack || 'india') === 'india',      // payroll adds HRA in India only
  }
}

function useLookup(key, url, enabled = true) {
  return useQuery({ queryKey: [key], queryFn: () => api.get(url).then((r) => r.data), staleTime: 300_000, enabled })
}

export function StatusBadge({ status, testid }) {
  return (
    <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${STATUS_TONE[status] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>
      {STATUS_LABEL[status] || status}
    </span>
  )
}
function OfferBadge({ offer, testid }) {
  if (!offer) return null
  const [label, tone] = OFFER_STATUS[offer.status] || [offer.status, 'bg-slate-100 text-slate-600']
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium whitespace-nowrap ${tone}`} data-testid={testid}>{label}</span>
}

// Their pay in words: "₹18,000.00 a month", "AED 90.00 a day", "Piece rate"
function payText(c, currency, india = true) {
  const amt = (v) => (currency ? money(v, currency) : Number(v || 0).toLocaleString())
  // 28 R: with no structure an Indian company's amount is Basic; gross = Basic + 40 % HRA (no HRA in the Gulf or Jamaica)
  if (india && c.pay_basis === 'monthly' && c.monthly_salary != null && !c.salary_structure_id) return `Basic ${amt(c.monthly_salary)} · gross ${amt(Math.round(Number(c.monthly_salary) * 140) / 100)} a month`
  if (c.pay_basis === 'monthly') return c.monthly_salary != null ? `${amt(c.monthly_salary)} a month${c.ctc_annual ? ` (CTC ${amt(c.ctc_annual)} a year)` : ''}` : 'Monthly (no amount)'
  if (c.pay_basis === 'daily') return c.pay_rate != null ? `${amt(c.pay_rate)} a day` : 'Daily (no rate)'
  if (c.pay_basis === 'hourly') return c.pay_rate != null ? `${amt(c.pay_rate)} an hour` : 'Hourly (no rate)'
  if (c.pay_basis === 'stipend') return c.monthly_salary != null ? `Stipend ${amt(c.monthly_salary)} a month` : 'Stipend (no amount)'
  if (c.pay_basis === 'unpaid') return 'Unpaid'
  return 'Piece rate'
}

/* ─────────────────────────────────────────────────────────────── duplicates as you type */

function useDuplicateCheck(phone, email, excludeId) {
  const p = useDebounced(phone.trim(), 400)
  const m = useDebounced(email.trim().toLowerCase(), 400)
  const usePhone = p.replace(/\D/g, '').length >= 7 ? p : ''
  const useMail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(m) ? m : ''
  return useQuery({
    queryKey: ['candidate-check', usePhone, useMail, excludeId || null],
    queryFn: () => api.get('/api/candidates/check', {
      params: { phone: usePhone || undefined, email: useMail || undefined, exclude_id: excludeId || undefined },
    }).then((r) => r.data),
    enabled: !!(usePhone || useMail),
    staleTime: 15_000,
    retry: false,
  })
}

function Duplicates({ check, rejoinId, onRejoin }) {
  if (check.isError) {
    return <LoadError compact error={check.error} onRetry={check.refetch} retrying={check.isFetching} fallback="Could not check for duplicates" testId="jn-duplicates-error" />
  }
  const d = check.data
  if (!d || (!d.candidates?.length && !d.employees?.length && !d.former?.length)) return null
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 space-y-2 text-sm" role="status" aria-live="polite" data-testid="jn-duplicates">
      <p className="font-medium text-amber-900 flex items-center gap-1.5"><AlertTriangle size={15} aria-hidden="true" /> Someone has this phone or email</p>
      <ul className="space-y-2">
        {(d.employees || []).map((e) => (
          <li key={`e${e.id}`} className="text-red-800" data-testid={`jn-dup-employee-${e.id}`}>
            <b>{e.name}</b>{e.employee_code ? <span dir="ltr"> (#{e.employee_code})</span> : null} already works here{e.designation ? ` as ${e.designation}` : ''}.
            {' '}They can't be added as a joiner. <Link to={`/employees/${e.id}`} className="font-medium underline">Open their record</Link>
          </li>
        ))}
        {(d.candidates || []).map((c) => (
          <li key={`c${c.id}`} className="text-amber-900" data-testid={`jn-dup-candidate-${c.id}`}>
            <b>{c.name}</b> is already a joiner: {STATUS_LABEL[c.status]?.toLowerCase() || c.status}{c.designation ? ` (${c.designation})` : ''}.
            {' '}<Link to={`/joiners/${c.id}`} className="font-medium underline">Open {c.name}</Link>
          </li>
        ))}
        {(d.former || []).map((e) => (
          <li key={`f${e.id}`} className="text-amber-900 flex flex-wrap items-center gap-x-2 gap-y-1" data-testid={`jn-dup-former-${e.id}`}>
            <span><b>{e.name}</b>{e.employee_code ? <span dir="ltr"> (#{e.employee_code})</span> : null} worked here before.</span>
            {String(rejoinId) === String(e.id) ? (
              <span className="inline-flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 font-medium text-emerald-700" data-testid={`jn-rejoin-linked-${e.id}`}><CheckCircle2 size={14} aria-hidden="true" /> Linked to the old record</span>
                <button type="button" className="btn-secondary px-2 py-1 text-xs min-h-11 sm:min-h-0" onClick={() => onRejoin('')}>Unlink</button>
              </span>
            ) : (
              <button type="button" className="btn-secondary px-2 py-1 text-xs min-h-11 sm:min-h-0" data-testid={`jn-rejoin-${e.id}`} onClick={() => onRejoin(String(e.id))}>
                <Link2 size={13} aria-hidden="true" /> Rejoining? Link to the Old Record
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── add / edit */

const FIELD_IDS = {
  name: 'jn-name', phone: 'jn-phone', email: 'jn-email', location_id: 'jn-site', department: 'jn-department', designation: 'jn-designation',
  reporting_manager_id: 'jn-manager', shift_id: 'jn-shift', employment_type: 'jn-employment', grade_id: 'jn-grade', pay_basis: 'jn-basis',
  monthly_salary: 'jn-salary', pay_rate: 'jn-rate', joining_date: 'jn-joining', source: 'jn-source', referred_by_id: 'jn-referrer',
  salary_structure_id: 'jn-structure', ctc_annual: 'jn-ctc',
  agency_id: 'jn-agency', language: 'jn-language', notes: 'jn-notes', rejoin_of_id: 'jn-phone',
  internship_track: 'jn-track', internship_end: 'jn-intern-end', mentor_id: 'jn-mentor', college: 'jn-college-name',
  'college.name': 'jn-college-name', 'college.course': 'jn-college-course',
  'college.coordinator_name': 'jn-college-coordinator', 'college.coordinator_email': 'jn-college-email',
}
const REQUIRED = ['name', 'phone', 'location_id', 'designation', 'joining_date', 'monthly_salary', 'ctc_annual', 'pay_rate', 'internship_end']
const str = (v) => (v === null || v === undefined ? '' : String(v))
const toForm = (c) => ({
  name: c?.name || '', phone: c?.phone || '', email: c?.email || '', location_id: str(c?.location_id), department: c?.department || '',
  designation: c?.designation || '', reporting_manager_id: str(c?.reporting_manager?.id), shift_id: str(c?.shift_id),
  employment_type: c?.employment_type || 'full_time', grade_id: str(c?.grade_id), pay_basis: c?.pay_basis || 'monthly', monthly_salary: str(c?.monthly_salary),
  salary_structure_id: str(c?.salary_structure_id), ctc_annual: str(c?.ctc_annual),
  pay_rate: str(c?.pay_rate), joining_date: c?.joining_date || '', source: c?.source || 'walk_in', referred_by_id: str(c?.referred_by?.id),
  agency_id: str(c?.agency_id), rejoin_of_id: str(c?.rejoin_of_id), language: c?.language || 'en', notes: c?.notes || '',
  internship_track: c?.internship_track || 'intern', internship_end: c?.internship_end || '', mentor_id: str(c?.mentor?.id),
  college_name: c?.college?.name || '', college_course: c?.college?.course || '',
  college_coordinator: c?.college?.coordinator_name || '', college_email: c?.college?.coordinator_email || '',
})
const num = (v) => (v === '' || v === null || v === undefined ? null : Number(v))
const toBody = (f, pay = false) => ({
  name: f.name.trim().replace(/\s+/g, ' '), phone: f.phone.trim(), email: f.email.trim() || null, location_id: num(f.location_id),
  department: f.department.trim() || null, designation: f.designation.trim().replace(/\s+/g, ' '), reporting_manager_id: num(f.reporting_manager_id),
  shift_id: num(f.shift_id), employment_type: f.employment_type, grade_id: num(f.grade_id), pay_basis: f.pay_basis,
  // On a structure the server works the gross out from the CTC
  ...(pay && f.pay_basis === 'monthly' && f.salary_structure_id ? {}
    : { monthly_salary: f.pay_basis === 'monthly' || f.pay_basis === 'stipend' ? num(f.monthly_salary) : null }),
  pay_rate: f.pay_basis === 'daily' || f.pay_basis === 'hourly' ? num(f.pay_rate) : null,
  ...(pay ? {
    salary_structure_id: f.pay_basis === 'monthly' ? num(f.salary_structure_id) : null,
    ctc_annual: f.pay_basis === 'monthly' && f.salary_structure_id ? num(f.ctc_annual) : null,
  } : {}),
  joining_date: f.joining_date, source: f.source, referred_by_id: f.source === 'referral' ? num(f.referred_by_id) : null,
  agency_id: f.source === 'agency' ? num(f.agency_id) : null, rejoin_of_id: num(f.rejoin_of_id), language: f.language,
  notes: f.notes.trim() || null,
  ...(f.employment_type === 'intern' ? {
    internship_track: f.internship_track || 'intern', internship_end: f.internship_end || null, mentor_id: num(f.mentor_id),
    college: (f.college_name || f.college_course || f.college_coordinator || f.college_email) ? {
      name: f.college_name.trim() || null, course: f.college_course.trim() || null,
      coordinator_name: f.college_coordinator.trim() || null, coordinator_email: f.college_email.trim() || null } : null,
  } : { internship_track: null, internship_end: null, mentor_id: null, college: null }),
})

function validate(f, dup, joinedBefore) {
  const e = {}
  if (f.name.trim().length < 2) e.name = 'Type their full name.'
  if (f.phone.replace(/\D/g, '').length < 6) e.phone = 'Type their mobile number with the country code.'
  else if (checkField(f.phone, { pattern: 'phone' })) e.phone = checkField(f.phone, { pattern: 'phone' })
  if (f.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim())) e.email = 'Check the email address (e.g. name@example.com).'
  if (!f.location_id) e.location_id = 'Choose the site they will work at.'
  if (f.designation.trim().length < 2) e.designation = 'Type the job, e.g. Machine operator.'
  if (!f.joining_date) e.joining_date = 'Pick the joining day.'
  else if (f.joining_date !== joinedBefore && f.joining_date < todayISO()) e.joining_date = 'Choose today or a later day.'
  else if (f.joining_date !== joinedBefore && f.joining_date > isoDaysFromToday(366)) e.joining_date = 'Choose a day within the next year.'
  if (f.pay_basis === 'monthly' && f.salary_structure_id) {
    if (!(Number(f.ctc_annual) > 0)) e.ctc_annual = 'Enter the CTC a year.'
    else if (Number(f.ctc_annual) > 1_000_000_000) e.ctc_annual = '1,00,00,00,000 or less.'
  } else if (f.pay_basis === 'monthly' && !(Number(f.monthly_salary) > 0)) e.monthly_salary = 'Enter the monthly salary.'
  if (f.pay_basis === 'stipend' && !(Number(f.monthly_salary) > 0)) e.monthly_salary = 'Enter the monthly stipend.'
  if (!e.monthly_salary && !e.ctc_annual && Number(f.monthly_salary) > 10_000_000) e.monthly_salary = '1,00,00,000 or less.'
  if (INTERN_BASES.includes(f.pay_basis) && f.employment_type !== 'intern') e.pay_basis = 'A stipend or unpaid is only for interns.'
  if (f.employment_type === 'intern') {
    if (!f.internship_end) e.internship_end = 'Pick the last day of the internship.'
    else if (f.joining_date && f.internship_end <= f.joining_date) e.internship_end = 'The last day must be after the joining day.'
    else if (f.joining_date && (new Date(f.internship_end) - new Date(f.joining_date)) / 86_400_000 > 4 * 366) e.internship_end = 'At most 4 years (an apprenticeship\'s longest).'
    if (f.college_email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.college_email.trim())) e['college.coordinator_email'] = 'Check the email address.'
  }
  if ((f.pay_basis === 'daily' || f.pay_basis === 'hourly') && !(Number(f.pay_rate) > 0)) e.pay_rate = `Enter the ${f.pay_basis === 'daily' ? 'daily' : 'hourly'} rate.`
  else if ((f.pay_basis === 'daily' || f.pay_basis === 'hourly') && Number(f.pay_rate) > 1_000_000) e.pay_rate = '10,00,000 or less.'
  if (dup?.employees?.length) {
    const x = dup.employees[0]
    e.phone = e.phone || `${x.name} already works here with this phone or email.`
  }
  return e
}

export function JoinerForm({ candidate, onSaved, onCancel }) {
  const qc = useQueryClient()
  const editing = !!candidate
  const [form, setForm] = useState(() => toForm(candidate))
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const sites = useSites()
  const people = usePeople(true)
  const shifts = useLookup('shifts', '/api/shifts')
  const agencies = useLookup('agencies', '/api/agencies')
  const check = useDuplicateCheck(form.phone, form.email, candidate?.id)
  const dup = check.data
  const { can } = useAuth()
  const payHr = can('payroll.compute')
  const meta = useJourneyMeta()                    // Phase 5: the active grades (steps and documents only some grades get)
  const grades = meta.grades
  const structures = useQuery({
    queryKey: ['salary-structures', false],
    queryFn: () => api.get('/api/salary/structures').then((r) => r.data),
    enabled: payHr, staleTime: 60_000,
  })

  // Reloaded after someone else's change (412): start from their version
  const version = candidate?.version
  useEffect(() => { if (candidate) setForm(toForm(candidate)) }, [version]) // eslint-disable-line react-hooks/exhaustive-deps

  const list = people.data || []
  const managers = list.filter((p) => p.role === 'manager' || p.role === 'admin')
  const departments = useMemo(() => [...new Set(list.map((p) => p.department).filter(Boolean))].sort(), [list])
  const activeSites = (sites.locations.data || []).filter((l) => l.is_active !== false || String(l.id) === form.location_id)
  // Only the shifts of the chosen site's company (or for every company): not every shift there is
  const siteEntity = (sites.locations.data || []).find((l) => String(l.id) === String(form.location_id))?.entity_id ?? null
  const activeShifts = (shifts.data || []).filter((s) => String(s.id) === form.shift_id
    || (s.is_active !== false && (s.entity_id == null || (siteEntity != null && s.entity_id === siteEntity))))
  const activeAgencies = (agencies.data || []).filter((a) => a.is_active !== false || String(a.id) === form.agency_id)
  const country = sites.countryOf(form.location_id)
  const example = PHONE_EXAMPLE[country] || PHONE_EXAMPLE.IN
  const blocked = !!dup?.employees?.length
  const india = sites.paysHra(form.location_id)              // salary structures and Basic + 40 % HRA: India only
  const onStructure = payHr && india && form.pay_basis === 'monthly' && !!form.salary_structure_id
  const basicOnly = india && form.pay_basis === 'monthly' && !form.salary_structure_id
  useEffect(() => {
    if (!india) setForm((f) => (f.salary_structure_id ? { ...f, salary_structure_id: '', ctc_annual: '' } : f))
  }, [india])
  const ctcAsked = useDebounced(onStructure ? form.ctc_annual : '', 400)
  const ctcPreview = useQuery({
    queryKey: ['jn-ctc-preview', form.salary_structure_id, ctcAsked, siteEntity],
    queryFn: () => api.post('/api/salary/calculator', {
      structure_id: Number(form.salary_structure_id), ctc_annual: Number(ctcAsked), entity_id: siteEntity,
    }).then((r) => r.data),
    enabled: onStructure && Number(ctcAsked) > 0, retry: false, staleTime: 30_000,
  })
  const previewGross = ctcPreview.data?.gross
  useEffect(() => {
    if (onStructure && previewGross != null) setForm((f) => (f.monthly_salary === String(previewGross) ? f : { ...f, monthly_salary: String(previewGross) }))
  }, [onStructure, previewGross])
  // 28 Q: a warning against the market, never a block
  const offerCheck = useOfferCheck({
    designation: form.designation, location_id: form.location_id,
    monthly: form.pay_basis === 'monthly' ? form.monthly_salary : null, ctc_year: onStructure ? form.ctc_annual : null,
  })

  const save = useMutation({
    mutationFn: async (body) => {
      if (!editing) return (await api.post('/api/candidates', body)).data
      return (await api.put(`/api/candidates/${candidate.id}`, body, { headers: { 'If-Match': `"${candidate.version}"` } })).data
    },
    onSuccess: (data, body) => {
      qc.invalidateQueries({ queryKey: ['candidates'] })
      qc.invalidateQueries({ queryKey: ['candidate-check'] })
      if (data?.id) qc.setQueryData(['candidate', String(data.id)], data)
      if (editing) {
        // Phase 5: a new grade adds or skips the journey's grade steps and owed documents (the server does it)
        for (const key of [['journey'], ['journeys'], ['journey-tasks'], ['inbox'], ['inbox-count'], ['preboarding', String(candidate.id)], ['hire-check', candidate.id]]) {
          qc.invalidateQueries({ queryKey: key })
        }
      }
      toast.success(editing ? ('grade_id' in (body || {}) ? 'Saved: the steps and documents follow the new grade' : 'Saved') : `${data?.name || 'Joiner'} added`)
      setErrors({})
      setFormError('')
      onSaved?.(data)
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      const known = Object.keys(fe).filter((k) => FIELD_IDS[k])
      setErrors(Object.fromEntries(known.map((k) => [k, fe[k]])))
      const text = errorText(e, editing ? 'Could not save the changes' : 'Could not add the joiner')
      const conflict = errorCode(e) === 'edit_conflict' && editing
      setFormError(conflict ? `${text} Their latest details are loaded below: make your change again.`
        : known.length && known.length === Object.keys(fe).length ? '' : text)
      if (known[0]) document.getElementById(FIELD_IDS[known[0]])?.focus()
      if (conflict) qc.invalidateQueries({ queryKey: ['candidate', String(candidate.id)] })
      toast.error(text)
    },
  })

  const set = (k) => (e) => { const v = e.target.value; setForm((f) => ({ ...f, [k]: v })); if (errors[k]) setErrors((x) => ({ ...x, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = validate(form, dup, candidate?.joining_date)
    setErrors(errs)
    setFormError(blocked ? `${dup.employees[0].name} already works here with this phone or email. Open their employee record instead of adding them again.` : '')
    const first = Object.keys(FIELD_IDS).find((k) => errs[k])
    if (first) { document.getElementById(FIELD_IDS[first])?.focus(); return }
    let body = toBody(form, payHr)
    if (editing) {
      const before = toBody(toForm(candidate), payHr)
      body = Object.fromEntries(Object.entries(body).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(before[k])))
      if (!Object.keys(body).length) { setFormError('Nothing has changed.'); return }
    }
    save.mutate(body)
  }

  const dirty = JSON.stringify(form) !== JSON.stringify(toForm(candidate))
  const cancel = onCancel ? () => { if (confirmDiscard(dirty)) onCancel() } : null
  const sel = 'input min-h-11 sm:min-h-0'
  const field = (key, label, input, hint, optional) => (
    <div>
      <label className={`label ${REQUIRED.includes(key) ? 'label-req' : ''}`} htmlFor={FIELD_IDS[key]}>{label}{optional && <span className="font-normal text-slate-400"> (optional)</span>}</label>
      {input}
      {hint && <p className="text-xs text-slate-400 mt-1">{hint}</p>}
      <FieldError id={`${FIELD_IDS[key]}-error`} text={errors[key]} />
    </div>
  )
  const ep = (key) => errProps(FIELD_IDS[key], errors[key])

  return (
    <form onSubmit={submit} className="card p-4 space-y-4" data-testid="joiner-form" noValidate aria-labelledby="joiner-form-title">
      <div className="flex items-start justify-between gap-3">
        <h2 id="joiner-form-title" className="text-base font-semibold text-slate-900 flex items-center gap-2">
          {editing ? <Pencil size={16} className="text-brand-600" aria-hidden="true" /> : <UserPlus size={16} className="text-brand-600" aria-hidden="true" />}
          {editing ? `Edit ${candidate.name}` : 'Add a Joiner'}
        </h2>
        {onCancel && (
          <button type="button" className="p-2 -m-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
            onClick={cancel} aria-label={editing ? 'Stop editing' : 'Close the form'}>
            <X size={18} />
          </button>
        )}
      </div>

      <fieldset className="space-y-3">
        <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">The Person</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {field('name', 'Full name', <input id="jn-name" className={sel} maxLength={120} autoComplete="off" value={form.name} onChange={set('name')} {...ep('name')} />,
            'As it should be on the offer letter.')}
          {field('phone', 'Mobile number',
            <input id="jn-phone" type="tel" inputMode="tel" dir="ltr" className={`${sel} text-start`} maxLength={20} placeholder={example} value={form.phone} onChange={set('phone')} {...ep('phone')} />,
            `With the country code, e.g. ${example}. The offer link goes here.`)}
          {field('email', 'Email', <input id="jn-email" type="email" dir="ltr" className={`${sel} text-start`} maxLength={120} value={form.email} onChange={set('email')} {...ep('email')} />, null, true)}
          {field('language', 'Messages and the letter page in',
            <select id="jn-language" className={sel} value={form.language} onChange={set('language')} {...ep('language')}>
              {LANGUAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>)}
        </div>
        {check.isFetching && !dup && <p className="text-xs text-slate-400 flex items-center gap-1" role="status"><Loader2 size={12} className="animate-spin" aria-hidden="true" /> Checking for duplicates…</p>}
        <Duplicates check={check} rejoinId={form.rejoin_of_id} onRejoin={(id) => setForm((f) => ({ ...f, rejoin_of_id: id }))} />
        {form.rejoin_of_id && !(dup?.former || []).some((e) => String(e.id) === form.rejoin_of_id) && (
          <p className="text-xs text-slate-500 flex flex-wrap items-center gap-2" data-testid="jn-rejoin-current">
            Rejoining: linked to <Link to={`/employees/${form.rejoin_of_id}`} className="underline">their old record</Link>
            <button type="button" className="btn-secondary px-2 py-1 text-xs min-h-11 sm:min-h-0" onClick={() => setForm((f) => ({ ...f, rejoin_of_id: '' }))}>Unlink</button>
          </p>
        )}
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">The Job</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {field('location_id', 'Site',
            <>
              <select id="jn-site" className={sel} value={form.location_id} onChange={set('location_id')} disabled={sites.locations.isLoading} {...ep('location_id')}>
                <option value="">{sites.locations.isLoading ? 'Loading sites…' : 'Choose the site'}</option>
                {activeSites.map((l) => <option key={l.id} value={String(l.id)}>{l.name}{l.entity ? ` (${l.entity})` : ''}</option>)}
              </select>
              {sites.locations.isError && <LoadError compact error={sites.locations.error} onRetry={sites.locations.refetch} retrying={sites.locations.isFetching} fallback="Could not load the sites" testId="jn-sites-error" />}
            </>)}
          {field('designation', 'Job (designation)', <input id="jn-designation" className={sel} maxLength={100} placeholder="e.g. Machine operator" value={form.designation} onChange={set('designation')} {...ep('designation')} />)}
          {field('department', 'Department',
            <>
              <input id="jn-department" className={sel} maxLength={100} list="jn-department-list" value={form.department} onChange={set('department')} {...ep('department')} />
              <datalist id="jn-department-list">{departments.map((d) => <option key={d} value={d} />)}</datalist>
            </>, null, true)}
          {field('reporting_manager_id', 'Manager',
            <>
              <select id="jn-manager" className={sel} value={form.reporting_manager_id} onChange={set('reporting_manager_id')} disabled={people.isLoading} {...ep('reporting_manager_id')}>
                <option value="">{people.isLoading ? 'Loading people…' : 'No manager yet'}</option>
                {managers.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
                {form.reporting_manager_id && !people.isLoading && !managers.some((p) => String(p.id) === form.reporting_manager_id) && (
                  <option value={form.reporting_manager_id}>{candidate?.reporting_manager?.name || `Employee ${form.reporting_manager_id}`}</option>
                )}
              </select>
              {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the managers" testId="jn-people-error" />}
            </>, null, true)}
          {field('shift_id', 'Shift',
            <>
              <select id="jn-shift" className={sel} value={form.shift_id} onChange={set('shift_id')} disabled={shifts.isLoading} {...ep('shift_id')}>
                <option value="">{shifts.isLoading ? 'Loading shifts…' : 'The site\'s default shift'}</option>
                {activeShifts.map((s) => <option key={s.id} value={String(s.id)}>{s.name}{s.start_time && s.end_time ? ` (${s.start_time}–${s.end_time})` : ''}</option>)}
              </select>
              {shifts.isError && <LoadError compact error={shifts.error} onRetry={shifts.refetch} retrying={shifts.isFetching} fallback="Could not load the shifts" testId="jn-shifts-error" />}
            </>, null, true)}
          {field('employment_type', 'Employment',
            <select id="jn-employment" className={sel} value={form.employment_type} onChange={set('employment_type')} {...ep('employment_type')}>
              {CHOICES.employment_type.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>)}
          {(grades.length > 0 || form.grade_id || !meta.query.isSuccess) && field('grade_id', 'Grade',
            <>
              <select id="jn-grade" className={sel} value={form.grade_id} onChange={set('grade_id')} disabled={meta.query.isLoading} data-testid="jn-grade" {...ep('grade_id')}>
                <option value="">{meta.query.isLoading ? 'Loading grades…' : 'No grade'}</option>
                {grades.map((g) => <option key={g.id} value={String(g.id)}>{g.name}</option>)}
                {form.grade_id && !meta.query.isLoading && !grades.some((g) => String(g.id) === form.grade_id) && <option value={form.grade_id}>Grade {form.grade_id}</option>}
              </select>
              {meta.query.isError && <LoadError compact error={meta.query.error} onRetry={meta.query.refetch} retrying={meta.query.isFetching} fallback="Could not load the grades" testId="jn-grades-error" />}
            </>,
            editing && ['accepted', 'preboarding', 'ready'].includes(candidate.status)
              ? 'A change adds or skips the journey steps and documents set for some grades.' : 'Some journey steps and documents are only for some grades.', true)}
          {field('joining_date', 'Joining day', <input id="jn-joining" type="date" className={sel} min={form.joining_date && form.joining_date === candidate?.joining_date ? undefined : todayISO()} max={isoDaysFromToday(366)} value={form.joining_date} onChange={set('joining_date')} {...ep('joining_date')} />)}
        </div>
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">Pay</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {field('pay_basis', 'Paid',
            <select id="jn-basis" className={sel} value={form.pay_basis} onChange={set('pay_basis')} {...ep('pay_basis')}>
              {CHOICES.pay_basis.filter(([v]) => form.employment_type === 'intern' || !INTERN_BASES.includes(v) || v === form.pay_basis)
                .map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>)}
          {(form.pay_basis === 'monthly' || form.pay_basis === 'stipend') && field('monthly_salary', `${form.pay_basis === 'stipend' ? 'Monthly stipend' : basicOnly ? 'Monthly basic (no structure)' : 'Monthly salary'}${sites.currencyOf(form.location_id) ? ` (${sites.currencyOf(form.location_id)})` : ''}`,
            <input id="jn-salary" type="number" inputMode="decimal" min="0" max="10000000" step="any" dir="ltr" className={`${sel} text-start ${onStructure ? 'bg-slate-50' : ''}`} value={form.monthly_salary}
              onChange={set('monthly_salary')} readOnly={onStructure} aria-readonly={onStructure || undefined} {...ep('monthly_salary')} />,
            onStructure ? 'Worked out from the CTC' : basicOnly ? 'Gross = basic + 40 % HRA' : null)}
          {payHr && india && form.pay_basis === 'monthly' && field('salary_structure_id', 'Salary structure',
            <>
              <select id="jn-structure" className={sel} value={form.salary_structure_id} onChange={set('salary_structure_id')} disabled={structures.isLoading} {...ep('salary_structure_id')}>
                <option value="">{structures.isLoading ? 'Loading structures…' : "None: today's rule (Basic + 40 % HRA)"}</option>
                {(structures.data || []).filter((x) => String(x.id) === form.salary_structure_id || (x.is_active && (x.entity_id == null || siteEntity == null || x.entity_id === siteEntity)))
                  .map((x) => <option key={x.id} value={String(x.id)}>{x.name}</option>)}
              </select>
              {structures.isError && <LoadError compact error={structures.error} onRetry={structures.refetch} retrying={structures.isFetching} fallback="Could not load the salary structures" testId="jn-structures-error" />}
            </>, null, true)}
          {onStructure && field('ctc_annual', `CTC a year${sites.currencyOf(form.location_id) ? ` (${sites.currencyOf(form.location_id)})` : ''}`,
            <input id="jn-ctc" type="number" inputMode="decimal" min="0" max="1000000000" step="any" dir="ltr" className={`${sel} text-start`} value={form.ctc_annual} onChange={set('ctc_annual')} {...ep('ctc_annual')} />)}
          {(form.pay_basis === 'daily' || form.pay_basis === 'hourly') && field('pay_rate', `${form.pay_basis === 'daily' ? 'Rate per day' : 'Rate per hour'}${sites.currencyOf(form.location_id) ? ` (${sites.currencyOf(form.location_id)})` : ''}`,
            <input id="jn-rate" type="number" inputMode="decimal" min="0" max="1000000" step="any" dir="ltr" className={`${sel} text-start`} value={form.pay_rate} onChange={set('pay_rate')} {...ep('pay_rate')} />)}
          {onStructure && Number(ctcAsked) > 0 && (
            <div className="sm:col-span-2 lg:col-span-3 rounded-lg bg-slate-50 px-3 py-2 text-sm" role="status" aria-live="polite" data-testid="jn-ctc-preview">
              {ctcPreview.isFetching && !ctcPreview.data ? (
                <span className="text-slate-500 inline-flex items-center gap-1.5"><Loader2 size={13} className="animate-spin" aria-hidden="true" /> Working out the pay…</span>
              ) : ctcPreview.isError ? (
                <span className="text-red-700">{errorText(ctcPreview.error, 'Could not work out the pay')}</span>
              ) : ctcPreview.data ? (
                <span className="flex flex-wrap gap-x-4 gap-y-1 text-slate-700">
                  <span>Gross <b dir="ltr">{money(ctcPreview.data.gross, ctcPreview.data.currency)}</b> a month</span>
                  <span>Take-home about <b dir="ltr">{money(ctcPreview.data.take_home?.take_home, ctcPreview.data.currency)}</b> a month</span>
                  <span>CTC <b dir="ltr">{money(ctcPreview.data.ctc_annual, ctcPreview.data.currency)}</b> a year</span>
                  {(ctcPreview.data.warnings || []).map((w) => <span key={w} className="basis-full text-xs text-amber-800">{w}</span>)}
                </span>
              ) : null}
            </div>
          )}
          <OfferMarket check={offerCheck} className="sm:col-span-2 lg:col-span-3 empty:hidden" testid="jn-market" />
          {form.pay_basis === 'piece' && <p className="text-sm text-slate-500 self-end pb-2">Paid by the site's piece-rate card; the letter says so.</p>}
          {form.pay_basis === 'unpaid' && <p className="text-sm text-slate-500 self-end pb-2">No stipend. Attendance is still kept, for the certificate.</p>}
        </div>
      </fieldset>

      {form.employment_type === 'intern' && (
        <fieldset className="space-y-3" data-testid="jn-internship">
          <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">Internship</legend>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {field('internship_track', 'Kind',
              <select id="jn-track" className={sel} value={form.internship_track} onChange={set('internship_track')} {...ep('internship_track')}>
                {TRACKS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>)}
            {field('internship_end', 'Last day',
              <input id="jn-intern-end" type="date" className={sel} value={form.internship_end} min={form.joining_date || undefined}
                onChange={set('internship_end')} {...ep('internship_end')} />)}
            {field('mentor_id', 'Mentor',
              <select id="jn-mentor" className={sel} value={form.mentor_id} onChange={set('mentor_id')} disabled={people.isLoading} {...ep('mentor_id')}>
                <option value="">{people.isLoading ? 'Loading people…' : 'Choose later (on Day 1)'}</option>
                {list.filter((p) => p.is_active !== false).map((p) => <option key={p.id} value={String(p.id)}>{p.name}{p.designation ? ` · ${p.designation}` : ''}</option>)}
              </select>, null, true)}
            {field('college.name', 'College / institute',
              <input id="jn-college-name" className={sel} maxLength={120} value={form.college_name} onChange={set('college_name')} placeholder="e.g. COEP Pune" {...ep('college.name')} />, null, true)}
            {field('college.course', 'Course',
              <input id="jn-college-course" className={sel} maxLength={120} value={form.college_course} onChange={set('college_course')} placeholder="e.g. B.Tech Mechanical" {...ep('college.course')} />, null, true)}
            {field('college.coordinator_name', 'College coordinator',
              <input id="jn-college-coordinator" className={sel} maxLength={120} value={form.college_coordinator} onChange={set('college_coordinator')} {...ep('college.coordinator_name')} />, null, true)}
            {field('college.coordinator_email', "Coordinator's email",
              <input id="jn-college-email" type="email" dir="ltr" className={`${sel} text-start`} maxLength={254} value={form.college_email} onChange={set('college_email')} {...ep('college.coordinator_email')} />, null, true)}
          </div>
          {form.internship_track === 'apprentice' && (
            <p className="text-sm text-slate-500">An apprentice's contract is registered on the government apprenticeship portal; the letter says so.</p>
          )}
        </fieldset>
      )}

      <fieldset className="space-y-3">
        <legend className="text-xs font-semibold uppercase tracking-wider text-slate-500">How We Found Them</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {field('source', 'Source',
            <select id="jn-source" className={sel} value={form.source} onChange={set('source')} {...ep('source')}>
              {SOURCES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>)}
          {form.source === 'referral' && field('referred_by_id', 'Referred by',
            <select id="jn-referrer" className={sel} value={form.referred_by_id} onChange={set('referred_by_id')} disabled={people.isLoading} {...ep('referred_by_id')}>
              <option value="">{people.isLoading ? 'Loading people…' : 'Choose the employee'}</option>
              {list.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
            </select>, null, true)}
          {form.source === 'agency' && field('agency_id', 'Agency',
            <>
              <select id="jn-agency" className={sel} value={form.agency_id} onChange={set('agency_id')} disabled={agencies.isLoading} {...ep('agency_id')}>
                <option value="">{agencies.isLoading ? 'Loading agencies…' : 'Choose the agency'}</option>
                {activeAgencies.map((a) => <option key={a.id} value={String(a.id)}>{a.name}</option>)}
              </select>
              {agencies.isError && <LoadError compact error={agencies.error} onRetry={agencies.refetch} retrying={agencies.isFetching} fallback="Could not load the agencies" testId="jn-agencies-error" />}
            </>, null, true)}
          <div className="sm:col-span-2 lg:col-span-3">
            <label className="label" htmlFor="jn-notes">Notes <span className="font-normal text-slate-400">(optional, HR only)</span></label>
            <textarea id="jn-notes" className="input min-h-[4.5rem]" rows={2} maxLength={2000} value={form.notes} onChange={set('notes')} {...ep('notes')} />
            <FieldError id="jn-notes-error" text={errors.notes} />
          </div>
        </div>
      </fieldset>

      {editing && ['offered'].includes(candidate.status) && (
        <p className="text-xs text-amber-800 rounded-lg bg-amber-50 px-3 py-2">
          Changing the job, site, department, pay, employment or joining day withdraws the offer that was sent; you then make a new one.
        </p>
      )}
      {formError && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="joiner-form-error">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{formError}</span>
        </p>
      )}
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        {onCancel && <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={cancel}>Cancel</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="jn-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : editing ? <CheckCircle2 size={15} aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />}
          {save.isPending ? 'Saving…' : editing ? 'Save Changes' : 'Add Joiner'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the pipeline */

function JoinerCard({ c, showStatus }) {
  const o = c.offer
  const open = o && (o.status === 'sent' || o.status === 'draft')
  return (
    <li data-testid={`joiner-${c.id}`}>
      <Link to={`/joiners/${c.id}`} className="card block p-3 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 min-h-11">
        <div className="flex flex-wrap items-center gap-1.5">
          <p className="font-medium text-slate-900 me-auto min-w-0 break-words">{c.name}</p>
          {showStatus && <StatusBadge status={c.status} testid={`joiner-status-${c.id}`} />}
        </div>
        <p className="text-xs text-slate-500 mt-0.5 break-words">{c.designation}{c.location ? ` · ${c.location}` : ''}</p>
        <p className="text-xs text-slate-600 mt-1 flex items-center gap-1" data-testid={`joiner-joins-${c.id}`}>
          <CalendarDays size={12} aria-hidden="true" /> {anchorText('onboarding', c.joining_date)}
        </p>
        {o && (
          <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
            <OfferBadge offer={o} testid={`joiner-offer-${c.id}`} />
            {open && o.expires_at && <span className="text-slate-500" data-testid={`joiner-days-left-${c.id}`}>{timeLeft(o.expires_at)}</span>}
          </p>
        )}
      </Link>
    </li>
  )
}

function Board({ items, columns }) {
  return (
    <div className="flex gap-3 overflow-x-auto pb-2 -mx-1 px-1" data-testid="joiners-board">
      {columns.map(([key, label]) => {
        const rows = items.filter((c) => c.status === key)
        return (
          <section key={key} className="w-60 shrink-0 lg:flex-1 lg:w-auto lg:min-w-[8.5rem] 2xl:min-w-[11rem] rounded-xl bg-slate-50 border border-slate-100 p-2"
            aria-labelledby={`jn-col-${key}`} data-testid={`joiners-col-${key}`}>
            <h2 id={`jn-col-${key}`} className="flex items-center justify-between px-1 pb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              {label} <span className="tabular-nums text-slate-400">{rows.length}</span>
            </h2>
            {rows.length === 0 ? <p className="px-1 pb-2 text-xs text-slate-400">No one here</p> : (
              <ul className="space-y-2">{rows.map((c) => <JoinerCard key={c.id} c={c} showStatus={CLOSED_KEYS.includes(key)} />)}</ul>
            )}
          </section>
        )
      })}
    </div>
  )
}

function Table({ items }) {
  return (
    <div className="card overflow-x-auto" data-testid="joiners-table">
      <table className="w-full min-w-full text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-500">
          <tr>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Name</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Job · Site</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Joins</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Status</th>
            <th scope="col" className="px-4 py-2 text-start font-semibold">Offer</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((c) => {
            const o = c.offer
            return (
              <tr key={c.id} data-testid={`joiner-${c.id}`} className="hover:bg-slate-50/60">
                <td className="px-4 py-2.5"><Link to={`/joiners/${c.id}`} className="font-medium text-slate-900 hover:underline">{c.name}</Link></td>
                <td className="px-4 py-2.5 text-slate-600">{c.designation}{c.location ? ` · ${c.location}` : ''}</td>
                <td className="px-4 py-2.5 text-slate-600 whitespace-nowrap" data-testid={`joiner-joins-${c.id}`}>{anchorText('onboarding', c.joining_date)}</td>
                <td className="px-4 py-2.5"><StatusBadge status={c.status} testid={`joiner-status-${c.id}`} /></td>
                <td className="px-4 py-2.5">
                  <span className="flex flex-wrap items-center gap-1.5 text-xs">
                    {o ? <OfferBadge offer={o} testid={`joiner-offer-${c.id}`} /> : <span className="text-slate-400">No offer yet</span>}
                    {o && (o.status === 'sent' || o.status === 'draft') && o.expires_at && <span className="text-slate-500" data-testid={`joiner-days-left-${c.id}`}>{timeLeft(o.expires_at)}</span>}
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

const VIEW_KEY = 'joiners-view'
function savedView() {
  try { return localStorage.getItem(VIEW_KEY) === 'list' ? 'list' : 'board' } catch { return 'board' }
}

export default function Joiners() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const adding = params.get('add') === '1'
  const wide = useWide()
  const sites = useSites()
  const [q, setQ] = useState('')
  const [site, setSite] = useState('')
  const [week, setWeek] = useState('any')
  const [chip, setChip] = useState('pipeline')
  const [view, setViewState] = useState(savedView)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [sealOpen, setSealOpen] = useState(false)
  const setView = (v) => { setViewState(v); try { localStorage.setItem(VIEW_KEY, v) } catch { /* private mode */ } }
  const term = useDebounced(q.trim())
  const [from, to] = weekRange(week)
  const single = chip !== 'pipeline' && chip !== 'closed'
  const list = useQuery({
    queryKey: ['candidates', { status: single ? chip : 'all', q: term, site, from, to }],
    queryFn: () => api.get('/api/candidates', {
      params: { status: single ? chip : 'all', q: term || undefined, location_id: site || undefined, joining_from: from || undefined, joining_to: to || undefined },
    }).then((r) => r.data),
    placeholderData: (prev) => prev,
    enabled: !adding,
  })
  const counts = list.data?.counts || {}
  const items = list.data?.items || []
  const sum = (keys) => keys.reduce((n, k) => n + (counts[k] || 0), 0)
  // no counts while the list could not load (not "0 of everything")
  const chipCount = (k) => (!list.data ? null : k === 'pipeline' ? sum(PIPELINE.map(([s]) => s)) : k === 'closed' ? sum(CLOSED_KEYS) : counts[k] || 0)
  const shown = items.filter((c) => (chip === 'pipeline' ? !CLOSED_KEYS.includes(c.status) : chip === 'closed' ? CLOSED_KEYS.includes(c.status) : c.status === chip))
  const columns = chip === 'pipeline' ? PIPELINE : chip === 'closed' ? CLOSED : [...PIPELINE, ...CLOSED].filter(([k]) => k === chip)
  const filtered = !!(term || site || week !== 'any')
  const nobody = !filtered && sum(Object.keys(STATUS_LABEL)) === 0

  const openAdd = () => setParams({ add: '1' })
  const closeAdd = () => setParams({}, { replace: true })

  if (adding) {
    return (
      <div className="space-y-4">
        <button type="button" onClick={closeAdd} className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
          <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Joiners
        </button>
        <JoinerForm onCancel={closeAdd}
          onSaved={(c) => navigate(`/joiners/${c.id}`, { replace: true, state: c.possible_rejoin?.length ? { possibleRejoin: c.possible_rejoin } : null })} />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><UserPlus size={22} className="text-brand-600" aria-hidden="true" /> Joiners</h1>
          <p className="text-sm text-slate-500 mt-0.5">People you have selected, from the offer letter to their first day.</p>
        </div>
        <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2 w-full sm:w-auto">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" onClick={() => setSettingsOpen((o) => !o)}
            aria-expanded={settingsOpen} aria-controls="pb-settings" data-testid="pb-settings-open">
            <Settings2 size={15} aria-hidden="true" /> Pre-boarding Settings
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" onClick={() => setSealOpen((o) => !o)}
            aria-expanded={sealOpen} aria-controls="signing-seal" data-testid="signing-seal-open">
            <ShieldCheck size={15} aria-hidden="true" /> Signing & Seal
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" onClick={openAdd} data-testid="jn-add">
            <Plus size={15} aria-hidden="true" /> Add a Joiner
          </button>
        </div>
      </div>
      {settingsOpen && <PreboardingSettings onClose={() => setSettingsOpen(false)} />}
      {sealOpen && <SigningSeal onClose={() => setSealOpen(false)} />}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1fr_auto_auto_auto] gap-2" role="search">
        <div className="relative sm:col-span-2 lg:col-span-1">
          <label htmlFor="jn-search" className="sr-only">Search by name, phone or job</label>
          <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
          <input id="jn-search" type="search" className="input ps-9 min-h-11 sm:min-h-0" placeholder="Search by name, phone or job" maxLength={60}
            value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div>
          <label htmlFor="jn-site" className="sr-only">Site</label>
          <select id="jn-site" className="input min-h-11 sm:min-h-0" value={site} onChange={(e) => setSite(e.target.value)}>
            <option value="">Every site</option>
            {(sites.locations.data || []).map((l) => <option key={l.id} value={String(l.id)}>{l.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="jn-week" className="sr-only">Joining</label>
          <select id="jn-week" className="input min-h-11 sm:min-h-0" value={week} onChange={(e) => setWeek(e.target.value)}>
            {WEEKS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        {wide && (
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 self-start" role="group" aria-label="View">
            {[['board', 'Board', LayoutGrid], ['list', 'List', ListIcon]].map(([v, l, Icon]) => (
              <button key={v} type="button" aria-pressed={view === v} data-testid={`jn-view-${v}`} onClick={() => setView(v)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm ${view === v ? 'bg-brand-50 text-brand-700 font-medium' : 'text-slate-600 hover:text-slate-900'}`}>
                <Icon size={15} aria-hidden="true" /> {l}
              </button>
            ))}
          </div>
        )}
      </div>
      {sites.locations.isError && <LoadError compact error={sites.locations.error} onRetry={sites.locations.refetch} retrying={sites.locations.isFetching} fallback="Could not load the sites" testId="jn-filter-sites-error" />}

      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show">
        {CHIPS.map(([k, l]) => (
          <button key={k} type="button" aria-pressed={chip === k} data-testid={`jn-chip-${k}`} onClick={() => setChip(k)}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm min-h-11 sm:min-h-0 ${chip === k ? 'border-brand-600 bg-brand-50 text-brand-700 font-medium' : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300'}`}>
            {l} <span className="tabular-nums text-xs text-slate-400">{chipCount(k)}</span>
          </button>
        ))}
      </div>

      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the joiners" testId="joiners-load-error" />
      ) : nobody ? (
        <div className="card">
          <EmptyState icon={UserPlus} title="No Joiners Yet" testid="joiners-empty"
            text="Add the people you have selected; then send each one an offer letter they can accept on their phone."
            action={<button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={openAdd}><Plus size={15} aria-hidden="true" /> Add a Joiner</button>} />
        </div>
      ) : wide && view === 'board' ? (
        <div className={list.isFetching ? 'opacity-70' : ''}><Board items={shown} columns={columns} /></div>
      ) : shown.length === 0 ? (
        <div className="card">
          <EmptyState icon={Search} title="No One Here" testid="joiners-none" compact
            text={filtered ? 'Try another search, site or joining week.' : 'Pick another status above.'} />
        </div>
      ) : wide ? (
        <div className={list.isFetching ? 'opacity-70' : ''}><Table items={shown} /></div>
      ) : (
        <ul className={`space-y-2 ${list.isFetching ? 'opacity-70' : ''}`} data-testid="joiners-cards">
          {shown.map((c) => <JoinerCard key={c.id} c={c} showStatus />)}
        </ul>
      )}
      {items.length >= 500 && <p className="text-xs text-slate-500">Showing the first 500. Narrow the search, site or joining week to see the rest.</p>}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /joiners/:id: the offer */

/* The signed PDF needs the sign-in header, so it comes through the api client as a blob.
 * An error answer then is a Blob too: read it back as JSON so errorText can say why. */
async function downloadSignedLetter(o, name) {
  try {
    const { data } = await api.get(`/api/offers/${o.id}/pdf`, { responseType: 'blob' })
    const url = URL.createObjectURL(data)
    const a = document.createElement('a')
    a.href = url
    a.download = `offer-${String(name || 'joiner').replace(/\s+/g, '-')}-v${o.version}-signed.pdf`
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
    return errorText(e, 'Could not download the signed letter')
  }
}

function OfferPreview({ offer, onClose }) {
  const preview = useQuery({
    queryKey: ['offer-preview', offer.id, offer.html_sha256],
    queryFn: () => api.get(`/api/offers/${offer.id}/preview`).then((r) => r.data),
  })
  return (
    <Modal title={`Offer Letter (Version ${offer.version}) as They Will See It`} titleId="offer-preview-title" size="3xl" testid="offer-preview" onClose={onClose}>
      {preview.isLoading ? <LoadingSpinner /> : preview.isError ? (
        <LoadError error={preview.error} onRetry={preview.refetch} retrying={preview.isFetching} fallback="Could not load the letter" testId="offer-preview-error" />
      ) : (
        <iframe title="Offer letter preview" sandbox="" srcDoc={preview.data?.html || ''} data-testid="offer-preview-frame"
          className="block w-full h-[70vh] rounded-lg border border-slate-200 bg-white" />
      )}
    </Modal>
  )
}

function SentLink({ result, first, until }) {
  const inputRef = useRef(null)
  const [copied, setCopied] = useState(false)
  const failed = !['saved', 'test', 'off', 'queued', 'sent', 'delivered', 'read'].includes(result.message)
  const copy = async () => {
    const ok = await copyText(result.link, inputRef.current)
    if (ok) { setCopied(true); setTimeout(() => setCopied(false), 2000); toast.success('Link copied') } else toast.error('Could not copy: select the link and copy it')
  }
  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50/60 p-3 space-y-2" data-testid="offer-link">
      {result.public_url_set === false && (
        <p className="text-xs text-amber-800" role="note" data-testid="offer-link-base-warning">
          The link uses the address you opened the HR app with. Ask your IT team to set PUBLIC_APP_URL (the public address
          candidates can open) on the server.
        </p>
      )}
      <p className={`text-sm font-medium flex items-start gap-1.5 ${failed ? 'text-amber-800' : 'text-sky-900'}`} role="status" data-testid="offer-message-status">
        {failed ? <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> : <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" />}
        {messageText(result.message)}
      </p>
      <label htmlFor="of-link-url" className="label">{first}'s offer link</label>
      <div className="flex flex-col sm:flex-row gap-2">
        <input id="of-link-url" ref={inputRef} readOnly dir="ltr" className="input flex-1 min-w-0 font-mono text-xs min-h-11 sm:min-h-0 text-start" value={result.link}
          onFocus={(e) => e.target.select()} />
        <div className="flex gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 flex-1 justify-center" onClick={copy} data-testid="of-copy" aria-label="Copy the offer link">
            {copied ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />} {copied ? 'Copied' : 'Copy Link'}
          </button>
          <a href={result.link} target="_blank" rel="noopener noreferrer" className="btn-secondary min-h-11 sm:min-h-0 flex-1 justify-center" data-testid="of-open-link"
            aria-label="Open the offer link in a new tab">
            <ExternalLink size={15} aria-hidden="true" /> Open
          </a>
        </div>
      </div>
      <p className="text-xs text-slate-500">
        {result.otp_required ? `${first} opens it with a 6-digit code sent to their phone.` : 'Anyone with this link can open the letter: share it only with them.'}
        {until ? ` The link works until ${fmtWhen(until)}.` : ''}
      </p>
    </div>
  )
}

function MakeOffer({ c, again }) {
  const qc = useQueryClient()
  const sites = useSites()
  const [note, setNote] = useState('')
  const [days, setDays] = useState('')
  const [errors, setErrors] = useState({})
  const [err, setErr] = useState('')
  const make = useMutation({
    mutationFn: (body) => api.post(`/api/candidates/${c.id}/offer`, body).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      toast.success('Draft letter ready: preview it, then send it')
      setNote('')
      setErr('')
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      setErrors({ note: fe.note, days: fe.expires_in_days })
      setErr(fe.note || fe.expires_in_days ? '' : errorText(e, 'Could not make the offer'))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const n = Number(days)
    // §70: working days; empty takes the default from Hiring Settings
    if (days.trim() !== '' && (!Number.isInteger(n) || n < 1 || n > 60)) { setErrors({ days: 'Between 1 and 60 working days, or leave it empty.' }); document.getElementById('of-days')?.focus(); return }
    setErrors({})
    setErr('')
    make.mutate({ note: note.trim() || null, expires_in_days: days.trim() === '' ? null : n })
  }
  return (
    <form onSubmit={submit} className="space-y-3" data-testid="of-form" noValidate>
      <div className="grid grid-cols-1 sm:grid-cols-[1fr_12rem] gap-3">
        <div>
          <label htmlFor="of-note" className="label">Note on the letter <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="of-note" className="input min-h-11 sm:min-h-0" maxLength={500} placeholder={`e.g. Bring your ${sites.countryOf(c.location_id) && sites.countryOf(c.location_id) !== 'IN' ? 'photo ID' : 'Aadhaar'} and two photos on the first day`}
            value={note} onChange={(e) => { setNote(e.target.value); setErrors((x) => ({ ...x, note: undefined })) }} {...errProps('of-note', errors.note)} />
          <FieldError id="of-note-error" text={errors.note} />
        </div>
        <div>
          <label htmlFor="of-days" className="label">Reply Within (Working Days)</label>
          <input id="of-days" type="number" inputMode="numeric" min={1} max={60} step={1} dir="ltr" className="input min-h-11 sm:min-h-0 text-start" placeholder="Default"
            value={days} onChange={(e) => { setDays(e.target.value); setErrors((x) => ({ ...x, days: undefined })) }} {...errProps('of-days', errors.days)}
            aria-describedby={errors.days ? 'of-days-error of-days-hint' : 'of-days-hint'} />
          <p id="of-days-hint" className="text-xs text-slate-500 mt-1">Empty: the default in Hiring Settings (3 unless changed).</p>
          <FieldError id="of-days-error" text={errors.days} />
        </div>
      </div>
      {err && <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="of-make-error"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {err}</p>}
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={make.isPending} data-testid="of-make">
        {make.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />} {make.isPending ? 'Making…' : again ? 'Make a New Offer' : 'Make Offer'}
      </button>
      <p className="text-xs text-slate-500">The letter uses {c.name}'s job, site, pay and joining day as they are now. The answer is due by the joining day at the latest
        {c.joining_date ? ` (${fmtDay(c.joining_date)})` : ''}. Nothing is sent until you press Send.</p>
    </form>
  )
}

/* §70 (REC-09): the 1st choice declined or let the offer lapse: the job's next ranked choice gets the same terms */
// §70: the 1st choice declined or let the offer lapse and no ranked choice is left: back to shortlisting
function BackToShortlist({ c, onNoReserve }) {
  const qc = useQueryClient()
  const [sure, setSure] = useState(false)
  const [err, setErr] = useState('')
  const go = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/offer-next`, {}).then((r) => r.data),
    onSuccess: (r) => {
      ['candidate', 'candidates', 'hiring'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
      setSure(false)
      onNoReserve({ vacancy_status: r.vacancy_status })
    },
    onError: (e) => setErr(errorText(e, 'Could not send the job back to shortlisting')),
  })
  return (
    <section className="card p-4 sm:p-5 space-y-3" aria-labelledby="bts-title" data-testid="back-to-shortlist">
      <h2 id="bts-title" className="font-semibold text-slate-900">No Ranked Choice Left</h2>
      <p className="text-sm text-slate-600">
        {c.name} {c.status === 'declined' ? 'declined the offer' : 'let the offer lapse'}. Mark a 2nd or 3rd choice on
        the job's interview panel, or send the job back to shortlisting: {c.name} is dropped and a filled job is paused.
      </p>
      {err && <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {err}</p>}
      {sure ? (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={go.isPending} onClick={() => go.mutate()} data-testid="back-to-shortlist-yes">
            {go.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Yes, Back to Shortlisting
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={go.isPending} onClick={() => setSure(false)}>Keep {c.name}</button>
        </div>
      ) : (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setSure(true)} data-testid="back-to-shortlist">Back to Shortlisting</button>
      )}
    </section>
  )
}

function NextChoice({ c, onNoReserve }) {
  const qc = useQueryClient()
  const sites = useSites()
  const navigate = useNavigate()
  const n = c.next_choice
  const [ask, setAsk] = useState(() => ({ joining_date: !c.joining_date || c.joining_date < todayISO(), phone: !n.has_phone }))
  const [day, setDay] = useState('')
  const [phone, setPhone] = useState('')
  const [errors, setErrors] = useState({})
  const [err, setErr] = useState('')
  const go = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/offer-next`, {
      ...(ask.joining_date && day ? { joining_date: day } : {}), ...(ask.phone && phone.trim() ? { phone: phone.trim() } : {}),
    }).then((r) => r.data),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['candidate'] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      qc.invalidateQueries({ queryKey: ['hiring'] })
      if (r.no_reserve) { onNoReserve(r); return }
      toast.success(`${r.candidate.name} is the new joiner: make and send their offer`)
      if (r.band_warning) toast(r.band_warning)
      navigate(`/joiners/${r.candidate.id}`)
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.joining_date || fe.phone) {
        setAsk((x) => ({ joining_date: x.joining_date || !!fe.joining_date, phone: x.phone || !!fe.phone }))
        setErrors({ joining_date: fe.joining_date, phone: fe.phone }); setErr('')
        document.getElementById(fe.joining_date ? 'nc-day' : 'nc-phone')?.focus()
        return
      }
      setErr(errorText(e, 'Could not offer the job to the next candidate'))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const es = {
      joining_date: ask.joining_date ? checkField(day, { required: true, requiredText: 'Pick the new joining day', minDate: todayISO(), minDateText: 'Pick today or a later day' }) : '',
      phone: ask.phone ? checkField(phone, { required: true, requiredText: `${n.name}'s mobile number`, pattern: 'phone' }) : '',
    }
    if (es.joining_date || es.phone) { setErrors(es); document.getElementById(es.joining_date ? 'nc-day' : 'nc-phone')?.focus(); return }
    setErrors({}); setErr('')
    go.mutate()
  }
  const rank = n.rank === 3 ? '3rd' : '2nd'
  return (
    <section className="card p-4 space-y-3 border-brand-200" aria-labelledby="next-choice-title" data-testid="next-choice">
      <h2 id="next-choice-title" className="section-title mb-0 flex items-center gap-2"><UserPlus size={16} className="text-brand-600" aria-hidden="true" /> Offer to the Next Candidate</h2>
      <p className="text-sm text-slate-700">{c.name} {c.status === 'declined' ? 'declined the offer' : 'let the offer lapse'}. <b className="font-medium">{n.name}</b> is the {rank} choice for this job.</p>
      <p className="text-xs text-slate-500">{c.name} is dropped, and {n.name} becomes the joiner with the same job, site and pay. You then make and send their offer as usual.</p>
      <form className="space-y-3" noValidate onSubmit={submit}>
        {(ask.joining_date || ask.phone) && (
          <div className="grid gap-3 sm:grid-cols-2">
            {ask.joining_date && (
              <div>
                <label htmlFor="nc-day" className="label label-req">New Joining Day</label>
                <input id="nc-day" type="date" className="input min-h-11 sm:min-h-0" min={todayISO()} max={isoDaysFromToday(366)} value={day}
                  onChange={(e) => { setDay(e.target.value); setErrors((x) => ({ ...x, joining_date: '' })) }} {...errProps('nc-day', errors.joining_date)} data-testid="offer-next-day" />
                <FieldError id="nc-day-error" text={errors.joining_date} />
                {!errors.joining_date && <p className="text-xs text-slate-500 mt-1">{c.joining_date ? `The old joining day (${fmtDay(c.joining_date)}) has passed.` : 'There was no joining day.'}</p>}
              </div>
            )}
            {ask.phone && (
              <div>
                <label htmlFor="nc-phone" className="label label-req">{n.name}'s Mobile Number</label>
                <input id="nc-phone" type="tel" inputMode="tel" autoComplete="off" dir="ltr" className="input min-h-11 sm:min-h-0 text-start" maxLength={20} value={phone}
                  placeholder={PHONE_EXAMPLE[sites.countryOf(c.location_id)] || PHONE_EXAMPLE.IN} onChange={(e) => { setPhone(e.target.value); setErrors((x) => ({ ...x, phone: '' })) }} {...errProps('nc-phone', errors.phone)} data-testid="offer-next-phone" />
                <FieldError id="nc-phone-error" text={errors.phone} />
                {!errors.phone && <p className="text-xs text-slate-500 mt-1">A joiner needs a phone for the offer link.</p>}
              </div>
            )}
          </div>
        )}
        {err && <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="offer-next-error"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {err}</p>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={go.isPending} data-testid="offer-next">
          {go.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserPlus size={15} aria-hidden="true" />} {go.isPending ? 'Working…' : `Offer to the Next Candidate: ${n.name}`}
        </button>
      </form>
    </section>
  )
}

function WithdrawOffer({ c, o }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const withdraw = useMutation({
    mutationFn: () => api.post(`/api/offers/${o.id}/withdraw`, { reason: reason.trim() }).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      toast.success('Offer withdrawn')
      setOpen(false)
      setReason('')
    },
    onError: (e) => setErr(errorText(e, 'Could not withdraw the offer')),
  })
  if (!open) {
    return (
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" data-testid="of-withdraw-open" onClick={() => { setErr(''); setOpen(true) }}>
        <Ban size={15} aria-hidden="true" /> Withdraw Offer…
      </button>
    )
  }
  return (
    <form className="w-full rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" data-testid="of-withdraw-form" noValidate
      onSubmit={(e) => { e.preventDefault(); setErr(''); withdraw.mutate() }}>
      <label htmlFor="of-withdraw-reason" className="label">Why? <span className="font-normal text-slate-400">(optional, HR only)</span></label>
      <input id="of-withdraw-reason" className="input min-h-11 sm:min-h-0" maxLength={300} autoFocus value={reason} placeholder="e.g. The position is on hold"
        onChange={(e) => setReason(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }} />
      <p className="text-xs text-slate-500">The link stops working at once. You can make a new offer afterwards.</p>
      {err && <p className="text-sm text-red-700" role="alert" data-testid="of-withdraw-error">{err}</p>}
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>Keep the Offer</button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={withdraw.isPending} data-testid="of-withdraw-confirm">
          {withdraw.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Withdraw Offer
        </button>
      </div>
    </form>
  )
}

function OfferCard({ c }) {
  const qc = useQueryClient()
  const o = c.offer
  const first = String(c.name || '').split(' ')[0] || 'them'
  const [sent, setSent] = useState(null)
  const [preview, setPreview] = useState(false)
  const [err, setErr] = useState('')
  const [downloading, setDownloading] = useState(false)
  // just sent, or (after a reload) the link already sent, from the server
  const result = sent && sent.offer?.id === o?.id ? sent
    : c.offer_link && o?.status === 'sent' ? { link: absLink(c.offer_link), message: 'saved', otp_required: true, public_url_set: c.public_url_set } : null
  const send = useMutation({
    mutationFn: () => api.post(`/api/offers/${o.id}/send`).then((r) => r.data),
    onSuccess: (d) => {
      setSent(d)
      setErr('')
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      toast.success(`Offer sent to ${first}`)
    },
    onError: (e) => setErr(errorText(e, 'Could not send the offer')),
  })
  const download = async () => {
    setDownloading(true)
    const problem = await downloadSignedLetter(o, c.name)
    setDownloading(false)
    if (problem) { setErr(problem); toast.error(problem) } else setErr('')
  }
  const live = o && (o.status === 'draft' || o.status === 'sent')
  const finished = ['hired', 'dropped'].includes(c.status)
  const canMake = OFFERABLE.includes(c.status) && (!o || !live)

  let status = null
  if (o) {
    if (o.status === 'draft') status = <>Draft letter, version {o.version}: not sent yet. Valid until {fmtWhen(o.expires_at)}.</>
    else if (o.status === 'sent') status = <>Sent {fmtWhen(o.sent_at)} · expires {fmtWhen(o.expires_at)} <span className="font-medium">({timeLeft(o.expires_at)})</span></>
    else if (o.status === 'accepted') status = <span data-testid="offer-signed">Accepted by <b>{o.signed_name || c.name}</b> on {fmtWhen(o.decided_at)}.</span>
    else if (o.status === 'declined') status = <>Declined{o.decided_at ? ` on ${fmtWhen(o.decided_at)}` : ''}. {o.decline_reason ? <>Reason: “{o.decline_reason}”</> : 'No reason given.'}</>
    else if (o.status === 'expired') status = <>Expired on {fmtWhen(o.expires_at)} without an answer.</>
    else if (o.status === 'withdrawn') status = <>Withdrawn.{o.decline_reason ? <> Reason: “{o.decline_reason}”</> : ''}</>
  }

  return (
    <section className="card p-4 space-y-3" aria-labelledby="offer-card-title" data-testid="offer-card">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="offer-card-title" className="section-title mb-0 flex items-center gap-2"><FileText size={16} className="text-brand-600" aria-hidden="true" /> Offer</h2>
        {o && <OfferBadge offer={o} testid="offer-status-badge" />}
      </div>
      {!o && <p className="text-sm text-slate-600">No offer yet. Make one, check the letter, then send {first} a link to accept it on their phone.</p>}
      {status && <p className="text-sm text-slate-700" data-testid="offer-status">{status}</p>}
      {o?.note && <p className="text-xs text-slate-500">Note on the letter: {o.note}</p>}

      {result && <SentLink result={result} first={first} until={o?.expires_at} />}
      {err && <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="offer-error"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {err}</p>}

      {o?.status === 'draft' && !finished && (
        <LetterSignatory c={c} letter={o} id="of-signatory" choose={(sid) => api.post(`/api/offers/${o.id}/signatory`, { signatory_id: sid })}
          onChanged={() => { setErr(''); qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] }) }} />
      )}
      {o && (live || o.status === 'accepted') && (
        <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setPreview(true)} data-testid="of-preview">
            <FileText size={15} aria-hidden="true" /> Preview Letter
          </button>
          {(o.status === 'sent' || (live && o.sign?.status === 'signed')) && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => send.mutate()} disabled={send.isPending} data-testid="of-send">
              {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
              {o.status === 'sent' ? `Send Again to ${first}` : `Send to ${first}`}
            </button>
          )}
          {o.status === 'accepted' && o.signed_pdf && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={download} disabled={downloading} data-testid="of-pdf">
              {downloading ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Download Signed Letter
            </button>
          )}
          {live && <WithdrawOffer c={c} o={o} />}
        </div>
      )}
      {o?.status === 'sent' && !result && <p className="text-xs text-slate-500">Sending again makes a new link; the old one stops working.</p>}
      {canMake && !finished && <MakeOffer c={c} again={!!o} />}
      {preview && o && <OfferPreview offer={o} onClose={() => setPreview(false)} />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── /joiners/:id: the rest */

// 48 B7: five codes an hour; HR may let them ask again (the code is never shown)
function AllowCodes({ c }) {
  const qc = useQueryClient()
  const allow = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/allow-codes`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] }); toast.success('They can ask for a code again') },
    onError: (e) => toast.error(errorText(e, 'Could not allow more codes')),
  })
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="jn-codes">
      <span className="flex-1 min-w-0 basis-60">They asked for {c.codes.used} codes in an hour, the most allowed. They can ask again within the hour, or you can allow more now.</span>
      <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={allow.isPending} onClick={() => allow.mutate()} data-testid="jn-allow-codes">Allow More Codes</button>
    </div>
  )
}

function DropJoiner({ c }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const drop = useMutation({
    mutationFn: (why) => api.post(`/api/candidates/${c.id}/drop`, { reason: why }).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['candidate', String(c.id)], (old) => ({ ...(old || {}), ...data }))
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      toast.success(`${c.name} dropped`)
      setOpen(false)
    },
    onError: (e) => { const text = errorText(e, 'Could not drop the joiner'); setErr(fieldErrors(e).reason || text) },
  })
  if (!open) {
    return (
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" data-testid="jn-drop-open" onClick={() => { setErr(''); setOpen(true) }}>
        <UserX size={15} aria-hidden="true" /> Drop Joiner…
      </button>
    )
  }
  return (
    <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" data-testid="jn-drop-form" noValidate
      onSubmit={(e) => { e.preventDefault(); if (!reason.trim()) { setErr('Say why they are dropped.'); document.getElementById('jn-drop-reason')?.focus(); return } setErr(''); drop.mutate(reason.trim()) }}>
      <label htmlFor="jn-drop-reason" className="label label-req">Why are they dropped?</label>
      <input id="jn-drop-reason" className="input min-h-11 sm:min-h-0" maxLength={300} autoFocus value={reason} placeholder="e.g. Did not come on the joining day"
        onChange={(e) => setReason(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }} {...errProps('jn-drop-reason', err)} />
      <FieldError id="jn-drop-reason-error" text={err} />
      <p className="text-xs text-slate-500">An open offer is withdrawn and its link stops working. This can't be undone; add them again if needed.</p>
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(false)}>Keep Them</button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={drop.isPending} data-testid="jn-drop-confirm">
          {drop.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Drop Joiner
        </button>
      </div>
    </form>
  )
}

function RejoinPrompt({ c, former, onDone }) {
  const qc = useQueryClient()
  const [err, setErr] = useState('')
  const link = useMutation({
    mutationFn: (id) => api.put(`/api/candidates/${c.id}`, { rejoin_of_id: id }, { headers: { 'If-Match': `"${c.version}"` } }).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['candidate', String(c.id)], data)
      qc.invalidateQueries({ queryKey: ['candidates'] })
      toast.success('Linked to the old record')
      onDone()
    },
    onError: (e) => {
      setErr(errorText(e, 'Could not link the old record'))
      if (errorCode(e) === 'edit_conflict') qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
    },
  })
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 space-y-2 text-sm" role="status" data-testid="jn-rejoin-prompt">
      <p className="font-medium text-amber-900">Rejoining? Someone with this phone or email worked here before.</p>
      <ul className="space-y-2">
        {former.map((e) => (
          <li key={e.id} className="flex flex-wrap items-center gap-2">
            <span><b>{e.name}</b>{e.employee_code ? <span dir="ltr"> (#{e.employee_code})</span> : null}{e.designation ? `, ${e.designation}` : ''}</span>
            <button type="button" className="btn-secondary px-2 py-1 text-xs min-h-11 sm:min-h-0" disabled={link.isPending} data-testid={`jn-rejoin-link-${e.id}`}
              onClick={() => link.mutate(e.id)}>
              {link.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Link2 size={13} aria-hidden="true" />} Link to the Old Record
            </button>
          </li>
        ))}
      </ul>
      {err && <p className="text-red-700" role="alert">{err}</p>}
      <button type="button" className="text-xs text-slate-600 underline min-h-11 sm:min-h-0" onClick={onDone} data-testid="jn-rejoin-dismiss">No, This Is a New Person</button>
    </div>
  )
}

function Steps({ status }) {
  const closed = CLOSED_KEYS.includes(status)
  const at = PIPELINE.findIndex(([k]) => k === status)
  return (
    <ol className="flex flex-wrap gap-x-1 gap-y-2 text-xs" aria-label="Where they are" data-testid="joiner-steps">
      {PIPELINE.map(([k, l], i) => {
        const done = !closed && i < at
        const now = !closed && i === at
        return (
          <li key={k} className="flex items-center gap-1" aria-current={now ? 'step' : undefined}>
            <span className={`rounded-full px-2 py-0.5 font-medium ${now ? 'bg-brand-600 text-white' : done ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-400'}`}>
              {done && <Check size={11} className="inline -mt-0.5 me-0.5" aria-hidden="true" />}{l}
            </span>
            {i < PIPELINE.length - 1 && <span className="inline-block text-slate-300 rtl:rotate-180" aria-hidden="true">›</span>}
          </li>
        )
      })}
    </ol>
  )
}

function timelineOf(c) {
  const ev = [{ key: 'added', when: c.created_at, text: `Added as a joiner (${sourceLabel(c.source)})`, tone: 'bg-slate-400' }]
  for (const o of c.offers || []) {
    ev.push({ key: `o${o.id}m`, when: o.created_at, text: `Offer version ${o.version} made${o.status === 'draft' ? ', not sent yet' : ''}`, tone: 'bg-slate-300' })
    if (o.sent_at) ev.push({ key: `o${o.id}s`, when: o.sent_at, text: `Offer version ${o.version} sent`, tone: 'bg-sky-500' })
    if (o.status === 'accepted') ev.push({ key: `o${o.id}a`, when: o.decided_at, text: `Accepted by ${o.signed_name || c.name}`, tone: 'bg-emerald-500' })
    if (o.status === 'declined') ev.push({ key: `o${o.id}x`, when: o.decided_at, text: `Declined${o.decline_reason ? `: “${o.decline_reason}”` : ''}`, tone: 'bg-red-500' })
    if (o.status === 'expired') ev.push({ key: `o${o.id}e`, when: o.expires_at, text: `Offer version ${o.version} expired without an answer`, tone: 'bg-amber-500' })
    if (o.status === 'withdrawn') ev.push({ key: `o${o.id}w`, when: o.decided_at, text: `Offer version ${o.version} withdrawn${o.decline_reason ? `: “${o.decline_reason}”` : ''}`, tone: 'bg-slate-400' })
  }
  if (['preboarding', 'ready', 'hired'].includes(c.status)) ev.push({ key: 'pre', when: c.times?.preboarding, text: 'Pre-boarding started', tone: 'bg-violet-500' })
  if (['ready', 'hired'].includes(c.status)) ev.push({ key: 'ready', when: c.times?.ready, text: 'Ready to join', tone: 'bg-teal-500' })
  if (c.status === 'hired') ev.push({ key: 'hired', when: c.times?.hired || c.joining_date, text: 'Hired', tone: 'bg-emerald-600', link: c.employee_id ? `/employees/${c.employee_id}` : null })
  if (c.status === 'dropped') ev.push({ key: 'dropped', text: `Dropped${c.drop_reason ? `: “${c.drop_reason}”` : ''}`, tone: 'bg-slate-500' })
  return ev
}

function Details({ c, sites, shiftName, agencyName, gradeName }) {
  const rows = [
    ['Mobile', <span dir="ltr" key="p">{c.phone}</span>],
    ['Email', c.email ? <span dir="ltr" key="e">{c.email}</span> : null],
    ['Site', c.location],
    ['Department', c.department],
    ['Job', c.designation],
    ['Manager', c.reporting_manager?.name],
    ['Shift', shiftName],
    ['Employment', choiceLabel('employment_type', c.employment_type)],
    ['Grade', gradeName ? <span key="g" data-testid="joiner-grade">{gradeName}</span> : null],
    ['Pay', payText(c, sites.currencyOf(c.location_id), sites.paysHra(c.location_id))],
    ['Internship', c.employment_type === 'intern'
      ? `${c.internship_track === 'apprentice' ? 'Apprentice' : 'Intern'}${c.internship_end ? `, until ${fmtDay(c.internship_end)}` : ''}${c.mentor ? ` · mentor ${c.mentor.name}` : ''}`
      : null],
    ['College', c.college?.name ? `${c.college.name}${c.college.course ? `, ${c.college.course}` : ''}` : null],
    ['Already works here', c.converting ? 'Yes: no pre-boarding; ready once they accept' : null],
    ['Joining day', fmtDay(c.joining_date)],
    ['Source', `${sourceLabel(c.source)}${c.referred_by ? `: ${c.referred_by.name}` : ''}${agencyName ? `: ${agencyName}` : ''}`],
    ['Rejoining', c.rejoin_of_id ? <Link key="r" to={`/employees/${c.rejoin_of_id}`} className="text-brand-700 underline">Their old record</Link> : null],
    ['Messages in', langLabel(c.language)],
    ['Notes', c.notes],
  ].filter(([, v]) => v)
  return (
    <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-4 gap-y-2 text-sm" data-testid="joiner-details">
      {rows.map(([k, v]) => (
        <div key={k} className={`min-w-0 ${k === 'Notes' ? 'sm:col-span-2 lg:col-span-3' : ''}`}>
          <dt className="text-xs text-slate-500">{k}</dt>
          <dd className="text-slate-900 break-words whitespace-pre-line">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

export function JoinerDetail() {
  const { id } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const [editing, setEditing] = useState(false)
  const [withdrawnNotice, setWithdrawnNotice] = useState(false)
  const [noReserve, setNoReserve] = useState(null)           // §70: offer-next found no ranked choice left
  const sites = useSites()
  const q = useQuery({ queryKey: ['candidate', String(id)], queryFn: () => api.get(`/api/candidates/${id}`).then((r) => r.data) })
  const c = q.data
  const shifts = useLookup('shifts', '/api/shifts', !!c?.shift_id)
  const agencies = useLookup('agencies', '/api/agencies', !!c?.agency_id)
  const meta = useJourneyMeta()
  const possibleRejoin = location.state?.possibleRejoin
  const clearRejoin = () => navigate(location.pathname, { replace: true, state: null })
  useEffect(() => { setEditing(false); setWithdrawnNotice(false); setNoReserve(null) }, [id])

  const back = (
    <Link to="/joiners" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Joiners
    </Link>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !c) {
    return <div className="space-y-4">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this joiner" testId="joiner-load-error" /></div>
  }
  const finished = ['hired', 'dropped'].includes(c.status)
  const shiftName = (shifts.data || []).find((s) => s.id === c.shift_id)?.name || (c.shift_id ? `Shift ${c.shift_id}` : null)
  const agencyName = c.agency_id ? (agencies.data || []).find((a) => a.id === c.agency_id)?.name || `Agency ${c.agency_id}` : null
  const gradeName = c.grade_id ? meta.grades.find((g) => g.id === c.grade_id)?.name || `Grade ${c.grade_id}` : null
  const events = timelineOf(c)

  return (
    <div className="space-y-4" data-testid="joiner-detail">
      {back}
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="page-title break-words min-w-0" data-testid="jd-name">{c.name}</h1>
          <StatusBadge status={c.status} testid="joiner-status" />
        </div>
        <p className="text-sm text-slate-600 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>{c.designation}{c.department ? ` · ${c.department}` : ''}</span>
          {c.location && <span className="inline-flex items-center gap-1"><MapPin size={13} aria-hidden="true" /> {c.location}</span>}
          <span className="inline-flex items-center gap-1" data-testid="joiner-joins"><CalendarDays size={13} aria-hidden="true" /> {anchorText('onboarding', c.joining_date)}</span>
        </p>
        <Steps status={c.status} />
        {['ready', 'hired'].includes(c.status) && <WelcomeNotice key={c.id} c={c} />}
        {c.codes?.blocked && <AllowCodes c={c} />}
        {c.status === 'dropped' && c.drop_reason && <p className="text-sm text-slate-600 rounded-lg bg-slate-50 px-3 py-2" data-testid="joiner-drop-reason">Dropped: {c.drop_reason}</p>}
        {noReserve && (
          <p className="flex items-start gap-1.5 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-900" role="status" data-testid="offer-next-none">
            <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>No ranked choice left: shortlist again.{noReserve.vacancy_status === 'paused' ? ' The job is paused: open it again from Hiring when you are ready.' : ''}</span>
          </p>
        )}
        {c.status === 'hired' && c.employee_id && (
          <p className="text-sm"><Link to={`/employees/${c.employee_id}`} className="font-medium text-brand-700 underline">Open their employee record</Link></p>
        )}
        {possibleRejoin?.length > 0 && !c.rejoin_of_id && <RejoinPrompt c={c} former={possibleRejoin} onDone={clearRejoin} />}
        {withdrawnNotice && (
          <p className="flex items-start gap-1.5 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-900" role="alert" data-testid="jn-offer-withdrawn">
            <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>The offer was withdrawn because its terms changed — make a new one.</span>
            <button type="button" className="ms-auto p-1 rounded text-amber-700 hover:bg-amber-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
              aria-label="Dismiss" onClick={() => setWithdrawnNotice(false)}><X size={14} /></button>
          </p>
        )}
      </div>

      {editing ? (
        <JoinerForm candidate={c} onCancel={() => setEditing(false)}
          onSaved={(data) => { setEditing(false); if (data?.offer_withdrawn) { setWithdrawnNotice(true); toast.error('The offer was withdrawn because its terms changed — make a new one') } }} />
      ) : (
        <section className="card p-4 space-y-3" aria-labelledby="jd-details-title">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="jd-details-title" className="section-title mb-0">Details</h2>
            {!finished && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(true)} data-testid="jn-edit" aria-label={`Edit ${c.name}'s details`}>
                <Pencil size={15} aria-hidden="true" /> Edit
              </button>
            )}
          </div>
          <Details c={c} sites={sites} shiftName={shiftName} agencyName={agencyName} gradeName={gradeName} />
        </section>
      )}

      {c.next_choice && <NextChoice key={c.id} c={c} onNoReserve={setNoReserve} />}
      {!c.next_choice && c.from_vacancy && !noReserve && <BackToShortlist c={c} onNoReserve={setNoReserve} />}
      <OfferCard c={c} />

      {/* Phase 11 C: after the offer is accepted (read only once they are hired) */}
      {['accepted', 'preboarding', 'ready', 'hired'].includes(c.status) && <PreboardingCard key={c.id} c={c} />}
      <DayOneCard c={c} />
      <AgreementsFor party="candidate" id={c.id} newLabel="Send a Document to Sign" testid="jn-agreements" />

      <section className="card p-4" aria-labelledby="jd-timeline-title">
        <h2 id="jd-timeline-title" className="section-title">What Happened</h2>
        <ol className="relative border-s-2 border-slate-100 ms-2" data-testid="joiner-timeline">
          {events.map((e) => (
            <li key={e.key} className="relative ps-6 pb-4 last:pb-0">
              <span className={`absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white ${e.tone}`} aria-hidden="true" />
              {e.when && <p className="text-xs text-slate-500"><time dateTime={e.when}>{fmtWhen(e.when)}</time></p>}
              <p className="text-sm text-slate-900 break-words">{e.link ? <Link to={e.link} className="underline">{e.text}</Link> : e.text}</p>
            </li>
          ))}
        </ol>
      </section>

      {!finished && (
        <section className="card p-4 space-y-2" aria-label="Drop this joiner">
          <DropJoiner c={c} />
        </section>
      )}
    </div>
  )
}
