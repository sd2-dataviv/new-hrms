import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import {
  Building2, Factory, Laptop, LayoutGrid, Loader2, Pencil, Plus, Power, Scale, Store, HardHat, SlidersHorizontal, ArrowRight, PlugZap,
} from 'lucide-react'
import sys from '../../services/systemApi'
import { navItems } from '../../components/Sidebar'
import { MODULE_PATHS } from '../../services/plan'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { FieldError } from '../../components/journeyCommon'
import { FormError } from '../../components/expenseCommon'
import EmptyState from '../../components/EmptyState'
import LoadError from '../../components/LoadError'
import { OfficeSettings } from '../../components/OfficeSettings'
import {
  Field, IconBtn, LIMITS, LIMIT_TONE, NAME, OffConfirm, SkeletonRows, Status, SysModal, kindLabel, limitState, msg, presetLabel, split,
  useCompanies, useKinds, useProfileCatalog,
} from '../../components/system/sysCommon'
import { SecretInput, TestResult } from './SettingsParts'

export const KIND_ICON = { factory: Factory, office: Building2, it: Laptop, firm: Scale, retail: Store, construction: HardHat, all: LayoutGrid }

// A module's pages by their menu names (the menu's own list, so a page added there shows here too)
export function modulePages(key) {
  const under = (to) => (MODULE_PATHS[key] || []).some((p) => to === p || to.startsWith(`${p}/`))
  return [...new Set(navItems.filter((i) => !i.profile && under(i.to.split('?')[0])).map((i) => i.label))]
}

// Before the setup (53) is done: the kind of company as 50 E set it; the setup takes over after
const setUp = (c) => !!c?.setup_done

// Cards in one radio group (arrow keys move between them)
function KindChoice({ kinds, value, onChange, err }) {
  return (
    <fieldset aria-describedby={err ? 'co-kind-error' : undefined} data-testid="sys-co-kind">
      <legend className="label label-req">What Kind Of Company Is This?</legend>
      <div className="grid gap-2 sm:grid-cols-2">
        {kinds.map((k) => {
          const Icon = KIND_ICON[k.key] || Building2
          return (
            <label key={k.key} className="relative block cursor-pointer">
              <input type="radio" name="co-kind" value={k.key} checked={value === k.key} onChange={() => onChange(k.key)}
                className="peer sr-only" data-testid={`sys-co-kind-${k.key}`} aria-invalid={err ? true : undefined} />
              <span className="flex h-full flex-col gap-0.5 rounded-lg border border-slate-200 p-3 text-sm hover:border-slate-300 peer-checked:border-brand-600 peer-checked:bg-brand-50 peer-checked:ring-1 peer-checked:ring-brand-600 peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500">
                <span className="flex items-center gap-2 font-medium text-slate-900"><Icon size={16} className="shrink-0 text-brand-600" aria-hidden="true" /> {k.label}</span>
                {k.description && <span className="text-xs text-slate-500">{k.description}</span>}
              </span>
            </label>
          )
        })}
      </div>
      <FieldError id="co-kind-error" text={err} />
    </fieldset>
  )
}

