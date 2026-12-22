// 53 S1: the company setup checklist. One step per screen; a preset fills every answer, the root changes what differs
import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { ArrowLeft, ArrowRight, Briefcase, Building2, Factory, Globe, HardHat, LayoutGrid, Laptop, Loader2, Save, Store } from 'lucide-react'
import sys from '../../services/systemApi'
import { fieldErrors } from '../../services/errors'
import { confirmDiscard, focusFirstError } from '../../services/validate'
import { FieldError } from '../../components/journeyCommon'
import { FormError } from '../../components/expenseCommon'
import EmptyState from '../../components/EmptyState'
import LoadError from '../../components/LoadError'
import { msg, useCompanies, useProfileCatalog } from '../../components/system/sysCommon'
import { Question, SetupReview } from './SetupParts'

const GROUPS = [
  ['company', 'Company', 'What it is, how big, how many sites.', ['kind', 'size', 'sites']],
  ['country', 'Country & Rules', 'Indian states set minimum wage, PT and LWF rules.', ['states']],
  ['work', 'Work & Attendance', 'Who works here and how attendance is taken.', ['workforce', 'attendance', 'shifts', 'overtime']],
  ['pay', 'Pay', 'How salary is worked out.', ['pay', 'expenses']],
  ['people', 'People', 'The HR tools people use.', ['people', 'performance', 'approvals']],
  ['lang', 'Languages & Sign-in', 'What people read and how they sign in.', ['languages', 'language', 'signin']],
  ['ai', 'AI', 'Who may use the AI Assistant.', ['ai']],
]
const START = { key: 'start', title: 'Start', text: 'Pick the closest match. It fills every answer; you change only what differs.' }
const REVIEW = { key: 'review', title: 'Review', text: 'What each person will see. Save when it looks right; nothing is deleted.' }
const NEED_ONE = { attendance: 'Choose at least one way to take attendance', signin: 'Choose at least one way to sign in', states: 'Choose the state of at least one site' }
const PRESET_ICON = { small_office: Building2, office_firm: Briefcase, it: Laptop, factory_in: Factory, gulf: Globe, retail: Store, construction: HardHat, all: LayoutGrid }
const GULF = ['AE', 'SA', 'QA', 'OM', 'KW', 'BH']
const KIND_PRESET = { factory: 'factory_in', it: 'it', office: 'office_firm', firm: 'office_firm', retail: 'retail', construction: 'construction' }

function buildSteps(questions, india) {
  const have = new Set(questions.map((q) => q.key))
  const used = new Set()
  const steps = [START]
  for (const [key, title, text, keys] of GROUPS) {
    keys.forEach((k) => used.add(k))
    const list = keys.filter((k) => have.has(k))
    if (key === 'country' && !india) continue
    if (list.length) steps.push({ key, title, text, questions: list })
  }
  const rest = questions.map((q) => q.key).filter((k) => !used.has(k))
  if (rest.length) steps.push({ key: 'more', title: 'More', text: 'A few more answers.', questions: rest })
  return [...steps, REVIEW]
}

function suggested(company, presets) {
  const has = (k) => presets.some((p) => p.key === k)
  if (GULF.includes(company.country) && has('gulf')) return 'gulf'
  const k = KIND_PRESET[company.kind]
  return has(k) ? k : null
}

