import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Search, X, Loader2, ExternalLink, CheckCircle2, Circle, Pencil, Trash2, AlertTriangle, UserPlus, Eye, EyeOff, Wand2, Copy, Inbox, Info, KeyRound, Upload, Mail, ShieldCheck, Users, User } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money, payText } from '../services/money'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { ROLES, ROLE_ORDER, RoleBadge, roleLabel, HR_ACCESS, HR_ACCESS_ORDER, hrAccessLabel, isMasked } from '../services/roles'
import { usePortalConfig } from '../services/portal'
import { errorCode, errorText, fieldErrors } from '../services/errors'
import RehireForm from '../components/RehireForm'      // roadmap 21
import { CustomFieldInputs, customPayload, customValueText, useCustomFields } from '../components/CustomFields'
import EmployeePick, { useDebounced } from '../components/EmployeePick'
import EmptyState from '../components/EmptyState'
import CompanyLimitBanner from '../components/CompanyLimitBanner'
import { Modal } from '../components/salaryCommon'
import { useWide } from '../components/ai/common'
import { ConfirmDialog } from '../components/hiringCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkForm, checkField, focusFirstError, invalidProps, isoDaysFromToday, todayISO, confirmDiscard } from '../services/validate'

function parseApiError(e, fallback = 'Could not do that') {
  return errorText(e, fallback)        // Phase 10 A: the shared wording (references, 429, offline)
}

// 40 B: the message under a field
const FieldErr = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

// 40 B: the same limits as schemas/employee.py and routers/employees.py
const CODE_RE = /^[A-Za-z0-9\-_/.]+$/
// only fields with a message under them; other field errors go to the form error
const SHOWN = ['name', 'email', 'password', 'employee_code', 'phone', 'department', 'designation', 'monthly_salary', 'pay_rate',
  'location_id', 'join_date', 'date_of_birth', 'nationality', 'device_user_id', 'reporting_manager_id']
const shownField = (k) => SHOWN.includes(k) || k.startsWith('custom.')
function checkEmployee(form, { isEdit = false, mustChooseSite = false, dobChanged = false } = {}) {
  const rules = {
    name: { required: true, label: 'Full name', max: 100, name: true },
    phone: { pattern: 'phone' },
    department: { max: 100 },
    designation: { max: 100, plain: true },
    employee_code: { max: 30 },
    device_user_id: { max: 20 },
    nationality: { min: 2, max: 2 },
    join_date: { minDate: '1950-01-01', maxDate: isoDaysFromToday(180),
      minDateText: 'Joining day: from 1950 to 180 days from today', maxDateText: 'Joining day: from 1950 to 180 days from today' },
  }
  if (!isEdit) {
    rules.email = { required: true, label: 'Work email', pattern: 'email' }
    if (!form.invite) rules.password = { required: true, label: 'Temporary password', min: 10, max: 128 }
    if (mustChooseSite) rules.location_id = { required: true, requiredText: 'Choose the site they work at' }
  }
  if (form.pay_basis !== 'unpaid' && !isMasked(form.monthly_salary)) rules.monthly_salary = { minNum: 0, maxNum: 10_000_000 }
  if (['daily', 'hourly'].includes(form.pay_basis) && !isMasked(form.pay_rate)) {
    rules.pay_rate = { required: true, requiredText: `Set the ${form.pay_basis} rate`, minNum: 0.01 }
  }
  if (isEdit && dobChanged && !isMasked(form.date_of_birth)) {
    rules.date_of_birth = { minDate: '1900-01-01', maxDate: isoDaysFromToday(-14 * 365),
      minDateText: 'A date of birth after 1900', maxDateText: 'Check the year of birth: they would be under 14' }
  }
  const errs = checkForm(form, rules)
  if (!errs.employee_code && form.employee_code?.trim() && !CODE_RE.test(form.employee_code.trim())) {
    errs.employee_code = 'Letters, digits and - _ / . only'
  }
  return errs
}
// Errors of the fields that changed are cleared
const dropChanged = (errs, before, after) => {
  const out = { ...errs }
  for (const k of Object.keys(after)) if (after[k] !== before[k]) delete out[k]
  if (after.custom !== before.custom) for (const k of Object.keys(out)) if (k.startsWith('custom.')) delete out[k]
  return out
}
const sameForm = (a, b) => JSON.stringify(a) === JSON.stringify(b)

// Several active sites and no default: HR picks one (the server refuses a blank site then)
function useMustChooseSite(enabled) {
  const { data: locations = [] } = useQuery({ queryKey: ['locations'], enabled,
    queryFn: () => api.get('/api/locations').then((r) => r.data) })
  return enabled && !locations.find((l) => l.is_default) && locations.filter((l) => l.is_active).length > 1
}

// Phase 8 A: a worker added without an email gets an internal sign-in id ending in
// this domain. It must never be shown: they sign in with their employee code.
const INTERNAL_EMAIL = '@no-email.hrms.internal'
const realEmail = (e) => (e?.has_email === false || String(e?.email || '').endsWith(INTERNAL_EMAIL) ? null : e?.email || null)
const signInId = (e) => realEmail(e) || (e?.employee_code ? `employee code ${e.employee_code}` : 'no email')

const EMPLOYMENT_TYPES = [
  { value: 'full_time',  label: 'Full Time' },
  { value: 'part_time',  label: 'Part Time' },
  { value: 'contract',   label: 'Contract' },
  { value: 'intern',     label: 'Intern' },
]

// The local date (yyyy-mm-dd): the default joining day of a new user
const localToday = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const EMPTY_FORM = {
  name: '', email: '', password: '', invite: true, department: '', employee_code: '',
  designation: '', monthly_salary: '', role: 'employee',
  phone: '', employment_type: 'full_time', reporting_manager_id: '', location_id: '',
  agency_id: '', pay_basis: 'monthly', pay_rate: '', division_id: '', skill_grade: '', join_date: '',
  nationality: '', outdoor: false, ramadan_hours: false, device_user_id: '', multi_site: false, line_id: '',
  custom: {},          // Phase 10 B: HR's own fields, by key
}
// Nationalities common at Indian, Gulf and Jamaican sites (ISO codes; any other code can be typed)
const NATIONALITIES = [['IN', 'India'], ['AE', 'United Arab Emirates'], ['SA', 'Saudi Arabia'], ['QA', 'Qatar'],
  ['KW', 'Kuwait'], ['OM', 'Oman'], ['BH', 'Bahrain'], ['JM', 'Jamaica'], ['PK', 'Pakistan'], ['BD', 'Bangladesh'], ['NP', 'Nepal'],
  ['LK', 'Sri Lanka'], ['PH', 'Philippines'], ['EG', 'Egypt'], ['JO', 'Jordan'], ['SY', 'Syria'], ['YE', 'Yemen'],
  ['SD', 'Sudan'], ['ET', 'Ethiopia'], ['KE', 'Kenya'], ['UG', 'Uganda'], ['ID', 'Indonesia']]
const SKILL_GRADES = [['unskilled', 'Unskilled'], ['semi_skilled', 'Semi-skilled'], ['skilled', 'Skilled'], ['highly_skilled', 'Highly skilled']]

const EMP_TYPE_COLORS = {
  full_time: 'bg-slate-100 text-slate-700',
  part_time: 'bg-blue-50 text-blue-700 ring-blue-600/15',
  contract:  'bg-amber-50 text-amber-800 ring-amber-600/20',
  intern:    'bg-violet-50 text-violet-700 ring-violet-600/15',
}
// Calm Light: the role tiles' icon squares, in the role badges' colours
const ROLE_TILE = { admin: [ShieldCheck, 'bg-violet-50 text-violet-700'], manager: [Users, 'bg-sky-50 text-sky-700'], employee: [User, 'bg-slate-100 text-slate-600'] }
// a row's icon buttons: 40px on a phone
const ROW_BTN = 'inline-flex items-center justify-center rounded-lg p-2 min-h-10 min-w-10 sm:min-h-0 sm:min-w-0 transition-colors'

function generatePassword() {
  // 12 chars from an unambiguous alphabet (no 0/O, 1/l/I) so it survives
  // being read out or typed from a printout.
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789@#$%'
  const buf = new Uint32Array(12)
  crypto.getRandomValues(buf)
  return Array.from(buf, (n) => chars[n % chars.length]).join('')
}

function Section({ title, hint, children }) {
  return (
    <fieldset className="space-y-3">
      <div>
        <legend className="text-sm font-semibold text-slate-900">{title}</legend>
        {hint && <p className="text-xs text-slate-500 mt-0.5">{hint}</p>}
      </div>
      {children}
    </fieldset>
  )
}

