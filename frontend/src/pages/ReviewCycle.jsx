import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Settings2, BarChart3, Grid3x3, Rocket, Loader2, Download, Send, AlertTriangle, Users, Save, CheckCircle2, Lock, Scale,
  ChevronRight, X, Trash2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { checkField, confirmDiscard, focusFirstError, todayISO } from '../services/validate'
import {
  BackLink, CycleStatus, FormStatus, RatingBadge, POTENTIAL_LABEL, labelOf, usePerfRefresh, focusFirst, downloadFile,
} from '../components/performanceCommon'

/* Phase 15 B: one review cycle.
 *   Setup        (draft) who is in it: entity / site / department / shop floor or staff, joined on or before a day;
 *                the list of who gets a form and who is left out (probation, notice) and why; then launch.
 *                Once open, only the name and the due dates change.
 *   Progress     by step and by department; every form; the Excel report; release; close
 *   Calibration  the 9-box (rating against potential), the distribution against the guideline (a warning only),
 *                moving a rating or the potential with a reason (each change kept and audited)
 * HR sees all three; a department head only the calibration of their department. */

const DATE_FIELDS = [['self_due', 'Self reviews due'], ['peer_due', 'Peer feedback due'], ['manager_due', 'Manager reviews due'],
  ['calibration_due', 'Calibration by'], ['release_due', 'Release by']]
const WORKER_TYPES = [['all', 'Everyone'], ['worker', 'Shop floor only'], ['staff', 'Staff only']]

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
              <span className="truncate" dir="auto" title={o.name}>{o.name}</span>
            </label>
          ))}
        </div>
      )}
      <p className="text-[11px] text-slate-500 mt-1">{set.size ? `${set.size} chosen` : 'None chosen: all'}</p>
    </fieldset>
  )
}

/* ─────────────────────────────────────────────────────────────── setup */

