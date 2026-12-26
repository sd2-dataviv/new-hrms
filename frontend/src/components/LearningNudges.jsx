import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Download, Loader2, Pencil, Plus, Send, Trash2, X } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { errorText } from '../services/errors'
import { FieldError } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { focusFirstError, invalidProps, todayISO } from '../services/validate'
import { Modal } from './salaryCommon'
import { ConfirmDialog } from './hiringCommon'
import { usePick, useDebounced } from './EmployeePick'

/* §75 (§66 phase 9): Learning Admin → Reminders (HR, English). The reminder rules (when, how often, which channels,
 * escalation to the manager / HR / a person; group HR edits them, they are shared by every company), Send Due Reminders
 * Now (for the HR's own people, in the background), and the delivery report per course and channel. Also the course
 * editor's Mandatory, Reminder Rule and Recommend For fields. */

const CH = { app: 'App', whatsapp: 'WhatsApp', email: 'E-mail' }
const TO = { manager: 'their manager', hr: 'HR', person: 'a person' }
export const MANDATORY_CATEGORIES = ['safety', 'induction', 'compliance', 'posh', 'conduct', 'privacy', 'security']
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
const hour = (h) => `${String(h).padStart(2, '0')}:00`
const asArr = (d) => (Array.isArray(d) ? d : d?.items || d?.departments || [])
const VIA = { quiz: 'Quiz', items: 'Went through it', hr: 'HR, with a note', session: 'Classroom', lms: 'Outside LMS' }
export const viaLabel = (v) => VIA[v] || ''

export function ruleWords(r) {
  const out = []
  if (r.before_days?.length) out.push(`${r.before_days.join(', ')} ${r.before_days.length === 1 && r.before_days[0] === 1 ? 'day' : 'days'} before`)
  if (r.on_due) out.push('on the due date')
  if (r.overdue_every) out.push(`overdue: the day after, then every ${plural(r.overdue_every, 'day')}${r.overdue_max ? ` (at most ${r.overdue_max})` : ''}`)
  const esc = (r.escalations || []).map((e) => `${TO[e.to] || e.to}${e.to === 'person' && e.person_name ? ` (${e.person_name})` : ''} ${e.after ? `after ${plural(e.after, 'overdue reminder')}` : 'with the first overdue reminder'}`)
  return [out.join(', ') || 'No reminders', (r.channels || []).map((c) => CH[c]).join(' + '), esc.length ? `tell ${esc.join('; ')}` : null, `from ${hour(r.send_hour ?? 9)}`].filter(Boolean).join(' · ')
}

const toForm = (r) => ({
  id: r?.id, name: r?.name || '', before_days: (r?.before_days || [3]).join(', '), on_due: r ? !!r.on_due : true,
  overdue_every: String(r?.overdue_every ?? 7), overdue_max: r?.overdue_max ? String(r.overdue_max) : '',
  channels: r?.channels || ['app'], escalations: (r?.escalations || []).map((e) => ({ ...e, after: String(e.after ?? 0) })),
  note: r?.note || '', send_hour: String(r?.send_hour ?? 9), is_default: !!r?.is_default, is_active: r ? r.is_active !== false : true,
})

function checkRule(f) {
  const errs = {}
  if (f.name.trim().length < 2 || f.name.trim().length > 80) errs.name = 'A name of 2 to 80 characters'
  const days = f.before_days.split(',').map((x) => x.trim()).filter(Boolean)
  if (days.some((d) => !/^\d+$/.test(d) || Number(d) < 1 || Number(d) > 60)) errs.before_days = 'Whole numbers from 1 to 60, like 7, 3'
  else if (new Set(days).size > 4) errs.before_days = 'At most 4'
  if (!/^\d+$/.test(f.overdue_every) || Number(f.overdue_every) > 30) errs.overdue_every = '0 (none) to 30 days'
  if (f.overdue_max && (!/^\d+$/.test(f.overdue_max) || Number(f.overdue_max) < 1 || Number(f.overdue_max) > 20)) errs.overdue_max = '1 to 20, or empty'
  if (!f.channels.length) errs.channels = 'Pick at least one'
  f.escalations.forEach((e, i) => {
    if (!/^\d+$/.test(e.after) || Number(e.after) > 20) errs[`escalations.${i}.after`] = '0 to 20'
    if (e.to === 'person' && !e.person_id) errs[`escalations.${i}.person_id`] = 'Pick the person'
    if (!e.channels?.length) errs[`escalations.${i}.channels`] = 'App, e-mail or both'
  })
  if (f.note.length > 300) errs.note = 'At most 300 characters'
  return errs
}

