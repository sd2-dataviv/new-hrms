import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  BookOpen, Plus, Pencil, Trash2, X, Loader2, Search, Send, Upload, Users2, BellRing, AlertTriangle, CheckCircle2, Clock, FileText,
  ScrollText, ChevronDown,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { fmtDay, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { useVaultRefresh, FileButton, PolicyVersion, isPdf } from '../components/vaultCommon'
import EmptyState from '../components/EmptyState'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'

const CATEGORIES = ['all', 'leave', 'salary', 'conduct', 'benefits', 'security', 'general']
const CATEGORY_LABEL = { security: 'Information security' }

const CATEGORY_COLORS = {
  leave:    'bg-blue-100 text-blue-700',
  salary:   'bg-green-100 text-green-700',
  conduct:  'bg-orange-100 text-orange-700',
  benefits: 'bg-purple-100 text-purple-700',
  security: 'bg-red-50 text-red-700',
  general:  'bg-slate-100 text-slate-700',
}

const EMPTY_FORM = { policy_name: '', category: 'general', description: '', effective_date: '', is_active: true, resign_months: '' }

const POLICY_RULES = {
  policy_name: { required: true, label: 'Policy name', max: 200 },
  description: { required: true, label: 'Description' },
  resign_months: { integer: true, minNum: 1, maxNum: 36 },
}
const POLICY_FIELDS = ['policy_name', 'category', 'description', 'effective_date', 'resign_months']

function PolicyModal({ policy, onClose }) {
  const qc = useQueryClient()
  const isEdit = !!policy
  const [start] = useState(() => (isEdit
    ? { ...policy, effective_date: policy.effective_date || '', resign_months: policy.resign_months ?? '' }
    : EMPTY_FORM))
  const [form, setForm] = useState(start)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const dirty = POLICY_FIELDS.concat('is_active').some((k) => String(form[k] ?? '') !== String(start[k] ?? ''))
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }

  const mutation = useMutation({
    mutationFn: (data) =>
      isEdit
        ? api.put(`/api/hr-policies/${policy.id}`, data)
        : api.post('/api/hr-policies', data),
    onSuccess: () => {
      qc.invalidateQueries(['hr-policies'])
      toast.success(isEdit ? 'Policy updated' : 'Policy created')
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, POLICY_FIELDS, isEdit ? 'Could not save the policy' : 'Could not create the policy')
      setErrors(r.fields)
      setFormErr(r.text)
      focusFirstError()
    },
  })

  const close = () => { if (!mutation.isPending && confirmDiscard(dirty)) onClose() }
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  const handle = (e) => {
    e.preventDefault()
    const errs = checkForm(form, POLICY_RULES)
    if (Object.keys(errs).length) { setErrors(errs); setFormErr(''); focusFirstError(); return }
    setFormErr('')
    const payload = { ...form, policy_name: form.policy_name.trim() }
    if (!payload.effective_date) delete payload.effective_date
    payload.resign_months = payload.resign_months === '' ? null : Number(payload.resign_months)
    mutation.mutate(payload)
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-lg p-6 max-h-[90dvh] overflow-y-auto" role="dialog" aria-modal="true" aria-labelledby="pol-modal-title">
        <div className="flex justify-between items-center mb-5">
          <h2 id="pol-modal-title" className="text-lg font-semibold">{isEdit ? 'Edit Policy' : 'Add Policy'}</h2>
          <button type="button" onClick={close} aria-label="Close" className="p-2 -me-2 rounded-md hover:bg-slate-100"><X size={18} className="text-slate-400" aria-hidden="true" /></button>
        </div>

        <form onSubmit={handle} noValidate className="space-y-4 text-sm">
          <div>
            <label className="label label-req" htmlFor="pol-name">Policy Name</label>
            <input
              id="pol-name"
              value={form.policy_name}
              onChange={(e) => set('policy_name', e.target.value)}
              placeholder="e.g. Annual Leave Entitlement"
              className="input"
              maxLength={200}
              {...invalidProps('pol-name', errors.policy_name)}
            />
            {errors.policy_name && <p id="pol-name-error" className="field-error" role="alert">{errors.policy_name}</p>}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="label label-req" htmlFor="pol-category">Category</label>
              <select
                id="pol-category"
                value={form.category}
                onChange={(e) => set('category', e.target.value)}
                className="input"
                {...invalidProps('pol-category', errors.category)}
              >
                {CATEGORIES.filter(c => c !== 'all').map(c => (
                  <option key={c} value={c} className="capitalize">{CATEGORY_LABEL[c] || c.charAt(0).toUpperCase() + c.slice(1)}</option>
                ))}
              </select>
              {errors.category && <p id="pol-category-error" className="field-error" role="alert">{errors.category}</p>}
            </div>
            <div>
              <label className="label" htmlFor="pol-date">Effective Date</label>
              <input
                id="pol-date"
                type="date"
                value={form.effective_date}
                onChange={(e) => set('effective_date', e.target.value)}
                className="input"
                {...invalidProps('pol-date', errors.effective_date)}
              />
              {errors.effective_date && <p id="pol-date-error" className="field-error" role="alert">{errors.effective_date}</p>}
            </div>
          </div>

          <div>
            <label className="label" htmlFor="pol-resign">Accept again every (months)</label>
            <input id="pol-resign" type="number" min={1} max={36} step={1} inputMode="numeric" className="input" value={form.resign_months}
              onChange={(e) => set('resign_months', e.target.value)} placeholder="Empty: once per version (security policies: 12)"
              {...invalidProps('pol-resign', errors.resign_months)} />
            {errors.resign_months && <p id="pol-resign-error" className="field-error" role="alert">{errors.resign_months}</p>}
          </div>

          <div>
            <label className="label label-req" htmlFor="pol-desc">Description</label>
            <textarea
              id="pol-desc"
              value={form.description}
              onChange={(e) => set('description', e.target.value)}
              rows={5}
              placeholder="Describe the policy in detail..."
              className="input resize-none"
              {...invalidProps('pol-desc', errors.description)}
            />
            {errors.description && <p id="pol-desc-error" className="field-error" role="alert">{errors.description}</p>}
          </div>

          {isEdit && policy.published_at && (
            <p className="text-xs text-slate-600 rounded-lg bg-slate-50 border border-slate-200 px-3 py-2">
              Version {policy.version} is published. Saving a change to the name, text or date makes version {(policy.version || 0) + 1}{policy.require_ack ? ' and staff accept it again' : ''}.
            </p>
          )}

          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="is_active"
              checked={form.is_active}
              onChange={(e) => set('is_active', e.target.checked)}
              className="rounded border-slate-300 text-brand-600"
            />
            <label htmlFor="is_active" className="text-xs text-slate-700">Active (visible to employees)</label>
          </div>

          <FormError text={formErr} />

          <div className="flex gap-3 pt-1">
            <button
              type="submit"
              disabled={mutation.isPending}
              className="flex-1 bg-brand-600 hover:bg-brand-700 text-white py-2.5 rounded-lg text-sm font-medium flex items-center justify-center gap-2 disabled:opacity-60"
            >
              {mutation.isPending && <Loader2 size={14} className="animate-spin" />}
              {mutation.isPending ? 'Saving…' : isEdit ? 'Save Changes' : 'Create Policy'}
            </button>
            <button type="button" onClick={close} disabled={mutation.isPending}
              className="px-4 py-2.5 rounded-lg border border-slate-300 text-sm text-slate-600 hover:bg-slate-50">
              Cancel
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── Phase 14 D: publishing and acknowledgements */

const AUDIENCE_PARTS = [
  ['entities', 'Companies', 'pp-entities'],
  ['locations', 'Sites', 'pp-locations'],
  ['departments', 'Departments', 'pp-departments'],
]

function useAudienceChoices(enabled) {
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false, enabled })
  const locations = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data), staleTime: 300_000, enabled })
  const departments = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data.departments), staleTime: 300_000, enabled })
  const list = (q) => (q.data || []).filter((x) => x.is_active !== false).sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')))
  return { entities: list(entities), locations: list(locations), departments: list(departments), loading: entities.isLoading || locations.isLoading || departments.isLoading }
}