function RolePicker({ value, onChange }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2" role="radiogroup" aria-label="Role">
      {ROLE_ORDER.map((key) => {
        const r = ROLES[key]
        const active = value === key
        return (
          <button
            type="button"
            key={key}
            role="radio"
            aria-checked={active}
            onClick={() => onChange(key)}
            className={`text-start rounded-lg border px-3 py-2.5 transition ${
              active ? 'border-brand-500 bg-brand-50/60 ring-4 ring-brand-500/10' : 'border-slate-200 hover:border-slate-300'
            }`}
          >
            <p className={`text-sm font-medium ${active ? 'text-brand-700' : 'text-slate-900'}`}>{r.label}</p>
            <p className="text-xs text-slate-500 mt-0.5 leading-snug">{r.summary}</p>
          </button>
        )
      })}
    </div>
  )
}

function EmployeeFormFields({ form, setForm, managerExclude, departments = [], isEdit = false, isSelf = false, errors = {} }) {
  const { hrOnly } = usePortalConfig()
  const { user, can } = useAuth()
  const fullHr = typeof can === 'function' && can('hr.full')       // Phase 17 C: only full HR gives HR access
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })
  const [showPassword, setShowPassword] = useState(false)
  const { data: entities = [] } = useQuery({
    queryKey: ['entities'],
    queryFn: () => api.get('/api/org/entities').then((r) => r.data),
    enabled: user?.role === 'admin',
  })
  const divisions = entities.flatMap((e) => e.divisions.filter((d) => d.is_active).map((d) => ({ ...d, entity: e.name })))
  // 28 K: the custom HR roles, for full HR's HR access select
  const { data: roleOptions = [] } = useQuery({
    queryKey: ['hr-role-options'],
    queryFn: () => api.get('/api/hr-access-roles/options').then((r) => r.data),
    enabled: isEdit && fullHr && form.role === 'admin',
  })
  const customRoles = roleOptions.filter((o) => o.custom)
  const isCustom = (form.hr_role || '').startsWith('custom:')
  const customLabel = isCustom ? (customRoles.find((o) => o.value === form.hr_role)?.label || form.hr_role_label) : null
  // Phase 7 D: production lines (Shop floor)
  const { data: lines = [] } = useQuery({ queryKey: ['production-lines'], enabled: user?.role === 'admin',
    queryFn: () => api.get('/api/shopfloor/lines').then((r) => r.data).catch(() => []) })
  const { data: agencies = [] } = useQuery({
    queryKey: ['agencies'],
    queryFn: () => api.get('/api/agencies').then((r) => r.data),
    enabled: user?.role === 'admin',
  })
  const { data: locations = [] } = useQuery({
    queryKey: ['locations'],
    queryFn: () => api.get('/api/locations').then((r) => r.data),
    enabled: user?.role === 'admin',
  })
  const defaultLocation = locations.find((l) => l.is_default)
  // An HR Head limited to some companies doesn't see the default site: blank = their first site
  const activeSites = locations.filter((l) => l.is_active)
  const firstSite = activeSites[0]
  // roadmap 22: an HR Head of some companies with more than one site picks it (no silent first site)
  const mustChooseSite = !defaultLocation && activeSites.length > 1
  const { data: customFields = [] } = useCustomFields()

  return (
    <div className="space-y-6">
      <Section title="Account" hint={isEdit ? 'Email cannot be changed.' : 'The person signs in with this email and their password.'}>
        <div>
          <label className="label label-req" htmlFor="emp-name">Full name</label>
          <input id="emp-name" maxLength={100} autoComplete="off" value={form.name} onChange={set('name')} className="input"
            placeholder="e.g. Abhishek Raut" {...invalidProps('emp-name', errors.name)} />
          <FieldErr id="emp-name" text={errors.name} />
        </div>
        {!isEdit && (
          <>
            <div>
              <label className="label label-req" htmlFor="emp-email">Work email</label>
              <input id="emp-email" type="email" inputMode="email" autoComplete="off" maxLength={254} value={form.email} onChange={set('email')}
                className="input" placeholder="name@company.com" {...invalidProps('emp-email', errors.email)} />
              <FieldErr id="emp-email" text={errors.email} />
              <p className="text-xs text-slate-400 mt-1">Workers without an email can be added with Bulk import: they sign in with their employee code.</p>
            </div>
            {/* Roadmap 20: an email with a "set your password" link (2 days), or a temporary password */}
            <fieldset className="sm:col-span-2">
              <legend className="label">Password</legend>
              {[[true, 'Email a link to set the password', 'They get an email: "Click here to set your password". The link works for 2 days.'],
                [false, 'Give a temporary password', 'You share it yourself; they change it at the first sign-in.']].map(([v, label, hint]) => (
                <label key={String(v)} className="flex min-h-11 items-start gap-2.5 text-sm text-slate-800">
                  <input type="radio" name="emp-password-way" checked={!!form.invite === v} onChange={() => setForm({ ...form, invite: v })}
                    className="mt-0.5 h-5 w-5 shrink-0" data-testid={`emp-invite-${v ? 'link' : 'password'}`} />
                  <span>{label}<span className="block text-xs text-slate-500">{hint}</span></span>
                </label>
              ))}
            </fieldset>
            {!form.invite && <div>
              <label className="label label-req" htmlFor="emp-password">Temporary password <span className="font-normal text-slate-400">(min 10 characters, not a common one)</span></label>
              <div className="flex gap-2">
                <div className="relative flex-1 min-w-0">
                  <input
                    id="emp-password"
                    type={showPassword ? 'text' : 'password'}
                    maxLength={128}
                    autoComplete="new-password"
                    value={form.password}
                    onChange={set('password')}
                    className="input pe-10 font-mono"
                    {...invalidProps('emp-password', errors.password)}
                  />
                  <button type="button" onClick={() => setShowPassword((v) => !v)}
                    className="absolute inset-y-0 end-0 px-3 text-slate-400 hover:text-slate-600"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}>
                    {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
                <button type="button" className="btn-secondary px-3" title="Generate a strong password"
                  onClick={() => { setForm({ ...form, password: generatePassword() }); setShowPassword(true) }}>
                  <Wand2 size={15} /> <span className="hidden sm:inline">Generate</span>
                </button>
              </div>
              <FieldErr id="emp-password" text={errors.password} />
            </div>}
          </>
        )}
        <div>
          <label className="label" htmlFor="emp-code">Employee code</label>
          <input id="emp-code" maxLength={30} value={form.employee_code ?? ''} onChange={set('employee_code')} className="input font-mono"
            placeholder="e.g. E1023" autoComplete="off" {...invalidProps('emp-code', errors.employee_code)} />
          <FieldErr id="emp-code" text={errors.employee_code} />
          <p className="text-xs text-slate-400 mt-1">Your own staff number. The person can also sign in with it, and face photos are matched by it.</p>
        </div>
        <div>
          <label className="label" htmlFor="emp-phone">Phone</label>
          <input id="emp-phone" type="tel" inputMode="tel" maxLength={24} value={form.phone} onChange={set('phone')} className="input"
            placeholder="+91 98765 43210" {...invalidProps('emp-phone', errors.phone)} />
          <FieldErr id="emp-phone" text={errors.phone} />
        </div>
      </Section>

      <Section title="Access" hint={isSelf ? 'You cannot change your own role.' : 'Decides what this person can see and do.'}>
        {isSelf
          ? <RoleBadge role={form.role} />
          : <RolePicker value={form.role} onChange={(role) => setForm({ ...form, role })} />}
        {hrOnly && form.role !== 'admin' ? (
          <p className="flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
            <Info size={14} className="mt-px shrink-0" />
            <span>
              HR-only portal: a {roleLabel(form.role)} is a <b>record</b> the HR team manages. They can't sign in
              here. The password is only used by the desktop attendance agent.
            </span>
          </p>
        ) : (
          <ul className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600 space-y-1">
            {ROLES[form.role]?.abilities.map((a) => <li key={a}>• {a}</li>)}
          </ul>
        )}
        {isEdit && form.role === 'admin' && (
          <div data-testid="emp-hr-access">
            <label className="label" htmlFor="emp-hr-role">HR access</label>
            {fullHr && !isSelf ? (
              <select id="emp-hr-role" value={form.hr_role || 'full'} onChange={set('hr_role')} className="input"
                aria-describedby="emp-hr-role-hint" data-testid="emp-hr-role">
                {HR_ACCESS_ORDER.map((k) => <option key={k} value={k}>{HR_ACCESS[k].label}</option>)}
                {customRoles.length > 0 && (
                  <optgroup label="Custom roles">
                    {customRoles.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                  </optgroup>
                )}
              </select>
            ) : (
              <p id="emp-hr-role" className="text-sm text-slate-700" data-testid="emp-hr-role-text">{customLabel || hrAccessLabel(form.hr_role)}</p>
            )}
            <p id="emp-hr-role-hint" className="text-xs text-slate-500 mt-1">
              {isCustom ? 'A custom HR role: its areas are set under Roles and access.' : HR_ACCESS[form.hr_role || 'full']?.summary}
              {isSelf ? ' You cannot change your own HR access.' : !fullHr ? ' Only full HR can change it.' : ''}
            </p>
          </div>
        )}
      </Section>

      <Section title="Job Details">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="label" htmlFor="emp-department">Department</label>
            <input id="emp-department" list="department-options" maxLength={100} value={form.department} onChange={set('department')} className="input"
              placeholder="Choose a department" {...invalidProps('emp-department', errors.department)} />
            <FieldErr id="emp-department" text={errors.department} />
            <datalist id="department-options">
              {departments.map((d) => <option key={d.id} value={d.name} />)}
            </datalist>
          </div>
          <div>
            <label className="label" htmlFor="emp-designation">Designation</label>
            <input id="emp-designation" maxLength={100} value={form.designation} onChange={set('designation')} className="input"
              placeholder="e.g. Software Engineer" {...invalidProps('emp-designation', errors.designation)} />
            <FieldErr id="emp-designation" text={errors.designation} />
          </div>
          <div>
            <label className="label" htmlFor="emp-type">Employment type</label>
            <select id="emp-type" value={form.employment_type} onChange={set('employment_type')} className="input">
              {EMPLOYMENT_TYPES.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
          {form.pay_basis !== 'unpaid' && (
            <div>
              <label className="label" htmlFor="emp-monthly-salary">{form.pay_basis === 'stipend' ? 'Stipend a month (₹)' : 'Monthly salary (₹)'}</label>
              {isMasked(form.monthly_salary) ? (
                <p id="emp-monthly-salary" className="input bg-slate-50 text-slate-500" data-testid="emp-salary-masked">
                  <span aria-hidden="true">{form.monthly_salary}</span> <span className="text-xs">Hidden: your HR access doesn't include pay</span>
                </p>
              ) : (
                <input id="emp-monthly-salary" type="number" min="0" max="10000000" step="0.01" inputMode="decimal" value={form.monthly_salary}
                  onChange={set('monthly_salary')} className="input" aria-invalid={errors.monthly_salary ? true : undefined}
                  aria-describedby={[errors.monthly_salary && 'emp-monthly-salary-error', form.pay_basis === 'monthly' && 'emp-monthly-salary-hint'].filter(Boolean).join(' ') || undefined} />
              )}
              <FieldErr id="emp-monthly-salary" text={errors.monthly_salary} />
              {form.pay_basis === 'monthly' && (
                <p id="emp-monthly-salary-hint" className="text-xs text-slate-400 mt-1">
                  Without a salary structure this is the basic: HRA (40 %) is added on top, so gross is 1.4 times it.
                </p>
              )}
            </div>
          )}
        </div>
        <div>
          <label className="label" htmlFor="emp-manager">Reports to</label>
          <EmployeePick id="emp-manager" value={form.reporting_manager_id} onChange={set('reporting_manager_id')} roles="admin,manager"
            exclude={managerExclude} placeholder="— No manager —"
            optionLabel={(m) => `${m.name} · ${roleLabel(m.role)}${m.designation ? `, ${m.designation}` : ''}`}
            {...invalidProps('emp-manager', errors.reporting_manager_id)} />
          <FieldErr id="emp-manager" text={errors.reporting_manager_id} />
          <p className="text-xs text-slate-400 mt-1">Their manager will see their attendance and approve their leave.</p>
        </div>
        {user?.role === 'admin' && (
          <div>
            <label className={`label${mustChooseSite && !isEdit ? ' label-req' : ''}`} htmlFor="emp-location">Office location</label>
            <select id="emp-location" value={form.location_id} onChange={set('location_id')} className="input" {...invalidProps('emp-location', errors.location_id)}>
              <option value="">
                {defaultLocation ? `Default: ${defaultLocation.name} (${defaultLocation.timezone})`
                  : mustChooseSite ? 'Choose a site'
                    : firstSite ? `${firstSite.name} (${firstSite.timezone}): your company's site` : 'Default'}
              </option>
              {locations.filter((l) => l.is_active || String(l.id) === form.location_id).map((l) => (
                <option key={l.id} value={l.id}>{l.name} ({l.timezone})</option>
              ))}
            </select>
            <FieldErr id="emp-location" text={errors.location_id} />
            <p className="text-xs text-slate-400 mt-1">Their attendance is recorded and judged in this office's local time.</p>
          </div>
        )}
        {user?.role === 'admin' && divisions.length > 0 && (
          <div>
            <label className="label" htmlFor="emp-division">Division</label>
            <select id="emp-division" value={form.division_id} onChange={set('division_id')} className="input">
              <option value="">— None —</option>
              {divisions.map((d) => <option key={d.id} value={d.id}>{d.entity} › {d.name}</option>)}
            </select>
            <p className="text-xs text-slate-400 mt-1">A business unit of the entity of their office location.</p>
          </div>
        )}
        {user?.role === 'admin' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="emp-grade">Skill grade</label>
              <select id="emp-grade" value={form.skill_grade} onChange={set('skill_grade')} className="input">
                <option value="">— Not set —</option>
                {SKILL_GRADES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <p className="text-xs text-slate-400 mt-1">India: the state minimum wage for this grade is checked at payroll.</p>
            </div>
            <div>
              <label className="label" htmlFor="emp-joined">Joining day</label>
              <input id="emp-joined" type="date" min="1950-01-01" max={isoDaysFromToday(180)} value={form.join_date} onChange={set('join_date')}
                className="input" {...invalidProps('emp-joined', errors.join_date)} />
              <FieldErr id="emp-joined" text={errors.join_date} />
              <p className="text-xs text-slate-400 mt-1">Payroll pays from this day (the first month is pro rata); also gratuity and service years. Days before it are not counted as absent. For someone already working here, set their real joining day.</p>
            </div>
            {isEdit && (
              <div>
                <label className="label" htmlFor="emp-dob">Date of birth</label>
                <input id="emp-dob" type="date" value={form.date_of_birth || ''} onChange={set('date_of_birth')} className="input"
                  min="1900-01-01" max={todayISO()} data-testid="emp-dob" {...invalidProps('emp-dob', errors.date_of_birth)} />
                <FieldErr id="emp-dob" text={errors.date_of_birth} />
                <p className="text-xs text-slate-400 mt-1">From pre-boarding. The feed shows only the day and month of a birthday, never the year; the person can switch it off.</p>
              </div>
            )}
            {isEdit && (
              <div>
                <label className="label" htmlFor="emp-gender">Gender</label>
                {isMasked(form.gender) ? (
                  <p id="emp-gender" className="input bg-slate-50 text-slate-500"><span aria-hidden="true">{form.gender}</span> <span className="text-xs">Hidden for your HR access</span></p>
                ) : (
                  <select id="emp-gender" value={form.gender || ''} onChange={set('gender')} className="input" data-testid="emp-gender">
                    <option value="">— Not set —</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option>
                  </select>
                )}
                <p className="text-xs text-slate-400 mt-1">Used only for professional tax rules that differ for women.</p>
              </div>
            )}
            <div>
              <label className="label" htmlFor="emp-nationality">Nationality</label>
              <input id="emp-nationality" list="nationality-options" maxLength={2} className="input uppercase" autoComplete="off"
                placeholder="e.g. IN, AE, SA, PK" value={form.nationality} onChange={set('nationality')} {...invalidProps('emp-nationality', errors.nationality)} />
              <FieldErr id="emp-nationality" text={errors.nationality} />
              <datalist id="nationality-options">{NATIONALITIES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</datalist>
              <p className="text-xs text-slate-400 mt-1">Gulf: GOSI / GPSSA and the Emiratisation / Saudization share.</p>
            </div>
            <div className="space-y-2 sm:pt-6">
              <label className="flex items-center gap-2 text-sm"><input id="emp-outdoor" type="checkbox" checked={!!form.outdoor}
                onChange={(e) => setForm({ ...form, outdoor: e.target.checked })} /> Works outdoors (summer midday ban)</label>
              <label className="flex items-center gap-2 text-sm"><input id="emp-ramadan" type="checkbox" checked={!!form.ramadan_hours}
                onChange={(e) => setForm({ ...form, ramadan_hours: e.target.checked })} /> Ramadan hours (where the entity applies them per person)</label>
              <label className="flex items-center gap-2 text-sm"><input id="emp-multisite" type="checkbox" checked={!!form.multi_site}
                onChange={(e) => setForm({ ...form, multi_site: e.target.checked })} /> Works at several sites (no flag at other sites' cameras)</label>
            </div>
            {lines.length > 0 && <div>
              <label className="label" htmlFor="emp-line">Production line</label>
              <select id="emp-line" className="input" value={form.line_id} onChange={set('line_id')}>
                <option value="">— None —</option>
                {lines.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}{l.location ? ` (${l.location})` : ''}</option>)}
              </select>
            </div>}
            <div>
              <label className="label" htmlFor="emp-device-id">Device user ID</label>
              <input id="emp-device-id" className="input font-mono" maxLength={20} placeholder="the number enrolled on biometric machines"
                value={form.device_user_id} onChange={set('device_user_id')} {...invalidProps('emp-device-id', errors.device_user_id)} />
              <FieldErr id="emp-device-id" text={errors.device_user_id} />
              <p className="text-xs text-slate-400 mt-1">ZKTeco / eSSL machines send punches by this number.</p>
            </div>
          </div>
        )}
        {user?.role === 'admin' && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="label" htmlFor="emp-agency">Agency</label>
              <select id="emp-agency" value={form.agency_id} onChange={set('agency_id')} className="input">
                <option value="">— Own staff —</option>
                {agencies.filter((a) => a.is_active || String(a.id) === form.agency_id).map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="emp-pay-basis">Paid</label>
              <select id="emp-pay-basis" value={form.pay_basis} onChange={set('pay_basis')} className="input">
                <option value="monthly">Monthly salary (by day)</option>
                <option value="daily">Daily rate</option>
                <option value="hourly">Hourly rate</option>
                <option value="piece">Piece rate (Shop floor production)</option>
                <option value="stipend">Stipend (interns)</option>
                <option value="unpaid">Unpaid</option>
              </select>
            </div>
            {['daily', 'hourly'].includes(form.pay_basis) && (
              <div>
                <label className={`label${isMasked(form.pay_rate) ? '' : ' label-req'}`} htmlFor="emp-pay-rate">Rate (₹ per {form.pay_basis === 'daily' ? 'day' : 'hour'})</label>
                {isMasked(form.pay_rate) ? (
                  <p id="emp-pay-rate" className="input bg-slate-50 text-slate-500">
                    <span aria-hidden="true">{form.pay_rate}</span> <span className="text-xs">Hidden: your HR access doesn't include pay</span>
                  </p>
                ) : (
                  <input id="emp-pay-rate" type="number" min="0.01" step="0.01" inputMode="decimal" value={form.pay_rate}
                    onChange={set('pay_rate')} className="input" {...invalidProps('emp-pay-rate', errors.pay_rate)} />
                )}
                <FieldErr id="emp-pay-rate" text={errors.pay_rate} />
              </div>
            )}
            <p className="text-xs text-slate-400 sm:col-span-3 -mt-1">
              Agency staff get a contractor statement: no PF, ESI or TDS (the agency handles those). Daily rate: paid
              for days worked; hourly: for hours worked; piece rate: for the good pieces recorded on Shop floor.
            </p>
          </div>
        )}
        {isEdit && !isSelf && (
          <div>
            <label className="label" htmlFor="emp-status">Status</label>
            <select id="emp-status" value={String(form.is_active)} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'true' })} className="input">
              <option value="true">Active: can sign in</option>
              <option value="false">Inactive: sign-in blocked</option>
            </select>
          </div>
        )}
      </Section>

      {customFields.length > 0 && (
        <Section title="More Details" hint="Fields your HR team added (Organisation > Custom fields)." >
          <div data-testid="more-details">
            <CustomFieldInputs fields={customFields} values={form.custom || {}} errors={errors}
              onChange={(custom) => setForm({ ...form, custom })} />
          </div>
        </Section>
      )}
    </div>
  )
}

