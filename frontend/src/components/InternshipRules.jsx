/* Internships (Organisation → Internships, HR).
 *   Per company: which deductions apply to a stipend, and the interns' casual leave a month.
 *   Per site: the apprentice seats (workforce, apprentices, the allowed band), the quota % and the stipend floors. */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { GraduationCap, Hammer, Info, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { choiceLabel } from './journeyCommon'
import { pill } from './ProbationCard'
import EmptyState from './EmptyState'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { splitErrors, FormError } from './expenseCommon'

const TOGGLES = [
  ['stipend_pf', 'PF on the stipend'],
  ['stipend_esi', 'ESI on the stipend'],
  ['stipend_tds', 'TDS (income tax) on the stipend'],
  ['stipend_pt', 'Professional Tax and LWF on the stipend'],
]
const YEARS = ['1', '2', '3', '4']
const SEAT_TONE = {
  below: ['Below the minimum', 'bg-amber-50 text-amber-800'],
  ok: ['Within the band', 'bg-emerald-50 text-emerald-700'],
  above: ['Above the quota', 'bg-red-100 text-red-700'],
  optional: ['Optional (under 30 workers)', 'bg-slate-100 text-slate-600'],
}

/* ─────────────────────────────────────────────────────────────── stipend rules per company */

function RulesForm({ entity, rules }) {
  const qc = useQueryClient()
  const id = `irules-${entity.id}`
  const [form, setForm] = useState(() => ({
    stipend_pf: !!rules.stipend_pf, stipend_esi: !!rules.stipend_esi, stipend_tds: !!rules.stipend_tds, stipend_pt: !!rules.stipend_pt,
    intern_casual_days_per_month: String(rules.intern_casual_days_per_month ?? 0),
  }))
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/internships/rules/${entity.id}`, body).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['internship-rules', entity.id], d)
      toast.success(`Internship rules saved for ${entity.name}`)
    },
    onError: (e) => {
      const r = splitErrors(e, ['intern_casual_days_per_month', ...TOGGLES.map(([k]) => k)], 'Could not save the rules')
      setErrors({ ...r.fields, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => {
    const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value
    setForm((x) => ({ ...x, [k]: v }))
    setErrors((x) => ({ ...x, [k]: undefined, form: undefined }))
  }
  const submit = (e) => {
    e.preventDefault()
    // RulesIn: casual days 0 to 5
    const bad = checkForm(form, { intern_casual_days_per_month: { required: true, number: true, minNum: 0, maxNum: 5 } }).intern_casual_days_per_month
    if (bad) { setErrors({ intern_casual_days_per_month: 'A number of days from 0 to 5.' }); focusFirstError(); return }
    const n = Number(String(form.intern_casual_days_per_month).trim())
    setErrors({})
    save.mutate({
      stipend_pf: form.stipend_pf, stipend_esi: form.stipend_esi, stipend_tds: form.stipend_tds, stipend_pt: form.stipend_pt,
      intern_casual_days_per_month: n,
    })
  }
  const cErr = errors.intern_casual_days_per_month

  return (
    <form onSubmit={submit} noValidate className="space-y-3" data-testid={`${id}-form`}>
      {entity.country === 'IN' ? (
        <fieldset className="flex flex-col gap-1">
          <legend className="label">Deductions from a stipend</legend>
          {TOGGLES.map(([k, label]) => (
            <label key={k} htmlFor={`${id}-${k}`} className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
              <input id={`${id}-${k}`} type="checkbox" checked={form[k]} onChange={set(k)} data-testid={`${id}-${k.replace('stipend_', '')}`} /> {label}
            </label>
          ))}
        </fieldset>
      ) : (
        <p className="text-xs text-slate-500" data-testid={`${id}-not-india`}>
          Indian PF, ESI, TDS and Professional Tax don&apos;t apply here. A stipend follows this country&apos;s own payroll rules.
        </p>
      )}
      <div className="max-w-xs">
        <label htmlFor={`${id}-casual`} className="label label-req">Intern casual leave (days a month)</label>
        <input id={`${id}-casual`} type="number" inputMode="decimal" min={0} max={5} step={0.5} className="input min-h-11 sm:min-h-0"
          value={form.intern_casual_days_per_month} onChange={set('intern_casual_days_per_month')} data-testid={`${id}-casual`}
          aria-invalid={cErr ? true : undefined} aria-describedby={cErr ? `${id}-casual-error` : `${id}-casual-hint`} />
        <p id={`${id}-casual-hint`} className="text-xs text-slate-500 mt-1">0 to 5. 0 means interns get no paid casual leave.</p>
        {cErr && <p id={`${id}-casual-error`} className="field-error" role="alert">{cErr}</p>}
      </div>
      <FormError text={errors.form} testid={`${id}-error`} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`${id}-save`}>
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function RulesCard({ entity }) {
  const q = useQuery({
    queryKey: ['internship-rules', entity.id],
    queryFn: () => api.get(`/api/internships/rules/${entity.id}`).then((r) => r.data),
  })
  return (
    <li className="card p-4 space-y-3 min-w-0" data-testid={`irules-${entity.id}`}>
      <div className="min-w-0">
        <p className="text-sm font-semibold text-slate-900 break-words">{entity.name}</p>
        {entity.country && <p className="text-xs text-slate-500">{choiceLabel('country', entity.country)}</p>}
      </div>
      {q.isLoading ? <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p>
        : q.isError ? <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the rules" testId={`irules-${entity.id}-load-error`} />
          : <RulesForm key={JSON.stringify(q.data)} entity={entity} rules={q.data} />}
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── apprentice seats per site */

function SeatCard({ s }) {
  const qc = useQueryClient()
  const id = `seat-${s.location_id}`
  const [form, setForm] = useState(() => ({
    quota_percent: String(s.quota_percent ?? 2.5),
    ...Object.fromEntries(YEARS.map((y) => [`floor_${y}`, s.stipend_floors?.[y] != null ? String(s.stipend_floors[y]) : ''])),
  }))
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/internships/apprentice-seats/${s.location_id}`, body).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['apprentice-seats'] })
      qc.invalidateQueries({ queryKey: ['internships'] })
      toast.success(`Apprentice seats saved for ${s.site}`)
    },
    onError: (e) => {
      const r = splitErrors(e, (k) => k === 'quota_percent' || k.startsWith('stipend_floors'), 'Could not save the seats')
      setErrors({ ...r.fields, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => {
    setForm((x) => ({ ...x, [k]: e.target.value }))
    setErrors((x) => ({ ...x, [k]: undefined, stipend_floors: undefined, form: undefined }))
  }
  const submit = (e) => {
    e.preventDefault()
    // SeatsIn: quota 2.5 to 15; each floor more than 0, up to 10 lakh
    const errs = checkForm(form, {
      quota_percent: { required: true, requiredText: 'From 2.5 to 15 (%).', number: true, minNum: 2.5, maxNum: 15 },
      ...Object.fromEntries(YEARS.map((y) => [`floor_${y}`, { number: true, minNum: 0, maxNum: 1_000_000 }])),
    })
    if (errs.quota_percent) errs.quota_percent = 'From 2.5 to 15 (%).'
    const q = Number(String(form.quota_percent).trim())
    const floors = {}
    for (const y of YEARS) {
      const t = String(form[`floor_${y}`]).trim()
      if (t === '' || errs[`floor_${y}`]) { if (errs[`floor_${y}`] && !errs[`floor_${y}`].includes('or less')) errs[`floor_${y}`] = 'More than 0, or leave it empty.'; continue }
      if (Number(t) <= 0) errs[`floor_${y}`] = 'More than 0, or leave it empty.'
      else floors[y] = Number(t)
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ quota_percent: q, stipend_floors: floors })
  }
  const [chip, tone] = SEAT_TONE[s.status] || [s.status, 'bg-slate-100 text-slate-600']
  const ep = (k) => invalidProps(`${id}-${k}`, errors[k])
  const msg = (k) => errors[k] && <p id={`${id}-${k}-error`} className="field-error" role="alert">{errors[k]}</p>
  const floorErr = Object.entries(errors).find(([k]) => k.startsWith('stipend_floors'))?.[1]

  return (
    <li className="card p-4 space-y-3 min-w-0" data-testid={id}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="text-sm font-semibold text-slate-900 break-words min-w-0">{s.site}</p>
        <span className={`${pill} ${tone}`} data-testid={`${id}-status`}>{chip}</span>
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-center">
        {[['Workforce', s.workforce], ['Apprentices', s.apprentices], ['Allowed', s.minimum ? `${s.minimum}–${s.allowed}` : `up to ${s.allowed}`]].map(([k, v]) => (
          <div key={k} className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1.5 min-w-0 flex flex-col-reverse">
            <dt className="text-[11px] text-slate-500">{k}</dt>
            <dd className="text-base font-semibold text-slate-900 break-words" data-testid={`${id}-${k.toLowerCase()}`}>{v}</dd>
          </div>
        ))}
      </dl>
      {s.status === 'below' && <p className="text-xs text-amber-800">Fewer apprentices than the minimum ({s.minimum}) for a site this size.</p>}
      {s.status === 'above' && <p className="text-xs text-red-700">More apprentices than the quota allows ({s.allowed}).</p>}
      <form onSubmit={submit} noValidate className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid={`${id}-form`}>
        <div className="max-w-[10rem]">
          <label htmlFor={`${id}-quota_percent`} className="label label-req">Quota (% of workforce)</label>
          <input id={`${id}-quota_percent`} type="number" inputMode="decimal" min={2.5} max={15} step={0.5} className="input min-h-11 sm:min-h-0"
            value={form.quota_percent} onChange={set('quota_percent')} data-testid={`${id}-quota`} {...ep('quota_percent')} />
          {msg('quota_percent')}
        </div>
        <fieldset>
          <legend className="label">Lowest stipend a month, by training year <span className="font-normal text-slate-400">(optional)</span></legend>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {YEARS.map((y) => (
              <div key={y} className="min-w-0">
                <label htmlFor={`${id}-floor_${y}`} className="text-xs text-slate-500">Year {y}</label>
                <input id={`${id}-floor_${y}`} type="number" inputMode="decimal" min={0} max={1000000} step="any" className="input min-h-11 sm:min-h-0"
                  value={form[`floor_${y}`]} onChange={set(`floor_${y}`)} data-testid={`${id}-floor-${y}`} {...ep(`floor_${y}`)} />
                {msg(`floor_${y}`)}
              </div>
            ))}
          </div>
          {floorErr && <p className="field-error" role="alert">{floorErr}</p>}
          <p className="text-xs text-slate-500 mt-1">An apprentice paid below their year&apos;s floor is flagged on the Interns page.</p>
        </fieldset>
        <FormError text={errors.form} testid={`${id}-error`} />
        <div className="flex flex-col-reverse sm:flex-row gap-2">
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`${id}-save`}>
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </li>
  )
}

