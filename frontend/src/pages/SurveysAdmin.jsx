import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  ClipboardList, Plus, Loader2, Save, Rocket, Trash2, ArrowUp, ArrowDown, Users, Lock, Eye, MessageCircle, ChevronRight,
  Languages, X, BarChart3, Gauge, Sparkles, FileEdit, AlertTriangle, Repeat,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, ProgressBar, todayIso, addDays } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { BackLink, focusFirst } from '../components/performanceCommon'
import EmptyState from '../components/EmptyState'
import { checkField, confirmDiscard } from '../services/validate'
import {
  AnonBadge, KIND_LABEL, QUESTION_KINDS, REPEAT_LABEL, SurveyStatus, WORKER_TYPES, useSurveyRefresh,
} from '../components/surveyCommon'

/* Phase 16 A: HR builds and manages surveys (/surveys/admin).
 *   The list   every survey: status, round, response rate; a draft opens in the builder, the rest open their results
 *   New        from a ready-made template (a 5-question pulse, eNPS, a 20-question engagement survey) or from scratch
 *   Builder    the questions (rating 1-5 / eNPS 0-10 / one or several choices / text; required or not; English, with
 *              Hindi and Arabic), who is asked (entity / site / department / shop floor or staff: active people only,
 *              counted live), when it opens and closes, the repeat, anonymous (on by default) and WhatsApp links (off
 *              unless ticked: only people who opted in get them). Then open it. */

const TEMPLATE_ICON = { pulse: Gauge, enps: BarChart3, engagement: ClipboardList }
const ADD_LABEL = { rating: 'Rating 1–5', enps: 'eNPS 0–10', single: 'One Choice', multi: 'Several Choices', text: 'Text Answer' }
const daysBetween = (a, b) => Math.round((new Date(`${b}T12:00:00`) - new Date(`${a}T12:00:00`)) / 86400000)

// The server's rules (services/surveys.py save_survey / open), checked before sending
function checkSurvey(f, opening) {
  const errs = {}
  const t = checkField(f.title, { required: true, min: 3, max: 160, requiredText: 'A title, e.g. Monthly pulse' })
  if (t) errs.title = t
  if (!f.closes_on) errs.closes_on = 'The last day to answer'
  else if (f.opens_on && f.closes_on < f.opens_on) errs.closes_on = 'The last day is on or after the first'
  else if (opening && f.closes_on < todayIso()) errs.closes_on = 'The last day is today or later'
  else if (f.repeat === 'monthly' && f.opens_on && daysBetween(f.opens_on, f.closes_on) >= 28) errs.closes_on = 'A monthly survey closes within 4 weeks of opening'
  else if (f.repeat === 'quarterly' && f.opens_on && daysBetween(f.opens_on, f.closes_on) >= 85) errs.closes_on = 'A quarterly survey closes within 12 weeks of opening'
  if (!f.questions.length) errs.questions = 'Add at least one question'
  else if (f.questions.length > 60) errs.questions = 'Up to 60 questions'
  f.questions.forEach((q, i) => {
    const m = checkField(q.text.en, { required: true, min: 2, max: 500, requiredText: 'Write the question in English' })
    if (m) errs[`questions.${i}.text`] = m
    if (q.kind === 'single' || q.kind === 'multi') {
      if (q.options.length < 2 || q.options.length > 12) errs[`questions.${i}.options`] = '2 to 12 choices'
      q.options.forEach((o, j) => {
        const c = checkField(o.text.en, { required: true, min: 2, max: 120, requiredText: 'Write the choice in English' })
        if (c) errs[`questions.${i}.options.${j}`] = c
      })
    }
  })
  return errs
}
let uidSeq = 0
const uid = () => `q${++uidSeq}`
const blankText = () => ({ en: '', hi: '', ar: '' })
const toText = (t) => ({ en: '', hi: '', ar: '', ...(typeof t === 'string' ? { en: t } : t || {}) })
const fromQuestion = (q) => ({
  uid: uid(), kind: q.kind, required: q.required ?? q.kind !== 'text', text: toText(q.texts || q.text),
  options: (q.options || []).map((o) => ({ key: o.key, text: toText(o.texts || o.text) })),
})
const blankQuestion = (kind = 'rating') => ({
  uid: uid(), kind, required: kind !== 'text', text: blankText(),
  options: kind === 'single' || kind === 'multi' ? [{ key: '', text: blankText() }, { key: '', text: blankText() }] : [],
})