function Wizard({ company, cat, initial, onClose }) {
  const qc = useQueryClient()
  const india = company.country === 'IN'
  const questions = useMemo(() => Object.fromEntries((cat.questions || []).map((q) => [q.key, q])), [cat])
  const steps = useMemo(() => buildSteps(cat.questions || [], india), [cat, india])
  const [p, setP] = useState(initial?.profile || null)
  const [on, setOn] = useState(initial?.on || [])
  const [off, setOff] = useState(initial?.off || [])
  const [at, setAt] = useState(initial?.profile ? steps.length - 1 : 0)     // Edit Setup opens on Review
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const [refilled, setRefilled] = useState('')
  const head = useRef(null)
  const first = useRef(true)
  const step = steps[at]
  const hint = suggested(company, cat.presets || [])

  useEffect(() => {
    if (first.current) { first.current = false; head.current?.focus({ preventScroll: true }); return }
    if (Object.values(errors).some(Boolean)) return      // focusFirstError shows the problem instead
    window.scrollTo({ top: 0 })
    head.current?.focus({ preventScroll: true })
  }, [at])

  const pickPreset = (key) => {
    const pr = cat.presets.find((x) => x.key === key)
    const langs = [...new Set(['en', ...(pr.profile.languages || [])])]
    setRefilled(p && p.preset !== key ? pr.label : '')
    setP({ ...pr.profile, preset: key, languages: langs, ...(india ? {} : { states: [] }) })
    setOn([]); setOff([]); setDirty(true); setErrors({})
  }
  const answer = (k, v) => {
    setP((x) => {
      const next = { ...x, [k]: v }
      if (k === 'languages') {
        next.languages = [...new Set(['en', ...v])]
        if (!next.languages.includes(next.language)) next.language = 'en'
      }
      return next
    })
    setDirty(true); setRefilled(''); setErrors((x) => ({ ...x, [k]: '' }))
  }
  const toggleModule = (k, isOn) => {
    if (on.includes(k)) setOn(on.filter((x) => x !== k))
    else if (off.includes(k)) setOff(off.filter((x) => x !== k))
    else if (isOn) setOff([...off, k])
    else setOn([...on, k])
    setDirty(true)
  }

  const check = (s) => {
    const errs = {}
    if (s.key === 'start' && !p) errs.preset = 'Choose a starting point'
    for (const k of s.questions || []) {
      const q = questions[k]
      const v = p?.[k]
      if (q.type === 'one' && (v == null || v === '')) errs[k] = 'Choose one answer'
      if (q.type === 'bool' && typeof v !== 'boolean') errs[k] = 'Choose Yes or No'
      if (q.type === 'many' && NEED_ONE[k] && !(v || []).length) errs[k] = NEED_ONE[k]
    }
    return errs
  }
  const go = (i) => { setErrors({}); setFormErr(''); setAt(Math.max(0, Math.min(i, steps.length - 1))) }

  const save = useMutation({
    // the server also sets the salary mode when the pay answer changes
    mutationFn: () => sys.put(`/api/system/companies/${company.id}/profile`, { profile: p, on, off }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      toast.success(`Setup saved: ${company.name}`)
      onClose(true)
    },
    onError: (e) => {
      const fe = {}
      for (const [k, v] of Object.entries(fieldErrors(e))) {
        const key = k.replace(/^profile\./, '').split('.')[0]
        if (questions[key]) fe[key] = v
      }
      const i = steps.findIndex((s) => s.questions?.some((k) => fe[k]))
      if (i >= 0) { setAt(i); setErrors(fe); focusFirstError() } else setFormErr(msg(e, 'Could not save the setup'))
      toast.error(msg(e, 'Could not save the setup'))
    },
  })

  const next = (e) => {
    e.preventDefault()
    if (step.key === 'review') {
      const bad = steps.findIndex((s) => Object.keys(check(s)).length)
      if (bad >= 0) { setAt(bad); setErrors(check(steps[bad])); focusFirstError(); return }
      save.mutate()
      return
    }
    const errs = check(step)
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    go(at + 1)
  }
  const close = () => { if (confirmDiscard(dirty)) onClose(false) }
  const pct = Math.round((at / (steps.length - 1)) * 100)
  const done = !!initial?.profile

  return (
    <div className="mx-auto max-w-3xl space-y-4" data-testid="sys-setup">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <button type="button" onClick={close} className="-ms-2 inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2 text-sm text-slate-600 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" data-testid="sys-setup-back-list">
            <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Companies</button>
          <h1 className="page-title [overflow-wrap:anywhere]">{done ? 'Edit Setup' : 'Set Up'}: <bdi>{company.name}</bdi></h1>
          <p className="page-subtitle">{company.country_name || company.country}. Your answers decide which pages and menus its people see.</p>
        </div>
        <button type="button" className="btn-secondary min-h-11" onClick={close} data-testid="sys-setup-later">{done ? 'Cancel' : 'Finish Later'}</button>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2 text-xs text-slate-600">
          <span data-testid="sys-setup-stepno">Step {at + 1} of {steps.length} · {step.title}</span><span>{pct}%</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-slate-200" role="progressbar" aria-label="Setup progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
          <div className="h-full rounded-full bg-brand-600 transition-[width] motion-reduce:transition-none" style={{ width: `${pct}%` }} />
        </div>
        <ol className="hidden gap-1 overflow-x-auto pb-1 sm:flex scroll-thin" aria-label="Setup steps">
          {steps.map((s, i) => (
            <li key={s.key} className="shrink-0">
              <button type="button" onClick={() => go(i)} disabled={!p && i > 0} aria-current={i === at ? 'step' : undefined} data-testid={`sys-setup-step-${s.key}`}
                className={`min-h-9 rounded-full px-3 text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 disabled:cursor-not-allowed disabled:opacity-50 ${i === at ? 'bg-brand-600 text-white' : i < at ? 'bg-brand-50 text-brand-700 hover:bg-brand-100' : 'bg-white text-slate-600 ring-1 ring-inset ring-slate-200 hover:bg-slate-50'}`}>
                {s.title}</button>
            </li>
          ))}
        </ol>
      </div>

      <form className="card p-4 sm:p-6" onSubmit={next} noValidate>
        <div className="mb-4">
          <h2 ref={head} tabIndex={-1} className="section-title focus:outline-none" data-testid="sys-setup-title">{step.title}</h2>
          <p className="mt-0.5 text-sm text-slate-600">{step.text}</p>
        </div>

        {step.key === 'start' && (
          <fieldset className="space-y-2" data-testid="sys-setup-presets">
            <legend className="sr-only">Starting Point</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {(cat.presets || []).map((pr, i) => {
                const Icon = PRESET_ICON[pr.key] || Building2
                const checked = p?.preset === pr.key
                return (
                  <label key={pr.key} className="relative block cursor-pointer">
                    <input type="radio" name="sys-preset" className="peer sr-only" checked={checked} onChange={() => pickPreset(pr.key)}
                      data-testid={`sys-preset-${pr.key}`} aria-invalid={errors.preset && i === 0 ? true : undefined} aria-describedby={errors.preset ? 'sys-preset-error' : undefined} />
                    <span className="flex h-full min-h-11 items-start gap-3 rounded-lg border border-slate-200 bg-white p-3 text-sm hover:border-slate-300 peer-checked:border-brand-600 peer-checked:bg-brand-50 peer-checked:ring-1 peer-checked:ring-brand-600 peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500">
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-700" aria-hidden="true"><Icon size={18} /></span>
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-1.5 font-medium text-slate-900">{pr.label}
                          {pr.key === hint && <span className="chip bg-emerald-50 text-emerald-700">Suggested</span>}</span>
                        {pr.description && <span className="mt-0.5 block text-xs text-slate-500">{pr.description}</span>}
                      </span>
                    </span>
                  </label>
                )
              })}
            </div>
            <FieldError id="sys-preset-error" text={errors.preset} />
            {refilled && <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600" role="status">Every answer now comes from {refilled}. Change what differs in the next steps.</p>}
          </fieldset>
        )}

        {step.questions && p && (
          <div className="space-y-6">
            {step.questions.map((k) => (
              <Question key={k} q={questions[k]} cat={cat} profile={p} value={p[k]} onChange={(v) => answer(k, v)} err={errors[k]}
                locked={k === 'languages' ? ['en'] : []} />
            ))}
            {step.key === 'lang' && <p className="text-xs text-slate-500">English is always offered.</p>}
          </div>
        )}

        {step.key === 'review' && p && (
          <SetupReview company={company} cat={cat} profile={p} on={on} off={off} onToggle={toggleModule}
            onReset={() => { setOn([]); setOff([]); setDirty(true) }} steps={steps} goTo={go} questions={questions} />
        )}

        <FormError text={formErr} testid="sys-setup-error" />

        <div className="sticky bottom-0 -mx-4 -mb-4 mt-6 flex items-center justify-between gap-2 rounded-b-[14px] border-t border-slate-100 bg-white px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:-mx-6 sm:-mb-6 sm:px-6">
          {at > 0
            ? <button type="button" className="btn-secondary min-h-11" onClick={() => go(at - 1)} data-testid="sys-setup-prev"><ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Back</button>
            : <span />}
          {step.key === 'review'
            ? <button type="submit" className="btn-primary min-h-11" disabled={save.isPending} data-testid="sys-setup-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Setup'}</button>
            : <button type="submit" className="btn-primary min-h-11" data-testid="sys-setup-next">
              {steps[at + 1]?.key === 'review' ? 'Review' : 'Next'} <ArrowRight size={15} className="rtl:rotate-180" aria-hidden="true" /></button>}
        </div>
      </form>
    </div>
  )
}

export default function CompanySetup({ companyId, onClose }) {
  const companies = useCompanies()
  const cat = useProfileCatalog()
  const prof = useQuery({
    queryKey: ['sys', 'profile', String(companyId)],
    queryFn: () => sys.get(`/api/system/companies/${companyId}/profile`).then((r) => r.data),
    gcTime: 0,
  })
  const company = companies.data?.find((c) => String(c.id) === String(companyId))
  const failed = [companies, cat, prof].find((x) => x.isError)
  if (failed) {
    return (
      <div className="mx-auto max-w-3xl space-y-3" data-testid="sys-setup">
        <LoadError error={failed.error} onRetry={failed.refetch} retrying={failed.isFetching} fallback="Could not load the setup" testId="sys-setup-load-error" />
        <button type="button" className="btn-secondary min-h-11" onClick={() => onClose(false)}><ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Back to Companies</button>
      </div>
    )
  }
  if (companies.isLoading || cat.isLoading || prof.isLoading) {
    return <p className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500" role="status" data-testid="sys-setup-loading"><Loader2 size={16} className="animate-spin" aria-hidden="true" /> Loading the setup…</p>
  }
  if (!company) {
    return (
      <div className="card mx-auto max-w-3xl">
        <EmptyState icon={Building2} title="Company Not Found" text="It may have been removed. Go back to the list." testid="sys-setup-missing"
          action={<button type="button" className="btn-secondary min-h-11" onClick={() => onClose(false)}>Back to Companies</button>} />
      </div>
    )
  }
  return <Wizard key={company.id} company={company} cat={cat.data} initial={prof.data} onClose={onClose} />
}
