import { OfficeSettings } from '../components/OfficeSettings'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Network, Plus, Pencil, Loader2, ShieldCheck, IdCard, Flag, ListPlus, BadgeCheck, GraduationCap, Building2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import ScopeRows from '../components/ScopeRows'
import { EXPIRY_TONE } from '../components/IdDocuments'
import GulfRules, { GULF_COUNTRIES, NATIONALS, gulfRulesBody } from '../components/GulfRules'
import JamaicaRules, { JamaicaRegistrations, jamaicaRuleErrors, jamaicaRulesBody, jamaicaServerError, splitJamaicaRegistration } from '../components/JamaicaRules'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, checkField, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import CustomFieldsAdmin from '../components/CustomFieldsAdmin'
import CodeSeries from '../components/CodeSeries'
import Signatories from '../components/Signatories'
import ProbationPolicies from '../components/ProbationPolicies'
import InternshipRules from '../components/InternshipRules'
import DepartmentsAdmin from '../components/DepartmentsAdmin'
import { KIND_LABELS, MODULE_LABELS } from '../services/plan'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { plural } from '../services/plural'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
// Phase 6 B: the Factories Act and statutory rules of an India entity (all data; confirm with your advisor)
const FACTORY_DEFAULTS = {
  factory: false, ot_multiplier_min: 2, max_daily_hours: 10, max_weekly_hours: 60,
  spread_over_hours: 10.5, quarter_ot_cap_hours: 75, ot_requires_approval: true, bonus_percent: 8.33
}
// 48 A4: how a leaver's earned leave is worked out
const LEAVER_DEFAULTS = { leaver_leave: 'auto', leave_per_days_worked: 20 }
const LEAVER_LEAVE = [['auto', 'Days worked at Karnataka sites, the yearly days elsewhere'], ['days_worked', 'Days worked at every site'],
  ['policy', 'The greater of the two']]
const RULE_FIELDS = [
  ['ot_multiplier_min', 'Overtime rate at least (×)', 0.25], ['max_daily_hours', 'Hours a day, with overtime', 0.5],
  ['max_weekly_hours', 'Hours a week, with overtime', 1], ['spread_over_hours', 'Spread-over (first in to last out), h', 0.5],
  ['quarter_ot_cap_hours', 'Overtime hours a quarter', 1], ['bonus_percent', 'Statutory bonus %', 0.01],
]

// The server's list (services/job_changes.py CURRENCIES): every country pack's currency plus these
const EXTRA_CURRENCIES = ['USD', 'EUR', 'GBP']
const RULE_LIMITS = { ot_multiplier_min: [1, 5], bonus_percent: [8.33, 20] }
const REG_CODES = { pan: 'pan', tan: 'tan', gstin: 'gstin' }

const parseRegistration = (text) => Object.fromEntries(text.split('\n').map((l) => l.split(':')).filter((p) => p.length >= 2)
  .map(([k, ...v]) => [k.trim(), v.join(':').trim()]).filter(([k]) => k))

// PAN / TAN / GSTIN lines are checked as the server does (routers/org.py EntityFields)
function registrationProblem(text) {
  for (const [k, v] of Object.entries(parseRegistration(text))) {
    const code = REG_CODES[k.toLowerCase()]
    const msg = code && v ? checkField(v, { pattern: code }) : ''
    if (msg) return msg
  }
  return ''
}

