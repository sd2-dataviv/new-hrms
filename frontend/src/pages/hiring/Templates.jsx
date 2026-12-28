import { Fragment, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Plus, Pencil, Archive, ArchiveRestore, Loader2, X, FileText, History, Paperclip, Upload, Trash2, Eye, RotateCcw, Check, Undo2,
  MessageSquarePlus, ChevronDown, ChevronRight, AlertTriangle, Send,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorCode, errorText } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError } from '../../services/validate'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { Modal } from '../../components/salaryCommon'
import { errProps, fmtDay, fmtWhen } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import {
  Field, Empty, Badge, ConfirmDialog, FileViewer, QUESTION_KINDS, I18nFields, i18nToApi, QuestionsEditor, SkillsEditor, RoundsEditor,
  questionsFromApi, questionsToApi, skillsFromApi, skillsToApi, roundsFromApi, roundsToApi, numOrNull, idOrNull, useGrades, useTemplates,
  usePeople, staffOnly, editorErrors,
} from '../../components/hiringCommon'
import { usePendingProposals } from './ProposalsBadge'

const FIELDS = ['name', 'designation', 'description', 'experience_min', 'education', 'grade_id', 'entity_id', 'i18n', 'version_note']
// routers/recruit.py TemplateIn; a name and a designation to make one
const RULES = {
  name: { required: true, requiredText: 'A name, e.g. Welder (standard)', min: 2, max: 120 },
  designation: { required: true, requiredText: 'The designation it is for', min: 2, max: 100 },
  description: { max: 10000 },
  experience_min: { number: true, minNum: 0, maxNum: 50 },
  education: { max: 200 },
  version_note: { max: 300 },
}

