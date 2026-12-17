import { useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import {
  Building2, Factory, UserCog, ShieldCheck, ScrollText, KeyRound, LogOut, Plus, Loader2, Copy, Mail,
  Pencil, Power, RotateCcw, X, CheckCircle2,
} from 'lucide-react'
import sys, { clearSystemSession, systemToken } from '../../services/systemApi'
import { LANGS } from '../../i18n/langs'
import { fieldErrors } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { FieldError } from '../../components/journeyCommon'
import { FormError } from '../../components/expenseCommon'
import EmptyState from '../../components/EmptyState'
import { OfficeSettings } from '../../components/OfficeSettings'

/* Roadmap 20: the system console (/system). The root runs the installation: companies (legal
 * entities), factories (sites), the Admins (HR Heads) of those companies, other roots, and the
 * audit of what roots did. No employee data here. English only: an operator's screen. */

const TABS = [
  ['companies', 'Companies', Building2], ['factories', 'Sites', Factory], ['admins', 'Admins', UserCog],
  ['roots', 'System Roots', ShieldCheck], ['audit', 'Audit', ScrollText], ['account', 'My Account', KeyRound],
]
const HR_TYPES = [['full', 'Full HR'], ['assistant', 'HR assistant'], ['payroll', 'Payroll officer'], ['auditor', 'Auditor']]

function msg(err, fallback = 'Something went wrong') {
  const d = err?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => `${x.loc?.[x.loc.length - 1] || ''}: ${(x.msg || '').replace(/^value error,\s*/i, '')}`).join('; ')
  if (!err?.response) return 'Cannot reach the server'
  return fallback
}

// Server field errors under their fields; the rest as one message
function split(err, shown, fallback) {
  const fields = fieldErrors(err)
  const hidden = Object.keys(fields).some((k) => !shown.includes(k))
  return { fields, text: Object.keys(fields).length && !hidden ? '' : msg(err, fallback) }
}

// One form field: label, input, its error under it
function Field({ id, label, req, err, hint, children }) {
  return (
    <div>
      <label className={`label ${req ? 'label-req' : ''}`} htmlFor={id}>{label}</label>
      {children}
      {hint && <p className="text-xs text-slate-500 mt-1">{hint}</p>}
      <FieldError id={`${id}-error`} text={err} />
    </div>
  )
}

const NAME = { required: true, requiredText: 'Write the name', min: 2, max: 120 }
const EMAIL = { required: true, requiredText: 'Write the email', pattern: 'email' }

const localToday = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const when = (iso) => (iso ? new Date(iso).toLocaleString() : '—')

