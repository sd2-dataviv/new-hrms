import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { ArrowLeft, ArrowDown, ArrowUp, Loader2, Plus, Sparkles, Trash2, Upload, Languages } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { errorText } from '../services/errors'
import { FieldError } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { checkForm, checkField, focusFirstError, invalidProps } from '../services/validate'
import { CourseNudgeFields, nudgeBody, nudgeForm } from './LearningNudges'

/* Roadmap 34 J: HR's course editor (/learning/admin/courses/:id): the course, its items in order (text, PDF, images,
 * video upload up to 25 MB or a link, quiz questions with the right answers ticked), Hindi / Arabic versions, and
 * quiz questions drafted by the AI from a pasted policy (HR checks them before saving). English for HR. */

const KIND_LABEL = { text: 'Text', pdf: 'PDF', image: 'Image', video: 'Video', link: 'Link', question: 'Quiz question' }
const TR_LANGS = [['hi', 'Hindi'], ['ar', 'Arabic']]
let seq = 0
const key = () => { seq += 1; return `i${seq}` }

const blankItem = (kind = 'text') => ({ _k: key(), kind, title: '', body: '', url: '', q_kind: 'single', options: ['', ''], answer: [], tr: {}, file: null, file_langs: [] })
const toItem = (it) => ({
  _k: key(), id: it.id, kind: it.kind, title: it.title || '', body: it.body || '', url: it.url || '', q_kind: it.q_kind || 'single',
  options: it.options?.length ? it.options : ['', ''], answer: it.answer || [], tr: it.tr || {}, file: it.file, file_langs: it.file_langs || [],
})
const toForm = (c) => ({
  title: c?.title || '', category: c?.category || 'safety', description: c?.description || '', est_minutes: c?.est_minutes ?? '',
  pass_mark: c?.pass_mark ?? 70, max_attempts: c?.max_attempts ?? 3, validity_months: c?.validity_months ?? '',
  skill_id: c?.skill_id ?? '', skill_level: c?.skill_level ?? '', required_before_work: !!c?.required_before_work,
  is_active: c ? c.is_active : true, tr: c?.tr || {}, items: (c?.items || []).map(toItem),
  ...nudgeForm(c),
})
const num = (v) => (v === '' || v == null ? null : Number(v))

