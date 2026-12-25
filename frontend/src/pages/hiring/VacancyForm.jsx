import { useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Sparkles, Undo2, Plus, Trash2, ArrowLeft, Info, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, focusFirstError } from '../../services/validate'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { errProps, fmtDay, fmtWhen } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import {
  EMPLOYMENT, PAY_BASIS, DISCLOSURE, CHANNELS, PER, Field, I18nFields, i18nToApi, QuestionsEditor, SkillsEditor, RoundsEditor, Switch,
  questionsFromApi, questionsToApi, skillsFromApi, skillsToApi, roundsFromApi, roundsToApi, money, payPreview, numOrNull, idOrNull, editorErrors,
  useSites, useDepartments, useGrades, useShifts, useTemplates, usePeople, staffOnly, Badge,
} from '../../components/hiringCommon'

const FIELDS = ['location_id', 'department_id', 'designation', 'title', 'description', 'openings', 'employment_type', 'shift_id', 'grade_id',
  'pay_basis', 'pay_min', 'pay_target', 'pay_max', 'pay_disclosure', 'notice_max_days', 'experience_min', 'education', 'closes_on',
  'is_public', 'hiring_manager_id', 'recruiter_id', 'referral_bonus', 'posting_budget', 'i18n', 'instant_booking', 'date_reason']
const DATE_FIELD = { closes_on: 'Closing date', opens_on: 'Opening date' }

// §70: every date change of an open or paused job, with its reason
function DateChanges({ rows }) {
  if (!rows?.length) return null
  return (
    <details className="sm:col-span-3 rounded-lg border border-slate-200 p-3" data-testid="vacancy-date-changes">
      <summary className="cursor-pointer text-sm font-medium text-slate-700">Date Changes ({rows.length})</summary>
      <ol className="mt-2 space-y-1 text-sm text-slate-700">
        {[...rows].reverse().map((c, i) => (
          <li key={i} className="[overflow-wrap:anywhere]">
            <b className="font-medium">{DATE_FIELD[c.field] || c.field}</b>: {c.from ? fmtDay(c.from) : 'none'} → {c.to ? fmtDay(c.to) : 'none'}
            {c.reason ? <> · “{c.reason}”</> : null} <span className="text-xs text-slate-500">· {c.by_name || 'HR'}, {fmtWhen(c.at)}</span>
          </li>
        ))}
      </ol>
    </details>
  )
}
const s = (x) => (x === null || x === undefined ? '' : String(x))
let bk = 0
// the server's limits (routers/recruit.py VacancyIn)
const RULES = {
  location_id: { required: true, requiredText: 'Choose a site' },
  designation: { required: true, requiredText: 'The designation, e.g. CNC Operator', min: 2, max: 100 },
  title: { min: 2, max: 150 },
  description: { max: 20000 },
  openings: { number: true, integer: true, minNum: 1, maxNum: 1000 },
  experience_min: { number: true, minNum: 0, maxNum: 50 },
  education: { max: 200 },
  notice_max_days: { number: true, integer: true, minNum: 0, maxNum: 365 },
  pay_min: { number: true, minNum: 0 },
  pay_target: { number: true, minNum: 0 },
  pay_max: { number: true, minNum: 0 },
  referral_bonus: { number: true, minNum: 0 },
}

function initial(v, draft) {
  const base = {
    template_id: '', location_id: s(v?.location_id), department_id: s(v?.department_id), designation: v?.designation || '', title: v?.title || '',
    description: v?.description || '', openings: v?.openings ?? 1, employment_type: v?.employment_type || 'full_time', shift_id: s(v?.shift_id),
    grade_id: s(v?.grade_id), pay_basis: v?.pay_basis || 'monthly', pay_min: s(v?.pay_min), pay_target: s(v?.pay_target), pay_max: s(v?.pay_max),
    pay_disclosure: v?.pay_disclosure || 'none', notice_max_days: s(v?.notice_max_days), experience_min: s(v?.experience_min),
    education: v?.education || '', closes_on: v?.closes_on || '', is_public: v?.is_public ?? true, hiring_manager_id: s(v?.hiring_manager_id),
    recruiter_id: s(v?.recruiter_id), referral_bonus: s(v?.referral_bonus), i18n: v?.i18n || {},
    instant_booking: !!v?.instant_booking, date_reason: '',
  }
  return {
    form: draft ? { ...base, description: draft.description ?? base.description } : base,
    questions: questionsFromApi(draft?.questions || v?.questions),
    skills: skillsFromApi(draft?.skills || v?.skills),
    rounds: roundsFromApi(v?.rounds),
    budget: Object.entries(v?.posting_budget || {}).map(([channel, amount]) => ({ _k: `b${++bk}`, channel, amount: s(amount) })),
  }
}