// UI-008: the shared dialog (focus in and back, Tab kept inside, Esc)
function ModalShell({ title, subtitle, onClose, children, footer }) {
  return (
    <Modal title={title} titleId="emp-modal-title" subtitle={subtitle} footer={footer} onClose={onClose} size="xl">
      {children}
    </Modal>
  )
}

/* Roadmap 20: the person was invited by email (or, without email set up, the link to share) */
function InvitedUserCard({ user, onDone, onAnother }) {
  const inv = user.invite || {}
  const copy = async () => {
    try { await navigator.clipboard.writeText(inv.url); toast.success('Link copied') }
    catch { toast.error('Copy failed. Select the link and copy it manually') }
  }
  return (
    <div className="space-y-5" data-testid="invited-user">
      <div className="flex items-start gap-3">
        <div className="h-10 w-10 shrink-0 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center">
          <CheckCircle2 size={20} />
        </div>
        <div className="min-w-0">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{user.name} was added</p>
          <p className="text-sm text-slate-500 mt-0.5">
            Role: <RoleBadge role={user.role} />{user.department ? ` · ${user.department}` : ''}
          </p>
        </div>
      </div>
      {inv.emailed ? (
        <p className="text-sm text-slate-700 [overflow-wrap:anywhere]">We emailed <b>{user.email}</b> a link to set their password. It works for 2 days; after that they can ask for a new one.</p>
      ) : (
        <>
          <p className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email is not set up, so nothing was sent. Share this link with {user.name} privately. It works once, for 2 days.</p>
          {inv.url && <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-700 break-all select-all" data-testid="invite-url">{inv.url}</div>}
        </>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={onAnother} className="btn-secondary">Create Another</button>
        {!inv.emailed && inv.url && <button type="button" onClick={copy} className="btn-secondary"><Copy size={15} /> Copy Link</button>}
        <button type="button" onClick={onDone} className="btn-primary">Done</button>
      </div>
    </div>
  )
}

function CreatedUserCard({ user, password, onDone, onAnother }) {
  const { hrOnly } = usePortalConfig()
  const portalUser = !hrOnly || user.role === 'admin'
  const text = `Your HR Manager account is ready.\nSign in at: ${window.location.origin}/login\n${realEmail(user) ? `Email: ${realEmail(user)}` : `Employee code: ${user.employee_code || '—'}`}\nTemporary password: ${password}`
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); toast.success('Login details copied') }
    catch { toast.error('Copy failed. Select the text and copy it manually') }
  }
  return (
    <div className="space-y-5">
      <div className="flex items-start gap-3">
        <div className="h-10 w-10 shrink-0 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center">
          <CheckCircle2 size={20} />
        </div>
        <div className="min-w-0">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">
            {portalUser ? `${user.name} can now sign in` : `${user.name} was added`}
          </p>
          <p className="text-sm text-slate-500 mt-0.5">
            Role: <RoleBadge role={user.role} />{user.department ? ` · ${user.department}` : ''}
          </p>
        </div>
      </div>
      {/* Roadmap 18 C: an email outside the company domains is saved, with a warning (not a block) */}
      {user.warnings?.length > 0 && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-900" role="status"
          data-testid="created-user-warning">
          <AlertTriangle size={16} className="mt-0.5 shrink-0 text-amber-600" aria-hidden="true" />
          <div className="min-w-0 break-words">{user.warnings.map((w) => <p key={w}>{w}</p>)}</div>
        </div>
      )}
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-6 text-slate-700 whitespace-pre-wrap break-all select-all">
        {text}
      </div>
      <p className="text-xs text-amber-700 bg-amber-50 rounded-lg px-3 py-2">
        {portalUser
          ? 'This password is shown only once. Share it privately and ask them to change it after first sign-in.'
          : 'HR-only portal: this person is a record and cannot sign in here. Use these details only to set up their desktop attendance agent. The password is shown only once.'}
      </p>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={onAnother} className="btn-secondary">Create Another</button>
        <button type="button" onClick={copy} className="btn-secondary"><Copy size={15} /> Copy Details</button>
        <button type="button" onClick={onDone} className="btn-primary">Done</button>
      </div>
    </div>
  )
}