// The server's rules (services/learning.py save_course / _clean_item), checked before sending
function checkCourse(f) {
  const errs = checkForm(f, {
    title: { required: true, min: 2, max: 160, requiredText: 'A title of 2 to 160 characters' },
    pass_mark: { required: true, integer: true, minNum: 1, maxNum: 100, requiredText: '1 to 100 %' },
    max_attempts: { required: true, integer: true, minNum: 1, maxNum: 10, requiredText: '1 to 10 attempts' },
    validity_months: { integer: true, minNum: 0, maxNum: 120 },
    est_minutes: { integer: true, minNum: 0, maxNum: 1440 },
  })
  if (f.skill_id !== '' && f.skill_id != null && !f.skill_level) errs.skill_level = 'The level a pass gives: 1 to 4'
  if (f.items.length > 200) errs.items = 'At most 200 items'
  f.items.forEach((it, i) => {
    const url = it.url.trim()
    if (url && !/^https?:\/\//.test(url)) errs[`items.${i}.url`] = 'A link starting with https://'
    if (it.kind === 'text' && !it.body.trim()) errs[`items.${i}.body`] = 'Write the text'
    if (it.kind === 'link' && !url) errs[`items.${i}.url`] = 'The link'
    if (it.kind === 'question') {
      const b = checkField(it.body, { required: true, min: 3, max: 20000, requiredText: 'Write the question' })
      if (b) errs[`items.${i}.body`] = b
      if (it.options.length < 2 || it.options.length > 8 || it.options.some((o) => !o.trim())) errs[`items.${i}.options`] = '2 to 8 answers, none empty'
      else if (!it.answer.length || (it.q_kind === 'single' && it.answer.length !== 1)) errs[`items.${i}.answer`] = it.q_kind === 'single' ? 'Tick the right answer' : 'Tick the right answers'
    }
  })
  return errs
}

function body(f) {
  return {
    title: f.title.trim(), category: f.category, description: f.description.trim() || null, est_minutes: num(f.est_minutes),
    pass_mark: Number(f.pass_mark), max_attempts: Number(f.max_attempts), validity_months: num(f.validity_months),
    skill_id: num(f.skill_id), skill_level: f.skill_id ? num(f.skill_level) : null, required_before_work: f.required_before_work,
    is_active: f.is_active, tr: f.tr, ...nudgeBody(f),
    items: f.items.map((it) => ({
      ...(it.id ? { id: it.id } : {}), kind: it.kind, title: it.title.trim() || null, body: it.body.trim() || null, url: it.url.trim() || null,
      ...(it.kind === 'question' ? { q_kind: it.q_kind, options: it.options.map((o) => o.trim()), answer: it.answer } : {}),
      tr: Object.fromEntries(Object.entries(it.tr || {}).map(([lg, v]) => [lg, { title: v.title, body: v.body, url: v.url, options: v.options }])),
    })),
  }
}

function TrFields({ value, onChange, fields, options = 0, idp }) {
  return (
    <div className="space-y-2">
      {TR_LANGS.map(([lg, name]) => {
        const v = value?.[lg] || {}
        const set = (patch) => onChange({ ...(value || {}), [lg]: { ...v, ...patch } })
        return (
          <fieldset key={lg} className="rounded border border-slate-200 p-2 space-y-1.5">
            <legend className="px-1 text-xs font-semibold text-slate-500">{name}</legend>
            {fields.includes('title') && <input className="input text-sm" dir="auto" placeholder={`Title in ${name}`} aria-label={`Title in ${name}`} value={v.title || ''} onChange={(e) => set({ title: e.target.value })} />}
            {fields.includes('description') && <textarea className="input text-sm" rows={2} dir="auto" placeholder={`Description in ${name}`} aria-label={`Description in ${name}`} value={v.description || ''} onChange={(e) => set({ description: e.target.value })} />}
            {fields.includes('body') && <textarea className="input text-sm" rows={3} dir="auto" placeholder={`Text in ${name}`} aria-label={`Text in ${name}`} value={v.body || ''} onChange={(e) => set({ body: e.target.value })} />}
            {fields.includes('url') && <input className="input text-sm" dir="ltr" placeholder={`Link for ${name} speakers (optional)`} aria-label={`Link in ${name}`} value={v.url || ''} onChange={(e) => set({ url: e.target.value })} />}
            {options > 0 && Array.from({ length: options }).map((_, k) => (
              <input key={`${idp}-${lg}-${k}`} className="input text-sm" dir="auto" placeholder={`Answer ${k + 1} in ${name}`} aria-label={`Answer ${k + 1} in ${name}`}
                value={(v.options || [])[k] || ''} onChange={(e) => { const o = [...(v.options || [])]; while (o.length < options) o.push(''); o[k] = e.target.value; set({ options: o }) }} />
            ))}
          </fieldset>
        )
      })}
    </div>
  )
}

function FileUpload({ it, maxMb, onUploaded }) {
  const ref = useRef(null)
  const [lang, setLang] = useState('')
  const up = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post(`/api/learning/admin/items/${it.id}/file`, fd, { params: lang ? { lang } : {} }).then((r) => r.data)
    },
    onSuccess: (d) => { toast.success('File saved'); onUploaded(d) },
    onError: (e) => toast.error(errorText(e, 'Could not upload the file')),
  })
  if (!it.id) return <p className="text-xs text-amber-700">Save the course first, then upload the file here.</p>
  const accept = it.kind === 'pdf' ? 'application/pdf' : it.kind === 'image' ? 'image/jpeg,image/png,image/webp' : 'video/mp4,video/webm'
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {it.file ? <span className="text-slate-600">File: {it.file.name}</span> : <span className="text-slate-400">No file yet</span>}
      {it.file_langs?.length > 0 && <span className="text-xs text-slate-500">(also in {it.file_langs.join(', ')})</span>}
      <select className="input w-auto text-sm" value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Language of the file">
        <option value="">Main file</option>
        {TR_LANGS.map(([lg, name]) => <option key={lg} value={lg}>{name} version</option>)}
      </select>
      <input ref={ref} type="file" accept={accept} className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) up.mutate(f); e.target.value = '' }} />
      <button type="button" className="btn-secondary text-sm" onClick={() => ref.current?.click()} disabled={up.isPending} data-testid={`lrn-upload-${it.id}`}>
        {up.isPending ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} {up.isPending ? 'Uploading…' : `Upload (up to ${maxMb} MB)`}
      </button>
    </div>
  )
}

