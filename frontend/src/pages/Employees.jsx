import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Search, X, Loader2, ExternalLink, CheckCircle2, Circle, Pencil, Trash2, AlertTriangle, UserPlus, Eye, EyeOff, Wand2, Copy, Inbox, Info, KeyRound, Upload, Mail } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money, payText } from '../services/money'
import LoadingSpinner from '../components/LoadingSpinner'
import { useAuth } from '../context/AuthContext'
import { ROLES, ROLE_ORDER, RoleBadge, roleLabel, HR_ACCESS, HR_ACCESS_ORDER, hrAccessLabel, isMasked } from '../services/roles'
import { usePortalConfig } from '../services/portal'
import { errorCode, errorText, fieldErrors } from '../services/errors'
import RehireForm from '../components/RehireForm'      // roadmap 21
import { CustomFieldInputs, customPayload, customValueText, useCustomFields } from '../components/CustomFields'
import EmployeePick, { useDebounced } from '../components/EmployeePick'

function parseApiError(e, fallback = 'Something went wrong') {
  return errorText(e, fallback)        // Phase 10 A: the shared wording (references, 429, offline)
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
// Nationalities common on Indian and Gulf factory floors (ISO codes; any other code can be typed)
const NATIONALITIES = [['IN', 'India'], ['AE', 'United Arab Emirates'], ['SA', 'Saudi Arabia'], ['QA', 'Qatar'],
  ['KW', 'Kuwait'], ['OM', 'Oman'], ['BH', 'Bahrain'], ['PK', 'Pakistan'], ['BD', 'Bangladesh'], ['NP', 'Nepal'],
  ['LK', 'Sri Lanka'], ['PH', 'Philippines'], ['EG', 'Egypt'], ['JO', 'Jordan'], ['SY', 'Syria'], ['YE', 'Yemen'],
  ['SD', 'Sudan'], ['ET', 'Ethiopia'], ['KE', 'Kenya'], ['UG', 'Uganda'], ['ID', 'Indonesia']]
const SKILL_GRADES = [['unskilled', 'Unskilled'], ['semi_skilled', 'Semi-skilled'], ['skilled', 'Skilled'], ['highly_skilled', 'Highly skilled']]

const EMP_TYPE_COLORS = {
  full_time: 'bg-blue-100 text-blue-700',
  part_time: 'bg-yellow-100 text-yellow-700',
  contract:  'bg-orange-100 text-orange-700',
  intern:    'bg-pink-100 text-pink-700',
}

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
            className={`text-left rounded-lg border px-3 py-2.5 transition ${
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
          <label className="label">Full name *</label>
          <input required value={form.name} onChange={set('name')} className="input" placeholder="e.g. Abhishek Raut" />
        </div>
        {!isEdit && (
          <>
            <div>
              <label className="label" htmlFor="emp-email">Work email *</label>
              <input id="emp-email" type="email" required value={form.email} onChange={set('email')} className="input" placeholder="name@company.com" />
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
              <label className="label">Temporary password * <span className="font-normal text-slate-400">(min 10 characters, not a common one)</span></label>
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={10}
                    value={form.password}
                    onChange={set('password')}
                    className="input pr-10 font-mono"
                  />
                  <button type="button" onClick={() => setShowPassword((v) => !v)}
                    className="absolute inset-y-0 right-0 px-3 text-slate-400 hover:text-slate-600"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}>
                    {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
                <button type="button" className="btn-secondary px-3" title="Generate a strong password"
                  onClick={() => { setForm({ ...form, password: generatePassword() }); setShowPassword(true) }}>
                  <Wand2 size={15} /> <span className="hidden sm:inline">Generate</span>
                </button>
              </div>
            </div>}
          </>
        )}
        <div>
          <label className="label" htmlFor="emp-code">Employee code</label>
          <input id="emp-code" maxLength={30} value={form.employee_code ?? ''} onChange={set('employee_code')} className="input font-mono"
            placeholder="e.g. E1023" autoComplete="off" />
          <p className="text-xs text-slate-400 mt-1">Your own staff number. The person can also sign in with it, and face photos are matched by it.</p>
        </div>
        <div>
          <label className="label">Phone</label>
          <input type="tel" value={form.phone} onChange={set('phone')} className="input" placeholder="+91 98765 43210" />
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

      <Section title="Job details">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="label">Department</label>
            <input list="department-options" value={form.department} onChange={set('department')} className="input"
              placeholder="Choose or type a new one" />
            <datalist id="department-options">
              {departments.map((d) => <option key={d.id} value={d.name} />)}
            </datalist>
          </div>
          <div>
            <label className="label">Designation</label>
            <input value={form.designation} onChange={set('designation')} className="input" placeholder="e.g. Software Engineer" />
          </div>
          <div>
            <label className="label">Employment type</label>
            <select value={form.employment_type} onChange={set('employment_type')} className="input">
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
                <input id="emp-monthly-salary" type="number" min="0" value={form.monthly_salary} onChange={set('monthly_salary')} className="input" />
              )}
            </div>
          )}
        </div>
        <div>
          <label className="label">Reports to</label>
          <EmployeePick value={form.reporting_manager_id} onChange={set('reporting_manager_id')} roles="admin,manager"
            exclude={managerExclude} placeholder="— No manager —"
            optionLabel={(m) => `${m.name} · ${roleLabel(m.role)}${m.designation ? `, ${m.designation}` : ''}`} />
          <p className="text-xs text-slate-400 mt-1">Their manager will see their attendance and approve their leave.</p>
        </div>
        {user?.role === 'admin' && (
          <div>
            <label className="label">Office location</label>
            <select value={form.location_id} onChange={set('location_id')} className="input" required={mustChooseSite && !isEdit}>
              <option value="">
                {defaultLocation ? `Default: ${defaultLocation.name} (${defaultLocation.timezone})`
                  : mustChooseSite ? 'Choose a site'
                    : firstSite ? `${firstSite.name} (${firstSite.timezone}): your company's site` : 'Default'}
              </option>
              {locations.filter((l) => l.is_active || String(l.id) === form.location_id).map((l) => (
                <option key={l.id} value={l.id}>{l.name} ({l.timezone})</option>
              ))}
            </select>
            <p className="text-xs text-slate-400 mt-1">Their attendance is recorded and judged in this office's local time.</p>
            {errors?.location_id && <p className="text-xs text-red-600 mt-1" role="alert">{errors.location_id}</p>}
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
              <input id="emp-joined" type="date" value={form.join_date} onChange={set('join_date')} className="input" />
              <p className="text-xs text-slate-400 mt-1">Payroll pays from this day (the first month is pro rata); also gratuity and service years. Days before it are not counted as absent. For someone already working here, set their real joining day.</p>
            </div>
            {isEdit && (
              <div>
                <label className="label" htmlFor="emp-dob">Date of birth</label>
                <input id="emp-dob" type="date" value={form.date_of_birth || ''} onChange={set('date_of_birth')} className="input"
                  max={new Date().toISOString().slice(0, 10)} data-testid="emp-dob"
                  aria-invalid={errors.date_of_birth ? true : undefined} aria-describedby={errors.date_of_birth ? 'emp-dob-error' : undefined} />
                {errors.date_of_birth && <p id="emp-dob-error" className="text-xs text-red-600 mt-1" role="alert">{errors.date_of_birth}</p>}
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
              <input id="emp-nationality" list="nationality-options" maxLength={2} className="input uppercase"
                placeholder="e.g. IN, AE, SA, PK" value={form.nationality} onChange={set('nationality')} />
              <datalist id="nationality-options">{NATIONALITIES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</datalist>
              <p className="text-xs text-slate-400 mt-1">Gulf: GOSI / GPSSA and the Emiratisation / Saudization share.</p>
            </div>
            <div className="space-y-2 pt-6">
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
                value={form.device_user_id} onChange={set('device_user_id')} />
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
                <label className="label" htmlFor="emp-pay-rate">Rate (₹ per {form.pay_basis === 'daily' ? 'day' : 'hour'})</label>
                {isMasked(form.pay_rate) ? (
                  <p id="emp-pay-rate" className="input bg-slate-50 text-slate-500">
                    <span aria-hidden="true">{form.pay_rate}</span> <span className="text-xs">Hidden: your HR access doesn't include pay</span>
                  </p>
                ) : (
                  <input id="emp-pay-rate" type="number" min="0" step="0.01" required value={form.pay_rate}
                    onChange={set('pay_rate')} className="input" />
                )}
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
            <label className="label">Status</label>
            <select value={String(form.is_active)} onChange={(e) => setForm({ ...form, is_active: e.target.value === 'true' })} className="input">
              <option value="true">Active: can sign in</option>
              <option value="false">Inactive: sign-in blocked</option>
            </select>
          </div>
        )}
      </Section>

      {customFields.length > 0 && (
        <Section title="More details" hint="Fields your HR team added (Organisation > Custom fields)." >
          <div data-testid="more-details">
            <CustomFieldInputs fields={customFields} values={form.custom || {}} errors={errors}
              onChange={(custom) => setForm({ ...form, custom })} />
          </div>
        </Section>
      )}
    </div>
  )
}

function ModalShell({ title, subtitle, onClose, children, footer }) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-xl max-h-[92vh] flex flex-col">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div>
            <h2 className="text-base font-semibold text-slate-900">{title}</h2>
            {subtitle && <p className="text-sm text-slate-500 mt-0.5">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>
        <div className="overflow-y-auto scroll-thin px-6 py-5">{children}</div>
        {footer && <div className="px-6 py-4 border-t border-slate-100 bg-slate-50/60 rounded-b-2xl">{footer}</div>}
      </div>
    </div>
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
        <div>
          <p className="font-medium text-slate-900">{user.name} was added</p>
          <p className="text-sm text-slate-500 mt-0.5">
            Role: <RoleBadge role={user.role} />{user.department ? ` · ${user.department}` : ''}
          </p>
        </div>
      </div>
      {inv.emailed ? (
        <p className="text-sm text-slate-700">We emailed <b>{user.email}</b> a link to set their password. It works for 2 days; after that they can ask for a new one.</p>
      ) : (
        <>
          <p className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email is not set up, so nothing was sent. Share this link with {user.name} privately. It works once, for 2 days.</p>
          {inv.url && <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-700 break-all select-all" data-testid="invite-url">{inv.url}</div>}
        </>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={onAnother} className="btn-secondary">Create another</button>
        {!inv.emailed && inv.url && <button type="button" onClick={copy} className="btn-secondary"><Copy size={15} /> Copy link</button>}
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
        <div>
          <p className="font-medium text-slate-900">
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
        <button type="button" onClick={onAnother} className="btn-secondary">Create another</button>
        <button type="button" onClick={copy} className="btn-secondary"><Copy size={15} /> Copy details</button>
        <button type="button" onClick={onDone} className="btn-primary">Done</button>
      </div>
    </div>
  )
}

function AddEmployeeModal({ onClose, departments = [] }) {
  const [form, setForm] = useState(() => ({ ...EMPTY_FORM, join_date: localToday(), password: generatePassword() }))
  const [created, setCreated] = useState(null)
  const [errors, setErrors] = useState({})
  const qc = useQueryClient()
  const { data: customFields = [] } = useCustomFields()

  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/employees', data).then((r) => r.data),
    onSuccess: (user) => {
      qc.invalidateQueries({ queryKey: ['employees'] })
      qc.invalidateQueries({ queryKey: ['departments'] })
      setErrors({})
      setCreated({ user, password: form.password })
      if (user.warnings?.length) toast(user.warnings[0], { duration: 8000 })
    },
    onError: (e) => { setErrors(fieldErrors(e)); toast.error(parseApiError(e, 'Could not create the user')) },
  })

  const handleSubmit = (e) => {
    e.preventDefault()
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
      <ModalShell title="User created" onClose={onClose}>
        {created.user.invite ? (
          <InvitedUserCard user={created.user} onDone={onClose}
            onAnother={() => { setCreated(null); setForm({ ...EMPTY_FORM, join_date: localToday(), password: generatePassword() }) }} />
        ) : <CreatedUserCard
          user={created.user}
          password={created.password}
          onDone={onClose}
          onAnother={() => { setCreated(null); setForm({ ...EMPTY_FORM, join_date: localToday(), password: generatePassword() }) }}
        />}
      </ModalShell>
    )
  }

  return (
    <ModalShell
      title="Create user"
      subtitle="Give someone access to HR Manager."
      onClose={onClose}
      footer={
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" form="create-user-form" disabled={mutation.isPending} className="btn-primary">
            {mutation.isPending ? <Loader2 size={15} className="animate-spin" /> : <UserPlus size={15} />}
            {mutation.isPending ? 'Creating…' : 'Create user'}
          </button>
        </div>
      }
    >
      <form id="create-user-form" onSubmit={handleSubmit}>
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
    onError: (e) => setError(fieldErrors(e).email || parseApiError(e, 'Could not change the email')),
  })
  return (
    <div className="mt-6 pt-5 border-t border-slate-100 space-y-3" data-testid="change-email">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-900">Sign-in email</p>
          <p className="text-xs text-slate-500">{out?.email || employee.email}. Changing it signs them out everywhere and tells the old address.</p>
        </div>
        {!open && <button type="button" className="btn-secondary" onClick={() => { setOpen(true); setEmail(''); setError('') }}><Mail size={15} /> Change email</button>}
      </div>
      {open && (
        <form className="flex flex-col sm:flex-row gap-2" onSubmit={(e) => { e.preventDefault(); mutation.mutate() }}>
          <input type="email" required className="input flex-1" placeholder="new.name@company.com" value={email} autoFocus
            onChange={(e) => setEmail(e.target.value)} aria-label="New email" aria-invalid={error ? true : undefined} />
          <button type="submit" className="btn-primary" disabled={mutation.isPending || !email.trim()}>
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />} Save</button>
          <button type="button" className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button>
        </form>
      )}
      {error && <p className="text-xs text-red-600" role="alert">{error}</p>}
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
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-900">Waiting to set a password</p>
          <p className="text-xs text-slate-500">They were sent a link to set their password and haven't used it yet. A new link ends the old one.</p>
        </div>
        <button type="button" className="btn-secondary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
          {mutation.isPending ? <Loader2 size={15} className="animate-spin" /> : <Mail size={15} />} Send a new link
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

  const mutation = useMutation({
    mutationFn: (new_password) => api.put(`/api/employees/${employee.id}/password`, { new_password }),
    onSuccess: (_, new_password) => { setDone(new_password); toast.success('Password reset') },
    onError: (e) => toast.error(parseApiError(e, 'Could not reset the password')),
  })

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
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-slate-900">Password</p>
          <p className="text-xs text-slate-500">Set a new password if they never had one or forgot it.</p>
        </div>
        {!open && !done && (
          <button type="button" className="btn-secondary" onClick={() => { setOpen(true); setPassword(generatePassword()); setShow(true) }}>
            <KeyRound size={15} /> Reset password
          </button>
        )}
      </div>

      {open && !done && (
        <div className="flex gap-2">
          <div className="relative flex-1">
            <input type={show ? 'text' : 'password'} minLength={10} value={password}
              onChange={(e) => setPassword(e.target.value)} className="input pr-10 font-mono" aria-label="New password" />
            <button type="button" onClick={() => setShow((v) => !v)}
              className="absolute inset-y-0 right-0 px-3 text-slate-400 hover:text-slate-600"
              aria-label={show ? 'Hide password' : 'Show password'}>
              {show ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
          <button type="button" className="btn-secondary px-3" title="Generate a strong password"
            onClick={() => { setPassword(generatePassword()); setShow(true) }}>
            <Wand2 size={15} />
          </button>
          <button type="button" className="btn-primary" disabled={mutation.isPending || password.length < 10}
            onClick={() => mutation.mutate(password)}>
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            Set password
          </button>
        </div>
      )}

      {done && (
        <>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-6 text-slate-700 whitespace-pre-wrap break-all select-all">
            {details}
          </div>
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-amber-700">Shown only once. Their other sessions were signed out.</p>
            <button type="button" onClick={copy} className="btn-secondary"><Copy size={15} /> Copy details</button>
          </div>
        </>
      )}
    </div>
  )
}

