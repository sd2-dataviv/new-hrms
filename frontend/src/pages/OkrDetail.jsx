import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  ArrowLeft, Target, Pencil, Trash2, Plus, Loader2, CheckCircle2, Lock, RotateCcw, MessageSquare, X, Save, History, Ban,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, ProgressBar, fmtDay } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { useConfirm } from '../components/hiringCommon'
import { checkField } from '../services/validate'
import {
  LevelBadge, ConfidenceBadge, ObjectiveStatus, ObjectiveCard, CONFIDENCE, CONFIDENCE_ORDER, LEVELS, alignOptions,
  useRefresh, focusFirst, fmtNum,
} from '../components/okrCommon'

/* Phase 15 C: one objective: its key results, the weekly check-in (new values, how sure you are, a note),
 * the history, and what is aligned to it. The owner, their manager or HR changes it. */

function CheckinForm({ o, onSaved }) {
  const refresh = useRefresh('okr')
  const live = o.key_results.filter((k) => k.status !== 'cancelled')
  const [values, setValues] = useState(() => Object.fromEntries(live.map((k) => [k.id, String(k.current_value)])))
  const [confidence, setConfidence] = useState(o.confidence || '')
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const idOf = (k) => `ci-${k}`
  const save = useMutation({
    mutationFn: (body) => api.post(`/api/okrs/${o.id}/checkins`, body).then((r) => r.data),
    onSuccess: () => { toast.success('Checked in'); setNote(''); refresh(); onSaved?.() },
    onError: (e) => {
      const x = splitErrors(e, ['confidence', 'note'], 'Could not save the check-in')
      const fe = { ...x.fields }
      for (const [k, v] of Object.entries(x.fields)) {
        const m = k.match(/^updates\.(\d+)/)
        if (m) fe[`kr-${live[Number(m[1])]?.id}`] = v
      }
      setErrors(fe)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(fe, [...live.map((k) => `kr-${k.id}`), 'confidence', 'note'], (k) => (k === 'confidence' ? 'ci-confidence-on_track' : idOf(k)))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const k of live) if (values[k.id] === '' || !(Number(values[k.id]) >= 0)) errs[`kr-${k.id}`] = 'A number: 0 or more'
    if (!confidence) errs.confidence = 'How sure are you? Pick one'
    if (Object.keys(errs).length) {
      setErrors(errs)
      focusFirst(errs, [...live.map((k) => `kr-${k.id}`), 'confidence'], (k) => (k === 'confidence' ? 'ci-confidence-on_track' : idOf(k)))
      return
    }
    setFormErr('')
    save.mutate({
      updates: live.map((k) => ({ goal_id: k.id, current_value: Number(values[k.id]) })),
      confidence, note: note.trim() || null,
    })
  }
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="okr-checkin-form">
      <h2 className="font-semibold text-slate-900 flex items-center gap-2"><CheckCircle2 size={17} className="text-brand-600" aria-hidden="true" /> Weekly Check-in</h2>
      {live.length > 0 && (
        <div className="space-y-3">
          {live.map((k) => (
            <div key={k.id}>
              <label htmlFor={idOf(`kr-${k.id}`)} className="label break-words" dir="auto">{k.title}</label>
              <div className="flex items-center gap-2">
                <input id={idOf(`kr-${k.id}`)} className="input min-h-11 w-32" type="number" min={0} step="any" inputMode="decimal" dir="ltr" value={values[k.id] ?? ''}
                  onChange={(e) => { setValues((v) => ({ ...v, [k.id]: e.target.value })); setErrors((x) => ({ ...x, [`kr-${k.id}`]: undefined })) }}
                  data-testid={`ci-kr-${k.id}`} {...errProps(idOf(`kr-${k.id}`), errors[`kr-${k.id}`])} />
                <span className="text-sm text-slate-600">of {fmtNum(k.target_value)} {k.unit || ''}</span>
              </div>
              <FieldError id={`${idOf(`kr-${k.id}`)}-error`} text={errors[`kr-${k.id}`]} />
            </div>
          ))}
        </div>
      )}
      <fieldset>
        <legend className="label">How sure are you that it will be done?</legend>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2" role="radiogroup" aria-describedby={errors.confidence ? 'ci-confidence-error' : undefined}>
          {CONFIDENCE_ORDER.map((c) => {
            const [Icon, text, , active] = CONFIDENCE[c]
            const on = confidence === c
            return (
              <label key={c} htmlFor={`ci-confidence-${c}`}
                className={`flex items-center gap-2 rounded-lg border-2 px-3 min-h-11 cursor-pointer text-sm font-medium ${on ? active : 'border-slate-200 text-slate-700'}`}>
                <input type="radio" id={`ci-confidence-${c}`} name="ci-confidence" value={c} checked={on} className="sr-only"
                  onChange={() => { setConfidence(c); setErrors((x) => ({ ...x, confidence: undefined })) }} data-testid={`ci-confidence-${c}`} />
                <Icon size={16} aria-hidden="true" /> {text}
                {on && <CheckCircle2 size={14} className="ms-auto" aria-label="chosen" />}
              </label>
            )
          })}
        </div>
        <FieldError id="ci-confidence-error" text={errors.confidence} />
      </fieldset>
      <div>
        <label htmlFor="ci-note" className="label">What happened this week? <span className="text-slate-400 font-normal">(optional)</span></label>
        <textarea id="ci-note" className="input" rows={3} value={note} maxLength={2000} dir="auto" onChange={(e) => setNote(e.target.value)}
          placeholder="Wins, problems, help you need" data-testid="ci-note" {...errProps('ci-note', errors.note)} />
        <FieldError id="ci-note-error" text={errors.note} />
      </div>
      <FormError text={formErr} testid="ci-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid="ci-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Check In'}
        </button>
      </div>
    </form>
  )
}