function ItemEditor({ it, i, count, set, move, remove, maxMb, err, errs = {} }) {
  const id = (k) => `lc-item-${i}-${k}`
  const at = (k) => errs[`items.${i}.${k}`]
  const [tr, setTr] = useState(false)
  const toggleAnswer = (k) => set({ answer: it.q_kind === 'single' ? [k] : (it.answer.includes(k) ? it.answer.filter((x) => x !== k) : [...it.answer, k].sort()) })
  return (
    <li className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`lrn-item-${i}`}>
      <div className="flex items-center gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 me-auto">{i + 1}. {KIND_LABEL[it.kind]}</span>
        <button type="button" className="p-1.5 rounded text-slate-500 hover:bg-slate-100" onClick={() => setTr(!tr)} aria-label={`Translations of item ${i + 1}`} title="Hindi / Arabic"><Languages size={15} /></button>
        <button type="button" className="p-1.5 rounded text-slate-500 hover:bg-slate-100 disabled:opacity-30" disabled={i === 0} onClick={() => move(-1)} aria-label={`Move item ${i + 1} up`}><ArrowUp size={15} /></button>
        <button type="button" className="p-1.5 rounded text-slate-500 hover:bg-slate-100 disabled:opacity-30" disabled={i === count - 1} onClick={() => move(1)} aria-label={`Move item ${i + 1} down`}><ArrowDown size={15} /></button>
        <button type="button" className="p-1.5 rounded text-slate-500 hover:text-red-600 hover:bg-red-50" onClick={remove} aria-label={`Remove item ${i + 1}`}><Trash2 size={15} /></button>
      </div>
      {it.kind === 'question' ? (
        <>
          <textarea id={id('body')} className="input" rows={2} placeholder="The question" aria-label={`Question ${i + 1}`} value={it.body} maxLength={20000}
            {...invalidProps(id('body'), at('body'))} onChange={(e) => set({ body: e.target.value })} />
          <FieldError id={`${id('body')}-error`} text={at('body')} />
          <div className="flex flex-wrap gap-3 text-sm">
            {[['single', 'One right answer'], ['multi', 'Several right answers']].map(([k, l]) => (
              <label key={k} className="flex items-center gap-1.5"><input type="radio" checked={it.q_kind === k} onChange={() => set({ q_kind: k, answer: k === 'single' ? it.answer.slice(0, 1) : it.answer })} /> {l}</label>
            ))}
          </div>
          <ul className="space-y-1">
            {it.options.map((o, k) => (
              <li key={k} className="flex items-center gap-2">
                <input type={it.q_kind === 'single' ? 'radio' : 'checkbox'} checked={it.answer.includes(k)} onChange={() => toggleAnswer(k)} aria-label={`Answer ${k + 1} is right`}
                  {...(k === 0 ? invalidProps(id('answer'), at('answer')) : {})} />
                <input className="input text-sm flex-1 min-w-0" placeholder={`Answer ${k + 1}`} aria-label={`Answer ${k + 1} of question ${i + 1}`} value={o} maxLength={300}
                  {...(at('options') && !o.trim() ? invalidProps(id('options'), at('options')) : {})}
                  onChange={(e) => set({ options: it.options.map((x, j) => (j === k ? e.target.value : x)) })} />
                <button type="button" className="p-1 text-slate-400 hover:text-red-600 disabled:opacity-30" disabled={it.options.length <= 2} aria-label={`Remove answer ${k + 1}`}
                  onClick={() => set({ options: it.options.filter((_, j) => j !== k), answer: it.answer.filter((x) => x !== k).map((x) => (x > k ? x - 1 : x)) })}><Trash2 size={13} /></button>
              </li>
            ))}
          </ul>
          <FieldError id={`${id('options')}-error`} text={at('options')} />
          <FieldError id={`${id('answer')}-error`} text={at('answer')} />
          {it.options.length < 8 && <button type="button" className="text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => set({ options: [...it.options, ''] })}>+ Add an Answer</button>}
          <p className="text-xs text-slate-400">Tick each right answer. The answers are never sent to the learner's phone.</p>
        </>
      ) : (
        <>
          <input className="input" placeholder="Title (optional)" aria-label={`Title of item ${i + 1}`} value={it.title} maxLength={200} onChange={(e) => set({ title: e.target.value })} />
          <textarea id={id('body')} className="input" rows={it.kind === 'text' ? 5 : 2} placeholder={it.kind === 'text' ? 'The text' : 'A note (optional)'} aria-label={`Text of item ${i + 1}`}
            maxLength={20000} {...invalidProps(id('body'), at('body'))} value={it.body} onChange={(e) => set({ body: e.target.value })} />
          <FieldError id={`${id('body')}-error`} text={at('body')} />
          {(it.kind === 'link' || it.kind === 'video') && (
            <>
              <input id={id('url')} className="input" dir="ltr" type="url" inputMode="url" maxLength={500} placeholder={it.kind === 'video' ? 'A YouTube / Drive link, or upload a file below' : 'https://'}
                aria-label={`Link of item ${i + 1}`} value={it.url} {...invalidProps(id('url'), at('url'))} onChange={(e) => set({ url: e.target.value })} />
              <FieldError id={`${id('url')}-error`} text={at('url')} />
            </>
          )}
          {['pdf', 'image', 'video'].includes(it.kind) && <FileUpload it={it} maxMb={maxMb} onUploaded={(d) => set({ file: d.file, file_langs: d.file_langs })} />}
        </>
      )}
      {err && !['body', 'url', 'options', 'answer'].some((k) => at(k)) && <p className="field-error" role="alert">{err}</p>}
      {tr && (
        <TrFields value={it.tr} onChange={(v) => set({ tr: v })} idp={it._k}
          fields={it.kind === 'question' ? ['body'] : ['title', 'body', ...(['link', 'video'].includes(it.kind) ? ['url'] : [])]}
          options={it.kind === 'question' ? it.options.length : 0} />
      )}
    </li>
  )
}