function AddEmployeeModal({ onClose, departments = [] }) {
  const { user: me } = useAuth()
  const fresh = () => ({ ...EMPTY_FORM, join_date: localToday(), password: generatePassword() })
  const [start, setStart] = useState(fresh)
  const [form, setFormRaw] = useState(start)
  const [created, setCreated] = useState(null)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const qc = useQueryClient()
  const { data: customFields = [] } = useCustomFields()
  const mustChooseSite = useMustChooseSite(me?.role === 'admin')
  const setForm = (next) => { setErrors((er) => dropChanged(er, form, next)); setFormError(''); setFormRaw(next) }
  const reset = () => { const f = fresh(); setStart(f); setFormRaw(f); setErrors({}); setFormError(''); setCreated(null) }
  const close = () => { if (created || confirmDiscard(!sameForm(form, start))) onClose() }

  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/employees', data).then((r) => r.data),
    onSuccess: (user) => {
      qc.invalidateQueries({ queryKey: ['employees'] })
      qc.invalidateQueries({ queryKey: ['departments'] })
      setErrors({})
      setCreated({ user, password: form.password })
      if (user.warnings?.length) toast(user.warnings[0], { duration: 8000 })
    },
    onError: (e) => {
      const r = splitErrors(e, shownField, 'Could not create the user')
      setErrors(r.fields); setFormError(r.text)
      focusFirstError()
    },
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    const errs = checkEmployee(form, { mustChooseSite })
    if (Object.keys(errs).length) { setErrors(errs); setFormError(''); focusFirstError(); return }
    const payload = {
      ...form,
      email: form.email.trim().toLowerCase(),
      monthly_salary: form.pay_basis === 'unpaid' ? 0 : parseFloat(form.monthly_salary) || 0,
      reporting_manager_id: form.reporting_manager_id ? parseInt(form.reporting_manager_id) : null,
      location_id: form.location_id ? parseInt(form.location_id) : null,
      agency_id: form.agency_id ? parseInt(form.agency_id) : null,
      pay_rate: ['daily', 'hourly'].includes(form.pay_basis) && form.pay_rate !== '' ? parseFloat(form.pay_rate) : null,
      division_id: form.division_id ? parseInt(form.division_id) : null,
      skill_grade: form.skill_grade || null,
      join_date: form.join_date || null,
      nationality: form.nationality ? form.nationality.toUpperCase() : null,
      device_user_id: form.device_user_id?.trim() || null,
      line_id: form.line_id ? parseInt(form.line_id) : null,
      employee_code: form.employee_code?.trim() || null,
      custom: customPayload(customFields, form.custom),
    }
    if (!Object.keys(payload.custom).length) delete payload.custom
    if (!payload.join_date) delete payload.join_date
    if (!payload.phone) delete payload.phone
    if (!payload.department) delete payload.department
    if (!payload.reporting_manager_id) delete payload.reporting_manager_id
    if (!payload.location_id) delete payload.location_id
    if (payload.invite) delete payload.password               // roadmap 20: the email link instead
    mutation.mutate(payload)
  }

  if (created) {
    return (
      <ModalShell title="User Created" onClose={onClose}>
        {created.user.invite ? (
          <InvitedUserCard user={created.user} onDone={onClose} onAnother={reset} />
        ) : <CreatedUserCard
          user={created.user}
          password={created.password}
          onDone={onClose}
          onAnother={reset}
        />}
      </ModalShell>
    )
  }

  return (
    <ModalShell
      title="Add Employee"
      subtitle="Give someone access to HR Manager."
      onClose={close}
      footer={
        <div className="space-y-2">
          <FormError text={formError} testid="emp-form-error" />
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={close} className="btn-secondary">Cancel</button>
            <button type="submit" form="create-user-form" disabled={mutation.isPending} className="btn-primary">
              {mutation.isPending ? <Loader2 size={15} className="animate-spin" /> : <UserPlus size={15} />}
              {mutation.isPending ? 'Adding…' : 'Add Employee'}
            </button>
          </div>
        </div>
      }
    >
      <form id="create-user-form" onSubmit={handleSubmit} noValidate>
        <EmployeeFormFields form={form} setForm={setForm} departments={departments} errors={errors} />
      </form>
    </ModalShell>
  )
}

