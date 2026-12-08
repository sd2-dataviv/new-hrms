import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Pencil, Archive, ArchiveRestore, Loader2, X, FileText } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError } from '../../services/validate'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { errProps, fmtDay } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import {
  Field, Empty, Badge, I18nFields, i18nToApi, QuestionsEditor, SkillsEditor, RoundsEditor, questionsFromApi, questionsToApi,
  skillsFromApi, skillsToApi, roundsFromApi, roundsToApi, numOrNull, idOrNull, useGrades, useTemplates, usePeople, staffOnly, editorErrors,
} from '../../components/hiringCommon'

const FIELDS = ['name', 'designation', 'description', 'experience_min', 'education', 'grade_id', 'entity_id', 'i18n']
// routers/recruit.py TemplateIn; a name and a designation to make one
const RULES = {
  name: { required: true, requiredText: 'A name, e.g. Welder (standard)', min: 2, max: 120 },
  designation: { required: true, requiredText: 'The designation it is for', min: 2, max: 100 },
  description: { max: 10000 },
  experience_min: { number: true, minNum: 0, maxNum: 50 },
  education: { max: 200 },
}

function TemplateForm({ t, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({
    name: t?.name || '', designation: t?.designation || '', description: t?.description || '',
    experience_min: t?.experience_min ?? '', education: t?.education || '', grade_id: t?.grade_id ? String(t.grade_id) : '',
    entity_id: t?.entity_id ? String(t.entity_id) : '', i18n: t?.i18n || {},
  }))
  const [v, setV] = useState(start)
  const [questions, setQuestions] = useState(() => questionsFromApi(t?.questions))
  const [skills, setSkills] = useState(() => skillsFromApi(t?.skills))
  const [rounds, setRounds] = useState(() => roundsFromApi(t?.rounds))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const grades = useGrades()
  const people = usePeople()
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: v.name.trim(), designation: v.designation.trim(), description: v.description.trim() || null, experience_min: numOrNull(v.experience_min),
        education: v.education.trim() || null, grade_id: idOrNull(v.grade_id), entity_id: idOrNull(v.entity_id), i18n: i18nToApi(v.i18n),
        questions: questionsToApi(questions), skills: skillsToApi(skills), rounds: roundsToApi(rounds),
      }
      return (t ? api.put(`/api/recruit/templates/${t.id}`, body) : api.post('/api/recruit/templates', body)).then((r) => r.data)
    },
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${x.name} saved`); onClose() },
    onError: (e) => {
      const x = splitErrors(e, (k) => FIELDS.includes(k) || /^(questions|skills|rounds)(\.|$)/.test(k), 'Could not save the template')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = { ...checkForm(v, RULES), ...editorErrors(questions, skills, rounds) }
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const [startLists] = useState(() => JSON.stringify([questions, skills, rounds]))
  const dirty = Object.keys(start).some((k) => v[k] !== start[k]) || JSON.stringify([questions, skills, rounds]) !== startLists
  const close = () => confirmDiscard(dirty) && onClose()
  // an editor change clears its own errors
  const edited = (setter, prefix) => (x) => { setter(x); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith(prefix)))) }
  const busy = save.isPending
  const f = (k) => `tf-${k}`
  const inp = (k) => ({ id: f(k), className: 'input', value: v[k], onChange: set(k), disabled: busy, ...errProps(f(k), errs[k]) })
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="template-form">
      <div className="flex items-center gap-2">
        <h2 className="font-semibold text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]">{t ? `Edit ${t.name}` : 'New Template'}</h2>
        <button type="button" onClick={close} className="p-2 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label="Close the form"><X size={18} /></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field id={f('name')} label="Name" required error={errs.name}><input {...inp('name')} maxLength={120} /></Field>
        <Field id={f('designation')} label="Designation" required error={errs.designation}><input {...inp('designation')} maxLength={100} placeholder="Welder" /></Field>
        <Field id={f('entity_id')} label="Company" error={errs.entity_id}>
          <select {...inp('entity_id')}>
            <option value="">All companies</option>
            {(entities.data || []).map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
        </Field>
        <Field id={f('experience_min')} label="Experience (years, at least)" error={errs.experience_min}><input {...inp('experience_min')} type="number" min="0" max="50" step="0.5" inputMode="decimal" /></Field>
        <Field id={f('education')} label="Education" error={errs.education}><input {...inp('education')} maxLength={200} /></Field>
        <Field id={f('grade_id')} label="Grade" error={errs.grade_id}>
          <select {...inp('grade_id')}><option value="">—</option>{(grades.data || []).map((g) => <option key={g.id} value={g.id}>{g.name} ({g.currency})</option>)}</select>
        </Field>
      </div>
      <Field id={f('description')} label="Description" error={errs.description}><textarea {...inp('description')} rows={5} maxLength={10000} /></Field>
      <I18nFields idPrefix="tf-i18n" value={v.i18n} onChange={(x) => setV((y) => ({ ...y, i18n: x }))} disabled={busy} />
      <QuestionsEditor value={questions} onChange={edited(setQuestions, 'questions')} errors={errs} idPrefix="tf-q" disabled={busy} />
      <hr className="border-slate-100" />
      <SkillsEditor value={skills} onChange={edited(setSkills, 'skills')} errors={errs} idPrefix="tf-sk" disabled={busy} />
      <hr className="border-slate-100" />
      <RoundsEditor value={rounds} onChange={edited(setRounds, 'rounds')} errors={errs} idPrefix="tf-rd" disabled={busy} people={staffOnly(people.data)} />
      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
        <div className="me-auto min-w-0"><FormError text={formErr} /></div>
        <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="template-save">{busy && <Loader2 size={15} className="animate-spin" />} {busy ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

export default function Templates() {
  const qc = useQueryClient()
  const [showOff, setShowOff] = useState(false)
  const [editing, setEditing] = useState(null)
  const list = useTemplates(showOff ? null : true)
  const toggle = useMutation({
    mutationFn: (t) => (t.is_active ? api.post(`/api/recruit/templates/${t.id}/archive`) : api.put(`/api/recruit/templates/${t.id}`, { is_active: true })).then((r) => r.data),
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${t.name} ${t.is_active ? 'back in use' : 'archived'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not change the template')),
  })
  if (editing) return <TemplateForm t={editing.id ? editing : null} onClose={() => setEditing(null)} />
  const rows = list.data || []
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-slate-500 me-auto">One per designation: a new vacancy copies its description, questions, skills and rounds.</p>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} /> Show archived</label>
        <button type="button" className="btn-primary" onClick={() => setEditing({})} data-testid="template-new"><Plus size={16} /> New Template</button>
      </div>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} /> : rows.length === 0 ? (
        <Empty icon={FileText} title="No Templates Yet" text="Make one per designation: a new vacancy copies its description, questions, skills and rounds."
          action={<button type="button" className="btn-primary" onClick={() => setEditing({})}><Plus size={16} /> New Template</button>} />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[720px]">
            <thead className="table-head"><tr>
              {['Template', 'Designation', 'Questions', 'Skills', 'Rounds', 'Updated', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-3 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((t) => (
                <tr key={t.id} className={t.is_active ? '' : 'opacity-60'} data-testid="template-row">
                  <td className="px-4 py-3 font-medium text-slate-900 max-w-[16rem] [overflow-wrap:anywhere]">{t.name} {!t.is_active && <Badge>archived</Badge>}</td>
                  <td className="px-4 py-3 text-slate-600 max-w-[14rem] [overflow-wrap:anywhere]">{t.designation}</td>
                  <td className="px-4 py-3 tabular-nums">{t.questions.length}{t.questions.some((q) => q.knockout) ? ` (${t.questions.filter((q) => q.knockout).length} knock-out)` : ''}</td>
                  <td className="px-4 py-3 tabular-nums">{t.skills.length}</td>
                  <td className="px-4 py-3 tabular-nums">{t.rounds.length}</td>
                  <td className="px-4 py-3 text-slate-500 whitespace-nowrap">{fmtDay(t.updated_at)}</td>
                  <td className="px-4 py-3">
                    <div className="flex justify-end gap-1">
                      <button type="button" className="p-2 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" aria-label={`Edit ${t.name}`} onClick={() => setEditing(t)}><Pencil size={15} /></button>
                      <button type="button" className="p-2 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" disabled={toggle.isPending}
                        aria-label={t.is_active ? `Archive ${t.name}` : `Use ${t.name} again`} onClick={() => toggle.mutate(t)}>
                        {t.is_active ? <Archive size={15} /> : <ArchiveRestore size={15} />}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