function PickList({ id, label, rows, value, onChange, disabled }) {
  const [find, setFind] = useState('')
  const shown = find.trim() ? rows.filter((r) => String(r.name || '').toLowerCase().includes(find.trim().toLowerCase())) : rows
  const toggle = (rid, on) => onChange(on ? [...value, rid] : value.filter((x) => x !== rid))
  return (
    <fieldset className="space-y-1.5 min-w-0" data-testid={id}>
      <legend className="label">{label}{value.length > 0 && <span className="text-slate-500 font-normal"> ({value.length} chosen)</span>}</legend>
      {rows.length > 8 && (
        <input type="search" className="input min-h-11 sm:min-h-0" placeholder={`Find ${label.toLowerCase()}…`} value={find}
          onChange={(e) => setFind(e.target.value)} aria-label={`Find ${label.toLowerCase()}`} disabled={disabled} />
      )}
      {!rows.length ? <p className="text-xs text-slate-500">None set up.</p> : (
        <div className="relative max-h-40 overflow-y-auto rounded-lg border border-slate-200 divide-y divide-slate-100">
          {shown.map((r) => (
            <label key={r.id} className="flex items-center gap-2.5 px-3 py-2 min-h-11 sm:min-h-0 text-sm cursor-pointer hover:bg-slate-50">
              <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600 shrink-0" checked={value.includes(r.id)}
                onChange={(e) => toggle(r.id, e.target.checked)} disabled={disabled} />
              <span className="min-w-0 break-words">{r.name}</span>
            </label>
          ))}
          {!shown.length && <p className="px-3 py-2 text-xs text-slate-500">No match.</p>}
        </div>
      )}
    </fieldset>
  )
}