// Roadmap 22: a new sign-in email (a mistyped one, or a new company address)
function ChangeEmailPanel({ employee }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const [out, setOut] = useState(null)
  const mutation = useMutation({
    mutationFn: () => api.post(`/api/employees/${employee.id}/email`, { email: email.trim().toLowerCase() }).then((r) => r.data),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ['employees'] })
      setOut(data); setOpen(false); setError('')
      toast.success(`Email changed to ${data.email}`)
      if (data.warnings?.length) toast(data.warnings[0], { duration: 8000 })
    },
    onError: (e) => { setError(fieldErrors(e).email || parseApiError(e, 'Could not change the email')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const msg = checkField(email, { required: true, label: 'The new email', pattern: 'email' })
    if (msg) { setError(msg); focusFirstError(); return }
    mutation.mutate()
  }
  return (
    <div className="mt-6 pt-5 border-t border-slate-100 space-y-3" data-testid="change-email">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">Sign-in Email</p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{out?.email || employee.email}. Changing it signs them out everywhere and tells the old address.</p>
        </div>
        {!open && <button type="button" className="btn-secondary" onClick={() => { setOpen(true); setEmail(''); setError('') }}><Mail size={15} /> Change Email</button>}
      </div>
      {open && (
        <form className="flex flex-col sm:flex-row gap-2" onSubmit={submit} noValidate>
          <input id="emp-new-email" type="email" inputMode="email" maxLength={254} className="input flex-1 min-w-0" placeholder="new.name@company.com" value={email} autoFocus
            onChange={(e) => { setEmail(e.target.value); setError('') }} aria-label="New email" {...invalidProps('emp-new-email', error)} />
          <button type="submit" className="btn-primary" disabled={mutation.isPending}>
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />} {mutation.isPending ? 'Saving…' : 'Save'}</button>
          <button type="button" className="btn-secondary" onClick={() => { if (confirmDiscard(!!email.trim())) { setOpen(false); setError('') } }}>Cancel</button>
        </form>
      )}
      {error && <p id="emp-new-email-error" className="field-error" role="alert">{error}</p>}
      {out?.invite && !out.invite.emailed && out.invite.url && (
        <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2 break-all">Email is not set up: share the new set-password link privately: {out.invite.url}</p>
      )}
    </div>
  )
}

// Roadmap 20: invited, the password not set yet: send a new "set your password" link
function InvitePendingPanel({ employee }) {
  const [link, setLink] = useState(null)
  const mutation = useMutation({
    mutationFn: () => api.post(`/api/employees/${employee.id}/invite`).then((r) => r.data),
    onSuccess: (out) => {
      if (out.emailed) { setLink(null); toast.success(`A new link was emailed to ${employee.email}`) }
      else setLink(out.url)
    },
    onError: (e) => toast.error(parseApiError(e, 'Could not send a new link')),
  })
  return (
    <div className="mt-6 pt-5 border-t border-slate-100 space-y-3" data-testid="invite-pending">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">Waiting to Set a Password</p>
          <p className="text-xs text-slate-500">They were sent a link to set their password and haven't used it yet. A new link ends the old one.</p>
        </div>
        <button type="button" className="btn-secondary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
          {mutation.isPending ? <Loader2 size={15} className="animate-spin" /> : <Mail size={15} />} {mutation.isPending ? 'Sending…' : 'Send a New Link'}
        </button>
      </div>
      {link && (
        <>
          <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email is not set up, so nothing was sent. Share this link privately.</p>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-700 break-all select-all">{link}</div>
        </>
      )}
    </div>
  )
}