function Checks({ id, legend, options, value, onChange, disabled }) {
  const set = new Set(value || [])
  return (
    <fieldset className="min-w-0">
      <legend className="label">{legend}</legend>
      {!options.length ? <p className="text-xs text-slate-500">None set up.</p> : (
        <div className="relative max-h-40 overflow-y-auto scroll-thin rounded-lg border border-slate-200 p-2 space-y-1" data-testid={id}>
          {options.map((o) => (
            <label key={o.id} className="flex items-center gap-2 text-sm min-h-9">
              <input type="checkbox" className="h-4 w-4" disabled={disabled} checked={set.has(o.id)}
                onChange={(e) => { const n = new Set(set); e.target.checked ? n.add(o.id) : n.delete(o.id); onChange([...n]) }} />
              <span className="truncate" dir="auto">{o.name}</span>
            </label>
          ))}
        </div>
      )}
      <p className="text-[11px] text-slate-500 mt-1">{set.size ? `${set.size} chosen` : 'None chosen: all'}</p>
    </fieldset>
  )
}

// English (needed) and, folded away, Hindi and Arabic
function LangText({ id, label, value, onChange, error, multiline, max = 500, placeholder }) {
  const Input = multiline ? 'textarea' : 'input'
  const extra = multiline ? { rows: 2 } : {}
  const filled = ['hi', 'ar'].filter((l) => (value[l] || '').trim()).length
  return (
    <div className="space-y-1.5 min-w-0">
      <label htmlFor={id} className="label">{label}</label>
      <Input id={id} className="input min-h-11 sm:min-h-0 w-full" value={value.en} maxLength={max} placeholder={placeholder} {...extra}
        onChange={(e) => onChange({ ...value, en: e.target.value })} {...errProps(id, error)} data-testid={id} />
      <FieldError id={`${id}-error`} text={error} />
      <details className="group">
        <summary className="text-xs text-brand-700 cursor-pointer min-h-9 sm:min-h-0 inline-flex items-center gap-1">
          <Languages size={12} aria-hidden="true" /> Hindi and Arabic {filled ? `(${filled} of 2 filled)` : '(optional: English is shown when empty)'}
        </summary>
        <div className="grid gap-1.5 sm:grid-cols-2 mt-1.5">
          <div>
            <label htmlFor={`${id}-hi`} className="text-[11px] font-semibold text-slate-500">हिन्दी (Hindi)</label>
            <Input id={`${id}-hi`} lang="hi" className="input min-h-11 sm:min-h-0 w-full" value={value.hi} maxLength={max} {...extra}
              onChange={(e) => onChange({ ...value, hi: e.target.value })} data-testid={`${id}-hi`} />
          </div>
          <div>
            <label htmlFor={`${id}-ar`} className="text-[11px] font-semibold text-slate-500">العربية (Arabic)</label>
            <Input id={`${id}-ar`} lang="ar" dir="rtl" className="input min-h-11 sm:min-h-0 w-full" value={value.ar} maxLength={max} {...extra}
              onChange={(e) => onChange({ ...value, ar: e.target.value })} data-testid={`${id}-ar`} />
          </div>
        </div>
      </details>
    </div>
  )
}