function PublishDialog({ policy, onClose, onPublished }) {
  const refresh = useVaultRefresh()
  const published = !!policy.published_at
  const start = policy.audience || {}
  const [ack, setAck] = useState(published ? policy.require_ack !== false : true)
  const [who, setWho] = useState(start.access_only ? 'hr' : ['entities', 'locations', 'departments'].some((k) => (start[k] || []).length) ? 'some' : 'all')
  const [aud, setAud] = useState({ entities: start.entities || [], locations: start.locations || [], departments: start.departments || [] })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const choices = useAudienceChoices(who === 'some')
  const firstRef = useRef(null)
  const someRef = useRef(null)
  useEffect(() => {
    const before = document.activeElement
    firstRef.current?.focus()
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); before?.focus?.() }
  }, [onClose])

  const save = useMutation({
    mutationFn: (body) => api.post(`/api/vault/policies/${policy.id}/publish`, body).then((r) => r.data),
    onSuccess: (p) => {
      toast.success(`${policy.policy_name}: version ${p?.version ?? ''} published`)
      refresh()
      onPublished?.()
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, ['audience'], 'Could not publish the policy')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const chosen = Object.values(aud).reduce((n, l) => n + l.length, 0)
    if (who === 'some' && !chosen) {
      setErrors({ audience: 'Choose at least one company, site or department, or publish it for everyone.' })
      someRef.current?.focus()
      return
    }
    setErrors({})
    setError('')
    save.mutate({ require_ack: ack, audience: who === 'all' ? {} : who === 'hr' ? { access_only: true } : aud })
  }
  const busy = save.isPending
  const next = (policy.version || 0) + 1
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <form className="bg-white rounded-2xl shadow-pop w-full max-w-lg max-h-[92vh] flex flex-col" role="dialog" aria-modal="true"
        aria-labelledby="pp-title" onSubmit={submit} noValidate data-testid="pol-publish-dialog">
        <div className="flex items-start justify-between gap-3 px-4 sm:px-5 py-3 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="pp-title" className="text-base font-semibold text-slate-900">Publish the Policy</h2>
            <p className="text-xs text-slate-500 break-words">{policy.policy_name}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" disabled={busy}
            className="p-2 -me-2 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center shrink-0">
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <div className="p-4 sm:p-5 space-y-4 overflow-y-auto">
          {published && (
            <p className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-900 flex items-start gap-2" role="note" data-testid="pp-new-version">
              <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>This makes version {next}: everyone in the audience must accept again. Version {policy.version} went out on {fmtDay(policy.published_at)}.</span>
            </p>
          )}
          <label htmlFor="pp-ack" className="flex items-start gap-3 min-h-11 cursor-pointer">
            <input id="pp-ack" ref={firstRef} type="checkbox" className="mt-0.5 h-5 w-5 rounded border-slate-300 text-brand-600 shrink-0" checked={ack}
              onChange={(e) => setAck(e.target.checked)} disabled={busy} data-testid="pp-ack" />
            <span className="text-sm">
              <span className="font-medium text-slate-900">Everyone must accept it</span>
              <span className="block text-xs text-slate-500">They read it and tap "I accept". You see who has and who has not, and can remind them.</span>
            </span>
          </label>
          <fieldset className="space-y-2">
            <legend className="label">Who is it for?</legend>
            {[['all', 'Everyone'], ['some', 'Only some companies, sites or departments'], ['hr', 'Only people with HR access']].map(([k, l]) => (
              <label key={k} className="flex items-center gap-3 min-h-11 sm:min-h-9 cursor-pointer text-sm">
                <input type="radio" name="pp-who" value={k} checked={who === k} onChange={() => { setWho(k); setErrors({}) }} disabled={busy}
                  ref={k === 'some' ? someRef : undefined} className="h-4 w-4 text-brand-600 shrink-0" data-testid={`pp-who-${k}`}
                  aria-invalid={k === 'some' && errors.audience ? true : undefined} aria-describedby={k === 'some' && errors.audience ? 'pp-audience-error' : undefined} />
                {l}
              </label>
            ))}
            {who === 'some' && (
              choices.loading ? <p className="text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading…</p> : (
                <div className="space-y-3">
                  <p className="text-xs text-slate-500">A person in any one of the chosen gets it.</p>
                  {AUDIENCE_PARTS.map(([k, l, id]) => (
                    <PickList key={k} id={id} label={l} rows={choices[k]} value={aud[k]} disabled={busy}
                      onChange={(v) => { setAud((a) => ({ ...a, [k]: v })); setErrors({}) }} />
                  ))}
                </div>
              )
            )}
            {errors.audience && <p id="pp-audience-error" className="field-error" role="alert">{errors.audience}</p>}
          </fieldset>
          <FormError text={error} testid="pp-error" />
        </div>
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 px-4 sm:px-5 py-3 border-t border-slate-100">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="pp-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
            {busy ? 'Publishing…' : published ? `Publish Version ${next}` : 'Publish'}
          </button>
        </div>
      </form>
    </div>
  )
}