function BandPanel({ vacancyId }) {
  const band = useQuery({ queryKey: ['hiring', 'band', vacancyId], queryFn: () => api.get(`/api/recruit/vacancies/${vacancyId}/band`).then((r) => r.data), retry: false })
  if (band.isLoading) return <p className="text-xs text-slate-400">Checking the band and the market…</p>
  if (band.isError) return <p className="text-xs text-slate-500">{errorText(band.error, 'The band check is not available')}</p>
  const { grade, check, vacancy } = band.data
  const m = check?.market
  return (
    <div className="rounded-lg bg-slate-50 p-3 text-sm space-y-1" data-testid="vacancy-band">
      <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Saved pay vs. band and market</p>
      {grade ? <p>Grade <b>{grade.name}</b> band: {money(grade.min, grade.currency)} – {money(grade.mid, grade.currency)} – {money(grade.max, grade.currency)} a month</p>
        : <p className="text-slate-500">No grade: choose one to compare with a band.</p>}
      {m ? <p>Market{m.source ? ` (${m.source})` : ''}: P25 {money(m.p25, m.currency)} · median {money(m.p50, m.currency)} · P75 {money(m.p75, m.currency)}{m.basis === 'ctc_year' ? ' a year' : ' a month'}</p>
        : <p className="text-slate-500">No market data for this designation and site.</p>}
      {check?.position_text && <p>Target pay {money(vacancy.pay_target || vacancy.pay_max, vacancy.currency)}: <b>{check.position_text}</b></p>}
      {check?.warning && <p className="text-amber-800 flex items-start gap-1"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {check.warning}</p>}
    </div>
  )
}