const ruleBody = (f) => ({
  name: f.name.trim(), before_days: f.before_days.split(',').map((x) => x.trim()).filter(Boolean).map(Number), on_due: f.on_due,
  overdue_every: Number(f.overdue_every), overdue_max: f.overdue_max ? Number(f.overdue_max) : null, channels: f.channels,
  escalations: f.escalations.map((e) => ({ after: Number(e.after), to: e.to, person_id: e.to === 'person' ? Number(e.person_id) : null, channels: e.channels })),
  note: f.note.trim() || null, send_hour: Number(f.send_hour), is_default: f.is_default, is_active: f.is_active,
})

function PersonPick({ id, value, name, onChange, error }) {
  const [q, setQ] = useState('')
  const found = usePick({ q: useDebounced(q), enabled: q.length > 0 })
  return (
    <div className="space-y-1">
      {value ? (
        <p className="flex items-center gap-1.5 text-sm"><span className="[overflow-wrap:anywhere]">{name || `#${value}`}</span>
          <button type="button" className="btn-icon text-slate-500" aria-label="Pick someone else" title="Pick someone else" onClick={() => onChange(null, '')}><X size={14} /></button></p>
      ) : (
        <>
          <input id={id} type="search" className="input text-sm" placeholder="Type a name or code" value={q} onChange={(e) => setQ(e.target.value)} {...invalidProps(id, error)} />
          {q && (found.data || []).length > 0 && (
            <ul className="max-h-40 overflow-auto rounded border border-slate-200 divide-y divide-slate-100">
              {(found.data || []).slice(0, 8).map((p) => (
                <li key={p.id}><button type="button" className="w-full text-start px-2 py-1.5 text-sm hover:bg-slate-50 min-h-11 sm:min-h-0" onClick={() => { onChange(p.id, p.name); setQ('') }}>
                  {p.name}{p.employee_code ? ` (${p.employee_code})` : ''}</button></li>
              ))}
            </ul>
          )}
        </>
      )}
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

function RuleForm({ rule, onClose }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => toForm(rule))
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (patch) => { setF((x) => ({ ...x, ...patch })); const ks = Object.keys(patch); setErrors((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !ks.some((p) => k === p || k.startsWith(`${p}.`))))) }
  const setEsc = (i, patch) => set({ escalations: f.escalations.map((e, j) => (j === i ? { ...e, ...patch } : e)) })
  const save = useMutation({
    mutationFn: () => (f.id ? api.put(`/api/learning/admin/nudge-rules/${f.id}`, ruleBody(f)) : api.post('/api/learning/admin/nudge-rules', ruleBody(f))).then((r) => r.data),
    onSuccess: () => { toast.success('Rule saved'); qc.invalidateQueries({ queryKey: ['nudge-rules'] }); onClose() },
    onError: (e) => {
      const r = splitErrors(e, (k) => ['name', 'before_days', 'overdue_every', 'overdue_max', 'channels', 'note', 'send_hour'].includes(k) || k.startsWith('escalations'), 'Could not save the rule')
      setErrors(r.fields); setFormErr(r.text); toast.error(r.toast); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkRule(f)
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const preview = ruleWords({ ...ruleBody(f), escalations: f.escalations.map((e) => ({ ...e, after: Number(e.after) || 0 })) })
  return (
    <Modal title={f.id ? `Edit Rule: ${rule.name}` : 'New Reminder Rule'} titleId="nudge-rule-title" onClose={onClose} wide testid="nudge-rule-form">
      <form className="space-y-4" noValidate onSubmit={submit}>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="sm:col-span-2">
            <label className="label label-req" htmlFor="nr-name">Name</label>
            <input id="nr-name" className="input" maxLength={80} value={f.name} onChange={(e) => set({ name: e.target.value })} placeholder="e.g. Compliance: firm" {...invalidProps('nr-name', errors.name)} data-testid="nr-name" />
            <FieldError id="nr-name-error" text={errors.name} />
          </div>
          <div>
            <label className="label" htmlFor="nr-before">Days before the due date</label>
            <input id="nr-before" className="input" inputMode="numeric" value={f.before_days} onChange={(e) => set({ before_days: e.target.value })} placeholder="7, 3" {...invalidProps('nr-before', errors.before_days)} data-testid="nr-before" />
            <FieldError id="nr-before-error" text={errors.before_days} />
          </div>
          <label className="flex items-center gap-2 text-sm sm:mt-7 min-h-11 sm:min-h-0"><input type="checkbox" checked={f.on_due} onChange={(e) => set({ on_due: e.target.checked })} /> On the due date</label>
          <div>
            <label className="label" htmlFor="nr-every">Overdue: every (days)</label>
            <input id="nr-every" type="number" min={0} max={30} step={1} inputMode="numeric" className="input" value={f.overdue_every} onChange={(e) => set({ overdue_every: e.target.value })} {...invalidProps('nr-every', errors.overdue_every)} data-testid="nr-every" />
            <FieldError id="nr-every-error" text={errors.overdue_every} />
            <p className="text-xs text-slate-500 mt-1">The first overdue reminder goes the day after the due date. 0: none.</p>
          </div>
          <div>
            <label className="label" htmlFor="nr-max">At most (overdue reminders)</label>
            <input id="nr-max" type="number" min={1} max={20} step={1} inputMode="numeric" className="input" value={f.overdue_max} placeholder="Empty: while overdue" onChange={(e) => set({ overdue_max: e.target.value })} {...invalidProps('nr-max', errors.overdue_max)} />
            <FieldError id="nr-max-error" text={errors.overdue_max} />
          </div>
          <fieldset className="sm:col-span-2">
            <legend className="label label-req">Channels</legend>
            {Object.entries(CH).map(([k, l]) => (
              <label key={k} className="me-4 inline-flex items-center gap-1.5 text-sm min-h-11 sm:min-h-0">
                <input type="checkbox" checked={f.channels.includes(k)} onChange={(e) => set({ channels: e.target.checked ? [...f.channels, k] : f.channels.filter((x) => x !== k) })} data-testid={`nr-ch-${k}`} /> {l}
              </label>
            ))}
            <FieldError id="nr-ch-error" text={errors.channels} />
            <p className="text-xs text-slate-500">The app also sends a phone notification to people who turned them on. WhatsApp goes to people who said yes; e-mail to people with an address. Someone reached by none of these gets the app notification.</p>
          </fieldset>
          <fieldset className="sm:col-span-2 space-y-2">
            <legend className="label">Escalation</legend>
            {f.escalations.map((e, i) => (
              <div key={i} className="rounded-lg border border-slate-200 p-3 grid grid-cols-1 sm:grid-cols-[7rem_1fr_auto] gap-2 items-start" data-testid={`nr-esc-${i}`}>
                <div>
                  <label className="label" htmlFor={`nr-esc-${i}-after`}>After (reminders)</label>
                  <input id={`nr-esc-${i}-after`} type="number" min={0} max={20} step={1} inputMode="numeric" className="input" value={e.after} onChange={(ev) => setEsc(i, { after: ev.target.value })} {...invalidProps(`nr-esc-${i}-after`, errors[`escalations.${i}.after`])} />
                  <FieldError id={`nr-esc-${i}-after-error`} text={errors[`escalations.${i}.after`]} />
                </div>
                <div className="space-y-2 min-w-0">
                  <div>
                    <label className="label" htmlFor={`nr-esc-${i}-to`}>Tell</label>
                    <select id={`nr-esc-${i}-to`} className="input" value={e.to} onChange={(ev) => setEsc(i, { to: ev.target.value, person_id: null })}>
                      <option value="manager">Their manager</option><option value="hr">HR (who look after the person)</option><option value="person">A person</option>
                    </select>
                  </div>
                  {e.to === 'person' && <PersonPick id={`nr-esc-${i}-person`} value={e.person_id} name={e.person_name} error={errors[`escalations.${i}.person_id`]} onChange={(id, name) => setEsc(i, { person_id: id, person_name: name })} />}
                  <div>
                    {['app', 'email'].map((k) => (
                      <label key={k} className="me-4 inline-flex items-center gap-1.5 text-sm min-h-11 sm:min-h-0">
                        <input type="checkbox" checked={(e.channels || []).includes(k)} onChange={(ev) => setEsc(i, { channels: ev.target.checked ? [...(e.channels || []), k] : e.channels.filter((x) => x !== k) })} /> {CH[k]}
                      </label>
                    ))}
                    <FieldError id={`nr-esc-${i}-ch-error`} text={errors[`escalations.${i}.channels`]} />
                  </div>
                </div>
                <button type="button" className="btn-icon text-slate-500 hover:text-red-600" aria-label={`Remove escalation ${i + 1}`} title="Remove" onClick={() => set({ escalations: f.escalations.filter((_, j) => j !== i) })}><Trash2 size={15} /></button>
              </div>
            ))}
            {f.escalations.length < 3 && <button type="button" className="btn-secondary text-sm" onClick={() => set({ escalations: [...f.escalations, { after: '2', to: 'hr', person_id: null, channels: ['app', 'email'] }] })} data-testid="nr-add-esc"><Plus size={14} /> Add an Escalation</button>}
            <p className="text-xs text-slate-500">"After 2" goes one interval after the 2nd overdue reminder; "after 0" with the first. Each goes once, as one message per person listing everyone due.</p>
          </fieldset>
          <div className="sm:col-span-2">
            <label className="label" htmlFor="nr-note">A line added to the message <span className="font-normal text-slate-400">(optional)</span></label>
            <textarea id="nr-note" className="input" rows={2} maxLength={300} value={f.note} onChange={(e) => set({ note: e.target.value })} placeholder="e.g. Questions? Write to learning@company.com" {...invalidProps('nr-note', errors.note)} />
            <FieldError id="nr-note-error" text={errors.note} />
          </div>
          <div>
            <label className="label" htmlFor="nr-hour">Send from</label>
            <select id="nr-hour" className="input" value={f.send_hour} onChange={(e) => set({ send_hour: e.target.value })}>
              {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{hour(h)} in the person's site time</option>)}
            </select>
          </div>
          <div className="space-y-1 sm:mt-6">
            <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" checked={f.is_default} onChange={(e) => set({ is_default: e.target.checked })} data-testid="nr-default" /> The default rule (courses without their own)</label>
            <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" checked={f.is_active} onChange={(e) => set({ is_active: e.target.checked })} /> Active</label>
          </div>
        </div>
        <p className="text-sm text-slate-600 rounded-lg bg-slate-50 p-2 [overflow-wrap:anywhere]" aria-live="polite" data-testid="nr-preview">{preview}</p>
        <FormError text={formErr} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="nr-save">{save.isPending && <Loader2 size={14} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save the Rule'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Rules() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['nudge-rules'], queryFn: () => api.get('/api/learning/admin/nudge-rules').then((r) => r.data) })
  const [editing, setEditing] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/learning/admin/nudge-rules/${id}`),
    onSuccess: () => { toast.success('Rule deleted'); setDeleting(null); qc.invalidateQueries({ queryKey: ['nudge-rules'] }) },
    onError: (e) => { setDeleting(null); toast.error(errorText(e, 'Could not delete the rule')) },
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const { rules, standard, default_id: defaultId, default_courses: defaultCourses, group_hr: group } = q.data
  return (
    <div className="space-y-2">
      {!group && <p className="text-xs text-slate-500">Rules are shared by every company: HR for all companies changes them.</p>}
      {!defaultId && (
        <div className="card p-3 flex flex-wrap items-center gap-2 text-sm" data-testid="nudge-standard">
          <div className="flex-1 min-w-0">
            <p className="font-medium">Standard <span className="chip text-[11px] ms-1">Default</span> <span className="chip text-[11px]">Built In</span></p>
            <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{ruleWords(standard)} · {plural(defaultCourses, 'course')}</p>
          </div>
          {group && <button type="button" className="btn-secondary text-xs" onClick={() => setEditing({ ...standard, id: undefined, name: 'Standard', is_default: true })} data-testid="nudge-standard-edit"><Pencil size={13} /> Copy and Edit</button>}
        </div>
      )}
      {rules.map((r) => (
        <div key={r.id} className={`card p-3 flex flex-wrap items-center gap-2 text-sm ${r.is_active ? '' : 'is-off'}`} data-testid={`nudge-rule-${r.id}`}>
          <div className="flex-1 min-w-0">
            <p className="font-medium [overflow-wrap:anywhere]">{r.name} {r.is_default && <span className="chip text-[11px] ms-1">Default</span>} {!r.is_active && <span className="text-[11px] text-slate-500">Off</span>}</p>
            <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{ruleWords(r)} · {plural(r.is_default ? r.courses + defaultCourses : r.courses, 'course')}</p>
            {r.note && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">Adds: “{r.note}”</p>}
          </div>
          {group && <button type="button" className="btn-secondary text-xs" onClick={() => setEditing(r)} data-testid={`nudge-rule-edit-${r.id}`}><Pencil size={13} /> Edit</button>}
          {group && <button type="button" className="btn-icon text-slate-500 hover:text-red-600" aria-label={`Delete the rule ${r.name}`} title="Delete" onClick={() => setDeleting(r)}><Trash2 size={15} /></button>}
        </div>
      ))}
      {group && <button type="button" className="btn-primary" onClick={() => setEditing({})} data-testid="nudge-rule-new"><Plus size={15} /> New Rule</button>}
      {editing && <RuleForm rule={editing.id ? editing : { ...editing, id: undefined }} onClose={() => setEditing(null)} />}
      {deleting && (
        <ConfirmDialog title={`Delete the Rule “${deleting.name}”?`} danger busy={del.isPending} confirmLabel={del.isPending ? 'Deleting…' : 'Delete'} onClose={() => setDeleting(null)} onConfirm={() => del.mutate(deleting.id)} testid="nudge-rule-delete">
          <p>Reminders already sent stay in the report. A rule some courses use cannot be deleted: give them another rule first.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

function RunNow() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['nudges-run'], queryFn: () => api.get('/api/learning/admin/nudges/run').then((r) => r.data),
    refetchInterval: (query) => (query.state.data?.running ? 2000 : false) })
  const go = useMutation({
    mutationFn: () => api.post('/api/learning/admin/nudges/run').then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['nudges-run'], d); toast.success('Sending the reminders that are due') },
    onError: (e) => toast.error(errorText(e, 'Could not start sending')),
  })
  const d = q.data || {}
  const c = d.counts
  return (
    <div className="card p-3 flex flex-wrap items-center gap-3 text-sm" data-testid="nudges-run">
      <div className="flex-1 min-w-0 basis-60">
        <p className="font-medium">Send Due Reminders Now</p>
        <p className="text-xs text-slate-500" role="status">
          {d.running ? 'Sending now…' : d.error ? d.error : d.finished_at ? `Last run ${d.finished_at.slice(0, 16).replace('T', ' ')} UTC${d.by ? ` by ${d.by}` : ''}: ${plural(c?.reminders || 0, 'reminder')}, ${plural(c?.escalations || 0, 'escalation')}, ${c?.skipped || 0} skipped`
            : 'Reminders go by themselves from each rule\'s hour. This sends what is due now, for your people.'}
        </p>
      </div>
      <button type="button" className="btn-primary" onClick={() => go.mutate()} disabled={go.isPending || d.running} data-testid="nudges-run-now">
        {go.isPending || d.running ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} {d.running ? 'Sending…' : 'Send Now'}
      </button>
    </div>
  )
}

function download(url, name) {
  return api.get(url, { responseType: 'blob' }).then((r) => {
    const href = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = href
    a.download = name
    a.click()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
  })
}

const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10) }

function People({ filters, pick, onClose }) {
  const q = useQuery({ queryKey: ['nudge-people', filters, pick], queryFn: () => api.get('/api/learning/admin/nudges/people', { params: {
    from: filters.from, to: filters.to, course_id: pick.course_id, channel: pick.channel, status: pick.status || undefined, kind: pick.kind } }).then((r) => r.data) })
  return (
    <Modal title={`${pick.course}: ${CH[pick.channel] || pick.channel}${pick.status ? `, ${pick.status}` : ''}`} titleId="nudge-people-title" onClose={onClose} wide testid="nudge-people">
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : !q.data.length ? <EmptyState compact title="Nobody Here" /> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-sm">
            <thead className="bg-slate-50 text-slate-600 text-xs"><tr>
              <th className="text-start p-2">Person</th><th className="text-start p-2">Step</th>{pick.kind === 'escalation' && <th className="text-start p-2">To</th>}
              <th className="text-start p-2">Status</th><th className="text-start p-2">Reason</th><th className="p-2">Sent</th><th className="p-2">Opened</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((r) => (
                <tr key={r.id}>
                  <td className="p-2">{r.name}{r.employee_code && <span className="text-xs text-slate-400"> {r.employee_code}</span>}</td>
                  <td className="p-2">{r.step}</td>{pick.kind === 'escalation' && <td className="p-2">{r.recipient || ''}</td>}
                  <td className="p-2">{r.status}</td><td className="p-2 text-xs text-slate-600 [overflow-wrap:anywhere]">{r.reason || ''}</td>
                  <td className="p-2 text-xs whitespace-nowrap">{(r.sent_at || '').slice(0, 16).replace('T', ' ')}</td>
                  <td className="p-2 text-xs whitespace-nowrap">{(r.opened_at || '').slice(0, 16).replace('T', ' ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  )
}

function DeliveryReport() {
  const courses = useQuery({ queryKey: ['learning-admin-courses'], queryFn: () => api.get('/api/learning/admin/courses').then((r) => r.data) })
  const [filters, setFilters] = useState({ from: daysAgo(30), to: todayISO(), course_id: '', channel: '' })
  const [pick, setPick] = useState(null)
  const params = { from: filters.from, to: filters.to, course_id: filters.course_id || undefined, channel: filters.channel || undefined }
  const q = useQuery({ queryKey: ['nudge-report', params], queryFn: () => api.get('/api/learning/admin/nudges/report', { params }).then((r) => r.data) })
  const n = (row, key, status) => {
    const v = row[key]
    if (v == null) return <span className="text-slate-400" title="E-mail gives no delivery receipt">Not known</span>
    if (!v) return <span className="text-slate-400">0</span>
    return <button type="button" className="text-brand-700 hover:underline min-h-11 sm:min-h-0 px-1" onClick={() => setPick({ ...row, status })} aria-label={`${v} ${key}: see who`}>{v}</button>
  }
  return (
    <div className="space-y-3" data-testid="nudge-report">
      <div className="flex flex-wrap items-end gap-2">
        <div><label className="label" htmlFor="nrep-from">From</label><input id="nrep-from" type="date" className="input text-sm" value={filters.from} max={filters.to} onChange={(e) => setFilters({ ...filters, from: e.target.value })} /></div>
        <div><label className="label" htmlFor="nrep-to">To</label><input id="nrep-to" type="date" className="input text-sm" value={filters.to} min={filters.from} onChange={(e) => setFilters({ ...filters, to: e.target.value })} /></div>
        <select className="input w-auto text-sm" aria-label="Course" value={filters.course_id} onChange={(e) => setFilters({ ...filters, course_id: e.target.value })}>
          <option value="">All courses</option>
          {asArr(courses.data).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </select>
        <select className="input w-auto text-sm" aria-label="Channel" value={filters.channel} onChange={(e) => setFilters({ ...filters, channel: e.target.value })}>
          <option value="">All channels</option>
          {Object.entries(CH).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <button type="button" className="btn-secondary text-sm ms-auto" onClick={() => download(`/api/learning/admin/nudges/report/export?${new URLSearchParams(Object.entries(params).filter(([, v]) => v))}`, `training_reminders_${filters.from}_${filters.to}.xlsx`).catch((e) => toast.error(errorText(e, 'Could not download the Excel file')))}>
          <Download size={14} /> Excel</button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : (
        <>
          {q.data.test_mode && <p className="text-xs text-amber-800 bg-amber-50 rounded-md p-2" role="note" data-testid="nudge-test-mode">Messaging is in test mode: WhatsApp, SMS and e-mail are recorded, nothing leaves the server.</p>}
          {!q.data.rows.length ? <div className="card"><EmptyState compact title="No Reminders in This Period" text="Reminders sent by the rules show here, per course and channel." /></div> : (
            <div className="card overflow-x-auto">
              <table className="w-full min-w-[44rem] text-sm">
                <thead className="bg-slate-50 text-slate-600 text-xs"><tr>
                  <th className="text-start p-2">Course</th><th className="text-start p-2">Kind</th><th className="text-start p-2">Channel</th>
                  <th className="p-2">Sent</th><th className="p-2">Delivered</th><th className="p-2">Failed</th><th className="p-2">Skipped</th><th className="p-2">Opened</th><th className="p-2">Read</th>
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {q.data.rows.map((r) => (
                    <tr key={`${r.course_id}-${r.kind}-${r.channel}`} data-testid={`nudge-row-${r.course_id}-${r.kind}-${r.channel}`}>
                      <td className="p-2 [overflow-wrap:anywhere]">{r.course}</td><td className="p-2">{r.kind === 'escalation' ? 'Escalation' : 'Reminder'}</td><td className="p-2">{CH[r.channel] || r.channel}</td>
                      <td className="p-2 text-center">{n(r, 'sent', '')}</td><td className="p-2 text-center">{n(r, 'delivered', 'delivered')}</td>
                      <td className="p-2 text-center text-red-700">{n(r, 'failed', 'failed')}</td><td className="p-2 text-center">{n(r, 'skipped', 'skipped')}</td>
                      <td className="p-2 text-center">{n(r, 'opened', 'opened')}</td><td className="p-2 text-center">{r.read == null ? '' : r.read}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-xs text-slate-500">Delivered: the app always; WhatsApp and SMS when the provider says so; e-mail is not known. Opened: the person opened the course from that message's link. Read: WhatsApp read receipts.</p>
        </>
      )}
      {pick && <People filters={filters} pick={pick} onClose={() => setPick(null)} />}
    </div>
  )
}

export function RemindersTab() {
  return (
    <div className="space-y-6" data-testid="lrn-reminders-tab">
      <RunNow />
      <section className="space-y-2" aria-labelledby="nudge-rules-h">
        <h2 id="nudge-rules-h" className="section-title">Reminder Rules</h2>
        <Rules />
      </section>
      <section className="space-y-2" aria-labelledby="nudge-report-h">
        <h2 id="nudge-report-h" className="section-title">Delivery Report</h2>
        <DeliveryReport />
      </section>
    </div>
  )
}

/* The course editor's part: Mandatory, the reminder rule, Recommend For */
export const nudgeForm = (c) => ({
  mandatory: c ? !!c.mandatory : null, nudge_rule_id: c?.nudge_rule_id ?? '',
  rec_designations: (c?.recommend?.designations || []).join(', '), rec_departments: c?.recommend?.department_ids || [],
  rec_keywords: (c?.recommend?.keywords || []).join(', '), lms: c?.lms || null,
})
const list = (s) => s.split(',').map((x) => x.trim()).filter(Boolean)
export const nudgeBody = (f) => ({
  mandatory: f.mandatory, nudge_rule_id: f.nudge_rule_id === '' ? null : Number(f.nudge_rule_id),
  recommend: { designations: list(f.rec_designations), department_ids: f.rec_departments, keywords: list(f.rec_keywords) },
})

export function CourseNudgeFields({ f, set }) {
  const rules = useQuery({ queryKey: ['nudge-rules'], queryFn: () => api.get('/api/learning/admin/nudge-rules').then((r) => r.data) })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data) })
  const mandatory = f.required_before_work || (f.mandatory ?? MANDATORY_CATEGORIES.includes(f.category))
  const all = rules.data?.rules || []
  const def = all.find((r) => r.id === rules.data?.default_id)
  return (
    <section className="card p-4 grid grid-cols-1 sm:grid-cols-2 gap-3" data-testid="lc-nudges">
      <h2 className="section-title sm:col-span-2">Reminders and Suggestions</h2>
      <label className="flex items-start gap-2 text-sm sm:col-span-2">
        <input type="checkbox" className="mt-1" checked={mandatory} disabled={f.required_before_work} onChange={(e) => set({ mandatory: e.target.checked })} data-testid="lc-mandatory" />
        <span>Mandatory: people can't turn its reminders off, and it is never suggested. {f.required_before_work ? 'A "before work" course is always mandatory.' : 'On by default for safety, compliance, POSH, conduct, privacy and security courses.'}</span>
      </label>
      <div>
        <label className="label" htmlFor="lc-rule">Reminder rule</label>
        <select id="lc-rule" className="input" value={f.nudge_rule_id} onChange={(e) => set({ nudge_rule_id: e.target.value })} data-testid="lc-rule">
          <option value="">The default rule ({def ? def.name : 'Standard'})</option>
          {all.filter((r) => r.is_active).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
        <p className="text-xs text-slate-500 mt-1">Rules: Learning Admin → Reminders.</p>
      </div>
      <div>
        <label className="label" htmlFor="lc-rec-des">Suggest to designations <span className="font-normal text-slate-400">(comma separated)</span></label>
        <input id="lc-rec-des" className="input" value={f.rec_designations} onChange={(e) => set({ rec_designations: e.target.value })} placeholder="Machine Operator, Supervisor" data-testid="lc-rec-des" />
      </div>
      <div>
        <label className="label" htmlFor="lc-rec-dept">Suggest to departments</label>
        <select id="lc-rec-dept" multiple className="input min-h-[5rem]" value={f.rec_departments.map(String)} onChange={(e) => set({ rec_departments: [...e.target.selectedOptions].map((o) => Number(o.value)) })}>
          {asArr(depts.data).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="lc-rec-kw">Keywords for development goals <span className="font-normal text-slate-400">(comma separated)</span></label>
        <input id="lc-rec-kw" className="input" value={f.rec_keywords} onChange={(e) => set({ rec_keywords: e.target.value })} placeholder="excel, communication" data-testid="lc-rec-kw" />
        <p className="text-xs text-slate-500 mt-1">A non-mandatory course is suggested (up to 5 per person) for these designations and departments, to people whose open development goals use these words, and when 3 people in the same role passed it.</p>
      </div>
    </section>
  )
}