function ApprenticeSeats() {
  const q = useQuery({ queryKey: ['apprentice-seats'], queryFn: () => api.get('/api/internships/apprentice-seats').then((r) => r.data) })
  return (
    <div className="space-y-3" data-testid="apprentice-seats">
      <div>
        <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2"><Hammer size={16} className="text-brand-600" aria-hidden="true" /> Apprentice Seats</h2>
        <p className="text-sm text-slate-500 mt-0.5">Per site: how many apprentices the workforce allows. The minimum applies from 30 workers.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the apprentice seats" testId="apprentice-seats-error" />
      ) : !q.data?.length ? (
        <div className="card"><EmptyState icon={Hammer} title="No Active Site Yet" text="Add one under Locations first, then set its apprentice seats here." testid="apprentice-seats-empty" /></div>
      ) : (
        <ul className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {q.data.map((s) => <SeatCard key={`${s.location_id}-${s.quota_percent}-${JSON.stringify(s.stipend_floors)}`} s={s} />)}
        </ul>
      )}
    </div>
  )
}

export default function InternshipRules() {
  const q = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  return (
    <div className="space-y-6" data-testid="internship-rules">
      <div className="space-y-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2"><GraduationCap size={16} className="text-brand-600" aria-hidden="true" /> Stipend Rules</h2>
          <p className="text-sm text-slate-500 mt-0.5">Per company: what is taken from an intern&apos;s or apprentice&apos;s stipend, and their casual leave.</p>
        </div>
        <p className="flex gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900" role="note">
          <Info size={14} className="shrink-0 mt-0.5" aria-hidden="true" /> An advisor should confirm whether PF/ESI apply to stipends.
        </p>
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the companies" testId="internship-rules-error" />
        ) : !q.data?.length ? (
          <div className="card"><EmptyState icon={GraduationCap} title="No Company Yet" text="Add one under Entities & divisions first, then set its stipend rules here." testid="internship-rules-empty" /></div>
        ) : (
          <ul className="grid grid-cols-1 xl:grid-cols-2 gap-3">
            {q.data.map((e) => <RulesCard key={e.id} entity={e} />)}
          </ul>
        )}
      </div>
      <ApprenticeSeats />
    </div>
  )
}
