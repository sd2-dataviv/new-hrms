import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ShieldCheck, FileText, BarChart3, Timer, Lock, AlertTriangle, Plus, Loader2, Send, Archive, Trash2, Save, Pencil,
  X, Unlock, Check, Eye, ClipboardList, Play, StickyNote, CalendarClock, CircleCheck, Ban, Download, Eraser, Settings2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import { checkField, focusFirstError, confirmDiscard, isoDaysFromToday, todayISO } from '../services/validate'
import { errorText } from '../services/errors'
import { plural } from '../services/plural'
import EmptyState from '../components/EmptyState'
import EmployeePick from '../components/EmployeePick'
import { dirOf } from '../i18n/langs'
import { Field, useConfirm } from '../components/hiringCommon'
import { Modal } from '../components/salaryCommon'
import Tabs from '../components/Tabs'

/* Phase 17 C: privacy for HR. The consent notice (drafts, publish, archive), who agreed (%), the retention
 * rules with "what goes in the next 30 days" and legal holds, and the breach log (DPDP Act 2023).
 * §77: the data-request register (Requests; ?tab=requests&id= opens one). Full HR changes them; other HR
 * (and the auditor) can look. */

const TABS = [['notices', 'Notices', FileText], ['report', 'Consent Report', BarChart3], ['requests', 'Requests', ClipboardList],
  ['retention', 'Retention', Timer], ['holds', 'Legal Holds', Lock], ['breaches', 'Breach Log', AlertTriangle]]
const LANGS = [['en', 'English'], ['hi', 'Hindi'], ['ar', 'Arabic']]
const STATUS_TONE = { draft: 'bg-slate-100 text-slate-700', published: 'bg-emerald-50 text-emerald-700', archived: 'bg-amber-50 text-amber-800',
  open: 'bg-red-50 text-red-700', closed: 'bg-slate-100 text-slate-700' }
const pill = 'inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize'
const SENSITIVE = ['monthly_salary', 'bank_account', 'iban', 'pan', 'uan', 'aadhaar', 'id_number', 'date_of_birth', 'address', 'phone', 'face_photo', 'location']

function useRefresh() {
  const qc = useQueryClient()
  return (...keys) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
}

/* ─────────────────────────────────────────────────────────────── notices */