function QuestionEditor({ q, i, count, onChange, onMove, onRemove, errors }) {
  const base = `sb-q-${i}`
  const set = (k) => (v) => onChange({ ...q, [k]: v })
  const choice = q.kind === 'single' || q.kind === 'multi'
  const optErr = errors[`questions.${i}.options`]
  const setKind = (kind) => {
    const opts = (kind === 'single' || kind === 'multi') && !q.options.length
      ? [{ key: '', text: blankText() }, { key: '', text: blankText() }] : q.options
    onChange({ ...q, kind, options: kind === 'single' || kind === 'multi' ? opts : [], required: kind === 'text' ? false : q.required })
  }
  return (
    <li className="card p-3 sm:p-4 space-y-3" data-testid={`sb-q-${i}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="h-6 min-w-6 px-1 rounded-full bg-slate-100 text-xs font-semibold text-slate-600 flex items-center justify-center tabular-nums">{i + 1}</span>
        <label htmlFor={`${base}-kind`} className="sr-only">Type of question {i + 1}</label>
        <select id={`${base}-kind`} className="input min-h-11 sm:min-h-0 w-auto max-w-full text-sm" value={q.kind} onChange={(e) => setKind(e.target.value)}
          {...errProps(`${base}-kind`, errors[`questions.${i}.kind`])} data-testid={`${base}-kind`}>
          {QUESTION_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <label className="inline-flex items-center gap-1.5 text-sm min-h-11 sm:min-h-0">
          <input type="checkbox" className="h-4 w-4" checked={q.required} onChange={(e) => set('required')(e.target.checked)} data-testid={`${base}-required`} /> Required
        </label>
        <div className="ms-auto flex items-center gap-1">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-2" onClick={() => onMove(-1)} disabled={i === 0} aria-label={`Move question ${i + 1} up`}>
            <ArrowUp size={14} aria-hidden="true" />
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-2" onClick={() => onMove(1)} disabled={i === count - 1} aria-label={`Move question ${i + 1} down`}>
            <ArrowDown size={14} aria-hidden="true" />
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-2 text-red-700" onClick={onRemove} aria-label={`Remove question ${i + 1}`} data-testid={`${base}-remove`}>
            <Trash2 size={14} aria-hidden="true" />
          </button>
        </div>
      </div>
      <FieldError id={`${base}-kind-error`} text={errors[`questions.${i}.kind`]} />
      <LangText id={`${base}-text`} label="Question" value={q.text} onChange={set('text')} error={errors[`questions.${i}.text`]}
        placeholder={q.kind === 'rating' ? 'A statement to agree or disagree with, e.g. I feel safe at work.' : 'e.g. What would make work better?'} />
      {q.kind === 'rating' && <p className="text-xs text-slate-500">Answered 1 (strongly disagree) to 5 (strongly agree).</p>}
      {q.kind === 'enps' && <p className="text-xs text-slate-500">Answered 0 to 10. eNPS = % of 9–10 minus % of 0–6.</p>}
      {choice && (
        <fieldset className="space-y-2">
          <legend className="label">Choices</legend>
          <ol className="space-y-2">
            {q.options.map((o, j) => (
              <li key={j} className="flex items-start gap-2">
                <div className="flex-1 min-w-0">
                  <LangText id={`${base}-opt-${j}`} label={`Choice ${j + 1}`} value={o.text} max={120} error={errors[`questions.${i}.options.${j}`]}
                    onChange={(t) => set('options')(q.options.map((x, k) => (k === j ? { ...x, text: t } : x)))} />
                </div>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-2 mt-6" aria-label={`Remove choice ${j + 1}`}
                  onClick={() => set('options')(q.options.filter((_, k) => k !== j))} disabled={q.options.length <= 2}>
                  <X size={14} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ol>
          <div id={`${base}-options`} tabIndex={-1}>
            <FieldError id={`${base}-options-error`} text={optErr} />
          </div>
          {q.options.length < 12 && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => set('options')([...q.options, { key: '', text: blankText() }])}
              data-testid={`${base}-add-option`}>
              <Plus size={14} aria-hidden="true" /> Add a Choice
            </button>
          )}
        </fieldset>
      )}
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── the builder */

const fromSurvey = (s) => ({
  title: s.title || '', kind: s.kind || 'custom', intro: toText(s.intro), anonymous: s.anonymous ?? true, whatsapp: !!s.whatsapp,
  entity_ids: s.entity_ids || [], location_ids: s.location_ids || [], department_ids: s.department_ids || [],
  worker_type: s.worker_type || 'all', opens_on: s.opens_on || todayIso(), closes_on: s.closes_on || addDays(todayIso(), 6),
  repeat: s.repeat || 'none', questions: (s.questions || []).map(fromQuestion),
})

function Builder({ id, templateKey, onSaved, onClose }) {
  const navigate = useNavigate()
  const refresh = useSurveyRefresh()
  const isNew = id === 'new'
  const tpls = useQuery({ queryKey: ['survey-templates'], queryFn: () => api.get('/api/surveys/admin/templates').then((r) => r.data), staleTime: 300_000 })
  const existing = useQuery({ queryKey: ['survey-admin', id], queryFn: () => api.get(`/api/surveys/admin/${id}`).then((r) => r.data), enabled: !isNew })
  const ents = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const sites = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data) })
  const [f, setF] = useState(null)
  const [start, setStart] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)

  useEffect(() => {
    if (f) return
    let v = null
    if (!isNew && existing.data) v = fromSurvey(existing.data)
    if (isNew && tpls.data) {
      const t = (tpls.data.templates || []).find((x) => x.key === templateKey)
      v = fromSurvey(t ? { title: t.title, kind: t.kind, repeat: t.repeat, questions: t.questions } : { kind: 'custom', questions: [blankQuestion()] })
    }
    if (v) { setF(v); setStart(JSON.stringify(v)) }
  }, [isNew, existing.data, tpls.data, templateKey, f])

  const filters = f ? { entity_ids: f.entity_ids, location_ids: f.location_ids, department_ids: f.department_ids, worker_type: f.worker_type } : null
  const aud = useQuery({
    queryKey: ['survey-audience', filters], enabled: !!filters,
    queryFn: () => api.post('/api/surveys/admin/audience', filters).then((r) => r.data),
  })
  const body = () => ({
    title: f.title.trim(), kind: f.kind, intro: f.intro.en.trim() ? f.intro : null, anonymous: f.anonymous, whatsapp: f.whatsapp,
    entity_ids: f.entity_ids, location_ids: f.location_ids, department_ids: f.department_ids, worker_type: f.worker_type,
    opens_on: f.opens_on || null, closes_on: f.closes_on || null, repeat: f.repeat,
    questions: f.questions.map((q) => ({ kind: q.kind, required: q.required, text: q.text,
      options: q.options.map((o) => ({ key: o.key || undefined, text: o.text })) })),
  })
  const fieldId = (k) => {
    const m = k.match(/^questions\.(\d+)\.(kind|text|options)(?:\.(\d+))?$/)
    if (m) return m[3] != null ? `sb-q-${m[1]}-opt-${m[3]}` : m[2] === 'options' ? `sb-q-${m[1]}-options` : `sb-q-${m[1]}-${m[2]}`
    return { title: 'sb-title', closes_on: 'sb-closes_on', opens_on: 'sb-opens_on', repeat: 'sb-repeat', questions: 'sb-add-question',
      audience: 'sb-audience', intro: 'sb-intro', worker_type: 'sb-worker_type' }[k]
  }
  const onFail = (e, what) => {
    const r = splitErrors(e, (k) => !!fieldId(k), what)
    setErrors(r.fields)
    setError(r.text || (Object.keys(r.fields).length ? 'Please fix the marked fields.' : ''))
    toast.error(r.toast)
    setConfirm(false)
    focusFirst(Object.keys(r.fields).map(fieldId))
  }
  const saveReq = () => (isNew ? api.post('/api/surveys/admin', body()) : api.put(`/api/surveys/admin/${id}`, body())).then((r) => r.data)
  const save = useMutation({
    mutationFn: saveReq,
    onSuccess: (s) => { toast.success('Saved as a draft'); setErrors({}); setError(''); setStart(JSON.stringify(f)); refresh(); if (isNew) onSaved(s.id) },
    onError: (e) => onFail(e, 'Could not save'),
  })
  const open = useMutation({
    mutationFn: async () => {
      const s = await saveReq()
      return api.post(`/api/surveys/admin/${s.id}/open`).then((r) => r.data)
    },
    onSuccess: (s) => {
      toast.success(s.status === 'scheduled' ? `Scheduled: it opens on ${fmtDay(s.opens_on)}` : `Open: ${s.invited} people asked`)
      refresh()
      navigate(`/surveys/admin/${s.id}`)
    },
    onError: (e) => onFail(e, 'Could not open it'),
  })
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/surveys/admin/${id}`),
    onSuccess: () => { toast.success('Draft deleted'); refresh(); onClose() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not delete it').toast),
  })

  if (!isNew && existing.isError) return <LoadError error={existing.error} onRetry={existing.refetch} fallback="Could not load the survey" />
  if (!f) return <LoadingSpinner />
  if (!isNew && existing.data && existing.data.status !== 'draft') {
    return (
      <div className="card p-5 space-y-2">
        <p className="text-sm">This survey is {existing.data.status}: its questions and audience are fixed.</p>
        <Link to={`/surveys/admin/${id}`} className="btn-primary min-h-11 sm:min-h-0 inline-flex">See the Results</Link>
      </div>
    )
  }
  const set = (k) => (e) => {
    const v = e?.target ? (e.target.type === 'checkbox' ? e.target.checked : e.target.value) : e
    setF((o) => ({ ...o, [k]: v }))
    setErrors((x) => ({ ...x, [k]: undefined, ...(k.endsWith('_ids') || k === 'worker_type' ? { audience: undefined } : {}) }))
  }
  const setQ = (i, q) => setF((o) => ({ ...o, questions: o.questions.map((x, k) => (k === i ? q : x)) }))
  const move = (i, d) => setF((o) => {
    const qs = [...o.questions]
    const j = i + d
    if (j < 0 || j >= qs.length) return o
    ;[qs[i], qs[j]] = [qs[j], qs[i]]
    return { ...o, questions: qs }
  })
  const busy = save.isPending || open.isPending
  const a = aud.data
  const fieldsOk = (opening) => {
    const errs = checkSurvey(f, opening)
    setErrors(errs)
    if (!Object.keys(errs).length) return true
    setError('Please fix the marked fields.')
    focusFirst(Object.keys(errs).map(fieldId))
    return false
  }
  const close = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onClose() }
  return (
    <form className="space-y-4" noValidate onSubmit={(e) => { e.preventDefault(); setError(''); if (fieldsOk(false)) save.mutate() }} data-testid="sb-form">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={close} className="inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm text-slate-500 hover:text-slate-800 me-auto">
          <X size={15} aria-hidden="true" /> Back to the List
        </button>
        <span className="text-xs text-slate-500">{isNew ? 'New survey' : 'Draft'}</span>
      </div>

      <section className="card p-4 space-y-3" aria-labelledby="sb-basics">
        <h2 id="sb-basics" className="section-title mb-0 flex items-center gap-1.5"><FileEdit size={15} className="text-brand-600" aria-hidden="true" /> The Survey</h2>
        <div>
          <label htmlFor="sb-title" className="label label-req">Title</label>
          <input id="sb-title" className="input min-h-11 sm:min-h-0" value={f.title} maxLength={160} onChange={set('title')} {...errProps('sb-title', errors.title)} data-testid="sb-title" />
          <FieldError id="sb-title-error" text={errors.title} />
        </div>
        <LangText id="sb-intro" label="Introduction (optional)" value={f.intro} multiline max={1000} onChange={set('intro')} error={errors.intro}
          placeholder="Why we ask, and what happens with the answers" />
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="sb-opens_on" className="label">Opens</label>
            <input id="sb-opens_on" type="date" className="input min-h-11 sm:min-h-0" value={f.opens_on} onChange={set('opens_on')} {...errProps('sb-opens_on', errors.opens_on)} />
            <FieldError id="sb-opens_on-error" text={errors.opens_on} />
          </div>
          <div>
            <label htmlFor="sb-closes_on" className="label label-req">Last day to answer</label>
            <input id="sb-closes_on" type="date" className="input min-h-11 sm:min-h-0" value={f.closes_on} min={f.opens_on || undefined} onChange={set('closes_on')} {...errProps('sb-closes_on', errors.closes_on)} data-testid="sb-closes_on" />
            <FieldError id="sb-closes_on-error" text={errors.closes_on} />
          </div>
          <div>
            <label htmlFor="sb-repeat" className="label flex items-center gap-1"><Repeat size={12} aria-hidden="true" /> Repeat</label>
            <select id="sb-repeat" className="input min-h-11 sm:min-h-0" value={f.repeat} onChange={set('repeat')} {...errProps('sb-repeat', errors.repeat)} data-testid="sb-repeat">
              {Object.entries(REPEAT_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <FieldError id="sb-repeat-error" text={errors.repeat} />
          </div>
        </div>
        {f.repeat !== 'none' && <p className="text-xs text-slate-500">When a round closes the next one opens a {f.repeat === 'monthly' ? 'month' : 'quarter'} after this one, with the same questions; the results show the trend.</p>}
        <div className="grid gap-2 sm:grid-cols-2">
          <label className={`rounded-lg border p-3 flex items-start gap-2 text-sm ${f.anonymous ? 'border-emerald-200 bg-emerald-50/50' : 'border-amber-300 bg-amber-50'}`}>
            <input type="checkbox" className="h-4 w-4 mt-0.5" checked={f.anonymous} onChange={set('anonymous')} data-testid="sb-anonymous" />
            <span>
              <span className="font-medium flex items-center gap-1">{f.anonymous ? <Lock size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />} Anonymous</span>
              <span className="block text-xs text-slate-600">{f.anonymous
                ? 'Nobody, HR included, sees who answered what. Groups of fewer than 5 answers are hidden.'
                : 'Named: you will see each person’s answers. The survey says so at the top.'}</span>
            </span>
          </label>
          <label className="rounded-lg border border-slate-200 p-3 flex items-start gap-2 text-sm">
            <input type="checkbox" className="h-4 w-4 mt-0.5" checked={f.whatsapp} onChange={set('whatsapp')} data-testid="sb-whatsapp" />
            <span>
              <span className="font-medium flex items-center gap-1"><MessageCircle size={13} aria-hidden="true" /> Also send the link on WhatsApp</span>
              <span className="block text-xs text-slate-600">Only to people who said yes to WhatsApp messages; everyone is told in the app.</span>
            </span>
          </label>
        </div>
      </section>

      <section className="card p-4 space-y-3" aria-labelledby="sb-who">
        <h2 id="sb-who" className="section-title mb-0 flex items-center gap-1.5"><Users size={15} className="text-brand-600" aria-hidden="true" /> Who Is Asked</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Checks id="sb-entities" legend="Entities" options={(ents.data || []).map((e) => ({ id: e.id, name: e.name }))} value={f.entity_ids} onChange={set('entity_ids')} />
          <Checks id="sb-sites" legend="Sites" options={(sites.data || []).map((s) => ({ id: s.id, name: s.name }))} value={f.location_ids} onChange={set('location_ids')} />
          <Checks id="sb-depts" legend="Departments" options={(depts.data?.departments || []).map((d) => ({ id: d.id, name: d.name }))} value={f.department_ids} onChange={set('department_ids')} />
          <div>
            <label htmlFor="sb-worker_type" className="label">Who</label>
            <select id="sb-worker_type" className="input min-h-11 sm:min-h-0" value={f.worker_type} onChange={set('worker_type')} data-testid="sb-worker_type">
              {WORKER_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
        </div>
        <div id="sb-audience" tabIndex={-1} className="text-sm" data-testid="sb-audience" aria-live="polite">
          {aud.isLoading ? <span className="text-slate-500">Counting…</span> : a ? (
            <>
              <p><strong data-testid="sb-audience-count">{a.count}</strong> active {a.count === 1 ? 'person' : 'people'}: {a.staff} staff, {a.workers} shop floor.</p>
              {f.anonymous && a.small && a.count > 0 && (
                <p className="text-amber-800 flex items-center gap-1 text-xs mt-1"><AlertTriangle size={12} aria-hidden="true" /> Fewer than 5 people: the results of an anonymous survey will stay hidden.</p>
              )}
            </>
          ) : null}
          <FieldError id="sb-audience-error" text={errors.audience} />
        </div>
      </section>

      <section className="space-y-2" aria-labelledby="sb-qs">
        <h2 id="sb-qs" className="section-title mb-0 flex items-center gap-1.5"><ClipboardList size={15} className="text-brand-600" aria-hidden="true" /> Questions ({f.questions.length})</h2>
        <ol className="space-y-3" data-testid="sb-questions">
          {f.questions.map((q, i) => (
            <QuestionEditor key={q.uid} q={q} i={i} count={f.questions.length} errors={errors} onChange={(x) => setQ(i, x)} onMove={(d) => move(i, d)}
              onRemove={() => setF((o) => ({ ...o, questions: o.questions.filter((_, k) => k !== i) }))} />
          ))}
        </ol>
        <FieldError id="sb-questions-error" text={errors.questions} />
        <div className="flex flex-wrap gap-2">
          {QUESTION_KINDS.map(([k, l], n) => (
            <button key={k} type="button" id={n === 0 ? 'sb-add-question' : undefined} className="btn-secondary min-h-11 sm:min-h-0 text-sm"
              onClick={() => { setF((o) => ({ ...o, questions: [...o.questions, blankQuestion(k)] })); setErrors((x) => ({ ...x, questions: undefined })) }}
              data-testid={`sb-add-${k}`}>
              <Plus size={14} aria-hidden="true" /> {ADD_LABEL[k] || l.split(' (')[0]}
            </button>
          ))}
        </div>
      </section>

      <div className="card p-4 space-y-3">
        <FormError text={error} testid="sb-error" />
        {confirm ? (
          <div className="rounded-lg bg-brand-50 p-3 space-y-2" role="alertdialog" aria-labelledby="sb-confirm-text">
            <p id="sb-confirm-text" className="text-sm text-slate-800">
              {f.opens_on > todayIso() ? `Schedule it to open on ${fmtDay(f.opens_on)} for ${a?.count ?? '?'} people?`
                : `Open it now and ask ${a?.count ?? '?'} people (in the app${f.whatsapp ? ', and on WhatsApp if they opted in' : ''})?`} The questions can’t be changed after.
            </p>
            <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirm(false)} disabled={busy}>Back</button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => open.mutate()} disabled={busy} data-testid="sb-open-yes">
                {open.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Rocket size={15} aria-hidden="true" />} {open.isPending ? 'Opening…' : 'Open'}
              </button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:flex sm:flex-wrap sm:justify-end gap-2">
            {!isNew && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700 sm:me-auto" onClick={() => remove.mutate()} disabled={busy || remove.isPending} data-testid="sb-delete">
                <Trash2 size={15} aria-hidden="true" /> Delete Draft
              </button>
            )}
            <button type="submit" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="sb-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Draft'}
            </button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => { setError(''); if (fieldsOk(true)) setConfirm(true) }} data-testid="sb-open">
              <Rocket size={15} aria-hidden="true" /> Open the Survey…
            </button>
          </div>
        )}
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the list and the template picker */