function KrForm({ o, kr, onDone }) {
  const refresh = useRefresh('okr')
  const [f, setF] = useState({ title: kr?.title || '', target_value: kr ? String(kr.target_value) : '', unit: kr?.unit || '',
    weight: kr ? String(kr.weight) : '1', due_date: kr?.due_date || '', lower_is_better: !!kr?.lower_is_better,
    start_value: kr?.start_value != null ? String(kr.start_value) : '' })
  const [errors, setErrors] = useState({})
  const base = `kr-${kr?.id || 'new'}`
  const idOf = (k) => `${base}-${k}`
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (body) => (kr ? api.put(`/api/okrs/key-results/${kr.id}`, body) : api.post(`/api/okrs/${o.id}/key-results`, body)).then((r) => r.data),
    onSuccess: () => { toast.success(kr ? 'Key result saved' : 'Key result added'); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['title', 'start_value', 'target_value', 'unit', 'weight', 'due_date'], 'Could not save the key result')
      setErrors({ ...x.fields, _form: x.text })
      toast.error(x.toast)
      focusFirst(x.fields, ['title', 'start_value', 'target_value', 'weight', 'due_date'], idOf)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    const t = checkField(f.title, { required: true, min: 3, max: 200, requiredText: 'What will you measure?' })
    if (t) errs.title = t
    if (f.lower_is_better) {
      if (f.target_value === '' || !(Number(f.target_value) >= 0)) errs.target_value = '0 or more'
      else if (!(Number(f.start_value) > Number(f.target_value))) errs.start_value = 'A number above the target'
    } else if (!(Number(f.target_value) > 0)) errs.target_value = 'A number above 0'
    if (!(Number(f.weight) > 0 && Number(f.weight) <= 10)) errs.weight = 'More than 0, up to 10'
    if (f.due_date && ((o.start_date && f.due_date < o.start_date) || (o.end_date && f.due_date > o.end_date))) errs.due_date = "Within the objective's period"
    if (Object.keys(errs).length) { setErrors(errs); focusFirst(errs, ['title', 'start_value', 'target_value', 'weight', 'due_date'], idOf); return }
    save.mutate({ title: f.title.trim(), target_value: Number(f.target_value), unit: f.unit.trim() || null, weight: Number(f.weight),
      due_date: f.due_date || null, lower_is_better: f.lower_is_better,
      ...(f.lower_is_better ? { start_value: Number(f.start_value) } : {}) })
  }
  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-brand-200 bg-brand-50/30 p-3 space-y-2" data-testid={`${base}-form`}>
      <div>
        <label htmlFor={idOf('title')} className="text-xs text-slate-600 label-req">Key result</label>
        <input id={idOf('title')} className="input min-h-11" value={f.title} maxLength={200} dir="auto" autoFocus
          onChange={(e) => set('title', e.target.value)} data-testid={`${base}-title`} {...errProps(idOf('title'), errors.title)} />
        <FieldError id={`${idOf('title')}-error`} text={errors.title} />
      </div>
      <label className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
        <input type="checkbox" checked={f.lower_is_better} onChange={(e) => { set('lower_is_better', e.target.checked); setErrors((x) => ({ ...x, start_value: undefined, target_value: undefined })) }}
          data-testid={`${base}-lower`} />
        Lower Is Better <span className="text-xs text-slate-500">(e.g. defects down to 0)</span>
      </label>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {[...(f.lower_is_better ? [['start_value', 'Start Value', 'decimal']] : []), ['target_value', 'Target', 'decimal'], ['unit', 'Unit'],
          ['weight', 'Weight', 'decimal']].map(([k, label, mode]) => (
          <div key={k}>
            <label htmlFor={idOf(k)} className="text-xs text-slate-600">{label}</label>
            <input id={idOf(k)} className="input min-h-11" value={f[k]} inputMode={mode} dir={mode ? 'ltr' : undefined} maxLength={k === 'unit' ? 30 : 12}
              {...(mode ? { type: 'number', min: 0, max: k === 'weight' ? 10 : undefined, step: 'any' } : {})}
              onChange={(e) => set(k, e.target.value)} data-testid={`${base}-${k}`} {...errProps(idOf(k), errors[k])} />
            <FieldError id={`${idOf(k)}-error`} text={errors[k]} />
          </div>
        ))}
        <div>
          <label htmlFor={idOf('due_date')} className="text-xs text-slate-600">Due</label>
          <input id={idOf('due_date')} type="date" className="input min-h-11" value={f.due_date} onChange={(e) => set('due_date', e.target.value)}
            min={o.start_date || undefined} max={o.end_date || undefined}
            {...errProps(idOf('due_date'), errors.due_date)} />
          <FieldError id={`${idOf('due_date')}-error`} text={errors.due_date} />
        </div>
      </div>
      {kr && <p className="text-xs text-slate-500">Progress changes only through the weekly check-in.</p>}
      <FormError text={errors._form} />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone} disabled={save.isPending}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`${base}-save`}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function KrRow({ o, k }) {
  const refresh = useRefresh('okr')
  const [editing, setEditing] = useState(false)
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/okrs/key-results/${k.id}`).then((r) => r.data),
    onSuccess: (r) => { toast.success(r.deleted ? 'Key result removed' : 'Key result cancelled; its history stays'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not remove it').toast),
  })
  const [ask, dialog] = useConfirm()
  if (editing) return <li><KrForm o={o} kr={k} onDone={() => setEditing(false)} /></li>
  const cancelled = k.status === 'cancelled'
  return (
    <li className={`py-3 space-y-1.5 ${cancelled ? 'opacity-60' : ''}`} data-testid={`okr-kr-${k.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <p className={`font-medium text-slate-900 break-words min-w-0 me-auto ${cancelled ? 'line-through' : ''}`} dir="auto">{k.title}</p>
        {k.status === 'achieved' && <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700"><CheckCircle2 size={13} aria-hidden="true" /> Achieved</span>}
        {cancelled && <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600"><Ban size={13} aria-hidden="true" /> Cancelled</span>}
        {o.can_edit && !cancelled && o.status !== 'closed' && (
          <span className="flex gap-1">
            <button type="button" className="btn-secondary min-h-11 min-w-11 sm:min-h-0 justify-center" onClick={() => setEditing(true)} aria-label={`Change ${k.title}`}>
              <Pencil size={14} aria-hidden="true" />
            </button>
            <button type="button" className="btn-secondary min-h-11 min-w-11 sm:min-h-0 justify-center text-red-700" disabled={remove.isPending}
              onClick={async () => { if (await ask({ title: 'Remove Key Result?', text: `Remove “${k.title}”?`, confirmLabel: 'Remove', danger: true })) remove.mutate() }} aria-label={`Remove ${k.title}`} data-testid={`okr-kr-remove-${k.id}`}>
              {remove.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />}
            </button>
          </span>
        )}
      </div>
      <ProgressBar value={k.progress} label={`Progress of ${k.title}`} testid={`okr-kr-progress-${k.id}`} />
      <p className="text-xs text-slate-500">
        <span dir="ltr" data-testid={`okr-kr-value-${k.id}`}>{fmtNum(k.current_value)} / {fmtNum(k.target_value)}</span> {k.unit || ''}
        {k.lower_is_better ? ` · lower is better, from ${fmtNum(k.start_value)}` : ''}
        {' · '}weight {fmtNum(k.weight)}{k.due_date ? ` · due ${fmtDay(k.due_date)}` : ''}{k.is_overdue ? ' · overdue' : ''}
      </p>
      {dialog}
    </li>
  )
}

function EditObjective({ o, onDone }) {
  const refresh = useRefresh('okr')
  const [f, setF] = useState({ title: o.title, description: o.description || '', parent_id: o.parent_id ? String(o.parent_id) : '' })
  const [errors, setErrors] = useState({})
  const tree = useQuery({
    queryKey: ['okr-tree', o.period],
    queryFn: () => api.get('/api/okrs/tree', { params: { period: o.period || 'all' } }).then((r) => r.data),
  })
  const parents = useMemo(() => alignOptions(tree.data?.roots, o.level, o.id), [tree.data, o.level, o.id])
  const idOf = (k) => `okr-edit-${k}`
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/okrs/${o.id}`, body).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['title', 'description', 'parent_id'], 'Could not save')
      setErrors({ ...x.fields, _form: x.text })
      toast.error(x.toast)
      focusFirst(x.fields, ['title', 'description', 'parent_id'], idOf)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const t = checkField(f.title, { required: true, min: 3, max: 200, requiredText: 'At least 3 letters' })
    if (t) { setErrors({ title: t }); focusFirst({ title: 1 }, ['title'], idOf); return }
    save.mutate({ title: f.title.trim(), description: f.description.trim() || null, parent_id: f.parent_id ? Number(f.parent_id) : null })
  }
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="okr-edit-form">
      <div>
        <label htmlFor={idOf('title')} className="label label-req">Objective</label>
        <input id={idOf('title')} className="input min-h-11" value={f.title} maxLength={200} dir="auto" autoFocus
          onChange={(e) => { setF((x) => ({ ...x, title: e.target.value })); setErrors({}) }} {...errProps(idOf('title'), errors.title)} />
        <FieldError id={`${idOf('title')}-error`} text={errors.title} />
      </div>
      <div>
        <label htmlFor={idOf('description')} className="label">Why it matters</label>
        <textarea id={idOf('description')} className="input" rows={2} value={f.description} maxLength={4000} dir="auto"
          onChange={(e) => setF((x) => ({ ...x, description: e.target.value }))} />
      </div>
      {o.level !== 'company' && (
        <div>
          <label htmlFor={idOf('parent_id')} className="label">Aligned to</label>
          <select id={idOf('parent_id')} className="input min-h-11" value={f.parent_id}
            onChange={(e) => { setF((x) => ({ ...x, parent_id: e.target.value })); setErrors({}) }} {...errProps(idOf('parent_id'), errors.parent_id)}>
            <option value="">Not aligned</option>
            {o.parent && !parents.some((p) => p.id === o.parent.id) && <option value={o.parent.id}>{o.parent.title}</option>}
            {parents.map((p) => <option key={p.id} value={p.id}>{'— '.repeat(p.depth)}{LEVELS[p.level][1]}: {p.title}</option>)}
          </select>
          <FieldError id={`${idOf('parent_id')}-error`} text={errors.parent_id} />
        </div>
      )}
      <FormError text={errors._form} />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone} disabled={save.isPending}>
          <X size={15} aria-hidden="true" /> Back
        </button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="okr-edit-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

export default function OkrDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const refresh = useRefresh('okr')
  const [editing, setEditing] = useState(false)
  const [addingKr, setAddingKr] = useState(false)
  const q = useQuery({ queryKey: ['okr', id], queryFn: () => api.get(`/api/okrs/${id}`).then((r) => r.data) })
  useEffect(() => { setEditing(false); setAddingKr(false) }, [id])
  const setStatus = useMutation({
    mutationFn: (status) => api.put(`/api/okrs/${id}`, { status }).then((r) => r.data),
    onSuccess: (o) => { toast.success(o.status === 'closed' ? 'Objective closed' : 'Objective is active'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/okrs/${id}`).then((r) => r.data),
    onSuccess: () => { toast.success('Objective removed'); refresh(); navigate('/okrs') },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not remove it').toast),
  })
  const [ask, dialog] = useConfirm()
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the objective" testId="okr-detail-error" />
  const o = q.data
  const canCheckIn = o.can_edit && o.status === 'active'
  return (
    <div className="space-y-4 max-w-3xl" data-testid="okr-detail-page">
      <Link to="/okrs" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> OKRs
      </Link>
      {editing ? <EditObjective o={o} onDone={() => setEditing(false)} /> : (
        <div className="card p-4 space-y-3">
          <div className="flex flex-wrap items-start gap-2">
            <h1 className="page-title flex items-start gap-2 min-w-0 me-auto break-words" dir="auto" data-testid="okr-title">
              <Target size={22} className="text-brand-600 shrink-0 mt-0.5" aria-hidden="true" /> {o.title}
            </h1>
            {o.can_edit && o.status !== 'closed' && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(true)} data-testid="okr-edit">
                <Pencil size={14} aria-hidden="true" /> Change
              </button>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <LevelBadge level={o.level} testid="okr-level" />
            <ObjectiveStatus status={o.status} testid="okr-status" />
            <ConfidenceBadge value={o.confidence} testid="okr-confidence" />
            <span>{o.owner?.name}</span>
            {o.level === 'department' && o.department && <span>· {o.department}</span>}
            {o.period && <span>· {o.period}</span>}
          </div>
          {o.description && <p className="text-sm text-slate-700 whitespace-pre-line break-words" dir="auto">{o.description}</p>}
          {o.parent && (
            <p className="text-sm text-slate-600 break-words" data-testid="okr-parent">Aligned to{' '}
              <Link to={`/okrs/${o.parent.id}`} className="text-brand-700 hover:underline">{LEVELS[o.parent.level]?.[1]}: {o.parent.title}</Link>
            </p>
          )}
          <ProgressBar value={o.progress} label="Progress" testid="okr-progress" />
          <div className="flex flex-wrap gap-2">
            <Link to={`/feedback?tab=requests&objective=${o.id}`} className="btn-secondary min-h-11 sm:min-h-0" data-testid="okr-ask-feedback">
              <MessageSquare size={14} aria-hidden="true" /> Ask for Feedback
            </Link>
            {o.can_edit && o.status === 'draft' && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setStatus.mutate('active')} disabled={setStatus.isPending} data-testid="okr-publish">
                <CheckCircle2 size={14} aria-hidden="true" /> Make It Active
              </button>
            )}
            {o.can_edit && o.status === 'active' && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={setStatus.isPending} data-testid="okr-close"
                onClick={async () => { if (await ask({ title: 'Close the Objective?', text: 'Close this objective? No more check-ins.', confirmLabel: 'Close' })) setStatus.mutate('closed') }}>
                <Lock size={14} aria-hidden="true" /> Close
              </button>
            )}
            {o.can_edit && o.status === 'closed' && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setStatus.mutate('active')} disabled={setStatus.isPending}>
                <RotateCcw size={14} aria-hidden="true" /> Reopen
              </button>
            )}
            {o.can_edit && (o.status === 'draft' || !o.checkins.length) && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" disabled={remove.isPending} data-testid="okr-delete"
                onClick={async () => { if (await ask({ title: 'Remove the Objective?', text: 'Remove this objective and its key results?', confirmLabel: 'Remove', danger: true })) remove.mutate() }}>
                <Trash2 size={14} aria-hidden="true" /> Remove
              </button>
            )}
          </div>
        </div>
      )}

      <section className="card p-4" aria-labelledby="okr-krs-h">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="okr-krs-h" className="font-semibold text-slate-900 me-auto">Key Results</h2>
          {o.can_edit && o.status !== 'closed' && !addingKr && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAddingKr(true)} data-testid="okr-add-kr">
              <Plus size={14} aria-hidden="true" /> Add
            </button>
          )}
        </div>
        {addingKr && <div className="mt-3"><KrForm o={o} onDone={() => setAddingKr(false)} /></div>}
        {o.key_results.length ? (
          <ul className="divide-y divide-slate-100" data-testid="okr-krs">{o.key_results.map((k) => <KrRow key={k.id} o={o} k={k} />)}</ul>
        ) : !addingKr && <EmptyState compact icon={Target} title="No Key Results Yet" text="Add 2 to 4 numbers that show it is done." />}
      </section>

      {canCheckIn && <CheckinForm key={`${o.id}-${o.checkins.length}`} o={o} />}

      <section className="card p-4" aria-labelledby="okr-hist-h">
        <h2 id="okr-hist-h" className="font-semibold text-slate-900 flex items-center gap-2"><History size={16} aria-hidden="true" /> Check-ins</h2>
        {o.checkins.length ? (
          <ol className="mt-2 divide-y divide-slate-100" data-testid="okr-history">
            {o.checkins.map((c) => (
              <li key={c.id} className="py-3 space-y-1" data-testid={`okr-checkin-${c.id}`}>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <ConfidenceBadge value={c.confidence} />
                  <span className="text-slate-700">{c.by?.name}</span>
                  <span className="text-slate-500">· {fmtDay(c.created_at)}</span>
                  {c.progress !== null && c.progress !== undefined && <span className="text-slate-500">· {Math.round(c.progress)}%</span>}
                </div>
                {c.updates.length > 0 && (
                  <ul className="text-xs text-slate-600 space-y-0.5">
                    {c.updates.map((u) => <li key={u.goal_id} className="break-words"><span dir="auto">{u.title}</span>: <span dir="ltr">{fmtNum(u.from)} → {fmtNum(u.to)}</span> {u.unit || ''}</li>)}
                  </ul>
                )}
                {c.note && <p className="text-sm text-slate-700 whitespace-pre-line break-words" dir="auto">{c.note}</p>}
              </li>
            ))}
          </ol>
        ) : <EmptyState compact icon={History} title="No Check-ins Yet" text={canCheckIn ? 'Check in once a week.' : 'Check-ins show here.'} />}
      </section>

      {o.children.length > 0 && (
        <section aria-labelledby="okr-kids-h" className="space-y-2">
          <h2 id="okr-kids-h" className="font-semibold text-slate-900">Aligned to This ({o.children.length})</h2>
          <ul className="space-y-3" data-testid="okr-children">{o.children.map((c) => <ObjectiveCard key={c.id} o={c} />)}</ul>
        </section>
      )}
      {dialog}
    </div>
  )
}