function NoticeEditor({ notice, onClose }) {
  const refresh = useRefresh()
  const [lang, setLang] = useState('en')
  const [form, setForm] = useState(() => ({ title: { ...notice.title }, body: { ...notice.body },
    purposes: notice.purposes.map((p) => ({ ...p, label: { ...(typeof p.label === 'string' ? { en: p.label } : p.label) } })) }))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [first] = useState(form)
  const dirty = JSON.stringify(form) !== JSON.stringify(first)
  const save = useMutation({
    mutationFn: () => api.put(`/api/privacy/notices/${notice.id}`, form).then((r) => r.data),
    onSuccess: () => { toast.success('Draft saved'); refresh('privacy-notices'); onClose() },
    onError: (e) => { const r = splitErrors(e, ['title', 'body', 'purposes'], 'Could not save the draft'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const setText = (k, v) => { setForm({ ...form, [k]: { ...form[k], [lang]: v } }); setErrors((x) => ({ ...x, [k]: '' })) }
  const setPurpose = (i, patch) => { setForm({ ...form, purposes: form.purposes.map((p, j) => (j === i ? { ...p, ...patch } : p)) }); setErrors((x) => ({ ...x, purposes: '' })) }
  const dir = dirOf(lang)
  // The server's checks (services/privacy.py): English title and text, each purpose a unique key and an English line
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = {}
    if (!(form.title.en || '').trim()) errs.title = 'The English text is needed'
    if (!(form.body.en || '').trim()) errs.body = 'The English text is needed'
    const keys = form.purposes.map((p) => String(p.key || '').trim().toLowerCase().replace(/[^a-z0-9_]/g, ''))
    if (!form.purposes.length) errs.purposes = 'List at least one purpose'
    else {
      const i = keys.findIndex((k, j) => !k || keys.indexOf(k) !== j)
      if (i >= 0) errs.purposes = `Purpose #${i + 1}: a short unique key, e.g. whatsapp`
      else {
        const n = form.purposes.findIndex((p) => !(p.label?.en || '').trim())
        if (n >= 0) errs.purposes = `Purpose #${n + 1}: the English text is needed`
      }
    }
    if ((errs.title || errs.body || errs.purposes) && lang !== 'en') setLang('en')
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <form className="card p-4 space-y-3" data-testid="pa-editor" noValidate onSubmit={submit}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-slate-900 flex-1">Edit Draft, Version {notice.version}</h3>
        <Tabs label="Language" value={lang} onChange={setLang} fit tabs={LANGS.map(([k, n]) => ({ id: k, label: n }))} />
      </div>
      <div>
        <label className="label" htmlFor="pa-title">Title ({lang})</label>
        <input id="pa-title" className="input" maxLength={200} dir={dir} value={form.title[lang] || ''} onChange={(e) => setText('title', e.target.value)} {...errProps('pa-title', errors.title)} />
        <FieldError id="pa-title-error" text={errors.title} />
      </div>
      <div>
        <label className="label" htmlFor="pa-body">Notice text ({lang})</label>
        <textarea id="pa-body" rows={6} className="input" maxLength={6000} dir={dir} value={form.body[lang] || ''} onChange={(e) => setText('body', e.target.value)} {...errProps('pa-body', errors.body)} />
        <FieldError id="pa-body-error" text={errors.body} />
      </div>
      <fieldset className="space-y-2" {...errProps('pa-purposes', errors.purposes)}>
        <legend className="label">Purposes</legend>
        {form.purposes.map((p, i) => (
          <div key={i} className="rounded-lg border border-slate-200 p-3 space-y-2">
            <div className="flex flex-wrap gap-2 items-end">
              <div className="w-36">
                <label className="label" htmlFor={`pa-pk-${i}`}>Key</label>
                <input id={`pa-pk-${i}`} className="input font-mono" dir="ltr" maxLength={40} value={p.key} onChange={(e) => setPurpose(i, { key: e.target.value })} />
              </div>
              <label className="inline-flex items-center gap-1.5 text-sm min-h-11 sm:min-h-0">
                <input type="checkbox" checked={!!p.required} onChange={(e) => setPurpose(i, { required: e.target.checked })} /> Needed (not optional)
              </label>
              <label className="inline-flex items-center gap-1.5 text-sm min-h-11 sm:min-h-0">
                <input type="checkbox" checked={p.withdrawable !== false} onChange={(e) => setPurpose(i, { withdrawable: e.target.checked })} /> Can be withdrawn
              </label>
              <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" onClick={() => setForm({ ...form, purposes: form.purposes.filter((_, j) => j !== i) })}>
                <Trash2 size={14} aria-hidden="true" /> Remove
              </button>
            </div>
            <label className="label" htmlFor={`pa-pl-${i}`}>What and why ({lang})</label>
            <input id={`pa-pl-${i}`} className="input" maxLength={300} dir={dir} value={p.label[lang] || ''} onChange={(e) => setPurpose(i, { label: { ...p.label, [lang]: e.target.value } })} />
          </div>
        ))}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setForm({ ...form, purposes: [...form.purposes, { key: '', label: {}, required: false, withdrawable: true }] })}>
          <Plus size={14} aria-hidden="true" /> Add a Purpose
        </button>
        <FieldError id="pa-purposes-error" text={errors.purposes} />
      </fieldset>
      <FormError text={error} />
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="pa-save">
          {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Draft'}
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close}><X size={14} aria-hidden="true" /> Close</button>
      </div>
    </form>
  )
}

function Notices({ canEdit }) {
  const refresh = useRefresh()
  const [editing, setEditing] = useState(null)
  const [preview, setPreview] = useState(null)
  const q = useQuery({ queryKey: ['privacy-notices'], queryFn: () => api.get('/api/privacy/notices').then((r) => r.data) })
  const act = useMutation({
    mutationFn: ({ id, what }) => (what === 'delete' ? api.delete(`/api/privacy/notices/${id}`) : api.post(`/api/privacy/notices/${id}/${what}`)),
    onSuccess: (_, { what }) => { toast.success({ publish: 'Published: everyone is asked at their next visit', archive: 'Taken down: nobody is asked any more', delete: 'Draft deleted' }[what]); refresh('privacy-notices', 'privacy-me', 'privacy-report') },
    onError: (e, { what }) => toast.error(splitErrors(e, [], { publish: 'Could not publish the notice', archive: 'Could not take the notice down', delete: 'Could not delete the draft' }[what]).toast),
  })
  const create = useMutation({
    mutationFn: () => api.post('/api/privacy/notices', {}).then((r) => r.data),
    onSuccess: (n) => { toast.success(`Draft version ${n.version} made from the ready-made text`); refresh('privacy-notices'); setEditing(n) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not make a draft').toast),
  })
  const [ask, dialog] = useConfirm()
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the notices" />
  const d = q.data
  const openDraft = d.notices.find((n) => n.status === 'draft')
  return (
    <div className="space-y-3" data-testid="pa-notices">
      <p className="text-sm text-slate-600">
        {d.current_version ? `Version ${d.current_version} is in force: ${d.accepted} of ${d.total} people agreed (${d.percent}%).`
          : 'No notice is in force: nobody is asked. Make a draft from the ready-made text (English, Hindi, Arabic), check it, then publish.'}
      </p>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => create.mutate()} disabled={create.isPending || !!openDraft}
            aria-describedby={openDraft ? 'pa-new-hint' : undefined} data-testid="pa-new">
            {create.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />} New Draft
          </button>
          {openDraft && <span id="pa-new-hint" className="text-xs text-slate-600">Version {openDraft.version} is still a draft: edit, publish or delete it first.</span>}
        </div>
      )}
      {editing && <NoticeEditor key={editing.id} notice={editing} onClose={() => setEditing(null)} />}
      <ul className="card divide-y divide-slate-100">
        {d.notices.length === 0 && <li><EmptyState compact icon={FileText} title="No Notices Yet" text={canEdit ? 'Make a draft with New Draft, check it, then publish.' : 'Full HR makes and publishes the notice.'} /></li>}
        {d.notices.map((n) => (
          <li key={n.id} className="p-4 space-y-2" data-testid={`pa-notice-${n.version}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-slate-900 min-w-0 break-words flex-1">v{n.version} · {n.title?.en}</span>
              <span className={`${pill} ${STATUS_TONE[n.status]}`} data-testid={`pa-status-${n.version}`}>{n.status}</span>
            </div>
            <p className="text-xs text-slate-500">
              {n.published_at ? `Published ${fmtWhen(n.published_at)}` : `Made ${fmtWhen(n.created_at)}`}{n.archived_at ? ` · taken down ${fmtWhen(n.archived_at)}` : ''}
              {' · '}{n.purposes.length} purposes
            </p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setPreview(preview === n.id ? null : n.id)} aria-expanded={preview === n.id}>
                <Eye size={14} aria-hidden="true" /> {preview === n.id ? 'Hide' : 'Read'}
              </button>
              {canEdit && n.status === 'draft' && (
                <>
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(n)}><Pencil size={14} aria-hidden="true" /> Edit</button>
                  <button type="button" className="btn-primary min-h-11 sm:min-h-0" data-testid={`pa-publish-${n.version}`} disabled={act.isPending}
                    onClick={async () => { if (await ask({ title: 'Publish the Notice?', text: `Publish version ${n.version}? Everyone is asked to agree at their next visit.`, confirmLabel: 'Publish' })) act.mutate({ id: n.id, what: 'publish' }) }}>
                    <Send size={14} aria-hidden="true" /> Publish
                  </button>
                  <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" disabled={act.isPending}
                    onClick={async () => { if (await ask({ title: 'Delete the Draft?', text: `Delete the draft of version ${n.version}?`, confirmLabel: 'Delete', danger: true })) act.mutate({ id: n.id, what: 'delete' }) }}>
                    <Trash2 size={14} aria-hidden="true" /> Delete
                  </button>
                </>
              )}
              {canEdit && n.status === 'published' && (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" data-testid={`pa-archive-${n.version}`} disabled={act.isPending}
                  onClick={async () => { if (await ask({ title: 'Take the Notice Down?', text: 'Take this notice down? Nobody will be asked any more; the answers given are kept.', confirmLabel: 'Take Down', danger: true })) act.mutate({ id: n.id, what: 'archive' }) }}>
                  <Archive size={14} aria-hidden="true" /> Take Down
                </button>
              )}
            </div>
            {preview === n.id && (
              <div className="rounded-lg bg-slate-50 p-3 space-y-2 text-sm">
                {LANGS.map(([k, name]) => n.body?.[k] && (
                  <div key={k} dir={dirOf(k)}>
                    <p className="text-xs font-semibold text-slate-500">{name}</p>
                    <p className="font-medium">{n.title?.[k]}</p>
                    <p className="whitespace-pre-line text-slate-700">{n.body[k]}</p>
                  </div>
                ))}
                <ul className="list-disc ps-5 break-words">{n.purposes.map((p) => <li key={p.key}>{p.label?.en} <span className="text-xs text-slate-500">({p.required ? 'needed' : 'optional'})</span></li>)}</ul>
              </div>
            )}
          </li>
        ))}
      </ul>
      {dialog}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── report */

function Report() {
  const [only, setOnly] = useState(false)
  const q = useQuery({ queryKey: ['privacy-report'], queryFn: () => api.get('/api/privacy/report').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the report" />
  const d = q.data
  const rows = only ? d.rows.filter((r) => !r.accepted_current) : d.rows
  return (
    <div className="space-y-3" data-testid="pa-report">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {[['Agreed', `${d.accepted} / ${d.total}`], ['Percent', `${d.percent}%`], ['WhatsApp yes', d.optional_yes?.whatsapp || 0], ['Withdrawals', Object.values(d.withdrawn || {}).reduce((a, b) => a + b, 0)]].map(([k, v]) => (
          <div key={k} className="card p-3 min-w-0"><p className="text-xs text-slate-500">{k}</p><p className="text-lg font-semibold" data-testid={`pa-stat-${k}`}>{v}</p></div>
        ))}
      </div>
      {!d.notice && <p className="text-sm text-slate-600">No notice is in force.</p>}
      <label className="inline-flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
        <input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Only people who haven't agreed yet
      </label>
      <div className="card overflow-x-auto">
        <table className="min-w-full w-full text-sm">
          <thead className="bg-slate-50 text-start text-xs text-slate-500">
            <tr><th className="px-3 py-2">Person</th><th className="px-3 py-2">Version</th><th className="px-3 py-2">Agreed on</th><th className="px-3 py-2">Optional</th><th className="px-3 py-2">Withdrawn</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 && <tr><td colSpan={5}><EmptyState compact icon={BarChart3} title={only ? 'Everyone Has Agreed' : 'No People Yet'} text={only ? 'Nobody is waiting to answer the notice.' : 'Active staff show here with their answers.'} /></td></tr>}
            {rows.map((r) => (
              <tr key={r.employee_id}>
                <td className="px-3 py-2 min-w-[10rem] break-words">{r.name}{r.employee_code && <span className="ms-1 text-xs text-slate-500" dir="ltr">#{r.employee_code}</span>}</td>
                <td className="px-3 py-2">{r.version ? `v${r.version}` : '—'} {r.accepted_current && <Check size={13} className="inline text-emerald-600" aria-label="current" />}</td>
                <td className="px-3 py-2 whitespace-nowrap">{r.accepted_at ? fmtDay(r.accepted_at) : 'Not yet'}</td>
                <td className="px-3 py-2">{r.purposes.join(', ') || '—'}</td>
                <td className="px-3 py-2">{r.withdrawn.join(', ') || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── retention and holds */

function HoldForm({ person, onDone }) {
  const refresh = useRefresh()
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const place = useMutation({
    mutationFn: () => api.post('/api/privacy/holds', { employee_id: person.employee_id, reason: reason.trim() }).then((r) => r.data),
    onSuccess: () => { toast.success(`${person.name} is on legal hold`); refresh('privacy-holds', 'privacy-preview'); onDone() },
    onError: (e) => { const r = splitErrors(e, ['reason', 'employee_id'], 'Could not place the hold'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const id = `pa-hold-${person.employee_id}`
  const submit = (e) => {
    e.preventDefault()
    const m = checkField(reason, { required: true, min: 3, max: 300, requiredText: 'Why the hold (a dispute, an inspection, a court order...)' })
    if (m) { setErrors({ reason: m.startsWith('At least') ? 'Why the hold (a dispute, an inspection, a court order...)' : m }); focusFirstError(); return }
    place.mutate()
  }
  return (
    <form className="flex flex-wrap items-start gap-2 mt-2" noValidate onSubmit={submit}>
      <div className="flex-1 min-w-0 sm:min-w-48">
        <label className="label label-req" htmlFor={id}>Why the hold</label>
        <input id={id} className="input" maxLength={300} value={reason} onChange={(e) => { setReason(e.target.value); setErrors({}) }} placeholder="A dispute, an inspection, a court order…" {...errProps(id, errors.reason || errors.employee_id)} />
        <FieldError id={`${id}-error`} text={errors.reason || errors.employee_id} />
      </div>
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 sm:mt-6" disabled={place.isPending}>
        {place.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Lock size={14} aria-hidden="true" />} {place.isPending ? 'Placing…' : 'Place Hold'}
      </button>
    </form>
  )
}

function PersonList({ title, people, canEdit, testid }) {
  const [holding, setHolding] = useState(null)
  return (
    <div data-testid={testid}>
      <h4 className="text-sm font-semibold text-slate-800">{title} ({people.length})</h4>
      {people.length === 0 ? <p className="text-sm text-slate-500">Nobody.</p> : (
        <ul className="divide-y divide-slate-100">
          {people.map((p) => (
            <li key={p.employee_id} className="py-2">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium flex-1 min-w-0 break-words">{p.name}</span>
                <span className="text-xs text-slate-500 whitespace-nowrap">left {fmtDay(p.last_working_day)} · due {fmtDay(p.due_on)}</span>
                {p.on_hold
                  ? <span className={`${pill} bg-amber-50 text-amber-800`}><Lock size={11} className="me-1" aria-hidden="true" /> On hold</span>
                  : canEdit && <button type="button" className="btn-secondary !py-1 min-h-11 sm:min-h-0" onClick={() => setHolding(holding === p.employee_id ? null : p.employee_id)}><Lock size={13} aria-hidden="true" /> Legal Hold</button>}
              </div>
              {holding === p.employee_id && <HoldForm person={p} onDone={() => setHolding(null)} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Retention({ canEdit }) {
  const refresh = useRefresh()
  const s = useQuery({ queryKey: ['privacy-retention'], queryFn: () => api.get('/api/privacy/retention').then((r) => r.data) })
  const p = useQuery({ queryKey: ['privacy-preview'], queryFn: () => api.get('/api/privacy/retention/preview').then((r) => r.data) })
  const [form, setForm] = useState(null)
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: () => api.put('/api/privacy/retention', Object.fromEntries(Object.entries(form).map(([k, v]) => [k, k === 'enabled' ? v : Number(v)]))).then((r) => r.data),
    onSuccess: () => { toast.success('Retention rules saved'); setErrors({}); setForm(null); refresh('privacy-retention', 'privacy-preview') },
    onError: (e) => { const r = splitErrors(e, Object.keys(form || {}), 'Could not save the retention rules'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  if (s.isLoading) return <LoadingSpinner />
  if (s.isError) return <LoadError error={s.error} onRetry={s.refetch} retrying={s.isFetching} fallback="Could not load the retention rules" />
  const cur = form || s.data.settings
  const edit = (k, v) => { setForm({ ...cur, [k]: v }); setErrors((x) => ({ ...x, [k]: '' })) }
  // The server's limits come with the settings
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const k of Object.keys(s.data.labels)) {
      const [lo, hi] = s.data.limits[k]
      const m = checkField(cur[k], { required: true, requiredText: 'Give a whole number', number: true, integer: true, minNum: lo, maxNum: hi })
      if (m) errs[k] = m
    }
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate()
  }
  return (
    <div className="space-y-4">
      <form className="card p-4 space-y-3" aria-labelledby="pa-ret-title" noValidate onSubmit={submit}>
        <h3 id="pa-ret-title" className="font-semibold text-slate-900">Rules (the Daily Job)</h3>
        <label className="inline-flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
          <input type="checkbox" checked={!!cur.enabled} disabled={!canEdit} onChange={(e) => edit('enabled', e.target.checked)} /> On: remove data when its time is up
        </label>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {Object.entries(s.data.labels).map(([k, label]) => (
            <div key={k}>
              <label className="label" htmlFor={`pa-r-${k}`}>{label}</label>
              <input id={`pa-r-${k}`} type="number" inputMode="numeric" step="1" className="input" min={s.data.limits[k][0]} max={s.data.limits[k][1]}
                value={cur[k]} disabled={!canEdit} onChange={(e) => edit(k, e.target.value)} {...errProps(`pa-r-${k}`, errors[k])} />
              <FieldError id={`pa-r-${k}-error`} text={errors[k]} />
            </div>
          ))}
        </div>
        {canEdit && form && (
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="pa-ret-save">
            {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Rules'}
          </button>
        )}
      </form>
      <section className="card p-4 space-y-3" aria-labelledby="pa-prev-title" data-testid="pa-preview">
        <h3 id="pa-prev-title" className="font-semibold text-slate-900">What Will Be Removed in the Next 30 Days</h3>
        {p.isLoading ? <LoadingSpinner /> : p.isError ? <LoadError error={p.error} onRetry={p.refetch} compact fallback="Could not load the preview" /> : (
          <>
            <ul className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-sm" data-testid="pa-preview-counts">
              {[['Rejected candidates', p.data.counts.candidates], ['Unmatched face pictures', p.data.counts.unmatched_faces], ['Punch photos', p.data.counts.punch_photos],
                ['People anonymised', p.data.counts.anonymise], ['People: pay records', p.data.counts.pay_records_people], ['Old payslips', p.data.counts.old_payslips],
                ['Audit log rows', p.data.counts.audit_logs], ['Skipped (on hold)', p.data.counts.on_hold]].map(([k, v]) => (
                <li key={k} className="rounded-lg bg-slate-50 p-2 min-w-0"><span className="block text-xs text-slate-500">{k}</span><span className="font-semibold">{v}</span></li>
              ))}
            </ul>
            <PersonList title="Personal data anonymised" people={p.data.anonymise} canEdit={canEdit} testid="pa-preview-anon" />
            <PersonList title="Pay, PF / ESI and tax records deleted" people={p.data.pay_records} canEdit={canEdit} testid="pa-preview-pay" />
          </>
        )}
      </section>
    </div>
  )
}

function Holds({ canEdit }) {
  const refresh = useRefresh()
  const q = useQuery({ queryKey: ['privacy-holds'], queryFn: () => api.get('/api/privacy/holds').then((r) => r.data) })
  const [who, setWho] = useState('')
  const [person, setPerson] = useState(null)
  const release = useMutation({
    mutationFn: (id) => api.post(`/api/privacy/holds/${id}/release`).then((r) => r.data),
    onSuccess: () => { toast.success('Hold released'); refresh('privacy-holds', 'privacy-preview') },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not release the hold').toast),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the holds" />
  return (
    <div className="space-y-3" data-testid="pa-holds">
      <p className="text-sm text-slate-600">A person on legal hold is skipped by every retention rule until the hold is released.</p>
      {canEdit && (
        <div className="card p-4">
          <label className="label" htmlFor="pa-hold-who">Person</label>
          <EmployeePick id="pa-hold-who" value={who} onChange={(e, p) => { setWho(e.target.value); setPerson(p) }} includeInactive
            placeholder="Choose…" optionLabel={(e) => `${e.name}${e.is_active === false ? ' (left)' : ''}`} />
          {person && <HoldForm key={person.id} person={{ employee_id: person.id, name: person.name }} onDone={() => { setWho(''); setPerson(null) }} />}
        </div>
      )}
      <ul className="card divide-y divide-slate-100">
        {q.data.length === 0 && <li><EmptyState compact icon={Lock} title="No Legal Holds" text={canEdit ? 'Choose a person above to keep their data past the retention rules.' : 'People on legal hold show here.'} /></li>}
        {q.data.map((h) => (
          <li key={h.id} className="p-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium flex-1 min-w-0 break-words">{h.name || `#${h.employee_id}`}: <span className="font-normal">{h.reason}</span></span>
            <span className="text-xs text-slate-500">{fmtDay(h.placed_at)}{h.released_at ? ` → released ${fmtDay(h.released_at)}` : ''}</span>
            {h.active && canEdit && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={release.isPending} onClick={() => release.mutate(h.id)}><Unlock size={14} aria-hidden="true" /> Release</button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── breaches */

const localInput = (iso) => (iso ? String(iso).replace('Z', '').slice(0, 16) : '')
// The day before a YYYY-MM-DD(Thh:mm) value, as YYYY-MM-DD (the server allows a day of slack)
const isoDayBefore = (v) => { const d = new Date(`${v.slice(0, 10)}T00:00:00`); d.setDate(d.getDate() - 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
const BREACH_KEYS = ['found_at', 'title', 'description', 'data_affected', 'people_count', 'severity', 'kind', 'reported_to_board_at', 'people_told_at', 'actions', 'status']
const toRegulator = (b) => (b?.regulator ? `the ${b.regulator.replace(/^the\s+/i, '')}` : 'the Regulator')
const utc = (iso) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(String(iso)) ? iso : `${iso}Z`)

/* §79: the report to the regulator (Jamaica: the Information Commissioner, 72 hours): amber in its last 24 hours, red once late */
function ReportDue({ b }) {
  if (!b.report_due_at || b.reported_to_board_at || b.status === 'closed') return null
  const left = (utc(b.report_due_at).getTime() - Date.now()) / 3_600_000
  const late = b.report_overdue || left <= 0
  const soon = !late && left <= 24
  const tone = late ? 'border-red-200 bg-red-50 text-red-800' : soon ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-slate-200 bg-slate-50 text-slate-700'
  const Icon = late || soon ? AlertTriangle : Timer
  const text = late ? `Report to ${toRegulator(b)} is overdue: it was due by ${fmtWhen(b.report_due_at)}.`
    : soon ? `Report to ${toRegulator(b)} due in ${plural(Math.max(1, Math.round(left)), 'hour')}, by ${fmtWhen(b.report_due_at)}.`
      : `Report to ${toRegulator(b)} due by ${fmtWhen(b.report_due_at)}.`
  return (
    <p className={`flex items-start gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${tone}`} data-testid={`pa-breach-due-${b.id}`}
      data-state={late ? 'overdue' : soon ? 'soon' : 'open'}>
      <Icon size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{text}</span>
    </p>
  )
}

function BreachForm({ breach, onClose }) {
  const refresh = useRefresh()
  const [form, setForm] = useState(() => ({
    found_at: localInput(breach?.found_at), title: breach?.title || '', description: breach?.description || '',
    data_affected: breach?.data_affected || [], people_count: breach?.people_count ?? '', severity: breach?.severity || 'medium', kind: breach?.kind || 'privacy',
    reported_to_board_at: localInput(breach?.reported_to_board_at), people_told_at: localInput(breach?.people_told_at),
    actions: breach?.actions || '', status: breach?.status || 'open',
  }))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [first] = useState(form)
  const dirty = JSON.stringify(form) !== JSON.stringify(first)
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((x) => ({ ...x, [k]: '' })) }
  // The server's checks (services/privacy.py save_breach)
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const tomorrow = isoDaysFromToday(1)
    const errs = {}
    const rules = {
      found_at: { required: true, requiredText: 'When it was found', maxDate: tomorrow, maxDateText: 'Not in the future' },
      title: { required: true, requiredText: 'A short title, e.g. Laptop with payslips lost', min: 3, max: 200 },
      description: { required: true, requiredText: 'What happened (at least a sentence)', min: 10, max: 5000 },
      people_count: { number: true, integer: true, minNum: 0, maxNum: 100_000_000 },
      actions: { max: 5000 },
    }
    for (const [k, r] of Object.entries(rules)) {
      let m = checkField(form[k], r)
      if (m && m.startsWith('At least')) m = r.requiredText
      if (m === '0 or more') m = 'Not negative'
      if (m) errs[k] = m
    }
    for (const k of ['reported_to_board_at', 'people_told_at']) {
      if (form[k] && form.found_at && form[k].slice(0, 10) < isoDayBefore(form.found_at)) errs[k] = 'Not before it was found'
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const save = useMutation({
    mutationFn: () => {
      const body = { ...form, people_count: form.people_count === '' ? null : Number(form.people_count),
        reported_to_board_at: form.reported_to_board_at || null, people_told_at: form.people_told_at || null, actions: form.actions || null }
      return breach ? api.put(`/api/privacy/breaches/${breach.id}`, body).then((r) => r.data) : api.post('/api/privacy/breaches', body).then((r) => r.data)
    },
    onSuccess: () => { toast.success(breach ? 'Saved' : 'Breach recorded'); refresh('privacy-breaches'); onClose() },
    onError: (e) => { const r = splitErrors(e, BREACH_KEYS, 'Could not save the breach'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const field = (k, label, input, req = false) => (
    <div>
      <label className={`label ${req ? 'label-req' : ''}`} htmlFor={`pa-b-${k}`}>{label}</label>
      {input}
      <FieldError id={`pa-b-${k}-error`} text={errors[k]} />
    </div>
  )
  return (
    <form className="card p-4 space-y-3" data-testid="pa-breach-form" noValidate onSubmit={submit}>
      <h3 className="font-semibold text-slate-900">{breach ? 'Update the Breach' : 'Record a Breach'}</h3>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {field('found_at', 'Found at', <input id="pa-b-found_at" type="datetime-local" className="input" max={`${isoDaysFromToday(1)}T23:59`} value={form.found_at} onChange={set('found_at')} {...errProps('pa-b-found_at', errors.found_at)} />, true)}
        {field('severity', 'Severity', (
          <select id="pa-b-severity" className="input" value={form.severity} onChange={set('severity')}>
            <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </select>
        ))}
        {field('kind', 'Kind', (
          <select id="pa-b-kind" className="input" value={form.kind} onChange={set('kind')}>
            <option value="privacy">Personal data breach</option><option value="security">Security incident (no personal data)</option><option value="both">Both</option>
          </select>
        ))}
      </div>
      {field('title', 'Title', <input id="pa-b-title" className="input" value={form.title} onChange={set('title')} maxLength={200} {...errProps('pa-b-title', errors.title)} />, true)}
      {field('description', 'What happened', <textarea id="pa-b-description" rows={3} className="input" maxLength={5000} value={form.description} onChange={set('description')} {...errProps('pa-b-description', errors.description)} />, true)}
      <fieldset>
        <legend className="label">Data affected</legend>
        <div className="flex flex-wrap gap-2">
          {SENSITIVE.map((k) => (
            <label key={k} className="inline-flex items-center gap-1 text-sm rounded-md border border-slate-200 px-2 py-1 min-h-11 sm:min-h-0">
              <input type="checkbox" checked={form.data_affected.includes(k)}
                onChange={(e) => setForm({ ...form, data_affected: e.target.checked ? [...form.data_affected, k] : form.data_affected.filter((x) => x !== k) })} />
              {k.replace(/_/g, ' ')}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {field('people_count', 'People affected', <input id="pa-b-people_count" type="number" min="0" step="1" inputMode="numeric" className="input" value={form.people_count} onChange={set('people_count')} {...errProps('pa-b-people_count', errors.people_count)} />)}
        {field('reported_to_board_at', `Reported to ${toRegulator(breach)}`, <input id="pa-b-reported_to_board_at" type="datetime-local" className="input" value={form.reported_to_board_at} onChange={set('reported_to_board_at')} {...errProps('pa-b-reported_to_board_at', errors.reported_to_board_at)} />)}
        {field('people_told_at', 'People told', <input id="pa-b-people_told_at" type="datetime-local" className="input" value={form.people_told_at} onChange={set('people_told_at')} {...errProps('pa-b-people_told_at', errors.people_told_at)} />)}
      </div>
      {field('actions', 'What was done', <textarea id="pa-b-actions" rows={2} className="input" maxLength={5000} value={form.actions} onChange={set('actions')} {...errProps('pa-b-actions', errors.actions)} />)}
      {breach && field('status', 'Status', (
        <select id="pa-b-status" className="input" value={form.status} onChange={set('status')}><option value="open">Open</option><option value="closed">Closed</option></select>
      ))}
      <FormError text={error} />
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="pa-breach-save">
          {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close}><X size={14} aria-hidden="true" /> Cancel</button>
      </div>
    </form>
  )
}

function Breaches({ canEdit }) {
  const [editing, setEditing] = useState(null)
  const q = useQuery({ queryKey: ['privacy-breaches'], queryFn: () => api.get('/api/privacy/breaches').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the breach log" />
  return (
    <div className="space-y-3" data-testid="pa-breaches">
      <p className="text-sm text-slate-600">Report every personal-data breach to the regulator and to the people affected: in India the Data Protection Board (DPDP Act), in Jamaica the Information Commissioner within 72 hours (Data Protection Act 2020).</p>
      {canEdit && !editing && (
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing('new')} data-testid="pa-breach-new">
          <Plus size={14} aria-hidden="true" /> Record a Breach
        </button>
      )}
      {editing && <BreachForm key={editing === 'new' ? 'new' : editing.id} breach={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
      <ul className="card divide-y divide-slate-100">
        {q.data.length === 0 && <li><EmptyState compact icon={AlertTriangle} title="No Breaches Recorded" text={canEdit ? 'If one happens, record it with Record a Breach.' : 'Recorded breaches show here.'} /></li>}
        {q.data.map((b) => (
          <li key={b.id} className="p-4 space-y-1" data-testid={`pa-breach-${b.id}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-slate-900 flex-1 min-w-0 break-words">{b.title}</span>
              <span className={`${pill} ${STATUS_TONE[b.status]}`}>{b.status}</span>
              <span className={`${pill} bg-slate-100 text-slate-700`}>{b.severity}</span>
              {b.kind !== 'privacy' && <span className={`${pill} bg-red-50 text-red-700`}>{b.kind === 'both' ? 'Breach + security' : 'Security incident'}</span>}
            </div>
            <p className="text-xs text-slate-500">
              Found {fmtWhen(b.found_at)} · {b.people_count} people · {b.regulator ? <bdi>{b.regulator}</bdi> : 'Board'}: {b.reported_to_board_at ? fmtWhen(b.reported_to_board_at) : 'not yet'} · People told: {b.people_told_at ? fmtWhen(b.people_told_at) : 'not yet'}
            </p>
            <ReportDue b={b} />
            <p className="text-sm text-slate-700 break-words">{b.description}</p>
            {canEdit && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(b)}><Pencil size={14} aria-hidden="true" /> Update</button>}
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── §77: data requests */

// [kind, label, what it asks]: the server's REQUEST_KINDS (models/privacy.py)
const REQ_KINDS = [['access', 'Access', 'a copy of their data'], ['correction', 'Correction', 'fix data that is wrong'],
  ['deletion', 'Deletion', 'remove their data'], ['objection', 'Objection', 'stop a use of their data'], ['other', 'Other', 'anything else about their data']]
const REQ_KIND = Object.fromEntries(REQ_KINDS.map(([k, label]) => [k, label]))
const REQ_STATUS = { open: ['New', 'bg-amber-50 text-amber-800'], in_progress: ['In Progress', 'bg-brand-50 text-brand-700'],
  done: ['Done', 'bg-emerald-50 text-emerald-700'], refused: ['Refused', 'bg-slate-100 text-slate-700'] }
const REQ_FILTERS = [['open', 'Open (New and In Progress)'], ['in_progress', 'In Progress'], ['done', 'Done'], ['refused', 'Refused'], ['', 'All']]
const REQ_CHANNEL = { app: 'In the App', email: 'E-mail', letter: 'Letter', in_person: 'In Person' }
const REQ_STEP = { received: 'Received', start: 'Started', note: 'Note', extend: 'Due Day Moved', done: 'Done', refuse: 'Refused',
  anonymised: 'Personal Data Removed', exported: 'Data Exported' }
const isOpenReq = (r) => r.status === 'open' || r.status === 'in_progress'
const fetchRequests = (status) => api.get('/api/privacy/requests', { params: status ? { status } : {} }).then((r) => r.data)
const isoDayAfter = (v) => {
  const d = new Date(`${String(v).slice(0, 10)}T00:00:00`)
  d.setDate(d.getDate() + 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function dueText(r) {
  if (!isOpenReq(r)) return r.closed_at ? `Closed ${fmtDay(r.closed_at)}` : 'Closed'
  if (r.overdue) return `Due ${fmtDay(r.due_on)}, ${plural(-r.days_left, 'day')} late`
  return `Due ${fmtDay(r.due_on)} (${r.days_left === 0 ? 'today' : `${plural(r.days_left, 'day')} left`})`
}

function ReqChips({ r, testid }) {
  const [label, tone] = REQ_STATUS[r.status] || [r.status, 'bg-slate-100 text-slate-700']
  return (
    <>
      <span className={`chip ${tone}`} data-testid={`${testid}-status`}>{label}</span>
      {r.overdue && <span className="chip bg-red-50 text-red-700" data-testid={`${testid}-overdue`}>Overdue</span>}
    </>
  )
}

// Each action's note (the server's checks in privacy_requests.act), button and toast
const ACT = {
  start: { button: 'Start Work', toast: 'Started' },
  note: { label: 'Note', min: 2, max: 500, short: 'Write the note', button: 'Add Note', toast: 'Note added' },
  extend: { label: 'Why It Needs Longer', min: 5, max: 300, short: 'Say why it needs longer', button: 'Move the Due Day', toast: 'Due day moved' },
  done: { label: 'What Was Done', min: 5, max: 4000, short: 'Write the outcome: what was done', button: 'Mark Done', toast: 'Marked done' },
  refuse: { label: 'Why It Is Refused', min: 5, max: 4000, short: 'Write why it is refused', button: 'Refuse', toast: 'Refused' },
}

function ActForm({ r, mode, onCancel, onDone }) {
  const cfg = ACT[mode]
  const [note, setNote] = useState('')
  const [extendTo, setExtendTo] = useState('')
  const [owner, setOwner] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const minDay = isoDayAfter(r.due_on)
  const reassign = mode === 'start' && r.status !== 'open'          // in progress: only who handles it changes
  const act = useMutation({
    mutationFn: () => api.post(`/api/privacy/requests/${r.id}/act`, {
      action: mode, note: mode === 'start' ? null : note.trim(),
      ...(mode === 'extend' ? { extend_to: extendTo } : {}),
      ...(mode === 'start' && owner ? { owner_id: Number(owner) } : {}),
    }).then((x) => x.data),
    onSuccess: (d) => { toast.success(reassign ? 'Saved' : cfg.toast); onDone(d) },
    onError: (e) => {
      const x = splitErrors(e, ['note', 'extend_to', 'owner_id'], 'Could not save it')
      setErrors(x.fields)
      setError(x.text)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = {}
    if (mode === 'extend') {
      const m = checkField(extendTo, { required: true, requiredText: 'Choose the new due day', minDate: minDay, minDateText: 'A day after the current due day' })
      if (m) errs.extend_to = m
    }
    if (mode !== 'start') {
      const m = checkField(note, { required: true, requiredText: cfg.short, min: cfg.min, max: cfg.max })
      if (m) errs.note = m.startsWith('At least') ? cfg.short : m
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    act.mutate()
  }
  const told = (mode === 'done' || mode === 'refuse') && r.employee_id
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" noValidate onSubmit={submit} data-testid={`p11-pa-act-${mode}`}>
      {mode === 'start' && (
        <Field id="pa-act-owner" label="Who Handles It" hint="empty: you" error={errors.owner_id}>
          <EmployeePick id="pa-act-owner" value={owner} onChange={(e) => { setOwner(e.target.value); setErrors({}) }} roles="admin" placeholder="Me"
            autoFocus testid="p11-pa-act-owner" {...errProps('pa-act-owner', errors.owner_id)} />
        </Field>
      )}
      {mode === 'extend' && (
        <Field id="pa-act-extend" label="New Due Day" required error={errors.extend_to}>
          <input id="pa-act-extend" type="date" className="input sm:w-48" min={minDay} value={extendTo} autoFocus
            onChange={(e) => { setExtendTo(e.target.value); setErrors((x) => ({ ...x, extend_to: '' })) }}
            data-testid="p11-pa-act-extend-to" {...errProps('pa-act-extend', errors.extend_to)} />
        </Field>
      )}
      {mode !== 'start' && (
        <Field id="pa-act-note" label={cfg.label} required error={errors.note}>
          <textarea id="pa-act-note" rows={3} className="input" maxLength={cfg.max} value={note} dir="auto" autoFocus={mode !== 'extend'}
            onChange={(e) => { setNote(e.target.value); setErrors((x) => ({ ...x, note: '' })) }}
            data-testid="p11-pa-act-note" {...errProps('pa-act-note', errors.note)} />
        </Field>
      )}
      {told && <p className="text-xs text-slate-600">{r.requester_name} is told in the app, with the first 200 characters of this.</p>}
      <FormError text={error} testid="p11-pa-act-error" />
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={act.isPending} data-testid={`p11-pa-act-${mode}-save`}
          className={`min-h-11 sm:min-h-0 ${mode === 'refuse' ? 'btn bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-500/30' : 'btn-primary'}`}>
          {act.isPending && <Loader2 size={14} className="animate-spin" aria-hidden="true" />} {act.isPending ? 'Saving…' : reassign ? 'Save' : cfg.button}
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onCancel}><X size={14} aria-hidden="true" /> Cancel</button>
      </div>
    </form>
  )
}

const saveBlob = (res, fallback) => {
  const name = String(res.headers?.['content-disposition'] || '').match(/filename="?([^";]+)"?/)?.[1] || fallback
  const url = URL.createObjectURL(res.data)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

function Fact({ label, children }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="text-slate-900 [overflow-wrap:anywhere]">{children}</dd>
    </div>
  )
}

function RequestDialog({ id, canEdit, list, listReady, onClose }) {
  const qc = useQueryClient()
  const refresh = useRefresh()
  const rid = Number(id)
  const inList = (list || []).find((x) => x.id === rid)
  const [fresh, setFresh] = useState(null)
  // not in the list shown (another status): that one request (404: deleted or a wrong link)
  const lookup = useQuery({ queryKey: ['privacy-requests', 'one', rid], enabled: listReady && !inList && !fresh, retry: false,
    queryFn: () => api.get(`/api/privacy/requests/${rid}`, { __noRetry: true }).then((x) => x.data) })
  const r = inList || fresh || lookup.data
  const [mode, setMode] = useState(null)
  const [error, setError] = useState('')
  const [ask, dialog] = useConfirm()
  const changed = (d) => {
    qc.setQueriesData({ queryKey: ['privacy-requests'] }, (old) => (Array.isArray(old) ? old.map((x) => (x.id === d.id ? d : x)) : old))
    setFresh(d)
    setMode(null)
    setError('')
    refresh('privacy-requests', 'inbox', 'inbox-count')
  }
  const anonymise = useMutation({
    mutationFn: () => api.post(`/api/privacy/requests/${rid}/anonymise`).then((x) => x.data),
    onSuccess: (d) => { toast.success('Personal data removed; the request is done'); changed(d) },
    onError: (e) => { const t = errorText(e, 'Could not remove the data'); setError(t); toast.error(t) },
  })
  const exportZip = useMutation({
    // no automatic retry: each try builds the whole ZIP
    mutationFn: () => api.get(`/api/privacy/requests/${rid}/export`, { responseType: 'blob', __noRetry: true }),
    onSuccess: (res) => { saveBlob(res, `data-request-${rid}.zip`); toast.success('Their data is downloading'); setError(''); refresh('privacy-requests') },
    onError: async (e) => { const t = await blobError(e, 'Could not prepare their data'); setError(t); toast.error(t) },
  })
  const open = r && isOpenReq(r)
  const pick = (m) => { setMode(mode === m ? null : m); setError('') }
  const btn = (m) => `btn-secondary min-h-11 sm:min-h-0 ${mode === m ? 'border-brand-400 bg-brand-50' : ''}`
  return (
    <>
      <Modal title={r ? `${REQ_KIND[r.kind] || r.kind} Request #${r.id}` : 'Privacy Request'} size="2xl" onClose={onClose} testid="p11-pa-request-dialog"
        subtitle={r ? `${r.requester_name} · received ${fmtDay(r.received_at)}` : undefined}>
        {!r ? (
          !listReady || lookup.isLoading ? <LoadingSpinner /> : lookup.isError && lookup.error?.response?.status !== 404
            ? <LoadError error={lookup.error} onRetry={lookup.refetch} retrying={lookup.isFetching} compact fallback="Could not load the request" />
            : <EmptyState compact icon={ClipboardList} title="Request Not Found" testid="p11-pa-request-missing"
              text="The link may be wrong, or the request was deleted when its 7 years were up." />
        ) : (
          <div className="space-y-4" data-testid="p11-pa-request-detail">
            <div className="flex flex-wrap items-center gap-2">
              <ReqChips r={r} testid="p11-pa-detail" />
              <span className="text-sm text-slate-700">{dueText(r)}</span>
            </div>
            <dl className="grid grid-cols-1 gap-x-4 gap-y-3 text-sm sm:grid-cols-2">
              <Fact label="Asked By">
                <bdi>{r.requester_name}</bdi>
                {r.requester_contact && <span className="block text-slate-600">{r.requester_contact}</span>}
                {r.employee_id && <Link to={`/employees/${r.employee_id}`} className="block text-xs font-medium text-brand-700 hover:underline">Open Their Record</Link>}
              </Fact>
              <Fact label="Came By">{REQ_CHANNEL[r.channel] || r.channel}</Fact>
              <Fact label="Due">
                {fmtDay(r.due_on)}
                {r.extended_to && r.extension_reason && <span className="block text-xs text-slate-600">Moved later: {r.extension_reason}</span>}
              </Fact>
              <Fact label="Handled By">{r.owner || 'Nobody yet'}</Fact>
              {!open && <Fact label="Closed">{fmtDay(r.closed_at)}{r.closed_by ? ` by ${r.closed_by}` : ''}</Fact>}
            </dl>
            <div>
              <h3 className="text-xs font-medium text-slate-500">What Is Asked</h3>
              <p className="mt-1 text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">{r.details}</p>
            </div>
            {r.outcome && (
              <div className="rounded-lg bg-slate-50 p-3" data-testid="p11-pa-request-outcome">
                <h3 className="text-xs font-medium text-slate-500">Outcome</h3>
                <p className="mt-1 text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">{r.outcome}</p>
              </div>
            )}
            {canEdit ? (
              <div className="space-y-2" data-testid="p11-pa-request-actions">
                <div className="flex flex-wrap gap-2">
                  {open && (
                    <button type="button" className={btn('start')} aria-pressed={mode === 'start'} onClick={() => pick('start')} data-testid="p11-pa-request-start">
                      <Play size={14} aria-hidden="true" /> {r.status === 'open' ? 'Start Work' : 'Change Who Handles It'}
                    </button>
                  )}
                  <button type="button" className={btn('note')} aria-pressed={mode === 'note'} onClick={() => pick('note')} data-testid="p11-pa-request-note">
                    <StickyNote size={14} aria-hidden="true" /> Add a Note
                  </button>
                  {open && (
                    <>
                      <button type="button" className={btn('extend')} aria-pressed={mode === 'extend'} onClick={() => pick('extend')} data-testid="p11-pa-request-extend">
                        <CalendarClock size={14} aria-hidden="true" /> Move the Due Day
                      </button>
                      <button type="button" className={btn('done')} aria-pressed={mode === 'done'} onClick={() => pick('done')} data-testid="p11-pa-request-done">
                        <CircleCheck size={14} aria-hidden="true" /> Mark Done
                      </button>
                      <button type="button" className={`${btn('refuse')} text-red-700`} aria-pressed={mode === 'refuse'} onClick={() => pick('refuse')} data-testid="p11-pa-request-refuse">
                        <Ban size={14} aria-hidden="true" /> Refuse
                      </button>
                    </>
                  )}
                  {r.kind === 'access' && r.employee_id && (
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => exportZip.mutate()} disabled={exportZip.isPending}
                      data-testid="p11-pa-request-export">
                      {exportZip.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />}
                      {exportZip.isPending ? 'Preparing…' : 'Download Their Data (ZIP)'}
                    </button>
                  )}
                  {r.kind === 'deletion' && open && r.employee_id && (
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" disabled={anonymise.isPending} data-testid="p11-pa-request-anonymise"
                      onClick={async () => {
                        if (await ask({ title: 'Remove Their Personal Data?', confirmLabel: 'Remove', danger: true, testid: 'p11-pa-anonymise-confirm',
                          text: `Remove ${r.requester_name}'s personal data? Pay and statutory records stay, as the law asks. This can't be undone, and the request is closed as done.` })) anonymise.mutate()
                      }}>
                      {anonymise.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Eraser size={14} aria-hidden="true" />} Remove Their Personal Data
                    </button>
                  )}
                </div>
                {r.kind === 'deletion' && open && !r.employee_id && (
                  <p className="text-xs text-slate-600">Not about a person in the HRMS: remove their data where it is kept, then mark it done.</p>
                )}
                {mode && <ActForm key={mode} r={r} mode={mode} onCancel={() => setMode(null)} onDone={changed} />}
              </div>
            ) : <p className="text-sm text-slate-600">Full HR acts on requests; you can look.</p>}
            <FormError text={error} testid="p11-pa-request-error" />
            {r.history?.length > 0 && (
              <section aria-labelledby="pa-rq-history">
                <h3 id="pa-rq-history" className="text-xs font-medium text-slate-500">History</h3>
                <ol className="mt-2 space-y-2 border-s border-slate-200 ps-3" data-testid="p11-pa-request-history">
                  {r.history.map((h, i) => (
                    <li key={`${h.at}-${i}`} className="text-sm">
                      <p className="text-slate-900">
                        <span className="font-medium">{REQ_STEP[h.action] || h.action}</span>
                        <span className="text-xs text-slate-500"> · {fmtWhen(h.at)}{h.by ? ` · ${h.by}` : ''}</span>
                      </p>
                      {h.note && <p className="text-slate-700 whitespace-pre-line break-words" dir="auto">{h.note}</p>}
                    </li>
                  ))}
                </ol>
              </section>
            )}
          </div>
        )}
      </Modal>
      {dialog}
    </>
  )
}

function RecordRequest({ onClose, onDone }) {
  const refresh = useRefresh()
  const [form, setForm] = useState(() => ({ kind: '', who: 'employee', employee_id: '', requester_name: '', requester_contact: '',
    channel: 'email', received_on: todayISO(), details: '' }))
  const [first] = useState(form)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(first)
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: () => {
      const body = { kind: form.kind, details: form.details.trim(), channel: form.channel, requester_contact: form.requester_contact.trim() || null }
      if (form.who === 'employee') body.employee_id = Number(form.employee_id)
      else body.requester_name = form.requester_name.trim()
      if (form.received_on !== todayISO()) body.received_at = `${form.received_on}T00:00:00`     // today: the server's clock
      return api.post('/api/privacy/requests', body).then((r) => r.data)
    },
    onSuccess: (r) => { toast.success(`Request recorded: due ${fmtDay(r.due_on)}`); refresh('privacy-requests', 'inbox', 'inbox-count'); onDone(r) },
    onError: (e) => {
      const r = splitErrors(e, ['kind', 'details', 'employee_id', 'requester_name', 'requester_contact', 'channel', 'received_at'], 'Could not record the request')
      setErrors({ ...r.fields, received_on: r.fields.received_at })
      setError(r.text)
      focusFirstError()
    },
  })
  // the server's checks (RequestIn, privacy_requests.record)
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = {}
    if (!form.kind) errs.kind = 'Choose what is asked'
    if (form.who === 'employee' && !form.employee_id) errs.employee_id = 'Choose the person'
    const rules = {
      requester_name: form.who === 'outside' ? { required: true, requiredText: 'Their name', max: 120 } : null,
      requester_contact: { max: 150 },
      received_on: { required: true, requiredText: 'The day it arrived', maxDate: todayISO(), maxDateText: 'Not a day in the future' },
      details: { required: true, requiredText: 'What they ask for', min: 5, max: 4000 },
    }
    for (const [k, rule] of Object.entries(rules)) {
      const m = rule && checkField(form[k], rule)
      if (m) errs[k] = k === 'details' && m.startsWith('At least') ? 'Say what is asked (5 characters or more)' : m
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <Modal title="Record a Request" size="xl" onClose={close} testid="p11-pa-record"
      subtitle="One that came by e-mail, letter or in person. Its due day counts from the day it arrived.">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <Field id="pa-rq-kind" label="What Is Asked" required error={errors.kind}>
          <select id="pa-rq-kind" className="input" value={form.kind} onChange={(e) => set('kind', e.target.value)}
            data-testid="p11-pa-record-kind" {...errProps('pa-rq-kind', errors.kind)}>
            <option value="">Choose…</option>
            {REQ_KINDS.map(([k, label, what]) => <option key={k} value={k}>{label}: {what}</option>)}
          </select>
        </Field>
        <fieldset>
          <legend className="label">Who Asks</legend>
          <div className="flex flex-wrap gap-x-4">
            {[['employee', 'An employee or former employee'], ['outside', 'Someone else, e.g. a former candidate']].map(([k, label]) => (
              <label key={k} className="flex min-h-11 items-center gap-2 text-sm text-slate-700">
                <input type="radio" name="pa-rq-who" checked={form.who === k} onChange={() => set('who', k)} className="h-4 w-4"
                  data-testid={`p11-pa-record-who-${k}`} /> {label}
              </label>
            ))}
          </div>
        </fieldset>
        {form.who === 'employee' ? (
          <Field id="pa-rq-person" label="Person" required error={errors.employee_id}>
            <EmployeePick id="pa-rq-person" value={form.employee_id} onChange={(e) => set('employee_id', e.target.value)} includeInactive placeholder="Choose…"
              optionLabel={(p) => `${p.name}${p.employee_code ? ` (${p.employee_code})` : ''}${p.is_active === false ? ' (left)' : ''}`}
              testid="p11-pa-record-person" {...errProps('pa-rq-person', errors.employee_id)} />
          </Field>
        ) : (
          <Field id="pa-rq-name" label="Their Name" required error={errors.requester_name}>
            <input id="pa-rq-name" className="input" maxLength={120} value={form.requester_name} onChange={(e) => set('requester_name', e.target.value)}
              data-testid="p11-pa-record-name" {...errProps('pa-rq-name', errors.requester_name)} />
          </Field>
        )}
        <Field id="pa-rq-contact" label="Where to Answer" hint="optional: e-mail, phone or address" error={errors.requester_contact}>
          <input id="pa-rq-contact" className="input" maxLength={150} value={form.requester_contact} onChange={(e) => set('requester_contact', e.target.value)}
            data-testid="p11-pa-record-contact" {...errProps('pa-rq-contact', errors.requester_contact)} />
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field id="pa-rq-channel" label="Came By" error={errors.channel}>
            <select id="pa-rq-channel" className="input" value={form.channel} onChange={(e) => set('channel', e.target.value)} data-testid="p11-pa-record-channel">
              {['email', 'letter', 'in_person'].map((k) => <option key={k} value={k}>{REQ_CHANNEL[k]}</option>)}
            </select>
          </Field>
          <Field id="pa-rq-received" label="Arrived On" required error={errors.received_on}>
            <input id="pa-rq-received" type="date" className="input" max={todayISO()} value={form.received_on} onChange={(e) => set('received_on', e.target.value)}
              data-testid="p11-pa-record-received" {...errProps('pa-rq-received', errors.received_on)} />
          </Field>
        </div>
        <Field id="pa-rq-details" label="What They Ask For" required error={errors.details}>
          <textarea id="pa-rq-details" rows={4} className="input" maxLength={4000} value={form.details} dir="auto" onChange={(e) => set('details', e.target.value)}
            data-testid="p11-pa-record-details" {...errProps('pa-rq-details', errors.details)} />
        </Field>
        <FormError text={error} testid="p11-pa-record-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="p11-pa-record-save">
            {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Record Request'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function RequestSettings({ canEdit }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['privacy-request-settings'], queryFn: () => api.get('/api/privacy/requests/settings').then((r) => r.data) })
  const [days, setDays] = useState(null)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put('/api/privacy/requests/settings', { days: Number(days) }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['privacy-request-settings'], d); setDays(null); setErr(''); toast.success(`New requests are due in ${plural(d.days, 'day')}`) },
    onError: (e) => { const r = splitErrors(e, ['days'], 'Could not save the days'); setErr(r.fields.days || r.text); toast.error(r.toast); focusFirstError() },
  })
  if (q.isLoading) return null
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load the days to answer" />
  // the server's limit (RequestSettingsIn): 1 to 90 days
  const submit = (e) => {
    e.preventDefault()
    const m = checkField(days, { required: true, requiredText: 'Give a whole number', number: true, integer: true, minNum: 1, maxNum: 90 })
    const msg = m && (m.endsWith('or more') || m.endsWith('or less')) ? '1 to 90 days' : m
    setErr(msg)
    if (msg) { focusFirstError(); return }
    save.mutate()
  }
  return (
    <form className="card p-4 space-y-2" noValidate aria-labelledby="pa-rq-set-title" onSubmit={submit} data-testid="p11-pa-request-settings">
      <h3 id="pa-rq-set-title" className="flex items-center gap-1.5 font-semibold text-slate-900"><Settings2 size={16} aria-hidden="true" /> Days to Answer</h3>
      <p className="text-sm text-slate-600">Each new request is due this many days after it arrives (30 unless changed). Requests already received keep their due day.</p>
      <div className="flex flex-wrap items-start gap-2">
        <div>
          <label htmlFor="pa-rq-days" className="label">Days</label>
          <input id="pa-rq-days" type="number" inputMode="numeric" min="1" max="90" step="1" className="input w-28" value={days ?? q.data.days} disabled={!canEdit}
            onChange={(e) => { setDays(e.target.value); setErr('') }} data-testid="p11-pa-request-days" {...errProps('pa-rq-days', err)} />
          <FieldError id="pa-rq-days-error" text={err} />
        </div>
        {canEdit && (
          <button type="submit" className="btn-secondary min-h-11 sm:mt-6 sm:min-h-0" disabled={save.isPending || days === null} data-testid="p11-pa-request-days-save">
            {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Days'}
          </button>
        )}
      </div>
    </form>
  )
}

function Requests({ canEdit, id, onOpen }) {
  const [status, setStatus] = useState('open')
  const [sort, setSort] = useState('overdue')
  const [recording, setRecording] = useState(false)
  const q = useQuery({ queryKey: ['privacy-requests', status], queryFn: () => fetchRequests(status) })
  const rows = [...(q.data || [])].sort((a, b) => (sort === 'overdue' ? Number(!!b.overdue) - Number(!!a.overdue) : 0)
    || String(a.due_on).localeCompare(String(b.due_on)) || a.id - b.id)
  return (
    <div className="space-y-3" data-testid="p11-pa-requests">
      <p className="text-sm text-slate-600">
        People's requests about their data: to see it, correct it, delete it, or stop a use of it. Each has a due day; HR is reminded 5 days before it and once it is overdue.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-full sm:w-60">
          <label htmlFor="pa-rq-status" className="label">Show</label>
          <select id="pa-rq-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="p11-pa-request-filter">
            {REQ_FILTERS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </div>
        <div className="w-full sm:w-44">
          <label htmlFor="pa-rq-sort" className="label">Order</label>
          <select id="pa-rq-sort" className="input min-h-11 sm:min-h-0" value={sort} onChange={(e) => setSort(e.target.value)} data-testid="p11-pa-request-sort">
            <option value="overdue">Overdue First</option>
            <option value="due">By Due Day</option>
          </select>
        </div>
        {canEdit && (
          <button type="button" className="btn-primary min-h-11 w-full sm:ms-auto sm:min-h-0 sm:w-auto" onClick={() => setRecording(true)} data-testid="p11-pa-request-new">
            <Plus size={14} aria-hidden="true" /> Record a Request
          </button>
        )}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the requests" />
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="p11-pa-request-list">
          {rows.length === 0 && (
            <li>
              <EmptyState compact icon={ClipboardList} testid="p11-pa-request-empty"
                title={status === 'open' ? 'No Open Requests' : 'Nothing Here'}
                text={status === 'open'
                  ? `Requests people send from their Privacy page show here with their due day.${canEdit ? ' One that came by e-mail or letter: Record a Request.' : ''}`
                  : 'No requests with this status.'} />
            </li>
          )}
          {rows.map((r) => (
            <li key={r.id}>
              <button type="button" onClick={() => onOpen(r.id)} data-testid={`p11-pa-request-${r.id}`}
                className="block min-h-11 w-full p-4 text-start hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-500/40">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-slate-900">{REQ_KIND[r.kind] || r.kind}</span>
                  <ReqChips r={r} testid={`p11-pa-request-${r.id}`} />
                  <span className="ms-auto text-xs text-slate-500" dir="ltr">#{r.id}</span>
                </span>
                <span className="mt-1 block text-sm text-slate-700 [overflow-wrap:anywhere]">
                  <bdi>{r.requester_name}</bdi>{r.owner && <span className="text-slate-500"> · handled by {r.owner}</span>}
                </span>
                <span className="mt-0.5 block text-xs text-slate-500">{dueText(r)} · received {fmtDay(r.received_at)} · {REQ_CHANNEL[r.channel] || r.channel}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <RequestSettings canEdit={canEdit} />
      {recording && <RecordRequest onClose={() => setRecording(false)} onDone={(r) => { setRecording(false); onOpen(r.id) }} />}
      {id && <RequestDialog key={id} id={id} canEdit={canEdit} list={q.data} listReady={q.isSuccess} onClose={() => onOpen(null)} />}
    </div>
  )
}

export default function PrivacyAdmin() {
  const { can } = useAuth()
  const canEdit = typeof can === 'function' && can('hr.full')
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'notices'
  const setTab = (k) => setParams({ tab: k })
  // §77: the Inbox and the reminders link to ?tab=requests&id=<request>
  const openRequest = (rid) => setParams((p) => {
    const n = new URLSearchParams(p)
    n.set('tab', 'requests')
    if (rid) n.set('id', String(rid)); else n.delete('id')
    return n
  })
  return (
    <div className="space-y-4 max-w-5xl" data-testid="privacy-admin-page">
      <h1 className="page-title flex items-center gap-2"><ShieldCheck size={22} className="text-brand-600" aria-hidden="true" /> Privacy (HR)</h1>
      {!canEdit && <p className="text-sm text-slate-600" data-testid="pa-readonly">You can look at these; full HR changes them.</p>}
      <Tabs label="Privacy" idBase="pa" value={tab} onChange={setTab}
        tabs={TABS.map(([k, label, Icon]) => ({ id: k, label, icon: Icon, testid: k === 'requests' ? 'p11-pa-tab-requests' : `pa-tab-${k}` }))} />
      <div role="tabpanel" id={`pa-panel-${tab}`} aria-labelledby={`pa-tab-${tab}`}>
        {tab === 'notices' && <Notices canEdit={canEdit} />}
        {tab === 'report' && <Report />}
        {tab === 'requests' && <Requests canEdit={canEdit} id={params.get('id')} onOpen={openRequest} />}
        {tab === 'retention' && <Retention canEdit={canEdit} />}
        {tab === 'holds' && <Holds canEdit={canEdit} />}
        {tab === 'breaches' && <Breaches canEdit={canEdit} />}
      </div>
    </div>
  )
}