function AiDraft({ onAdd }) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [count, setCount] = useState(5)
  const draft = useMutation({
    mutationFn: () => api.post('/api/learning/admin/ai-questions', { text, count: Number(count) }).then((r) => r.data),
    onSuccess: (d) => { onAdd(d.questions); toast.success(`${d.questions.length} questions added: check them before saving`); setOpen(false); setText('') },
    onError: (e) => toast.error(errorText(e, 'The AI could not draft questions')),
  })
  if (!open) return <button type="button" className="btn-secondary text-sm" onClick={() => setOpen(true)} data-testid="lrn-ai"><Sparkles size={14} /> Draft Questions with AI</button>
  return (
    <div className="card p-3 space-y-2 border-brand-200">
      <label className="label label-req" htmlFor="lrn-ai-text">Paste the policy or procedure</label>
      <textarea id="lrn-ai-text" className="input" rows={6} value={text} onChange={(e) => setText(e.target.value)} maxLength={20000} aria-describedby="lrn-ai-hint" />
      <p id="lrn-ai-hint" className="text-xs text-slate-500">At least a paragraph (80 characters or more){text.trim().length < 80 ? `: ${text.trim().length} so far` : ''}.</p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm" htmlFor="lrn-ai-n">Questions</label>
        <input id="lrn-ai-n" type="number" min={1} max={15} step={1} inputMode="numeric" className="input w-20" value={count} onChange={(e) => setCount(e.target.value)} />
        <button type="button" className="btn-primary text-sm" disabled={draft.isPending || text.trim().length < 80 || !(Number.isInteger(Number(count)) && Number(count) >= 1 && Number(count) <= 15)} onClick={() => draft.mutate()}>
          {draft.isPending ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} {draft.isPending ? 'Drafting…' : 'Draft'}
        </button>
        <button type="button" className="btn-secondary text-sm" onClick={() => setOpen(false)}>Close</button>
      </div>
      <p className="text-xs text-slate-400">The company's own AI model writes drafts from this text only. Check every question and answer.</p>
    </div>
  )
}