function EntityModal({ entity, countries, onClose, limited = false }) {
  const qc = useQueryClient()
  const [form, setForm] = useState(() => {
    if (!entity) {
      return { name: '', legal_name: '', country: 'AE', currency: '', timezone: '', weekend_days: null, address: '', registration: '', rules: null,
        pay_mode: 'attendance', go_live: new Date().toLocaleDateString('en-CA'), needs_check_pay: 'paid', jm_reg: {} }
    }
    // §79: a Jamaican entity's registrations have their own fields; any other line stays in the text
    const reg = entity.country === 'JM' ? splitJamaicaRegistration(entity.registration) : { jm: {}, rest: entity.registration || {} }
    return {
      name: entity.name, legal_name: entity.legal_name || '', country: entity.country, currency: entity.currency,
      timezone: entity.timezone, weekend_days: entity.weekend_days, address: entity.address || '',
      registration: Object.entries(reg.rest).map(([k, v]) => `${k}: ${v}`).join('\n'), jm_reg: reg.jm,
      rules: { ...FACTORY_DEFAULTS, ...LEAVER_DEFAULTS, ...(entity.rules || {}) },
      pay_mode: entity.pay_mode || 'attendance', go_live: entity.go_live || '',
      needs_check_pay: entity.needs_check_pay || 'paid',
    }
  })
  const [start] = useState(form)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(start)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const set = (k, v) => { setForm({ ...form, [k]: v }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const setRule = (k, v) => { setForm({ ...form, rules: { ...rules, [k]: v } }); setErrors((er) => ({ ...er, [`rule_${k}`]: undefined, rules: undefined })) }
  const setReg = (k, v) => { setForm({ ...form, jm_reg: { ...form.jm_reg, [k]: v } }); setErrors((er) => ({ ...er, [`reg_${k}`]: undefined, registration: undefined })) }
  const jm = form.country === 'JM'
  const pack = countries.find((c) => c.code === form.country)
  const rules = form.rules ?? { ...FACTORY_DEFAULTS, ...LEAVER_DEFAULTS, ...(pack?.rules || {}) }     // a new entity: its country's defaults
  const weekend = form.weekend_days ?? pack?.weekend ?? []
  const currencies = [...new Set([...countries.map((c) => c.currency).filter(Boolean), ...EXTRA_CURRENCIES])].sort()
  const save = useMutation({
    mutationFn: (body) => (entity ? api.put(`/api/org/entities/${entity.id}`, body, ifMatch(entity.version)) : api.post('/api/org/entities', body)).then((r) => r.data),
    onSuccess: (e) => { qc.invalidateQueries({ queryKey: ['entities'] }); qc.invalidateQueries({ queryKey: ['shifts'] }); toast.success(`${e.name} saved${shiftNote(e.shifts)}`); onClose() },
    onError: (e) => {
      if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['entities'] })
      const shown = ['name', 'legal_name', 'currency', 'timezone', 'registration', 'weekend_days']
      const r = splitErrors(e, shown, 'Could not save the entity')
      if (jm) {                                              // §79: a Jamaican rule or registration's message goes under its field
        for (const k of ['rules', 'registration']) {
          const hit = r.fields[k] && jamaicaServerError(k, r.fields[k])
          if (hit) { r.fields[hit.field] = hit.text; delete r.fields[k] }
        }
        if (Object.keys(r.fields).length && Object.keys(r.fields).every((k) => shown.includes(k) || /^(rule|reg)_/.test(k))) r.text = ''
      }
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = checkForm(form, {
      name: { required: true, label: 'Name', min: 2, max: 120, plain: true },
      legal_name: { max: 200, plain: true },
    })
    const cur = form.currency.trim().toUpperCase()
    if (cur && currencies.length > EXTRA_CURRENCIES.length && !currencies.includes(cur)) errs.currency = `One of ${currencies.join(', ')}`
    const reg = registrationProblem(form.registration)
    if (reg) errs.registration = reg
    if (weekend.length > 3) errs.weekend_days = 'Up to 3 weekend days'
    if (form.country === 'IN' && rules.factory) {
      for (const [k, label] of RULE_FIELDS) {
        const [lo, hi] = RULE_LIMITS[k] || [0, k.endsWith('_percent') ? 100 : undefined]
        const m = checkField(rules[k], { required: true, label, number: true, minNum: lo, maxNum: hi })
        if (m) errs[`rule_${k}`] = m
      }
    }
    if (form.country === 'IN') {
      const m = checkField(rules.leave_per_days_worked, { required: true, label: 'Days worked', number: true, minNum: 1, maxNum: 60 })
      if (m) errs.rule_leave_per_days_worked = m
    }
    let registration = parseRegistration(form.registration)
    if (jm) {
      Object.assign(errs, jamaicaRuleErrors(rules))
      const reg = Object.fromEntries(Object.entries(form.jm_reg || {}).map(([k, v]) => [k, String(v || '').trim()]).filter(([, v]) => v))
      if (reg.trn && !/^\d{9}$/.test(reg.trn.replace(/[\s-]/g, ''))) errs.reg_trn = 'TRN: 9 digits, e.g. 123-456-789'
      registration = { ...registration, ...reg }
    }
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const body = {
      name: form.name.trim(), legal_name: form.legal_name.trim() || null, address: form.address || null, registration,
      currency: cur || undefined, timezone: form.timezone.trim() || undefined, weekend_days: weekend,
      pay_mode: form.pay_mode, go_live: form.go_live || null, needs_check_pay: form.needs_check_pay || 'paid',
    }
    if (limited) { delete body.name; delete body.currency; delete body.timezone }   // 45 A2: Group HR changes these
    if (form.country === 'IN') {
      body.rules = Object.fromEntries(Object.keys(FACTORY_DEFAULTS).map((k) =>
        [k, typeof FACTORY_DEFAULTS[k] === 'boolean' ? !!rules[k] : Number(rules[k])]))
      body.rules.leaver_leave = rules.leaver_leave
      body.rules.leave_per_days_worked = Number(rules.leave_per_days_worked)
    } else if (GULF_COUNTRIES.includes(form.country)) {
      body.rules = gulfRulesBody(rules, form.country)
    } else if (jm) {
      body.rules = jamaicaRulesBody(rules)
    }
    save.mutate(entity ? body : { ...body, country: form.country })
  }
  const toggleDay = (d) => set('weekend_days', weekend.includes(d) ? weekend.filter((x) => x !== d) : [...weekend, d].sort())
  return (
    <Modal title={entity ? `Edit ${entity.name}` : 'New Entity'} titleId="entity-modal-title" testid="entity-modal" onClose={close}
      footer={(
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close}>Cancel</button>
          <button type="submit" form="entity-form" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      )}>
      <form id="entity-form" onSubmit={submit} noValidate className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className="label label-req" htmlFor="en-name">Name</label>
            <input id="en-name" className="input" maxLength={120} disabled={limited} placeholder="ABC FZE" value={form.name} onChange={(e) => set('name', e.target.value)} {...invalidProps('en-name', errors.name)} />
            {errors.name && <p id="en-name-error" className="field-error" role="alert">{errors.name}</p>}</div>
          <div><label className="label" htmlFor="en-country">Country</label>
            <select id="en-country" className="input" disabled={!!entity} value={form.country}
              onChange={(e) => setForm({ ...form, country: e.target.value, currency: '', timezone: '', weekend_days: null, rules: entity ? form.rules : null })}>
              {countries.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </select></div>
          <div className="sm:col-span-2"><label className="label" htmlFor="en-legal">Legal Name</label>
            <input id="en-legal" className="input" maxLength={200} placeholder="ABC Industries FZE" value={form.legal_name} onChange={(e) => set('legal_name', e.target.value)} {...invalidProps('en-legal', errors.legal_name)} />
            {errors.legal_name && <p id="en-legal-error" className="field-error" role="alert">{errors.legal_name}</p>}</div>
          <div><label className="label" htmlFor="en-currency">Currency</label>
            <input id="en-currency" className="input uppercase" maxLength={3} disabled={limited} list="en-currency-list" placeholder={pack?.currency} value={form.currency}
              onChange={(e) => set('currency', e.target.value)} {...invalidProps('en-currency', errors.currency)} />
            <datalist id="en-currency-list">{currencies.map((c) => <option key={c} value={c} />)}</datalist>
            {errors.currency && <p id="en-currency-error" className="field-error" role="alert">{errors.currency}</p>}</div>
          <div><label className="label" htmlFor="en-tz">Timezone</label>
            <input id="en-tz" className="input" disabled={limited} placeholder={pack?.timezone} value={form.timezone} onChange={(e) => set('timezone', e.target.value)} {...invalidProps('en-tz', errors.timezone)} />
            {errors.timezone && <p id="en-tz-error" className="field-error" role="alert">{errors.timezone}</p>}</div>
        </div>
        <div>
          <span className="label">Weekend</span>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Weekend days">
            {DAYS.map((d, i) => (
              <button type="button" key={d} aria-pressed={weekend.includes(i)} onClick={() => toggleDay(i)}
                className={`px-2.5 py-1 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 rounded-md text-xs border ${weekend.includes(i) ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 text-slate-600'}`}>{d}</button>
            ))}
          </div>
          {errors.weekend_days ? <p className="field-error" role="alert">{errors.weekend_days}</p>
            : <p className="text-xs text-slate-400 mt-1">The company's shifts on the old weekend take these as their weekly offs.</p>}
        </div>
        <OfficeSettings form={form} set={set} />
        {form.country === 'IN' && (
          <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="factory-rules">
            <legend className="px-1 text-xs font-semibold text-slate-600">Factory Rules (Factories Act)</legend>
            <label className="flex items-center gap-2 text-sm"><input id="en-factory" type="checkbox" checked={!!rules.factory} onChange={(e) => setRule('factory', e.target.checked)} /> This entity is a factory</label>
            {rules.factory && <p className="text-xs text-slate-500">The rules apply to people at sites ticked "Factory" (Sites); offices are left out.</p>}
            {rules.factory && (<>
              <label className="flex items-center gap-2 text-sm"><input id="en-ot-approval" type="checkbox" checked={!!rules.ot_requires_approval} onChange={(e) => setRule('ot_requires_approval', e.target.checked)} /> Overtime is paid only when approved before it is worked</label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {RULE_FIELDS.map(([k, label, step]) => {
                  const [lo, hi] = RULE_LIMITS[k] || [0, k.endsWith('_percent') ? 100 : undefined]
                  return (
                    <div key={k}><label className="label text-xs" htmlFor={`en-${k}`}>{label}</label>
                      <input id={`en-${k}`} type="number" inputMode="decimal" min={lo} max={hi} step={step} className="input py-1" value={rules[k]}
                        onChange={(e) => setRule(k, e.target.value)} {...invalidProps(`en-${k}`, errors[`rule_${k}`])} />
                      {errors[`rule_${k}`] && <p id={`en-${k}-error`} className="field-error" role="alert">{errors[`rule_${k}`]}</p>}</div>
                  )
                })}
              </div>
            </>)}
            <p className="text-xs text-slate-400">The figures are data: check them with your compliance advisor for your state.</p>
          </fieldset>
        )}
        {form.country === 'IN' && (
          <fieldset className="rounded-lg border border-slate-200 p-3 grid gap-2 sm:grid-cols-2" data-testid="leaver-rules">
            <legend className="px-1 text-xs font-semibold text-slate-600">Earned Leave of a Leaver</legend>
            <div><label className="label text-xs" htmlFor="en-leaver">Worked Out By</label>
              <select id="en-leaver" className="input py-1" value={rules.leaver_leave} onChange={(e) => setRule('leaver_leave', e.target.value)}>
                {LEAVER_LEAVE.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
            <div><label className="label text-xs" htmlFor="en-leave_per">Days Worked for One Day of Leave</label>
              <input id="en-leave_per" type="number" inputMode="decimal" min="1" max="60" step="0.5" className="input py-1" value={rules.leave_per_days_worked}
                onChange={(e) => setRule('leave_per_days_worked', e.target.value)} {...invalidProps('en-leave_per', errors.rule_leave_per_days_worked)} />
              {errors.rule_leave_per_days_worked && <p id="en-leave_per-error" className="field-error" role="alert">{errors.rule_leave_per_days_worked}</p>}</div>
          </fieldset>
        )}
        {GULF_COUNTRIES.includes(form.country) && <GulfRules country={form.country} rules={rules} set={setRule} />}
        {jm && <JamaicaRules rules={rules} set={setRule} errors={errors} currency={form.currency.trim().toUpperCase() || pack?.currency} />}
        {jm && <JamaicaRegistrations values={form.jm_reg || {}} set={setReg} errors={errors} />}
        <div><label className="label" htmlFor="en-reg">{jm ? 'Other Registration Numbers' : 'Registration Numbers'} <span className="font-normal text-slate-400">(one per line, e.g. {jm ? '"Trade licence: 123456"' : '"Trade licence: 123456", "PAN: ABCDE1234F"'})</span></label>
          <textarea id="en-reg" className="input font-mono text-xs" rows={3} value={form.registration} onChange={(e) => set('registration', e.target.value)} {...invalidProps('en-reg', errors.registration)} />
          {errors.registration && <p id="en-reg-error" className="field-error" role="alert">{errors.registration}</p>}</div>
        <FormError text={error} testid="entity-error" />
      </form>
    </Modal>
  )
}

// 45 A3: which shifts followed the new weekend
function shiftNote(sh) {
  if (!sh) return ''
  const parts = []
  if (sh.changed?.length) parts.push(`${sh.changed.join(', ')}: new weekly offs`)
  if (sh.kept?.length) parts.push(`${sh.kept.join(', ')}: kept (their own offs)`)
  return parts.length ? `. ${parts.join('; ')}` : ''
}

function Entities({ groupHR, ownIds = [] }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const [division, setDivision] = useState({})          // entity id -> new division name
  const [divErr, setDivErr] = useState({})               // entity id -> message
  const entQ = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const { data: entities = [], isLoading } = entQ
  const { data: countries = [] } = useQuery({ queryKey: ['countries'], queryFn: () => api.get('/api/org/countries').then((r) => r.data) })
  const switchDivision = useMutation({
    mutationFn: (d) => api.put(`/api/org/divisions/${d.id}`, { is_active: !d.is_active }).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['entities'] }); toast.success(`${d.name} ${d.is_active ? 'switched on' : 'switched off'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not change the division')),
  })
  const addDivision = useMutation({
    mutationFn: ({ id, name }) => api.post(`/api/org/entities/${id}/divisions`, { name }).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['entities'] }); setDivision({}); toast.success(`Division ${d.name} added`) },
    onError: (e, v) => { setDivErr({ [v.id]: fieldErrors(e).name || errorText(e, 'Could not add the division') }); focusFirstError() },
  })
  const submitDivision = (ev, id) => {
    ev.preventDefault()
    const m = checkField(division[id], { required: true, label: 'Division name', min: 2, max: 100, plain: true })
    if (m) { setDivErr({ [id]: m }); focusFirstError(); return }
    addDivision.mutate({ id, name: division[id].trim() })
  }
  if (isLoading) return <LoadingSpinner />
  if (entQ.isError) return <LoadError error={entQ.error} onRetry={entQ.refetch} retrying={entQ.isFetching} fallback="Could not load the entities" testId="entities-load-error" />
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 min-w-0 flex-1">One entity per company and country. Sites belong to an entity (Locations), and staff to an entity through their site. Divisions are business units inside an entity.</p>
        {groupHR && <button className="btn-primary shrink-0" onClick={() => setEditing({})}><Plus size={16} /> New Entity</button>}
      </div>
      {entities.length === 0 && (
        <div className="card"><EmptyState icon={Network} title="No Entities Yet" text={groupHR ? 'Add your first company and country with New Entity.' : 'Group HR adds the entities.'}
          testid="entities-empty" /></div>
      )}
      {entities.map((e) => (
        <div key={e.id} className={`card p-4 space-y-2 ${e.is_active ? '' : 'border-dashed bg-slate-50'}`} data-testid={`entity-${e.id}`}>
          <div className="flex flex-wrap items-center gap-3">
            <p className="font-semibold text-slate-900 flex-1 min-w-0 [overflow-wrap:anywhere]">{e.name}{e.is_default && <span className="ms-2 text-xs text-brand-600">default</span>}
              {!e.is_active && <span className="ms-2 px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-500">Inactive</span>}
              <span className="block text-xs font-normal text-slate-500">{e.legal_name || ''} · {e.country_name} · {e.currency} · {e.timezone} · weekend {e.weekend_days.map((d) => DAYS[d]).join('–') || 'none'}</span>
              {e.factory && <span className="mt-1 inline-block px-2 py-0.5 rounded-full bg-orange-100 text-orange-800 text-xs font-medium" data-testid={`factory-${e.id}`}>
                Factory · overtime ≥ {e.rules.ot_multiplier_min}× · {e.rules.max_daily_hours} h a day, {e.rules.max_weekly_hours} h a week{e.rules.ot_requires_approval ? ' · overtime approved first' : ''}</span>}</p>
            {(groupHR || ownIds.includes(e.id)) && <button type="button" className="p-1.5 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center" aria-label={`Edit ${e.name}`} title={`Edit ${e.name}`} onClick={() => setEditing(e)}><Pencil size={15} aria-hidden="true" /></button>}
          </div>
          {/* 50 E: read-only here; the system admin sets it in the System Console */}
          <div className="text-xs text-slate-600" data-testid={`entity-kind-${e.id}`}>
            <p>Kind of Company: <b className="font-medium text-slate-800">{KIND_LABELS[e.kind || 'all'] || e.kind}</b> · set by the system admin</p>
            {e.modules_off?.length > 0 && <p className="[overflow-wrap:anywhere]" data-testid={`entity-off-${e.id}`}>Off: {e.modules_off.map((m) => MODULE_LABELS[m] || m).join(', ')}</p>}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-xs text-slate-500">Divisions:</span>
            {e.divisions.length === 0 && <span className="text-xs text-slate-400">none</span>}
            {e.divisions.map((d) => (
              <span key={d.id} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs ${d.is_active ? 'bg-slate-100 text-slate-700' : 'border border-dashed border-slate-300 text-slate-400'}`}
                data-testid={`division-${d.id}`}>
                {d.name}{!d.is_active && <span className="sr-only sm:not-sr-only"> (Inactive)</span>}
                {groupHR && (
                  <button type="button" className="inline-flex items-center min-h-11 px-1 sm:min-h-0 sm:px-0 text-[11px] font-medium text-brand-700 hover:underline disabled:opacity-50" disabled={switchDivision.isPending}
                    aria-label={`${d.is_active ? 'Switch off' : 'Switch on'} ${d.name}`} onClick={() => switchDivision.mutate(d)} data-testid={`division-switch-${d.id}`}>
                    {d.is_active ? 'Switch Off' : 'Switch On'}
                  </button>
                )}
              </span>
            ))}
            {groupHR && (
              <form className="flex flex-wrap items-start gap-1" noValidate onSubmit={(ev) => submitDivision(ev, e.id)}>
                <div className="w-40">
                  <input aria-label={`New division of ${e.name}`} className="input text-sm" placeholder="New Division" maxLength={100}
                    value={division[e.id] || ''} onChange={(ev) => { setDivision({ ...division, [e.id]: ev.target.value }); setDivErr({}) }}
                    {...invalidProps(`div-${e.id}`, divErr[e.id])} />
                  {divErr[e.id] && <p id={`div-${e.id}-error`} className="field-error" role="alert">{divErr[e.id]}</p>}
                </div>
                <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={addDivision.isPending}>{addDivision.isPending && addDivision.variables?.id === e.id ? 'Adding…' : 'Add'}</button>
              </form>
            )}
          </div>
          <CodeSeries entity={e} canEdit={groupHR || ownIds.includes(e.id)} />
          <Signatories entity={e} canEdit={groupHR || ownIds.includes(e.id)} />
        </div>
      ))}
      {editing && <EntityModal entity={editing.id ? editing : null} countries={countries} limited={!groupHR} onClose={() => setEditing(null)} />}
    </div>
  )
}