function EditEmployeeModal({ employee, onClose, departments = [], isSelf = false }) {
  const qc = useQueryClient()
  const { user } = useAuth()
  const [form, setForm] = useState({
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
  })
  const [errors, setErrors] = useState({})
  const { data: customFields = [] } = useCustomFields()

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
      const fe = fieldErrors(e)
      setErrors(fe)
      toast.error(parseApiError(e, 'Could not save changes'))
      if (fe.date_of_birth) setTimeout(() => document.getElementById('emp-dob')?.focus(), 0)
    },
  })

  const handleSubmit = (e) => {
    e.preventDefault()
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
    if (user?.role === 'admin' && (form.date_of_birth || '') !== (employee.date_of_birth ? String(employee.date_of_birth).slice(0, 10) : '')) {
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
      title="Edit user"
      subtitle={realEmail(employee) || (employee.employee_code ? `No email (signs in with code ${employee.employee_code})` : 'No email')}
      onClose={onClose}
      footer={
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
          <button type="submit" form="edit-user-form" disabled={mutation.isPending} className="btn-primary">
            {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
            {mutation.isPending ? 'Saving…' : 'Save changes'}
          </button>
        </div>
      }
    >
      <form id="edit-user-form" onSubmit={handleSubmit}>
        <EmployeeFormFields form={form} setForm={setForm} departments={departments}
          managerExclude={employee.id} isEdit isSelf={isSelf} errors={errors} />
      </form>
      {!isSelf && !employee.is_active && employee.employment_status === 'exited' && (
        <div className="mt-6 pt-5 border-t border-slate-100 space-y-2" data-testid="emp-rehire">
          <p className="text-sm font-semibold text-slate-900">Left the company</p>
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
    onError: (e) => toast.error(parseApiError(e, 'Error deleting employee')),
  })

  return (
    <div className="modal-backdrop">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6">
        <div className="flex items-start gap-3 mb-4">
          <div className="bg-red-100 text-red-600 p-2 rounded-full shrink-0">
            <AlertTriangle size={20} />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Delete employee</h2>
            <p className="text-sm text-slate-500 mt-1">
              Are you sure you want to delete <span className="font-medium text-slate-700">{employee.name}</span> ({signInId(employee)})?
              This action cannot be undone.
            </p>
          </div>
        </div>
        <div className="flex justify-end gap-2 mt-6">
          <button onClick={onClose} disabled={mutation.isPending}
            className="px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100 rounded-lg">
            Cancel
          </button>
          <button onClick={() => mutation.mutate()} disabled={mutation.isPending}
            className="px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 disabled:opacity-60 rounded-lg flex items-center gap-2">
            {mutation.isPending && <Loader2 size={16} className="animate-spin" />}
            {mutation.isPending ? 'Deleting...' : 'Delete'}
          </button>
        </div>
      </div>
    </div>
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
      <div className="flex items-center gap-2 px-5 py-3 bg-amber-50/70 border-b border-amber-100">
        <Inbox size={16} className="text-amber-600" />
        <p className="text-sm font-semibold text-slate-900">Access requests</p>
        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">{data.length}</span>
        <p className="ml-auto hidden sm:block text-xs text-slate-500">Approving gives full HR Head access.</p>
      </div>
      <ul className="divide-y divide-slate-100">
        {data.map((r) => (
          <li key={r.id} className="flex flex-col sm:flex-row sm:items-center gap-3 px-5 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-slate-900">{r.name}</p>
              <p className="text-xs text-slate-500 truncate">
                {r.email}
                {r.designation ? ` · ${r.designation}` : ''}
                {r.department ? `, ${r.department}` : ''}
                {r.phone ? ` · ${r.phone}` : ''}
              </p>
              {r.requested_at && (
                <p className="text-[11px] text-slate-400">Requested {new Date(r.requested_at + 'Z').toLocaleString()}</p>
              )}
            </div>
            <div className="flex gap-2 shrink-0">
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

  const { data: listed, isLoading } = useQuery({
    queryKey: ['employees', 'page', { showInactive, page, q, deptId, siteId }],
    queryFn: () => api.get('/api/employees', { params: {
      page, size, include_inactive: showInactive || undefined, q: q || undefined,
      department_id: deptId || undefined, location_id: siteId || undefined } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  })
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

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Employees</h1>
          <p className="page-subtitle">
            {hrOnly
              ? 'Everyone the HR team manages. Only HR Heads sign in to this portal.'
              : 'Everyone with access to HR Manager, and what they can do.'}
          </p>
        </div>
        {user?.role === 'admin' && (
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => navigate('/employees/import')} className="btn-secondary">
              <Upload size={16} /> Bulk import
            </button>
            <button onClick={() => setShowAddModal(true)} className="btn-primary">
              <UserPlus size={16} /> Create user
            </button>
          </div>
        )}
      </div>

      {user?.role === 'admin' && <AccessRequests />}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {ROLE_ORDER.map((key) => (
          <div key={key} className="card px-4 py-3 flex items-center justify-between">
            <div>
              <p className="text-xs text-slate-500">{ROLES[key].label}s</p>
              <p className="text-xl font-semibold text-slate-900">
                {listed?.role_counts?.[key] ?? 0}
              </p>
            </div>
            <RoleBadge role={key} />
          </div>
        ))}
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="relative flex-1">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input type="text" placeholder="Search by name, email, code or department..."
            value={search} onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2.5 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-brand-500" />
        </div>
        {departments.length > 0 && (
          <select aria-label="Department" value={deptId} onChange={(e) => setDeptId(e.target.value)} className="input sm:w-auto" data-testid="emp-dept">
            <option value="">All departments</option>
            {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        )}
        {sites.length > 1 && (
          <select aria-label="Site" value={siteId} onChange={(e) => setSiteId(e.target.value)} className="input sm:w-auto" data-testid="emp-site">
            <option value="">All sites</option>
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        )}
        {user?.role === 'admin' && (
          <label className="flex items-center gap-2 text-sm text-slate-600 whitespace-nowrap cursor-pointer select-none px-1">
            <input type="checkbox" checked={showInactive}
              onChange={(e) => setShowInactive(e.target.checked)}
              className="rounded border-slate-300 text-brand-600 focus:ring-brand-500" />
            Show inactive
          </label>
        )}
      </div>

      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[720px]">
          <thead className="table-head">
            <tr>
              {['Name', 'Department', 'Type', 'Salary', 'Role', 'Profile', 'Status', ''].map((h) => (
                <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-50">
            {filtered.map((emp) => (
              <tr key={emp.id} className="hover:bg-slate-50 transition-colors">
                <td className="px-4 py-3">
                  <div className="font-medium text-slate-900">
                    {emp.name}
                    {emp.employee_code && <span className="ms-1.5 text-xs font-normal text-slate-400 font-mono" data-testid={`emp-code-${emp.id}`} dir="ltr">#{emp.employee_code}</span>}
                  </div>
                  {realEmail(emp)
                    ? <div className="text-xs text-slate-400">{emp.email}</div>
                    : <div className="text-xs text-slate-400" data-testid={`emp-no-email-${emp.id}`}>No email</div>}
                  {emp.phone && <div className="text-xs text-slate-400">{emp.phone}</div>}
                  {listFields.some((f) => customValueText(f, emp.custom?.[f.key]) !== null) && (
                    <div className="text-xs text-slate-400" data-testid={`emp-custom-${emp.id}`}>
                      {listFields.map((f) => [f, customValueText(f, emp.custom?.[f.key])]).filter(([, v]) => v !== null)
                        .map(([f, v]) => `${f.label}: ${v}`).join(' · ')}
                    </div>
                  )}
                </td>
                <td className="px-4 py-3 text-slate-500">
                  <div>{emp.department || '—'}</div>
                  <div className="text-xs text-slate-400">{emp.designation || ''}</div>
                </td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium capitalize ${EMP_TYPE_COLORS[emp.employment_type] || 'bg-slate-100 text-slate-700'}`}>
                    {emp.employment_type?.replaceAll('_', ' ') || 'Full Time'}
                  </span>
                </td>
                <td className="px-4 py-3 text-slate-700">
                  {isMasked(emp.monthly_salary)
                    ? <span title="Hidden: your HR access doesn't include pay" data-testid={`emp-salary-masked-${emp.id}`}>{emp.monthly_salary}<span className="sr-only"> (hidden)</span></span>
                    : (payText(emp) ?? money(0, emp.currency))}
                </td>
                <td className="px-4 py-3">
                  <RoleBadge role={emp.role} />
                </td>
                <td className="px-4 py-3">
                  {emp.profile_complete
                    ? <CheckCircle2 size={16} className="text-green-500" />
                    : <Circle size={16} className="text-slate-300" />}
                </td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${emp.is_active ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                    {emp.is_active ? 'Active' : 'Inactive'}
                  </span>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-2">
                    {user?.role === 'admin' && (
                      <button onClick={() => setEditEmployee(emp)} className="text-slate-400 hover:text-brand-600"
                        aria-label={`Edit ${emp.name}`} title="Edit">
                        <Pencil size={14} />
                      </button>
                    )}
                    {user?.role === 'admin' && emp.id !== user.id && (
                      <button onClick={() => setDeleteEmployee(emp)} className="text-slate-400 hover:text-red-600" title="Delete employee">
                        <Trash2 size={14} />
                      </button>
                    )}
                    <Link to={`/employees/${emp.id}`} className="text-brand-600 hover:text-brand-800" aria-label={`Open ${emp.name}'s profile`}>
                      <ExternalLink size={15} aria-hidden="true" />
                    </Link>
                  </div>
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr><td colSpan={8} className="text-center text-slate-400 py-10">No employees found</td></tr>
            )}
          </tbody>
        </table>
        {total > size && (
          <div className="flex items-center justify-between gap-2 px-4 py-2 border-t border-slate-100 text-sm text-slate-600" data-testid="emp-pages">
            <span>{(page - 1) * size + 1}–{Math.min(page * size, total)} of {total.toLocaleString()}</span>
            <span className="flex gap-2">
              <button type="button" className="btn-secondary px-3 py-1" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <button type="button" className="btn-secondary px-3 py-1" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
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
