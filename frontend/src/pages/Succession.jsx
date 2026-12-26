import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Crown, Plus, AlertTriangle, CheckCircle2, ArrowUp, ArrowDown, Pencil, Trash2, Archive, Lock, Search, X, ArrowLeft,
  ClipboardList, Loader2, UserRoundCheck, Gauge,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { Badge, ConfirmDialog, Field } from '../components/hiringCommon'
import { errProps, fmtDay, todayIso } from '../components/journeyCommon'
import { FileButton } from '../components/workforceCommon'
import { plural } from '../services/plural'

/* §74: succession planning (restricted). HR leadership: critical roles, slates, talent reviews, summary; a manager:
 * the roles they lead, where they propose successors. The 9-box of a review cycle is input only. */

const BASE = '/api/succession'
const READINESS = [['ready_now', 'Ready Now'], ['1_2_years', '1-2 Years'], ['3_plus_years', '3+ Years']]
const READY_TONE = { ready_now: 'green', '1_2_years': 'blue', '3_plus_years': 'slate' }
const LEVELS = [['high', 'High'], ['medium', 'Medium'], ['low', 'Low']]
const LEVEL_TONE = { high: 'red', medium: 'amber', low: 'slate' }
const GAP_LABELS = { vacant: 'Vacant', holder_leaving: 'Holder Leaving', successor_left: 'Successor Left',
  no_successor: 'No Successor', no_ready_now: 'None Ready Now', over_relied: 'Same Person on Many Slates',
  not_reviewed: 'Not Reviewed for a Year' }
const label = (list, k) => list.find(([x]) => x === k)?.[1] || k

function useRefresh() {
  const qc = useQueryClient()
  return () => ['succ-roles', 'succ-role', 'succ-summary', 'succ-reviews', 'succ-review', 'inbox', 'inbox-count']
    .forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
}

function useOptions(enabled = true) {
  return useQuery({ queryKey: ['succ-options'], queryFn: () => api.get(`${BASE}/options`).then((r) => r.data), enabled, staleTime: 300_000 })
}

const Readiness = ({ value }) => <Badge tone={READY_TONE[value] || 'slate'}>{label(READINESS, value)}</Badge>

function Restricted() {
  return (
    <p className="text-xs text-slate-600 flex items-start gap-1.5" data-testid="succ-restricted">
      <Lock size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
      Restricted: only HR leadership and the managers of these roles see succession plans. Nobody is told they are on a slate.
    </p>
  )
}

/* ─────────────────────────────────────────────────────────────── picking a person */