// A switch per module, set from the kind's preset; "Changed" where the root differs from it
function FeatureSwitches({ modules, preset, off, onToggle, onReset, err }) {
  const differs = (key) => preset.includes(key) !== off.includes(key)
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3" aria-describedby={err ? 'co-modules-error' : undefined} data-testid="sys-co-features">
      <legend className="px-1 text-xs font-semibold text-slate-600">Features</legend>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <p className="min-w-0 flex-1 text-xs text-slate-500">Set by the kind of company. A feature switched off leaves the menu, and its pages are refused.</p>
        {modules.some((m) => differs(m.key)) && (
          <button type="button" className="min-h-11 text-xs font-medium text-brand-700 hover:underline" onClick={onReset} data-testid="sys-co-features-reset">Use the Preset</button>
        )}
      </div>
      <ul className="divide-y divide-slate-100">
        {modules.map((m) => {
          const on = !off.includes(m.key)
          const pages = modulePages(m.key)
          return (
            <li key={m.key} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <p id={`co-mod-${m.key}`} className="text-sm font-medium text-slate-900">{m.label}
                  {differs(m.key) && <span className="ms-2 rounded-full bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-800" data-testid={`sys-co-mod-changed-${m.key}`}>Changed</span>}</p>
                {pages.length > 0 && <p id={`co-mod-${m.key}-pages`} className="text-xs text-slate-500 [overflow-wrap:anywhere]">{pages.join(' · ')}</p>}
              </div>
              <Switch on={on} labelledBy={`co-mod-${m.key}`} describedBy={pages.length ? `co-mod-${m.key}-pages` : undefined}
                onClick={() => onToggle(m.key)} testid={`sys-co-mod-${m.key}`} />
            </li>
          )
        })}
      </ul>
      <FieldError id="co-modules-error" text={err} />
    </fieldset>
  )
}

// An on / off switch: 44 px to touch, the knob flips sides in RTL
export function Switch({ on, labelledBy, describedBy, onClick, testid, label }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-labelledby={labelledBy} aria-describedby={describedBy} aria-label={label}
      onClick={onClick} data-testid={testid}
      className="group inline-flex h-11 w-14 shrink-0 items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
      <span className={`relative inline-flex h-7 w-12 items-center rounded-full transition motion-reduce:transition-none ${on ? 'bg-brand-600' : 'bg-slate-300'}`}>
        <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition motion-reduce:transition-none ${on ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
      </span>
    </button>
  )
}

const limitNum = (v) => (/^\d+$/.test(String(v).trim()) ? Number(String(v).trim()) : null)

// 56 C: blank = no limit; today's use against the typed number, and a note when it is below today's count
function LimitFields({ usage, values, onChange, errors }) {
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3" data-testid="sys-co-limits">
      <legend className="px-1 text-xs font-semibold text-slate-600">Limits</legend>
      <p className="text-xs text-slate-500">Blank means no limit. Adding past a limit is refused.</p>
      <ul className="divide-y divide-slate-100">
        {LIMITS.map(({ key, label, max }) => {
          const id = `co-limit-${key}`
          const used = usage?.[key]?.used ?? 0
          const limit = limitNum(values[key])
          const st = limitState(used, limit)
          const [word, tone] = LIMIT_TONE[st] || ['', 'text-slate-500']
          const describedBy = [`${id}-use`, st === 'over' && `${id}-below`, errors[key] && `${id}-error`].filter(Boolean).join(' ')
          return (
            <li key={key} className="py-2">
              <div className="flex items-center gap-3">
                <div className="min-w-0 flex-1">
                  <label htmlFor={id} className="block text-sm font-medium text-slate-900">{label}</label>
                  <p id={`${id}-use`} className={`text-xs tabular-nums ${tone}`} data-testid={`limit-use-${key}`}>
                    {limit ? `${used} / ${limit} used` : `${used} used`}{word && ` · ${word}`}</p>
                </div>
                <input id={id} type="text" inputMode="numeric" autoComplete="off" dir="ltr" maxLength={String(max).length + 2}
                  className="input w-28 shrink-0 min-h-11 sm:min-h-0" placeholder="No Limit" value={values[key]}
                  onChange={(e) => onChange(key, e.target.value)} aria-invalid={errors[key] ? true : undefined} aria-describedby={describedBy}
                  data-testid={`limit-${key}`} />
              </div>
              {st === 'over' && (
                <p id={`${id}-below`} className="mt-1 text-xs text-amber-800" data-testid={`limit-below-${key}`}>
                  Below today's count: nobody is removed, but new ones are refused until it is raised.</p>
              )}
              <FieldError id={`${id}-error`} text={errors[key]} />
            </li>
          )
        })}
      </ul>
    </fieldset>
  )
}