function HRAccess() {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)        // {employee_id, name, picks: Set("e:1" / "d:3"), narrow: [rows]}
  const headsQ = useQuery({ queryKey: ['hr-access'], queryFn: () => api.get('/api/org/hr-access').then((r) => r.data) })
  const { data: heads = [], isLoading } = headsQ
  const { data: entities = [] } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const { data: sites = [] } = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data), enabled: !!editing })
  const { data: departments = [] } = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data.departments), enabled: !!editing })
  const save = useMutation({
    mutationFn: ({ id, scopes }) => api.put(`/api/org/hr-access/${id}`, { scopes }).then((r) => r.data),
    onSuccess: (v) => { qc.invalidateQueries({ queryKey: ['hr-access'] }); setEditing(null); toast.success(v.group_hr ? `${v.name}: Group HR (all entities)` : `${v.name}: access saved`) },
    onError: (e) => toast.error(errorText(e, 'Could not save the access')),
  })
  const toggle = (key) => setEditing((ed) => { const p = new Set(ed.picks); p.has(key) ? p.delete(key) : p.add(key); return { ...ed, picks: p } })
  const submit = () => {
    const scopes = []
    for (const e of entities) {
      if (editing.picks.has(`e:${e.id}`)) scopes.push({ entity_id: e.id })
      else for (const d of e.divisions) if (editing.picks.has(`d:${d.id}`)) scopes.push({ entity_id: e.id, division_id: d.id })
    }
    save.mutate({ id: editing.employee_id, scopes: [...scopes, ...editing.narrow] })
  }
  if (isLoading) return <LoadingSpinner />
  if (headsQ.isError) return <LoadError error={headsQ.error} onRetry={headsQ.refetch} retrying={headsQ.isFetching} fallback="Could not load the HR Heads" testId="hr-access-load-error" />
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">An HR Head sees everything (Group HR) unless limited here to some entities, divisions, sites or departments; then every screen, report, export and AI answer shows only their people.</p>
      <div className="card divide-y divide-slate-100">
        {heads.length === 0 && <EmptyState icon={ShieldCheck} title="No HR Heads Yet" text="People with the HR Head role show here, to limit what they see." testid="hr-access-empty" />}
        {heads.map((h) => (
          <div key={h.employee_id} className="flex flex-wrap items-center gap-3 p-4" data-testid={`hr-${h.employee_id}`}>
            <div className="flex-1 min-w-0"><p className="font-medium text-slate-900 truncate" title={h.name}>{h.name}</p><p className="text-xs text-slate-500 truncate" title={h.email}>{h.email}</p></div>
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${h.group_hr ? 'bg-brand-50 text-brand-700' : 'bg-amber-100 text-amber-800'}`}>
              {h.group_hr ? 'Group HR (all entities)' : h.scopes.map((s) => s.label || (s.division ? `${s.entity} › ${s.division}` : s.entity)).join(', ')}
            </span>
            <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" aria-label={`Change access of ${h.name}`}
              onClick={() => {
                const wide = h.scopes.filter((s) => !s.department_id && !s.location_id)
                const narrow = h.scopes.filter((s) => s.department_id || s.location_id)
                  .map(({ entity_id, division_id, department_id, location_id }) => ({ entity_id, division_id: division_id || null, department_id: department_id || null, location_id: location_id || null }))
                setEditing({ employee_id: h.employee_id, name: h.name, narrow, picks: new Set(wide.map((s) => (s.division_id ? `d:${s.division_id}` : `e:${s.entity_id}`))) })
              }}>
              <ShieldCheck size={14} /> Access
            </button>
          </div>
        ))}
      </div>
      {editing && (
        <Modal title={`What ${editing.name} Sees`} titleId="hr-access-title" size="md" testid="hr-access-modal" onClose={() => setEditing(null)}
          subtitle="Nothing ticked = Group HR, every entity."
          footer={(
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(null)}>Cancel</button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={submit} disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
            </div>
          )}>
          <div className="space-y-3">
            {entities.filter((e) => e.is_active || editing.picks.has(`e:${e.id}`)).map((e) => (
              <div key={e.id} className="space-y-1">
                <label className="flex items-center gap-2 text-sm font-medium min-h-11 sm:min-h-0"><input type="checkbox" checked={editing.picks.has(`e:${e.id}`)} onChange={() => toggle(`e:${e.id}`)} /> {e.name} (all)</label>
                {e.divisions.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-sm ps-6 text-slate-600 min-h-11 sm:min-h-0">
                    <input type="checkbox" disabled={editing.picks.has(`e:${e.id}`)} checked={editing.picks.has(`d:${d.id}`)} onChange={() => toggle(`d:${d.id}`)} /> {d.name} only
                  </label>
                ))}
              </div>
            ))}
            <ScopeRows rows={editing.narrow} setRows={(narrow) => setEditing((ed) => ({ ...ed, narrow }))} entities={entities} sites={sites} departments={departments} narrowOnly />
          </div>
        </Modal>
      )}
    </div>
  )
}

function Nationals() {
  const q = useQuery({ queryKey: ['nationals'], queryFn: () => api.get('/api/org/nationals').then((r) => r.data) })
  const { data: rows = [], isLoading } = q
  if (isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the nationals" testId="nationals-load-error" />
  if (!rows.length) return <div className="card"><EmptyState icon={Flag} title="No Gulf Entities Yet" text="Add a UAE or Saudi entity under Entities & Divisions to track nationals here." /></div>
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">Emiratisation (UAE) and Saudization (Nitaqat) per entity, from each person's nationality. The target and the bands are the entity's rules; set them for your sector and size.</p>
      <div className="grid gap-3 md:grid-cols-2">
        {rows.map((r) => (
          <div key={r.entity_id} className="card p-4 space-y-2" data-testid={`nationals-${r.entity_id}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{r.entity} <span className="text-xs font-normal text-slate-400">{r.country}</span></p>
              <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${r.ok ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                {r.band ? r.band : r.ok ? 'On target' : 'Below target'}</span>
            </div>
            <p className="text-3xl font-bold text-slate-900">{r.percent}%</p>
            <p className="text-sm text-slate-600">{r.nationals} of {r.staff} {r.scope === 'skilled' ? 'skilled staff' : 'staff'} are {NATIONALS[r.country] || r.country}
              {r.target != null && <> · target {r.target}%{r.needed ? ` · ${r.needed} more needed` : ''}</>}
              {r.next && <> · {r.next.band} from {r.next.min}%</>}</p>
            <div className="h-2 rounded-full bg-slate-100 overflow-hidden"><div className={`h-full ${r.ok ? 'bg-green-500' : 'bg-red-500'}`} style={{ width: `${Math.min(100, r.percent)}%` }} /></div>
            {r.no_nationality > 0 && <p className="text-xs text-amber-700">{plural(r.no_nationality, 'person has', 'people have')} no nationality recorded (Employees page).</p>}
          </div>
        ))}
      </div>
    </div>
  )
}