function PersonPicker({ id, value, onChange, error, disabled, placeholder = 'Type a name or code' }) {
  const [q, setQ] = useState('')
  const [debounced, setDebounced] = useState('')
  useEffect(() => { const t = setTimeout(() => setDebounced(q.trim()), 250); return () => clearTimeout(t) }, [q])
  const found = useQuery({
    queryKey: ['succ-people', debounced], enabled: debounced.length >= 2,
    queryFn: () => api.get(`${BASE}/people`, { params: { q: debounced } }).then((r) => r.data.people),
  })
  if (value) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 min-h-11 sm:min-h-0" data-testid={`${id}-chosen`}>
        <span className="me-auto min-w-0 text-sm [overflow-wrap:anywhere]"><bdi className="font-medium">{value.name}</bdi>
          {value.designation ? <span className="text-slate-500"> · {value.designation}</span> : null}</span>
        {!disabled && (
          <button type="button" className="btn-icon" onClick={() => onChange(null)} aria-label={`Change ${value.name}`} title="Change">
            <X size={16} aria-hidden="true" />
          </button>
        )}
      </div>
    )
  }
  return (
    <div>
      <div className="relative">
        <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-500" aria-hidden="true" />
        <input id={id} type="search" className="input ps-9 min-h-11 sm:min-h-0" value={q} onChange={(e) => setQ(e.target.value)} disabled={disabled}
          placeholder={placeholder} autoComplete="off" data-testid={id} {...errProps(id, error)} />
      </div>
      {debounced.length >= 2 && (
        <ul className="mt-1 max-h-56 overflow-auto rounded-lg border border-slate-200 divide-y divide-slate-100" aria-label="Matching people" data-testid={`${id}-results`}>
          {found.isLoading ? <li className="px-3 py-2 text-sm text-slate-500">Searching…</li>
            : !(found.data || []).length ? <li className="px-3 py-2 text-sm text-slate-500">Nobody found</li>
              : found.data.map((p) => (
                <li key={p.id}>
                  <button type="button" className="w-full text-start px-3 py-2 text-sm hover:bg-slate-50 min-h-11 sm:min-h-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-500/40"
                    onClick={() => { onChange(p); setQ('') }} data-testid={`${id}-pick-${p.id}`}>
                    <bdi className="font-medium">{p.name}</bdi>
                    <span className="text-slate-500"> · {[p.designation, p.department, p.site].filter(Boolean).join(' · ') || '—'}</span>
                  </button>
                </li>
              ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── a role: add or change */

function RoleDialog({ role, onClose }) {
  const refresh = useRefresh()
  const opts = useOptions()
  const [v, setV] = useState(() => ({
    entity_id: role?.entity_id ? String(role.entity_id) : '', title: role?.title || '', department_id: role?.department_id ? String(role.department_id) : '',
    location_id: role?.location_id ? String(role.location_id) : '', why: role?.why || '', impact: role?.impact || 'high',
    risk: role?.risk || 'medium', risk_note: role?.risk_note || '',
  }))
  const [holder, setHolder] = useState(role?.holder?.id ? role.holder : null)
  const [owner, setOwner] = useState(role?.owner_id ? { id: role.owner_id, name: role.owner } : null)
  const [errs, setErrs] = useState({})
  const ents = opts.data?.entities || []
  useEffect(() => { if (!v.entity_id && ents.length === 1) setV((x) => ({ ...x, entity_id: String(ents[0].id) })) }, [ents.length]) // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: (body) => (role ? api.put(`${BASE}/roles/${role.id}`, body) : api.post(`${BASE}/roles`, body)).then((r) => r.data),
    onSuccess: (r) => { toast.success(role ? 'Role saved' : `${r.title} added`); refresh(); onClose(r) },
    onError: (e) => { setErrs(fieldErrors(e)); toast.error(errorText(e, 'Could not save the role')) },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = {}
    if (!v.entity_id) local.entity_id = 'Choose the company'
    if (v.title.trim().length < 2) local.title = 'The job title of the role'
    if (v.risk === 'high' && !v.risk_note.trim()) local.risk_note = 'Say why the risk of loss is high'
    if (Object.keys(local).length) { setErrs(local); document.getElementById(`role-${Object.keys(local)[0]}`)?.focus(); return }
    save.mutate({
      entity_id: Number(v.entity_id), title: v.title.trim(), department_id: v.department_id ? Number(v.department_id) : null,
      location_id: v.location_id ? Number(v.location_id) : null, holder_id: holder?.id || null, owner_id: owner?.id || null,
      why: v.why.trim() || null, impact: v.impact, risk: v.risk, risk_note: v.risk_note.trim() || null,
    })
  }
  const busy = save.isPending
  const sites = (opts.data?.sites || []).filter((s) => !v.entity_id || !s.entity_id || String(s.entity_id) === v.entity_id)
  return (
    <Modal title={role ? 'Change the Role' : 'Add a Critical Role'} onClose={() => onClose(null)} testid="succ-role-dialog" size="lg">
      {opts.isLoading ? <LoadingSpinner /> : opts.isError ? <LoadError compact error={opts.error} onRetry={opts.refetch} retrying={opts.isFetching} /> : (
        <form onSubmit={submit} noValidate className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="role-entity_id" label="Company" required error={errs.entity_id}>
              <select id="role-entity_id" className="input min-h-11 sm:min-h-0" value={v.entity_id} onChange={set('entity_id')} disabled={busy} data-testid="succ-role-entity" {...errProps('role-entity_id', errs.entity_id)}>
                <option value="">Choose…</option>
                {ents.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </select>
            </Field>
            <Field id="role-title" label="Job Title" required error={errs.title}>
              <input id="role-title" className="input min-h-11 sm:min-h-0" value={v.title} onChange={set('title')} maxLength={100} disabled={busy}
                placeholder="e.g. Plant Head" data-testid="succ-role-title" {...errProps('role-title', errs.title)} />
            </Field>
            <Field id="role-department_id" label="Department" error={errs.department_id}>
              <select id="role-department_id" className="input min-h-11 sm:min-h-0" value={v.department_id} onChange={set('department_id')} disabled={busy} data-testid="succ-role-department">
                <option value="">None</option>
                {(opts.data?.departments || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </Field>
            <Field id="role-location_id" label="Site" hint="optional" error={errs.location_id}>
              <select id="role-location_id" className="input min-h-11 sm:min-h-0" value={v.location_id} onChange={set('location_id')} disabled={busy}>
                <option value="">Any site</option>
                {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </Field>
          </div>
          <Field id="role-holder" label="Holder" hint="leave empty when vacant" error={errs.holder_id}>
            <PersonPicker id="role-holder" value={holder} onChange={setHolder} error={errs.holder_id} disabled={busy} />
          </Field>
          <Field id="role-why" label="Why It Is Critical" error={errs.why}>
            <textarea id="role-why" className="input" rows={2} maxLength={500} value={v.why} onChange={set('why')} disabled={busy} />
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="role-impact" label="Impact of Loss" required>
              <select id="role-impact" className="input min-h-11 sm:min-h-0" value={v.impact} onChange={set('impact')} disabled={busy}>
                {LEVELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </Field>
            <Field id="role-risk" label="Risk of Loss" required>
              <select id="role-risk" className="input min-h-11 sm:min-h-0" value={v.risk} onChange={set('risk')} disabled={busy} data-testid="succ-role-risk">
                {LEVELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </Field>
          </div>
          <Field id="role-risk_note" label="Why This Risk" required={v.risk === 'high'} error={errs.risk_note}>
            <textarea id="role-risk_note" className="input" rows={2} maxLength={300} value={v.risk_note} onChange={set('risk_note')} disabled={busy}
              placeholder="Your judgement, e.g. a competitor approached them" {...errProps('role-risk_note', errs.risk_note)} />
          </Field>
          <Field id="role-owner" label="Review Owner" hint="optional">
            <PersonPicker id="role-owner" value={owner} onChange={setOwner} disabled={busy} />
          </Field>
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary justify-center min-h-11 sm:min-h-0" onClick={() => onClose(null)} disabled={busy}>Cancel</button>
            <button type="submit" className="btn-primary justify-center min-h-11 sm:min-h-0" disabled={busy} data-testid="succ-role-save">
              {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{busy ? 'Saving…' : role ? 'Save' : 'Add Role'}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── a successor: add, propose, change */

function SuccessorDialog({ role, proposing, onClose }) {
  const refresh = useRefresh()
  const [person, setPerson] = useState(null)
  const [readiness, setReadiness] = useState('')
  const [note, setNote] = useState('')
  const [dev, setDev] = useState('')
  const [errs, setErrs] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`${BASE}/roles/${role.id}/successors`, { employee_id: person?.id, readiness, note: note.trim() || null,
      development: dev.trim() || null }).then((r) => r.data),
    onSuccess: () => { toast.success(proposing ? 'Proposal sent to HR' : `${person.name} added to the slate`); refresh(); onClose() },
    onError: (e) => { setErrs(fieldErrors(e)); toast.error(errorText(e, 'Could not add them')) },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = {}
    if (!person) local.employee_id = 'Choose a person'
    if (!readiness) local.readiness = 'How ready are they?'
    if (proposing && note.trim().length < 5) local.note = 'Say why you propose them'
    if (Object.keys(local).length) { setErrs(local); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <Modal title={proposing ? 'Propose a Successor' : 'Add a Successor'} subtitle={role.title} onClose={onClose} testid="succ-successor-dialog">
      <form onSubmit={submit} noValidate className="space-y-4">
        <Field id="succ-person" label="Person" required error={errs.employee_id}>
          <PersonPicker id="succ-person" value={person} onChange={(p) => { setPerson(p); setErrs((x) => ({ ...x, employee_id: '' })) }} error={errs.employee_id} disabled={busy} />
        </Field>
        <fieldset>
          <legend className="label label-req">Readiness</legend>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-describedby={errs.readiness ? 'succ-readiness-error' : undefined}>
            {READINESS.map(([k, l]) => (
              <label key={k} className={`chip cursor-pointer min-h-11 sm:min-h-0 ${readiness === k ? 'bg-brand-50 text-brand-700 ring-1 ring-brand-600/30' : 'bg-slate-100 text-slate-700'}`}>
                <input type="radio" name="succ-readiness" value={k} checked={readiness === k} onChange={() => { setReadiness(k); setErrs((x) => ({ ...x, readiness: '' })) }}
                  className="accent-brand-600" disabled={busy} data-testid={`succ-readiness-${k}`} /> {l}
              </label>
            ))}
          </div>
          {errs.readiness && <p id="succ-readiness-error" className="field-error" role="alert">{errs.readiness}</p>}
          <p className="text-xs text-slate-500 mt-1">Your judgement of their readiness. Age, gender and other personal details play no part.</p>
        </fieldset>
        <Field id="succ-note" label={proposing ? 'Why You Propose Them' : 'Note'} required={proposing} error={errs.note}>
          <textarea id="succ-note" className="input" rows={2} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErrs((x) => ({ ...x, note: '' })) }}
            disabled={busy} data-testid="succ-note" {...errProps('succ-note', errs.note)} />
        </Field>
        {!proposing && (
          <Field id="succ-dev" label="Development Needs" hint="optional">
            <textarea id="succ-dev" className="input" rows={2} maxLength={1000} value={dev} onChange={(e) => setDev(e.target.value)} disabled={busy}
              placeholder="e.g. lead a budget cycle, a stint at the second plant" />
          </Field>
        )}
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary justify-center min-h-11 sm:min-h-0" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary justify-center min-h-11 sm:min-h-0" disabled={busy} data-testid="succ-successor-save">
            {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{busy ? 'Saving…' : proposing ? 'Send to HR' : 'Add'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

// readiness (with a note), accept (readiness), decline / remove (a note)
function NoteDialog({ title, subtitle, withReadiness, current, noteLabel, noteRequired = true, confirmLabel, danger, onSave, onClose, testid }) {
  const [readiness, setReadiness] = useState(current || '')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => onSave({ readiness, note: note.trim() }),
    onError: (e) => { setErr(Object.values(fieldErrors(e))[0] || ''); toast.error(errorText(e, 'Could not save it')) },
  })
  const submit = (e) => {
    e.preventDefault()
    if (noteRequired && note.trim().length < 5) { setErr('Say why (at least 5 characters)'); return }
    save.mutate()
  }
  return (
    <Modal title={title} subtitle={subtitle} onClose={onClose} testid={testid}>
      <form onSubmit={submit} noValidate className="space-y-4">
        {withReadiness && (
          <Field id="nd-readiness" label="Readiness" required>
            <select id="nd-readiness" className="input min-h-11 sm:min-h-0" value={readiness} onChange={(e) => setReadiness(e.target.value)} data-testid={`${testid}-readiness`}>
              {READINESS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        )}
        <Field id="nd-note" label={noteLabel} required={noteRequired} error={err}>
          <textarea id="nd-note" className="input" rows={3} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErr('') }}
            data-testid={`${testid}-note`} {...errProps('nd-note', err)} />
        </Field>
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary justify-center min-h-11 sm:min-h-0" onClick={onClose} disabled={save.isPending}>Cancel</button>
          <button type="submit" className={`${danger ? 'btn bg-red-600 text-white hover:bg-red-700' : 'btn-primary'} justify-center min-h-11 sm:min-h-0`}
            disabled={save.isPending} data-testid={`${testid}-ok`}>
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{confirmLabel}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── the slate */

function Gaps({ gaps, testid }) {
  if (!gaps.length) {
    return <p className="text-sm text-emerald-700 flex items-center gap-1.5" data-testid={testid}><CheckCircle2 size={15} aria-hidden="true" /> No gaps</p>
  }
  return (
    <ul className="space-y-1" data-testid={testid} aria-label="Gaps">
      {gaps.map((g, i) => (
        <li key={i} className="text-sm text-amber-900 flex items-start gap-1.5">
          <AlertTriangle size={15} className="mt-0.5 shrink-0 text-amber-700" aria-hidden="true" />
          <span><span className="font-medium">{GAP_LABELS[g.code] || g.code}:</span> {g.text}</span>
        </li>
      ))}
    </ul>
  )
}

function SuccessorRow({ s, i, count, manage, onAsk }) {
  const refresh = useRefresh()
  const move = useMutation({
    mutationFn: (way) => api.put(`${BASE}/successors/${s.id}`, { move: way }).then((r) => r.data),
    onSuccess: refresh, onError: (e) => toast.error(errorText(e, 'Could not move them')),
  })
  const e = s.employee || {}
  return (
    <li className="py-3 flex flex-wrap items-start gap-3" data-testid={`succ-successor-${s.id}`}>
      <span className="w-7 h-7 shrink-0 rounded-full bg-slate-100 text-slate-700 text-sm font-semibold inline-flex items-center justify-center" aria-hidden="true">{i + 1}</span>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="flex flex-wrap items-center gap-2">
          <bdi className={`font-medium [overflow-wrap:anywhere] ${s.flag ? 'text-slate-500 line-through' : 'text-slate-900'}`}>{e.name}</bdi>
          <Readiness value={s.readiness} />
          {s.flag && <Badge tone="amber" testid={`succ-flag-${s.id}`}>{s.flag}</Badge>}
        </p>
        {!e.outside && <p className="text-xs text-slate-500">{[e.designation, e.department, e.site].filter(Boolean).join(' · ') || '—'}</p>}
        {s.development && <p className="text-xs text-slate-700 break-words">Development: {s.development}</p>}
        <p className="text-xs text-slate-500">{s.proposed_by ? `Named by ${s.proposed_by}` : ''}{s.proposed_at ? ` on ${fmtDay(s.proposed_at)}` : ''}</p>
      </div>
      {manage && (
        <div className="flex flex-wrap gap-1">
          <button type="button" className="btn-icon" disabled={i === 0 || move.isPending} onClick={() => move.mutate('up')}
            aria-label={`Move ${e.name} up`} title="Move Up"><ArrowUp size={16} aria-hidden="true" /></button>
          <button type="button" className="btn-icon" disabled={i === count - 1 || move.isPending} onClick={() => move.mutate('down')}
            aria-label={`Move ${e.name} down`} title="Move Down"><ArrowDown size={16} aria-hidden="true" /></button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => onAsk({ kind: 'readiness', s })} data-testid={`succ-readiness-btn-${s.id}`}>
            <Gauge size={15} aria-hidden="true" /> Readiness
          </button>
          <button type="button" className="btn-icon text-red-700" onClick={() => onAsk({ kind: 'remove', s })} aria-label={`Remove ${e.name} from the slate`} title="Remove"
            data-testid={`succ-remove-${s.id}`}><Trash2 size={16} aria-hidden="true" /></button>
        </div>
      )}
    </li>
  )
}

function RolePage({ id }) {
  const navigate = useNavigate()
  const refresh = useRefresh()
  const q = useQuery({ queryKey: ['succ-role', id], queryFn: () => api.get(`${BASE}/roles/${id}`).then((r) => r.data), retry: false })
  const [dialog, setDialog] = useState(null)
  const act = async (fn, okText) => {
    await fn()
    toast.success(okText)
    refresh()
    setDialog(null)
  }
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not open the role" testId="succ-role-error" />
  const r = q.data
  const manage = r.can.manage
  const holder = r.holder
  return (
    <div className="space-y-4 max-w-4xl" data-testid="succ-role-page">
      <Link to="/succession" className="text-sm text-brand-700 hover:underline inline-flex items-center gap-1 min-h-11 sm:min-h-0">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Succession
      </Link>
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]">
            <Crown size={22} className="text-brand-600" aria-hidden="true" /> {r.title}
            {r.status === 'retired' && <Badge>Retired</Badge>}
          </h1>
          <p className="page-subtitle">{[r.entity, r.department, r.site].filter(Boolean).join(' · ')}</p>
        </div>
        {manage && r.status === 'active' && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDialog({ kind: 'edit' })} data-testid="succ-role-edit"><Pencil size={15} aria-hidden="true" /> Change</button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDialog({ kind: 'retire' })} data-testid="succ-role-retire"><Archive size={15} aria-hidden="true" /> Retire</button>
          </div>
        )}
      </div>
      <Restricted />
      <div className="grid gap-4 md:grid-cols-2">
        <section className="card p-4 space-y-2" aria-labelledby="succ-holder-title" data-testid="succ-holder">
          <h2 id="succ-holder-title" className="section-title">Holder</h2>
          {holder ? (
            <>
              <p className="font-medium text-slate-900"><bdi>{holder.name}</bdi></p>
              {!holder.outside && <p className="text-sm text-slate-600">{[holder.designation, holder.department].filter(Boolean).join(' · ')}</p>}
              {r.holder_facts.map((f) => <Badge key={f} tone="amber" className="me-1">{f}</Badge>)}
            </>
          ) : <p className="text-sm text-slate-600">Vacant</p>}
          <dl className="grid grid-cols-2 gap-2 pt-2 text-sm">
            <div><dt className="text-xs text-slate-500">Impact of loss</dt><dd><Badge tone={LEVEL_TONE[r.impact]}>{label(LEVELS, r.impact)}</Badge></dd></div>
            <div><dt className="text-xs text-slate-500">Risk of loss</dt><dd><Badge tone={LEVEL_TONE[r.risk]}>{label(LEVELS, r.risk)}</Badge></dd></div>
          </dl>
          {r.risk_note && <p className="text-xs text-slate-600 break-words">Risk: {r.risk_note}</p>}
          {r.why && <p className="text-xs text-slate-600 break-words">Why critical: {r.why}</p>}
          {r.owner && <p className="text-xs text-slate-500">Review owner: {r.owner}</p>}
        </section>
        <section className="card p-4 space-y-2" aria-labelledby="succ-gaps-title">
          <h2 id="succ-gaps-title" className="section-title">Gaps</h2>
          <Gaps gaps={r.gaps} testid="succ-gaps" />
          {r.reviewed_at && <p className="text-xs text-slate-500">Last talent review: {fmtDay(r.reviewed_at)}</p>}
        </section>
      </div>
      <section className="card p-4 space-y-2" aria-labelledby="succ-slate-title" data-testid="succ-slate">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="succ-slate-title" className="section-title me-auto">Successors</h2>
          {r.status === 'active' && (manage || r.can.propose) && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setDialog({ kind: 'add' })} data-testid="succ-add">
              <Plus size={15} aria-hidden="true" /> {manage ? 'Add Successor' : 'Propose Successor'}
            </button>
          )}
        </div>
        {!r.successors.length ? (
          <EmptyState compact icon={UserRoundCheck} title="No Successor Yet" text={manage ? 'Name the people who could step into this role.' : 'Propose someone who could step into this role; HR decides.'} testid="succ-slate-empty" />
        ) : (
          <ol className="divide-y divide-slate-100">
            {r.successors.map((s, i) => <SuccessorRow key={s.id} s={s} i={i} count={r.successors.length} manage={manage} onAsk={setDialog} />)}
          </ol>
        )}
      </section>
      {r.proposals.length > 0 && (
        <section className="card p-4 space-y-2" aria-labelledby="succ-prop-title" data-testid="succ-proposals">
          <h2 id="succ-prop-title" className="section-title">Proposed by Managers</h2>
          <ul className="divide-y divide-slate-100">
            {r.proposals.map((s) => (
              <li key={s.id} className="py-3 flex flex-wrap items-start gap-3" data-testid={`succ-proposal-${s.id}`}>
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="flex flex-wrap items-center gap-2"><bdi className="font-medium text-slate-900">{s.employee?.name}</bdi><Readiness value={s.readiness} /></p>
                  <p className="text-xs text-slate-500">{s.proposed_by ? `By ${s.proposed_by}` : ''}{s.proposed_at ? ` on ${fmtDay(s.proposed_at)}` : ''}</p>
                  {s.decision_note && <p className="text-xs text-slate-700 break-words">Why: {s.decision_note}</p>}
                </div>
                {manage ? (
                  <div className="grid grid-cols-2 sm:flex gap-2">
                    <button type="button" className="btn-secondary text-red-700 justify-center min-h-11 sm:min-h-0" onClick={() => setDialog({ kind: 'decline', s })} data-testid={`succ-decline-${s.id}`}>Decline</button>
                    <button type="button" className="btn-primary justify-center min-h-11 sm:min-h-0" onClick={() => setDialog({ kind: 'accept', s })} data-testid={`succ-accept-${s.id}`}>Accept</button>
                  </div>
                ) : <Badge tone="amber">Waiting for HR</Badge>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {dialog?.kind === 'edit' && <RoleDialog role={r} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'add' && <SuccessorDialog role={r} proposing={!manage} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'readiness' && (
        <NoteDialog title="Change Readiness" subtitle={dialog.s.employee?.name} withReadiness current={dialog.s.readiness} noteLabel="Why It Changes"
          confirmLabel="Save" testid="succ-readiness-dialog" onClose={() => setDialog(null)}
          onSave={(x) => act(() => api.put(`${BASE}/successors/${dialog.s.id}`, { readiness: x.readiness, note: x.note }), 'Readiness saved')} />
      )}
      {dialog?.kind === 'accept' && (
        <NoteDialog title="Accept the Proposal" subtitle={dialog.s.employee?.name} withReadiness current={dialog.s.readiness} noteLabel="Note" noteRequired={false}
          confirmLabel="Accept" testid="succ-accept-dialog" onClose={() => setDialog(null)}
          onSave={(x) => act(() => api.post(`${BASE}/successors/${dialog.s.id}/accept`, { readiness: x.readiness, note: x.note || null }), 'Added to the slate')} />
      )}
      {dialog?.kind === 'decline' && (
        <NoteDialog title="Decline the Proposal" subtitle={dialog.s.employee?.name} noteLabel="Why (the manager sees it)" confirmLabel="Decline" danger
          testid="succ-decline-dialog" onClose={() => setDialog(null)}
          onSave={(x) => act(() => api.post(`${BASE}/successors/${dialog.s.id}/decline`, { note: x.note }), 'Declined')} />
      )}
      {dialog?.kind === 'remove' && (
        <NoteDialog title="Remove From the Slate" subtitle={dialog.s.employee?.name} noteLabel="Why They Leave the Slate" confirmLabel="Remove" danger
          testid="succ-remove-dialog" onClose={() => setDialog(null)}
          onSave={(x) => act(() => api.post(`${BASE}/successors/${dialog.s.id}/remove`, { reason: x.note }), 'Removed from the slate')} />
      )}
      {dialog?.kind === 'retire' && (
        <NoteDialog title="Retire the Role" subtitle={`${r.title}: it stays in the history`} noteLabel="Why It Is No Longer Critical" confirmLabel="Retire" danger
          testid="succ-retire-dialog" onClose={() => setDialog(null)}
          onSave={(x) => act(() => api.post(`${BASE}/roles/${r.id}/retire`, { reason: x.note }), 'Role retired').then(() => navigate('/succession'))} />
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the lists */

function RoleCard({ r }) {
  const ready = r.successors.filter((s) => s.readiness === 'ready_now' && !s.flag).length
  return (
    <li>
      <Link to={`/succession/roles/${r.id}`} className="card p-4 block hover:border-brand-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40"
        data-testid={`succ-role-${r.id}`}>
        <div className="flex flex-wrap items-start gap-2">
          <div className="min-w-0 me-auto">
            <p className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{r.title}</p>
            <p className="text-xs text-slate-500">{[r.entity, r.department, r.site].filter(Boolean).join(' · ')}</p>
          </div>
          <Badge tone={LEVEL_TONE[r.risk]}>Risk: {label(LEVELS, r.risk)}</Badge>
        </div>
        <p className="mt-2 text-sm text-slate-700">{r.holder ? <bdi>{r.holder.name}</bdi> : <span className="text-slate-500">Vacant</span>}</p>
        <p className="text-xs text-slate-600 mt-1">{plural(r.successors.length, 'successor')} · {ready} ready now
          {r.proposals.length ? ` · ${plural(r.proposals.length, 'proposal')}` : ''}</p>
        {r.gaps.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1">
            {r.gaps.slice(0, 3).map((g, i) => <Badge key={i} tone="amber">{GAP_LABELS[g.code] || g.code}</Badge>)}
            {r.gaps.length > 3 && <Badge>+{r.gaps.length - 3}</Badge>}
          </div>
        )}
      </Link>
    </li>
  )
}

function RolesList() {
  const [retired, setRetired] = useState(false)
  const [adding, setAdding] = useState(false)
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['succ-roles', retired], queryFn: () => api.get(`${BASE}/roles`, { params: { status: retired ? 'retired' : 'active' } }).then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the roles" testId="succ-roles-error" />
  const d = q.data
  const lead = d.as === 'lead'
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {lead && (
          <label className="inline-flex items-center gap-2 text-sm text-slate-700 me-auto min-h-11 sm:min-h-0">
            <input type="checkbox" checked={retired} onChange={(e) => setRetired(e.target.checked)} className="accent-brand-600" data-testid="succ-show-retired" /> Show retired roles
          </label>
        )}
        {d.can_manage && !retired && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 ms-auto" onClick={() => setAdding(true)} data-testid="succ-new-role">
            <Plus size={15} aria-hidden="true" /> Add Role
          </button>
        )}
      </div>
      {!d.roles.length ? (
        <div className="card">
          <EmptyState icon={Crown} testid="succ-roles-empty"
            title={retired ? 'No Retired Roles' : lead ? 'No Critical Roles Yet' : 'No Roles You Lead'}
            text={lead ? 'Mark the posts that must never stay empty, then name their successors.' : 'Critical roles in your departments, or held by your team, show here.'}
            action={d.can_manage && !retired ? <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> Add Role</button> : null} />
        </div>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2" data-testid="succ-roles">{d.roles.map((r) => <RoleCard key={r.id} r={r} />)}</ul>
      )}
      {adding && <RoleDialog onClose={(r) => { setAdding(false); if (r) navigate(`/succession/roles/${r.id}`) }} />}
    </div>
  )
}

function Summary() {
  const q = useQuery({ queryKey: ['succ-summary'], queryFn: () => api.get(`${BASE}/summary`).then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the summary" />
  const d = q.data
  const stats = [['Critical roles', d.roles], ['With a successor', d.with_successor], ['With one ready now', d.with_ready_now],
    ['Coverage', d.coverage_pct == null ? '—' : `${d.coverage_pct}%`]]
  return (
    <div className="space-y-4" data-testid="succ-summary">
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        {stats.map(([l, n]) => (
          <div key={l} className="card p-4"><p className="text-2xl font-semibold text-slate-900 tabular-nums">{n}</p><p className="text-sm text-slate-600">{l}</p></div>
        ))}
      </div>
      <section className="card p-4 space-y-2" aria-labelledby="succ-gapsum-title">
        <h2 id="succ-gapsum-title" className="section-title">Gaps</h2>
        {!Object.keys(d.gaps).length ? <p className="text-sm text-emerald-700">No gaps on any role.</p> : (
          <ul className="divide-y divide-slate-100 text-sm">
            {Object.entries(d.gaps).sort((a, b) => b[1] - a[1]).map(([k, n]) => (
              <li key={k} className="py-2 flex items-center gap-3"><span className="me-auto">{GAP_LABELS[k] || k}</span><span className="tabular-nums font-medium">{plural(n, 'role')}</span></li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── talent reviews */

function ReviewDialog({ onClose }) {
  const opts = useOptions()
  const [v, setV] = useState({ name: '', held_on: todayIso(), entity_id: '', cycle: '', notes: '' })
  const [depts, setDepts] = useState([])
  const [errs, setErrs] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`${BASE}/reviews`, {
      name: v.name.trim(), held_on: v.held_on, entity_id: v.entity_id ? Number(v.entity_id) : null, department_ids: depts,
      review_cycle_id: v.cycle ? Number(v.cycle) : null, notes: v.notes.trim() || null,
    }).then((r) => r.data),
    onSuccess: (r) => { toast.success('Talent review ready'); onClose(r) },
    onError: (e) => { setErrs(fieldErrors(e)); toast.error(errorText(e, 'Could not start the review')) },
  })
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })) }
  const submit = (e) => {
    e.preventDefault()
    if (v.name.trim().length < 3) { setErrs({ name: 'Name the review' }); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <Modal title="New Talent Review" onClose={() => onClose(null)} testid="succ-review-dialog" size="lg">
      {opts.isLoading ? <LoadingSpinner /> : opts.isError ? <LoadError compact error={opts.error} onRetry={opts.refetch} retrying={opts.isFetching} /> : (
        <form onSubmit={submit} noValidate className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="rv-name" label="Name" required error={errs.name}>
              <input id="rv-name" className="input min-h-11 sm:min-h-0" value={v.name} onChange={set('name')} maxLength={120} disabled={busy}
                placeholder="e.g. Plant leadership, H2" data-testid="succ-review-name" {...errProps('rv-name', errs.name)} />
            </Field>
            <Field id="rv-held" label="Held On" required>
              <input id="rv-held" type="date" className="input min-h-11 sm:min-h-0" value={v.held_on} onChange={set('held_on')} disabled={busy} />
            </Field>
            <Field id="rv-entity" label="Company" error={errs.entity_id}>
              <select id="rv-entity" className="input min-h-11 sm:min-h-0" value={v.entity_id} onChange={set('entity_id')} disabled={busy}>
                <option value="">All companies</option>
                {(opts.data.entities || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            </Field>
            <Field id="rv-cycle" label="9-Box From" hint="input only">
              <select id="rv-cycle" className="input min-h-11 sm:min-h-0" value={v.cycle} onChange={set('cycle')} disabled={busy}>
                <option value="">The latest released cycle</option>
                {(opts.data.cycles || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </Field>
          </div>
          <fieldset>
            <legend className="label">Departments <span className="font-normal text-slate-500">(none ticked: all)</span></legend>
            <div className="flex flex-wrap gap-2 max-h-40 overflow-auto">
              {(opts.data.departments || []).map((d) => (
                <label key={d.id} className="chip bg-slate-100 text-slate-700 cursor-pointer min-h-11 sm:min-h-0">
                  <input type="checkbox" className="accent-brand-600" checked={depts.includes(d.id)} disabled={busy}
                    onChange={(e) => setDepts((x) => (e.target.checked ? [...x, d.id] : x.filter((i) => i !== d.id)))} /> {d.name}
                </label>
              ))}
            </div>
          </fieldset>
          {errs.role_ids && <p className="field-error" role="alert">{errs.role_ids}</p>}
          <Field id="rv-notes" label="Notes" hint="optional">
            <textarea id="rv-notes" className="input" rows={2} value={v.notes} onChange={set('notes')} disabled={busy} />
          </Field>
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary justify-center min-h-11 sm:min-h-0" onClick={() => onClose(null)} disabled={busy}>Cancel</button>
            <button type="submit" className="btn-primary justify-center min-h-11 sm:min-h-0" disabled={busy} data-testid="succ-review-save">
              {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{busy ? 'Starting…' : 'Start Review'}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

function ReviewsList({ canManage }) {
  const navigate = useNavigate()
  const [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['succ-reviews'], queryFn: () => api.get(`${BASE}/reviews`).then((r) => r.data.reviews) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the reviews" />
  return (
    <div className="space-y-3">
      {canManage && (
        <div className="flex justify-end">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setAdding(true)} data-testid="succ-new-review"><Plus size={15} aria-hidden="true" /> New Review</button>
        </div>
      )}
      {!q.data.length ? (
        <div className="card"><EmptyState icon={ClipboardList} title="No Talent Reviews Yet" text="A review goes through the critical roles with the latest 9-box beside each person, as input." testid="succ-reviews-empty" /></div>
      ) : (
        <ul className="space-y-2" data-testid="succ-reviews">
          {q.data.map((rv) => (
            <li key={rv.id}>
              <Link to={`/succession/reviews/${rv.id}`} className="card p-4 flex flex-wrap items-center gap-2 hover:border-brand-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" data-testid={`succ-review-${rv.id}`}>
                <span className="font-medium text-slate-900 me-auto [overflow-wrap:anywhere]">{rv.name}</span>
                <span className="text-xs text-slate-600">{fmtDay(rv.held_on)} · {plural(rv.roles, 'role')} · {plural(rv.decisions, 'decision')}</span>
                <Badge tone={rv.status === 'open' ? 'brand' : 'slate'}>{rv.status === 'open' ? 'Open' : 'Closed'}</Badge>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {adding && <ReviewDialog onClose={(r) => { setAdding(false); if (r) navigate(`/succession/reviews/${r.id}`) }} />}
    </div>
  )
}

const InputChip = ({ box, testid }) => (box ? (
  <span className="chip bg-slate-50 text-slate-700 ring-1 ring-slate-300" data-testid={testid} title={`From ${box.cycle}: input only`}>
    Input: {box.label} <span className="text-slate-500">({box.cycle})</span>
  </span>
) : <span className="text-xs text-slate-500" data-testid={testid}>No 9-box</span>)

function DecisionDialog({ review, role, kind, s, onClose }) {
  const refresh = useRefresh()
  const [person, setPerson] = useState(null)
  const [to, setTo] = useState(kind === 'readiness' ? s?.readiness : kind === 'risk' ? role.risk : '')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const titles = { readiness: 'Decide Readiness', added: 'Add a Successor', removed: 'Remove From the Slate', risk: 'Risk of Loss', note: 'Note' }
  const save = useMutation({
    mutationFn: () => api.post(`${BASE}/reviews/${review.id}/decisions`, {
      role_id: role.id, kind, successor_id: s?.id || null, employee_id: person?.id || null, to: to || null, note: note.trim() || null,
    }).then((r) => r.data),
    onSuccess: () => { toast.success('Decision recorded'); refresh(); onClose() },
    onError: (e) => { setErr(Object.values(fieldErrors(e))[0] || ''); toast.error(errorText(e, 'Could not record it')) },
  })
  const submit = (e) => {
    e.preventDefault()
    if (kind === 'added' && (!person || !to)) { setErr('Choose the person and their readiness'); return }
    if (['removed', 'note'].includes(kind) && note.trim().length < 5) { setErr('Write the decision (at least 5 characters)'); return }
    save.mutate()
  }
  return (
    <Modal title={titles[kind]} subtitle={s?.employee?.name ? `${role.title}: ${s.employee.name}` : role.title} onClose={onClose} testid="succ-decision-dialog">
      <form onSubmit={submit} noValidate className="space-y-4">
        {kind === 'added' && (
          <Field id="dd-person" label="Person" required><PersonPicker id="dd-person" value={person} onChange={setPerson} /></Field>
        )}
        {['readiness', 'added'].includes(kind) && (
          <Field id="dd-to" label="Readiness" required>
            <select id="dd-to" className="input min-h-11 sm:min-h-0" value={to} onChange={(e) => setTo(e.target.value)} data-testid="succ-decision-to">
              <option value="">Choose…</option>
              {READINESS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        )}
        {kind === 'risk' && (
          <Field id="dd-risk" label="Risk of Loss" required>
            <select id="dd-risk" className="input min-h-11 sm:min-h-0" value={to} onChange={(e) => setTo(e.target.value)}>
              {LEVELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        )}
        <Field id="dd-note" label="What Was Decided and Why" required={['removed', 'note'].includes(kind)} error={err}>
          <textarea id="dd-note" className="input" rows={3} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErr('') }}
            data-testid="succ-decision-note" {...errProps('dd-note', err)} />
        </Field>
        <p className="text-xs text-slate-500">The decision is yours: the 9-box beside each person is only input.</p>
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary justify-center min-h-11 sm:min-h-0" onClick={onClose} disabled={save.isPending}>Cancel</button>
          <button type="submit" className="btn-primary justify-center min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="succ-decision-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}Record
          </button>
        </div>
      </form>
    </Modal>
  )
}

function ReviewPage({ id }) {
  const refresh = useRefresh()
  const { can } = useAuth()
  const q = useQuery({ queryKey: ['succ-review', id], queryFn: () => api.get(`${BASE}/reviews/${id}`).then((r) => r.data), retry: false })
  const [dialog, setDialog] = useState(null)
  const [closing, setClosing] = useState(false)
  const close = useMutation({
    mutationFn: () => api.post(`${BASE}/reviews/${id}/close`).then((r) => r.data),
    onSuccess: () => { toast.success('Review closed'); refresh(); setClosing(false) },
    onError: (e) => toast.error(errorText(e, 'Could not close it')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not open the review" testId="succ-review-error" />
  const rv = q.data
  const decide = rv.can_decide
  const titles = Object.fromEntries(rv.roles.map((r) => [r.id, r.title]))
  const download = !can('hr.custom') || can('switch.download')
  return (
    <div className="space-y-4 max-w-5xl" data-testid="succ-review-page">
      <Link to="/succession?tab=reviews" className="text-sm text-brand-700 hover:underline inline-flex items-center gap-1 min-h-11 sm:min-h-0">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Talent Reviews
      </Link>
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]"><ClipboardList size={22} className="text-brand-600" aria-hidden="true" /> {rv.name}
            <Badge tone={rv.status === 'open' ? 'brand' : 'slate'}>{rv.status === 'open' ? 'Open' : 'Closed'}</Badge></h1>
          <p className="page-subtitle">{fmtDay(rv.held_on)}{rv.entity ? ` · ${rv.entity}` : ''}{rv.departments.length ? ` · ${rv.departments.filter(Boolean).join(', ')}` : ''}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {download && <FileButton url={`${BASE}/reviews/${rv.id}/minutes.xlsx`} name="talent-review.xlsx" label="Minutes" testid="succ-minutes" />}
          {decide && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setClosing(true)} data-testid="succ-review-close">Close Review</button>}
        </div>
      </div>
      <p className="text-sm text-slate-700 flex items-start gap-1.5" data-testid="succ-input-note">
        <AlertTriangle size={15} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
        {rv.input_shown ? `Beside each person: the 9-box${rv.cycle ? ` from ${rv.cycle.name}` : ''}, as input only. Readiness is what you decide here.`
          : rv.input_note}
      </p>
      <Restricted />
      <ul className="space-y-3">
        {rv.roles.map((r) => (
          <li key={r.id} className="card p-4 space-y-3" data-testid={`succ-review-role-${r.id}`}>
            <div className="flex flex-wrap items-start gap-2">
              <div className="min-w-0 me-auto">
                <Link to={`/succession/roles/${r.id}`} className="font-semibold text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]">{r.title}</Link>
                <p className="text-xs text-slate-500">{[r.department, r.site].filter(Boolean).join(' · ')} · Risk: {label(LEVELS, r.risk)}</p>
              </div>
              {decide && (
                <div className="flex flex-wrap gap-1">
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDialog({ role: r, kind: 'added' })} data-testid={`succ-rv-add-${r.id}`}><Plus size={15} aria-hidden="true" /> Add</button>
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDialog({ role: r, kind: 'risk' })}>Risk</button>
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDialog({ role: r, kind: 'note' })}>Note</button>
                </div>
              )}
            </div>
            <div className="text-sm flex flex-wrap items-center gap-2">
              <span className="text-slate-500">Holder:</span> {r.holder ? <bdi className="font-medium">{r.holder.name}</bdi> : 'Vacant'}
              {rv.input_shown && r.holder && <InputChip box={r.input?.holder} />}
            </div>
            {!r.successors.length ? <p className="text-sm text-slate-600">No successor yet.</p> : (
              <ol className="divide-y divide-slate-100">
                {r.successors.map((s, i) => (
                  <li key={s.id} className="py-2 flex flex-wrap items-center gap-2" data-testid={`succ-rv-successor-${s.id}`}>
                    <span className="text-sm text-slate-500 w-5" aria-hidden="true">{i + 1}.</span>
                    <bdi className="font-medium text-slate-900 [overflow-wrap:anywhere]">{s.employee?.name}</bdi>
                    <Readiness value={s.readiness} />
                    {s.flag && <Badge tone="amber">{s.flag}</Badge>}
                    {rv.input_shown && <InputChip box={r.input?.successors?.[String(s.id)]} testid={`succ-rv-input-${s.id}`} />}
                    {decide && (
                      <span className="ms-auto flex gap-1">
                        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDialog({ role: r, kind: 'readiness', s })} data-testid={`succ-rv-readiness-${s.id}`}>Readiness</button>
                        <button type="button" className="btn-icon text-red-700" onClick={() => setDialog({ role: r, kind: 'removed', s })} aria-label={`Remove ${s.employee?.name}`} title="Remove"><Trash2 size={16} aria-hidden="true" /></button>
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            )}
            <Gaps gaps={r.gaps} testid={`succ-rv-gaps-${r.id}`} />
          </li>
        ))}
      </ul>
      <section className="card p-4 space-y-2" aria-labelledby="succ-decisions-title" data-testid="succ-decisions">
        <h2 id="succ-decisions-title" className="section-title">Decisions</h2>
        {!rv.decisions.length ? <p className="text-sm text-slate-600">None yet.</p> : (
          <ul className="divide-y divide-slate-100 text-sm">
            {rv.decisions.map((d) => (
              <li key={d.id} className="py-2">
                <p><span className="font-medium">{titles[d.role_id]}</span> · {d.kind}{d.employee ? `: ${d.employee}` : ''}
                  {d.from || d.to ? ` (${[d.from, d.to].filter(Boolean).map((x) => label([...READINESS, ...LEVELS], x)).join(' → ')})` : ''}</p>
                {d.note && <p className="text-xs text-slate-700 break-words">{d.note}</p>}
                <p className="text-xs text-slate-500">{d.by} · {fmtDay(d.at)}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
      {dialog && <DecisionDialog review={rv} role={dialog.role} kind={dialog.kind} s={dialog.s} onClose={() => setDialog(null)} />}
      {closing && (
        <ConfirmDialog title="Close the Review?" confirmLabel="Close Review" busy={close.isPending} onConfirm={() => close.mutate()} onClose={() => setClosing(false)} testid="succ-close-confirm">
          <p>The review becomes read-only minutes. The slates keep the decisions taken in it.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

const TABS = [['roles', 'Critical Roles'], ['reviews', 'Talent Reviews'], ['summary', 'Summary']]

function Home() {
  const [params, setParams] = useSearchParams()
  const me = useQuery({ queryKey: ['succ-me'], queryFn: () => api.get(`${BASE}/me`).then((r) => r.data) })
  const lead = !!me.data?.lead
  const tab = lead && TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'roles'
  const tabs = useMemo(() => TABS.map(([id, l]) => ({ id, label: l, testid: `succ-tab-${id}` })), [])
  if (me.isLoading) return <LoadingSpinner />
  if (me.isError) return <LoadError error={me.error} onRetry={me.refetch} retrying={me.isFetching} fallback="Could not open succession" />
  return (
    <div className="space-y-4 max-w-5xl" data-testid="succession-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Crown size={22} className="text-brand-600" aria-hidden="true" /> Succession</h1>
        <p className="page-subtitle">{lead ? 'Critical roles, who could step into them and how ready they are.' : 'The critical roles you lead. Propose successors; HR leadership decides.'}</p>
      </div>
      <Restricted />
      {lead && <Tabs label="Succession" value={tab} tabs={tabs} onChange={(k) => setParams(k === 'roles' ? {} : { tab: k }, { replace: true })} />}
      {tab === 'roles' ? <RolesList /> : tab === 'reviews' ? <ReviewsList canManage={me.data.lead === 'change'} /> : <Summary />}
    </div>
  )
}

export default function Succession() {
  const { roleId, reviewId } = useParams()
  if (roleId) return <RolePage id={Number(roleId)} />
  if (reviewId) return <ReviewPage id={Number(reviewId)} />
  return <Home />
}