function TemplateForm({ t, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({
    name: t?.name || '', designation: t?.designation || '', description: t?.description || '',
    experience_min: t?.experience_min ?? '', education: t?.education || '', grade_id: t?.grade_id ? String(t.grade_id) : '',
    entity_id: t?.entity_id ? String(t.entity_id) : '', i18n: t?.i18n || {}, version_note: '',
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
        ...(t && v.version_note.trim() ? { version_note: v.version_note.trim() } : {}),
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
        <h2 className="font-semibold text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]">
          {t ? `Edit ${t.name}` : 'New Template'}{t && <span className="ms-2 text-sm font-normal text-slate-500">Version {t.version || 1}</span>}
        </h2>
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
      {t && (
        <Field id={f('version_note')} label="What Changed" hint="optional: kept with the new version, under Versions" error={errs.version_note}>
          <input {...inp('version_note')} maxLength={300} placeholder="e.g. Added the night-shift question" data-testid="p11-template-version-note" />
        </Field>
      )}
      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
        <div className="me-auto min-w-0"><FormError text={formErr} /></div>
        <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="template-save">{busy && <Loader2 size={15} className="animate-spin" />} {busy ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────── §77: versions, the JD document, managers' proposals */

const FIELD_LABEL = {
  name: 'Name', designation: 'Designation', description: 'Description', i18n: 'Hindi and Arabic Text', questions: 'Screening Questions',
  skills: 'Skills', rounds: 'Interview Rounds', experience_min: 'Experience', education: 'Education', grade_id: 'Grade',
}
const PROPOSAL_STATUS = { pending: ['Waiting for HR', 'blue'], approved: ['Approved', 'green'], returned: ['Returned', 'amber'], withdrawn: ['Withdrawn', 'slate'] }
const PROPOSALS = '/api/recruit/template-proposals'
const MAX_JD = 8 * 1024 * 1024
const ICON_BTN = 'btn-icon sm:min-h-9 sm:min-w-9 text-slate-500 hover:text-brand-700 hover:bg-slate-100'
const ROW_BTN = 'btn-secondary text-xs py-1 min-h-11 sm:min-h-9'
const CHANGED_SINCE = 'HR changed this part of the template after it was proposed, so it cannot be approved as it is. Return it with a comment: they can propose again on the new words.'
const OWN = 'This is your own proposal: another HR person decides it.'

// empty text, an empty list and nothing count as the same; objects compare whatever their key order
const norm = (x) => (x === undefined || x === null || x === '' || (Array.isArray(x) && !x.length) ? null : x)
const stable = (x) => JSON.stringify(norm(x), (k, val) => (val && typeof val === 'object' && !Array.isArray(val)
  ? Object.fromEntries(Object.keys(val).sort().map((key) => [key, val[key]])) : val))
const same = (a, b) => stable(a) === stable(b)
const fieldList = (keys) => keys.map((k) => FIELD_LABEL[k] || k).join(', ')
const sizeText = (n) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`)
const years = (n) => (n === null || n === undefined || n === '' ? 'none' : `at least ${n} year${Number(n) === 1 ? '' : 's'}`)
const skillText = (s) => (typeof s === 'string' ? s : `${s.name} (weight ${s.weight || 1})${s.keywords?.length ? ` · ${s.keywords.join(', ')}` : ''}`)
const questionText = (q) => `${q.text} (${QUESTION_KINDS[q.kind] || q.kind}${q.knockout ? ', knock-out' : q.required ? ', required' : ''})`
const jdFile = (t, v) => ({ filename: (v ? v.file?.name : t.file?.name) || 'jd.pdf', mime: 'application/pdf', kind: v ? `JD Document, Version ${v.version}` : 'JD Document' })
const refreshAfterDecision = (qc) => { for (const key of [['hiring'], ['inbox'], ['inbox-count']]) qc.invalidateQueries({ queryKey: key }) }

// A template's words (or one version's), read only
function TemplateText({ f, testid }) {
  const none = <span className="text-slate-400">—</span>
  const skills = f.skills || []
  const questions = f.questions || []
  const rounds = f.rounds || []
  const rows = [
    ['Description', f.description ? <span className="whitespace-pre-wrap" dir="auto">{f.description}</span> : none],
    ['Experience', f.experience_min !== null && f.experience_min !== undefined ? `At least ${f.experience_min} years` : none],
    ['Education', f.education || none],
    ['Skills', skills.length ? (
      <ul className="flex flex-wrap gap-1">
        {skills.map((s, i) => <li key={i} className="min-w-0 max-w-full"><Badge className="whitespace-normal text-start [overflow-wrap:anywhere]">{skillText(s)}</Badge></li>)}
      </ul>
    ) : none],
    ['Screening Questions', questions.length ? <ol className="list-decimal ps-5 space-y-0.5">{questions.map((q, i) => <li key={q.id || i}>{questionText(q)}</li>)}</ol> : none],
    ['Interview Rounds', rounds.length ? rounds.map((r) => r.name).join(' · ') : none],
  ]
  return (
    <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[11rem_minmax(0,1fr)]" data-testid={testid}>
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-slate-500">{label}</dt>
          <dd className="min-w-0 text-slate-800 [overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

// skills by name, questions by their words: what a proposal adds, changes or drops
const itemKey = (k, x) => String(k === 'skills' ? (typeof x === 'string' ? x : x?.name) : x?.text || '').trim().toLowerCase()

function ListChange({ k, now, next, compare }) {
  const textOf = k === 'skills' ? skillText : questionText
  const items = next || []
  const before = new Map((now || []).map((x) => [itemKey(k, x), x]))
  const kept = new Set(items.map((x) => itemKey(k, x)))
  const gone = compare ? (now || []).filter((x) => !kept.has(itemKey(k, x))) : []
  if (!items.length && !gone.length) return <p className="text-sm text-slate-500">None</p>
  return (
    <ul className="space-y-1 text-sm text-slate-800">
      {items.map((x, i) => {
        const old = before.get(itemKey(k, x))
        const mark = !compare ? '' : !old ? 'New' : same(old, x) ? '' : 'Changed'
        return (
          <li key={i} className="flex items-start gap-2 min-w-0">
            {mark && <Badge tone={mark === 'New' ? 'green' : 'blue'}>{mark}</Badge>}
            <span className="min-w-0 [overflow-wrap:anywhere]">{textOf(x)}</span>
          </li>
        )
      })}
      {gone.map((x, i) => (
        <li key={`gone-${i}`} className="flex items-start gap-2 min-w-0 text-slate-500">
          <Badge tone="red">Removed</Badge><span className="min-w-0 line-through [overflow-wrap:anywhere]">{textOf(x)}</span>
        </li>
      ))}
    </ul>
  )
}

function TextBox({ title, text, brand = false }) {
  const words = text === null || text === undefined ? '' : typeof text === 'string' ? text : JSON.stringify(text)
  return (
    <div className={`min-w-0 rounded-lg border p-3 ${brand ? 'border-brand-200 bg-brand-50/40' : 'border-slate-200 bg-white'}`}>
      <p className="text-xs font-medium text-slate-500 mb-1">{title}</p>
      {words ? <p className="text-sm text-slate-800 whitespace-pre-wrap [overflow-wrap:anywhere]" dir="auto">{words}</p> : <p className="text-sm text-slate-500">Empty</p>}
    </div>
  )
}

// One proposed part; while it waits, beside the template's words now
function ChangeView({ k, now, next, compare }) {
  if (k === 'skills' || k === 'questions') return <ListChange k={k} now={now} next={next} compare={compare} />
  if (k === 'experience_min') {
    return (
      <p className="text-sm text-slate-800">
        {compare && <><span className="text-slate-500">Now:</span> {years(now)}. </>}
        <span className="text-slate-500">Proposed:</span> <b className="font-medium">{years(next)}</b>
      </p>
    )
  }
  return (
    <div className={`grid gap-2 ${compare ? 'sm:grid-cols-2' : ''}`}>
      {compare && <TextBox title="Now" text={now} />}
      <TextBox title="Proposed" text={next} brand />
    </div>
  )
}

function ProposalState({ p }) {
  const [label, tone] = PROPOSAL_STATUS[p.status] || [p.status, 'slate']
  const when = p.decided_at ? ` on ${fmtDay(p.decided_at)}` : ''
  return (
    <div className="space-y-1 text-sm text-slate-700">
      <p className="flex flex-wrap items-center gap-2">
        <Badge tone={tone} testid="p11-proposal-status">{label}</Badge>
        {p.status === 'approved' && <span>by {p.decided_by || 'HR'}{when}{p.version_made ? `; it is in version ${p.version_made}` : ''}</span>}
        {p.status === 'returned' && <span>by {p.decided_by || 'HR'}{when}</span>}
      </p>
      {p.decision_note && <p className="[overflow-wrap:anywhere]" data-testid="p11-proposal-comment"><span className="text-slate-500">HR's comment:</span> {p.decision_note}</p>}
    </div>
  )
}

function WithdrawConfirm({ p, onClose, onDone }) {
  const qc = useQueryClient()
  const go = useMutation({
    mutationFn: () => api.post(`${PROPOSALS}/${p.id}/withdraw`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring', 'template-proposals'] }); toast.success('Proposal withdrawn'); (onDone || onClose)() },
    onError: (e) => { qc.invalidateQueries({ queryKey: ['hiring', 'template-proposals'] }); toast.error(errorText(e, 'Could not withdraw the proposal')); onClose() },
  })
  return (
    <ConfirmDialog title="Withdraw This Proposal?" confirmLabel={go.isPending ? 'Withdrawing…' : 'Withdraw'} cancelLabel="Keep It" danger busy={go.isPending}
      onConfirm={() => go.mutate()} onClose={onClose} testid="p11-withdraw-confirm">
      <p>Your proposed change to <b className="font-medium">{p.template || 'the template'}</b> is taken back and HR no longer sees it. You can propose again later.</p>
    </ConfirmDialog>
  )
}

// HR decides a proposal (approve, or return with a comment); the proposer sees it and may withdraw it
function ProposalDialog({ p, template, hr, canChange, me, onClose }) {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const [noteErr, setNoteErr] = useState('')
  const [err, setErr] = useState('')
  const [withdrawing, setWithdrawing] = useState(false)
  const pending = p.status === 'pending'
  const own = p.proposed_by_id === me
  const canDecide = hr && canChange && pending && !own
  const keys = Object.keys(p.changes || {})
  const versions = useQuery({
    queryKey: ['hiring', 'template-versions', p.template_id], enabled: canDecide,
    queryFn: () => api.get(`/api/recruit/templates/${p.template_id}/versions`).then((r) => r.data),
  })
  const base = (versions.data || []).find((x) => x.version === p.base_version)
  const clash = base && template ? keys.filter((k) => !same(base.fields?.[k], template[k])) : []
  const decide = useMutation({
    mutationFn: (approve) => api.post(`${PROPOSALS}/${p.id}/${approve ? 'approve' : 'return'}`, { note: note.trim() || null }).then((r) => r.data),
    onSuccess: (x, approve) => {
      refreshAfterDecision(qc)
      toast.success(approve ? `Approved: ${x.template || 'the template'} is version ${x.version_made} now` : `Returned to ${p.proposed_by || 'them'} with your comment`)
      onClose()
    },
    onError: (e) => {
      const code = errorCode(e)
      if (code === 'proposal_closed') refreshAfterDecision(qc)
      const x = splitErrors(e, ['note'], 'Could not save your decision')
      setNoteErr(x.fields.note || '')
      setErr(code === 'template_changed' ? CHANGED_SINCE : code === 'own_proposal' ? OWN : x.text)
      toast.error(code === 'template_changed' ? 'The template changed since: return it instead' : code === 'own_proposal' ? OWN : x.toast)
      if (x.fields.note) focusFirstError()
    },
  })
  const sendBack = () => {
    if (!note.trim()) { setNoteErr('Say what to change, so they can propose again'); setErr(''); focusFirstError(); return }
    decide.mutate(false)
  }
  const close = () => confirmDiscard(!!note.trim()) && onClose()
  const busy = decide.isPending
  const doing = busy ? decide.variables : null
  let footer = null
  if (canDecide) {
    footer = (
      <div className="space-y-2">
        <Field id="p11-pd-note" label={`Comment for ${p.proposed_by || 'them'}`} hint="needed to return it" error={noteErr}>
          <textarea id="p11-pd-note" className="input" rows={2} maxLength={500} value={note} disabled={busy}
            onChange={(e) => { setNote(e.target.value); setNoteErr(''); setErr('') }} {...errProps('p11-pd-note', noteErr)} data-testid="p11-proposal-note" />
        </Field>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <div className="me-auto min-w-0"><FormError text={err} testid="p11-proposal-error" /></div>
          <button type="button" className="btn-secondary" disabled={busy} onClick={sendBack} data-testid="p11-proposal-return">
            {doing === false ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} {doing === false ? 'Returning…' : 'Return'}
          </button>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => decide.mutate(true)} data-testid="p11-proposal-approve">
            {doing === true ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {doing === true ? 'Approving…' : 'Approve'}
          </button>
        </div>
      </div>
    )
  } else if (pending && own) {
    footer = (
      <div className="flex flex-wrap items-center justify-end gap-2">
        {hr && <p className="me-auto text-sm text-slate-600">{OWN}</p>}
        <button type="button" className="btn-secondary text-red-700" onClick={() => setWithdrawing(true)} data-testid="p11-proposal-withdraw"><Undo2 size={15} aria-hidden="true" /> Withdraw</button>
      </div>
    )
  }
  return (
    <>
      <Modal title={`Proposed Change: ${p.template || template?.name || 'Template'}`} subtitle={`By ${own ? 'you' : p.proposed_by || '—'}, ${fmtWhen(p.created_at)} · made on version ${p.base_version}`}
        size="3xl" onClose={close} testid="p11-proposal-dialog" initialFocus="[data-start]" footer={footer}>
        <div data-start tabIndex={-1} className="space-y-4 focus:outline-none">
          <ProposalState p={p} />
          {p.note && <p className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700 [overflow-wrap:anywhere]"><span className="text-slate-500">Their note:</span> {p.note}</p>}
          {canDecide && clash.length > 0 && (
            <p className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" role="status" data-testid="p11-proposal-clash">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>HR changed {fieldList(clash)} after this was proposed, so approving it will be refused. Return it with a comment: they can propose again on the new words.</span>
            </p>
          )}
          {keys.map((k) => (
            <section key={k} className="space-y-1.5" aria-labelledby={`p11-pd-${k}`} data-testid={`p11-proposal-change-${k}`}>
              <h3 id={`p11-pd-${k}`} className="text-sm font-semibold text-slate-900">{FIELD_LABEL[k] || k}</h3>
              <ChangeView k={k} now={template?.[k]} next={p.changes[k]} compare={pending && !!template} />
            </section>
          ))}
        </div>
      </Modal>
      {withdrawing && <WithdrawConfirm p={p} onClose={() => setWithdrawing(false)} onDone={onClose} />}
    </>
  )
}

function PendingProposals({ q, me, onOpen }) {
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load the proposed changes" testId="p11-proposals-error" />
  const rows = q.data || []
  if (!rows.length) return null
  return (
    <section className="card overflow-hidden" aria-labelledby="p11-pending-h" data-testid="p11-proposals-pending">
      <h2 id="p11-pending-h" className="px-4 pt-3 pb-2 text-sm font-semibold text-slate-900 flex items-center gap-2">
        <MessageSquarePlus size={15} className="text-brand-600" aria-hidden="true" /> Proposed Changes Waiting ({rows.length})
      </h2>
      <ul className="divide-y divide-slate-100 border-t border-slate-100">
        {rows.map((p) => (
          <li key={p.id} className="px-4 py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5" data-testid="p11-proposal-row">
            <div className="flex-1 min-w-[12rem]">
              <p className="text-sm text-slate-900 [overflow-wrap:anywhere]"><b className="font-medium">{p.template || 'Template'}</b>: {fieldList(Object.keys(p.changes || {}))}</p>
              <p className="text-xs text-slate-500 line-clamp-2 [overflow-wrap:anywhere]">By {p.proposed_by_id === me ? 'you' : p.proposed_by || '—'}, {fmtWhen(p.created_at)}{p.note ? ` · ${p.note}` : ''}</p>
            </div>
            <button type="button" className={ROW_BTN} onClick={() => onOpen(p.id)} aria-label={`Review the change to ${p.template || 'the template'}`} data-testid="p11-proposal-open">
              <Eye size={13} aria-hidden="true" /> Review
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

function MyProposals({ q, onOpen }) {
  const [all, setAll] = useState(false)
  const [asking, setAsking] = useState(null)
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load your proposals" testId="p11-my-proposals-error" />
  const rows = q.data || []
  if (!rows.length) return null
  return (
    <>
      <section className="card overflow-hidden" aria-labelledby="p11-mine-h" data-testid="p11-my-proposals">
        <h2 id="p11-mine-h" className="px-4 pt-3 pb-2 text-sm font-semibold text-slate-900 flex items-center gap-2">
          <MessageSquarePlus size={15} className="text-brand-600" aria-hidden="true" /> My Proposals
        </h2>
        <ul className="divide-y divide-slate-100 border-t border-slate-100">
          {(all ? rows : rows.slice(0, 5)).map((p) => {
            const [label, tone] = PROPOSAL_STATUS[p.status] || [p.status, 'slate']
            const what = p.template || 'the template'
            return (
              <li key={p.id} className="px-4 py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5" data-testid="p11-my-proposal-row">
                <div className="flex-1 min-w-[12rem]">
                  <p className="text-sm text-slate-900 [overflow-wrap:anywhere]"><b className="font-medium">{p.template || 'Template'}</b>: {fieldList(Object.keys(p.changes || {}))}</p>
                  <p className="text-xs text-slate-500">
                    Sent {fmtDay(p.created_at)}{p.decided_at ? ` · ${label.toLowerCase()} by ${p.decided_by || 'HR'} on ${fmtDay(p.decided_at)}` : ''}{p.version_made ? ` · in version ${p.version_made}` : ''}
                  </p>
                  {p.decision_note && <p className="mt-1 text-sm text-slate-700 [overflow-wrap:anywhere]" data-testid="p11-my-proposal-comment"><span className="text-slate-500">HR's comment:</span> {p.decision_note}</p>}
                </div>
                <Badge tone={tone} testid="p11-my-proposal-status">{label}</Badge>
                <div className="flex flex-wrap gap-1.5">
                  <button type="button" className={ROW_BTN} onClick={() => onOpen(p.id)} aria-label={`View your proposal for ${what}`} data-testid="p11-my-proposal-view"><Eye size={13} aria-hidden="true" /> View</button>
                  {p.status === 'pending' && (
                    <button type="button" className={`${ROW_BTN} text-red-700`} onClick={() => setAsking(p)} aria-label={`Withdraw your proposal for ${what}`} data-testid="p11-my-proposal-withdraw">
                      <Undo2 size={13} aria-hidden="true" /> Withdraw
                    </button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
        {rows.length > 5 && (
          <div className="px-4 py-1 border-t border-slate-100">
            <button type="button" className="text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-9" aria-expanded={all} onClick={() => setAll(!all)} data-testid="p11-my-proposals-more">
              {all ? 'Show Fewer' : `Show All (${rows.length})`}
            </button>
          </div>
        )}
      </section>
      {asking && <WithdrawConfirm p={asking} onClose={() => setAsking(null)} />}
    </>
  )
}

const PROPOSE_RULES = { description: { max: 10000 }, experience_min: { number: true, minNum: 0, maxNum: 50 }, education: { max: 200 }, note: { max: 500 } }
const PROPOSE_FIELDS = ['description', 'experience_min', 'education', 'note']

// A manager proposes changes to the words HR keeps: only the parts that differ are sent
function ProposeDialog({ t, waiting = 0, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({
    description: t.description || '', education: t.education || '', note: '',
    experience_min: t.experience_min === null || t.experience_min === undefined ? '' : String(t.experience_min),
  }))
  const [base] = useState(() => ({
    questions: JSON.stringify(questionsToApi(questionsFromApi(t.questions))), skills: JSON.stringify(skillsToApi(skillsFromApi(t.skills))),
  }))
  const [v, setV] = useState(start)
  const [questions, setQuestions] = useState(() => questionsFromApi(t.questions))
  const [skills, setSkills] = useState(() => skillsFromApi(t.skills))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const edited = (setter, prefix) => (x) => { setter(x); setFormErr(''); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith(prefix)))) }
  const qText = JSON.stringify(questionsToApi(questions))
  const sText = JSON.stringify(skillsToApi(skills))
  const changes = () => {
    const out = {}
    for (const k of ['description', 'education']) if (v[k].trim() !== String(t[k] || '').trim()) out[k] = v[k].trim() || null
    const exp = numOrNull(v.experience_min)
    if (exp !== (t.experience_min ?? null)) out.experience_min = exp
    if (qText !== base.questions) out.questions = questionsToApi(questions)
    if (sText !== base.skills) out.skills = skillsToApi(skills)
    return out
  }
  const send = useMutation({
    mutationFn: (body) => api.post(`/api/recruit/templates/${t.id}/proposals`, body).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring', 'template-proposals'] }); toast.success(`Sent to HR: your change to ${t.name}`); onClose() },
    onError: (e) => {
      const x = splitErrors(e, (k) => PROPOSE_FIELDS.includes(k) || /^(questions|skills)(\.|$)/.test(k), 'Could not send the proposal')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = { ...checkForm(v, PROPOSE_RULES), ...editorErrors(questions, skills, []) }
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    const ch = changes()
    if (!Object.keys(ch).length) { setErrs({}); setFormErr('Nothing is different from the template yet: change what should be different, then send it.'); return }
    send.mutate({ changes: ch, note: v.note.trim() || null })
  }
  const dirty = Object.keys(start).some((k) => v[k] !== start[k]) || qText !== base.questions || sText !== base.skills
  const close = () => confirmDiscard(dirty) && onClose()
  const busy = send.isPending
  const f = (k) => `pp-${k}`
  const inp = (k) => ({ id: f(k), className: 'input', value: v[k], onChange: set(k), disabled: busy, ...errProps(f(k), errs[k]) })
  return (
    <Modal title={`Propose a Change: ${t.name}`} subtitle="Change what should be different. HR sees your changes beside the words now, and decides."
      size="3xl" onClose={close} testid="p11-propose-dialog"
      footer={(
        <div className="flex flex-wrap items-center gap-2">
          <div className="me-auto min-w-0"><FormError text={formErr} testid="p11-propose-error" /></div>
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" form="p11-propose-form" className="btn-primary" disabled={busy} data-testid="p11-propose-send">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy ? 'Sending…' : 'Send to HR'}
          </button>
        </div>
      )}>
      <form id="p11-propose-form" onSubmit={submit} noValidate className="space-y-4">
        {waiting > 0 && (
          <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" data-testid="p11-propose-waiting">
            You already have {waiting === 1 ? 'a proposal' : `${waiting} proposals`} waiting for HR on this template. A new one is decided on its own.
          </p>
        )}
        <Field id={f('description')} label="Description" error={errs.description}><textarea {...inp('description')} rows={6} maxLength={10000} dir="auto" /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id={f('experience_min')} label="Experience (years, at least)" error={errs.experience_min}><input {...inp('experience_min')} type="number" min="0" max="50" step="0.5" inputMode="decimal" /></Field>
          <Field id={f('education')} label="Education" error={errs.education}><input {...inp('education')} maxLength={200} /></Field>
        </div>
        <SkillsEditor value={skills} onChange={edited(setSkills, 'skills')} errors={errs} idPrefix="pp-sk" disabled={busy} />
        <hr className="border-slate-100" />
        <QuestionsEditor value={questions} onChange={edited(setQuestions, 'questions')} errors={errs} idPrefix="pp-q" disabled={busy} />
        <Field id={f('note')} label="Note for HR" hint="optional: why it should change" error={errs.note}>
          <textarea {...inp('note')} rows={2} maxLength={500} placeholder="e.g. The new press line needs a forklift licence" data-testid="p11-propose-note" />
        </Field>
      </form>
    </Modal>
  )
}

// What a version changed against the one before it (null: the first one kept)
function changedIn(v, older) {
  if (!older) return null
  const out = Object.keys(FIELD_LABEL).filter((k) => !same(v.fields?.[k], older.fields?.[k])).map((k) => FIELD_LABEL[k])
  if (!same(v.file, older.file)) out.push('JD Document')
  return out
}

function VersionsDialog({ t, canChange, onClose }) {
  const qc = useQueryClient()
  const [asking, setAsking] = useState(null)
  const [viewing, setViewing] = useState(null)
  const q = useQuery({ queryKey: ['hiring', 'template-versions', t.id], queryFn: () => api.get(`/api/recruit/templates/${t.id}/versions`).then((r) => r.data) })
  const restore = useMutation({
    mutationFn: (n) => api.post(`/api/recruit/templates/${t.id}/restore`, { version: n }).then((r) => r.data),
    onSuccess: (x, n) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`Version ${n} restored: it is version ${x.version} now`); setAsking(null) },
    onError: (e) => {
      toast.error(errorCode(e) === 'version_in_use' ? 'That version is already the one in use.' : errorText(e, 'Could not restore the version'))
      qc.invalidateQueries({ queryKey: ['hiring', 'template-versions', t.id] })
      setAsking(null)
    },
  })
  const rows = q.data || []
  return (
    <>
      <Modal title={`Versions of ${t.name}`} subtitle="Each saved change is kept. Restoring an old version saves it again as the newest, so nothing is lost."
        size="2xl" onClose={onClose} testid="p11-versions-dialog">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load the versions" />
          : rows.length === 0 ? <EmptyState compact icon={History} title="No Versions Yet" text="The next save keeps the first one." testid="p11-versions-empty" /> : (
            <ol className="space-y-2">
              {rows.map((v, i) => {
                const changed = changedIn(v, rows[i + 1])
                const inUse = i === 0
                return (
                  <li key={v.version} className="rounded-lg border border-slate-200 p-3 space-y-1.5" data-testid="p11-version-row">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <p className="font-medium text-slate-900">Version {v.version}</p>
                      {inUse && <Badge tone="green" testid="p11-version-current">In Use</Badge>}
                      <span className="text-xs text-slate-500">{[v.changed_by, fmtWhen(v.created_at)].filter(Boolean).join(' · ')}</span>
                      <span className="me-auto" />
                      {v.file && (
                        <button type="button" className={ROW_BTN} onClick={() => setViewing(v)} aria-label={`View JD of version ${v.version}`} data-testid="p11-version-jd">
                          <FileText size={13} aria-hidden="true" /> View JD
                        </button>
                      )}
                      {canChange && !inUse && (
                        <button type="button" className={ROW_BTN} onClick={() => setAsking(v)} aria-label={`Restore version ${v.version}`} data-testid="p11-version-restore">
                          <RotateCcw size={13} aria-hidden="true" /> Restore
                        </button>
                      )}
                    </div>
                    {v.note && <p className="text-sm text-slate-700 [overflow-wrap:anywhere]" data-testid="p11-version-note">{v.note}</p>}
                    <p className="text-xs text-slate-600">{changed === null ? 'The first version kept.' : changed.length ? `Changed: ${changed.join(', ')}` : 'Saved again with no change.'}</p>
                    <details>
                      <summary className="cursor-pointer select-none py-2 sm:py-1 text-xs font-medium text-brand-700">What It Said</summary>
                      <div className="mt-2"><TemplateText f={v.fields || {}} /></div>
                    </details>
                  </li>
                )
              })}
            </ol>
          )}
      </Modal>
      {asking && (
        <ConfirmDialog title={`Restore Version ${asking.version}?`} confirmLabel={restore.isPending ? 'Restoring…' : `Restore Version ${asking.version}`} busy={restore.isPending}
          onConfirm={() => restore.mutate(asking.version)} onClose={() => setAsking(null)} testid="p11-restore-confirm">
          <p><b className="font-medium">{t.name}</b> goes back to the words of version {asking.version}{asking.file ? ', with its JD document' : ', with no JD document'}.</p>
          <p>It is saved as a new version, so the one in use now stays under Versions.</p>
        </ConfirmDialog>
      )}
      {viewing && <FileViewer path={`/api/recruit/templates/${t.id}/file?version=${viewing.version}`} file={jdFile(t, viewing)} onClose={() => setViewing(null)} />}
    </>
  )
}

// HR attaches the approved JD as a PDF; a new or removed one is a new version
function JdDialog({ t, onClose }) {
  const qc = useQueryClient()
  const [viewing, setViewing] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [err, setErr] = useState('')
  const saved = (x, what) => { qc.invalidateQueries({ queryKey: ['hiring'] }); setErr(''); toast.success(`${what}: ${x.name} is version ${x.version} now`) }
  const failed = (e, fallback) => { const m = errorText(e, fallback); setErr(m); toast.error(m) }
  const up = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file); return api.post(`/api/recruit/templates/${t.id}/file`, fd).then((r) => r.data) },
    onSuccess: (x) => saved(x, 'JD document saved'),
    onError: (e) => failed(e, 'Could not save the JD document'),
  })
  const rm = useMutation({
    mutationFn: () => api.delete(`/api/recruit/templates/${t.id}/file`).then((r) => r.data),
    onSuccess: (x) => { setRemoving(false); saved(x, 'JD document removed') },
    onError: (e) => { setRemoving(false); failed(e, 'Could not remove the JD document') },
  })
  const pick = (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    if (file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)) { setErr('A PDF, please.'); return }
    if (!file.size) { setErr('The file is empty.'); return }
    if (file.size > MAX_JD) { setErr(`The file is over 8 MB (${sizeText(file.size)}). Send a smaller PDF.`); return }
    up.mutate(file)
  }
  const busy = up.isPending || rm.isPending
  return (
    <>
      <Modal title={`JD Document: ${t.name}`} onClose={onClose} testid="p11-jd-dialog" initialFocus="[data-first]">
        <div className="space-y-3">
          <p className="text-sm text-slate-600">The approved job description as a PDF (up to 8 MB), for HR and hiring managers to read. A new or removed document makes a new version; older versions keep theirs.</p>
          {t.file ? (
            <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 p-3" data-testid="p11-jd-current">
              <FileText size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{t.file.name}</p>
                <p className="text-xs text-slate-500">{sizeText(t.file.size)} · version {t.version || 1}</p>
              </div>
              <button type="button" data-first="" className="btn-secondary text-sm min-h-11 sm:min-h-0" onClick={() => setViewing(true)} data-testid="p11-jd-view"><Eye size={15} aria-hidden="true" /> View</button>
            </div>
          ) : <p className="rounded-lg border border-dashed border-slate-300 p-3 text-sm text-slate-500" data-testid="p11-jd-none">No JD document yet.</p>}
          <FormError text={err} testid="p11-jd-error" />
          <div className="flex flex-wrap justify-end gap-2">
            {t.file && (
              <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" disabled={busy} onClick={() => setRemoving(true)} data-testid="p11-jd-remove">
                <Trash2 size={15} aria-hidden="true" /> Remove
              </button>
            )}
            <label className={`btn-primary cursor-pointer min-h-11 sm:min-h-0 focus-within:ring-4 focus-within:ring-brand-500/30 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
              {up.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />}
              {up.isPending ? 'Uploading…' : t.file ? 'Replace PDF' : 'Upload PDF'}
              <input type="file" accept="application/pdf,.pdf" className="sr-only" onChange={pick} disabled={busy} data-testid="p11-jd-upload" {...(t.file ? {} : { 'data-first': '' })} />
            </label>
          </div>
        </div>
      </Modal>
      {viewing && t.file && <FileViewer path={`/api/recruit/templates/${t.id}/file`} file={jdFile(t)} onClose={() => setViewing(false)} />}
      {removing && t.file && (
        <ConfirmDialog title="Remove the JD Document?" confirmLabel={rm.isPending ? 'Removing…' : 'Remove'} danger busy={rm.isPending}
          onConfirm={() => rm.mutate()} onClose={() => setRemoving(false)} testid="p11-jd-remove-confirm">
          <p><b className="font-medium">{t.file.name}</b> no longer shows on {t.name}. Older versions keep it, so Restore can bring it back.</p>
        </ConfirmDialog>
      )}
    </>
  )
}

export default function Templates() {
  const { user, can } = useAuth()
  const hr = user?.role === 'admin'
  const canChange = hr && !(typeof can === 'function' && can('hr.auditor'))     // an auditor reads only
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const pid = Number(params.get('proposal')) || null
  const [showOff, setShowOff] = useState(false)
  const [editing, setEditing] = useState(null)
  const [open, setOpen] = useState(() => new Set())
  const [dialog, setDialog] = useState(null)
  const list = useTemplates(hr && showOff ? null : true)
  const toggle = useMutation({
    mutationFn: (t) => (t.is_active ? api.post(`/api/recruit/templates/${t.id}/archive`) : api.put(`/api/recruit/templates/${t.id}`, { is_active: true })).then((r) => r.data),
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${t.name} ${t.is_active ? 'back in use' : 'archived'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not change the template')),
  })
  // HR: the proposals waiting; a manager: their own (the server keeps a manager to theirs)
  const pending = usePendingProposals(hr)
  const mine = useQuery({ queryKey: ['hiring', 'template-proposals', 'mine'], enabled: !hr, queryFn: () => api.get(PROPOSALS).then((r) => r.data) })
  // ?proposal= (the Inbox link) opens one; a decided one is looked up among all of them
  const listed = pid ? (hr ? pending.data : mine.data)?.find((x) => x.id === pid) : undefined
  const lookAll = hr && !!pid && pending.isSuccess && !listed
  const all = useQuery({ queryKey: ['hiring', 'template-proposals', 'all'], enabled: lookAll, queryFn: () => api.get(PROPOSALS).then((r) => r.data) })
  const shown = listed || (lookAll ? all.data?.find((x) => x.id === pid) : undefined)
  const missing = !!pid && !shown && (hr ? lookAll && all.isSuccess : mine.isSuccess)
  const everything = useTemplates(null, !!shown)
  const setProposal = (id) => setParams((x) => {
    const n = new URLSearchParams(x)
    if (id) n.set('proposal', String(id)); else n.delete('proposal')
    return n
  }, { replace: true })
  useEffect(() => {
    if (!missing) return
    toast.error('That proposal is not here any more')
    setProposal(null)
  }, [missing]) // eslint-disable-line react-hooks/exhaustive-deps
  if (editing) return <TemplateForm t={editing.id ? editing : null} onClose={() => setEditing(null)} />
  const rows = list.data || []
  const dt = dialog ? rows.find((r) => r.id === dialog.id) : null
  const ptpl = shown ? (everything.data || []).find((x) => x.id === shown.template_id) || rows.find((x) => x.id === shown.template_id) : undefined
  const waitingOn = (id) => (mine.data || []).filter((p) => p.template_id === id && p.status === 'pending').length
  const flip = (id) => setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const intro = hr ? 'One per designation: a new vacancy copies its description, questions, skills and rounds.'
    : 'HR keeps these: a new vacancy copies its description, questions, skills and rounds. See something that should change? Propose it, and HR decides.'
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-slate-500 me-auto">{intro}</p>
        {hr && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} /> Show archived</label>}
        {canChange && <button type="button" className="btn-primary" onClick={() => setEditing({})} data-testid="template-new"><Plus size={16} /> New Template</button>}
      </div>
      {hr ? <PendingProposals q={pending} me={user?.id} onOpen={setProposal} /> : <MyProposals q={mine} onOpen={setProposal} />}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} /> : rows.length === 0 ? (
        <Empty icon={FileText} title="No Templates Yet" text={hr ? 'Make one per designation: a new vacancy copies its description, questions, skills and rounds.' : 'HR has not made any job templates yet.'}
          action={canChange ? <button type="button" className="btn-primary" onClick={() => setEditing({})}><Plus size={16} /> New Template</button> : null} />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[720px]">
            <thead className="table-head"><tr>
              {['Template', 'Designation', 'Questions', 'Skills', 'Rounds', 'Updated', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-3 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((t) => {
                const isOpen = open.has(t.id)
                return (
                  <Fragment key={t.id}>
                    <tr className={t.is_active ? '' : 'is-off'} data-testid="template-row">
                      <td className="px-4 py-3 max-w-[18rem]">
                        <div className="flex items-start gap-1">
                          <button type="button" className={`${ICON_BTN} -ms-2 sm:-my-1`} aria-expanded={isOpen} aria-controls={`tpl-${t.id}-text`}
                            aria-label={`${isOpen ? 'Hide' : 'Show'} the words of ${t.name}`} title={isOpen ? 'Hide the words' : 'Show the words'} onClick={() => flip(t.id)} data-testid="p11-template-expand">
                            {isOpen ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} className="rtl:-scale-x-100" aria-hidden="true" />}
                          </button>
                          <div className="min-w-0">
                            <span className="font-medium text-slate-900 [overflow-wrap:anywhere]">{t.name}</span> {!t.is_active && <Badge>archived</Badge>}
                            <span className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500 mt-0.5">
                              <span data-testid="p11-template-version">Version {t.version || 1}</span>
                              {t.file && (
                                <button type="button" className="inline-flex items-center gap-1 font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0"
                                  onClick={() => setDialog({ kind: 'view', id: t.id })} aria-label={`View JD of ${t.name}`} data-testid="p11-template-jd-open">
                                  <FileText size={12} aria-hidden="true" /> View JD
                                </button>
                              )}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-600 max-w-[14rem] [overflow-wrap:anywhere]">{t.designation}</td>
                      <td className="px-4 py-3 tabular-nums">{t.questions.length}{t.questions.some((q) => q.knockout) ? ` (${t.questions.filter((q) => q.knockout).length} knock-out)` : ''}</td>
                      <td className="px-4 py-3 tabular-nums">{t.skills.length}</td>
                      <td className="px-4 py-3 tabular-nums">{t.rounds.length}</td>
                      <td className="px-4 py-3 text-slate-500 whitespace-nowrap">{fmtDay(t.updated_at)}</td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end items-center gap-1">
                          {canChange && <button type="button" className={ICON_BTN} aria-label={`Edit ${t.name}`} title="Edit" onClick={() => setEditing(t)}><Pencil size={15} aria-hidden="true" /></button>}
                          <button type="button" className={ICON_BTN} aria-label={`Versions of ${t.name}`} title="Versions" onClick={() => setDialog({ kind: 'versions', id: t.id })} data-testid="p11-template-versions">
                            <History size={15} aria-hidden="true" />
                          </button>
                          {canChange && (
                            <button type="button" className={ICON_BTN} aria-label={`JD document of ${t.name}`} title="JD Document" onClick={() => setDialog({ kind: 'jd', id: t.id })} data-testid="p11-template-jd">
                              <Paperclip size={15} aria-hidden="true" />
                            </button>
                          )}
                          {canChange && (
                            <button type="button" className={ICON_BTN} disabled={toggle.isPending} title={t.is_active ? 'Archive' : 'Use again'}
                              aria-label={t.is_active ? `Archive ${t.name}` : `Use ${t.name} again`} onClick={() => toggle.mutate(t)}>
                              {t.is_active ? <Archive size={15} aria-hidden="true" /> : <ArchiveRestore size={15} aria-hidden="true" />}
                            </button>
                          )}
                          {!hr && t.is_active && (
                            <button type="button" className={`${ROW_BTN} whitespace-nowrap`} onClick={() => setDialog({ kind: 'propose', id: t.id })} aria-label={`Propose a change to ${t.name}`} data-testid="p11-template-propose">
                              <MessageSquarePlus size={13} aria-hidden="true" /> Propose a Change
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                    {isOpen && (
                      <tr id={`tpl-${t.id}-text`} className="bg-slate-50/60" data-testid="p11-template-text">
                        <td colSpan={7} className="px-4 py-3"><div className="max-w-3xl"><TemplateText f={t} /></div></td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {dt && dialog.kind === 'versions' && <VersionsDialog t={dt} canChange={canChange} onClose={() => setDialog(null)} />}
      {dt && dialog.kind === 'jd' && <JdDialog t={dt} onClose={() => setDialog(null)} />}
      {dt && dialog.kind === 'propose' && <ProposeDialog t={dt} waiting={waitingOn(dt.id)} onClose={() => setDialog(null)} />}
      {dt && dialog.kind === 'view' && dt.file && <FileViewer path={`/api/recruit/templates/${dt.id}/file`} file={jdFile(dt)} onClose={() => setDialog(null)} />}
      {shown && <ProposalDialog key={shown.id} p={shown} template={ptpl} hr={hr} canChange={canChange} me={user?.id} onClose={() => setProposal(null)} />}
    </div>
  )
}