const trimUrl = (u) => (u || '').trim().replace(/\/+$/, '')

// 60 B: only what changed; a new address sends the model again (the server starts a new server's settings afresh)
function aiChanges(ai0, ai) {
  if (!ai0) return {}
  const srv = ai0.server
  const body = {}
  if (ai.changes !== ai0.changes) body.changes = ai.changes
  if (ai.pay !== ai0.pay) body.pay = ai.pay
  const url = trimUrl(ai.url)
  const newUrl = url !== (srv?.url || '')
  if (newUrl) body.url = url
  if (url) {
    if (ai.key) body.api_key = ai.key
    else if (ai.clearKey && !newUrl) body.api_key = ''
    if (newUrl || ai.model.trim() !== (srv?.model || '')) body.model = ai.model.trim()
  }
  return body
}

// The AI save's errors under its fields: 422 by field, a 400 about the address or the model under that field
function aiErrors(e, fallback) {
  const x = split(e, ['url', 'api_key', 'model', 'changes', 'pay'], fallback)
  const fields = Object.fromEntries(Object.entries(x.fields).map(([k, v]) => [`ai_${k}`, v]))
  const d = e?.response?.status === 400 ? msg(e, '') : ''
  if (!Object.keys(fields).length && d) {
    if (/address/i.test(d)) fields.ai_url = d
    else if (/model/i.test(d)) fields.ai_model = d
  }
  return { fields, text: Object.keys(fields).length ? '' : x.text }
}

const AI_SWITCHES = [
  { key: 'changes', label: 'Allow Changes', text: "The assistant may offer changes; each still waits for the person's Approve. Off: it only reads." },
  { key: 'pay', label: 'Pay Questions', text: "Salary, payslips, tax, advances, claims and payroll. Off: the assistant doesn't answer about pay." },
]