// HR Head sets a new password for someone: an employee who only ever had a
// random one (face-enrolled or created through WorkflowHub SSO) or who forgot
// theirs. Their HR password is the only one the portal accepts for an existing
// account, and the backend signs out all of their current sessions.
function ResetPasswordPanel({ employee }) {
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [done, setDone] = useState(null)
  const [error, setError] = useState('')

  const mutation = useMutation({
    mutationFn: (new_password) => api.put(`/api/employees/${employee.id}/password`, { new_password }),
    onSuccess: (_, new_password) => { setDone(new_password); setError(''); toast.success('Password reset') },
    onError: (e) => { setError(fieldErrors(e).new_password || parseApiError(e, 'Could not reset the password')); focusFirstError() },
  })
  const submit = () => {
    const msg = checkField(password, { required: true, label: 'The new password', min: 10, max: 128 })
    if (msg) { setError(msg); focusFirstError(); return }
    mutation.mutate(password)
  }

  const details = done &&
    `Your HR Manager password was reset.
Sign in at: ${window.location.origin}/login
${realEmail(employee) ? `Email: ${realEmail(employee)}` : `Employee code: ${employee.employee_code || '—'}`}
Password: ${done}`
  const copy = async () => {
    try { await navigator.clipboard.writeText(details); toast.success('Login details copied') }
    catch { toast.error('Copy failed. Select the text and copy it manually') }
  }

  return (
    <div className="mt-6 pt-5 border-t border-slate-100 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">Password</p>
          <p className="text-xs text-slate-500">Set a new password if they never had one or forgot it.</p>
        </div>
        {!open && !done && (
          <button type="button" className="btn-secondary" onClick={() => { setOpen(true); setPassword(generatePassword()); setShow(true) }}>
            <KeyRound size={15} /> Reset Password
          </button>
        )}
      </div>

      {open && !done && (
        <div className="flex flex-wrap gap-2">
          <div className="relative flex-1 min-w-[12rem]">
            <input id="emp-reset-password" type={show ? 'text' : 'password'} maxLength={128} autoComplete="new-password" value={password}
              onChange={(e) => { setPassword(e.target.value); setError('') }} className="input pe-10 font-mono" aria-label="New password"
              {...invalidProps('emp-reset-password', error)} />
            <button type="button" onClick={() => setShow((v) => !v)}
              className="absolute inset-y-0 end-0 px-3 text-slate-400 hover:text-slate-600"
              aria-label={show ? 'Hide password' : 'Show password'}>
              {show ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
          <button type="button" className="btn-secondary px-3" title="Generate a strong password"
            onClick={() => { setPassword(generatePassword()); setShow(true) }}>
            <Wand2 size={15} />
          </button>
          <button type="button" className="btn-primary" disabled={mutation.isPending} onClick={submit}>
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            {mutation.isPending ? 'Saving…' : 'Set Password'}
          </button>
        </div>
      )}
      {open && !done && error && <p id="emp-reset-password-error" className="field-error" role="alert">{error}</p>}

      {done && (
        <>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-6 text-slate-700 whitespace-pre-wrap break-all select-all">
            {details}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-amber-700">Shown only once. Their other sessions were signed out.</p>
            <button type="button" onClick={copy} className="btn-secondary"><Copy size={15} /> Copy Details</button>
          </div>
        </>
      )}
    </div>
  )
}

function EditEmployeeModal({ employee, onClose, departments = [], isSelf = false }) {
  const qc = useQueryClient()
  const { user } = useAuth()
  const [start] = useState(() => ({
    name:                 employee.name        || '',
    phone:                employee.phone       || '',
    department:           employee.department  || '',
    designation:          employee.designation || '',
    monthly_salary:       employee.monthly_salary ?? '',
    role:                 employee.role        || 'employee',
    employment_type:      employee.employment_type || 'full_time',
    reporting_manager_id: employee.reporting_manager_id ? String(employee.reporting_manager_id) : '',
    location_id:          employee.location_id ? String(employee.location_id) : '',
    agency_id:            employee.agency_id ? String(employee.agency_id) : '',
    pay_basis:            employee.pay_basis || 'monthly',
    pay_rate:             employee.pay_rate ?? '',
    division_id:          employee.division_id ? String(employee.division_id) : '',
    skill_grade:          employee.skill_grade || '',
    join_date:            employee.join_date ? String(employee.join_date).slice(0, 10) : '',
    date_of_birth:        employee.date_of_birth ? String(employee.date_of_birth).slice(0, 10) : '',   // Phase 16 B (HR)
    gender:               employee.gender || '',                                                      // 28 J (HR)
    nationality:          employee.nationality || '',
    outdoor:              !!employee.outdoor,
    ramadan_hours:        !!employee.ramadan_hours,
    device_user_id:       employee.device_user_id || '',
    multi_site:           !!employee.multi_site,
    line_id:              employee.line_id ? String(employee.line_id) : '',
    employee_code:        employee.employee_code || '',
    is_active:            employee.is_active ?? true,
    custom:               { ...(employee.custom || {}) },
    hr_role:              employee.hr_role || 'full',            // Phase 17 C
    hr_role_label:        employee.hr_role_label,               // 28 K: a custom role's name
  }))
  const [form, setFormRaw] = useState(start)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const { data: customFields = [] } = useCustomFields()
  const setForm = (next) => { setErrors((er) => dropChanged(er, form, next)); setFormError(''); setFormRaw(next) }
  const close = () => { if (confirmDiscard(!sameForm(form, start))) onClose() }
  const dobBefore = employee.date_of_birth ? String(employee.date_of_birth).slice(0, 10) : ''

  const mutation = useMutation({
    // Phase 10 A: the version this form was opened with; if someone saved in between, the server says 412
    mutationFn: (data) => api.put(`/api/employees/${employee.id}`, data,
      employee.version ? { headers: { 'If-Match': employee.version } } : undefined),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['employees'] })
      qc.invalidateQueries({ queryKey: ['departments'] })
      qc.invalidateQueries({ queryKey: ['locations'] })
      toast.success('Changes saved')
      onClose()
    },
    onError: (e) => {
      if (errorCode(e) === 'edit_conflict') {
        qc.invalidateQueries({ queryKey: ['employees'] })
        toast.error(errorText(e), { duration: 8000 })
        onClose()
        return
      }
      const r = splitErrors(e, shownField, 'Could not save the changes')
      setErrors(r.fields); setFormError(r.text)
      focusFirstError()
    },
  })

  const handleSubmit = (e) => {
    e.preventDefault()
    const errs = checkEmployee(form, { isEdit: true, dobChanged: user?.role === 'admin' && (form.date_of_birth || '') !== dobBefore })
    if (Object.keys(errs).length) { setErrors(errs); setFormError(''); focusFirstError(); return }
    const payload = {
      name:            form.name || undefined,
      phone:           form.phone || null,
      department:      form.department,
      designation:     form.designation || undefined,
      monthly_salary:  form.pay_basis === 'unpaid' ? 0 : form.monthly_salary !== '' ? parseFloat(form.monthly_salary) : undefined,
      employment_type: form.employment_type,
      reporting_manager_id: form.reporting_manager_id ? parseInt(form.reporting_manager_id) : null,
      location_id:     form.location_id ? parseInt(form.location_id) : null,
      agency_id:       form.agency_id ? parseInt(form.agency_id) : null,
      pay_basis:       form.pay_basis,
      pay_rate:        ['daily', 'hourly'].includes(form.pay_basis) && form.pay_rate !== '' ? parseFloat(form.pay_rate) : null,
      division_id:     form.division_id ? parseInt(form.division_id) : null,
      skill_grade:     form.skill_grade || null,
      join_date:       form.join_date || undefined,
      nationality:     form.nationality ? form.nationality.toUpperCase() : null,
      outdoor:         !!form.outdoor,
      ramadan_hours:   !!form.ramadan_hours,
      device_user_id:  form.device_user_id?.trim() || null,
      multi_site:      !!form.multi_site,
      line_id:         form.line_id ? parseInt(form.line_id) : null,
      employee_code:   form.employee_code?.trim() || null,
    }
    if (user?.role === 'admin' && (form.date_of_birth || '') !== dobBefore) {
      payload.date_of_birth = form.date_of_birth || null                  // Phase 16 B: only when HR changed it
    }
    if (user?.role === 'admin' && !isMasked(employee.gender) && (form.gender || '') !== (employee.gender || '')) {
      payload.gender = form.gender || null                                // 28 J: only when HR changed it
    }
    const custom = customPayload(customFields, form.custom, employee.custom || {})   // only what changed
    if (Object.keys(custom).length) payload.custom = custom
    if (!isSelf) {
      payload.role = form.role
      payload.is_active = form.is_active
      // Phase 17 C: full HR gives an HR sub-role (only to an HR user; the server checks it too)
      if (form.role === 'admin' && (form.hr_role || 'full') !== (employee.hr_role || 'full')) payload.hr_role = form.hr_role
    }
    // Phase 17 C: a value masked for this viewer is never sent back
    for (const k of ['monthly_salary', 'pay_rate']) if (isMasked(form[k]) || isMasked(employee[k])) delete payload[k]
    mutation.mutate(payload)
  }

  return (
    <ModalShell
      title="Edit User"
      subtitle={realEmail(employee) || (employee.employee_code ? `No email (signs in with code ${employee.employee_code})` : 'No email')}
      onClose={close}
      footer={
        <div className="space-y-2">
          <FormError text={formError} testid="emp-form-error" />
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={close} className="btn-secondary">Cancel</button>
            <button type="submit" form="edit-user-form" disabled={mutation.isPending} className="btn-primary">
              {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
              {mutation.isPending ? 'Saving…' : 'Save Changes'}
            </button>
          </div>
        </div>
      }
    >
      <form id="edit-user-form" onSubmit={handleSubmit} noValidate>
        <EmployeeFormFields form={form} setForm={setForm} departments={departments}
          managerExclude={employee.id} isEdit isSelf={isSelf} errors={errors} />
      </form>
      {!isSelf && !employee.is_active && employee.employment_status === 'exited' && (
        <div className="mt-6 pt-5 border-t border-slate-100 space-y-2" data-testid="emp-rehire">
          <p className="text-sm font-semibold text-slate-900">Left the Company</p>
          <p className="text-xs text-slate-500">They left through an exit. Bring them back with Rehire (a new joining day), not by switching them active.</p>
          <RehireForm employee={employee} onDone={onClose} />
        </div>
      )}
      {!isSelf && employee.is_active && <ChangeEmailPanel employee={employee} />}
      {!isSelf && employee.password_pending_at && <InvitePendingPanel employee={employee} />}
      {!isSelf && <ResetPasswordPanel employee={employee} />}
    </ModalShell>
  )
}