function NewPicker({ onPick, onClose }) {
  const tpls = useQuery({ queryKey: ['survey-templates'], queryFn: () => api.get('/api/surveys/admin/templates').then((r) => r.data), staleTime: 300_000 })
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sv-new-title" data-testid="sv-new">
      <div className="flex items-center gap-2">
        <h2 id="sv-new-title" className="section-title mb-0 me-auto flex items-center gap-1.5"><Sparkles size={15} className="text-brand-600" aria-hidden="true" /> Start From</h2>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-2" onClick={onClose} aria-label="Close"><X size={15} aria-hidden="true" /></button>
      </div>
      {tpls.isLoading ? <LoadingSpinner size="sm" /> : tpls.isError ? <LoadError error={tpls.error} onRetry={tpls.refetch} compact /> : (
        <ul className="grid gap-2 sm:grid-cols-2">
          {tpls.data.templates.map((t) => {
            const Icon = TEMPLATE_ICON[t.key] || ClipboardList
            return (
              <li key={t.key}>
                <button type="button" onClick={() => onPick(t.key)} data-testid={`sv-tpl-${t.key}`}
                  className="w-full text-start rounded-lg border border-slate-200 p-3 min-h-11 hover:border-brand-300 hover:bg-brand-50/40 flex items-start gap-2">
                  <Icon size={18} className="text-brand-600 mt-0.5 shrink-0" aria-hidden="true" />
                  <span className="min-w-0">
                    <span className="block font-medium text-slate-900">{t.title}</span>
                    <span className="block text-xs text-slate-500">{t.description} · {t.question_count} questions · {REPEAT_LABEL[t.repeat]}</span>
                  </span>
                </button>
              </li>
            )
          })}
          <li>
            <button type="button" onClick={() => onPick('')} data-testid="sv-tpl-scratch"
              className="w-full text-start rounded-lg border border-dashed border-slate-300 p-3 min-h-11 hover:border-brand-300 flex items-start gap-2">
              <Plus size={18} className="text-slate-500 mt-0.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0">
                <span className="block font-medium text-slate-900">From Scratch</span>
                <span className="block text-xs text-slate-500">Write your own questions</span>
              </span>
            </button>
          </li>
        </ul>
      )}
    </section>
  )
}