// "Upload PDF": a PDF only, at most 8 MB (the server says the same)
function PdfUpload({ policy }) {
  const refresh = useVaultRefresh()
  const [err, setErr] = useState('')
  const up = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file, file.name || 'policy.pdf')
      return api.post(`/api/vault/policies/${policy.id}/file`, fd).then((r) => r.data)
    },
    onSuccess: () => { setErr(''); toast.success('PDF attached'); refresh() },
    onError: (e) => { const t = splitErrors(e, [], 'Could not attach the PDF').toast; setErr(t); toast.error(t) },
  })
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    if (!isPdf(f)) { setErr('A PDF, please.'); return }
    if (f.size > 8 * 1024 * 1024) { setErr('The PDF is over 8 MB.'); return }
    setErr('')
    up.mutate(f)
  }
  const id = `pol-pdf-input-${policy.id}`
  return (
    <div className="min-w-0">
      <input id={id} type="file" accept="application/pdf,.pdf" className="sr-only peer" onChange={pick} disabled={up.isPending}
        data-testid={`pol-pdf-${policy.id}`} aria-label={`${policy.file_name ? 'Replace' : 'Upload'} the PDF of ${policy.policy_name}`} />
      <label htmlFor={id}
        className={`btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer text-sm w-full sm:w-auto peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500 ${up.isPending ? 'opacity-60 pointer-events-none' : ''}`}>
        {up.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />}
        {policy.file_name ? 'Replace PDF' : 'Upload PDF'}
      </label>
      {err && <div className="mt-1"><FormError text={err} testid={`pol-pdf-error-${policy.id}`} /></div>}
    </div>
  )
}