function DeleteEmployeeModal({ employee, onClose }) {
  const qc = useQueryClient()

  const mutation = useMutation({
    mutationFn: () => api.delete(`/api/employees/${employee.id}`),
    onSuccess: () => { qc.invalidateQueries(['employees']); toast.success('Employee deleted'); onClose() },
    onError: (e) => toast.error(parseApiError(e, 'Could not delete the employee')),
  })

  return (
    <ConfirmDialog title="Delete Employee" danger busy={mutation.isPending} testid="emp-delete"
      confirmLabel={mutation.isPending ? 'Deleting…' : 'Delete'}
      onConfirm={() => mutation.mutate()} onClose={() => !mutation.isPending && onClose()}>
      <p>
        Are you sure you want to delete <span className="font-medium text-slate-900"><bdi>{employee.name}</bdi></span> (<bdi>{signInId(employee)}</bdi>)?
        This action cannot be undone.
      </p>
    </ConfirmDialog>
  )
}

/** Pending "Request access" submissions from the login page. Only shown when
 *  there is something to decide. Approving makes the person an HR Head. */
function AccessRequests() {
  const qc = useQueryClient()
  const { data } = useQuery({
    queryKey: ['access-requests'],
    queryFn: () => api.get('/api/access-requests').then((r) => r.data.requests),
    refetchInterval: 60_000,
  })
  const decide = useMutation({
    mutationFn: ({ id, action }) => api.post(`/api/access-requests/${id}/${action}`).then((r) => r.data),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['access-requests'] })
      qc.invalidateQueries({ queryKey: ['employees'] })
      toast.success(res.status === 'approved' ? `${res.email} is now an HR Head` : `Request from ${res.email} rejected`)
    },
    onError: (e) => toast.error(parseApiError(e, 'Could not update the request')),
  })

  if (!data?.length) return null

  return (
    <div className="card border-amber-200 overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 px-4 sm:px-5 py-3 bg-amber-50/70 border-b border-amber-100">
        <Inbox size={16} className="text-amber-600" aria-hidden="true" />
        <p className="text-sm font-semibold text-slate-900">Access Requests</p>
        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">{data.length}</span>
        <p className="ms-auto hidden sm:block text-xs text-slate-500">Approving gives full HR Head access.</p>
      </div>
      <ul className="divide-y divide-slate-100">
        {data.map((r) => (
          <li key={r.id} className="flex flex-col sm:flex-row sm:items-center gap-3 px-4 sm:px-5 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{r.name}</p>
              <p className="text-xs text-slate-500 truncate" title={[r.email, r.designation, r.department, r.phone].filter(Boolean).join(' · ')}>
                {r.email}
                {r.designation ? ` · ${r.designation}` : ''}
                {r.department ? `, ${r.department}` : ''}
                {r.phone ? <> · <span dir="ltr">{r.phone}</span></> : ''}
              </p>
              {r.requested_at && (
                <p className="text-[11px] text-slate-400">Requested {new Date(r.requested_at + 'Z').toLocaleString()}</p>
              )}
            </div>
            <div className="flex flex-wrap gap-2 shrink-0">
              <button className="btn-secondary px-3 py-1.5 text-xs" disabled={decide.isPending}
                onClick={() => decide.mutate({ id: r.id, action: 'reject' })}>
                Reject
              </button>
              <button className="btn-primary px-3 py-1.5 text-xs" disabled={decide.isPending}
                onClick={() => decide.mutate({ id: r.id, action: 'approve' })}>
                Approve as HR Head
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

// UI-023: one person on a phone; the name opens the profile, Edit and Delete are 44 px
function EmployeeCard({ emp, isHR, isMe, onEdit, onDelete }) {
  const pay = isMasked(emp.monthly_salary) ? null : payText(emp)
  return (
    <li className="flex items-start gap-2 px-3 py-3" data-testid={`emp-card-${emp.id}`}>
      <div className="min-w-0 flex-1">
        <Link to={`/employees/${emp.id}`} className="flex min-h-11 flex-col justify-center rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
          <span className="font-medium text-slate-900 [overflow-wrap:anywhere]">
            <bdi>{emp.name}</bdi>
            {emp.employee_code && <span className="ms-1.5 text-xs font-normal text-slate-400 font-mono" dir="ltr">#{emp.employee_code}</span>}
          </span>
          {(emp.department || emp.designation) && (
            <span className="text-xs text-slate-500 [overflow-wrap:anywhere]">{[emp.designation, emp.department].filter(Boolean).join(' · ')}</span>
          )}
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-1.5">
          <RoleBadge role={emp.role} />
          <span className={`chip ${emp.is_active ? 'bg-emerald-50 text-emerald-700 ring-emerald-600/15' : 'bg-red-50 text-red-700 ring-red-600/15'}`}>
            {emp.is_active ? 'Active' : 'Inactive'}
          </span>
          {pay && <span className="text-xs text-slate-500 tabular-nums" dir="ltr">{pay}</span>}
        </div>
        {emp.phone && <p className="mt-1 text-xs text-slate-400"><span dir="ltr">{emp.phone}</span></p>}
      </div>
      {isHR && (
        <div className="flex shrink-0 items-center">
          <button type="button" onClick={onEdit} className="inline-flex h-11 w-11 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-brand-700"
            aria-label={`Edit ${emp.name}`} title="Edit">
            <Pencil size={16} aria-hidden="true" />
          </button>
          {!isMe && (
            <button type="button" onClick={onDelete} className="inline-flex h-11 w-11 items-center justify-center rounded-lg text-slate-500 hover:bg-red-50 hover:text-red-700"
              aria-label={`Delete ${emp.name}`} title="Delete employee">
              <Trash2 size={16} aria-hidden="true" />
            </button>
          )}
        </div>
      )}
    </li>
  )
}

export default function Employees() {
  const { user } = useAuth()
  const { hrOnly } = usePortalConfig()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [showAddModal, setShowAddModal] = useState(false)
  const [editEmployee, setEditEmployee] = useState(null)
  const [deleteEmployee, setDeleteEmployee] = useState(null)
  const [showInactive, setShowInactive] = useState(false)
  // 34 S: the server pages (50), searches and filters; the role cards come with the page
  const [page, setPage] = useState(1)
  const [deptId, setDeptId] = useState('')
  const [siteId, setSiteId] = useState('')
  const q = useDebounced(search.trim())
  useEffect(() => { setPage(1) }, [q, showInactive, deptId, siteId])
  const size = 50

  const listQ = useQuery({
    queryKey: ['employees', 'page', { showInactive, page, q, deptId, siteId }],
    queryFn: () => api.get('/api/employees', { params: {
      page, size, include_inactive: showInactive || undefined, q: q || undefined,
      department_id: deptId || undefined, location_id: siteId || undefined } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
  const { data: listed, isLoading } = listQ
  const employees = listed?.items || []
  const total = listed?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / size))
  const sitesQ = useQuery({ queryKey: ['locations'], enabled: user?.role === 'admin', staleTime: 300_000, retry: false,
    queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const sites = (sitesQ.data || []).filter((s) => s.is_active)

  const { data: customFields = [] } = useCustomFields()
  const listFields = customFields.filter((f) => f.show_in_list)

  const { data: departments = [] } = useQuery({
    queryKey: ['departments'],
    queryFn: () => api.get('/api/departments').then((r) => r.data.departments),
  })

  const filtered = employees
  const wide = useWide('(min-width: 640px)')    // UI-023: cards below sm, the table from sm up

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
        <div className="min-w-0">
          <h1 className="page-title">Employees</h1>
          <p className="page-subtitle">
            {hrOnly
              ? 'Everyone the HR team manages. Only HR Heads sign in to this portal.'
              : 'Everyone with access to HR Manager, and what they can do.'}
          </p>
        </div>
        {user?.role === 'admin' && (
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => navigate('/employees/import')} className="btn-secondary min-h-11 sm:min-h-0">
              <Upload size={16} /> Bulk Import
            </button>
            <button type="button" onClick={() => setShowAddModal(true)} className="btn-primary min-h-11 sm:min-h-0">
              <UserPlus size={16} /> Add Employee
            </button>
          </div>
        )}
      </div>

      <CompanyLimitBanner keys={['employees']} />
      {user?.role === 'admin' && <AccessRequests />}

      <div className="grid grid-cols-3 gap-2 sm:gap-4" data-testid="emp-role-counts">
        {ROLE_ORDER.map((key) => {
          const [Icon, tint] = ROLE_TILE[key]
          return (
            <div key={key} className="card px-3 py-2.5 sm:p-5 flex items-center gap-3">
              <span className={`hidden sm:grid h-10 w-10 shrink-0 place-items-center rounded-[10px] ${tint}`}><Icon size={18} aria-hidden="true" /></span>
              <div className="min-w-0 flex-1">
                <p className="text-xs sm:text-sm text-slate-500 truncate">{ROLES[key].label}s</p>
                <p className="text-lg sm:text-2xl font-semibold text-slate-900 tabular-nums">
                  {listed?.role_counts?.[key] ?? 0}
                </p>
              </div>
              <span className="hidden sm:inline-flex"><RoleBadge role={key} /></span>
            </div>
          )
        })}
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="relative flex-1 min-w-0">
          <Search size={16} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
          <input type="search" placeholder="Search by name, email, code or department..." aria-label="Search employees" maxLength={100}
            value={search} onChange={(e) => setSearch(e.target.value)} className="input ps-9 min-h-11 sm:min-h-0" />
        </div>
        {departments.length > 0 && (
          <select aria-label="Department" value={deptId} onChange={(e) => setDeptId(e.target.value)} className="input sm:w-auto min-h-11 sm:min-h-0" data-testid="emp-dept">
            <option value="">All departments</option>
            {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        )}
        {sites.length > 1 && (
          <select aria-label="Site" value={siteId} onChange={(e) => setSiteId(e.target.value)} className="input sm:w-auto min-h-11 sm:min-h-0" data-testid="emp-site">
            <option value="">All sites</option>
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        )}
        {user?.role === 'admin' && (
          <label className="flex items-center gap-2 min-h-10 text-sm text-slate-600 whitespace-nowrap cursor-pointer select-none px-1">
            <input type="checkbox" checked={showInactive}
              onChange={(e) => setShowInactive(e.target.checked)}
              className="rounded border-slate-300 text-brand-600 focus:ring-brand-500" />
            Show Inactive
          </label>
        )}
      </div>

      <div className={wide ? 'card overflow-x-auto' : 'card'}>
        {!wide && filtered.length > 0 && (
          <ul className="divide-y divide-slate-100" aria-label="Employees" data-testid="emp-cards">
            {filtered.map((emp) => <EmployeeCard key={emp.id} emp={emp} isHR={user?.role === 'admin'} isMe={emp.id === user?.id}
              onEdit={() => setEditEmployee(emp)} onDelete={() => setDeleteEmployee(emp)} />)}
          </ul>
        )}
        {(wide || filtered.length === 0) && (
        <table className={`w-full text-sm ${filtered.length ? 'min-w-[720px]' : ''}`}>
          <thead className={wide ? 'table-head' : 'sr-only'}>
            <tr>
              {['Name', 'Department', 'Type', 'Salary', 'Role', 'Profile', 'Status', ''].map((h) => (
                <th key={h} className={`px-4 py-3 font-medium whitespace-nowrap ${h === 'Salary' ? 'text-end' : 'text-start'}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filtered.map((emp) => (
              <tr key={emp.id} className="hover:bg-slate-50 transition-colors">
                <td className="px-4 py-3">
                  <div className="font-medium text-slate-900 max-w-[18rem] break-words">
                    <bdi>{emp.name}</bdi>
                    {emp.employee_code && <span className="ms-1.5 text-xs font-normal text-slate-400 font-mono" data-testid={`emp-code-${emp.id}`} dir="ltr">#{emp.employee_code}</span>}
                  </div>
                  {realEmail(emp)
                    ? <div className="text-xs text-slate-400 truncate max-w-[18rem]" title={emp.email}><bdi>{emp.email}</bdi></div>
                    : <div className="text-xs text-slate-400" data-testid={`emp-no-email-${emp.id}`}>No email</div>}
                  {emp.phone && <div className="text-xs text-slate-400"><span dir="ltr">{emp.phone}</span></div>}
                  {listFields.some((f) => customValueText(f, emp.custom?.[f.key]) !== null) && (
                    <div className="text-xs text-slate-400 max-w-[18rem] break-words" data-testid={`emp-custom-${emp.id}`}>
                      {listFields.map((f) => [f, customValueText(f, emp.custom?.[f.key])]).filter(([, v]) => v !== null)
                        .map(([f, v]) => `${f.label}: ${v}`).join(' · ')}
                    </div>
                  )}
                </td>
                {/* break-words, not anywhere: the longest word sets the column's least width (no "Productio n") */}
                <td className="px-4 py-3">
                  <div className={`min-w-[7rem] max-w-[14rem] break-words ${emp.department ? 'text-slate-700' : 'text-slate-400'}`}>{emp.department || '—'}</div>
                  <div className="text-xs text-slate-500 min-w-[7rem] max-w-[14rem] break-words">{emp.designation || ''}</div>
                </td>
                <td className="px-4 py-3">
                  <span className={`chip capitalize ${EMP_TYPE_COLORS[emp.employment_type] || 'bg-slate-100 text-slate-700'}`}>
                    {emp.employment_type?.replaceAll('_', ' ') || 'Full Time'}
                  </span>
                </td>
                <td className="px-4 py-3 text-end text-slate-700 whitespace-nowrap tabular-nums">
                  {isMasked(emp.monthly_salary)
                    ? <span title="Hidden: your HR access doesn't include pay" data-testid={`emp-salary-masked-${emp.id}`}>{emp.monthly_salary}<span className="sr-only"> (hidden)</span></span>
                    : <span dir="ltr">{payText(emp) ?? money(0, emp.currency)}</span>}
                </td>
                <td className="px-4 py-3 whitespace-nowrap">
                  <RoleBadge role={emp.role} />
                </td>
                <td className="px-4 py-3">
                  {emp.profile_complete
                    ? <CheckCircle2 size={16} className="text-emerald-600" />
                    : <Circle size={16} className="text-slate-400" />}
                </td>
                <td className="px-4 py-3">
                  <span className={`chip ${emp.is_active ? 'bg-emerald-50 text-emerald-700 ring-emerald-600/15' : 'bg-red-50 text-red-700 ring-red-600/15'}`}>
                    {emp.is_active ? 'Active' : 'Inactive'}
                  </span>
                </td>
                <td className="px-3 py-2">
                  <div className="flex items-center justify-end gap-0.5">
                    {user?.role === 'admin' && (
                      <button type="button" onClick={() => setEditEmployee(emp)} className={`${ROW_BTN} text-slate-400 hover:bg-slate-100 hover:text-brand-700`}
                        aria-label={`Edit ${emp.name}`} title="Edit">
                        <Pencil size={14} />
                      </button>
                    )}
                    {user?.role === 'admin' && emp.id !== user.id && (
                      <button type="button" onClick={() => setDeleteEmployee(emp)} className={`${ROW_BTN} text-slate-400 hover:bg-red-50 hover:text-red-700`}
                        title="Delete employee" aria-label={`Delete ${emp.name}`}>
                        <Trash2 size={14} />
                      </button>
                    )}
                    <Link to={`/employees/${emp.id}`} className={`${ROW_BTN} text-brand-600 hover:bg-brand-50 hover:text-brand-700`} aria-label={`Open ${emp.name}'s profile`}>
                      <ExternalLink size={15} aria-hidden="true" />
                    </Link>
                  </div>
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr><td colSpan={8}>
                {/* in view on a phone, where the table is wider than the card */}
                <div className="sticky start-0 max-w-[calc(100vw-2.25rem)]">
                {listQ.isError
                  ? <LoadError error={listQ.error} onRetry={listQ.refetch} retrying={listQ.isFetching} fallback="Could not load the employees" testId="emp-load-error" />
                  : q || deptId || siteId
                  ? <EmptyState icon={Search} title="No Employees Found" text="Nobody matches this search or filter. Try another name, code or department." testid="emp-empty" />
                  : <EmptyState icon={UserPlus} title="No Employees Found" testid="emp-empty"
                      text={user?.role === 'admin' ? 'Add an employee, or add many at once with Bulk Import.' : 'People you can see show here.'}
                      action={user?.role === 'admin' ? <button type="button" className="btn-primary" onClick={() => setShowAddModal(true)}><UserPlus size={16} /> Add Employee</button> : null} />}
                </div>
              </td></tr>
            )}
          </tbody>
        </table>
        )}
        {total > size && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-t border-slate-100 text-sm text-slate-600" data-testid="emp-pages">
            <span className="tabular-nums">{(page - 1) * size + 1}–{Math.min(page * size, total)} of {total.toLocaleString()}</span>
            <span className="flex gap-2">
              <button type="button" className="btn-secondary px-3 py-1.5 min-h-11 sm:min-h-0" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <button type="button" className="btn-secondary px-3 py-1.5 min-h-11 sm:min-h-0" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
            </span>
          </div>
        )}
      </div>

      {showAddModal && <AddEmployeeModal onClose={() => setShowAddModal(false)} departments={departments} />}
      {editEmployee && <EditEmployeeModal employee={editEmployee} onClose={() => setEditEmployee(null)} departments={departments} isSelf={editEmployee.id === user?.id} />}
      {deleteEmployee && <DeleteEmployeeModal employee={deleteEmployee} onClose={() => setDeleteEmployee(null)} />}
    </div>
  )
}