export default function SurveysAdmin() {
  const [params, setParams] = useSearchParams()
  const edit = params.get('edit')
  const [picking, setPicking] = useState(false)
  const list = useQuery({ queryKey: ['surveys-admin'], queryFn: () => api.get('/api/surveys/admin').then((r) => r.data), enabled: !edit })
  const rows = useMemo(() => list.data || [], [list.data])

  if (edit) {
    return (
      <div className="space-y-4 max-w-5xl" data-testid="surveys-admin-page">
        <h1 className="page-title">Surveys</h1>
        <Builder key={edit} id={edit} templateKey={params.get('template') || ''}
          onSaved={(sid) => setParams({ edit: String(sid) })} onClose={() => setParams({})} />
      </div>
    )
  }
  return (
    <div className="space-y-4 max-w-5xl" data-testid="surveys-admin-page">
      <BackLink to="/surveys">My Surveys</BackLink>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 me-auto">
          <h1 className="page-title">Surveys</h1>
          <p className="text-sm text-slate-500 mt-0.5">Pulse, eNPS and engagement surveys. Anonymous by default: groups of fewer than 5 answers are never shown.</p>
        </div>
        {!picking && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setPicking(true)} data-testid="sv-new-open">
            <Plus size={15} aria-hidden="true" /> New Survey
          </button>
        )}
      </div>
      {picking && <NewPicker onClose={() => setPicking(false)} onPick={(key) => setParams({ edit: 'new', ...(key ? { template: key } : {}) })} />}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the surveys" />
      ) : !rows.length ? (
        <div className="card"><EmptyState icon={ClipboardList} title="No Surveys Yet" text="Start with the monthly pulse: 5 quick questions." testid="sv-admin-empty"
          action={!picking ? <button type="button" className="btn-primary" onClick={() => setPicking(true)}><Plus size={15} aria-hidden="true" /> New Survey</button> : null} /></div>
      ) : (
        <ul className="space-y-2" data-testid="sv-admin-list">
          {rows.map((s) => (
            <li key={s.id}>
              <Link to={s.status === 'draft' ? `/surveys/admin?edit=${s.id}` : `/surveys/admin/${s.id}`} data-testid={`sv-admin-row-${s.id}`}
                className="card p-3.5 flex items-center gap-3 min-h-11 hover:border-brand-300 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/20">
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="font-medium text-slate-900 break-words" dir="auto">{s.title}{s.round_no > 1 && <span className="text-slate-500 font-normal"> · round {s.round_no}</span>}</p>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                    <SurveyStatus status={s.status} />
                    <AnonBadge anonymous={s.anonymous} />
                    <span>{KIND_LABEL[s.kind] || s.kind}</span>
                    <span>· {s.question_count} questions</span>
                    {s.repeat !== 'none' && <span className="inline-flex items-center gap-0.5">· <Repeat size={11} aria-hidden="true" /> {REPEAT_LABEL[s.repeat]}</span>}
                    {s.opens_on && <span>· {fmtDay(s.opens_on)} – {fmtDay(s.closes_on)}</span>}
                    {s.whatsapp && <span className="inline-flex items-center gap-0.5">· <MessageCircle size={11} aria-hidden="true" /> WhatsApp</span>}
                  </div>
                  {s.status !== 'draft' && s.status !== 'scheduled' && (
                    <div className="max-w-xs"><ProgressBar value={s.rate || 0} label={`Response rate of ${s.title}`} /></div>
                  )}
                </div>
                <span className="text-xs text-slate-500 tabular-nums shrink-0 hidden sm:block">{s.status === 'draft' ? 'Edit' : `${s.answered} / ${s.invited}`}</span>
                <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