function Inner({ vacancy }) {
  const id = vacancy?.id
  const navigate = useNavigate()
  const loc = useLocation()
  const qc = useQueryClient()
  const [start] = useState(() => initial(vacancy, loc.state?.draft))
  const [v, setV] = useState(start.form)
  const [questions, setQuestions] = useState(start.questions)
  const [skills, setSkills] = useState(start.skills)
  const [rounds, setRounds] = useState(start.rounds)
  const [budget, setBudget] = useState(start.budget)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [draftNote, setDraftNote] = useState(loc.state?.draft ? { source: loc.state.draft.source, note: loc.state.draft.note } : null)
  const [undo, setUndo] = useState(null)
  const sites = useSites()
  const depts = useDepartments()
  const grades = useGrades()
  const shifts = useShifts()
  const templates = useTemplates(true, !id)
  const people = usePeople()
  const staff = staffOnly(people.data)
  const grade = (grades.data || []).find((g) => String(g.id) === v.grade_id)
  const currency = vacancy?.currency || grade?.currency || 'INR'
  const set = (k) => (e) => {
    const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value
    setV((x) => ({ ...x, [k]: val }))
    setErrs((x) => ({ ...x, [k]: '' }))
    setFormErr('')
  }
  // §70: a live (open or paused) job's closing date moving later, or taken away, needs a reason
  const saved = vacancy?.closes_on || ''
  const moveLater = !!id && ['open', 'paused'].includes(vacancy?.status) && !!saved && (v.closes_on === '' || v.closes_on > saved)
  const askReason = moveLater || !!errs.date_reason || v.date_reason !== ''
  const applyBand = (g = grade) => g && setV((x) => ({ ...x, pay_min: s(g.min_pay), pay_target: s(g.mid_pay), pay_max: s(g.max_pay) }))
  const onGrade = (e) => {
    const g = (grades.data || []).find((x) => String(x.id) === e.target.value)
    set('grade_id')(e)
    if (g && v.pay_basis === 'monthly' && !v.pay_min && !v.pay_target && !v.pay_max) applyBand(g)
  }
  const fromTemplate = (e) => {
    const t = (templates.data || []).find((x) => String(x.id) === e.target.value)
    setV((x) => ({
      ...x, template_id: e.target.value, ...(t ? {
        designation: x.designation || t.designation, title: x.title || t.designation, description: t.description || x.description,
        experience_min: t.experience_min !== null && t.experience_min !== undefined ? String(t.experience_min) : x.experience_min,
        education: t.education || x.education, grade_id: t.grade_id ? String(t.grade_id) : x.grade_id, i18n: t.i18n || x.i18n,
      } : {}),
    }))
    if (t) { setQuestions(questionsFromApi(t.questions)); setSkills(skillsFromApi(t.skills)); setRounds(roundsFromApi(t.rounds)) }
  }
  const body = () => ({
    ...(id ? {} : { template_id: idOrNull(v.template_id) }),
    location_id: idOrNull(v.location_id), department_id: idOrNull(v.department_id), designation: v.designation.trim(),
    title: v.title.trim() || v.designation.trim(), description: v.description.trim() || null, openings: Number(v.openings) || 1,
    employment_type: v.employment_type, shift_id: idOrNull(v.shift_id), grade_id: idOrNull(v.grade_id), pay_basis: v.pay_basis,
    pay_min: numOrNull(v.pay_min), pay_target: numOrNull(v.pay_target), pay_max: numOrNull(v.pay_max), pay_disclosure: v.pay_disclosure,
    notice_max_days: numOrNull(v.notice_max_days), experience_min: numOrNull(v.experience_min), education: v.education.trim() || null,
    closes_on: v.closes_on || null, is_public: v.is_public, hiring_manager_id: idOrNull(v.hiring_manager_id), recruiter_id: idOrNull(v.recruiter_id),
    referral_bonus: numOrNull(v.referral_bonus), i18n: i18nToApi(v.i18n), instant_booking: v.instant_booking,
    ...(askReason && v.date_reason.trim() ? { date_reason: v.date_reason.trim() } : {}),
    posting_budget: budget.filter((b) => b.channel && numOrNull(b.amount) !== null).length
      ? Object.fromEntries(budget.filter((b) => b.channel && numOrNull(b.amount) !== null).map((b) => [b.channel, Number(b.amount)])) : null,
    questions: questionsToApi(questions), skills: skillsToApi(skills), rounds: roundsToApi(rounds),
  })
  const showErrors = (e, fallback) => {
    const x = splitErrors(e, (k) => FIELDS.includes(k) || /^(questions|skills|rounds)(\.|$)/.test(k), fallback)
    setErrs(x.fields)
    setFormErr(x.text)
    toast.error(x.toast)
    focusFirstError()
  }
  const save = useMutation({
    mutationFn: ({ andDraft }) => (id ? api.put(`/api/recruit/vacancies/${id}`, body(), { headers: vacancy?.updated_at ? { 'If-Match': `"${vacancy.updated_at}"` } : {} }) : api.post('/api/recruit/vacancies', body()))
      .then(async (r) => ({ saved: r.data, draft: andDraft ? await api.post(`/api/recruit/vacancies/${r.data.id}/draft`).then((d) => d.data).catch(() => null) : null })),
    onSuccess: ({ saved, draft }) => {
      qc.invalidateQueries({ queryKey: ['hiring'] })
      toast.success(`${saved.code} saved`)
      if (draft) navigate(`/hiring/vacancies/${saved.id}/edit`, { replace: true, state: { draft } })
      else navigate(`/hiring/vacancies/${saved.id}`)
    },
    onError: (e) => showErrors(e, 'Could not save the vacancy'),
  })
  const draft = useMutation({
    mutationFn: () => api.post(`/api/recruit/vacancies/${id}/draft`).then((r) => r.data),
    onSuccess: (d) => {
      setUndo({ description: v.description, questions, skills })
      setV((x) => ({ ...x, description: d.description || x.description }))
      if (d.questions?.length) setQuestions(questionsFromApi(d.questions))
      if (d.skills?.length) setSkills(skillsFromApi(d.skills))
      setDraftNote({ source: d.source, note: d.note })
      toast.success('Draft filled in: check it and save')
    },
    onError: (e) => toast.error(errorText(e, 'Could not make a draft')),
  })
  const local = () => {
    const out = { ...checkForm(v, RULES), ...editorErrors(questions, skills, rounds) }
    if (askReason) Object.assign(out, checkForm(v, { date_reason: { required: true, requiredText: 'Say why the closing date moves', min: 3, max: 300 } }))
    if (budget.some((x) => x.channel && numOrNull(x.amount) !== null && Number(x.amount) < 0)) out.posting_budget = 'Amounts are 0 or more'
    const [a, b, c] = [numOrNull(v.pay_min), numOrNull(v.pay_target), numOrNull(v.pay_max)]
    const given = [a, b, c].filter((x) => x !== null)
    if (!out.pay_max && given.some((x, i) => i && given[i - 1] > x)) out.pay_max = 'Minimum ≤ target ≤ maximum'
    if (v.pay_disclosure === 'range' && !(a && (b || c))) out.pay_disclosure = 'A range needs a minimum and a maximum'
    if (v.pay_disclosure === 'up_to' && !(b || c)) out.pay_disclosure = "'Up to' needs a maximum"
    return out
  }
  const submit = (andDraft) => (e) => {
    e?.preventDefault?.()
    const out = local()
    if (Object.keys(out).length) { setErrs(out); setFormErr(''); focusFirstError(); return }
    save.mutate({ andDraft })
  }
  const busy = save.isPending
  // an editor change clears its own errors
  const edited = (setter, prefix) => (x) => { setter(x); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith(prefix)))) }
  const preview = payPreview({ ...v, currency })
  const f = (k) => `vf-${k}`
  const inp = (k, extra = {}) => ({ id: f(k), className: 'input', value: v[k], onChange: set(k), disabled: busy, ...errProps(f(k), errs[k]), ...extra })
  return (
    <form onSubmit={submit(false)} noValidate className="space-y-4" data-testid="vacancy-form">
      <div className="flex flex-wrap items-center gap-2">
        <Link to={id ? `/hiring/vacancies/${id}` : '/hiring/vacancies'} className="btn-secondary text-sm"><ArrowLeft size={15} /> Back</Link>
        <h2 className="text-lg font-semibold text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]">{id ? `Edit ${vacancy.code}: ${vacancy.title}` : 'New Vacancy'}</h2>
      </div>

      <section className="card p-4 space-y-3" aria-labelledby="vf-job-h">
        <h3 id="vf-job-h" className="section-title !mb-1">The Job</h3>
        {!id && (
          <Field id={f('template_id')} label="Start from a template" hint="copies the description, questions, skills and rounds">
            <select id={f('template_id')} className="input" value={v.template_id} onChange={fromTemplate} disabled={busy} data-testid="vacancy-template">
              <option value="">No template</option>
              {(templates.data || []).map((t) => <option key={t.id} value={t.id}>{t.name} · {t.designation}</option>)}
            </select>
          </Field>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id={f('location_id')} label="Site" required error={errs.location_id}>
            <select {...inp('location_id')}>
              <option value="">Choose…</option>
              {(sites.data || []).filter((x) => x.is_active !== false || String(x.id) === v.location_id).map((x) => <option key={x.id} value={x.id}>{x.name}{x.entity ? ` (${x.entity})` : ''}</option>)}
            </select>
          </Field>
          <Field id={f('department_id')} label="Department" error={errs.department_id}>
            <select {...inp('department_id')}>
              <option value="">—</option>
              {(depts.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
          </Field>
          <Field id={f('designation')} label="Designation" required error={errs.designation}>
            <input {...inp('designation')} maxLength={100} placeholder="CNC Operator" />
          </Field>
          <Field id={f('title')} label="Title candidates see" hint="the designation if empty" error={errs.title} className="sm:col-span-2">
            <input {...inp('title')} maxLength={150} placeholder="CNC Operator (night shift), Pune" />
          </Field>
          <Field id={f('openings')} label="Openings" error={errs.openings}>
            <input {...inp('openings')} type="number" min="1" max="1000" step="1" inputMode="numeric" />
          </Field>
          <Field id={f('employment_type')} label="Employment" error={errs.employment_type}>
            <select {...inp('employment_type')}>{Object.entries(EMPLOYMENT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </Field>
          <Field id={f('shift_id')} label="Shift" error={errs.shift_id}>
            <select {...inp('shift_id')}>
              <option value="">—</option>
              {(shifts.data || []).filter((x) => x.is_active !== false).map((x) => <option key={x.id} value={x.id}>{x.name}{x.start ? ` (${x.start}–${x.end})` : ''}</option>)}
            </select>
          </Field>
          <Field id={f('closes_on')} label="Closes on" error={errs.closes_on}>
            <input {...inp('closes_on')} type="date" />
          </Field>
          {askReason && (
            <Field id={f('date_reason')} label="Why Does the Closing Date Move?" required error={errs.date_reason} className="sm:col-span-3">
              <input {...inp('date_reason')} maxLength={300} placeholder="e.g. Too few applicants with a forklift licence" data-testid="vacancy-date-reason" />
              <p className="text-xs text-slate-500 mt-1">Kept with the job's date history{saved ? ` (it closed on ${fmtDay(saved)})` : ''}.</p>
            </Field>
          )}
          <DateChanges rows={vacancy?.date_changes} />
          <Field id={f('hiring_manager_id')} label="Hiring manager" hint="sees this vacancy" error={errs.hiring_manager_id}>
            <select {...inp('hiring_manager_id')}>
              <option value="">—</option>
              {staff.map((p) => <option key={p.id} value={p.id}>{p.name}{p.designation ? ` · ${p.designation}` : ''}</option>)}
            </select>
          </Field>
          <Field id={f('recruiter_id')} label="Recruiter (HR)" error={errs.recruiter_id}>
            <select {...inp('recruiter_id')}>
              <option value="">—</option>
              {staff.filter((p) => p.role === 'admin').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <div className="flex items-end pb-2">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_public} onChange={set('is_public')} disabled={busy} data-testid="vacancy-public" />
              Public (careers page, Meera, job portals)</label>
          </div>
        </div>
      </section>

      <section className="card p-4 space-y-3" aria-labelledby="vf-desc-h">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id="vf-desc-h" className="section-title !mb-0 me-auto">Description</h3>
          {undo && (
            <button type="button" className="btn-secondary text-sm" onClick={() => { setV((x) => ({ ...x, description: undo.description })); setQuestions(undo.questions); setSkills(undo.skills); setUndo(null); setDraftNote(null) }}>
              <Undo2 size={15} /> Undo the Draft
            </button>
          )}
          {id ? (
            <button type="button" className="btn-secondary text-sm" onClick={() => draft.mutate()} disabled={draft.isPending || busy} data-testid="vacancy-ai-draft">
              {draft.isPending ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />} Draft with AI
            </button>
          ) : (
            <button type="button" className="btn-secondary text-sm" onClick={submit(true)} disabled={busy} data-testid="vacancy-ai-draft">
              {busy ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />} Save and Draft with AI
            </button>
          )}
        </div>
        {draftNote && (
          <p className="text-xs text-slate-600 flex items-start gap-1.5 rounded-md bg-brand-50 p-2" role="status" data-testid="vacancy-draft-note">
            <Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
            {draftNote.source === 'ai' ? 'The AI drafted the description, questions and skills. Read them, change what is wrong, then save.' : draftNote.note || 'Filled from the template.'}
          </p>
        )}
        <label className="sr-only" htmlFor={f('description')}>Description</label>
        <textarea {...inp('description')} rows={6} maxLength={20000} placeholder="The work, the shift, what you look for. No promises about pay here." />
        <I18nFields idPrefix="vf-i18n" value={v.i18n} onChange={(x) => setV((y) => ({ ...y, i18n: x }))} disabled={busy} />
      </section>

      <section className="card p-4 space-y-3" aria-labelledby="vf-req-h">
        <h3 id="vf-req-h" className="section-title !mb-0">Requirements</h3>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id={f('experience_min')} label="Experience (years, at least)" error={errs.experience_min}>
            <input {...inp('experience_min')} type="number" min="0" max="50" step="0.5" inputMode="decimal" />
          </Field>
          <Field id={f('education')} label="Education" error={errs.education}>
            <input {...inp('education')} maxLength={200} placeholder="ITI Fitter" />
          </Field>
          <Field id={f('notice_max_days')} label="Longest notice period (days)" hint="longer goes to HR" error={errs.notice_max_days}>
            <input {...inp('notice_max_days')} type="number" min="0" max="365" step="1" inputMode="numeric" />
          </Field>
        </div>
      </section>

      <section className="card p-4 space-y-3" aria-labelledby="vf-pay-h">
        <h3 id="vf-pay-h" className="section-title !mb-0">Pay</h3>
        <p className="text-xs text-slate-500">Expected pay up to the target: Meera goes on. Above the target and up to the maximum: HR discussion. Above the maximum: HR decides.</p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field id={f('grade_id')} label="Grade" error={errs.grade_id}>
            <select {...inp('grade_id')} onChange={onGrade}>
              <option value="">—</option>
              {(grades.data || []).map((g) => <option key={g.id} value={g.id}>{g.name} ({g.currency})</option>)}
            </select>
          </Field>
          <Field id={f('pay_basis')} label="Pay basis" error={errs.pay_basis}>
            <select {...inp('pay_basis')}>{Object.entries(PAY_BASIS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </Field>
          <div className="sm:col-span-2 text-sm min-w-0">
            <span className="label">Currency</span>
            <p className="min-h-[2.4rem] flex items-center text-slate-700">{vacancy?.currency || 'From the site’s company'}{!vacancy && grade ? ` (grade: ${grade.currency})` : ''}</p>
          </div>
        </div>
        {grade && (
          <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="vacancy-grade-band">
            <span>{grade.name} band: {money(grade.min_pay, grade.currency)} – {money(grade.mid_pay, grade.currency)} – {money(grade.max_pay, grade.currency)} a month</span>
            {v.pay_basis === 'monthly' && <button type="button" className="btn-secondary text-xs py-1" onClick={() => applyBand()} disabled={busy}>Use the Band</button>}
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          {[['pay_min', 'Minimum'], ['pay_target', 'Target'], ['pay_max', 'Maximum']].map(([k, l]) => (
            <Field key={k} id={f(k)} label={`${l} (${PER[v.pay_basis]})`} error={errs[k]}>
              <input {...inp(k)} type="number" min="0" step="any" inputMode="decimal" />
            </Field>
          ))}
        </div>
        <fieldset>
          <legend className="label">What candidates may be told about pay</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1" role="radiogroup" tabIndex={-1} {...errProps(f('pay_disclosure'), errs.pay_disclosure)} id={f('pay_disclosure')}>
            {Object.entries(DISCLOSURE).map(([k, l]) => (
              <label key={k} className="flex items-center gap-2 text-sm min-h-9">
                <input type="radio" name="pay_disclosure" value={k} checked={v.pay_disclosure === k} onChange={set('pay_disclosure')} disabled={busy} data-testid={`vacancy-disclosure-${k}`} /> {l}
              </label>
            ))}
          </div>
          {errs.pay_disclosure && <p id={`${f('pay_disclosure')}-error`} className="field-error" role="alert">{errs.pay_disclosure}</p>}
          <p className="mt-2 text-sm rounded-md bg-slate-50 px-3 py-2" data-testid="vacancy-pay-preview" aria-live="polite">
            Candidates see: <b>{preview || 'nothing about pay'}</b>{preview ? '' : ' (Meera says HR will discuss it)'}
          </p>
        </fieldset>
        {id && <BandPanel vacancyId={id} />}
      </section>

      <section className="card p-4 space-y-4" aria-labelledby="vf-crit-h">
        <h3 id="vf-crit-h" className="sr-only">Criteria</h3>
        <Switch id={f('instant_booking')} label="Candidates Book Right After Screening" checked={v.instant_booking} disabled={busy} testid="vacancy-instant-booking"
          hint="Off: applicants who pass the screening wait as Screened until a person shortlists them."
          onChange={(on) => { setV((x) => ({ ...x, instant_booking: on })); setFormErr('') }} />
        <hr className="border-slate-100" />
        <QuestionsEditor value={questions} onChange={edited(setQuestions, 'questions')} errors={errs} idPrefix="vf-q" disabled={busy} />
        <hr className="border-slate-100" />
        <SkillsEditor value={skills} onChange={edited(setSkills, 'skills')} errors={errs} idPrefix="vf-sk" disabled={busy} />
        <hr className="border-slate-100" />
        <RoundsEditor value={rounds} onChange={edited(setRounds, 'rounds')} errors={errs} idPrefix="vf-rd" disabled={busy} people={staff} />
      </section>

      <section className="card p-4 space-y-3" aria-labelledby="vf-cost-h">
        <h3 id="vf-cost-h" className="section-title !mb-0">Referral Bonus and Posting Budget</h3>
        <Field id={f('referral_bonus')} label={`Referral bonus (${currency})`} hint="paid to the employee who referred the joiner" error={errs.referral_bonus} className="max-w-xs">
          <input {...inp('referral_bonus')} type="number" min="0" step="any" inputMode="decimal" />
        </Field>
        <div className="space-y-2" data-testid="vacancy-budget">
          <p className="label !mb-0">Posting budget per channel</p>
          {budget.map((b, i) => (
            <div key={b._k} className="flex items-end gap-2">
              <div className="flex-1 min-w-0"><label className="sr-only" htmlFor={`vf-bud-${i}-ch`}>Channel {i + 1}</label>
                <select id={`vf-bud-${i}-ch`} className="input" value={b.channel} onChange={(e) => setBudget(budget.map((x, j) => (j === i ? { ...x, channel: e.target.value } : x)))}>
                  <option value="">Channel…</option>
                  {Object.entries(CHANNELS).map(([k, l]) => <option key={k} value={k} disabled={budget.some((x, j) => j !== i && x.channel === k)}>{l}</option>)}
                </select></div>
              <div className="w-32 sm:w-40 shrink-0"><label className="sr-only" htmlFor={`vf-bud-${i}-amt`}>Amount {i + 1}</label>
                <input id={`vf-bud-${i}-amt`} type="number" min="0" step="any" inputMode="decimal" className="input" placeholder="Amount" value={b.amount}
                  onChange={(e) => { setBudget(budget.map((x, j) => (j === i ? { ...x, amount: e.target.value } : x))); setErrs((x) => ({ ...x, posting_budget: '' })) }} /></div>
              <button type="button" className="p-2 rounded-md text-slate-400 hover:text-red-600 hover:bg-slate-100 min-h-10" aria-label={`Remove budget line ${i + 1}`}
                onClick={() => setBudget(budget.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
            </div>
          ))}
          <button type="button" className="btn-secondary text-sm" onClick={() => setBudget([...budget, { _k: `b${++bk}`, channel: '', amount: '' }])}><Plus size={15} /> Add a Channel</button>
          {errs.posting_budget && <p className="field-error" role="alert">{errs.posting_budget}</p>}
        </div>
      </section>

      <div className="sticky bottom-14 lg:bottom-0 z-10 -mx-1 px-1 py-3 bg-slate-50/95 backdrop-blur border-t border-slate-200 flex flex-wrap items-center gap-2">
        <div className="me-auto min-w-0"><FormError text={formErr} testid="vacancy-form-error" /></div>
        {vacancy && <Badge>{vacancy.status}</Badge>}
        <Link to={id ? `/hiring/vacancies/${id}` : '/hiring/vacancies'} className="btn-secondary">Cancel</Link>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="vacancy-save">{busy && <Loader2 size={15} className="animate-spin" />} {busy ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

export default function VacancyForm() {
  const { id } = useParams()
  const loc = useLocation()
  const q = useQuery({
    queryKey: ['hiring', 'vacancy', Number(id)],
    queryFn: () => api.get(`/api/recruit/vacancies/${id}`).then((r) => r.data),
    enabled: !!id,
    staleTime: 0,
  })
  if (!id) return <Inner key="new" vacancy={null} />
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  return <Inner key={`${id}-${loc.key}`} vacancy={q.data} />
}