function Setup({ c }) {
  const refresh = usePerfRefresh()
  const draft = c.status === 'draft'
  const ents = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), enabled: draft })
  const sites = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data), enabled: draft })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data), enabled: draft })
  const preview = useQuery({ queryKey: ['perf-preview', c.id], queryFn: () => api.get(`/api/performance/cycles/${c.id}/preview`).then((r) => r.data), enabled: draft })
  const pick = (x) => ({
    name: x.name, entity_ids: x.entity_ids, location_ids: x.location_ids, department_ids: x.department_ids, worker_type: x.worker_type,
    joined_before: x.joined_before || '', min_tenure_days: String(x.min_tenure_days ?? 90), ...Object.fromEntries(DATE_FIELDS.map(([k]) => [k, x[k] || ''])),
  })
  const [f, setF] = useState(pick(c))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)
  useEffect(() => { setF(pick(c)) }, [c.id, c.status])       // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (e) => { const v = e?.target ? e.target.value : e; setF((o) => ({ ...o, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const keys = ['name', 'joined_before', 'min_tenure_days', ...DATE_FIELDS.map(([k]) => k)]
  const save = useMutation({
    mutationFn: () => api.put(`/api/performance/cycles/${c.id}`, {
      name: f.name.trim(), ...Object.fromEntries(DATE_FIELDS.map(([k]) => [k, f[k] || null])),
      ...(draft ? { period_start: c.period_start, period_end: c.period_end, template_id: c.template?.id, worker_template_id: c.worker_template?.id || null,
        self_review: c.self_review, entity_ids: f.entity_ids, location_ids: f.location_ids, department_ids: f.department_ids,
        worker_type: f.worker_type, joined_before: f.joined_before || null,
        min_tenure_days: f.min_tenure_days === '' ? 90 : Number(f.min_tenure_days) } : {}),
    }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); refresh(); preview.refetch() },
    onError: (e) => {
      const r = splitErrors(e, keys, 'Could not save')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirst(keys.filter((k) => r.fields[k]).map((k) => `cy-${k}`))
    },
  })
  const navigate = useNavigate()
  const [deleting, setDeleting] = useState(false)
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/performance/cycles/${c.id}`),
    onSuccess: () => { toast.success('Draft deleted'); refresh(); navigate('/performance?tab=cycles') },
    onError: (e) => { toast.error(splitErrors(e, [], 'Could not delete').toast); setDeleting(false) },
  })
  const launch = useMutation({
    mutationFn: () => api.post(`/api/performance/cycles/${c.id}/launch`).then((r) => r.data),
    onSuccess: (d) => { toast.success(`Launched: ${d.launched} people told`); setConfirm(false); refresh() },
    onError: (e) => { toast.error(splitErrors(e, [], 'Could not launch').toast); setConfirm(false) },
  })
  const check = () => {
    const errs = {}
    const nm = checkField(f.name, { required: true, requiredText: 'A name, e.g. Annual review 2026', min: 3, max: 120 })
    if (nm) errs.name = nm
    if (draft) {
      const t = checkField(f.min_tenure_days, { integer: true, minNum: 0, maxNum: 3650 })
      if (t) errs.min_tenure_days = 'A number of days from 0 to 3650'
    }
    const today = todayISO()
    for (const [k] of DATE_FIELDS) {
      const v = f[k]
      if (!v) continue
      if (c.period_start && v < c.period_start) errs[k] = `A due date on or after the period start (${fmtDay(c.period_start)})`
      else if (draft && v < today && v !== (c[k] || '')) errs[k] = 'A due date today or later'
    }
    if (!errs.manager_due && !f.manager_due) errs.manager_due = 'When the manager reviews are due'
    if (!errs.self_due && c.self_review && !f.self_due) errs.self_due = 'When the self reviews are due'
    const m = f.manager_due
    if (m && !errs.self_due && f.self_due && f.self_due > m) errs.self_due = 'Self reviews are due before the manager reviews'
    if (m && !errs.peer_due && f.peer_due && f.peer_due > m) errs.peer_due = 'Peer feedback is due before the manager reviews'
    if (m && !errs.calibration_due && f.calibration_due && f.calibration_due < m) errs.calibration_due = 'Calibration comes after the manager reviews'
    const after = f.calibration_due || m
    if (after && !errs.release_due && f.release_due && f.release_due < after) errs.release_due = 'The release comes after calibration'
    return errs
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = check()
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const p = preview.data
  return (
    <div className="space-y-4">
      <form className="card p-4 space-y-4" noValidate onSubmit={submit} data-testid="cy-setup">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <div className="sm:col-span-2 lg:col-span-3">
            <label htmlFor="cy-name" className="label label-req">Name</label>
            <input id="cy-name" className="input min-h-11 sm:min-h-0" value={f.name} maxLength={120} onChange={set('name')} {...errProps('cy-name', errors.name)} />
            <FieldError id="cy-name-error" text={errors.name} />
          </div>
          {DATE_FIELDS.map(([k, label]) => (k !== 'self_due' || c.self_review) && (
            <div key={k}>
              <label htmlFor={`cy-${k}`} className={`label${k === 'manager_due' || (k === 'self_due' && c.self_review) ? ' label-req' : ''}`}>{label}</label>
              <input id={`cy-${k}`} type="date" className="input min-h-11 sm:min-h-0" value={f[k]} min={c.period_start || undefined} onChange={set(k)} {...errProps(`cy-${k}`, errors[k])} />
              <FieldError id={`cy-${k}-error`} text={errors[k]} />
            </div>
          ))}
        </div>
        {draft ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 border-t border-slate-100 pt-3">
            <Checks id="cy-entities" legend="Entities" options={(ents.data || []).map((e) => ({ id: e.id, name: e.name }))} value={f.entity_ids} onChange={set('entity_ids')} />
            <Checks id="cy-sites" legend="Sites" options={(sites.data || []).map((s) => ({ id: s.id, name: s.name }))} value={f.location_ids} onChange={set('location_ids')} />
            <Checks id="cy-depts" legend="Departments" options={(depts.data?.departments || []).map((d) => ({ id: d.id, name: d.name }))} value={f.department_ids} onChange={set('department_ids')} />
            <div>
              <label htmlFor="cy-worker_type" className="label">Who</label>
              <select id="cy-worker_type" className="input min-h-11 sm:min-h-0" value={f.worker_type} onChange={set('worker_type')}>
                {WORKER_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="cy-joined_before" className="label">Joined on or before</label>
              <input id="cy-joined_before" type="date" className="input min-h-11 sm:min-h-0" value={f.joined_before} onChange={set('joined_before')} {...errProps('cy-joined_before', errors.joined_before)} />
              <FieldError id="cy-joined_before-error" text={errors.joined_before} />
            </div>
            <div>
              <label htmlFor="cy-min_tenure_days" className="label">Minimum tenure (days)</label>
              <input id="cy-min_tenure_days" type="number" min={0} max={3650} step={1} inputMode="numeric" className="input min-h-11 sm:min-h-0"
                value={f.min_tenure_days} onChange={set('min_tenure_days')} {...errProps('cy-min_tenure_days', errors.min_tenure_days)} />
              <FieldError id="cy-min_tenure_days-error" text={errors.min_tenure_days} />
            </div>
            <p className="text-xs text-slate-500 sm:self-end sm:col-span-2">People who joined less than the minimum tenure before the period ends, or after it, on probation or serving notice are always left out.</p>
          </div>
        ) : (
          <p className="text-xs text-slate-500 flex items-center gap-1.5"><Lock size={12} aria-hidden="true" /> Launched: who is in it and the forms are fixed. You can still move the due dates.</p>
        )}
        <FormError text={error} testid="cy-setup-error" />
        <div className="flex flex-wrap justify-end gap-2">
          {draft && (deleting ? (
            <div className="flex flex-wrap items-center gap-2 me-auto" role="alertdialog" aria-labelledby="cy-delete-text">
              <p id="cy-delete-text" className="text-sm text-slate-800">Delete this draft cycle?</p>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDeleting(false)} disabled={remove.isPending}>Back</button>
              <button type="button" className="btn bg-red-600 text-white hover:bg-red-700 min-h-11 sm:min-h-0" onClick={() => remove.mutate()} disabled={remove.isPending} data-testid="cy-delete-yes">
                {remove.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Trash2 size={15} aria-hidden="true" />} Delete
              </button>
            </div>
          ) : (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 me-auto text-red-700" onClick={() => setDeleting(true)} data-testid="cy-delete">
              <Trash2 size={15} aria-hidden="true" /> Delete Draft
            </button>
          ))}
          <button type="submit" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto" disabled={save.isPending} data-testid="cy-save">
            {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
      {draft && (
        <section className="card p-4 space-y-3" aria-labelledby="cy-preview-title" data-testid="cy-preview">
          <h2 id="cy-preview-title" className="section-title mb-0 flex items-center gap-1.5"><Users size={15} className="text-brand-600" aria-hidden="true" /> Who Gets a Form</h2>
          {preview.isLoading ? <LoadingSpinner size="sm" /> : preview.isError ? (
            <LoadError error={preview.error} onRetry={preview.refetch} compact fallback="Could not work out the list" />
          ) : (
            <>
              <p className="text-sm" data-testid="cy-preview-count"><strong>{p.count}</strong> {p.count === 1 ? 'person' : 'people'}: {p.staff} staff, {p.workers} shop floor (the simpler form).</p>
              <details>
                <summary className="text-sm text-brand-700 cursor-pointer min-h-11 sm:min-h-0 flex items-center">See the list</summary>
                <ul className="mt-2 grid sm:grid-cols-2 gap-x-4 text-sm">
                  {p.people.map((e) => <li key={e.id} className="truncate" title={e.name}>{e.name}{e.worker ? ' · shop floor' : ''}{e.department ? ` · ${e.department}` : ''}</li>)}
                </ul>
              </details>
              {p.excluded_count > 0 && (
                <details>
                  <summary className="text-sm text-amber-800 cursor-pointer min-h-11 sm:min-h-0 flex items-center gap-1"><AlertTriangle size={13} aria-hidden="true" /> {p.excluded_count} left out</summary>
                  <ul className="mt-2 text-sm space-y-0.5" data-testid="cy-excluded">
                    {p.excluded.map((e) => <li key={e.id} className="break-words">{e.name}: <span className="text-slate-600">{e.reason}</span></li>)}
                  </ul>
                </details>
              )}
              {confirm ? (
                <div className="rounded-lg bg-brand-50 p-3 space-y-2" role="alertdialog" aria-labelledby="cy-confirm-text">
                  <p id="cy-confirm-text" className="text-sm text-slate-800">Make {p.count} forms and tell everyone (in the app, and on WhatsApp if they said yes)? This can't be undone.</p>
                  <div className="flex flex-wrap sm:justify-end gap-2">
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirm(false)} disabled={launch.isPending}>Back</button>
                    <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => launch.mutate()} disabled={launch.isPending} data-testid="cy-launch-yes">
                      {launch.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Rocket size={15} aria-hidden="true" />} {launch.isPending ? 'Launching…' : 'Launch'}
                    </button>
                  </div>
                </div>
              ) : (
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto" onClick={() => setConfirm(true)} disabled={!p.count} data-testid="cy-launch">
                  <Rocket size={15} aria-hidden="true" /> Launch for {p.count} {p.count === 1 ? 'person' : 'people'}
                </button>
              )}
            </>
          )}
        </section>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── progress, release */

function Progress({ c }) {
  const refresh = usePerfRefresh()
  const [releasing, setReleasing] = useState(false)
  const [busy, setBusy] = useState(false)
  const notDone = (c.counts.self || 0) + (c.counts.manager || 0)
  const release = useMutation({
    mutationFn: (include) => api.post(`/api/performance/cycles/${c.id}/release`, { include_incomplete: include }).then((r) => r.data),
    onSuccess: (d) => { toast.success(`Released: ${d.released} people can see their rating`); setReleasing(false); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not release').toast),
  })
  const close = useMutation({
    mutationFn: () => api.post(`/api/performance/cycles/${c.id}/close`).then((r) => r.data),
    onSuccess: () => { toast.success('Closed'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not close').toast),
  })
  const exportIt = async () => {
    setBusy(true)
    try { await downloadFile(`/api/performance/cycles/${c.id}/export`, 'reviews.xlsx') } catch (e) { toast.error(splitErrors(e, [], 'Could not make the report').toast) } finally { setBusy(false) }
  }
  const steps = [['self', 'Self review'], ['manager', 'Manager review'], ['ready', 'Ready'], ['released', 'Released'], ['acknowledged', 'Acknowledged']]
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2" data-testid="cy-counts">
        {steps.map(([k, label]) => (
          <div key={k} className="card p-3">
            <p className="text-[11px] font-semibold uppercase text-slate-500">{label}</p>
            <p className="text-xl font-semibold tabular-nums" data-testid={`cy-count-${k}`}>{c.counts[k] || 0}</p>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 flex-1 sm:flex-none" onClick={exportIt} disabled={busy} data-testid="cy-export">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Excel Report
        </button>
        {['open', 'calibration'].includes(c.status) && !releasing && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 flex-1 sm:flex-none" onClick={() => setReleasing(true)} data-testid="cy-release">
            <Send size={15} aria-hidden="true" /> Release Ratings
          </button>
        )}
        {c.status === 'released' && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 flex-1 sm:flex-none" onClick={() => close.mutate()} disabled={close.isPending} data-testid="cy-close">
            <CheckCircle2 size={15} aria-hidden="true" /> Close the Cycle
          </button>
        )}
      </div>
      {releasing && (
        <div className="card p-4 space-y-2 border-brand-200" role="alertdialog" aria-labelledby="cy-release-text" data-testid="cy-release-confirm">
          <p id="cy-release-text" className="text-sm text-slate-800">
            Each person then sees their final rating and their manager's comments, and is asked to acknowledge it.
            {notDone > 0 && <strong className="block mt-1 text-amber-800"><AlertTriangle size={13} className="inline -mt-0.5 me-1" aria-hidden="true" />{notDone} review{notDone === 1 ? ' is' : 's are'} not finished: they would be left out.</strong>}
          </p>
          <div className="flex flex-wrap sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setReleasing(false)} disabled={release.isPending}><X size={15} aria-hidden="true" /> Back</button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => release.mutate(notDone > 0)} disabled={release.isPending} data-testid="cy-release-yes">
              {release.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {release.isPending ? 'Releasing…' : notDone > 0 ? 'Release Without Them' : 'Release'}
            </button>
          </div>
        </div>
      )}
      {(c.by_department || []).length > 0 && (
        <section className="card p-4" aria-labelledby="cy-dept-title">
          <h2 id="cy-dept-title" className="section-title">By Department</h2>
          <ul className="divide-y divide-slate-100 text-sm" data-testid="cy-depts-progress">
            {c.by_department.map((d) => (
              <li key={d.department} className="py-2 grid grid-cols-2 sm:grid-cols-5 gap-1">
                <span className="font-medium col-span-2 sm:col-span-1 truncate" title={d.department}>{d.department}</span>
                <span className="text-slate-600">{d.total} people</span>
                <span className="text-slate-600">self {d.self_done}/{d.total}</span>
                <span className="text-slate-600">manager {d.manager_done}/{d.total}</span>
                <span className="text-slate-600">released {d.released}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ul className="space-y-2" data-testid="cy-forms">
        {(c.forms || []).map((f) => (
          <li key={f.id}>
            <Link to={`/performance/forms/${f.id}`} className="card p-3 flex items-center gap-3 min-h-11 hover:border-brand-300" data-testid={`cy-form-${f.id}`}>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium truncate me-auto min-w-0" title={f.employee?.name}>{f.employee?.name}</span>
                  <FormStatus status={f.status} />
                </div>
                <p className="text-xs text-slate-500 truncate">
                  {f.employee?.department || 'No department'}{f.worker ? ' · shop floor' : ''} · manager {f.manager?.name || 'none (HR)'}
                  {f.final_rating != null ? ` · final ${f.final_rating}` : f.calibrated_rating != null ? ` · calibrated ${f.calibrated_rating}` : f.proposed_rating != null ? ` · proposed ${f.proposed_rating}` : ''}
                </p>
              </div>
              <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── calibration */

function Calibrate({ f, scale, onDone }) {
  const refresh = usePerfRefresh()
  const [rating, setRating] = useState(String(f.effective_rating ?? ''))
  const [potential, setPotential] = useState(f.potential || '')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const id = `cal-${f.id}`
  const save = useMutation({
    mutationFn: () => api.post(`/api/performance/forms/${f.id}/calibrate`, {
      rating: rating ? Number(rating) : null, potential: potential || null, reason: reason.trim(),
    }).then((r) => r.data),
    onSuccess: () => { toast.success(`${f.employee?.name}: saved, with the reason`); refresh(); onDone() },
    onError: (e) => {
      const r = splitErrors(e, ['rating', 'potential', 'reason'], 'Could not save')
      setErrors({ ...r.fields, _: r.text })
      toast.error(r.toast)
      focusFirst([r.fields.rating && `${id}-rating`, r.fields.potential && `${id}-potential`, `${id}-reason`])
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (reason.trim().length < 5) { setErrors({ reason: 'Say why: it is kept with the change' }); focusFirst([`${id}-reason`]); return }
    if (Number(rating) === Number(f.effective_rating ?? '') && (potential || '') === (f.potential || '')) { setErrors({ rating: 'Nothing changed' }); focusFirst([`${id}-rating`]); return }
    save.mutate()
  }
  return (
    <form className="mt-2 grid gap-2 sm:grid-cols-[8rem_8rem_1fr_auto] sm:items-end" onSubmit={submit} noValidate data-testid={`${id}-form`}>
      <div>
        <label htmlFor={`${id}-rating`} className="label">Rating</label>
        <select id={`${id}-rating`} className="input min-h-11 sm:min-h-0" value={rating} onChange={(e) => setRating(e.target.value)} {...errProps(`${id}-rating`, errors.rating)}>
          {scale.map((s) => <option key={s.value} value={s.value}>{s.value} · {s.label}</option>)}
        </select>
        <FieldError id={`${id}-rating-error`} text={errors.rating} />
      </div>
      <div>
        <label htmlFor={`${id}-potential`} className="label">Potential</label>
        <select id={`${id}-potential`} className="input min-h-11 sm:min-h-0" value={potential} onChange={(e) => setPotential(e.target.value)}>
          <option value="">—</option>
          {Object.entries(POTENTIAL_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={`${id}-reason`} className="label label-req">Why (kept with the change)</label>
        <input id={`${id}-reason`} className="input min-h-11 sm:min-h-0" value={reason} maxLength={500} onChange={(e) => { setReason(e.target.value); setErrors({}) }}
          placeholder="e.g. Led the line change-over in March" {...errProps(`${id}-reason`, errors.reason)} />
        <FieldError id={`${id}-reason-error`} text={errors.reason} />
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { if (confirmDiscard(!!reason.trim())) onDone() }} disabled={save.isPending}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid={`${id}-save`}>
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
      {errors._ && <div className="sm:col-span-4"><FormError text={errors._} /></div>}
    </form>
  )
}

const BOX_TITLE = {
  'high-high': 'Stars', 'high-medium': 'High potential', 'high-low': 'Rough diamonds',
  'medium-high': 'Strong performers', 'medium-medium': 'Core', 'medium-low': 'Inconsistent',
  'low-high': 'Experts', 'low-medium': 'Steady', 'low-low': 'Talk to them',
}

function Calibration({ cid }) {
  const q = useQuery({ queryKey: ['perf-calibration', cid], queryFn: () => api.get(`/api/performance/cycles/${cid}/calibration`).then((r) => r.data) })
  const [open, setOpen] = useState(null)
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the calibration" testId="cal-error" />
  const d = q.data
  const max = Math.max(1, ...d.distribution.map((x) => Math.max(x.pct, x.guideline || 0)))
  return (
    <div className="space-y-4">
      <section className="card p-4" aria-labelledby="cal-dist-title" data-testid="cal-distribution">
        <h2 id="cal-dist-title" className="section-title flex items-center gap-1.5"><BarChart3 size={15} className="text-brand-600" aria-hidden="true" /> Distribution Against the Guideline</h2>
        <ul className="space-y-2">
          {d.distribution.map((x) => (
            <li key={x.rating} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-2 text-sm">
              <span className="truncate" title={x.label}><strong className="tabular-nums">{x.rating}</strong> {x.label}</span>
              <span className="relative h-4 rounded bg-slate-100 overflow-hidden" aria-hidden="true">
                <span className="absolute inset-y-0 start-0 bg-brand-500 rounded" style={{ width: `${(x.pct / max) * 100}%` }} />
                {x.guideline != null && <span className="absolute inset-y-0 w-0.5 bg-slate-900" style={{ insetInlineStart: `${(x.guideline / max) * 100}%` }} />}
              </span>
              <span className="tabular-nums text-xs text-slate-600 whitespace-nowrap" data-testid={`cal-dist-${x.rating}`}>{x.count} · {x.pct}%{x.guideline != null ? ` (guide ${x.guideline}%)` : ''}</span>
            </li>
          ))}
        </ul>
        <p className="text-[11px] text-slate-500 mt-2">The dark line is the guideline. It only warns: nobody is moved to fit it.</p>
        {d.warnings.length > 0 && (
          <ul className="mt-2 space-y-1" data-testid="cal-warnings">
            {d.warnings.map((w) => <li key={w} className="text-xs text-amber-800 flex items-start gap-1.5"><AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {w}</li>)}
          </ul>
        )}
      </section>
      <section className="card p-4" aria-labelledby="cal-box-title" data-testid="cal-ninebox">
        <h2 id="cal-box-title" className="section-title flex items-center gap-1.5"><Grid3x3 size={15} className="text-brand-600" aria-hidden="true" /> 9-Box: Potential (Rows) Against Rating (Columns)</h2>
        {/* each box names its potential and rating band, so a list (not a table) */}
        <ul className="grid grid-cols-3 gap-1.5" aria-label="9-box">
          {['high', 'medium', 'low'].map((p) => ['low', 'medium', 'high'].map((b) => {
            const key = `${p}-${b}`
            const people = d.nine_box[key] || []
            return (
              <li key={key} className={`rounded-lg p-2 min-h-20 min-w-0 ${key === 'high-high' ? 'bg-emerald-50' : key === 'low-low' ? 'bg-rose-50' : 'bg-slate-50'}`} data-testid={`cal-box-${key}`}>
                <p className="text-[10px] sm:text-[11px] font-semibold text-slate-600 leading-tight">{BOX_TITLE[key]}</p>
                <p className="text-[10px] text-slate-500 leading-tight">{POTENTIAL_LABEL[p]} potential · {b === 'low' ? 'rating 1–2' : b === 'medium' ? 'rating 3' : 'rating 4–5'}</p>
                <ul className="mt-1 space-y-0.5">
                  {people.map((x) => <li key={x.form_id} className="text-xs text-slate-800 truncate" title={x.name}>{x.name} <span className="text-slate-500">({x.rating})</span></li>)}
                </ul>
              </li>
            )
          }))}
        </ul>
      </section>
      <section className="space-y-2" aria-labelledby="cal-people-title">
        <h2 id="cal-people-title" className="section-title mb-0 flex items-center gap-1.5"><Scale size={15} className="text-brand-600" aria-hidden="true" /> People</h2>
        {!d.forms.length ? <div className="card"><EmptyState icon={Scale} title="No manager review is in yet" text="People show here once their manager has sent the review." testid="cal-forms-empty" compact /></div> : (
          <ul className="space-y-2" data-testid="cal-forms">
            {d.forms.map((f) => (
              <li key={f.id} className="card p-3" data-testid={`cal-row-${f.id}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <Link to={`/performance/forms/${f.id}`} className="font-medium text-brand-700 hover:underline me-auto min-h-11 sm:min-h-0 inline-flex items-center">{f.employee?.name}</Link>
                  <RatingBadge value={f.final_rating ?? f.effective_rating} scale={d.scale} testid={`cal-rating-${f.id}`} />
                  <span className="text-xs text-slate-600">{f.potential ? `${POTENTIAL_LABEL[f.potential]} potential` : 'no potential set'}</span>
                  {f.can_calibrate && open !== f.id && (
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setOpen(f.id)} data-testid={`cal-move-${f.id}`}
                      aria-label={`Change the rating of ${f.employee?.name}`}>Change</button>
                  )}
                </div>
                <p className="text-xs text-slate-500">{f.employee?.department || 'No department'} · proposed {f.proposed_rating ?? '—'} ({labelOf(d.scale, f.proposed_rating)}){f.calibrated_rating != null ? ` · calibrated ${f.calibrated_rating}` : ''}</p>
                {open === f.id && <Calibrate f={f} scale={d.scale} onDone={() => setOpen(null)} />}
              </li>
            ))}
          </ul>
        )}
      </section>
      {d.changes.length > 0 && (
        <section className="card p-4" aria-labelledby="cal-changes-title">
          <h2 id="cal-changes-title" className="section-title">Changes (Audited)</h2>
          <ul className="space-y-1.5 text-sm" data-testid="cal-changes">
            {d.changes.map((x) => (
              <li key={x.id} className="break-words"><span className="tabular-nums">{x.from_rating ?? '—'} → {x.to_rating ?? '—'}</span>
                {x.from_potential !== x.to_potential && <span className="text-slate-600"> · potential {x.from_potential || '—'} → {x.to_potential || '—'}</span>}
                <span className="text-slate-600"> · {x.reason}</span> <span className="text-xs text-slate-500">({x.by}, {fmtDay(x.at)})</span></li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function ReviewCycle() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const meta = useQuery({ queryKey: ['perf-meta'], queryFn: () => api.get('/api/performance/meta').then((r) => r.data), staleTime: 600_000 })
  const isHr = !!meta.data?.is_hr
  const q = useQuery({ queryKey: ['perf-cycle', id], queryFn: () => api.get(`/api/performance/cycles/${id}`).then((r) => r.data), enabled: isHr })
  const c = q.data
  const tabs = isHr ? [['setup', 'Setup', Settings2], ['progress', 'Progress', BarChart3]] : []
  if (!isHr || (c && c.status !== 'draft')) tabs.push(['calibration', 'Calibration', Grid3x3])
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : (c && c.status !== 'draft' ? 'progress' : tabs[0]?.[0])
  if (meta.isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-4 max-w-5xl" data-testid="reviewcycle-page">
      <BackLink to="/performance?tab=cycles">Review Cycles</BackLink>
      {isHr && (q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the cycle" testId="cy-load-error" />
      ) : (
        <div className="flex flex-wrap items-start gap-2">
          <div className="me-auto min-w-0">
            <h1 className="page-title break-words" data-testid="cy-name">{c.name}</h1>
            <p className="page-subtitle">{fmtDay(c.period_start)} – {fmtDay(c.period_end)} · {c.template?.name}{c.worker_template ? ` + ${c.worker_template.name}` : ''} · {c.total} people</p>
          </div>
          <CycleStatus status={c.status} testid="cy-status" />
        </div>
      ))}
      {!isHr && <h1 className="page-title">Calibration</h1>}
      {tabs.length > 1 && (
        <div className="flex border-b border-slate-200 overflow-x-auto whitespace-nowrap scroll-thin" role="tablist" aria-label="Review cycle">
          {tabs.map(([key, label, Icon]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`cy-tab-${key}`}
              onClick={() => setParams({ tab: key }, { replace: true })}
              className={`px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap flex items-center gap-1.5 ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
              <Icon size={14} aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
      )}
      {tab === 'calibration' ? <Calibration cid={id} /> : c ? (tab === 'setup' ? <Setup c={c} /> : <Progress c={c} />) : null}
    </div>
  )
}
