import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ShieldCheck, FileText, BarChart3, Timer, Lock, AlertTriangle, Plus, Loader2, Send, Archive, Trash2, Save, Pencil,
  X, Unlock, Check, Eye,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkField, focusFirstError, confirmDiscard, isoDaysFromToday } from '../services/validate'
import EmptyState from '../components/EmptyState'
import EmployeePick from '../components/EmployeePick'
import { dirOf } from '../i18n/langs'

/* Phase 17 C: privacy for HR. The consent notice (drafts, publish, archive), who agreed (%), the retention
 * rules with "what goes in the next 30 days" and legal holds, and the breach log (DPDP Act 2023).
 * Full HR changes them; other HR (and the auditor) can look. */

const TABS = [['notices', 'Notices', FileText], ['report', 'Consent Report', BarChart3], ['retention', 'Retention', Timer],
  ['holds', 'Legal Holds', Lock], ['breaches', 'Breach Log', AlertTriangle]]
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
        <div role="tablist" aria-label="Language" className="flex flex-wrap gap-1">
          {LANGS.map(([k, n]) => (
            <button key={k} type="button" role="tab" aria-selected={lang === k} onClick={() => setLang(k)}
              className={`px-3 py-1 rounded-md text-sm min-h-11 sm:min-h-0 ${lang === k ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-700'}`}>{n}</button>
          ))}
        </div>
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
                    onClick={() => window.confirm(`Publish version ${n.version}? Everyone is asked to agree at their next visit.`) && act.mutate({ id: n.id, what: 'publish' })}>
                    <Send size={14} aria-hidden="true" /> Publish
                  </button>
                  <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" disabled={act.isPending}
                    onClick={() => window.confirm(`Delete the draft of version ${n.version}?`) && act.mutate({ id: n.id, what: 'delete' })}>
                    <Trash2 size={14} aria-hidden="true" /> Delete
                  </button>
                </>
              )}
              {canEdit && n.status === 'published' && (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" data-testid={`pa-archive-${n.version}`} disabled={act.isPending}
                  onClick={() => window.confirm('Take this notice down? Nobody will be asked any more; the answers given are kept.') && act.mutate({ id: n.id, what: 'archive' })}>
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
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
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
        {field('reported_to_board_at', 'Reported to the Board', <input id="pa-b-reported_to_board_at" type="datetime-local" className="input" value={form.reported_to_board_at} onChange={set('reported_to_board_at')} {...errProps('pa-b-reported_to_board_at', errors.reported_to_board_at)} />)}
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
      <p className="text-sm text-slate-600">India's DPDP Act needs every personal-data breach reported to the Data Protection Board and to the people affected.</p>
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
              Found {fmtWhen(b.found_at)} · {b.people_count} people · Board: {b.reported_to_board_at ? fmtWhen(b.reported_to_board_at) : 'not yet'} · People told: {b.people_told_at ? fmtWhen(b.people_told_at) : 'not yet'}
            </p>
            <p className="text-sm text-slate-700 break-words">{b.description}</p>
            {canEdit && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(b)}><Pencil size={14} aria-hidden="true" /> Update</button>}
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function PrivacyAdmin() {
  const { can } = useAuth()
  const canEdit = typeof can === 'function' && can('hr.full')
  const [tab, setTab] = useState('notices')
  return (
    <div className="space-y-4 max-w-5xl" data-testid="privacy-admin-page">
      <h1 className="page-title flex items-center gap-2"><ShieldCheck size={22} className="text-brand-600" aria-hidden="true" /> Privacy (HR)</h1>
      {!canEdit && <p className="text-sm text-slate-600" data-testid="pa-readonly">You can look at these; full HR changes them.</p>}
      <div role="tablist" aria-label="Privacy" className="flex gap-1 overflow-x-auto pb-1">
        {TABS.map(([k, label, Icon]) => (
          <button key={k} type="button" role="tab" id={`pa-tab-${k}`} aria-selected={tab === k} aria-controls={`pa-panel-${k}`}
            onClick={() => setTab(k)} data-testid={`pa-tab-${k}`}
            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-2 text-sm min-h-11 sm:min-h-0 ${tab === k ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-700'}`}>
            <Icon size={15} aria-hidden="true" /> {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`pa-panel-${tab}`} aria-labelledby={`pa-tab-${tab}`}>
        {tab === 'notices' && <Notices canEdit={canEdit} />}
        {tab === 'report' && <Report />}
        {tab === 'retention' && <Retention canEdit={canEdit} />}
        {tab === 'holds' && <Holds canEdit={canEdit} />}
        {tab === 'breaches' && <Breaches canEdit={canEdit} />}
      </div>
    </div>
  )
}