// 60 B: what the company's assistant may do, and its own AI server (blank: the one in Settings); Check tests what is saved
function AiFields({ company, values, set, errors, changed }) {
  const srv = company.ai.server
  const url = trimUrl(values.url)
  const newUrl = url !== (srv?.url || '')
  const [test, setTest] = useState(null)
  const where = (own) => (own ? "the company's own AI server" : 'the central AI server in Settings')
  const check = useMutation({
    mutationFn: () => sys.post(`/api/system/companies/${company.id}/ai/test`).then((r) => r.data),
    onSuccess: (r) => setTest({ ok: r.ok, text: r.ok ? `Answers with ${r.model}${r.auto ? ' (Auto)' : ''}, on ${where(r.own)}.` : `${r.error || 'Not answering'} (${where(r.own)})` }),
    onError: (e) => setTest({ ok: false, text: msg(e, 'Could not check the AI server') }),
  })
  return (
    <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3" data-testid="sys-co-ai">
      <legend className="px-1 text-xs font-semibold text-slate-600">AI Assistant</legend>
      <p className="text-xs text-slate-500">Whether the assistant is on, and for whom, comes from the company's setup.</p>
      <ul className="divide-y divide-slate-100">
        {AI_SWITCHES.map(({ key, label, text }) => (
          <li key={key} className="flex items-center gap-3 py-2">
            <div className="min-w-0 flex-1">
              <p id={`co-ai-${key}`} className="text-sm font-medium text-slate-900">{label}</p>
              <p id={`co-ai-${key}-text`} className="text-xs text-slate-500">{text}</p>
            </div>
            <Switch on={values[key]} labelledBy={`co-ai-${key}`} describedBy={`co-ai-${key}-text`} onClick={() => set(key, !values[key])} testid={`sys-co-ai-${key}`} />
          </li>
        ))}
      </ul>
      <div className="space-y-3 border-t border-slate-100 pt-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-medium text-slate-900">Own AI Server <span className="font-normal text-slate-500">(Optional)</span></h3>
          <span className="chip bg-slate-100 text-slate-700" data-testid="sys-co-ai-source">{srv ? 'Own Server' : 'Central Server'}</span>
        </div>
        <Field id="co-ai-url" label="Address" err={errors.ai_url} hint="Leave the address blank to use the AI server in Settings.">
          <input id="co-ai-url" className="input min-h-11 font-mono text-xs sm:min-h-0" dir="ltr" inputMode="url" autoComplete="off" spellCheck={false} maxLength={300}
            value={values.url} onChange={(e) => set('url', e.target.value)} placeholder="https://ollama.example.com" data-testid="sys-co-ai-url" {...invalidProps('co-ai-url', errors.ai_url)} />
        </Field>
        {srv && (url ? (
          <button type="button" className="min-h-11 text-xs font-medium text-brand-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:min-h-0"
            onClick={() => set('url', '')} data-testid="sys-co-ai-central">Use the Central Server</button>
        ) : (
          <div className="flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800" data-testid="sys-co-ai-going-central">
            <span className="min-w-0 flex-1">When you save, the company goes back to the central AI server; its own key and model are removed.</span>
            <button type="button" className="min-h-11 font-medium underline sm:min-h-0" onClick={() => set('url', srv.url)}>Keep the Own Server</button>
          </div>
        ))}
        {url && (
          <div className="grid gap-3 md:grid-cols-2">
            <SecretInput id="co-ai-key" label="API Key" saved={!!srv?.api_key_set && !newUrl} hint={srv?.api_key_hint} value={values.key} testid="sys-co-ai-key"
              onChange={(v) => set('key', v)} err={errors.ai_api_key} keepText="Blank keeps the saved key"
              clearing={values.clearKey} onClear={() => { set('clearKey', !values.clearKey); set('key', '') }} />
            <Field id="co-ai-model" label="Model" err={errors.ai_model} hint="Blank: Auto, the largest model on that server that can chat and use tools.">
              <input id="co-ai-model" className="input min-h-11 font-mono text-xs sm:min-h-0" dir="ltr" autoComplete="off" spellCheck={false} maxLength={200}
                value={values.model} onChange={(e) => set('model', e.target.value)} placeholder="Auto" data-testid="sys-co-ai-model" {...invalidProps('co-ai-model', errors.ai_model)} />
            </Field>
          </div>
        )}
        {url && newUrl && srv?.api_key_set && !values.key && (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800" data-testid="sys-co-ai-key-dropped">A new address clears the saved key: type the key again if that server needs one.</p>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => check.mutate()} disabled={check.isPending} data-testid="sys-co-ai-check">
          {check.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <PlugZap size={15} aria-hidden="true" />} {check.isPending ? 'Checking…' : 'Check'}
        </button>
        <TestResult r={test} testid="sys-co-ai-test" />
      </div>
      {changed && <p className="text-xs text-slate-500" data-testid="sys-co-ai-check-saved">Check tests the saved settings: save first to check your changes.</p>}
    </fieldset>
  )
}

function CompanyForm({ initial, countries, onClose, onCreated, onSetup }) {
  const qc = useQueryClient()
  const edit = !!initial
  const legacy = edit && !setUp(initial)        // 50 E kind and features until the setup is done
  const kindsQ = useKinds()
  const kd = legacy ? kindsQ.data : null
  const catQ = useProfileCatalog()
  const [f, setF] = useState(initial ? {
    name: initial.name, legal_name: initial.legal_name || '', address: initial.address || '', weekend_days: initial.weekend_days || [],
    registration: Object.entries(initial.registration || {}).map(([k, v]) => `${k}: ${v}`).join('\n'),
    pay_mode: initial.pay_mode || 'attendance', go_live: initial.go_live || '', needs_check_pay: initial.needs_check_pay || 'paid',
    kind: initial.kind || 'all', modules_off: initial.modules_off || [],    // a company from before 50 E: All Features
  } : { name: '', legal_name: '', country: 'IN', address: '', weekend_days: null, registration: '' })
  const weekend = f.weekend_days ?? countries.find((c) => c.code === f.country)?.weekend ?? []
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const toggleDay = (d) => set('weekend_days', weekend.includes(d) ? weekend.filter((x) => x !== d) : [...weekend, d].sort())
  const preset = kd?.presets?.[f.kind] || []
  const pickKind = (k) => {
    setF((x) => ({ ...x, kind: k, modules_off: [...(kd?.presets?.[k] || [])] }))
    setDirty(true)
    setErrors((x) => ({ ...x, kind: '', modules_off: '' }))
  }
  const toggleModule = (k) => set('modules_off', f.modules_off.includes(k) ? f.modules_off.filter((x) => x !== k) : [...f.modules_off, k])
  const usage = edit ? initial.limits : null
  const [lim, setLim] = useState(() => Object.fromEntries(LIMITS.map(({ key }) => [key, String(usage?.[key]?.limit ?? '')])))
  const setLimit = (k, v) => { setLim((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const limitBody = Object.fromEntries(LIMITS.map(({ key }) => [key, limitNum(lim[key])]))
  const limitsChanged = !!usage && LIMITS.some(({ key }) => limitBody[key] !== (usage[key]?.limit ?? null))
  const ai0 = edit ? initial.ai || null : null
  const [ai, setAi] = useState(() => ({
    changes: ai0?.changes ?? true, pay: ai0?.pay ?? true, url: ai0?.server?.url || '', key: '', clearKey: false, model: ai0?.server?.model || '',
  }))
  const setAiField = (k, v) => { setAi((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [`ai_${k === 'key' || k === 'clearKey' ? 'api_key' : k}`]: '' })) }
  const aiBody = aiChanges(ai0, ai)
  const aiChanged = Object.keys(aiBody).length > 0
  const save = useMutation({
    mutationFn: async () => {
      const registration = Object.fromEntries(f.registration.split('\n').map((l) => l.split(':'))
        .map(([k, ...v]) => [k.trim(), v.join(':').trim()]).filter(([k]) => k))
      const body = { name: f.name.trim(), legal_name: f.legal_name.trim() || null, address: f.address.trim() || null, weekend_days: weekend, registration }
      if (!edit) return sys.post('/api/system/companies', { ...body, country: f.country })
      const r = await sys.put(`/api/system/companies/${initial.id}`, {
        ...body, pay_mode: f.pay_mode, go_live: f.go_live || null, needs_check_pay: f.needs_check_pay,
        ...(legacy && kd ? { kind: f.kind, modules_off: f.modules_off } : {}),
      })
      if (limitsChanged) await sys.put(`/api/system/companies/${initial.id}/limits`, limitBody).catch((err) => { err.limitsOnly = true; throw err })
      if (aiChanged) await sys.put(`/api/system/companies/${initial.id}/ai`, aiBody).catch((err) => { err.aiOnly = true; throw err })
      return r
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      if (edit) { toast.success('Company saved'); onClose(); return }
      toast.success('Company added. Now choose what it needs.')
      onCreated(r.data)
    },
    onError: (e) => {
      // the details went through and only the limits (or the AI) did not: say so, and show the saved details
      const part = e.limitsOnly ? 'the limits' : e.aiOnly ? 'the AI Assistant settings' : ''
      if (part) qc.invalidateQueries({ queryKey: ['sys'] })
      const fallback = part ? `The other details are saved, but not ${part}` : 'Could not save the company'
      const x = e.aiOnly ? aiErrors(e, fallback)
        : split(e, ['name', 'legal_name', 'country', 'address', 'weekend_days', 'registration', 'kind', 'modules_off', 'pay_mode', ...LIMITS.map((l) => l.key)], fallback)
      setErrors(x.fields); setFormErr(part ? `${fallback}.${x.text && x.text !== fallback ? ` ${x.text}` : ''}` : x.text)
      toast.error(msg(e, fallback)); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: NAME, legal_name: { max: 200 }, address: { max: 500 } })
    if (legacy && kd && !f.kind) errs.kind = 'Choose what kind of company this is'
    if (weekend.length > 3) errs.weekend_days = 'Up to 3 weekend days'
    const aiUrl = trimUrl(ai.url)
    if (ai0 && aiUrl && !/^https?:\/\/\S+$/i.test(aiUrl)) errs.ai_url = 'The address must start with http:// or https://'
    if (usage) {
      for (const { key, max } of LIMITS) {
        const v = lim[key].trim()
        if (v && limitNum(v) === null) errs[key] = 'A whole number, or blank for no limit'
        else if (v && (limitNum(v) < 1 || limitNum(v) > max)) errs[key] = `From 1 to ${max.toLocaleString('en-IN')}, or blank for no limit`
      }
    }
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const openSetup = () => { if (confirmDiscard(dirty)) onSetup(initial) }
  return (
    <SysModal title={edit ? 'Edit Company' : 'Add Company'} onClose={close} testid="sys-co-dialog">
      <form className="space-y-3" onSubmit={submit} noValidate>
        <Field id="co-name" label="Name" req err={errors.name}>
          <input id="co-name" className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. ABC India" data-testid="sys-co-name" {...invalidProps('co-name', errors.name)} />
        </Field>
        <Field id="co-legal" label="Legal Name" err={errors.legal_name}>
          <input id="co-legal" className="input" maxLength={200} value={f.legal_name} onChange={(e) => set('legal_name', e.target.value)} placeholder="e.g. ABC Industries Pvt Ltd" {...invalidProps('co-legal', errors.legal_name)} />
        </Field>
        {!edit && (
          <Field id="co-country" label="Country" req err={errors.country} hint="Sets the currency, timezone, weekend and payroll rules. HR can adjust the rules later.">
            <select id="co-country" className="input" value={f.country} onChange={(e) => set('country', e.target.value)} data-testid="sys-co-country" {...invalidProps('co-country', errors.country)}>
              {countries.map((c) => <option key={c.code} value={c.code}>{c.name} ({c.currency})</option>)}
            </select>
          </Field>
        )}
        {!edit && <p className="rounded-lg bg-brand-50 px-3 py-2 text-xs text-brand-800" data-testid="sys-co-next-setup">After you save, a short checklist asks what the company needs (factory or office, states, languages, pay) and sets its menu.</p>}
        {legacy && kindsQ.isLoading && <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading the kinds of company…</p>}
        {legacy && kindsQ.isError && <LoadError error={kindsQ.error} onRetry={kindsQ.refetch} fallback="Could not load the kinds of company" compact />}
        {kd && <KindChoice kinds={kd.kinds || []} value={f.kind} onChange={pickKind} err={errors.kind} />}
        {kd && f.kind && (
          <FeatureSwitches modules={kd.modules || []} preset={preset} off={f.modules_off} onToggle={toggleModule}
            onReset={() => set('modules_off', [...preset])} err={errors.modules_off} />
        )}
        {legacy && 'setup_done' in initial && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
            <span className="min-w-0 flex-1">The setup checklist replaces the kind and features above once it is done.</span>
            <button type="button" className="btn-secondary min-h-11 text-xs" onClick={openSetup} data-testid="sys-co-open-setup">Complete Setup</button>
          </div>
        )}
        {edit && setUp(initial) && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700" data-testid="sys-co-setup-note">
            <span className="min-w-0 flex-1">Kind, features, languages and sign-in come from the setup{initial.profile_preset ? <> (<b className="font-medium">{presetLabel(catQ.data, initial.profile_preset)}</b>)</> : null}.</span>
            <button type="button" className="btn-secondary min-h-11" onClick={openSetup} data-testid="sys-co-open-setup"><SlidersHorizontal size={15} aria-hidden="true" /> Edit Setup</button>
          </div>
        )}
        <Field id="co-address" label="Address" err={errors.address}>
          <textarea id="co-address" className="input" rows={2} maxLength={500} value={f.address} onChange={(e) => set('address', e.target.value)} {...invalidProps('co-address', errors.address)} />
        </Field>
        <div>
          <span className="label" id="co-weekend-label">Weekend</span>
          <div className="flex flex-wrap gap-1" role="group" aria-labelledby="co-weekend-label">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d, i) => (
              <button type="button" key={d} aria-pressed={weekend.includes(i)} onClick={() => toggleDay(i)} data-testid={`sys-co-wk-${i}`}
                className={`min-h-11 min-w-11 px-2.5 rounded-md text-xs border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 ${weekend.includes(i) ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 text-slate-600'}`}>{d}</button>
            ))}
          </div>
          <FieldError id="co-weekend-error" text={errors.weekend_days} />
        </div>
        <Field id="co-reg" label="Registration Numbers" err={errors.registration} hint='One per line, e.g. "PAN: ABCDE1234F", "TAN: BLRA12345B"'>
          <textarea id="co-reg" className="input font-mono text-xs" rows={2} dir="ltr" value={f.registration} onChange={(e) => set('registration', e.target.value)} {...invalidProps('co-reg', errors.registration)} />
        </Field>
        {edit && <OfficeSettings form={f} set={set} idPrefix="sys-co" />}
        {usage && <LimitFields usage={usage} values={lim} onChange={setLimit} errors={errors} />}
        {ai0 && <AiFields company={initial} values={ai} set={setAiField} errors={errors} changed={aiChanged} />}
        <FieldError id="co-pay-error" text={errors.pay_mode} />
        <FormError text={formErr} testid="sys-co-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="sys-co-save">{save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : edit ? 'Save' : 'Save and Continue'}</button>
        </div>
      </form>
    </SysModal>
  )
}