function AckPanel({ policy }) {
  const qc = useQueryClient()
  const [remindErr, setRemindErr] = useState('')
  const q = useQuery({
    queryKey: ['policy-status', policy.id, policy.version],
    queryFn: () => api.get(`/api/vault/policies/${policy.id}/status`).then((r) => r.data),
  })
  const remind = useMutation({
    mutationFn: () => api.post(`/api/vault/policies/${policy.id}/remind`).then((r) => r.data),
    onSuccess: (d) => {
      setRemindErr('')
      toast.success(d?.reminded ? `Reminder sent to ${d.reminded} ${d.reminded === 1 ? 'person' : 'people'}` : 'Everyone has accepted: no one to remind')
      qc.setQueryData(['policy-status', policy.id, policy.version], (old) => ({ ...(old || {}), ...d }))
    },
    onError: (e) => { const t = splitErrors(e, [], 'Could not send the reminder').toast; setRemindErr(t); toast.error(t) },
  })
  if (q.isLoading) return <div className="pt-3"><Loader2 size={16} className="animate-spin text-slate-400" aria-label="Loading" /></div>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load who has accepted" compact />
  const s = q.data || {}
  const pct = Math.max(0, Math.min(100, Math.round(Number(s.percent) || 0)))
  const pending = s.pending || []
  const done = s.done || []
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3 space-y-3" data-testid={`pol-status-${policy.id}`}>
      <div className="space-y-1.5">
        <p className="text-sm text-slate-800" data-testid={`pol-percent-${policy.id}`}>
          <span className="font-semibold">{pct}% accepted</span>
          <span className="text-slate-600"> · {s.acknowledged || 0} of {s.audience || 0} {s.audience === 1 ? 'person' : 'people'} (version {s.version})</span>
        </p>
        <div className="h-2 rounded-full bg-slate-200 overflow-hidden" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
          aria-label={`${policy.policy_name}: accepted`}>
          <div className={`h-full rounded-full ${pct >= 100 ? 'bg-emerald-500' : 'bg-brand-500'}`} style={{ width: `${pct}%` }} />
        </div>
      </div>
      {pending.length > 0 && (
        <div className="flex flex-col sm:flex-row sm:items-center gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => remind.mutate()} disabled={remind.isPending}
            data-testid={`pol-remind-${policy.id}`}>
            {remind.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <BellRing size={15} aria-hidden="true" />} Send a Reminder
          </button>
          <p className="text-xs text-slate-500">
            {s.last_reminded_at ? `Last reminder ${fmtWhen(s.last_reminded_at)}. ` : ''}In the app, and on WhatsApp for those who agreed. Once a day at most.
          </p>
        </div>
      )}
      {remindErr && <FormError text={remindErr} testid={`pol-remind-error-${policy.id}`} />}
      <details className="group" open={pending.length > 0 && pending.length <= 10}>
        <summary className="cursor-pointer list-none flex items-center gap-1.5 text-sm font-medium text-slate-700 min-h-11 sm:min-h-0">
          <Clock size={14} aria-hidden="true" /> Not Yet ({pending.length})
          <ChevronDown size={14} className="transition-transform group-open:rotate-180" aria-hidden="true" />
        </summary>
        {pending.length ? (
          <ul className="relative mt-1 max-h-56 overflow-y-auto divide-y divide-slate-100 rounded-md bg-white border border-slate-100" data-testid={`pol-pending-${policy.id}`}>
            {pending.map((e) => (
              <li key={e.id} className="px-3 py-2 text-sm flex flex-wrap gap-x-2">
                <Link to={`/employees/${e.id}`} className="text-brand-700 hover:underline break-words">{e.name}</Link>
                {e.employee_code && <span className="font-mono text-xs text-slate-500 self-center" dir="ltr">#{e.employee_code}</span>}
                {e.department && <span className="text-xs text-slate-500 self-center">{e.department}</span>}
              </li>
            ))}
          </ul>
        ) : <p className="text-xs text-slate-500 mt-1">Everyone has accepted.</p>}
      </details>
      <details className="group">
        <summary className="cursor-pointer list-none flex items-center gap-1.5 text-sm font-medium text-slate-700 min-h-11 sm:min-h-0">
          <CheckCircle2 size={14} aria-hidden="true" /> Accepted ({done.length})
          <ChevronDown size={14} className="transition-transform group-open:rotate-180" aria-hidden="true" />
        </summary>
        {done.length ? (
          <ul className="relative mt-1 max-h-56 overflow-y-auto divide-y divide-slate-100 rounded-md bg-white border border-slate-100" data-testid={`pol-done-${policy.id}`}>
            {done.map((e) => (
              <li key={e.id} className="px-3 py-2 text-sm flex flex-wrap justify-between gap-x-2">
                <span className="break-words">{e.name}</span><span className="text-xs text-slate-500 self-center">{fmtWhen(e.at)}</span>
              </li>
            ))}
          </ul>
        ) : <p className="text-xs text-slate-500 mt-1">No one yet.</p>}
      </details>
    </div>
  )
}