export default function LearningCourseEditor() {
  const { id } = useParams()
  const isNew = id === 'new'
  const navigate = useNavigate()
  const qc = useQueryClient()
  const meta = useQuery({ queryKey: ['learning-meta'], queryFn: () => api.get('/api/learning/admin/meta').then((r) => r.data) })
  const q = useQuery({ queryKey: ['learning-admin-course', id], queryFn: () => api.get(`/api/learning/admin/courses/${id}`).then((r) => r.data), enabled: !isNew })
  const [f, setF] = useState(null)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [showTr, setShowTr] = useState(false)
  useEffect(() => { if (isNew && !f) setF(toForm(null)); if (!isNew && q.data) setF(toForm(q.data)) }, [isNew, q.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: () => (isNew ? api.post('/api/learning/admin/courses', body(f)) : api.put(`/api/learning/admin/courses/${id}`, body(f))).then((r) => r.data),
    onSuccess: (d) => {
      toast.success('Course saved')
      setErrors({})
      setFormErr('')
      qc.invalidateQueries({ queryKey: ['learning-admin-courses'] })
      qc.setQueryData(['learning-admin-course', String(d.id)], d)
      if (isNew) navigate(`/learning/admin/courses/${d.id}`, { replace: true })
      else setF(toForm(d))
    },
    onError: (e) => {
      const r = splitErrors(e, (k) => ['title', 'category', 'pass_mark', 'max_attempts', 'validity_months', 'skill_id', 'skill_level', 'est_minutes', 'items'].includes(k) || k.startsWith('items.'), 'Could not save the course')
      setErrors(r.fields)
      setFormErr(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  if (!isNew && q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  if (!f || meta.isLoading) return <LoadingSpinner />
  const m = meta.data || {}
  const set = (patch) => { setF({ ...f, ...patch }); const ks = Object.keys(patch); setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !ks.includes(k)))) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkCourse(f)
    setErrors(errs)
    setFormErr(Object.keys(errs).length ? 'Please fix the marked fields.' : '')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const fe = (k) => <FieldError id={`lc-${k}-error`} text={errors[k]} />
  const setItem = (i, patch) => {
    setF({ ...f, items: f.items.map((x, j) => (j === i ? { ...x, ...patch } : x)) })
    setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !k.startsWith(`items.${i}.`))))
  }
  const move = (i, d) => { const items = [...f.items]; const [x] = items.splice(i, 1); items.splice(i + d, 0, x); set({ items }) }
  const err = (k) => errors[k]
  const itemErr = (i) => Object.entries(errors).find(([k]) => k.startsWith(`items.${i}.`))?.[1]
  return (
    <div className="space-y-5 max-w-3xl" data-testid="lrn-course-editor">
      <Link to="/learning/admin" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline"><ArrowLeft size={14} /> Learning Admin</Link>
      <h1 className="page-title [overflow-wrap:anywhere]">{isNew ? 'New Course' : f.title || 'Course'}</h1>
      <form className="space-y-5" noValidate onSubmit={submit}>
        <section className="card p-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="sm:col-span-2">
            <label className="label label-req" htmlFor="lc-title">Title</label>
            <input id="lc-title" className="input" maxLength={160} value={f.title} onChange={(e) => set({ title: e.target.value })} data-testid="lc-title" {...invalidProps('lc-title', err('title'))} />
            {fe('title')}
          </div>
          <div>
            <label className="label" htmlFor="lc-cat">Category</label>
            <select id="lc-cat" className="input" value={f.category} onChange={(e) => set({ category: e.target.value })}>
              {(m.categories || []).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="lc-min">Takes about (minutes)</label>
            <input id="lc-min" type="number" min={1} max={1440} step={1} inputMode="numeric" className="input" value={f.est_minutes} onChange={(e) => set({ est_minutes: e.target.value })} {...invalidProps('lc-min', err('est_minutes'))} />
            <FieldError id="lc-min-error" text={err('est_minutes')} />
          </div>
          <div className="sm:col-span-2">
            <label className="label" htmlFor="lc-desc">Description</label>
            <textarea id="lc-desc" className="input" rows={2} maxLength={5000} value={f.description} onChange={(e) => set({ description: e.target.value })} />
          </div>
          <div>
            <label className="label label-req" htmlFor="lc-pass">Pass mark (%)</label>
            <input id="lc-pass" type="number" min={1} max={100} step={1} inputMode="numeric" className="input" value={f.pass_mark} onChange={(e) => set({ pass_mark: e.target.value })} {...invalidProps('lc-pass', err('pass_mark'))} />
            <FieldError id="lc-pass-error" text={err('pass_mark')} />
          </div>
          <div>
            <label className="label label-req" htmlFor="lc-att">Attempts</label>
            <input id="lc-att" type="number" min={1} max={10} step={1} inputMode="numeric" className="input" value={f.max_attempts} onChange={(e) => set({ max_attempts: e.target.value })} {...invalidProps('lc-att', err('max_attempts'))} />
            <FieldError id="lc-att-error" text={err('max_attempts')} />
          </div>
          <div>
            <label className="label" htmlFor="lc-valid">Valid for (months)</label>
            <input id="lc-valid" type="number" min={1} max={120} step={1} inputMode="numeric" className="input" placeholder="Empty: never expires" value={f.validity_months} onChange={(e) => set({ validity_months: e.target.value })} {...invalidProps('lc-valid', err('validity_months'))} />
            <FieldError id="lc-valid-error" text={err('validity_months')} />
            <p className="text-xs text-slate-400 mt-1">Assigned again 30 days before it expires.</p>
          </div>
          <div>
            <label className="label" htmlFor="lc-skill">Skill a pass sets (skills matrix)</label>
            <select id="lc-skill" className="input" value={f.skill_id} onChange={(e) => set({ skill_id: e.target.value })}>
              <option value="">None</option>
              {(m.skills || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            {f.skill_id !== '' && (
              <select id="lc-skill-level" className="input mt-1" value={f.skill_level} onChange={(e) => set({ skill_level: e.target.value })} aria-label="Skill level" {...invalidProps('lc-skill-level', err('skill_level'))}>
                <option value="">Level…</option>
                {(m.skill_levels || []).map((l) => <option key={l.level} value={l.level}>{l.level}: {l.label}</option>)}
              </select>
            )}
            <FieldError id="lc-skill-level-error" text={err('skill_id') || err('skill_level')} />
          </div>
          <label className="flex items-start gap-2 text-sm sm:col-span-2">
            <input type="checkbox" className="mt-1" checked={f.required_before_work} onChange={(e) => set({ required_before_work: e.target.checked })} data-testid="lc-before-work" />
            <span>Required before work (the safety induction). When the company's rule is on (Settings), a punch before this is passed is recorded but flagged.</span>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.is_active} onChange={(e) => set({ is_active: e.target.checked })} /> Active
          </label>
          <div className="sm:col-span-2">
            <button type="button" className="text-sm text-brand-700 hover:underline inline-flex items-center gap-1" onClick={() => setShowTr(!showTr)}><Languages size={14} /> Title and description in Hindi / Arabic</button>
            {showTr && <div className="mt-2"><TrFields value={f.tr} onChange={(v) => set({ tr: v })} fields={['title', 'description']} idp="course" /></div>}
          </div>
        </section>

        <CourseNudgeFields f={f} set={set} />

        <section className="space-y-3">
          <h2 className="section-title">Content and Quiz</h2>
          {f.lms && <p className="text-xs text-brand-900 bg-brand-50 rounded-md p-2" role="note" data-testid="course-lms">Linked to {f.lms.name} (course {f.lms.external_id}): it passes when {f.lms.name} reports a completion, a quiz, a trainer's mark, or HR's note. Opening the link does not pass it.</p>}
          <p className="text-xs text-slate-500">Learners go through the items in this order, then the quiz. A course without questions is passed by going through every item.</p>
          {!f.lms && f.items.some((x) => x.kind === 'link') && !f.items.some((x) => x.kind === 'question') && (
            <p className="text-xs text-amber-800 bg-amber-50 rounded-md p-2" role="note" data-testid="course-hr-marks">This course has an outside link and no question: opening it does not pass it. HR marks each person complete under Assignments, or add a question.</p>
          )}
          <ol className="space-y-3">
            {f.items.map((it, i) => (
              <ItemEditor key={it._k} it={it} i={i} count={f.items.length} set={(p) => setItem(i, p)} move={(d) => move(i, d)}
                remove={() => { setF({ ...f, items: f.items.filter((_, j) => j !== i) }); setErrors({}) }} maxMb={m.max_file_mb || 25} err={itemErr(i)} errs={errors} />
            ))}
          </ol>
          <div className="flex flex-wrap gap-2">
            {Object.keys(KIND_LABEL).map((k) => (
              <button key={k} type="button" className="btn-secondary text-sm" onClick={() => set({ items: [...f.items, blankItem(k)] })} data-testid={`lrn-add-${k}`}>
                <Plus size={14} /> {KIND_LABEL[k]}
              </button>
            ))}
          </div>
          <AiDraft onAdd={(qs) => set({ items: [...f.items, ...qs.map((x) => ({ ...blankItem('question'), body: x.body, q_kind: x.q_kind, options: x.options, answer: x.answer }))] })} />
        </section>

        {errors.items && <p className="field-error" role="alert">{errors.items}</p>}
        <FormError text={formErr} testid="lc-error" />
        <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="lc-save">
          {save.isPending && <Loader2 size={14} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save the Course'}
        </button>
      </form>
    </div>
  )
}