function Status({ s }) {
  const map = {
    active: ['Active', 'bg-emerald-50 text-emerald-700'], inactive: ['Turned off', 'bg-slate-100 text-slate-600'],
    invited: ['Invited', 'bg-indigo-50 text-indigo-700'], link_expired: ['Link expired', 'bg-amber-50 text-amber-800'],
  }
  const [label, cls] = map[s] || [s, 'bg-slate-100 text-slate-600']
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${cls}`}>{label}</span>
}

function Modal({ title, onClose, children }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="card w-full max-w-lg max-h-[90dvh] overflow-y-auto p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h2 className="min-w-0 text-base font-semibold text-slate-900 [overflow-wrap:anywhere]">{title}</h2>
          <button type="button" onClick={onClose} className="min-w-11 min-h-11 flex items-center justify-center text-slate-400 hover:text-slate-600" aria-label="Close"><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}

/* After an invitation: emailed, or the link to copy when email isn't set up */
function InviteResult({ name, email, invite, onClose }) {
  const copy = async () => {
    try { await navigator.clipboard.writeText(invite.url); toast.success('Link copied') } catch { toast.error('Copy failed: select the link') }
  }
  return (
    <Modal title="Invitation" onClose={onClose}>
      <p className="flex items-center gap-2 text-sm text-emerald-700 [overflow-wrap:anywhere]"><CheckCircle2 size={18} className="shrink-0" /> {name}'s account is ready.</p>
      {invite.emailed ? (
        <p className="text-sm text-slate-700 [overflow-wrap:anywhere]">We emailed <b>{email}</b> a link to set the password. It works for 2 days; after that they can ask for a new one.</p>
      ) : (
        <>
          <p className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email is not set up, so nothing was sent. Share this link privately. It works once, for 2 days.</p>
          {invite.url
            ? <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs break-all select-all" data-testid="sys-invite-url">{invite.url}</div>
            : <p className="text-sm text-red-600">No link could be made: set PUBLIC_APP_URL on the server.</p>}
        </>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        {!invite.emailed && invite.url && <button type="button" className="btn-secondary" onClick={copy}><Copy size={15} /> Copy Link</button>}
        <button type="button" className="btn-primary" onClick={onClose}>Done</button>
      </div>
    </Modal>
  )
}

// ─────────────────────────────────────────────────────────────── companies

function CompanyForm({ initial, countries, onClose }) {
  const qc = useQueryClient()
  const edit = !!initial
  const [f, setF] = useState(initial ? {
    name: initial.name, legal_name: initial.legal_name || '', address: initial.address || '', weekend_days: initial.weekend_days || [],
    registration: Object.entries(initial.registration || {}).map(([k, v]) => `${k}: ${v}`).join('\n'),
    pay_mode: initial.pay_mode || 'attendance', go_live: initial.go_live || '',
  } : { name: '', legal_name: '', country: 'IN', address: '', weekend_days: null, registration: '', pay_mode: '', go_live: localToday() })
  const weekend = f.weekend_days ?? countries.find((c) => c.code === f.country)?.weekend ?? []
  const toggleDay = (d) => set('weekend_days', weekend.includes(d) ? weekend.filter((x) => x !== d) : [...weekend, d].sort())
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: () => {
      const registration = Object.fromEntries(f.registration.split('\n').map((l) => l.split(':'))
        .map(([k, ...v]) => [k.trim(), v.join(':').trim()]).filter(([k]) => k))
      const body = { name: f.name.trim(), legal_name: f.legal_name.trim() || null, address: f.address.trim() || null,
        weekend_days: weekend, registration, pay_mode: f.pay_mode, go_live: f.go_live || null }
      return edit ? sys.put(`/api/system/companies/${initial.id}`, body) : sys.post('/api/system/companies', { ...body, country: f.country })
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); toast.success(edit ? 'Company saved' : 'Company added'); onClose() },
    onError: (e) => {
      const x = split(e, ['name', 'legal_name', 'country', 'address', 'weekend_days', 'registration'], 'Could not save the company')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not save the company')); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: NAME, legal_name: { max: 200 }, address: { max: 500 } })
    if (!f.pay_mode) errs.pay_mode = 'Choose how salary is paid'
    if (weekend.length > 3) errs.weekend_days = 'Up to 3 weekend days'

    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <Modal title={edit ? 'Edit Company' : 'Add Company'} onClose={close}>
      <form className="space-y-3" onSubmit={submit} noValidate>
        <Field id="co-name" label="Name" req err={errors.name}>
          <input id="co-name" className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. ABC India" data-testid="sys-co-name" {...invalidProps('co-name', errors.name)} />
        </Field>
        <Field id="co-legal" label="Legal name" err={errors.legal_name}>
          <input id="co-legal" className="input" maxLength={200} value={f.legal_name} onChange={(e) => set('legal_name', e.target.value)} placeholder="e.g. ABC Industries Pvt Ltd" {...invalidProps('co-legal', errors.legal_name)} />
        </Field>
        {!edit && (
          <Field id="co-country" label="Country" req err={errors.country} hint="Sets the currency, timezone, weekend and payroll rules. HR can adjust the rules later.">
            <select id="co-country" className="input" value={f.country} onChange={(e) => set('country', e.target.value)} data-testid="sys-co-country" {...invalidProps('co-country', errors.country)}>
              {countries.map((c) => <option key={c.code} value={c.code}>{c.name} ({c.currency})</option>)}
            </select>
          </Field>
        )}
        <Field id="co-address" label="Address" err={errors.address}>
          <textarea id="co-address" className="input" rows={2} maxLength={500} value={f.address} onChange={(e) => set('address', e.target.value)} {...invalidProps('co-address', errors.address)} />
        </Field>
        <div>
          <span className="label">Weekend</span>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Weekend days">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d, i) => (
              <button type="button" key={d} aria-pressed={weekend.includes(i)} onClick={() => toggleDay(i)} data-testid={`sys-co-wk-${i}`}
                className={`px-2.5 py-1 rounded-md text-xs border ${weekend.includes(i) ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 text-slate-600'}`}>{d}</button>
            ))}
          </div>
          <FieldError id="co-weekend-error" text={errors.weekend_days} />
        </div>
        <Field id="co-reg" label="Registration Numbers" err={errors.registration} hint='One per line, e.g. "PAN: ABCDE1234F", "TAN: BLRA12345B"'>
          <textarea id="co-reg" className="input font-mono text-xs" rows={2} value={f.registration} onChange={(e) => set('registration', e.target.value)} {...invalidProps('co-reg', errors.registration)} />
        </Field>
        <OfficeSettings form={f} set={set} idPrefix="sys-co" />
        <FieldError id="co-pay-error" text={errors.pay_mode} />
        <FormError text={formErr} testid="sys-co-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="sys-co-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Companies() {
  const qc = useQueryClient()
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['sys', 'companies'], queryFn: () => sys.get('/api/system/companies').then((r) => r.data) })
  const { data: countries = [] } = useQuery({ queryKey: ['sys', 'countries'], queryFn: () => sys.get('/api/system/countries').then((r) => r.data) })
  const [form, setForm] = useState(null)       // 'new' | company
  const toggle = useMutation({
    mutationFn: (c) => sys.put(`/api/system/companies/${c.id}`, { is_active: !c.is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sys'] }),
    onError: (e) => toast.error(msg(e, 'Could not change the company')),
  })
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">Each company is a legal entity: its own country, currency and payroll rules.</p>
        <button type="button" className="btn-primary" onClick={() => setForm('new')} data-testid="sys-add-company"><Plus size={15} /> Add Company</button>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[640px]">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr>
            <th className="px-3 py-2">Company</th><th className="px-3 py-2">Country</th><th className="px-3 py-2">Currency</th>
            <th className="px-3 py-2">Sites</th><th className="px-3 py-2">Admins</th><th className="px-3 py-2">Status</th><th className="px-3 py-2" />
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {isLoading && <tr><td colSpan={7} className="px-3 py-4 text-slate-500">Loading…</td></tr>}
            {rows.map((c) => (
              <tr key={c.id}>
                <td className="px-3 py-2 max-w-[16rem]"><p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{c.name}{c.is_default && <span className="ms-2 text-xs text-slate-400">default</span>}</p>
                  {c.legal_name && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{c.legal_name}</p>}</td>
                <td className="px-3 py-2">{c.country_name}</td><td className="px-3 py-2">{c.currency}</td>
                <td className="px-3 py-2">{c.factories}</td><td className="px-3 py-2">{c.admins}</td>
                <td className="px-3 py-2"><Status s={c.is_active ? 'active' : 'inactive'} /></td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title="Edit" aria-label={`Edit ${c.name}`} onClick={() => setForm(c)}><Pencil size={15} /></button>
                  {!c.is_default && <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title={c.is_active ? 'Turn off' : 'Turn on'}
                    aria-label={`${c.is_active ? 'Turn off' : 'Turn on'} ${c.name}`} onClick={() => toggle.mutate(c)}><Power size={15} /></button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {form && <CompanyForm initial={form === 'new' ? null : form} countries={countries} onClose={() => setForm(null)} />}
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── factories

function FactoryForm({ initial, companies, onClose }) {
  const qc = useQueryClient()
  const edit = !!initial
  const [f, setF] = useState(initial ? { name: initial.name, timezone: initial.timezone, state: initial.state || '',
    is_factory: !!initial.is_factory, punch_method: initial.punch_method || 'face' }
    : { company_id: companies.find((c) => c.is_active)?.id || '', name: '', timezone: '', state: '', is_factory: null, punch_method: '' })
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      ...(edit ? {} : { company_id: { required: true, requiredText: 'Choose an active company' } }),
      name: { required: true, requiredText: 'Write the name', max: 100 }, state: { max: 40 },
    })
    if (f.is_factory === null) errs.is_factory = 'Choose an office or a factory'   // 45 C
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name.trim(), state: f.state.trim() || null, ...(f.timezone.trim() ? { timezone: f.timezone.trim() } : {}),
        is_factory: !!f.is_factory, punch_method: f.punch_method || (f.is_factory ? 'face' : 'button') }
      return edit ? sys.put(`/api/system/factories/${initial.id}`, body)
        : sys.post('/api/system/factories', { ...body, company_id: Number(f.company_id) })
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); toast.success(edit ? 'Site saved' : 'Site added'); onClose() },
    onError: (e) => {
      const x = split(e, ['company_id', 'name', 'timezone', 'state', 'is_factory', 'punch_method'], 'Could not save the site')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not save the site')); focusFirstError()
    },
  })
  return (
    <Modal title={edit ? 'Edit Site' : 'Add Site'} onClose={close}>
      <form className="space-y-3" onSubmit={submit} noValidate>
        {!edit && (
          <Field id="fa-co" label="Company" req err={errors.company_id}>
            <select id="fa-co" className="input" value={f.company_id} onChange={(e) => set('company_id', e.target.value)} data-testid="sys-fa-company" {...invalidProps('fa-co', errors.company_id)}>
              {companies.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </Field>
        )}
        <Field id="fa-name" label="Name" req err={errors.name}>
          <input id="fa-name" className="input" maxLength={100} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. Bengaluru Office or Pune Plant" data-testid="sys-fa-name" {...invalidProps('fa-name', errors.name)} />
        </Field>
        <Field id="fa-tz" label="Timezone" err={errors.timezone}>
          <input id="fa-tz" className="input" dir="ltr" value={f.timezone} onChange={(e) => set('timezone', e.target.value)} placeholder="Empty: the company's (e.g. Asia/Kolkata)" {...invalidProps('fa-tz', errors.timezone)} />
        </Field>
        <Field id="fa-state" label="State / province" err={errors.state}>
          <input id="fa-state" className="input" maxLength={40} value={f.state} onChange={(e) => set('state', e.target.value)} placeholder="India: sets minimum wage, PT and LWF" {...invalidProps('fa-state', errors.state)} />
        </Field>
        <fieldset id="fa-kind" tabIndex={-1} className="space-y-1" {...invalidProps('fa-kind', errors.is_factory)}>
          <legend className="label label-req">Kind of Site</legend>
          {[[false, 'Office', 'Staff punch with a button on the Punch page'], [true, 'Factory', 'Face photo, cameras or machines; Factories Act rules']].map(([fac, label, hint]) => (
            <label key={label} className="flex items-start gap-2 text-sm">
              <input type="radio" name="fa-kind" className="mt-1" checked={f.is_factory === fac} data-testid={`sys-fa-kind-${fac ? 'factory' : 'office'}`}
                onChange={() => { set('is_factory', fac); setF((x) => ({ ...x, is_factory: fac, punch_method: fac ? 'face' : 'button' })) }} />
              <span><b className="font-medium">{label}</b><span className="block text-xs text-slate-500">{hint}</span></span>
            </label>
          ))}
          {errors.is_factory && <p id="fa-kind-error" className="field-error" role="alert">{errors.is_factory}</p>}
        </fieldset>
        {f.is_factory !== null && (
          <Field id="fa-method" label="Punch Page" err={errors.punch_method}>
            <select id="fa-method" className="input" value={f.punch_method} onChange={(e) => set('punch_method', e.target.value)} data-testid="sys-fa-method">
              <option value="face">Face Photo</option><option value="button">Button</option><option value="both">Button or Face</option>
            </select>
          </Field>
        )}
        <p className="text-xs text-slate-500">The company's HR sets the map area (geofence), office network, cameras and kiosks.</p>
        <FormError text={formErr} testid="sys-fa-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="sys-fa-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Factories() {
  const qc = useQueryClient()
  const [company, setCompany] = useState('')
  const { data: companies = [] } = useQuery({ queryKey: ['sys', 'companies'], queryFn: () => sys.get('/api/system/companies').then((r) => r.data) })
  const { data: rows = [], isLoading } = useQuery({
    queryKey: ['sys', 'factories', company],
    queryFn: () => sys.get('/api/system/factories', { params: company ? { company_id: company } : {} }).then((r) => r.data),
  })
  const [form, setForm] = useState(null)
  const toggle = useMutation({
    mutationFn: (x) => sys.put(`/api/system/factories/${x.id}`, { is_active: !x.is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sys'] }),
    onError: (e) => toast.error(msg(e, 'Could not change the site')),
  })
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-slate-600">Company
          <select className="input py-1.5 w-56 max-w-full" value={company} onChange={(e) => setCompany(e.target.value)}>
            <option value="">All</option>
            {companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
        <button type="button" className="btn-primary" onClick={() => setForm('new')} disabled={!companies.some((c) => c.is_active)} data-testid="sys-add-factory"><Plus size={15} /> Add Site</button>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[560px]">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr>
            <th className="px-3 py-2">Site</th><th className="px-3 py-2">Company</th><th className="px-3 py-2">Timezone</th><th className="px-3 py-2">Status</th><th className="px-3 py-2" />
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {isLoading && <tr><td colSpan={5} className="px-3 py-4 text-slate-500">Loading…</td></tr>}
            {!isLoading && !rows.length && <tr><td colSpan={5}><EmptyState icon={Factory} title="No Sites Yet" text="Add an office, factory or other site to a company." compact testid="sys-factories-empty" /></td></tr>}
            {rows.map((x) => (
              <tr key={x.id}>
                <td className="px-3 py-2 font-medium text-slate-900 max-w-[16rem] [overflow-wrap:anywhere]">{x.name}{x.state && <span className="ms-2 text-xs text-slate-400">{x.state}</span>}</td>
                <td className="px-3 py-2">{x.company || '—'}</td><td className="px-3 py-2 font-mono text-xs">{x.timezone}</td>
                <td className="px-3 py-2"><Status s={x.is_active ? 'active' : 'inactive'} /></td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  <button type="button" className="p-2 text-slate-500 hover:text-slate-800" aria-label={`Edit ${x.name}`} title="Edit" onClick={() => setForm(x)}><Pencil size={15} /></button>
                  {!x.is_default && <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title={x.is_active ? 'Turn off' : 'Turn on'}
                    aria-label={`${x.is_active ? 'Turn off' : 'Turn on'} ${x.name}`} onClick={() => toggle.mutate(x)}><Power size={15} /></button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {form && <FactoryForm initial={form === 'new' ? null : form} companies={companies} onClose={() => setForm(null)} />}
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── admins

function AdminForm({ initial, companies, onClose, onInvited }) {
  const qc = useQueryClient()
  const edit = !!initial
  const [f, setF] = useState(initial
    ? { hr_role: initial.hr_role, group: initial.group, company_ids: initial.company_ids, name: initial.name }
    : { name: '', email: '', hr_role: 'full', group: false, company_ids: [], language: 'en', join_date: localToday() })
  const toggleCo = (id) => setF({ ...f, company_ids: f.company_ids.includes(id) ? f.company_ids.filter((x) => x !== id) : [...f.company_ids, id] })
  const [newEmail, setNewEmail] = useState('')
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const pickCo = (id) => { toggleCo(id); setDirty(true); setErrors((x) => ({ ...x, company_ids: '' })) }
  const changeEmail = () => {
    const m = checkForm({ e: newEmail }, { e: EMAIL }).e
    if (m) { setErrors((x) => ({ ...x, new_email: m })); focusFirstError(); return }
    emailChange.mutate()
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: NAME, ...(edit ? {} : { email: EMAIL }) })
    if (!f.group && !f.company_ids.length) errs.company_ids = 'Choose at least one company, or Group Admin.'
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty || !!newEmail.trim())) onClose() }
  const emailChange = useMutation({
    mutationFn: () => sys.post(`/api/system/admins/${initial.id}/email`, { email: newEmail.trim().toLowerCase() }).then((r) => r.data),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      toast.success(`Email changed to ${a.email}`)
      if (a.invite) onInvited(a)
      onClose()
    },
    onError: (e) => {
      const m = fieldErrors(e).email
      if (m) { setErrors((x) => ({ ...x, new_email: m })); focusFirstError() }
      toast.error(msg(e, 'Could not change the email'))
    },
  })
  const save = useMutation({
    mutationFn: () => (edit
      ? sys.put(`/api/system/admins/${initial.id}`, { name: f.name.trim(), hr_role: f.hr_role, group: f.group, company_ids: f.group ? [] : f.company_ids })
      : sys.post('/api/system/admins', { ...f, name: f.name.trim(), email: f.email.trim().toLowerCase(), company_ids: f.group ? [] : f.company_ids, join_date: f.join_date || null })
    ).then((r) => r.data),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      if (!edit) onInvited(a); else toast.success('Admin saved')
      onClose()
    },
    onError: (e) => {
      const x = split(e, ['name', 'email', 'hr_role', 'company_ids', 'group', 'language', 'join_date'], 'Could not save the Admin')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not save the Admin')); focusFirstError()
    },
  })
  return (
    <Modal title={edit ? `Edit ${initial.name}` : 'Add Admin'} onClose={close}>
      <form className="space-y-3" onSubmit={submit} noValidate>
        <Field id="ad-name" label="Full name" req err={errors.name}>
          <input id="ad-name" className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. Sahil Gupta" data-testid="sys-ad-name" {...invalidProps('ad-name', errors.name)} />
        </Field>
        {edit && (
          <div><label className="label" htmlFor="ad-new-email">Sign-in email</label>
            <p className="text-xs text-slate-500 mb-1 [overflow-wrap:anywhere]" dir="ltr">{initial.email}</p>
            <div className="flex flex-wrap gap-2">
              <input id="ad-new-email" type="email" className="input flex-1 min-w-[12rem]" value={newEmail} onChange={(e) => { setNewEmail(e.target.value); setErrors((x) => ({ ...x, new_email: '' })) }}
                placeholder="A new email (a typo, a new address)" dir="ltr" {...invalidProps('ad-new-email', errors.new_email)} />
              <button type="button" className="btn-secondary" disabled={!newEmail.trim() || emailChange.isPending} onClick={changeEmail}>
                {emailChange.isPending && <Loader2 size={15} className="animate-spin" />} {emailChange.isPending ? 'Changing…' : 'Change'}</button>
            </div>
            <FieldError id="ad-new-email-error" text={errors.new_email} />
            <p className="text-xs text-slate-500 mt-1">They are signed out everywhere and the old address is told. A waiting invitation goes to the new one.</p></div>
        )}
        {!edit && (
          <Field id="ad-email" label="Email (their login)" req err={errors.email}>
            <input id="ad-email" type="email" className="input" value={f.email} onChange={(e) => set('email', e.target.value)} placeholder="name@company.com" dir="ltr" data-testid="sys-ad-email" {...invalidProps('ad-email', errors.email)} />
          </Field>
        )}
        <Field id="ad-type" label="HR access" err={errors.hr_role}>
          <select id="ad-type" className="input" value={f.hr_role} onChange={(e) => set('hr_role', e.target.value)}>
            {HR_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <fieldset className="space-y-2" aria-describedby={errors.company_ids ? 'ad-cos-error' : undefined}>
          <legend className="label label-req">Which companies</legend>
          <label className="flex min-h-11 items-start gap-2.5 text-sm">
            <input type="checkbox" className="mt-0.5 h-5 w-5" checked={f.group} onChange={(e) => { set('group', e.target.checked); setErrors((x) => ({ ...x, company_ids: '' })) }} data-testid="sys-ad-group"
              aria-invalid={errors.company_ids ? true : undefined} />
            <span>Group Admin: every company<span className="block text-xs text-slate-500">Sees all companies and can add other HR accounts.</span></span>
          </label>
          {!f.group && companies.filter((c) => c.is_active).map((c) => (
            <label key={c.id} className="flex min-h-9 items-center gap-2.5 text-sm ps-1">
              <input type="checkbox" className="h-4 w-4 shrink-0" checked={f.company_ids.includes(c.id)} onChange={() => pickCo(c.id)} data-testid={`sys-ad-co-${c.id}`} />
              <span className="min-w-0 [overflow-wrap:anywhere]">{c.name} <span className="text-xs text-slate-400">{c.country}</span></span>
            </label>
          ))}
          {!f.group && <p className="text-xs text-slate-500">They see only these companies' people, sites and payroll.</p>}
          <FieldError id="ad-cos-error" text={errors.company_ids} />
        </fieldset>
        {!edit && (
          <Field id="ad-joined" label="Joining day" err={errors.join_date} hint="Days before it are not counted as absent; payroll pays from it. For someone already working here, set their real joining day.">
            <input id="ad-joined" type="date" className="input" value={f.join_date} onChange={(e) => set('join_date', e.target.value)} {...invalidProps('ad-joined', errors.join_date)} />
          </Field>
        )}
        {!edit && (
          <Field id="ad-lang" label="Email language" err={errors.language}>
            <select id="ad-lang" className="input" value={f.language} onChange={(e) => set('language', e.target.value)}>
              {LANGS.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
            </select>
          </Field>
        )}
        {!edit && <p className="text-xs text-slate-500">They get an email: "The Administrator created an account for you… Click here to set your password". The link works for 2 days.</p>}
        <FormError text={formErr} testid="sys-ad-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="sys-ad-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : edit ? 'Save' : 'Create and Send Invitation'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Admins() {
  const qc = useQueryClient()
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['sys', 'admins'], queryFn: () => sys.get('/api/system/admins').then((r) => r.data) })
  const { data: companies = [] } = useQuery({ queryKey: ['sys', 'companies'], queryFn: () => sys.get('/api/system/companies').then((r) => r.data) })
  const [form, setForm] = useState(null)
  const [invited, setInvited] = useState(null)
  const act = useMutation({
    mutationFn: ({ a, what }) => sys.post(`/api/system/admins/${a.id}/${what}`).then((r) => ({ data: r.data, what })),
    onSuccess: ({ data, what }) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      if (what === 'resend') setInvited(data)
      else toast.success({ deactivate: 'Turned off: their sessions ended', reactivate: 'Turned on', 'reset-2step': 'Two-step sign-in reset' }[what])
    },
    onError: (e) => toast.error(msg(e, 'Could not change the Admin')),
  })
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">Admins are the HR Heads of the companies. Each sets their own password from the email.</p>
        <button type="button" className="btn-primary" onClick={() => setForm('new')} data-testid="sys-add-admin"><Plus size={15} /> Add Admin</button>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[760px]" data-testid="sys-admins">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr>
            <th className="px-3 py-2">Admin</th><th className="px-3 py-2">Companies</th><th className="px-3 py-2">HR Access</th>
            <th className="px-3 py-2">Status</th><th className="px-3 py-2">Last Sign-in</th><th className="px-3 py-2" />
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {isLoading && <tr><td colSpan={6} className="px-3 py-4 text-slate-500">Loading…</td></tr>}
            {!isLoading && !rows.length && <tr><td colSpan={6}><EmptyState icon={UserCog} title="No Admins Yet" text={companies.length ? "Add the first Admin with Add Admin." : "Add a company first, then its Admin."} compact testid="sys-admins-empty" /></td></tr>}
            {rows.map((a) => (
              <tr key={a.id}>
                <td className="px-3 py-2 max-w-[16rem]"><p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{a.name}</p><p className="text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{a.email}</p></td>
                <td className="px-3 py-2 max-w-[14rem] [overflow-wrap:anywhere]">{a.group ? <span className="font-medium">All (Group)</span> : a.companies.join(', ')}</td>
                <td className="px-3 py-2">{a.hr_role_label}</td>
                <td className="px-3 py-2"><Status s={a.is_active ? a.status : 'inactive'} /></td>
                <td className="px-3 py-2 text-xs text-slate-500">{when(a.last_login_at)}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  {(a.status === 'invited' || a.status === 'link_expired') && (
                    <button type="button" className="p-2 text-indigo-600" title="Send a new link" aria-label={`Send a new link to ${a.name}`}
                      onClick={() => act.mutate({ a, what: 'resend' })}><Mail size={15} /></button>
                  )}
                  <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title="Edit" aria-label={`Edit ${a.name}`} onClick={() => setForm(a)}><Pencil size={15} /></button>
                  {a.two_step && <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title="Reset two-step sign-in (a lost phone)"
                    aria-label={`Reset two-step sign-in of ${a.name}`} onClick={() => act.mutate({ a, what: 'reset-2step' })}><RotateCcw size={15} /></button>}
                  <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title={a.is_active ? 'Turn off' : 'Turn on'}
                    aria-label={`${a.is_active ? 'Turn off' : 'Turn on'} ${a.name}`} onClick={() => act.mutate({ a, what: a.is_active ? 'deactivate' : 'reactivate' })}><Power size={15} /></button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {form && <AdminForm initial={form === 'new' ? null : form} companies={companies} onClose={() => setForm(null)} onInvited={setInvited} />}
      {invited?.invite && <InviteResult name={invited.name} email={invited.email} invite={invited.invite} onClose={() => setInvited(null)} />}
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── roots

function Roots() {
  const qc = useQueryClient()
  const { data: rows = [] } = useQuery({ queryKey: ['sys', 'roots'], queryFn: () => sys.get('/api/system/roots').then((r) => r.data) })
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ name: '', email: '' })
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [invited, setInvited] = useState(null)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }
  const add = useMutation({
    mutationFn: () => sys.post('/api/system/roots', { name: f.name.trim(), email: f.email.trim().toLowerCase() }).then((r) => r.data),
    onSuccess: (u) => { qc.invalidateQueries({ queryKey: ['sys'] }); setOpen(false); setF({ name: '', email: '' }); setInvited(u) },
    onError: (e) => {
      const x = split(e, ['name', 'email'], 'Could not invite')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not invite')); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: NAME, email: EMAIL })
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    add.mutate()
  }
  const close = () => {
    if (!confirmDiscard(!!(f.name.trim() || f.email.trim()))) return
    setOpen(false); setF({ name: '', email: '' }); setErrors({}); setFormErr('')
  }
  const act = useMutation({
    mutationFn: ({ u, what }) => sys.post(`/api/system/roots/${u.id}/${what}`).then((r) => ({ data: r.data, what })),
    onSuccess: ({ data, what }) => { qc.invalidateQueries({ queryKey: ['sys'] }); if (what === 'resend') setInvited(data) },
    onError: (e) => toast.error(msg(e, 'Could not change the root')),
  })
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">System roots run this installation. The last active root can't be turned off.</p>
        <button type="button" className="btn-primary" onClick={() => setOpen(true)}><Plus size={15} /> Invite a Root</button>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[560px]">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr>
            <th className="px-3 py-2">Root</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">Authenticator</th><th className="px-3 py-2">Last Sign-in</th><th className="px-3 py-2" />
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((u) => (
              <tr key={u.id}>
                <td className="px-3 py-2 max-w-[16rem]"><p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{u.name}{u.is_me && <span className="ms-2 text-xs text-slate-400">you</span>}</p>
                  <p className="text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{u.email}</p></td>
                <td className="px-3 py-2"><Status s={u.is_active ? u.status : 'inactive'} /></td>
                <td className="px-3 py-2">{u.app ? 'On' : 'Email codes'}</td>
                <td className="px-3 py-2 text-xs text-slate-500">{when(u.last_login_at)}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap">
                  {(u.status === 'invited' || u.status === 'link_expired') && <button type="button" className="p-2 text-indigo-600" title="Send a new link"
                    aria-label={`Send a new link to ${u.name}`} onClick={() => act.mutate({ u, what: 'resend' })}><Mail size={15} /></button>}
                  {!u.is_me && <button type="button" className="p-2 text-slate-500 hover:text-slate-800" title={u.is_active ? 'Turn off' : 'Turn on'}
                    aria-label={`${u.is_active ? 'Turn off' : 'Turn on'} ${u.name}`} onClick={() => act.mutate({ u, what: u.is_active ? 'deactivate' : 'reactivate' })}><Power size={15} /></button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {open && (
        <Modal title="Invite a System Root" onClose={close}>
          <form className="space-y-3" onSubmit={submit} noValidate>
            <Field id="rt-name" label="Full name" req err={errors.name}>
              <input id="rt-name" className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} {...invalidProps('rt-name', errors.name)} />
            </Field>
            <Field id="rt-email" label="Email" req err={errors.email}>
              <input id="rt-email" type="email" className="input" value={f.email} onChange={(e) => set('email', e.target.value)} dir="ltr" {...invalidProps('rt-email', errors.email)} />
            </Field>
            <p className="text-xs text-slate-500">A root can do everything here, including adding Admins and other roots.</p>
            <FormError text={formErr} testid="sys-rt-error" />
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
              <button type="submit" className="btn-primary" disabled={add.isPending}>{add.isPending && <Loader2 size={15} className="animate-spin" />} {add.isPending ? 'Sending…' : 'Send Invitation'}</button>
            </div>
          </form>
        </Modal>
      )}
      {invited?.invite && <InviteResult name={invited.name} email={invited.email} invite={invited.invite} onClose={() => setInvited(null)} />}
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── audit

function Audit() {
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['sys', 'audit'], queryFn: () => sys.get('/api/system/audit').then((r) => r.data) })
  return (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm min-w-[720px]">
        <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr>
          <th className="px-3 py-2">When</th><th className="px-3 py-2">Who</th><th className="px-3 py-2">What</th><th className="px-3 py-2">Details</th><th className="px-3 py-2">From</th>
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {isLoading && <tr><td colSpan={5} className="px-3 py-4 text-slate-500">Loading…</td></tr>}
          {!isLoading && !rows.length && <tr><td colSpan={5}><EmptyState icon={ScrollText} title="Nothing Recorded Yet" text="What roots do here shows up in this list." compact testid="sys-audit-empty" /></td></tr>}
          {rows.map((r) => (
            <tr key={r.id} className={r.status === 'failure' ? 'bg-red-50/40' : ''}>
              <td className="px-3 py-2 text-xs whitespace-nowrap">{when(r.at)}</td>
              <td className="px-3 py-2 text-xs" dir="ltr">{r.by || '—'}</td>
              <td className="px-3 py-2 font-mono text-xs">{r.action}</td>
              <td className="px-3 py-2 text-xs text-slate-600 min-w-[12rem] [overflow-wrap:anywhere]">{Object.entries(r.details || {}).map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')}</td>
              <td className="px-3 py-2 text-xs font-mono">{r.ip || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────── my account

function Account({ me }) {
  const qc = useQueryClient()
  const [setup, setSetup] = useState(null)
  const [code, setCode] = useState('')
  const [pw, setPw] = useState('')
  const [pwErr, setPwErr] = useState('')
  const start = useMutation({ mutationFn: () => sys.post('/api/system/me/app/start').then((r) => r.data), onSuccess: setSetup, onError: (e) => toast.error(msg(e, 'Could not start the set-up')) })
  const confirm = useMutation({
    mutationFn: () => sys.post('/api/system/me/app/confirm', { setup_token: setup.setup_token, code }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); setSetup(null); setCode(''); toast.success('Authenticator app is on') },
    onError: (e) => toast.error(msg(e, 'That code is not right.')),
  })
  const off = useMutation({
    mutationFn: () => sys.post('/api/system/me/app/disable', { password: pw }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); setPw(''); setPwErr(''); toast.success('Back to codes by email') },
    onError: (e) => {
      const m = fieldErrors(e).password
      if (m) { setPwErr(m); focusFirstError() }
      toast.error(msg(e, 'Could not remove the authenticator app'))
    },
  })
  return (
    <section className="grid gap-4 md:grid-cols-2">
      <div className="card p-5 space-y-2">
        <h2 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{me.name}</h2>
        <p className="text-sm text-slate-600 [overflow-wrap:anywhere]" dir="ltr">{me.email}</p>
        <p className="text-xs text-slate-500">Last sign-in: {when(me.last_login_at)}</p>
        {!me.email_ready && <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email (SMTP) is not set up on this server: invitations show a link to copy, and sign-in codes go to the server log (test stacks only).</p>}
        {!me.public_url_set && <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">PUBLIC_APP_URL is not set: links use the address you opened this console with.</p>}
      </div>
      <div className="card p-5 space-y-3">
        <h2 className="font-semibold text-slate-900">Two-step Sign-in</h2>
        <p className="text-sm text-slate-600">Every sign-in asks for a code sent to your email. You can also use an authenticator app.</p>
        {me.app ? (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); off.mutate() }}>
            <p className="text-sm text-emerald-700">Authenticator app: on</p>
            <label className="label" htmlFor="acc-pw">Your password, to remove it</label>
            <input id="acc-pw" type="password" className="input" maxLength={200} value={pw} onChange={(e) => { setPw(e.target.value); setPwErr('') }} autoComplete="current-password" {...invalidProps('acc-pw', pwErr)} />
            <FieldError id="acc-pw-error" text={pwErr} />
            <button type="submit" className="btn-secondary" disabled={!pw || off.isPending}>{off.isPending ? 'Removing…' : 'Remove the Authenticator App'}</button>
          </form>
        ) : setup ? (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); confirm.mutate() }}>
            <img src={setup.qr} alt="QR code for the authenticator app" className="h-44 w-44" />
            <p className="text-xs text-slate-500">Or type this key: <span className="font-mono break-all">{setup.secret}</span></p>
            <label className="label" htmlFor="acc-code">The 6-digit code from the app</label>
            <input id="acc-code" className="input font-mono" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
            <button type="submit" className="btn-primary" disabled={code.length !== 6 || confirm.isPending}>{confirm.isPending ? 'Turning On…' : 'Turn On'}</button>
          </form>
        ) : (
          <button type="button" className="btn-secondary" onClick={() => start.mutate()} disabled={start.isPending}>Set Up an Authenticator App</button>
        )}
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── the page

export default function SystemConsole() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'companies'
  const signedIn = !!systemToken()
  const { data: me } = useQuery({ queryKey: ['sys', 'me'], queryFn: () => sys.get('/api/system/me').then((r) => r.data), enabled: signedIn })
  if (!signedIn) return <Navigate to="/system/login" replace />

  const signOut = async () => {
    try { await sys.post('/api/system/auth/logout') } catch { /* signing out anyway */ }
    clearSystemSession()
    navigate('/system/login', { replace: true })
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-slate-900 text-white">
        <div className="mx-auto max-w-6xl px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="h-8 w-8 shrink-0 rounded-lg bg-indigo-500 flex items-center justify-center"><ShieldCheck size={16} aria-hidden="true" /></div>
            <div className="min-w-0"><p className="font-semibold leading-tight">System Console</p><p className="truncate text-xs text-slate-300" title={me?.name || ''}>{me?.name || ''}</p></div>
          </div>
          <button type="button" onClick={signOut} className="flex items-center gap-1.5 text-sm text-slate-300 hover:text-white min-h-11 px-2" data-testid="sys-signout">
            <LogOut size={15} /> Sign Out</button>
        </div>
        <nav className="mx-auto max-w-6xl px-2 flex gap-1 overflow-x-auto" aria-label="System console">
          {TABS.map(([k, label, Icon]) => (
            <button key={k} type="button" onClick={() => setParams({ tab: k })} aria-current={tab === k ? 'page' : undefined}
              className={`flex items-center gap-1.5 whitespace-nowrap px-3 py-2.5 text-sm border-b-2 ${tab === k ? 'border-indigo-400 text-white' : 'border-transparent text-slate-300 hover:text-white'}`}
              data-testid={`sys-tab-${k}`}>
              <Icon size={15} aria-hidden="true" /> {label}</button>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        {tab === 'companies' && <Companies />}
        {tab === 'factories' && <Factories />}
        {tab === 'admins' && <Admins />}
        {tab === 'roots' && <Roots />}
        {tab === 'audit' && <Audit />}
        {tab === 'account' && me && <Account me={me} />}
      </main>
    </div>
  )
}