export default function Companies({ onSetup }) {
  const qc = useQueryClient()
  const q = useCompanies()
  const rows = q.data || []
  const { data: countries = [] } = useQuery({ queryKey: ['sys', 'countries'], queryFn: () => sys.get('/api/system/countries').then((r) => r.data) })
  const { data: kd } = useKinds()
  const { data: cat } = useProfileCatalog()
  const moduleName = (k) => kd?.modules?.find((m) => m.key === k)?.label || k
  const [form, setForm] = useState(null)       // 'new' | company
  const [asking, setAsking] = useState(null)   // the company to turn off
  const toggle = useMutation({
    mutationFn: (c) => sys.put(`/api/system/companies/${c.id}`, { is_active: !c.is_active }).then(() => c),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ['sys'] }); setAsking(null); toast.success(`${c.is_active ? 'Turned off' : 'Turned on'}: ${c.name}`) },
    onError: (e) => { setAsking(null); toast.error(msg(e, 'Could not change the company')) },
  })
  const power = (c) => (c.is_active ? setAsking(c) : toggle.mutate(c))
  const waiting = rows.filter((c) => c.setup_done === null).length
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 flex-1 text-sm text-slate-600">Each company is a legal entity: its own country, currency and payroll rules.</p>
        <button type="button" className="btn-primary min-h-11" onClick={() => setForm('new')} data-testid="sys-add-company"><Plus size={15} aria-hidden="true" /> Add Company</button>
      </div>
      {waiting > 0 && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800" role="status" data-testid="sys-setup-waiting">
          {waiting === 1 ? '1 company still shows every page.' : `${waiting} companies still show every page.`} Complete their setup so people see only what they use.</p>
      )}
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the companies" testId="sys-companies-error" /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[640px]" data-testid="sys-companies">
            <thead className="table-head text-start"><tr>
              <th className="px-3 py-2 text-start">Company</th><th className="px-3 py-2 text-start">Country</th><th className="px-3 py-2 text-start">Currency</th>
              <th className="px-3 py-2 text-start">Sites</th><th className="px-3 py-2 text-start">Admins</th><th className="px-3 py-2 text-start">Status</th><th className="px-3 py-2"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.isLoading && <SkeletonRows cols={7} />}
              {!q.isLoading && !rows.length && <tr><td colSpan={7}><EmptyState icon={Building2} title="No Companies Yet" text="Add the first company: its country sets the currency and payroll rules." compact testid="sys-companies-empty" /></td></tr>}
              {rows.map((c) => (
                <tr key={c.id} data-testid={`sys-co-row-${c.id}`}>
                  <td className="px-3 py-2 max-w-[18rem]">
                    <p className="font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{c.name}</bdi>{c.is_default && <span className="ms-2 text-xs text-slate-500">default</span>}</p>
                    {c.legal_name && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{c.legal_name}</p>}
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      {kd && !(setUp(c) && c.profile_preset && !c.modules_off?.length) && <span className="chip bg-brand-50 text-brand-700" data-testid={`sys-co-kind-chip-${c.id}`}
                        title={c.modules_off?.length ? `Off: ${c.modules_off.map(moduleName).join(', ')}` : 'Every feature on'}>
                        {setUp(c) && c.profile_preset ? `${c.modules_off?.length || 0} off` : <>{kindLabel(kd, c.kind)}{c.modules_off?.length ? ` · ${c.modules_off.length} off` : ''}</>}</span>}
                      {c.setup_done === null && (
                        <button type="button" onClick={() => onSetup(c)} data-testid={`sys-co-setup-${c.id}`}
                          className="chip min-h-11 sm:min-h-8 bg-amber-50 text-amber-800 ring-amber-600/30 hover:bg-amber-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-600">
                          Complete Setup <ArrowRight size={12} className="rtl:rotate-180" aria-hidden="true" /></button>
                      )}
                      {setUp(c) && c.profile_preset && <span className="chip bg-slate-100 text-slate-700" title={`Set up on ${c.setup_done.slice(0, 10)}`} data-testid={`sys-co-preset-${c.id}`}>{presetLabel(cat, c.profile_preset)}</span>}
                    </div>
                  </td>
                  <td className="px-3 py-2">{c.country_name}</td><td className="px-3 py-2">{c.currency}</td>
                  <td className="px-3 py-2">{c.factories}</td><td className="px-3 py-2">{c.admins}</td>
                  <td className="px-3 py-2"><Status s={c.is_active ? 'active' : 'inactive'} /></td>
                  <td className="px-3 py-2 text-end whitespace-nowrap">
                    {setUp(c) && <IconBtn label={`Edit Setup of ${c.name}`} title="Edit Setup" onClick={() => onSetup(c)} testid={`sys-co-edit-setup-${c.id}`}><SlidersHorizontal size={16} aria-hidden="true" /></IconBtn>}
                    <IconBtn label={`Edit ${c.name}`} title="Edit" onClick={() => setForm(c)}><Pencil size={16} aria-hidden="true" /></IconBtn>
                    {!c.is_default && <IconBtn label={`${c.is_active ? 'Turn off' : 'Turn on'} ${c.name}`} title={c.is_active ? 'Turn Off' : 'Turn On'}
                      onClick={() => power(c)} testid={`sys-co-power-${c.id}`}><Power size={16} aria-hidden="true" /></IconBtn>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {form && <CompanyForm initial={form === 'new' ? null : form} countries={countries} onClose={() => setForm(null)}
        onCreated={(c) => { setForm(null); onSetup(c) }} onSetup={(c) => { setForm(null); onSetup(c) }} />}
      {asking && (
        <OffConfirm title={`Turn Off ${asking.name}?`} busy={toggle.isPending} onConfirm={() => toggle.mutate(asking)} onClose={() => setAsking(null)}>
          <p><b className="font-medium"><bdi>{asking.name}</bdi></b> leaves the companies HR can choose. It can be turned off only when no active people or sites are in it.</p>
          <p>Nothing is deleted. You can turn it on again here.</p>
        </OffConfirm>
      )}
    </section>
  )
}