function Expiring() {
  const [days, setDays] = useState(90)
  const q = useQuery({ queryKey: ['expiring', days], queryFn: () => api.get(`/api/org/expiring?days=${days}`).then((r) => r.data) })
  const { data: rows = [], isLoading } = q
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-slate-500">Expired, or expiring within</span>
        <select aria-label="Days" className="input w-28" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 60, 90, 180].map((d) => <option key={d} value={d}>{d} days</option>)}
        </select>
      </div>
      {isLoading ? <LoadingSpinner /> : q.isError
        ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the expiring documents" testId="expiring-load-error" />
        : rows.length === 0 ? <div className="card"><EmptyState icon={IdCard} title="Nothing Expiring" text={`No staff document expires within ${days} days. Pick a longer window to look further.`} /></div> : (
        <div className="card overflow-x-auto">
          <table className="min-w-full w-full text-sm" data-testid="expiring-table">
            <thead className="table-head"><tr>{['Employee', 'Document', 'Number', 'Expires', ''].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((d) => {
                const [label, tone] = EXPIRY_TONE[d.status] || ['', '']
                return (
                  <tr key={d.id}>
                    <td className="px-4 py-3 font-medium text-slate-900 max-w-[14rem] truncate" title={d.employee_name}>{d.employee_name}</td>
                    <td className="px-4 py-3">{d.label}{d.work_authorisation && <span className="ms-1 text-xs text-red-600">(work)</span>}</td>
                    <td className="px-4 py-3 font-mono text-xs">{d.number || '—'}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{d.expiry_date} {d.days_left >= 0 ? `(${d.days_left} days)` : ''}</td>
                    <td className="px-4 py-3"><span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`}>{label}</span></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* The organisation: entities (company per country) and divisions, who in HR
 * sees what, and staff documents about to expire. */
export default function Organisation() {
  const { data: scope } = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data) })
  const groupHR = !!scope?.group_hr
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const tabs = [['entities', 'Entities & Divisions', Network], ...(isHR ? [['departments', 'Departments', Building2]] : []), ...(groupHR ? [['access', 'HR Access', ShieldCheck]] : []), ['expiring', 'Expiring Documents', IdCard], ['nationals', 'Nationals', Flag],
  ...(isHR ? [['custom-fields', 'Custom Fields', ListPlus], ['probation', 'Probation', BadgeCheck], ['internships', 'Internships', GraduationCap]] : [])]   // Phase 10 B, Phase 12, internships
  const asked = params.get('tab')
  // "access" waits for the scope to load before it is known to be allowed
  const tab = tabs.some(([k]) => k === asked) || (asked === 'access' && !scope) ? asked : 'entities'
  const setTab = (key) => setParams({ tab: key })
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><Network size={22} className="text-brand-600" /> Organisation</h1>
        <p className="text-sm text-slate-500 mt-0.5">{groupHR ? 'Group HR: all entities.' : `You see: ${scope?.label || '…'}`}</p>
      </div>
      <Tabs label="Organisation" value={tab} onChange={(key) => setTab(key)}
        tabs={tabs.map(([key, label, Icon]) => ({ id: key, label, icon: Icon }))} />
      {tab === 'entities' && <Entities groupHR={groupHR} ownIds={scope?.own_entity_ids || []} />}
      {tab === 'departments' && isHR && <DepartmentsAdmin />}
      {tab === 'access' && groupHR && <HRAccess />}
      {tab === 'expiring' && <Expiring />}
      {tab === 'nationals' && <Nationals />}
      {tab === 'custom-fields' && isHR && <CustomFieldsAdmin />}
      {tab === 'probation' && isHR && <ProbationPolicies />}
      {tab === 'internships' && isHR && <InternshipRules />}
    </div>
  )
}
