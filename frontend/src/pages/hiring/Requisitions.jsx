import { useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Loader2, Send, Check, X, Ban, Pencil, Briefcase, ChevronDown, ChevronRight, ClipboardList, Undo2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { checkForm, confirmDiscard, focusFirstError, isoDaysFromToday, todayISO } from '../../services/validate'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { Modal } from '../../components/salaryCommon'
import { errProps, fmtDay } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import {
  REQ_STATUSES, REQ_REASONS, EMPLOYMENT, DISCLOSURE, Field, StatusBadge, Empty, Badge, cap, numOrNull, idOrNull,
  useSites, useDepartments, useGrades, useTemplates, usePeople, staffOnly, useVacancyList, useScrollTo,
} from '../../components/hiringCommon'

const FIELDS = ['location_id', 'department_id', 'designation', 'headcount', 'grade_id', 'employment_type', 'budget_monthly', 'reason',
  'replacing_id', 'justification', 'needed_by', 'template_id', 'approver_id', 'job_description']
const s = (x) => (x === null || x === undefined ? '' : String(x))
// routers/recruit.py RequisitionIn; a site and a designation (recruit_vacancies.requisition_save)
const RULES = {
  location_id: { required: true, requiredText: 'Choose a site' },
  designation: { required: true, requiredText: 'The designation', min: 2, max: 100 },
  headcount: { number: true, integer: true, minNum: 1, maxNum: 1000 },
  budget_monthly: { number: true, minNum: 0, maxNum: 100_000_000 },
  justification: { max: 4000 },
  job_description: { max: 20000 },
}
// §70 REC-01: sending a new position needs its job description (recruit_vacancies.requisition_act)
const JD_NEEDED = 'Add a job description for a new position.'
// the latest comment says why HR sent a draft back
const returnedNote = (r) => (r.status === 'draft' ? [...(r.comments || [])].reverse().find((c) => c.kind === 'returned') : null)

function useSiteOptions() {
  return useSites().data || []
}

function ReqForm({ req, hr, sites, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({
    location_id: s(req?.location_id), department_id: s(req?.department_id), designation: req?.designation || '', headcount: s(req?.headcount ?? 1),
    grade_id: s(req?.grade_id), employment_type: req?.employment_type || 'full_time', budget_monthly: s(req?.budget_monthly),
    reason: req?.reason || 'new', replacing_id: s(req?.replacing_id), justification: req?.justification || '', needed_by: req?.needed_by || '',
    template_id: s(req?.template_id), approver_id: s(req?.approver_id), job_description: req?.job_description || '',
  }))
  const [v, setV] = useState(start)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const made = useRef(req?.id || null)                      // saved once: a retry after a failed send updates it, no second copy
  const depts = useDepartments()
  const grades = useGrades()
  const templates = useTemplates(true)
  const people = usePeople(hr)
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const save = useMutation({
    mutationFn: async (andSubmit) => {
      const body = {
        location_id: idOrNull(v.location_id), department_id: idOrNull(v.department_id), designation: v.designation.trim(),
        headcount: Number(v.headcount) || 1, grade_id: idOrNull(v.grade_id), employment_type: v.employment_type,
        budget_monthly: numOrNull(v.budget_monthly), reason: v.reason, replacing_id: v.reason === 'replacement' ? idOrNull(v.replacing_id) : null,
        justification: v.justification.trim() || null, needed_by: v.needed_by || null, template_id: idOrNull(v.template_id),
        job_description: v.job_description.trim() || null,
        ...(hr ? { approver_id: idOrNull(v.approver_id) } : {}),
      }
      const r = made.current ? await api.put(`/api/recruit/requisitions/${made.current}`, body) : await api.post('/api/recruit/requisitions', body)
      made.current = r.data.id
      return andSubmit ? (await api.post(`/api/recruit/requisitions/${r.data.id}/submit`)).data : r.data
    },
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${r.number} ${r.status === 'pending' ? 'sent for approval' : 'saved'}`); onClose() },
    onError: (e) => {
      if (made.current && !req) qc.invalidateQueries({ queryKey: ['hiring', 'requisitions'] })      // saved as a draft before the send failed
      const x = splitErrors(e, FIELDS, 'Could not save the requisition'); setErrs(x.fields); setFormErr(x.text); toast.error(x.toast); focusFirstError()
    },
  })
  const go = (andSubmit) => (e) => {
    e?.preventDefault?.()
    const local = checkForm(v, { ...RULES, needed_by: { ...(v.needed_by !== start.needed_by ? { minDate: todayISO(), minDateText: 'Pick today or a later day' } : {}), maxDate: isoDaysFromToday(731), maxDateText: 'Pick a day within the next 2 years' } })
    if (andSubmit && v.reason === 'new' && !v.job_description.trim() && !local.job_description) local.job_description = JD_NEEDED
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate(andSubmit)
  }
  const dirty = Object.keys(start).some((k) => v[k] !== start[k])
  const close = () => confirmDiscard(dirty) && onClose()
  const busy = save.isPending
  const f = (k) => `rq-${k}`
  const inp = (k) => ({ id: f(k), className: 'input', value: v[k], onChange: set(k), disabled: busy, ...errProps(f(k), errs[k]) })
  return (
    <Modal title={req ? `Edit ${req.number}` : 'New Requisition'} titleId="req-form-title" onClose={close} testid="req-form" wide>
      <form onSubmit={go(false)} noValidate className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id={f('location_id')} label="Site" required error={errs.location_id}>
            <select {...inp('location_id')}>
              <option value="">Choose…</option>
              {sites.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            {!hr && sites.length === 0 && <p className="text-xs text-amber-700 mt-1">No site to choose yet: ask HR to raise the first requisition for your site.</p>}
          </Field>
          <Field id={f('department_id')} label="Department" error={errs.department_id}>
            <select {...inp('department_id')}><option value="">—</option>{(depts.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          </Field>
          <Field id={f('template_id')} label="Job template" error={errs.template_id}>
            <select {...inp('template_id')} onChange={(e) => {
              const t = (templates.data || []).find((x) => String(x.id) === e.target.value)
              setV((x) => ({ ...x, template_id: e.target.value, designation: x.designation || t?.designation || '', grade_id: x.grade_id || s(t?.grade_id),
                job_description: x.job_description.trim() ? x.job_description : t?.description || x.job_description }))
              if (t?.description) setErrs((x) => ({ ...x, job_description: '' }))
            }}>
              <option value="">—</option>{(templates.data || []).map((t) => <option key={t.id} value={t.id}>{t.name} · {t.designation}</option>)}
            </select>
          </Field>
          <Field id={f('designation')} label="Designation" required error={errs.designation}><input {...inp('designation')} maxLength={100} placeholder="Welder" /></Field>
          <Field id={f('headcount')} label="Headcount" error={errs.headcount}><input {...inp('headcount')} type="number" min="1" max="1000" step="1" inputMode="numeric" /></Field>
          <Field id={f('employment_type')} label="Employment" error={errs.employment_type}>
            <select {...inp('employment_type')}>{Object.entries(EMPLOYMENT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </Field>
          <Field id={f('grade_id')} label="Grade" error={errs.grade_id}>
            <select {...inp('grade_id')}><option value="">—</option>{(grades.data || []).map((g) => <option key={g.id} value={g.id}>{g.name} ({g.currency})</option>)}</select>
          </Field>
          <Field id={f('budget_monthly')} label="Budget a month (per person)" error={errs.budget_monthly}><input {...inp('budget_monthly')} type="number" min="0" max="100000000" step="any" inputMode="decimal" /></Field>
          <Field id={f('needed_by')} label="Needed by" error={errs.needed_by}><input {...inp('needed_by')} type="date" min={v.needed_by !== start.needed_by ? todayISO() : undefined} max={isoDaysFromToday(731)} /></Field>
          <Field id={f('reason')} label="Why" error={errs.reason}>
            <select {...inp('reason')}>{Object.entries(REQ_REASONS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </Field>
          {v.reason === 'replacement' && hr && (
            <Field id={f('replacing_id')} label="Replacing" error={errs.replacing_id}>
              <select {...inp('replacing_id')}><option value="">—</option>{(people.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.employee_code ? ` #${p.employee_code}` : ''}</option>)}</select>
            </Field>
          )}
          {hr && (
            <Field id={f('approver_id')} label="Approver (HR)" hint="anyone in HR if empty" error={errs.approver_id}>
              <select {...inp('approver_id')}><option value="">Any HR person</option>{staffOnly(people.data).filter((p) => p.role === 'admin').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
            </Field>
          )}
        </div>
        <PlanHint v={v} />
        <Field id={f('justification')} label="Justification" error={errs.justification}>
          <textarea {...inp('justification')} rows={3} maxLength={4000} placeholder="Why this headcount is needed now" />
        </Field>
        <Field id={f('job_description')} label="Job Description" required={v.reason === 'new'} hint={v.reason === 'new' ? 'needed to send a new position' : 'optional for a replacement'} error={errs.job_description}>
          <textarea {...inp('job_description')} rows={6} maxLength={20000} data-testid="req-jd"
            placeholder="The work, the shift, what the person needs to know and do. A template fills this in; HR copies the approved text to the job advert." />
          <p className="text-xs text-slate-500 mt-1">It can't be changed after you send it. HR can return it to you for changes.</p>
        </Field>
        <FormError text={formErr} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-secondary" disabled={busy} data-testid="req-save">{busy && !save.variables && <Loader2 size={15} className="animate-spin" />} {busy && !save.variables ? 'Saving…' : 'Save Draft'}</button>
          <button type="button" className="btn-primary" disabled={busy} onClick={go(true)} data-testid="req-save-submit">{busy && save.variables ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} {busy && save.variables ? 'Sending…' : 'Save and Send for Approval'}</button>
        </div>
      </form>
    </Modal>
  )
}

// 34 B: what the approved headcount plan says (nothing when there is no plan, or for a replacement)
function PlanHint({ v }) {
  const ready = !!v.location_id && v.designation.trim().length >= 2 && Number(v.headcount) >= 1
  const body = { location_id: Number(v.location_id), department_id: idOrNull(v.department_id), designation: v.designation.trim(),
    headcount: Number(v.headcount) || 1, reason: v.reason, needed_by: v.needed_by || null }
  const q = useQuery({
    queryKey: ['hiring', 'plan-check', body], enabled: ready, staleTime: 30_000, retry: false,
    queryFn: () => api.post('/api/recruit/requisitions/plan-check', body).then((r) => r.data.check),
  })
  const c = q.data
  if (!ready || !c) return null
  return c.over_by > 0
    ? <p className="text-sm rounded-lg bg-amber-50 text-amber-900 px-3 py-2" data-testid="req-plan-hint">Over plan by {c.over_by}: the headcount plan (FY {c.fy_label}) has {c.planned} for {c.month}, {c.committed} already there or coming. The business head approves it before HR.</p>
    : <p className="text-sm rounded-lg bg-emerald-50 text-emerald-900 px-3 py-2" data-testid="req-plan-hint">Inside the headcount plan (FY {c.fy_label}): room for {c.room}.</p>
}

const ACT = {
  submit: { label: 'Send for Approval', note: false },
  approve: { label: 'Approve', note: 'optional' },
  reject: { label: 'Reject', note: 'required', needText: 'Say why it is not approved' },
  return: { label: 'Return for Changes', note: 'required', needText: 'Say what to change', noteLabel: 'What should change?', min: 3,
    help: 'It goes back to the person who raised it as a draft; they change it and send it again. Your note is kept in its history.' },
  cancel: { label: 'Cancel the Requisition', note: 'optional' },
}

function ActDialog({ req, action, onClose }) {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const [noteErr, setNoteErr] = useState('')
  const a = ACT[action]
  const close = () => confirmDiscard(!!note.trim()) && onClose()
  const act = useMutation({
    mutationFn: () => api.post(`/api/recruit/requisitions/${req.id}/${action}`, a.note ? { note: note.trim() || null } : undefined).then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(action === 'return' ? `${r.number} returned for changes` : `${r.number}: ${r.status}`); onClose() },
    onError: (e) => {
      const x = splitErrors(e, ['note'], `Could not ${action === 'submit' ? 'send' : action === 'return' ? 'return' : action} the requisition`)
      const text = x.fields.job_description ? `${x.fields.job_description} Edit the requisition to add it.` : x.text
      setNoteErr(x.fields.note || ''); setErr(text); toast.error(x.fields.job_description ? text : x.toast); if (x.fields.note) focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (a.note === 'required' && note.trim().length < (a.min || 1)) { setNoteErr(a.needText); focusFirstError(); return }
    act.mutate()
  }
  return (
    <Modal title={`${a.label}: ${req.number}`} titleId="req-act-title" onClose={close} testid={`req-${action}-dialog`}>
      <form onSubmit={submit} noValidate className="space-y-3">
        <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{req.headcount} × {req.designation}{req.location ? ` at ${req.location}` : ''}{req.raised_by_name ? `, raised by ${req.raised_by_name}` : ''}.</p>
        {a.help && <p className="text-sm text-slate-600">{a.help}</p>}
        {a.note && (
          <div>
            <label className={a.note === 'required' ? 'label label-req' : 'label'} htmlFor="req-act-note">{a.noteLabel || 'Note'} {a.note === 'required' ? null : <span className="font-normal text-slate-400">(optional)</span>}</label>
            <textarea id="req-act-note" className="input" rows={2} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErr(''); setNoteErr('') }}
              {...errProps('req-act-note', noteErr)} data-testid="req-act-note" />
            {noteErr && <p id="req-act-note-error" className="field-error" role="alert">{noteErr}</p>}
          </div>
        )}
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Back</button>
          <button type="submit" className={action === 'reject' || action === 'cancel' ? 'btn bg-red-600 text-white hover:bg-red-700' : 'btn-primary'} disabled={act.isPending} data-testid="req-act-ok">
            {act.isPending && <Loader2 size={15} className="animate-spin" />} {a.label}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function MakeVacancy({ req, onClose }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const people = usePeople()
  const staff = staffOnly(people.data)
  const [start] = useState(() => ({ title: req.designation, hiring_manager_id: '', recruiter_id: '', closes_on: '', pay_disclosure: 'none' }))
  const [v, setV] = useState(start)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs({}); setFormErr('') }
  const close = () => confirmDiscard(Object.keys(start).some((k) => v[k] !== start[k])) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, { title: { min: 2, max: 150 } })
    if (Object.keys(local).length) { setErrs(local); focusFirstError(); return }
    make.mutate()
  }
  const make = useMutation({
    mutationFn: () => api.post(`/api/recruit/requisitions/${req.id}/vacancy`, {
      title: v.title.trim() || null, hiring_manager_id: idOrNull(v.hiring_manager_id), recruiter_id: idOrNull(v.recruiter_id),
      closes_on: v.closes_on || null, pay_disclosure: v.pay_disclosure,
    }).then((r) => r.data),
    onSuccess: (vac) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${vac.code} made: check it and open it`); navigate(`/hiring/vacancies/${vac.id}/edit`) },
    onError: (e) => { const x = splitErrors(e, ['title', 'hiring_manager_id', 'recruiter_id', 'closes_on', 'pay_disclosure'], 'Could not make the vacancy'); setErrs(x.fields); setFormErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const f = (k) => `mv-${k}`
  return (
    <Modal title={`Make a Vacancy from ${req.number}`} titleId="mv-dialog-title" onClose={close} testid="req-make-vacancy">
      <form onSubmit={submit} noValidate className="space-y-3">
        <p className="text-sm text-slate-600">It copies the site, designation, headcount, grade and the template's questions, skills and rounds. It starts as a draft.</p>
        <Field id={f('title')} label="Title candidates see" error={errs.title}><input id={f('title')} className="input" maxLength={150} value={v.title} onChange={set('title')} {...errProps(f('title'), errs.title)} /></Field>
        <Field id={f('hiring_manager_id')} label="Hiring manager" hint="the person who raised it, if a manager and empty" error={errs.hiring_manager_id}>
          <select id={f('hiring_manager_id')} className="input" value={v.hiring_manager_id} onChange={set('hiring_manager_id')} {...errProps(f('hiring_manager_id'), errs.hiring_manager_id)}>
            <option value="">—</option>{staff.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Field>
        <Field id={f('recruiter_id')} label="Recruiter (HR)" error={errs.recruiter_id}>
          <select id={f('recruiter_id')} className="input" value={v.recruiter_id} onChange={set('recruiter_id')} {...errProps(f('recruiter_id'), errs.recruiter_id)}>
            <option value="">—</option>{staff.filter((p) => p.role === 'admin').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id={f('closes_on')} label="Closes on" error={errs.closes_on}><input id={f('closes_on')} type="date" className="input" value={v.closes_on} onChange={set('closes_on')} {...errProps(f('closes_on'), errs.closes_on)} /></Field>
          <Field id={f('pay_disclosure')} label="Pay candidates see" error={errs.pay_disclosure}>
            <select id={f('pay_disclosure')} className="input" value={v.pay_disclosure} onChange={set('pay_disclosure')}>
              {Object.entries(DISCLOSURE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        </div>
        <FormError text={formErr} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={make.isPending} data-testid="req-make-vacancy-ok">{make.isPending ? <Loader2 size={15} className="animate-spin" /> : <Briefcase size={15} />} {make.isPending ? 'Making…' : 'Make the Vacancy'}</button>
        </div>
      </form>
    </Modal>
  )
}

/* 48 B1: the managers above can see it, comment and recommend; HR decides */
const SAID = { comment: ['Comment', 'slate'], recommend: ['Recommended', 'green'], not_recommend: ['Not Recommended', 'red'], returned: ['Returned for Changes', 'amber'] }
function Comments({ r, readOnly }) {
  const qc = useQueryClient()
  const id = `rqc-${r.id}`
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const send = useMutation({
    mutationFn: (kind) => api.post(`/api/recruit/requisitions/${r.id}/comments`, { kind, text: text.trim() || null }).then((x) => x.data),
    onSuccess: () => { setText(''); setErr(''); qc.invalidateQueries({ queryKey: ['hiring'] }) },
    onError: (e) => { const x = splitErrors(e, ['text'], 'Could not save it'); setErr(x.fields.text || x.text); focusFirstError() },
  })
  const go = (kind) => {
    if (kind !== 'recommend' && text.trim().length < 2) { setErr(kind === 'comment' ? 'Write your comment' : "Say why you don't recommend it"); document.getElementById(id)?.focus(); return }
    send.mutate(kind)
  }
  if (readOnly && !r.comments?.length) return null
  return (
    <div className="pt-2 space-y-2" data-testid="req-comments">
      {r.comments?.length > 0 && (
        <ul className="space-y-1">
          {r.comments.map((c) => <li key={c.id} className="[overflow-wrap:anywhere]"><Badge tone={SAID[c.kind]?.[1]}>{SAID[c.kind]?.[0] || c.kind}</Badge> <b className="font-medium">{c.by}</b>{c.text ? `: ${c.text}` : ''} <span className="text-xs text-slate-500">{fmtDay(c.at)}</span></li>)}
        </ul>
      )}
      {!readOnly && (
        <div className="max-w-xl space-y-2">
          <label className="label" htmlFor={id}>{r.can_recommend ? 'Your Comment or Recommendation' : 'Comment'}</label>
          <input id={id} className="input" maxLength={500} value={text} onChange={(e) => { setText(e.target.value); setErr('') }} {...errProps(id, err)} data-testid="req-comment-text" />
          {err && <p id={`${id}-error`} className="field-error" role="alert">{err}</p>}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary text-xs" disabled={send.isPending} onClick={() => go('comment')} data-testid="req-comment">Comment</button>
            {r.can_recommend && <button type="button" className="btn-secondary text-xs" disabled={send.isPending} onClick={() => go('recommend')} data-testid="req-recommend"><Check size={13} /> Recommend</button>}
            {r.can_recommend && <button type="button" className="btn-secondary text-xs" disabled={send.isPending} onClick={() => go('not_recommend')} data-testid="req-not-recommend"><X size={13} /> Don't Recommend</button>}
          </div>
        </div>
      )}
    </div>
  )
}

export default function Requisitions() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [params] = useSearchParams()
  const focus = Number(params.get('id')) || null
  const [status, setStatus] = useState('')
  const [mine, setMine] = useState(false)
  const [editing, setEditing] = useState(null)
  const [acting, setActing] = useState(null)
  const [making, setMaking] = useState(null)
  const [open, setOpen] = useState(() => new Set(focus ? [focus] : []))
  const q = useQuery({
    queryKey: ['hiring', 'requisitions', status, mine],
    queryFn: () => api.get('/api/recruit/requisitions', { params: { ...(status ? { status } : {}), ...(mine ? { mine: true } : {}) } }).then((r) => r.data),
  })
  const sites = useSiteOptions(hr, q.data)
  useScrollTo(focus ? `req-${focus}` : null, !!q.data)
  const rows = q.data || []
  const toggle = (id) => setOpen((x) => { const n = new Set(x); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const btn = 'btn-secondary text-xs py-1'
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="req-status">Status</label>
          <select id="req-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="req-status-filter">
            <option value="">All</option>{REQ_STATUSES.map((x) => <option key={x} value={x}>{cap(x)}</option>)}
          </select>
        </div>
        {hr && <label className="flex items-center gap-2 text-sm min-h-10"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} data-testid="req-mine" /> Only mine</label>}
        <span className="me-auto" />
        <button type="button" className="btn-primary" onClick={() => setEditing({})} data-testid="req-new"><Plus size={16} /> New Requisition</button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : rows.length === 0 ? (
        <Empty icon={ClipboardList} title={status || mine ? 'No Requisitions Match' : 'No Requisitions Yet'}
          text={status || mine ? `None ${status ? `that are ${status}` : 'raised by you'}. Try another status.` : 'Raise one when your team needs people; HR approves it and makes the vacancy.'}
          action={status || mine ? null : <button type="button" className="btn-primary" onClick={() => setEditing({})}><Plus size={16} /> New Requisition</button>} />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[900px]">
            <thead className="table-head"><tr>
              {['', 'Requisition', 'Site', 'People', 'Why', 'Needed by', 'Raised by', 'Status', ''].map((h, i) => <th key={i} scope="col" className="px-3 py-2.5 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => {
                const own = r.raised_by === user?.id
                const canEdit = hr || own
                const isOpen = open.has(r.id)
                return [
                  <tr key={r.id} id={`req-${r.id}`} data-testid="req-row" className={focus === r.id ? 'bg-brand-50/50' : ''}>
                    <td className="ps-3 py-2">
                      <button type="button" className="p-1 rounded text-slate-500 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" aria-expanded={isOpen}
                        aria-label={`${isOpen ? 'Hide' : 'Show'} details of ${r.number}`} onClick={() => toggle(r.id)}>{isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button>
                    </td>
                    <td className="px-3 py-2 max-w-[16rem]"><div className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.designation}</div><div className="text-xs font-mono text-slate-500" dir="ltr">{r.number}</div></td>
                    <td className="px-3 py-2 text-slate-600">{r.location || '—'}</td>
                    <td className="px-3 py-2 tabular-nums">{r.headcount}</td>
                    <td className="px-3 py-2 text-slate-600">{REQ_REASONS[r.reason] || r.reason || '—'}</td>
                    <td className="px-3 py-2 text-slate-600 whitespace-nowrap">{r.needed_by ? fmtDay(r.needed_by) : '—'}</td>
                    <td className="px-3 py-2 text-slate-600">{r.raised_by_name || '—'}</td>
                    <td className="px-3 py-2 max-w-[18rem]"><StatusBadge status={r.status} testid="req-status" />
                      {returnedNote(r) && <span className="block text-xs text-amber-800 mt-0.5 [overflow-wrap:anywhere]" data-testid="req-returned">Returned for changes: {returnedNote(r).text}</span>}
                      {r.over_plan_by > 0 && <span className="block mt-0.5"><Badge tone="red" testid="req-over-plan">Over plan by {r.over_plan_by}</Badge></span>}
                      {r.status === 'pending' && r.waiting_for && <span className="block text-xs text-slate-500 mt-0.5">waiting for {r.waiting_for}</span>}
                      {r.vacancy && <Link to={`/hiring/vacancies/${r.vacancy.id}`} className="block text-xs text-brand-700 underline mt-0.5">{r.vacancy.code}</Link>}</td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        {r.status === 'draft' && canEdit && <button type="button" className={btn} onClick={() => setEditing(r)} aria-label={`Edit ${r.number}`}><Pencil size={13} /> Edit</button>}
                        {r.status === 'draft' && canEdit && <button type="button" className={btn} onClick={() => setActing({ req: r, action: 'submit' })} data-testid="req-submit"><Send size={13} /> Send</button>}
                        {r.status === 'pending' && (r.can_decide ?? hr) && <button type="button" className={btn} onClick={() => setActing({ req: r, action: 'approve' })} data-testid="req-approve"><Check size={13} /> Approve</button>}
                        {r.status === 'pending' && (r.can_decide ?? hr) && <button type="button" className={btn} onClick={() => setActing({ req: r, action: 'reject' })} data-testid="req-reject"><X size={13} /> Reject</button>}
                        {r.status === 'pending' && hr && <button type="button" className={btn} onClick={() => setActing({ req: r, action: 'return' })} data-testid="req-return"><Undo2 size={13} /> Return for Changes</button>}
                        {r.status === 'approved' && hr && !r.vacancy && <button type="button" className="btn-primary text-xs py-1" onClick={() => setMaking(r)} data-testid="req-make-vacancy-btn"><Briefcase size={13} /> Make Vacancy</button>}
                        {['draft', 'pending', 'approved'].includes(r.status) && canEdit && !r.vacancy && (
                          <button type="button" className={`${btn} text-red-700`} onClick={() => setActing({ req: r, action: 'cancel' })} aria-label={`Cancel ${r.number}`} data-testid="req-cancel"><Ban size={13} /></button>
                        )}
                      </div>
                    </td>
                  </tr>,
                  isOpen && (
                    <tr key={`${r.id}-d`} className="bg-slate-50/60">
                      <td />
                      <td colSpan={8} className="px-3 py-3 text-sm space-y-1">
                        <p><span className="text-slate-500">Employment:</span> {EMPLOYMENT[r.employment_type] || r.employment_type}
                          {r.budget_monthly ? <> · <span className="text-slate-500">Budget:</span> {r.budget_monthly.toLocaleString('en-IN')} a month</> : null}
                          {r.approver_name ? <> · <span className="text-slate-500">Approver:</span> {r.approver_name}</> : null}</p>
                        {r.justification && <p className="whitespace-pre-wrap"><span className="text-slate-500">Justification:</span> {r.justification}</p>}
                        {r.job_description ? (
                          <details className="max-w-3xl" open={r.status === 'pending' && hr} data-testid="req-jd-view">
                            <summary className="cursor-pointer text-slate-500">Job description</summary>
                            <p className="mt-1 whitespace-pre-wrap rounded-md bg-white border border-slate-200 p-2 text-slate-800 [overflow-wrap:anywhere]" dir="auto">{r.job_description}</p>
                          </details>
                        ) : r.reason === 'new' && <p className="text-slate-500">No job description yet.</p>}
                        {r.plan_check && <p data-testid="req-plan-check"><span className="text-slate-500">Headcount plan:</span> FY {r.plan_check.fy_label} v{r.plan_check.version}, {r.plan_check.month}: {r.plan_check.planned} planned, {r.plan_check.committed} already there or coming{r.over_plan_by > 0 ? `, over by ${r.over_plan_by}` : ', inside the plan'}</p>}
                        {!r.plan_check && r.reason === 'replacement' && r.status !== 'draft' && <p className="text-slate-500">A replacement: not counted against the headcount plan.</p>}
                        {r.first_approved_by_name && <p><span className="text-slate-500">HR approved:</span> {r.first_approved_by_name} {r.first_approved_at ? `on ${fmtDay(r.first_approved_at)}` : ''}</p>}
                        {r.head_approved_by_name && <p><span className="text-slate-500">Business head approved:</span> {r.head_approved_by_name} {r.head_approved_at ? `on ${fmtDay(r.head_approved_at)}` : ''}</p>}
                        {r.decided_by_name && <p><span className="text-slate-500">Decided by</span> {r.decided_by_name} {r.decided_at ? `on ${fmtDay(r.decided_at)}` : ''}</p>}
                        {r.decision_note && <p><span className="text-slate-500">Note:</span> {r.decision_note}</p>}
                        <p className="text-xs text-slate-400">Raised {fmtDay(r.created_at)}</p>
                        {r.status !== 'draft' ? <Comments r={r} readOnly={['cancelled', 'rejected'].includes(r.status)} /> : r.comments?.length > 0 && <Comments r={r} readOnly />}
                      </td>
                    </tr>
                  ),
                ]
              })}
            </tbody>
          </table>
        </div>
      )}
      {editing && <ReqForm req={editing.id ? editing : null} hr={hr} sites={sites} onClose={() => setEditing(null)} />}
      {acting && <ActDialog req={acting.req} action={acting.action} onClose={() => setActing(null)} />}
      {making && <MakeVacancy req={making} onClose={() => setMaking(null)} />}
    </div>
  )
}