// HR's part of one policy card: badges, Publish…, Upload PDF, the acknowledgements
function PolicyAdmin({ p }) {
  const [publishing, setPublishing] = useState(false)
  const [showAcks, setShowAcks] = useState(false)
  const published = !!p.published_at
  const tracks = published && p.require_ack
  return (
    <div className="mt-3 pt-3 border-t border-slate-100 space-y-3">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <PolicyVersion p={p} testid={`pol-version-${p.id}`} />
        {published ? <span className="text-slate-600">Published {fmtDay(p.published_at)}</span>
          : <span className="px-2 py-0.5 rounded-full font-semibold bg-amber-50 text-amber-800" data-testid={`pol-draft-${p.id}`}>Draft: staff don't see it yet</span>}
        {published && (
          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-semibold ${p.require_ack ? 'bg-violet-50 text-violet-800' : 'bg-slate-100 text-slate-600'}`}>
            {p.require_ack ? <><CheckCircle2 size={12} aria-hidden="true" /> Must accept</> : 'To read only'}
          </span>
        )}
        {published && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-medium">
            <Users2 size={12} aria-hidden="true" />
            {p.audience?.access_only ? 'HR access only' : ['entities', 'locations', 'departments'].some((k) => (p.audience?.[k] || []).length) ? 'Some of the staff' : 'Everyone'}
          </span>
        )}
        {p.resign_months && <span className="text-slate-600">Accepted again every {p.resign_months} months</span>}
        {p.file_name && <span className="inline-flex items-center gap-1 text-slate-600"><FileText size={12} aria-hidden="true" /> PDF</span>}
      </div>
      <div className="grid grid-cols-1 sm:flex sm:flex-wrap gap-2">
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center text-sm" onClick={() => setPublishing(true)}
          disabled={!p.is_active} title={p.is_active ? undefined : 'Make it active first'} data-testid={`pol-publish-${p.id}`}>
          <Send size={15} aria-hidden="true" /> {published ? 'Publish Again…' : 'Publish…'}
        </button>
        <PdfUpload policy={p} />
        {p.file_name && (
          <FileButton url={`/api/vault/policies/${p.id}/file`} name={p.file_name} title={p.policy_name} label="View PDF" testid={`pol-pdf-view-${p.id}`} className="text-sm" />
        )}
        {tracks && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" aria-expanded={showAcks}
            onClick={() => setShowAcks((v) => !v)} data-testid={`pol-acks-${p.id}`}>
            <Users2 size={15} aria-hidden="true" /> Acknowledgements
          </button>
        )}
        {published && (
          <Link to={`/policies/${p.id}`} className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm">
            <ScrollText size={15} aria-hidden="true" /> As Staff See It
          </Link>
        )}
      </div>
      {!p.is_active && <p className="text-xs text-slate-500">Inactive: make it active (Edit) to publish it.</p>}
      {tracks && showAcks && <AckPanel policy={p} />}
      {publishing && <PublishDialog policy={p} onClose={() => setPublishing(false)} onPublished={() => setShowAcks(true)} />}
    </div>
  )
}

export default function HRPolicies() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const isAdmin = user?.role === 'admin'
  const [activeCategory, setActiveCategory] = useState('all')
  const [search, setSearch] = useState('')
  const [modal, setModal] = useState(null)   // null | 'create' | policy object

  const { data: policies = [], isLoading } = useQuery({
    queryKey: ['hr-policies', activeCategory, search],
    queryFn: () => {
      const params = new URLSearchParams({ active_only: 'false' })
      if (activeCategory !== 'all') params.append('category', activeCategory)
      if (search.trim()) params.append('search', search.trim())
      return api.get(`/api/hr-policies?${params}`).then(r => r.data)
    },
    placeholderData: keepPreviousData,
  })

  const deleteMutation = useMutation({
    mutationFn: (id) => api.delete(`/api/hr-policies/${id}`),
    onSuccess: (res) => {
      qc.invalidateQueries(['hr-policies'])
      // people have accepted it: kept as evidence and switched off instead
      if (res?.status === 200 && res.data?.archived) toast.success(`Switched off and kept: ${res.data.acceptances} acceptance${res.data.acceptances === 1 ? '' : 's'} on record`)
      else toast.success('Policy deleted')
    },
    onError:   (e) => toast.error(errorText(e, 'Could not delete the policy')),
  })

  const confirmDelete = (p) => {
    if (window.confirm(`Delete "${p.policy_name}"? If people have accepted it, it is switched off and kept instead.`)) deleteMutation.mutate(p.id)
  }

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2">
            <BookOpen size={24} className="text-brand-600" />
            HR Policies
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {isAdmin ? 'Publish a policy so staff read and accept it. The AI assistant also uses these.' : 'Company policies. '}
            {!isAdmin && <Link to="/my-documents?tab=policies" className="text-brand-700 hover:underline">The ones you must accept</Link>}
          </p>
        </div>
        {isAdmin && (
          <button
            type="button"
            onClick={() => setModal('create')}
            className="flex items-center gap-2 bg-brand-600 hover:bg-brand-700 text-white text-sm font-medium px-4 py-2 rounded-lg"
          >
            <Plus size={16} /> Add Policy
          </button>
        )}
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-auto">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search policies..."
            className="pl-9 pr-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 w-full sm:w-56"
            aria-label="Search policies"
          />
        </div>
        <div className="flex gap-1 bg-slate-100 p-1 rounded-xl max-w-full overflow-x-auto whitespace-nowrap" role="group" aria-label="Category">
          {CATEGORIES.map((c) => (
            <button
              key={c}
              type="button"
              aria-pressed={activeCategory === c}
              onClick={() => setActiveCategory(c)}
              className={`shrink-0 px-3 py-1.5 text-xs font-medium rounded-lg capitalize transition-colors ${
                activeCategory === c ? 'bg-white text-brand-600 shadow-sm' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {CATEGORY_LABEL[c] || c}
            </button>
          ))}
        </div>
      </div>

      {/* Policy Cards */}
      <div className="grid grid-cols-1 gap-4">
        {policies.map((p) => (
          <div key={p.id} className={`rounded-xl border shadow-sm p-5 ${!p.is_active ? 'is-off' : 'bg-white border-slate-100'}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-2 flex-wrap">
                  <h3 className="font-semibold text-slate-900 text-sm min-w-0 [overflow-wrap:anywhere]">{p.policy_name}</h3>
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium capitalize ${CATEGORY_COLORS[p.category] || CATEGORY_COLORS.general}`}>
                    {CATEGORY_LABEL[p.category] || p.category}
                  </span>
                  {!p.is_active && (
                    <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 text-slate-500">Inactive</span>
                  )}
                </div>
                <p className="text-sm text-slate-600 leading-relaxed whitespace-pre-line break-words">{p.description}</p>
                {p.effective_date && (
                  <p className="text-xs text-slate-400 mt-2">Effective: {p.effective_date}</p>
                )}
                {isAdmin && <PolicyAdmin p={p} />}
                {!isAdmin && p.published_at && (
                  <Link to={`/policies/${p.id}`} className="mt-2 inline-flex items-center gap-1.5 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
                    <ScrollText size={14} aria-hidden="true" /> Open (Version {p.version})
                  </Link>
                )}
              </div>
              {isAdmin && (
                <div className="flex gap-1 shrink-0">
                  <button
                    type="button"
                    onClick={() => setModal(p)}
                    className="p-1.5 text-slate-400 hover:text-brand-600 hover:bg-brand-50 rounded-lg transition-colors"
                    title="Edit"
                    aria-label={`Edit ${p.policy_name}`}
                  >
                    <Pencil size={15} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    onClick={() => confirmDelete(p)}
                    disabled={deleteMutation.isPending}
                    className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                    title="Delete"
                    aria-label={`Delete ${p.policy_name}`}
                  >
                    <Trash2 size={15} aria-hidden="true" />
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}

        {policies.length === 0 && (
          <div className="card">
            <EmptyState icon={BookOpen} title={search.trim() || activeCategory !== 'all' ? 'No Policies Match' : 'No Policies Yet'}
              text={search.trim() || activeCategory !== 'all' ? 'Try another search or category.' : isAdmin ? 'Add a policy, then publish it so staff read and accept it.' : 'When HR publishes a policy, it shows here.'}
              action={isAdmin ? <button type="button" className="btn-primary" onClick={() => setModal('create')}><Plus size={16} aria-hidden="true" /> Add Your First Policy</button> : null} />
          </div>
        )}
      </div>

      {modal && (
        <PolicyModal
          policy={modal === 'create' ? null : modal}
          onClose={() => setModal(null)}
        />
      )}
    </div>
  )
}
